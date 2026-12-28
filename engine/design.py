"""Occhio da grafico: critica, anteprime realistiche, formati multipli, guida di design.

Tutto dipende dal profilo del documento (profiles.py): una copertina YouTube si giudica a 168 px,
una storia Instagram a schermo intero con l'interfaccia sopra, un post nel feed del telefono.
"""
from __future__ import annotations

import io
import math
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import profiles as PR
from . import render as R
from . import vision
from .model import Document, GradientLayer, ImageLayer, ShapeLayer, TextLayer
from .project import PACKAGE_ROOT, Project

PENALTY = {"alta": 20, "media": 10, "bassa": 4}

GUIDE_GENERAL = """PRINCIPI DI DESIGN (validi per ogni formato)

Gerarchia: un solo punto focale, poi un titolo, poi (se serve) un testo secondario. Il testo principale è
almeno 1,5x il secondario. Chi guarda deve capire il messaggio in 1-2 secondi.
Allineamento: ogni elemento allineato a qualcosa (bordi, centro, altri elementi). Margini coerenti
(4-6% del lato corto). Usa align_layer invece di posizionare a occhio.
Spazio: lo spazio vuoto non è sprecato, separa e dà importanza. Non riempire ogni angolo.
Contrasto: testo leggibile sempre (contorno, ombra, riquadro o sfondo scurito/sfumato sotto).
Colore: 2-3 colori. Quelli della foto + un accento che si ripete (parola evidenziata, forme, frecce).
Tipografia: al massimo 2 font. Condensati (Anton) per impatto, geometrici (Poppins) per chiarezza,
Archivo Black per etichette. Evidenzia UNA parola chiave. Gli stili pronti (`text_styles`)
proporzionano contorni e ombre alla dimensione: usali invece di inventare gli effetti.
Foto: soggetto scontornato con contorno/ombra per staccarlo; sfondo sfocato e scurito o gradiente;
persone: vibrance 15-35 e sharpen 20-40 invece di saturation alta.
Onestà: niente pixel inventati. Puoi ritagliare, scontornare, regolare, comporre.

Metodo: `profiles` -> open_project con il profilo giusto -> componi -> `critique` -> correggi i problemi
alta e media -> `preview` per vederla come la vedrà il pubblico -> esporta (JPG/PNG, PDF/SVG vettoriali)."""

GUIDE_FAMILY = {
    "thumbnail": """COPERTINE (YouTube)
- Si vedono a 168-360 px tra decine di altre: 2-5 parole enormi (Anton >= 110 px), contorno spesso.
- La copertina non ripete il titolo del video, lo completa (curiosità, cifra, contrasto).
- Un volto espressivo grande (>= 3% dell'area) è il punto focale più forte.
- Angolo in basso a destra libero: c'è la durata.
- Evita copertine quasi bianche o quasi nere: si confondono con l'interfaccia.""",
    "feed": """POST NEL FEED (Instagram, LinkedIn, X, Pinterest)
- Visti a ~390 px di larghezza mentre si scorre: il titolo deve fermare il pollice.
- Ok più testo che in una copertina, ma il titolo resta corto; il resto è supporto (sottotitolo, dato, CTA).
- Gerarchia a 3 livelli: titolo (grande) -> dettaglio (medio) -> marchio/handle (piccolo, in un angolo).
- Instagram 4:5: la griglia del profilo mostra solo la parte centrale 3:4, quindi niente testo nelle
  fasce alte/basse estreme.
- LinkedIn: tono pulito (stile 'pulito'), dati e grafici semplici funzionano bene.""",
    "vertical": """VERTICALI A SCHERMO INTERO (Storie, Reel, TikTok, Shorts)
- L'interfaccia copre la parte alta (profilo), la bassa (didascalia, risposte) e la colonna destra
  (pulsanti): testo e volti nella fascia centrale. La critica controlla le zone del profilo.
- Un messaggio per schermata, leggibile in 2 secondi. Testo grande (>= 70 px su 1080 di larghezza).
- Composizione verticale: soggetto grande, testo sopra o sotto il volto, mai sopra.
- Copertine dei Reel: il titolo deve stare anche nel ritaglio 3:4 della griglia (centro).""",
    "banner": """BANNER E COPERTINE DI PAGINA
- Il contenuto importante al centro: su mobile i lati vengono tagliati.
- Poche parole, molto spazio: è uno sfondo di identità più che un messaggio.""",
}


