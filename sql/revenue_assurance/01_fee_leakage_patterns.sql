-- Fee leakage patterns straight from the raw tables (no dbt needed).
-- Run in pgAdmin, DBeaver or psql. Same logic as marts.mart_ra_fee_patterns.
with expected as (
    select
        t.txn_id, t.event_ts::date as event_date, t.txn_type, t.currency, t.channel, t.amount,
        t.fee_charged, tf.band_min, tf.band_max,
        round(tf.fee_fixed + tf.fee_pct * t.amount, 2) as fee_expected,
        fx.zig_per_usd
    from raw.transactions t
    join raw.tariff tf
      on tf.txn_type = t.txn_type and tf.currency = t.currency
     and t.amount >= tf.band_min and t.amount < tf.band_max
    join raw.fx_rates fx on fx.rate_date = t.event_ts::date
)
select
    txn_type, currency, channel, band_min, band_max,
    min(event_date) as first_seen,
    max(event_date) as last_seen,
    count(*)        as txns_affected,
    round(sum(fee_expected - fee_charged), 2) as leakage_native,
    round(sum((fee_expected - fee_charged) / case when currency = 'USD' then 1 else zig_per_usd end), 2)
                    as leakage_usd
from expected
where abs(fee_expected - fee_charged) > 0.005
group by 1, 2, 3, 4, 5
order by leakage_usd desc;
