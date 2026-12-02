-- Optional: only needed if you also load the real PaySim CSV from Kaggle
-- (python -m momo_fraud.ingest.load_paysim). The main pipeline uses the simulator.

CREATE TABLE IF NOT EXISTS raw.paysim (
    txn_id            BIGINT PRIMARY KEY,
    step              INTEGER        NOT NULL,
    type              VARCHAR(10)    NOT NULL,
    amount            NUMERIC(18, 2) NOT NULL,
    name_orig         VARCHAR(20)    NOT NULL,
    old_balance_orig  NUMERIC(18, 2),
    new_balance_orig  NUMERIC(18, 2),
    name_dest         VARCHAR(20)    NOT NULL,
    old_balance_dest  NUMERIC(18, 2),
    new_balance_dest  NUMERIC(18, 2),
    is_fraud          SMALLINT       NOT NULL,
    is_flagged_fraud  SMALLINT       NOT NULL,
    loaded_at         TIMESTAMPTZ    NOT NULL DEFAULT now()
);
