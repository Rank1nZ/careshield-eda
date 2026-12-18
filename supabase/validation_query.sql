-- Data-quality validation run in the Supabase SQL Editor on the cloud table
-- public.state_population (ACS 2023 5-Year, loaded from
-- acs_2023_state_population_socioeconomic.csv). Result: 51, 51, 0, 0.
SELECT
    COUNT(*) AS total_records,
    COUNT(DISTINCT state_fips) AS geographic_units,
    COUNT(*) FILTER (
        WHERE total_population IS NULL
           OR population_65_plus IS NULL
           OR pct_65_plus IS NULL
           OR median_household_income IS NULL
    ) AS missing_records,
    COUNT(*) FILTER (
        WHERE state_fips = '72'
    ) AS puerto_rico_records
FROM public.state_population
WHERE data_year = 2023;
