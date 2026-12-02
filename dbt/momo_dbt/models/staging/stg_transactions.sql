-- Staging: rename and type only. No joins, no business logic.
select
    txn_id,
    event_ts,
    event_ts::date                     as event_date,
    step                               as event_hour_index,
    account_id,
    txn_type,
    counterparty_id,
    case
        when counterparty_id like 'C%' then 'account'
        when counterparty_id like 'M%' then 'merchant'
        when counterparty_id like 'A%' then 'agent'
        else 'bank'
    end                                as counterparty_type,
    currency,
    amount,
    fee_charged,
    channel,
    device_id,
    old_balance,
    new_balance,
    old_balance_dest,
    new_balance_dest
from {{ source('raw', 'transactions') }}
