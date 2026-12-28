"""Testo, forme, tracciati, gradienti, effetti, mockup e SVG."""
from __future__ import annotations

import math
import os
import shutil
import uuid
from pathlib import Path
from typing import Any, Literal, Optional, Union
import cv2
import numpy as np
from .. import render as R
from ..model import BlendMode, ImageLayer, ShapeLayer, TextLayer, Transform
from ..project import Project

from .core import OpError, _replace_layer, op


@op
def add_text(project: Project, text: str, x: float = 60, y: float = 60, size: float = 120,
             color: str = "#FFFFFF", font: str = "fonts/Anton-Regular.ttf",
             align: Literal["left", "center", "right"] = "left", max_width: Optional[float] = None,
             rotation: float = 0, uppercase: bool = False, line_spacing: float = 1.0,
             effects: Optional[list[dict]] = None, name: str = "",
             highlights: Optional[list[dict]] = None, box: Optional[dict] = None,
             letter_spacing: float = 0, skew: float = 0, gradient: Optional[dict] = None,
             style: Optional[str] = None, accent: Optional[str] = None) -> dict:
    """Aggiunge un livello di testo. x,y = angolo in alto a sinistra. Font inclusi:
    fonts/Anton-Regular.ttf (condensato, stile YouTube), fonts/ArchivoBlack-Regular.ttf, fonts/Poppins-Bold.ttf.

    highlights: parole evidenziate, es. [{"match":"5 EURO","color":"#FF2D2D"}] o con riquadro
      [{"match":"GRATIS","color":"#FFFFFF","background":"#E11D2E"}].
    box: riquadro dietro tutto il testo (etichetta), es. {"color":"#E11D2E"}.
    gradient: {"stops":[[0,"#FFF59D"],[1,"#FFB300"]],"angle":90}.
    style: applica uno stile pronto (vedi `text_styles`); i parametri passati esplicitamente vincono."""
    R.parse_color(color)
    if not project.resolve(font).exists():
        raise FileNotFoundError(f"font non trovato: {font}")
    lid = project.doc.new_id("text")
    data = dict(id=lid, name=name or text[:24], text=text, size=size, color=color, font=font,
                align=align, max_width=max_width, uppercase=uppercase, line_spacing=line_spacing,
                transform=Transform(x=x, y=y, rotation=rotation).model_dump(), effects=effects or [],
                highlights=highlights or [], box=box, letter_spacing=letter_spacing, skew=skew,
                gradient=gradient)
    if style:
        from ..styles import style_patch
        explicit = {k for k, v in _explicit_args(add_text, locals()).items()}
        patch = style_patch(style, accent, data)
        for k, v in patch.items():
            if k not in explicit or k == "highlights":  # le evidenziazioni ricevono i colori dello stile
                data[k] = v
    project.doc.layers.append(TextLayer.model_validate(data))
    return {"layer_id": lid}

@op
def add_shape(project: Project, shape: Literal["rect", "ellipse", "arrow", "circle_outline"],
              x: float = 0, y: float = 0, width: float = 200, height: float = 100,
              fill: Optional[str] = "#FF2D2D", stroke_width: float = 0, stroke_color: Optional[str] = None,
              corner_radius: float = 0, rotation: float = 0, opacity: float = 1.0,
              effects: Optional[list[dict]] = None, name: str = "") -> dict:
    """Aggiunge una forma. circle_outline = cerchio vuoto per evidenziare qualcosa."""
    lid = project.doc.new_id(shape.split("_")[0])
    project.doc.layers.append(ShapeLayer(
        id=lid, name=name or shape, shape=shape, width=width, height=height, fill=fill,
        stroke_width=stroke_width, stroke_color=stroke_color, corner_radius=corner_radius,
        opacity=opacity, transform=Transform(x=x, y=y, rotation=rotation), effects=effects or []))
    return {"layer_id": lid}

@op
def add_path(project: Project, d: str, x: float = 0, y: float = 0, width: Optional[float] = None,
             height: Optional[float] = None, fill: Optional[str] = "#FFFFFF", gradient: Optional[dict] = None,
             stroke_width: float = 0, stroke_color: Optional[str] = None,
             line_cap: Literal["butt", "round", "square"] = "round",
             fill_rule: Literal["nonzero", "evenodd"] = "nonzero", dash: Optional[list[float]] = None,
             clip_to: Optional[str] = None, opacity: float = 1.0,
             blend: BlendMode = "normal",
             effects: Optional[list[dict]] = None, position: Optional[int] = None, name: str = "") -> dict:
    """Tracciato vettoriale libero (strumento penna), sintassi SVG: M x y, L x y, H x, V y, C x1 y1 x2 y2 x y,
    Q x1 y1 x y, A rx ry rot large sweep x y, Z (minuscole = relative). Coordinate locali del livello,
    posizionato con x,y. Per sagome, illustrazioni, loghi, motivi (molte sottoforme nello stesso d).
    clip_to: id di un livello più in basso; questo livello si vede solo dentro la sua forma
    (es. motivo a righe dentro la sagoma di una maglia). fill=None per solo contorno."""
    from ..model import PathLayer
    from ..paths import parse_svg_path
    parse_svg_path(d)  # errore leggibile subito se il percorso non è valido
    if clip_to:
        project.doc.get(clip_to)
    lid = project.doc.new_id("path")
    layer = PathLayer.model_validate(dict(
        id=lid, name=name or "tracciato", d=d, width=width, height=height, fill=fill, gradient=gradient,
        stroke_width=stroke_width, stroke_color=stroke_color, line_cap=line_cap, fill_rule=fill_rule, dash=dash,
        clip_to=clip_to, opacity=opacity, blend=blend, effects=effects or [],
        transform={"x": x, "y": y}))
    if position is None:
        project.doc.layers.append(layer)
    else:
        project.doc.layers.insert(max(0, min(len(project.doc.layers), position)), layer)
    if clip_to and project.doc.index(clip_to) > project.doc.index(lid):
        raise OpError("clip_to deve indicare un livello più in basso")
    return {"layer_id": lid}

def _text_path_d(project: Project, src: dict) -> str:
    from ..textpath import arc_d, text_on_path
    if src.get("circle"):
        c = src["circle"]
        guide = arc_d(c["cx"], c["cy"], c["r"], c.get("side", "top"), c.get("span", 180))
    elif src.get("guide"):
        guide = src["guide"]
    else:
        raise OpError("serve una curva: circle={cx,cy,r,side,span} oppure guide='M ... C ...'")
    font = project.resolve(src.get("font", "fonts/Anton-Regular.ttf"))
    if not font.exists():
        raise OpError(f"font non trovato: {src.get('font')}")
    try:
        return text_on_path(src["text"], guide, str(font), src.get("size", 60), src.get("letter_spacing", 0),
                            src.get("align", "center"), src.get("offset", 0), src.get("baseline", "on"),
                            src.get("uppercase", False))
    except ValueError as e:
        raise OpError(str(e))

@op
def add_text_on_path(project: Project, text: str, circle: Optional[dict] = None, guide: Optional[str] = None,
                     font: str = "fonts/Anton-Regular.ttf", size: float = 60, color: str = "#FFFFFF",
                     letter_spacing: float = 0.05, align: Literal["left", "center", "right"] = "center",
                     offset: float = 0, baseline: Literal["on", "center", "below"] = "on", uppercase: bool = False,
                     stroke_width: float = 0, stroke_color: Optional[str] = None, gradient: Optional[dict] = None,
                     effects: Optional[list[dict]] = None, clip_to: Optional[str] = None, name: str = "") -> dict:
    """Testo che segue una curva (bordo di un distintivo, arco, onda). In pixel del canvas.
    circle: {"cx":600,"cy":560,"r":330,"side":"top"|"bottom","span":160} -> arco sopra o sotto il centro;
      "top": lettere verso l'esterno; "bottom": leggibile da sinistra a destra, testa verso il centro.
    guide: in alternativa, un tracciato SVG qualsiasi (il testo va nel verso del tracciato).
    baseline: "on" lettere appoggiate sulla curva, "center" curva a metà altezza, "below" appese sotto.
    Diventa un tracciato vettoriale (perfetto in PDF/SVG); si modifica con edit_text_on_path."""
    R.parse_color(color)
    src = dict(text=text, circle=circle, guide=guide, font=font, size=size, letter_spacing=letter_spacing,
               align=align, offset=offset, baseline=baseline, uppercase=uppercase)
    d = _text_path_d(project, src)
    from ..model import PathLayer
    lid = project.doc.new_id("textpath")
    project.doc.layers.append(PathLayer.model_validate(dict(
        id=lid, name=name or f"testo curvo: {text[:20]}", d=d, fill=color, gradient=gradient,
        stroke_width=stroke_width, stroke_color=stroke_color, effects=effects or [], clip_to=clip_to,
        source=src)))
    return {"layer_id": lid}

