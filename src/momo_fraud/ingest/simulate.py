"""Simulate one month of Zimbabwean mobile-money activity, with planted fraud and revenue leakage.

Why a simulator: real operator data is never public, and the PaySim CSV on Kaggle needs a
download. This generator follows PaySim's idea (agent-based, calibrated-looking behaviour) but
adds what a Zimbabwean operator would actually see: agents, devices, SIM swaps, USSD vs app,
USD and ZiG wallets, a fee tariff and a separate core-banking ledger.

Every number below is an ILLUSTRATIVE ASSUMPTION, not a statistic about any real operator.
They are documented in docs/data_dictionary.md.

Outputs (CSV files in --out, default data/raw/sim/):
    subscribers, agents, merchants, transactions, sim_swaps, ledger_postings, tariff, fx_rates,
    fraud_labels (confirmed fraud cases, reported days later, as in real life)
    _truth_* files: the hidden answer key (mules, colluding agents, planted RA issues). Used only
    to check that the detectors work; never used as model features.

Usage:
    python -m momo_fraud.ingest.simulate                      # full size (~600k transactions)
    python -m momo_fraud.ingest.simulate --subscribers 2000   # small, for quick tests
"""

from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

START = pd.Timestamp("2026-10-01 00:00:00")

# Population shares by province (rounded, illustrative)
PROVINCES = {
    "Harare": 0.18,
    "Bulawayo": 0.05,
    "Manicaland": 0.13,
    "Mashonaland Central": 0.08,
    "Mashonaland East": 0.11,
    "Mashonaland West": 0.12,
    "Masvingo": 0.11,
    "Matabeleland North": 0.05,
    "Matabeleland South": 0.05,
    "Midlands": 0.12,
}

TXN_TYPES = ["PAYMENT", "TRANSFER", "CASH_OUT", "CASH_IN", "DEBIT"]
TYPE_PROBS = np.array([0.40, 0.25, 0.15, 0.15, 0.05])
TYPE_PROBS_PAYDAY = np.array([0.36, 0.25, 0.14, 0.20, 0.05])
MEDIAN_USD = {"PAYMENT": 6.0, "TRANSFER": 20.0, "CASH_OUT": 30.0, "CASH_IN": 40.0, "DEBIT": 30.0}

# Share of activity by hour of day (quiet at night, busy 08:00-19:00)
HOUR_PROFILE = np.array(
    [1, 0.5, 0.3, 0.3, 0.5, 1.5, 3, 5, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 6, 5, 4, 3, 2, 1.5]
)
HOUR_PROFILE = HOUR_PROFILE / HOUR_PROFILE.sum()

# Fee tariff: (type, currency, band_min, band_max, fixed_fee, pct_fee). ZiG bands and fees are
# the USD ones x 25. PAYMENT, CASH_IN and DEBIT are free to the customer.
_USD_BANDS = [(0, 5), (5, 20), (20, 50), (50, 100), (100, 300), (300, 1e9)]
_CASHOUT_USD = [(0.10, 0), (0.30, 0), (0.75, 0), (1.50, 0), (2.50, 0), (0, 0.01)]
_TRANSFER_USD = [(0.05, 0), (0.10, 0), (0.25, 0), (0.50, 0), (1.00, 0), (0, 0.005)]
ZIG_MULT = 25.0

# Planted revenue-assurance issues (the "answer key" a good RA analyst should find)
MISCONFIG_FROM = START + pd.Timedelta(days=17)  # USD CASH_OUT 100-300 band charged 0.25 not 2.50
GLITCH_FROM = START + pd.Timedelta(days=9)  # ZiG USSD transfers charged no fee...
GLITCH_TO = START + pd.Timedelta(days=12)  # ...for three days
LEDGER_MISSING, LEDGER_DUPLICATE, LEDGER_MISMATCH = 0.0005, 0.0003, 0.0002


@dataclass
class SimConfig:
    n_subscribers: int = 20_000
    n_agents: int = 400
    n_merchants: int = 1_500
    n_mules: int = 120
    n_colluding_agents: int = 6
    n_ato_victims: int = 150
    n_vishing_victims: int = 220
    days: int = 31
    seed: int = 42


