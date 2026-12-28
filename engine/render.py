"""Renderer: Document -> immagine RGBA.

Pipeline per livello:
  contenuto (sprite RGBA) -> regolazioni -> warpAffine sul canvas (scala+rotazione+posizione)
  -> effetti (in pixel del canvas) -> opacità -> fusione.
Lavora in float32 premoltiplicato; i livelli sono grandi quanto il canvas.
"""
from __future__ import annotations

import json
import math
import os
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .model import Document, GradientLayer, ImageLayer, PathLayer, ShapeLayer, TextLayer

# ---------------------------------------------------------------- utilità


def parse_color(c: str | None) -> tuple[float, float, float, float]:
    """'#RGB', '#RRGGBB', '#RRGGBBAA' -> (r, g, b, a) in [0,1]."""
    if not c:
        return (0.0, 0.0, 0.0, 0.0)
    s = c.strip().lstrip("#")
    if len(s) in (3, 4):
        s = "".join(ch * 2 for ch in s)
    if len(s) == 6:
        s += "FF"
    if len(s) != 8:
        raise ValueError(f"colore non valido: {c!r} (usa #RRGGBB o #RRGGBBAA)")
    v = [int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4, 6)]
    return tuple(v)  # type: ignore[return-value]


def _gauss(a: np.ndarray, sigma: float) -> np.ndarray:
    """Sfocatura gaussiana; per raggi ampi lavora a 1/4 di risoluzione."""
    if sigma <= 0.3:
        return a
    if sigma > 12:
        h, w = a.shape[:2]
        small = cv2.resize(a, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (0, 0), sigma / 4)
        return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.GaussianBlur(a, (0, 0), sigma)


class _LRU(OrderedDict):
    def __init__(self, n=24):
        super().__init__()
        self.n = n

    def get_or(self, key, fn):
        if key in self:
            self.move_to_end(key)
            return self[key]
        v = fn()
        self[key] = v
        if len(self) > self.n:
            self.popitem(last=False)
        return v


_img_cache = _LRU()
_font_cache = _LRU(32)


def load_rgba(path: Path) -> np.ndarray:
    """Immagine come uint8 RGBA (con cache per percorso+mtime)."""
    key = (str(path), path.stat().st_mtime_ns)

    def _load():
        im = Image.open(path)
        im = _exif_transpose(im)
        return np.asarray(im.convert("RGBA")).copy()

    return _img_cache.get_or(key, _load)


def load_gray(path: Path) -> np.ndarray:
    key = ("L", str(path), path.stat().st_mtime_ns)
    return _img_cache.get_or(key, lambda: np.asarray(Image.open(path).convert("L")).copy())


def _exif_transpose(im):
    try:
        from PIL import ImageOps
        return ImageOps.exif_transpose(im)
    except Exception:
        return im


def get_font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return _font_cache.get_or((str(path), size), lambda: ImageFont.truetype(str(path), size))


# ---------------------------------------------------------------- contenuti


def _premul(rgba_u8: np.ndarray) -> np.ndarray:
    f = rgba_u8.astype(np.float32) / 255.0
    f[..., :3] *= f[..., 3:4]
    return f


