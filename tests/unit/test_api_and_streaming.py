"""API and Kafka-consumer tests with an in-memory scorer (no database, no broker needed)."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from momo_fraud.api.main import create_app
from momo_fraud.features.engine import AccountInfo
from momo_fraud.scoring import Scorer
from momo_fraud.streaming.consumer import handle, run

TXN = {
    "txn_id": 1,
    "event_ts": "2026-10-28T02:15:00",
    "account_id": "C1",
    "txn_type": "TRANSFER",
    "counterparty_id": "C2",
    "currency": "USD",
    "amount": 180.0,
    "channel": "APP",
    "device_id": "DX007",
    "old_balance": 200.0,
}


@pytest.fixture()
def scorer():
    accounts = {
        "C1": AccountInfo("263771", date(2024, 1, 1), 2),
        "C2": AccountInfo("263772", date(2026, 10, 20), 1),
    }
    return Scorer(accounts, {date(2026, 10, 28): 26.8})


def test_health_and_model(scorer):
    client = TestClient(create_app(scorer, persist=False))
    assert client.get("/health").json()["status"] == "ok"
    info = client.get("/model").json()
    assert info["model_version"].startswith("xgb-") and len(info["features"]) == 37


def test_score_returns_decision_and_reasons_after_sim_swap(scorer):
    client = TestClient(create_app(scorer, persist=False))
    r = client.post("/sim-swaps", json={"msisdn": "263771", "swap_ts": "2026-10-28T01:30:00"})
    assert r.status_code == 204
    out = client.post("/score", json=TXN).json()
    assert 0 <= out["score"] <= 1
    assert out["decision"] in {"review", "block"}  # hard rule: SIM swap then money out
    assert "sim_swap_then_money_out" in out["rules_hit"]
    assert out["reasons"] and out["reasons"][0]["reason"]


def test_invalid_payload_rejected(scorer):
    client = TestClient(create_app(scorer, persist=False))
    bad = dict(TXN, amount=-5)
    assert client.post("/score", json=bad).status_code == 422


def test_consumer_handles_swaps_and_transactions(scorer):
    msgs = [
        json.dumps({"type": "sim_swap", "msisdn": "263771", "swap_ts": "2026-10-28T01:00:00"}),
        json.dumps({"type": "transaction", **TXN}),
    ]

    class Msg:
        def __init__(self, v):
            self.v = v

        def value(self):
            return self.v

    queue = [Msg(m) for m in msgs]
    stored = []
    seen = run(
        scorer, poll=lambda: queue.pop(0) if queue else None, sink=stored.extend, max_messages=2
    )
    assert seen == 2 and len(stored) == 1
    assert stored[0].decision != "allow"
    assert (
        handle(
            json.dumps({"type": "sim_swap", "msisdn": "x", "swap_ts": "2026-10-28T00:00:00"}),
            scorer,
        )
        is None
    )
