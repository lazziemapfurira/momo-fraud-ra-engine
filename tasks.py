"""Project tasks (a Windows-friendly alternative to make).

    invoke up        start Postgres, Redpanda and MLflow
    invoke down      stop services (data volumes are kept)
    invoke reset-db  delete the Postgres volume and recreate (reruns sql/ddl)
    invoke load      load PaySim into raw.paysim (uses SAMPLE_FRAC)
    invoke lint      ruff
    invoke test      unit tests
    invoke api       run the FastAPI service with reload
"""

from invoke import task


@task
def up(c):
    c.run("docker compose up -d", pty=False)
    c.run("docker compose ps", pty=False)


@task
def down(c):
    c.run("docker compose down", pty=False)


@task(name="reset-db")
def reset_db(c):
    c.run("docker compose down", pty=False)
    c.run("docker volume rm momo-fraud-ra-engine_pgdata", warn=True, pty=False)
    c.run("docker compose up -d postgres", pty=False)


@task
def load(c, frac=None, truncate=True):
    args = " --truncate" if truncate else ""
    if frac is not None:
        args += f" --frac {frac}"
    c.run(f"python -m momo_fraud.ingest.load_paysim{args}", pty=False)


@task
def lint(c):
    c.run("ruff check .", pty=False)


@task
def test(c):
    c.run("pytest", pty=False)


@task
def api(c):
    c.run("uvicorn momo_fraud.api.main:app --reload", pty=False)
