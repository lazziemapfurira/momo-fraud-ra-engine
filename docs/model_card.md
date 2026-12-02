# Model card (complete in Phase 3)

- **Model:** XGBoost classifier, version tracked in MLflow
- **Intended use:** rank mobile-money transactions for analyst review within a fixed alert budget
- **Not intended for:** automatic account blocking or credit decisions
- **Training data:** PaySim (synthetic) + Zimbabwe synthetic layer; time-based split
- **Metrics at 0.5% alert budget:** precision ___, fraud value caught ___, vs rules baseline ___
- **With vs without balance features:** ___ / ___
- **Fairness checks (province, channel):** ___
- **Known limitations:** synthetic data; fraud only in two transaction types; labels are clean,
  unlike real investigations
- **Monitoring:** Evidently drift report weekly; retrain trigger ___
