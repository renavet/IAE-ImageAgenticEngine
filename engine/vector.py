"""Export vettoriale (PDF, SVG) con Skia.

Testi, forme e gradienti restano vettoriali (testo vero nel PDF, con i font incorporati).
Le foto sono raster per natura: vengono esportate già lavorate (maschera, regolazioni, effetti)
dal renderer raster, così l'aspetto coincide. Ombre e bagliori sono sfumature e diventano raster
anche nel PDF; il testo sopra resta vettoriale.

L'impaginazione del testo è la stessa del renderer raster (render.layout_text).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import skia

from . import render as R
from .model import Document, GradientLayer, ImageLayer, PathLayer, ShapeLayer, TextLayer
from .paths import parse_svg_path

_BLEND = {"normal": skia.BlendMode.kSrcOver, "multiply": skia.BlendMode.kMultiply,
          "screen": skia.BlendMode.kScreen, "overlay": skia.BlendMode.kOverlay, "darken": skia.BlendMode.kDarken,
          "lighten": skia.BlendMode.kLighten, "color_dodge": skia.BlendMode.kColorDodge,
          "color_burn": skia.BlendMode.kColorBurn, "hard_light": skia.BlendMode.kHardLight,
          "soft_light": skia.BlendMode.kSoftLight, "difference": skia.BlendMode.kDifference,
          "exclusion": skia.BlendMode.kExclusion, "hue": skia.BlendMode.kHue,
          "saturation": skia.BlendMode.kSaturation, "color": skia.BlendMode.kColor,
          "luminosity": skia.BlendMode.kLuminosity}
_tf_cache: dict[str, skia.Typeface] = {}


def _color(c: str | None) -> int:
    r, g, b, a = R.parse_color(c)
    return skia.ColorSetARGB(int(a * 255 + .5), int(r * 255 + .5), int(g * 255 + .5), int(b * 255 + .5))


def _typeface(path: str) -> skia.Typeface:
    if path not in _tf_cache:
        tf = skia.Typeface.MakeFromFile(path)
        if tf is None:
            raise ValueError(f"font non caricabile: {path}")
        _tf_cache[path] = tf
    return _tf_cache[path]


def _gradient_shader(g, x, y, w, h):
    stops = sorted(g.stops, key=lambda s: s[0])
    # stop espliciti a 0 e 1: con stop "interni" alcune strade di Skia ignorano le posizioni
    if stops[0][0] > 0:
        stops = [(0.0, stops[0][1])] + stops
    if stops[-1][0] < 1:
        stops = stops + [(1.0, stops[-1][1])]
    pos = [float(s[0]) for s in stops]
    cols = [_color(s[1]) for s in stops]
    flags = skia.GradientShader.kInterpolateColorsInPremul_Flag
    if g.kind == "linear":
        th = math.radians(g.angle)
        dx, dy = math.cos(th), math.sin(th)
        L = abs(w * dx) + abs(h * dy) or 1.0
        cx, cy = x + w / 2, y + h / 2
        p0 = skia.Point(cx - dx * L / 2, cy - dy * L / 2)
        p1 = skia.Point(cx + dx * L / 2, cy + dy * L / 2)
        return skia.GradientShader.MakeLinear([p0, p1], cols, pos, skia.TileMode.kClamp, flags)
    c = skia.Point(x + g.center[0] * w, y + g.center[1] * h)
    r = max(1e-3, g.radius * math.hypot(w, h) / 2)
    return skia.GradientShader.MakeRadial(c, r, cols, pos, skia.TileMode.kClamp, flags)


def _matrix(M: np.ndarray) -> skia.Matrix:
    return skia.Matrix.MakeAll(float(M[0, 0]), float(M[0, 1]), float(M[0, 2]),
                               float(M[1, 0]), float(M[1, 1]), float(M[1, 2]), 0, 0, 1)


# ---------------------------------------------------------------- elementi vettoriali


class _Vec:
    """Un livello vettoriale: sa disegnarsi con un riempimento normale, oppure tutto con un colore pieno
    (per costruire ombre e bagliori) e con un contorno di spessore dato."""

    def __init__(self, layer, resolve, W, H):
        self.layer = layer
        if isinstance(layer, TextLayer):
            self.L = R.layout_text(layer, resolve)
            self.font = skia.Font(_typeface(self.L.font_path), self.L.size)
            self.font.setEdging(skia.Font.Edging.kAntiAlias)
            self.font.setSubpixel(True)
            self.font.setHinting(skia.FontHinting.kNone)
            extra = R.skew_matrix(self.L.skew, self.L.H)[1] if self.L.skew else 0
            self.w, self.h = self.L.W + extra, self.L.H
        elif isinstance(layer, ShapeLayer):
            self.w, self.h = max(1, int(round(layer.width))), max(1, int(round(layer.height)))
        elif isinstance(layer, GradientLayer):
            self.w, self.h = int(round(layer.width or W)), int(round(layer.height or H))
        elif isinstance(layer, PathLayer):
            self.path = _layer_path(layer)
            self.w, self.h = path_size(layer, self.path)
        self.M = R.layer_matrix(layer.transform, self.w, self.h)

    def local_path(self) -> skia.Path | None:
        """Forma del livello in coordinate locali (per le maschere di ritaglio)."""
        l = self.layer
        if isinstance(l, PathLayer):
            return self.path
        if isinstance(l, ShapeLayer) and l.shape != "circle_outline":
            return self._shape_path()
        if isinstance(l, GradientLayer):
            p = skia.Path()
            p.addRect(skia.Rect.MakeWH(self.w, self.h))
            return p
        return None

    # --- geometria
    def _shape_path(self) -> skia.Path:
        l, w, h = self.layer, self.w, self.h
        p = skia.Path()
        if l.shape == "rect":
            p.addRRect(skia.RRect.MakeRectXY(skia.Rect.MakeWH(w, h), l.corner_radius, l.corner_radius))
        elif l.shape in ("ellipse",):
            p.addOval(skia.Rect.MakeWH(w, h))
        elif l.shape == "arrow":
            head = min(w * 0.45, h * 1.1)
            shaft = h * 0.36
            pts = [(0, h / 2 - shaft / 2), (w - head, h / 2 - shaft / 2), (w - head, 0), (w, h / 2),
                   (w - head, h), (w - head, h / 2 + shaft / 2), (0, h / 2 + shaft / 2)]
            p.moveTo(*pts[0])
            for q in pts[1:]:
                p.lineTo(*q)
            p.close()
        return p

    def draw(self, c: skia.Canvas, solid: int | None = None, outline: float = 0.0):
        """solid: tutto in quel colore (per ombre). outline > 0: solo contorno di quello spessore (esterno)."""
        l = self.layer
        c.save()
        c.concat(_matrix(self.M))

        def paint(color=None, shader=None):
            p = skia.Paint(AntiAlias=True)
            if outline:
                p.setStyle(skia.Paint.kStrokeAndFill_Style)
                p.setStrokeWidth(outline * 2)
                p.setStrokeJoin(skia.Paint.kRound_Join)
                p.setStrokeCap(skia.Paint.kRound_Cap)
            if solid is not None:
                p.setColor(solid)
            elif shader is not None:
                p.setShader(shader)
            else:
                p.setColor(_color(color))
            return p

        if isinstance(l, TextLayer):
            L = self.L
            if L.skew:
                Ms, _ = R.skew_matrix(L.skew, L.H)
                c.concat(_matrix(Ms))
            gshader = None
            if L.gradient_rect:
                gx, gy, gw, gh = L.gradient_rect
                gshader = _gradient_shader(l.gradient, gx, gy, gw, gh)
            for x0, y0, x1, y1, rad, col in L.rects:
                c.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(x0, y0, x1, y1), rad, rad), paint(col))
            for ch, x, y, col in L.glyphs:
                p = paint(col) if col is not None else paint(shader=gshader)
                c.drawString(ch, x, y + L.ascent, self.font, p)
        elif isinstance(l, ShapeLayer):
            shader = _gradient_shader(l.gradient, 0, 0, self.w, self.h) if l.gradient else None
            if l.shape == "circle_outline":
                sw = l.stroke_width or max(6, min(self.w, self.h) * 0.08)
                p = paint(l.stroke_color or l.fill)
                p.setStyle(skia.Paint.kStroke_Style)
                p.setStrokeWidth(sw + outline * 2)
                c.drawOval(skia.Rect.MakeLTRB(sw / 2, sw / 2, self.w - sw / 2, self.h - sw / 2), p)
            else:
                path = self._shape_path()
                if l.fill or l.gradient:
                    c.drawPath(path, paint(l.fill, shader))
                if l.stroke_width and l.stroke_color:
                    p = paint(l.stroke_color)
                    p.setStyle(skia.Paint.kStroke_Style)
                    p.setStrokeWidth(l.stroke_width + outline * 2)
                    c.drawPath(path, p)
        elif isinstance(l, GradientLayer):
            c.drawRect(skia.Rect.MakeWH(self.w, self.h), paint(shader=_gradient_shader(l.gradient, 0, 0, self.w, self.h)))
        elif isinstance(l, PathLayer):
            c.clipRect(skia.Rect.MakeWH(self.w, self.h))
            _draw_path(c, l, self.path, self.w, self.h, solid=solid, outline=outline)
        c.restore()


def _layer_path(layer: PathLayer) -> skia.Path:
    p = parse_svg_path(layer.d)
    p.setFillType(skia.PathFillType.kEvenOdd if layer.fill_rule == "evenodd" else skia.PathFillType.kWinding)
    return p


def path_size(layer: PathLayer, path: skia.Path | None = None) -> tuple[int, int]:
    path = path or _layer_path(layer)
    b = path.computeTightBounds()
    pad = layer.stroke_width / 2
    w = layer.width or max(1.0, b.right() + pad)
    h = layer.height or max(1.0, b.bottom() + pad)
    return max(1, int(math.ceil(w))), max(1, int(math.ceil(h)))


_CAP = {"butt": skia.Paint.kButt_Cap, "round": skia.Paint.kRound_Cap, "square": skia.Paint.kSquare_Cap}
_JOIN = {"miter": skia.Paint.kMiter_Join, "round": skia.Paint.kRound_Join, "bevel": skia.Paint.kBevel_Join}


def _draw_path(c: skia.Canvas, l: PathLayer, path: skia.Path, w: int, h: int, solid=None, outline: float = 0.0):
    if l.fill or l.gradient:
        p = skia.Paint(AntiAlias=True)
        if outline:
            p.setStyle(skia.Paint.kStrokeAndFill_Style)
            p.setStrokeWidth(outline * 2)
            p.setStrokeJoin(skia.Paint.kRound_Join)
        if solid is not None:
            p.setColor(solid)
        elif l.gradient:
            p.setShader(_gradient_shader(l.gradient, 0, 0, w, h))
        else:
            p.setColor(_color(l.fill))
        c.drawPath(path, p)
    if l.stroke_width and l.stroke_color:
        p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=l.stroke_width + outline * 2)
        p.setStrokeCap(_CAP[l.line_cap])
        p.setStrokeJoin(_JOIN[l.line_join])
        if l.dash and not outline:
            p.setPathEffect(skia.DashPathEffect.Make(list(l.dash), 0))
        p.setColor(solid if solid is not None else _color(l.stroke_color))
        if solid is None and l.gradient and not (l.fill or False):
            p.setShader(_gradient_shader(l.gradient, 0, 0, w, h))
        c.drawPath(path, p)


def path_rgba(layer: PathLayer) -> np.ndarray:
    """Rasterizza un tracciato (per il renderer raster): RGBA uint8 non premoltiplicato."""
    path = _layer_path(layer)
    w, h = path_size(layer, path)
    surf = skia.Surface(w, h)
    with surf as c:
        c.clear(skia.ColorTRANSPARENT)
        _draw_path(c, layer, path, w, h)
    return surf.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_8888_ColorType,
                                           alphaType=skia.AlphaType.kUnpremul_AlphaType)


def _vector_ok(layer) -> bool:
    if isinstance(layer, ImageLayer):
        return False
    a = layer.adjust
    return not (a.blur or a.brightness or a.contrast or a.saturation or a.temperature or a.vibrance
                or a.sharpen or a.vignette)


def _draw_vector_layer(c: skia.Canvas, layer, resolve, W, H):
    v = _Vec(layer, resolve, W, H)
    effects = list(layer.effects)
    # spessore cumulato dei contorni, nell'ordine in cui il renderer raster li applica
    cum, outlines = 0.0, []
    for i, e in enumerate(effects):
        if e.type == "stroke":
            cum += e.width
            outlines.append((i, cum, e.color))

    def draw_until(canvas, i, solid):
        """Contenuto + contorni con indice < i, tutto in `solid` (sorgente per ombre/bagliori)."""
        w = max([cw for j, cw, _ in outlines if j < i] + [0])
        v.draw(canvas, solid=solid, outline=w)

    # 1) ombre e bagliori, dal più esterno (ultimo) al più interno
    for i in range(len(effects) - 1, -1, -1):
        e = effects[i]
        if e.type == "drop_shadow":
            sig = max(e.blur / 2, 0.01)
            f = skia.ImageFilters.DropShadowOnly(e.dx, e.dy, sig, sig, _color(e.color))
        elif e.type == "outer_glow":
            k = max(1, int(e.size / 2))
            boost = skia.ColorFilters.Matrix([1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1.3, 0])
            f = skia.ImageFilters.ColorFilter(
                skia.ColorFilters.Blend(_color(e.color), skia.BlendMode.kSrcIn),
                skia.ImageFilters.ColorFilter(boost, skia.ImageFilters.Blur(e.size / 2, e.size / 2,
                                                                             input=skia.ImageFilters.Dilate(k, k))))
        else:
            continue
        p = skia.Paint(ImageFilter=f)
        c.saveLayer(None, p)
        draw_until(c, i, skia.ColorBLACK)
        c.restore()
    # 2) contorni (vettoriali), dal più largo
    for _, w, col in sorted(outlines, key=lambda t: -t[1]):
        v.draw(c, solid=_color(col), outline=w)
    # 3) contenuto
    v.draw(c)


def _draw_raster_layer(c: skia.Canvas, layer, resolve, W, H, doc=None):
    L, g = R.render_layer(layer, resolve, W, H)  # già con maschera, regolazioni, effetti, opacità
    if doc is not None and layer.clip_to:
        L = R.apply_clip(L, doc, layer, resolve, W, H)
        ys, xs = np.nonzero(L[..., 3] > 0.02)
        if not len(xs):
            return
        g.visible_box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    if not g.visible_box:
        return
    x0, y0, x1, y1 = g.visible_box
    crop = R._unpremul_u8(L[y0:y1, x0:x1])
    if crop[..., 3].min() >= 250:
        # opaca: JPEG di alta qualità (nel PDF finisce così com'è, file molto più leggero)
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.fromarray(crop[..., :3]).save(buf, "JPEG", quality=92)
        img = skia.Image.MakeFromEncoded(skia.Data.MakeWithCopy(buf.getvalue()))
    else:
        img = skia.Image.fromarray(np.ascontiguousarray(crop), colorType=skia.ColorType.kRGBA_8888_ColorType,
                                   alphaType=skia.AlphaType.kUnpremul_AlphaType)
    c.drawImage(img, x0, y0, skia.SamplingOptions(skia.FilterMode.kLinear))


def draw_document(c: skia.Canvas, doc: Document, resolve, only: set | None = None, background: bool = True,
                  flat: bool = False) -> dict:
    """Disegna il documento su un canvas Skia (PDF, SVG o raster). Restituisce quali livelli sono
    vettoriali e quali raster. `only` = solo questi livelli; `flat` = senza livelli di composizione
    (saveLayer): li usa l'SVG, che applica opacità e fusione con un gruppo esterno."""
    W, H = doc.canvas.width, doc.canvas.height
    if background:
        c.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Color=_color(doc.canvas.background)))
        for ab in doc.artboards:
            if ab.background:
                c.drawRect(skia.Rect.MakeXYWH(ab.x, ab.y, ab.width, ab.height), skia.Paint(Color=_color(ab.background)))
    kinds = {}
    for layer in doc.drawable():
        if not layer.visible or (only is not None and layer.id not in only):
            continue
        vec = _vector_ok(layer)
        clip_path = None
        if layer.clip_to:
            base = next((b for b in doc.layers if b.id == layer.clip_to), None)
            if base is not None and _vector_ok(base):
                bv = _Vec(base, resolve, W, H)
                lp = bv.local_path()
                if lp is not None:
                    clip_path = skia.Path(lp)
                    clip_path.transform(_matrix(bv.M))
            if clip_path is None:
                vec = False  # ritaglio su un'immagine: il renderer raster lo applica già
        kinds[layer.id] = "vettoriale" if vec else "raster"
        if clip_path is not None:
            c.save()
            c.clipPath(clip_path, skia.ClipOp.kIntersect, True)
        need_layer = not flat and (layer.blend != "normal" or (vec and layer.opacity < 1))
        if need_layer:
            p = skia.Paint(BlendMode=_BLEND[layer.blend])
            if vec:
                p.setAlphaf(layer.opacity)  # per i raster l'opacità è già applicata
            c.saveLayer(None, p)
        if vec:
            _draw_vector_layer(c, layer, resolve, W, H)
        else:
            _draw_raster_layer(c, layer, resolve, W, H, doc if (layer.clip_to and clip_path is None) else None)
        if need_layer:
            c.restore()
        if clip_path is not None:
            c.restore()
    return kinds


