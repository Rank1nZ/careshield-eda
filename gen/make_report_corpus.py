"""
CareShield - synthetic pathology-report corpus for the document model (Project Part IV).

Writes plain-text pathology reports (fictional patients, synthetic content only):
  lake/documents/corpus/batch1/   480 reports in the formal style of the labs used so far,
                                  with labels in lake/documents/corpus/batch1_labels.csv
  lake/documents/corpus/batch2/   240 reports from a new partner lab that writes short,
                                  abbreviated reports (e.g. "NSCLC", "ccRCC", "PDAC") and
                                  often omits the ICD-10 code; labels in batch2_labels.csv

Batch 1 is the initial training set. Batch 2 is used to show what happens when the
source of unstructured data changes: it is dropped into lake/documents/inbox/ during the
demonstration, the pipeline detects lower model confidence, adjusters confirm labels,
and the model is re-trained.
Run from the project root:  python3 gen/make_report_corpus.py
"""
import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "lake" / "documents" / "corpus"
rng = random.Random(2433)

# formal wording (batch 1) and abbreviated wording (batch 2) per cancer type
VOCAB = {
    "BRST": dict(icd=["C50.4", "C50.9", "C50.2"],
                 formal=["invasive ductal carcinoma of the {side} breast", "invasive lobular carcinoma, {side} breast, upper outer quadrant",
                         "ductal carcinoma of the breast with lymphovascular invasion"],
                 short=["IDC {s} breast", "ILC {s} brst, core bx", "IDC gr 2, ER+/PR+/HER2-"],
                 extra=["Estrogen receptor positive.", "HER2 by IHC 1+."], short_extra=["Ki-67 20%", "HER2 neg"]),
    "PROS": dict(icd=["C61"],
                 formal=["acinar adenocarcinoma of the prostate, Gleason score 4+3=7", "prostatic adenocarcinoma in 6 of 12 core biopsies"],
                 short=["PCa GS 3+4=7, 5/12 cores", "prostate ca, GG2"],
                 extra=["Perineural invasion present."], short_extra=["PSA 8.4", "PNI+"]),
    "LUNG": dict(icd=["C34.1", "C34.3", "C34.9"],
                 formal=["adenocarcinoma of the {side} upper lobe of the lung", "squamous cell carcinoma of the {side} lower lobe bronchus"],
                 short=["NSCLC adeno, {S}UL", "SCLC, transbronchial bx", "NSCLC sq, {S}LL"],
                 extra=["Visceral pleural invasion not identified."], short_extra=["EGFR mut", "PD-L1 60%", "ALK neg"]),
    "CRC": dict(icd=["C18.7", "C18.2", "C20"],
                 formal=["adenocarcinoma of the sigmoid colon, moderately differentiated", "rectal adenocarcinoma invading the muscularis propria",
                         "adenocarcinoma of the ascending colon"],
                 short=["CRC sig colon, mod diff", "rectal adeno, LAR specimen", "colon ca, R hemicolectomy"],
                 extra=["Mismatch repair proteins intact."], short_extra=["MSI-H", "KRAS G12D"]),
    "MELA": dict(icd=["C43.5", "C43.6", "C43.9"],
                 formal=["malignant melanoma of the skin of the back, Breslow thickness 2.1 mm", "superficial spreading melanoma of the {side} arm"],
                 short=["MM, Breslow 1.2mm, Clark IV", "melanoma wide local exc, ulcerated"],
                 extra=["Mitotic rate 3 per square millimetre."], short_extra=["BRAF V600E", "SLNB 1/2"]),
    "BLAD": dict(icd=["C67.9", "C67.2"],
                 formal=["high-grade urothelial carcinoma of the urinary bladder", "invasive urothelial carcinoma of the bladder wall"],
                 short=["UCB HG, TURBT", "TCC bladder, muscle inv", "urothelial ca HG"],
                 extra=["Detrusor muscle present and involved."], short_extra=["cystectomy", "MIBC"]),
    "NHL": dict(icd=["C83.3", "C82.9"],
                 formal=["diffuse large B-cell lymphoma, excisional lymph node biopsy", "follicular lymphoma, grade 2, cervical lymph node"],
                 short=["DLBCL, LN exc", "FL gr 2, cervical LN", "B-cell NHL"],
                 extra=["Tumor cells are positive for CD20."], short_extra=["CD20+", "Ki-67 80%"]),
    "KIDN": dict(icd=["C64.9", "C64.1"],
                 formal=["clear cell renal cell carcinoma of the {side} kidney, radical nephrectomy", "papillary renal cell carcinoma, partial nephrectomy"],
                 short=["ccRCC, {S} nephx", "RCC Fuhrman 2", "pRCC partial nephx"],
                 extra=["Renal vein not involved."], short_extra=["ISUP gr 2", "Gerota fascia neg"]),
    "UTER": dict(icd=["C54.1", "C55"],
                 formal=["endometrioid adenocarcinoma of the endometrium, FIGO grade 1", "uterine serous carcinoma, total hysterectomy specimen"],
                 short=["EEC FIGO 1, TAH-BSO", "uterine serous ca", "endometrial ca, hyst"],
                 extra=["Myometrial invasion less than half."], short_extra=["MMR intact", "p53 abn"]),
    "PANC": dict(icd=["C25.0", "C25.9"],
                 formal=["ductal adenocarcinoma of the head of the pancreas", "pancreatic adenocarcinoma, distal pancreatectomy"],
                 short=["PDAC head, Whipple", "panc adeno, distal panc"],
                 extra=["Perineural invasion is extensive."], short_extra=["CA19-9 410", "SMV margin neg"]),
    "THYR": dict(icd=["C73"],
                 formal=["papillary thyroid carcinoma, total thyroidectomy", "follicular carcinoma of the thyroid gland"],
                 short=["PTC classic, TT", "FTC, thyroid lobe", "papillary thyr ca"],
                 extra=["Extrathyroidal extension absent."], short_extra=["BRAF V600E", "ETE neg"]),
    "LEUK": dict(icd=["C92.0", "C91.1"],
                 formal=["acute myeloid leukemia, bone marrow biopsy with 45 percent blasts", "chronic lymphocytic leukemia, peripheral blood and marrow"],
                 short=["AML, BM bx 45% blasts", "CLL/SLL, flow cyto", "B-ALL, BM aspirate"],
                 extra=["Flow cytometry confirms a clonal population."], short_extra=["FLT3-ITD", "CD5+/CD23+"]),
}
SITE_WORD = {"BRST": "breast", "PROS": "prostate", "LUNG": "lung", "CRC": "colon", "MELA": "skin", "BLAD": "bladder",
             "NHL": "lymph node", "KIDN": "kidney", "UTER": "uterus", "PANC": "pancreas", "THYR": "thyroid", "LEUK": "bone marrow"}
