-- One table for the revenue assurance dashboard: every issue type, count and value in USD.
select
    'fee' as area,
    leakage_type as issue,
    currency,
    count(*) as cases,
    round(sum(fee_gap_usd), 2) as value_usd
from {{ ref('mart_ra_fee_leakage') }}
group by 1, 2, 3

union all

select
    'ledger' as area,
    break_type as issue,
    currency,
    count(*) as cases,
    round(sum(exposure_usd), 2) as value_usd
from {{ ref('mart_ra_ledger_breaks') }}
group by 1, 2, 3
