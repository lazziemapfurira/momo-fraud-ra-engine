# MoMo Fraud & Revenue Assurance Engine

Real-time mobile-money fraud detection and revenue assurance, designed around a Zimbabwean
bank or mobile-money operator: USD and ZiG wallets, agents, USSD, SIM swaps and a fee tariff.
It scores every transaction in milliseconds, sends the riskiest to an investigator queue with
plain-English reasons, and reconciles fees and ledger postings to find revenue leakage.

> **Data:** one month of **synthetic** data (653,211 transactions) from a seeded simulator
> with planted fraud and billing faults (ADR 0002). Results show the method works on those
> patterns; they are not a claim about any real operator.

**Live demo:** https://momo-fraud-engine.streamlit.app/

**Project status (24 December 2026):** [PDF, 3 pages](docs/project_status.pdf)

## Results (test week 25-31 Oct, alert budget 0.25% = 447 alerts)

| Detector | Precision | Fraud cases caught | Fraud value caught | PR-AUC |
| --- | ---: | ---: | ---: | ---: |
| Rules baseline (8 rules) | 37.4% | 60.7% | US$16,519 | 0.41 |
| XGBoost, no graph features | 53.9% | 87.6% | US$23,453 | 0.90 |
| XGBoost + graph features (first model) | 56.2% | 91.3% | US$23,861 | 0.90 |
| **XGBoost forest (current model)** | **61.1%** | **99.3%** | **US$25,080** | **0.98** |

Best possible precision at this budget is about 62% (fraud is 0.15% of test transactions).
On a second simulated month with different customers, the current model caught 98.7% of fraud
cases (first model: 94.9%). How it was chosen and tested: [model_lab](model_lab/README.md).

| Real-time scoring | |
| --- | --- |
| In-process latency | p50 0.56 ms, p95 1.23 ms |
| Through the HTTP API | p50 4.5 ms, p95 8.8 ms (target: < 300 ms) |
| Live decisions on the test week | 45 blocked (all fraud), 295 sent for review, 79% of all alerts were fraud |

| Revenue assurance | |
| --- | --- |
| Ledger breaks (missing, duplicate, amount mismatch) | 642 of 642 planted breaks found |
| Fee leakage | 5,621 under-charged transactions grouped into 2 root causes (tariff slip from 18 Oct; ZiG USSD fee outage 10-12 Oct) |

Full write-ups: [EDA](docs/reports/01_eda.md) · [rules and RA](docs/reports/02_rules_and_ra.md) ·
[model](docs/reports/03_model.md) · [monitoring](docs/reports/04_monitoring.md) ·
[retraining](docs/reports/05_retraining.md) ·
[model card](docs/model_card.md) · [one-pager](docs/one_pager.md)

## Architecture

```text
simulate ─> PostgreSQL raw ─> dbt marts ─> point-in-time features + nightly graph ─> XGBoost
                                                                                    │
payment switch ─> Kafka (Redpanda) ─> consumer ─┐                                   ▼
HTTP client ────────────────> FastAPI /score ───┼─> Scorer (features + model + rules + SHAP)
replay tool (no broker) ────────────────────────┘          └─> fraud.decisions
fraud.decisions ─> dbt alert marts ─> Power BI + Streamlit queue ─> analyst labels ─> retrain
```

Details: [docs/architecture.md](docs/architecture.md). Design decisions: [docs/decisions](docs/decisions).

## Quick start (Windows, PowerShell)

Prerequisites: Python 3.11+, Git, and either Docker Desktop or a local PostgreSQL on port 5433.

```powershell
git clone https://github.com/lazziemapfurira/momo-fraud-ra-engine.git
cd momo-fraud-ra-engine
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev,dbt]"      # add ,tracking,app,stream for MLflow, Streamlit, Kafka
copy .env.example .env

invoke up       # PostgreSQL, Redpanda, MLflow in Docker
invoke all      # simulate -> load -> dbt -> features -> rules -> train -> replay -> monitoring
invoke api      # http://127.0.0.1:8000/docs
invoke app      # Streamlit investigator queue
invoke retrain  # learn from investigators' decisions; add --promote to use a better model
```

Step-by-step explanation of every command: [docs/LEARNING_GUIDE.md](docs/LEARNING_GUIDE.md).

## Repo layout

```text
src/momo_fraud/
  ingest/       simulate.py (synthetic data), load_raw.py, load_paysim.py (optional)
  features/     engine.py (point-in-time), graph.py (nightly), build.py
  rules/        rules.yaml, engine.py
  models/       split.py, train.py, metrics.py, explain.py
  scoring.py    shared real-time scorer
  api/          FastAPI service, schemas, load test
  streaming/    Kafka producer/consumer, broker-free replay
  monitoring/   PSI drift report
  reports/      EDA, rules/RA report, BI export
dbt/momo_dbt/   staging -> intermediate -> marts (incl. revenue assurance and alert marts)
sql/            DDL and standalone revenue assurance queries
dashboards/     Streamlit queue; Power BI (see docs/powerbi_guide.md)
models/latest/  trained model + metadata used by the API
docs/           reports, model card, data dictionary, architecture, ADRs, guides
tests/          unit tests (simulator, features, rules, API, consumer)
```

## Tech

Python · PostgreSQL · dbt · XGBoost · SHAP · NetworkX · FastAPI · Pydantic · Kafka (Redpanda) ·
MLflow · Streamlit · Power BI · pytest · ruff · GitHub Actions

## Author

Lazarus Mapfurira · [GitHub](https://github.com/lazziemapfurira). Built with help from Claude
(AI pair programmer); commits are co-authored.
