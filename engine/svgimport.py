"""SVG -> livelli nativi dell'engine.

Ogni forma (path, rect, circle, ellipse, line, polyline, polygon) diventa un PathLayer con il tracciato già
trasformato in coordinate del canvas; i testi diventano TextLayer; gradienti lineari e radiali diventano
Gradient. Stili da attributi, da style="..." e ereditati dai gruppi. Così un SVG scritto da qualsiasi modello
(o un logo esistente) diventa un documento a livelli modificabile, criticabile ed esportabile.
Non supportati (vengono segnalati): filtri, maschere, clipPath, pattern, use/symbol, immagini incorporate.
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

import skia

from .paths import parse_svg_path
from .textpath import path_to_svg

NAMED = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000", "blue": "#0000FF",
         "yellow": "#FFFF00", "orange": "#FFA500", "purple": "#800080", "gray": "#808080", "grey": "#808080",
         "pink": "#FFC0CB", "brown": "#A52A2A", "navy": "#000080", "teal": "#008080", "gold": "#FFD700",
         "silver": "#C0C0C0", "maroon": "#800000", "olive": "#808000", "lime": "#00FF00", "aqua": "#00FFFF",
         "cyan": "#00FFFF", "magenta": "#FF00FF", "fuchsia": "#FF00FF", "beige": "#F5F5DC", "ivory": "#FFFFF0",
         "skyblue": "#87CEEB", "darkgreen": "#006400", "darkblue": "#00008B", "darkred": "#8B0000",
         "lightgray": "#D3D3D3", "lightgrey": "#D3D3D3", "darkgray": "#A9A9A9", "darkgrey": "#A9A9A9",
         "tan": "#D2B48C", "coral": "#FF7F50", "salmon": "#FA8072", "crimson": "#DC143C", "indigo": "#4B0082",
         "violet": "#EE82EE", "khaki": "#F0E68C", "chocolate": "#D2691E", "sienna": "#A0522D",
         "forestgreen": "#228B22", "steelblue": "#4682B4", "slategray": "#708090", "wheat": "#F5DEB3"}
INHERITED = ("fill", "stroke", "stroke-width", "stroke-dasharray", "fill-opacity", "stroke-opacity", "fill-rule", "font-size",
             "font-family", "font-weight", "text-anchor", "stroke-linecap", "stroke-linejoin")


def _tag(el) -> str:
    return el.tag.split("}")[-1]


def parse_color(v: str | None, opacity: float = 1.0) -> str | None:
    """Colore SVG -> #RRGGBB o #RRGGBBAA; None per 'none'."""
    if v is None:
        return None
    v = v.strip().lower()
    if v in ("none", "transparent", ""):
        return None
    if v in NAMED:
        v = NAMED[v]
    m = re.match(r"rgba?\(([^)]*)\)", v)
    if m:
        parts = [p.strip() for p in m.group(1).split(",")]
        rgb = [int(round(float(p[:-1]) * 2.55)) if p.endswith("%") else int(float(p)) for p in parts[:3]]
        if len(parts) > 3:
            opacity *= float(parts[3])
        v = "#%02X%02X%02X" % tuple(max(0, min(255, c)) for c in rgb)
    if not v.startswith("#"):
        raise ValueError(f"colore non supportato: {v}")
    s = v[1:]
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    s = s.upper()[:6]
    a = max(0.0, min(1.0, opacity))
    return "#" + s + ("" if a >= 0.999 else "%02X" % int(round(a * 255)))


def _style(el, parent: dict) -> dict:
    st = {k: v for k, v in parent.items() if k in INHERITED}
    for k in INHERITED + ("opacity", "stop-color", "stop-opacity"):
        if el.get(k) is not None:
            st[k] = el.get(k)
    for decl in (el.get("style") or "").split(";"):
        if ":" in decl:
            k, v = decl.split(":", 1)
            st[k.strip()] = v.strip()
    st["_opacity"] = parent.get("_opacity", 1.0) * float(st.pop("opacity", 1))
    return st


