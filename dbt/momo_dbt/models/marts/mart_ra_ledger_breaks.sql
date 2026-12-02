-- Revenue assurance: reconcile the payment switch against the core-banking ledger.
-- Every successful transaction should have exactly one posting with the same amount and fee.
with postings as (
    select
        txn_id,
        count(*)       as posting_count,
        sum(amount)    as posted_amount,
        sum(fee)       as posted_fee
    from {{ ref('stg_ledger_postings') }}
    group by txn_id
),

recon as (
    select
        t.txn_id,
        t.event_ts,
        t.event_date,
        t.account_id,
        t.txn_type,
        t.currency,
        t.amount,
        t.fee_charged,
        t.zig_per_usd,
        coalesce(p.posting_count, 0) as posting_count,
        p.posted_amount,
        p.posted_fee
    from {{ ref('fct_transactions') }} t
    left join postings p using (txn_id)
)

select
    *,
    case
        when posting_count = 0 then 'missing_posting'
        when posting_count > 1 then 'duplicate_posting'
        when abs(posted_amount - amount) > 0.005 then 'amount_mismatch'
        when abs(posted_fee - fee_charged) > 0.005 then 'fee_mismatch'
    end as break_type,
    -- Money at risk in USD: the whole transaction if unposted, the extra posting if duplicated,
    -- the difference if amounts disagree
    round(
        case
            when posting_count = 0 then amount
            when posting_count > 1 then posted_amount - amount
            else abs(posted_amount - amount)
        end / case when currency = 'USD' then 1 else zig_per_usd end, 2
    ) as exposure_usd
from recon
where posting_count <> 1
   or abs(posted_amount - amount) > 0.005
   or abs(posted_fee - fee_charged) > 0.005
