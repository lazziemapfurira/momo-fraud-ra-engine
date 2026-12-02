"""Invariants the simulated data must always satisfy (runs on a tiny simulation, no database)."""

import numpy as np
import pytest

from momo_fraud.ingest.simulate import SimConfig, Tariff, build_tariff, simulate


@pytest.fixture(scope="module")
def tables():
    cfg = SimConfig(
        n_subscribers=600,
        n_agents=20,
        n_merchants=50,
        n_mules=12,
        n_colluding_agents=2,
        n_ato_victims=10,
        n_vishing_victims=15,
        days=10,
    )
    return simulate(cfg)


def test_all_tables_present(tables):
    for name in ["subscribers", "transactions", "ledger_postings", "fraud_labels", "sim_swaps"]:
        assert name in tables and len(tables[name]) > 0


def test_no_self_transfers(tables):
    t = tables["transactions"]
    assert not (t["account_id"] == t["counterparty_id"]).any()


def test_balances_never_negative_and_roll_forward(tables):
    t = tables["transactions"]
    assert (t["new_balance"] >= 0).all()
    debit = t[t["txn_type"].isin(["PAYMENT", "TRANSFER", "CASH_OUT"])]
    gap = (
        debit["old_balance"] - debit["amount"] - debit["fee_charged"] - debit["new_balance"]
    ).abs()
    assert (gap <= 0.011).all()


def test_fraud_is_rare_and_only_in_transfer_and_cash_out(tables):
    t = tables["transactions"].merge(tables["_truth_fraud"], on="txn_id")
    rate = len(t) / len(tables["transactions"])
    assert 0.0005 < rate < 0.02
    assert set(t["txn_type"]) <= {"TRANSFER", "CASH_OUT"}


def test_labels_are_reported_after_the_event(tables):
    t = tables["transactions"].set_index("txn_id")["event_ts"]
    lab = tables["fraud_labels"].set_index("txn_id")
    assert (lab["reported_ts"] > t.loc[lab.index]).all()


def test_tariff_lookup():
    tariff = Tariff(build_tariff())
    assert tariff.expected_fee("CASH_OUT", "USD", 150) == 2.50
    assert tariff.expected_fee("CASH_OUT", "ZiG", 150 * 25) == 62.50
    assert tariff.expected_fee("PAYMENT", "USD", 10) == 0.0
    assert np.isclose(tariff.expected_fee("TRANSFER", "USD", 1000), 5.0)
