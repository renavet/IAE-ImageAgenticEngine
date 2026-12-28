"""Animazione: keyframe sui livelli, render di un fotogramma, export video con ffmpeg.

Il documento resta la verità: un video è lo stesso documento più una timeline (durata, fps) e dei keyframe
sui livelli. Ogni fotogramma è il documento "valutato" all'istante t e passa dallo stesso renderer delle
immagini (stesso risultato al pixel). I livelli fermi restano in cache e la composizione sotto al primo
livello animato si riusa da un fotogramma all'altro.

Proprietà animabili (valori relativi, così un preset funziona su qualunque livello):
  dx, dy      spostamento in px rispetto alla posizione del livello
  scale       moltiplicatore della scala (attorno al centro del livello)
  rotation    gradi aggiunti (attorno al centro)
  opacity     moltiplicatore dell'opacità
  blur        sfocatura in px aggiunta
  reveal      0..1: parte del testo visibile (macchina da scrivere), solo livelli di testo
  x, y        posizione assoluta (sostituisce quella del livello)
"""
from __future__ import annotations

import io
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import render as R
from .model import Document
from .project import PACKAGE_ROOT, Project

PROPS = ("dx", "dy", "scale", "rotation", "opacity", "blur", "reveal", "x", "y")
DEFAULT_OF = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "rotation": 0.0, "opacity": 1.0, "blur": 0.0, "reveal": 1.0}


# ---------------------------------------------------------------- easing

def _back_out(p, s=1.70158):
    p -= 1
    return p * p * ((s + 1) * p + s) + 1


def _elastic_out(p):
    if p in (0, 1):
        return p
    return 2 ** (-10 * p) * math.sin((p * 10 - 0.75) * (2 * math.pi) / 3) + 1


def _bounce_out(p):
    n, d = 7.5625, 2.75
    if p < 1 / d:
        return n * p * p
    if p < 2 / d:
        p -= 1.5 / d
        return n * p * p + 0.75
    if p < 2.5 / d:
        p -= 2.25 / d
        return n * p * p + 0.9375
    p -= 2.625 / d
    return n * p * p + 0.984375


EASE = {
    "linear": lambda p: p,
    "ease_in": lambda p: p * p * p,
    "ease_out": lambda p: 1 - (1 - p) ** 3,
    "ease_in_out": lambda p: 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2,
    "back_out": _back_out,
    "elastic_out": _elastic_out,
    "bounce_out": _bounce_out,
    "hold": lambda p: 0.0,
}


def value_at(keys: list, t: float, default: float):
    """Valore di una traccia all'istante t. keys = [{"t", "v", "ease"}] ordinate; l'ease è quello del tratto
    che ARRIVA al keyframe (come in After Effects "verso questo punto")."""
    if not keys:
        return default
    if t <= keys[0].t:
        return keys[0].v
    for a, b in zip(keys, keys[1:]):
        if t <= b.t:
            span = b.t - a.t
            p = 0.0 if span <= 0 else (t - a.t) / span
            e = EASE.get(b.ease, EASE["ease_in_out"])(min(1.0, max(0.0, p)))
            return a.v + (b.v - a.v) * e
    return keys[-1].v


# ---------------------------------------------------------------- valutazione

def is_animated(doc: Document) -> bool:
    return any(getattr(l, "keyframes", None) for l in doc.layers)


def duration(doc: Document) -> float:
    if doc.timeline:
        return doc.timeline.duration
    last = [k.t for l in doc.layers for ks in (l.keyframes or {}).values() for k in ks]
    return max(last) if last else 0.0


