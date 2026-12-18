-- =====================================================================
-- CareShield - schema tests. Each negative test tries to break one rule
-- and must be rejected; the result is printed as PASS or FAIL.
-- =====================================================================
SET search_path TO careshield, public, extensions;   -- extensions: schema used by Supabase
\set QUIET on
SET client_min_messages TO notice;

CREATE OR REPLACE FUNCTION expect_error(test_name text, stmt text) RETURNS text AS $$
BEGIN
    BEGIN
        EXECUTE stmt;
        SET CONSTRAINTS ALL IMMEDIATE;          -- fire deferred constraint triggers now
    EXCEPTION WHEN others THEN
        RETURN format('PASS  %s  -> rejected: %s', test_name, split_part(SQLERRM, E'\n', 1));
    END;
    RAISE EXCEPTION 'rollback marker';
EXCEPTION WHEN raise_exception THEN
    IF SQLERRM = 'rollback marker' THEN RETURN format('FAIL  %s  -> statement was accepted', test_name); END IF;
    RETURN format('PASS  %s  -> rejected: %s', test_name, SQLERRM);
END $$ LANGUAGE plpgsql;

\echo '--- Negative tests (business rules) ---'
SELECT expect_error('A.2-1 policy from a declined application', format(
  $q$INSERT INTO policy VALUES ('CS-99999991', %s, 'NY', DATE '2026-01-01', DATE '2031-01-01', 'ACTIVE', 'MONTHLY', 30, NULL)$q$,
  (SELECT application_id FROM application WHERE application_status = 'DECLINED' LIMIT 1)));

SELECT expect_error('A.2-2 policy without owner, payer and insured', format(
  $q$INSERT INTO policy VALUES ('CS-99999992', %s, 'NY', DATE '2026-11-01', DATE '2031-11-01', 'ACTIVE', 'MONTHLY', 30, NULL)$q$,
  (SELECT a.application_id FROM application a LEFT JOIN policy p USING (application_id)
    WHERE a.application_status = 'APPROVED' AND p.policy_number IS NULL LIMIT 1)));

SELECT expect_error('A.2-2 second current owner on a policy', format(
  $q$INSERT INTO policy_party VALUES ('%s', %s, 'OWNER', 'OTHER', DATE '2026-06-01', NULL)$q$,
  (SELECT policy_number FROM policy LIMIT 1),
  (SELECT customer_id FROM customer WHERE customer_id NOT IN
      (SELECT customer_id FROM policy_party WHERE policy_number = (SELECT policy_number FROM policy LIMIT 1)) LIMIT 1)));

SELECT expect_error('A.2-3 claim for a customer who is not insured on the policy', format(
  $q$INSERT INTO claim (claim_number, policy_number, insured_customer_id, cancer_type_code, diagnosis_date, filed_date, claimed_amount)
     VALUES ('CL-99999993', '%s', %s, 'LUNG', DATE '2026-05-01', DATE '2026-05-10', 25000)$q$,
  (SELECT policy_number FROM policy LIMIT 1),
  (SELECT customer_id FROM customer WHERE customer_id NOT IN
      (SELECT customer_id FROM policy_party WHERE policy_number = (SELECT policy_number FROM policy LIMIT 1)) LIMIT 1)));

SELECT expect_error('A.2-4 approve a cancer type not covered by the Basic plan', format(
  $q$INSERT INTO claim (claim_number, policy_number, insured_customer_id, cancer_type_code, diagnosis_date, filed_date,
                        claimed_amount, approved_amount, claim_status)
     VALUES ('CL-99999994', '%s', %s, 'LEUK', DATE '2026-09-01', DATE '2026-09-05', 10000, 10000, 'APPROVED')$q$,
  pp.policy_number, pp.customer_id))
  FROM policy_party pp JOIN v_policy_plan vp USING (policy_number)
 WHERE vp.plan_name = 'Basic' AND vp.product_code = 'CS-LS' AND pp.party_role_code = 'INSURED'
   AND vp.effective_date < DATE '2026-05-01' AND vp.policy_status = 'ACTIVE' LIMIT 1;

SELECT expect_error('A.2-4 approve a diagnosis inside the waiting period', format(
  $q$INSERT INTO claim (claim_number, policy_number, insured_customer_id, cancer_type_code, diagnosis_date, filed_date,
                        claimed_amount, approved_amount, claim_status)
     VALUES ('CL-99999995', '%s', %s, 'LUNG', DATE '%s' + 5, DATE '%s' + 10, 25000, 25000, 'APPROVED')$q$,
  pp.policy_number, pp.customer_id, vp.effective_date, vp.effective_date))
  FROM policy_party pp JOIN v_policy_plan vp USING (policy_number)
 WHERE vp.plan_name = 'Standard' AND pp.party_role_code = 'INSURED' AND vp.effective_date < DATE '2026-09-01' LIMIT 1;

SELECT expect_error('A.2-5 approved amount above the benefit', format(
  $q$UPDATE claim SET approved_amount = approved_amount + 1 WHERE claim_number = '%s'$q$,
  (SELECT claim_number FROM claim WHERE claim_status = 'APPROVED' LIMIT 1)));

