"""Prepare the small files the online app shows. Run this again whenever the model changes.

python demo/make_app_data.py
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from momo_fraud.models.explain import reason_codes
from momo_fraud.rules.engine import evaluate
from momo_fraud.scoring import HARD_RULES, MODEL_DIR

RESULTS = Path("model_lab/final_results.csv")
RAW, OUT = Path("data/raw/sim"), Path("demo/data")

# ---- Fraud alerts for the last week, decided exactly as the live scorer decides them
info = json.loads((MODEL_DIR / "metadata.json").read_text())
clues = info["features"]
model = xgb.Booster(model_file=MODEL_DIR / "model.json")
week = pd.read_pickle("data/processed/lab_sim.pkl")
week = week[week["event_ts"] >= "2026-10-25"].reset_index(drop=True)
week["score"] = model.inplace_predict(week[clues])
rules = evaluate(week)
hard = rules[sorted(HARD_RULES)].any(axis=1)
week["rules_hit"] = rules["rules_hit"]
week["decision"] = np.select(
    [week["score"] >= info["block_threshold"], (week["score"] >= info["review_threshold"]) | hard],
    ["block", "review"],
    "allow",
)
txns = pd.read_csv(RAW / "transactions.csv")
alerts = week[week["decision"] != "allow"]
effects = model.predict(xgb.DMatrix(alerts[clues]), pred_contribs=True)[:, :-1]
alerts = alerts.assign(
    reasons=["; ".join(r["reason"] for r in reason_codes(row, clues)) for row in effects]
)[["txn_id", "event_ts", "province", "score", "decision", "rules_hit", "reasons", "is_fraud",
   "amount_usd"]]  # fmt: skip
details = ["txn_id", "account_id", "counterparty_id", "txn_type", "channel", "currency", "amount"]
alerts = alerts.merge(txns[details], on="txn_id").sort_values("score", ascending=False)
alerts.round({"score": 4, "amount_usd": 2}).to_csv(OUT / "alerts.csv", index=False)

week["day"] = week["event_ts"].dt.date
flagged, fraud = week["decision"] != "allow", week["is_fraud"] == 1
daily = pd.DataFrame(
    {
        "fraud_caught": (flagged & fraud).groupby(week["day"]).sum(),
        "false_alarms": (flagged & ~fraud).groupby(week["day"]).sum(),
        "fraud_missed": (~flagged & fraud).groupby(week["day"]).sum(),
    }
)
daily["transactions"] = week.groupby("day").size()
daily["fraud_usd_caught"] = week[flagged & fraud].groupby("day")["amount_usd"].sum().round(2)
daily.to_csv(OUT / "daily.csv")

# ---- Revenue checks: was the right fee charged, and does the ledger agree?
fx = pd.read_csv(RAW / "fx_rates.csv").set_index("rate_date")["zig_per_usd"]
txns["day"] = txns["event_ts"].str[:10]
txns["to_usd"] = np.where(txns["currency"] == "USD", 1.0, 1 / txns["day"].map(fx))

tariff = pd.read_csv(RAW / "tariff.csv").sort_values("band_min")
priced = pd.merge_asof(
    txns.sort_values("amount"),
    tariff,
    left_on="amount",
    right_on="band_min",
    by=["txn_type", "currency"],
)
priced["gap"] = (priced["fee_fixed"] + priced["fee_pct"] * priced["amount"]).round(2)
priced["gap"] = priced["gap"].fillna(0) - priced["fee_charged"]
short = priced[priced["gap"] > 0.005].assign(lost_usd=lambda d: d["gap"] * d["to_usd"])
fees = short.groupby(["txn_type", "currency", "channel", "band_min", "band_max"]).agg(
    first_day=("day", "min"),
    last_day=("day", "max"),
    transactions=("txn_id", "size"),
    lost_usd=("lost_usd", "sum"),
)
fees = fees.sort_values("lost_usd", ascending=False).round(2).reset_index()
fees[fees["transactions"] >= 20].to_csv(OUT / "fee_leaks.csv", index=False)

posted = pd.read_csv(RAW / "ledger_postings.csv").groupby("txn_id")["amount"].agg(["size", "sum"])
led = txns.merge(posted, left_on="txn_id", right_index=True, how="left")
led["difference"] = (led["sum"].fillna(0) - led["amount"]).abs()
led["problem"] = np.select(
    [led["size"].isna(), led["size"] > 1, led["difference"] > 0.005],
    ["Missing from ledger", "Recorded twice", "Wrong amount"],
    "",
)
led = led[led["problem"] != ""].assign(value_usd=lambda d: d["difference"] * d["to_usd"])
ledger = led.groupby("problem").agg(cases=("txn_id", "size"), value_usd=("value_usd", "sum"))
ledger.round(2).to_csv(OUT / "ledger_problems.csv")

if RESULTS.exists():
    (OUT / "final_results.csv").write_text(RESULTS.read_text())

print(alerts["decision"].value_counts().to_dict(), "real fraud:", int(alerts["is_fraud"].sum()))
print("fee gaps:", len(short), " ledger problems:", len(led))
