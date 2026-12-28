"""Costruisce una copertina via API HTTP, come farebbe un agente.

Serve per provare la pipeline, NON è la demo (nella demo le operazioni le sceglie l'agente).
Uso: python -m engine.server  (in un altro terminale), poi
     python examples/copertina_script.py percorso/della/foto.jpg
"""
import sys

import httpx

URL = "http://127.0.0.1:8765"
c = httpx.Client(base_url=URL, timeout=300)


def op(name, **params):
    r = c.post("/api/op", json={"op": name, "params": params, "author": "script"}).json()
    if not r.get("ok"):
        raise SystemExit(f"{name}: {r.get('error')}")
    print(f"{name}: {r}")
    return r


foto = sys.argv[1]
c.post("/api/project/open", json={"path": "progetti/script_demo.iae"})
for l in c.get("/api/doc").json()["doc"]["layers"]:
    op("delete_layer", layer_id=l["id"])

bg = op("import_image", path=foto)["layer_id"]
subj = op("cutout_subject", layer_id=bg)["layer_id"]
op("adjust_layer", layer_id=bg, blur=20, brightness=-30, saturation=25)
op("align_layer", layer_id=subj, horizontal="right", margin=0)
op("add_effect", layer_id=subj, effect={"type": "stroke", "width": 10, "color": "#FFFFFF"})
op("add_effect", layer_id=subj, effect={"type": "drop_shadow", "dy": 10, "blur": 30, "color": "#000000CC"})

info = c.get("/api/inspect").json()
print("zone libere:", [r["region"] for r in info["free_regions"]])
t = op("add_text", text="TITOLO DI PROVA", x=60, y=80, size=150, color="#FFE600", max_width=600, rotation=2,
       effects=[{"type": "stroke", "width": 12, "color": "#000000"},
                {"type": "drop_shadow", "dy": 8, "blur": 12, "color": "#000000AA"}])["layer_id"]
op("align_layer", layer_id=t, vertical="middle")
print("avvisi:", c.get("/api/inspect").json()["warnings"])
print(c.post("/api/export", json={"path": "export/copertina.jpg"}).json())
