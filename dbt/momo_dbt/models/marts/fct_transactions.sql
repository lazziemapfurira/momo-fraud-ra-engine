{{ config(indexes=[{'columns': ['event_ts']}, {'columns': ['account_id']}]) }}

-- The main fact table used by features, rules, models and dashboards.
select * from {{ ref('int_transactions_enriched') }}
