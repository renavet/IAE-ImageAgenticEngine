"""Componenti e istanze."""
from __future__ import annotations

from typing import Optional
from ..model import GroupLayer
from ..project import Project

from .core import OPS, OpError, _content_size, _replace_layer, op
from .gruppi import _duplicate_block, _group_box, _leaves


def _component(project: Project, comp_id: str):
    g = project.doc.get(comp_id)
    if g.type != "group" or not (g.meta or {}).get("component"):
        raise OpError(f"'{comp_id}' non è un componente (make_component su un gruppo)")
    return g

def _instances(project: Project, comp_id: str) -> list:
    return [l for l in project.doc.layers if l.type == "group" and (l.meta or {}).get("instance_of") == comp_id]

@op
def make_component(project: Project, layer_id: str, name: str = "") -> dict:
    """Trasforma un gruppo in COMPONENTE riutilizzabile (logo, pulsante, firma, badge, intestazione): lo
    piazzi quante volte vuoi con place_component e, quando cambi l'originale, sync_component aggiorna tutte le
    copie. Un livello singolo viene prima messo in un gruppo."""
    l = project.doc.get(layer_id)
    if l.type != "group":
        layer_id = OPS["group_layers"]._raw(project, [layer_id], name or l.name)["layer_id"]
        l = project.doc.get(layer_id)
    meta = dict(l.meta or {})
    meta["component"] = {"name": name or l.name or layer_id}
    l.meta = meta
    if name:
        l.name = name
    return {"component_id": layer_id, "membri": [m.id for m in _leaves(project, layer_id)]}

def _apply_instance(project: Project, comp_id: str, inst_id: str, x: float, y: float, scale: float,
                    overrides: dict) -> None:
    """Riempie l'istanza con una copia fresca del componente, piazzata in (x,y) con la scala data."""
    cx0, cy0, _, _ = _group_box(project, comp_id)
    tmp = _duplicate_block(project, comp_id, "tmp")
    # la copia diventa il contenuto dell'istanza
    inst = project.doc.get(inst_id)
    for m in project.doc.members(tmp, recursive=False):
        m.group = inst_id
    project.doc.layers.pop(project.doc.index(tmp))
    for m in _leaves(project, inst_id):
        w, h = _content_size(project, m)
        t = m.transform
        cx, cy = t.x + w * t.scale / 2, t.y + h * t.scale / 2
        ncx, ncy = x + (cx - cx0) * scale, y + (cy - cy0) * scale
        t.scale *= scale
        t.x, t.y = ncx - w * t.scale / 2, ncy - h * t.scale / 2
        ov = overrides.get((m.meta or {}).get("from")) or {}
        ok = {k: v for k, v in ov.items() if k in type(m).model_fields}
        if ok:
            try:
                _replace_layer(project, m.id, {**m.model_dump(), **ok})
            except Exception as e:  # noqa: BLE001
                raise OpError(f"override non valido su '{m.name or m.id}': {e}")
    inst.meta = {**(inst.meta or {}), "instance_of": comp_id, "x": x, "y": y, "scale": scale,
                 "overrides": overrides}
    # l'istanza sta sopra al suo contenuto nell'ordine
    block = [l for l in project.doc.layers if l.group == inst_id or l.id in
             {m.id for m in project.doc.members(inst_id)}]
    ids = {l.id for l in block} | {inst_id}
    pos = project.doc.index(inst_id)
    before = [l for l in project.doc.layers[:pos] if l.id not in ids]
    after = [l for l in project.doc.layers[pos + 1:] if l.id not in ids]
    project.doc.layers[:] = before + block + [inst] + after

@op
def place_component(project: Project, component_id: str, x: float, y: float, scale: float = 1.0,
                     overrides: Optional[dict[str, dict]] = None, name: str = "") -> dict:
    """Piazza un'ISTANZA del componente con l'angolo in alto a sinistra in (x,y) e la scala data.
    overrides: cosa cambia in questa istanza, per livello del componente (id o nome), es.
    {"titolo": {"text": "Mario Rossi"}, "sfondo": {"fill": "#0A0"}}: resta anche dopo sync_component.
    L'istanza è un gruppo: si sposta e si scala come gli altri gruppi."""
    comp = _component(project, component_id)
    if scale <= 0:
        raise OpError("scale > 0")
    ov = overrides or {}
    _check_overrides(project, component_id, ov)
    iid = project.doc.new_id("group")
    project.doc.layers.append(GroupLayer(id=iid, name=name or f"{comp.name} (istanza)"))
    _apply_instance(project, component_id, iid, x, y, scale, _resolve_overrides(project, component_id, ov))
    return {"layer_id": iid, "istanze": len(_instances(project, component_id))}

def _resolve_overrides(project: Project, comp_id: str, ov: dict) -> dict:
    """Chiavi per nome -> id del livello nel componente."""
    by_name = {m.name: m.id for m in _leaves(project, comp_id)}
    return {by_name.get(k, k): v for k, v in ov.items()}

def _check_overrides(project: Project, comp_id: str, ov: dict) -> None:
    leaves = {m.id: m for m in _leaves(project, comp_id)}
    names = {m.name: m.id for m in leaves.values()}
    allowed = {"text", "fill", "color", "src", "visible", "opacity", "gradient", "stroke_color"}
    for k, v in ov.items():
        mid = names.get(k, k)
        if mid not in leaves:
            raise OpError(f"override '{k}': il componente ha {sorted(names)}")
        bad = set(v) - allowed
        if bad:
            raise OpError(f"override '{k}': si possono cambiare solo {sorted(allowed)}")

@op
def set_instance_overrides(project: Project, layer_id: str, overrides: dict[str, dict]) -> dict:
    """Cambia ciò che è proprio di un'istanza (testo, colori, immagine) senza staccarla dal componente,
    es. {"nome": {"text": "Anna Bianchi"}}. Si somma agli override già presenti."""
    inst = project.doc.get(layer_id)
    comp_id = (inst.meta or {}).get("instance_of")
    if not comp_id:
        raise OpError(f"'{layer_id}' non è un'istanza di componente")
    _check_overrides(project, comp_id, overrides)
    ov = dict(inst.meta.get("overrides") or {})
    for k, v in _resolve_overrides(project, comp_id, overrides).items():
        ov[k] = {**ov.get(k, {}), **v}
    return _resync(project, comp_id, inst, ov)

def _resync(project: Project, comp_id: str, inst, overrides: dict) -> dict:
    x0, y0, _, _ = _group_box(project, inst.id) if _leaves(project, inst.id) else (inst.meta["x"], inst.meta["y"], 0, 0)
    scale = float(inst.meta.get("scale", 1.0))
    ids = {m.id for m in project.doc.members(inst.id)}
    project.doc.layers[:] = [l for l in project.doc.layers if l.id not in ids]
    _apply_instance(project, comp_id, inst.id, x0, y0, scale, overrides)
    return {"layer_id": inst.id}

@op
def sync_component(project: Project, component_id: str) -> dict:
    """Aggiorna TUTTE le istanze dopo aver modificato il componente originale (colori, testi, forme,
    livelli aggiunti o tolti). Ogni istanza tiene posizione, scala e i suoi override; le modifiche fatte a
    mano dentro un'istanza (non come override) vengono rimpiazzate."""
    _component(project, component_id)
    insts = _instances(project, component_id)
    for inst in insts:
        _resync(project, component_id, inst, dict((inst.meta or {}).get("overrides") or {}))
    return {"aggiornate": len(insts)}


# ---------------------------------------------------------------- varianti in serie