def build_tariff() -> pd.DataFrame:
    rows = []
    for ttype, fees in (("CASH_OUT", _CASHOUT_USD), ("TRANSFER", _TRANSFER_USD)):
        for (lo, hi), (fixed, pct) in zip(_USD_BANDS, fees, strict=True):
            rows.append((ttype, "USD", lo, hi, fixed, pct))
            rows.append((ttype, "ZiG", lo * ZIG_MULT, hi * ZIG_MULT, fixed * ZIG_MULT, pct))
    for ttype in ("PAYMENT", "CASH_IN", "DEBIT"):
        for cur in ("USD", "ZiG"):
            rows.append((ttype, cur, 0, 1e12, 0.0, 0.0))
    return pd.DataFrame(
        rows, columns=["txn_type", "currency", "band_min", "band_max", "fee_fixed", "fee_pct"]
    )


class Tariff:
    """Fast fee lookup used inside the simulation loop."""

    def __init__(self, tariff: pd.DataFrame):
        self.table: dict[tuple[str, str], list[tuple[float, float, float, float]]] = {}
        for r in tariff.itertuples(index=False):
            self.table.setdefault((r.txn_type, r.currency), []).append(
                (r.band_min, r.band_max, r.fee_fixed, r.fee_pct)
            )

    def expected_fee(self, ttype: str, currency: str, amount: float) -> float:
        for lo, hi, fixed, pct in self.table[(ttype, currency)]:
            if lo <= amount < hi:
                return round(fixed + pct * amount, 2)
        return 0.0


def charged_fee(tariff: Tariff, ttype: str, cur: str, amount: float, channel: str, ts) -> float:
    """The fee the billing system actually charged, including the planted faults."""
    fee = tariff.expected_fee(ttype, cur, amount)
    if ttype == "CASH_OUT" and cur == "USD" and 100 <= amount < 300 and ts >= MISCONFIG_FROM:
        return 0.25  # decimal slip in a tariff update
    if ttype == "TRANSFER" and cur == "ZiG" and channel == "USSD" and GLITCH_FROM <= ts < GLITCH_TO:
        return 0.0  # fallback path skipped fee calculation
    return fee


def build_fx(days: int, rng: np.random.Generator) -> pd.DataFrame:
    steps = rng.normal(0.01, 0.06, size=days)
    rates = 26.8 + np.cumsum(steps)
    dates = pd.date_range(START, periods=days, freq="D")
    return pd.DataFrame({"rate_date": dates.date, "zig_per_usd": rates.round(4)})


def _pools(provinces: np.ndarray) -> dict[str, np.ndarray]:
    """Indices per province; a province with nobody falls back to everyone (tiny simulations)."""
    everyone = np.arange(len(provinces))
    pools = {}
    for p in PROVINCES:
        idx = np.flatnonzero(provinces == p)
        pools[p] = idx if len(idx) else everyone
    return pools


def _pick_province(rng: np.random.Generator, n: int) -> np.ndarray:
    return rng.choice(list(PROVINCES), size=n, p=list(PROVINCES.values()))


