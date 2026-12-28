"""Operazioni sulle forme vettoriali: booleane (unisci, sottrai, interseca, escludi), ripetizioni (griglia,
mattoni, radiale) e simmetrie. Tutto resta vettoriale: il risultato è un tracciato SVG modificabile.

Ogni livello vettoriale (tracciato, forma, testo) si trasforma nella sua sagoma in coordinate del canvas,
posizione, scala e rotazione comprese; i testi diventano i contorni delle lettere.
"""
from __future__ import annotations

import math

import numpy as np
import skia

from . import render as R
from .model import GradientLayer, ImageLayer, PathLayer, ShapeLayer, TextLayer
from .vector import _Vec, _matrix

OPS = {"union": skia.PathOp.kUnion_PathOp, "subtract": skia.PathOp.kDifference_PathOp,
       "intersect": skia.PathOp.kIntersect_PathOp, "exclude": skia.PathOp.kXOR_PathOp}


class NotVector(ValueError):
    pass


def _stroke_to_fill(path: skia.Path, width: float, cap="round", join="round") -> skia.Path:
    p = skia.Paint(Style=skia.Paint.kStroke_Style, StrokeWidth=width)
    p.setStrokeCap({"butt": skia.Paint.kButt_Cap, "round": skia.Paint.kRound_Cap,
                    "square": skia.Paint.kSquare_Cap}[cap])
    p.setStrokeJoin({"miter": skia.Paint.kMiter_Join, "round": skia.Paint.kRound_Join,
                     "bevel": skia.Paint.kBevel_Join}[join])
    out = skia.Path()
    p.getFillPath(path, out)
    return out


def local_outline(v: _Vec) -> skia.Path:
    """Sagoma piena del livello nelle sue coordinate locali (riempimento più eventuale contorno)."""
    l = v.layer
    if isinstance(l, PathLayer):
        base = skia.Path(v.path)
        filled = bool(l.fill or l.gradient)
        if l.stroke_width and l.stroke_color:
            st = _stroke_to_fill(base, l.stroke_width, l.line_cap, l.line_join)
            base = skia.Op(base, st, OPS["union"]) if filled else st
        box = skia.Path()  # come nel disegno: ciò che esce dal riquadro del livello non c'è
        box.addRect(skia.Rect.MakeWH(v.w, v.h))
        return skia.Op(base, box, OPS["intersect"]) or base
    if isinstance(l, ShapeLayer):
        if l.shape == "circle_outline":
            sw = l.stroke_width or max(6, min(v.w, v.h) * 0.08)
            ring = skia.Path()
            ring.addOval(skia.Rect.MakeLTRB(sw / 2, sw / 2, v.w - sw / 2, v.h - sw / 2))
            return _stroke_to_fill(ring, sw)
        base = v._shape_path()
        if l.stroke_width and l.stroke_color:
            st = _stroke_to_fill(base, l.stroke_width, "butt", "miter")
            return skia.Op(base, st, OPS["union"]) if (l.fill or l.gradient) else st
        return base
    if isinstance(l, TextLayer):
        L = v.L
        out = skia.Path()
        for ch, x, y, _ in L.glyphs:
            if not ch.strip():
                continue
            g = v.font.textToGlyphs(ch)
            if not g:
                continue
            gp = v.font.getPath(g[0])
            if gp is None:
                continue
            gp.offset(x, y + L.ascent)
            out.addPath(gp)
        for x0, y0, x1, y1, rad, _ in L.rects:  # riquadri ed evidenziazioni fanno parte della sagoma
            out.addRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(x0, y0, x1, y1), rad, rad))
        if L.skew:
            Ms, _ = R.skew_matrix(L.skew, L.H)
            out.transform(_matrix(Ms))
        return skia.Op(out, skia.Path(), OPS["union"]) or out  # risolve sovrapposizioni tra lettere
    raise NotVector(f"il livello '{l.name or l.id}' non è vettoriale (immagine o gradiente)")


def canvas_outline(layer, resolve, W: int, H: int) -> skia.Path:
    """Sagoma piena del livello in coordinate del canvas."""
    if isinstance(layer, (ImageLayer, GradientLayer)):
        raise NotVector(f"il livello '{layer.name or layer.id}' non è vettoriale (immagine o gradiente)")
    v = _Vec(layer, resolve, W, H)
    p = local_outline(v)
    p.transform(_matrix(v.M))
    return p


def boolean(paths: list[skia.Path], mode: str) -> skia.Path:
    """union: tutto insieme; subtract: il primo meno tutti gli altri; intersect: solo la parte comune;
    exclude: le parti coperte un numero dispari di volte."""
    if mode not in OPS:
        raise ValueError(f"mode deve essere uno tra {list(OPS)}")
    res = paths[0]
    for p in paths[1:]:
        r = skia.Op(res, p, OPS[mode])
        if r is None:
            raise ValueError("operazione booleana non riuscita (tracciato degenere?)")
        res = r
    return res


