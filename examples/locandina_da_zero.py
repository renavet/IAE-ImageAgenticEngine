"""Una locandina costruita solo con il codice (nessuna foto di terzi), poi controllata come farebbe un grafico.

Mostra: batch con riferimenti tra passi, `eye` che trova i quasi-allineamenti e la correzione automatica,
critica, export PNG e PDF vettoriale. Gira senza server:

    python examples/locandina_da_zero.py            -> examples/out/locandina.iae/export/
"""
import json
from pathlib import Path

from engine import design, eye
from engine.ops import apply_batch, apply_op, export
from engine.project import Project

OUT = Path(__file__).resolve().parent / "out" / "locandina.iae"
p = Project.create(OUT, width=1080, height=1350, background="#0F1B2D", overwrite=True)

r = apply_batch(p, [
    {"op": "add_gradient", "params": {"kind": "radial", "stops": [[0, "#2B4C7E"], [1, "#0F1B2D"]], "center": [0.5, 0.3], "name": "luce"}},
    {"op": "add_shape", "params": {"shape": "ellipse", "x": 290, "y": 210, "width": 500, "height": 500,
                                   "fill": "#F2B134", "name": "sole"}},
    {"op": "add_path", "params": {"d": "M 0 900 L 220 640 L 380 780 L 560 560 L 760 800 L 900 690 L 1080 880 L 1080 1350 L 0 1350 Z",
                                  "fill": "#14263F", "name": "montagne"}},
    {"op": "add_text", "params": {"text": "FESTIVAL", "x": 92, "y": 880, "size": 150, "font": "fonts/Anton-Regular.ttf",
                                  "color": "#FFFFFF", "name": "titolo"}},
    # 3 px fuori allineamento a sinistra: è l'errore che `eye` deve trovare
    {"op": "add_text", "params": {"text": "delle luci d'inverno", "x": 95, "y": 1095, "size": 46,
                                  "color": "#F2B134", "name": "sottotitolo"}},
    {"op": "add_text", "params": {"text": "12-14 FEBBRAIO  ·  PIAZZA GRANDE", "x": 92, "y": 1190, "size": 30,
                                  "color": "#C9D4E5", "letter_spacing": 0.08, "name": "data"}},
    {"op": "add_effect", "params": {"layer_id": "$3.layer_id",
                                    "effect": {"type": "drop_shadow", "dx": 0, "dy": 10, "blur": 24, "color": "#00000088"}}},
])
print("livelli creati:", [x.get("layer_id") for x in r["results"] if x.get("layer_id")])

a = eye.analyze(p)
print("prima:", len(a["alignment"]["near_misses"]), "quasi-allineamenti")
fix = [{"op": n["fix"]["op"], "params": n["fix"]["params"]} for n in a["alignment"]["near_misses"] if n["a"] != "canvas"]
if fix:
    apply_batch(p, fix)
print("dopo:", len(eye.analyze(p)["alignment"]["near_misses"]), "quasi-allineamenti")

c = design.critique(p)
print("critica:", c["score"], json.dumps([i["msg"] for i in c["issues"][:4]], ensure_ascii=False))
print(export(p, "export/locandina.png"))
print(export(p, "export/locandina.pdf"))
