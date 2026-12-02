-- Revenue assurance: every transaction charged a different fee from the tariff.
-- Positive fee_gap = under-charged (lost revenue); negative = over-charged (customer refund risk).
select
    txn_id,
    event_ts,
    event_date,
    txn_type,
    currency,
    channel,
    amount,
    fee_expected,
    fee_charged,
    fee_gap,
    fee_gap_usd,
    case
        when fee_charged = 0 and fee_expected > 0 then 'fee_not_charged'
        when fee_gap > 0 then 'fee_undercharged'
        else 'fee_overcharged'
    end as leakage_type
from {{ ref('fct_transactions') }}
where abs(fee_gap) > 0.005
