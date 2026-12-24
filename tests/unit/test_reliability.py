"""Missing graph snapshots, repeated messages and learning from investigators."""

from datetime import date, datetime

import pandas as pd

from momo_fraud.features.engine import AccountInfo, Txn
from momo_fraud.models.retrain import add_analyst_labels, is_better
from momo_fraud.scoring import Scorer


def make_scorer(days):
    accounts = {c: AccountInfo(c, date(2024, 1, 1), 2) for c in ("C1", "C2")}
    rows = [(d, "C2", ring, 3, 1) for d, ring in days]
    cols = ["snapshot_date", "account_id", "device_ring_size", "in_degree", "out_degree"]
    return Scorer(accounts, {date(2026, 10, 1): 26.8}, pd.DataFrame(rows, columns=cols))


def ring_on(scorer, day):
    t = Txn(1, datetime(2026, 10, day, 12), "C1", "TRANSFER", "C2", "USD", 5.0, "APP", "D1", 50.0)
    return scorer.graph_features(t)["dst_device_ring_size"]


def test_missing_snapshot_uses_the_latest_earlier_one_never_a_later_one():
    scorer = make_scorer([(date(2026, 10, 10), 4), (date(2026, 10, 12), 9)])
    assert ring_on(scorer, 10) == 4
    assert ring_on(scorer, 11) == 4
    assert ring_on(scorer, 20) == 9
    assert ring_on(scorer, 5) == 0


def test_decision_keeps_the_time_of_the_transaction():
    when = datetime(2026, 10, 10, 12)
    t = Txn(1, when, "C1", "TRANSFER", "C2", "USD", 5.0, "APP", "D1", 50.0)
    assert make_scorer([]).score(t).event_ts == when


def test_investigators_decisions_take_priority():
    df = pd.DataFrame({"txn_id": [1, 2, 3, 4], "y_known": [0, 1, 1, 0]})
    said = pd.DataFrame({"txn_id": [1, 2], "outcome": ["confirmed_fraud", "cleared"]})
    assert add_analyst_labels(df, said).tolist() == [1, 0, 1, 0]
    assert add_analyst_labels(df, said.head(0)).tolist() == [0, 1, 1, 0]


def test_new_model_must_not_catch_less_fraud():
    current = {"recall": 0.9, "pr_auc": 0.95}
    assert is_better({"recall": 0.9, "pr_auc": 0.96}, current)
    assert not is_better({"recall": 0.89, "pr_auc": 0.99}, current)
    assert not is_better(current, current)