def build_entities(cfg: SimConfig, rng: np.random.Generator):
    n_total = cfg.n_subscribers + cfg.n_mules
    is_mule = np.zeros(n_total, dtype=bool)
    is_mule[cfg.n_subscribers :] = True

    province = _pick_province(rng, n_total)
    province[is_mule] = rng.choice(
        ["Harare", "Bulawayo", "Midlands"], size=cfg.n_mules, p=[0.6, 0.25, 0.15]
    )
    tenure = rng.integers(60, 3000, size=n_total)
    tenure[is_mule] = rng.integers(3, 75, size=cfg.n_mules)  # mules are recently registered
    kyc = rng.choice([1, 2, 3], size=n_total, p=[0.45, 0.4, 0.15])
    kyc[is_mule] = 1
    smartphone = rng.random(n_total) < 0.35
    smartphone[is_mule] = True

    msisdn = np.array(
        [
            f"2637{p}{n:07d}"
            for p, n in zip(rng.choice([7, 8], n_total), rng.permutation(n_total), strict=True)
        ]
    )
    subscribers = pd.DataFrame(
        {
            "account_id": [f"C{i:06d}" for i in range(n_total)],
            "msisdn": msisdn,
            "province": province,
            "registered_on": (START - pd.to_timedelta(tenure, unit="D")).date,
            "kyc_tier": kyc,
            "has_smartphone": smartphone,
        }
    )

    agent_prov = _pick_province(rng, cfg.n_agents)
    agents = pd.DataFrame(
        {
            "agent_id": [f"A{i:04d}" for i in range(cfg.n_agents)],
            "province": agent_prov,
            "onboarded_on": (
                START - pd.to_timedelta(rng.integers(30, 2500, cfg.n_agents), unit="D")
            ).date,
        }
    )
    merch_prov = _pick_province(rng, cfg.n_merchants)
    merchants = pd.DataFrame(
        {
            "merchant_id": [f"M{i:05d}" for i in range(cfg.n_merchants)],
            "province": merch_prov,
            "category": rng.choice(
                ["grocery", "fuel", "pharmacy", "utilities", "school", "transport", "retail"],
                size=cfg.n_merchants,
                p=[0.3, 0.12, 0.08, 0.15, 0.05, 0.15, 0.15],
            ),
        }
    )

    # Colluding agents sit in the cities where mules live
    city_agents = np.flatnonzero(np.isin(agent_prov, ["Harare", "Bulawayo", "Midlands"]))
    if len(city_agents) < cfg.n_colluding_agents:
        city_agents = np.arange(cfg.n_agents)
    colluding = rng.choice(city_agents, size=cfg.n_colluding_agents, replace=False)
    return subscribers, agents, merchants, is_mule, colluding


