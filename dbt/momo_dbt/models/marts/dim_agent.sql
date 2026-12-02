-- One row per agent, with cash-in/cash-out activity.
with ops as (
    select
        counterparty_id                                              as agent_id,
        count(*) filter (where txn_type = 'CASH_OUT')                as cash_outs,
        count(*) filter (where txn_type = 'CASH_IN')                 as cash_ins,
        sum(amount_usd) filter (where txn_type = 'CASH_OUT')         as cash_out_usd,
        count(distinct account_id) filter (where txn_type = 'CASH_OUT') as cash_out_customers,
        count(*) filter (where txn_type = 'CASH_OUT' and account_tenure_days < 90)
                                                                     as cash_outs_new_accounts
    from {{ ref('fct_transactions') }}
    where counterparty_type = 'agent'
    group by counterparty_id
)

select
    a.agent_id,
    a.province,
    a.onboarded_on,
    coalesce(o.cash_outs, 0)              as cash_outs,
    coalesce(o.cash_ins, 0)               as cash_ins,
    coalesce(o.cash_out_usd, 0)           as cash_out_usd,
    coalesce(o.cash_out_customers, 0)     as cash_out_customers,
    coalesce(o.cash_outs_new_accounts, 0) as cash_outs_new_accounts,
    round(coalesce(o.cash_outs_new_accounts, 0)::numeric / nullif(o.cash_outs, 0), 4)
                                          as share_cash_outs_new_accounts
from {{ ref('stg_agents') }} a
left join ops o using (agent_id)
