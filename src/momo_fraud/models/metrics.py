"""Metrics that match how a fraud team works: a fixed number of alerts per day (ADR 0001)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

BUDGETS = (0.0025, 0.005, 0.01)


def at_budget(score: np.ndarray, y: np.ndarray, value: np.ndarray, budget: float) -> dict:
    """Alert the top `budget` share of transactions by score and measure what is caught."""
    n = len(score)
    k = max(1, int(round(n * budget)))
    order = np.argsort(-score, kind="stable")[:k]
    alerted = np.zeros(n, dtype=bool)
    alerted[order] = True
    tp = int((alerted & (y == 1)).sum())
    fp = int((alerted & (y == 0)).sum())
    total_fraud = int(y.sum())
    fraud_value = float(value[y == 1].sum())
    return {
        "budget": budget,
        "alerts": k,
        "precision": tp / k,
        "recall": tp / total_fraud if total_fraud else 0.0,
        "fraud_value_caught_usd": float(value[alerted & (y == 1)].sum()),
        "value_recall": float(value[alerted & (y == 1)].sum()) / fraud_value if fraud_value else 0,
        "false_positives_per_1000": 1000 * fp / n,
        "max_possible_precision": min(1.0, total_fraud / k),
    }


def summary(score: np.ndarray, y: np.ndarray, value: np.ndarray) -> pd.DataFrame:
    rows = [at_budget(score, y, value, b) for b in BUDGETS]
    df = pd.DataFrame(rows)
    df["pr_auc"] = average_precision_score(y, score) if y.sum() else np.nan
    df["roc_auc"] = roc_auc_score(y, score) if 0 < y.sum() < len(y) else np.nan
    return df