def image_content(layer: ImageLayer, resolve) -> np.ndarray:
    src = load_rgba(resolve(layer.src))
    if layer.mask:
        m = load_gray(resolve(layer.mask))
        if m.shape[:2] != src.shape[:2]:
            m = cv2.resize(m, (src.shape[1], src.shape[0]), interpolation=cv2.INTER_LINEAR)
        src = src.copy()
        src[..., 3] = (src[..., 3].astype(np.uint16) * m // 255).astype(np.uint8)
    if layer.crop:
        x, y, w, h = layer.crop
        src = src[max(0, y):y + h, max(0, x):x + w]
    return src


def gradient_rgba(g, w: int, h: int) -> np.ndarray:
    """Gradiente come float32 RGBA *premoltiplicato* (h, w, 4)."""
    w, h = max(1, int(w)), max(1, int(h))
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    if g.kind == "linear":
        th = math.radians(g.angle)
        dx, dy = math.cos(th), math.sin(th)
        L = abs(w * dx) + abs(h * dy) or 1.0
        t = ((xs - w / 2) * dx + (ys - h / 2) * dy) / L + 0.5
    else:
        cx, cy = g.center[0] * w, g.center[1] * h
        r = g.radius * math.hypot(w, h) / 2
        t = np.hypot(xs - cx, ys - cy) / max(r, 1e-6)
    t = np.clip(t, 0, 1)
    stops = sorted(g.stops, key=lambda s: s[0])
    if len(stops) < 2:
        raise ValueError("un gradiente richiede almeno 2 stop")
    pos = np.array([s[0] for s in stops], np.float32)
    cols = np.array([parse_color(s[1]) for s in stops], np.float32)
    cols[:, :3] *= cols[:, 3:4]  # interpolazione premoltiplicata: niente aloni scuri verso il trasparente
    out = np.empty((h, w, 4), np.float32)
    for c in range(4):
        out[..., c] = np.interp(t, pos, cols[:, c])
    return out


def _unpremul_u8(pm: np.ndarray) -> np.ndarray:
    a = pm[..., 3:4]
    rgb = np.divide(pm[..., :3], a, out=np.zeros_like(pm[..., :3]), where=a > 1e-6)
    return (np.clip(np.concatenate([rgb, a], -1), 0, 1) * 255 + 0.5).astype(np.uint8)


def wrap_spans(text: str, measure, max_width: float | None) -> list[tuple[int, int]]:
    """A capo per parole. Restituisce (inizio, fine) degli indici di ogni riga in `text`."""
    spans: list[tuple[int, int]] = []
    pos = 0
    for para in text.split("\n"):
        start = pos
        if not max_width:
            spans.append((start, start + len(para)))
        else:
            words, i = [], 0
            for w in para.split(" "):
                words.append((start + i, start + i + len(w)))
                i += len(w) + 1
            ls, le = words[0]
            for ws, we in words[1:]:
                if measure(text[ls:we]) <= max_width:
                    le = we
                else:
                    spans.append((ls, le))
                    ls, le = ws, we
            spans.append((ls, le))
        pos = start + len(para) + 1
    return spans


def wrap_text(text: str, font, max_width: float | None) -> list[str]:
    return [text[a:b] for a, b in wrap_spans(text, font.getlength, max_width)]


def _rgba255(c):
    r, g, b, a = parse_color(c)
    return (int(r * 255 + .5), int(g * 255 + .5), int(b * 255 + .5), int(a * 255 + .5))


@dataclass
class TextLayout:
    """Impaginazione di un testo, condivisa dal renderer raster e dall'export vettoriale."""
    W: int
    H: int
    font_path: str
    size: int
    ascent: int
    rects: list          # [(x0, y0, x1, y1, radius, colore)] nell'ordine di disegno (riquadro, poi evidenziazioni)
    glyphs: list         # [(carattere, x, y_top, colore | None)]  None = riempimento a gradiente
    gradient_rect: tuple | None  # (x, y, w, h) area del gradiente
    skew: float


def layout_text(layer: TextLayer, resolve) -> TextLayout:
    size = int(round(layer.size))
    fpath = resolve(layer.font)
    font = get_font(fpath, size)
    text = layer.text.upper() if layer.uppercase else layer.text
    ls = layer.letter_spacing * size

    def measure(s: str) -> float:
        return font.getlength(s) + ls * max(0, len(s) - 1)

    spans = wrap_spans(text, measure, layer.max_width)
    ascent, descent = font.getmetrics()
    line_h = int(round((ascent + descent) * layer.line_spacing))
    cap = font.getbbox("H")  # (x0, y0, x1, y1) della maiuscola
    widths = [measure(text[a:b]) for a, b in spans]
    cw = max(widths + [1.0])
    if layer.max_width and layer.align != "left":
        cw = max(cw, layer.max_width)

    hl = np.full(len(text), -1, np.int32)
    low = text.casefold()
    for k, h in enumerate(layer.highlights):
        m = h.match.casefold()
        if not m:
            continue
        i = low.find(m)
        while i >= 0:
            hl[i:i + len(m)] = k
            i = low.find(m, i + len(m))

    box = layer.box
    pad_x = (box.padding_x * size) if box else 0
    pad_y = (box.padding_y * size) if box else 0
    hpad = max([h.padding * size for h in layer.highlights if h.background] + [0])
    mx = int(math.ceil(max(pad_x, hpad) + 3))
    my = int(math.ceil(max(pad_y, hpad) + 3))
    text_h = line_h * (len(spans) - 1) + ascent + descent
    W, H = int(math.ceil(cw)) + 2 * mx, text_h + 2 * my

    def line_x(i):
        if layer.align == "center":
            return mx + (cw - widths[i]) / 2
        if layer.align == "right":
            return mx + cw - widths[i]
        return mx

    def char_x(a, j):
        return font.getlength(text[a:j]) + ls * (j - a)

    rects = []
    if box:
        last = text[spans[-1][0]:spans[-1][1]] or "H"
        bottom = my + line_h * (len(spans) - 1) + max(cap[3], font.getbbox(last)[3])
        x0 = min(line_x(i) for i in range(len(spans))) - pad_x
        x1 = max(line_x(i) + widths[i] for i in range(len(spans))) + pad_x
        rects.append((x0, my + cap[1] - pad_y, x1, bottom + pad_y, box.radius * size, box.color))
    for li, (a, b) in enumerate(spans):
        y = my + li * line_h
        j = a
        while j < b:
            k = hl[j]
            if k < 0 or not layer.highlights[k].background:
                j += 1
                continue
            e = j
            while e < b and hl[e] == k:
                e += 1
            h = layer.highlights[k]
            p = h.padding * size
            rects.append((line_x(li) + char_x(a, j) - p, y + cap[1] - p, line_x(li) + char_x(a, e) - ls + p,
                          y + cap[3] + p, h.radius * size, h.background))
            j = e
    glyphs = []
    for li, (a, b) in enumerate(spans):
        y = my + li * line_h
        x_line = line_x(li)
        for j in range(a, b):
            ch = text[j]
            if ch == " ":
                continue
            k = hl[j]
            if k >= 0 and layer.highlights[k].color:
                col = layer.highlights[k].color
            elif layer.gradient is not None:
                col = None
            else:
                col = layer.color
            glyphs.append((ch, x_line + char_x(a, j), y, col))
    grect = None
    if layer.gradient is not None:
        grect = (mx, my + cap[1], int(math.ceil(cw)), max(1, line_h * (len(spans) - 1) + cap[3] - cap[1]))
    return TextLayout(W, H, str(fpath), size, ascent, rects, glyphs, grect, layer.skew)


def text_content(layer: TextLayer, resolve) -> np.ndarray:
    L = layout_text(layer, resolve)
    font = get_font(Path(L.font_path), L.size)
    W, H = L.W, L.H
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    gmask = Image.new("L", (W, H), 0) if L.gradient_rect else None
    gd = ImageDraw.Draw(gmask) if gmask else None
    for x0, y0, x1, y1, rad, col in L.rects:
        d.rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=_rgba255(col))
    for ch, x, y, col in L.glyphs:
        if col is None:
            gd.text((x, y), ch, font=font, fill=255)
        else:
            d.text((x, y), ch, font=font, fill=_rgba255(col))
    arr = np.asarray(im).copy()
    if gmask is not None:
        gx0, gy0, gw, gh = L.gradient_rect
        grad = np.zeros((H, W, 4), np.float32)
        grad[gy0:gy0 + gh, gx0:gx0 + gw] = gradient_rgba(layer.gradient, gw, gh)[:H - gy0, :W - gx0]
        grad[:gy0] = grad[gy0]
        grad[gy0 + gh:] = grad[min(H - 1, gy0 + gh - 1)]
        m = np.asarray(gmask, np.float32)[..., None] / 255.0
        top = grad * m
        pm = _premul(arr)
        arr = _unpremul_u8(top + pm * (1 - top[..., 3:4]))
    if L.skew:
        arr = _unpremul_u8(skew_pm(_premul(arr), L.skew))
    return arr


