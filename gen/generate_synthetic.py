"""
CareShield Insurance - synthetic operational data generator (Project Part II).

Produces one CSV per operational table in ../data/synthetic. All people,
policies and claims are fictional. The generator follows the business rules
of the logical schema (A.2-1 .. A.2-6), so every row loads without
violating a constraint or trigger. A fixed seed makes the output repeatable.
"""
import csv, hashlib, json, os, random, uuid
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 2433
rng = random.Random(SEED)
# CS_CUSTOMERS scales the data set (default 1,000 customers); CS_OUT changes the output folder.
OUT = Path(os.environ.get("CS_OUT", Path(__file__).resolve().parent.parent / "data" / "synthetic"))
OUT.mkdir(parents=True, exist_ok=True)
TODAY = date(2026, 10, 31)          # data cut-off
LAKE = "supabase://careshield-data-lake/{zone}/{path}"

def write(name, header, rows):
    with open(OUT / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)
    print(f"{name:24s}{len(rows):>7,d} rows")

def add_months(d, n):
    m = d.month - 1 + n; y = d.year + m // 12; m = m % 12 + 1
    return date(y, m, min(d.day, 28))

def rdate(a, b):
    return a + timedelta(days=rng.randint(0, (b - a).days))

# ------------------------------------------------------------------ reference
STATES = [("AL","01","Alabama","South"),("AK","02","Alaska","West"),("AZ","04","Arizona","West"),
 ("AR","05","Arkansas","South"),("CA","06","California","West"),("CO","08","Colorado","West"),
 ("CT","09","Connecticut","Northeast"),("DE","10","Delaware","South"),("DC","11","District of Columbia","South"),
 ("FL","12","Florida","South"),("GA","13","Georgia","South"),("HI","15","Hawaii","West"),("ID","16","Idaho","West"),
 ("IL","17","Illinois","Midwest"),("IN","18","Indiana","Midwest"),("IA","19","Iowa","Midwest"),("KS","20","Kansas","Midwest"),
 ("KY","21","Kentucky","South"),("LA","22","Louisiana","South"),("ME","23","Maine","Northeast"),("MD","24","Maryland","South"),
 ("MA","25","Massachusetts","Northeast"),("MI","26","Michigan","Midwest"),("MN","27","Minnesota","Midwest"),
 ("MS","28","Mississippi","South"),("MO","29","Missouri","Midwest"),("MT","30","Montana","West"),("NE","31","Nebraska","Midwest"),
 ("NV","32","Nevada","West"),("NH","33","New Hampshire","Northeast"),("NJ","34","New Jersey","Northeast"),
 ("NM","35","New Mexico","West"),("NY","36","New York","Northeast"),("NC","37","North Carolina","South"),
 ("ND","38","North Dakota","Midwest"),("OH","39","Ohio","Midwest"),("OK","40","Oklahoma","South"),("OR","41","Oregon","West"),
 ("PA","42","Pennsylvania","Northeast"),("RI","44","Rhode Island","Northeast"),("SC","45","South Carolina","South"),
 ("SD","46","South Dakota","Midwest"),("TN","47","Tennessee","South"),("TX","48","Texas","South"),("UT","49","Utah","West"),
 ("VT","50","Vermont","Northeast"),("VA","51","Virginia","South"),("WA","53","Washington","West"),
 ("WV","54","West Virginia","South"),("WI","55","Wisconsin","Midwest"),("WY","56","Wyoming","West")]
OPERATING = {"NY": 0.40, "NJ": 0.20, "PA": 0.18, "MA": 0.12, "CT": 0.10}
write("state", ["state_code","state_fips","state_name","census_region","is_operating"],
      [(c, f, n, r, c in OPERATING) for c, f, n, r in STATES])

