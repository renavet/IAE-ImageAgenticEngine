"""Forme booleane, ripetizioni e simmetrie."""
from __future__ import annotations

import math
import uuid
from typing import Literal, Optional
import cv2
import numpy as np
from .. import render as R
from ..model import ImageLayer, TextLayer, Transform
from ..project import Project

from .core import OpError, op


def _shape_style(layer) -> dict:
    """Colore/gradiente con cui riempire la sagoma ricavata da un livello vettoriale."""
    if isinstance(layer, TextLayer):
        return {"fill": None if layer.gradient else layer.color,
                "gradient": layer.gradient.model_dump() if layer.gradient else None}
    fill = getattr(layer, "fill", None)
    g = getattr(layer, "gradient", None)
    if not fill and not g:
        fill = getattr(layer, "stroke_color", None) or "#000000"
    return {"fill": None if g else fill, "gradient": g.model_dump() if g else None}

def _path_layer_from(project: Project, path, style: dict, name: str, ref_layer, region=None) -> str:
    """Nuovo PathLayer da uno skia.Path in coordinate canvas; region=[x,y,w,h] ritaglia (bordi del livello)."""
    import skia
    from ..model import PathLayer
    from .. import shapeops as S
    if region is not None:
        x, y, w, h = [float(v) for v in region]
    else:
        b = path.computeTightBounds()
        if b.isEmpty():
            raise OpError("il risultato è vuoto (le forme non si toccano?)")
        x, y, w, h = b.left(), b.top(), None, None
    lid = project.doc.new_id("path")
    layer = PathLayer.model_validate(dict(
        id=lid, name=name, d=S.to_svg_d(path, -x, -y), width=w, height=h,
        fill_rule="evenodd" if path.getFillType() in (skia.PathFillType.kEvenOdd, skia.PathFillType.kInverseEvenOdd)
        else "nonzero",
        opacity=ref_layer.opacity, blend=ref_layer.blend,
        effects=[e.model_dump() for e in ref_layer.effects], transform={"x": x, "y": y}, **style))
    project.doc.layers.insert(project.doc.index(ref_layer.id) + 1, layer)
    return lid

@op
def combine_paths(project: Project, layer_ids: list[str], mode: Literal["union", "subtract", "intersect", "exclude"]
                  = "union", fill: Optional[str] = None, hide_originals: bool = True, name: str = "") -> dict:
    """Operazioni booleane tra forme vettoriali (tracciati, forme, testi), come il Pathfinder di Illustrator:
    union = tutte insieme in una sagoma; subtract = il PRIMO livello meno tutti gli altri (es. buca un cerchio
    con una scritta); intersect = solo la parte comune; exclude = dove si sovrappongono resta vuoto.
    Posizione, scala, rotazione e contorni contano; i testi diventano contorni di lettere. Il risultato è un
    nuovo tracciato (colore ed effetti del primo livello, o `fill`) sopra il primo; gli originali vengono
    nascosti (hide_originals=false per tenerli visibili)."""
    from .. import shapeops as S
    if len(layer_ids) < 2:
        raise OpError("servono almeno due livelli")
    W, H = project.doc.canvas.width, project.doc.canvas.height
    layers = [project.doc.get(i) for i in layer_ids]
    try:
        paths = [S.canvas_outline(l, project.resolve, W, H) for l in layers]
        res = S.boolean(paths, mode)
    except (S.NotVector, ValueError) as e:
        raise OpError(str(e))
    style = _shape_style(layers[0])
    if fill:
        R.parse_color(fill)
        style = {"fill": fill, "gradient": None}
    nomi = {"union": "unione", "subtract": "sottrazione", "intersect": "intersezione", "exclude": "esclusione"}
    lid = _path_layer_from(project, res, style, name or f"{nomi[mode]} di {len(layers)} forme", layers[0])
    if hide_originals:
        for l in layers:
            l.visible = False
    b = res.computeTightBounds()
    return {"layer_id": lid, "bbox": [round(b.left(), 1), round(b.top(), 1), round(b.right(), 1), round(b.bottom(), 1)]}