def generate_legit_events(cfg, rng, subs, agents, merchants, is_mule, fx_by_day, device_info):
    """Vectorised generation of ordinary customer activity."""
    n = len(subs)
    lam = np.clip(rng.lognormal(np.log(0.9), 0.6, size=n), 0.1, 6.0)
    lam[is_mule] = 0.3
    scale = rng.lognormal(0.0, 0.5, size=n)
    usd_share = rng.beta(4, 3, size=n)

    days = np.arange(cfg.days)
    payday = (days < 3) | (days >= 24)
    weekend = ((START.dayofweek + days) % 7) >= 5
    day_factor = np.where(payday, 1.3, 1.0) * np.where(weekend, 0.9, 1.0)

    counts = rng.poisson(lam[:, None] * day_factor[None, :])
    sub_idx = np.repeat(np.repeat(np.arange(n), cfg.days), counts.ravel())
    day_idx = np.tile(days, n).repeat(counts.ravel())
    m = len(sub_idx)
    log.info("legit events: %s", f"{m:,}")

    hours = rng.choice(24, size=m, p=HOUR_PROFILE)
    secs = rng.integers(0, 3600, size=m)
    ts = START + pd.to_timedelta(day_idx, unit="D") + pd.to_timedelta(hours * 3600 + secs, unit="s")

    u = rng.random(m)
    cum_normal, cum_payday = np.cumsum(TYPE_PROBS), np.cumsum(TYPE_PROBS_PAYDAY)
    is_payday = payday[day_idx]
    type_idx = np.where(
        is_payday, np.searchsorted(cum_payday, u), np.searchsorted(cum_normal, u)
    ).clip(0, 4)
    ttype = np.array(TXN_TYPES)[type_idx]

    median = np.vectorize(MEDIAN_USD.get)(ttype)
    amount_usd = rng.lognormal(np.log(median), 0.8) * scale[sub_idx] * np.where(is_payday, 1.2, 1)
    round_mask = rng.random(m) < 0.3
    amount_usd = np.where(round_mask, np.maximum(np.round(amount_usd), 1), amount_usd)
    is_usd = rng.random(m) < usd_share[sub_idx]
    fx = fx_by_day[day_idx]
    amount = np.where(is_usd, amount_usd, amount_usd * fx).round(2)
    currency = np.where(is_usd, "USD", "ZiG")

    smart = subs["has_smartphone"].to_numpy()[sub_idx]
    channel = np.where(smart & (rng.random(m) < 0.8), "APP", "USSD")
    channel = np.where(np.isin(ttype, ["CASH_IN", "CASH_OUT"]), "AGENT", channel)

    # Counterparties
    sub_prov = subs["province"].to_numpy()
    agent_ids = agents["agent_id"].to_numpy()
    agents_by_prov = _pools(agents["province"].to_numpy())
    home_agent = np.array([rng.choice(agents_by_prov[p]) for p in sub_prov])
    merchants_by_prov = _pools(merchants["province"].to_numpy())
    subs_by_prov = _pools(sub_prov)
    contacts = np.stack([rng.choice(subs_by_prov[p], size=8) for p in sub_prov])

    dst = np.empty(m, dtype=object)
    for t in TXN_TYPES:
        mask = ttype == t
        k = int(mask.sum())
        if k == 0:
            continue
        s = sub_idx[mask]
        if t == "PAYMENT":
            dst[mask] = [
                merchants["merchant_id"].iat[rng.choice(merchants_by_prov[sub_prov[i]])] for i in s
            ]
        elif t in ("CASH_IN", "CASH_OUT"):
            use_home = rng.random(k) < 0.7
            other = np.array([rng.choice(agents_by_prov[sub_prov[i]]) for i in s])
            dst[mask] = agent_ids[np.where(use_home, home_agent[s], other)]
        elif t == "TRANSFER":
            to_contact = rng.random(k) < 0.85
            pick = contacts[s, rng.integers(0, 8, size=k)]
            rand = rng.integers(0, len(subs), size=k)
            target = np.where(to_contact, pick, rand)
            target = np.where(target == s, (target + 1) % len(subs), target)  # no self-transfers
            dst[mask] = subs["account_id"].to_numpy()[target]
        else:  # DEBIT: bank-to-wallet top-up
            dst[mask] = [f"BANK{b}" for b in rng.integers(1, 9, size=k)]

    # Device in use at the time (customers who change phone switch to a new device)
    primary, secondary, change_ts = device_info
    ch = change_ts[sub_idx]
    device = np.where(pd.notna(ch) & (ts >= ch), secondary[sub_idx], primary[sub_idx])

    return pd.DataFrame(
        {
            "ts": ts,
            "src_idx": sub_idx,
            "txn_type": ttype,
            "dst_id": dst,
            "currency": currency,
            "amount": amount,
            "frac": np.nan,
            "channel": channel,
            "device_id": device,
            "scenario": "",
        }
    ), contacts


def build_devices(cfg, rng, n, is_mule):
    primary = np.array([f"D{i:07d}" for i in rng.permutation(n)])
    secondary = np.array([f"D{n + i:07d}" for i in range(n)])
    change_ts = np.full(n, np.datetime64("NaT"), dtype="datetime64[ns]")
    changers = np.flatnonzero((rng.random(n) < 0.02) & ~is_mule)
    offs = rng.uniform(1, cfg.days - 1, size=len(changers))
    change_ts[changers] = (START + pd.to_timedelta(offs, unit="D")).to_numpy()

    # Mule rings: groups of 4 share one or two handsets
    mule_idx = np.flatnonzero(is_mule)
    ring_of = {}
    for r, start in enumerate(range(0, len(mule_idx), 4)):
        ring = mule_idx[start : start + 4]
        ring_devices = [f"DR{r:03d}a", f"DR{r:03d}b"]
        for j, i in enumerate(ring):
            primary[i] = ring_devices[j % 2]
            ring_of[i] = r
    return primary, secondary, change_ts, changers, ring_of


def legit_sim_swaps(cfg, rng, n, changers, change_ts, is_mule):
    """Lost/replaced phones: most SIM swaps are innocent."""
    rows = []
    for i in changers:
        if rng.random() < 0.4:
            rows.append((i, pd.Timestamp(change_ts[i]) - pd.Timedelta(hours=rng.uniform(0, 24))))
    others = np.flatnonzero((rng.random(n) < 0.005) & ~is_mule)
    for i in others:
        rows.append((i, START + pd.Timedelta(days=rng.uniform(0, cfg.days))))
    return rows


