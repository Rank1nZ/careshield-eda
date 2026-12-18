"""Claims workflow with the document model in the loop.

File a claim: the pathology report is stored in the lake, the document model predicts the
cancer type, rules extract stage / ICD-10 / date, and the claim is routed to the adjuster
queue with a triage priority. Review: the adjuster confirms or corrects the extraction
(the confirmed label becomes training data for the next model version) and decides."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import selectinload

from careshield_core import config
from careshield_core.models import (Application, Claim, ClaimDocument, ClaimStatusHistory, Customer, DocumentLabel, Employee,
                                    PlanCoverage, Policy, PolicyParty)
from careshield_pipeline.documents import register_file
from careshield_pipeline.textextract import triage_priority
from . import storage
from .model_cache import champion_document_model


class ClaimError(ValueError):
    pass


def benefit_for(session, policy: Policy, cancer_type_code: str):
    return session.scalar(select(PlanCoverage.benefit_amount)
                          .join(Application, Application.plan_id == PlanCoverage.plan_id)
                          .where(Application.application_id == policy.application_id,
                                 PlanCoverage.cancer_type_code == cancer_type_code))


def least_busy_adjuster(session) -> int:
    """Adjuster with the fewest open claims (counted with the partial queue index)."""
    open_count = (select(Claim.assigned_employee_id, func.count().label("n"))
                  .where(Claim.claim_status.in_(["SUBMITTED", "UNDER_REVIEW"])).group_by(Claim.assigned_employee_id).subquery())
    return session.scalar(select(Employee.employee_id).outerjoin(open_count, open_count.c.assigned_employee_id == Employee.employee_id)
                          .where(Employee.job_role == "CLAIMS_ADJUSTER")
                          .order_by(func.coalesce(open_count.c.n, 0), Employee.employee_id).limit(1))


def file_claim(session, policy_number: str, email: str, declared_type, diagnosis_date: date, report_upload) -> Claim:
    pol = session.get(Policy, policy_number.strip().upper())
    if pol is None:
        raise ClaimError("Policy not found.")
    insured = session.scalar(select(Customer).join(PolicyParty, PolicyParty.customer_id == Customer.customer_id)
                             .where(PolicyParty.policy_number == pol.policy_number, PolicyParty.party_role_code == "INSURED",
                                    func.lower(Customer.email) == email.strip().lower()))
    if insured is None:
        raise ClaimError("This e-mail address is not an insured person of the policy.")
    if report_upload is None or not report_upload.filename:
        raise ClaimError("Please attach the pathology report.")
    number = session.scalar(select(func.next_claim_number()))
    lm = champion_document_model(session)
    path = storage.save_upload(report_upload, f"claims/{number}")
    doc = register_file(session, path, "PATHOLOGY_REPORT", lm)
    ex = doc.extracted or {}
    predicted, confidence = ex.get("cancer_type_code"), ex.get("confidence", 0.0)
    cancer_type = declared_type or predicted
    if cancer_type is None:
        raise ClaimError("The cancer type could not be read from the report; please select it.")
    priority = triage_priority(ex.get("stage"), confidence, config.CONFIDENCE_THRESHOLD)
    if declared_type and predicted and declared_type != predicted:
        priority = 3                                   # report and claimant disagree: adjuster checks first
    benefit = benefit_for(session, pol, cancer_type)
    claim = Claim(claim_number=number, policy_number=pol.policy_number, insured_customer_id=insured.customer_id,
                  cancer_type_code=cancer_type, assigned_employee_id=least_busy_adjuster(session), diagnosis_date=diagnosis_date,
                  filed_date=date.today(), claimed_amount=benefit or Decimal("1.00"), claim_status="SUBMITTED",
                  triage_priority=priority)
    session.add(claim); session.flush()
    session.add(ClaimDocument(claim_number=number, document_id=doc.document_id, purpose="PATHOLOGY_REPORT"))
    session.add(ClaimStatusHistory(claim_number=number, status_change_ts=datetime.now(), claim_status="SUBMITTED",
                                   note=f"filed online; document model: {predicted or 'n/a'} ({confidence:.0%})"))
    session.flush()
    return claim


def adjuster_queue(session, employee_id: int, limit: int = 50):
    """Open claims of one adjuster, most urgent first: one scan of ix_claim_triage_queue.
    Related rows are loaded in two extra queries (selectinload) instead of one query per claim."""
    return session.scalars(select(Claim)
                           .options(selectinload(Claim.insured), selectinload(Claim.cancer_type),
                                    selectinload(Claim.document_links).selectinload(ClaimDocument.document))
                           .where(Claim.assigned_employee_id == employee_id, Claim.claim_status.in_(["SUBMITTED", "UNDER_REVIEW"]))
                           .order_by(Claim.triage_priority, Claim.filed_date).limit(limit)).all()


def review(session, claim: Claim, employee_id: int, confirmed_type: str, stage, action: str) -> str:
    """Confirm the extraction (training label) and move the claim on. Returns a message.
    Approval is validated by the claim_check trigger (coverage, waiting period, policy in force)."""
    report = next((l.document for l in claim.document_links if l.document.document_type == "PATHOLOGY_REPORT"), None)
    if report is not None:
        predicted = (report.extracted or {}).get("cancer_type_code")
        label = session.get(DocumentLabel, report.document_id) or DocumentLabel(document_id=report.document_id)
        label.cancer_type_code, label.stage, label.label_source = confirmed_type, stage or None, "ADJUSTER"
        label.labelled_by, label.labelled_at, label.model_was_correct = employee_id, datetime.now(), predicted == confirmed_type
        session.add(label)
    if confirmed_type != claim.cancer_type_code:
        claim.cancer_type_code = confirmed_type
        claim.claimed_amount = benefit_for(session, claim.policy, confirmed_type) or claim.claimed_amount
    status = {"review": "UNDER_REVIEW", "approve": "APPROVED", "deny": "DENIED"}[action]
    claim.approved_amount = benefit_for(session, claim.policy, confirmed_type) if action == "approve" else None
    session.flush()
    try:
        with session.begin_nested():                  # savepoint: a rule violation keeps the label
            session.add(ClaimStatusHistory(claim_number=claim.claim_number, status_change_ts=datetime.now(),
                                           claim_status=status, changed_by_employee_id=employee_id))
            session.flush()
    except DBAPIError as exc:
        claim.approved_amount = None
        msg = str(exc.orig).split("\n")[0]
        return f"Not approved: {msg}"
    session.refresh(claim)                            # claim_status was changed by the trigger
    return f"Claim {claim.claim_number} is now {claim.claim_status}."
