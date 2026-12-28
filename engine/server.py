"""Server HTTP + WebSocket: unico punto di accesso per GUI e agenti.

Avvio:  python -m engine.server --project progetti/demo.iae [--port 8765]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import design, ops, styles, vision
from .project import PACKAGE_ROOT, Project

app = FastAPI(title="Image Agentic Engine")
STATE: dict = {"project": None}
_clients: set[WebSocket] = set()
_png_cache: dict[tuple, bytes] = {}


def P() -> Project:
    if STATE["project"] is None:
        raise HTTPException(409, "nessun progetto aperto: usa POST /api/project/open")
    return STATE["project"]


async def broadcast(msg: dict) -> None:
    dead = []
    for ws in list(_clients):
        try:
            await ws.send_text(json.dumps(msg))
        except Exception:
            dead.append(ws)
    for ws in dead:
        _clients.discard(ws)


def _err(e: Exception, code=400):
    return JSONResponse({"ok": False, "error": str(e)}, status_code=code)


# ---------------------------------------------------------------- progetto


@app.post("/api/project/open")
async def open_project(path: str = Body(...), create: bool = Body(True), width: int = Body(1280),
                       height: int = Body(720), background: str = Body("#000000"),
                       profile: str | None = Body(None)):
    try:
        p = Path(path).expanduser()
        if not p.suffix:
            p = p.with_suffix(".iae")
        if (p / "doc.json").exists():
            proj = Project.open(p)
        elif create:
            proj = Project.create(p, width=width, height=height, background=background, profile=profile)
        else:
            raise FileNotFoundError(f"progetto non trovato: {p}")
    except Exception as e:
        return _err(e)
    STATE["project"] = proj
    _png_cache.clear()
    await broadcast({"type": "project", "path": str(proj.path), "revision": proj.revision})
    return {"ok": True, "path": str(proj.path)}


@app.get("/api/doc")
def get_doc():
    p = P()
    return {"path": str(p.path), "revision": p.revision, "doc": p.doc.model_dump()}


@app.get("/api/ops")
def list_ops():
    return ops.op_catalog()


@app.get("/api/history")
def history(limit: int = 100):
    return P().history(limit)


# ---------------------------------------------------------------- modifiche


async def _after_change(result: dict, author: str, op_name: str):
    await broadcast({"type": "changed", "revision": P().revision, "author": author, "op": op_name})
    return result


@app.post("/api/op")
async def do_op(payload: dict = Body(...)):
    name = payload.get("op")
    params = payload.get("params") or {}
    author = payload.get("author") or "agent"
    try:
        result = await run_in_threadpool(ops.apply_op, P(), name, params, author)
    except ops.OpError as e:
        return _err(e)
    if payload.get("with_doc"):
        result = {**result, "doc": P().doc.model_dump()}
    return await _after_change(result, author, name)


@app.post("/api/undo")
async def undo(author: str = Body("agent", embed=True)):
    p = P()
    ok = p.undo()
    if ok:
        p.log("undo", {}, author)
    return await _after_change({"ok": ok, "revision": p.revision}, author, "undo")


@app.post("/api/redo")
async def redo(author: str = Body("agent", embed=True)):
    p = P()
    ok = p.redo()
    if ok:
        p.log("redo", {}, author)
    return await _after_change({"ok": ok, "revision": p.revision}, author, "redo")


@app.post("/api/upload")
async def upload(request: Request, filename: str, author: str = "human"):
    """Corpo = byte dell'immagine. La copia in assets/ e la importa come livello."""
    p = P()
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name) or "upload.png"
    dst = p.path / "assets" / safe
    i = 1
    while dst.exists():
        dst = p.path / "assets" / f"{Path(safe).stem}_{i}{Path(safe).suffix}"
        i += 1
    dst.write_bytes(await request.body())
    fit = "cover" if not p.doc.layers else "contain"
    try:
        result = await run_in_threadpool(ops.apply_op, p, "import_image", {"path": str(dst), "fit": fit}, author)
    except ops.OpError as e:
        return _err(e)
    return await _after_change(result, author, "import_image")


# ---------------------------------------------------------------- lettura


@app.get("/api/render.png")
async def render_png(scale: float = 1.0):
    p = P()
    scale = max(0.05, min(2.0, scale))
    key = (str(p.path), p.revision, scale)
    if key not in _png_cache:
        if len(_png_cache) > 16:
            _png_cache.clear()
        _png_cache[key] = await run_in_threadpool(ops.render_png, p, scale)
    return Response(_png_cache[key], media_type="image/png", headers={"Cache-Control": "no-store"})


_memo: dict = {}


async def _per_revision(name: str, fn, *args):
    """Calcolo memorizzato per (progetto, revisione): GUI e agente non rifanno lo stesso lavoro."""
    p = P()
    key = (name, str(p.path), p.revision) + tuple(args)
    if key not in _memo:
        if len(_memo) > 64:
            _memo.clear()
        _memo[key] = await run_in_threadpool(fn, p, *args)
    return _memo[key]


@app.get("/api/catalog")
def get_catalog():
    from . import catalog
    return catalog.overview()


@app.get("/api/inspect")
async def inspect_doc():
    return await _per_revision("inspect", vision.inspect)


@app.get("/api/critique")
async def critique():
    return await _per_revision("critique", design.critique)


@app.get("/api/eye")
async def eye_analysis():
    from . import eye
    return await _per_revision("eye", eye.analyze)


