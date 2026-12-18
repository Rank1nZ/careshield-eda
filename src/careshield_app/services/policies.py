"""UC7-UC9: accept the offer, collect the first premium and issue the policy in ONE transaction.

If the payment fails, the whole transaction is rolled back: no policy, party, invoice or payment
row remains (atomicity). The triggers of 02_rules.sql check that the application is APPROVED
(A.2-1) and, at COMMIT, that the policy has an owner, a payer and an insured (A.2-2)."""
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta
from sqlalchemy import func, select
from careshield_core.models import Application, Invoice, Payment, Policy, PolicyParty

TERM_YEARS = 5


class PaymentDeclined(Exception):
    pass


def payment_processor(method: str, amount, simulate_failure: bool) -> str:
    """Stand-in for the external ACH / card gateway (no real payment data is handled)."""
    if simulate_failure:
        raise PaymentDeclined(f"The {method} payment of ${amount} was declined by the payment processor.")
    return "SETTLED"


def issue_policy(session, app: Application, method: str, simulate_failure: bool = False) -> Policy:
    if app.application_status != "APPROVED":
        raise ValueError("Only an approved application can be accepted.")
    eff = max(app.requested_effective_date, app.decision_date, date.today())
    number = session.scalar(select(func.next_policy_number()))
    pol = Policy(policy_number=number, application_id=app.application_id, issue_state_code=app.customer.current_address.state_code,
                 effective_date=eff, term_end_date=eff + relativedelta(years=TERM_YEARS), policy_status="ACTIVE",
                 premium_mode="MONTHLY", monthly_premium=app.quoted_monthly_premium)
    session.add(pol)
    for role in ("OWNER", "PAYER", "INSURED"):
        session.add(PolicyParty(policy_number=number, customer_id=app.customer_id, party_role_code=role,
                                relationship_to_owner="SELF", start_date=eff))
    inv = Invoice(invoice_number=session.scalar(select(func.next_invoice_number())), policy_number=number,
                  billing_period_start=eff, billing_period_end=eff + relativedelta(months=1), due_date=eff,
                  amount_due=app.quoted_monthly_premium, invoice_status="OPEN")
    session.add(inv)
    session.flush()                                   # policy trigger A.2-1 runs here
    status = payment_processor(method, inv.amount_due, simulate_failure)
    session.add(Payment(invoice_number=inv.invoice_number, payer_customer_id=app.customer_id, payment_date=date.today(),
                        amount_paid=inv.amount_due, payment_method=method, payment_status=status))
    inv.invoice_status = "PAID"
    session.flush()
    return pol
