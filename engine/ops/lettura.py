"""Funzioni che non modificano il documento: render, export, catalogo."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional
from .. import render as R
from ..project import Project

from .core import OPS, OpError


def render_png(project: Project, scale: float = 1.0) -> bytes:
    import io
    res = project.rendered()
    buf = io.BytesIO()
    res.to_pil(scale).save(buf, "PNG")
    return buf.getvalue()

def render_preview_jpeg(project: Project, width: int = 0, quality: int = 85) -> bytes:
    """Anteprima veloce per la GUI: JPEG già alla larghezza dello schermo (0 = piena)."""
    import io
    res = project.rendered()
    buf = io.BytesIO()
    res.preview(width).save(buf, "JPEG", quality=quality)
    return buf.getvalue()

def export(project: Project, path: str, quality: int = 90, max_bytes: Optional[int] = 2_000_000,
           artboard: Optional[str] = None) -> dict:
    """Esporta in base all'estensione: .jpg/.png (raster), .pdf/.svg (vettoriali: testo e forme restano
    vettori, le foto sono incorporate). Per JPG abbassa la qualità finché il file sta sotto max_bytes
    (limite YouTube 2 MB; None = nessun limite).
    artboard: id o nome di una tavola = solo quella; "all" = tutte: un PDF con una pagina per tavola, oppure un
    file per tavola (nome_tavola.png ...). Senza tavole o senza artboard si esporta l'intero canvas."""
    import io
    out = Path(path).expanduser()
    if not out.is_absolute():
        out = project.path / out
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = project.doc
    abs_ = []
    if artboard == "all":
        abs_ = list(doc.artboards)
        if not abs_:
            raise OpError("il documento non ha tavole (add_artboard)")
    elif artboard:
        try:
            abs_ = [doc.artboard(artboard)]
        except KeyError as e:
            raise OpError(str(e))
    regions = [(a.x, a.y, a.width, a.height) for a in abs_]
    if out.suffix.lower() in (".mp4", ".webm", ".gif", ".mov"):
        from .. import motion
        try:
            return motion.export_video(project, out)
        except RuntimeError as e:
            raise OpError(str(e))
    if out.suffix.lower() == ".pdf":
        from .. import vector
        with project.lock:
            return vector.export_pdf(project, out, regions=regions or None)
    if len(abs_) > 1:  # un file per tavola
        import re as _re
        files = []
        for a in abs_:
            slug = _re.sub(r"[^\w-]+", "_", (a.name or a.id)).strip("_") or a.id
            files.append(export(project, str(out.with_name(f"{out.stem}_{slug}{out.suffix}")), quality, max_bytes,
                                a.id))
        return {"files": [f["path"] for f in files], "tavole": len(files)}
    if out.suffix.lower() == ".svg":
        from .. import vector
        with project.lock:
            return vector.export_svg(project, out, region=regions[0] if regions else None)
    with project.lock:
        im = R.render(project.doc, project.resolve).to_pil()
    if regions:
        x, y, w, h = regions[0]
        im = im.crop((int(round(x)), int(round(y)), int(round(x + w)), int(round(y + h))))
    gen = generated_info(project)
    note = None
    if gen:
        note = (f"Contiene pixel generati ({gen['percent']}% dell'immagine): " +
                "; ".join(f"{g['backend']}/{g['model']} '{g['prompt']}' seed {g['seed']}" for g in gen["layers"]))
    if out.suffix.lower() in (".jpg", ".jpeg"):
        q = quality
        while True:
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=q, **({"comment": note.encode()} if note else {}))
            if not max_bytes or buf.tell() <= max_bytes or q <= 40:
                break
            q -= 5
        out.write_bytes(buf.getvalue())
        return {"path": str(out), "bytes": out.stat().st_size, "quality": q, **({"generated": gen} if gen else {})}
    if note and out.suffix.lower() == ".png":
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        info.add_text("iae:generated", json.dumps(gen, ensure_ascii=False))
        info.add_text("Comment", note)
        im.save(out, pnginfo=info)
    else:
        im.save(out)
    return {"path": str(out), "bytes": out.stat().st_size, **({"generated": gen} if gen else {})}

def generated_info(project: Project) -> Optional[dict]:
    """Quanta parte dell'immagine finale è generata, e da cosa (None se niente)."""
    from .. import generative as GEN
    W, H = project.doc.canvas.width, project.doc.canvas.height

    def alpha(layer):
        L, _ = R.render_layer(layer, project.resolve, W, H)
        return L[..., 3]
    with project.lock:
        return GEN.generated_summary(project.doc, alpha)

def op_catalog() -> list[dict]:
    """Elenco delle operazioni con schema dei parametri (per agenti e documentazione)."""
    import inspect
    from pydantic import create_model
    out = []
    for name, fn in OPS.items():
        sig = inspect.signature(fn._raw)
        fields = {}
        for pname, p in list(sig.parameters.items())[1:]:
            ann = p.annotation if p.annotation is not inspect._empty else Any
            default = ... if p.default is inspect._empty else p.default
            fields[pname] = (ann, default)
        M = create_model(f"{name}_params", **fields)
        from ..catalog import info
        out.append({"name": name, **info(name), "description": (fn.__doc__ or "").strip(),
                    "parameters": M.model_json_schema()})
    return out


# ---------------------------------------------------------------- forme: booleane, ripetizioni, simmetrie
