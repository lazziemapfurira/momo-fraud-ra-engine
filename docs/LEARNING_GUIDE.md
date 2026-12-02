# Learning guide: run and understand the project step by step

Do one step per sitting. Run the command, then answer the "check yourself" question before
moving on. Every step reads from the previous one, so the order matters.

The longer study guide (concepts, decisions and interview practice) is the shared Claude doc
"MoMo Fraud Engine: Build Log and Study Guide".

## Step 0. Get the code and a Python environment

```powershell
cd "$HOME\Desktop\Projects"
git clone https://github.com/lazziemapfurira/momo-fraud-ra-engine.git momo-fraud-ra-engine-v1
cd momo-fraud-ra-engine-v1
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev,dbt]"
copy .env.example .env
pytest
```

You should see about 24 tests pass. **Low on data?** Start with `pip install -e ".[dev]"`
(core libraries only) and add `dbt` later.

## Step 1. A database

Either `invoke up` (Docker Desktop) or use a PostgreSQL you already have:
create a database `momo` and a user `momo`, and put its port in `.env` (`POSTGRES_PORT`).
Then `invoke init-db` creates the schemas.

**Check yourself:** what are the six schemas and which one must never feed a model? (`truth`)

## Step 2. Simulate the data: `invoke simulate`

Read `src/momo_fraud/ingest/simulate.py` top to bottom. Find where SIM-swap takeovers are
planted (`fraud_events`) and where the tariff fault is planted (`charged_fee`).

**Check yourself:** why is `fraud_labels.reported_ts` later than the transaction?

## Step 3. Load it: `invoke load`

`load_raw.py` uses PostgreSQL `COPY`, which is far faster than inserting rows one by one.

## Step 4. Build the warehouse: `invoke dbt`

Open `dbt/momo_dbt/models`. Staging renames, intermediate joins and calculates, marts are
what people query. The test `assert_balance_roll_forward.sql` once caught a simulator bug
(customers sending money to themselves).

**Check yourself:** in `int_transactions_enriched.sql`, how is the expected fee found?

## Step 5. Explore: `invoke eda`, then read `docs/reports/01_eda.md`

## Step 6. Features: `invoke features`

The most important file in the project: `src/momo_fraud/features/engine.py`. For each
transaction it first computes features from the past, then updates its memory. That is what
"point-in-time" means, and it is why the same class can run live in the API.

**Check yourself:** why would computing "number of transactions today" with a simple
`GROUP BY day` leak the future into training?

## Step 7. Rules and revenue assurance: `invoke rules-report`

Read `rules.yaml`, then `docs/reports/02_rules_and_ra.md`. Run the two queries in
`sql/revenue_assurance/` yourself in pgAdmin.

## Step 8. Train: `invoke train`

Read `models/split.py` (time split, late labels) and `models/metrics.py` (alert budget).
Then `docs/reports/03_model.md` and `docs/model_card.md`.

**Check yourself:** why do we never pick the threshold on the test week?

## Step 9. Real time

1. `invoke replay`: scores the test week into `fraud.decisions` without Kafka.
2. `invoke dbt` again: builds `mart_alerts` and `mart_alerts_daily` from the decisions.
3. `invoke api`, open http://127.0.0.1:8000/docs, try `POST /score`.
4. With Docker: `pip install -e ".[stream]"`, then in two terminals
   `python -m momo_fraud.streaming.consumer` and
   `python -m momo_fraud.streaming.producer --limit 5000`.

## Step 10. Investigator queue: `pip install -e ".[app]"`, then `invoke app`

Confirm or clear a few alerts and look at `fraud.labels` in pgAdmin.

## Step 11. Power BI

Follow `docs/powerbi_guide.md`. Save screenshots into `dashboards/powerbi/` and the README.

## Step 12. Monitoring: `invoke drift`, read `docs/reports/04_monitoring.md`

## Step 13. Make it yours

Small changes that teach the most:
- Add a rule to `rules.yaml` and rerun `invoke rules-report`. Did precision go up or down?
- Change `HEADLINE_BUDGET` in `train.py` to 0.5% and retrain. What happens to precision?
- Tag a release: `git tag v1.0 -m "First complete version"` then `git push --tags`.
