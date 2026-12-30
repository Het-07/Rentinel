select distinct
    unit_type,
    bedrooms,
    is_apartment
from {{ ref('stg_statcan_rents') }}
