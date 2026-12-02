"""Replay transactions through the scorer in time order, without Kafka.

This is what the Kafka consumer does, minus the broker, so it runs on any laptop. It:
  1. warms the feature state with history before --start (not scored),
  2. scores every transaction from --start onwards,
  3. writes decisions to fraud.decisions and prints latency percentiles.

Usage:  python -m momo_fraud.streaming.replay --start 2026-10-25
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text

from momo_fraud.db import copy_dataframe, get_engine, read_sql
from momo_fraud.features.engine import Txn
from momo_fraud.scoring import Scorer, load_scorer_from_db

log = logging.getLogger(__name__)

TXN_COLS = (
    "txn_id, event_ts, account_id, txn_type, counterparty_id, currency, amount::float8 as amount, "
    "channel, device_id, old_balance::float8 as old_balance"
)


def iter_events(engine, start: datetime, end: datetime):
    """Yield ('swap', row) and ('txn', Txn) events in time order between start and end."""
    txns = read_sql(
        f"select {TXN_COLS} from raw.transactions where event_ts >= :a and event_ts < :b "
        "order by event_ts, txn_id",
        engine,
        a=start,
        b=end,
    )
    swaps = read_sql(
        "select msisdn, swap_ts from raw.sim_swaps where swap_ts >= :a and swap_ts < :b "
        "order by swap_ts",
        engine,
        a=start,
        b=end,
    )
    sw = list(swaps.itertuples(index=False))
    i = 0
    for r in txns.itertuples(index=False):
        while i < len(sw) and sw[i].swap_ts <= r.event_ts:
            yield "swap", sw[i]
            i += 1
        yield (
            "txn",
            Txn(
                r.txn_id,
                r.event_ts.to_pydatetime(),
                r.account_id,
                r.txn_type,
                r.counterparty_id,
                r.currency,
                r.amount,
                r.channel,
                r.device_id,
                r.old_balance,
            ),
        )


def warm_start(scorer: Scorer, engine, days: int = 7, until: datetime | None = None) -> int:
    """Replay recent history into the feature state so velocity features are not cold."""
    if until is None:
        until = read_sql("select max(event_ts) as m from raw.transactions", engine)["m"].iat[0]
        until = pd.Timestamp(until).to_pydatetime()
    n = 0
    for kind, ev in iter_events(engine, until - timedelta(days=days), until):
        if kind == "swap":
            scorer.observe_sim_swap(ev.msisdn, ev.swap_ts.to_pydatetime())
        else:
            scorer.warm(ev)
            n += 1
    return n


def run(start: datetime, end: datetime, warm_days: int = 24) -> pd.DataFrame:
    engine = get_engine()
    scorer = load_scorer_from_db(engine)
    t0 = time.perf_counter()
    n_warm = warm_start(scorer, engine, days=warm_days, until=start)
    log.info("warmed state with %s transactions in %.1fs", f"{n_warm:,}", time.perf_counter() - t0)

    rows = []
    t1 = time.perf_counter()
    for kind, ev in iter_events(engine, start, end):
        if kind == "swap":
            scorer.observe_sim_swap(ev.msisdn, ev.swap_ts.to_pydatetime())
            continue
        d = scorer.score(ev)
        rows.append(
            (
                d.txn_id,
                ev.event_ts,
                d.model_version,
                round(d.score, 6),
                d.decision,
                json.dumps({"reasons": d.reasons, "rules": d.rules_hit}),
                round(d.latency_ms, 3),
            )
        )
    elapsed = time.perf_counter() - t1
    out = pd.DataFrame(
        rows,
        columns=[
            "txn_id",
            "event_ts",
            "model_version",
            "score",
            "decision",
            "reasons",
            "latency_ms",
        ],
    )
    with engine.begin() as conn:
        conn.execute(
            text("delete from fraud.decisions where event_ts >= :a and event_ts < :b"),
            {"a": start, "b": end},
        )
    copy_dataframe(engine, out, "fraud.decisions", truncate=False)
    lat = out["latency_ms"].to_numpy()
    log.info(
        "scored %s transactions in %.1fs (%.0f per second)",
        f"{len(out):,}",
        elapsed,
        len(out) / elapsed,
    )
    log.info("latency ms: p50 %.2f  p95 %.2f  p99 %.2f", *np.percentile(lat, [50, 95, 99]))
    log.info("decisions: %s", out["decision"].value_counts().to_dict())
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Replay transactions through the scorer")
    p.add_argument("--start", default="2026-10-25")
    p.add_argument("--end", default="2026-11-01")
    p.add_argument("--warm-days", type=int, default=24)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(datetime.fromisoformat(a.start), datetime.fromisoformat(a.end), a.warm_days)


if __name__ == "__main__":
    main()
