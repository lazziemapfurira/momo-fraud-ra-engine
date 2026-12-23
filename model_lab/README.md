# Model lab: finding a better fraud model

Run these in order from the project folder. No database is needed.

| Step | Command | What it does |
| --- | --- | --- |
| 0 | `python -m momo_fraud.ingest.simulate` | Create the main month |
| 0 | `python -m momo_fraud.ingest.simulate --seed 2027 --out data/raw/sim_new` | Create a second month with different people |
| 1 | `python model_lab/make_features.py` | Turn transactions into 37 clues |
| 1 | `python model_lab/make_features.py data/raw/sim_new sim_new` | The same for the second month |
| 2 | `python model_lab/find_best_model.py simple` (then `xgboost`, `forest`) | Compare 41 models |
| 3 | `python model_lab/final_test.py` | Test the winner once and save it |

`explore.py` and `train.py` are the first look at the data and the first simple model.

## Choosing the model (14-24 October only)

| Model | Fraud caught | Quality (PR-AUC) |
| --- | ---: | ---: |
| Random forest (scikit-learn) | 95.0% | 0.976 |
| **XGBoost built like a forest** | **94.9%** | **0.969** |
| Best plain XGBoost | 92.5% | 0.962 |
| Best logistic regression | 89.2% | 0.894 |

The scikit-learn forest scored slightly higher, but the engine can only load XGBoost files.

## Final test (0.25% alert budget)

| Test | Rules | First model | New model |
| --- | ---: | ---: | ---: |
| 25-31 October, never used for choosing | 60.7% | 91.3% | **99.3%** |
| Same week in a new month, different people | 59.7% | 94.9% | **98.7%** |

## Two common traps

- **Imbalance:** only about 1 transaction in 540 is fraud, so accuracy is meaningless. We use
  PR-AUC and fraud caught within a fixed number of alerts. Extra weight on fraud helped logistic
  regression but not the forest models, so the final model does not use it.
- **Overfitting:** quality is 0.981 on the days it studied and 0.977 on later days. It also held
  up on a month of new people.

Both months come from the same simulator with the same two kinds of fraud. Expect lower results
with real customers or a new kind of fraud.
