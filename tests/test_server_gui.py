"""Test d'integrazione: server HTTP, strumenti MCP (contro un server vero) e GUI (con un browser vero).

- server + MCP: girano sempre (serve solo un processo uvicorn locale)
- GUI: marcati `gui`, saltati se playwright o il browser non ci sono
  (pip install -e ".[gui-test]" && python -m playwright install chromium)
- prestazioni: documento grande con soglie larghe, pensate per qualunque portatile
"""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from engine.ops import apply_op
from engine.project import Project

ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _make_project(path: Path) -> Project:
    p = Project.create(path, width=800, height=600, background="#1E2A38")
    img = np.zeros((300, 400, 3), np.uint8)
    img[:] = (220, 120, 40)
    img[100:200, 150:250] = (30, 160, 220)
    Image.fromarray(img).save(path.parent / "foto.png")
    apply_op(p, "import_image", {"path": str(path.parent / "foto.png")})
    apply_op(p, "scale_layer", {"layer_id": "img1", "factor": 0.8})
    apply_op(p, "add_text", {"text": "TITOLO", "x": 60, "y": 420, "size": 64, "color": "#FFFFFF"})
    apply_op(p, "add_text", {"text": "sottotitolo", "x": 63, "y": 500, "size": 28, "color": "#DDDDDD"})
    apply_op(p, "add_shape", {"shape": "rect", "x": 600, "y": 60, "width": 140, "height": 60, "fill": "#E11D2E"})
    return p


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    d = tmp_path_factory.mktemp("srv")
    _make_project(d / "t.iae")
    port = _free_port()
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    proc = subprocess.Popen([sys.executable, "-m", "engine.server", "--project", str(d / "t.iae"), "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    import httpx
    url = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(url + "/api/doc", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        if proc.poll() is not None:
            raise RuntimeError(proc.stderr.read().decode(errors="replace"))
        time.sleep(0.25)
    else:
        proc.kill()
        raise RuntimeError("il server non parte")
    yield url
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


@pytest.fixture(scope="module")
def mcp(server):
    os.environ["IAE_URL"] = server
    import importlib
    import engine.mcp_server as m
    m = importlib.reload(m)  # rilegge IAE_URL
    return m


# ---------------------------------------------------------------- server HTTP

def test_http_op_view_and_errors(server):
    import httpx
    r = httpx.post(server + "/api/op", json={"op": "move_layer", "params": {"layer_id": "text1", "dx": 4},
                                             "author": "human", "with_doc": True}).json()
    assert r["ok"] and r["doc"]["layers"]
    v = httpx.get(server + "/api/view.jpg", params={"w": 400})
    assert v.headers["content-type"] == "image/jpeg" and Image.open(__import__("io").BytesIO(v.content)).width == 400
    e = httpx.post(server + "/api/op", json={"op": "move_layer", "params": {"layer_id": "nessuno"}})
    assert e.status_code >= 400 and "nessuno" in e.text
    assert httpx.get(server + "/api/file", params={"path": "../../etc/passwd"}).status_code == 404
    cat = httpx.get(server + "/api/catalog").json()
    assert any(c["id"] == "livelli" for c in cat["categories"])


# ---------------------------------------------------------------- strumenti MCP

def test_mcp_tools_end_to_end(mcp):
    import asyncio
    names = {t.name for t in asyncio.run(mcp.mcp.list_tools())}
    for n in ("batch", "try_ops", "compare", "look", "eye", "catalog", "critique", "move_layer", "animate_preset"):
        assert n in names
    r = json.loads(mcp.batch([{"op": "add_text", "params": {"text": "NUOVO", "x": 400, "y": 300, "size": 30}},
                              {"op": "move_layer", "params": {"layer_id": "$0.layer_id", "dx": 10}}]))
    assert r["ok"] and len(r["results"]) == 2
    e = json.loads(mcp.eye())
    assert any(n["b"] in ("text2", "text1") for n in e["alignment"]["near_misses"])  # 3 px di scarto voluti
    for img in (mcp.look(width=400), mcp.look(width=300, region=[0, 0, 400, 300]),
                mcp.compare([{"label": "rosso", "steps": [{"op": "set_canvas", "params": {"background": "#F00"}}]}], 200),
                mcp.try_ops([{"op": "move_layer", "params": {"layer_id": "img1", "dx": 50}}], 300),
                mcp.render_preview(0.25)):
        assert img.data[:2] == b"\xff\xd8"
    cat = json.loads(mcp.catalog())
    assert sum(len(c["ops"]) for c in cat["categories"]) >= 70
    assert json.loads(mcp.batch([{"op": "reorder", "params": {"layer_id": "img1", "position": "top"}}]))["ok"]  # nome vecchio
    with pytest.raises(RuntimeError):
        mcp.look(width=400, region=["x"])  # errore leggibile, non un crash del server


# ---------------------------------------------------------------- prestazioni

def test_large_document_stays_responsive(tmp_path):
    """120 livelli e una foto da 4000 px: spostare un livello resta veloce grazie al render incrementale."""
    p = Project.create(tmp_path / "big.iae", width=2000, height=2000, background="#FFFFFF")
    rng = np.random.default_rng(0)
    big = (rng.random((3000, 4000, 3)) * 255).astype(np.uint8)
    Image.fromarray(big).save(tmp_path / "big.png")
    apply_op(p, "import_image", {"path": str(tmp_path / "big.png")})
    from engine.ops import apply_batch
    steps = []
    for i in range(60):
        steps.append({"op": "add_shape", "params": {"shape": "rect", "x": 20 + (i % 10) * 190, "y": 20 + (i // 10) * 300,
                                                    "width": 150, "height": 80, "fill": "#%06X" % (i * 99991 % 0xFFFFFF)}})
        steps.append({"op": "add_text", "params": {"text": f"voce {i}", "x": 30 + (i % 10) * 190, "y": 120 + (i // 10) * 300,
                                                   "size": 24, "color": "#111111"}})
    apply_batch(p, steps)
    assert len(p.doc.layers) == 121
    t = time.perf_counter()
    p.rendered()
    cold = time.perf_counter() - t
    times = []
    for _ in range(3):
        apply_op(p, "move_layer", {"layer_id": "text60", "dx": 3})
        t = time.perf_counter()
        p.rendered()
        times.append(time.perf_counter() - t)
    warm = min(times)
    assert warm < cold and warm < 2.0, (cold, times)


# ---------------------------------------------------------------- GUI con un browser vero

def _browser():
    pw = pytest.importorskip("playwright.sync_api")
    try:
        ctx = pw.sync_playwright().start()
        exe = os.environ.get("IAE_CHROME")
        b = ctx.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else ctx.chromium.launch()
    except Exception as e:  # browser non installato
        pytest.skip(f"browser non disponibile: {e}")
    return ctx, b


@pytest.mark.gui
def test_gui_select_nudge_undo_and_export(server, tmp_path):
    ctx, b = _browser()
    try:
        pg = b.new_page(viewport={"width": 1400, "height": 900}, accept_downloads=True)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(server + "/")
        pg.wait_for_selector("#layers li")
        pg.wait_for_function("typeof state !== 'undefined' && state.info && state.doc")
        pg.evaluate("select('text1')")
        x0 = pg.evaluate("state.doc.layers.find(l => l.id === 'text1').transform.x")
        ops_sent = []
        pg.on("request", lambda r: "/api/op" in r.url and ops_sent.append(r.url))
        for _ in range(5):
            pg.keyboard.press("ArrowRight")
        pg.wait_for_function(f"state.doc.layers.find(l => l.id === 'text1').transform.x === {x0} + 5", timeout=10000)
        assert len(ops_sent) == 1  # cinque frecce = una sola operazione
        pg.keyboard.press("Control+z")
        pg.wait_for_function(f"state.doc.layers.find(l => l.id === 'text1').transform.x === {x0}", timeout=10000)
        with pg.expect_download(timeout=30000) as dl:
            pg.select_option("#exportSel", "png")
        assert dl.value.suggested_filename.endswith(".png")
        pg.keyboard.press("?")
        assert pg.is_visible("#help")
        assert not errors, errors
    finally:
        b.close()
        ctx.stop()
