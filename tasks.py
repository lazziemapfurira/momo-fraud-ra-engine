"""Project tasks (a Windows-friendly alternative to make). Run  invoke --list  to see them all.

Full pipeline, in order (see docs/LEARNING_GUIDE.md):
    invoke up            start Docker services (or use your own PostgreSQL on port 5433)
    invoke simulate      generate data/raw/sim/*.csv
    invoke load          load into PostgreSQL (raw and truth schemas)
    invoke dbt           build and test the warehouse
    invoke eda           Phase 1 report
    invoke features      build point-in-time and graph features
    invoke rules-report  Phase 2 report (rules baseline + revenue assurance)
    invoke train         Phase 3 model, SHAP, fairness, MLflow
    invoke replay        Phase 4: score the test week into fraud.decisions
    invoke dbt           rebuild marts that read fraud.decisions
    invoke drift         Phase 6 monitoring report
    invoke app           Streamlit investigator queue
Or simply:  invoke all
"""

from invoke import task

PY = "python -m momo_fraud"


def _run(c, cmd):
    c.run(cmd, pty=False)


@task
def up(c):
    """Start PostgreSQL, Redpanda and MLflow in Docker."""
    _run(c, "docker compose up -d")
    _run(c, "docker compose ps")


@task
def down(c):
    """Stop Docker services (data volumes are kept)."""
    _run(c, "docker compose down")


@task(name="init-db")
def init_db(c):
    """Create schemas and tables in PostgreSQL (safe to rerun)."""
    _run(c, 'python -c "from momo_fraud.db import init_db; init_db()"')


@task
def simulate(c, subscribers=20000):
    """Generate the synthetic month (use --subscribers 2000 for a quick small run)."""
    _run(c, f"{PY}.ingest.simulate --subscribers {subscribers}")


@task
def load(c):
    """Load data/raw/sim into the raw and truth schemas."""
    _run(c, f"{PY}.ingest.load_raw")


@task
def dbt(c):
    """Build and test all dbt models."""
    with c.cd("dbt/momo_dbt"):
        _run(c, "dbt build --profiles-dir .")


@task
def eda(c):
    """Phase 1 EDA report."""
    _run(c, f"{PY}.reports.eda")


@task
def features(c):
    """Build streaming and graph features."""
    _run(c, f"{PY}.features.build")


@task(name="rules-report")
def rules_report(c):
    """Phase 2 report: rules baseline and revenue assurance."""
    _run(c, f"{PY}.reports.rules_ra")


@task
def train(c):
    """Phase 3: train, explain and evaluate the model."""
    _run(c, f"{PY}.models.train")


@task
def retrain(c, promote=False):
    """Learn from investigators' decisions; --promote replaces the model only if it is better."""
    _run(c, f"{PY}.models.retrain" + (" --promote" if promote else ""))


@task
def replay(c, start="2026-10-25", end="2026-11-01"):
    """Phase 4: replay transactions through the real-time scorer."""
    _run(c, f"{PY}.streaming.replay --start {start} --end {end}")


@task
def drift(c):
    """Phase 6: drift and live-performance report."""
    _run(c, f"{PY}.monitoring.drift")


@task(name="export-bi")
def export_bi(c):
    """Export dashboard marts to data/bi/*.csv for Power BI."""
    _run(c, f"{PY}.reports.export_bi")


@task
def api(c):
    """Run the scoring API on http://127.0.0.1:8000 (docs at /docs)."""
    _run(c, "uvicorn momo_fraud.api.main:app --reload")


@task
def bench(c, n=2000):
    """Load-test the running API."""
    _run(c, f"{PY}.api.bench --n {n}")


@task
def app(c):
    """Run the Streamlit investigator queue."""
    _run(c, "streamlit run dashboards/streamlit/app.py")


@task
def lint(c):
    _run(c, "ruff check .")


@task
def test(c):
    _run(c, "pytest")


@task(name="all")
def run_all(c):
    """Run the whole pipeline from simulation to monitoring."""
    for t in (simulate, load, dbt, eda, features, rules_report, train, replay, dbt, drift):
        t(c)
