"""L'occhio del grafico: misure di impaginazione che un esperto controlla senza pensarci.

- allineamenti: linee condivise (guide) e quasi-allineamenti di pochi pixel (il segno del lavoro amatoriale)
- spaziature: elementi impilati con distanze quasi uguali ma non uguali
- margini: lati opposti con margini diversi senza motivo
- scala tipografica: troppe dimensioni o dimensioni troppo vicine
- tangenze e collisioni tra testi e forme
- equilibrio: dove cade il peso visivo
- palette: colori principali del risultato

Tutto in pixel del canvas, con la correzione concreta (dx/dy) quando c'è.
"""
from __future__ import annotations

import io
import math
from itertools import combinations

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .model import GroupLayer, TextLayer
from .project import PACKAGE_ROOT, Project

EDGES_X = (("left", 0), ("center_x", None), ("right", 2))
EDGES_Y = (("top", 1), ("center_y", None), ("bottom", 3))


def _edge(box, name):
    x0, y0, x1, y1 = box
    return {"left": x0, "right": x1, "center_x": (x0 + x1) / 2,
            "top": y0, "bottom": y1, "center_y": (y0 + y1) / 2}[name]


def elements(project: Project, info: dict | None = None) -> list[dict]:
    """Elementi di impaginazione: livelli visibili con un ingombro, esclusi gli sfondi a tutto campo."""
    from . import vision
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    info = info or vision.inspect(project)
    byid = {l.id: l for l in doc.layers}
    out = []
    for g in info["layers"]:
        layer = byid.get(g["id"])
        vb = g.get("visible_box")
        if layer is None or isinstance(layer, GroupLayer) or not vb or not layer.visible:
            continue
        if g.get("hidden_by_group"):
            continue
        x0, y0, x1, y1 = vb
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        area = (x1 - x0) * (y1 - y0)
        if area > 0.7 * W * H:  # sfondo
            continue
        size = None
        if isinstance(layer, TextLayer):
            size = round(layer.size * layer.transform.scale, 1)
        out.append({"id": layer.id, "name": layer.name or layer.id, "type": layer.type,
                    "box": [round(x0), round(y0), round(x1), round(y1)], "text_size": size,
                    "group": layer.group})
    return out


def _tol(W, H):
    return max(3, round(0.006 * max(W, H)))


def alignment(els: list[dict], W: int, H: int) -> dict:
    """Guide condivise e quasi-allineamenti (differenze tra 1px e la tolleranza)."""
    tol = _tol(W, H)
    guides, near = [], []
    for axis, names in (("x", EDGES_X), ("y", EDGES_Y)):
        canvas_mid = W / 2 if axis == "x" else H / 2
        cands = []
        for e in els:
            for n, _ in names:
                cands.append((round(_edge(e["box"], n), 1), n, e["id"]))
        # guide: valori uguali (entro 1px) condivisi da almeno 2 elementi diversi
        cands.sort()
        used = set()
        for i, (v, n, eid) in enumerate(cands):
            if i in used:
                continue
            grp = [(v, n, eid)]
            for j in range(i + 1, len(cands)):
                if cands[j][0] - v > 1:
                    break
                if cands[j][2] != eid:
                    grp.append(cands[j]); used.add(j)
            ids = {g[2] for g in grp}
            if len(ids) >= 2:
                guides.append({"axis": axis, "at": round(sum(g[0] for g in grp) / len(grp)),
                               "edges": [f"{g[2]}.{g[1]}" for g in grp]})
        # quasi: stessa famiglia di bordo, distanza 1 < d <= tol, tra elementi diversi
        for a, b in combinations(els, 2):
            if a["group"] and a["group"] == b["group"]:
                continue  # dentro un gruppo la composizione è voluta
            for n, _ in names:
                d = _edge(b["box"], n) - _edge(a["box"], n)
                if 1.5 < abs(d) <= tol:
                    # sposta il più piccolo verso il più grande
                    small, big, sign = (b, a, -1) if _area(b["box"]) <= _area(a["box"]) else (a, b, 1)
                    shift = round(sign * d)
                    near.append({"axis": axis, "edge": n, "a": big["id"], "b": small["id"], "off_px": round(abs(d), 1),
                                 "fix": {"op": "move_layer", "params": {"layer_id": small["id"],
                                                                        ("dx" if axis == "x" else "dy"): shift}}})
        # quasi centrato sul canvas
        for e in els:
            c = _edge(e["box"], "center_x" if axis == "x" else "center_y")
            d = canvas_mid - c
            if 1.5 < abs(d) <= tol * 1.5:
                near.append({"axis": axis, "edge": "canvas_center", "a": "canvas", "b": e["id"], "off_px": round(abs(d), 1),
                             "fix": {"op": "move_layer", "params": {"layer_id": e["id"],
                                                                    ("dx" if axis == "x" else "dy"): round(d)}}})
    # tieni il quasi-allineamento più evidente per coppia
    best = {}
    for n in near:
        k = (n["a"], n["b"], n["axis"])
        if k not in best or n["off_px"] < best[k]["off_px"]:
            best[k] = n
    return {"tolerance_px": tol, "guides": guides[:30], "near_misses": sorted(best.values(), key=lambda n: n["off_px"])}


