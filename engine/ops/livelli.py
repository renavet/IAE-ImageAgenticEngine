"""Spostare, scalare, ruotare, allineare, ordinare, duplicare ed eliminare livelli."""
from __future__ import annotations

from typing import Any, Literal, Optional
from .. import render as R
from ..project import Project

from .core import OpError, _content_size, _deep_merge, _replace_layer, op
from .gruppi import _block, _duplicate_block, _group_box, _leaves


@op
def update_layer(project: Project, layer_id: str, patch: dict[str, Any]) -> dict:
    """Modifica parziale di un livello, es. {"color": "#FF0", "transform": {"x": 100}}.
    Non si possono cambiare `id` e `type`."""
    if "id" in patch or "type" in patch:
        raise OpError("id e type non si possono cambiare")
    layer = project.doc.get(layer_id)
    _replace_layer(project, layer_id, _deep_merge(layer.model_dump(), patch))
    return {"layer_id": layer_id}

@op
def move_layer(project: Project, layer_id: str, x: Optional[float] = None, y: Optional[float] = None,
               dx: float = 0, dy: float = 0) -> dict:
    """Sposta un livello o un GRUPPO intero: posizione assoluta (x,y = angolo in alto a sinistra; per un gruppo
    del suo ingombro) e/o spostamento relativo (dx,dy)."""
    layer = project.doc.get(layer_id)
    if layer.type == "group":
        x0, y0, _, _ = _group_box(project, layer_id)
        ddx = (x - x0 if x is not None else 0) + dx
        ddy = (y - y0 if y is not None else 0) + dy
        for m in _leaves(project, layer_id):
            m.transform.x += ddx
            m.transform.y += ddy
        return {"layer_id": layer_id, "x": x0 + ddx, "y": y0 + ddy}
    t = layer.transform
    if x is not None:
        t.x = x
    if y is not None:
        t.y = y
    t.x += dx
    t.y += dy
    return {"layer_id": layer_id, "x": t.x, "y": t.y}

@op
def scale_layer(project: Project, layer_id: str, factor: float, keep_center: bool = True) -> dict:
    """Moltiplica la scala di un livello o di un GRUPPO (factor 1.2 = +20%), mantenendo il centro."""
    if factor <= 0:
        raise OpError("factor deve essere > 0")
    layer = project.doc.get(layer_id)
    if layer.type == "group":
        x0, y0, x1, y1 = _group_box(project, layer_id)
        gx, gy = ((x0 + x1) / 2, (y0 + y1) / 2) if keep_center else (x0, y0)
        for m in _leaves(project, layer_id):
            w, h = _content_size(project, m)
            t = m.transform
            cx, cy = t.x + w * t.scale / 2, t.y + h * t.scale / 2
            ncx, ncy = gx + (cx - gx) * factor, gy + (cy - gy) * factor
            t.scale *= factor
            t.x, t.y = ncx - w * t.scale / 2, ncy - h * t.scale / 2
        return {"layer_id": layer_id, "factor": factor}
    t = layer.transform
    w, h = _content_size(project, layer)
    if keep_center:
        cx, cy = t.x + w * t.scale / 2, t.y + h * t.scale / 2
        t.scale *= factor
        t.x, t.y = cx - w * t.scale / 2, cy - h * t.scale / 2
    else:
        t.scale *= factor
    return {"layer_id": layer_id, "scale": t.scale}

@op
def align_layer(project: Project, layer_id: str,
                horizontal: Optional[Literal["left", "center", "right"]] = None,
                vertical: Optional[Literal["top", "middle", "bottom"]] = None,
                margin: float = 40, artboard: Optional[str] = None) -> dict:
    """Allinea un livello o un GRUPPO ai bordi del canvas (o della tavola `artboard`) usando i pixel visibili
    (effetti inclusi)."""
    W, H = project.doc.canvas.width, project.doc.canvas.height
    if artboard or project.doc.get(layer_id).type == "group":
        ax, ay, aw, ah = 0.0, 0.0, float(W), float(H)
        if artboard:
            try:
                ab = project.doc.artboard(artboard)
            except KeyError as e:
                raise OpError(str(e))
            ax, ay, aw, ah = ab.x, ab.y, ab.width, ab.height
        x0, y0, x1, y1 = _group_box(project, layer_id, visible=True)
        ddx = ddy = 0.0
        if horizontal == "left":
            ddx = ax + margin - x0
        elif horizontal == "right":
            ddx = ax + aw - margin - x1
        elif horizontal == "center":
            ddx = ax + (aw - (x1 - x0)) / 2 - x0
        if vertical == "top":
            ddy = ay + margin - y0
        elif vertical == "bottom":
            ddy = ay + ah - margin - y1
        elif vertical == "middle":
            ddy = ay + (ah - (y1 - y0)) / 2 - y0
        for m in _leaves(project, layer_id):
            m.transform.x += ddx
            m.transform.y += ddy
        return {"layer_id": layer_id, "dx": round(ddx, 1), "dy": round(ddy, 1)}
    t = project.doc.get(layer_id).transform
    layer = project.doc.get(layer_id)
    g = R.render_layer(layer, project.resolve, W, H)[1]
    vb = g.visible_box
    if vb is None or vb[0] <= 0 or vb[1] <= 0 or vb[2] >= W or vb[3] >= H:
        # i pixel visibili sono tagliati dal bordo: prima porto il livello al centro per misurarlo intero
        b = g.box
        if horizontal:
            t.x += W / 2 - (b[0] + b[2]) / 2
        if vertical:
            t.y += H / 2 - (b[1] + b[3]) / 2
        g = R.render_layer(layer, project.resolve, W, H)[1]
    if g.visible_box is None:
        raise OpError(f"'{layer_id}' non è visibile")
    x0, y0, x1, y1 = g.visible_box
    if horizontal == "left":
        t.x += margin - x0
    elif horizontal == "right":
        t.x += (W - margin) - x1
    elif horizontal == "center":
        t.x += (W - (x1 - x0)) / 2 - x0
    if vertical == "top":
        t.y += margin - y0
    elif vertical == "bottom":
        t.y += (H - margin) - y1
    elif vertical == "middle":
        t.y += (H - (y1 - y0)) / 2 - y0
    return {"layer_id": layer_id, "x": t.x, "y": t.y}

