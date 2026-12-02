"""Build the offline feature table by replaying every transaction in time order.

Writes:
  data/processed/features.csv.gz and table features.txn_features
  data/processed/graph_snapshots.csv.gz and table features.graph_snapshots

Usage:  python -m momo_fraud.features.build
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

import pandas as pd

from momo_fraud.db import copy_dataframe, get_engine, read_sql
from momo_fraud.features import graph
from momo_fraud.features.engine import FEATURE_NAMES, AccountInfo, FeatureEngine, Txn

log = logging.getLogger(__name__)
OUT = Path("data/processed")

TXN_SQL = """
select txn_id, event_ts, account_id, txn_type, counterparty_id, currency, amount::float8 as amount,
       channel, device_id, old_balance::float8 as old_balance
from raw.transactions order by event_ts, txn_id
"""


def load_reference(engine=None):
    subs = read_sql(
        "select account_id, msisdn, registered_on, kyc_tier from raw.subscribers", engine
    )
    accounts = {
        r.account_id: AccountInfo(r.msisdn, r.registered_on, int(r.kyc_tier))
        for r in subs.itertuples(index=False)
    }
    fx = read_sql("select rate_date, zig_per_usd::float8 as r from raw.fx_rates", engine)
    fx_rates = dict(zip(fx["rate_date"], fx["r"], strict=True))
    swaps = read_sql("select msisdn, swap_ts from raw.sim_swaps order by swap_ts", engine)
    return accounts, fx_rates, swaps


def replay(txns: pd.DataFrame, engine: FeatureEngine, swaps: pd.DataFrame) -> pd.DataFrame:
    """Feed SIM swaps and transactions to the engine in time order; collect features."""
    swap_list = list(swaps.itertuples(index=False))
    si = 0
    rows = []
    for r in txns.itertuples(index=False):
        ts = r.event_ts.to_pydatetime()
        while si < len(swap_list) and swap_list[si].swap_ts <= r.event_ts:
            engine.observe_sim_swap(swap_list[si].msisdn, swap_list[si].swap_ts.to_pydatetime())
            si += 1
        t = Txn(
            r.txn_id,
            ts,
            r.account_id,
            r.txn_type,
            r.counterparty_id,
            r.currency,
            r.amount,
            r.channel,
            r.device_id,
            r.old_balance,
        )
        f = engine.process(t)
        f["txn_id"] = r.txn_id
        rows.append(f)
    return pd.DataFrame(rows, columns=["txn_id", *FEATURE_NAMES])


def build() -> pd.DataFrame:
    db = get_engine()
    t0 = time.perf_counter()
    txns = read_sql(TXN_SQL, db)
    accounts, fx_rates, swaps = load_reference(db)
    log.info("loaded %s transactions in %.1fs", f"{len(txns):,}", time.perf_counter() - t0)

    t1 = time.perf_counter()
    feats = replay(txns, FeatureEngine(accounts, fx_rates), swaps)
    log.info("streaming features in %.1fs", time.perf_counter() - t1)

    t2 = time.perf_counter()
    snaps = graph.daily_snapshots(txns)
    feats = graph.attach(feats, txns, snaps)
    log.info("graph features in %.1fs", time.perf_counter() - t2)

    OUT.mkdir(parents=True, exist_ok=True)
    feats.to_csv(OUT / "features.csv.gz", index=False)
    snaps.to_csv(OUT / "graph_snapshots.csv.gz", index=False)
    for name, df in (("txn_features", feats), ("graph_snapshots", snaps)):
        # create an empty table with the right columns, then bulk-load with COPY (fast)
        df.head(0).to_sql(name, db, schema="features", if_exists="replace", index=False)
        copy_dataframe(db, df, f"features.{name}", truncate=False)
    log.info("wrote %s feature rows (%s columns)", f"{len(feats):,}", feats.shape[1] - 1)
    return feats


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    build()


if __name__ == "__main__":
    main()
