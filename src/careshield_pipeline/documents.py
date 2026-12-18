"""Unstructured document pipeline: register files from the lake, extract fields with
the document model (M4) and rules, and collect the confirmed labels used for re-training."""
import csv
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from careshield_core import config
from careshield_core.models import Claim, ClaimDocument, Document, DocumentLabel
from . import catalog, doc_model, textextract

MEDIA = {".pdf": "application/pdf", ".txt": "text/plain"}
RETENTION_YEARS = 10           # claim documents are kept 10 years, then deleted (retention_until)


class LoadedModel:
    """The champion document model and its registry version (None before the first training)."""
    def __init__(self, model=None, version=None):
        self.model, self.version = model, version

    @property
    def tag(self) -> str:
        return f"{doc_model.MODEL_NAME} v{self.version}" if self.version else "rules only"


def extract(text: str, lm: LoadedModel) -> dict:
    """Fields for document.extracted: predicted cancer type and confidence (model) + stage, ICD-10, date (rules)."""
    fields = textextract.parse_fields(text)
    if lm.model is not None:
        p = doc_model.predict(lm.model, [text])[0]
        fields.update(cancer_type_code=p.cancer_type_code, confidence=round(p.confidence, 4))
    else:
        fields.update(cancer_type_code=None, confidence=0.0)
    fields["needs_review"] = fields["confidence"] < config.CONFIDENCE_THRESHOLD
    fields["extracted_at"] = datetime.now().isoformat(timespec="seconds")
    return fields


def register_file(session, path: Path, document_type: str, lm: LoadedModel, pii_level="PHI", move_to: Path = None) -> Document:
    """Create the document row for a file in the lake (moved to move_to first, if given) and extract it."""
    digest = catalog.sha256(path)
    existing = session.scalar(select(Document).where(Document.sha256 == digest))
    if existing is not None:                 # same file received twice: keep one copy
        return existing
    if move_to is not None:
        move_to.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), move_to)
        path = move_to
    rel = path.resolve().relative_to(config.LAKE.resolve()).as_posix()
    doc = Document(storage_uri=catalog.uri_for(rel), document_type=document_type, media_type=MEDIA.get(path.suffix.lower(), "text/plain"),
                   file_size_bytes=path.stat().st_size, sha256=digest, pii_level=pii_level,
                   retention_until=date.today() + timedelta(days=365 * RETENTION_YEARS))
    if document_type == "PATHOLOGY_REPORT":
        doc.extracted, doc.extraction_model = extract(textextract.extract_text(path), lm), lm.tag
    session.add(doc); session.flush()
    return doc


def register_corpus(session, lm: LoadedModel) -> int:
    """First run only: register the labelled seed corpus (batch 1) as documents with CORPUS labels."""
    if session.scalar(select(DocumentLabel).where(DocumentLabel.label_source == "CORPUS").limit(1)) is not None:
        return 0
    folder = config.LAKE / "documents" / "corpus"
    n = 0
    for row in csv.DictReader(open(folder / "batch1_labels.csv")):
        doc = register_file(session, folder / "batch1" / row["file_name"], "PATHOLOGY_REPORT", lm, pii_level="NONE")
        session.add(DocumentLabel(document_id=doc.document_id, cancer_type_code=row["cancer_type_code"], stage=row["stage"],
                                  label_source="CORPUS"))
        n += 1
    session.flush()
    return n


def ingest_inbox(session, lm: LoadedModel) -> list:
    """Register every new file dropped in lake/documents/inbox/ (partner labs, scanning, e-mail)."""
    config.INBOX.mkdir(parents=True, exist_ok=True)
    docs = []
    for path in sorted(p for p in config.INBOX.iterdir() if p.suffix.lower() in MEDIA):
        target = config.LAKE / "documents" / "reports" / f"{date.today():%Y}" / path.name
        docs.append(register_file(session, path, "PATHOLOGY_REPORT", lm, move_to=target))
    return docs


def labelled_examples(session):
    """(text, label, source) of every confirmed document: the training data of the document model."""
    rows = session.execute(select(Document.storage_uri, DocumentLabel.cancer_type_code, DocumentLabel.label_source)
                           .join(DocumentLabel, DocumentLabel.document_id == Document.document_id)
                           .order_by(Document.storage_uri)).all()          # fixed order: reproducible split
    return [(textextract.extract_text(catalog.local_path(u)), c, s) for u, c, s in rows if catalog.local_path(u).exists()]


def rescore(session, lm: LoadedModel) -> int:
    """After a promotion: re-extract unconfirmed reports scored by an older model and update the
    triage priority of open claims that use them."""
    docs = session.scalars(select(Document).outerjoin(DocumentLabel)
                           .where(Document.document_type == "PATHOLOGY_REPORT", DocumentLabel.document_id.is_(None),
                                  Document.extraction_model.is_distinct_from(lm.tag))).all()
    n = 0
    for d in docs:
        path = catalog.local_path(d.storage_uri)
        if not path.exists():               # older documents kept only in the cloud bucket are not re-scored here
            continue
        d.extracted, d.extraction_model = extract(textextract.extract_text(path), lm), lm.tag
        n += 1
    session.flush()
    open_claims = session.scalars(select(Claim).options(selectinload(Claim.document_links).selectinload(ClaimDocument.document))
                                  .where(Claim.claim_status.in_(["SUBMITTED", "UNDER_REVIEW"]))).all()
    for c in open_claims:
        rep = next((l.document for l in c.document_links if l.document.document_type == "PATHOLOGY_REPORT"), None)
        if rep is not None and rep.extracted and rep.extraction_model == lm.tag:
            c.triage_priority = textextract.triage_priority(rep.extracted.get("stage"), rep.extracted.get("confidence", 0),
                                                            config.CONFIDENCE_THRESHOLD)
    return n
