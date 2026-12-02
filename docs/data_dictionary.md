# Data dictionary

Fill in during Phase 1. Every synthetic field must state how it was generated.

## raw.paysim

| Column | Type | Description | Notes |
| --- | --- | --- | --- |
| txn_id | bigint | Row number in the source CSV | Added at load |
| step | int | Simulated hour (1 to 744) | |
| type | text | CASH_IN, CASH_OUT, DEBIT, PAYMENT, TRANSFER | Fraud only in TRANSFER and CASH_OUT |
| amount | numeric | Transaction amount in simulator currency | |
| name_orig / name_dest | text | Sender / receiver account | `M` prefix = merchant |
| old/new_balance_* | numeric | Balances before and after | Internally inconsistent; leaks the label |
| is_fraud | smallint | Ground-truth label | Target |
| is_flagged_fraud | smallint | Simulator's large-transfer rule | Baseline only, never a feature |

## Zimbabwe synthetic layer (Phase 1)

| Column | Generation method | Assumption to state |
| --- | --- | --- |
| msisdn | | |
| agent_id | | |
| device_id | | |
| sim_swap_at | | |
| channel | | |
| currency, fx_rate | | |
| fee_charged, fee_expected | | |
| province | | |
