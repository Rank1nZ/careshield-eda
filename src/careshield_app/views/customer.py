"""Customer pages: quote -> application -> offer and first payment -> policy; claims."""
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import selectinload

from careshield_core.models import Application, CancerType, Claim, ClaimDocument, Invoice, Policy, PolicyParty, Quote, State
from ..services import applications, claims, policies, quoting, underwriting

bp = Blueprint("customer", __name__)


def _date(value):
    return date.fromisoformat(value) if value else None


@bp.route("/")
def home():
    return render_template("home.html")


@bp.route("/quote", methods=["GET", "POST"])
def quote():
    states = g.db.scalars(select(State).where(State.is_operating).order_by(State.state_name)).all()
    quotes = []
    if request.method == "POST":
        try:
            quotes = quoting.create_quotes(g.db, _date(request.form["date_of_birth"]), request.form["state_code"],
                                           bool(request.form.get("tobacco_use")))
            g.db.commit()
        except quoting.QuoteError as exc:
            g.db.rollback(); flash(str(exc), "error")
    return render_template("quote.html", states=states, quotes=quotes, form=request.form)


@bp.route("/apply/<int:quote_id>", methods=["GET", "POST"])
def apply(quote_id):
    q = g.db.get(Quote, quote_id) or abort(404)
    if q.valid_until < date.today():
        flash("This quote has expired; please request a new one.", "error")
        return redirect(url_for(".quote"))
    if request.method == "POST":
        f = request.form
        form = dict(first_name=f["first_name"], last_name=f["last_name"], email=f["email"], phone=f.get("phone"),
                    date_of_birth=q.date_of_birth, gender=f["gender"], tobacco_use=q.tobacco_use,
                    address_line1=f["address_line1"], city=f["city"], state_code=q.state_code, zip_code=f["zip_code"],
                    effective_date=_date(f["effective_date"]) or date.today(),
                    **{k: f.get(k) == "yes" for k in underwriting.HEALTH_QUESTIONS})
        try:
            app_, reason = applications.submit(g.db, q, form, request.files.get("id_document"))
            g.db.commit()
            return redirect(url_for(".application", application_id=app_.application_id, reason=reason))
        except (ValueError, DBAPIError) as exc:
            g.db.rollback()
            flash(str(getattr(exc, "orig", exc)).split("\n")[0], "error")
    return render_template("apply.html", q=q, questions=underwriting.HEALTH_QUESTIONS, today=date.today())


@bp.route("/application/<int:application_id>")
def application(application_id):
    app_ = g.db.get(Application, application_id, options=[selectinload(Application.plan), selectinload(Application.policy),
                                                             selectinload(Application.customer)]) or abort(404)
    return render_template("application.html", a=app_, reason=request.args.get("reason"))


@bp.route("/application/<int:application_id>/accept", methods=["POST"])
def accept(application_id):
    app_ = g.db.get(Application, application_id) or abort(404)
    try:
        pol = policies.issue_policy(g.db, app_, request.form["payment_method"], bool(request.form.get("simulate_failure")))
        g.db.commit()                                         # deferred trigger A.2-2 is checked here
        flash(f"Payment received. Policy {pol.policy_number} is in force.", "ok")
        return redirect(url_for(".policy", policy_number=pol.policy_number))
    except policies.PaymentDeclined as exc:
        g.db.rollback()                                       # nothing of the policy is kept
        flash(f"{exc} No policy was issued; please try again.", "error")
    except (ValueError, DBAPIError) as exc:
        g.db.rollback()
        flash(str(getattr(exc, "orig", exc)).split("\n")[0], "error")
    return redirect(url_for(".application", application_id=application_id))


@bp.route("/policy/<policy_number>")
def policy(policy_number):
    # one query for the policy and one per collection (selectinload), instead of one query per invoice
    pol = g.db.scalar(select(Policy).where(Policy.policy_number == policy_number)
                      .options(selectinload(Policy.application).selectinload(Application.plan),
                               selectinload(Policy.parties).selectinload(PolicyParty.customer),
                               selectinload(Policy.invoices).selectinload(Invoice.payments),
                               selectinload(Policy.claims))) or abort(404)
    return render_template("policy.html", p=pol)


@bp.route("/claim/new", methods=["GET", "POST"])
def new_claim():
    types = g.db.scalars(select(CancerType).order_by(CancerType.cancer_type_name)).all()
    if request.method == "POST":
        f = request.form
        try:
            c = claims.file_claim(g.db, f["policy_number"], f["email"], f.get("cancer_type_code") or None,
                                  _date(f["diagnosis_date"]), request.files.get("report"))
            g.db.commit()
            return redirect(url_for(".claim", claim_number=c.claim_number))
        except (ValueError, DBAPIError) as exc:
            g.db.rollback()
            flash(str(getattr(exc, "orig", exc)).split("\n")[0], "error")
    return render_template("claim_new.html", types=types, form=request.form, today=date.today())


@bp.route("/claim/<claim_number>")
def claim(claim_number):
    c = g.db.scalar(select(Claim).where(Claim.claim_number == claim_number)
                    .options(selectinload(Claim.history), selectinload(Claim.cancer_type), selectinload(Claim.adjuster),
                             selectinload(Claim.document_links).selectinload(ClaimDocument.document))) or abort(404)
    return render_template("claim.html", c=c)