def frame_doc(doc: Document, t: float, resolve) -> Document:
    """Il documento all'istante t (copia leggera: si ricreano solo i livelli animati)."""
    if not is_animated(doc):
        return doc
    W, H = doc.canvas.width, doc.canvas.height
    group_off: dict[str, tuple[float, float]] = {}
    for l in doc.layers:  # i gruppi animano i membri con dx/dy (e l'opacità passa da effective)
        if l.type == "group" and l.keyframes:
            group_off[l.id] = (value_at(l.keyframes.get("dx", []), t, 0.0), value_at(l.keyframes.get("dy", []), t, 0.0))
    layers = []
    byid = {l.id: l for l in doc.layers}
    for l in doc.layers:
        kf = l.keyframes or {}
        gdx = gdy = 0.0
        g = l.group
        seen = set()
        while g and g in byid and g not in seen:
            seen.add(g)
            ox, oy = group_off.get(g, (0.0, 0.0))
            gdx, gdy = gdx + ox, gdy + oy
            g = byid[g].group
        if not kf and not gdx and not gdy:
            layers.append(l)
            continue
        v = {p: value_at(kf.get(p, []), t, DEFAULT_OF.get(p, 0.0)) for p in PROPS if p in kf}
        tr = l.transform
        upd: dict = {}
        x = v.get("x", tr.x) + v.get("dx", 0.0) + gdx
        y = v.get("y", tr.y) + v.get("dy", 0.0) + gdy
        scale = tr.scale
        if "scale" in v and l.type != "group":
            m = max(1e-3, v["scale"])
            try:  # scala attorno al centro: serve la misura del contenuto (dalla cache del livello)
                w0, h0 = R.render_layer_crop(l.model_copy(update={"keyframes": None}), resolve, W, H)[3].content_size
            except Exception:
                w0 = h0 = 0
            scale = tr.scale * m
            x -= w0 * (scale - tr.scale) / 2
            y -= h0 * (scale - tr.scale) / 2
        upd["transform"] = tr.model_copy(update={"x": x, "y": y, "scale": scale,
                                                 "rotation": tr.rotation + v.get("rotation", 0.0)})
        if "opacity" in v:
            upd["opacity"] = float(min(1.0, max(0.0, l.opacity * v["opacity"])))
        if "blur" in v and v["blur"] > 0.05:
            upd["adjust"] = l.adjust.model_copy(update={"blur": l.adjust.blur + v["blur"]})
        if "reveal" in v and l.type == "text":
            n = len(l.text)
            k = int(round(max(0.0, min(1.0, v["reveal"])) * n))
            if k:
                upd["text"] = l.text[:k]
            else:
                upd["visible"] = False
        upd["keyframes"] = None  # la copia è statica: la cache dei livelli la tratta come un livello normale
        layers.append(l.model_copy(update=upd))
    return doc.model_copy(update={"layers": layers})


_frame_ckpt: dict = {}


def render_frame(project: Project, t: float) -> R.RenderResult:
    with project.lock:
        fd = frame_doc(project.doc, t, project.resolve)
        ck = _frame_ckpt.setdefault(str(project.path), R.Checkpoints(max_entries=2))
        return R.render(fd, project.resolve, checkpoints=ck)


