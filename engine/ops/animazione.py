"""Timeline e keyframe (video)."""
from __future__ import annotations

from typing import Literal, Optional
from ..project import Project

from .core import OpError, _replace_layer, op


@op
def set_timeline(project: Project, duration: float = 5.0, fps: int = 30) -> dict:
    """Trasforma il documento anche in un video: durata in secondi e fotogrammi al secondo. Poi animate /
    animate_preset sui livelli, filmstrip per controllare il movimento, export .mp4/.webm/.gif/.mov."""
    from ..model import Timeline
    project.doc.timeline = Timeline(duration=duration, fps=fps)
    return {"duration": duration, "fps": fps}

@op
def animate(project: Project, layer_id: str, prop: Literal["dx", "dy", "scale", "rotation", "opacity", "blur",
                                                           "reveal", "x", "y"],
            keys: list[list], replace: bool = True) -> dict:
    """Keyframe su una proprietà: keys = [[t, valore], [t, valore, "ease"], ...] (t in secondi).
    dx/dy = spostamento in px rispetto alla posizione del livello; scale e opacity = moltiplicatori (1 = come
    disegnato); rotation = gradi aggiunti; blur = px di sfocatura in più; reveal 0..1 = parte del testo
    visibile; x/y = posizione assoluta. ease del tratto che arriva al keyframe: linear, ease_in, ease_out,
    ease_in_out (predefinito), back_out (con rimbalzo), elastic_out, bounce_out, hold (scatto).
    replace=false aggiunge ai keyframe esistenti."""
    if not keys:
        raise OpError("keys vuoto")
    norm = []
    for k in keys:
        if not isinstance(k, (list, tuple)) or len(k) < 2:
            raise OpError("ogni keyframe è [t, valore] o [t, valore, ease]")
        norm.append({"t": float(k[0]), "v": float(k[1]), "ease": k[2] if len(k) > 2 else "ease_in_out"})
    layer = project.doc.get(layer_id)
    data = layer.model_dump()
    kf = dict(data.get("keyframes") or {})
    old = [] if replace else [k for k in kf.get(prop, []) if not any(abs(k["t"] - n["t"]) < 1e-6 for n in norm)]
    kf[prop] = sorted(old + norm, key=lambda k: k["t"])
    data["keyframes"] = kf
    _replace_layer(project, layer_id, data)
    _ensure_timeline(project)
    return {"layer_id": layer_id, "prop": prop, "keys": len(norm)}

def _ensure_timeline(project: Project):
    from ..model import Timeline
    from .. import motion
    last = motion.duration(project.doc.model_copy(update={"timeline": None}))
    if project.doc.timeline is None:
        project.doc.timeline = Timeline(duration=max(1.0, round(last + 1.0, 2)))
    elif last > project.doc.timeline.duration:
        project.doc.timeline = project.doc.timeline.model_copy(update={"duration": round(last + 0.5, 2)})

@op
def animate_preset(project: Project, layer_id: str,
                   preset: Literal["fade_in", "fade_out", "slide_in_left", "slide_in_right", "slide_in_up",
                                   "slide_in_down", "slide_out_left", "pop_in", "zoom_in", "spin_in", "drop_in",
                                   "blur_in", "typewriter", "ken_burns", "pulse", "shake", "float"],
                   start: float = 0.0, duration: float = 0.6, distance: float = 0) -> dict:
    """Movimento pronto su un livello (o gruppo, per dx/dy/opacity): entrate (fade_in, slide_in_*, pop_in,
    zoom_in, spin_in, drop_in, blur_in, typewriter per i testi), uscite (fade_out, slide_out_left), ciclici
    (pulse, shake, float) e ken_burns (zoom lento su tutta la durata, per le foto di sfondo). Si somma alle
    altre animazioni del livello sulle proprietà diverse; sulla stessa proprietà sostituisce."""
    from .. import motion
    W, H = project.doc.canvas.width, project.doc.canvas.height
    total = project.doc.timeline.duration if project.doc.timeline else max(start + duration + 1, 5.0)
    tracks = motion.preset_keys(preset, start, duration, distance, W, H, total)
    layer = project.doc.get(layer_id)
    data = layer.model_dump()
    kf = dict(data.get("keyframes") or {})
    kf.update(tracks)
    data["keyframes"] = kf
    _replace_layer(project, layer_id, data)
    _ensure_timeline(project)
    return {"layer_id": layer_id, "preset": preset, "props": sorted(tracks)}

@op
def stagger(project: Project, layer_ids: list[str],
            preset: Literal["fade_in", "slide_in_left", "slide_in_right", "slide_in_up", "slide_in_down", "pop_in",
                            "zoom_in", "spin_in", "drop_in", "blur_in", "typewriter"] = "slide_in_up",
            start: float = 0.0, step: float = 0.12, duration: float = 0.6, distance: float = 0) -> dict:
    """Lo stesso ingresso su più livelli, uno dopo l'altro (step secondi di scarto): l'effetto "a cascata"
    dei motion designer per elenchi, cast, loghi, parole di un titolo."""
    for i, lid in enumerate(layer_ids):
        animate_preset._raw(project, lid, preset, start + i * step, duration, distance)
    return {"layers": len(layer_ids), "ends_at": round(start + (len(layer_ids) - 1) * step + duration, 3)}

@op
def clear_animation(project: Project, layer_id: Optional[str] = None, prop: Optional[str] = None) -> dict:
    """Toglie i keyframe di un livello (solo `prop` se indicata) o di tutti i livelli (layer_id assente)."""
    targets = [project.doc.get(layer_id)] if layer_id else list(project.doc.layers)
    n = 0
    for l in targets:
        if not l.keyframes:
            continue
        data = l.model_dump()
        if prop:
            data["keyframes"].pop(prop, None)
            data["keyframes"] = data["keyframes"] or None
        else:
            data["keyframes"] = None
        _replace_layer(project, l.id, data)
        n += 1
    return {"cleared": n}


# ================================================================ helper