CONFOUNDERS = ["Metastatic deposits are seen in the liver.", "Two lymph nodes are involved by tumor.", "Small lung nodules are noted on imaging.",
               "History of benign thyroid nodule.", "Prior basal cell carcinoma of the face, excised.", "Bone scan negative.",
               "Family history of breast and colon cancer.", "No evidence of disease in the contralateral side."]
SHORT_CONF = ["mets liver", "LN 2/14 +", "lung nod on CT", "hx thyroid nodule", "prior BCC", "bone scan neg", "FHx breast/colon ca"]
STAGES = ["0", "I", "II", "III", "IV"]
TNM = {"0": "pTis pN0 M0", "I": "pT1 pN0 M0", "II": "pT3 pN0 M0", "III": "pT2 pN1 M0", "IV": "pT3 pN2 M1"}
FIRST = ["Ana", "Ben", "Chen", "Dana", "Eli", "Fatima", "Gus", "Hana", "Ivan", "June", "Kofi", "Lena", "Mei", "Nora", "Omar", "Pia"]
LAST = ["Abbott", "Baker", "Cruz", "Diaz", "Evans", "Ford", "Gupta", "Hale", "Ito", "Jones", "Kim", "Lopez", "Moss", "Novak", "Ortiz", "Park"]


def typo(text, rate):
    """Simulate OCR / typing errors by dropping or swapping characters."""
    out = []
    for w in text.split(" "):
        if len(w) > 4 and rng.random() < rate:
            i = rng.randrange(1, len(w) - 2)
            w = w[:i] + w[i + 1] + w[i] + w[i + 2:] if rng.random() < 0.5 else w[:i] + w[i + 1:]
        out.append(w)
    return " ".join(out)


