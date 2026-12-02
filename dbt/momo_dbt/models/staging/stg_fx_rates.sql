select rate_date, zig_per_usd
from {{ source('raw', 'fx_rates') }}