# ---------------------------------------------------------------- uscite


def export_pdf(project, path: Path, dpi: float = 72, regions: list | None = None, pages: list | None = None) -> dict:
    """PDF; regions = [(x, y, w, h), ...] fa una pagina per zona (le tavole), altrimenti una pagina col canvas.
    pages = [(documento, (x, y, w, h)), ...]: pagine da documenti diversi (le varianti in serie)."""
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    k = 72.0 / dpi
    if pages is None:
        pages = [(doc, r) for r in (regions or [(0, 0, W, H)])]
    regions = [r for _, r in pages]
    stream = skia.FILEWStream(str(path))
    meta = skia.PDF.Metadata()
    meta.fTitle = project.path.stem
    meta.fCreator = "Image Agentic Engine"
    pdf = skia.PDF.MakeDocument(stream, meta)
    kinds = {}
    for d_, (x, y, w, h) in pages:
        c = pdf.beginPage(w * k, h * k)
        c.scale(k, k)
        c.translate(-x, -y)
        c.clipRect(skia.Rect.MakeXYWH(x, y, w, h))
        kinds = draw_document(c, d_, project.resolve)
        pdf.endPage()
    pdf.close()
    stream.flush()
    del stream
    return {"path": str(path), "bytes": Path(path).stat().st_size, "layers": kinds, "pages": len(regions),
            "page_mm": [[round(w * k / 72 * 25.4, 1), round(h * k / 72 * 25.4, 1)] for (_, _, w, h) in regions]}


