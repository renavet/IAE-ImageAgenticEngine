"""Costruisce con l'engine tutte le immagini della landing page (docs/, GitHub Pages).

Niente immagini disegnate a mano o generate: ogni asset viene da operazioni dell'engine, così la pagina
è anche una dimostrazione. Rilancialo dopo aver cambiato il motore:

    python tools/build_site.py            # -> docs/assets/
    python tools/build_site.py --gui      # in più lo screenshot della GUI (serve playwright + chromium)
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import eye, motion, render as R  # noqa: E402
from engine.ops import apply_batch, apply_op, export  # noqa: E402
from engine.project import Project  # noqa: E402

OUT = ROOT / "docs" / "assets"
WORK = ROOT / "build" / "site"

# quadricromia: la pagina e il poster parlano la lingua della stampa
PAPER, KEY, CYAN, MAGENTA, YELLOW = "#FFFFFF", "#1D1D1B", "#00A0E3", "#E5007D", "#FFED00"
ANTON = "fonts/Anton-Regular.ttf"
POPPINS = "fonts/Poppins-Bold.ttf"


def vbox(p: Project, lid: str) -> list[float]:
    """Ingombro visibile (inchiostro) di un livello: si impagina sull'inchiostro, non sulla scatola del font."""
    return p.rendered().geoms[lid].visible_box


def place_title(p: Project, x_ink: float, bottom: float, size: float, misaligned: bool, prefix: str = ""):
    """Titolo su due righe con la base dell'inchiostro a `bottom`, firma sotto allineata a sinistra."""
    t = apply_op(p, "add_text", {"text": "LAYER\nBY LAYER", "x": x_ink, "y": 0, "size": size, "font": ANTON,
                                 "color": KEY, "line_spacing": 0.64, "name": prefix + "titolo"}, "site")["layer_id"]
    b = vbox(p, t)
    apply_op(p, "move_layer", {"layer_id": t, "dx": x_ink - b[0], "dy": bottom - b[3]}, "site")
    b = vbox(p, t)
    f = apply_op(p, "add_text", {"text": "image agentic engine", "x": 0, "y": 0, "size": size * 0.16,
                                 "font": POPPINS, "color": KEY, "name": prefix + "firma"}, "site")["layer_id"]
    fb = vbox(p, f)
    gap = size * 0.14
    apply_op(p, "move_layer", {"layer_id": f, "dx": b[0] - fb[0] + (3 if misaligned else 0),
                               "dy": b[3] + gap - fb[1]}, "site")
    return t, f


def poster(path: Path, misaligned: bool = False) -> Project:
    """Il poster della pagina: tre inchiostri in sovrastampa (moltiplica), un titolo, i segni di taglio."""
    W, H, m = 900, 1200, 64
    p = Project.create(path, width=W, height=H, background=PAPER, overwrite=True)
    crop = []
    for (cx, cy, sx, sy) in ((m, m, -1, -1), (W - m, m, 1, -1), (m, H - m, -1, 1), (W - m, H - m, 1, 1)):
        crop.append(f"M {cx + sx * 8} {cy} L {cx + sx * 34} {cy} M {cx} {cy + sy * 8} L {cx} {cy + sy * 34}")
    d, top = 340, 96
    r = apply_batch(p, [
        {"op": "add_texture", "params": {"kind": "grain", "blend": "multiply", "opacity": 0.10, "name": "grana"}},
        {"op": "add_shape", "params": {"shape": "ellipse", "x": W / 2 - d / 2 - 95, "y": top, "width": d, "height": d,
                                       "fill": CYAN, "name": "ciano"}},
        {"op": "add_shape", "params": {"shape": "ellipse", "x": W / 2 - d / 2 + 95, "y": top, "width": d, "height": d,
                                       "fill": MAGENTA, "name": "magenta"}},
        {"op": "add_shape", "params": {"shape": "ellipse", "x": W / 2 - d / 2, "y": top + 150, "width": d, "height": d,
                                       "fill": YELLOW, "name": "giallo"}},
    ], "site")
    for x in r["results"][1:]:  # sovrastampa: i colori si mescolano come gli inchiostri
        apply_op(p, "update_layer", {"layer_id": x["layer_id"], "patch": {"blend": "multiply"}}, "site")
    place_title(p, m + 40, H - m - 92, 196, misaligned)
    apply_op(p, "add_path", {"d": " ".join(crop), "fill": None, "stroke_width": 2, "stroke_color": KEY,
                             "name": "segni di taglio"}, "site")
    return p


