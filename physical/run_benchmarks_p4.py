"""
Part IV: query optimization for the application and pipeline workload (100x data set).

Stage A = database after Part III (07-09) with the new claim column filled, but without the
          Part IV indexes; Stage B = after sql/10_app_pipeline.sql. Each query: median of 7
          EXPLAIN (ANALYZE, BUFFERS) runs on a warm cache. Writes physical/benchmark_p4.csv
          and physical/benchmark_p4_plans.txt.
"""
import csv, json, statistics, subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = "perf_physical"
PSQL = ["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-At", "-q", "-X", "-d", DB]
RUNS = 7
Q = {
 "P1": ("Adjuster queue, most urgent first (denormalized triage_priority)",
        "SELECT claim_number, filed_date, triage_priority FROM claim WHERE assigned_employee_id = 14 "
        "AND claim_status IN ('SUBMITTED','UNDER_REVIEW') ORDER BY triage_priority, filed_date LIMIT 50"),
 "P1n": ("Same queue computed from the document JSON (no denormalization)",
        "SELECT c.claim_number, c.filed_date, min(CASE WHEN d.extracted->>'stage' IN ('III','IV') THEN 1 ELSE 2 END) AS prio "
        "FROM claim c JOIN claim_document cd ON cd.claim_number = c.claim_number JOIN document d ON d.document_id = cd.document_id "
        "WHERE c.assigned_employee_id = 14 AND c.claim_status IN ('SUBMITTED','UNDER_REVIEW') AND d.document_type = 'PATHOLOGY_REPORT' "
        "GROUP BY c.claim_number, c.filed_date ORDER BY prio, c.filed_date LIMIT 50"),
 "P2": ("Underwriting queue (referred applications)",
        "SELECT application_id, customer_id, plan_id, submitted_date FROM application WHERE application_status = 'UNDER_REVIEW' "
        "ORDER BY submitted_date LIMIT 50"),
 "P3": ("Least busy adjuster (open claims per adjuster)",
        "SELECT assigned_employee_id, count(*) FROM claim WHERE claim_status IN ('SUBMITTED','UNDER_REVIEW') GROUP BY 1"),
 "P4": ("Payments of all invoices of one policy in ONE statement (selectinload)",
        "SELECT * FROM payment WHERE invoice_number IN (SELECT invoice_number FROM invoice WHERE policy_number = 'CS-00030001')"),
 "P5": ("Portfolio exposure for the claims forecast (pipeline)",
        "SELECT ca.state_code, pc.cancer_type_code, count(*), sum(pc.benefit_amount) FROM policy p "
        "JOIN policy_party pp ON pp.policy_number = p.policy_number AND pp.party_role_code = 'INSURED' AND pp.end_date IS NULL "
        "JOIN application a ON a.application_id = p.application_id JOIN plan_coverage pc ON pc.plan_id = a.plan_id "
        "JOIN customer_address ca ON ca.customer_id = pp.customer_id AND ca.end_date IS NULL "
        "WHERE p.policy_status = 'ACTIVE' GROUP BY 1, 2"),
}


def psql(*cmds):
    args = PSQL[:]
    for c in cmds:
        args += ["-c", c]
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout


def explain(sql):
    out = psql("SET search_path TO careshield", f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}")
    return json.loads(out[out.index("["):])[0]


def nodes(plan, acc=None):
    acc = [] if acc is None else acc
    n = plan["Node Type"] + (f" ({plan['Index Name']})" if plan.get("Index Name") else f" ({plan['Relation Name']})" if plan.get("Relation Name") else "")
    acc.append(n)
    for p in plan.get("Plans", []):
        nodes(p, acc)
    return acc


def measure(ids):
    res = {}
    for k in ids:
        explain(Q[k][1])
        runs = [explain(Q[k][1]) for _ in range(RUNS)]
        top = runs[0]["Plan"]
        res[k] = dict(ms=statistics.median(r["Execution Time"] for r in runs),
                      buffers=top.get("Shared Hit Blocks", 0) + top.get("Shared Read Blocks", 0),
                      plan=" > ".join(dict.fromkeys(nodes(top))), json=runs[0]["Plan"])
    return res


if __name__ == "__main__":
    root = HERE.parent
    psql("SET search_path TO careshield", "DROP SCHEMA IF EXISTS dummy")
    subprocess.run(PSQL + ["-v", "ON_ERROR_STOP=1", "-f", str(root / "sql/08_ml_tables.sql")], capture_output=True, check=True)
    # Stage A: the new column exists and is filled (1/3 urgent), no Part IV index yet
    psql("SET search_path TO careshield",
         "ALTER TABLE claim ADD COLUMN IF NOT EXISTS triage_priority SMALLINT NOT NULL DEFAULT 2",
         "UPDATE claim SET triage_priority = 1 + (hashtext(claim_number) & 3) % 3",
         "DROP INDEX IF EXISTS ix_claim_triage_queue", "DROP INDEX IF EXISTS ix_application_review",
         "CREATE INDEX IF NOT EXISTS ix_claim_open_queue ON claim (assigned_employee_id, filed_date) WHERE claim_status IN ('SUBMITTED','UNDER_REVIEW')",
         "VACUUM ANALYZE claim", "VACUUM ANALYZE application")
    a = measure(Q)
    subprocess.run(PSQL + ["-v", "ON_ERROR_STOP=1", "-f", str(root / "sql/10_app_pipeline.sql")], capture_output=True, check=True)
    psql("SET search_path TO careshield", "VACUUM ANALYZE claim", "VACUUM ANALYZE application")
    b = measure(Q)
    with open(HERE / "benchmark_p4.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "statement", "before_ms", "after_ms", "before_buffers", "after_buffers", "before_plan", "after_plan"])
        for k in Q:
            w.writerow([k, Q[k][0], round(a[k]["ms"], 3), round(b[k]["ms"], 3), a[k]["buffers"], b[k]["buffers"], a[k]["plan"], b[k]["plan"]])
    with open(HERE / "benchmark_p4_plans.txt", "w") as f:
        for k in Q:
            for stage, r in (("before", a), ("after", b)):
                f.write(f"===== {k} {Q[k][0]} [{stage}] =====\n{Q[k][1]}\n{json.dumps(r[k]['json'], indent=1)[:5000]}\n\n")
    n_inv = psql("SET search_path TO careshield", "SELECT count(*) FROM invoice WHERE policy_number = 'CS-00030001'").split()[-1]
    print("invoices of CS-00030001:", n_inv)
    for k in Q:
        print(k, round(a[k]["ms"], 3), "->", round(b[k]["ms"], 3), "|", a[k]["plan"][:90], "=>", b[k]["plan"][:90])
