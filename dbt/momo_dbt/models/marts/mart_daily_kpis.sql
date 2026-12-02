-- Daily volume, value and confirmed fraud by type and currency (for the executive dashboard).
select
    event_date,
    txn_type,
    currency,
    count(*)                                         as txn_count,
    round(sum(amount_usd), 2)                        as value_usd,
    round(sum(fee_charged / case when currency = 'USD' then 1 else zig_per_usd end), 2)
                                                     as fee_revenue_usd,
    count(*) filter (where is_fraud)                 as fraud_count,
    round(coalesce(sum(amount_usd) filter (where is_fraud), 0), 2) as fraud_value_usd
from {{ ref('fct_transactions') }}
group by 1, 2, 3
