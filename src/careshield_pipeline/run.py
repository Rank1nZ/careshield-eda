"""Pipeline orchestrator: one run = detect changes -> ingest documents -> re-train when
needed -> champion/challenger decision -> write insights back to the ODS -> refresh views.

Every run is idempotent: when nothing changed it records NO_CHANGE and stops, so it can be
scheduled (cron, pg_cron, a cloud scheduler) or triggered by file events (watch.py) and by
the application without human intervention.
"""
import hashlib
import json
import traceback
from datetime import datetime

import pandas as pd
from sklearn.model_selection import train_test_split
from sqlalchemy import func, insert, select, text

from careshield_core import config
from careshield_core.db import SessionLocal
from careshield_core.models import ClaimsForecast, Document, DocumentLabel, PipelineRun, RiskSegment, StateRiskScore
from . import catalog, doc_model, documents, registry, risk_models

RISK_SOURCES = list(risk_models.SOURCES.values())


def records(df: pd.DataFrame) -> list:
    """DataFrame rows as plain Python values (numpy scalars are not accepted by the database driver)."""
    return json.loads(df.to_json(orient="records"))
EXPOSURE_SQL = text("""
    SELECT ca.state_code, pc.cancer_type_code, count(*) AS insured, sum(pc.benefit_amount) AS benefit
      FROM policy p
      JOIN policy_party pp     ON pp.policy_number = p.policy_number AND pp.party_role_code = 'INSURED' AND pp.end_date IS NULL
      JOIN application a       ON a.application_id = p.application_id
      JOIN plan_coverage pc    ON pc.plan_id = a.plan_id
      JOIN customer_address ca ON ca.customer_id = pp.customer_id AND ca.end_date IS NULL
     WHERE p.policy_status = 'ACTIVE'
     GROUP BY 1, 2""")


def load_champion_doc_model(session) -> documents.LoadedModel:
    run = registry.champion(session, doc_model.FAMILY)
    if run is None or not run.artifact_uri:
        return documents.LoadedModel()
    return documents.LoadedModel(doc_model.load(config.ROOT / run.artifact_uri), run.model_version)


# ------------------------------------------------------------------ document model (M4)
def document_model_step(session, lm, force, log):
    """Returns (model in use after the step, models trained, models promoted)."""
    champ = registry.champion(session, doc_model.FAMILY)
    since = champ.run_ts if champ else datetime(1900, 1, 1)
    new_labels = session.scalar(select(func.count()).select_from(DocumentLabel).where(DocumentLabel.labelled_at > since))
    recent = session.scalars(select(Document.extracted).where(Document.document_type == "PATHOLOGY_REPORT", Document.extracted.isnot(None))
                             .order_by(Document.uploaded_at.desc()).limit(100)).all()
    low = sum(1 for e in recent if e.get("confidence", 0) < config.CONFIDENCE_THRESHOLD) / max(len(recent), 1)
    drift = low > config.DRIFT_LOW_CONFIDENCE_SHARE
    log["document_model"] = {"new_labels": new_labels, "low_confidence_share_last_100": round(low, 3), "drift": drift}
    if not (force or champ is None or new_labels >= config.RETRAIN_MIN_NEW_LABELS):
        log["document_model"]["action"] = "kept champion" + (" (drift detected: waiting for confirmed labels)" if drift else "")
        return lm, 0, 0

    data = documents.labelled_examples(session)
    texts, labels, sources = zip(*data)
    tr, te = train_test_split(range(len(texts)), test_size=0.25, stratify=labels, random_state=config.SEED)
    pick = lambda idx, seq: [seq[i] for i in idx]
    challenger = doc_model.train(pick(tr, texts), pick(tr, labels))
    m_new = doc_model.evaluate(challenger, pick(te, texts), pick(te, labels), config.CONFIDENCE_THRESHOLD)
    m_new["by_source"] = {s: doc_model.evaluate(challenger, [texts[i] for i in te if sources[i] == s],
                                                 [labels[i] for i in te if sources[i] == s], config.CONFIDENCE_THRESHOLD)
                          for s in sorted(set(sources)) if any(sources[i] == s for i in te)}
    final = doc_model.train(texts, labels)                     # the artifact is re-fitted on all confirmed labels
    version = registry.next_version(session, doc_model.FAMILY)
    path = registry.artifact_path(doc_model.FAMILY, version)
    doc_model.save(final, path)
    run = registry.register(session, family=doc_model.FAMILY, name=doc_model.MODEL_NAME, target="Cancer type from pathology report text",
                            metrics=m_new, parameters={"algorithm": "TF-IDF word 1-2 + char 3-5 grams, logistic regression",
                                                       "holdout": 0.25, "labels_by_source": {s: sources.count(s) for s in set(sources)}},
                            rows=len(texts), input_asset_ids=[], artifact=path)
    if champ is None or lm.model is None:
        ok, note = True, "first model of the family"
    else:
        m_old = doc_model.evaluate(lm.model, pick(te, texts), pick(te, labels), config.CONFIDENCE_THRESHOLD)
        run.metrics = {**m_new, "champion_on_same_holdout": m_old}
        ok = m_new["macro_f1"] >= m_old["macro_f1"] - config.PROMOTION_TOLERANCE
        note = f"macro-F1 {m_new['macro_f1']:.3f} vs champion {m_old['macro_f1']:.3f} on the same holdout"
    registry.decide(session, run, ok, note)
    log["document_model"].update(action=("promoted " if ok else "rejected ") + f"v{version}", note=note)
    if ok:
        lm = documents.LoadedModel(final, version)
        log["document_model"]["rescored_documents"] = documents.rescore(session, lm)
    return lm, 1, int(ok)


