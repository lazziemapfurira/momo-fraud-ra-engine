-- Switch-to-ledger reconciliation straight from the raw tables (no dbt needed).
-- Every successful transaction should have exactly one ledger posting with the same amount.
with postings as (
    select txn_id, count(*) as n, sum(amount) as posted_amount
    from raw.ledger_postings
    group by txn_id
)
select
    case
        when p.n is null then 'missing_posting'
        when p.n > 1 then 'duplicate_posting'
        else 'amount_mismatch'
    end                             as break_type,
    t.currency,
    count(*)                        as cases,
    round(sum(t.amount), 2)         as txn_value_native
from raw.transactions t
left join postings p using (txn_id)
where p.n is null or p.n > 1 or abs(p.posted_amount - t.amount) > 0.005
group by 1, 2
order by 1, 2;