@op
def add_effect(project: Project, layer_id: str, effect: dict[str, Any]) -> dict:
    """Aggiunge un effetto. Tipi: {"type":"stroke","width":8,"color":"#FFF"},
    {"type":"drop_shadow","dx":0,"dy":8,"blur":16,"color":"#000000AA"},
    {"type":"outer_glow","size":20,"color":"#FFFFFFCC"}."""
    layer = project.doc.get(layer_id)
    data = layer.model_dump()
    data["effects"].append(effect)
    _replace_layer(project, layer_id, data)
    return {"layer_id": layer_id, "effects": len(data["effects"])}

@op
def clear_effects(project: Project, layer_id: str) -> dict:
    """Rimuove tutti gli effetti di un livello."""
    project.doc.get(layer_id).effects = []
    return {"layer_id": layer_id}

@op
def adjust_layer(project: Project, layer_id: str, brightness: Optional[float] = None,
           contrast: Optional[float] = None, saturation: Optional[float] = None,
           blur: Optional[float] = None, temperature: Optional[float] = None,
           vibrance: Optional[float] = None, sharpen: Optional[float] = None,
           vignette: Optional[float] = None) -> dict:
    """Imposta regolazioni (-100..100; blur in px; sharpen e vignette 0..100). I valori omessi restano
    invariati. Per foto di persone: vibrance invece di saturation (rispetta la pelle), sharpen 20-40."""
    a = project.doc.get(layer_id).adjust
    for k, v in (("brightness", brightness), ("contrast", contrast), ("saturation", saturation), ("blur", blur),
                 ("temperature", temperature), ("vibrance", vibrance), ("sharpen", sharpen),
                 ("vignette", vignette)):
        if v is not None:
            setattr(a, k, v)
    return {"layer_id": layer_id, "adjust": a.model_dump()}

@op
def duplicate_layer(project: Project, layer_id: str, name: str = "") -> dict:
    """Duplica un livello e lo mette subito sopra l'originale. Un GRUPPO viene duplicato con tutti i membri."""
    layer = project.doc.get(layer_id)
    if layer.type == "group":
        return {"layer_id": _duplicate_block(project, layer_id, name or f"{layer.name} copia")}
    data = layer.model_dump()
    new_id = project.doc.new_id(layer.type)
    data.update(id=new_id, name=name or f"{layer.name} copia")
    from pydantic import TypeAdapter
    from ..model import Layer
    project.doc.layers.insert(project.doc.index(layer_id) + 1, TypeAdapter(Layer).validate_python(data))
    return {"layer_id": new_id}

@op
def reorder_layer(project: Project, layer_id: str, position: Literal["top", "bottom", "up", "down"] | int) -> dict:
    """Cambia l'ordine: top = sopra a tutto, bottom = sotto a tutto, up/down di uno, o indice (0 = fondo).
    Un GRUPPO si sposta come blocco con i suoi membri."""
    layers = project.doc.layers
    if project.doc.get(layer_id).type == "group":
        block = _block(project, layer_id)
        ids = {l.id for l in block}
        first = min(project.doc.index(l.id) for l in block)
        rest = [l for l in layers if l.id not in ids]
        if position == "top":
            j = len(rest)
        elif position == "bottom":
            j = 0
        elif position == "up":
            j = min(len(rest), first + 1)
        elif position == "down":
            j = max(0, first - 1)
        else:
            j = max(0, min(len(rest), int(position)))
        project.doc.layers[:] = rest[:j] + block + rest[j:]
        return {"layer_id": layer_id, "index": j}
    i = project.doc.index(layer_id)
    layer = layers.pop(i)
    if position == "top":
        j = len(layers)
    elif position == "bottom":
        j = 0
    elif position == "up":
        j = min(len(layers), i + 1)
    elif position == "down":
        j = max(0, i - 1)
    else:
        j = max(0, min(len(layers), int(position)))
    layers.insert(j, layer)
    return {"layer_id": layer_id, "index": j}

@op
def set_visibility(project: Project, layer_id: str, visible: bool) -> dict:
    """Mostra o nasconde un livello."""
    project.doc.get(layer_id).visible = visible
    return {"layer_id": layer_id}

@op
def delete_layer(project: Project, layer_id: str) -> dict:
    """Elimina un livello (i file in assets/ restano). Un GRUPPO viene eliminato con tutti i membri
    (per tenerli usa ungroup)."""
    layer = project.doc.get(layer_id)
    ids = {l.id for l in _block(project, layer_id)} if layer.type == "group" else {layer_id}
    project.doc.layers[:] = [l for l in project.doc.layers if l.id not in ids]
    # i livelli ritagliati su quelli eliminati restano visibili interi invece di rompere il render
    sciolti = []
    for i, l in enumerate(project.doc.layers):
        if l.clip_to in ids:
            project.doc.layers[i] = l.model_copy(update={"clip_to": None})
            sciolti.append(l.id)
    out = {"layer_id": layer_id}
    if layer.type == "group":
        out["eliminati"] = len(ids)
    if sciolti:
        out["ritaglio_rimosso"] = sciolti
    return out


# ================================================================ animazione
