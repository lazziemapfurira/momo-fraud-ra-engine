# ADR 0001: Optimise for precision at a fixed alert budget

- Status: Accepted
- Date: 2026-11-30

## Context

Fraud is rare (about 0.13% of PaySim transactions; confirm in EDA). A fraud team can only
review a fixed number of alerts per day. AUC rewards ranking quality across all thresholds,
most of which an operator would never use.

## Decision

The headline metric is **precision and fraud value caught at a fixed alert budget**
(starting at the top 0.5% of transactions by score). AUC-PR is reported as a secondary metric.
Rules and models are always compared at the same budget.

## Consequences

- Thresholds are set from the budget, not at 0.5 probability.
- Results translate directly into "cases per analyst per day" and "US$ protected".
- The budget is a parameter; sensitivity at 0.25% and 1% is reported too.
