from datetime import date, datetime, timedelta

import pandas as pd

from momo_fraud.features.engine import FEATURE_NAMES, AccountInfo, FeatureEngine, Txn
from momo_fraud.models.metrics import at_budget
from momo_fraud.rules.engine import evaluate, evaluate_one, load_rules

T0 = datetime(2026, 10, 5, 10, 0)


def engine():
    accounts = {
        "C1": AccountInfo("263771", date(2025, 1, 1), 2),
        "C2": AccountInfo("263772", date(2026, 9, 30), 1),
    }
    return FeatureEngine(accounts, {date(2026, 10, 5): 26.8})


def txn(
    i,
    minutes,
    ttype="TRANSFER",
    src="C1",
    dst="C2",
    amount=50.0,
    device="D1",
    currency="USD",
    balance=100.0,
):
    return Txn(
        i,
        T0 + timedelta(minutes=minutes),
        src,
        ttype,
        dst,
        currency,
        amount,
        "APP",
        device,
        balance,
    )


def test_all_features_present():
    f = engine().process(txn(1, 0))
    assert list(f) == FEATURE_NAMES


def test_features_use_only_the_past():
    e = engine()
    first = e.process(txn(1, 0))
    second = e.process(txn(2, 5))
    assert first["src_txn_count_1h"] == 0  # the transaction does not count itself
    assert second["src_txn_count_1h"] == 1
    assert first["dst_is_new_for_src"] == 1 and second["dst_is_new_for_src"] == 0


def test_windows_expire():
    e = engine()
    e.process(txn(1, 0))
    later = e.process(txn(2, 61))
    assert later["src_txn_count_1h"] == 0 and later["src_txn_count_24h"] == 1


def test_sim_swap_and_device_signals():
    e = engine()
    e.process(txn(1, 0, device="D1"))
    e.observe_sim_swap("263771", T0 + timedelta(minutes=30))
    f = e.process(txn(2, 90, device="DX1", amount=90.0, balance=95.0))
    assert abs(f["hours_since_sim_swap"] - 1.0) < 1e-9
    assert f["is_new_device"] == 1
    assert f["amount_to_balance"] > 0.9


def test_zig_converted_to_usd():
    f = engine().process(txn(1, 0, currency="ZiG", amount=268.0, balance=2680.0))
    assert abs(f["amount_usd"] - 10.0) < 1e-9
    assert f["is_round_amount"] == 0  # 268 ZiG is not a multiple of 250
    g = engine().process(txn(1, 0, currency="ZiG", amount=500.0, balance=2680.0))
    assert g["is_round_amount"] == 1


def test_rules_fire_on_takeover_pattern():
    e = engine()
    e.observe_sim_swap("263771", T0 - timedelta(hours=2))
    f = e.process(txn(1, 0, device="DX9", amount=80.0, balance=100.0))
    names = {r.name for r in evaluate_one(f)}
    assert "sim_swap_then_money_out" in names
    hits = evaluate(pd.DataFrame([f]))
    assert hits["rule_score"].iat[0] >= 0.9


def test_rules_yaml_loads():
    rules = load_rules()
    assert len(rules) >= 5 and all(0 < r.weight <= 1 for r in rules)


def test_alert_budget_metric():
    import numpy as np

    score = np.array([0.9, 0.8, 0.1, 0.0])
    y = np.array([1, 0, 1, 0])
    m = at_budget(score, y, np.array([10.0, 5.0, 20.0, 1.0]), budget=0.5)
    assert m["alerts"] == 2 and m["precision"] == 0.5 and m["recall"] == 0.5
    assert m["fraud_value_caught_usd"] == 10.0


def test_reason_codes_readable_and_positive_only():
    import numpy as np

    from momo_fraud.models.explain import reason_codes

    names = ["hours_since_sim_swap", "is_new_device", "amount_usd", "log_amount_usd"]
    codes = reason_codes(np.array([0.5, -0.2, 0.3, 0.29]), names)
    assert [c["feature"] for c in codes] == ["hours_since_sim_swap", "amount_usd"]
    assert codes[0]["reason"] == "SIM card was swapped recently"  # duplicate text is skipped