def skew_matrix(skew: float, H: int) -> tuple[np.ndarray, int]:
    t = math.tan(math.radians(skew))
    extra = int(math.ceil(abs(t) * H))
    return np.float32([[1, -t, t * H if t > 0 else 0], [0, 1, 0]]), extra


def skew_pm(pm: np.ndarray, skew: float) -> np.ndarray:
    H, W = pm.shape[:2]
    M, extra = skew_matrix(skew, H)
    return cv2.warpAffine(pm, M, (W + extra, H), flags=cv2.INTER_LINEAR)


def shape_content(layer: ShapeLayer) -> np.ndarray:
    ss = 4  # supersampling
    w, h = max(1, int(round(layer.width))), max(1, int(round(layer.height)))
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fill = (255, 255, 255, 255) if layer.gradient else (_rgba255(layer.fill) if layer.fill else None)
    sw = int(round(layer.stroke_width * ss))
    stroke = _rgba255(layer.stroke_color) if layer.stroke_color else None
    if layer.shape == "rect":
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(layer.corner_radius * ss), fill=fill,
                            outline=stroke, width=sw if stroke else 0)
    elif layer.shape == "ellipse":
        d.ellipse([0, 0, W - 1, H - 1], fill=fill, outline=stroke, width=sw if stroke else 0)
    elif layer.shape == "circle_outline":
        width = sw or int(max(6, min(w, h) * 0.08) * ss)
        d.ellipse([width // 2, width // 2, W - 1 - width // 2, H - 1 - width // 2],
                  outline=stroke or fill, width=width)
    elif layer.shape == "arrow":
        # freccia orizzontale verso destra; si orienta con la rotazione
        head = min(W * 0.45, H * 1.1)
        shaft = H * 0.36
        pts = [(0, H / 2 - shaft / 2), (W - head, H / 2 - shaft / 2), (W - head, 0), (W, H / 2),
               (W - head, H), (W - head, H / 2 + shaft / 2), (0, H / 2 + shaft / 2)]
        d.polygon(pts, fill=fill, outline=stroke, width=sw if stroke else 0)
    im = im.resize((w, h), Image.LANCZOS)
    arr = np.asarray(im).copy()
    if layer.gradient:
        g = gradient_rgba(layer.gradient, w, h)
        a = arr[..., 3:4].astype(np.float32) / 255.0
        arr = _unpremul_u8(g * a)
    return arr


def gradient_content(layer, W: int, H: int) -> np.ndarray:
    w = int(round(layer.width or W))
    h = int(round(layer.height or H))
    return _unpremul_u8(gradient_rgba(layer.gradient, w, h))


def apply_adjust(pm: np.ndarray, adj) -> np.ndarray:
    """pm: float32 premoltiplicato. Regolazioni sul colore non premoltiplicato."""
    color_ops = (adj.brightness or adj.contrast or adj.saturation or adj.temperature or adj.vibrance
                 or adj.vignette or adj.curves)
    if color_ops:
        a = pm[..., 3:4]
        rgb = np.divide(pm[..., :3], a, out=np.zeros_like(pm[..., :3]), where=a > 1e-6)
        if adj.temperature:
            k = adj.temperature / 100.0
            rgb = rgb * np.array([1 + 0.12 * k, 1 + 0.02 * k, 1 - 0.14 * k], np.float32)
        if adj.brightness:
            rgb = rgb * (1 + adj.brightness / 100.0)
        if adj.contrast:
            rgb = (rgb - 0.5) * (1 + adj.contrast / 100.0) + 0.5
        if adj.curves:
            rgb = apply_curves(np.clip(rgb, 0, 1).astype(np.float32), adj.curves)
        lum = np.array([0.299, 0.587, 0.114], np.float32)
        if adj.saturation:
            gray = rgb @ lum
            rgb = gray[..., None] + (rgb - gray[..., None]) * (1 + adj.saturation / 100.0)
        if adj.vibrance:
            v = adj.vibrance / 100.0
            sat = rgb.max(-1) - rgb.min(-1)
            gray = rgb @ lum
            f = 1 + v * (1 - np.clip(sat, 0, 1)) ** 2  # agisce soprattutto sui colori spenti
            rgb = gray[..., None] + (rgb - gray[..., None]) * f[..., None]
        if adj.vignette:
            h, w = rgb.shape[:2]
            ys, xs = np.ogrid[0:h, 0:w]
            r = np.hypot((xs - w / 2) / (w / 2), (ys - h / 2) / (h / 2)) / math.sqrt(2)
            m = 1 - (adj.vignette / 100.0) * np.clip((r - 0.35) / 0.65, 0, 1) ** 1.6
            rgb = rgb * m[..., None].astype(np.float32)
        rgb = np.clip(rgb, 0, 1)
        pm = np.concatenate([rgb * a, a], axis=-1).astype(np.float32)
    if adj.sharpen:
        blur = cv2.GaussianBlur(pm, (0, 0), 1.2)
        amt = adj.sharpen / 100.0 * 1.5
        sharp = pm + (pm - blur) * amt
        sharp[..., :3] = np.minimum(np.clip(sharp[..., :3], 0, None), pm[..., 3:4])
        sharp[..., 3] = pm[..., 3]
        pm = sharp
    return pm


# ---------------------------------------------------------------- effetti


def _under(base: np.ndarray, color, alpha: np.ndarray) -> np.ndarray:
    """Mette uno strato di colore pieno con l'alpha data SOTTO base (premoltiplicato)."""
    r, g, b, ca = color
    ea = np.clip(alpha * ca, 0, 1)
    under = np.stack([ea * r, ea * g, ea * b, ea], axis=-1)
    return base + under * (1 - base[..., 3:4])


def apply_effects(pm: np.ndarray, effects) -> np.ndarray:
    for e in effects:
        A = pm[..., 3]
        if e.type == "stroke":
            outside = (A < 0.5).astype(np.uint8)
            dist = cv2.distanceTransform(outside, cv2.DIST_L2, 5)
            sa = np.clip(e.width + 0.5 - dist, 0, 1)
            sa = np.maximum(sa, A)
            pm = _under(pm, parse_color(e.color), sa)
        elif e.type == "drop_shadow":
            sh = _gauss(A, e.blur / 2)
            M = np.float32([[1, 0, e.dx], [0, 1, e.dy]])
            sh = cv2.warpAffine(sh, M, (A.shape[1], A.shape[0]))
            pm = _under(pm, parse_color(e.color), sh)
        elif e.type == "outer_glow":
            k = max(1, int(e.size / 2))
            dil = cv2.dilate(A, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
            g = np.clip(_gauss(dil, e.size / 2) * 1.3, 0, 1)
            pm = _under(pm, parse_color(e.color), g)
    return pm


# ---------------------------------------------------------------- fusione


_LUMW = np.array([0.3, 0.59, 0.11], np.float32)


def _lum(c):
    return (c * _LUMW).sum(-1, keepdims=True)


def _clip_color(c):
    L = _lum(c)
    n = c.min(-1, keepdims=True)
    x = c.max(-1, keepdims=True)
    c = np.where(n < 0, L + (c - L) * L / np.maximum(L - n, 1e-6), c)
    c = np.where(x > 1, L + (c - L) * (1 - L) / np.maximum(x - L, 1e-6), c)
    return c


def _set_lum(c, L):
    return _clip_color(c + (L - _lum(c)))


def _sat(c):
    return c.max(-1, keepdims=True) - c.min(-1, keepdims=True)


def _set_sat(c, s):
    mn, mx = c.min(-1, keepdims=True), c.max(-1, keepdims=True)
    rng = mx - mn
    return np.where(rng > 1e-6, (c - mn) * s / np.maximum(rng, 1e-6), 0.0)


def blend_colors(cb: np.ndarray, cs: np.ndarray, mode: str) -> np.ndarray:
    """Formula di fusione W3C (Compositing and Blending Level 1), la stessa di PDF/SVG e di Skia:
    cb = colore sotto, cs = colore del livello, non premoltiplicati 0-1."""
    if mode == "multiply":
        return cs * cb
    if mode == "screen":
        return cs + cb - cs * cb
    if mode == "overlay":
        return blend_colors(cs, cb, "hard_light")
    if mode == "darken":
        return np.minimum(cs, cb)
    if mode == "lighten":
        return np.maximum(cs, cb)
    if mode == "color_dodge":
        return np.where(cb <= 0, 0.0, np.where(cs >= 1, 1.0, np.minimum(1.0, cb / np.maximum(1 - cs, 1e-6))))
    if mode == "color_burn":
        return np.where(cb >= 1, 1.0, np.where(cs <= 0, 0.0, 1 - np.minimum(1.0, (1 - cb) / np.maximum(cs, 1e-6))))
    if mode == "hard_light":
        return np.where(cs <= 0.5, cb * 2 * cs, 1 - 2 * (1 - cs) * (1 - cb))
    if mode == "soft_light":
        d = np.where(cb <= 0.25, ((16 * cb - 12) * cb + 4) * cb, np.sqrt(np.clip(cb, 0, 1)))
        return np.where(cs <= 0.5, cb - (1 - 2 * cs) * cb * (1 - cb), cb + (2 * cs - 1) * (d - cb))
    if mode == "difference":
        return np.abs(cb - cs)
    if mode == "exclusion":
        return cb + cs - 2 * cb * cs
    if mode == "hue":
        return _set_lum(_set_sat(cs, _sat(cb)), _lum(cb))
    if mode == "saturation":
        return _set_lum(_set_sat(cb, _sat(cs)), _lum(cb))
    if mode == "color":
        return _set_lum(cs, _lum(cb))
    if mode == "luminosity":
        return _set_lum(cb, _lum(cs))
    raise ValueError(mode)


def curve_lut(points, n: int = 1024) -> np.ndarray:
    """Curva monotona (Fritsch-Carlson, come le curve di Photoshop: niente rimbalzi) da punti 0-255."""
    pts = sorted((float(x), float(y)) for x, y in points)
    if pts[0][0] > 0:
        pts.insert(0, (0.0, pts[0][1]))
    if pts[-1][0] < 255:
        pts.append((255.0, pts[-1][1]))
    xs = np.array([p[0] for p in pts]) / 255.0
    ys = np.array([p[1] for p in pts]) / 255.0
    keep = np.concatenate([[True], np.diff(xs) > 1e-6])
    xs, ys = xs[keep], ys[keep]
    t = np.linspace(0, 1, n)
    if len(xs) == 1:
        return np.full(n, ys[0], np.float32)
    h = np.diff(xs)
    dlt = np.diff(ys) / h
    m = np.zeros_like(xs)
    m[0], m[-1] = dlt[0], dlt[-1]
    for i in range(1, len(xs) - 1):
        m[i] = 0 if dlt[i - 1] * dlt[i] <= 0 else (2 * dlt[i - 1] * dlt[i]) / (dlt[i - 1] + dlt[i])
    k = np.clip(np.searchsorted(xs, t) - 1, 0, len(xs) - 2)
    s = (t - xs[k]) / h[k]
    h00, h10, h01, h11 = 2 * s**3 - 3 * s**2 + 1, s**3 - 2 * s**2 + s, -2 * s**3 + 3 * s**2, s**3 - s**2
    y = h00 * ys[k] + h10 * h[k] * m[k] + h01 * ys[k + 1] + h11 * h[k] * m[k + 1]
    return np.clip(y, 0, 1).astype(np.float32)


def apply_curves(rgb: np.ndarray, curves: dict) -> np.ndarray:
    n = 1024
    if curves.get("rgb"):
        lut = curve_lut(curves["rgb"], n)
        rgb = lut[np.clip((rgb * (n - 1)).round().astype(np.int32), 0, n - 1)]
    for i, ch in enumerate("rgb"):
        if curves.get(ch):
            lut = curve_lut(curves[ch], n)
            rgb[..., i] = lut[np.clip((rgb[..., i] * (n - 1)).round().astype(np.int32), 0, n - 1)]
    return rgb


def _blend(dst: np.ndarray, src: np.ndarray, mode: str) -> np.ndarray:
    sa = src[..., 3:4]
    if mode == "normal":
        return src + dst * (1 - sa)
    da = dst[..., 3:4]
    cs = np.divide(src[..., :3], sa, out=np.zeros_like(src[..., :3]), where=sa > 1e-6)
    cb = np.divide(dst[..., :3], da, out=np.zeros_like(dst[..., :3]), where=da > 1e-6)
    B = blend_colors(cb, cs, mode)
    rgb = src[..., :3] * (1 - da) + dst[..., :3] * (1 - sa) + sa * da * B
    a = sa + da * (1 - sa)
    return np.concatenate([rgb, a], axis=-1)


# ---------------------------------------------------------------- render


@dataclass
class LayerGeom:
    id: str
    box: list[float]          # bbox del contenuto trasformato (senza effetti), [x0,y0,x1,y1]
    visible_box: list[int] | None  # bbox dei pixel visibili effetti inclusi (None se vuoto/fuori canvas)
    content_size: tuple[int, int]


class _CropSnap:
    """Immagine sotto a un livello, salvata solo nella sua zona. `snap[mask]` con una maschera a misura di
    canvas restituisce i pixel come farebbe l'immagine intera (fuori zona non ci sono pixel da leggere)."""

    def __init__(self, arr, x0, y0):
        self.arr, self.x0, self.y0 = arr, x0, y0

    def __getitem__(self, mask):
        ys, xs = np.nonzero(mask)
        h, w = self.arr.shape[:2]
        keep = (ys >= self.y0) & (ys < self.y0 + h) & (xs >= self.x0) & (xs < self.x0 + w)
        return self.arr[ys[keep] - self.y0, xs[keep] - self.x0]


class _AlphaMap(dict):
    """alpha dei livelli salvati come ritagli; leggendo un livello si ottiene l'alpha a misura di canvas."""

    def __init__(self, W, H):
        super().__init__()
        self.W, self.H = W, H

    def put(self, lid, a, x0, y0):
        dict.__setitem__(self, lid, (a, x0, y0))

    def __getitem__(self, lid):
        a, x0, y0 = dict.__getitem__(self, lid)
        full = np.zeros((self.H, self.W), np.float32)
        if a.size:
            full[y0:y0 + a.shape[0], x0:x0 + a.shape[1]] = a
        return full


@dataclass
class RenderResult:
    image: np.ndarray  # float32 premoltiplicato HxWx4
    geoms: dict[str, LayerGeom] = field(default_factory=dict)
    layer_alpha: dict = field(default_factory=dict)
    before: dict[str, np.ndarray] = field(default_factory=dict)  # immagine sotto a certi livelli

    def preview(self, width: int = 0) -> Image.Image:
        """RGB su fondo opaco, ridotto PRIMA di convertire (molto più veloce di to_pil + resize)."""
        img = self.image
        H, W = img.shape[:2]
        if width and 0 < width < W:
            img = cv2.resize(img, (width, max(1, round(H * width / W))), interpolation=cv2.INTER_AREA)
        a = img[..., 3:4]
        rgb = img[..., :3] if float(a.min()) > 0.999 else np.divide(
            img[..., :3], a, out=np.zeros_like(img[..., :3]), where=a > 1e-6)  # come to_pil
        return Image.fromarray(cv2.convertScaleAbs(rgb, alpha=255.0), "RGB")

    def to_pil(self, scale: float = 1.0, background_opaque=True) -> Image.Image:
        a = self.image[..., 3:4]
        rgb = np.divide(self.image[..., :3], a, out=np.zeros_like(self.image[..., :3]), where=a > 1e-6)
        out = np.concatenate([rgb, a], axis=-1)
        u8 = (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
        im = Image.fromarray(u8, "RGBA")
        if background_opaque:
            im = im.convert("RGB")
        if scale != 1.0:
            im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
        return im


def layer_matrix(t, w: int, h: int, pre: float = 1.0) -> np.ndarray:
    """Matrice 2x3 da coordinate sprite (già prescalato di `pre`) a canvas."""
    s = t.scale / pre
    cx = t.x + w * s / 2
    cy = t.y + h * s / 2
    M = cv2.getRotationMatrix2D((w / 2, h / 2), t.rotation, s)
    M[0, 2] += cx - w / 2
    M[1, 2] += cy - h / 2
    return M


def transformed_box(t, w: float, h: float) -> list[float]:
    """Bbox (asse-allineato) del rettangolo w x h trasformato, in coordinate canvas."""
    M = layer_matrix(t, int(w), int(h)) if w and h else None
    if M is None:
        return [t.x, t.y, t.x, t.y]
    pts = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]], np.float64)
    p = pts @ M.T
    return [float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())]


