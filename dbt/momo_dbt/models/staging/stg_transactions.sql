-- Phase 1 starting point. Extend with the Zimbabwe synthetic layer in int_transactions_enriched.
select
    txn_id,
    step                                   as event_hour,
    type                                   as txn_type,
    amount,
    name_orig                              as sender_account,
    name_dest                              as receiver_account,
    old_balance_orig,
    new_balance_orig,
    old_balance_dest,
    new_balance_dest,
    is_fraud::boolean                      as is_fraud,
    is_flagged_fraud::boolean              as is_flagged_by_simulator_rule
from {{ source('raw', 'paysim') }}