# ------------------------------------------------------------------ risk models (M1-M3)
def risk_models_step(session, changed_uris, force, log):
    """Returns (models trained, models promoted)."""
    src_changed = any(u in {catalog.uri_for(r) for r in RISK_SOURCES} for u in changed_uris)
    champ1 = registry.champion(session, "risk_regression")
    has_artifacts = champ1 is not None and champ1.parameters and champ1.parameters.get("pipeline")
    input_ids = catalog.asset_ids(session, RISK_SOURCES)
    if force or src_changed or not has_artifacts:
        d = risk_models.county_features(config.LAKE)
        r1 = risk_models.train_m1(d); r2 = risk_models.train_m2(r1["frame"])
        st = risk_models.state_scores(r2["frame"], r2["cancer_segment"])
        run1 = registry.register(session, family="risk_regression", name="county_cancer_risk_regression",
                                 target="CANCER prevalence (% adults, county)", metrics=r1["metrics"],
                                 parameters={"pipeline": True, "algorithm": "Linear regression, feature set B",
                                             "validation": "GroupKFold(5) by state"},
                                 rows=r1["metrics"]["counties"], input_asset_ids=input_ids)
        old = champ1.metrics if champ1 and champ1.metrics else None
        fair = r1["metrics"]["residual_gap_income_q1_q4"] <= config.FAIRNESS_MAX_RESIDUAL_GAP
        ok1 = fair and (old is None or r1["metrics"]["r2"] >= old.get("r2", 0) - config.PROMOTION_TOLERANCE)
        registry.decide(session, run1, ok1, f"R2 {r1['metrics']['r2']:.3f}; income residual gap "
                                            f"{r1['metrics']['residual_gap_income_q1_q4']:.3f} ({'pass' if fair else 'FAIL'})")
        session.execute(insert(StateRiskScore), [dict(model_run_id=run1.model_run_id, **r) for r in records(st)])
        run2 = registry.register(session, family="risk_segmentation", name="county_risk_segmentation",
                                 target="Chronic-disease risk segment", metrics=r2["metrics"],
                                 parameters={"pipeline": True, "algorithm": "k-means", "k": 4},
                                 rows=r2["metrics"]["counties"], input_asset_ids=input_ids)
        champ2 = registry.champion(session, "risk_segmentation")
        old2 = champ2.metrics.get("silhouette") if champ2 is not None and champ2.metrics else None
        ok2 = old2 is None or r2["metrics"]["silhouette"] >= old2 - config.PROMOTION_TOLERANCE
        registry.decide(session, run2, ok2, f"silhouette {r2['metrics']['silhouette']:.3f}")
        session.execute(insert(RiskSegment), [dict(model_run_id=run2.model_run_id, **{**s, "profile": json.loads(s["profile"])})
                                              for s in r2["segments"]])
        log["risk_models"] = {"reason": "forced" if force else ("source data changed" if src_changed else "first pipeline run"),
                              "M1": {"version": run1.model_version, "status": run1.status, **r1["metrics"]},
                              "M2": {"version": run2.model_version, "status": run2.status, **r2["metrics"]}}
        return 2, int(ok1) + int(ok2)
    log["risk_models"] = {"action": "no change in source data"}
    return 0, 0


