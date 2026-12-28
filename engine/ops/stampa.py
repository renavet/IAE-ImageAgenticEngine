"""Export per la tipografia."""
from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional
from ..project import Project

from .core import OpError, op


@op
def export_print(project: Project, path: str, width_mm: Optional[float] = None, height_mm: Optional[float] = None,
                 artboard: Optional[str] = None, dpi: float = 300, bleed_mm: float = 3, marks: bool = True,
                 cmyk: bool = True, sheet: Optional[Literal["A5", "A4", "A3", "SRA3"]] = None, copies: int = 0,
                 gap_mm: Optional[float] = None, extend_backgrounds: bool = True) -> dict:
    """PDF PRONTO PER LA TIPOGRAFIA (vettoriale). Formato finito in mm (width_mm/height_mm; se ne dai uno solo
    l'altro segue le proporzioni; senza, si ricava dai pixel a `dpi`). artboard = una tavola, "all" = una
    pagina per tavola (es. fronte e retro di un biglietto 85x55).
    bleed_mm: abbondanza (di solito 3 mm): sfondi e rettangoli che toccano il bordo vengono allargati da soli,
    le foto al bordo vengono segnalate. marks: segni di taglio. cmyk: conversione in CMYK con Ghostscript e
    controllo dei colori che la stampa non riesce a riprodurre (con i colori critici).
    sheet: impagina più copie su un foglio (A4, A3, SRA3) con i segni di taglio sul bordo del foglio;
    copies = quante (0 = riempi il foglio); gap_mm = spazio tra i pezzi (default 2×abbondanza+2; 0 = tagli
    in comune, più pezzi per foglio ma niente abbondanza tra un pezzo e l'altro). Per stampare varianti diverse (badge per nome) usa make_variants
    con print={...}."""
    from .. import printing as PR
    doc = project.doc
    if artboard == "all":
        regions = [(a.x, a.y, a.width, a.height) for a in doc.artboards]
        if not regions:
            raise OpError("il documento non ha tavole")
    elif artboard:
        try:
            a = doc.artboard(artboard)
        except KeyError as e:
            raise OpError(str(e))
        regions = [(a.x, a.y, a.width, a.height)]
    else:
        regions = [(0, 0, doc.canvas.width, doc.canvas.height)]
    trim = _trim_mm(regions[0], width_mm, height_mm, dpi)
    out = Path(path).expanduser()
    if not out.is_absolute():
        out = project.path / out
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        return PR.export_print(project, out, [(doc, r) for r in regions], trim, bleed_mm, marks, cmyk, sheet, copies,
                               extend_backgrounds, gap_mm)
    except ValueError as e:
        raise OpError(str(e))

def _trim_mm(region, width_mm, height_mm, dpi) -> tuple[float, float]:
    w, h = region[2], region[3]
    if width_mm and height_mm:
        return float(width_mm), float(height_mm)
    if width_mm:
        return float(width_mm), float(width_mm) * h / w
    if height_mm:
        return float(height_mm) * w / h, float(height_mm)
    return w / dpi * 25.4, h / dpi * 25.4


# ---------------------------------------------------------------- giudice degli SVG scritti da un modello
