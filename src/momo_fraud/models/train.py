"""Phase 3: train the XGBoost fraud model, compare it with the rules, explain it, check fairness.

Writes:
  models/latest/model.json + metadata.json   (used by the API)
  docs/reports/03_model.md, docs/reports/metrics_model.json, figures
  MLflow run (if mlflow is installed): sqlite:///mlflow.db or MLFLOW_TRACKING_URI

Usage:  python -m momo_fraud.models.train
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import shap  # noqa: E402
import xgboost as xgb  # noqa: E402

from momo_fraud.config import get_settings  # noqa: E402
from momo_fraud.features.engine import FEATURE_NAMES  # noqa: E402
from momo_fraud.features.graph import GRAPH_FEATURES  # noqa: E402
from momo_fraud.models.explain import reason_codes  # noqa: E402
from momo_fraud.models.metrics import at_budget, summary  # noqa: E402
from momo_fraud.models.split import load_dataset, split  # noqa: E402
from momo_fraud.rules.engine import evaluate  # noqa: E402

log = logging.getLogger(__name__)
FEATURES = FEATURE_NAMES + GRAPH_FEATURES
HEADLINE_BUDGET = 0.0025
MODEL_DIR = Path("models/latest")
REPORTS = Path("docs/reports")
FIG = REPORTS / "figures"

PARAMS = {
    "n_estimators": 800,
    "learning_rate": 0.05,
    "max_depth": 5,
    "min_child_weight": 2,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "tree_method": "hist",
    "eval_metric": "aucpr",
    "early_stopping_rounds": 60,
    "random_state": 42,
}


def fit(train: pd.DataFrame, valid: pd.DataFrame, features: list[str]) -> xgb.XGBClassifier:
    y_tr = train["y_known_at_cutoff"]  # only fraud confirmed by the training cut-off
    pos, neg = int(y_tr.sum()), int((1 - y_tr).sum())
    model = xgb.XGBClassifier(**PARAMS, scale_pos_weight=float(np.sqrt(neg / max(pos, 1))))
    model.fit(train[features], y_tr, eval_set=[(valid[features], valid["y_true"])], verbose=False)
    return model


def fairness(test: pd.DataFrame, alerted: np.ndarray, column: str) -> pd.DataFrame:
    df = test.assign(alerted=alerted)
    legit = df[df["y_true"] == 0]
    overall_fpr = legit["alerted"].mean()
    g = df.groupby(column).agg(transactions=("txn_id", "size"), alert_rate=("alerted", "mean"))
    g["false_positive_rate"] = legit.groupby(column)["alerted"].mean()
    g["fpr_vs_overall"] = g["false_positive_rate"] / overall_fpr if overall_fpr else np.nan
    return g.reset_index()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    FIG.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    data = load_dataset()
    train, valid, test = split(data)
    log.info(
        "train %s (%s fraud known), valid %s, test %s (%s fraud)",
        f"{len(train):,}",
        int(train["y_known_at_cutoff"].sum()),
        f"{len(valid):,}",
        f"{len(test):,}",
        int(test["y_true"].sum()),
    )
    late = int(train["y_true"].sum() - train["y_known_at_cutoff"].sum())
    log.info("%s training-period frauds were not yet reported at the cut-off", late)

    y, value = test["y_true"].to_numpy(), test["amount_usd"].to_numpy()

    # 1. Rules baseline
    rule_score = evaluate(test)["rule_score"].to_numpy()
    # 2. Model without graph features (ablation)
    m_nograph = fit(train, valid, FEATURE_NAMES)
    s_nograph = m_nograph.predict_proba(test[FEATURE_NAMES])[:, 1]
    # 3. Full model
    model = fit(train, valid, FEATURES)
    score = model.predict_proba(test[FEATURES])[:, 1]
    log.info("best iteration %s", model.best_iteration)

    comparison = {
        "Rules baseline": summary(rule_score, y, value),
        "XGBoost, no graph features": summary(s_nograph, y, value),
        "XGBoost, full": summary(score, y, value),
    }

    # Decision thresholds from validation (never from test)
    v_score = model.predict_proba(valid[FEATURES])[:, 1]
    review_thr = float(np.quantile(v_score, 1 - HEADLINE_BUDGET))
    block_thr = float(np.quantile(v_score, 1 - HEADLINE_BUDGET / 5))

    # Alerts at the headline budget on test
    k = int(round(len(test) * HEADLINE_BUDGET))
    alerted = np.zeros(len(test), dtype=bool)
    alerted[np.argsort(-score, kind="stable")[:k]] = True
    by_scenario = (
        test.assign(alerted=alerted)
        .merge(_scenarios(), on="txn_id", how="inner")
        .groupby("scenario")["alerted"]
        .agg(["size", "sum"])
        .rename(columns={"size": "fraud_txns", "sum": "caught"})
    )
    by_scenario["recall"] = by_scenario["caught"] / by_scenario["fraud_txns"]

    # SHAP explanations
    explainer = shap.TreeExplainer(model)
    sample = test[FEATURES].sample(n=min(20_000, len(test)), random_state=42)
    sv = explainer.shap_values(sample)
    importance = pd.Series(np.abs(sv).mean(axis=0), index=FEATURES).sort_values(ascending=False)
    fig, ax = plt.subplots(figsize=(7, 5))
    importance.head(15)[::-1].plot.barh(ax=ax, color="#4C78A8")
    ax.set_title("Top 15 features by mean |SHAP| (test sample)", loc="left", fontsize=11)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "shap_importance.png", dpi=120)

    alert_rows = test[alerted].head(5)
    alert_sv = explainer.shap_values(alert_rows[FEATURES])
    examples = [
        {
            "txn_id": int(r.txn_id),
            "score": float(s),
            "is_fraud": int(r.y_true),
            "reasons": reason_codes(row_sv, FEATURES),
        }
        for r, s, row_sv in zip(alert_rows.itertuples(), score[alerted][:5], alert_sv, strict=True)
    ]

    fair_prov = fairness(test, alerted, "province")
    fair_chan = fairness(test, alerted, "channel_name")

    # Precision-recall curve figure
    fig, ax = plt.subplots(figsize=(6, 4))
    for name, s in (
        ("Rules", rule_score),
        ("XGBoost, no graph", s_nograph),
        ("XGBoost, full", score),
    ):
        order = np.argsort(-s)
        tp = np.cumsum(y[order])
        prec = tp / np.arange(1, len(s) + 1)
        rec = tp / y.sum()
        cut = int(len(s) * 0.02)
        ax.plot(rec[:cut], prec[:cut], label=name)
    ax.axvline(comparison["XGBoost, full"].iloc[0]["recall"], ls=":", color="grey")
    ax.set_xlabel("Recall (share of fraud cases alerted)")
    ax.set_ylabel("Precision")
    ax.set_title("Precision vs recall, top 2% of test transactions", loc="left", fontsize=11)
    ax.legend()
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "precision_recall.png", dpi=120)

    # Save model + metadata for the API
    model.save_model(MODEL_DIR / "model.json")
    digest = hashlib.sha256((MODEL_DIR / "model.json").read_bytes()).hexdigest()[:8]
    version = f"xgb-{datetime.now():%Y%m%d}-{digest}"
    headline = at_budget(score, y, value, HEADLINE_BUDGET)
    meta = {
        "model_version": version,
        "features": FEATURES,
        "review_threshold": review_thr,
        "block_threshold": block_thr,
        "headline_budget": HEADLINE_BUDGET,
        "trained_on": "2026-10-01 to 2026-10-19 (labels known by 2026-10-20)",
        "best_iteration": int(model.best_iteration),
        "test_metrics_at_budget": headline,
        "params": {k_: v for k_, v in PARAMS.items()},
    }
    (MODEL_DIR / "metadata.json").write_text(json.dumps(meta, indent=2, default=float))

    metrics = {name: df.to_dict(orient="records") for name, df in comparison.items()} | {
        "by_scenario": by_scenario.reset_index().to_dict(orient="records"),
        "examples": examples,
        "late_labels_in_training": late,
        "model_version": version,
    }
    (REPORTS / "metrics_model.json").write_text(json.dumps(metrics, indent=2, default=float))
    _write_report(comparison, by_scenario, importance, examples, fair_prov, fair_chan, meta, late)
    _log_mlflow(meta, comparison, importance)
    log.info(
        "model %s: precision %.1f%%, recall %.1f%% at %.2f%% budget",
        version,
        100 * headline["precision"],
        100 * headline["recall"],
        100 * HEADLINE_BUDGET,
    )


def _scenarios() -> pd.DataFrame:
    from momo_fraud.db import read_sql

    return read_sql("select txn_id, scenario from truth.fraud")


def _log_mlflow(meta, comparison, importance) -> None:
    try:
        import mlflow
    except ImportError:
        log.info("mlflow not installed: skipping experiment tracking")
        return
    try:
        _mlflow_run(mlflow, meta, comparison, importance)
    except Exception as exc:  # tracking must never break training
        log.warning("MLflow logging skipped: %s", str(exc).splitlines()[0])


def _mlflow_run(mlflow, meta, comparison, importance) -> None:
    # Local default: a SQLite file. With Docker running, set MLFLOW_TRACKING_URI=http://localhost:5000
    mlflow.set_tracking_uri(get_settings().mlflow_tracking_uri)
    mlflow.set_experiment("momo-fraud")
    with mlflow.start_run(run_name=meta["model_version"]):
        mlflow.log_params({k: v for k, v in meta["params"].items()})
        for name, df in comparison.items():
            tag = name.split(",")[-1].strip().replace(" ", "_").lower()
            first = df.iloc[0]
            mlflow.log_metric(f"{tag}_precision_at_budget", float(first["precision"]))
            mlflow.log_metric(f"{tag}_recall_at_budget", float(first["recall"]))
            mlflow.log_metric(f"{tag}_pr_auc", float(first["pr_auc"]))
        mlflow.log_artifact(str(MODEL_DIR / "model.json"))
        mlflow.log_artifact(str(MODEL_DIR / "metadata.json"))
        mlflow.log_dict(importance.round(5).to_dict(), "shap_importance.json")
    log.info("logged run to MLflow")


def _fmt_table(df: pd.DataFrame, pct_cols=(), money_cols=(), ratio_cols=()) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for row in df.itertuples(index=False):
        cells = []
        for c, v in zip(cols, row, strict=True):
            if c in pct_cols:
                cells.append(
                    f"{v:.2%}" if c in ("alert_rate", "false_positive_rate") else f"{v:.1%}"
                )
            elif c in money_cols:
                cells.append(f"US${v:,.0f}")
            elif c in ratio_cols:
                cells.append(f"{v:.2f}")
            elif isinstance(v, float):
                cells.append(f"{v:,.3f}")
            else:
                cells.append(f"{v:,}" if isinstance(v, int) else str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _write_report(comparison, by_scenario, importance, examples, fair_prov, fair_chan, meta, late):
    rows = []
    for name, df in comparison.items():
        for r in df.itertuples():
            rows.append(
                {
                    "detector": name,
                    "budget": f"{r.budget:.2%}",
                    "alerts": r.alerts,
                    "precision": r.precision,
                    "recall": r.recall,
                    "value caught": r.fraud_value_caught_usd,
                    "PR-AUC": r.pr_auc,
                }
            )
    comp = pd.DataFrame(rows)
    head = comp[comp["budget"] == "0.25%"]
    ex_lines = []
    for e in examples:
        reasons = "; ".join(r["reason"] for r in e["reasons"])
        ex_lines.append(
            f"| {e['txn_id']} | {e['score']:.3f} | {'yes' if e['is_fraud'] else 'no'} | {reasons} |"
        )
    md = f"""# Phase 3: fraud model

