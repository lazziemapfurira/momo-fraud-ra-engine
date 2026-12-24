"""Consume transactions from Kafka/Redpanda, score them, write decisions to PostgreSQL.

Usage (needs `pip install -e ".[stream]"` and `docker compose up -d redpanda postgres`):
    python -m momo_fraud.streaming.consumer
The message handling (`handle`) is separate from Kafka so it can be unit-tested without a broker.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime

from momo_fraud.features.engine import Txn
from momo_fraud.scoring import Decision, Scorer

log = logging.getLogger(__name__)


def handle(raw: bytes | str, scorer: Scorer) -> Decision | None:
    """Process one message: SIM swaps update state, transactions are scored."""
    msg = json.loads(raw)
    if msg["type"] == "sim_swap":
        scorer.observe_sim_swap(msg["msisdn"], datetime.fromisoformat(msg["swap_ts"]))
        return None
    t = Txn(
        txn_id=msg["txn_id"],
        event_ts=datetime.fromisoformat(msg["event_ts"]),
        account_id=msg["account_id"],
        txn_type=msg["txn_type"],
        counterparty_id=msg["counterparty_id"],
        currency=msg["currency"],
        amount=msg["amount"],
        channel=msg["channel"],
        device_id=msg["device_id"],
        old_balance=msg["old_balance"],
    )
    return scorer.score(t)


def run(
    scorer: Scorer,
    poll: Callable[[], object | None],
    sink: Callable[[list], None],
    batch_size: int = 500,
    max_messages: int = 0,
) -> int:
    """Generic loop: poll() returns a message with .value() or None; sink() stores decisions."""
    batch, seen = [], 0
    while True:
        m = poll()
        if m is None:
            if batch:
                sink(batch)
                batch = []
            if max_messages:
                break
            continue
        d = handle(m.value(), scorer)
        seen += 1
        if d is not None:
            batch.append(d)
        if len(batch) >= batch_size:
            sink(batch)
            batch = []
        if max_messages and seen >= max_messages:
            if batch:
                sink(batch)
            break
    return seen


def main() -> None:
    import pandas as pd
    from confluent_kafka import Consumer  # optional dependency

    from momo_fraud.config import get_settings
    from momo_fraud.db import get_engine, insert_new_rows
    from momo_fraud.scoring import load_scorer_from_db
    from momo_fraud.streaming.replay import warm_start

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    s = get_settings()
    engine = get_engine()
    scorer = load_scorer_from_db(engine)
    warm_start(scorer, engine, days=7)
    consumer = Consumer(
        {
            "bootstrap.servers": s.kafka_bootstrap,
            "group.id": "fraud-scorer",
            "auto.offset.reset": "earliest",
            # Only mark messages as read after their decisions are stored (see sink)
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe([s.kafka_topic_transactions])

    def poll():
        m = consumer.poll(1.0)
        if m is None or m.error():
            return None
        return m

    def sink(decisions: list[Decision]) -> None:
        df = pd.DataFrame(
            [
                (
                    d.txn_id,
                    d.event_ts,
                    d.model_version,
                    d.score,
                    d.decision,
                    json.dumps({"reasons": d.reasons, "rules": d.rules_hit}),
                    d.latency_ms,
                )
                for d in decisions
            ],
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
        # Kafka can deliver a message twice, for example after a restart
        new = insert_new_rows(engine, df, "fraud.decisions", key="txn_id")
        consumer.commit(asynchronous=False)
        flagged = int((df.decision != "allow").sum())
        repeats = len(df) - new
        log.info("stored %s decisions, skipped %s repeats (%s flagged)", new, repeats, flagged)

    try:
        run(scorer, poll, sink)
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
