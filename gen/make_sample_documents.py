"""
Writes sample unstructured files into lake/documents/ for a subset of the
document rows in data/synthetic/document.csv (synthetic content only):
  - pathology reports and claim forms as PDF (claims/<claim>/...)
  - call transcripts as plain text (interactions/<year>/...)
The text of each pathology report agrees with the JSON in document.extracted,
which is what an OCR/NLP step would have produced from the file.
"""
import csv, hashlib, json, random
from pathlib import Path
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
SYN = ROOT / "data" / "synthetic"
DOCS = ROOT / "lake" / "documents"
rng = random.Random(7)

def rows(name):
    return list(csv.DictReader(open(SYN / f"{name}.csv")))
claims = {r["claim_number"]: r for r in rows("claim")}
cust = {r["customer_id"]: r for r in rows("customer")}
ctype = {r["cancer_type_code"]: r for r in rows("cancer_type")}
docs = rows("document")
links = {r["document_id"]: r["claim_number"] for r in rows("claim_document")}
inter = {r["document_id"]: r for r in rows("customer_interaction") if r["document_id"]}

def local(uri):
    return DOCS.parent / uri.split("careshield-data-lake/", 1)[1]

def pdf(path, title, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setFont("Helvetica-Bold", 14); c.drawString(72, 720, title)
    c.setFont("Helvetica", 9); c.drawString(72, 704, "SYNTHETIC SAMPLE - fictional patient, generated for the CareShield course project")
    c.setFont("Helvetica", 11); y = 676
    for ln in lines:
        c.drawString(72, y, ln); y -= 18
    c.save()

made = []
path_docs = [d for d in docs if d["document_type"] == "PATHOLOGY_REPORT"][:12]
form_docs = [d for d in docs if d["document_type"] == "CLAIM_FORM"][:6]
for d in path_docs:
    cl = claims[links[d["document_id"]]]; p = cust[cl["insured_customer_id"]]; ex = json.loads(d["extracted"])
    pdf(local(d["storage_uri"]), "Surgical Pathology Report", [
        f"Patient: {p['first_name']} {p['last_name']}    DOB: {p['date_of_birth']}    Sex: {p['gender']}",
        f"Specimen received: {ex['diagnosis_date']}    Report date: {ex['diagnosis_date']}",
        f"Clinical history: evaluation of suspected {ctype[cl['cancer_type_code']]['cancer_type_name'].lower()}.",
        "Gross description: specimen received in formalin, measured and submitted in entirety.",
        f"FINAL DIAGNOSIS: malignant neoplasm, primary site consistent with {ctype[cl['cancer_type_code']]['cancer_site_group'].lower()}.",
        f"ICD-10-CM: {ex['icd10_code']}    Pathologic stage group: {ex['stage']}",
        "Electronically signed by: Dr. A. Example, MD (fictional)"])
    made.append(d)
for d in form_docs:
    cl = claims[links[d["document_id"]]]; p = cust[cl["insured_customer_id"]]
    pdf(local(d["storage_uri"]), "CareShield Cancer Benefit Claim Form", [
        f"Claim number: {cl['claim_number']}    Policy number: {cl['policy_number']}",
        f"Insured: {p['first_name']} {p['last_name']}    Date of birth: {p['date_of_birth']}",
        f"Date of diagnosis: {cl['diagnosis_date']}    Date filed: {cl['filed_date']}",
        f"Type of cancer: {ctype[cl['cancer_type_code']]['cancer_type_name']}",
        f"Amount claimed: ${float(cl['claimed_amount']):,.2f}",
        "Attachments: pathology report, physician statement",
        "Signature of insured: (signed)"])
    made.append(d)

LINES = {
 "BILLING": ["Customer: Hi, I was charged twice this month for my premium.",
             "Agent: I can see two payments on your invoice. I will refund the duplicate within five business days."],
 "CLAIM_STATUS": ["Customer: I sent my pathology report last week. Is my claim approved yet?",
                  "Agent: The report was received and the claim is under review. You should hear from us within ten days."],
 "COVERAGE_QUESTION": ["Customer: Does my Basic plan cover thyroid cancer?",
                       "Agent: The Basic plan covers six cancer types. Thyroid cancer is covered in the Standard and Premium plans."],
 "COMPLAINT": ["Customer: This is the third time I have called and nobody has called me back.",
               "Agent: I am sorry about that. I have escalated your case to a supervisor today."],
 "ADDRESS_CHANGE": ["Customer: I moved from New Jersey to New York last month.",
                    "Agent: I have updated your address. Your premium does not change."],
 "POLICY_CHANGE": ["Customer: I would like to add my husband to my policy.",
                   "Agent: I can send you the application to add an insured person."]}
for did, it in list(inter.items())[:12]:
    d = next(x for x in docs if x["document_id"] == did)
    path = local(d["storage_uri"]); path.parent.mkdir(parents=True, exist_ok=True)
    body = [f"SYNTHETIC SAMPLE - {d['document_type']}", f"Channel: {it['channel']}   Time: {it['interaction_ts']}",
            f"Policy: {it['related_policy_number']}   Topic: {it['topic']}", ""] + LINES[it["topic"]]
    path.write_text("\n".join(body) + "\n")
    made.append(d)

with open(DOCS / "_manifest.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["document_id", "storage_uri", "document_type", "local_sha256"])
    for d in made:
        w.writerow([d["document_id"], d["storage_uri"], d["document_type"], hashlib.sha256(local(d["storage_uri"]).read_bytes()).hexdigest()])
print(len(made), "sample documents written")
