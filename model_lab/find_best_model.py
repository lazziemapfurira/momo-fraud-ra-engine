"""Step 2: compare models and settings. The last week (25-31 October) is never used here.

python model_lab/find_best_model.py simple      logistic regression and random forest
python model_lab/find_best_model.py xgboost     XGBoost with many settings
python model_lab/find_best_model.py forest      XGBoost built like a random forest

Each model sits two exams, always on days after the ones it studied:
    exam 1: study 1-13 October, check on 14-19 October
    exam 2: study 1-19 October, check on 20-24 October
Results are saved in model_lab/results_*.csv
"""

import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from momo_fraud.features.engine import FEATURE_NAMES
from momo_fraud.features.graph import GRAPH_FEATURES

CLUES = FEATURE_NAMES + GRAPH_FEATURES
EXAMS = [("2026-10-14", "2026-10-20"), ("2026-10-20", "2026-10-25")]


def exam_data(data):
    for start, end in EXAMS:
        study = data[data["event_ts"] < start]
        check = data[(data["event_ts"] >= start) & (data["event_ts"] < end)]
        # As in real life, we only know about fraud that was reported before training day
        known = (study["reported_ts"] < start).astype(int)
        yield study[CLUES], known, study["is_fraud"], check[CLUES], check["is_fraud"].to_numpy()


def caught(score, answer, share=0.0025):
    """Share of fraud caught when we may only alert the top 0.25% of transactions."""
    top = np.argsort(-score, kind="stable")[: round(len(score) * share)]
    return answer[top].sum() / answer.sum()


def xgb(imbalance, **settings):
    """imbalance: how much extra attention rare fraud gets. none, sqrt or full."""

    def make(known):
        ratio = (known == 0).sum() / known.sum()
        weight = {"none": 1.0, "sqrt": ratio**0.5, "full": ratio}[imbalance]
        return XGBClassifier(
            scale_pos_weight=weight, tree_method="hist", random_state=42, n_jobs=2, **settings
        )

    return make


def simple_models():
    for w in (None, "balanced"):
        yield (
            f"logistic, imbalance={w}",
            lambda known, w=w: make_pipeline(
                StandardScaler(), LogisticRegression(class_weight=w, max_iter=1000)
            ),
        )
        yield (
            f"random forest, imbalance={w}",
            lambda known, w=w: RandomForestClassifier(
                200, min_samples_leaf=5, max_samples=0.5, class_weight=w, random_state=42, n_jobs=2
            ),
        )


def xgboost_models(how_many=24):
    base = dict(n_estimators=150, learning_rate=0.05, max_depth=5, min_child_weight=2,
                subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0)  # fmt: skip
    for imbalance in ("none", "sqrt", "full"):
        yield f"xgboost base, imbalance={imbalance}", xgb(imbalance, **base)
    pick = np.random.default_rng(42)
    options = dict(
        n_estimators=[100, 200, 300, 500], learning_rate=[0.02, 0.03, 0.05, 0.1],
        max_depth=[2, 3, 4, 5, 6], min_child_weight=[1, 2, 5, 10, 20],
        subsample=[0.6, 0.8, 1.0], colsample_bytree=[0.4, 0.6, 0.8],
        reg_lambda=[1.0, 5.0, 20.0],
    )  # fmt: skip
    for _ in range(how_many):
        s = {k: pick.choice(v).item() for k, v in options.items()}
        imbalance = str(pick.choice(["none", "sqrt", "full"]))
        yield f"xgboost {s}, imbalance={imbalance}", xgb(imbalance, **s)


def forest_models():
    """Random forest beat plain XGBoost, so try its main trick inside XGBoost: every split in
    every tree may only look at a few random clues, so no single clue takes over."""
    for depth in (8, 14):
        for few in (0.15, 0.3):
            forest = dict(n_estimators=1, num_parallel_tree=200, learning_rate=1.0, base_score=0.5,
                          max_depth=depth, min_child_weight=1, subsample=0.5,
                          colsample_bynode=few, reg_lambda=0.1)  # fmt: skip
            yield f"xgboost forest depth={depth}, clues={few}", xgb("none", **forest)
    for imbalance in ("none", "sqrt"):
        for trees, rate, depth in ((300, 0.03, 6), (300, 0.05, 4), (500, 0.02, 8)):
            mixed = dict(n_estimators=trees, learning_rate=rate, max_depth=depth,
                         min_child_weight=1, subsample=0.6, colsample_bynode=0.15,
                         reg_lambda=1.0)  # fmt: skip
            name = f"xgboost mixed trees={trees}, rate={rate}, depth={depth}"
            yield f"{name}, imbalance={imbalance}", xgb(imbalance, **mixed)


def main():
    group = sys.argv[1] if len(sys.argv) > 1 else "xgboost"
    data = pd.read_pickle("data/processed/lab_sim.pkl")
    data = data[data["event_ts"] < "2026-10-25"]
    exams = list(exam_data(data))
    rows = []
    groups = {"simple": simple_models, "xgboost": xgboost_models, "forest": forest_models}
    for name, make in groups[group]():
        t, quality, share, study_quality = time.time(), [], [], []
        for x, known, truth, x_check, answer in exams:
            model = make(known).fit(x, known)
            score = model.predict_proba(x_check)[:, 1]
            quality.append(average_precision_score(answer, score))
            share.append(caught(score, answer))
            study_quality.append(average_precision_score(truth, model.predict_proba(x)[:, 1]))
        rows.append(
            {
                "model": name,
                "quality": np.mean(quality),
                "exam_1": quality[0],
                "exam_2": quality[1],
                "caught": np.mean(share),
                "overfit_gap": np.mean(study_quality) - np.mean(quality),
            }
        )
        r = rows[-1]
        print(f"{r['quality']:.3f} caught {r['caught']:.1%} gap {r['overfit_gap']:+.3f} "
              f"{time.time() - t:.0f}s  {name}", flush=True)  # fmt: skip
        pd.DataFrame(rows).sort_values("quality", ascending=False).to_csv(
            f"model_lab/results_{group}.csv", index=False
        )


if __name__ == "__main__":
    main()
