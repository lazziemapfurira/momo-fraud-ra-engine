-- Group fee leakage into patterns an analyst can investigate: which product, currency, channel
-- and tariff band, since when, how often and how much. Systematic faults (a bad tariff update,
-- a system outage) show up as one dense pattern rather than scattered single transactions.
with leak as (
    select
        l.*,
        t.band_min,
        t.band_max
    from {{ ref('mart_ra_fee_leakage') }} l
    left join {{ ref('stg_tariff') }} t
      on t.txn_type = l.txn_type
     and t.currency = l.currency
     and l.amount >= t.band_min
     and l.amount <  t.band_max
),

volume as (
    select txn_type, currency, channel, count(*) as segment_txns
    from {{ ref('fct_transactions') }}
    group by 1, 2, 3
)

select
    leak.txn_type,
    leak.currency,
    leak.channel,
    leak.leakage_type,
    leak.band_min,
    leak.band_max,
    min(leak.event_date)                       as first_seen,
    max(leak.event_date)                       as last_seen,
    count(*)                                   as txns_affected,
    round(count(*)::numeric / max(v.segment_txns), 4) as share_of_segment,
    round(sum(leak.fee_gap), 2)                as leakage_native,
    round(sum(leak.fee_gap_usd), 2)            as leakage_usd
from leak
join volume v using (txn_type, currency, channel)
group by 1, 2, 3, 4, 5, 6
order by leakage_usd desc