def content_for(layer, resolve, W: int = 1280, H: int = 720) -> np.ndarray:
    if isinstance(layer, GradientLayer):
        return gradient_content(layer, W, H)
    if isinstance(layer, PathLayer):
        from .vector import path_rgba  # import locale: vector importa render
        return path_rgba(layer)
    if isinstance(layer, ImageLayer):
        return image_content(layer, resolve)
    if isinstance(layer, TextLayer):
        return text_content(layer, resolve)
    if isinstance(layer, ShapeLayer):
        return shape_content(layer)
    raise TypeError(type(layer))


class _LRUBytes(OrderedDict):
    """Cache limitata in MEMORIA (non nel numero di voci): i livelli sono salvati ritagliati alla loro area,
    quindi un pallino di 50 px pesa pochi KB e ne stanno centinaia."""

    def __init__(self, max_bytes: int):
        super().__init__()
        self.max_bytes, self.bytes = max_bytes, 0

    @staticmethod
    def _size(v):
        return v[0].nbytes if isinstance(v, tuple) and hasattr(v[0], "nbytes") else 0

    def get_or(self, key, fn):
        if key in self:
            self.move_to_end(key)
            return self[key]
        v = fn()
        self[key] = v
        self.bytes += self._size(v)
        while self.bytes > self.max_bytes and len(self) > 1:
            _, old = self.popitem(last=False)
            self.bytes -= self._size(old)
        return v