@op
def edit_text_on_path(project: Project, layer_id: str, changes: dict[str, Any]) -> dict:
    """Cambia un testo curvo creato con add_text_on_path: changes può contenere text, circle, guide, font, size,
    letter_spacing, align, offset, baseline, uppercase. Colore ed effetti si cambiano con update_layer (fill)."""
    from ..model import PathLayer
    layer = project.doc.get(layer_id)
    if not isinstance(layer, PathLayer) or not layer.source:
        raise OpError("il livello non è un testo curvo")
    unknown = set(changes) - {"text", "circle", "guide", "font", "size", "letter_spacing", "align", "offset",
                              "baseline", "uppercase"}
    if unknown:
        raise OpError(f"campi sconosciuti: {sorted(unknown)}")
    src = {**layer.source, **changes}
    if "guide" in changes and changes["guide"]:
        src["circle"] = None
    if "circle" in changes and changes["circle"]:
        src["guide"] = None
    layer.d = _text_path_d(project, src)
    layer.source = src
    return {}

@op
def add_mockup(project: Project, kind: Literal["tshirt", "hoodie", "mug", "tote", "cap", "poster", "bottle"],
               x: float = 100, y: float = 100, width: float = 600, color: str = "#F4F1EA", accent: str = "#E8553D",
               shadow: bool = True, volume: bool = True, name: str = "") -> dict:
    """Disegna un prodotto in vista frontale (illustrazione vettoriale, non foto): maglietta, felpa, tazza,
    shopper, cappellino, poster incorniciato, borraccia. color = colore del prodotto, accent = dettagli
    (bordo tazza, visiera, cornice, tappo, lacci). Restituisce l'id della sagoma (base_id) e l'area di stampa:
    poi place_on_mockup(layer_id=grafica, mockup_id=base_id) ci applica sopra un logo o una grafica."""
    from .. import mockups as M
    from ..model import PathLayer
    R.parse_color(color), R.parse_color(accent)
    try:
        parts, area, warp, height = M.build(kind, x, y, width, color, accent)
    except ValueError as e:
        raise OpError(str(e))
    label = name or {"tshirt": "maglietta", "hoodie": "felpa", "mug": "tazza", "tote": "shopper", "cap": "cappellino",
                     "poster": "poster", "bottle": "borraccia"}[kind]
    ids, base_id = [], None
    shadow_fx = {"type": "drop_shadow", "dx": 0, "dy": width * 0.03, "blur": width * 0.05, "color": "#14213D40"}
    for role, d, st in parts:
        lid = project.doc.new_id("mockup")
        is_base = role == "base"
        layer = PathLayer.model_validate(dict(
            id=lid, name=f"{label}: {role}", d=d, fill=st.get("fill"), stroke_width=st.get("stroke", 0),
            stroke_color=st.get("stroke_color"), dash=[v * width / 500 for v in st["dash"]] if st.get("dash") else None,
            line_cap=st.get("cap", "round"),
            effects=[shadow_fx] if shadow and (is_base or role in ("manico", "manici", "visiera")) else [],
            source={"mockup": kind, "print_area": [round(v, 1) for v in area], "warp": warp} if is_base else None))
        project.doc.layers.append(layer)
        ids.append(lid)
        if is_base:
            base_id = lid
            if volume:  # volume: luce a sinistra, ombra a destra, dentro la sagoma
                gid = project.doc.new_id("mockup")
                from ..model import Gradient, GradientLayer
                project.doc.layers.append(GradientLayer(
                    id=gid, name=f"{label}: volume", width=width, height=height, clip_to=lid,
                    transform=Transform(x=x, y=y),
                    gradient=Gradient(kind="linear", angle=0, stops=[(0, "#FFFFFF1F"), (0.45, "#FFFFFF00"),
                                                                     (0.8, "#00000000"), (1, "#00000038")])))
                ids.append(gid)
    return {"layer_ids": ids, "base_id": base_id, "print_area": [round(v, 1) for v in area], "warp": warp}