def _num(v, default=0.0, ref=None):
    if v is None:
        return default
    v = str(v).strip()
    if v.endswith("%") and ref is not None:
        return float(v[:-1]) / 100 * ref
    v = re.sub(r"(px|pt)$", "", v)
    return float(v)


def parse_transform(t: str | None) -> skia.Matrix:
    m = skia.Matrix()
    if not t:
        return m
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", t):
        a = [float(x) for x in re.split(r"[\s,]+", args.strip()) if x]
        k = skia.Matrix()
        if name == "translate":
            k.setTranslate(a[0], a[1] if len(a) > 1 else 0)
        elif name == "scale":
            k.setScale(a[0], a[1] if len(a) > 1 else a[0])
        elif name == "rotate":
            if len(a) == 3:
                k.setRotate(a[0], a[1], a[2])
            else:
                k.setRotate(a[0])
        elif name == "skewX":
            k.setSkew(math.tan(math.radians(a[0])), 0)
        elif name == "skewY":
            k.setSkew(0, math.tan(math.radians(a[0])))
        elif name == "matrix":
            k.setAll(a[0], a[2], a[4], a[1], a[3], a[5], 0, 0, 1)
        m = skia.Matrix.Concat(m, k)
    return m


def _shape_d(el) -> str | None:
    t = _tag(el)
    g = lambda k, d=0.0: _num(el.get(k), d)
    if t == "path":
        return el.get("d")
    if t == "rect":
        x, y, w, h = g("x"), g("y"), g("width"), g("height")
        rx = el.get("rx"); ry = el.get("ry")
        rx = _num(rx if rx is not None else ry, 0); ry = _num(ry if ry is not None else el.get("rx"), 0)
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if rx <= 0:
            return f"M {x} {y} H {x + w} V {y + h} H {x} Z"
        return (f"M {x + rx} {y} H {x + w - rx} A {rx} {ry} 0 0 1 {x + w} {y + ry} V {y + h - ry} "
                f"A {rx} {ry} 0 0 1 {x + w - rx} {y + h} H {x + rx} A {rx} {ry} 0 0 1 {x} {y + h - ry} "
                f"V {y + ry} A {rx} {ry} 0 0 1 {x + rx} {y} Z")
    if t in ("circle", "ellipse"):
        cx, cy = g("cx"), g("cy")
        rx = g("r") if t == "circle" else g("rx")
        ry = g("r") if t == "circle" else g("ry")
        return (f"M {cx - rx} {cy} A {rx} {ry} 0 1 0 {cx + rx} {cy} A {rx} {ry} 0 1 0 {cx - rx} {cy} Z")
    if t == "line":
        return f"M {g('x1')} {g('y1')} L {g('x2')} {g('y2')}"
    if t in ("polyline", "polygon"):
        nums = [float(v) for v in re.split(r"[\s,]+", (el.get("points") or "").strip()) if v]
        pts = list(zip(nums[0::2], nums[1::2]))
        if not pts:
            return None
        d = "M " + " L ".join(f"{x} {y}" for x, y in pts)
        return d + (" Z" if t == "polygon" else "")
    return None


