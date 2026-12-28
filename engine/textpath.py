"""Testo lungo un tracciato (cerchi dei distintivi, archi, onde).

Le lettere diventano contorni vettoriali (dal font, con skia) disposti lungo la curva: il risultato è un normale
tracciato SVG, quindi raster ed export PDF/SVG lo trattano come qualsiasi forma. I parametri restano nel livello
(campo `source`) per poter cambiare testo, font o curva e rigenerarlo.
"""
from __future__ import annotations

import math

import skia

from .paths import parse_svg_path


def arc_d(cx: float, cy: float, r: float, side: str = "top", span: float = 180) -> str:
    """Arco guida da sinistra a destra. side="top": sopra il centro, lettere verso l'esterno;
    side="bottom": sotto il centro, lettere che si leggono da sinistra a destra con la testa verso il centro."""
    half = math.radians(span / 2)
    if side == "top":
        a0, a1, sweep = -math.pi / 2 - half, -math.pi / 2 + half, 1
    else:
        a0, a1, sweep = math.pi / 2 + half, math.pi / 2 - half, 0
    x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
    x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
    large = 1 if span > 180 else 0
    return f"M {x0:.2f} {y0:.2f} A {r:.2f} {r:.2f} 0 {large} {sweep} {x1:.2f} {y1:.2f}"


def path_to_svg(p: skia.Path) -> str:
    out = []
    it = skia.Path.Iter(p, False)
    f = lambda pt: f"{pt.x():.2f} {pt.y():.2f}"
    while True:
        verb, pts = it.next()
        if verb == skia.Path.Verb.kDone_Verb:
            break
        if verb == skia.Path.Verb.kMove_Verb:
            out.append("M " + f(pts[0]))
        elif verb == skia.Path.Verb.kLine_Verb:
            out.append("L " + f(pts[1]))
        elif verb == skia.Path.Verb.kQuad_Verb:
            out.append(f"Q {f(pts[1])} {f(pts[2])}")
        elif verb == skia.Path.Verb.kCubic_Verb:
            out.append(f"C {f(pts[1])} {f(pts[2])} {f(pts[3])}")
        elif verb == skia.Path.Verb.kConic_Verb:
            w = it.conicWeight()
            quads = skia.Path.ConvertConicToQuads(pts[0], pts[1], pts[2], w, 2)
            for i in range(1, len(quads), 2):
                out.append(f"Q {f(quads[i])} {f(quads[i + 1])}")
        elif verb == skia.Path.Verb.kClose_Verb:
            out.append("Z")
    return " ".join(out)


def text_on_path(text: str, guide_d: str, font_path: str, size: float, letter_spacing: float = 0.0,
                 align: str = "center", offset: float = 0.0, baseline: str = "on", uppercase: bool = False) -> str:
    """Contorni delle lettere disposti lungo `guide_d`. baseline: "on" (lettere appoggiate sulla curva),
    "center" (la curva passa a metà altezza delle maiuscole), "below" (lettere appese sotto la curva)."""
    if uppercase:
        text = text.upper()
    tf = skia.Typeface.MakeFromFile(str(font_path))
    if tf is None:
        raise ValueError(f"font non leggibile: {font_path}")
    font = skia.Font(tf, size)
    glyphs = font.textToGlyphs(text)
    widths = font.getWidths(glyphs)
    extra = letter_spacing * size
    total = sum(widths) + extra * max(0, len(glyphs) - 1)
    meas = skia.PathMeasure(parse_svg_path(guide_d), False)
    L = meas.getLength()
    if L <= 0:
        raise ValueError("tracciato guida vuoto")
    if total > L * 1.001:
        raise ValueError(f"il testo è più lungo della curva ({total:.0f} px contro {L:.0f}): "
                         "riduci size o letter_spacing, o allunga la curva")
    start = {"left": 0.0, "center": (L - total) / 2, "right": L - total}[align] + offset
    cap = font.getMetrics().fCapHeight or size * 0.7
    shift = {"on": 0.0, "center": cap / 2, "below": cap}[baseline]
    out = skia.Path()
    s = start
    for g, w in zip(glyphs, widths):
        mid = s + w / 2
        if 0 <= mid <= L:
            pos, tan = meas.getPosTan(mid)
            gp = font.getPath(g)
            if gp is not None and not gp.isEmpty():
                m = skia.Matrix()
                m.setTranslate(pos.x(), pos.y())
                m.preRotate(math.degrees(math.atan2(tan.y(), tan.x())))
                m.preTranslate(-w / 2, shift)
                gp.transform(m)
                out.addPath(gp)
        s += w + extra
    return path_to_svg(out)
