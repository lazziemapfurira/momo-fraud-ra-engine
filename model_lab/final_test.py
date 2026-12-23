"""Step 3: train the winner, give it one final exam, and save it.

python model_lab/final_test.py

The winner is the best model in find_best_model.py that the engine can load (XGBoost files
only; scikit-learn's random forest scored slightly higher but cannot be loaded). The final exam is:
    A: 25-31 October, which was never used to choose the model
    B: the same week in a completely new simulated month, with different people
The rules and the engine's old model sit the same exams, for a fair comparison.
"""

import hashlib
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from find_best_model import CLUES, exam_data, forest_models, xgboost_models
from sklearn.metrics import average_precision_score

from momo_fraud.models.metrics import at_budget
from momo_fraud.rules.engine import evaluate

BUDGET = 0.0025  # alert the riskiest 0.25% of transactions
SAVE_TO = Path("model_lab/models")
OLD = Path("model_lab/old_model")  # a copy of the engine's first model

results = pd.concat(pd.read_csv(f) for f in Path("model_lab").glob("results_*.csv"))
results = results[results["model"].str.startswith("xgboost")]
winner = results.sort_values("quality", ascending=False).iloc[0]
print("Winner:", winner["model"])
make = dict([*forest_models(), *xgboost_models()])[winner["model"]]

# Train on 1-19 October, then choose the review and block cut-offs on 20-24 October
data = pd.read_pickle("data/processed/lab_sim.pkl")
x, known, truth, x_check, answer = list(exam_data(data))[1]
model = make(known).fit(x, known)
check_score = model.predict_proba(x_check)[:, 1]
review = float(np.quantile(check_score, 1 - BUDGET))
block = float(np.quantile(check_score, 1 - BUDGET / 5))

old = xgb.Booster(model_file=OLD / "model.json")
new_month = pd.read_pickle("data/processed/lab_sim_new.pkl")
exams = {"A: last week": data, "B: new month": new_month}
rows, scores = [], {}
for exam, month in exams.items():
    test = month[month["event_ts"] >= "2026-10-25"]
    y, usd = test["is_fraud"].to_numpy(), test["amount_usd"].to_numpy()
    scores[exam] = {
        "rules": evaluate(test)["rule_score"].to_numpy(),
        "old model": old.inplace_predict(test[CLUES], iteration_range=(0, 89)),
        "new model": model.predict_proba(test[CLUES])[:, 1],
    }
    for name, s in scores[exam].items():
        r = at_budget(s, y, usd, BUDGET)
        rows.append(
            {
                "exam": exam,
                "model": name,
                "fraud": int(y.sum()),
                "alerts": r["alerts"],
                "real_fraud_in_alerts": round(r["precision"], 3),
                "fraud_caught": round(r["recall"], 3),
                "money_caught": round(r["value_recall"], 3),
                "quality": round(average_precision_score(y, s), 3),
            }
        )
final = pd.DataFrame(rows)
print(final.to_string(index=False))
final.to_csv("model_lab/final_results.csv", index=False)

study_quality = average_precision_score(truth, model.predict_proba(x)[:, 1])
print(f"\nOverfitting check, quality: study days {study_quality:.3f}, "
      f"check days {average_precision_score(answer, check_score):.3f}")  # fmt: skip

# Is new really better than old, or just lucky? Redo the exam 1,000 times with reshuffled rows
rng = np.random.default_rng(0)
for exam, month in exams.items():
    y = month.loc[month["event_ts"] >= "2026-10-25", "is_fraud"].to_numpy()
    a, b = scores[exam]["new model"], scores[exam]["old model"]
    # Only high scores can become alerts, so resample those and all fraud (fast, same result)
    keep = np.flatnonzero((y == 1) | (a >= np.quantile(a, 0.98)) | (b >= np.quantile(b, 0.98)))
    k = round(len(y) * BUDGET)
    diffs = []
    for _ in range(1000):
        i = rng.choice(keep, len(keep))
        hit = [y[i][np.argsort(-s[i], kind="stable")[:k]].sum() / y[i].sum() for s in (a, b)]
        diffs.append(hit[0] - hit[1])
    lo, hi = np.quantile(diffs, [0.025, 0.975])
    print(f"{exam}: new minus old fraud caught, likely between {lo:+.1%} and {hi:+.1%}")

SAVE_TO.mkdir(exist_ok=True)
model.get_booster().save_model(SAVE_TO / "model.json")
code = hashlib.sha256((SAVE_TO / "model.json").read_bytes()).hexdigest()[:8]
test_a = data[data["event_ts"] >= "2026-10-25"]
info = {
    "model_version": f"xgb-lab-{date.today():%Y%m%d}-{code}",
    "features": CLUES,
    "review_threshold": review,
    "block_threshold": block,
    "headline_budget": BUDGET,
    "trained_on": "2026-10-01 to 2026-10-19 (labels known by 2026-10-20)",
    "best_iteration": model.get_booster().num_boosted_rounds() - 1,
    "test_metrics_at_budget": at_budget(
        scores["A: last week"]["new model"],
        test_a["is_fraud"].to_numpy(),
        test_a["amount_usd"].to_numpy(),
        BUDGET,
    ),
    "params": {k: v for k, v in model.get_params().items() if v is not None and k != "missing"},
}
(SAVE_TO / "metadata.json").write_text(json.dumps(info, indent=2, default=float))
print("\nSaved", SAVE_TO / "model.json", info["model_version"])
