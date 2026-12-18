-- Loads the catalog and the analytics-zone extracts of the data lake
-- (written by gen/build_lake.py). Run from the project root after 04.
SET search_path TO careshield, public, extensions;   -- extensions: schema used by Supabase
BEGIN;
TRUNCATE state_risk_factor, risk_measure, cancer_incidence_stat, state_population, data_asset RESTART IDENTITY CASCADE;
\copy data_asset(data_asset_id, asset_name, source_org, source_url, lake_zone, storage_uri, file_format, geographic_level, period_start_year, period_end_year, refresh_frequency, license, schema_json, row_count, sha256, derived_from_id, ingested_at, data_steward) FROM 'data/lake_load/data_asset.csv' WITH (FORMAT csv, HEADER true, NULL '')
\copy risk_measure FROM 'data/lake_load/risk_measure.csv' WITH (FORMAT csv, HEADER true, NULL '')
\copy state_population(state_code, data_year, population, population_65_plus, pct_65_plus, median_household_income, data_asset_id) FROM 'data/lake_load/state_population.csv' WITH (FORMAT csv, HEADER true, NULL '')
\copy cancer_incidence_stat(state_code, cancer_type_code, data_year, incidence_count, age_adjusted_rate, data_asset_id) FROM 'data/lake_load/cancer_incidence_stat.csv' WITH (FORMAT csv, HEADER true, NULL '')
\copy state_risk_factor(state_code, data_year, measure_code, measure_value, county_count, data_asset_id) FROM 'data/lake_load/state_risk_factor.csv' WITH (FORMAT csv, HEADER true, NULL '')
COMMIT;
SELECT setval(pg_get_serial_sequence('careshield.data_asset', 'data_asset_id'), (SELECT max(data_asset_id) FROM data_asset));