def fraud_events(cfg, rng, subs, agents, is_mule, colluding, ring_of, fx_by_day):
    """Inject account takeover (SIM swap) and social-engineering fraud, plus mule cash-outs."""
    n = len(subs)
    acct = subs["account_id"].to_numpy()
    mules = np.flatnonzero(is_mule)
    honest = np.flatnonzero(~is_mule)
    agent_ids = agents["agent_id"].to_numpy()
    attacker_devices = [f"DX{i:03d}" for i in range(30)]
    events, swaps = [], []

    def random_time(night_share: float) -> pd.Timestamp:
        day = rng.integers(1, cfg.days - 1)
        hour = rng.integers(0, 5) if rng.random() < night_share else rng.integers(7, 23)
        return START + pd.Timedelta(days=int(day), hours=int(hour), seconds=int(rng.integers(3600)))

    def mule_cash_out(mule: int, t: pd.Timestamp, currency: str, scenario: str, depth: int = 0):
        # 25% of the time the money is layered through a second mule first
        if depth == 0 and rng.random() < 0.25:
            ring = [j for j, r in ring_of.items() if r == ring_of[mule] and j != mule]
            nxt = int(rng.choice(ring)) if ring else int(rng.choice(mules))
            t2 = t + pd.Timedelta(minutes=float(rng.uniform(5, 90)))
            events.append(
                (t2, mule, "TRANSFER", acct[nxt], currency, np.nan, 0.9, "APP", None, scenario)
            )
            return mule_cash_out(nxt, t2, currency, scenario, depth + 1)
        agent = (
            agent_ids[rng.choice(colluding)]
            if rng.random() < 0.7
            else agent_ids[rng.integers(len(agent_ids))]
        )
        t_out = t + pd.Timedelta(minutes=float(rng.uniform(10, 240)))
        events.append(
            (
                t_out,
                mule,
                "CASH_OUT",
                agent,
                currency,
                np.nan,
                rng.uniform(0.8, 1.0),
                "AGENT",
                None,
                scenario,
            )
        )

    # 1. Account takeover after a fraudulent SIM swap
    for v in rng.choice(honest, size=cfg.n_ato_victims, replace=False):
        t0 = random_time(night_share=0.3)
        swaps.append((v, t0))
        device = attacker_devices[rng.integers(len(attacker_devices))]
        channel = "APP" if rng.random() < 0.6 else "USSD"
        currency = "USD" if rng.random() < 0.7 else "ZiG"
        t = t0 + pd.Timedelta(hours=float(rng.uniform(0.5, 6)))
        n_tx = rng.integers(1, 4)
        for k in range(n_tx):
            mule = int(rng.choice(mules))
            frac = rng.uniform(0.5, 0.95) if k == 0 else rng.uniform(0.6, 0.98)
            events.append(
                (
                    t,
                    v,
                    "TRANSFER",
                    acct[mule],
                    currency,
                    np.nan,
                    frac,
                    channel,
                    device,
                    "ato_sim_swap",
                )
            )
            mule_cash_out(mule, t, currency, "ato_sim_swap")
            t = t + pd.Timedelta(minutes=float(rng.uniform(2, 30)))

    # 2. Social engineering: the victim is tricked into sending money from their own phone
    for v in rng.choice(honest, size=cfg.n_vishing_victims, replace=False):
        t = random_time(night_share=0.1)
        if rng.random() < 0.35:
            t = t.normalize() + pd.Timedelta(hours=int(rng.integers(18, 23)))
        currency = "USD" if rng.random() < 0.65 else "ZiG"
        channel = "APP" if subs["has_smartphone"].iat[v] else "USSD"
        mule = int(rng.choice(mules))
        for _ in range(rng.integers(1, 3)):
            usd = float(rng.choice([10, 20, 50, 100, 150, 200], p=[0.1, 0.2, 0.3, 0.2, 0.1, 0.1]))
            fx = fx_by_day[min((t - START).days, cfg.days - 1)]
            amt = usd if currency == "USD" else round(usd * fx / 50) * 50
            events.append(
                (
                    t,
                    v,
                    "TRANSFER",
                    acct[mule],
                    currency,
                    amt,
                    np.nan,
                    channel,
                    None,
                    "social_engineering",
                )
            )
            t = t + pd.Timedelta(minutes=float(rng.uniform(3, 40)))
        mule_cash_out(mule, t, currency, "social_engineering")

    cols = [
        "ts",
        "src_idx",
        "txn_type",
        "dst_id",
        "currency",
        "amount",
        "frac",
        "channel",
        "device_id",
        "scenario",
    ]
    ev = pd.DataFrame(events, columns=cols)
    ev = ev[ev["ts"] < START + pd.Timedelta(days=cfg.days)]
    _ = n
    return ev, swaps


