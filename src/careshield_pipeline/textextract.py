"""Text extraction and rule-based field parsing for incoming documents.

The cancer type is predicted by the machine learning model (doc_model.py); the
fields below follow fixed formats, so regular expressions are more reliable.
"""
import re
from pathlib import Path

ROMAN = {"0": "0", "1": "I", "2": "II", "3": "III", "4": "IV", "I": "I", "II": "II", "III": "III", "IV": "IV"}
RE_STAGE = re.compile(r"\b(?:stage(?:\s+group)?:?|AJCC(?:\s+stage)?)\s*(IV|III|II|I|0|[0-4])[ABC]?\b", re.I)
RE_TNM = re.compile(r"\bp?T(is|[0-4])\w*\s+p?N([0-3])\w*\s+M([01])\b", re.I)
RE_ICD = re.compile(r"\b(C\d{2}(?:\.\d)?)\b")
RE_DATE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")


def extract_text(path: Path) -> str:
    """Return the text of a PDF (text layer) or a plain-text file."""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    return path.read_text(errors="replace")


def stage_from_tnm(t: str, n: str, m: str) -> str:
    """Simplified anatomic stage group from TNM (enough for claim triage)."""
    if m == "1":
        return "IV"
    if n != "0":
        return "III"
    if t.lower() == "is":
        return "0"
    return "II" if t in ("3", "4") else "I"


def parse_fields(text: str) -> dict:
    """Stage, ICD-10 code and procedure date found in the report (None when absent)."""
    stage = None
    m = RE_STAGE.search(text)
    if m:
        stage = ROMAN.get(m.group(1).upper())
    else:
        t = RE_TNM.search(text)
        if t:
            stage = stage_from_tnm(*t.groups())
    icd = RE_ICD.search(text)
    date = RE_DATE.search(text)
    return {"stage": stage, "icd10_code": icd.group(1) if icd else None, "diagnosis_date": date.group(1) if date else None}


def triage_priority(stage, confidence: float, threshold: float) -> int:
    """1 = urgent (stage III/IV), 3 = model unsure (adjuster checks the type first), else 2."""
    if confidence < threshold:
        return 3
    return 1 if stage in ("III", "IV") else 2