def export_svg(project, path: Path, text_as_paths: bool = True, region: tuple | None = None) -> dict:
    """SVG. Con text_as_paths il testo diventa tracciato (identico ovunque, non serve il font).
    region = (x, y, w, h) esporta solo quella zona (una tavola)."""
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    x, y, w, h = region or (0, 0, W, H)
    flags = skia.SVGCanvas.kConvertTextToPaths_Flag if text_as_paths else 0

    def svg_of(**kw) -> tuple[str, dict]:
        stream = skia.DynamicMemoryWStream()
        c = skia.SVGCanvas.Make(skia.Rect.MakeWH(w, h), stream, flags)
        c.translate(-x, -y)
        c.clipRect(skia.Rect.MakeXYWH(x, y, w, h))
        kinds = draw_document(c, doc, project.resolve, **kw)
        del c  # chiude il documento SVG
        return bytes(stream.detachAsData()).decode("utf-8"), kinds

    # Il backend SVG di Skia scarta i livelli di composizione (saveLayer): un livello con opacità o modo di
    # fusione sparirebbe. In quel caso ogni livello si disegna a parte e finisce in un <g> con opacity e
    # mix-blend-mode, gli stessi del documento.
    vis = [l for l in doc.drawable() if l.visible]
    special = [l for l in vis if l.blend != "normal" or (_vector_ok(l) and l.opacity < 1)]
    if not special:
        text, kinds = svg_of()
    else:
        import re
        parts, kinds = [], {}
        bg, _ = svg_of(only=set())
        parts.append(_svg_inner(bg, "bg"))
        for i, l in enumerate(vis):
            frag, k = svg_of(only={l.id}, background=False, flat=True)
            kinds.update(k)
            style = []
            if l.blend != "normal":
                style.append(f"mix-blend-mode:{l.blend.replace('_', '-')}")
            op_attr = f' opacity="{l.opacity:g}"' if (k.get(l.id) == "vettoriale" and l.opacity < 1) else ""
            st = f' style="{";".join(style)}"' if style else ""
            parts.append(f'<g data-layer="{l.id}"{op_attr}{st}>{_svg_inner(frag, f"l{i}")}</g>')
        head = re.match(r'(?s)(.*?<svg[^>]*?)/?>', bg).group(1)
        text = head + '><g style="isolation:isolate">' + "".join(parts) + "</g></svg>"
    if "viewBox" not in text[:400]:  # senza viewBox l'SVG non si ridimensiona dentro <img width=...>
        text = text.replace("<svg ", f'<svg viewBox="0 0 {w:g} {h:g}" ', 1)
    Path(path).write_text(text, encoding="utf-8")
    return {"path": str(path), "bytes": Path(path).stat().st_size, "layers": kinds}


def _svg_inner(svg: str, prefix: str) -> str:
    """Il contenuto di un SVG senza l'elemento radice, con gli id resi unici (frammenti da unire)."""
    import re
    m = re.search(r"(?s)<svg[^>]*?(/>|>(.*)</svg>)", svg)
    inner = (m.group(2) or "") if m else ""
    inner = re.sub(r'\bid="([^"]+)"', lambda mm: f'id="{prefix}_{mm.group(1)}"', inner)
    inner = re.sub(r"url\(#([^)]+)\)", lambda mm: f"url(#{prefix}_{mm.group(1)})", inner)
    inner = re.sub(r'(href)="#([^"]+)"', lambda mm: f'{mm.group(1)}="#{prefix}_{mm.group(2)}"', inner)
    return inner


def render_skia(doc: Document, resolve) -> np.ndarray:
    """Stesso disegno del vettoriale, ma su una superficie raster: serve a verificare che PDF/SVG
    abbiano lo stesso aspetto del renderer principale."""
    W, H = doc.canvas.width, doc.canvas.height
    surf = skia.Surface(W, H)
    with surf as c:
        draw_document(c, doc, resolve)
    return surf.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)
