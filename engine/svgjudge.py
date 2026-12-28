"""Il giudice degli SVG scritti da un modello: il modello scrive codice, il motore guarda cosa ne esce.

judge(svg, reference=None) rende l'SVG con il motore (lo stesso import_svg dei progetti), controlla che sia
valido e che usi elementi che sappiamo disegnare, e:
- con un riferimento (foto, logo da ricreare): misura quanto ci somiglia (colore, struttura, contorni) e
  scrive A PAROLE dove sbaglia e come correggere, zona per zona, con i colori giusti in esadecimale:
  così anche un modello che legge solo testo sa cosa cambiare;
- senza riferimento: usa la critica di design del motore (contrasto, testo leggibile, cose fuori tavola).
Punteggio 0-100: è ciò che il ciclo genera-giudica-correggi cerca di far salire.
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ZONES = [["in alto a sinistra", "in alto al centro", "in alto a destra"],
         ["a metà a sinistra", "al centro", "a metà a destra"],
         ["in basso a sinistra", "in basso al centro", "in basso a destra"]]


def extract_svg(text: str) -> str | None:
    """L'SVG dentro una risposta di un modello (anche in un blocco ```svg o con testo intorno)."""
    m = re.search(r"<svg\b.*?</svg>", text, re.S | re.I)
    return m.group(0) if m else None


def _hex(c) -> str:
    return "#%02X%02X%02X" % tuple(int(round(v)) for v in c[:3])


def render_svg(svg: str, width: int, height: int):
    """(immagine RGB uint8, avvisi, numero di elementi). Solleva ValueError se l'SVG non è valido."""
    from .ops import apply_op, OpError
    from .project import Project
    from . import render as R
    tmp = Path(tempfile.mkdtemp(prefix="giudice_")) / "p.iae"
    p = Project.create(tmp, width=width, height=height)
    p.doc.canvas.background = "#FFFFFF"
    try:
        r = apply_op(p, "import_svg", {"svg": svg, "x": 0, "y": 0, "width": width, "height": height})
    except OpError as e:
        raise ValueError(str(e))
    except Exception as e:  # noqa: BLE001  XML rotto e simili
        raise ValueError(f"SVG non valido: {e}")
    img = R.render(p.doc, p.resolve).image
    rgb = (np.clip(img[..., :3] / np.maximum(img[..., 3:4], 1e-6), 0, 1) * img[..., 3:4]
           + (1 - img[..., 3:4]) * 1.0)
    return (rgb * 255 + 0.5).astype(np.uint8), list(r.get("avvisi", r.get("warnings", [])) or []), \
        len(r.get("layer_ids", [])), p


