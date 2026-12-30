-- Asking rents with clean types, city names and bedroom counts.
-- Same rules as src/rentinel/data/import_statcan.py; tests/test_dbt_baselines.py compares the two.
with source as (

    select
        "REF_DATE" as quarter,
        "GEO" as geo,
        "Rental unit type" as unit_type,
        cast(nullif(trim("VALUE"), '') as double) as asking_rent,
        nullif("STATUS", '') as status,
        _loaded_at as loaded_at
    from {{ source('raw', 'statcan_rents') }}
    where "Estimates" = 'Average asking rent'  -- the table also holds paid rents

),

mapped as (

    select
        *,
        case
            -- Statistics Canada publishes this metropolitan area as two parts.
            when regexp_matches(geo, '^Ottawa.*\bOntario part\b', 'i') then 'Ottawa'
            when regexp_matches(geo, '^Ottawa.*\bQuebec part\b', 'i') then 'Gatineau'
            when regexp_matches(geo, '\bpart\b', 'i') or lower(trim(geo)) = 'canada' then null
            else nullif(trim(split_part(
                regexp_replace(split_part(geo, ',', 1), '\((CMA|CA)\)', ''), ' - ', 1)), '')
        end as cma,
        case
            when regexp_matches(unit_type, 'total|all ', 'i') then null
            when regexp_matches(unit_type, 'bachelor|studio|no bedroom', 'i') then 0
            -- No match (e.g. "Room") must stay null. Don't cap with least(): it ignores nulls.
            when regexp_matches(unit_type, '[3-9]\s*(\+|or more)?\s*-?\s*bedroom', 'i') then 3
            else try_cast(regexp_extract(unit_type, '(\d)\s*-?\s*bedroom', 1, 'i') as integer)
        end as bedrooms,
        contains(lower(unit_type), 'apartment') as is_apartment
    from source

)

-- Rooms in shared units, totals and other partial areas have no comparable listing.
select * from mapped
where cma is not null and bedrooms is not null