def to_svg_d(path: skia.Path, dx: float = 0, dy: float = 0, nd: int = 2) -> str:
    """skia.Path -> attributo d SVG (le coniche, cioè archi di cerchio ed ellisse, diventano cubiche)."""
    def f(pt):
        return f"{pt.x() + dx:.{nd}f} {pt.y() + dy:.{nd}f}"

    out = []
    it = skia.Path.Iter(path, False)
    while True:
        verb, pts = it.next()
        V = skia.Path.Verb
        if verb == V.kDone_Verb:
            break
        if verb == V.kMove_Verb:
            out.append("M " + f(pts[0]))
        elif verb == V.kLine_Verb:
            out.append("L " + f(pts[1]))
        elif verb == V.kQuad_Verb:
            out.append("Q " + f(pts[1]) + " " + f(pts[2]))
        elif verb == V.kCubic_Verb:
            out.append("C " + f(pts[1]) + " " + f(pts[2]) + " " + f(pts[3]))
        elif verb == V.kConic_Verb:
            w = it.conicWeight()
            k = 4 * w / (3 * (1 + w))  # esatto per archi di cerchio, ottimo per le ellissi
            p0, p1, p2 = pts
            c1 = skia.Point(p0.x() + k * (p1.x() - p0.x()), p0.y() + k * (p1.y() - p0.y()))
            c2 = skia.Point(p2.x() + k * (p1.x() - p2.x()), p2.y() + k * (p1.y() - p2.y()))
            out.append("C " + f(c1) + " " + f(c2) + " " + f(p2))
        elif verb == V.kClose_Verb:
            out.append("Z")
    return " ".join(out)


# ---------------------------------------------------------------- ripetizioni e simmetrie

def _affine(a, b, c, d, e, f) -> skia.Matrix:
    return skia.Matrix.MakeAll(a, b, c, d, e, f, 0, 0, 1)


def rot_about(cx: float, cy: float, deg: float, scale: float = 1.0) -> skia.Matrix:
    m = skia.Matrix()
    m.setRotate(-deg, cx, cy)  # come il resto del motore: gradi positivi = senso antiorario
    if scale != 1:
        m.postScale(scale, scale, cx, cy)
    return m


def grid_copies(bbox, cols: int, rows: int, dx: float, dy: float, offset: float = 0.0, half_drop: bool = False,
                rotate_step: float = 0.0, origin=None) -> list[skia.Matrix]:
    """Matrici delle copie su una griglia. offset: spostamento orizzontale delle righe dispari (0.5 = mattoni);
    half_drop: spostamento verticale delle colonne dispari di mezza cella (motivo "a mezza caduta")."""
    x0, y0, x1, y1 = bbox
    ox, oy = origin if origin is not None else (x0, y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    mats = []
    for r in range(rows):
        for c in range(cols):
            tx = ox - x0 + c * dx + (offset * dx if r % 2 else 0)
            ty = oy - y0 + r * dy + (0.5 * dy if half_drop and c % 2 else 0)
            m = rot_about(cx, cy, rotate_step * (r * cols + c)) if rotate_step else skia.Matrix()
            m.postTranslate(tx, ty)
            mats.append(m)
    return mats


def radial_copies(count: int, center, rotate_copies: bool = True, bbox=None) -> list[skia.Matrix]:
    cx, cy = center
    mats = []
    for i in range(count):
        a = 360.0 * i / count
        if rotate_copies:
            mats.append(rot_about(cx, cy, a))
        else:  # le copie girano attorno al centro ma restano dritte
            bx = (bbox[0] + bbox[2]) / 2 - cx
            by = (bbox[1] + bbox[3]) / 2 - cy
            t = math.radians(-a)
            nx, ny = bx * math.cos(t) - by * math.sin(t), bx * math.sin(t) + by * math.cos(t)
            m = skia.Matrix()
            m.setTranslate(nx - bx, ny - by)
            mats.append(m)
    return mats


def mirror_copies(axis: str, at_x: float, at_y: float) -> list[skia.Matrix]:
    mats = [skia.Matrix()]
    if axis in ("vertical", "both"):
        mats.append(_affine(-1, 0, 2 * at_x, 0, 1, 0))
    if axis in ("horizontal", "both"):
        mats.append(_affine(1, 0, 0, 0, -1, 2 * at_y))
    if axis == "both":
        mats.append(_affine(-1, 0, 2 * at_x, 0, -1, 2 * at_y))
    return mats


def apply_copies(path: skia.Path, mats: list[skia.Matrix]) -> skia.Path:
    out = skia.Path()
    for m in mats:
        q = skia.Path(path)
        q.transform(m)
        out.addPath(q)
    return out


def cv_affine(m: skia.Matrix) -> np.ndarray:
    """skia.Matrix -> matrice 2x3 per cv2.warpAffine (copie raster di immagini)."""
    return np.array([[m.getScaleX(), m.getSkewX(), m.getTranslateX()],
                     [m.getSkewY(), m.getScaleY(), m.getTranslateY()]], np.float32)
