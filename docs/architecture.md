# Architecture

```text
                       BATCH: BUILD AND TRAIN
 simulate.py ──> CSV ──> load_raw.py ──> PostgreSQL raw ──> dbt staging/intermediate/marts
                                                   │
                                                   ├─> features/build.py (replays engine.py
                                                   │     in time order + nightly graph.py)
                                                   │        └─> features.txn_features
                                                   └─> models/train.py ─> models/latest/
                                                            (XGBoost, SHAP, MLflow)

                       REAL TIME: SCORE
 payment switch ─> Kafka/Redpanda ─> consumer.py ─┐
 or HTTP client ──────────────> FastAPI /score ───┼─> Scorer (engine + graph + model
 or replay.py (no broker) ────────────────────────┘     + compiled rules + reasons)
                                                              └─> fraud.decisions

                       USE AND MONITOR
 fraud.decisions ─> dbt mart_alerts / mart_alerts_daily ─> Power BI + Streamlit queue
 Streamlit queue ─> fraud.labels (analyst outcomes) ─> next training run
 monitoring/drift.py ─> PSI report;  dbt mart_ra_* ─> revenue assurance page
```

## Components

| Component | Code | Notes |
| --- | --- | --- |
| Simulator | `src/momo_fraud/ingest/simulate.py` | Seeded; answer key in `truth` schema (ADR 0002) |
| Loader | `ingest/load_raw.py`, `db.py` | PostgreSQL COPY |
| Warehouse | `dbt/momo_dbt` | 9 staging, 1 intermediate, 11 marts, 50+ tests |
| Feature engine | `features/engine.py` | Point-in-time, shared by training and serving |
| Graph features | `features/graph.py` | Nightly NetworkX snapshot from previous 7 days |
| Rules | `rules/rules.yaml`, `rules/engine.py` | 8 rules; compiled for online use |
| Model | `models/train.py`, `models/split.py`, `models/metrics.py`, `models/explain.py` | XGBoost, time split, alert-budget metrics, SHAP reasons |
| Scorer | `scoring.py` | Used by API, consumer, replay (ADR 0004) |
| API | `api/main.py`, `api/schemas.py` | FastAPI: /score, /sim-swaps, /model, /health |
| Streaming | `streaming/producer.py`, `consumer.py`, `replay.py` | Redpanda in Docker; replay without broker |
| Revenue assurance | dbt `mart_ra_*`, `sql/revenue_assurance/` | Fee leakage patterns, switch vs ledger |
| BI | dbt `mart_daily_kpis`, `mart_alerts*`; `docs/powerbi_guide.md`; `dashboards/streamlit/app.py` | |
| Monitoring | `monitoring/drift.py` | PSI on features and score (ADR 0003) |

## Database schemas

`raw` (sources) · `staging`, `intermediate`, `marts` (dbt) · `features` · `fraud`
(decisions, labels) · `truth` (evaluation only, never features).