def _area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def _overlap_1d(a0, a1, b0, b1):
    return max(0, min(a1, b1) - max(a0, b0))


def spacing(els: list[dict], W: int, H: int) -> dict:
    """Pile verticali (elementi uno sotto l'altro): distanze e quelle quasi uguali ma non uguali."""
    tol = _tol(W, H)
    stacks = []
    srt = sorted(els, key=lambda e: e["box"][1])
    seen = set()
    for e in srt:
        if e["id"] in seen:
            continue
        col = [e]
        for f in srt:
            if f is e or f["id"] in seen or f in col:
                continue
            last = col[-1]
            ov = _overlap_1d(last["box"][0], last["box"][2], f["box"][0], f["box"][2])
            if ov >= 0.4 * min(last["box"][2] - last["box"][0], f["box"][2] - f["box"][0]) and f["box"][1] >= last["box"][3] - 2:
                col.append(f)
        if len(col) >= 3:
            for c in col:
                seen.add(c["id"])
            gaps = [round(col[i + 1]["box"][1] - col[i]["box"][3]) for i in range(len(col) - 1)]
            stacks.append({"ids": [c["id"] for c in col], "gaps": gaps})
    issues = []
    for st in stacks:
        g = st["gaps"]
        for i, j in combinations(range(len(g)), 2):
            if g[i] > 0 and g[j] > 0 and 2 < abs(g[i] - g[j]) <= max(tol * 2, 0.25 * max(g[i], g[j])):
                issues.append({"stack": st["ids"], "gaps": g,
                               "msg": f"distanze quasi uguali ma diverse ({g[i]}px e {g[j]}px)",
                               "suggest_gap": round((g[i] + g[j]) / 2)})
                break
    return {"stacks": stacks, "inconsistent": issues}


def margins(els: list[dict], W: int, H: int) -> dict:
    """Margine minimo per lato e confronto tra lati opposti."""
    if not els:
        return {}
    m = {"left": min(e["box"][0] for e in els), "top": min(e["box"][1] for e in els),
         "right": min(W - e["box"][2] for e in els), "bottom": min(H - e["box"][3] for e in els)}
    out = {"px": m, "issues": []}
    for a, b, size in (("left", "right", W), ("top", "bottom", H)):
        if m[a] > 0 and m[b] > 0:
            r = max(m[a], m[b]) / max(1, min(m[a], m[b]))
            if 1.25 < r < 3 and abs(m[a] - m[b]) > _tol(W, H) * 2:
                out["issues"].append({"sides": [a, b], "px": [m[a], m[b]],
                                      "msg": f"margine {a} {m[a]}px contro {b} {m[b]}px"})
    return out


def type_scale(els: list[dict]) -> dict:
    sizes = sorted({e["text_size"] for e in els if e["text_size"]}, reverse=True)
    out = {"sizes": sizes, "ratios": [round(sizes[i] / sizes[i + 1], 2) for i in range(len(sizes) - 1)]}
    tips = []
    if len(sizes) > 4:
        tips.append(f"{len(sizes)} dimensioni di testo: un grafico ne usa 3-4 su una scala (es. ×1,333)")
    close = [r for r in out["ratios"] if r < 1.15]
    if close:
        tips.append("dimensioni quasi uguali ma diverse: o uguali o almeno ×1,2 di differenza")
    if sizes:  # dall'alto: il titolo resta com'è, il resto scende per gradini regolari
        n = min(len(sizes), 4)
        out["suggested_scale_1.333"] = [round(sizes[0] / 1.333 ** k) for k in range(n)]
    out["issues"] = tips
    return out