@op
def repeat_layer(project: Project, layer_id: str,
                 mode: Literal["grid", "brick", "half_drop", "radial", "mirror"] = "grid",
                 cols: int = 0, rows: int = 0, gap: float = 20, dx: Optional[float] = None, dy: Optional[float] = None,
                 region: Optional[list[float]] = None, rotate_step: float = 0,
                 count: int = 8, center: Optional[list[float]] = None, rotate_copies: bool = True,
                 axis: Literal["vertical", "horizontal", "both"] = "vertical", at: Optional[list[float]] = None,
                 hide_original: bool = True, name: str = "") -> dict:
    """Ripete un livello in UN solo livello nuovo (vettoriale se il livello lo è, altrimenti immagine).
    grid / brick (righe sfalsate di mezza cella) / half_drop (colonne sfalsate): motivo a tappeto; passo
    dx/dy (default: misura dell'elemento + gap); con region=[x,y,w,h] riempie quella zona e ci ritaglia
    (cols/rows calcolati da soli), senza region usa cols x rows (default 4x4). rotate_step ruota ogni copia
    di altri N gradi.
    radial: `count` copie attorno a center=[x,y] (default centro del canvas), girate come raggi
    (rotate_copies=false: girano attorno ma restano dritte) — rosoni, loghi circolari, quadranti.
    mirror: simmetria. axis vertical = specchio sinistra/destra attorno alla retta x = at[0] (default centro
    del canvas), horizontal = sopra/sotto attorno a y = at[1], both = quattro quarti. Disegni metà, il motore
    fa l'altra. Il livello di partenza viene nascosto (hide_original=false per tenerlo)."""
    import skia
    from .. import shapeops as S
    W, H = project.doc.canvas.width, project.doc.canvas.height
    layer = project.doc.get(layer_id)
    vector = not isinstance(layer, (ImageLayer,)) and layer.type != "gradient"
    if vector:
        try:
            base = S.canvas_outline(layer, project.resolve, W, H)
        except S.NotVector as e:
            raise OpError(str(e))
        b = base.computeTightBounds()
        bbox = (b.left(), b.top(), b.right(), b.bottom())
    else:
        Lc, geom = R.render_layer(layer, project.resolve, W, H)
        if geom.visible_box is None:
            raise OpError("il livello non ha pixel visibili")
        bbox = tuple(float(v) for v in geom.visible_box)
    bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if region is not None and (len(region) != 4 or region[2] <= 0 or region[3] <= 0):
        raise OpError("region = [x, y, larghezza, altezza]")
    if mode in ("grid", "brick", "half_drop"):
        sx = float(dx) if dx else bw + gap
        sy = float(dy) if dy else bh + gap
        if sx <= 0 or sy <= 0:
            raise OpError("passo dx/dy non valido")
        if region is not None:
            ox, oy = region[0] - sx, region[1] - sy  # una cella in più per lato: niente buchi ai bordi
            c = int(math.ceil(region[2] / sx)) + 3
            r = int(math.ceil(region[3] / sy)) + 3
        else:
            ox, oy = bbox[0], bbox[1]
            c, r = cols or 4, rows or 4
        if c * r > 4000:
            raise OpError(f"troppe copie ({c * r}): aumenta il passo o riduci la zona")
        mats = S.grid_copies(bbox, c, r, sx, sy, offset=0.5 if mode == "brick" else 0.0,
                             half_drop=mode == "half_drop", rotate_step=rotate_step, origin=(ox, oy))
        detail = {"copie": c * r, "passo": [round(sx, 1), round(sy, 1)]}
    elif mode == "radial":
        if not 2 <= count <= 720:
            raise OpError("count tra 2 e 720")
        ctr = center or [W / 2, H / 2]
        mats = S.radial_copies(count, ctr, rotate_copies, bbox)
        detail = {"copie": count, "centro": ctr}
    else:
        ax = (at or [W / 2, H / 2])
        mats = S.mirror_copies(axis, float(ax[0]), float(ax[1] if len(ax) > 1 else H / 2))
        detail = {"copie": len(mats), "asse": axis, "at": ax}
    nomi = {"grid": "griglia", "brick": "mattoni", "half_drop": "mezza caduta", "radial": "radiale",
            "mirror": "simmetria"}
    nm = name or f"{nomi[mode]}: {layer.name or layer.id}"
    if vector:
        path = S.apply_copies(base, mats)
        lid = _path_layer_from(project, path, _shape_style(layer), nm, layer, region)
    else:
        acc = np.zeros_like(Lc)
        for m in mats:
            cp = cv2.warpAffine(Lc, S.cv_affine(m), (W, H), flags=cv2.INTER_LINEAR, borderValue=0)
            acc = cp + acc * (1 - cp[..., 3:4])
        if region is not None:
            x, y, w, h = [int(round(v)) for v in region]
            clip = np.zeros((H, W, 1), np.float32)
            clip[max(0, y):max(0, y + h), max(0, x):max(0, x + w)] = 1
            acc *= clip
        ys, xs = np.nonzero(acc[..., 3] > 0.002)
        if not len(xs):
            raise OpError("il risultato è fuori dal canvas")
        x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        from PIL import Image
        rel = f"assets/ripetizione_{uuid.uuid4().hex[:8]}.png"
        Image.fromarray(R._unpremul_u8(acc[y0:y1, x0:x1])).save(project.path / rel)
        lid = project.doc.new_id("image")
        project.doc.layers.insert(project.doc.index(layer_id) + 1,
                                  ImageLayer(id=lid, name=nm, src=rel, transform=Transform(x=float(x0), y=float(y0)),
                                             opacity=layer.opacity, blend=layer.blend))
    if hide_original:
        project.doc.get(layer_id).visible = False
    return {"layer_id": lid, **detail}


# ---------------------------------------------------------------- ritocco classico (niente generativo)