def design_guide(profile: str | None = None) -> str:
    prof = PR.get(profile) if profile else None
    parts = [GUIDE_GENERAL]
    if prof:
        parts.append(GUIDE_FAMILY.get(prof["family"], ""))
        w, h = prof["size"]
        parts.append(f"PROFILO {profile} ({prof['label']}, {w}x{h}): {prof['notes']}")
    else:
        parts.append("Per le regole specifiche indica un profilo: " + ", ".join(PR.PROFILES))
    return "\n\n".join(p for p in parts if p)


DESIGN_GUIDE = design_guide("youtube_thumbnail")  # compatibilità


# ---------------------------------------------------------------- utilità

def _vis_layers(doc: Document, cls):
    return [l for l in doc.drawable() if isinstance(l, cls) and l.visible]


def _area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _inter(a, b):
    return _area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


def _issue(sev, code, msg, fix, layer=None):
    d = {"severity": sev, "code": code, "msg": msg, "fix": fix}
    if layer:
        d["layer"] = layer
    return d


def doc_profile(doc: Document) -> tuple[str | None, dict]:
    name = doc.canvas.profile or PR.guess(doc.canvas.width, doc.canvas.height)
    prof = PR.get(name) if name else {"label": "generico", "view_width": 390, "zones": [], "max_words": 15,
                                       "family": "feed", "notes": ""}
    return name, prof


# ---------------------------------------------------------------- critica