@op
def place_on_mockup(project: Project, layer_id: str, mockup_id: Optional[str] = None,
                    area: Optional[list[float]] = None, warp: Optional[Literal["flat", "cylinder"]] = None,
                    fit: Literal["contain", "cover", "width"] = "contain", scale: float = 1.0,
                    dx: float = 0, dy: float = 0, ink: Literal["normal", "multiply"] = "normal",
                    hide_original: bool = True, name: str = "") -> dict:
    """Applica una grafica (logo, testo, illustrazione: qualsiasi livello) sull'area di stampa di un mockup
    creato con add_mockup, o su un'area [x,y,w,h] del canvas. warp: "cylinder" per tazze, borracce,
    cappellini (la grafica si curva e scurisce ai lati), "flat" per il resto; default: quello del mockup.
    scale < 1 la rimpicciolisce nell'area, dx/dy la spostano. ink="multiply" fa vedere la trama del prodotto
    sotto (stampa su tessuto chiaro). La grafica resta ritagliata dentro la sagoma del prodotto."""
    from PIL import Image
    from .. import mockups as M
    from ..model import PathLayer
    src_layer = project.doc.get(layer_id)
    clip = None
    if mockup_id:
        base = project.doc.get(mockup_id)
        if not isinstance(base, PathLayer) or not (base.source or {}).get("mockup"):
            raise OpError("mockup_id deve essere il base_id restituito da add_mockup")
        area = area or base.source["print_area"]
        warp = warp or base.source.get("warp", "flat")
        clip = mockup_id
    if not area:
        raise OpError("serve mockup_id oppure area=[x,y,w,h]")
    warp = warp or "flat"
    # pixel della grafica: l'immagine sorgente a piena risoluzione se è una semplice immagine, se no il livello reso
    if isinstance(src_layer, ImageLayer) and not src_layer.effects and not src_layer.mask and not src_layer.crop:
        rgba = np.array(Image.open(project.resolve(src_layer.src)).convert("RGBA"))
    else:
        W, H = project.doc.canvas.width, project.doc.canvas.height
        L, geom = R.render_layer(src_layer, project.resolve, W, H)
        if not geom.visible_box:
            raise OpError("il livello non ha pixel visibili")
        x0, y0, x1, y1 = geom.visible_box
        sub = L[y0:y1, x0:x1]
        a = sub[..., 3:4]
        rgb = np.divide(sub[..., :3], a, out=np.zeros_like(sub[..., :3]), where=a > 1e-6)
        rgba = (np.clip(np.concatenate([rgb, a], -1), 0, 1) * 255 + 0.5).astype(np.uint8)
    ys, xs = np.nonzero(rgba[..., 3] > 8)
    if len(xs) == 0:
        raise OpError("la grafica è vuota")
    rgba = rgba[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    ax, ay, aw, ah = area
    h0, w0 = rgba.shape[:2]
    k = {"contain": min(aw / w0, ah / h0), "cover": max(aw / w0, ah / h0), "width": aw / w0}[fit] * scale
    tw, th = max(1, int(round(w0 * k))), max(1, int(round(h0 * k)))
    img = cv2.resize(rgba, (tw, th), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    if warp == "cylinder":
        # la grafica occupa solo una parte della circonferenza visibile: l'angolo dipende dalla sua larghezza
        frac = min(1.0, tw / aw)
        img = M.cylinder_warp(img, max_angle=max(15.0, 70 * frac), bend=0.05 * frac)
    th, tw = img.shape[:2]
    px, py = ax + (aw - tw) / 2 + dx, ay + (ah - img.shape[0]) / 2 + dy
    rel = f"assets/stampa_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(img).save(project.path / rel)
    lid = project.doc.new_id("print")
    project.doc.layers.append(ImageLayer(id=lid, name=name or f"stampa: {src_layer.name or layer_id}", src=rel,
                                         transform=Transform(x=px, y=py), clip_to=clip,
                                         blend="multiply" if ink == "multiply" else "normal"))
    if hide_original:
        src_layer.visible = False
    return {"layer_id": lid, "box": [round(px, 1), round(py, 1), tw, th]}

def _gen_backend_check(project: Project, backend: Optional[str], confirm_cloud: bool) -> str:
    from .. import generative as GEN
    backend = backend or GEN.default_backend()
    if backend not in GEN.BACKENDS:
        raise OpError(f"motore sconosciuto '{backend}'. Disponibili: {GEN.BACKENDS}")
    if backend in GEN.CLOUD and not GEN.cloud_confirmed(project.path):
        if not confirm_cloud:
            raise OpError(f"il motore '{backend}' è nel cloud: l'immagine (la parte ritagliata) verrà inviata fuori "
                          "dal computer. Chiedi conferma all'utente e ripeti con confirm_cloud=true "
                          "(vale per tutto il progetto), oppure usa un motore locale (comfyui, a1111).")
        GEN.confirm_cloud(project.path)
    return backend

def _add_generated_layer(project: Project, rgba: np.ndarray, x: float, y: float, meta: dict, name: str) -> str:
    from PIL import Image
    rel = f"assets/generato_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(rgba).save(project.path / rel)
    lid = project.doc.new_id("gen")
    project.doc.layers.append(ImageLayer(id=lid, name=name, src=rel, transform=Transform(x=x, y=y), generated=meta))
    return lid

def _figure_depth(project: Project, layer_id: str) -> np.ndarray:
    """Mappa di profondità della figura a misura di canvas (vicino = chiaro). Il manichino la salva quando nasce
    (posizione e scala seguono il livello); per altre figure si ricava una forma tonda dalla sagoma."""
    W, H = project.doc.canvas.width, project.doc.canvas.height
    layer = project.doc.get(layer_id)
    dep_rel = ((layer.meta or {}).get("figure") or {}).get("depth")
    if dep_rel and isinstance(layer, ImageLayer) and project.resolve(dep_rel).exists():
        L, _ = R.render_layer(layer.model_copy(update={"src": dep_rel, "effects": [], "adjustments": []}),
                              project.resolve, W, H)
        return (np.clip(L[..., 0] * L[..., 3], 0, 1) * 255).astype(np.uint8)
    a = (_layer_alpha(project, layer_id) > 0.3).astype(np.uint8)
    d = cv2.distanceTransform(a, cv2.DIST_L2, 5)
    d = np.sqrt(d / max(float(d.max()), 1e-6))
    return np.where(a > 0, 0.25 + 0.75 * d, 0).__mul__(255).astype(np.uint8)

def _generate_in_mask(project: Project, mask: np.ndarray, prompt: str, negative: str, backend: str, strength: float,
                      seed: Optional[int], context: float, feather: float, model, url, workflow, extra: dict,
                      name: str, control: Optional[np.ndarray] = None, control_strength: float = 0.8):
    """Ritaglia attorno alla maschera (con contesto), genera, rimette solo i pixel dentro la maschera."""
    from .. import generative as GEN
    W, H = project.doc.canvas.width, project.doc.canvas.height
    ys, xs = np.nonzero(mask)
    bx0, by0, bx1, by1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    mx, my = int((bx1 - bx0) * context), int((by1 - by0) * context)
    cx0, cy0, cx1, cy1 = max(0, bx0 - mx), max(0, by0 - my), min(W, bx1 + mx), min(H, by1 + my)
    with project.lock:
        canvas = np.array(R.render(project.doc, project.resolve).to_pil())
    crop, cmask = canvas[cy0:cy1, cx0:cx1], mask[cy0:cy1, cx0:cx1]
    # i modelli rendono bene solo vicino alla loro risoluzione nativa (SD 1.5: 512, SDXL: 1024): una zona
    # piccola si ingrandisce prima di generare, altrimenti escono macchie
    native = int(os.environ.get("IAE_GEN_SIZE", "512"))
    up = max(1.0, native / (((cx1 - cx0) * (cy1 - cy0)) ** 0.5))
    gw, gh = GEN._fit64(int((cx1 - cx0) * up), int((cy1 - cy0) * up), max_side=max(1024, native * 2))
    small = cv2.resize(crop, (gw, gh), interpolation=cv2.INTER_AREA if up <= 1 else cv2.INTER_CUBIC)
    smask = cv2.resize(cmask, (gw, gh), interpolation=cv2.INTER_NEAREST)
    kw = {}
    if control is not None:
        kw = {"control": cv2.resize(control[cy0:cy1, cx0:cx1], (gw, gh), interpolation=cv2.INTER_LINEAR),
              "control_strength": control_strength}
    try:
        out, used_seed = GEN.run(backend, small, smask, prompt, seed, negative=negative, strength=strength,
                                 model=model, url=url, workflow=workflow, **kw)
    except GEN.GenError as e:
        raise OpError(str(e))
    out = cv2.resize(out, (cx1 - cx0, cy1 - cy0), interpolation=cv2.INTER_AREA)
    a = cv2.dilate(cmask, np.ones((3, 3), np.uint8))
    if feather > 0:
        a = cv2.GaussianBlur(a, (0, 0), feather / 2)
    rgba = np.dstack([out, a]).astype(np.uint8)
    meta = {"backend": backend, "model": GEN.model_label(backend, model, workflow),
            "prompt": prompt, "negative": negative, "seed": used_seed, "strength": strength, **extra,
            **({"controlnet": GEN.last_controlnet()} if control is not None and GEN.last_controlnet() else {}),
            "date": __import__("time").strftime("%Y-%m-%d %H:%M")}
    lid = _add_generated_layer(project, rgba, cx0, cy0, meta, name)
    return lid, used_seed, (cx0, cy0, cx1, cy1)

@op
def generative_fill(project: Project, prompt: str, region: Union[list[list[float]], list[float]], negative: str = "",
                    backend: Optional[Literal["comfyui", "a1111", "openai", "prova"]] = None,
                    strength: float = 0.9, seed: Optional[int] = None, context: float = 0.6, feather: float = 6,
                    confirm_cloud: bool = False, model: Optional[str] = None, url: Optional[str] = None,
                    workflow: Optional[str] = None, name: str = "") -> dict:
    """ULTIMA RISORSA, solo per ciò che nella foto non esiste (allargare uno sfondo, togliere un oggetto, un
    dettaglio mancante). Genera pixel SOLO dentro `region` (poligono [[x,y],...] in pixel del canvas, o
    rettangolo [x,y,w,h]) su un nuovo livello marcato "generato" (motore, modello, descrizione, seed restano
    nel livello, nella critica e nei metadati dell'export). Il modello vede l'immagine attorno (context =
    margine in proporzione alla zona) per intonarsi.
    backend: comfyui/a1111 (locali: niente esce dal computer), openai (cloud: serve confirm_cloud=true la prima
    volta, dopo averlo chiesto all'utente), prova (nessun modello, per test). Default: IAE_GEN_BACKEND o comfyui."""
    from .. import generative as GEN
    backend = _gen_backend_check(project, backend, confirm_cloud)
    W, H = project.doc.canvas.width, project.doc.canvas.height
    if len(region) == 4 and all(isinstance(v, (int, float)) for v in region):
        x, y, w, h = region
        poly = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    else:
        poly = region
    if len(poly) < 3:
        raise OpError("region: servono almeno 3 punti o un rettangolo [x,y,w,h]")
    mask = np.zeros((H, W), np.uint8)
    cv2.fillPoly(mask, [np.round(np.array(poly, np.float32)).astype(np.int32)], 255)
    if not mask.any():
        raise OpError("la zona è fuori dal canvas")
    extra = {"kind": "riempimento", "region": [[round(float(px), 1), round(float(py), 1)] for px, py in poly]}
    lid, used_seed, (cx0, cy0, cx1, cy1) = _generate_in_mask(
        project, mask, prompt, negative, backend, strength, seed, context, feather, model, url, workflow, extra,
        name or f"generato: {prompt[:28]}")
    return {"layer_id": lid, "backend": backend, "seed": used_seed, "box": [int(cx0), int(cy0), int(cx1 - cx0), int(cy1 - cy0)],
            "area_px": int((mask > 0).sum()), "nota": "livello marcato come generato: dichiarato in critica ed export"}

@op
def generate_image(project: Project, prompt: str, x: float = 0, y: float = 0, width: Optional[int] = None,
                   height: Optional[int] = None, negative: str = "",
                   backend: Optional[Literal["comfyui", "a1111", "openai", "prova"]] = None, seed: Optional[int] = None,
                   confirm_cloud: bool = False, model: Optional[str] = None, url: Optional[str] = None,
                   workflow: Optional[str] = None, name: str = "") -> dict:
    """Crea un'immagine nuova da una descrizione (sfondo, texture, illustrazione) come livello marcato
    "generato". Stesse regole di generative_fill: motori locali o cloud con conferma, tutto dichiarato.
    Preferisci foto vere (import_image) e disegno vettoriale quando bastano."""
    from .. import generative as GEN
    backend = _gen_backend_check(project, backend, confirm_cloud)
    W = int(width or project.doc.canvas.width)
    H = int(height or project.doc.canvas.height)
    gw, gh = GEN._fit64(W, H)
    try:
        out, used_seed = GEN.run(backend, np.zeros((gh, gw, 3), np.uint8), None, prompt, seed, negative=negative,
                                 model=model, url=url, workflow=workflow)
    except GEN.GenError as e:
        raise OpError(str(e))
    out = cv2.resize(out, (W, H), interpolation=cv2.INTER_CUBIC)
    meta = {"backend": backend, "model": GEN.model_label(backend, model, workflow),
            "prompt": prompt, "negative": negative, "seed": used_seed, "kind": "immagine nuova",
            "date": __import__("time").strftime("%Y-%m-%d %H:%M")}
    lid = _add_generated_layer(project, np.dstack([out, np.full((H, W), 255, np.uint8)]), x, y, meta,
                               name or f"generato: {prompt[:28]}")
    return {"layer_id": lid, "backend": backend, "seed": used_seed}

def _layer_alpha(project: Project, layer_id: str) -> np.ndarray:
    W, H = project.doc.canvas.width, project.doc.canvas.height
    layer = project.doc.get(layer_id)
    L, _ = R.render_layer(layer, project.resolve, W, H)
    if layer.clip_to:
        L = R.apply_clip(L, project.doc, layer, project.resolve, W, H)
    return L[..., 3].astype(np.float32)

def _insert_above(project: Project, layer, ref_id: str, above: Optional[str]):
    project.doc.layers.insert(project.doc.index(above or ref_id) + 1, layer)
    if above and project.doc.index(above) < project.doc.index(ref_id):
        raise OpError("above deve essere il livello stesso o uno più in alto")

@op
def set_light(project: Project, angle: Optional[float] = None, elevation: Optional[float] = None,
              color: Optional[str] = None) -> dict:
    """Luce della scena, una per tutto il documento (usata da add_relief, cast_shadow, paint_strokes).
    angle: da dove viene, in gradi (0 destra, 90 alto, 180 sinistra, 135 alto-sinistra);
    elevation: altezza del sole (10-20 tramonto: ombre lunghe; 60-80 mezzogiorno: ombre corte)."""
    li = project.doc.canvas.light
    if angle is not None:
        li.angle = angle % 360
    if elevation is not None:
        li.elevation = max(1.0, min(90.0, elevation))
    if color:
        R.parse_color(color)
        li.color = color
    return {"light": li.model_dump()}

@op
def add_relief(project: Project, layer_id: str, mode: Literal["dome", "rock", "cloud", "flat"] = "dome",
               size: float = 60, strength: float = 0.8, depth: float = 6, roughness: float = 0.5,
               scale: float = 40, ao: float = 0.4, seed: int = 0, above: Optional[str] = None,
               name: str = "") -> dict:
    """Volume e chiaroscuro su una sagoma piatta (tracciato, forma, testo, soggetto scontornato): calcola
    un'altezza (dome: colline, nuvole, chiome, panneggi; rock: rocce e pareti a strati; cloud: sbuffi;
    flat: solo grana), la illumina con la luce della scena (set_light) e aggiunge un livello di luci e ombre
    in sovrapposizione, ritagliato sulla sagoma. size = quanto è arrotondato il bordo (px), depth = quanto è
    pronunciato il rilievo, roughness/scale = irregolarità e sua grandezza, ao = incavi più scuri.
    above: id di un livello più in alto dopo cui inserirlo (per stare sopra i dettagli disegnati sulla sagoma);
    resta comunque ritagliato sulla sagoma di layer_id."""
    from .. import light as LG
    from PIL import Image
    a = _layer_alpha(project, layer_id)
    if a.max() <= 0:
        raise OpError("il livello non ha pixel visibili")
    hgt = LG.height_map(a, mode, size, roughness, scale, seed)
    v = LG.shade_height(hgt, project.doc.canvas.light, depth, ao)
    v = 0.5 + (v - 0.5) * strength
    g = (np.clip(v, 0, 1) * 255).astype(np.uint8)
    ys, xs = np.nonzero(a > 0.01)
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    rgba = np.dstack([g, g, g, (a * 255).astype(np.uint8)])[y0:y1, x0:x1]
    rel = f"assets/rilievo_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(rgba).save(project.path / rel)
    lid = project.doc.new_id("relief")
    _insert_above(project, ImageLayer(id=lid, name=name or f"rilievo: {project.doc.get(layer_id).name or layer_id}",
                                      src=rel, transform=Transform(x=float(x0), y=float(y0)), blend="overlay",
                                      clip_to=layer_id), layer_id, above)
    return {"layer_id": lid}

@op
def cast_shadow(project: Project, layer_id: str, mode: Literal["ground", "wall"] = "ground", length: float = 1.0,
                squash: float = 0.35, softness: float = 4, opacity: float = 0.55, color: str = "#1E1208",
                base_y: Optional[float] = None, onto: Optional[str] = None, name: str = "") -> dict:
    """Ombra portata di un livello, coerente con la luce della scena. ground: proiettata a terra dalla base
    dell'oggetto (lunga col sole basso; squash = quanto è schiacciata dalla prospettiva); wall: su un fondo
    vicino, spostata di `length` px. onto: id di una superficie su cui l'ombra deve restare (es. la rocca),
    altrimenti cade ovunque. L'ombra va sotto l'oggetto, in moltiplica."""
    from .. import light as LG
    from PIL import Image
    R.parse_color(color)
    a = _layer_alpha(project, layer_id)
    if a.max() <= 0:
        raise OpError("il livello non ha pixel visibili")
    li = project.doc.canvas.light
    sh = (LG.ground_shadow(a, li, length, squash, softness, base_y) if mode == "ground"
          else LG.drop_shadow_light(a, li, length, softness))
    sh = np.clip(sh - a * 0.0, 0, 1)
    if not (sh > 0.01).any():
        raise OpError("l'ombra cade fuori dal canvas")
    r, g, b, _ = R.parse_color(color)
    ys, xs = np.nonzero(sh > 0.005)
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    rgb = np.array([r, g, b]) * 255
    rgba = np.dstack([np.full(sh.shape + (3,), rgb, np.uint8), (sh * 255).astype(np.uint8)])[y0:y1, x0:x1]
    rel = f"assets/ombra_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(rgba).save(project.path / rel)
    lid = project.doc.new_id("shadow")
    layer = ImageLayer(id=lid, name=name or f"ombra: {project.doc.get(layer_id).name or layer_id}", src=rel,
                       transform=Transform(x=float(x0), y=float(y0)), blend="multiply", opacity=opacity,
                       clip_to=onto)
    project.doc.layers.insert(project.doc.index(layer_id), layer)  # sotto l'oggetto
    if onto and project.doc.index(onto) > project.doc.index(lid):
        raise OpError("onto deve essere un livello più in basso dell'oggetto")
    return {"layer_id": lid}

@op
def paint_strokes(project: Project, brushes: list[float] = [32, 16, 8, 4], threshold: float = 0.08,
                  curvature: float = 0.7, max_length: int = 16, focus: Optional[list[list[float]]] = None,
                  margin: float = 0.35, jitter: float = 0.03, impasto: float = 0.35, bristles: float = 0.5,
                  flow_angle: Optional[float] = None, flow_weight: float = 0.0, seed: int = 7,
                  below_layer: Optional[str] = None, opacity: float = 1.0, refine: int = 0, relax: int = 0,
                  name: str = "") -> dict:
    """Ridipinge il lavoro sottostante a pennellate, come un pittore: pennelli dal più grande al più piccolo
    (brushes, px), e i piccoli solo dove il dipinto si discosta ancora dal modello (threshold: più alta = più
    sommario). Le pennellate sono curve e seguono le forme (curvature 0 = dritte, 1 = seguono tutto) fino a
    max_length tratti. focus: punti focali [[x,y,raggio],...]: lì dettaglio pieno, sui margini pennellata larga
    e sommaria (margin = importanza dei margini, 0.2 molto sommario, 1 uniforme). impasto e bristles: spessore e
    setole illuminati dalla luce della scena (set_light). flow_angle/flow_weight: direzione d'insieme imposta
    (es. 0 con peso 0.4 per un cielo a pennellate orizzontali). Colori tutti dall'immagine, niente generazione.
    below_layer: primo livello da escludere (es. cornice); il dipinto va sotto di lui.
    refine: pennellate in più proposte dove il dipinto si discosta ancora dal modello, ognuna tenuta solo se lo
    avvicina (colore = media del modello sotto la pennellata): più fedele senza perdere il gesto. 20000-60000
    per un quadro; il risultato riporta l'errore medio prima e dopo.
    relax: quante pennellate già stese riprovare (colore e posizione) ricomponendo la zona: corregge senza
    aggiungere pennellate, quindi conserva il gesto e l'impasto. Si può combinare con refine."""
    from PIL import Image
    from .. import brush
    if not brushes or min(brushes) < 1 or max(brushes) > 200:
        raise OpError("brushes: misure tra 1 e 200 px, es. [32, 16, 8, 4]")
    with project.lock:
        res = R.render(project.doc, project.resolve, stop_before=below_layer)
    src = np.asarray(res.to_pil()).astype(np.float32) / 255.0
    stats = {}
    out, counts = brush.paint(src, tuple(brushes), threshold, curvature, max_length, focus=focus, margin=margin,
                              jitter=jitter, impasto=impasto, bristles=bristles, light=project.doc.canvas.light,
                              seed=seed, flow_angle=flow_angle, flow_weight=flow_weight, refine=refine, relax=relax,
                              stats=stats)
    rel = f"assets/pennellate_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(out).save(project.path / rel)
    lid = project.doc.new_id("paint")
    layer = ImageLayer(id=lid, name=name or "dipinto a pennellate", src=rel, opacity=opacity)
    if below_layer:
        project.doc.layers.insert(project.doc.index(below_layer), layer)
    else:
        project.doc.layers.append(layer)
    keys = [str(b) for b in sorted(brushes, reverse=True)] + (["ottimizzate"] if refine > 0 else [])
    return {"layer_id": lid, "strokes": dict(zip(keys, counts)),
            "errore_medio": {k: round(v * 255, 2) for k, v in stats.items() if k.startswith("errore")},
            **({"rilassate": stats["rilassate"]} if "rilassate" in stats else {})}

@op
def add_figure(project: Project, x: float, y: float, height: float,
               pose: Union[Literal["in_piedi", "contrapposto", "indica", "braccia_alzate", "seduto", "cammina"],
                           dict] = "in_piedi",
               yaw: float = 0, tilt: float = 0,
               material: Literal["marmo", "legno", "argilla", "bronzo", "dipinto"] = "marmo",
               skin: Optional[str] = None, hair: Optional[str] = "#3B2A1E", robe: Optional[dict] = None,
               pose_from_photo: Optional[str] = None, person: int = 0, mirror: bool = False, name: str = "") -> dict:
    """Figura umana da manichino 3D (come i gessi e i manichini dei pittori): proporzioni canoniche, posa
    pronta o presa da una foto (pose_from_photo = percorso; usa il rilevatore di posa), girata di `yaw` gradi
    (0 di fronte, 90 di profilo) e inclinata nel piano di `tilt` gradi (90 = distesa), illuminata con la luce della scena. x,y = punto tra i piedi in pixel del
    canvas; height = altezza della figura in px. material: marmo, legno, argilla, bronzo, oppure "dipinto"
    (pelle `skin`, capelli `hair`). robe: veste con pieghe vere, es. {"color":"#E9E1CF","length":"lunga"|"corta",
    "folds":13,"fullness":1.0,"sleeves":"#8A6A3A"} (sleeves = maniche lunghe di quel colore). pose può anche essere un dizionario articolazione -> [x,y,z] in unità di altezza.
    Base per figure_from_reference e refine_figure. Nessun pixel generato."""
    from PIL import Image
    from .. import figure as F, vision
    if pose_from_photo:
        path = Path(pose_from_photo).expanduser()
        if not path.is_absolute():
            path = project.resolve(pose_from_photo)
        poses = vision.detect_poses(path)
        if len(poses) <= person:
            raise OpError("nessuna persona riconosciuta nella foto")
        try:
            joints = F.pose_from_keypoints(poses[person]["keypoints"])
        except ValueError as e:
            raise OpError(str(e))
        pname = f"da foto: {Path(pose_from_photo).name}"
    elif isinstance(pose, dict):
        joints = {k: np.array(F.BASE[k], np.float32) for k in F.BASE}
        for k, v in pose.items():
            if k not in F.BASE:
                raise OpError(f"articolazione sconosciuta '{k}'. Disponibili: {sorted(F.BASE)}")
            joints[k] = np.array(v, np.float32)
        pname = "personalizzata"
    else:
        joints = F.POSES[pose]()
        pname = pose
    if mirror:
        joints = {(k.replace("_sx", "_TMP").replace("_dx", "_sx").replace("_TMP", "_dx")): np.array([-v[0], v[1], v[2]], np.float32)
                  for k, v in joints.items()}
    joints = F.rotate(joints, yaw)
    if tilt:
        joints = F.tilt(joints, tilt)
    for c in (skin, hair, (robe or {}).get("color")):
        if c:
            R.parse_color(c)
    try:
        dep = {}
        rgba, kp, (fx, fy) = F.render(joints, height, material, project.doc.canvas.light, skin, hair, robe,
                                      depth_out=dep)
    except ValueError as e:
        raise OpError(str(e))
    tag = uuid.uuid4().hex[:8]
    rel = f"assets/figura_{tag}.png"
    Image.fromarray(rgba).save(project.path / rel)
    rel_depth = f"assets/figura_{tag}_profondita.png"
    Image.fromarray(dep["depth"]).save(project.path / rel_depth)
    lid = project.doc.new_id("figure")
    ox, oy = x - fx, y - fy
    meta = {"figure": {"pose": pname, "yaw": yaw, "material": material, "height": height, "robe": robe,
                       "depth": rel_depth,
                       "joints": {k: [round(float(c), 4) for c in v] for k, v in joints.items()},
                       "keypoints": {k: [round(float(ox + px), 1), round(float(oy + py), 1)] for k, (px, py) in kp.items()}}}
    project.doc.layers.append(ImageLayer(id=lid, name=name or f"figura ({pname}, {material})", src=rel,
                                         transform=Transform(x=float(ox), y=float(oy)), meta=meta))
    return {"layer_id": lid, "keypoints": meta["figure"]["keypoints"]}

FIG_PAIRS = [("spalla_sx", "spalla_sx"), ("spalla_dx", "spalla_dx"), ("gomito_sx", "gomito_sx"),
             ("gomito_dx", "gomito_dx"), ("polso_sx", "polso_sx"), ("polso_dx", "polso_dx"),
             ("anca_sx", "anca_sx"), ("anca_dx", "anca_dx"), ("ginocchio_sx", "ginocchio_sx"),
             ("ginocchio_dx", "ginocchio_dx"), ("caviglia_sx", "caviglia_sx"), ("caviglia_dx", "caviglia_dx"),
             ("punta_sx", "punta_sx"), ("punta_dx", "punta_dx"), ("naso", "testa")]

@op
def figure_from_reference(project: Project, figure_id: str, reference: str, person: int = 0,
                          relight: float = 0.5, min_score: float = 0.5, hide_mannequin: bool = True,
                          reference_keypoints: Optional[dict[str, list[float]]] = None, name: str = "") -> dict:
    """Veste il manichino (add_figure) con una figura vera presa da un riferimento: statua, dipinto o foto
    (per i quadri: opere di pubblico dominio, es. pre-1929). La figura del riferimento viene scontornata
    (o usa la trasparenza del PNG), la sua posa rilevata e deformata sui punti del manichino (spline
    thin-plate), poi riluminata con le ombre del manichino (relight 0-1) così segue la luce della scena.
    Servono almeno 5 articolazioni riconosciute nel riferimento. Su statue e dipinti il rilevatore può
    sbagliare: reference_keypoints = {"spalla_sx":[x,y], ...} (pixel del riferimento, sx/dx della figura)
    li indica a mano e salta il rilevamento."""
    from PIL import Image
    from .. import vision
    fig = project.doc.get(figure_id)
    fmeta = (getattr(fig, "meta", None) or {}).get("figure")
    if not fmeta:
        raise OpError("figure_id deve essere una figura creata con add_figure")
    path = Path(reference).expanduser()
    if not path.is_absolute():
        path = project.resolve(reference)
    if not path.exists():
        raise OpError(f"riferimento non trovato: {reference}")
    if reference_keypoints:
        rkp = {k: [float(v[0]), float(v[1]), 1.0] for k, v in reference_keypoints.items()}
    else:
        poses = vision.detect_poses(path)
        if len(poses) <= person:
            raise OpError("nel riferimento non riconosco una figura umana: indica i punti con reference_keypoints")
        rkp = poses[person]["keypoints"]
    ref = np.array(Image.open(path).convert("RGBA"))
    if ref[..., 3].min() == 255:  # niente trasparenza: scontorno
        rel_src = f"assets/{path.name}"
        if not (project.path / rel_src).exists():
            shutil.copy(path, project.path / rel_src)
        from ..vision import segment_subject
        mrel = segment_subject(project, rel_src)
        ref[..., 3] = np.array(Image.open(project.path / mrel).convert("L"))
    target = fmeta["keypoints"]
    src_pts, dst_pts, used = [], [], []
    for rk, tk in FIG_PAIRS:
        if rk in rkp and tk in target and rkp[rk][2] >= min_score:
            src_pts.append(rkp[rk][:2])
            dst_pts.append(target[tk])
            used.append(tk)
    if len(src_pts) < 5:
        raise OpError(f"troppe poche articolazioni riconosciute nel riferimento ({len(src_pts)}): servono almeno 5")
    # area di lavoro: attorno al manichino, con margine
    W, H = project.doc.canvas.width, project.doc.canvas.height
    fb = R.render_layer(fig, project.resolve, W, H)[1].visible_box
    tx = np.array(dst_pts)
    x0 = int(max(0, min(fb[0], tx[:, 0].min()) - 0.15 * fmeta["height"]))
    y0 = int(max(0, min(fb[1], tx[:, 1].min()) - 0.15 * fmeta["height"]))
    x1 = int(min(W, max(fb[2], tx[:, 0].max()) + 0.15 * fmeta["height"]))
    y1 = int(min(H, max(fb[3], tx[:, 1].max()) + 0.1 * fmeta["height"]))
    warped, missing = _warp_figure_parts(ref, rkp, target, min_score, (x0, y0, x1, y1))
    if relight > 0:  # le ombre del manichino (luce della scena) sopra i colori del riferimento
        L, _ = R.render_layer(fig, project.resolve, W, H)
        sub = L[y0:y1, x0:x1]
        a = sub[..., 3:4]
        lum = np.divide(sub[..., :3], a, out=np.zeros_like(sub[..., :3]), where=a > 1e-6).mean(-1)
        lum = cv2.GaussianBlur(lum, (0, 0), 2)
        ref_lum = warped[..., :3].astype(np.float32).mean(-1) / 255
        has = (a[..., 0] > 0.5) & (warped[..., 3] > 0)
        if has.any():
            gain = (lum + 0.15) / (ref_lum + 0.15)
            gain = np.where(has, gain / np.median(gain[has]), 1.0)
            gain = cv2.GaussianBlur(gain.astype(np.float32), (0, 0), 3)
            k = 1 + relight * (np.clip(gain, 0.4, 1.8) - 1)
            warped[..., :3] = np.clip(warped[..., :3] * k[..., None], 0, 255).astype(np.uint8)
    rel = f"assets/figura_rif_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(warped).save(project.path / rel)
    lid = project.doc.new_id("figure")
    project.doc.layers.insert(project.doc.index(figure_id) + 1, ImageLayer(
        id=lid, name=name or f"figura da {path.name}", src=rel, transform=Transform(x=float(x0), y=float(y0)),
        meta={"figure_ref": {"reference": str(path.name), "figure": figure_id, "joints_used": used}}))
    if hide_mannequin and not missing:
        fig.visible = False
    return {"layer_id": lid, "joints_used": used, "parti_mancanti": missing,
            **({"nota": "il manichino resta visibile sotto le parti che il riferimento non mostra"} if missing else {})}

FIG_PARTS = [  # (nome, articolazioni del segmento) in ordine di disegno: dietro -> davanti
    ("coscia_dx", "anca_dx", "ginocchio_dx"), ("coscia_sx", "anca_sx", "ginocchio_sx"),
    ("gamba_dx", "ginocchio_dx", "caviglia_dx"), ("gamba_sx", "ginocchio_sx", "caviglia_sx"),
    ("piede_dx", "caviglia_dx", "punta_dx"), ("piede_sx", "caviglia_sx", "punta_sx"),
    ("busto", None, None), ("testa", "collo", "testa"),
    ("braccio_dx", "spalla_dx", "gomito_dx"), ("braccio_sx", "spalla_sx", "gomito_sx"),
    ("avambraccio_dx", "gomito_dx", "polso_dx"), ("avambraccio_sx", "gomito_sx", "polso_sx"),
]

def _seg_dist(px, py, a, b):
    ab = b - a
    t = np.clip(((px - a[0]) * ab[0] + (py - a[1]) * ab[1]) / (ab @ ab + 1e-6), 0, 1)
    return np.hypot(px - (a[0] + t * ab[0]), py - (a[1] + t * ab[1]))

def _warp_figure_parts(ref: np.ndarray, rkp: dict, target: dict, min_score: float, box):
    """Deformazione a pezzi, come un manichino snodato: ogni osso del riferimento va sul suo osso nel
    manichino con una similitudine (rotazione, scala, spostamento); il busto con un'affine sulle 4 articolazioni.
    Ogni pixel del riferimento appartiene all'osso più vicino. Una spline unica deformerebbe tutto il corpo."""
    x0, y0, x1, y1 = box
    ow, oh = x1 - x0, y1 - y0
    R_ = {k: np.array(v[:2], np.float32) for k, v in rkp.items() if v[2] >= min_score}
    T = {k: np.array(v, np.float32) - np.float32([x0, y0]) for k, v in target.items()}
    if "naso" in R_:
        R_["testa"] = R_["naso"]
    if "spalla_sx" in R_ and "spalla_dx" in R_:
        R_["collo"] = (R_["spalla_sx"] + R_["spalla_dx"]) / 2
    hh, ww = ref.shape[:2]
    yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
    alpha = ref[..., 3] > 10
    # appartenenza dei pixel del riferimento agli ossi
    segs, dists = [], []
    for name, a, b in FIG_PARTS:
        if name == "busto":
            ks = ["spalla_sx", "spalla_dx", "anca_sx", "anca_dx"]
            if all(k in R_ for k in ks):
                poly = np.array([R_[k] for k in ("spalla_sx", "spalla_dx", "anca_dx", "anca_sx")], np.int32)
                m = np.zeros((hh, ww), np.uint8)
                cv2.fillPoly(m, [poly], 1)
                d = np.where(m > 0, 0, cv2.distanceTransform(1 - m, cv2.DIST_L2, 3)).astype(np.float32)
                segs.append(name); dists.append(d)
            continue
        if a in R_ and b in R_:
            segs.append(name); dists.append(_seg_dist(xx, yy, R_[a], R_[b]))
    missing = [n for n, a, b in FIG_PARTS if n not in segs]
    if not segs:
        raise OpError("nessuna parte del corpo riconosciuta nel riferimento")
    owner = np.argmin(np.stack(dists), 0)
    out = np.zeros((oh, ow, 4), np.uint8)
    for i, name in enumerate(segs):
        part = ref.copy()
        part[..., 3] = np.where((owner == i) & alpha, ref[..., 3], 0)
        # un po' di sovrapposizione alle giunture: niente fessure
        grow = cv2.dilate((owner == i).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        part[..., 3] = np.where(grow & alpha, ref[..., 3], 0)
        if name == "busto":
            ks = ["spalla_sx", "spalla_dx", "anca_sx", "anca_dx"]
            if not all(k in T for k in ks):
                continue
            M, _ = cv2.estimateAffine2D(np.float32([R_[k] for k in ks]), np.float32([T[k] for k in ks]))
        else:
            a, b = next((a, b) for n, a, b in FIG_PARTS if n == name)
            if a not in T or b not in T:
                continue
            ra, rb, ta, tb = R_[a], R_[b], T[a], T[b]
            vr, vt = rb - ra, tb - ta
            s = float(np.linalg.norm(vt) / (np.linalg.norm(vr) + 1e-6))
            ang = math.atan2(vt[1], vt[0]) - math.atan2(vr[1], vr[0])
            c, sn = s * math.cos(ang), s * math.sin(ang)
            M = np.float32([[c, -sn, 0], [sn, c, 0]])
            M[:, 2] = ta - M[:, :2] @ ra
        if M is None:
            continue
        w = cv2.warpAffine(part, M, (ow, oh), flags=cv2.INTER_CUBIC, borderValue=0)
        a_ = w[..., 3:4].astype(np.float32) / 255
        out[..., :3] = (w[..., :3] * a_ + out[..., :3] * (1 - a_)).astype(np.uint8)
        out[..., 3] = np.maximum(out[..., 3], w[..., 3])
    return out, missing

@op
def refine_figure(project: Project, layer_id: str, prompt: str, strength: float = 0.45, negative: str = "",
                  backend: Optional[Literal["comfyui", "a1111", "openai", "prova"]] = None, seed: Optional[int] = None,
                  confirm_cloud: bool = False, model: Optional[str] = None, url: Optional[str] = None,
                  workflow: Optional[str] = None, grow: float = 6, guide: bool = True,
                  guide_strength: float = 0.8, name: str = "") -> dict:
    """Rifinitura generativa OPZIONALE di una figura (manichino o figura da riferimento): il modello parte dalla
    figura com'è (posa, proporzioni, luce restano) e la ridipinge solo dentro la sua sagoma (allargata di
    `grow` px), con forza `strength` (0.3 ritocco leggero, 0.6 forte; 1 = rifà da zero). Es. prompt:
    "neoclassical oil painting, ancient greek philosopher in white chiton, soft warm light".
    guide: se ComfyUI ha un ControlNet di profondità ("depth" nel nome) la posa è tenuta dalla profondità
    del manichino, così si può alzare strength (0.7-0.9) senza che il modello cambi posa o proporzioni;
    guide_strength = quanto conta (0.5-1). Senza ControlNet si comporta come prima.
    Il risultato è un livello marcato "generato" sopra la figura (motore, seed, forza, figura di partenza);
    il cloud richiede confirm_cloud come generative_fill."""
    backend = _gen_backend_check(project, backend, confirm_cloud)
    a = _layer_alpha(project, layer_id)
    if a.max() <= 0:
        raise OpError("il livello non ha pixel visibili")
    mask = (a > 0.3).astype(np.uint8) * 255
    if grow > 0:
        k = int(grow) * 2 + 1
        mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    lid, used_seed, box = _generate_in_mask(
        project, mask, prompt, negative, backend, max(0.05, min(1.0, strength)), seed, 0.35, 3, model, url,
        workflow or None, {"kind": "rifinitura figura", "based_on": layer_id},
        name or f"generato: figura ({prompt[:20]})",
        control=_figure_depth(project, layer_id) if guide else None, control_strength=guide_strength)
    gen_layer = project.doc.get(lid)  # subito sopra la figura, non in cima alla pila
    project.doc.layers.remove(gen_layer)
    project.doc.layers.insert(project.doc.index(layer_id) + 1, gen_layer)
    return {"layer_id": lid, "backend": backend, "seed": used_seed,
            "guida_posa": project.doc.get(lid).generated.get("controlnet") if guide else None}

def _derive_image(project: Project, layer_id: str, fn, suffix: str, name: str = "", hide_original: bool = True,
                  keep_alpha: bool = True) -> str:
    """Nuovo livello immagine ricavato dai pixel di uno esistente (stessa posizione); l'originale resta, nascosto."""
    from PIL import Image
    src = project.doc.get(layer_id)
    if not isinstance(src, ImageLayer):
        raise OpError("serve un livello immagine (per un collage usa prima merge_visible)")
    im = Image.open(project.resolve(src.src))
    rgba = np.array(im.convert("RGBA"))
    out = fn(rgba[..., :3].copy())
    if out.shape[:2] != rgba.shape[:2]:
        a = cv2.resize(rgba[..., 3], (out.shape[1], out.shape[0]), interpolation=cv2.INTER_LINEAR)
    else:
        a = rgba[..., 3]
    res = np.dstack([out, a]) if keep_alpha else out
    rel = f"assets/{Path(src.src).stem}_{suffix}_{uuid.uuid4().hex[:6]}.png"
    Image.fromarray(res).save(project.path / rel)
    data = src.model_dump()
    lid = project.doc.new_id("img")
    data.update(id=lid, src=rel, name=name or f"{src.name or layer_id} ({suffix})", generated=None, meta=None,
                visible=True)
    from pydantic import TypeAdapter
    from ..model import Layer
    project.doc.layers.insert(project.doc.index(layer_id) + 1, TypeAdapter(Layer).validate_python(data))
    if hide_original:
        src.visible = False
    return lid

@op
def merge_visible(project: Project, name: str = "unione") -> dict:
    """Unisce tutto ciò che si vede in un nuovo livello immagine in cima (gli altri restano, nascosti), per
    applicare filtri foto o artistici a un collage."""
    from PIL import Image
    with project.lock:
        im = R.render(project.doc, project.resolve).to_pil(background_opaque=False)
    rel = f"assets/unione_{uuid.uuid4().hex[:6]}.png"
    im.save(project.path / rel)
    for l in project.doc.layers:
        l.visible = False
    lid = project.doc.new_id("img")
    project.doc.layers.append(ImageLayer(id=lid, name=name, src=rel))
    return {"layer_id": lid}

@op
def correct_perspective(project: Project, layer_id: str, strength: float = 0.9, level: bool = False,
                        vanishing_point: Optional[list[float]] = None) -> dict:
    """Raddrizza le verticali che convergono (edifici fotografati dal basso o dall'alto), come lo strumento
    "verticali" di Lightroom: trova gli spigoli verticali, il loro punto di fuga e corregge la prospettiva.
    strength 0.7-0.9 sembra naturale, 1 = verticali parallele. Se le verticali concordi sono poche non tocca
    nulla (lo dice). level=true raddrizza anche un orizzonte storto. vanishing_point: [x,y] in pixel della
    foto per indicarlo a mano."""
    from .. import photo
    info = {}

    def fn(rgb):
        out, vp = photo.correct_verticals(rgb, strength, np.array(vanishing_point) if vanishing_point else None)
        info["vp"] = vp
        if level:
            out, a = photo.level_horizon(out)
            info["horizon_deg"] = round(a, 2)
        return out
    lid = _derive_image(project, layer_id, fn, "prospettiva", hide_original=True)
    if info.get("vp") is None and not info.get("horizon_deg"):
        project.doc.layers.remove(project.doc.get(lid))
        project.doc.get(layer_id).visible = True
        return {"layer_id": layer_id, "changed": False,
                "nota": "verticali già dritte o poco riconoscibili: nessuna correzione (indica vanishing_point a mano)"}
    return {"layer_id": lid, "changed": True, "vanishing_point": [round(v) for v in info["vp"]] if info.get("vp") else None,
            **({"horizon_deg": info["horizon_deg"]} if "horizon_deg" in info else {})}

@op
def enhance_photo(project: Project, layer_id: str, denoise: float = 0.0, shadows: float = 0.3,
                  highlights: float = 0.2, local_contrast: float = 0.4, vibrance: float = 0.25, warmth: float = 0.0,
                  white_balance: float = 0.0, sharpen: float = 0.3, dehaze: float = 0.0) -> dict:
    """Miglioramento fotografico classico in un passaggio (valori 0-1): rumore (denoise, utile di notte),
    bilanciamento del bianco, ombre su e luci giù, contrasto locale, foschia, vividezza (più colore dove ce
    n'è poco), calore, nitidezza. Nuovo livello sopra l'originale (che resta, nascosto)."""
    from .. import photo
    lid = _derive_image(project, layer_id, lambda rgb: photo.enhance(
        rgb, denoise, shadows, highlights, local_contrast, vibrance, warmth, white_balance, sharpen, dehaze), "migliorata")
    return {"layer_id": lid}

@op
def gradient_map(project: Project, layer_id: str, colors: list[str], levels: Optional[int] = None,
                 contrast: float = 1.0, edges: float = 0.0, edge_color: str = "#111111", smooth: float = 1.5,
                 hide_original: bool = True) -> dict:
    """Ricolora una foto con una scala di colori dalla luminosità (scuro -> colors[0], chiaro -> ultimo), come
    la mappa sfumatura di Photoshop: duotoni, tritoni, look da poster. levels = gradini netti (serigrafia,
    4-6 tipico), edges = contorni a inchiostro (0-1), smooth = zone più piatte."""
    from .. import photo
    for c in colors + [edge_color]:
        R.parse_color(c)
    if len(colors) < 2:
        raise OpError("servono almeno 2 colori")
    lid = _derive_image(project, layer_id, lambda rgb: photo.gradient_map(rgb, colors, levels, contrast, edges,
                                                                            edge_color, smooth),
                        "mappa", hide_original=hide_original)
    return {"layer_id": lid}

@op
def engrave(project: Project, layer_id: str, spacing: float = 7, angle: float = 35, cross: float = 0.45,
            ink: str = "#1C1712", paper: str = "#EFE6D2", follow: float = 0.6, contrast: float = 1.15) -> dict:
    """Trasforma una foto in incisione (bulino/acquaforte): linee parallele più spesse negli scuri, tratteggio
    incrociato nelle ombre profonde (cross = da che scuro parte), linee che ondulano seguendo le forme
    (follow). spacing = distanza tra le linee in px."""
    from .. import photo
    R.parse_color(ink), R.parse_color(paper)
    lid = _derive_image(project, layer_id, lambda rgb: photo.engrave(rgb, spacing, angle, cross, ink, paper, follow,
                                                                      contrast), "incisione")
    return {"layer_id": lid}

@op
def halftone(project: Project, layer_id: str, cell: float = 8, angle: float = 45, ink: str = "#1A1A1A",
             paper: Optional[str] = None, strength: float = 1.0) -> dict:
    """Retino a punti da stampa tipografica (fumetti, manifesti): punti più grandi negli scuri. paper =
    colore della carta (None = i punti si stampano sopra la foto)."""
    from .. import photo
    lid = _derive_image(project, layer_id, lambda rgb: photo.halftone(rgb, cell, angle, ink, paper, strength), "retino")
    return {"layer_id": lid}

@op
def import_svg(project: Project, path: Optional[str] = None, svg: Optional[str] = None, x: float = 0, y: float = 0,
               width: Optional[float] = None, height: Optional[float] = None, prefix: str = "") -> dict:
    """Importa un SVG (file `path` o testo `svg`) come livelli nativi modificabili: ogni forma diventa un
    tracciato (con riempimento, contorno, gradiente, trasparenza), ogni testo un livello di testo. width/height:
    dimensione a cui portarlo (proporzioni mantenute), x,y: posizione nel canvas. Utile per loghi e icone
    esistenti e per disegni scritti in SVG da un modello (che così si rifiniscono con gli strumenti
    dell'engine). Filtri, maschere, pattern e immagini incorporate vengono ignorati e segnalati."""
    from .. import svgimport
    from pydantic import TypeAdapter
    from ..model import Layer
    if not path and not svg:
        raise OpError("serve path oppure svg")
    if path:
        f = Path(path).expanduser()
        if not f.is_absolute():
            f = project.resolve(path)
        if not f.exists():
            raise OpError(f"file non trovato: {path}")
        svg = f.read_text(encoding="utf-8")
    fonts = {"regular": "fonts/Poppins-Bold.ttf", "bold": "fonts/ArchivoBlack-Regular.ttf",
             "anton": "fonts/Anton-Regular.ttf", "impact": "fonts/Anton-Regular.ttf",
             "condensed": "fonts/Anton-Regular.ttf", "archivo": "fonts/ArchivoBlack-Regular.ttf",
             "poppins": "fonts/Poppins-Bold.ttf"}
    try:
        layers, warnings, size = svgimport.convert(svg, x, y, width, height, fonts)
    except (ValueError, KeyError) as e:
        raise OpError(f"SVG non leggibile: {e}")
    except Exception as e:  # XML malformato
        raise OpError(f"SVG non valido: {type(e).__name__}: {e}")
    if not layers:
        raise OpError("nell'SVG non ci sono forme o testi supportati")
    ids = []
    TA = TypeAdapter(Layer)
    for i, data in enumerate(layers):
        kind = "text" if data["type"] == "text" else "path"
        lid = project.doc.new_id(kind)
        data["id"] = lid
        if prefix:
            data["name"] = f"{prefix}: {data['name']}"
        project.doc.layers.append(TA.validate_python(data))
        ids.append(lid)
    return {"layer_ids": ids, "count": len(ids), "size": [round(size[0], 1), round(size[1], 1)],
            **({"avvisi": warnings} if warnings else {})}

@op
def vectorize(project: Project, layer_id: str, colors: int = 12, detail: float = 0.5, smooth: float = 0.6,
              curve: float = 1.0, corner_deg: float = 55, max_side: int = 1400, hide_original: bool = True,
              seed: int = 0, remove_background: bool = False, name: str = "") -> dict:
    """Trasforma una foto in illustrazione VETTORIALE: zone di colore (quantizzate in Lab, `colors` colori)
    diventano tracciati con i loro buchi, con curve morbide che conservano gli angoli vivi. I colori sono la
    media della foto in ogni zona. detail 0..1 = fedeltà dei contorni, smooth = zone più piatte, curve 0 =
    poligoni / 1 = curve. Il risultato è scalabile all'infinito (export PDF/SVG perfetto) e modificabile zona
    per zona. Restituisce anche l'errore medio rispetto alla foto (0-255) per scegliere il dettaglio.
    remove_background: toglie le zone del colore dello sfondo (quello dominante sui bordi) e il fondo pieno:
    resta solo il soggetto su trasparente, come serve per un logo da stampare su un prodotto."""
    from PIL import Image
    from .. import vectorize as V
    from ..model import PathLayer
    src = project.doc.get(layer_id)
    if not isinstance(src, ImageLayer):
        raise OpError("serve un livello immagine (per un collage usa prima merge_visible)")
    if not 2 <= colors <= 64:
        raise OpError("colors tra 2 e 64")
    rgb = np.array(Image.open(project.resolve(src.src)).convert("RGB"))
    h0, w0 = rgb.shape[:2]
    k = min(1.0, max_side / max(h0, w0))
    work = cv2.resize(rgb, (int(w0 * k), int(h0 * k)), interpolation=cv2.INTER_AREA) if k < 1 else rgb
    shapes, _ = V.trace(work, colors, detail, smooth, curve, corner_deg, seed=seed)
    prev = V.render_preview(shapes, work.shape[1], work.shape[0])
    err = float(np.abs(prev.astype(np.float32) - work.astype(np.float32)).mean())
    # posizione: come il livello immagine (scala inclusa) ma in coordinate di tracciato
    sc = src.transform.scale / k
    ids = []
    base = name or f"vettoriale: {src.name or layer_id}"
    insert_at = project.doc.index(layer_id) + 1
    # fondo del colore medio sotto tutte le zone: le zone microscopiche scartate non lasciano buchi
    hh, ww = work.shape[:2]
    mean = "#%02X%02X%02X" % tuple(int(round(c)) for c in work.reshape(-1, 3).mean(0))
    if remove_background:
        edge = np.concatenate([work[0], work[-1], work[:, 0], work[:, -1]]).reshape(-1, 1, 3)
        bg = cv2.cvtColor(np.median(edge, axis=0).reshape(1, 1, 3).astype(np.uint8), cv2.COLOR_RGB2LAB)[0, 0]
        bg = bg.astype(np.float32)

        def _far(hexcol):
            c = np.array([[[int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]]], np.uint8)
            return float(np.linalg.norm(cv2.cvtColor(c, cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32) - bg)) > 18
        shapes = [s for s in shapes if _far(s[0])]
        if not shapes:
            raise OpError("tolto lo sfondo non resta niente: prova remove_background=false o più colori")
    else:
        shapes = [(mean, f"M 0 0 H {ww} V {hh} H 0 Z", float(hh * ww))] + shapes
    for i, (col, d, area) in enumerate(shapes):
        lid = project.doc.new_id("vec")
        layer = PathLayer(id=lid, name=f"{base} {i + 1} ({col})", d=d, fill=col, fill_rule="evenodd",
                          transform=Transform(x=src.transform.x, y=src.transform.y, scale=sc),
                          clip_to=src.clip_to, opacity=src.opacity)
        project.doc.layers.insert(insert_at + i, layer)
        ids.append(lid)
    if hide_original:
        src.visible = False
    return {"layer_ids": ids, "zones": len(ids), "errore_medio": round(err, 2),
            "punti_tracciati": sum(d.count(" C ") + d.count(" L ") for _, d, _ in shapes)}

@op
def add_arrow(project: Project, x1: float, y1: float, x2: float, y2: float, thickness: float = 70,
              color: str = "#FF2D2D", effects: Optional[list[dict]] = None, name: str = "") -> dict:
    """Freccia dal punto (x1,y1) alla punta (x2,y2), in pixel del canvas."""
    dx, dy = x2 - x1, y2 - y1
    length = max(10.0, math.hypot(dx, dy))
    angle = -math.degrees(math.atan2(dy, dx))
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    lid = project.doc.new_id("arrow")
    project.doc.layers.append(ShapeLayer(
        id=lid, name=name or "freccia", shape="arrow", width=length, height=thickness, fill=color,
        transform=Transform(x=mx - length / 2, y=my - thickness / 2, rotation=angle),
        effects=effects if effects is not None else [{"type": "stroke", "width": 6, "color": "#FFFFFF"}]))
    return {"layer_id": lid}

def _explicit_args(fn, loc: dict) -> dict:
    """Parametri passati con un valore diverso dal default (per non farli sovrascrivere dagli stili)."""
    import inspect
    sig = inspect.signature(fn._raw if hasattr(fn, "_raw") else fn)
    out = {}
    for k, p in sig.parameters.items():
        if k in ("project", "style", "accent") or k not in loc:
            continue
        if p.default is inspect._empty or loc[k] != p.default:
            out[k] = loc[k]
    return out

@op
def apply_text_style(project: Project, layer_id: str, style: str, accent: Optional[str] = None) -> dict:
    """Applica uno stile tipografico pronto a un testo esistente (font, colori, contorni, ombre,
    evidenziazioni). Vedi `text_styles` per l'elenco. `accent` sostituisce il colore d'accento."""
    from ..styles import style_patch
    layer = project.doc.get(layer_id)
    if not isinstance(layer, TextLayer):
        raise OpError(f"'{layer_id}' non è un testo")
    data = layer.model_dump()
    data.update(style_patch(style, accent, data))
    _replace_layer(project, layer_id, data)
    return {"layer_id": layer_id, "style": style}

@op
def add_gradient(project: Project, stops: list[tuple[float, str]], kind: Literal["linear", "radial"] = "linear",
                 angle: float = 90, center: tuple[float, float] = (0.5, 0.5), radius: float = 0.75,
                 x: float = 0, y: float = 0, width: Optional[float] = None, height: Optional[float] = None,
                 blend: BlendMode = "normal", opacity: float = 1.0,
                 position: Optional[int] = None, name: str = "") -> dict:
    """Livello gradiente (default: tutto il canvas). Esempi:
    vignettatura -> kind="radial", stops=[[0.55,"#00000000"],[1,"#000000CC"]];
    sfumatura scura in basso per far leggere il testo -> stops=[[0.5,"#00000000"],[1,"#000000DD"]], angle=90;
    luce colorata -> kind="radial", center=[0.8,0.3], stops=[[0,"#FFB30099"],[1,"#FFB30000"]], blend="screen".
    position: indice nella pila (0 = fondo); default in cima."""
    from ..model import Gradient, GradientLayer
    lid = project.doc.new_id("grad")
    layer = GradientLayer(id=lid, name=name or f"gradiente {kind}", width=width, height=height, blend=blend,
                          opacity=opacity, transform=Transform(x=x, y=y),
                          gradient=Gradient(kind=kind, stops=stops, angle=angle, center=center, radius=radius))
    if position is None:
        project.doc.layers.append(layer)
    else:
        project.doc.layers.insert(max(0, min(len(project.doc.layers), position)), layer)
    return {"layer_id": lid}


# ================================================================ modifica livelli