def forecast_step(session, changed_uris, force, log):
    """M3: re-run when the incidence source changed or the insured portfolio (exposure) changed.
    Returns (models trained, models promoted)."""
    exposure = pd.DataFrame([dict(r) for r in session.execute(EXPOSURE_SQL).mappings()])
    exposure_hash = hashlib.sha256(exposure.sort_values(["state_code", "cancer_type_code"]).to_csv(index=False).encode()).hexdigest()
    champ = registry.champion(session, "claims_forecast")
    old_hash = (champ.parameters or {}).get("exposure_hash") if champ else None
    uscs_changed = catalog.uri_for(risk_models.SOURCES["uscs"]) in changed_uris
    if not (force or uscs_changed or old_hash != exposure_hash):
        log["claims_forecast"] = {"action": "no change in incidence data or portfolio"}
        return 0, 0
    sites = dict(session.execute(text("SELECT uscs_site_label, cancer_type_code FROM cancer_type")).all())
    r3 = risk_models.train_m3(risk_models.incidence_series(config.LAKE, sites), config.OPERATING_STATES)
    exposure[["insured", "benefit"]] = exposure[["insured", "benefit"]].astype(float)
    cf = risk_models.claims_forecast(r3["forecast"], exposure)
    run = registry.register(session, family="claims_forecast", name="cancer_claims_forecast",
                            target="Expected claims (state, type, year)", metrics=r3["metrics"],
                            parameters={"pipeline": True, "exposure_hash": exposure_hash,
                                        "insured_persons_x_types": int(exposure.insured.sum())},
                            rows=len(cf), input_asset_ids=catalog.asset_ids(session, [risk_models.SOURCES["uscs"]]))
    registry.decide(session, run, True, "forecast refreshed: " + ("incidence data changed" if uscs_changed else "portfolio changed"))
    session.execute(insert(ClaimsForecast), [dict(model_run_id=run.model_run_id, **r) for r in records(cf)])
    log["claims_forecast"] = {"version": run.model_version, "rows": len(cf), "expected_claims_next_year":
                              round(float(cf[cf.forecast_year == max(r3["metrics"]["forecast_years"])].predicted_claim_count.sum()), 2)}
    return 1, 1


# ------------------------------------------------------------------ orchestrator
def run_pipeline(trigger: str = "MANUAL", force: bool = False) -> dict:
    session = SessionLocal()
    pr = PipelineRun(trigger_type=trigger); session.add(pr); session.commit()
    log = {}
    try:
        lm = load_champion_doc_model(session)
        log["corpus_registered"] = documents.register_corpus(session, lm)
        changed = catalog.detect_changes(session, RISK_SOURCES)
        changed_uris = {a.storage_uri for a in changed}
        log["changed_assets"] = sorted(changed_uris)
        new_docs = documents.ingest_inbox(session, lm)
        log["new_documents"] = len(new_docs)
        lm, t1, p1 = document_model_step(session, lm, force, log)
        t2, p2 = risk_models_step(session, changed_uris, force, log)
        t3, p3 = forecast_step(session, changed_uris, force, log)
        session.execute(text("SELECT refresh_analytics()"))
        trained, promoted = t1 + t2 + t3, p1 + p2 + p3
        pr.changed_assets, pr.new_documents, pr.models_trained, pr.models_promoted = len(changed), len(new_docs), trained, promoted
        pr.run_status = "SUCCEEDED" if (trained or new_docs or changed or log["corpus_registered"]) else "NO_CHANGE"
        pr.summary, pr.finished_at = log, datetime.now()
        session.commit()
    except Exception as exc:                          # the run is logged as FAILED and nothing else is kept
        session.rollback()
        pr = session.get(PipelineRun, pr.pipeline_run_id)
        pr.run_status, pr.finished_at = "FAILED", datetime.now()
        pr.error_message = (str(exc) + "\n" + traceback.format_exc())[-1000:]
        pr.summary = log
        session.commit()
        raise
    finally:
        session.close()
    return {"pipeline_run_id": pr.pipeline_run_id, "status": pr.run_status, **log}
