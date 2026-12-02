# ADR 0001: Optimise for precision and recall at a fixed alert budget

- Status: Accepted (amended 2026-12-02: headline budget changed from 0.5% to 0.25%)
- Date: 2026-11-30

## Context

Fraud is rare (about 0.19% of transactions overall, 0.15% in the test week). A fraud team can
only review a fixed number of alerts per day. AUC rewards ranking quality across all
thresholds, most of which an operator would never use.

## Decision

The headline metrics are **precision, case recall and fraud value caught at a fixed alert
budget**: the top 0.25% of transactions by score (about 64 alerts a day at 25,000
transactions a day). PR-AUC is reported as a secondary metric. Rules and models are always
compared at the same budget. Results at 0.5% and 1% are reported for sensitivity.

## Why the amendment

The first draft used 0.5%. With a 0.15% fraud rate, a 0.5% budget caps precision at about
31% even for a perfect model, which hides real differences between detectors. A budget of
roughly 1.5 times the fraud rate keeps the ceiling meaningful. The change was made from the
base rate alone, before any model was trained, so it does not favour the model.

## Consequences

- Thresholds are set from the budget, not at 0.5 probability.
- Results translate directly into "alerts per analyst per day" and "US$ protected".
- Every results table shows the maximum possible precision next to the actual figure.
