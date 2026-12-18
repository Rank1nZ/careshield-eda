"""Collects facts for the report from the running database and the lake (doc/stats.json)."""
import json, subprocess, csv
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
PS = ["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-d", "careshield", "-At", "-F", "|", "-c"]
q = lambda s: [l.split("|") for l in subprocess.run(PS + [s], capture_output=True, text=True, check=True).stdout.strip().splitlines()]
subprocess.run(["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-d", "careshield", "-qc", "ANALYZE"], check=True)
tables = q("""SELECT c.relname, (SELECT count(*) FROM information_schema.columns i WHERE i.table_schema='careshield' AND i.table_name=c.relname),
                     (SELECT string_agg(a.attname, ', ' ORDER BY array_position(con.conkey, a.attnum)) FROM pg_constraint con
                        JOIN pg_attribute a ON a.attrelid=con.conrelid AND a.attnum = ANY(con.conkey)
                       WHERE con.conrelid=c.oid AND con.contype='p'),
                     (SELECT count(*) FROM pg_constraint con WHERE con.conrelid=c.oid AND con.contype='f')
                FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE n.nspname='careshield' AND c.relkind='r' ORDER BY c.relname""")
counts = {}
for t, *_ in tables:
    counts[t] = int(q(f"SELECT count(*) FROM careshield.{t}")[0][0])
cons = dict(q("""SELECT contype, count(*) FROM pg_constraint con JOIN pg_namespace n ON n.oid=con.connamespace
                 WHERE n.nspname='careshield' GROUP BY contype"""))
trig = q("SELECT count(*) FROM information_schema.triggers WHERE trigger_schema='careshield'")[0][0]
idx = q("SELECT count(*) FROM pg_indexes WHERE schemaname='careshield'")[0][0]
views = [r[0] for r in q("SELECT table_name FROM information_schema.views WHERE table_schema='careshield' ORDER BY 1")]
tests = subprocess.run(["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-d", "careshield", "-At", "-f", "sql/05_tests.sql"],
                       capture_output=True, text=True, cwd=ROOT).stdout
(ROOT / "out" / "test_results_local.txt").write_text(tests)
tl = [l for l in tests.splitlines() if l.startswith("PASS") or l.startswith("FAIL")]
assets = list(csv.DictReader(open(ROOT / "data" / "lake_load" / "data_asset.csv")))
dq = list(csv.DictReader(open(ROOT / "lake" / "_catalog" / "dq_report.csv")))
json.dump(dict(tables=[dict(name=t, cols=int(c), pk=pk, fks=int(f), rows=counts[t]) for t, c, pk, f in tables],
               constraints=cons, triggers=int(trig), indexes=int(idx), views=views, tests=tl, assets=assets, dq=dq,
               total_rows=sum(counts.values())), open(ROOT / "doc" / "stats.json", "w"), indent=1)
print(len(tables), "tables", sum(counts.values()), "rows", cons, trig, "triggers", idx, "indexes", len(tl), "tests", sum(l.startswith("FAIL") for l in tl), "fail")
