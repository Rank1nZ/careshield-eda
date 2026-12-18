"""UC1 Get a quote: premium = base x age factor x tobacco factor x territory factor.

The territory factor comes from the champion risk model (state_risk_score). To limit the
decision power of the model, only half of the modelled difference is used and the factor
is capped at +/-5 percent; states without a score get the neutral factor 1.000."""
import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from careshield_core.models import ModelRun, Plan, Product, Quote, State, StateRiskScore

AGE_BANDS = [(18, 29, "0.80"), (30, 39, "0.90"), (40, 49, "1.00"), (50, 59, "1.35"), (60, 69, "1.80"), (70, 74, "2.30")]
TOBACCO_FACTOR = Decimal("1.30")
CREDIBILITY, CAP = Decimal("0.5"), Decimal("0.05")
QUOTE_VALID_DAYS = 30


class QuoteError(ValueError):
    pass


def age_on(dob: date, day: date) -> int:
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def age_factor(age: int) -> Decimal:
    for lo, hi, f in AGE_BANDS:
        if lo <= age <= hi:
            return Decimal(f)
    raise QuoteError("CareShield plans are available from age 18 to 74.")


def territory_factor(session, state_code: str):
    """(factor, model_run_id) from the ACTIVE risk regression run; neutral when the state has no score."""
    row = session.execute(
        select(StateRiskScore.risk_index, StateRiskScore.model_run_id)
        .join(ModelRun, ModelRun.model_run_id == StateRiskScore.model_run_id)
        .where(ModelRun.status == "ACTIVE", ModelRun.model_family == "risk_regression", StateRiskScore.state_code == state_code)
    ).first()
    if row is None or row.risk_index is None:
        return Decimal("1.000"), None
    raw = CREDIBILITY * (Decimal(row.risk_index) - 1)
    return (1 + max(-CAP, min(CAP, raw))).quantize(Decimal("0.001")), row.model_run_id


def create_quotes(session, dob: date, state_code: str, tobacco: bool, customer_id=None) -> list:
    """Store one quote per eligible plan (also for anonymous visitors) and return them."""
    state = session.get(State, state_code)
    if state is None or not state.is_operating:
        raise QuoteError("CareShield does not sell policies in this state yet.")
    age = age_on(dob, date.today())
    af = age_factor(age)
    tf = TOBACCO_FACTOR if tobacco else Decimal("1.000")
    terr, run_id = territory_factor(session, state_code)
    plans = session.scalars(select(Plan).join(Product).options(selectinload(Plan.coverages), selectinload(Plan.product))
                            .where(Plan.plan_status == "ACTIVE", Product.product_status == "ACTIVE",
                                   Plan.min_issue_age <= age, Plan.max_issue_age >= age)
                            .order_by(Plan.product_code, Plan.base_monthly_premium)).all()
    if not plans:
        raise QuoteError("No plan is available for this age.")
    token = str(uuid.uuid4())
    quotes = []
    for p in plans:
        premium = (p.base_monthly_premium * af * tf * terr).quantize(Decimal("0.01"), ROUND_HALF_UP)
        quotes.append(Quote(session_token=token, customer_id=customer_id, plan=p, plan_id=p.plan_id, state_code=state_code,
                            date_of_birth=dob, tobacco_use=tobacco, base_monthly_premium=p.base_monthly_premium, age_factor=af,
                            tobacco_factor=tf, territory_factor=terr, risk_model_run_id=run_id, monthly_premium=premium,
                            valid_until=date.today() + timedelta(days=QUOTE_VALID_DAYS)))
    session.add_all(quotes)
    session.flush()
    return quotes