_layer_cache = _LRUBytes(int(os.environ.get("IAE_LAYER_CACHE_MB", "700")) * 1024 * 1024)


def _layer_key(layer, resolve, W, H):
    files = []
    for rel in (getattr(layer, "src", None), getattr(layer, "mask", None), getattr(layer, "font", None)):
        if rel:
            p = resolve(rel)
            files.append((str(p), p.stat().st_mtime_ns if p.exists() else 0))
    return (layer.model_dump_json(exclude={"keyframes"}), W, H, tuple(files))


def render_layer_crop(layer, resolve, W: int, H: int):
    """(ritaglio premoltiplicato, x0, y0, geometria): il livello solo dove ha pixel. Con cache: un livello non
    modificato non viene ri-renderizzato, e la cache tiene solo i ritagli (poca memoria)."""
    if layer.type == "group":  # un gruppo non disegna niente da sé
        return np.zeros((0, 0, 4), np.float32), 0, 0, LayerGeom(layer.id, [0, 0, 0, 0], None, (0, 0))
    key = _layer_key(layer, resolve, W, H)
    if key not in _layer_cache:
        moved = _shifted_from_cache(layer, key, W, H)
        if moved is not None:
            return moved

    def make():
        full, geom = _render_layer(layer, resolve, W, H)
        ys, xs = np.nonzero(full[..., 3] > 1 / 1024)
        if not len(xs):
            return np.zeros((0, 0, 4), np.float32), 0, 0, geom
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        return np.ascontiguousarray(full[y0:y1, x0:x1]), x0, y0, geom
    v = _layer_cache.get_or(key, make)
    if layer.type in _SHIFTABLE:
        _shape_index[_shape_key(layer, key)] = (key, layer.transform.x, layer.transform.y)
    return v


