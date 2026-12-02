select swap_id, msisdn, swap_ts
from {{ source('raw', 'sim_swaps') }}
