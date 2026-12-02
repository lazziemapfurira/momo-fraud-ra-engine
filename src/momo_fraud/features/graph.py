"""Daily graph features (a nightly batch job, as a real operator would run it).

Every night we build a graph from the previous 7 days:
  * account -> account edges for transfers
  * account -- device edges when an account uses a handset

Features for day D come only from days D-7 .. D-1, so they never use future information.

Signals this captures:
  * device_ring_size: how many accounts share handsets with this account (mule rings, and
    the few attacker phones used to take over many victims' accounts)
  * in_degree_7d / out_degree_7d: mules receive from many people and send to few
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

import networkx as nx
import pandas as pd

log = logging.getLogger(__name__)

GRAPH_FEATURES = [
    "src_device_ring_size",
    "src_in_degree_7d",
    "src_out_degree_7d",
    "dst_device_ring_size",
    "dst_in_degree_7d",
]


def snapshot(txns: pd.DataFrame, day: date, lookback_days: int = 7) -> pd.DataFrame:
    """Graph features per account computed from the lookback window ending before `day`."""
    start = pd.Timestamp(day - timedelta(days=lookback_days))
    end = pd.Timestamp(day)
    w = txns[(txns["event_ts"] >= start) & (txns["event_ts"] < end)]
    if w.empty:
        return pd.DataFrame(columns=["account_id", "device_ring_size", "in_degree", "out_degree"])

    # Device-sharing graph: accounts connected through handsets they both used
    g = nx.Graph()
    pairs = w[["account_id", "device_id"]].drop_duplicates()
    g.add_edges_from(("acct:" + a, "dev:" + d) for a, d in pairs.itertuples(index=False))
    ring = {}
    for comp in nx.connected_components(g):
        accts = [n[5:] for n in comp if n.startswith("acct:")]
        for a in accts:
            ring[a] = len(accts)

    tr = w[(w["txn_type"] == "TRANSFER") & w["counterparty_id"].str.startswith("C")]
    edges = tr[["account_id", "counterparty_id"]].drop_duplicates()
    in_deg = edges.groupby("counterparty_id").size()
    out_deg = edges.groupby("account_id").size()

    out = pd.DataFrame({"device_ring_size": pd.Series(ring)})
    out["in_degree"] = in_deg
    out["out_degree"] = out_deg
    out = out.fillna(0).rename_axis("account_id").reset_index()
    return out


def daily_snapshots(txns: pd.DataFrame) -> pd.DataFrame:
    """One snapshot per calendar day in the data; column snapshot_date = the day it serves."""
    days = sorted(txns["event_ts"].dt.date.unique())
    frames = []
    for d in days:
        s = snapshot(txns, d)
        s["snapshot_date"] = d
        frames.append(s)
        log.info("graph snapshot %s: %s accounts", d, f"{len(s):,}")
    return pd.concat(frames, ignore_index=True)


def attach(features: pd.DataFrame, txns: pd.DataFrame, snaps: pd.DataFrame) -> pd.DataFrame:
    """Join yesterday's graph features onto each transaction, for sender and receiver."""
    key = pd.DataFrame(
        {
            "txn_id": txns["txn_id"].to_numpy(),
            "snapshot_date": txns["event_ts"].dt.date.to_numpy(),
            "src": txns["account_id"].to_numpy(),
            "dst": txns["counterparty_id"].to_numpy(),
        }
    )
    s = snaps.rename(
        columns={
            "account_id": "src",
            "device_ring_size": "src_device_ring_size",
            "in_degree": "src_in_degree_7d",
            "out_degree": "src_out_degree_7d",
        }
    )
    key = key.merge(s, on=["snapshot_date", "src"], how="left")
    d = snaps.rename(
        columns={
            "account_id": "dst",
            "device_ring_size": "dst_device_ring_size",
            "in_degree": "dst_in_degree_7d",
        }
    ).drop(columns="out_degree")
    key = key.merge(d, on=["snapshot_date", "dst"], how="left")
    key[GRAPH_FEATURES] = key[GRAPH_FEATURES].fillna(0)
    return features.merge(key[["txn_id", *GRAPH_FEATURES]], on="txn_id", how="left")
