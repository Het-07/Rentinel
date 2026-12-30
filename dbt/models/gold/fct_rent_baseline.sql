-- One asking rent per city, bedroom count and quarter. Apartments are preferred over houses,
-- because most rental listings are apartments.
select
    cma,
    bedrooms,
    quarter,
    asking_rent,
    unit_type,
    status,
    loaded_at
from {{ ref('stg_statcan_rents') }}
where asking_rent is not null
qualify row_number() over (
    partition by cma, bedrooms, quarter
    order by is_apartment desc, unit_type
) = 1
