"""End-to-end test through the web application and the pipeline (needs a database built with
scripts/setup_db.sh and CARESHIELD_DB_URL pointing to it). Run:  pytest -q tests/test_end_to_end.py"""
import io
import os
from datetime import date

import pytest

pytestmark = pytest.mark.skipif("CARESHIELD_DB_URL" not in os.environ, reason="needs CARESHIELD_DB_URL")


@pytest.fixture(scope="module")
def client():
    from careshield_pipeline.run import run_pipeline
    run_pipeline("MANUAL")                      # bootstrap: seed corpus, first models
    from careshield_app import create_app
    app = create_app(); app.config["TESTING"] = True
    return app.test_client()


def test_quote_application_policy_and_claim(client):
    from sqlalchemy import select
    from careshield_core.db import session_scope
    from careshield_core.models import Claim, Policy, Quote
    r = client.post("/quote", data={"date_of_birth": "1980-05-01", "state_code": "NY"})
    assert r.status_code == 200 and b"Apply" in r.data
    with session_scope() as s:
        q = s.scalars(select(Quote).order_by(Quote.quote_id.desc())).first()
        assert q.territory_factor is not None
        quote_id = q.quote_id
    email = f"e2e.{date.today():%Y%m%d}.{os.getpid()}@mail.example"
    form = dict(first_name="Test", last_name="Customer", email=email, gender="F", address_line1="1 Main St", city="Albany",
                zip_code="12207", effective_date=str(date.today()), current_treatment="no", diagnosed_5y="no")
    r = client.post(f"/apply/{quote_id}", data=form)
    assert r.status_code == 302 and "/application/" in r.location
    app_id = int(r.location.split("/application/")[1].split("?")[0])
    # a declined payment must leave no policy behind (atomic transaction)
    client.post(f"/application/{app_id}/accept", data={"payment_method": "CARD", "simulate_failure": "1"})
    with session_scope() as s:
        assert s.scalar(select(Policy).where(Policy.application_id == app_id)) is None
    r = client.post(f"/application/{app_id}/accept", data={"payment_method": "CARD"})
    assert r.status_code == 302 and "/policy/CS-" in r.location
    policy_number = r.location.rsplit("/", 1)[1]
    report = b"SURGICAL PATHOLOGY REPORT\nFINAL DIAGNOSIS: invasive ductal carcinoma of the left breast.\nPathologic stage group: III\nICD-10-CM: C50.4\n"
    r = client.post("/claim/new", data={"policy_number": policy_number, "email": email, "diagnosis_date": str(date.today()),
                                        "report": (io.BytesIO(report), "report.txt")}, content_type="multipart/form-data")
    assert r.status_code == 302
    with session_scope() as s:
        c = s.scalar(select(Claim).where(Claim.policy_number == policy_number))
        assert c.cancer_type_code == "BRST" and c.triage_priority == 1 and c.claim_status == "SUBMITTED"


def test_pipeline_is_idempotent():
    from careshield_pipeline.run import run_pipeline
    r = run_pipeline("SCHEDULE")
    assert r["status"] in ("NO_CHANGE", "SUCCEEDED")
