"""Request and response models for the scoring API (validated by Pydantic)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class TransactionIn(BaseModel):
    txn_id: int = Field(..., examples=[900001])
    event_ts: datetime = Field(..., examples=["2026-10-28T02:15:00"])
    account_id: str = Field(..., examples=["C000123"])
    txn_type: Literal["PAYMENT", "TRANSFER", "CASH_OUT", "CASH_IN", "DEBIT"]
    counterparty_id: str = Field(..., examples=["C020050"])
    currency: Literal["USD", "ZiG"]
    amount: float = Field(..., gt=0, examples=[180.0])
    channel: Literal["USSD", "APP", "AGENT"]
    device_id: str = Field(..., examples=["DX007"])
    old_balance: float = Field(..., ge=0, examples=[200.0])


class Reason(BaseModel):
    feature: str
    reason: str
    impact: float


class ScoreOut(BaseModel):
    txn_id: int
    score: float
    decision: Literal["allow", "review", "block"]
    reasons: list[Reason]
    rules_hit: list[str]
    model_version: str
    latency_ms: float


class SimSwapIn(BaseModel):
    msisdn: str = Field(..., examples=["263771234567"])
    swap_ts: datetime