# code, name, site group, ICD-10, USCS SITE label, claim weight, sex restriction
CANCER = [
 ("BRST","Female breast cancer","Breast","C50","Female Breast",0.24,"F"),
 ("PROS","Prostate cancer","Male genital","C61","Prostate",0.16,"M"),
 ("LUNG","Lung and bronchus cancer","Respiratory","C34","Lung and Bronchus",0.13,None),
 ("CRC","Colorectal cancer","Digestive","C18-C20, C26.0","Colon and Rectum",0.10,None),
 ("MELA","Melanoma of the skin","Skin","C43","Melanomas of the Skin",0.06,None),
 ("BLAD","Urinary bladder cancer","Urinary","C67","Urinary Bladder",0.05,None),
 ("NHL","Non-Hodgkin lymphoma","Lymphoma","C82-C86, C96.3","Non-Hodgkin Lymphoma",0.05,None),
 ("KIDN","Kidney and renal pelvis cancer","Urinary","C64-C65","Kidney and Renal Pelvis",0.05,None),
 ("UTER","Uterine cancer","Female genital","C54-C55","Corpus and Uterus, NOS",0.05,"F"),
 ("PANC","Pancreatic cancer","Digestive","C25","Pancreas",0.04,None),
 ("THYR","Thyroid cancer","Endocrine","C73","Thyroid",0.04,None),
 ("LEUK","Leukemia","Leukemia","C91-C95","Leukemias",0.03,None)]
write("cancer_type", ["cancer_type_code","cancer_type_name","cancer_site_group","icd10_range","uscs_site_label"],
      [c[:5] for c in CANCER])
ICD = {"BRST":"C50.9","PROS":"C61","LUNG":"C34.9","CRC":"C18.9","MELA":"C43.9","BLAD":"C67.9","NHL":"C83.3",
       "KIDN":"C64.9","UTER":"C54.1","PANC":"C25.9","THYR":"C73","LEUK":"C92.0"}

write("party_role", ["party_role_code","description"],
      [("OWNER","Holds the contract and may change it"),("PAYER","Pays the premiums"),
       ("INSURED","Person whose cancer diagnosis triggers a benefit")])

FIRST_F = "Emma Olivia Ava Sophia Mia Isabella Amelia Harper Evelyn Abigail Emily Ella Grace Chloe Lily Hannah Zoe Nora Leah Aria Mei Yuna Priya Ana Sofia Fatima Aisha Rachel Laura Megan".split()
FIRST_M = "Liam Noah Oliver James Elijah William Henry Lucas Benjamin Daniel Michael Ethan Jacob Logan Jack Owen Samuel David Joseph Carter Wei Hiroshi Arjun Diego Omar Kevin Brian Ryan Jason Eric".split()
LAST = ("Smith Johnson Williams Brown Jones Garcia Miller Davis Rodriguez Martinez Hernandez Lopez Gonzalez Wilson "
        "Anderson Thomas Taylor Moore Jackson Martin Lee Perez Thompson White Harris Sanchez Clark Ramirez Lewis "
        "Robinson Walker Young Allen King Wright Scott Torres Nguyen Hill Flores Green Adams Nelson Baker Hall "
        "Rivera Campbell Mitchell Carter Roberts Chen Wang Kim Patel Shah Cohen Murphy Rossi Kowalski").split()
STREETS = "Main Oak Maple Cedar Elm Pine Washington Park Lake Hill Church Broad Spring Ridge Highland Union Center".split()
CITIES = {"NY":[("New York","100"),("Brooklyn","112"),("Buffalo","142"),("Rochester","146"),("Albany","122")],
          "NJ":[("Newark","071"),("Jersey City","073"),("Trenton","086"),("Princeton","085")],
          "PA":[("Philadelphia","191"),("Pittsburgh","152"),("Allentown","181"),("Harrisburg","171")],
          "MA":[("Boston","021"),("Cambridge","021"),("Worcester","016"),("Springfield","011")],
          "CT":[("Hartford","061"),("New Haven","065"),("Stamford","069")]}

def person(gender):
    first = rng.choice(FIRST_F if gender == "F" else FIRST_M if gender == "M" else FIRST_F + FIRST_M)
    return first, rng.choice(LAST)

# employees
ROLES = ["ADMINISTRATOR"]*5 + ["UNDERWRITER"]*6 + ["CLAIMS_ADJUSTER"]*8 + ["ANALYST"]*3 + ["MANAGER"]*2
emps = []
for i, role in enumerate(ROLES, start=1):
    fn, ln = person(rng.choice("FM"))
    emps.append((i, fn, ln, role, f"{fn.lower()}.{ln.lower()}{i}@careshield.example", rdate(date(2015,1,1), date(2021,12,31))))