def critique(project: Project) -> dict:
    """Valuta il lavoro come un grafico, secondo il profilo del documento: punteggio 0-100 e problemi
    ordinati per gravità, ognuno con una correzione concreta."""
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    pname, prof = doc_profile(doc)
    fam = prof["family"]
    view = prof["view_width"]
    info = vision.inspect(project, thumb_width=view)
    with project.lock:
        img = project.rendered().to_pil()
    issues = []

    sev_map = {"text_cut": "alta", "text_over_face": "alta", "low_contrast": "media", "text_small": "media"}
    fix_map = {
        "text_cut": "sposta il testo dentro il canvas o riduci size / imposta max_width",
        "text_over_face": "sposta il testo in una free_region o riduci size",
        "low_contrast": "aggiungi contorno nero spesso (stile 'impatto'), un riquadro (stile 'etichetta') o scurisci lo sfondo",
        "text_small": "aumenta size",
    }
    for w in info["warnings"]:
        msg = w["msg"]
        issues.append(_issue(sev_map.get(w["type"], "media"), w["type"], msg, fix_map.get(w["type"], ""), w["layer"]))

    texts = _vis_layers(doc, TextLayer)
    geo = {l["id"]: l for l in info["layers"]}
    faces = info["faces"]

    # zone coperte dall'interfaccia del profilo
    for zbox, label in PR.zones_px(prof, W, H):
        for t in texts:
            vb = geo.get(t.id, {}).get("visible_box")
            if vb and _inter(vb, zbox) > 0.08 * _area(vb):
                issues.append(_issue("media" if fam != "vertical" else "alta", "ui_zone",
                                     f"il testo finisce sotto '{label}'",
                                     "spostalo nella zona sicura (vedi `preview`)", t.id))
        covered = sum(1 for f in faces if _inter(f["box"], zbox) > 0.3 * _area(f["box"]))
        if covered and (len(faces) < 5 or covered / len(faces) > 0.25 or label != "bordo"):
            issues.append(_issue("bassa", "face_ui_zone",
                                 f"{covered} volt{'o' if covered == 1 else 'i'} sotto '{label}'",
                                 "sposta o ridimensiona il soggetto se quei volti contano"))
    for zbox, label in PR.zones_px(prof, W, H, soft=True):
        for t in texts:
            vb = geo.get(t.id, {}).get("visible_box")
            if vb and _inter(vb, zbox) > 0.08 * _area(vb):
                issues.append(_issue("bassa", "soft_zone", f"parte del testo è {label}",
                                     "tieni il testo più verso il centro", t.id))

    # quantità di testo
    words = sum(len(t.text.split()) for t in texts)
    if words > prof["max_words"]:
        issues.append(_issue("media", "too_many_words",
                             f"{words} parole: per {prof['label']} ne bastano al massimo {prof['max_words']}",
                             "accorcia: tieni le parole che portano il messaggio, sposta il resto nella didascalia"))
    if not texts and fam == "thumbnail":
        issues.append(_issue("bassa", "no_text", "nessun testo",
                             "valuta 2-4 parole grandi che completano il titolo del video"))

    # gerarchia
    if len(texts) >= 2:
        sizes = sorted(t.size * t.transform.scale for t in texts)
        if sizes[-1] / max(sizes[-2], 1) < 1.4:
            issues.append(_issue("bassa", "weak_hierarchy", "i testi hanno dimensioni simili: l'occhio non sa da dove partire",
                                 "rendi il testo principale almeno 1,5x più grande degli altri"))
    fonts = {t.font for t in texts}
    if len(fonts) > 2:
        issues.append(_issue("bassa", "many_fonts", f"{len(fonts)} font diversi", "usa al massimo 2 font"))

    # volti (contano soprattutto per le copertine)
    if fam == "thumbnail":
        if not faces:
            issues.append(_issue("bassa", "no_face", "nessun volto visibile",
                                 "se il video ha una persona, un volto espressivo grande è il punto focale più forte"))
        else:
            biggest = max(_area(f["box"]) for f in faces) / (W * H)
            if biggest < 0.015:
                px = math.sqrt(biggest * W * H) * view / W
                group = len(faces) >= 5
                issues.append(_issue("bassa" if group else "media", "small_face",
                                     f"il volto più grande occupa {biggest:.1%} dell'area (~{px:.0f}px visto a {view}px)",
                                     "foto di gruppo: il punto focale è il gruppo/l'oggetto, rendilo grande e nitido"
                                     if group else "ingrandisci il soggetto (scale_layer) o ritaglia più stretto"))

    # margini
    for t in texts:
        vb = geo.get(t.id, {}).get("visible_box")
        if vb and not any(i["code"] in ("text_cut", "ui_zone") and i.get("layer") == t.id for i in issues):
            m = min(vb[0], vb[1], W - vb[2], H - vb[3])
            if 0 < m < 0.02 * min(W, H):
                issues.append(_issue("bassa", "tight_margin", f"il testo è a {m:.0f}px dal bordo",
                                     f"lascia almeno {round(0.04 * min(W, H))}px di margine", t.id))

    # visto alla dimensione reale: contrasto globale, tono, disordine
    vh = max(1, round(view * H / W))
    small = np.asarray(img.resize((view, vh), Image.LANCZOS).convert("L"), np.float32) / 255
    if small.std() < 0.16:
        issues.append(_issue("media", "flat", f"immagine piatta (contrasto {small.std():.2f})",
                             "aumenta il contrasto della foto, scurisci lo sfondo o aggiungi una vignettatura"))
    if fam in ("thumbnail", "feed"):
        if small.mean() > 0.85:
            issues.append(_issue("bassa", "too_bright", "quasi tutta bianca: si confonde con l'interfaccia in tema chiaro",
                                 "aggiungi un colore di fondo o un bordo"))
        if small.mean() < 0.08:
            issues.append(_issue("bassa", "too_dark", "quasi tutta nera: si confonde con l'interfaccia in tema scuro",
                                 "schiarisci il soggetto o aggiungi una luce colorata (gradiente radiale in screen)"))
    mid = np.asarray(img.resize((320, max(1, round(320 * H / W))), Image.LANCZOS).convert("L"))
    edges = float((cv2.Canny(mid, 80, 160) > 0).mean())
    if edges > 0.17:
        issues.append(_issue("bassa", "cluttered", f"molto dettaglio ({edges:.0%} di bordi): il messaggio rischia di perdersi",
                             "sfoca di più lo sfondo o semplifica gli elementi"))
    n_el = len(texts) + len(_vis_layers(doc, ShapeLayer))
    if n_el > (5 if fam == "thumbnail" else 8):
        issues.append(_issue("bassa", "too_many_elements", f"{n_el} elementi grafici", "tieni solo quelli che guidano l'occhio"))

    hsv = np.asarray(img.resize((160, max(1, round(160 * H / W)))).convert("HSV"), np.float32)
    sat_mask = hsv[..., 1] > 90
    if sat_mask.mean() > 0.05:
        hist, _ = np.histogram(hsv[..., 0][sat_mask], bins=12, range=(0, 256))
        dominant = int((hist / hist.sum() > 0.12).sum())
        if dominant >= 4:
            issues.append(_issue("bassa", "many_hues", f"{dominant} tinte dominanti",
                                 "limita a 2-3 colori: quelli della foto + un accento ripetuto"))

    # l'occhio del grafico: allineamenti, spaziature, margini, scala tipografica, tangenze, equilibrio
    try:
        from . import eye
        have = {(i["code"], i.get("layer")) for i in issues}
        for i in eye.analyze(project, info)["issues"]:
            if (i["code"], i.get("layer")) not in have:
                issues.append(i)
    except Exception as e:  # l'analisi in più non deve mai rompere la critica
        issues.append(_issue("bassa", "eye_error", f"analisi di impaginazione non riuscita: {e}", ""))

    order = {"alta": 0, "media": 1, "bassa": 2}
    issues.sort(key=lambda i: order[i["severity"]])
    from .ops import generated_info
    gen = generated_info(project)
    if gen:  # non è un errore, ma va detto: chi guarda deve saperlo
        issues.append(_issue("bassa", "generated",
                             f"{gen['percent']}% dell'immagine è generato da un modello "
                             f"({', '.join(sorted({g['backend'] for g in gen['layers']}))})",
                             "verifica che sia davvero necessario; resta dichiarato nei metadati dell'export",
                             gen["layers"][0]["id"]))
    score = max(0, 100 - sum(PENALTY[i["severity"]] for i in issues))
    verdict = ("pronta" if score >= 85 else "quasi, correggi i problemi medi" if score >= 65 else "da rivedere")
    return {"profile": pname, "score": score, "verdict": verdict, "issues": issues, "words": words,
            "generated": gen,
            "faces": len(faces), "revision": project.revision}


