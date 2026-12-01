"""Load the PaySim CSV into raw.paysim in PostgreSQL.

Usage:
    python -m momo_fraud.ingest.load_paysim                  # uses PAYSIM_CSV and SAMPLE_FRAC
    python -m momo_fraud.ingest.load_paysim --frac 1.0       # full dataset
    python -m momo_fraud.ingest.load_paysim --truncate       # reload from scratch

Design notes:
- Reads in chunks so a laptop never holds all ~6.3m rows in memory.
- Sampling is stratified by fraud label so the rare class keeps its rate in dev samples.
- Writes with PostgreSQL COPY, which is far faster than row-by-row INSERTs.
"""

from __future__ import annotations

import argparse
import csv
import io
import logging
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

from momo_fraud.config import get_settings

log = logging.getLogger(__name__)

COLUMN_MAP = {
    "step": "step",
    "type": "type",
    "amount": "amount",
    "nameOrig": "name_orig",
    "oldbalanceOrg": "old_balance_orig",  # sic: the source column is spelt "Org"
    "newbalanceOrig": "new_balance_orig",
    "nameDest": "name_dest",
    "oldbalanceDest": "old_balance_dest",
    "newbalanceDest": "new_balance_dest",
    "isFraud": "is_fraud",
    "isFlaggedFraud": "is_flagged_fraud",
}
TARGET_COLUMNS = ["txn_id", *COLUMN_MAP.values()]


def normalise_chunk(chunk: pd.DataFrame, start_id: int) -> pd.DataFrame:
    """Rename source columns to snake_case and add a sequential txn_id."""
    missing = set(COLUMN_MAP) - set(chunk.columns)
    if missing:
        raise ValueError(f"PaySim CSV is missing expected columns: {sorted(missing)}")
    out = chunk.rename(columns=COLUMN_MAP)[list(COLUMN_MAP.values())].copy()
    out.insert(0, "txn_id", range(start_id, start_id + len(out)))
    return out


def stratified_sample(df: pd.DataFrame, frac: float, seed: int) -> pd.DataFrame:
    """Sample each fraud class separately so the fraud rate is preserved."""
    if frac >= 1.0:
        return df
    return (
        df.groupby("is_fraud", group_keys=False)
        .sample(frac=frac, random_state=seed)
        .sort_values("txn_id")
    )


def iter_chunks(path: Path, chunksize: int, frac: float, seed: int) -> Iterator[pd.DataFrame]:
    next_id = 1
    for chunk in pd.read_csv(path, chunksize=chunksize):
        norm = normalise_chunk(chunk, next_id)
        next_id += len(chunk)  # ids follow CSV row order even when sampling
        yield stratified_sample(norm, frac, seed)


def copy_rows(conn, table: str, df: pd.DataFrame) -> None:
    """Bulk-load a DataFrame with COPY via psycopg2."""
    buf = io.StringIO()
    df[TARGET_COLUMNS].to_csv(buf, index=False, header=False, quoting=csv.QUOTE_MINIMAL)
    buf.seek(0)
    cols = ", ".join(TARGET_COLUMNS)
    raw = conn.connection.dbapi_connection
    with raw.cursor() as cur:
        cur.copy_expert(f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv)", buf)


def load(chunks: Iterable[pd.DataFrame], truncate: bool) -> int:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    total = 0
    with engine.begin() as conn:
        if truncate:
            conn.execute(text("TRUNCATE raw.paysim CASCADE"))
        for df in chunks:
            if df.empty:
                continue
            copy_rows(conn, "raw.paysim", df)
            total += len(df)
            log.info("loaded %s rows (running total %s)", f"{len(df):,}", f"{total:,}")
    return total


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", default=settings.paysim_csv)
    parser.add_argument("--frac", type=float, default=settings.sample_frac)
    parser.add_argument("--chunksize", type=int, default=500_000)
    parser.add_argument("--truncate", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = Path(args.csv)
    if not path.exists():
        raise SystemExit(
            f"{path} not found. Download PaySim from "
            "https://www.kaggle.com/datasets/ealaxi/paysim1 into data/raw/ "
            "and rename it paysim.csv (or pass --csv)."
        )

    started = time.perf_counter()
    total = load(iter_chunks(path, args.chunksize, args.frac, settings.random_seed), args.truncate)
    log.info("done: %s rows in %.1fs", f"{total:,}", time.perf_counter() - started)


if __name__ == "__main__":
    main()
