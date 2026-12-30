-- Every city in the table, including those without a published asking rent.
select
    g.cma,
    p.province,
    g.statcan_geo,
    g.cma = 'All census metropolitan areas' as is_aggregate
from (
    select cma, min(geo) as statcan_geo
    from {{ ref('stg_statcan_rents') }}
    group by cma
) as g
left join {{ ref('cma_provinces') }} as p on p.cma = g.cma
