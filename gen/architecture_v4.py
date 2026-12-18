"""Reference architecture v4 (Part IV, final): end-to-end application, document model and automated pipeline.
Solid boxes are implemented (locally or on Supabase); dashed boxes are proposed extensions."""
import subprocess
from pathlib import Path
OUT = Path(__file__).resolve().parent.parent / "architecture"
I = 72  # points per inch

def node(n, x, y, title, sub, fill, w=2.6, h=0.8, future=False):
    lab = f'<<B>{title}</B><BR/><FONT POINT-SIZE="10">{sub}</FONT>>' if sub else f'<<B>{title}</B>>'
    style = "rounded,filled,dashed" if future else "rounded,filled"
    return (f'"{n}" [pos="{x*I:.0f},{y*I:.0f}!" width={w} height={h} fixedsize=true label={lab} '
            f'fillcolor="{fill}" shape=box style="{style}" color="#555555"];')

def lane(n, x, y, w, h, title, fill="#F3F3F3"):
    return (f'"{n}" [pos="{x*I:.0f},{y*I:.0f}!" width={w} height={h} fixedsize=true shape=box style="rounded,filled" '
            f'fillcolor="{fill}" color="#AAAAAA" label=<<B>{title}</B>> labelloc=t fontsize=14];')

COLS = [(1.5, "Data sources"), (4.75, "Ingestion"), (8.0, "Data lake<BR/><FONT POINT-SIZE=\"10\">(Supabase Storage bucket)</FONT>"),
        (11.25, "Processing and ML"), (14.5, "Serving<BR/><FONT POINT-SIZE=\"11\">(PostgreSQL / Supabase)</FONT>"), (17.75, "Consumption")]
parts = [lane(f"lane{i}", x, 3.05, 3.15, 6.3, f"{i + 1}. {t}") for i, (x, t) in enumerate(COLS)]
X = dict(zip(range(6), [c[0] for c in COLS]))
parts += [
 node("pub", X[0], 5.4, "Public health data", "CDC PLACES, CDC USCS,<br/>EPA AirData", "#BDEEF3", h=0.9),
 node("census", X[0], 4.15, "U.S. Census ACS 2023", "Population, age, income", "#BDEEF3"),
 node("apps", X[0], 2.75, "Workflow application", "quotes, applications, policies,<br/>payments, claims (OLTP)", "#FFD9B0", h=0.9),
 node("docs", X[0], 0.9, "Unstructured documents", "pathology reports (uploads,<br/>partner labs), ID documents", "#D7E8D0", h=0.9),
 node("etl", X[1], 4.85, "Python ingestion scripts", "download, checksum,<br/>land in raw (build_lake.py)", "#E3F2FD", h=0.9),
 node("stream", X[1], 2.0, "Event stream", "claim status and contact events<br/>(Supabase Realtime, Pub/Sub)", "#E3F2FD", h=0.9, future=True),
 node("upload", X[1], 0.9, "Upload and inbox", "web upload, documents/inbox/", "#E3F2FD", h=0.75),
 node("raw", X[2], 5.45, "raw/", "files as received", "#E8F5E9", w=2.8, h=0.75),
 node("cur", X[2], 4.4, "curated/", "cleaned, typed, county level", "#E8F5E9", w=2.8, h=0.75),
 node("ana", X[2], 2.75, "analytics/", "ods_load/ and ml/ (features,<br/>scores, forecasts)", "#E8F5E9", w=2.8, h=0.9),
 node("dcont", X[2], 0.9, "documents/", "inbox, reports, claims (PHI)", "#E8F5E9", w=2.8, h=0.75),
 node("py", X[3], 5.45, "Pipeline orchestrator", "schedule / file events / app;<br/>re-training, champion-challenger", "#EDE7F6", w=2.8, h=0.75),
 node("sk", X[3], 4.4, "Risk models (scikit-learn)", "M1 regression, M2 k-means,<br/>M3 claims forecast", "#EDE7F6", w=2.8, h=0.9),
 node("bq", X[3], 2.75, "BigQuery + BigQuery ML", "Google Cloud: SQL analytics,<br/>LINEAR_REG, KMEANS, ARIMA_PLUS", "#EDE7F6", w=2.8, h=0.9),
 node("ocr", X[3], 0.95, "Document model M4", "cancer type + confidence;<br/>stage, ICD-10 by rules", "#EDE7F6", w=2.8, h=0.85),
 f'"ods" [pos="{X[4]*I:.0f},{3.4*I:.0f}!" width=3.0 height=4.1 fixedsize=true shape=box style="rounded,filled" fillcolor="#FFF3A8" color="#555555" '
 'label=<<B>CareShield PostgreSQL schema</B><BR/><BR/><FONT POINT-SIZE="10"><B>Operational tables</B><BR/>quote, customer, policy, invoice,<BR/>payment, claim, document ...<BR/><BR/>'
 '<B>Physical design</B><BR/>yearly partitions, workload indexes,<BR/>clustering, 3 materialized views<BR/><BR/>'
 '<B>Model results</B><BR/>model_run, state_risk_score,<BR/>risk_segment, claims_forecast<BR/><BR/>'
 '<B>Registry, labels, pipeline</B><BR/>model_run, document_label,<BR/>pipeline_run, data_asset</FONT>>];',
 node("pg", X[4], 0.55, "Supabase deployment", "same scripts (deploy_supabase.sh)", "#FFF3A8", w=2.8, h=0.7),
 node("web", X[5], 5.0, "Customers and staff", "web app: quote, apply, pay,<br/>claims, work queues", "#FCE4EC", w=2.8, h=0.9),
 node("bi", X[5], 3.55, "Operations and analytics", "pipeline runs, model registry,<br/>A/E, premium dashboard", "#FCE4EC", w=2.8, h=0.9),
 node("act", X[5], 2.1, "Actuaries and product team", "rate revision, reserves, products", "#FCE4EC", w=2.8, h=0.75),
 node("legend", X[5], 0.55, "Legend", "solid = implemented<br/>dashed = proposed extension", "#FFFFFF", w=2.2, h=0.7),
 node("gov", 9.625, -0.6, "Governance (all layers)",
      "constraints and triggers  |  Supabase Auth, roles, Row Level Security  |  private bucket  |  data quality checks  |  "
      "checksums and lineage  |  champion-challenger, fairness gate, capped territory factor  |  retention dates, audit log (pipeline_run)", "#FFEBEE", w=19.4, h=0.7),
 node("dikw", 9.625, 6.75, "DIKW",
      "Data (sources, raw)  &#8594;  Information (curated, PostgreSQL tables)  &#8594;  Knowledge (risk scores, segments, forecasts)  &#8594;  Wisdom (premium, reserve and product decisions)",
      "#FFFFFF", w=19.4, h=0.55),
]
edges = []
def attrs(label="", dashed=False, head=True):
    a = []
    if label: a.append(f'xlabel=<<FONT POINT-SIZE="9">{label}</FONT>>')
    if dashed: a.append("style=dashed")
    if not head: a.append("arrowhead=none")
    return f' [{" ".join(a)}]' if a else ""
