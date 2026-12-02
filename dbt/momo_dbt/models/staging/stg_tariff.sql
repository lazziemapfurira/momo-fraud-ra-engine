select txn_type, currency, band_min, band_max, fee_fixed, fee_pct
from {{ source('raw', 'tariff') }}