def legit_hard_negatives(cfg, rng, subs, contacts, swaps_legit):
    """After an innocent SIM swap, some customers move a large share of their money: looks risky."""
    acct = subs["account_id"].to_numpy()
    rows = []
    for i, t in swaps_legit:
        if rng.random() < 0.25:
            t2 = t + pd.Timedelta(hours=float(rng.uniform(1, 20)))
            dst = acct[contacts[i, rng.integers(0, 8)]]
            channel = "APP" if subs["has_smartphone"].iat[i] else "USSD"
            rows.append(
                (t2, i, "TRANSFER", dst, "USD", np.nan, rng.uniform(0.5, 0.9), channel, None, "")
            )
    cols = [
        "ts",
        "src_idx",
        "txn_type",
        "dst_id",
        "currency",
        "amount",
        "frac",
        "channel",
        "device_id",
        "scenario",
    ]
    return pd.DataFrame(rows, columns=cols)


def run_ledger(events: pd.DataFrame, subs: pd.DataFrame, tariff: Tariff, rng, device_info):
    """Process all events in time order so balances, fees and failures are consistent."""
    acct = subs["account_id"].to_numpy()
    idx_of = {a: i for i, a in enumerate(acct)}
    n = len(subs)
    bal = {
        "USD": rng.lognormal(np.log(25), 1.0, size=n).round(2),
        "ZiG": (rng.lognormal(np.log(25), 1.0, size=n) * 26.8).round(2),
    }
    primary, secondary, change_ts = device_info

    events = events.sort_values("ts", kind="stable").reset_index(drop=True)
    out = []
    ts_a = events["ts"].to_numpy()
    for r in events.itertuples(index=False):
        i, cur, t = r.src_idx, r.currency, r.ts
        b = bal[cur]
        old_src = b[i]
        ttype = r.txn_type
        if r.device_id is None or (isinstance(r.device_id, float)):
            ch = change_ts[i]
            device = secondary[i] if (not pd.isna(ch) and t >= ch) else primary[i]
        else:
            device = r.device_id

        if ttype in ("CASH_IN", "DEBIT"):
            amount = r.amount
            fee = 0.0
            b[i] = round(b[i] + amount, 2)
        else:
            if np.isnan(r.amount):  # amount given as a fraction of the balance
                amount = round(old_src * r.frac, 2)
            else:
                amount = r.amount
            fee = charged_fee(tariff, ttype, cur, amount, r.channel, t)
            if amount + fee > old_src:
                if r.scenario:  # fraud tries to take what is there
                    amount = round(max(old_src * 0.95 - fee, 0), 2)
                else:
                    amount = round(old_src * rng.uniform(0.3, 0.8), 2)
                fee = charged_fee(tariff, ttype, cur, amount, r.channel, t)
            min_amt = 1.0 if cur == "USD" else 25.0
            if amount < min_amt or amount + fee > old_src:
                continue  # insufficient funds: the transaction is declined
            b[i] = round(old_src - amount - fee, 2)

        old_dst = new_dst = np.nan
        if ttype == "TRANSFER":
            j = idx_of.get(r.dst_id)
            if j is not None:
                old_dst = b[j]
                b[j] = round(b[j] + amount, 2)
                new_dst = b[j]
        out.append(
            (
                t,
                acct[i],
                ttype,
                r.dst_id,
                cur,
                amount,
                fee,
                r.channel,
                device,
                old_src,
                b[i],
                old_dst,
                new_dst,
                r.scenario,
            )
        )
    _ = ts_a
    cols = [
        "event_ts",
        "account_id",
        "txn_type",
        "counterparty_id",
        "currency",
        "amount",
        "fee_charged",
        "channel",
        "device_id",
        "old_balance",
        "new_balance",
        "old_balance_dest",
        "new_balance_dest",
        "scenario",
    ]
    df = pd.DataFrame(out, columns=cols)
    df.insert(0, "txn_id", np.arange(1, len(df) + 1, dtype=np.int64))
    df.insert(2, "step", ((df["event_ts"] - START) / pd.Timedelta(hours=1)).astype(int) + 1)
    return df


