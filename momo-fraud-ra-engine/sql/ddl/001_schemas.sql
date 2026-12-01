-- Runs automatically on the first start of the Postgres container.
-- Schemas follow the data flow: raw -> (dbt) analytics -> fraud decisions / revenue assurance.

CREATE SCHEMA IF NOT EXISTS raw;        -- untouched source data
CREATE SCHEMA IF NOT EXISTS analytics;  -- dbt staging, intermediate and marts
CREATE SCHEMA IF NOT EXISTS fraud;      -- real-time decisions and analyst labels
CREATE SCHEMA IF NOT EXISTS ra;         -- revenue assurance results

-- PaySim, renamed to snake_case. txn_id is added during load (row order in the CSV).
CREATE TABLE IF NOT EXISTS raw.paysim (
    txn_id            BIGINT PRIMARY KEY,
    step              INTEGER        NOT NULL,  -- 1 step = 1 simulated hour
    type              VARCHAR(10)    NOT NULL,  -- CASH_IN, CASH_OUT, DEBIT, PAYMENT, TRANSFER
    amount            NUMERIC(18, 2) NOT NULL,
    name_orig         VARCHAR(20)    NOT NULL,
    old_balance_orig  NUMERIC(18, 2),
    new_balance_orig  NUMERIC(18, 2),
    name_dest         VARCHAR(20)    NOT NULL,
    old_balance_dest  NUMERIC(18, 2),
    new_balance_dest  NUMERIC(18, 2),
    is_fraud          SMALLINT       NOT NULL,
    is_flagged_fraud  SMALLINT       NOT NULL,  -- simple rule in the simulator: baseline only, never a feature
    loaded_at         TIMESTAMPTZ    NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_paysim_step ON raw.paysim (step);
CREATE INDEX IF NOT EXISTS ix_paysim_orig ON raw.paysim (name_orig);
CREATE INDEX IF NOT EXISTS ix_paysim_dest ON raw.paysim (name_dest);

-- Phase 4: one row per scored transaction
CREATE TABLE IF NOT EXISTS fraud.decisions (
    txn_id        BIGINT PRIMARY KEY,
    scored_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    model_version VARCHAR(50)   NOT NULL,
    score         NUMERIC(6, 5) NOT NULL,
    decision      VARCHAR(10)   NOT NULL,  -- allow, review, block
    reasons       JSONB,                   -- top SHAP / rule reasons
    latency_ms    NUMERIC(8, 2)
);

-- Phase 5: analyst outcomes, fed back for retraining
CREATE TABLE IF NOT EXISTS fraud.labels (
    txn_id      BIGINT PRIMARY KEY REFERENCES fraud.decisions (txn_id),
    outcome     VARCHAR(20) NOT NULL,      -- confirmed_fraud, cleared
    analyst     VARCHAR(50),
    labelled_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
