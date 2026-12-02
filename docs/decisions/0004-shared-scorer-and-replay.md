# ADR 0004: One scorer for API, Kafka consumer and replay; Redpanda for Kafka

- Status: Accepted
- Date: 2026-12-02

## Context

Real-time fraud scoring fails quietly when training features and live features are computed
by different code ("training/serving skew"). The build environment could not run a Kafka broker.

## Decision

- A single `Scorer` (feature engine, graph snapshot, model, compiled rules, reason codes) is
  used by the FastAPI service, the Kafka consumer and a broker-free replay tool.
- The feature engine is the same class that built the training data, replayed in time order.
- Redpanda (Kafka API, single container) is the broker in `docker-compose.yml`. The consumer's
  message handling is separated from Kafka so it is unit-tested with fake messages.
- Rules are compiled once to Python bytecode with no builtins, instead of `pandas.eval` per
  transaction (about 100x faster: 0.16 ms per transaction).

## Consequences

- The replay tool gives the same decisions as a live stream and runs on any laptop.
- The Kafka path is tested at the logic level here; run it end to end with Docker on your
  machine (`docs/LEARNING_GUIDE.md`, step 9).