write("employee", ["employee_id","first_name","last_name","job_role","email","hire_date"], emps)
EMP = {r: [e[0] for e in emps if e[3] == r] for r in set(ROLES)}

# ------------------------------------------------------------------ products
write("product", ["product_code","product_name","product_type","description","product_status"], [
 ("CS-LS","CareShield Lump-Sum Cancer Benefit","LUMP_SUM","One-time cash benefit on first diagnosis of a covered cancer","ACTIVE"),
 ("CS-HI","CareShield Cancer Hospital Indemnity","HOSPITAL_INDEMNITY","Fixed benefit for cancer-related hospital treatment","ACTIVE")])
PLANS = [  # id, product, name, premium, waiting, lifetime max, min age, max age, benefit by tier
 (1,"CS-LS","Basic",21.50,90,10000,18,64,"basic"), (2,"CS-LS","Standard",37.90,30,25000,18,69,"std"),
 (3,"CS-LS","Premium",61.40,30,50000,18,69,"prem"), (4,"CS-HI","Basic",17.80,30,15000,18,74,"hi1"),
 (5,"CS-HI","Plus",28.60,30,30000,18,74,"hi2")]
write("plan", ["plan_id","product_code","plan_name","base_monthly_premium","waiting_period_days",
               "lifetime_max_benefit","min_issue_age","max_issue_age","plan_status"],
      [p[:8] + ("ACTIVE",) for p in PLANS])
BASIC_TYPES = {"BRST","PROS","LUNG","CRC","MELA","UTER"}
cov = []
for pid, prod, name, *_ , tier in PLANS:
    for c in CANCER:
        code = c[0]
        if tier == "basic" and code not in BASIC_TYPES: continue
        amt = {"basic":10000,"std":25000,"prem":50000,"hi1":7500,"hi2":15000}[tier]
        if code in ("MELA","THYR") and tier in ("basic","std","prem"): amt = amt * 0.5   # lower benefit for early-stage-prone sites
        note = "Paid at 50% of the plan benefit" if amt != {"basic":10000,"std":25000,"prem":50000,"hi1":7500,"hi2":15000}[tier] else None
        cov.append((pid, code, f"{amt:.2f}", note))
write("plan_coverage", ["plan_id","cancer_type_code","benefit_amount","coverage_note"], cov)
COVER = {(r[0], r[1]): float(r[2]) for r in cov}
PLAN = {p[0]: p for p in PLANS}

# ------------------------------------------------------------------ customers
N_CUST = int(os.environ.get("CS_CUSTOMERS", 1000))
SCALE = N_CUST / 1000
custs, addrs = [], []
ADDR = {}   # customer -> list of (start, end, state)
for cid in range(1, N_CUST + 1):
    g = rng.choices("FMX", weights=[51, 48, 1])[0]
    fn, ln = person(g)
    dob = rdate(date(1951, 1, 1), date(2006, 6, 30))
    since = rdate(date(2021, 1, 1), date(2026, 6, 30))
    custs.append((cid, fn, ln, dob, g, rng.random() < 0.14, f"{fn.lower()}.{ln.lower()}{cid}@mail.example",
                  f"{rng.randint(201,989)}-{rng.randint(200,999)}-{rng.randint(1000,9999)}", since))
    st = rng.choices(list(OPERATING), weights=list(OPERATING.values()))[0]
    start = since - timedelta(days=rng.randint(30, 2000))
    periods = []
    if rng.random() < 0.12:                                   # moved once (scenario S6)
        move = rdate(since + timedelta(days=60), TODAY - timedelta(days=30))
        st2 = rng.choice([s for s in OPERATING if s != st]) if rng.random() < 0.6 else st
        periods = [(start, move, st), (move, None, st2)]
    else:
        periods = [(start, None, st)]
    ADDR[cid] = periods
    for s, e, stc in periods:
        city, zp = rng.choice(CITIES[stc])
        addrs.append((cid, s, f"{rng.randint(1,9999)} {rng.choice(STREETS)} St", rng.choice(["", "", f"Apt {rng.randint(1,40)}"]),
                      city, stc, zp + f"{rng.randint(0,99):02d}", e or ""))
