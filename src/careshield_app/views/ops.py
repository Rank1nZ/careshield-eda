"""Operations pages: pipeline runs, model registry, data assets, and the business dashboard."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func, select, text

from careshield_core import config
from careshield_core.models import (ActualVsExpected, DataAsset, DocumentLabel, ModelRun, PipelineRun, PremiumMonthly, Quote,
                                    StateRiskScore)
from careshield_pipeline import catalog, risk_models
from careshield_pipeline.run import run_pipeline

bp = Blueprint("ops", __name__)


@bp.route("/")
def dashboard():
    runs = g.db.scalars(select(PipelineRun).order_by(PipelineRun.started_at.desc()).limit(10)).all()
    models = g.db.scalars(select(ModelRun).order_by(ModelRun.model_family, ModelRun.run_ts.desc())).all()
    assets = g.db.scalars(select(DataAsset).where(DataAsset.storage_uri.in_(
        [catalog.uri_for(r) for r in risk_models.SOURCES.values()]))).all()
    labels = dict(g.db.execute(select(DocumentLabel.label_source, func.count()).group_by(DocumentLabel.label_source)).all())
    inbox = sorted(p.name for p in config.INBOX.glob("*")) if config.INBOX.exists() else []
    return render_template("ops.html", runs=runs, models=models, assets=assets, labels=labels, inbox=inbox, cfg=config)


@bp.route("/run", methods=["POST"])
def run_now():
    g.db.close()                                   # the pipeline uses its own transaction
    try:
        r = run_pipeline(trigger="APP", force=bool(request.form.get("force")))
        flash(f"Pipeline run {r['pipeline_run_id']}: {r['status']}", "ok")
    except Exception as exc:                       # the failure is recorded in pipeline_run
        flash(f"Pipeline failed: {exc}", "error")
    return redirect(url_for(".dashboard"))


@bp.route("/analytics")
def analytics():
    latest = g.db.scalar(select(func.max(PremiumMonthly.billing_month)))
    premium = g.db.execute(select(PremiumMonthly.issue_state_code, func.sum(PremiumMonthly.premium_billed),
                                  func.sum(PremiumMonthly.premium_collected), func.sum(PremiumMonthly.overdue_invoices))
                           .where(PremiumMonthly.billing_month == latest).group_by(PremiumMonthly.issue_state_code)
                           .order_by(PremiumMonthly.issue_state_code)).all()
    ae = g.db.scalars(select(ActualVsExpected).where(ActualVsExpected.year == func.extract("year", func.current_date()))
                      .order_by(ActualVsExpected.state_code)).all()
    risk = g.db.execute(select(StateRiskScore, ModelRun.model_version).join(ModelRun)
                        .where(ModelRun.status == "ACTIVE", ModelRun.model_family == "risk_regression",
                               StateRiskScore.state_code.in_(config.OPERATING_STATES)).order_by(StateRiskScore.state_code)).all()
    funnel = g.db.execute(text("""
        SELECT count(DISTINCT q.session_token)                                       AS quote_requests,
               count(DISTINCT a.application_id)                                      AS applications,
               count(DISTINCT p.policy_number)                                       AS policies
          FROM quote q LEFT JOIN application a ON a.quote_id = q.quote_id
                       LEFT JOIN policy p      ON p.application_id = a.application_id""")).one()
    return render_template("analytics.html", latest=latest, premium=premium, ae=ae, risk=risk, funnel=funnel)
