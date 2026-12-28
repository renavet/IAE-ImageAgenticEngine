"""Tracciati vettoriali: parser dei dati di percorso SVG (attributo `d`) in skia.Path.

Comandi supportati (assoluti e relativi): M L H V C S Q T A Z.
"""
from __future__ import annotations

import math
import re

import skia

_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_NARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def parse_svg_path(d: str) -> skia.Path:
    toks = _TOKEN.findall(d or "")
    p = skia.Path()
    i, cmd = 0, None
    cx = cy = sx = sy = 0.0
    last_c = last_q = None  # ultimo punto di controllo (per S e T)
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                p.close()
                cx, cy = sx, sy
                last_c = last_q = None
                continue
        elif cmd is None:
            raise ValueError("il percorso deve iniziare con un comando (es. M)")
        n = _NARGS[cmd.upper()]
        if i + n > len(toks):
            raise ValueError(f"argomenti mancanti per '{cmd}' in: {d[:60]}")
        a = [float(x) for x in toks[i:i + n]]
        i += n
        rel = cmd.islower()
        C = cmd.upper()
        ox, oy = (cx, cy) if rel else (0.0, 0.0)
        if C == "M":
            cx, cy = a[0] + ox, a[1] + oy
            p.moveTo(cx, cy)
            sx, sy = cx, cy
            cmd = "l" if rel else "L"  # coppie successive = lineto
            last_c = last_q = None
        elif C == "L":
            cx, cy = a[0] + ox, a[1] + oy
            p.lineTo(cx, cy)
            last_c = last_q = None
        elif C == "H":
            cx = a[0] + (cx if rel else 0)
            p.lineTo(cx, cy)
            last_c = last_q = None
        elif C == "V":
            cy = a[0] + (cy if rel else 0)
            p.lineTo(cx, cy)
            last_c = last_q = None
        elif C == "C":
            x1, y1, x2, y2, x, y = a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy, a[4] + ox, a[5] + oy
            p.cubicTo(x1, y1, x2, y2, x, y)
            last_c, last_q = (x2, y2), None
            cx, cy = x, y
        elif C == "S":
            x1, y1 = (2 * cx - last_c[0], 2 * cy - last_c[1]) if last_c else (cx, cy)
            x2, y2, x, y = a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy
            p.cubicTo(x1, y1, x2, y2, x, y)
            last_c, last_q = (x2, y2), None
            cx, cy = x, y
        elif C == "Q":
            x1, y1, x, y = a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy
            p.quadTo(x1, y1, x, y)
            last_q, last_c = (x1, y1), None
            cx, cy = x, y
        elif C == "T":
            x1, y1 = (2 * cx - last_q[0], 2 * cy - last_q[1]) if last_q else (cx, cy)
            x, y = a[0] + ox, a[1] + oy
            p.quadTo(x1, y1, x, y)
            last_q, last_c = (x1, y1), None
            cx, cy = x, y
        elif C == "A":
            rx, ry, rot, large, sweep = a[0], a[1], a[2], a[3], a[4]
            x, y = a[5] + ox, a[6] + oy
            if rx == 0 or ry == 0:
                p.lineTo(x, y)
            else:
                p.arcTo(rx, ry, rot,
                        skia.Path.ArcSize.kLarge_ArcSize if large else skia.Path.ArcSize.kSmall_ArcSize,
                        skia.PathDirection.kCW if sweep else skia.PathDirection.kCCW, x, y)
            cx, cy = x, y
            last_c = last_q = None
    return p


def path_bounds(d: str) -> tuple[float, float, float, float]:
    b = parse_svg_path(d).computeTightBounds()
    return b.left(), b.top(), b.right(), b.bottom()


def fmt(*pts) -> str:
    """Utility per chi genera percorsi in codice: fmt(("M",x,y),("L",x,y),...) -> stringa d."""
    out = []
    for item in pts:
        cmd, *nums = item
        out.append(cmd + " " + " ".join(f"{v:.2f}".rstrip("0").rstrip(".") for v in nums))
    return " ".join(out)


def circle(cx: float, cy: float, r: float) -> str:
    return f"M {cx - r} {cy} A {r} {r} 0 1 0 {cx + r} {cy} A {r} {r} 0 1 0 {cx - r} {cy} Z"


def wave(x0: float, x1: float, y: float, amp: float, length: float) -> str:
    """Onda sinusoidale (approssimata con curve) da x0 a x1 all'altezza y."""
    d = [f"M {x0:.1f} {y:.1f}"]
    x, up = x0, True
    half = length / 2
    while x < x1:
        nx = x + half
        cy_ = y - amp if up else y + amp
        d.append(f"Q {x + half / 2:.1f} {cy_:.1f} {nx:.1f} {y:.1f}")
        x, up = nx, not up
    return " ".join(d)


__all__ = ["parse_svg_path", "path_bounds", "fmt", "circle", "wave", "math"]
