"""FastAPI scoring service.

Run:   uvicorn momo_fraud.api.main:app --reload       then open http://127.0.0.1:8000/docs
On start-up it loads the model, reference data and graph snapshots from PostgreSQL and
(optionally) replays the last WARM_START_DAYS of history so velocity features are warm.
"""

from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from momo_fraud import __version__
from momo_fraud.api.schemas import ScoreOut, SimSwapIn, TransactionIn
from momo_fraud.features.engine import Txn
from momo_fraud.scoring import Scorer

log = logging.getLogger(__name__)


def create_app(scorer: Scorer | None = None, persist: bool | None = None) -> FastAPI:
    """App factory: tests pass in a ready scorer; production builds one from the database."""
    state: dict = {"scorer": scorer, "db": None}
    persist = persist if persist is not None else os.getenv("PERSIST_DECISIONS", "0") == "1"

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if state["scorer"] is None:
            from momo_fraud.db import get_engine
            from momo_fraud.scoring import load_scorer_from_db
            from momo_fraud.streaming.replay import warm_start

            state["db"] = get_engine()
            state["scorer"] = load_scorer_from_db(state["db"])
            days = int(os.getenv("WARM_START_DAYS", "7"))
            if days > 0:
                n = warm_start(state["scorer"], state["db"], days=days)
                log.info("warm start: replayed %s historical transactions", f"{n:,}")
        yield

    app = FastAPI(
        title="MoMo Fraud & Revenue Assurance Engine",
        version=__version__,
        description="Scores mobile-money transactions and explains each decision.",
        lifespan=lifespan,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/model")
    def model_info() -> dict:
        s: Scorer = state["scorer"]
        return {
            "model_version": s.version,
            "review_threshold": s.review_thr,
            "block_threshold": s.block_thr,
            "features": s.features,
            "rules": [r.name for r in s.rules],
        }

    @app.post("/sim-swaps", status_code=204)
    def sim_swap(event: SimSwapIn) -> None:
        state["scorer"].observe_sim_swap(event.msisdn, event.swap_ts)

    @app.post("/score", response_model=ScoreOut)
    def score(t: TransactionIn) -> ScoreOut:
        s: Scorer = state["scorer"]
        if s is None:
            raise HTTPException(503, "model not loaded")
        d = s.score(Txn(**t.model_dump()))
        if persist and state["db"] is not None:
            with state["db"].begin() as conn:
                conn.execute(
                    text(
                        "insert into fraud.decisions (txn_id, event_ts, model_version, score, "
                        "decision, reasons, latency_ms) values (:i, :ts, :v, :s, :d, :r, :l) "
                        "on conflict (txn_id) do nothing"
                    ),
                    {
                        "i": d.txn_id,
                        "ts": t.event_ts,
                        "v": d.model_version,
                        "s": d.score,
                        "d": d.decision,
                        "r": json.dumps(d.reasons),
                        "l": d.latency_ms,
                    },
                )
        return ScoreOut(**{k: getattr(d, k) for k in ScoreOut.model_fields})

    return app


app = create_app()
