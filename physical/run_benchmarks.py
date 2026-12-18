"""
Before/after benchmark of the physical design (Project Part III).

Runs the same workload against two copies of the 100x data set:
  perf_logical  - Part II logical schema (01-06)
  perf_physical - the same data after 07_physical_design.sql
Each query runs 7 times with EXPLAIN (ANALYZE, BUFFERS); the median
execution time, the shared buffers touched and the main plan node are kept.
Writes physical/benchmark_results.csv and physical/benchmark_plans.txt.
"""
import csv, json, statistics, subprocess, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PSQL = ["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-At", "-q", "-X"]
RUNS = 7

# id, use case, query on the logical schema, query on the physical schema (None = same)
WORKLOAD = [
 ("B1", "Dunning run: unpaid invoices due before a date",
  "SELECT invoice_number, policy_number, amount_due FROM invoice WHERE invoice_status IN ('OPEN','PARTIAL','OVERDUE') AND due_date < DATE '2026-10-01' ORDER BY due_date", None),
 ("B2", "Billing history of one policy",
  "SELECT * FROM invoice WHERE policy_number = 'CS-00030001' ORDER BY billing_period_start", None),
 ("B3", "Monthly payment report (one month)",
  "SELECT payment_method, count(*), sum(amount_paid) FROM payment WHERE payment_date >= DATE '2025-03-01' AND payment_date < DATE '2025-04-01' GROUP BY payment_method", None),
 ("B4", "Adjuster work queue",
  "SELECT claim_number, filed_date FROM claim WHERE claim_status IN ('SUBMITTED','UNDER_REVIEW') AND assigned_employee_id = 14 ORDER BY filed_date", None),
 ("B5", "Customer login / quote lookup by e-mail",
  "SELECT customer_id FROM customer WHERE lower(email) = lower('Samuel.Hall54321@mail.example')", None),
 ("B6", "Call-centre search on part of a name",
  "SELECT customer_id, last_name, first_name FROM customer WHERE (last_name || ' ' || first_name) ILIKE '%kowalski isa%'", None),
 ("B7", "Customer portal: my current policies",
  "SELECT policy_number, party_role_code FROM policy_party WHERE customer_id = 97529 AND end_date IS NULL", None),
 ("B8", "Claims against incidence for one state",
  "SELECT * FROM v_claims_vs_incidence WHERE state_code = 'NY'",
  "SELECT * FROM mv_claims_vs_incidence WHERE state_code = 'NY'"),
 ("B9", "Monthly premium KPI dashboard (2026)",
  """WITH paid AS (SELECT invoice_number, sum(amount_paid) AS paid FROM payment WHERE payment_status = 'SETTLED' GROUP BY invoice_number)
     SELECT date_trunc('month', i.billing_period_start)::date AS m, p.issue_state_code, pl.product_code,
            count(*), sum(i.amount_due), coalesce(sum(pd.paid), 0)
       FROM invoice i JOIN policy p ON p.policy_number = i.policy_number
       JOIN application a ON a.application_id = p.application_id JOIN plan pl ON pl.plan_id = a.plan_id
       LEFT JOIN paid pd ON pd.invoice_number = i.invoice_number
      WHERE i.billing_period_start >= DATE '2026-01-01' GROUP BY 1, 2, 3""",
  "SELECT * FROM mv_premium_monthly WHERE billing_month >= DATE '2026-01-01'"),
]

