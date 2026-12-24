# Model card: MoMo fraud scorer

| | |
| --- | --- |
| Model | XGBoost classifier (`models/latest/model.json`), version in `metadata.json` |
| Trained | `python -m momo_fraud.models.train`: XGBoost built like a random forest (200 trees, depth 8) |
| Inputs | 32 point-in-time features + 5 nightly graph features (`features/engine.py`, `features/graph.py`) |
| Output | Fraud score 0-1, decision (allow / review / block) and top three reason codes |

## Intended use

Rank mobile-money transactions so a fraud team reviews the riskiest first, within a fixed
daily alert budget (ADR 0001). **Review** means an analyst looks at it; **block** (top 0.05%
by validation score) means the transaction is held until the customer is contacted.

**Not intended for:** closing accounts or reporting customers to authorities without human
review, credit decisions, or any use on real customer data without re-training and a
governance review.

## Training data

Synthetic month from `simulate.py` (see `docs/data_dictionary.md`). Split by time:
train 1-19 Oct (only fraud confirmed by 20 Oct counts as fraud), validation 20-24 Oct,
test 25-31 Oct.

## Performance (test week, 0.25% alert budget, 447 alerts)

| Detector | Precision | Recall (cases) | Fraud value caught | PR-AUC |
| --- | ---: | ---: | ---: | ---: |
| Rules baseline | 37.4% | 60.7% | US$16,519 | 0.41 |
| XGBoost without graph features | 53.9% | 87.6% | US$23,453 | 0.90 |
| XGBoost, first full model | 56.2% | 91.3% | US$23,861 | 0.90 |
| **XGBoost forest (current)** | **61.1%** | **99.3%** | **US$25,080** | **0.98** |

The best possible precision at this budget is about 62% (fraud is 0.15% of test
transactions). On a second simulated month with different customers, the current model caught
98.7% of fraud cases with 52.5% precision (best possible there: about 53%).

## Explainability

SHAP TreeExplainer. For the first model, the most important features are the share of the balance being moved,
whether the receiver shares handsets with other accounts, and how new the sender and receiver
accounts are. Each alert carries plain-English reasons (`models/explain.py`).

## Fairness

At the 0.25% budget, legitimate customers in **Bulawayo (5.3x)** and **Harare (2.3x)** are
flagged more often than average, because the simulator places mule rings in those cities and
some features describe neighbourhood-level patterns (receivers who share handsets). The new model did not fix this: the first
model's figures were 5.3x and 2.7x.

With real data this would need action: check whether flags concentrate on particular
customer groups, consider province-blind features, and track false-positive rates by
province on the monitoring dashboard.

## Limitations

- **Synthetic data:** the model learned the simulator's two fraud scenarios. Real fraudsters
  adapt, so expect lower performance and plan regular retraining.
- **Clean labels:** real labels are noisy, late and biased towards cases investigators chose
  to check.
- **Graph features are daily:** a brand-new mule ring is invisible to graph features until
  the next nightly snapshot; streaming features (`device_n_accounts`) partly cover the gap.

## Monitoring

`python -m momo_fraud.monitoring.drift` compares feature and score distributions between
training and recent weeks (population stability index). Retrain when PSI > 0.25 on key
features, or when weekly precision at budget falls below the rules baseline.
