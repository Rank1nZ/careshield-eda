"""Draws the quote-and-policy use case diagram (UML) and the business process (BPMN-style swimlanes)."""
import subprocess
from pathlib import Path
HERE = Path(__file__).resolve().parent
I = 72

def run(name, src, engine="neato", n2=True):
    (HERE / f"{name}.dot").write_text(src)
    cmd = [engine] + (["-n2"] if n2 else []) + ["-Tpng", "-Gdpi=220", f"{name}.dot", "-o", f"{name}.png"]
    subprocess.run(cmd, check=True, cwd=HERE)

# ------------------------------------------------------------------ UML use case diagram
def actor(n, x, y, label):
    return (f'"{n}" [shape=none image="actor.png" imagescale=true width=0.45 height=0.8 fixedsize=true labelloc=b '
            f'label="" pos="{x*I:.0f},{y*I:.0f}!"]; "{n}_l" [shape=plaintext label="{label}" fontsize=12 pos="{x*I:.0f},{(y-0.62)*I:.0f}!"];')
def uc(n, x, y, label, w=2.25):
    return f'"{n}" [shape=ellipse width={w} height=0.62 fixedsize=true label="{label}" fontsize=11 pos="{x*I:.0f},{y*I:.0f}!"];'
uc_src = ['digraph U {', 'graph [splines=true pad=0.3 fontname="Helvetica" outputorder=nodesfirst];',
          'node [fontname="Helvetica" color="#333333"]; edge [color="#333333" arrowsize=0.7 fontname="Helvetica" fontsize=10];',
          f'"sys" [shape=box style=rounded width=6.4 height=7.3 fixedsize=true pos="{4.6*I:.0f},{3.25*I:.0f}!" color="#777777" '
          'label="CareShield quote-and-policy application" labelloc=t fontsize=13];',
          actor("cust", 0.3, 3.7, "Customer"), actor("uw", 9.0, 4.7, "Underwriter"),
          actor("pay", 9.0, 2.3, "Payment processor\\n(external)"), actor("rules", 9.0, 6.0, "Rules engine\\n(system)"),
          uc("u1", 3.1, 6.3, "UC1 Get a quote"), uc("u2", 3.1, 5.15, "UC2 Register / sign in"),
          uc("u3", 3.1, 4.0, "UC3 Submit application"), uc("u4", 6.1, 3.5, "UC4 Upload ID and forms"),
          uc("u5", 6.1, 6.0, "UC5 Decide on application", 2.45), uc("u6", 6.1, 4.75, "UC6 Review referred\\napplication", 2.45),
          uc("u7", 3.1, 2.6, "UC7 Accept offer and sign"), uc("u8", 6.1, 2.3, "UC8 Pay first premium"),
          uc("u9", 6.1, 0.75, "UC9 Issue policy and\\nsend documents", 2.45), uc("u10", 2.9, 1.2, "UC10 Track status", 1.9)]
for a in ("u1", "u2", "u3", "u7", "u10"): uc_src.append(f'"cust" -> "{a}" [arrowhead=none];')
uc_src += ['"rules" -> "u5" [arrowhead=none];', '"uw" -> "u6" [arrowhead=none];', '"pay" -> "u8" [arrowhead=none];',
           '"u3" -> "u4" [style=dashed arrowhead=open xlabel="«include»"];',
           '"u3" -> "u2" [style=dashed arrowhead=open xlabel="«include»"];',
           '"u6" -> "u5" [style=dashed arrowhead=open xlabel="«extend»"];',
           '"u3" -> "u5" [style=dashed arrowhead=open xlabel="«include»"];',
           '"u7" -> "u8" [style=dashed arrowhead=open xlabel="«include»"];',
           '"u9" -> "u7" [style=dashed arrowhead=open xlabel="«include»" constraint=false];', '}']
run("uc_diagram", "\n".join(uc_src))

# ------------------------------------------------------------------ BPMN-style process with swimlanes
LANES = [("Customer", 6.6), ("Web application", 5.0), ("Underwriting\\n(rules engine, underwriter)", 3.4), ("Billing and payment", 1.8),
         ("CareShield database", 0.4)]
W = 18.6
def lane(name, y):
    return (f'"lane_{y}" [shape=box style=filled fillcolor="#F5F5F5" color="#AAAAAA" width={W} height=1.45 fixedsize=true label="" '
            f'pos="{(W/2+0.2)*I:.0f},{y*I:.0f}!"]; "lab_{y}" [shape=box style=filled fillcolor="#E6E6E6" color="#AAAAAA" width=1.3 height=1.45 '
            f'fixedsize=true label="{name}" fontsize=10 pos="{0.85*I:.0f},{y*I:.0f}!"];')