def _ssim(a: np.ndarray, b: np.ndarray) -> float:
    a = a.astype(np.float32)
    b = b.astype(np.float32)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mu_a, mu_b = cv2.GaussianBlur(a, (0, 0), 1.5), cv2.GaussianBlur(b, (0, 0), 1.5)
    sa = cv2.GaussianBlur(a * a, (0, 0), 1.5) - mu_a ** 2
    sb = cv2.GaussianBlur(b * b, (0, 0), 1.5) - mu_b ** 2
    sab = cv2.GaussianBlur(a * b, (0, 0), 1.5) - mu_a * mu_b
    m = ((2 * mu_a * mu_b + c1) * (2 * sab + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (sa + sb + c2))
    return float(m.mean())


def _edges(g: np.ndarray) -> np.ndarray:
    return cv2.Canny(cv2.GaussianBlur(g, (0, 0), 1.2), 50, 130) > 0


def _palette(rgb: np.ndarray, k: int = 6) -> list[str]:
    px = rgb.reshape(-1, 3).astype(np.float32)
    if len(px) > 20000:
        px = px[np.random.default_rng(0).choice(len(px), 20000, replace=False)]
    _, lab, cen = cv2.kmeans(px, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 2,
                             cv2.KMEANS_PP_CENTERS)
    cnt = np.bincount(lab.ravel(), minlength=k)
    return [_hex(cen[i]) for i in np.argsort(-cnt)]


def compare(render: np.ndarray, ref: np.ndarray) -> dict:
    """Somiglianza e critiche a parole. render e ref: RGB uint8 della stessa misura."""
    h, w = ref.shape[:2]
    err = float(np.abs(render.astype(np.float32) - ref.astype(np.float32)).mean())
    s = 256 / max(h, w)
    sm = (max(8, int(w * s)), max(8, int(h * s)))
    gr = cv2.cvtColor(cv2.resize(render, sm, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    gf = cv2.cvtColor(cv2.resize(ref, sm, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    ssim = _ssim(gr, gf)
    er, ef = _edges(gr), _edges(gf)
    k = np.ones((5, 5), np.uint8)
    prec = float((er & cv2.dilate(ef.astype(np.uint8), k).astype(bool)).sum() / max(er.sum(), 1))
    rec = float((ef & cv2.dilate(er.astype(np.uint8), k).astype(bool)).sum() / max(ef.sum(), 1))
    f1 = 0.0 if prec + rec == 0 else 2 * prec * rec / (prec + rec)
    # forme di colore che mancano o avanzano, zona per zona (un sole piccolo pesa poco sulle medie, qui no)
    pal_hex = _palette(ref)
    pal = np.array([[int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in pal_hex], np.float32)

    def nearest(img):
        px = cv2.resize(img, sm, interpolation=cv2.INTER_AREA).reshape(-1, 3).astype(np.float32)
        d = ((px[:, None, :] - pal[None]) ** 2).sum(-1)
        return d.argmin(1).reshape(sm[1], sm[0]), np.sqrt(d.min(1)).reshape(sm[1], sm[0])
    nr, dr_ = nearest(render)
    nf, _ = nearest(ref)
    nr = np.where(dr_ > 60, -1, nr)  # colori del disegno lontani da tutta la palette non contano come "giusti"
    cover_notes, cover_err = [], []
    for i in range(3):
        for j in range(3):
            ys, ye = i * sm[1] // 3, (i + 1) * sm[1] // 3
            xs, xe = j * sm[0] // 3, (j + 1) * sm[0] // 3
            for c in range(len(pal)):
                fr = float((nf[ys:ye, xs:xe] == c).mean())
                rr = float((nr[ys:ye, xs:xe] == c).mean())
                cover_err.append(abs(fr - rr))
                if fr - rr > 0.08:
                    cover_notes.append((fr - rr, f"{ZONES[i][j]}: manca una forma di colore {pal_hex[c]} "
                                                 f"(circa {fr * 100:.0f}% della zona, ora {rr * 100:.0f}%)"))
                elif rr - fr > 0.15:
                    cover_notes.append((rr - fr, f"{ZONES[i][j]}: c'è troppo {pal_hex[c]} "
                                                 f"({rr * 100:.0f}% della zona, dovrebbe essere {fr * 100:.0f}%)"))
    coverage = max(0.0, 1 - float(np.mean(cover_err)) * 4)
    score = 100 * (0.40 * max(0.0, 1 - err / 70) + 0.25 * max(0.0, ssim) + 0.20 * f1 + 0.15 * coverage)
    notes = [n for _, n in sorted(cover_notes, key=lambda t: -t[0])[:4]]
    cells = []
    for i in range(3):
        for j in range(3):
            ys, ye = i * h // 3, (i + 1) * h // 3
            xs, xe = j * w // 3, (j + 1) * w // 3
            r_, f_ = render[ys:ye, xs:xe].reshape(-1, 3), ref[ys:ye, xs:xe].reshape(-1, 3)
            e = float(np.abs(r_.astype(np.float32) - f_.astype(np.float32)).mean())
            cy0, cy1 = i * sm[1] // 3, (i + 1) * sm[1] // 3
            cx0, cx1 = j * sm[0] // 3, (j + 1) * sm[0] // 3
            cells.append((e, i, j, np.median(r_, 0), np.median(f_, 0),
                          float(er[cy0:cy1, cx0:cx1].mean()), float(ef[cy0:cy1, cx0:cx1].mean())))
    for e, i, j, mr, mf, dr, df in sorted(cells, key=lambda c: -c[0])[:6]:
        if e < 18:
            continue
        lr = 0.299 * mr[0] + 0.587 * mr[1] + 0.114 * mr[2]
        lf = 0.299 * mf[0] + 0.587 * mf[1] + 0.114 * mf[2]
        what = []
        if abs(lr - lf) > 25:
            what.append("troppo chiaro" if lr > lf else "troppo scuro")
        if np.abs(mr.astype(float) - mf).max() > 35:
            what.append(f"il colore dominante dovrebbe essere {_hex(mf)} (ora {_hex(mr)})")
        if df > dr * 1.8 and df > 0.03:
            what.append("mancano forme o contorni che nel riferimento ci sono")
        elif dr > df * 1.8 and dr > 0.03:
            what.append("ci sono forme o contorni in più")
        if what:
            notes.append(f"{ZONES[i][j]}: " + "; ".join(what))
    if rec < 0.45:
        notes.append("la sagoma generale non corrisponde: controlla posizione e proporzioni delle forme principali")
    return {"punteggio": round(score, 1), "errore_medio": round(err, 2), "struttura": round(ssim, 3),
            "contorni": round(f1, 3), "copertura_colori": round(coverage, 3), "critiche": notes[:8],
            "palette_riferimento": pal_hex}


def judge(svg: str, reference: np.ndarray | None = None, width: int = 512, height: int | None = None) -> dict:
    """Giudizio completo. reference: RGB uint8 (qualsiasi misura) o None."""
    if reference is not None:
        rh, rw = reference.shape[:2]
        height = height or int(round(width * rh / rw))
    height = height or width
    if not svg or "<svg" not in svg.lower():
        return {"valido": False, "punteggio": 0.0, "critiche": ["la risposta non contiene un elemento <svg>"]}
    try:
        img, warns, n, proj = render_svg(svg, width, height)
    except ValueError as e:
        msg = str(e)
        return {"valido": False, "punteggio": 0.0,
                "critiche": [msg[:200] if msg.startswith("SVG non valido") else f"SVG non valido: {msg[:200]}"]}
    out = {"valido": True, "elementi": n, "bytes": len(svg.encode()), "immagine": img}
    if warns:
        out["avvisi"] = warns[:10]
    if n == 0 or float(img.std()) < 1.0:
        out.update(punteggio=0.0, critiche=["il disegno è vuoto: nessuna forma visibile"])
        return out
    if reference is not None:
        ref = cv2.resize(reference, (width, height), interpolation=cv2.INTER_AREA)
        out.update(compare(img, ref))
    else:
        from .design import critique
        c = critique(proj)
        out.update(punteggio=float(c["score"]),
                   critiche=[f"{i['message']}: {i['fix']}" for i in c["issues"] if i.get("message")][:8])
    if warns:  # elementi che il motore non sa disegnare: il modello deve evitarli
        out["critiche"] = out.get("critiche", []) + [f"non supportato, evitalo: {w}" for w in warns[:3]]
        out["punteggio"] = round(out["punteggio"] * 0.95, 1)
    return out


def feedback_text(j: dict) -> str:
    """Il giudizio come testo da rimandare al modello."""
    if not j.get("valido"):
        return "Il tuo SVG non è utilizzabile. " + " ".join(j.get("critiche", [])) + \
            " Rispondi con un solo SVG completo e valido."
    lines = [f"Punteggio attuale: {j['punteggio']}/100."]
    if "struttura" in j:
        lines.append(f"Errore medio colore {j['errore_medio']}, struttura {j['struttura']}, contorni {j['contorni']}.")
    for c in j.get("critiche", []):
        lines.append(f"- {c}")
    if j.get("palette_riferimento"):
        lines.append("Colori principali del riferimento: " + ", ".join(j["palette_riferimento"]) + ".")
    lines.append("Correggi questi punti mantenendo ciò che è già giusto. Rispondi con UN solo SVG completo.")
    return "\n".join(lines)
