"""Draws the logical (relational) schema from the PostgreSQL catalog with Graphviz.
Two diagrams: the operational schema and the hybrid extension (lake catalog,
documents, external statistics, forecasting). Crow's-foot notation."""
import subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"; OUT.mkdir(exist_ok=True)
PSQL = ["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-d", "careshield", "-At", "-F", "|", "-c"]

def q(sql):
    return [l.split("|") for l in subprocess.run(PSQL + [sql], capture_output=True, text=True, check=True).stdout.strip().splitlines()]

cols = q("""SELECT c.table_name, c.column_name,
                   CASE WHEN c.data_type IN ('character varying','character') THEN
                          (CASE c.data_type WHEN 'character' THEN 'CHAR' ELSE 'VARCHAR' END) || '(' || c.character_maximum_length || ')'
                        WHEN c.data_type = 'numeric' THEN 'NUMERIC(' || c.numeric_precision || ',' || c.numeric_scale || ')'
                        WHEN c.data_type LIKE 'timestamp%' THEN 'TIMESTAMP'
                        ELSE upper(c.data_type) END, c.is_nullable, c.ordinal_position
              FROM information_schema.columns c
             WHERE c.table_schema = 'careshield' AND c.table_name IN
                   (SELECT table_name FROM information_schema.tables WHERE table_schema='careshield' AND table_type='BASE TABLE')
             ORDER BY c.table_name, c.ordinal_position""")
pk = {(t, c) for t, c in q("""SELECT tc.table_name, kcu.column_name FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu USING (constraint_schema, constraint_name)
            WHERE tc.table_schema='careshield' AND tc.constraint_type='PRIMARY KEY'""")}
fks = q("""SELECT con.conname, cl.relname, pcl.relname,
                  string_agg(a.attname, ',' ORDER BY k.ord),
                  bool_or(NOT a.attnotnull)
             FROM pg_constraint con
             JOIN pg_class cl ON cl.oid = con.conrelid JOIN pg_class pcl ON pcl.oid = con.confrelid
             JOIN pg_namespace n ON n.oid = cl.relnamespace
             CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY k(attnum, ord)
             JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.attnum
            WHERE con.contype = 'f' AND n.nspname = 'careshield'
            GROUP BY con.conname, cl.relname, pcl.relname""")
uniq_single = {(t, c) for t, c in q("""SELECT cl.relname, a.attname FROM pg_constraint con JOIN pg_class cl ON cl.oid=con.conrelid
            JOIN pg_namespace n ON n.oid=cl.relnamespace JOIN pg_attribute a ON a.attrelid=con.conrelid AND a.attnum=con.conkey[1]
            WHERE con.contype='u' AND n.nspname='careshield' AND array_length(con.conkey,1)=1""")}
fkcols = {}
for _, child, parent, cs, _ in fks:
    for c in cs.split(","): fkcols.setdefault((child, c), True)
T = {}
for t, c, ty, nul, _ in cols: T.setdefault(t, []).append((c, ty, nul))

AREA = {
 "Customer": ("#F8CFDD", "#B0285C", ["customer", "customer_address"]),
 "Product": ("#D9CCF2", "#5A3FA6", ["product", "plan", "plan_coverage"]),
 "Policy": ("#FFD9B0", "#C85A00", ["application", "policy", "policy_party", "party_role"]),
 "Billing": ("#E2CDBB", "#6D4C41", ["invoice", "payment"]),
 "Claims": ("#E3E6A8", "#7A7D12", ["claim", "claim_status_history", "claim_payment"]),
 "Operations": ("#FFF3A8", "#9C8500", ["employee"]),
 "Reference": ("#BDEEF3", "#007A8A", ["state", "cancer_type"]),
 "Unstructured": ("#D7E8D0", "#2E7D32", ["document", "claim_document", "application_document", "customer_interaction"]),
 "External / analytics": ("#BDEEF3", "#007A8A", ["data_asset", "state_population", "cancer_incidence_stat", "risk_measure",
                                                  "state_risk_factor", "model_run", "model_run_input", "claims_forecast"]),
}
COL = {t: (f, h) for f, h, ts in AREA.values() for t in ts}

