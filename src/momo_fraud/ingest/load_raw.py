"""Load the simulator's CSV files into the raw and truth schemas.

Usage:
    python -m momo_fraud.ingest.load_raw                  # from data/raw/sim
    python -m momo_fraud.ingest.load_raw --src other/dir
"""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path

import pandas as pd

from momo_fraud.db import copy_dataframe, get_engine, init_db

log = logging.getLogger(__name__)

# file name -> target table
TABLES = {
    "subscribers": "raw.subscribers",
    "agents": "raw.agents",
    "merchants": "raw.merchants",
    "transactions": "raw.transactions",
    "sim_swaps": "raw.sim_swaps",
    "ledger_postings": "raw.ledger_postings",
    "tariff": "raw.tariff",
    "fx_rates": "raw.fx_rates",
    "fraud_labels": "raw.fraud_labels",
    "_truth_fraud": "truth.fraud",
    "_truth_entities": "truth.entities",
    "_truth_ra_issues": "truth.ra_issues",
}


def load_all(src: Path) -> dict[str, int]:
    engine = get_engine()
    init_db(engine)
    counts = {}
    for name, table in TABLES.items():
        path = src / f"{name}.csv"
        if not path.exists():
            raise SystemExit(f"{path} not found: run  python -m momo_fraud.ingest.simulate  first")
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        df = df.replace({"": None})
        counts[table] = copy_dataframe(engine, df, table)
        log.info("%-22s %10s rows", table, f"{counts[table]:,}")
    return counts


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--src", default="data/raw/sim")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    t0 = time.perf_counter()
    load_all(Path(a.src))
    log.info("done in %.1fs", time.perf_counter() - t0)


if __name__ == "__main__":
    main()