def task(n, x, y, label, w=1.55, fill="#FFFFFF"):
    return f'"{n}" [shape=box style="rounded,filled" fillcolor="{fill}" width={w} height=0.78 fixedsize=true label="{label}" fontsize=9 pos="{x*I:.0f},{y*I:.0f}!"];'
def gw(n, x, y, label=""):
    return (f'"{n}" [shape=diamond width=0.55 height=0.55 fixedsize=true label="X" fontsize=11 pos="{x*I:.0f},{y*I:.0f}!"];'
            + (f'"{n}_t" [shape=plaintext label="{label}" fontsize=8 pos="{x*I:.0f},{(y+0.48)*I:.0f}!"];' if label else ""))
def ev(n, x, y, end=False, label=""):
    return (f'"{n}" [shape=circle width=0.36 height=0.36 fixedsize=true label="" penwidth={3 if end else 1.3} pos="{x*I:.0f},{y*I:.0f}!"];'
            + (f'"{n}_t" [shape=plaintext label="{label}" fontsize=8 pos="{x*I:.0f},{(y-0.38)*I:.0f}!"];' if label else ""))
def store(n, x, y, label):
    return f'"{n}" [shape=cylinder width=1.35 height=0.62 fixedsize=true label="{label}" fontsize=8 style=filled fillcolor="#FFF6CC" pos="{x*I:.0f},{y*I:.0f}!"];'
Y = {name: y for name, y in LANES}
c, wa, uw, bp, db = (Y[n] for n, _ in LANES)
p = ['digraph P {', 'graph [splines=true pad=0.3 fontname="Helvetica" outputorder=nodesfirst];',
     'node [fontname="Helvetica" color="#333333"]; edge [color="#333333" arrowsize=0.6 fontname="Helvetica" fontsize=8];']
p += [lane(n, y) for n, y in LANES]
p += [ev("start", 1.95, c, label="Wants cover"),
      task("t1", 3.2, c, "Enter date of birth,\\nstate, tobacco use"),
      task("t2", 3.2, wa, "Check eligibility,\\ncompute quotes"),
      store("d1", 3.2, db, "plan, plan_coverage,\\nstate_risk_score"),
      task("t3", 5.1, c, "Choose plan,\\nfill application,\\nupload ID"),
      task("t4", 5.1, wa, "Save customer,\\napplication (SUBMITTED),\\ndocuments", 1.75),
      store("d2", 5.1, db, "customer, address,\\napplication, document"),
      task("t5", 7.0, uw, "Run underwriting rules\\n(age, state, existing\\npolicy, answers)", 1.75),
      gw("g1", 8.65, uw, "Decision?"),
      task("t6", 8.65, uw - 1.05 if False else uw + 0.0, ""),
      ]
p = [x for x in p if '"t6"' not in x]
p += [task("t6", 10.0, uw, "Underwriter\\nreviews case"),
      gw("g2", 11.35, uw),
      task("t7", 13.1, wa, "Show offer and\\npolicy terms"),
      task("t8", 13.1, c, "Accept, sign,\\nchoose ACH or card"),
      task("t9", 14.8, bp, "Create first invoice,\\ncollect premium", 1.7),
      gw("g3", 16.25, bp, "Paid?"),
      task("t10", 17.9, wa, "Issue policy, send\\npolicy documents", 1.7),
      store("d3", 16.25, db, "invoice, payment,\\npolicy, policy_party"),
      ev("end_ok", 17.9, c, end=True, label="Policy in force"),
      task("t11", 11.2, wa, "Send decline\\nnotice", 1.25),
      ev("end_dec", 11.2, c, end=True, label="Declined"),
      task("t12", 16.25, c, "Retry payment\\n(3 days)", 1.3)]
E = [("start", "t1"), ("t1", "t2"), ("t2", "d1", "reads", "dashed"), ("t2", "t3", "quotes"), ("t3", "t4"), ("t4", "d2", "writes", "dashed"),
     ("t4", "t5"), ("t5", "g1"), ("g1", "t6", "refer"), ("t6", "g2"), ("g1", "t7", "approve"), ("g2", "t7", "approve"),
     ("g2", "t11", "decline"), ("g1", "t11", "decline"), ("t11", "end_dec"), ("t7", "t8"), ("t8", "t9"), ("t9", "g3"), ("g3", "t10", "yes"),
     ("g3", "t12", "no"), ("t12", "t9"), ("t9", "d3", "writes", "dashed"), ("t10", "d3", "writes", "dashed"), ("t10", "end_ok")]
for e in E:
    a, b = e[0], e[1]; lab = f' xlabel="{e[2]}"' if len(e) > 2 else ""; st = f" style={e[3]}" if len(e) > 3 else ""
    p.append(f'"{a}" -> "{b}" [{lab}{st}];')
p.append("}")
run("process_quote_to_policy", "\n".join(p))
print("ok")
