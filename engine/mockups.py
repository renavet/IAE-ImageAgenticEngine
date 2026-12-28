"""Modelli di prodotto (mockup) disegnati in vettoriale e applicazione di una grafica sopra.

Ogni modello è una sagoma in vista frontale, larga `width` px, con dettagli (cuciture, colletto, manico) e una
"area di stampa" dove va la grafica. La grafica si applica piatta (maglie, borse, poster) o curvata come su un
cilindro (tazze, borracce, cappellini). Sono illustrazioni pulite, non foto: per una foto vera di un prodotto si usa
warp_onto o garment_swap.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import render as R


def _mix(c: str, other: str, t: float) -> str:
    r1, g1, b1, a1 = R.parse_color(c)
    r2, g2, b2, _ = R.parse_color(other)
    m = lambda a, b: int(round((a * (1 - t) + b * t) * 255))
    return "#%02X%02X%02X" % (m(r1, r2), m(g1, g2), m(b1, b2))


def shade(c: str, t: float) -> str:
    """t>0 schiarisce, t<0 scurisce."""
    return _mix(c, "#FFFFFF", t) if t >= 0 else _mix(c, "#000000", -t)


def _P(pts, x, y, s):
    return "M " + " L ".join(f"{x + px * s:.1f} {y + py * s:.1f}" for px, py in pts) + " Z"


def _fmt(d: str, x, y, s) -> str:
    """Scala e sposta un tracciato scritto in unità del modello: numeri in coppie (x y) tranne gli archi."""
    out, toks = [], d.replace(",", " ").split()
    i, cmd, k = 0, None, 0
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd, k = t, 0
            out.append(t)
            i += 1
            continue
        v = float(t)
        if cmd in ("A", "a"):  # rx ry rot large sweep x y
            pos = k % 7
            if pos in (0, 1):
                v *= s
            elif pos == 5:
                v = x + v * s
            elif pos == 6:
                v = y + v * s
        elif cmd in ("H",):
            v = x + v * s
        elif cmd in ("V",):
            v = y + v * s
        else:
            v = (x if k % 2 == 0 else y) + v * s
        out.append(f"{v:.1f}")
        k += 1
        i += 1
    return " ".join(out)


# Unità: ogni modello è definito in un box di larghezza U (H varia). Ritorna parti e area di stampa.
def tshirt(color, accent):
    U, H = 570, 600
    body = ("M 110 22 L 210 0 C 225 45 345 45 360 0 L 460 22 L 570 95 L 520 218 L 447 188 L 447 600 "
            "L 123 600 L 123 188 L 50 218 L 0 95 Z")
    parts = [("base", body, {"fill": color}),
             ("colletto", "M 210 0 C 225 45 345 45 360 0", {"fill": None, "stroke": 14, "stroke_color": shade(color, -0.25)}),
             ("cuciture", "M 123 22 L 123 188 M 447 22 L 447 188 M 60 196 L 112 172 M 510 196 L 458 172",
              {"fill": None, "stroke": 3, "stroke_color": shade(color, -0.3), "dash": [10, 8]})]
    return U, H, parts, (175, 110, 220, 260), "flat"


def hoodie(color, accent):
    U, H = 600, 660
    body = ("M 175 40 L 230 20 L 370 20 L 425 40 L 520 80 L 600 560 L 530 580 L 470 250 L 470 660 L 130 660 "
            "L 130 250 L 70 580 L 0 560 L 80 80 Z")
    hood = "M 215 30 C 205 -40 395 -40 385 30 C 360 110 240 110 215 30 Z"
    parts = [("base", body, {"fill": color}),
             ("cappuccio", hood, {"fill": shade(color, -0.18)}),
             ("apertura", "M 250 45 C 270 100 330 100 350 45 C 330 70 270 70 250 45 Z", {"fill": shade(color, -0.45)}),
             ("lacci", "M 280 85 L 274 190 M 320 85 L 326 190", {"fill": None, "stroke": 6, "stroke_color": accent}),
             ("tasca", "M 195 470 L 405 470 L 440 600 L 160 600 Z", {"fill": None, "stroke": 4, "stroke_color": shade(color, -0.3)}),
             ("polsini", "M 8 532 L 72 552 M 528 552 L 592 532 M 130 630 L 470 630",
              {"fill": None, "stroke": 4, "stroke_color": shade(color, -0.3)})]
    return U, H, parts, (200, 150, 200, 230), "flat"


def mug(color, accent):
    U, H = 470, 420
    parts = [("manico", "M 340 110 C 470 100 470 320 340 310", {"fill": None, "stroke": 34, "stroke_color": color}),
             ("base", "M 0 30 C 0 12 12 0 30 0 L 310 0 C 328 0 340 12 340 30 L 340 390 C 340 408 328 420 310 420 "
                      "L 30 420 C 12 420 0 408 0 390 Z", {"fill": color}),
             ("bordo", "M 0 30 C 0 12 12 0 30 0 L 310 0 C 328 0 340 12 340 30 L 340 26 L 0 26 Z", {"fill": accent})]
    return U, H, parts, (45, 70, 250, 290), "cylinder"


def tote(color, accent):
    U, H = 480, 680
    parts = [("manici", "M 110 140 C 110 -30 230 -30 230 140 M 250 140 C 250 -30 370 -30 370 140",
              {"fill": None, "stroke": 22, "stroke_color": shade(color, -0.12), "cap": "butt"}),
             ("base", "M 0 126 L 480 126 L 480 680 L 0 680 Z", {"fill": color}),
             ("cuciture", "M 10 150 L 470 150", {"fill": None, "stroke": 3, "stroke_color": shade(color, -0.25), "dash": [9, 7]})]
    return U, H, parts, (60, 210, 360, 400), "flat"


def cap(color, accent):
    U, H = 520, 330
    crown = "M 40 250 C 30 -20 490 -20 480 250 Z"
    brim = "M 10 250 C 120 230 400 230 510 250 C 470 330 50 330 10 250 Z"
    parts = [("base", crown, {"fill": color}),
             ("spicchi", "M 260 50 C 200 110 185 200 190 250 M 260 50 C 320 110 335 200 330 250",
              {"fill": None, "stroke": 3, "stroke_color": shade(color, -0.25)}),
             ("bottone", "M 246 52 A 14 9 0 1 0 274 52 A 14 9 0 1 0 246 52 Z", {"fill": shade(color, -0.2)}),
             ("visiera", brim, {"fill": accent})]
    return U, H, parts, (165, 95, 190, 130), "cylinder"


def poster(color, accent):
    U, H = 500, 700
    parts = [("base", "M 0 0 L 500 0 L 500 700 L 0 700 Z", {"fill": accent}),
             ("passepartout", "M 24 24 L 476 24 L 476 676 L 24 676 Z", {"fill": color})]
    return U, H, parts, (60, 60, 380, 580), "flat"


def bottle(color, accent):
    U, H = 200, 620
    body = ("M 70 0 L 130 0 L 130 60 C 130 80 200 110 200 160 L 200 590 C 200 606 186 620 170 620 L 30 620 "
            "C 14 620 0 606 0 590 L 0 160 C 0 110 70 80 70 60 Z")
    parts = [("base", body, {"fill": color}),
             ("tappo", "M 64 0 L 136 0 L 136 70 L 64 70 Z", {"fill": accent})]
    return U, H, parts, (15, 230, 170, 300), "cylinder"


TEMPLATES = {"tshirt": tshirt, "hoodie": hoodie, "mug": mug, "tote": tote, "cap": cap, "poster": poster,
             "bottle": bottle}


def build(kind: str, x: float, y: float, width: float, color: str, accent: str):
    if kind not in TEMPLATES:
        raise ValueError(f"modello sconosciuto '{kind}'. Disponibili: {sorted(TEMPLATES)}")
    U, H, parts, area, warp = TEMPLATES[kind](color, accent)
    s = width / U
    out = [(role, _fmt(d, x, y, s), {**st, "stroke": st.get("stroke", 0) * s}) for role, d, st in parts]
    ax, ay, aw, ah = area
    return out, [x + ax * s, y + ay * s, aw * s, ah * s], warp, H * s


# ---------------------------------------------------------------- grafica curvata

def cylinder_warp(rgba: np.ndarray, max_angle: float = 70, bend: float = 0.06, shading: float = 0.25) -> np.ndarray:
    """Come la grafica appare su un cilindro visto di fronte: compressa verso i bordi, bordi in alto e in basso
    leggermente curvi (vista appena dall'alto), più scura dove la superficie gira."""
    h, w = rgba.shape[:2]
    a = math.radians(max_angle)
    xo = np.linspace(-1, 1, w, dtype=np.float32)
    theta = np.arcsin(np.clip(xo * math.sin(a), -1, 1))
    xs = (theta / a + 1) / 2 * (w - 1)
    pad = int(math.ceil(bend * h)) + 2
    yo = np.arange(h + pad, dtype=np.float32)
    curve = bend * h * (1 - np.cos(theta)) / (1 - math.cos(a))  # i bordi scendono verso i lati
    mx = np.repeat(xs[None, :], h + pad, 0)
    my = yo[:, None] - curve[None, :]
    out = cv2.remap(rgba, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_CUBIC,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    light = (1 - shading) + shading * np.cos(theta) ** 0.7
    out = out.astype(np.float32)
    out[..., :3] *= light[None, :, None]
    return np.clip(out, 0, 255).astype(np.uint8)
