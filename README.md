# MoMo Fraud & Revenue Assurance Engine

Real-time mobile-money fraud detection and revenue assurance, designed for a Zimbabwean bank or
mobile-money operator. It scores every transaction, sends the riskiest to an investigator queue
with reasons, and reconciles fees and balances to find revenue leakage.

> **Status:** Phase 0 (setup). Results will appear here as each phase closes.
> **Data:** synthetic only (PaySim plus a generated Zimbabwe layer). Results demonstrate the
> method, not real-world accuracy.

## Results (to be filled in)

| Metric (0.5% alert budget) | Rules baseline | Model |
| --- | --- | --- |
| Precision | | |
| Fraud value caught | | |
| False positives per 1,000 txns | | |
| API latency p95 | n/a | |

## Architecture

Batch path: PaySim + synthetic layer → PostgreSQL → dbt marts → XGBoost + SHAP → MLflow registry.
Real-time path: Redpanda (Kafka API) replay → consumer → FastAPI `/score` → `fraud.decisions`
→ Power BI dashboards and Streamlit investigator queue. Evidently monitors drift.
See `docs/architecture.md` (Phase 6).

## Quick start (Windows, PowerShell)

Prerequisites: Python 3.11+, Git, Docker Desktop with WSL2.

```powershell
git clone https://github.com/<you>/momo-fraud-ra-engine.git
cd momo-fraud-ra-engine
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
copy .env.example .env
pre-commit install

invoke up          # Postgres on localhost:5433, Redpanda on 19092, MLflow on 5000
invoke test        # unit tests
invoke api         # http://127.0.0.1:8000/health
```

Load data (Phase 1): download PaySim from
[Kaggle](https://www.kaggle.com/datasets/ealaxi/paysim1), save it as `data/raw/paysim.csv`, then:

```powershell
invoke load            # 10% stratified sample (SAMPLE_FRAC in .env)
invoke load --frac 1.0 # full dataset
```

## Repo layout

```text
src/momo_fraud/   ingest, rules, features, models, ra, api, streaming, monitoring
sql/              DDL and revenue assurance queries
dbt/momo_dbt/     staging -> intermediate -> marts, with tests
dashboards/       Power BI (.pbix + screenshots) and Streamlit queue
docs/             architecture, data dictionary, model card, decisions (ADRs), one-pager
tests/            unit and integration tests
```

## Data caveats

- PaySim fraud occurs only in TRANSFER and CASH_OUT transactions.
- PaySim balance columns are inconsistent and leak the label; models are reported with and
  without them.
- `is_flagged_fraud` is the simulator's own rule and is used only as a baseline.
- All Zimbabwe fields (agents, devices, SIM swaps, ZiG/US$, fees) are generated; see
  `docs/data_dictionary.md`.

## Roadmap

| Phase | Focus | Gate |
| --- | --- | --- |
| 0 | Setup | Services start; CI green |
| 1 | Data and warehouse | dbt tests pass; EDA written up |
| 2 | Rules and revenue assurance | Baseline metrics + leakage report |
| 3 | ML and graph features | Beats rules at 0.5% alert budget |
| 4 | Real-time scoring | p95 < 300 ms under load |
| 5 | BI and case queue | Dashboards demoed |
| 6 | Monitor, document, ship | Fresh clone runs end to end |

## Author

Lazarus Mapfurira · [GitHub](https://github.com/lazziemapfurira)