def layer_pngs(p: Project) -> list[dict]:
    """Ogni livello da solo, trasparente, a misura di canvas: per lo strato esploso della pagina."""
    W, H = p.doc.canvas.width, p.doc.canvas.height
    out = []
    for i, layer in enumerate(p.doc.layers):
        full, _ = R.render_layer(layer.model_copy(update={"blend": "normal"}), p.resolve, W, H)
        a = full[..., 3:4]
        rgb = np.divide(full[..., :3], a, out=np.zeros_like(full[..., :3]), where=a > 1e-6)
        rgba = np.concatenate([rgb, a], -1)
        im = Image.fromarray((np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").resize((450, 600), Image.LANCZOS)
        name = f"layer-{i}-{layer.id}.png"
        im.save(OUT / name)
        out.append({"id": layer.id, "name": layer.name, "type": layer.type, "blend": layer.blend, "src": f"assets/{name}"})
    return out


def main(gui: bool = False):
    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # 1. poster: composito, livelli singoli, PDF vettoriale
    p = poster(WORK / "poster.iae")
    full = p.rendered().preview(900)
    full.save(OUT / "poster.png")
    full.resize((450, 600), Image.LANCZOS).save(OUT / "poster-small.png")
    layers = layer_pngs(p)
    (OUT / "layers.json").write_text(json.dumps(layers, ensure_ascii=False, indent=1), encoding="utf-8")
    # i dati dei livelli vanno anche dentro la pagina: aperta come file (senza server) fetch() non funziona
    page = ROOT / "docs" / "index.html"
    html = page.read_text(encoding="utf-8")
    block = ('<!-- layers:start -->\n<script id="layers-data" type="application/json">'
             + json.dumps(layers, ensure_ascii=False) + "</script>\n<!-- layers:end -->")
    html = re.sub(r"<!-- layers:start -->.*?<!-- layers:end -->", lambda _: block, html, flags=re.S)
    page.write_text(html, encoding="utf-8")
    export(p, str(OUT / "poster.pdf"))

    # 2. l'occhio del grafico: prima (3 px fuori) e dopo la correzione proposta da `eye`
    q = poster(WORK / "poster-eye.iae", misaligned=True)
    a = eye.analyze(q)
    near = [n for n in a["alignment"]["near_misses"] if n["a"] != "canvas"]
    (OUT / "look-before.jpg").write_bytes(eye.look(q, 720, region=[40, 640, 860, 1160]))
    fixes = [{"op": n["fix"]["op"], "params": n["fix"]["params"]} for n in near]
    if fixes:
        apply_batch(q, fixes, "site")
    (OUT / "look-after.jpg").write_bytes(eye.look(q, 720, region=[40, 640, 860, 1160]))
    (OUT / "eye.json").write_text(json.dumps({"near_misses": near[:3]}, ensure_ascii=False, indent=1), encoding="utf-8")

    # 3. movimento: il poster che si compone
    v = poster(WORK / "poster-motion.iae")
    ids = {l.name: l.id for l in v.doc.layers}
    apply_batch(v, [
        {"op": "set_timeline", "params": {"duration": 4.5, "fps": 30}},
        {"op": "animate_preset", "params": {"layer_id": ids["ciano"], "preset": "pop_in", "start": 0.2, "duration": 0.7}},
        {"op": "animate_preset", "params": {"layer_id": ids["magenta"], "preset": "pop_in", "start": 0.45, "duration": 0.7}},
        {"op": "animate_preset", "params": {"layer_id": ids["giallo"], "preset": "pop_in", "start": 0.7, "duration": 0.7}},
        {"op": "animate_preset", "params": {"layer_id": ids["titolo"], "preset": "slide_in_up", "start": 1.3, "duration": 0.6}},
        {"op": "animate_preset", "params": {"layer_id": ids["firma"], "preset": "typewriter", "start": 2.0, "duration": 0.7}},
        {"op": "animate_preset", "params": {"layer_id": ids["segni di taglio"], "preset": "fade_in", "start": 2.6, "duration": 0.5}},
    ], "site")
    if motion.ffmpeg_exe():
        r = motion.export_video(v, OUT / "poster-motion.mp4", width=540, crf=24)
        print("video", r["bytes"] // 1024, "KB")
    (OUT / "filmstrip.jpg").write_bytes(motion.filmstrip(v, n=8, width=180))

    # 4. immagine per i social (Open Graph 1200x630) e favicon, sempre con l'engine
    og = Project.create(WORK / "og.iae", width=1200, height=630, background=PAPER, overwrite=True)
    r = apply_batch(og, [
        {"op": "add_shape", "params": {"shape": "ellipse", "x": 700, "y": 80, "width": 290, "height": 290, "fill": CYAN}},
        {"op": "add_shape", "params": {"shape": "ellipse", "x": 840, "y": 80, "width": 290, "height": 290, "fill": MAGENTA}},
        {"op": "add_shape", "params": {"shape": "ellipse", "x": 770, "y": 210, "width": 290, "height": 290, "fill": YELLOW}},
    ], "site")
    for x in r["results"]:
        apply_op(og, "update_layer", {"layer_id": x["layer_id"], "patch": {"blend": "multiply"}}, "site")
    place_title(og, 84, 470, 176, False)
    og.rendered().preview(1200).save(OUT / "og.png")

    fav = Project.create(WORK / "favicon.iae", width=64, height=64, background="#FFFFFF00", overwrite=True)
    apply_batch(fav, [
        {"op": "add_shape", "params": {"shape": "ellipse", "x": 4, "y": 6, "width": 34, "height": 34, "fill": CYAN}},
        {"op": "add_shape", "params": {"shape": "ellipse", "x": 26, "y": 6, "width": 34, "height": 34, "fill": MAGENTA}},
        {"op": "add_shape", "params": {"shape": "ellipse", "x": 15, "y": 25, "width": 34, "height": 34, "fill": YELLOW}},
    ], "site")
    for lid in ("ellipse1", "ellipse2", "ellipse3"):
        apply_op(fav, "update_layer", {"layer_id": lid, "patch": {"blend": "multiply"}}, "site")
    export(fav, str(OUT / "favicon.svg"))
    export(fav, str(OUT / "favicon.png"))

    logo()
    if gui:
        gui_screenshot(WORK / "poster.iae")
    print(f"fatto in {time.time() - t0:.1f}s -> {OUT}")


def logo():
    """Logo: i tre inchiostri in sovrastampa e il nome. Due versioni, per sfondo chiaro e scuro."""
    for theme, ink in (("light", KEY), ("dark", "#F2F2EE")):
        p = Project.create(WORK / f"logo-{theme}.iae", width=1080, height=200, background="#FFFFFF00", overwrite=True)
        d = 118
        r = apply_batch(p, [
            {"op": "add_shape", "params": {"shape": "ellipse", "x": 10, "y": 14, "width": d, "height": d, "fill": CYAN}},
            {"op": "add_shape", "params": {"shape": "ellipse", "x": 72, "y": 14, "width": d, "height": d, "fill": MAGENTA}},
            {"op": "add_shape", "params": {"shape": "ellipse", "x": 41, "y": 68, "width": d, "height": d, "fill": YELLOW}},
        ], "site")
        for x in r["results"]:
            apply_op(p, "update_layer", {"layer_id": x["layer_id"], "patch": {"blend": "multiply"}}, "site")
        t = apply_op(p, "add_text", {"text": "IMAGE AGENTIC ENGINE", "x": 0, "y": 0, "size": 104, "font": ANTON,
                                     "color": ink, "align": "left"}, "site")["layer_id"]
        b = vbox(p, t)
        apply_op(p, "move_layer", {"layer_id": t, "dx": 226 - b[0], "dy": 100 - (b[1] + b[3]) / 2}, "site")
        b = vbox(p, t)
        apply_op(p, "set_canvas", {"width": int(b[2] + 12)}, "site")
        export(p, str(OUT / f"logo-{theme}.svg"))
        p.rendered().to_pil(background_opaque=False).save(OUT / f"logo-{theme}.png")


def gui_screenshot(project: Path):
    """La GUI vera con il poster aperto e un livello selezionato."""
    from playwright.sync_api import sync_playwright
    import os
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "engine.server", "--project", str(project), "--port", str(port)],
                            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import httpx
        for _ in range(80):
            try:
                httpx.get(f"http://127.0.0.1:{port}/api/doc", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.25)
        with sync_playwright() as pw:
            exe = os.environ.get("IAE_CHROME")
            b = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else pw.chromium.launch()
            pg = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            pg.goto(f"http://127.0.0.1:{port}/")
            pg.wait_for_function("typeof state !== 'undefined' && state.info && state.doc")
            pg.evaluate("select('text1')")
            pg.wait_for_timeout(800)
            pg.screenshot(path=str(OUT / "gui.png"))
            b.close()
        Image.open(OUT / "gui.png").convert("RGB").save(OUT / "gui.jpg", quality=85)
        (OUT / "gui.png").unlink()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main(gui="--gui" in sys.argv)