# Spostare un livello di un numero intero di pixel non cambia i suoi pixel: si riusa il ritaglio già pronto
# (effetti compresi) spostandone l'origine. Vale finché il livello resta tutto dentro il canvas.
_SHIFTABLE = {"image", "text", "shape", "path"}
_shape_index: dict = {}


def _shape_key(layer, key):
    d = json.loads(key[0])
    d["transform"]["x"], d["transform"]["y"] = 0, 0
    return (json.dumps(d, sort_keys=True), key[1], key[2], key[3])


def _shifted_from_cache(layer, key, W, H):
    if layer.type not in _SHIFTABLE:
        return None
    sk = _shape_key(layer, key)
    hit = _shape_index.get(sk)
    if not hit or hit[0] not in _layer_cache:
        return None
    dx, dy = layer.transform.x - hit[1], layer.transform.y - hit[2]
    if dx % 1 or dy % 1:
        return None
    dx, dy = int(dx), int(dy)
    crop, x0, y0, geom = _layer_cache[hit[0]]
    if not crop.size:
        return None
    h, w = crop.shape[:2]
    m = 2  # il vecchio ritaglio non deve essere stato tagliato dal bordo, il nuovo non deve uscirne
    if x0 < m or y0 < m or x0 + w > W - m or y0 + h > H - m:
        return None
    nx0, ny0 = x0 + dx, y0 + dy
    if nx0 < m or ny0 < m or nx0 + w > W - m or ny0 + h > H - m:
        return None
    vb = geom.visible_box
    g2 = LayerGeom(geom.id, [geom.box[0] + dx, geom.box[1] + dy, geom.box[2] + dx, geom.box[3] + dy],
                   [vb[0] + dx, vb[1] + dy, vb[2] + dx, vb[3] + dy] if vb else None, geom.content_size)
    v = (crop, nx0, ny0, g2)  # stesso array: la cache conta i byte due volte, ma resta un limite prudente
    _layer_cache[key] = v
    _layer_cache.bytes += _LRUBytes._size(v)
    _shape_index[sk] = (key, layer.transform.x, layer.transform.y)
    return v


