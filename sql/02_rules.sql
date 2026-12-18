-- =====================================================================
-- CareShield - cross-table business rules (Part I, Appendix A.2)
-- Rules that a single CHECK or FOREIGN KEY cannot express are enforced
-- here with triggers. Rule A.2-6 is the exclusion constraint on
-- customer_address in 01_schema.sql.
-- =====================================================================
SET search_path TO careshield, public, extensions;   -- extensions: schema used by Supabase

-- ---------------------------------------------------------------------
-- A.2-1  A policy is issued only from an APPROVED application, on or
--        after the decision date. (The plan now comes from the
--        application itself, so the "same plan" part holds by design.)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_policy_check_application() RETURNS trigger AS $$
DECLARE a application%ROWTYPE;
BEGIN
    SELECT * INTO a FROM application WHERE application_id = NEW.application_id;
    IF a.application_status <> 'APPROVED' THEN
        RAISE EXCEPTION 'A.2-1: application % is %, not APPROVED', a.application_id, a.application_status;
    END IF;
    IF NEW.effective_date < a.decision_date THEN
        RAISE EXCEPTION 'A.2-1: policy % starts before the approval date %', NEW.policy_number, a.decision_date;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER policy_check_application
    BEFORE INSERT OR UPDATE OF application_id, effective_date ON policy
    FOR EACH ROW EXECUTE FUNCTION trg_policy_check_application();

-- ---------------------------------------------------------------------
-- A.2-2  Every policy has one owner, one payer and at least one insured.
--        Checked at COMMIT (deferred), so the policy and its parties can
--        be inserted in one transaction in any order.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_policy_check_parties() RETURNS trigger AS $$
DECLARE pn VARCHAR(12) := COALESCE(NEW.policy_number, OLD.policy_number);
BEGIN
    IF NOT EXISTS (SELECT 1 FROM policy WHERE policy_number = pn) THEN
        RETURN NULL;                      -- policy deleted in the same transaction
    END IF;
    IF (SELECT count(*) FROM policy_party WHERE policy_number = pn AND party_role_code = 'OWNER'   AND end_date IS NULL) <> 1
    OR (SELECT count(*) FROM policy_party WHERE policy_number = pn AND party_role_code = 'PAYER'   AND end_date IS NULL) <> 1
    OR (SELECT count(*) FROM policy_party WHERE policy_number = pn AND party_role_code = 'INSURED' AND end_date IS NULL) < 1 THEN
        RAISE EXCEPTION 'A.2-2: policy % needs one owner, one payer and at least one insured', pn;
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER policy_parties_complete
    AFTER INSERT ON policy DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION trg_policy_check_parties();
CREATE CONSTRAINT TRIGGER policy_party_change
    AFTER UPDATE OR DELETE ON policy_party DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION trg_policy_check_parties();

-- ---------------------------------------------------------------------
-- A.2-3 (date part), A.2-4, A.2-5
--   A claim may be FILED for any insured party of the policy, but it can
--   only reach APPROVED or PAID when
--     - the insured was a party of the policy on the diagnosis date,
--     - the cancer type is covered by the policy's plan,
--     - the diagnosis falls after the waiting period and while the
--       policy is in force, and
--     - approved_amount <= benefit amount of that cancer type.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION claim_coverage_problem(c claim) RETURNS text AS $$
DECLARE
    p   policy%ROWTYPE;
    pl  plan%ROWTYPE;
    ben NUMERIC;
