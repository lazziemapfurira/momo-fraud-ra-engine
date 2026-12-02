select
    account_id,
    msisdn,
    province,
    registered_on,
    kyc_tier,
    has_smartphone
from {{ source('raw', 'subscribers') }}
