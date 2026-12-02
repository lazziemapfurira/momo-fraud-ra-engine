"""Stateful, point-in-time feature engine.

The same class is used in two places:
  * offline: replay a month of transactions in time order to build training features
  * online:  inside the scoring API, one transaction at a time

Because both paths run identical code, the model sees the same features in production as in
training ("train/serve parity"), and no feature can peek into the future: every feature is
computed from state BEFORE the current transaction, then the state is updated.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
NO_SWAP_HOURS = 720.0  # "never swapped in the last 30 days"
MAX_GAP_SECS = 7 * 24 * 3600.0

FEATURE_NAMES = [
    # transaction itself
    "amount_usd",
    "log_amount_usd",
    "is_round_amount",
    "is_transfer",
    "is_cash_out",
    "is_payment",
    "is_cash_in",
    "is_usd",
    "channel_app",
    "channel_ussd",
    "hour",
    "is_night",
    # sender profile and balance
    "balance_before_usd",
    "amount_to_balance",
    "src_tenure_days",
    "src_kyc_tier",
    # identity and device
    "hours_since_sim_swap",
    "is_new_device",
    "device_n_accounts",
    # sender velocity
    "src_txn_count_1h",
    "src_txn_count_24h",
    "src_amount_24h_usd",
    "secs_since_last_txn",
    "src_inflow_6h_usd",
    "outflow_to_inflow_6h",
    # receiver / counterparty
    "dst_is_account",
    "dst_is_new_for_src",
    "dst_tenure_days",
    "dst_distinct_senders_24h",
    "dst_inflow_24h_usd",
    "agent_cash_outs_1h",
    "agent_new_account_cash_outs_24h",
]


@dataclass
class Txn:
    txn_id: int
    event_ts: datetime
    account_id: str
    txn_type: str
    counterparty_id: str
    currency: str
    amount: float
    channel: str
    device_id: str
    old_balance: float


@dataclass
class AccountInfo:
    msisdn: str
    registered_on: date
    kyc_tier: int


class Window:
    """Events inside a sliding time window, e.g. the last 24 hours."""

    __slots__ = ("span", "items")

    def __init__(self, span: timedelta):
        self.span = span
        self.items: deque = deque()

    def expire(self, now: datetime) -> None:
        cutoff = now - self.span
        while self.items and self.items[0][0] < cutoff:
            self.items.popleft()

    def add(self, ts: datetime, *values) -> None:
        self.items.append((ts, *values))


class FeatureEngine:
    def __init__(self, accounts: dict[str, AccountInfo], fx_rates: dict[date, float]):
        self.accounts = accounts
        self.fx = fx_rates
        self._last_fx = next(iter(fx_rates.values())) if fx_rates else 26.8
        self.last_swap: dict[str, datetime] = {}
        self.src_1h: dict[str, Window] = defaultdict(lambda: Window(HOUR))
        self.src_24h: dict[str, Window] = defaultdict(lambda: Window(DAY))
        self.inflow_6h: dict[str, Window] = defaultdict(lambda: Window(6 * HOUR))
        self.dst_24h: dict[str, Window] = defaultdict(lambda: Window(DAY))
        self.agent_1h: dict[str, Window] = defaultdict(lambda: Window(HOUR))
        self.agent_24h: dict[str, Window] = defaultdict(lambda: Window(DAY))
        self.last_ts: dict[str, datetime] = {}
        self.devices_of: dict[str, set] = defaultdict(set)
        self.accounts_on: dict[str, set] = defaultdict(set)
        self.receivers_of: dict[str, set] = defaultdict(set)

    # ---------------------------------------------------------------- events that are not txns
    def observe_sim_swap(self, msisdn: str, ts: datetime) -> None:
        self.last_swap[msisdn] = ts

    # ---------------------------------------------------------------------------- helpers
    def to_usd(self, amount: float, currency: str, ts: datetime) -> float:
        if currency == "USD":
            return amount
        rate = self.fx.get(ts.date(), self._last_fx)
        self._last_fx = rate
        return amount / rate

    def _tenure(self, account_id: str, ts: datetime) -> float:
        info = self.accounts.get(account_id)
        return float((ts.date() - info.registered_on).days) if info else -1.0

    # ----------------------------------------------------------------------------- main step
    def process(self, t: Txn) -> dict[str, float]:
        """Return features for t using only the past, then add t to the state."""
        ts, src, dst = t.event_ts, t.account_id, t.counterparty_id
        amt = self.to_usd(t.amount, t.currency, ts)
        bal = self.to_usd(t.old_balance, t.currency, ts)
        info = self.accounts.get(src)
        is_out = t.txn_type in ("TRANSFER", "CASH_OUT", "PAYMENT")
        dst_is_account = dst.startswith("C")
        dst_is_agent = dst.startswith("A")

        for w in (self.src_1h[src], self.src_24h[src], self.inflow_6h[src]):
            w.expire(ts)
        swap_ts = self.last_swap.get(info.msisdn) if info else None
        hours_since_swap = (
            min((ts - swap_ts).total_seconds() / 3600, NO_SWAP_HOURS) if swap_ts else NO_SWAP_HOURS
        )
        inflow = sum(v[1] for v in self.inflow_6h[src].items)
        last = self.last_ts.get(src)

        dst_w = self.dst_24h[dst] if dst_is_account else None
        if dst_w is not None:
            dst_w.expire(ts)
        agent_cash_1h = agent_new_24h = 0.0
        if dst_is_agent and t.txn_type == "CASH_OUT":
            self.agent_1h[dst].expire(ts)
            self.agent_24h[dst].expire(ts)
            agent_cash_1h = float(len(self.agent_1h[dst].items))
            agent_new_24h = float(sum(1 for v in self.agent_24h[dst].items if v[2] < 90))

        amount_native = t.amount
        round_unit = 10 if t.currency == "USD" else 250
        f = {
            "amount_usd": amt,
            "log_amount_usd": math.log1p(amt),
            "is_round_amount": float(
                amount_native >= round_unit and amount_native % round_unit == 0
            ),
            "is_transfer": float(t.txn_type == "TRANSFER"),
            "is_cash_out": float(t.txn_type == "CASH_OUT"),
            "is_payment": float(t.txn_type == "PAYMENT"),
            "is_cash_in": float(t.txn_type == "CASH_IN"),
            "is_usd": float(t.currency == "USD"),
            "channel_app": float(t.channel == "APP"),
            "channel_ussd": float(t.channel == "USSD"),
            "hour": float(ts.hour),
            "is_night": float(ts.hour < 5),
            "balance_before_usd": bal,
            "amount_to_balance": (amt / bal) if (is_out and bal > 0) else 0.0,
            "src_tenure_days": self._tenure(src, ts),
            "src_kyc_tier": float(info.kyc_tier) if info else 0.0,
            "hours_since_sim_swap": hours_since_swap,
            "is_new_device": float(t.device_id not in self.devices_of[src]),
            "device_n_accounts": float(len(self.accounts_on[t.device_id] | {src})),
            "src_txn_count_1h": float(len(self.src_1h[src].items)),
            "src_txn_count_24h": float(len(self.src_24h[src].items)),
            "src_amount_24h_usd": sum(v[1] for v in self.src_24h[src].items),
            "secs_since_last_txn": (
                min((ts - last).total_seconds(), MAX_GAP_SECS) if last else MAX_GAP_SECS
            ),
            "src_inflow_6h_usd": inflow,
            "outflow_to_inflow_6h": (amt / inflow) if (is_out and inflow > 0) else 0.0,
            "dst_is_account": float(dst_is_account),
            "dst_is_new_for_src": float(dst_is_account and dst not in self.receivers_of[src]),
            "dst_tenure_days": self._tenure(dst, ts) if dst_is_account else -1.0,
            "dst_distinct_senders_24h": (
                float(len({v[1] for v in dst_w.items} - {src})) if dst_w is not None else 0.0
            ),
            "dst_inflow_24h_usd": sum(v[2] for v in dst_w.items) if dst_w is not None else 0.0,
            "agent_cash_outs_1h": agent_cash_1h,
            "agent_new_account_cash_outs_24h": agent_new_24h,
        }

        # ------------------------------------------------------------------ update the state
        self.src_1h[src].add(ts, amt)
        self.src_24h[src].add(ts, amt)
        self.last_ts[src] = ts
        self.devices_of[src].add(t.device_id)
        self.accounts_on[t.device_id].add(src)
        if t.txn_type in ("CASH_IN", "DEBIT"):
            self.inflow_6h[src].add(ts, amt)
        if t.txn_type == "TRANSFER" and dst_is_account:
            self.receivers_of[src].add(dst)
            self.dst_24h[dst].add(ts, src, amt)
            self.inflow_6h[dst].add(ts, amt)
        if dst_is_agent and t.txn_type == "CASH_OUT":
            self.agent_1h[dst].add(ts, src)
            self.agent_24h[dst].add(ts, src, self._tenure(src, ts))
        return f