def frame_jpeg(project: Project, t: float, width: int = 900, quality: int = 85) -> bytes:
    buf = io.BytesIO()
    render_frame(project, t).preview(width).save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def filmstrip(project: Project, n: int = 8, width: int = 260, start: float = 0.0, end: float | None = None) -> bytes:
    """Foglio con n fotogrammi equidistanti (con l'istante): per giudicare il movimento senza un video."""
    doc = project.doc
    end = duration(doc) if end is None else end
    if end <= start:
        end = start + 1.0
    n = max(2, min(n, 24))
    ts = [start + (end - start) * i / (n - 1) for i in range(n)]
    tiles = [render_frame(project, t).preview(width) for t in ts]
    cols = min(n, 4 if width <= 300 else 3)
    rows = -(-n // cols)
    tw, th = tiles[0].size
    pad, bar = 8, 22
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + bar + pad) + pad), (24, 24, 26))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(str(PACKAGE_ROOT / "fonts" / "Poppins-Bold.ttf"), 14)
    except Exception:
        font = ImageFont.load_default()
    for i, (t, im) in enumerate(zip(ts, tiles)):
        x, y = pad + (i % cols) * (tw + pad), pad + (i // cols) * (th + bar + pad)
        d.text((x, y + 2), f"t = {t:.2f}s", fill=(235, 235, 235), font=font)
        sheet.paste(im, (x, y + bar))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    return buf.getvalue()


# ---------------------------------------------------------------- export

def ffmpeg_exe() -> str | None:
    """ffmpeg di sistema, altrimenti quello del pacchetto imageio-ffmpeg (extra [video], tutti i sistemi)."""
    ff = shutil.which("ffmpeg")
    if ff:
        return ff
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def export_video(project: Project, out: Path, fps: int | None = None, width: int | None = None,
                 start: float = 0.0, end: float | None = None, crf: int = 20, best: bool = False) -> dict:
    """MP4 (H.264), WEBM (VP9), GIF o MOV (ProRes 4444 con trasparenza) in base all'estensione."""
    ff = ffmpeg_exe()
    if not ff:
        raise RuntimeError("ffmpeg non trovato: installalo (sudo apt install ffmpeg) oppure "
                           "pip install 'image-agentic-engine[video]'")
    doc = project.doc
    fps = int(fps or (doc.timeline.fps if doc.timeline else 30))
    end = duration(doc) if end is None else end
    if end <= start:
        raise RuntimeError("la timeline è vuota: imposta set_timeline(duration=...) o aggiungi keyframe")
    W, H = doc.canvas.width, doc.canvas.height
    ext = out.suffix.lower()
    tw = int(width or (min(W, 1080) if ext == ".gif" else W))
    th = max(2, round(H * tw / W))
    if ext in (".mp4", ".mov", ".webm"):  # yuv420p vuole misure pari
        tw, th = tw - tw % 2, th - th % 2
    nframes = max(1, int(round((end - start) * fps)))
    vin = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{tw}x{th}", "-r", str(fps), "-i", "-"]
    if ext == ".mp4":
        enc = ["-c:v", "libx264", "-preset", "slow" if best else "veryfast", "-crf", str(crf),
               "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    elif ext == ".webm":
        enc = ["-c:v", "libvpx-vp9", "-crf", str(crf + 10), "-b:v", "0", "-row-mt", "1", "-deadline",
               "good" if best else "realtime", "-pix_fmt", "yuv420p"]
    elif ext == ".gif":
        enc = ["-vf", "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a", "-loop", "0"]
    elif ext == ".mov":
        enc = ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le"]
        vin[3] = "rgba"
    else:
        raise RuntimeError(f"formato video non supportato: {ext} (usa .mp4, .webm, .gif, .mov)")
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([ff, "-y", "-loglevel", "error", *vin, *enc, str(out)], stdin=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    try:
        for i in range(nframes):
            t = start + i / fps
            res = render_frame(project, t)
            if ext == ".mov":
                im = res.to_pil(background_opaque=False).resize((tw, th), Image.LANCZOS)
            else:
                im = res.preview(tw)
                if im.size != (tw, th):
                    im = im.resize((tw, th), Image.BILINEAR)
            proc.stdin.write(im.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg: {err.strip()[-400:]}")
    return {"path": str(out), "bytes": out.stat().st_size, "frames": nframes, "fps": fps, "size": [tw, th],
            "seconds": round(nframes / fps, 3)}


# ---------------------------------------------------------------- preset

def preset_keys(preset: str, start: float, dur: float, distance: float, W: int, H: int, total: float) -> dict:
    """Keyframe di un movimento pronto. distance = px per gli scivolamenti (0 = automatico)."""
    s, e = start, start + dur
    d = distance or round(0.08 * max(W, H))
    k = lambda t, v, ease="ease_out": {"t": round(t, 4), "v": v, "ease": ease}
    P = {
        "fade_in": {"opacity": [k(s, 0), k(e, 1)]},
        "fade_out": {"opacity": [k(s, 1), k(e, 0, "ease_in")]},
        "slide_in_left": {"dx": [k(s, -d), k(e, 0)], "opacity": [k(s, 0), k(s + dur * 0.6, 1)]},
        "slide_in_right": {"dx": [k(s, d), k(e, 0)], "opacity": [k(s, 0), k(s + dur * 0.6, 1)]},
        "slide_in_up": {"dy": [k(s, d), k(e, 0)], "opacity": [k(s, 0), k(s + dur * 0.6, 1)]},
        "slide_in_down": {"dy": [k(s, -d), k(e, 0)], "opacity": [k(s, 0), k(s + dur * 0.6, 1)]},
        "slide_out_left": {"dx": [k(s, 0), k(e, -d, "ease_in")], "opacity": [k(s + dur * 0.4, 1), k(e, 0, "ease_in")]},
        "pop_in": {"scale": [k(s, 0.6), k(e, 1, "back_out")], "opacity": [k(s, 0), k(s + dur * 0.35, 1)]},
        "zoom_in": {"scale": [k(s, 1.25), k(e, 1)], "opacity": [k(s, 0), k(s + dur * 0.5, 1)]},
        "spin_in": {"rotation": [k(s, -25), k(e, 0, "back_out")], "scale": [k(s, 0.7), k(e, 1, "back_out")],
                    "opacity": [k(s, 0), k(s + dur * 0.4, 1)]},
        "drop_in": {"dy": [k(s, -d * 1.5), k(e, 0, "bounce_out")], "opacity": [k(s, 0), k(s + dur * 0.2, 1)]},
        "blur_in": {"blur": [k(s, 24), k(e, 0)], "opacity": [k(s, 0), k(e, 1)]},
        "typewriter": {"reveal": [k(s, 0, "linear"), k(e, 1, "linear")]},
        "ken_burns": {"scale": [k(0, 1.0, "linear"), k(total, 1.12, "linear")],
                      "dx": [k(0, 0, "linear"), k(total, -0.02 * W, "linear")]},
        "pulse": {"scale": [k(s, 1), k(s + dur / 2, 1.08, "ease_in_out"), k(e, 1, "ease_in_out")]},
        "shake": {"dx": [k(s + dur * i / 8, (8 if i % 2 else -8) * (1 - i / 8), "ease_in_out") for i in range(8)]
                  + [k(e, 0, "ease_out")]},
        "float": {"dy": [k(s + i * dur / 4, (-1) ** i * d * 0.15, "ease_in_out") for i in range(5)]},
    }
    if preset not in P:
        raise KeyError(f"preset '{preset}' sconosciuto. Disponibili: {sorted(P)}")
    return P[preset]


PRESETS = ("fade_in", "fade_out", "slide_in_left", "slide_in_right", "slide_in_up", "slide_in_down", "slide_out_left",
           "pop_in", "zoom_in", "spin_in", "drop_in", "blur_in", "typewriter", "ken_burns", "pulse", "shake", "float")
