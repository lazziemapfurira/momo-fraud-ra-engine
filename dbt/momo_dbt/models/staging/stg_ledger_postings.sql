select posting_id, txn_id, account_id, currency, amount, fee, posted_ts
from {{ source('raw', 'ledger_postings') }}
