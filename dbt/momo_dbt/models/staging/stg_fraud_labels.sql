select txn_id, reported_ts, outcome
from {{ source('raw', 'fraud_labels') }}
