-- Data test: every transaction date must have an exchange rate, or USD amounts go missing.
select txn_id, event_date
from {{ ref('int_transactions_enriched') }}
where zig_per_usd is null
