# ADR 0003: Hand-written PSI drift monitoring instead of Evidently for v1

- Status: Accepted
- Date: 2026-12-02

## Context

The plan named Evidently for drift reports. Evidently is a large dependency whose API has
changed between major versions, and the laptop this runs on has limited data for downloads.

## Decision

Implement the population stability index (PSI) directly (`monitoring/drift.py`, about 20 lines
of logic) for key features and for the model score, with the usual 0.1 / 0.25 thresholds, and
combine it with the daily precision and capture-rate mart.

## Consequences

- Fully transparent: every number can be explained in an interview.
- No HTML drift dashboards; Evidently can be added later as an optional extra.