Generated by `python -m momo_fraud.models.train`. Model version `{meta["model_version"]}`.

## Set-up

- **Split by time:** train 1-19 Oct, validation 20-24 Oct, test 25-31 Oct.
- **Realistic labels:** training uses only fraud confirmed by 20 Oct; {late} training-period
  frauds were reported later and therefore looked legitimate to the model.
- **Features:** {len(FEATURE_NAMES)} streaming features from the point-in-time engine plus
  {len(GRAPH_FEATURES)} graph features from nightly snapshots.
- **Model:** XGBoost, class weight sqrt(negatives/positives), early stopping on validation PR-AUC
  (best iteration {meta["best_iteration"]}).
- **Thresholds** for the API come from validation scores: review = top 0.25%, block = top 0.05%.

## Headline: 0.25% alert budget on the test week

{
        _fmt_table(
            head.drop(columns="budget"),
            pct_cols=("precision", "recall"),
            money_cols=("value caught",),
        )
    }

The full comparison at 0.25%, 0.5% and 1% budgets:

{_fmt_table(comp, pct_cols=("precision", "recall"), money_cols=("value caught",))}

![precision recall](figures/precision_recall.png)

## What the model catches, by fraud scenario (0.25% budget)

{_fmt_table(by_scenario.reset_index(), pct_cols=("recall",))}