SELECT expect_error('A.2-5 benefit payment above the approved amount', format(
  $q$INSERT INTO claim_payment (claim_number, payment_date, payment_amount, payment_method)
     VALUES ('%s', DATE '2026-10-30', 1, 'ACH')$q$,
  (SELECT c.claim_number FROM claim c WHERE c.claim_status = 'PAID'
      AND (SELECT sum(payment_amount) FROM claim_payment cp WHERE cp.claim_number = c.claim_number) = c.approved_amount LIMIT 1)));

SELECT expect_error('A.2-5 benefit payment on a denied claim', format(
  $q$INSERT INTO claim_payment (claim_number, payment_date, payment_amount, payment_method)
     VALUES ('%s', DATE '2026-10-30', 100, 'ACH')$q$,
  (SELECT claim_number FROM claim WHERE claim_status = 'DENIED' LIMIT 1)));

SELECT expect_error('A.2-6 overlapping address periods', format(
  $q$INSERT INTO customer_address VALUES (%s, DATE '%s' + 1, '1 Test St', NULL, 'Albany', 'NY', '12201', NULL)$q$,
  ca.customer_id, ca.start_date))
  FROM customer_address ca WHERE ca.end_date IS NULL LIMIT 1;

SELECT expect_error('Domain check: invalid ZIP code', format(
  $q$UPDATE customer_address SET zip_code = '1234A' WHERE customer_id = %s$q$, (SELECT min(customer_id) FROM customer)));

SELECT expect_error('One invoice per policy and billing period', format(
  $q$INSERT INTO invoice SELECT 'INV-999999999', policy_number, billing_period_start, billing_period_end, due_date, amount_due, 'OPEN'
       FROM invoice WHERE invoice_number = '%s'$q$, (SELECT min(invoice_number) FROM invoice)));

\echo '--- Positive tests ---'
-- Scenario S5: a claim that is not covered can be recorded and denied
BEGIN;
INSERT INTO claim (claim_number, policy_number, insured_customer_id, cancer_type_code, diagnosis_date, filed_date, claimed_amount)
SELECT 'CL-99999996', pp.policy_number, pp.customer_id, 'LEUK', DATE '2026-09-01', DATE '2026-09-05', 10000
  FROM policy_party pp JOIN v_policy_plan vp USING (policy_number)
 WHERE vp.plan_name = 'Basic' AND vp.product_code = 'CS-LS' AND pp.party_role_code = 'INSURED'
   AND vp.effective_date < DATE '2026-05-01' AND vp.policy_status = 'ACTIVE' LIMIT 1;
INSERT INTO claim_status_history VALUES ('CL-99999996', '2026-09-05 10:00', 'SUBMITTED', 'Claim received', NULL),
                                        ('CL-99999996', '2026-09-12 15:00', 'DENIED', 'Cancer type not in plan', 9);
SELECT 'PASS  S5 uncovered claim recorded, status synced to ' || claim_status AS result FROM claim WHERE claim_number = 'CL-99999996';
ROLLBACK;

-- Scenario S1: policy, parties and first invoice in one transaction (deferred A.2-2)
BEGIN;
INSERT INTO policy
SELECT 'CS-99999997', a.application_id, 'NY', GREATEST(a.decision_date, DATE '2026-11-01'), DATE '2031-11-01', 'ACTIVE', 'MONTHLY', a.quoted_monthly_premium, NULL
  FROM application a LEFT JOIN policy p USING (application_id)
 WHERE a.application_status = 'APPROVED' AND p.policy_number IS NULL LIMIT 1;
INSERT INTO policy_party
SELECT 'CS-99999997', a.customer_id, r, 'SELF', DATE '2026-11-01', NULL
  FROM policy p JOIN application a USING (application_id), unnest(ARRAY['OWNER','PAYER','INSURED']) r
 WHERE p.policy_number = 'CS-99999997';
SET CONSTRAINTS ALL IMMEDIATE;
SELECT 'PASS  S1 new policy with owner, payer and insured accepted' AS result;
ROLLBACK;

\echo '--- Row counts ---'
SELECT relname AS table_name, n_live_tup AS rows
  FROM pg_stat_user_tables WHERE schemaname = 'careshield' ORDER BY relname;

\echo '--- Claims by residence state (rule A.2-6 view) ---'
SELECT residence_state_code, count(*) AS claims,
       count(*) FILTER (WHERE claim_status IN ('APPROVED','PAID')) AS approved_or_paid
  FROM v_claim_residence GROUP BY 1 ORDER BY 2 DESC;

\echo '--- Documents linked to claims (structured <-> unstructured) ---'
SELECT claim_number, purpose, extracted_icd10, extracted_diagnosis_date = diagnosis_date AS date_matches
  FROM v_claim_documents WHERE purpose = 'PATHOLOGY_REPORT' ORDER BY claim_number LIMIT 5;

\echo '--- JSONB search: pathology reports with stage IV extracted by OCR ---'
SELECT count(*) AS stage_iv_reports FROM document WHERE extracted @> '{"stage": "IV"}';

DROP FUNCTION expect_error(text, text);
