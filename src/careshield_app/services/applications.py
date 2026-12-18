"""UC2-UC4: register or find the customer, submit the application with its documents."""
from datetime import date
from sqlalchemy import func, select
from careshield_core.models import Application, ApplicationDocument, Customer, CustomerAddress, Quote
from careshield_pipeline.documents import register_file
from . import storage, underwriting
from .model_cache import champion_document_model


def find_or_create_customer(session, form) -> Customer:
    """Login / registration by e-mail: case-insensitive lookup served by the unique index on lower(email)."""
    email = form["email"].strip().lower()
    cust = session.scalar(select(Customer).where(func.lower(Customer.email) == email))
    if cust is None:
        cust = Customer(first_name=form["first_name"].strip(), last_name=form["last_name"].strip(),
                        date_of_birth=form["date_of_birth"], gender=form["gender"], tobacco_use=form["tobacco_use"],
                        email=email, phone=form.get("phone") or None, customer_since=date.today())
        session.add(cust); session.flush()
    return cust


def set_address(session, cust: Customer, form) -> None:
    """Keep the address history: close the current address when it changes (rule A.2-6, no overlap)."""
    cur = cust.current_address
    same = cur is not None and (cur.address_line1, cur.zip_code) == (form["address_line1"].strip(), form["zip_code"])
    if same:
        return
    today = date.today()
    if cur is not None:
        if cur.start_date == today:                  # corrected on the same day: overwrite
            cur.address_line1, cur.city, cur.state_code, cur.zip_code = (form["address_line1"].strip(), form["city"].strip(),
                                                                         form["state_code"], form["zip_code"])
            return
        cur.end_date = today
    session.add(CustomerAddress(customer=cust, start_date=today, address_line1=form["address_line1"].strip(),
                                city=form["city"].strip(), state_code=form["state_code"], zip_code=form["zip_code"]))
    session.flush()


def submit(session, quote: Quote, form, id_upload) -> tuple:
    """Returns (application, reason of the automatic decision)."""
    cust = find_or_create_customer(session, form)
    set_address(session, cust, form)
    app = Application(customer=cust, plan_id=quote.plan_id, quote_id=quote.quote_id, submitted_date=date.today(),
                      requested_effective_date=max(form["effective_date"], date.today()),
                      quoted_monthly_premium=quote.monthly_premium, application_status="SUBMITTED",
                      health_answers={k: bool(form.get(k)) for k in underwriting.HEALTH_QUESTIONS})
    session.add(app); session.flush()
    if id_upload is not None and id_upload.filename:
        path = storage.save_upload(id_upload, f"applications/{app.application_id}")
        doc = register_file(session, path, "ID_PROOF", champion_document_model(session), pii_level="PII")
        session.add(ApplicationDocument(application_id=app.application_id, document_id=doc.document_id, purpose="ID_PROOF"))
    status, reason = underwriting.automatic_decision(session, app)
    underwriting.apply_decision(app, status)
    session.flush()
    return app, reason
