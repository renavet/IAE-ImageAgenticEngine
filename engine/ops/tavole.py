"""Tavole (artboard)."""
from __future__ import annotations

import math
from typing import Optional
from .. import render as R
from ..project import Project

from .core import OPS, OpError, _content_size, op


def _ab_layers(project: Project, ab) -> list:
    """Livelli (che disegnano) il cui centro cade dentro la tavola."""
    W, H = project.doc.canvas.width, project.doc.canvas.height
    out = []
    for l in project.doc.layers:
        if l.type == "group":
            continue
        b = R.render_layer(l, project.resolve, W, H)[1].box
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if ab.x <= cx < ab.x + ab.width and ab.y <= cy < ab.y + ab.height:
            out.append(l)
    return out

@op
def add_artboard(project: Project, name: str, width: int, height: int, x: Optional[float] = None,
                 y: Optional[float] = None, background: Optional[str] = None, gap: int = 120) -> dict:
    """Aggiunge una tavola (zona del canvas che si esporta da sola: fronte e retro di un biglietto, le slide di
    un carosello, lo stesso post in più formati). Senza x/y va a destra dell'ultima (a capo se il canvas
    supererebbe 8192 px); il canvas si allarga da solo. La prima volta il canvas attuale, se ha già livelli,
    diventa la tavola "tavola 1". Poi: export(..., artboard="nome" o "all"), align_layer(..., artboard=...)."""
    from ..model import Artboard
    doc = project.doc
    if background:
        R.parse_color(background)
    if not doc.artboards and any(l.type != "group" for l in doc.layers):
        doc.artboards.append(Artboard(id="ab1", name="tavola 1", width=doc.canvas.width, height=doc.canvas.height))
    if x is None or y is None:
        if doc.artboards:
            last = doc.artboards[-1]
            nx, ny = last.x + last.width + gap, last.y
            if nx + width > 8192:
                nx, ny = 0, max(a.y + a.height for a in doc.artboards) + gap
        else:
            nx, ny = 0, 0
        x = nx if x is None else x
        y = ny if y is None else y
    n = 1
    while f"ab{n}" in {a.id for a in doc.artboards}:
        n += 1
    ab = Artboard(id=f"ab{n}", name=name, x=float(x), y=float(y), width=width, height=height, background=background)
    need_w, need_h = int(math.ceil(x + width)), int(math.ceil(y + height))
    if need_w > 8192 or need_h > 8192:
        raise OpError("il canvas supererebbe 8192 px: usa tavole più piccole o esporta in progetti separati")
    doc.canvas.width = max(doc.canvas.width, need_w)
    doc.canvas.height = max(doc.canvas.height, need_h)
    doc.artboards.append(ab)
    return {"artboard_id": ab.id, "x": ab.x, "y": ab.y, "canvas": [doc.canvas.width, doc.canvas.height]}

@op
def move_artboard(project: Project, artboard: str, x: Optional[float] = None, y: Optional[float] = None,
                  dx: float = 0, dy: float = 0) -> dict:
    """Sposta una tavola con tutto quello che c'è sopra."""
    try:
        ab = project.doc.artboard(artboard)
    except KeyError as e:
        raise OpError(str(e))
    ddx = (x - ab.x if x is not None else 0) + dx
    ddy = (y - ab.y if y is not None else 0) + dy
    for l in _ab_layers(project, ab):
        l.transform.x += ddx
        l.transform.y += ddy
    ab.x += ddx
    ab.y += ddy
    doc = project.doc
    doc.canvas.width = max(doc.canvas.width, int(math.ceil(ab.x + ab.width)))
    doc.canvas.height = max(doc.canvas.height, int(math.ceil(ab.y + ab.height)))
    return {"artboard_id": ab.id, "x": ab.x, "y": ab.y}

@op
def duplicate_artboard(project: Project, artboard: str, name: str = "", width: Optional[int] = None,
                       height: Optional[int] = None, gap: int = 120) -> dict:
    """Copia una tavola con tutti i suoi livelli in una nuova tavola (a destra). Con width/height diversi i
    contenuti vengono riadattati in proporzione al nuovo formato (scala uniforme, centrati): punto di partenza
    per i formati di un post (1:1, 4:5, 9:16), da rifinire con align_layer(..., artboard=...)."""
    from pydantic import TypeAdapter
    from ..model import Layer
    try:
        src = project.doc.artboard(artboard)
    except KeyError as e:
        raise OpError(str(e))
    w, h = width or src.width, height or src.height
    res = OPS["add_artboard"]._raw(project, name or f"{src.name} copia", w, h, background=src.background, gap=gap)
    dst = project.doc.artboard(res["artboard_id"])
    k = min(w / src.width, h / src.height)
    ox = dst.x + (w - src.width * k) / 2
    oy = dst.y + (h - src.height * k) / 2
    TA = TypeAdapter(Layer)
    layers = _ab_layers(project, src)
    groups = {l.group for l in layers if l.group}
    # i gruppi interi della tavola vengono copiati come gruppi
    used = {l.id for l in project.doc.layers}
    remap = {}

    def nid(t):
        n = 1
        while f"{t}{n}" in used:
            n += 1
        used.add(f"{t}{n}")
        return f"{t}{n}"
    gl = [project.doc.get(g) for g in groups]
    for g in gl:
        remap[g.id] = nid("group")
    for l in layers:
        remap[l.id] = nid(l.type)
    new = []
    for g in gl:
        d = g.model_dump()
        d.update(id=remap[g.id], group=remap.get(g.group))
        new.append(TA.validate_python(d))
    for l in layers:
        d = l.model_dump()
        cw, ch = _content_size(project, l)
        t = d["transform"]
        cx, cy = t["x"] + cw * t["scale"] / 2, t["y"] + ch * t["scale"] / 2
        ncx, ncy = ox + (cx - src.x) * k, oy + (cy - src.y) * k
        t["scale"] *= k
        t["x"], t["y"] = ncx - cw * t["scale"] / 2, ncy - ch * t["scale"] / 2
        d.update(id=remap[l.id], group=remap.get(l.group, l.group if l.group not in groups else None),
                 clip_to=remap.get(l.clip_to, l.clip_to))
        new.append(TA.validate_python(d))
    order = {l.id: i for i, l in enumerate(project.doc.layers)}
    new.sort(key=lambda L: order.get(next((o for o, n_ in remap.items() if n_ == L.id), ""), 0))
    project.doc.layers.extend(new)
    return {"artboard_id": dst.id, "livelli": len(layers), "scala": round(k, 3)}

@op
def delete_artboard(project: Project, artboard: str, delete_layers: bool = False) -> dict:
    """Toglie una tavola (i livelli restano, a meno di delete_layers=true)."""
    try:
        ab = project.doc.artboard(artboard)
    except KeyError as e:
        raise OpError(str(e))
    n = 0
    if delete_layers:
        ids = {l.id for l in _ab_layers(project, ab)}
        n = len(ids)
        project.doc.layers[:] = [l for l in project.doc.layers if l.id not in ids]
    project.doc.artboards.remove(ab)
    return {"eliminata": ab.id, "livelli_eliminati": n}


# ---------------------------------------------------------------- componenti