## Why it alerts: SHAP

![shap](figures/shap_importance.png)

Top five features by mean |SHAP|: {", ".join(f"`{f}`" for f in importance.head(5).index)}.

Example alerts with reason codes (what an investigator would see):

| txn_id | score | actually fraud | top reasons |
| --- | ---: | --- | --- |
{chr(10).join(ex_lines)}

## Fairness check (0.25% budget)

False-positive rate per group compared with the overall false-positive rate. A ratio far above 1
means legitimate customers in that group are flagged more often.

By channel:

{
        _fmt_table(
            fair_chan,
            pct_cols=("alert_rate", "false_positive_rate"),
            ratio_cols=("fpr_vs_overall",),
        )
    }

By province:

{
        _fmt_table(
            fair_prov,
            pct_cols=("alert_rate", "false_positive_rate"),
            ratio_cols=("fpr_vs_overall",),
        )
    }

## Caveats

- Synthetic data: the model learned the simulator's scenarios. Real fraud adapts, so the
  numbers show the method works, not what accuracy an operator would get.
- Labels here are clean. Real labels are noisy and biased towards cases investigators chose
  to check.
- Province and channel differences in false-positive rates partly reflect where the simulator
  placed mules (Harare, Bulawayo, Midlands); with real data this needs a proper review.
"""
    (REPORTS / "03_model.md").write_text(md, encoding="utf-8")


if __name__ == "__main__":
    main()