# ---------------------------------------------------------------- anteprime


def _label_font(size=13):
    try:
        return ImageFont.truetype(str(PACKAGE_ROOT / "fonts" / "Poppins-Bold.ttf"), size)
    except Exception:
        return ImageFont.load_default()


def thumbnail_sheet(project: Project) -> bytes:
    """Copertina YouTube: 360px (home) e 168px (ricerca), su tema chiaro e scuro, con la durata sopra."""
    with project.lock:
        img = R.render(project.doc, project.resolve).to_pil()
    sizes = [360, 168]
    pad = 16
    th = [img.resize((s, round(s * img.height / img.width)), Image.LANCZOS) for s in sizes]
    Wt = pad * 3 + sum(t.width for t in th)
    Ht = (max(t.height for t in th) + pad * 2) * 2
    sheet = Image.new("RGB", (Wt, Ht), "#FFFFFF")
    d = ImageDraw.Draw(sheet)
    d.rectangle([0, Ht // 2, Wt, Ht], fill="#0F0F0F")
    for row in range(2):
        x = pad
        y0 = row * Ht // 2 + pad
        for t in th:
            sheet.paste(t, (x, y0))
            bw, bh = max(22, t.width // 9), max(10, t.height // 9)
            d.rounded_rectangle([x + t.width - bw - 4, y0 + t.height - bh - 4, x + t.width - 4, y0 + t.height - 4],
                                radius=2, fill="#000000")
            x += t.width + pad
    buf = io.BytesIO()
    sheet.save(buf, "PNG")
    return buf.getvalue()


def preview_sheet(project: Project) -> bytes:
    """Come la vedrà il pubblico, secondo il profilo: a sinistra pulita alla dimensione reale (larghezza
    di un telefono), a destra con le zone coperte dall'interfaccia (rosso) e i ritagli (grigio)."""
    pname, prof = doc_profile(project.doc)
    if prof["family"] == "thumbnail":
        return thumbnail_sheet(project)
    with project.lock:
        img = R.render(project.doc, project.resolve).to_pil()
    W, H = img.size
    vw = 390 if prof["family"] != "feed" or prof["view_width"] >= 300 else prof["view_width"]
    vh = round(vw * H / W)
    clean = img.resize((vw, vh), Image.LANCZOS)
    over = clean.convert("RGBA")
    layer = Image.new("RGBA", over.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = _label_font(12)
    k = vw / W
    labels = []
    for soft in (True, False):
        for z, label in PR.zones_px(prof, W, H, soft=soft):
            box = [z[0] * k, z[1] * k, z[2] * k, z[3] * k]
            d.rectangle(box, fill=(120, 120, 120, 120) if soft else (225, 29, 46, 110),
                        outline=(255, 255, 255, 160))
            if (box[2] - box[0]) > 120 and (box[3] - box[1]) > 16:
                labels.append((box, label))
    for box, label in labels:
        d.text((box[0] + max(8, 0.07 * vw), box[1] + 4), label, font=f, fill=(255, 255, 255, 240))
    over = Image.alpha_composite(over, layer).convert("RGB")
    pad, top = 20, 34
    sheet = Image.new("RGB", (vw * 2 + pad * 3, vh + pad + top), "#0F0F0F")
    sheet.paste(clean, (pad, top))
    sheet.paste(over, (vw + pad * 2, top))
    d2 = ImageDraw.Draw(sheet)
    f2 = _label_font(14)
    d2.text((pad, 9), f"{prof['label']} a {vw}px (telefono)", font=f2, fill="#DDDDDD")
    d2.text((vw + pad * 2, 9), "zone coperte / ritagliate", font=f2, fill="#DDDDDD")
    buf = io.BytesIO()
    sheet.save(buf, "PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- formati multipli

FORMATS = {"16:9": "youtube_thumbnail", "1:1": "instagram_square", "4:5": "instagram_post", "9:16": "instagram_story"}


def _is_background(layer, doc: Document, geom) -> bool:
    if isinstance(layer, GradientLayer):
        return True
    if isinstance(layer, ImageLayer) and not layer.mask and geom and geom.visible_box:
        W, H = doc.canvas.width, doc.canvas.height
        return _area(geom.visible_box) > 0.9 * W * H
    if isinstance(layer, ShapeLayer) and geom and geom.visible_box:
        return _area(geom.visible_box) > 0.9 * doc.canvas.width * doc.canvas.height
    return False


def reframe(project: Project, fmt: str) -> Project:
    """Crea un progetto fratello nel formato richiesto (profilo, es. "instagram_story", o rapporto "9:16")
    con un primo adattamento automatico: sfondi ricoprono il nuovo canvas, il soggetto va in basso il più
    grande possibile, i testi in alto nella zona sicura, a capo sulla nuova larghezza. Va rifinito."""
    pname = FORMATS.get(fmt, fmt)
    prof = PR.get(pname)
    W2, H2 = prof["size"]
    ratio = W2 / H2
    src_doc = project.doc
    W, H = src_doc.canvas.width, src_doc.canvas.height
    res = R.render(src_doc, project.resolve)
    dst_path = project.path.with_name(project.path.stem + "_" + pname + ".iae")
    if dst_path.exists():
        shutil.rmtree(dst_path)
    shutil.copytree(project.path / "assets", dst_path / "assets")
    doc = Document.model_validate(src_doc.model_dump())
    doc.canvas.width, doc.canvas.height = W2, H2
    doc.canvas.profile = pname
    zones = PR.zones_px(prof, W2, H2)
    top_ui = max([z[3] for z, _ in zones if z[1] <= 0 and z[0] <= 0 and z[2] >= W2] + [0])
    side_l = max([z[2] for z, _ in zones if z[0] <= 0 and z[1] <= 0 and z[3] >= H2] + [0])
    side_r = W2 - max([W2 - z[0] for z, _ in zones if z[2] >= W2 and z[1] <= 0 and z[3] >= H2] + [0])
    geoms = res.geoms

    drawn = list(doc.drawable())
    bgs = [l for l in drawn if _is_background(l, src_doc, geoms.get(l.id))]
    texts = [l for l in drawn if isinstance(l, TextLayer) and l.visible]
    rest = [l for l in drawn if l not in bgs and l not in texts and l.id in geoms and geoms[l.id].visible_box]

    # gruppo "soggetto" (immagini scontornate, forme, ecc.)
    if rest:
        boxes = [geoms[l.id].visible_box for l in rest]
        sb = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
    else:
        sb = [0, 0, W, H]
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    text_zone = (0.30 if H2 > W2 else 0.24) + top_ui / H2  # parte alta riservata ai testi
    # nei formati più stretti si accetta di tagliare i lati del soggetto pur di tenerlo grande
    overflow = 1.0 if ratio >= 1.5 else 1.3 if ratio >= 0.95 else 1.45 if ratio >= 0.7 else 1.75
    k = min(W2 * overflow / sw, H2 * (1 - text_zone) / sh)
    # il soggetto si appoggia al bordo basso se lo toccava anche prima
    anchor_bottom = sb[3] >= H - 2
    ox = W2 / 2 - (sb[0] + sw / 2) * k
    oy = (H2 - sh * k - sb[1] * k) if anchor_bottom else (H2 * text_zone + (H2 * (1 - text_zone) - sh * k) / 2 - sb[1] * k)
    for l in rest:
        t = l.transform
        t.x, t.y, t.scale = t.x * k + ox, t.y * k + oy, t.scale * k
        for e in l.effects:
            for attr in ("width", "blur", "size", "dx", "dy"):
                if hasattr(e, attr):
                    setattr(e, attr, getattr(e, attr) * k)

    # sfondi: ricoprono il nuovo canvas
    for l in bgs:
        if isinstance(l, GradientLayer):
            l.width = l.height = None
            l.transform.x = l.transform.y = 0
            continue
        g = geoms[l.id]
        cw, ch = g.content_size
        s = max(W2 / cw, H2 / ch) * 1.002
        if isinstance(l, ShapeLayer):
            l.width, l.height, s = W2, H2, 1.0
            cw, ch = W2, H2
        l.transform.scale = s
        l.transform.x = (W2 - cw * s) / 2
        l.transform.y = (H2 - ch * s) / 2

    # testi: impilati in alto, centrati, a capo sulla nuova larghezza
    texts.sort(key=lambda l: geoms[l.id].visible_box[1] if geoms.get(l.id) and geoms[l.id].visible_box else 0)
    y = max(H2 * 0.04, top_ui + H2 * 0.02)
    zone_h = H2 * text_zone - y
    total_h = sum((geoms[l.id].visible_box[3] - geoms[l.id].visible_box[1]) for l in texts if geoms[l.id].visible_box) or 1
    f = (W2 / W) * (1.5 if H2 > W2 else 1.2)
    if total_h * f > zone_h * 0.95:  # impilati non stanno nella zona: riduci
        f = zone_h * 0.95 / total_h
    for l in texts:
        l.size = l.size * f
        l.transform.scale = 1.0
        l.max_width = (side_r - side_l) * 0.9 if (side_r - side_l) < W2 * 0.98 else W2 * 0.88
        l.align = "center"
        for e in l.effects:
            for attr in ("width", "blur", "size", "dx", "dy"):
                if hasattr(e, attr):
                    setattr(e, attr, getattr(e, attr) * f)
        l.transform.x = W2 * 0.06
        l.transform.y = y
        vb = geoms[l.id].visible_box
        y += (vb[3] - vb[1]) * f * 1.1 if vb else l.size

    p2 = Project(dst_path, doc)
    p2.save()
    # rifinitura: centra davvero i testi sui pixel visibili
    from .ops import apply_op
    for l in texts:
        apply_op(p2, "align_layer", {"layer_id": l.id, "horizontal": "center"}, author="reframe")
    return p2


def export_formats(project: Project, formats: list[str], quality: int = 90) -> list[dict]:
    """formats: profili (instagram_story, tiktok, ...) o rapporti (16:9, 1:1, 4:5, 9:16)."""
    from .ops import export
    out = []
    cur = doc_profile(project.doc)[0]
    for fmt in formats:
        pname = FORMATS.get(fmt, fmt)
        PR.get(pname)
        if pname == cur or PR.PROFILES[pname]["size"] == (project.doc.canvas.width, project.doc.canvas.height):
            r = export(project, f"export/{pname}.jpg", quality, max_bytes=2_000_000 if pname == "youtube_thumbnail" else None)
            out.append({"format": pname, "project": str(project.path), **r})
            continue
        p2 = reframe(project, pname)
        r = export(p2, f"export/{pname}.jpg", quality, max_bytes=2_000_000 if pname == "youtube_thumbnail" else None)
        out.append({"format": pname, "project": str(p2.path), **r})
    return out
