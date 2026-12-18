-- =====================================================================
-- CareShield - tables that receive machine learning results (Part III)
-- model_run, model_run_input and claims_forecast already exist (Part II).
-- =====================================================================
SET search_path TO careshield, public, extensions;   -- extensions: schema used by Supabase
DROP VIEW IF EXISTS v_claims_forecast_latest;
-- Expected claim counts per state and cancer type are small fractions;
-- one decimal (Part II) would round most of them to 0.0
ALTER TABLE claims_forecast ALTER COLUMN predicted_claim_count TYPE NUMERIC(10,3);

-- Risk score and segment of each state, written by the county models
CREATE TABLE IF NOT EXISTS state_risk_score (
    model_run_id              INTEGER       NOT NULL REFERENCES model_run ON DELETE CASCADE,
    state_code                CHAR(2)       NOT NULL REFERENCES state,
    predicted_cancer_pct      NUMERIC(5,2),             -- population-weighted county prediction
    observed_cancer_pct       NUMERIC(5,2),
    risk_index                NUMERIC(5,3),             -- predicted / national average (1.000 = average)
    dominant_segment          SMALLINT,                 -- k-means segment holding most adults
    pct_adults_high_risk_seg  NUMERIC(5,2),             -- share of adults in the highest-risk segment
    PRIMARY KEY (model_run_id, state_code)
);

-- Segment definitions found by clustering (one row per segment and run)
CREATE TABLE IF NOT EXISTS risk_segment (
    model_run_id   INTEGER      NOT NULL REFERENCES model_run ON DELETE CASCADE,
    segment_no     SMALLINT     NOT NULL,
    segment_name   VARCHAR(60)  NOT NULL,
    counties       INTEGER      NOT NULL,
    adults         BIGINT       NOT NULL,
    profile        JSONB        NOT NULL,                -- mean value of every clustering feature
    PRIMARY KEY (model_run_id, segment_no)
);

-- Latest model output per state, as the application and dashboards read it
CREATE OR REPLACE VIEW v_state_risk_latest AS
SELECT DISTINCT ON (s.state_code) s.*, m.model_name, m.model_version, m.run_ts
  FROM state_risk_score s JOIN model_run m USING (model_run_id)
 ORDER BY s.state_code, m.run_ts DESC;

CREATE OR REPLACE VIEW v_claims_forecast_latest AS
SELECT f.*, m.model_name, m.model_version, m.run_ts
  FROM claims_forecast f JOIN model_run m USING (model_run_id)
 WHERE m.run_ts = (SELECT max(run_ts) FROM model_run WHERE model_name = m.model_name);

