"""Publish transactions to Kafka/Redpanda in time order, as the payment switch would.

Usage (needs `pip install -e ".[stream]"` and `docker compose up -d redpanda`):
    python -m momo_fraud.streaming.producer --start 2026-10-31 --limit 5000
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timedelta

from momo_fraud.config import get_settings
from momo_fraud.db import get_engine
from momo_fraud.streaming.replay import iter_events

log = logging.getLogger(__name__)


def to_message(kind: str, ev) -> tuple[str, dict]:
    """Serialise a replay event into (key, JSON-able value). Key = account, so one account's
    events stay in order within a Kafka partition."""
    if kind == "swap":
        return ev.msisdn, {
            "type": "sim_swap",
            "msisdn": ev.msisdn,
            "swap_ts": ev.swap_ts.isoformat(),
        }
    return ev.account_id, {
        "type": "transaction",
        "txn_id": int(ev.txn_id),
        "event_ts": ev.event_ts.isoformat(),
        "account_id": ev.account_id,
        "txn_type": ev.txn_type,
        "counterparty_id": ev.counterparty_id,
        "currency": ev.currency,
        "amount": float(ev.amount),
        "channel": ev.channel,
        "device_id": ev.device_id,
        "old_balance": float(ev.old_balance),
    }


def main() -> None:
    from confluent_kafka import Producer  # optional dependency

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--start", default="2026-10-31")
    p.add_argument("--days", type=int, default=1)
    p.add_argument("--limit", type=int, default=0, help="stop after N transactions (0 = all)")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    s = get_settings()
    producer = Producer({"bootstrap.servers": s.kafka_bootstrap, "linger.ms": 5})
    start = datetime.fromisoformat(a.start)
    sent = 0
    for kind, ev in iter_events(get_engine(), start, start + timedelta(days=a.days)):
        key, value = to_message(kind, ev)
        producer.produce(s.kafka_topic_transactions, key=key, value=json.dumps(value))
        producer.poll(0)
        sent += kind == "txn"
        if a.limit and sent >= a.limit:
            break
    producer.flush()
    log.info("published %s transactions to %s", f"{sent:,}", s.kafka_topic_transactions)


if __name__ == "__main__":
    main()