write("customer", ["customer_id","first_name","last_name","date_of_birth","gender","tobacco_use","email","phone","customer_since"], custs)
write("customer_address", ["customer_id","start_date","address_line1","address_line2","city","state_code","zip_code","end_date"], addrs)
CUST = {c[0]: c for c in custs}

def state_on(cid, d):
    for s, e, st in ADDR[cid]:
        if s <= d and (e is None or d < e): return st
    return ADDR[cid][0][2]

def age_on(cid, d):
    dob = CUST[cid][3]; return d.year - dob.year - ((d.month, d.day) < (dob.month, dob.day))

# ------------------------------------------------------------------ applications and policies
ids = list(CUST); rng.shuffle(ids)
dependents = ids[:round(120 * SCALE)]          # insured spouses/children: no application of their own (scenario S2)
applicants = ids[round(120 * SCALE):]
apps, pols, parties = [], [], []
app_id, pol_no = 0, 0
POLICY = {}
for cid in applicants:
    n_app = 2 if rng.random() < 0.08 else 1
    first_sub = max(CUST[cid][8], date(2021, 3, 1))
    for k in range(n_app):
        sub = rdate(first_sub, TODAY - timedelta(days=20))
        age = age_on(cid, sub)
        options = [p for p in PLANS if p[6] <= age <= p[7]]
        if not options: continue
        plan = rng.choices(options, weights=[3, 4, 2, 2, 1][:len(options)])[0]
        quote = plan[3] * (1 + max(0, age - 30) * 0.025) * (1.35 if CUST[cid][5] else 1.0)
        status = rng.choices(["APPROVED","DECLINED","WITHDRAWN","UNDER_REVIEW","SUBMITTED"], weights=[80, 8, 4, 4, 4])[0]
        if sub > TODAY - timedelta(days=25) and status in ("APPROVED","DECLINED"): status = "UNDER_REVIEW"
        decision = sub + timedelta(days=rng.randint(3, 20)) if status in ("APPROVED","DECLINED") else None
        reviewer = rng.choice(EMP["UNDERWRITER"]) if status != "SUBMITTED" else None
        req_eff = sub + timedelta(days=rng.randint(10, 40))
        app_id += 1
        apps.append((app_id, cid, plan[0], reviewer or "", sub, req_eff, f"{quote:.2f}", status, decision or ""))
        if status != "APPROVED": continue
        if k == 1 and any(p["owner"] == cid and p["status"] == "ACTIVE" for p in POLICY.values()):
            continue   # second approved application of a customer who already holds an active policy: not issued
        pol_no += 1
        pn = f"CS-{pol_no:08d}"
        eff = max(req_eff, decision)
        eff = date(eff.year, eff.month, 1) if eff.day == 1 else add_months(date(eff.year, eff.month, 1), 1)
        if eff > TODAY: eff = date(TODAY.year, TODAY.month, 1)
        if eff < decision: eff = decision
        pstatus = rng.choices(["ACTIVE","LAPSED","CANCELLED"], weights=[90, 5, 5])[0]
        canc = None
        if pstatus == "CANCELLED":
            if (TODAY - eff).days < 90: pstatus = "ACTIVE"
            else: canc = rdate(eff + timedelta(days=60), TODAY)
        mode = "QUARTERLY" if rng.random() < 0.1 else "MONTHLY"
        prem = float(f"{quote:.2f}")
        term_end = add_months(eff, 60)
        if pstatus == "ACTIVE" and term_end <= TODAY: pstatus = "EXPIRED"   # 5-year term already ended
        insureds = [(cid, "SELF")]
        payer = cid
        if rng.random() < 0.13 and dependents:
            dep = dependents.pop()
            rel = "CHILD" if age_on(dep, eff) < 26 else "SPOUSE"
            insureds.append((dep, rel)); prem = round(prem * 1.45, 2)
            if rel == "SPOUSE" and rng.random() < 0.25: payer = dep
        POLICY[pn] = dict(app=app_id, plan=plan[0], eff=eff, end=term_end, canc=canc, status=pstatus,
                          mode=mode, prem=prem, owner=cid, payer=payer, insureds=insureds)
        pols.append((pn, app_id, state_on(cid, eff), eff, term_end, pstatus, mode, f"{prem:.2f}", canc or ""))
        parties.append((pn, cid, "OWNER", "SELF", eff, ""))
        parties.append((pn, payer, "PAYER", "SELF" if payer == cid else "SPOUSE", eff, ""))
        for ins, rel in insureds:
            parties.append((pn, ins, "INSURED", rel, eff, ""))
