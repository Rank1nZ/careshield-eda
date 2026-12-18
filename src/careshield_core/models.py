"""ORM model (SQLAlchemy 2.0 declarative mapping) of the CareShield schema.

The tables are created by the SQL scripts in sql/ (01-10), which also hold the
constraints and triggers that enforce the business rules; the ORM maps onto them
and never creates or alters tables. Only the tables used by the application and
the pipeline are mapped.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (BigInteger, Boolean, CHAR, Computed, Date, ForeignKey, ForeignKeyConstraint, Identity, Integer,
                        MetaData, Numeric, SmallInteger, String, Text, DateTime)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

S = "careshield."   # schema prefix for foreign keys


class Base(DeclarativeBase):
    metadata = MetaData(schema="careshield")


# ------------------------------------------------------------------ reference data
class State(Base):
    __tablename__ = "state"
    state_code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    state_fips: Mapped[str] = mapped_column(CHAR(2))
    state_name: Mapped[str] = mapped_column(String(40))
    census_region: Mapped[str] = mapped_column(String(10))
    is_operating: Mapped[bool] = mapped_column(Boolean)


class CancerType(Base):
    __tablename__ = "cancer_type"
    cancer_type_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    cancer_type_name: Mapped[str] = mapped_column(String(60))
    cancer_site_group: Mapped[str] = mapped_column(String(40))
    icd10_range: Mapped[str] = mapped_column(String(30))


class Employee(Base):
    __tablename__ = "employee"
    employee_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    first_name: Mapped[str] = mapped_column(String(40))
    last_name: Mapped[str] = mapped_column(String(40))
    job_role: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(80))
    hire_date: Mapped[date] = mapped_column(Date)

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"


# ------------------------------------------------------------------ customer
class Customer(Base):
    __tablename__ = "customer"
    customer_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    first_name: Mapped[str] = mapped_column(String(40))
    last_name: Mapped[str] = mapped_column(String(40))
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(CHAR(1))
    tobacco_use: Mapped[bool] = mapped_column(Boolean, default=False)
    email: Mapped[Optional[str]] = mapped_column(String(80))
    phone: Mapped[Optional[str]] = mapped_column(String(15))
    customer_since: Mapped[date] = mapped_column(Date)

    addresses: Mapped[list["CustomerAddress"]] = relationship(back_populates="customer", order_by="CustomerAddress.start_date")
    applications: Mapped[list["Application"]] = relationship(back_populates="customer")

    @property
    def current_address(self) -> Optional["CustomerAddress"]:
        return next((a for a in self.addresses if a.end_date is None), None)


class CustomerAddress(Base):
    __tablename__ = "customer_address"
    customer_id: Mapped[int] = mapped_column(ForeignKey(S + "customer.customer_id"), primary_key=True)
    start_date: Mapped[date] = mapped_column(Date, primary_key=True)
    address_line1: Mapped[str] = mapped_column(String(80))
    address_line2: Mapped[Optional[str]] = mapped_column(String(80))
    city: Mapped[str] = mapped_column(String(40))
    state_code: Mapped[str] = mapped_column(ForeignKey(S + "state.state_code"))
    zip_code: Mapped[str] = mapped_column(CHAR(5))
    end_date: Mapped[Optional[date]] = mapped_column(Date)
    customer: Mapped[Customer] = relationship(back_populates="addresses")


# ------------------------------------------------------------------ product
class Product(Base):
    __tablename__ = "product"
    product_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    product_name: Mapped[str] = mapped_column(String(60))
    product_type: Mapped[str] = mapped_column(String(20))
    description: Mapped[Optional[str]] = mapped_column(String(200))
    product_status: Mapped[str] = mapped_column(String(10))


class Plan(Base):
    __tablename__ = "plan"
    plan_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    product_code: Mapped[str] = mapped_column(ForeignKey(S + "product.product_code"))
    plan_name: Mapped[str] = mapped_column(String(30))
    base_monthly_premium: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    waiting_period_days: Mapped[int] = mapped_column(SmallInteger)
    lifetime_max_benefit: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    min_issue_age: Mapped[int] = mapped_column(SmallInteger)
    max_issue_age: Mapped[int] = mapped_column(SmallInteger)
    plan_status: Mapped[str] = mapped_column(String(10))
    product: Mapped[Product] = relationship()
    coverages: Mapped[list["PlanCoverage"]] = relationship(back_populates="plan")


class PlanCoverage(Base):
    __tablename__ = "plan_coverage"
    plan_id: Mapped[int] = mapped_column(ForeignKey(S + "plan.plan_id"), primary_key=True)
    cancer_type_code: Mapped[str] = mapped_column(ForeignKey(S + "cancer_type.cancer_type_code"), primary_key=True)
    benefit_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    coverage_note: Mapped[Optional[str]] = mapped_column(String(200))
    plan: Mapped[Plan] = relationship(back_populates="coverages")
    cancer_type: Mapped[CancerType] = relationship()


# ------------------------------------------------------------------ quote, application, policy
class Quote(Base):
    __tablename__ = "quote"
    quote_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_token: Mapped[str] = mapped_column(String(36))
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "customer.customer_id"))
    plan_id: Mapped[int] = mapped_column(ForeignKey(S + "plan.plan_id"))
    state_code: Mapped[str] = mapped_column(ForeignKey(S + "state.state_code"))
    date_of_birth: Mapped[date] = mapped_column(Date)
    tobacco_use: Mapped[bool] = mapped_column(Boolean)
    base_monthly_premium: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    age_factor: Mapped[Decimal] = mapped_column(Numeric(5, 3))
    tobacco_factor: Mapped[Decimal] = mapped_column(Numeric(5, 3))
    territory_factor: Mapped[Decimal] = mapped_column(Numeric(5, 3))
    risk_model_run_id: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "model_run.model_run_id"))
    monthly_premium: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    valid_until: Mapped[date] = mapped_column(Date)
    plan: Mapped[Plan] = relationship()


class Application(Base):
    __tablename__ = "application"
    application_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey(S + "customer.customer_id"))
    plan_id: Mapped[int] = mapped_column(ForeignKey(S + "plan.plan_id"))
    reviewed_by_employee_id: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "employee.employee_id"))
    submitted_date: Mapped[date] = mapped_column(Date)
    requested_effective_date: Mapped[date] = mapped_column(Date)
    quoted_monthly_premium: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    application_status: Mapped[str] = mapped_column(String(12), default="SUBMITTED")
    decision_date: Mapped[Optional[date]] = mapped_column(Date)
    quote_id: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "quote.quote_id"))
    health_answers: Mapped[Optional[dict]] = mapped_column(JSONB)

    customer: Mapped[Customer] = relationship(back_populates="applications")
    plan: Mapped[Plan] = relationship()
    quote: Mapped[Optional[Quote]] = relationship()
    reviewer: Mapped[Optional[Employee]] = relationship()
    policy: Mapped[Optional["Policy"]] = relationship(back_populates="application", uselist=False)
    document_links: Mapped[list["ApplicationDocument"]] = relationship(back_populates="application")


class Policy(Base):
    __tablename__ = "policy"
    policy_number: Mapped[str] = mapped_column(String(12), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey(S + "application.application_id"))
    issue_state_code: Mapped[str] = mapped_column(ForeignKey(S + "state.state_code"))
    effective_date: Mapped[date] = mapped_column(Date)
    term_end_date: Mapped[date] = mapped_column(Date)
    policy_status: Mapped[str] = mapped_column(String(10), default="ACTIVE")
    premium_mode: Mapped[str] = mapped_column(String(10), default="MONTHLY")
    monthly_premium: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    cancellation_date: Mapped[Optional[date]] = mapped_column(Date)

    application: Mapped[Application] = relationship(back_populates="policy")
    parties: Mapped[list["PolicyParty"]] = relationship(back_populates="policy")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="policy", order_by="Invoice.billing_period_start")
    claims: Mapped[list["Claim"]] = relationship(back_populates="policy")


class PolicyParty(Base):
    __tablename__ = "policy_party"
    policy_number: Mapped[str] = mapped_column(ForeignKey(S + "policy.policy_number"), primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey(S + "customer.customer_id"), primary_key=True)
    party_role_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    relationship_to_owner: Mapped[str] = mapped_column(String(10), default="SELF")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[Optional[date]] = mapped_column(Date)
    policy: Mapped[Policy] = relationship(back_populates="parties")
    customer: Mapped[Customer] = relationship()


# ------------------------------------------------------------------ billing
class Invoice(Base):
    __tablename__ = "invoice"
    invoice_number: Mapped[str] = mapped_column(String(14), primary_key=True)
    policy_number: Mapped[str] = mapped_column(ForeignKey(S + "policy.policy_number"))
    billing_period_start: Mapped[date] = mapped_column(Date)
    billing_period_end: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    amount_due: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    invoice_status: Mapped[str] = mapped_column(String(10), default="OPEN")
    policy: Mapped[Policy] = relationship(back_populates="invoices")
    payments: Mapped[list["Payment"]] = relationship(back_populates="invoice")


class Payment(Base):
    """Partitioned by payment_date (Part III, D1a): the partition key is part of the primary key."""
    __tablename__ = "payment"
    payment_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True, autoincrement=True)
    payment_date: Mapped[date] = mapped_column(Date, primary_key=True)
    invoice_number: Mapped[str] = mapped_column(ForeignKey(S + "invoice.invoice_number"))
    payer_customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "customer.customer_id"))
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    payment_method: Mapped[str] = mapped_column(String(12))
    payment_status: Mapped[str] = mapped_column(String(10), default="SETTLED")
    invoice: Mapped[Invoice] = relationship(back_populates="payments")


# ------------------------------------------------------------------ claims and documents
class Claim(Base):
    __tablename__ = "claim"
    claim_number: Mapped[str] = mapped_column(String(12), primary_key=True)
    # the database enforces (policy_number, insured_customer_id, 'INSURED') -> policy_party;
    # the ORM-level key below only orders the inserts and drives the relationship
    policy_number: Mapped[str] = mapped_column(ForeignKey(S + "policy.policy_number"))
    insured_customer_id: Mapped[int] = mapped_column(ForeignKey(S + "customer.customer_id"))
    insured_role: Mapped[str] = mapped_column(String(10), Computed("'INSURED'", persisted=True))
    cancer_type_code: Mapped[str] = mapped_column(ForeignKey(S + "cancer_type.cancer_type_code"))
    assigned_employee_id: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "employee.employee_id"))
    diagnosis_date: Mapped[date] = mapped_column(Date)
    filed_date: Mapped[date] = mapped_column(Date)
    claimed_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    approved_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    claim_status: Mapped[str] = mapped_column(String(12), default="SUBMITTED")   # kept by trigger from the history
    triage_priority: Mapped[int] = mapped_column(SmallInteger, default=2)

    policy: Mapped[Policy] = relationship(back_populates="claims")
    insured: Mapped[Customer] = relationship()
    cancer_type: Mapped[CancerType] = relationship()
    adjuster: Mapped[Optional[Employee]] = relationship()
    history: Mapped[list["ClaimStatusHistory"]] = relationship(order_by="ClaimStatusHistory.status_change_ts")
    document_links: Mapped[list["ClaimDocument"]] = relationship(back_populates="claim")


class ClaimStatusHistory(Base):
    """Partitioned by status_change_ts (Part III, D1b); an insert updates claim.claim_status (trigger)."""
    __tablename__ = "claim_status_history"
    claim_number: Mapped[str] = mapped_column(ForeignKey(S + "claim.claim_number"), primary_key=True)
    status_change_ts: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    claim_status: Mapped[str] = mapped_column(String(12))
    note: Mapped[Optional[str]] = mapped_column(String(300))
    changed_by_employee_id: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "employee.employee_id"))


class Document(Base):
    __tablename__ = "document"
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    storage_uri: Mapped[str] = mapped_column(String(300))
    document_type: Mapped[str] = mapped_column(String(20))
    media_type: Mapped[str] = mapped_column(String(60))
    file_size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    pii_level: Mapped[str] = mapped_column(String(10), default="PHI")
    retention_until: Mapped[Optional[date]] = mapped_column(Date)
    extracted: Mapped[Optional[dict]] = mapped_column(JSONB)
    extraction_model: Mapped[Optional[str]] = mapped_column(String(60))
    label: Mapped[Optional["DocumentLabel"]] = relationship(back_populates="document", uselist=False)


class ClaimDocument(Base):
    __tablename__ = "claim_document"
    claim_number: Mapped[str] = mapped_column(ForeignKey(S + "claim.claim_number"), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(S + "document.document_id"), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(20))
    claim: Mapped[Claim] = relationship(back_populates="document_links")
    document: Mapped[Document] = relationship()


class ApplicationDocument(Base):
    __tablename__ = "application_document"
    application_id: Mapped[int] = mapped_column(ForeignKey(S + "application.application_id"), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(S + "document.document_id"), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(20))
    application: Mapped[Application] = relationship(back_populates="document_links")
    document: Mapped[Document] = relationship()


class DocumentLabel(Base):
    __tablename__ = "document_label"
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(S + "document.document_id"), primary_key=True)
    cancer_type_code: Mapped[str] = mapped_column(ForeignKey(S + "cancer_type.cancer_type_code"))
    stage: Mapped[Optional[str]] = mapped_column(String(4))
    label_source: Mapped[str] = mapped_column(String(10))
    labelled_by: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "employee.employee_id"))
    labelled_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    model_was_correct: Mapped[Optional[bool]] = mapped_column(Boolean)
    document: Mapped[Document] = relationship(back_populates="label")


# ------------------------------------------------------------------ lake catalog, models, pipeline
class DataAsset(Base):
    __tablename__ = "data_asset"
    data_asset_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    asset_name: Mapped[str] = mapped_column(String(80))
    source_org: Mapped[str] = mapped_column(String(60))
    source_url: Mapped[Optional[str]] = mapped_column(String(300))
    lake_zone: Mapped[str] = mapped_column(String(10))
    storage_uri: Mapped[str] = mapped_column(String(300))
    file_format: Mapped[str] = mapped_column(String(10))
    geographic_level: Mapped[Optional[str]] = mapped_column(String(10))
    refresh_frequency: Mapped[Optional[str]] = mapped_column(String(12))
    row_count: Mapped[Optional[int]] = mapped_column(BigInteger)
    sha256: Mapped[Optional[str]] = mapped_column(CHAR(64))
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    data_steward: Mapped[Optional[str]] = mapped_column(String(60))


class ModelRun(Base):
    """Model registry: one row per trained candidate; one ACTIVE (champion) run per family."""
    __tablename__ = "model_run"
    model_run_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    model_name: Mapped[str] = mapped_column(String(60))
    model_family: Mapped[str] = mapped_column(String(30))
    model_version: Mapped[str] = mapped_column(String(20))
    run_ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    target: Mapped[str] = mapped_column(String(40))
    parameters: Mapped[Optional[dict]] = mapped_column(JSONB)
    run_by: Mapped[Optional[int]] = mapped_column(ForeignKey(S + "employee.employee_id"))
    status: Mapped[str] = mapped_column(String(10), default="CANDIDATE")
    metrics: Mapped[Optional[dict]] = mapped_column(JSONB)
    artifact_uri: Mapped[Optional[str]] = mapped_column(String(300))
    training_rows: Mapped[Optional[int]] = mapped_column(Integer)
    promoted_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    decision_note: Mapped[Optional[str]] = mapped_column(String(300))
    inputs: Mapped[list["ModelRunInput"]] = relationship(cascade="all, delete-orphan")


class ModelRunInput(Base):
    __tablename__ = "model_run_input"
    model_run_id: Mapped[int] = mapped_column(ForeignKey(S + "model_run.model_run_id"), primary_key=True)
    data_asset_id: Mapped[int] = mapped_column(ForeignKey(S + "data_asset.data_asset_id"), primary_key=True)


class StateRiskScore(Base):
    __tablename__ = "state_risk_score"
    model_run_id: Mapped[int] = mapped_column(ForeignKey(S + "model_run.model_run_id"), primary_key=True)
    state_code: Mapped[str] = mapped_column(ForeignKey(S + "state.state_code"), primary_key=True)
    predicted_cancer_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    observed_cancer_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    risk_index: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 3))
    dominant_segment: Mapped[Optional[int]] = mapped_column(SmallInteger)
    pct_adults_high_risk_seg: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    model_run: Mapped[ModelRun] = relationship()


class RiskSegment(Base):
    __tablename__ = "risk_segment"
    model_run_id: Mapped[int] = mapped_column(ForeignKey(S + "model_run.model_run_id"), primary_key=True)
    segment_no: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    segment_name: Mapped[str] = mapped_column(String(60))
    counties: Mapped[int] = mapped_column(Integer)
    adults: Mapped[int] = mapped_column(BigInteger)
    profile: Mapped[dict] = mapped_column(JSONB)


class ClaimsForecast(Base):
    __tablename__ = "claims_forecast"
    model_run_id: Mapped[int] = mapped_column(ForeignKey(S + "model_run.model_run_id"), primary_key=True)
    state_code: Mapped[str] = mapped_column(ForeignKey(S + "state.state_code"), primary_key=True)
    cancer_type_code: Mapped[str] = mapped_column(ForeignKey(S + "cancer_type.cancer_type_code"), primary_key=True)
    forecast_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    predicted_claim_count: Mapped[Decimal] = mapped_column(Numeric(10, 3))
    predicted_claim_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))


class PipelineRun(Base):
    __tablename__ = "pipeline_run"
    pipeline_run_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    trigger_type: Mapped[str] = mapped_column(String(12))
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    run_status: Mapped[str] = mapped_column(String(10), default="RUNNING")
    changed_assets: Mapped[int] = mapped_column(Integer, default=0)
    new_documents: Mapped[int] = mapped_column(Integer, default=0)
    models_trained: Mapped[int] = mapped_column(Integer, default=0)
    models_promoted: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[Optional[dict]] = mapped_column(JSONB)
    error_message: Mapped[Optional[str]] = mapped_column(String(1000))


# ------------------------------------------------------------------ read-only mappings of views
class PremiumMonthly(Base):
    """Materialized view mv_premium_monthly (Part III, D10), refreshed by the pipeline."""
    __tablename__ = "mv_premium_monthly"
    billing_month: Mapped[date] = mapped_column(Date, primary_key=True)
    issue_state_code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    product_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    invoices: Mapped[int] = mapped_column(BigInteger)
    premium_billed: Mapped[Decimal] = mapped_column(Numeric)
    premium_collected: Mapped[Decimal] = mapped_column(Numeric)
    overdue_invoices: Mapped[int] = mapped_column(BigInteger)


class ActualVsExpected(Base):
    """View v_actual_vs_expected (sql/10): actual claims against the champion forecast."""
    __tablename__ = "v_actual_vs_expected"
    state_code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    actual_claims: Mapped[int] = mapped_column(BigInteger)
    expected_claims: Mapped[Decimal] = mapped_column(Numeric)
    ae_ratio: Mapped[Optional[Decimal]] = mapped_column(Numeric)
