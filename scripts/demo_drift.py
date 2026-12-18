"""Demonstration of re-training on a change in the unstructured data (report Section 4.4).

A new partner lab starts sending pathology reports in a short, abbreviated style (batch 2).
  step 1  the first 120 reports arrive in the inbox -> pipeline run: ingested and scored by the
          current model, most predictions fall below the confidence threshold (drift)
  step 2  adjusters confirm the cancer type of these reports (simulated here from the labels file;
          in the application this is the "Confirm" button of the claim review page)
  step 3  pipeline run: enough new labels -> challenger trained, compared with the champion on the
          same holdout, promoted; unconfirmed reports are re-scored
  step 4  the next 120 reports arrive -> pipeline run: scored by the new model
Run from the repository root:  python scripts/demo_drift.py
"""
import csv
import shutil
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from careshield_core import config
from careshield_core.db import session_scope
from careshield_core.models import Document, DocumentLabel, Employee
from careshield_pipeline.run import run_pipeline

CORPUS = config.LAKE / "documents" / "corpus"
labels = {r["file_name"]: r for r in csv.DictReader(open(CORPUS / "batch2_labels.csv"))}
files = sorted(labels)
first, second = files[::2], files[1::2]          # alternate files: both halves contain every cancer type


def drop(names):
    config.INBOX.mkdir(parents=True, exist_ok=True)
    for n in names:
        shutil.copy(CORPUS / "batch2" / n, config.INBOX / n)


def confirm(names):
    with session_scope() as s:
        adjusters = s.scalars(select(Employee.employee_id).where(Employee.job_role == "CLAIMS_ADJUSTER")).all()
        for i, n in enumerate(names):
            doc = s.scalar(select(Document).where(Document.storage_uri.like(f"%/reports/%/{n}")))
            pred = (doc.extracted or {}).get("cancer_type_code")
            s.merge(DocumentLabel(document_id=doc.document_id, cancer_type_code=labels[n]["cancer_type_code"], stage=labels[n]["stage"],
                                  label_source="ADJUSTER", labelled_by=adjusters[i % len(adjusters)], labelled_at=datetime.now(),
                                  model_was_correct=pred == labels[n]["cancer_type_code"]))


def show(title, r):
    print(f"\n== {title}: run {r['pipeline_run_id']} {r['status']}")
    print("   new documents:", r.get("new_documents"), "| document model:", r.get("document_model"))


if __name__ == "__main__":
    drop(first);  show("step 1  first partner-lab batch", run_pipeline("FILE_EVENT"))
    confirm(first); print(f"\n== step 2  {len(first)} reports confirmed by adjusters")
    show("step 3  re-training", run_pipeline("SCHEDULE"))
    drop(second); show("step 4  second partner-lab batch", run_pipeline("FILE_EVENT"))