BEGIN
    SELECT * INTO p FROM policy WHERE policy_number = c.policy_number;
    SELECT pl2.* INTO pl FROM application a JOIN plan pl2 ON pl2.plan_id = a.plan_id
     WHERE a.application_id = p.application_id;
    IF NOT EXISTS (SELECT 1 FROM policy_party pp
                    WHERE pp.policy_number = c.policy_number AND pp.customer_id = c.insured_customer_id
                      AND pp.party_role_code = 'INSURED'
                      AND c.diagnosis_date >= pp.start_date
                      AND (pp.end_date IS NULL OR c.diagnosis_date < pp.end_date)) THEN
        RETURN 'insured was not covered by the policy on the diagnosis date';
    END IF;
    SELECT benefit_amount INTO ben FROM plan_coverage
     WHERE plan_id = pl.plan_id AND cancer_type_code = c.cancer_type_code;
    IF ben IS NULL THEN
        RETURN format('cancer type %s is not covered by plan %s', c.cancer_type_code, pl.plan_name);
    END IF;
    IF c.diagnosis_date < p.effective_date + pl.waiting_period_days THEN
        RETURN 'diagnosis falls inside the waiting period';
    END IF;
    IF c.diagnosis_date >= p.term_end_date
       OR (p.cancellation_date IS NOT NULL AND c.diagnosis_date >= p.cancellation_date) THEN
        RETURN 'policy was not in force on the diagnosis date';
    END IF;
    IF c.approved_amount IS NULL OR c.approved_amount > ben THEN
        RETURN format('approved amount must be set and may not exceed the benefit of %s', ben);
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION trg_claim_check() RETURNS trigger AS $$
DECLARE problem text;
BEGIN
    IF NEW.claim_status IN ('APPROVED','PAID') THEN
        problem := claim_coverage_problem(NEW);
        IF problem IS NOT NULL THEN
            RAISE EXCEPTION 'A.2-4/5: claim % cannot be %: %', NEW.claim_number, NEW.claim_status, problem;
        END IF;
    END IF;
    IF NEW.claim_status = 'DENIED' AND COALESCE(NEW.approved_amount, 0) <> 0 THEN
        RAISE EXCEPTION 'claim %: a denied claim has no approved amount', NEW.claim_number;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER claim_check
    BEFORE INSERT OR UPDATE ON claim
    FOR EACH ROW EXECUTE FUNCTION trg_claim_check();

-- ---------------------------------------------------------------------
-- Step D1: claim.claim_status is a controlled copy of the latest row of
-- claim_status_history, so screens and reports do not need a MAX() query.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_status_history_sync() RETURNS trigger AS $$
BEGIN
    UPDATE claim c
       SET claim_status = h.claim_status
      FROM (SELECT claim_status FROM claim_status_history
             WHERE claim_number = NEW.claim_number
             ORDER BY status_change_ts DESC LIMIT 1) h
     WHERE c.claim_number = NEW.claim_number
       AND c.claim_status IS DISTINCT FROM h.claim_status;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER status_history_sync
    AFTER INSERT ON claim_status_history
    FOR EACH ROW EXECUTE FUNCTION trg_status_history_sync();

-- ---------------------------------------------------------------------
-- A.2-5 (payment part): benefits are paid only on approved claims and
-- their total never exceeds the approved amount.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_claim_payment_check() RETURNS trigger AS $$
DECLARE c claim%ROWTYPE; paid NUMERIC;
BEGIN
    SELECT * INTO c FROM claim WHERE claim_number = NEW.claim_number;
    IF c.claim_status NOT IN ('APPROVED','PAID') THEN
        RAISE EXCEPTION 'A.2-5: claim % is %, benefits can only be paid on approved claims', c.claim_number, c.claim_status;
    END IF;
    SELECT COALESCE(sum(payment_amount), 0) INTO paid FROM claim_payment
     WHERE claim_number = NEW.claim_number AND claim_payment_id <> COALESCE(NEW.claim_payment_id, -1);
    IF paid + NEW.payment_amount > c.approved_amount THEN
        RAISE EXCEPTION 'A.2-5: payments on claim % would exceed the approved amount %', c.claim_number, c.approved_amount;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER claim_payment_check
    BEFORE INSERT OR UPDATE ON claim_payment
    FOR EACH ROW EXECUTE FUNCTION trg_claim_payment_check();
