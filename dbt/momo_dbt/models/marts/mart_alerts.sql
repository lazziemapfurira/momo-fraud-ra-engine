-- One row per flagged transaction (review or block): the investigator queue and alert history.
select
    d.txn_id,
    t.event_ts,
    t.event_date,
    t.account_id,
    t.province,
    t.txn_type,
    t.channel,
    t.counterparty_id,
    t.currency,
    t.amount,
    t.amount_usd,
    d.score,
    d.decision,
    d.model_version,
    d.reasons,
    t.is_fraud                         as confirmed_fraud,
    a.outcome                          as analyst_outcome,
    a.analyst,
    a.labelled_at,
    case
        when a.outcome is not null then 'closed'
        else 'open'
    end                                as case_status
from {{ source('fraud', 'decisions') }} d
join {{ ref('fct_transactions') }} t using (txn_id)
left join {{ source('fraud', 'labels') }} a using (txn_id)
where d.decision in ('review', 'block')