def _gradient(gel, defs, bbox, matrix) -> dict | None:
    """Gradiente SVG -> dizionario Gradient dell'engine (approssimato sul riquadro della forma)."""
    href = gel.get("{http://www.w3.org/1999/xlink}href") or gel.get("href")
    stops_el = list(gel.iter())
    if href and href.startswith("#") and href[1:] in defs and not [s for s in stops_el if _tag(s) == "stop"]:
        stops_el = list(defs[href[1:]].iter())
    stops = []
    for s in stops_el:
        if _tag(s) != "stop":
            continue
        st = _style(s, {})
        off = s.get("offset", "0")
        off = float(off[:-1]) / 100 if off.endswith("%") else float(off)
        col = parse_color(st.get("stop-color", "#000000"), float(st.get("stop-opacity", 1)))
        stops.append([max(0.0, min(1.0, off)), col or "#00000000"])
    if len(stops) < 2:
        return None
    user = gel.get("gradientUnits") == "userSpaceOnUse"
    x0, y0, x1, y1 = bbox
    bw, bh = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    if _tag(gel) == "linearGradient":
        gx1, gy1 = _num(gel.get("x1"), 0, 1), _num(gel.get("y1"), 0, 1)
        gx2, gy2 = _num(gel.get("x2"), 1, 1), _num(gel.get("y2"), 0, 1)
        if user:
            p = matrix.mapPoints([skia.Point(gx1, gy1), skia.Point(gx2, gy2)])
            dx, dy = p[1].x() - p[0].x(), p[1].y() - p[0].y()
        else:
            dx, dy = (gx2 - gx1) * bw, (gy2 - gy1) * bh
        ang = math.degrees(math.atan2(dy, dx))
        return {"kind": "linear", "angle": ang, "stops": stops}
    cx, cy, r = _num(gel.get("cx"), 0.5, 1), _num(gel.get("cy"), 0.5, 1), _num(gel.get("r"), 0.5, 1)
    if user:
        p = matrix.mapPoints([skia.Point(cx, cy)])[0]
        cx, cy = (p.x() - x0) / bw, (p.y() - y0) / bh
        r = r * math.sqrt(abs(matrix.getScaleX() * matrix.getScaleY())) / (math.hypot(bw, bh) / 2)
    else:
        r = r * max(bw, bh) / (math.hypot(bw, bh) / 2)
    return {"kind": "radial", "center": [cx, cy], "radius": max(0.01, r), "stops": stops}


