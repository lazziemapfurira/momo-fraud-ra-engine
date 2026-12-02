-- Daily fraud-operations KPIs for the dashboard: alert volume, hit rate, money protected, misses.
with scored as (
    select
        t.event_date,
        d.decision,
        t.is_fraud,
        t.amount_usd
    from {{ source('fraud', 'decisions') }} d
    join {{ ref('fct_transactions') }} t using (txn_id)
)

select
    event_date,
    count(*)                                                          as transactions_scored,
    count(*) filter (where decision = 'block')                        as blocked,
    count(*) filter (where decision = 'review')                       as reviewed,
    count(*) filter (where decision <> 'allow' and is_fraud)          as fraud_caught,
    count(*) filter (where decision <> 'allow' and not is_fraud)      as false_alarms,
    count(*) filter (where decision = 'allow' and is_fraud)           as fraud_missed,
    round(coalesce(sum(amount_usd) filter (where decision <> 'allow' and is_fraud), 0), 2)
                                                                      as fraud_value_caught_usd,
    round(coalesce(sum(amount_usd) filter (where decision = 'allow' and is_fraud), 0), 2)
                                                                      as fraud_value_missed_usd,
    round(
        (count(*) filter (where decision <> 'allow' and is_fraud))::numeric
        / nullif(count(*) filter (where decision <> 'allow'), 0), 4
    )                                                                 as alert_precision,
    round(
        (count(*) filter (where decision <> 'allow' and is_fraud))::numeric
        / nullif(count(*) filter (where is_fraud), 0), 4
    )                                                                 as fraud_capture_rate
from scored
group by event_date