def render_layer(layer, resolve, W: int, H: int) -> tuple[np.ndarray, LayerGeom]:
    """Il livello a misura di canvas (comodo per chi ha bisogno dell'immagine intera)."""
    crop, x0, y0, geom = render_layer_crop(layer, resolve, W, H)
    full = np.zeros((H, W, 4), np.float32)
    if crop.size:
        full[y0:y0 + crop.shape[0], x0:x0 + crop.shape[1]] = crop
    return full, geom


def _render_layer(layer, resolve, W: int, H: int) -> tuple[np.ndarray, LayerGeom]:
    u8 = content_for(layer, resolve, W, H)
    h0, w0 = u8.shape[:2]
    t = layer.transform
    pre = 1.0
    if t.scale < 0.95:  # riduzione preventiva di qualità (evita aliasing nel warp)
        pre = t.scale
        nw, nh = max(1, int(round(w0 * pre))), max(1, int(round(h0 * pre)))
        pm = _premul(u8)
        pm = cv2.resize(pm, (nw, nh), interpolation=cv2.INTER_AREA)
        pre = nw / w0
    else:
        pm = _premul(u8)
    # le regolazioni lavorano su un'immagine a scala ~canvas, così il blur è in px canvas
    eff_scale = t.scale / pre
    adj = layer.adjust
    pad_shift = 0.0
    if adj.blur:
        sigma = adj.blur / 2 / max(eff_scale, 1e-3)
        # margine trasparente: senza, la sfocatura verrebbe tagliata ai bordi dello sprite (rettangoli visibili)
        pad = int(math.ceil(3 * sigma)) + 2
        pm = np.pad(pm, ((pad, pad), (pad, pad), (0, 0)))
        pm = _gauss(pm, sigma)
        pad_shift = pad * eff_scale
    pm = apply_adjust(pm, adj)
    h, w = pm.shape[:2]
    if pad_shift:
        t = t.model_copy(update={"x": t.x - pad_shift, "y": t.y - pad_shift})
    M = layer_matrix(t, w, h, pre)
    interp = cv2.INTER_LINEAR if abs(eff_scale - 1) > 1e-3 or t.rotation % 360 else cv2.INTER_NEAREST
    if interp == cv2.INTER_NEAREST and (M[0, 2] % 1 or M[1, 2] % 1):
        interp = cv2.INTER_LINEAR
    canvas_layer = cv2.warpAffine(pm, M, (W, H), flags=interp, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    if layer.effects:
        canvas_layer = apply_effects(canvas_layer, layer.effects)
    if layer.opacity < 1:
        canvas_layer *= layer.opacity
    box = transformed_box(layer.transform, w0, h0)
    ys, xs = np.nonzero(canvas_layer[..., 3] > 0.02)
    vis = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None
    return canvas_layer, LayerGeom(layer.id, [round(v, 1) for v in box], vis, (w0, h0))


def apply_clip(L: np.ndarray, doc: Document, layer, resolve, W: int, H: int) -> np.ndarray:
    """Maschera di ritaglio: moltiplica il livello per l'alpha del *contenuto* del livello base
    (senza effetti né opacità, come in Photoshop)."""
    base = next((b for b in doc.layers if b.id == layer.clip_to), None)
    if base is None:
        return L
    bare = base.model_copy(update={"effects": [], "opacity": 1.0, "clip_to": None})
    BA = render_layer(bare, resolve, W, H)[0][..., 3:4]
    return L * BA


def _clip_crop(crop, x0, y0, doc, layer, resolve, W, H):
    """Come apply_clip ma su un ritaglio: restituisce il ritaglio moltiplicato per l'alpha del livello base."""
    base = next((b for b in doc.layers if b.id == layer.clip_to), None)
    if base is None:   # livello base eliminato: il ritaglio non ha più forma, il livello si vede intero
        return crop
    bare = base.model_copy(update={"effects": [], "opacity": 1.0, "clip_to": None})
    bc, bx, by, _ = render_layer_crop(bare, resolve, W, H)
    h, w = crop.shape[:2]
    BA = np.zeros((h, w, 1), np.float32)
    ix0, iy0 = max(x0, bx), max(y0, by)
    ix1, iy1 = min(x0 + w, bx + bc.shape[1]), min(y0 + h, by + bc.shape[0])
    if ix1 > ix0 and iy1 > iy0:
        BA[iy0 - y0:iy1 - y0, ix0 - x0:ix1 - x0, 0] = bc[iy0 - by:iy1 - by, ix0 - bx:ix1 - bx, 3]
    return crop * BA


class Checkpoints:
    """Composizioni parziali da riusare: se cambia solo il livello k (trascinamento, frecce, slider), il render
    successivo riparte dall'immagine già fusa sotto k invece che da zero. Chiave = hash di tela + livelli sotto."""

    def __init__(self, max_entries: int = 3):
        self.max = max_entries
        self.items: dict[bytes, tuple] = {}   # hash -> (image, before)
        self.last: list[bytes] | None = None

    def best(self, hashes):
        for i in range(len(hashes) - 1, 0, -1):
            it = self.items.get(hashes[i])
            if it is not None:
                self.items[hashes[i]] = self.items.pop(hashes[i])  # LRU
                return i, it
        return 0, None

    def first_diff(self, hashes):
        if self.last is None:
            return len(hashes) // 2 if len(hashes) > 6 else None
        for i, (a, b) in enumerate(zip(hashes, self.last)):
            if a != b:
                return i - 1 if i > 0 else None  # hashes[i] = stato PRIMA del livello i: cambia il livello i-1
        return None

    def put(self, h, image, before):
        if h in self.items:
            return
        self.items[h] = (image, before)
        while len(self.items) > self.max:
            self.items.pop(next(iter(self.items)))


def _prefix_hashes(doc, layers):
    import hashlib
    h = hashlib.blake2b((doc.canvas.model_dump_json() + "|" +
                         "".join(a.model_dump_json() for a in doc.artboards)).encode(), digest_size=16).digest()
    out = []
    for l in layers:
        out.append(h)
        h = hashlib.blake2b(h + l.model_dump_json().encode(), digest_size=16).digest()
    return out


def render(doc: Document, resolve, *, skip: set[str] | None = None, stop_before: str | None = None,
           keep_alpha: bool = False, snapshot_before: set[str] | None = None,
           checkpoints: Checkpoints | None = None) -> RenderResult:
    W, H = doc.canvas.width, doc.canvas.height
    out = np.zeros((H, W, 4), np.float32)
    r, g, b, a = parse_color(doc.canvas.background)
    out[...] = (r * a, g * a, b * a, a)
    for ab in doc.artboards:  # fondo delle tavole
        if ab.background:
            r_, g_, b_, a_ = parse_color(ab.background)
            x0, y0 = max(0, int(round(ab.x))), max(0, int(round(ab.y)))
            x1, y1 = min(W, int(round(ab.x + ab.width))), min(H, int(round(ab.y + ab.height)))
            if x1 > x0 and y1 > y0:
                out[y0:y1, x0:x1] = (r_ * a_, g_ * a_, b_ * a_, a_)
    res = RenderResult(out)
    if keep_alpha:
        res.layer_alpha = _AlphaMap(W, H)
    layers = list(doc.drawable())
    start, save_at, hashes = 0, None, None
    if checkpoints is not None and not skip and not stop_before and layers:
        hashes = _prefix_hashes(doc, layers)
        i, it = checkpoints.best(hashes)
        if it is not None:
            need = {l.id for l in layers[:i]} & (snapshot_before or set())
            if need <= set(it[1]):  # ha anche le "foto sotto ai testi" che servono
                res.image = it[0].copy()
                res.before.update(it[1])
                start = i
        save_at = checkpoints.first_diff(hashes)
        checkpoints.last = hashes
    for idx, layer in enumerate(layers):
        if save_at is not None and idx == save_at and idx >= start and idx > 0:
            checkpoints.put(hashes[idx], res.image.copy(), dict(res.before))
        if stop_before and layer.id == stop_before:
            break
        if not layer.visible or (skip and layer.id in skip):
            continue
        crop, x0, y0, geom = render_layer_crop(layer, resolve, W, H)
        skipping = idx < start  # già fuso nell'immagine ripresa: servono solo ingombri e alpha
        if snapshot_before and layer.id in snapshot_before and not skipping:  # solo la zona del livello (+ margine)
            h_, w_ = crop.shape[:2]
            sx0, sy0 = max(0, x0 - 12), max(0, y0 - 12)
            sx1, sy1 = min(W, x0 + w_ + 12), min(H, y0 + h_ + 12)
            res.before[layer.id] = _CropSnap(res.image[sy0:sy1, sx0:sx1].copy(), sx0, sy0)
        if layer.clip_to and crop.size:
            crop = _clip_crop(crop, x0, y0, doc, layer, resolve, W, H)
            ys, xs = np.nonzero(crop[..., 3] > 0.02)
            geom = LayerGeom(geom.id, geom.box, [int(xs.min()) + x0, int(ys.min()) + y0, int(xs.max()) + 1 + x0,
                                                 int(ys.max()) + 1 + y0] if len(xs) else None, geom.content_size)
        res.geoms[layer.id] = geom
        if keep_alpha:
            res.layer_alpha.put(layer.id, crop[..., 3].copy() if crop.size else crop[..., 3], x0, y0)
        if crop.size and not skipping:  # si fonde solo dove il livello ha pixel
            h, w = crop.shape[:2]
            region = res.image[y0:y0 + h, x0:x0 + w]
            if layer.blend == "normal":  # sul posto: niente array temporanei grandi
                np.multiply(region, 1.0 - crop[..., 3:4], out=region)
                region += crop
            else:
                res.image[y0:y0 + h, x0:x0 + w] = _blend(region, crop, layer.blend)
    return res