write("application", ["application_id","customer_id","plan_id","reviewed_by_employee_id","submitted_date",
                      "requested_effective_date","quoted_monthly_premium","application_status","decision_date"], apps)
write("policy", ["policy_number","application_id","issue_state_code","effective_date","term_end_date","policy_status",
                 "premium_mode","monthly_premium","cancellation_date"], pols)
write("policy_party", ["policy_number","customer_id","party_role_code","relationship_to_owner","start_date","end_date"], parties)

# ------------------------------------------------------------------ invoices and payments
invs, pays = [], []
inv_no = pay_id = 0
for pn, p in POLICY.items():
    stop = min(p["canc"] or TODAY, TODAY, p["end"] - timedelta(days=1))
    step = 3 if p["mode"] == "QUARTERLY" else 1
    starts = []
    d = p["eff"]
    while d <= stop:
        starts.append(d); d = add_months(d, step)
    lapse_from = len(starts) - 2 if p["status"] == "LAPSED" else None
    for i, s in enumerate(starts):
        inv_no += 1
        e = add_months(s, step) - timedelta(days=1)
        due = s + timedelta(days=14)
        amt = round(p["prem"] * step, 2)
        inum = f"INV-{inv_no:09d}"
        if lapse_from is not None and i >= lapse_from:
            status = "OVERDUE"
        elif due > TODAY:
            status = "OPEN"
        else:
            status = rng.choices(["PAID","OVERDUE","PARTIAL"], weights=[96, 2, 2])[0]
        invs.append((inum, pn, s, e, due, f"{amt:.2f}", status))
        method = rng.choices(["ACH","CARD","CHECK"], weights=[60, 35, 5])[0]
        payer = "" if rng.random() < 0.05 else p["payer"]
        if status == "PAID":
            if rng.random() < 0.02:
                half = round(amt / 2, 2)
                for part in (half, round(amt - half, 2)):
                    pay_id += 1; pays.append((pay_id, inum, payer, due - timedelta(days=rng.randint(0, 10)), f"{part:.2f}", method, "SETTLED"))
            else:
                pay_id += 1; pays.append((pay_id, inum, payer, due - timedelta(days=rng.randint(-3, 12)), f"{amt:.2f}", method, "SETTLED"))
        elif status == "PARTIAL":
            pay_id += 1; pays.append((pay_id, inum, payer, due, f"{round(amt * 0.5, 2):.2f}", method, "SETTLED"))
write("invoice", ["invoice_number","policy_number","billing_period_start","billing_period_end","due_date","amount_due","invoice_status"], invs)
write("payment", ["payment_id","invoice_number","payer_customer_id","payment_date","amount_paid","payment_method","payment_status"], pays)

