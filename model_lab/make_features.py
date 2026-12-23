"""Step 1: turn raw transactions into 37 clues, using the engine's own code.

python model_lab/make_features.py                                   (our main month)
python model_lab/make_features.py data/raw/sim_new sim_new          (any other month)

No database needed. Each clue only uses what happened BEFORE the transaction.
"""

import sys
from pathlib import Path

import pandas as pd

from momo_fraud.features import graph
from momo_fraud.features.build import replay
from momo_fraud.features.engine import AccountInfo, FeatureEngine

folder = Path(sys.argv[1] if len(sys.argv) > 1 else "data/raw/sim")
name = sys.argv[2] if len(sys.argv) > 2 else "sim"
CHUNK = 100_000  # work in pieces to save memory


def dates(column):
    return pd.to_datetime(column, format="ISO8601")


columns = [
    "txn_id", "event_ts", "account_id", "txn_type", "counterparty_id",
    "currency", "amount", "channel", "device_id", "old_balance",
]  # fmt: skip
txns = pd.read_csv(folder / "transactions.csv", usecols=columns)
txns["event_ts"] = dates(txns["event_ts"])
txns = txns.sort_values(["event_ts", "txn_id"]).reset_index(drop=True)

people = pd.read_csv(folder / "subscribers.csv", dtype={"msisdn": str})
people["registered_on"] = dates(people["registered_on"]).dt.date
accounts = {
    p.account_id: AccountInfo(p.msisdn, p.registered_on, int(p.kyc_tier))
    for p in people.itertuples()
}
fx = pd.read_csv(folder / "fx_rates.csv")
fx_rates = dict(zip(dates(fx["rate_date"]).dt.date, fx["zig_per_usd"], strict=True))
swaps = pd.read_csv(folder / "sim_swaps.csv", dtype={"msisdn": str})
swaps["swap_ts"] = dates(swaps["swap_ts"])
swaps = swaps.sort_values("swap_ts")

# The engine remembers the past, so the pieces must go through it in time order
engine = FeatureEngine(accounts, fx_rates)
pieces = []
for start in range(0, len(txns), CHUNK):
    piece = replay(txns.iloc[start : start + CHUNK], engine, swaps)
    clue_names = piece.columns.drop("txn_id")
    pieces.append(piece.astype(dict.fromkeys(clue_names, "float32")))
    print(f"{min(start + CHUNK, len(txns)):,} of {len(txns):,}", flush=True)
features = pd.concat(pieces, ignore_index=True)
features = graph.attach(features, txns, graph.daily_snapshots(txns))
features = features.astype(dict.fromkeys(features.columns.drop("txn_id"), "float32"))

# Add the date, province and the answers (used for learning and marking, never as clues)
labels = pd.read_csv(folder / "fraud_labels.csv")
reported = labels.set_index("txn_id")
reported = dates(reported["reported_ts"])
features["event_ts"] = txns["event_ts"]
features["province"] = txns["account_id"].map(people.set_index("account_id")["province"])
features["reported_ts"] = features["txn_id"].map(reported)
features["is_fraud"] = features["reported_ts"].notna().astype(int)

out = Path("data/processed") / f"lab_{name}.pkl"
features.to_pickle(out)
print(f"Saved {out}: {len(features):,} rows, {features['is_fraud'].sum():,} fraud")
