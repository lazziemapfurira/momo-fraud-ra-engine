"""Time-based dataset split and label handling.

Train on the past, test on the future, exactly as a model would be used:
  train      1-19 Oct   (labels as known on 20 Oct: late-reported fraud looks legitimate)
  validation 20-24 Oct  (early stopping and threshold choice)
  test       25-31 Oct  (touched once, for the final numbers)
"""

from __future__ import annotations

import pandas as pd

from momo_fraud.db import read_sql

VALID_START = pd.Timestamp("2026-10-20")
TEST_START = pd.Timestamp("2026-10-25")
LABEL_CUTOFF = VALID_START  # what the fraud team had confirmed when we trained

LABEL_SQL = """
select t.txn_id, t.event_ts, s.province, t.channel as channel_name, t.txn_type,
       coalesce(l.reported_ts is not null, false)::int as y_true,
       coalesce(l.reported_ts <= :cutoff, false)::int as y_known_at_cutoff
from raw.transactions t
join raw.subscribers s using (account_id)
left join raw.fraud_labels l using (txn_id)
"""


def load_dataset(features: pd.DataFrame | None = None) -> pd.DataFrame:
    if features is None:
        features = pd.read_csv("data/processed/features.csv.gz")
    labels = read_sql(LABEL_SQL, cutoff=LABEL_CUTOFF)
    df = features.merge(labels, on="txn_id", how="inner")
    return df.sort_values(["event_ts", "txn_id"]).reset_index(drop=True)


def split(df: pd.DataFrame):
    train = df[df["event_ts"] < VALID_START]
    valid = df[(df["event_ts"] >= VALID_START) & (df["event_ts"] < TEST_START)]
    test = df[df["event_ts"] >= TEST_START]
    return train, valid, test