def convert(svg_text: str, x: float = 0, y: float = 0, width: float | None = None, height: float | None = None,
            fonts: dict | None = None):
    """Restituisce (lista di dizionari-livello, avvisi). width/height: dimensioni a cui portare il disegno
    (default: quelle dell'SVG); x,y: dove metterlo nel canvas."""
    root = ET.fromstring(svg_text)
    warnings = set()
    vb = [float(v) for v in re.split(r"[\s,]+", root.get("viewBox", "").strip()) if v] or None
    sw = _num(root.get("width"), vb[2] if vb else 100) if root.get("width") and not str(root.get("width")).endswith("%") else (vb[2] if vb else 100)
    sh = _num(root.get("height"), vb[3] if vb else 100) if root.get("height") and not str(root.get("height")).endswith("%") else (vb[3] if vb else 100)
    vx, vy, vw, vh = vb if vb else (0, 0, sw, sh)
    W = width or (height * vw / vh if height else sw)
    H = height or (width * vh / vw if width else sh)
    k = min(W / vw, H / vh)  # preserveAspectRatio xMidYMid meet
    base = skia.Matrix()
    base.setTranslate(x + (W - vw * k) / 2 - vx * k, y + (H - vh * k) / 2 - vy * k)
    base.preScale(k, k)
    defs = {el.get("id"): el for el in root.iter() if el.get("id")}
    out = []
    fonts = fonts or {}

    def walk(el, mat, st, depth):
        t = _tag(el)
        if t in ("defs", "linearGradient", "radialGradient", "style", "title", "desc", "metadata", "clipPath",
                 "mask", "pattern", "symbol", "filter", "marker"):
            if t in ("clipPath", "mask", "filter", "pattern"):
                warnings.add(f"<{t}> non supportato: ignorato")
            return
        if t in ("use", "image", "foreignObject"):
            warnings.add(f"<{t}> non supportato: ignorato")
            return
        m = skia.Matrix.Concat(mat, parse_transform(el.get("transform")))
        s = _style(el, st)
        if el.get("filter") or "filter" in (el.get("style") or ""):
            warnings.add("filtri SVG ignorati")
        if t in ("svg", "g", "a", "switch"):
            for ch in el:
                walk(ch, m, s, depth + 1)
            return
        if t == "text":
            _text(el, m, s)
            return
        d = _shape_d(el)
        if not d:
            return
        p = parse_svg_path(d)
        p.transform(m)
        b = p.computeTightBounds()
        bbox = (b.left(), b.top(), b.right(), b.bottom())
        op_ = s["_opacity"]
        fill_v = s.get("fill", "#000000" if t not in ("line", "polyline") else "none")
        stroke_v = s.get("stroke")
        # tracciato in coordinate locali (origine nell'angolo del suo riquadro): così i gradienti si
        # distribuiscono sulla forma, come in SVG
        local = skia.Path(p)
        local.offset(-b.left(), -b.top())
        layer = {"type": "path", "d": path_to_svg(local), "name": el.get("id") or t,
                 "transform": {"x": b.left(), "y": b.top()},
                 "fill_rule": "evenodd" if s.get("fill-rule") == "evenodd" else "nonzero"}
        grad = None
        if fill_v and fill_v.startswith("url("):
            ref = re.search(r"#([^)'\"]+)", fill_v)
            if ref and ref.group(1) in defs:
                grad = _gradient(defs[ref.group(1)], defs, bbox, m)
            layer["fill"] = None
            if grad:
                layer["gradient"] = grad
            else:
                warnings.add("riempimento con pattern o riferimento mancante: lasciato vuoto")
        else:
            layer["fill"] = parse_color(fill_v, float(s.get("fill-opacity", 1)))
        if stroke_v and not stroke_v.startswith("url("):
            scol = parse_color(stroke_v, float(s.get("stroke-opacity", 1)))
            if scol:
                scale = math.sqrt(abs(m.getScaleX() * m.getScaleY() - m.getSkewX() * m.getSkewY()))
                layer["stroke_width"] = max(0.1, _num(s.get("stroke-width"), 1) * scale)
                layer["stroke_color"] = scol
                if s.get("stroke-linecap") in ("butt", "round", "square"):
                    layer["line_cap"] = s["stroke-linecap"]
                if s.get("stroke-linejoin") in ("miter", "round", "bevel"):
                    layer["line_join"] = s["stroke-linejoin"]
                dash = s.get("stroke-dasharray")
                if dash and dash != "none":
                    vals = [float(v) * scale for v in re.split(r"[\s,]+", dash.strip()) if v]
                    if vals and any(vals):
                        layer["dash"] = vals if len(vals) % 2 == 0 else vals * 2
        if not layer.get("fill") and not grad and not layer.get("stroke_color"):
            return
        if op_ < 0.999:
            layer["opacity"] = op_
        out.append(layer)

    def _text(el, m, s):
        txt = "".join(el.itertext()).strip()
        if not txt:
            return
        size = _num(s.get("font-size"), 16) * math.sqrt(abs(m.getScaleX() * m.getScaleY()))
        pt = m.mapPoints([skia.Point(_num(el.get("x"), 0), _num(el.get("y"), 0))])[0]
        family = (s.get("font-family") or "").lower()
        bold = (s.get("font-weight") or "") in ("bold", "700", "800", "900")
        font = fonts.get("bold" if bold else "regular", "fonts/Poppins-Bold.ttf")
        for key, f in fonts.items():
            if key in family:
                font = f
        anchor = s.get("text-anchor", "start")
        col = parse_color(s.get("fill", "#000000"), float(s.get("fill-opacity", 1))) or "#000000"
        ascent = size * 0.95  # dalla linea di base al bordo alto, circa
        layer = {"type": "text", "text": txt, "size": size, "color": col, "font": font,
                 "name": el.get("id") or f"testo: {txt[:20]}",
                 "align": {"middle": "center", "end": "right"}.get(anchor, "left"),
                 "transform": {"x": pt.x(), "y": pt.y() - ascent}}
        if anchor in ("middle", "end"):
            span = size * 0.6 * len(txt) * 2  # riquadro abbastanza largo per allineare attorno al punto
            layer["max_width"] = span
            layer["transform"]["x"] = pt.x() - (span / 2 if anchor == "middle" else span)
        if s["_opacity"] < 0.999:
            layer["opacity"] = s["_opacity"]
        out.append(layer)

    walk(root, base, {"_opacity": 1.0}, 0)
    return out, sorted(warnings), (W, H)
