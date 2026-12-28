"""Gruppi di livelli."""
from __future__ import annotations

from .. import render as R
from ..model import GroupLayer
from ..project import Project

from .core import OpError, _content_size, op


def _leaves(project: Project, group_id: str) -> list:
    """Livelli che disegnano qualcosa dentro un gruppo (sottogruppi inclusi)."""
    return [l for l in project.doc.members(group_id) if l.type != "group"]

def _block(project: Project, group_id: str) -> list:
    """Gruppo + tutti i membri (anche sottogruppi), nell'ordine del documento."""
    ids = {group_id} | {l.id for l in project.doc.members(group_id)}
    return [l for l in project.doc.layers if l.id in ids]

def _group_box(project: Project, layer_id: str, visible: bool = False) -> tuple[float, float, float, float]:
    """Ingombro di un livello o gruppo: box del contenuto trasformato o, con visible, dei pixel visibili."""
    W, H = project.doc.canvas.width, project.doc.canvas.height
    layer = project.doc.get(layer_id)
    items = _leaves(project, layer_id) if layer.type == "group" else [layer]
    boxes = []
    for l in items:
        g = R.render_layer(l, project.resolve, W, H)[1]
        b = g.visible_box if visible else g.box
        if b:
            boxes.append(b)
    if not boxes:
        raise OpError(f"'{layer_id}' è vuoto o fuori dal canvas")
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))

def _duplicate_block(project: Project, group_id: str, name: str, above: bool = True) -> str:
    """Copia un gruppo con tutti i membri (nuovi id, riferimenti interni rimappati); la copia va sopra il blocco."""
    from pydantic import TypeAdapter
    from ..model import Layer
    TA = TypeAdapter(Layer)
    block = _block(project, group_id)
    used = {l.id for l in project.doc.layers}
    remap = {}
    for l in block:
        n = 1
        while f"{l.type}{n}" in used:
            n += 1
        remap[l.id] = f"{l.type}{n}"
        used.add(remap[l.id])
    copies = []
    for l in block:
        d = l.model_dump()
        d["id"] = remap[l.id]
        if d.get("group") in remap:
            d["group"] = remap[d["group"]]
        if d.get("clip_to") in remap:
            d["clip_to"] = remap[d["clip_to"]]
        meta = dict(d.get("meta") or {})
        meta.pop("component", None)  # la copia di un componente non è il componente
        meta.setdefault("from", l.id)
        d["meta"] = meta
        if l.id == group_id:
            d["name"] = name
            d["meta"] = {k: v for k, v in meta.items() if k not in ("from",)} or None
        copies.append(TA.validate_python(d))
    last = max(project.doc.index(l.id) for l in block)
    project.doc.layers[last + 1:last + 1] = copies
    return remap[group_id]

@op
def group_layers(project: Project, layer_ids: list[str], name: str = "") -> dict:
    """Raggruppa livelli (anche gruppi: si possono annidare). Il gruppo si sposta, scala, ruota, allinea,
    duplica, nasconde ed elimina come un solo livello; opacità e visibilità del gruppo valgono per tutti.
    I membri vengono messi uno sopra l'altro nella posizione del più alto, mantenendo il loro ordine."""
    if not layer_ids:
        raise OpError("indica almeno un livello")
    doc = project.doc
    sel = [doc.get(i) for i in layer_ids]
    parents = {l.group for l in sel}
    gid = doc.new_id("group")
    blocks = []
    for l in sel:
        blocks.extend(_block(project, l.id) if l.type == "group" else [l])
    ids = {l.id for l in blocks}
    ordered = [l for l in doc.layers if l.id in ids]
    top = max(doc.index(l.id) for l in ordered)
    rest_before = [l for l in doc.layers[:top + 1] if l.id not in ids]
    rest_after = doc.layers[top + 1:]
    group = GroupLayer(id=gid, name=name or f"gruppo ({len(sel)})",
                       group=parents.pop() if len(parents) == 1 else None)
    for l in sel:
        l.group = gid
    doc.layers[:] = rest_before + ordered + [group] + rest_after
    return {"layer_id": gid, "membri": [l.id for l in sel]}

@op
def ungroup(project: Project, layer_id: str) -> dict:
    """Scioglie un gruppo: i membri restano dove sono (passano al gruppo superiore, se c'è)."""
    g = project.doc.get(layer_id)
    if g.type != "group":
        raise OpError(f"'{layer_id}' non è un gruppo")
    members = project.doc.members(layer_id, recursive=False)
    for m in members:
        m.group = g.group
    project.doc.layers.pop(project.doc.index(layer_id))
    return {"membri": [m.id for m in members]}

@op
def rotate_layer(project: Project, layer_id: str, angle: float) -> dict:
    """Ruota di `angle` gradi (positivo = antiorario) un livello attorno al suo centro, o un GRUPPO attorno al
    centro del gruppo (i membri girano insieme)."""
    import math as _m
    layer = project.doc.get(layer_id)
    if layer.type != "group":
        layer.transform.rotation += angle
        return {"layer_id": layer_id, "rotation": layer.transform.rotation}
    x0, y0, x1, y1 = _group_box(project, layer_id)
    gx, gy = (x0 + x1) / 2, (y0 + y1) / 2
    t_ = _m.radians(angle)
    c, s = _m.cos(t_), _m.sin(t_)
    for m in _leaves(project, layer_id):
        w, h = _content_size(project, m)
        t = m.transform
        cx, cy = t.x + w * t.scale / 2 - gx, t.y + h * t.scale / 2 - gy
        # antiorario sullo schermo (y verso il basso)
        nx, ny = cx * c + cy * s, -cx * s + cy * c
        t.x, t.y = gx + nx - w * t.scale / 2, gy + ny - h * t.scale / 2
        t.rotation += angle
    return {"layer_id": layer_id, "angle": angle}


# ---------------------------------------------------------------- tavole