def formal_report(code, stage, n):
    v = VOCAB[code]; side = rng.choice(["left", "right"])
    lines = ["SURGICAL PATHOLOGY REPORT", f"Accession: SP-{26000 + n}    Patient: {rng.choice(FIRST)} {rng.choice(LAST)} (fictional)",
             f"Date of procedure: 2026-{rng.randint(1, 11):02d}-{rng.randint(1, 28):02d}",
             "Clinical history: " + rng.choice(["abnormal imaging, rule out malignancy.", "palpable mass.", "screening finding.",
                                                "follow-up of an abnormal laboratory result."]),
             "FINAL DIAGNOSIS: " + (rng.choice(v["formal"]).format(side=side) if rng.random() > 0.12 else
                                    f"poorly differentiated carcinoma, primary site favored to be {SITE_WORD[code]}, see comment") + ".",
             rng.choice(v["extra"]) if rng.random() < 0.7 else "",
             rng.choice(CONFOUNDERS),
             f"Comment: the differential diagnosis includes metastasis from the {SITE_WORD[rng.choice(list(SITE_WORD))]}."
             if rng.random() < 0.25 else "",
             f"Pathologic stage group: {stage}" if rng.random() < 0.6 else f"AJCC stage {stage}",
             f"ICD-10-CM: {rng.choice(v['icd'])}" if rng.random() < 0.9 else "",
             "Electronically signed by the attending pathologist (fictional)."]
    return "\n".join(l for l in lines if l)


def short_report(code, stage, n):
    v = VOCAB[code]; s = rng.choice(["L", "R"])
    lines = [f"PARTNER LAB RPT #{88000 + n}", f"pt {rng.choice(FIRST)[0]}.{rng.choice(LAST)} DOS 2026-{rng.randint(1, 11):02d}-{rng.randint(1, 28):02d}",
             "Dx: " + rng.choice(v["short"]).format(s=s, S=s),
             ", ".join(rng.sample(v["short_extra"], k=min(2, len(v["short_extra"])))) + "; " + rng.choice(SHORT_CONF),
             f"AJCC {TNM[stage]}" if rng.random() < 0.7 else f"Stage {stage}",
             f"ICD {rng.choice(v['icd'])}" if rng.random() < 0.4 else ""]
    return "\n".join(typo(l, 0.08) for l in lines if l)


def write(batch, n_per_type, maker):
    folder = OUT / batch; folder.mkdir(parents=True, exist_ok=True)
    rows = []; n = 0
    for code in VOCAB:
        for _ in range(n_per_type):
            n += 1
            stage = rng.choices(STAGES, weights=[1, 4, 4, 3, 2])[0]
            name = f"{batch}_{n:04d}.txt"
            (folder / name).write_text(maker(code, stage, n) + "\n")
            rows.append(dict(file_name=name, cancer_type_code=code, stage=stage))
    with open(OUT / f"{batch}_labels.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file_name", "cancer_type_code", "stage"]); w.writeheader(); w.writerows(rows)
    return len(rows)


if __name__ == "__main__":
    print("batch1", write("batch1", 40, formal_report))
    print("batch2", write("batch2", 20, short_report))
