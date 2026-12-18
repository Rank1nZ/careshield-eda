"""Offline check of the models (no database): reproduces the numbers reported for Part IV."""
import csv
import pandas as pd
from sklearn.model_selection import train_test_split
from careshield_core import config
from . import doc_model, risk_models, textextract


def _corpus(batch):
    folder = config.LAKE / "documents" / "corpus"
    rows = list(csv.DictReader(open(folder / f"{batch}_labels.csv")))
    texts = [textextract.extract_text(folder / batch / r["file_name"]) for r in rows]
    return texts, [r["cancer_type_code"] for r in rows], [r["stage"] for r in rows]


def selftest() -> dict:
    out = {}
    t1, y1, s1 = _corpus("batch1"); t2, y2, s2 = _corpus("batch2")
    a, b, ya, yb = train_test_split(t1, y1, test_size=0.25, stratify=y1, random_state=config.SEED)
    v1 = doc_model.train(a, ya)
    c, d, yc, yd = train_test_split(t2, y2, test_size=0.5, stratify=y2, random_state=config.SEED)
    v2 = doc_model.train(a + c, ya + yc)
    th = config.CONFIDENCE_THRESHOLD
    out["document_model"] = {
        "v1 (batch 1 only) on batch-1 holdout": doc_model.evaluate(v1, b, yb, th),
        "v1 on new partner-lab reports (batch-2 holdout)": doc_model.evaluate(v1, d, yd, th),
        "v2 (re-trained with 120 confirmed batch-2 labels) on batch-2 holdout": doc_model.evaluate(v2, d, yd, th),
        "v2 on batch-1 holdout": doc_model.evaluate(v2, b, yb, th),
    }
    stages = [textextract.parse_fields(t)["stage"] for t in t1 + t2]
    out["stage_rule_accuracy"] = round(sum(p == s for p, s in zip(stages, s1 + s2)) / len(stages), 4)
    d_ = risk_models.county_features(config.LAKE)
    r1 = risk_models.train_m1(d_); r2 = risk_models.train_m2(r1["frame"])
    ct = pd.read_csv(config.ROOT / "data" / "synthetic" / "cancer_type.csv")
    r3 = risk_models.train_m3(risk_models.incidence_series(config.LAKE, dict(zip(ct.uscs_site_label, ct.cancer_type_code))),
                              config.OPERATING_STATES)
    out["M1"], out["M2"], out["M3"] = r1["metrics"], r2["metrics"], r3["metrics"]
    out["drift_scenario"] = drift_scenario()
    return out


def drift_scenario() -> dict:
    """Replays scripts/demo_drift.py with the same rules as run.py (no database)."""
    from datetime import date
    folder = config.LAKE / "documents" / "corpus"
    b1 = list(csv.DictReader(open(folder / "batch1_labels.csv"))); b2 = list(csv.DictReader(open(folder / "batch2_labels.csv")))
    read = lambda b, r: textextract.extract_text(folder / b / r["file_name"])
    v1 = doc_model.train([read("batch1", r) for r in b1], [r["cancer_type_code"] for r in b1])       # first pipeline run
    files = sorted(b2, key=lambda r: r["file_name"]); first, second = files[::2], files[1::2]
    th = config.CONFIDENCE_THRESHOLD
    step1 = doc_model.evaluate(v1, [read("batch2", r) for r in first], [r["cancer_type_code"] for r in first], th)
    # training set of step 3, ordered by storage URI as labelled_examples() does
    ex = sorted([(f"documents/corpus/batch1/{r['file_name']}", read("batch1", r), r["cancer_type_code"]) for r in b1] +
                [(f"documents/reports/{date.today():%Y}/{r['file_name']}", read("batch2", r), r["cancer_type_code"]) for r in first])
    texts, labels = [e[1] for e in ex], [e[2] for e in ex]
    tr, te = train_test_split(range(len(texts)), test_size=0.25, stratify=labels, random_state=config.SEED)
    ch = doc_model.train([texts[i] for i in tr], [labels[i] for i in tr])
    hold_t, hold_y = [texts[i] for i in te], [labels[i] for i in te]
    v2 = doc_model.train(texts, labels)
    step4 = doc_model.evaluate(v2, [read("batch2", r) for r in second], [r["cancer_type_code"] for r in second], th)
    return {"step1_v1_on_first_batch": step1, "step3_challenger_holdout": doc_model.evaluate(ch, hold_t, hold_y, th),
            "step3_champion_v1_same_holdout": doc_model.evaluate(v1, hold_t, hold_y, th),
            "step4_v2_on_second_batch": step4, "training_examples": len(texts)}