# ------------------------------------------------------------------ claims
claims, hist, cpays, docs, cdocs, adocs = [], [], [], [], [], []
cl_no = cp_id = 0
pol_items = [(pn, p) for pn, p in POLICY.items() if (TODAY - p["eff"]).days > 120]
rng.shuffle(pol_items)
for pn, p in pol_items[:round(150 * SCALE)]:
    ins, _ = rng.choice(p["insureds"])
    g = CUST[ins][4]
    valid_types = [c for c in CANCER if c[6] in (None, g)]
    ctype = rng.choices(valid_types, weights=[c[5] for c in valid_types])[0][0]
    last = min(p["canc"] or TODAY, TODAY, p["end"] - timedelta(days=1)) - timedelta(days=15)
    in_wait = rng.random() < 0.06
    w = PLAN[p["plan"]][4]
    if in_wait and w > 0:
        diag = p["eff"] + timedelta(days=rng.randint(0, max(w - 1, 0)))
    else:
        lo = p["eff"] + timedelta(days=w)
        if lo >= last: continue
        diag = rdate(lo, last)
    if diag > TODAY - timedelta(days=10): continue
    filed = min(diag + timedelta(days=rng.randint(5, 60)), TODAY)
    benefit = COVER.get((p["plan"], ctype))
    covered = benefit is not None and not (in_wait and w > 0)
    claimed = benefit if benefit else 10000.0
    age_days = (TODAY - filed).days
    if not covered:
        final = "DENIED" if age_days > 20 else "UNDER_REVIEW"
    else:
        final = rng.choices(["PAID","APPROVED","UNDER_REVIEW","SUBMITTED","DENIED"], weights=[64, 10, 10, 6, 4])[0]
        if age_days < 15 and final in ("PAID","APPROVED"): final = "UNDER_REVIEW"
    approved = benefit if final in ("APPROVED","PAID") else (0 if final == "DENIED" else None)
    cl_no += 1
    cn = f"CL-{cl_no:08d}"
    adj = rng.choice(EMP["CLAIMS_ADJUSTER"]) if final != "SUBMITTED" else None
    claims.append((cn, pn, ins, ctype, adj or "", diag, filed, f"{claimed:.2f}",
                   "" if approved is None else f"{approved:.2f}", final))
    seq = {"SUBMITTED":["SUBMITTED"], "UNDER_REVIEW":["SUBMITTED","UNDER_REVIEW"],
           "APPROVED":["SUBMITTED","UNDER_REVIEW","APPROVED"], "PAID":["SUBMITTED","UNDER_REVIEW","APPROVED","PAID"],
           "DENIED":["SUBMITTED","UNDER_REVIEW","DENIED"]}[final]
    t = datetime.combine(filed, datetime.min.time()) + timedelta(hours=rng.randint(8, 17), minutes=rng.randint(0, 59))
    pay_day = None
    for s in seq:
        note = {"SUBMITTED":"Claim received","UNDER_REVIEW":"Medical documents requested and received",
                "APPROVED":"Covered diagnosis confirmed","PAID":"Benefit paid",
                "DENIED":"Not covered: " + ("waiting period" if in_wait else "cancer type not in plan") if not covered else "Not covered after review"}[s]
        hist.append((cn, t.strftime("%Y-%m-%d %H:%M:%S"), s, note, "" if s == "SUBMITTED" else adj))
        if s == "PAID": pay_day = t.date()
        t += timedelta(days=rng.randint(2, 12), hours=rng.randint(1, 6))
        if t.date() > TODAY:   # clamp to the data cut-off, keeping the timestamps of one claim strictly increasing
            prev = datetime.strptime(hist[-1][1], "%Y-%m-%d %H:%M:%S")
            t = max(datetime.combine(TODAY, datetime.min.time()) + timedelta(hours=16, minutes=len(hist) % 50), prev + timedelta(minutes=1))
    if final == "PAID":
        n_inst = 2 if PLAN[p["plan"]][1] == "CS-HI" and rng.random() < 0.5 else 1
        for k in range(n_inst):
            cp_id += 1
            cpays.append((cp_id, cn, min(pay_day + timedelta(days=30 * k), TODAY), f"{approved / n_inst:.2f}", rng.choice(["ACH","ACH","CHECK"])))
    # unstructured documents attached to the claim (metadata; files live in the lake)
    for dtype, purpose in [("CLAIM_FORM","CLAIM_FORM"), ("PATHOLOGY_REPORT","PATHOLOGY_REPORT")] + \
                          ([("PHYSICIAN_STATEMENT","PHYSICIAN_STATEMENT")] if rng.random() < 0.5 else []):
        did = uuid.UUID(int=rng.getrandbits(128), version=4)
        fname = f"{dtype.lower()}_{cn}.pdf"
        extracted = None
        if dtype == "PATHOLOGY_REPORT":
            extracted = {"icd10_code": ICD[ctype], "diagnosis_date": diag.isoformat(), "primary_site": ctype,
                         "stage": rng.choice(["0","I","II","III","IV"]), "ocr_confidence": round(rng.uniform(0.86, 0.99), 2)}
        docs.append((did, LAKE.format(zone="documents", path=f"claims/{cn}/{fname}"), dtype, "application/pdf",
                     rng.randint(80_000, 2_400_000), hashlib.sha256(f"{cn}{dtype}".encode()).hexdigest(),
                     (datetime.combine(filed, datetime.min.time()) + timedelta(hours=rng.randint(9, 18))).strftime("%Y-%m-%d %H:%M:%S"),
                     "PHI", add_months(filed, 120), json.dumps(extracted) if extracted else "",
                     "ocr-ner-pipeline v1" if extracted else ""))
        cdocs.append((cn, did, purpose))