def e(a, b, label="", dashed=False):
    edges.append(f'"{a}" -> "{b}"{attrs(label, dashed)};')
k = [0]
def route(pts, label="", dashed=False):
    """Polyline through invisible points (inches); arrow only on the last segment."""
    names = []
    for x, y in pts:
        k[0] += 1; n = f"w{k[0]}"; names.append(n)
        parts.append(f'"{n}" [shape=point width=0.01 height=0.01 style=invis pos="{x*I:.1f},{y*I:.1f}!"];')
    for i in range(len(names) - 1):
        last = i == len(names) - 2
        edges.append(f'"{names[i]}" -> "{names[i+1]}"{attrs(label if last else "", dashed, last)};')
L = 13.0  # left edge of the serving box
for a, b in [("pub", "etl"), ("census", "etl"), ("etl", "raw"), ("raw", "py"), ("py", "cur"), ("cur", "sk"), ("cur", "ana"),
             ("docs", "upload"), ("upload", "dcont"), ("ods", "pg"), ("ods", "act"), ("bi", "act")]:
    e(a, b)
e("ana", "bq", "export")
e("sk", "ods", "scores, forecasts")
e("apps", "stream", dashed=True); e("dcont", "ocr"); e("ocr", "ods")
e("ods", "web"); e("ods", "bi")
route([(2.8, 3.0), (3.35, 3.62), (9.9, 3.62), (L, 3.62)], "ORM transactions")
route([(6.05, 1.75), (L, 1.75)], dashed=True)
route([(9.4, 2.45), (9.7, 2.1), (L, 2.1)], "ods_load")
route([(12.65, 2.45), (12.76, 2.3), (12.76, 1.12), (17.4, 1.12), (17.4, 1.72)], "results")
src = "\n".join(['digraph A {', 'graph [splines=true outputorder=nodesfirst pad=0.3 fontname="Helvetica" fontsize=20 labelloc=t '
                 'label="CareShield - End-to-End Reference Architecture, version 4 (final)"];',
                 'node [fontname="Helvetica" fontsize=12]; edge [fontname="Helvetica" color="#444444" arrowsize=0.7 penwidth=1.1];']
                + parts + edges + ["}"])
name = "CareShield_reference_architecture_v4"
(OUT / f"{name}.dot").write_text(src)
subprocess.run(["neato", "-n2", "-Tpdf", str(OUT / f"{name}.dot"), "-o", str(OUT / f"{name}.pdf")], check=True)
subprocess.run(["pdftoppm", "-png", "-singlefile", "-scale-to", "3000", str(OUT / f"{name}.pdf"), str(OUT / name)], check=True)
print("ok")
