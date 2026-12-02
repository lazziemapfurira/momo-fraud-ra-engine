-- One row per wallet holder, with activity totals for the month.
with activity as (
    select
        account_id,
        count(*)                          as txn_count,
        sum(amount_usd)                   as value_usd,
        count(distinct device_id)         as devices_used,
        max(event_ts)                     as last_txn_ts
    from {{ ref('fct_transactions') }}
    group by account_id
)

select
    s.account_id,
    s.msisdn,
    s.province,
    s.registered_on,
    s.kyc_tier,
    s.has_smartphone,
    coalesce(a.txn_count, 0)   as txn_count,
    coalesce(a.value_usd, 0)   as value_usd,
    coalesce(a.devices_used, 0) as devices_used,
    a.last_txn_ts,
    exists (
        select 1 from {{ ref('stg_sim_swaps') }} w where w.msisdn = s.msisdn
    )                          as had_sim_swap
from {{ ref('stg_subscribers') }} s
left join activity a using (account_id)
