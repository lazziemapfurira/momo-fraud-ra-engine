"""Learn from investigators' decisions, and only accept a new model if it beats the current one.

    python -m momo_fraud.models.retrain              train and compare, change nothing live
    python -m momo_fraud.models.retrain --promote    also replace models/latest if it is better

The new model studies everything before the exam, with investigators' answers added:
    confirmed_fraud counts as fraud (even if no customer has reported it yet), cleared as not.
The exam is the newest days, which neither model has studied. Decisions made on exam days are
not used, because a model must not study its own exam.

Writes models/candidate/ and docs/reports/05_retraining.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from momo_fraud.db import read_sql
from momo_fraud.models.metrics import summary
from momo_fraud.models.split import load_dataset
from momo_fraud.models.train import FEATURES, HEADLINE_BUDGET, MODEL_DIR, PARAMS, fit

log = logging.getLogger(__name__)
CANDIDATE = Path("models/candidate")
REPORT = Path("docs/reports/05_retraining.md")
EXAM_START = pd.Timestamp("2026-10-28")
CUTOFF_DAYS = 3  # the days just before the exam set the review and block cut-offs


def add_analyst_labels(df: pd.DataFrame, analyst: pd.DataFrame) -> pd.Series:
    """Known fraud (0/1) with investigators' decisions taking priority over customer reports."""
    known = df["y_known"].astype(int).copy()
    outcome = df["txn_id"].map(analyst.set_index("txn_id")["outcome"])
    known[(outcome == "confirmed_fraud").to_numpy()] = 1
    known[(outcome == "cleared").to_numpy()] = 0
    return known


def is_better(new: dict, current: dict) -> bool:
    """Better means catching at least as much fraud and ranking transactions better overall."""
    return new["recall"] >= current["recall"] and new["pr_auc"] > current["pr_auc"]


def main() -> None:
    p = argparse.ArgumentParser(description="Retrain with investigators' decisions")
    p.add_argument("--promote", action="store_true", help="replace the live model if better")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    df = load_dataset()
    reported = read_sql("select txn_id, reported_ts from raw.fraud_labels")
    reported = df["txn_id"].map(reported.set_index("txn_id")["reported_ts"])
    df["y_known"] = (reported < EXAM_START).astype(int)
    analyst = read_sql("select txn_id, outcome from fraud.labels")
    df["y_known"] = add_analyst_labels(df, analyst)

    study, exam = df[df["event_ts"] < EXAM_START], df[df["event_ts"] >= EXAM_START]
    used = analyst[analyst["txn_id"].isin(study["txn_id"])]["outcome"].value_counts()
    confirmed, cleared = int(used.get("confirmed_fraud", 0)), int(used.get("cleared", 0))
    log.info("%s decisions, used %s confirmed, %s cleared", len(analyst), confirmed, cleared)

    # Cut-offs must come from days the model has not studied, so hold back the last few days
    # first, then train the final model on everything before the exam
    hold = EXAM_START - pd.Timedelta(days=CUTOFF_DAYS)
    early = fit(study[study["event_ts"] < hold], FEATURES, "y_known")
    held = early.predict_proba(study.loc[study["event_ts"] >= hold, FEATURES])[:, 1]
    model = fit(study, FEATURES, "y_known")

    current = xgb.Booster(model_file=MODEL_DIR / "model.json")
    current_info = json.loads((MODEL_DIR / "metadata.json").read_text())
    y, usd = exam["y_true"].to_numpy(), exam["amount_usd"].to_numpy()
    scores = {
        "Current model": current.inplace_predict(exam[current_info["features"]]),
        "New model": model.predict_proba(exam[FEATURES])[:, 1],
    }
    result = {name: summary(s, y, usd).iloc[0].to_dict() for name, s in scores.items()}
    better = is_better(result["New model"], result["Current model"])

    CANDIDATE.mkdir(parents=True, exist_ok=True)
    model.save_model(CANDIDATE / "model.json")
    digest = hashlib.sha256((CANDIDATE / "model.json").read_bytes()).hexdigest()[:8]
    info = {
        "model_version": f"xgb-{date.today():%Y%m%d}-{digest}",
        "features": FEATURES,
        "review_threshold": float(np.quantile(held, 1 - HEADLINE_BUDGET)),
        "block_threshold": float(np.quantile(held, 1 - HEADLINE_BUDGET / 5)),
        "headline_budget": HEADLINE_BUDGET,
        "trained_on": f"before {EXAM_START:%Y-%m-%d}, with {confirmed + cleared} decisions",
        "trees": PARAMS["num_parallel_tree"],
        "test_metrics_at_budget": result["New model"],
        "params": PARAMS,
    }
    (CANDIDATE / "metadata.json").write_text(json.dumps(info, indent=2, default=float))

    if better and a.promote:
        for name in ("model.json", "metadata.json"):
            shutil.copy(CANDIDATE / name, MODEL_DIR / name)
        verdict = "The new model is better and **has replaced** the current one."
    elif better:
        verdict = "The new model is better. It is **not live** yet: run again with `--promote`."
    else:
        verdict = "The new model is **not better**, so the current one stays."

    rows = "\n".join(
        f"| {name} | {r['recall']:.1%} | {r['precision']:.1%} | {r['pr_auc']:.3f} |"
        for name, r in result.items()
    )
    REPORT.write_text(
        f"""# Retraining with investigators' decisions

Generated by `python -m momo_fraud.models.retrain`.

- **Current model:** `{current_info["model_version"]}`. **New model:** `{info["model_version"]}`.
- **Investigators' decisions:** {len(analyst)} saved. {confirmed + cleared} were used
  ({confirmed} confirmed, {cleared} cleared); the rest are on exam days, so they are left out.
- **Exam:** {len(exam):,} transactions from {EXAM_START:%d %B}, including {int(y.sum())} fraud.
  Neither model has studied them.

| Model | Fraud caught | Alerts that were fraud | Quality (PR-AUC) |
| --- | ---: | ---: | ---: |
{rows}

{verdict}

The new model also studied more days than the current one, so any gain is not only from the
decisions.
""",
        encoding="utf-8",
    )
    log.info("%s\n%s", rows, verdict)


if __name__ == "__main__":
    main()
