"""Project tasks (a Windows-friendly alternative to make). Run  invoke --list  to see them all.

Typical end-to-end run:
    invoke up            # start Docker services (or use your own PostgreSQL on port 5433)
    invoke simulate      # generate data/raw/sim/*.csv
    invoke load          # load into PostgreSQL raw schema
    invoke dbt           # build and test the warehouse
    invoke eda           # write docs/reports/01_eda.md
"""

from invoke import task

PY = "python -m momo_fraud"


@task
def up(c):
    """Start PostgreSQL, Redpanda and MLflow in Docker."""
    c.run("docker compose up -d", pty=False)
    c.run("docker compose ps", pty=False)


@task
def down(c):
    """Stop Docker services (data volumes are kept)."""
    c.run("docker compose down", pty=False)


@task(name="init-db")
def init_db(c):
    """Create schemas and tables in PostgreSQL (safe to rerun)."""
    c.run('python -c "from momo_fraud.db import init_db; init_db()"', pty=False)


@task
def simulate(c, subscribers=20000):
    """Generate the synthetic month (use --subscribers 2000 for a quick small run)."""
    c.run(f"{PY}.ingest.simulate --subscribers {subscribers}", pty=False)


@task
def load(c):
    """Load data/raw/sim into the raw and truth schemas."""
    c.run(f"{PY}.ingest.load_raw", pty=False)


@task
def dbt(c):
    """Build and test all dbt models."""
    with c.cd("dbt/momo_dbt"):
        c.run("dbt build --profiles-dir .", pty=False)


@task
def eda(c):
    """Write the Phase 1 EDA report."""
    c.run(f"{PY}.reports.eda", pty=False)


@task
def lint(c):
    c.run("ruff check .", pty=False)


@task
def test(c):
    c.run("pytest", pty=False)


@task
def api(c):
    """Run the scoring API with auto-reload on http://127.0.0.1:8000."""
    c.run("uvicorn momo_fraud.api.main:app --reload", pty=False)
