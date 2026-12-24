"""The real-time scorer: feature engine + graph snapshot + XGBoost + rules + reason codes.

Used by the FastAPI service, the Kafka consumer and the replay tool, so every path scores a
transaction in exactly the same way.
"""

from __future__ import annotations

import json
import logging
import time
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from momo_fraud.features.engine import AccountInfo, FeatureEngine, Txn
from momo_fraud.features.graph import GRAPH_FEATURES
from momo_fraud.models.explain import reason_codes
from momo_fraud.rules.engine import CompiledRules

log = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "latest"
HARD_RULES = {"sim_swap_then_money_out", "shared_device"}  # always at least "review"


@dataclass
class Decision:
    txn_id: int
    score: float
    decision: str
    reasons: list[dict]
    rules_hit: list[str]
    model_version: str
    latency_ms: float
    features: dict = field(default_factory=dict, repr=False)
    event_ts: datetime | None = None


class Scorer:
    def __init__(
        self,
        accounts: dict[str, AccountInfo],
        fx_rates: dict[date, float],
        graph_snapshots: pd.DataFrame | None = None,
        model_dir: Path = MODEL_DIR,
    ):
        self.meta = json.loads((model_dir / "metadata.json").read_text())
        self.booster = xgb.Booster()
        self.booster.load_model(str(model_dir / "model.json"))
        self.features = self.meta["features"]
        self.version = self.meta["model_version"]
        self.review_thr = self.meta["review_threshold"]
        self.block_thr = self.meta["block_threshold"]
        self.engine = FeatureEngine(accounts, fx_rates)
        self.compiled_rules = CompiledRules()
        self.rules = self.compiled_rules.rules
        self._graph: dict[tuple[date, str], tuple] = {}
        self._warned: set[date] = set()
        if graph_snapshots is not None and len(graph_snapshots):
            g = graph_snapshots
            for r in g.itertuples(index=False):
                self._graph[(pd.Timestamp(r.snapshot_date).date(), r.account_id)] = (
                    r.device_ring_size,
                    r.in_degree,
                    r.out_degree,
                )
        self._graph_days = sorted({d for d, _ in self._graph})

    # ------------------------------------------------------------------------- building blocks
    def _graph_day(self, day: date) -> date:
        """The newest nightly snapshot on or before this day. Never a later one."""
        i = bisect_right(self._graph_days, day)
        found = self._graph_days[i - 1] if i else None
        if found != day and day not in self._warned:
            self._warned.add(day)
            log.warning("no graph snapshot for %s, using %s", day, found or "zeros")
        return found or day

    def graph_features(self, t: Txn) -> dict[str, float]:
        d = self._graph_day(t.event_ts.date())
        s = self._graph.get((d, t.account_id), (0.0, 0.0, 0.0))
        r = self._graph.get((d, t.counterparty_id), (0.0, 0.0, 0.0))
        return dict(zip(GRAPH_FEATURES, (s[0], s[1], s[2], r[0], r[1]), strict=True))

    def observe_sim_swap(self, msisdn: str, ts) -> None:
        self.engine.observe_sim_swap(msisdn, ts)

    def warm(self, t: Txn) -> None:
        """Update state from a historical transaction without scoring it."""
        self.engine.process(t)

    # ---------------------------------------------------------------------------------- score
    def score(self, t: Txn) -> Decision:
        start = time.perf_counter()
        f = self.engine.process(t)
        f.update(self.graph_features(t))
        x = np.array([[f[name] for name in self.features]], dtype=np.float32)
        p = float(self.booster.inplace_predict(x)[0])
        fired = [r.name for r in self.compiled_rules.fired(f)]

        if p >= self.block_thr:
            decision = "block"
        elif p >= self.review_thr or HARD_RULES.intersection(fired):
            decision = "review"
        else:
            decision = "allow"
        reasons = []
        if decision != "allow":
            # XGBoost's built-in SHAP values (exact for trees); last column is the bias term.
            # Only computed for flagged transactions, to keep the common case fast.
            dm = xgb.DMatrix(x, feature_names=self.features)
            contribs = self.booster.predict(dm, pred_contribs=True)[0][:-1]
            reasons = reason_codes(contribs, self.features)
        return Decision(
            txn_id=t.txn_id,
            score=p,
            decision=decision,
            reasons=reasons,
            rules_hit=fired,
            model_version=self.version,
            latency_ms=(time.perf_counter() - start) * 1000,
            features=f,
            event_ts=t.event_ts,
        )


def load_scorer_from_db(engine=None) -> Scorer:
    """Build a scorer with reference data and graph snapshots from PostgreSQL."""
    from momo_fraud.db import read_sql
    from momo_fraud.features.build import load_reference

    accounts, fx_rates, _ = load_reference(engine)
    snaps = read_sql(
        "select snapshot_date, account_id, device_ring_size, in_degree, out_degree "
        "from features.graph_snapshots",
        engine,
    )
    return Scorer(accounts, fx_rates, snaps)
