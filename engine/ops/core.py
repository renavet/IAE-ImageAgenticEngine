"""Registro delle operazioni, apply_op, batch, prove senza applicare, confronti e helper comuni."""
from __future__ import annotations

import copy
from typing import Callable
from pydantic import ValidationError, validate_call
from .. import render as R
from ..model import Document
from ..project import Project


OPS: dict[str, Callable] = {}

class OpError(Exception):
    """Errore leggibile dall'agente."""

def op(fn):
    wrapped = validate_call(fn, config={"arbitrary_types_allowed": True})
    OPS[fn.__name__] = wrapped
    wrapped.__doc__ = fn.__doc__
    wrapped.__name__ = fn.__name__
    wrapped._raw = fn
    return wrapped

def _unknown(name: str) -> OpError:
    import difflib
    near = difflib.get_close_matches(name, list(OPS), n=3, cutoff=0.6)
    hint = f" Forse: {', '.join(near)}." if near else " Elenco per categoria: catalog."
    return OpError(f"operazione sconosciuta '{name}'.{hint}")

def apply_op(project: Project, name: str, params: dict | None = None, author: str = "agent") -> dict:
    from ..catalog import resolve
    name, warn = resolve(name)
    if name not in OPS:
        raise _unknown(name)
    params = params or {}
    with project.lock:
        before = project.doc.model_copy(deep=True)
        project.checkpoint()
        try:
            result = OPS[name](project, **params) or {}
            # rivalida l'intero documento: nessuno stato invalido può essere salvato
            project.doc = Document.model_validate(project.doc.model_dump())
        except (ValidationError, KeyError, ValueError, FileNotFoundError, OpError) as e:
            project.doc = before
            project._undo.pop()
            raise OpError(_clean_error(e)) from e
        except Exception:
            project.doc = before
            project._undo.pop()
            raise
        project.commit()
        project.log(name, params, author, result)
        out = {"ok": True, "revision": project.revision, **result}
        if warn:
            out["deprecated"] = warn
        return out

_REF = __import__("re").compile(r"^\$(\d+)\.([A-Za-z_][\w]*)$")

def _resolve_refs(obj, results: list[dict]):
    """"$2.layer_id" = il campo layer_id del risultato del passo 2 (contando da 0)."""
    if isinstance(obj, str):
        m = _REF.match(obj)
        if m:
            i, key = int(m.group(1)), m.group(2)
            if i >= len(results):
                raise OpError(f"riferimento {obj}: il passo {i} non è ancora stato eseguito")
            if key not in results[i]:
                raise OpError(f"riferimento {obj}: il passo {i} non restituisce '{key}' (ha {sorted(results[i])})")
            return results[i][key]
        return obj
    if isinstance(obj, list):
        return [_resolve_refs(v, results) for v in obj]
    if isinstance(obj, dict):
        return {k: _resolve_refs(v, results) for k, v in obj.items()}
    return obj

def _run_steps(project: Project, steps: list[dict]) -> list[dict]:
    """Esegue i passi sul documento in memoria (senza salvare né loggare). Solleva OpError col numero del passo."""
    results: list[dict] = []
    from ..catalog import resolve
    for i, st in enumerate(steps):
        name = st.get("op") if isinstance(st, dict) else None
        if isinstance(name, str):
            name = resolve(name)[0]
        if name not in OPS:
            raise OpError(f"passo {i}: {_unknown(str(name))}")
        if name in NOT_BATCHABLE:
            raise OpError(f"passo {i}: '{name}' non si può usare dentro batch/try")
        try:
            params = _resolve_refs(st.get("params") or {}, results)
            r = OPS[name](project, **params) or {}
            project.doc = Document.model_validate(project.doc.model_dump())
        except OpError as e:
            raise OpError(f"passo {i} ({name}): {e}") from e
        except (ValidationError, KeyError, ValueError, FileNotFoundError) as e:
            raise OpError(f"passo {i} ({name}): {_clean_error(e)}") from e
        results.append(r)
    return results

NOT_BATCHABLE = {"make_variants", "export_print", "judge_svg"}  # scrivono file fuori dal documento