def explain(db, sql):
    out = subprocess.run(PSQL + ["-d", db, "-c", "SET search_path TO careshield;",
                                 "-c", f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out[out.index("["):])[0]

def main_node(plan):
    """First node below sorts/aggregates/gathers that actually reads data."""
    p = plan
    while p.get("Node Type") in ("Sort", "Aggregate", "Gather", "Gather Merge", "Limit", "Result", "Hash Join",
                                 "Nested Loop", "Merge Join", "Append", "Subquery Scan", "Incremental Sort",
                                 "Materialize", "Hash") and p.get("Plans"):
        if p["Node Type"] == "Append":
            return f"Append over {len(p['Plans'])} partition(s): {p['Plans'][0]['Node Type']}"
        p = p["Plans"][0]
    name = p["Node Type"]
    if p.get("Index Name"): name += f" ({p['Index Name']})"
    elif p.get("Relation Name"): name += f" ({p['Relation Name']})"
    return name

rows, plans = [], []
for bid, label, q_log, q_phys in WORKLOAD:
    res = {}
    for db, q in (("perf_logical", q_log), ("perf_physical", q_phys or q_log)):
        explain(db, q)                                    # warm-up (cache)
        runs = [explain(db, q) for _ in range(RUNS)]
        ms = statistics.median(r["Execution Time"] for r in runs)
        top = runs[0]["Plan"]
        buffers = top.get("Shared Hit Blocks", 0) + top.get("Shared Read Blocks", 0)
        res[db] = (ms, buffers, main_node(top), top.get("Actual Rows"))
        plans.append(f"===== {bid} {label} [{db}] =====\n{q}\n" + json.dumps(runs[0]["Plan"], indent=1)[:6000] + "\n")
    lg, ph = res["perf_logical"], res["perf_physical"]
    rows.append(dict(id=bid, use_case=label, rows=lg[3],
                     logical_ms=round(lg[0], 3), physical_ms=round(ph[0], 3), speedup=round(lg[0] / ph[0], 1) if ph[0] else None,
                     logical_buffers=lg[1], physical_buffers=ph[1], logical_plan=lg[2], physical_plan=ph[2]))
    print(f"{bid}: {lg[0]:9.3f} ms -> {ph[0]:9.3f} ms  ({lg[2]} -> {ph[2]})")

# B10 data lifecycle: archive the payments of 2021-2023 to the lake and remove them from the ODS
def timed(db, stmts):
    script = "\\timing on\nSET search_path TO careshield;\nBEGIN;\n" + stmts + "\nROLLBACK;\n"
    out = subprocess.run(PSQL[:-1] + ["-d", db], input=script, capture_output=True, text=True, check=True).stdout
    return sum(float(l.split("Time: ")[1].split(" ms")[0]) for l in out.splitlines() if l.startswith("Time: "))
n_old = int(subprocess.run(PSQL + ["-d", "perf_logical", "-c", "SELECT count(*) FROM careshield.payment WHERE payment_date < '2024-01-01'"],
                           capture_output=True, text=True).stdout.strip())
t_log = statistics.median(timed("perf_logical", "DELETE FROM payment WHERE payment_date < '2024-01-01';") for _ in range(3))
detach = "\n".join(f"ALTER TABLE payment DETACH PARTITION payment_y{y};\nDROP TABLE payment_y{y};" for y in (2021, 2022, 2023))
t_phy = statistics.median(timed("perf_physical", detach) for _ in range(3))
rows.append(dict(id="B10", use_case="Archive and remove payments of 2021-2023", rows=n_old,
                 logical_ms=round(t_log, 3), physical_ms=round(t_phy, 3), speedup=round(t_log / t_phy, 1),
                 logical_buffers="", physical_buffers="", logical_plan="DELETE (sequential scan, dead tuples left for VACUUM)",
                 physical_plan="DETACH + DROP of 3 yearly partitions"))
print(f"B10: {t_log:9.3f} ms -> {t_phy:9.3f} ms")

# Cost side: refresh time of the materialized views and storage
refresh = {}
for mv in ("mv_claims_vs_incidence", "mv_state_risk_profile", "mv_premium_monthly"):
    out = subprocess.run(PSQL[:-1] + ["-d", "perf_physical"], input=f"\\timing on\nREFRESH MATERIALIZED VIEW CONCURRENTLY careshield.{mv};\n",
                         capture_output=True, text=True, check=True).stdout
    refresh[mv] = float([l for l in out.splitlines() if l.startswith("Time: ")][0].split("Time: ")[1].split(" ms")[0])
    print("refresh", mv, refresh[mv])
size_sql = """SELECT c.relname, pg_total_relation_size(c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
              WHERE n.nspname = 'careshield' AND c.relkind IN ('r','p','m','i') AND c.relname IN
              ('invoice','payment','customer','claim','ix_invoice_status_due','ix_invoice_unpaid','invoice_pkey',
               'ix_customer_name_trgm','ux_customer_email_ci','ix_claim_open_queue','brin_payment_date',
               'mv_claims_vs_incidence','mv_state_risk_profile','mv_premium_monthly')"""
sizes = {}
for db in ("perf_logical", "perf_physical"):
    for line in subprocess.run(PSQL + ["-d", db, "-c", size_sql], capture_output=True, text=True).stdout.split():
        name, b = line.split("|"); sizes.setdefault(name, {})[db] = int(b)
part_sizes = subprocess.run(PSQL + ["-d", "perf_physical", "-c",
    "SELECT sum(pg_total_relation_size(inhrelid)) FROM pg_inherits WHERE inhparent = 'careshield.payment'::regclass"],
    capture_output=True, text=True).stdout.strip()
sizes.setdefault("payment", {})["perf_physical"] = int(part_sizes)
db_sizes = {db: int(subprocess.run(PSQL + ["-d", db, "-c", f"SELECT pg_database_size('{db}')"], capture_output=True, text=True).stdout.strip())
            for db in ("perf_logical", "perf_physical")}
json.dump(dict(refresh_ms=refresh, sizes=sizes, database_bytes=db_sizes), open(HERE / "benchmark_costs.json", "w"), indent=1)

with open(HERE / "benchmark_results.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
(HERE / "benchmark_plans.txt").write_text("\n".join(plans))