def build_ledger(txns: pd.DataFrame, rng) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Core-banking postings: normally one per transaction, with planted breaks."""
    n = len(txns)
    u = rng.random(n)
    missing = u < LEDGER_MISSING
    duplicate = (u >= LEDGER_MISSING) & (u < LEDGER_MISSING + LEDGER_DUPLICATE)
    mismatch = (u >= LEDGER_MISSING + LEDGER_DUPLICATE) & (
        u < LEDGER_MISSING + LEDGER_DUPLICATE + LEDGER_MISMATCH
    )
    base = txns.loc[
        ~missing, ["txn_id", "account_id", "currency", "amount", "fee_charged", "event_ts"]
    ].copy()
    mism_ids = set(txns.loc[mismatch, "txn_id"])
    sel = base["txn_id"].isin(mism_ids)
    base.loc[sel, "amount"] = (base.loc[sel, "amount"] * rng.uniform(1.01, 1.1, sel.sum())).round(2)
    dups = base[base["txn_id"].isin(set(txns.loc[duplicate, "txn_id"]))].copy()
    dups["event_ts"] = dups["event_ts"] + pd.to_timedelta(rng.uniform(60, 3600, len(dups)), "s")
    ledger = pd.concat([base, dups]).sort_values(["event_ts", "txn_id"]).reset_index(drop=True)
    ledger = ledger.rename(columns={"event_ts": "posted_ts", "fee_charged": "fee"})
    ledger["posted_ts"] = ledger["posted_ts"] + pd.to_timedelta(rng.uniform(0, 5, len(ledger)), "s")
    ledger.insert(0, "posting_id", np.arange(1, len(ledger) + 1, dtype=np.int64))
    truth = pd.concat(
        [
            pd.DataFrame({"txn_id": txns.loc[missing, "txn_id"], "issue": "missing_posting"}),
            pd.DataFrame({"txn_id": txns.loc[duplicate, "txn_id"], "issue": "duplicate_posting"}),
            pd.DataFrame({"txn_id": txns.loc[mismatch, "txn_id"], "issue": "amount_mismatch"}),
        ]
    )
    return ledger, truth


def simulate(cfg: SimConfig) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(cfg.seed)
    t0 = time.perf_counter()
    subs, agents, merchants, is_mule, colluding = build_entities(cfg, rng)
    n = len(subs)
    fx = build_fx(cfg.days, rng)
    fx_by_day = fx["zig_per_usd"].to_numpy()
    primary, secondary, change_ts, changers, ring_of = build_devices(cfg, rng, n, is_mule)
    device_info = (primary, secondary, change_ts)

    legit, contacts = generate_legit_events(
        cfg, rng, subs, agents, merchants, is_mule, fx_by_day, device_info
    )
    swaps_legit = legit_sim_swaps(cfg, rng, n, changers, change_ts, is_mule)
    fraud, swaps_fraud = fraud_events(
        cfg, rng, subs, agents, is_mule, colluding, ring_of, fx_by_day
    )
    hard_neg = legit_hard_negatives(cfg, rng, subs, contacts, swaps_legit)
    events = pd.concat([legit, fraud, hard_neg], ignore_index=True)

    tariff_df = build_tariff()
    txns = run_ledger(events, subs, Tariff(tariff_df), rng, device_info)
    ledger, ledger_truth = build_ledger(txns, rng)

    msisdn = subs["msisdn"].to_numpy()
    sim_swaps = pd.DataFrame(
        [(msisdn[i], t) for i, t in swaps_legit + swaps_fraud], columns=["msisdn", "swap_ts"]
    ).sort_values("swap_ts")
    sim_swaps = sim_swaps[sim_swaps["swap_ts"] < START + pd.Timedelta(days=cfg.days)]
    sim_swaps.insert(0, "swap_id", np.arange(1, len(sim_swaps) + 1))

    is_fraud = txns["scenario"] != ""
    labels = txns.loc[is_fraud, ["txn_id", "event_ts"]].copy()
    labels["reported_ts"] = labels["event_ts"] + pd.to_timedelta(
        rng.uniform(0.5, 10, len(labels)), unit="D"
    )
    labels = labels.drop(columns="event_ts")
    labels["outcome"] = "confirmed_fraud"

    truth_fraud = txns.loc[is_fraud, ["txn_id", "scenario"]]
    truth_entities = pd.concat(
        [
            pd.DataFrame({"entity_id": subs.loc[is_mule, "account_id"], "role": "mule"}),
            pd.DataFrame(
                {"entity_id": agents["agent_id"].iloc[colluding], "role": "colluding_agent"}
            ),
        ]
    )
    # Planted fee issues, recomputed from the rules above
    tariff = Tariff(tariff_df)
    expected = np.array(
        [
            tariff.expected_fee(t, c, a)
            for t, c, a in zip(txns["txn_type"], txns["currency"], txns["amount"], strict=True)
        ]
    )
    fee_gap = txns.loc[np.abs(expected - txns["fee_charged"]) > 0.005, ["txn_id"]].copy()
    fee_gap["issue"] = "fee_undercharged"
    truth_ra = pd.concat([ledger_truth, fee_gap], ignore_index=True)

    txns = txns.drop(columns="scenario")
    log.info(
        "simulated %s transactions in %.1fs (fraud %s, %.3f%%)",
        f"{len(txns):,}",
        time.perf_counter() - t0,
        f"{int(is_fraud.sum()):,}",
        100 * is_fraud.mean(),
    )
    return {
        "subscribers": subs,
        "agents": agents,
        "merchants": merchants,
        "transactions": txns,
        "sim_swaps": sim_swaps,
        "ledger_postings": ledger,
        "tariff": tariff_df,
        "fx_rates": fx,
        "fraud_labels": labels,
        "_truth_fraud": truth_fraud,
        "_truth_entities": truth_entities,
        "_truth_ra_issues": truth_ra,
    }


def write(tables: dict[str, pd.DataFrame], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(out_dir / f"{name}.csv", index=False)
        log.info("wrote %s (%s rows)", out_dir / f"{name}.csv", f"{len(df):,}")


def main() -> None:
    p = argparse.ArgumentParser(description="Simulate Zimbabwean mobile-money data")
    p.add_argument("--subscribers", type=int, default=SimConfig.n_subscribers)
    p.add_argument("--days", type=int, default=SimConfig.days)
    p.add_argument("--seed", type=int, default=SimConfig.seed)
    p.add_argument("--out", default="data/raw/sim")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ratio = a.subscribers / SimConfig.n_subscribers
    cfg = SimConfig(
        n_subscribers=a.subscribers,
        n_agents=max(20, int(400 * ratio)),
        n_merchants=max(50, int(1500 * ratio)),
        n_mules=max(12, int(120 * ratio)),
        n_colluding_agents=max(2, int(6 * ratio)),
        n_ato_victims=max(10, int(150 * ratio)),
        n_vishing_victims=max(15, int(220 * ratio)),
        days=a.days,
        seed=a.seed,
    )
    write(simulate(cfg), Path(a.out))


if __name__ == "__main__":
    main()
