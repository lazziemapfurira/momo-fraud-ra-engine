-- One row per transaction with USD-normalised amounts, the fee the tariff says should have
-- been charged, customer attributes and the (delayed) fraud label.
with txn as (
    select * from {{ ref('stg_transactions') }}
),

fx as (
    select * from {{ ref('stg_fx_rates') }}
),

expected_fee as (
    -- Find the tariff band each transaction falls into
    select
        t.txn_id,
        round(tf.fee_fixed + tf.fee_pct * t.amount, 2) as fee_expected
    from txn t
    join {{ ref('stg_tariff') }} tf
      on tf.txn_type = t.txn_type
     and tf.currency = t.currency
     and t.amount >= tf.band_min
     and t.amount <  tf.band_max
)

select
    t.txn_id,
    t.event_ts,
    t.event_date,
    t.event_hour_index,
    extract(hour from t.event_ts)::int                         as event_hour,
    t.account_id,
    s.msisdn,
    s.province,
    s.kyc_tier,
    (t.event_date - s.registered_on)                           as account_tenure_days,
    t.txn_type,
    t.counterparty_id,
    t.counterparty_type,
    t.channel,
    t.device_id,
    t.currency,
    t.amount,
    fx.zig_per_usd,
    case when t.currency = 'USD' then t.amount
         else round(t.amount / fx.zig_per_usd, 2) end          as amount_usd,
    t.fee_charged,
    ef.fee_expected,
    round(coalesce(ef.fee_expected, 0) - t.fee_charged, 2)     as fee_gap,
    case when t.currency = 'USD' then coalesce(ef.fee_expected, 0) - t.fee_charged
         else round((coalesce(ef.fee_expected, 0) - t.fee_charged) / fx.zig_per_usd, 2)
    end                                                        as fee_gap_usd,
    t.old_balance,
    t.new_balance,
    (l.txn_id is not null)                                     as is_fraud,
    l.reported_ts                                              as fraud_reported_ts
from txn t
join {{ ref('stg_subscribers') }} s on s.account_id = t.account_id
left join fx on fx.rate_date = t.event_date
left join expected_fee ef on ef.txn_id = t.txn_id
left join {{ ref('stg_fraud_labels') }} l on l.txn_id = t.txn_id
