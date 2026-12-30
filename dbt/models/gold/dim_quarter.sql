select distinct
    quarter,
    cast(quarter || '-01' as date) as start_date,
    year(cast(quarter || '-01' as date)) as calendar_year,
    quarter(cast(quarter || '-01' as date)) as quarter_of_year
from {{ ref('stg_statcan_rents') }}