write("claim", ["claim_number","policy_number","insured_customer_id","cancer_type_code","assigned_employee_id",
                "diagnosis_date","filed_date","claimed_amount","approved_amount","claim_status"], claims)
write("claim_status_history", ["claim_number","status_change_ts","claim_status","note","changed_by_employee_id"], hist)
write("claim_payment", ["claim_payment_id","claim_number","payment_date","payment_amount","payment_method"], cpays)

# application forms (one scanned form per application)
for a in apps:
    did = uuid.UUID(int=rng.getrandbits(128), version=4)
    docs.append((did, LAKE.format(zone="documents", path=f"applications/{a[0]}/application_form_{a[0]}.pdf"), "APPLICATION_FORM",
                 "application/pdf", rng.randint(150_000, 900_000), hashlib.sha256(f"app{a[0]}".encode()).hexdigest(),
                 f"{a[4]} 10:00:00", "PII", add_months(a[4], 84), "", ""))
    adocs.append((a[0], did, "APPLICATION_FORM"))

# customer interactions with call transcripts
TOPICS = ["BILLING","CLAIM_STATUS","COVERAGE_QUESTION","ADDRESS_CHANGE","COMPLAINT","POLICY_CHANGE"]
inter = []
claim_by_pol = {}
for c in claims: claim_by_pol.setdefault(c[1], []).append(c[0])
POLICY_ITEMS = list(POLICY.items())
for iid in range(1, round(800 * SCALE) + 1):
    pn, p = rng.choice(POLICY_ITEMS)
    cust = p["owner"]
    topic = rng.choices(TOPICS, weights=[30, 20, 20, 8, 10, 12])[0]
    rel_claim = rng.choice(claim_by_pol[pn]) if topic == "CLAIM_STATUS" and pn in claim_by_pol else ""
    channel = rng.choices(["PHONE","CHAT","EMAIL","SURVEY"], weights=[45, 25, 20, 10])[0]
    ts = datetime.combine(rdate(p["eff"], TODAY), datetime.min.time()) + timedelta(hours=rng.randint(8, 20), minutes=rng.randint(0, 59))
    senti = round(max(-1, min(1, rng.gauss(-0.45 if topic == "COMPLAINT" else 0.15, 0.35))), 2)
    did = ""
    if channel in ("PHONE","CHAT","EMAIL"):
        u = uuid.UUID(int=rng.getrandbits(128), version=4); did = u
        ext = "txt" if channel != "EMAIL" else "eml"
        docs.append((u, LAKE.format(zone="documents", path=f"interactions/{ts.year}/{iid:06d}.{ext}"),
                     "CALL_TRANSCRIPT" if channel != "EMAIL" else "EMAIL", "text/plain", rng.randint(2_000, 40_000),
                     hashlib.sha256(f"int{iid}".encode()).hexdigest(), ts.strftime("%Y-%m-%d %H:%M:%S"), "PII",
                     add_months(ts.date(), 36), json.dumps({"language": "en", "keywords": [topic.lower().replace('_', ' ')]}),
                     "speech-to-text + keyword v1"))
    attrs = {"resolved": rng.random() < 0.85, "handle_minutes": rng.randint(2, 35)}
    if channel == "SURVEY": attrs["nps"] = rng.randint(0, 10)
    inter.append((iid, cust, channel, ts.strftime("%Y-%m-%d %H:%M:%S"), pn, rel_claim, did, topic, senti, json.dumps(attrs)))
write("document", ["document_id","storage_uri","document_type","media_type","file_size_bytes","sha256","uploaded_at",
                   "pii_level","retention_until","extracted","extraction_model"], docs)
write("claim_document", ["claim_number","document_id","purpose"], cdocs)
write("application_document", ["application_id","document_id","purpose"], adocs)
write("customer_interaction", ["interaction_id","customer_id","channel","interaction_ts","related_policy_number",
                               "related_claim_number","document_id","topic","sentiment_score","attributes"], inter)
