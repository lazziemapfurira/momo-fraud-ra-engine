-- Runs automatically on the first start of the Postgres container (docker-compose mounts sql/ddl).
-- To run by hand:  psql -h localhost -p 5433 -U momo -d momo -f sql/ddl/001_schemas.sql
--
-- Schemas follow the data flow:
--   raw        untouched source extracts (switch, ledger, CRM, tariff, labels)
--   analytics  dbt staging, intermediate and marts (created by dbt)
--   features   engineered features and daily graph snapshots
--   fraud      real-time decisions and analyst labels
--   truth      the simulator's hidden answer key, used ONLY to evaluate detectors

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS features;
CREATE SCHEMA IF NOT EXISTS fraud;
CREATE SCHEMA IF NOT EXISTS truth;

-- CRM: one row per wallet holder
CREATE TABLE IF NOT EXISTS raw.subscribers (
    account_id     VARCHAR(10) PRIMARY KEY,
    msisdn         VARCHAR(15) NOT NULL UNIQUE,
    province       VARCHAR(30) NOT NULL,
    registered_on  DATE        NOT NULL,
    kyc_tier       SMALLINT    NOT NULL,
    has_smartphone BOOLEAN     NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.agents (
    agent_id     VARCHAR(10) PRIMARY KEY,
    province     VARCHAR(30) NOT NULL,
    onboarded_on DATE        NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.merchants (
    merchant_id VARCHAR(10) PRIMARY KEY,
    province    VARCHAR(30) NOT NULL,
    category    VARCHAR(20) NOT NULL
);

-- Payment switch log: what the customer did (no fraud label here, as in real life)
CREATE TABLE IF NOT EXISTS raw.transactions (
    txn_id            BIGINT PRIMARY KEY,
    event_ts          TIMESTAMP      NOT NULL,
    step              INTEGER        NOT NULL,  -- hour number since 1 Oct 2026, PaySim-style
    account_id        VARCHAR(10)    NOT NULL,
    txn_type          VARCHAR(10)    NOT NULL,  -- PAYMENT, TRANSFER, CASH_OUT, CASH_IN, DEBIT
    counterparty_id   VARCHAR(10)    NOT NULL,  -- account, merchant, agent or bank
    currency          VARCHAR(3)     NOT NULL,  -- USD or ZiG
    amount            NUMERIC(14, 2) NOT NULL,
    fee_charged       NUMERIC(12, 2) NOT NULL,
    channel           VARCHAR(5)     NOT NULL,  -- USSD, APP, AGENT
    device_id         VARCHAR(12)    NOT NULL,
    old_balance       NUMERIC(14, 2) NOT NULL,
    new_balance       NUMERIC(14, 2) NOT NULL,
    old_balance_dest  NUMERIC(14, 2),
    new_balance_dest  NUMERIC(14, 2)
);
CREATE INDEX IF NOT EXISTS ix_txn_ts ON raw.transactions (event_ts);
CREATE INDEX IF NOT EXISTS ix_txn_account ON raw.transactions (account_id);

CREATE TABLE IF NOT EXISTS raw.sim_swaps (
    swap_id BIGINT PRIMARY KEY,
    msisdn  VARCHAR(15) NOT NULL,
    swap_ts TIMESTAMP   NOT NULL
);

-- Core-banking ledger: should hold exactly one posting per successful transaction
CREATE TABLE IF NOT EXISTS raw.ledger_postings (
    posting_id BIGINT PRIMARY KEY,
    txn_id     BIGINT         NOT NULL,
    account_id VARCHAR(10)    NOT NULL,
    currency   VARCHAR(3)     NOT NULL,
    amount     NUMERIC(14, 2) NOT NULL,
    fee        NUMERIC(12, 2) NOT NULL,
    posted_ts  TIMESTAMP      NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ledger_txn ON raw.ledger_postings (txn_id);

CREATE TABLE IF NOT EXISTS raw.tariff (
    txn_type  VARCHAR(10)    NOT NULL,
    currency  VARCHAR(3)     NOT NULL,
    band_min  NUMERIC(16, 2) NOT NULL,
    band_max  NUMERIC(16, 2) NOT NULL,
    fee_fixed NUMERIC(12, 2) NOT NULL,
    fee_pct   NUMERIC(8, 5)  NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.fx_rates (
    rate_date   DATE PRIMARY KEY,
    zig_per_usd NUMERIC(10, 4) NOT NULL
);

-- Confirmed fraud cases, reported after investigation (label delay is realistic)
CREATE TABLE IF NOT EXISTS raw.fraud_labels (
    txn_id      BIGINT PRIMARY KEY,
    reported_ts TIMESTAMP   NOT NULL,
    outcome     VARCHAR(20) NOT NULL
);

-- Answer key from the simulator (evaluation only)
CREATE TABLE IF NOT EXISTS truth.fraud (txn_id BIGINT PRIMARY KEY, scenario VARCHAR(30));
CREATE TABLE IF NOT EXISTS truth.entities (entity_id VARCHAR(10), role VARCHAR(20));
CREATE TABLE IF NOT EXISTS truth.ra_issues (txn_id BIGINT, issue VARCHAR(30));

-- Phase 4: one row per scored transaction
CREATE TABLE IF NOT EXISTS fraud.decisions (
    txn_id        BIGINT PRIMARY KEY,
    scored_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    event_ts      TIMESTAMP,
    model_version VARCHAR(50)   NOT NULL,
    score         NUMERIC(8, 6) NOT NULL,
    decision      VARCHAR(10)   NOT NULL,  -- allow, review, block
    reasons       JSONB,
    latency_ms    NUMERIC(10, 3)
);

-- Phase 5: analyst outcomes from the investigator queue, fed back for retraining
CREATE TABLE IF NOT EXISTS fraud.labels (
    txn_id      BIGINT PRIMARY KEY,
    outcome     VARCHAR(20) NOT NULL,  -- confirmed_fraud, cleared
    analyst     VARCHAR(50),
    labelled_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
