select agent_id, province, onboarded_on
from {{ source('raw', 'agents') }}
