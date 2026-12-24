"""Small database helpers shared by loaders, jobs and the API."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from momo_fraud.config import get_settings

DDL_DIR = Path(__file__).resolve().parents[2] / "sql" / "ddl"


def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def run_sql_file(engine: Engine, path: Path) -> None:
    with engine.begin() as conn:
        conn.exec_driver_sql(path.read_text(encoding="utf-8"))


def init_db(engine: Engine | None = None) -> None:
    """Create schemas and tables (safe to run repeatedly)."""
    engine = engine or get_engine()
    for path in sorted(DDL_DIR.glob("*.sql")):
        run_sql_file(engine, path)


def copy_dataframe(engine: Engine, df: pd.DataFrame, table: str, truncate: bool = True) -> int:
    """Bulk-load a DataFrame into an existing table using PostgreSQL COPY (fast)."""
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, quoting=csv.QUOTE_MINIMAL)
    buf.seek(0)
    cols = ", ".join(df.columns)
    with engine.begin() as conn:
        if truncate:
            conn.execute(text(f"TRUNCATE {table} CASCADE"))
        raw = conn.connection.dbapi_connection
        with raw.cursor() as cur:
            cur.copy_expert(f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv)", buf)
    return len(df)


def insert_new_rows(engine: Engine, df: pd.DataFrame, table: str, key: str) -> int:
    """Bulk-insert rows whose key is not stored yet, so repeated messages are harmless."""
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, quoting=csv.QUOTE_MINIMAL)
    buf.seek(0)
    cols = ", ".join(df.columns)
    with engine.begin() as conn:
        conn.execute(
            text(f"CREATE TEMP TABLE new_rows ON COMMIT DROP AS SELECT {cols} FROM {table} LIMIT 0")
        )
        with conn.connection.dbapi_connection.cursor() as cur:
            cur.copy_expert(f"COPY new_rows ({cols}) FROM STDIN WITH (FORMAT csv)", buf)
        done = conn.execute(
            text(
                f"INSERT INTO {table} ({cols}) SELECT {cols} FROM new_rows "
                f"ON CONFLICT ({key}) DO NOTHING"
            )
        )
        return done.rowcount


def read_sql(query: str, engine: Engine | None = None, **params) -> pd.DataFrame:
    engine = engine or get_engine()
    with engine.connect() as conn:
        return pd.read_sql(text(query), conn, params=params)
