"""UC5 Decide on application (rules engine) and UC6 Review referred application (underwriter)."""
from datetime import date
from sqlalchemy import func, select
from careshield_core.models import Application, Plan, Policy, PolicyParty
from .quoting import age_on

HEALTH_QUESTIONS = {
    "current_treatment": "Are you currently being treated for cancer, or waiting for a biopsy result?",
    "diagnosed_5y": "Have you been diagnosed with cancer in the last 5 years?",
}


def automatic_decision(session, app: Application) -> tuple:
    """Returns (status, reason). Hard rules decline, soft rules refer to an underwriter."""
    answers = app.health_answers or {}
    if answers.get("current_treatment"):
        return "DECLINED", "applicant is currently in cancer treatment or awaiting a biopsy"
    plan = session.get(Plan, app.plan_id)
    age = age_on(app.customer.date_of_birth, app.submitted_date)
    if not (plan.min_issue_age <= age <= plan.max_issue_age):
        return "DECLINED", "age outside the issue ages of the plan"
    if answers.get("diagnosed_5y"):
        return "UNDER_REVIEW", "cancer diagnosis in the last 5 years: manual review"
    active = session.scalar(select(func.count()).select_from(PolicyParty)
                            .join(Policy, Policy.policy_number == PolicyParty.policy_number)
                            .where(PolicyParty.customer_id == app.customer_id, PolicyParty.party_role_code == "INSURED",
                                   PolicyParty.end_date.is_(None), Policy.policy_status == "ACTIVE"))
    if active:
        return "UNDER_REVIEW", "applicant already insured by CareShield: check total benefits"
    return "APPROVED", "all automatic rules passed"


def apply_decision(app: Application, status: str, employee_id=None) -> None:
    app.application_status = status
    if status in ("APPROVED", "DECLINED"):
        app.decision_date = date.today()
    if employee_id:
        app.reviewed_by_employee_id = employee_id
