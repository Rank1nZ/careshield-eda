"""Part IV use case diagram: claims and operations use cases added to the quote-and-policy application."""
import subprocess
from pathlib import Path
HERE = Path(__file__).resolve().parent
I = 72

def actor(n, x, y, label):
    return (f'"{n}" [shape=none image="actor.png" imagescale=true width=0.45 height=0.8 fixedsize=true labelloc=b '
            f'label="" pos="{x*I:.0f},{y*I:.0f}!"]; "{n}_l" [shape=plaintext label="{label}" fontsize=12 pos="{x*I:.0f},{(y-0.62)*I:.0f}!"];')
def uc(n, x, y, label, w=2.5):
    return f'"{n}" [shape=ellipse width={w} height=0.62 fixedsize=true label="{label}" fontsize=11 pos="{x*I:.0f},{y*I:.0f}!"];'
src = ['digraph U {', 'graph [splines=true pad=0.3 fontname="Helvetica" outputorder=nodesfirst];',
       'node [fontname="Helvetica" color="#333333"]; edge [color="#333333" arrowsize=0.7 fontname="Helvetica" fontsize=10];',
       f'"sys" [shape=box style=rounded width=6.6 height=7.6 fixedsize=true pos="{4.7*I:.0f},{3.6*I:.0f}!" color="#777777" '
       'label="CareShield claims and operations" labelloc=t fontsize=13];',
       actor("cust", 0.3, 5.9, "Customer"), actor("adj", 0.3, 2.6, "Claims adjuster"),
       actor("model", 9.2, 5.6, "Document model\\n(system)"), actor("sched", 9.2, 3.2, "Scheduler /\\nfile watcher"),
       actor("ana", 9.2, 0.9, "Actuary /\\nmanager"),
       uc("u11", 3.0, 6.3, "UC11 File a claim"), uc("u12", 6.3, 5.6, "UC12 Read pathology report"),
       uc("u13", 3.0, 4.95, "UC13 Track claim"), uc("u14", 3.0, 3.3, "UC14 Review claim"),
       uc("u15", 3.0, 2.05, "UC15 Confirm cancer type\\nand stage (label)", 2.7), uc("u16", 6.3, 3.6, "UC16 Run data pipeline"),
       uc("u17", 6.3, 2.2, "UC17 Re-train and\\npromote model", 2.5), uc("u18", 4.7, 0.6, "UC18 View dashboard"), '}']
src = src[:-1] + ['"cust" -> "u11" [arrowhead=none];', '"cust" -> "u13" [arrowhead=none];', '"adj" -> "u14" [arrowhead=none];',
                  '"model" -> "u12" [arrowhead=none];', '"sched" -> "u16" [arrowhead=none];', '"ana" -> "u18" [arrowhead=none];',
                  '"u11" -> "u12" [style=dashed arrowhead=open xlabel="«include»"];',
                  '"u14" -> "u15" [style=dashed arrowhead=open xlabel="«include»"];',
                  '"u17" -> "u16" [style=dashed arrowhead=open xlabel="«extend»"];',
                  '"u16" -> "u12" [style=dashed arrowhead=open xlabel="«include»"];', '}']
(HERE / "uc_claims_ops.dot").write_text("\n".join(src))
subprocess.run(["neato", "-n2", "-Tpng", "-Gdpi=220", "uc_claims_ops.dot", "-o", "uc_claims_ops.png"], check=True, cwd=HERE)
print("ok")
