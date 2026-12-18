-- =====================================================================
-- CareShield - big data analytics on Google BigQuery and BigQuery ML
-- (Project Part III, section 3.5). Run in the BigQuery console (free
-- sandbox, no credit card). Before running:
--   1. Create a dataset named careshield_lake (location US).
--   2. Create table careshield_lake.county_features  from data/county_features.csv
--      Create table careshield_lake.uscs_incidence   from data/uscs_incidence.csv
--      (Create table > Upload > CSV > Auto detect schema > header rows to skip = 1)
-- Run the steps one at a time and screenshot the results tabs.
-- =====================================================================

-- STEP 1  Extract and filter: state-level risk profile (adult-weighted) -----
SELECT state_code,
       COUNT(*)                                                     AS counties,
       SUM(adult_population)                                        AS adults,
       ROUND(SUM(CSMOKING * adult_population) / SUM(adult_population), 2) AS smoking_pct,
       ROUND(SUM(OBESITY  * adult_population) / SUM(adult_population), 2) AS obesity_pct,
       ROUND(SUM(CANCER   * adult_population) / SUM(adult_population), 2) AS cancer_pct
  FROM careshield_lake.county_features
 WHERE CANCER IS NOT NULL
 GROUP BY state_code
 ORDER BY cancer_pct DESC;

-- STEP 2  Supervised model: linear regression of county cancer prevalence ---
CREATE OR REPLACE MODEL careshield_lake.m1_cancer_linreg
OPTIONS (model_type = 'LINEAR_REG', input_label_cols = ['CANCER'],
         data_split_method = 'RANDOM', data_split_eval_fraction = 0.2,
         enable_global_explain = TRUE) AS
SELECT CANCER, CSMOKING, BINGE, LPA, OBESITY, MHLTH, SLEEP, CHD, COPD, DIABETES,
       HIGHCHOL, STROKE, pct_65_plus, median_household_income
  FROM careshield_lake.county_features
 WHERE CANCER IS NOT NULL AND CHD IS NOT NULL;

SELECT * FROM ML.EVALUATE(MODEL careshield_lake.m1_cancer_linreg);        -- r2_score, mean_absolute_error
SELECT * FROM ML.GLOBAL_EXPLAIN(MODEL careshield_lake.m1_cancer_linreg);  -- feature attributions

-- STEP 3  Unsupervised model: k-means risk segments (k = 4) -----------------
CREATE OR REPLACE MODEL careshield_lake.m2_risk_kmeans
OPTIONS (model_type = 'KMEANS', num_clusters = 4, standardize_features = TRUE,
         kmeans_init_method = 'KMEANS++') AS
SELECT CSMOKING, BINGE, LPA, OBESITY, MHLTH, SLEEP, DIABETES, CHD, COPD, CANCER
  FROM careshield_lake.county_features
 WHERE CANCER IS NOT NULL AND CHD IS NOT NULL;

SELECT * FROM ML.EVALUATE(MODEL careshield_lake.m2_risk_kmeans);          -- Davies-Bouldin index
SELECT centroid_id, feature, ROUND(numerical_value, 1) AS centroid_value
  FROM ML.CENTROIDS(MODEL careshield_lake.m2_risk_kmeans)
 ORDER BY centroid_id, feature;

-- STEP 4  Time series: ARIMA_PLUS forecast of incidence per state and type --
CREATE OR REPLACE MODEL careshield_lake.m3_incidence_arima
OPTIONS (model_type = 'ARIMA_PLUS', time_series_timestamp_col = 'year_start',
         time_series_data_col = 'crude_rate', time_series_id_col = ['state_code', 'cancer_type_code'],
         data_frequency = 'YEARLY', horizon = 4) AS
SELECT DATE(data_year, 1, 1) AS year_start, state_code, cancer_type_code, crude_rate
  FROM careshield_lake.uscs_incidence
 WHERE data_year <> 2020 AND state_code IN ('NY', 'NJ', 'PA', 'MA', 'CT') AND crude_rate IS NOT NULL;

SELECT state_code, cancer_type_code, EXTRACT(YEAR FROM forecast_timestamp) AS forecast_year,
       ROUND(forecast_value, 1) AS crude_rate, ROUND(prediction_interval_lower_bound, 1) AS lower_90,
       ROUND(prediction_interval_upper_bound, 1) AS upper_90
  FROM ML.FORECAST(MODEL careshield_lake.m3_incidence_arima, STRUCT(4 AS horizon, 0.9 AS confidence_level))
 WHERE state_code = 'NY'
 ORDER BY cancer_type_code, forecast_year;