def node(t, pos, stub=False):
    fill, head = COL[t]
    if stub:
        return (f'"{t}" [shape=plain pos="{pos[0]*72:.0f},{pos[1]*72:.0f}!" label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" '
                f'CELLPADDING="4" COLOR="#888888" BGCOLOR="#EEEEEE"><TR><TD><FONT COLOR="#555555"><B>{t}</B></FONT></TD></TR></TABLE>>];')
    rows = [f'<TR><TD BGCOLOR="{head}" COLSPAN="3" ALIGN="CENTER"><FONT COLOR="white"><B>{t}</B></FONT></TD></TR>']
    for c, ty, nul in T[t]:
        key = "PK" if (t, c) in pk else ""
        if (t, c) in fkcols: key = (key + " FK").strip()
        name = f"<U>{c}</U>" if (t, c) in pk else c
        if nul == "NO" and (t, c) not in pk: name = f"<B>{name}</B>" if False else name
        rows.append(f'<TR><TD ALIGN="LEFT"><FONT POINT-SIZE="9">{key or "&#160;"}</FONT></TD><TD ALIGN="LEFT">{name}</TD>'
                    f'<TD ALIGN="LEFT"><FONT POINT-SIZE="9" COLOR="#444444">{ty}{"" if nul == "NO" else " NULL"}</FONT></TD></TR>')
    return (f'"{t}" [shape=plain pos="{pos[0]*72:.0f},{pos[1]*72:.0f}!" label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" '
            f'CELLPADDING="2" BGCOLOR="{fill}" COLOR="{head}">{"".join(rows)}</TABLE>>];')

def diagram(name, title, P, stubs=()):
    o = [f'digraph "{name}" {{', f'graph [splines=true overlap=false pad=0.3 fontname="Helvetica" fontsize=22 labelloc=t label="{title}"];',
         'node [fontname="Helvetica" fontsize=10]; edge [color="#333333" penwidth=1.1 arrowsize=0.8];']
    for t, pos in P.items(): o.append(node(t, pos, t in stubs))
    for conname, child, parent, cs, nullable in fks:
        if child not in P or parent not in P or child in stubs: continue
        if child == parent: continue
        tail = "teeodot" if nullable == "t" else "teetee"
        one = len(cs.split(",")) == 1 and (child, cs) in uniq_single
        head = "teeodot" if one else "crowodot"
        o.append(f'"{parent}" -> "{child}" [dir=both arrowtail={tail} arrowhead={head}];')
    o.append("}")
    dot = OUT / f"{name}.dot"; dot.write_text("\n".join(o))
    subprocess.run(["neato", "-n2", "-Tpdf", str(dot), "-o", str(OUT / f"{name}.pdf")], check=True)
    subprocess.run(["pdftoppm", "-png", "-singlefile", "-scale-to", "3000", str(OUT / f"{name}.pdf"), str(OUT / name)], check=True)

OPS = {"product": (5, 0), "plan_coverage": (10.5, 0), "cancer_type": (16, 0), "employee": (21.5, -4),
       "customer": (0, -4.2), "plan": (5, -4.6),
       "application": (5, -10.2), "policy": (10.5, -10.2), "invoice": (16, -5.6), "payment": (21.5, -9.6),
       "customer_address": (0, -12.6), "state": (5, -15.8), "policy_party": (10.5, -16.2), "party_role": (14.6, -19.4),
       "claim": (16, -13.6), "claim_status_history": (21.5, -15.2), "claim_payment": (21.5, -19.6)}
HYB = {"customer": (0, 0), "application": (5.5, 0), "claim": (11, 0), "policy": (16.5, 0), "employee": (22, 0),
       "customer_interaction": (2, -5), "application_document": (8, -4.2), "claim_document": (13.5, -4.2),
       "document": (8, -10), "model_run": (22, -5.5),
       "data_asset": (14.5, -12.5), "model_run_input": (21, -11.5), "claims_forecast": (22, -18),
       "risk_measure": (8.5, -16.5), "state_risk_factor": (3, -21), "state_population": (8.5, -22.5),
       "cancer_incidence_stat": (15, -21), "state": (3, -14.5), "cancer_type": (15.5, -17.5)}
if __name__ == "__main__":
    diagram("CareShield_logical_operational", "CareShield - Logical Schema (PostgreSQL): operational tables", OPS)
    diagram("CareShield_logical_hybrid", "CareShield - Logical Schema (PostgreSQL): data lake, documents and analytics extension",
            HYB, stubs={"customer", "application", "claim", "policy", "employee", "state", "cancer_type"})
    print("ok")
