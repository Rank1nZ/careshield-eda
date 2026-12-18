-- =====================================================================
-- CareShield - views that join operational, external and unstructured data
-- =====================================================================
SET search_path TO careshield, public, extensions;   -- extensions: schema used by Supabase

-- Current address of every customer
CREATE OR REPLACE VIEW v_customer_current_address AS
SELECT ca.*
  FROM customer_address ca
 WHERE ca.end_date IS NULL;

-- Plan of each policy (reached through the approved application, step N2)
CREATE OR REPLACE VIEW v_policy_plan AS
SELECT p.policy_number, p.policy_status, p.effective_date, p.term_end_date,
       pl.plan_id, pl.product_code, pl.plan_name, pl.waiting_period_days
  FROM policy p
  JOIN application a ON a.application_id = p.application_id
  JOIN plan pl       ON pl.plan_id = a.plan_id;

-- Residence state of the insured on the diagnosis date (rule A.2-6)
CREATE OR REPLACE VIEW v_claim_residence AS
SELECT c.claim_number, c.policy_number, c.insured_customer_id, c.cancer_type_code,
       c.diagnosis_date, EXTRACT(YEAR FROM c.diagnosis_date)::smallint AS diagnosis_year,
       c.claim_status, c.claimed_amount, c.approved_amount,
       ca.state_code AS residence_state_code
  FROM claim c
  JOIN customer_address ca
    ON ca.customer_id = c.insured_customer_id
   AND c.diagnosis_date >= ca.start_date
   AND (ca.end_date IS NULL OR c.diagnosis_date < ca.end_date);

-- Claims per residence state, cancer type and year next to the external
-- incidence and population figures: the main input of the forecast model
CREATE OR REPLACE VIEW v_claims_vs_incidence AS
WITH claims AS (
    SELECT residence_state_code AS state_code, cancer_type_code, diagnosis_year AS data_year,
           count(*) AS claim_count,
           sum(approved_amount) FILTER (WHERE claim_status IN ('APPROVED','PAID')) AS approved_total
      FROM v_claim_residence
     GROUP BY 1, 2, 3)
SELECT s.state_code, s.state_name, ct.cancer_type_code, ct.cancer_type_name, i.data_year,
       COALESCE(cl.claim_count, 0) AS claim_count, cl.approved_total,
       i.incidence_count, i.age_adjusted_rate, sp.population
  FROM cancer_incidence_stat i
  JOIN state s        ON s.state_code = i.state_code
  JOIN cancer_type ct ON ct.cancer_type_code = i.cancer_type_code
  LEFT JOIN state_population sp ON sp.state_code = i.state_code AND sp.data_year = i.data_year
  LEFT JOIN claims cl ON cl.state_code = i.state_code AND cl.cancer_type_code = i.cancer_type_code
                     AND cl.data_year = i.data_year
 WHERE s.is_operating;

-- One row per state with the latest available value of each chronic-disease
-- risk factor (PLACES measures come from different BRFSS years)
CREATE OR REPLACE VIEW v_state_risk_profile AS
WITH latest AS (
    SELECT DISTINCT ON (state_code, measure_code) state_code, measure_code, measure_value, data_year
      FROM state_risk_factor
     ORDER BY state_code, measure_code, data_year DESC)
SELECT state_code,
       max(measure_value) FILTER (WHERE measure_code = 'CSMOKING') AS smoking_pct,
       max(measure_value) FILTER (WHERE measure_code = 'BINGE')    AS binge_drinking_pct,
       max(measure_value) FILTER (WHERE measure_code = 'LPA')      AS no_leisure_activity_pct,
       max(measure_value) FILTER (WHERE measure_code = 'SLEEP')    AS short_sleep_pct,
       max(measure_value) FILTER (WHERE measure_code = 'MHLTH')    AS mental_distress_pct,
       max(measure_value) FILTER (WHERE measure_code = 'OBESITY')  AS obesity_pct,
       max(measure_value) FILTER (WHERE measure_code = 'DIABETES') AS diabetes_pct,
       max(measure_value) FILTER (WHERE measure_code = 'CHD')      AS coronary_heart_pct,
       max(measure_value) FILTER (WHERE measure_code = 'CANCER')   AS cancer_prevalence_pct,
       max(measure_value) FILTER (WHERE measure_code = 'AQI_MED')  AS median_aqi,
       min(data_year) AS oldest_year_used, max(data_year) AS newest_year_used
  FROM latest
 GROUP BY state_code;

-- Claim documents with the fields extracted from them, for claim review
CREATE OR REPLACE VIEW v_claim_documents AS
SELECT cd.claim_number, cd.purpose, d.document_id, d.storage_uri, d.media_type,
       d.extracted ->> 'icd10_code'     AS extracted_icd10,
       (d.extracted ->> 'diagnosis_date')::date AS extracted_diagnosis_date,
       c.cancer_type_code, c.diagnosis_date
  FROM claim_document cd
  JOIN document d ON d.document_id = cd.document_id
  JOIN claim c    ON c.claim_number = cd.claim_number;
