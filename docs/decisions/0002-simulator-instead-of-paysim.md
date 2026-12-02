# ADR 0002: Build a Zimbabwe-specific simulator instead of relying on PaySim

- Status: Accepted
- Date: 2026-12-02

## Context

The plan used PaySim from Kaggle. The build environment could not reach Kaggle, and PaySim
has known problems: fraud only in two types, inconsistent balance columns that leak the label,
no devices, SIM swaps, agents, currencies or fees.

## Decision

Write `simulate.py`, a seeded agent-style simulator of one month of Zimbabwean mobile-money
activity with USD and ZiG wallets, agents, devices, SIM swaps, a tariff and a separate ledger.
Fraud scenarios and revenue-assurance faults are planted, with the answer key stored in a
`truth` schema used only for evaluation. The PaySim loader is kept for later comparison.

## Consequences

- The project can show Zimbabwe-relevant signals (SIM swap, agents, USSD, ZiG) and RA checks.
- Results measure how well detectors find the planted patterns, not real-world accuracy.
  Every report says so.
- Anyone can regenerate the exact data with `python -m momo_fraud.ingest.simulate` (seed 42).