def contacts(els: list[dict], W: int, H: int) -> list[dict]:
    """Tangenze (bordi che si sfiorano: 0-3px) e testi che si sovrappongono ad altri testi/forme."""
    out = []
    for a, b in combinations(els, 2):
        if a["group"] and a["group"] == b["group"]:
            continue
        A, B = a["box"], b["box"]
        ix = _overlap_1d(A[0], A[2], B[0], B[2])
        iy = _overlap_1d(A[1], A[3], B[1], B[3])
        texts = a["type"] == "text" or b["type"] == "text"
        if ix > 0 and iy > 0:
            inter = ix * iy
            small = min(_area(A), _area(B))
            both = a["type"] == "text" and b["type"] == "text"
            if texts and a["type"] != "image" and b["type"] != "image" and 0.06 < inter / max(1, small) < 0.9:
                out.append({"kind": "overlap" if both else "overlap_shape", "a": a["id"], "b": b["id"],
                            "msg": "testi che si sovrappongono in parte" if both else "testo che copre in parte una forma"})
            continue
        gx = max(B[0] - A[2], A[0] - B[2])
        gy = max(B[1] - A[3], A[1] - B[3])
        if (0 <= gx <= 3 and iy > 0) or (0 <= gy <= 3 and ix > 0):
            out.append({"kind": "tangent", "a": a["id"], "b": b["id"],
                        "msg": "bordi che si sfiorano: separali chiaramente o sovrapponili con decisione"})
    return out


def balance(img: Image.Image) -> dict:
    """Baricentro del peso visivo (contrasto locale + saturazione + scuro), normalizzato: 0,0 = centro."""
    w = 160
    h = max(1, round(img.height * w / img.width))
    rgb = np.asarray(img.convert("RGB").resize((w, h), Image.BILINEAR), np.float32) / 255
    gray = rgb @ np.array([0.299, 0.587, 0.114], np.float32)
    local = np.abs(gray - cv2.GaussianBlur(gray, (0, 0), 6))
    sat = rgb.max(-1) - rgb.min(-1)
    wmap = local * 2 + sat * 0.6 + np.abs(gray - gray.mean()) * 0.6
    tot = float(wmap.sum()) or 1.0
    ys, xs = np.mgrid[0:h, 0:w]
    cx = float((wmap * xs).sum() / tot) / (w - 1) * 2 - 1
    cy = float((wmap * ys).sum() / tot) / (h - 1) * 2 - 1
    out = {"center": [round(cx, 2), round(cy, 2)]}
    if abs(cx) > 0.28 or abs(cy) > 0.32:
        side = ("a destra" if cx > 0 else "a sinistra") if abs(cx) >= abs(cy) else ("in basso" if cy > 0 else "in alto")
        out["issue"] = f"il peso visivo pende {side}: bilancia con un elemento dall'altra parte o centra il soggetto"
    return out


