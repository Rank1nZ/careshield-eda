"""Staff pages: underwriting queue (UC6) and claims adjuster queue with the document model output."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from careshield_core.models import Application, ApplicationDocument, CancerType, Claim, ClaimDocument, Employee
from careshield_pipeline import catalog, textextract
from ..services import claims, underwriting

bp = Blueprint("staff", __name__)


def _employees(role):
    return g.db.scalars(select(Employee).where(Employee.job_role == role).order_by(Employee.employee_id)).all()


@bp.route("/underwriting")
def underwriting_queue():
    apps = g.db.scalars(select(Application).where(Application.application_status == "UNDER_REVIEW")   # partial index
                        .options(selectinload(Application.customer), selectinload(Application.plan),
                                 selectinload(Application.document_links).selectinload(ApplicationDocument.document))
                        .order_by(Application.submitted_date).limit(50)).all()
    return render_template("underwriting.html", apps=apps, underwriters=_employees("UNDERWRITER"),
                           questions=underwriting.HEALTH_QUESTIONS)


@bp.route("/underwriting/<int:application_id>", methods=["POST"])
def underwriting_decide(application_id):
    a = g.db.get(Application, application_id) or abort(404)
    status = "APPROVED" if request.form["decision"] == "approve" else "DECLINED"
    underwriting.apply_decision(a, status, int(request.form["employee_id"]))
    g.db.commit()
    flash(f"Application {application_id} {status.lower()}.", "ok")
    return redirect(url_for(".underwriting_queue"))


@bp.route("/claims")
def claims_queue():
    adjusters = _employees("CLAIMS_ADJUSTER")
    emp = request.args.get("adjuster", type=int) or (adjusters[0].employee_id if adjusters else None)
    return render_template("claims_queue.html", adjusters=adjusters, emp=emp, queue=claims.adjuster_queue(g.db, emp) if emp else [])


@bp.route("/claims/<claim_number>", methods=["GET", "POST"])
def claim_review(claim_number):
    c = g.db.scalar(select(Claim).where(Claim.claim_number == claim_number)
                    .options(selectinload(Claim.document_links).selectinload(ClaimDocument.document),
                             selectinload(Claim.history), selectinload(Claim.policy))) or abort(404)
    if request.method == "POST":
        msg = claims.review(g.db, c, int(request.form["employee_id"]), request.form["cancer_type_code"],
                            request.form.get("stage") or None, request.form["action"])
        g.db.commit()
        flash(msg, "error" if msg.startswith("Not") else "ok")
        return redirect(url_for(".claim_review", claim_number=claim_number))
    report = next((l.document for l in c.document_links if l.document.document_type == "PATHOLOGY_REPORT"), None)
    text = None
    if report is not None and catalog.local_path(report.storage_uri).exists():
        text = textextract.extract_text(catalog.local_path(report.storage_uri))
    return render_template("claim_review.html", c=c, report=report, text=text,
                           types=g.db.scalars(select(CancerType).order_by(CancerType.cancer_type_name)).all(),
                           adjusters=_employees("CLAIMS_ADJUSTER"))