def apply_batch(project: Project, steps: list[dict], author: str = "agent") -> dict:
    """Più operazioni in un colpo solo: o riescono tutte o il documento resta com'era. Un solo passo
    di annulla. Nei parametri "$N.campo" prende un valore dal risultato del passo N (es. "$0.layer_id")."""
    if not steps:
        raise OpError("batch vuoto")
    with project.lock:
        before = project.doc.model_copy(deep=True)
        project.checkpoint()
        try:
            results = _run_steps(project, steps)
        except Exception:
            project.doc = before
            project._undo.pop()
            raise
        project.commit()
        project.log("batch", {"steps": steps}, author, {"n": len(steps)})
        return {"ok": True, "revision": project.revision, "results": results}

def try_steps(project: Project, steps: list[dict]):
    """Applica i passi a una copia, restituisce (RenderResult, risultati, documento provato) e rimette tutto
    com'era: niente salvataggio, niente cronologia, revisione invariata."""
    with project.lock:
        saved = project.doc
        project.doc = saved.model_copy(deep=True)
        try:
            results = _run_steps(project, steps)
            doc = project.doc
            res = R.render(doc, project.resolve)
        finally:
            project.doc = saved
    return res, results, doc

def compare_sheet(project: Project, variants: list[dict], width: int = 480) -> tuple[bytes, list[dict]]:
    """Foglio di confronto: una miniatura per variante (ognuna {"label", "steps"}), con lo stato attuale
    come prima casella. Restituisce (JPEG, esito per variante)."""
    import io
    from PIL import Image, ImageDraw, ImageFont
    from ..project import PACKAGE_ROOT
    tiles, report = [("attuale", project.rendered().preview(width), None)], []
    for i, v in enumerate(variants):
        label = v.get("label") or f"variante {i + 1}"
        try:
            res, _, _ = try_steps(project, v.get("steps") or [])
            tiles.append((label, res.preview(width), None))
            report.append({"label": label, "ok": True})
        except Exception as e:
            ph = Image.new("RGB", tiles[0][1].size, (60, 20, 20))
            tiles.append((label, ph, str(e)))
            report.append({"label": label, "ok": False, "error": str(e)})
    cols = min(len(tiles), 3 if width <= 520 else 2)
    tw, th = tiles[0][1].size
    rows = -(-len(tiles) // cols)
    pad, bar = 12, 30
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + bar + pad) + pad), (28, 28, 30))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(str(PACKAGE_ROOT / "fonts" / "Poppins-Bold.ttf"), 16)
    except Exception:
        font = ImageFont.load_default()
    for k, (label, im, err) in enumerate(tiles):
        x, y = pad + (k % cols) * (tw + pad), pad + (k // cols) * (th + bar + pad)
        d.text((x, y + 4), f"{k}. {label}", fill=(240, 240, 240), font=font)
        sheet.paste(im, (x, y + bar))
        if err:
            import textwrap
            for li, line in enumerate(textwrap.wrap(err, max(12, tw // 9))[:12]):
                d.text((x + 8, y + bar + 8 + li * 20), line, fill=(255, 180, 180), font=font)
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    return buf.getvalue(), report

def _clean_error(e: Exception) -> str:
    if isinstance(e, ValidationError):
        parts = []
        for err in e.errors()[:5]:
            loc = ".".join(str(x) for x in err["loc"])
            parts.append(f"{loc}: {err['msg']}")
        return "parametri non validi -> " + "; ".join(parts)
    if isinstance(e, KeyError):
        return str(e.args[0]) if e.args else str(e)
    return str(e)

def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out

def _replace_layer(project: Project, layer_id: str, data: dict):
    doc = project.doc
    i = doc.index(layer_id)
    from pydantic import TypeAdapter
    from ..model import Layer
    doc.layers[i] = TypeAdapter(Layer).validate_python(data)
    return doc.layers[i]


# ================================================================ documento

def _content_size(project: Project, layer) -> tuple[int, int]:
    u8 = R.content_for(layer, project.resolve, project.doc.canvas.width, project.doc.canvas.height)
    return u8.shape[1], u8.shape[0]


# ================================================================ non modificanti