def palette(img: Image.Image, k: int = 6) -> list[dict]:
    w = 96
    h = max(1, round(img.height * w / img.width))
    px = np.asarray(img.convert("RGB").resize((w, h), Image.BILINEAR), np.float32).reshape(-1, 3)
    k = min(k, len(px))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    cv2.setRNGSeed(1)
    _, lab, cent = cv2.kmeans(px, k, None, crit, 2, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(lab.ravel(), minlength=k) / len(lab)
    order = np.argsort(-counts)
    return [{"hex": "#%02X%02X%02X" % tuple(int(c) for c in cent[i]), "share": round(float(counts[i]), 3)} for i in order]


def analyze(project: Project, info: dict | None = None) -> dict:
    """Tutte le misure insieme, più la lista di problemi in stile critique."""
    from . import vision
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    info = info or vision.inspect(project)
    els = elements(project, info)
    img = project.rendered().preview(0)
    al, sp, mg, ts, ct, bl = alignment(els, W, H), spacing(els, W, H), margins(els, W, H), type_scale(els), \
        contacts(els, W, H), balance(img)
    return {"elements": els, "alignment": al, "spacing": sp, "margins": mg, "type_scale": ts, "contacts": ct,
            "balance": bl, "palette": palette(img), "issues": issues_from(al, sp, mg, ts, ct, bl)}


def issues_from(al, sp, mg, ts, ct, bl) -> list[dict]:
    from .design import _issue
    out = []
    for n in al["near_misses"][:6]:
        what = "il centro del canvas" if n["a"] == "canvas" else f"'{n['a']}'"
        p = n["fix"]["params"]
        mv = ", ".join(f"{k}={v}" for k, v in p.items() if k != "layer_id")
        out.append(_issue("media" if n["off_px"] > 2.5 else "bassa", "near_misalignment",
                          f"'{n['b']}' è fuori di {n['off_px']}px da {what} ({n['edge']}): sembra un errore, non una scelta",
                          f"move_layer {mv} (o align_layer)", n["b"]))
    for s in sp["inconsistent"][:3]:
        out.append(_issue("bassa", "uneven_spacing", s["msg"] + f" nella pila {', '.join(s['stack'])}",
                          f"usa la stessa distanza (~{s['suggest_gap']}px) tra tutti", s["stack"][0]))
    for m in mg.get("issues", [])[:2]:
        out.append(_issue("bassa", "uneven_margins", m["msg"], "rendi uguali i margini opposti (o rendi netta la differenza)"))
    for t in ts["issues"]:
        out.append(_issue("bassa", "type_scale", t, f"scala proposta: {ts.get('suggested_scale_1.333')}"))
    for c in ct[:4]:
        out.append(_issue("media" if c["kind"] == "overlap" else "bassa", c["kind"], f"{c['msg']} ('{c['a']}' / '{c['b']}')",
                          "allontana o allinea con decisione", c["b"]))
    if bl.get("issue"):
        out.append(_issue("bassa", "unbalanced", bl["issue"], "riequilibra la composizione"))
    return out


# ---------------------------------------------------------------- vista annotata

_COLORS = [(255, 77, 109), (46, 204, 113), (52, 152, 219), (241, 196, 15), (155, 89, 182), (230, 126, 34),
           (26, 188, 156), (236, 240, 241)]


def look(project: Project, width: int = 900, region: list[float] | None = None, labels: bool = True,
         guides: bool = True, grid: int = 0) -> bytes:
    """JPEG del documento con gli id dei livelli sui loro ingombri, guide condivise e quasi-allineamenti
    (rosso). `region` [x0,y0,x1,y1] in pixel canvas = zoom su quella zona; `grid` = colonne di riferimento."""
    from . import vision
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    full = project.rendered().preview(0)
    rx0, ry0, rx1, ry1 = (0, 0, W, H) if not region else [int(round(v)) for v in region]
    rx0, ry0 = max(0, rx0), max(0, ry0)
    rx1, ry1 = min(W, max(rx0 + 8, rx1)), min(H, max(ry0 + 8, ry1))
    crop = full.crop((rx0, ry0, rx1, ry1))
    k = width / crop.width
    im = crop.resize((width, max(1, round(crop.height * k))), Image.LANCZOS if k < 1 else Image.NEAREST
                     if k >= 3 else Image.BICUBIC).convert("RGB")
    d = ImageDraw.Draw(im, "RGBA")
    try:
        font = ImageFont.truetype(str(PACKAGE_ROOT / "fonts" / "Poppins-Bold.ttf"), 13)
    except Exception:
        font = ImageFont.load_default()

    def P(x, y):
        return ((x - rx0) * k, (y - ry0) * k)

    if grid and grid > 1:
        for i in range(1, grid):
            x = W * i / grid
            d.line([P(x, ry0), P(x, ry1)], fill=(0, 200, 255, 60), width=1)
    info = vision.inspect(project)
    els = elements(project, info)
    if guides and len(els) > 1:
        al = alignment(els, W, H)
        for g in al["guides"]:
            if g["axis"] == "x":
                d.line([P(g["at"], ry0), P(g["at"], ry1)], fill=(0, 255, 200, 90), width=1)
            else:
                d.line([P(rx0, g["at"]), P(rx1, g["at"])], fill=(0, 255, 200, 90), width=1)
        for n in al["near_misses"][:6]:
            e = next((x for x in els if x["id"] == n["b"]), None)
            if e:
                d.rectangle([P(*e["box"][:2]), P(*e["box"][2:])], outline=(255, 40, 40, 255), width=3)
    if labels:
        for i, e in enumerate(els):
            c = _COLORS[i % len(_COLORS)]
            a, b = P(*e["box"][:2]), P(*e["box"][2:])
            if b[0] < 0 or b[1] < 0 or a[0] > im.width or a[1] > im.height:
                continue
            d.rectangle([a, b], outline=c + (200,), width=1)
            tag = e["id"] if len(e["id"]) < 18 else e["id"][:16] + "…"
            tw = d.textlength(tag, font=font)
            tx, ty = max(0, min(a[0], im.width - tw - 6)), max(0, a[1] - 17 if a[1] > 17 else a[1])
            d.rectangle([tx, ty, tx + tw + 6, ty + 16], fill=c + (220,))
            d.text((tx + 3, ty), tag, fill=(0, 0, 0), font=font)
    if region:
        d.text((6, im.height - 18), f"zoom {rx0},{ry0}-{rx1},{ry1}  ×{k:.2f}", fill=(255, 255, 255, 230), font=font)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()