@app.get("/api/view.jpg")
async def view_jpg(w: int = 0, q: int = 82):
    """Anteprima veloce per la GUI: JPEG già alla larghezza richiesta (px del dispositivo)."""
    data = await _per_revision("view", ops.render_preview_jpeg, max(0, min(w, 4096)), max(40, min(q, 95)))
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/look")
async def look(width: int = 900, region: str = "", labels: bool = True, guides: bool = True, grid: int = 0):
    from . import eye
    reg = [float(v) for v in region.split(",")] if region else None
    try:
        data = await run_in_threadpool(eye.look, P(), max(200, min(width, 2400)), reg, labels, guides, grid)
    except Exception as e:
        return _err(e)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/frame.jpg")
async def frame_jpg(t: float = 0.0, w: int = 900):
    """Un fotogramma del video all'istante t (secondi)."""
    from . import motion
    p = P()
    key = ("frame", str(p.path), p.revision, round(t, 3), w)
    if key not in _memo:
        if len(_memo) > 64:
            _memo.clear()
        _memo[key] = await run_in_threadpool(motion.frame_jpeg, p, t, max(64, min(w, 2400)))
    return Response(_memo[key], media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/filmstrip")
async def filmstrip(n: int = 8, width: int = 260, start: float = 0.0, end: float | None = None):
    from . import motion
    try:
        data = await run_in_threadpool(motion.filmstrip, P(), n, max(80, min(width, 600)), start, end)
    except Exception as e:
        return _err(e)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/batch")
async def batch(steps: list = Body(...), author: str = Body("agent")):
    try:
        result = await run_in_threadpool(ops.apply_batch, P(), steps, author)
    except ops.OpError as e:
        return _err(e)
    return await _after_change(result, author, "batch")


@app.post("/api/try")
async def try_ops(steps: list = Body(...), width: int = Body(900)):
    """Prova i passi senza applicarli: restituisce l'anteprima JPEG (risultati nell'header X-IAE-Results)."""
    def run():
        res, results, _ = ops.try_steps(P(), steps)
        import io
        buf = io.BytesIO()
        res.preview(max(100, min(width, 2400))).save(buf, "JPEG", quality=85)
        return buf.getvalue(), results
    try:
        data, results = await run_in_threadpool(run)
    except ops.OpError as e:
        return _err(e)
    return Response(data, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store", "X-IAE-Results": json.dumps(results, ensure_ascii=True)[:6000]})


@app.post("/api/compare")
async def compare(variants: list = Body(...), width: int = Body(480)):
    try:
        data, report = await run_in_threadpool(ops.compare_sheet, P(), variants, max(160, min(width, 900)))
    except ops.OpError as e:
        return _err(e)
    return Response(data, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store", "X-IAE-Report": json.dumps(report, ensure_ascii=True)[:6000]})


@app.get("/api/poses")
async def poses(layer_id: str):
    try:
        return await run_in_threadpool(vision.poses_on_canvas, P(), layer_id)
    except Exception as e:
        return _err(e)


@app.get("/api/thumbs.png")
async def thumbs():
    data = await run_in_threadpool(design.preview_sheet, P())
    return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/profiles")
def list_profiles():
    from . import profiles
    return profiles.catalog()


@app.get("/api/styles")
def text_styles():
    return styles.style_names()


@app.get("/api/generative/status")
def generative_status():
    from . import generative
    return generative.status()


@app.get("/api/design_guide")
def design_guide(profile: str | None = None):
    try:
        prof = profile or design.doc_profile(P().doc)[0]
    except HTTPException:
        prof = profile
    return {"guide": design.design_guide(prof)}


@app.post("/api/formats")
async def formats(formats: list[str] = Body(["youtube_thumbnail", "instagram_post", "instagram_story"], embed=True)):
    try:
        return await run_in_threadpool(design.export_formats, P(), formats)
    except Exception as e:
        return _err(e)


@app.post("/api/export")
async def export(path: str = Body(...), quality: int = Body(90)):
    try:
        prof = design.doc_profile(P().doc)[0]
        mb = 2_000_000 if prof == "youtube_thumbnail" else None
        r = await run_in_threadpool(ops.export, P(), path, quality, mb)
        p = P()
        out = Path(r["path"]).resolve() if isinstance(r, dict) and r.get("path") else None
        if out is not None and p.path.resolve() in out.parents:
            r["rel"] = out.relative_to(p.path.resolve()).as_posix()
        return r
    except Exception as e:
        return _err(e)


@app.get("/api/file")
def get_file(path: str, download: bool = False):
    """Serve un file del progetto (miniature nella GUI; con download=1 lo fa scaricare dal browser)."""
    p = P()
    f = (p.path / path).resolve()
    if p.path.resolve() not in f.parents or not f.exists():
        raise HTTPException(404)
    if download:
        return FileResponse(f, filename=f.name)
    return FileResponse(f)


# ---------------------------------------------------------------- websocket + GUI


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    _clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _clients.discard(ws)


@app.get("/")
def index():
    return FileResponse(PACKAGE_ROOT / "gui" / "index.html")


app.mount("/gui", StaticFiles(directory=PACKAGE_ROOT / "gui"), name="gui")


def main():
    ap = argparse.ArgumentParser(description="Image Agentic Engine server")
    ap.add_argument("--project", default=os.environ.get("IAE_PROJECT", "progetti/demo.iae"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("IAE_PORT", 8765)))
    a = ap.parse_args()
    STATE["project"] = Project.open_or_create(a.project)
    print(f"Progetto: {STATE['project'].path}")
    print(f"GUI:      http://{a.host}:{a.port}/")
    import uvicorn
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
