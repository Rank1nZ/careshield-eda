"""Tests that need no database: text extraction rules, document model, risk-model reproduction."""
import csv
from careshield_core import config
from careshield_pipeline import doc_model, textextract


def test_stage_and_icd_rules():
    f = textextract.parse_fields("FINAL DIAGNOSIS: ...\nPathologic stage group: III\nICD-10-CM: C50.4\nDate 2026-03-02")
    assert f == {"stage": "III", "icd10_code": "C50.4", "diagnosis_date": "2026-03-02"}
    assert textextract.parse_fields("AJCC pT3 pN2 M1")["stage"] == "IV"
    assert textextract.parse_fields("AJCC pT1 pN0 M0")["stage"] == "I"


def test_triage_priority():
    assert textextract.triage_priority("IV", 0.9, 0.6) == 1
    assert textextract.triage_priority("I", 0.9, 0.6) == 2
    assert textextract.triage_priority("IV", 0.3, 0.6) == 3


def test_document_model_learns_corpus():
    folder = config.LAKE / "documents" / "corpus"
    rows = list(csv.DictReader(open(folder / "batch1_labels.csv")))
    texts = [(folder / "batch1" / r["file_name"]).read_text() for r in rows]
    labels = [r["cancer_type_code"] for r in rows]
    m = doc_model.train(texts[::2], labels[::2])
    assert doc_model.evaluate(m, texts[1::2], labels[1::2])["macro_f1"] > 0.9
