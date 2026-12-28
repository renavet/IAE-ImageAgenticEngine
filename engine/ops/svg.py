"""Giudice degli SVG scritti da un modello."""
from __future__ import annotations

from pathlib import Path
from typing import Optional
import numpy as np
from ..project import Project

from .core import OpError, op
from .ritocco import _target_rgb


@op
def judge_svg(project: Project, svg: Optional[str] = None, path: Optional[str] = None,
              reference: Optional[str] = None, width: int = 512, save_preview: bool = True) -> dict:
    """Giudica un SVG (scritto da te o da un altro modello) PRIMA di metterlo nel progetto: lo rende con il
    motore e dice se è valido, cosa non sappiamo disegnare e, con `reference` (percorso di un'immagine o id di
    un livello del progetto), quanto somiglia al riferimento con critiche a parole per zona e i colori giusti.
    Senza riferimento usa la critica di design. Restituisce punteggio 0-100 e `feedback`: correggi l'SVG
    seguendolo e richiama judge_svg finché il punteggio smette di salire, poi import_svg.
    Non modifica il progetto; l'anteprima resa va in export/giudice.png."""
    from .. import svgjudge as SJ
    if bool(svg) == bool(path):
        raise OpError("serve svg (testo) oppure path")
    if path:
        pth = Path(path).expanduser()
        pth = pth if pth.is_absolute() else project.resolve(path)
        if not pth.exists():
            raise OpError(f"file non trovato: {path}")
        svg = pth.read_text(encoding="utf-8", errors="replace")
    svg = SJ.extract_svg(svg) or svg
    ref = None
    if reference:
        if reference in {l.id for l in project.doc.layers}:
            rgb, a = _target_rgb(project, reference)
            ys, xs = np.nonzero(a > 0.5)
            if not len(xs):
                raise OpError("il livello di riferimento è vuoto")
            ref = rgb[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        else:
            rp = Path(reference).expanduser()
            rp = rp if rp.is_absolute() else project.resolve(reference)
            if not rp.exists():
                raise OpError(f"riferimento non trovato: {reference}")
            from PIL import Image
            ref = np.array(Image.open(rp).convert("RGB"))
    if not 64 <= width <= 2048:
        raise OpError("width tra 64 e 2048")
    j = SJ.judge(svg, ref, width)
    img = j.pop("immagine", None)
    if save_preview and img is not None:
        from PIL import Image
        (project.path / "export").mkdir(exist_ok=True)
        Image.fromarray(img).save(project.path / "export" / "giudice.png")
        j["anteprima"] = "export/giudice.png"
    j["feedback"] = SJ.feedback_text(j)
    return j
