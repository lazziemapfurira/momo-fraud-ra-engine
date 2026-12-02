select merchant_id, province, category
from {{ source('raw', 'merchants') }}
