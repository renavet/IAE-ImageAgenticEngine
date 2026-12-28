"""Da foto a illustrazione vettoriale: zone di colore come tracciati (con i buchi), curve morbide che
conservano gli angoli. Colori = media della foto in ogni zona (nessun colore inventato). L'errore rispetto alla
foto viene misurato, così si sceglie il dettaglio con un numero e non a occhio.
"""
from __future__ import annotations

import math

import cv2
import numpy as np


def quantize(rgb: np.ndarray, colors: int, smooth: float, seed: int = 0):
    """Zone di colore: k-means in Lab su una versione levigata (bordi netti, zone piatte)."""
    img = rgb
    if smooth > 0:
        img = cv2.bilateralFilter(rgb, 9, 25 + 50 * smooth, 5 + 10 * smooth)
        img = cv2.pyrMeanShiftFiltering(img, int(6 + 10 * smooth), int(12 + 20 * smooth)) if smooth >= 0.5 else img
    lab = cv2.cvtColor(img, cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    rng = np.random.default_rng(seed)
    sample = lab[rng.choice(len(lab), size=min(len(lab), 60000), replace=False)]
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    cv2.setRNGSeed(seed)
    _, _, centers = cv2.kmeans(sample, colors, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    best = np.full(len(lab), np.inf, np.float32)
    labels = np.zeros(len(lab), np.int32)
    for k, c in enumerate(centers):  # un centro alla volta: poca memoria anche su foto grandi
        d = ((lab - c) ** 2).sum(1)
        better = d < best
        best[better] = d[better]
        labels[better] = k
    labels = labels.reshape(rgb.shape[:2])
    # niente zone microscopiche: filtro di moda (mediana sulle etichette)
    labels = cv2.medianBlur(labels.astype(np.uint8), 5).astype(np.int32) if colors < 256 else labels
    return labels


def _corner_bezier(pts: np.ndarray, smooth: float, corner_deg: float) -> str:
    """Poligono chiuso -> tracciato: curve di Catmull-Rom tranne dove l'angolo è vivo (lì segmenti dritti)."""
    n = len(pts)
    if n < 3:
        return ""
    P = pts.astype(np.float64)
    out = [f"M {P[0][0]:.1f} {P[0][1]:.1f}"]
    corner = np.zeros(n, bool)
    for i in range(n):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        v1, v2 = b - a, c - b
        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
        if n1 < 1e-6 or n2 < 1e-6:
            corner[i] = True
            continue
        ang = math.degrees(math.acos(max(-1, min(1, (v1 @ v2) / (n1 * n2)))))
        corner[i] = ang > corner_deg
    for i in range(n):
        p0, p1, p2, p3 = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
        t1 = np.zeros(2) if corner[i] else (p2 - p0) / 6 * smooth
        t2 = np.zeros(2) if corner[(i + 1) % n] else (p3 - p1) / 6 * smooth
        c1, c2 = p1 + t1, p2 - t2
        if not t1.any() and not t2.any():
            out.append(f"L {p2[0]:.1f} {p2[1]:.1f}")
        else:
            out.append(f"C {c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} {p2[0]:.1f} {p2[1]:.1f}")
    out.append("Z")
    return " ".join(out)


def trace(rgb: np.ndarray, colors: int = 12, detail: float = 0.5, smooth: float = 0.6, curve: float = 1.0,
          corner_deg: float = 55.0, min_area: float | None = None, seed: int = 0):
    """Restituisce (lista di (colore #RRGGBB, d, area), immagine ricostruita RGB, errore medio 0-255).
    detail 0..1: fedeltà dei contorni (tolleranza di semplificazione); smooth: zone più piatte;
    curve: 0 = poligoni, 1 = curve morbide."""
    h, w = rgb.shape[:2]
    labels = quantize(rgb, colors, smooth, seed)
    eps = max(0.4, (1 - detail) * 3.5 + 0.3)
    min_area = min_area if min_area is not None else (h * w) * (0.00003 + 0.0003 * (1 - detail))
    shapes = []
    for k in range(colors):
        m = (labels == k).astype(np.uint8)
        if not m.any():
            continue
        col = rgb[m > 0].mean(0)  # colore vero della zona
        hexc = "#%02X%02X%02X" % tuple(int(round(c)) for c in col)
        # 1 px di sovrapposizione: niente fessure tra zone vicine
        md = cv2.dilate(m, np.ones((3, 3), np.uint8))
        cnts, hier = cv2.findContours(md, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        if hier is None:
            continue
        hier = hier[0]
        parts = []
        area_tot = 0.0
        for i, c in enumerate(cnts):
            a = cv2.contourArea(c)
            if a < min_area:
                continue
            ap = cv2.approxPolyDP(c, eps, True).reshape(-1, 2)
            if len(ap) < 3:
                continue
            d = _corner_bezier(ap, curve, corner_deg)
            if d:
                parts.append(d)
                area_tot += a if hier[i][3] < 0 else -a
        if parts:
            shapes.append((hexc, " ".join(parts), area_tot))
    # dal più grande al più piccolo: i dettagli sopra
    shapes.sort(key=lambda s: -s[2])
    return shapes, labels


def render_preview(shapes, w, h) -> np.ndarray:
    """Ricostruzione rapida (per misurare l'errore) con skia."""
    import skia
    from .paths import parse_svg_path
    surf = skia.Surface(w, h)
    cv = surf.getCanvas()
    cv.clear(skia.ColorBLACK)
    for col, d, _ in shapes:
        p = parse_svg_path(d)
        p.setFillType(skia.PathFillType.kEvenOdd)
        r, g, b = (int(col[i:i + 2], 16) for i in (1, 3, 5))
        cv.drawPath(p, skia.Paint(Color=skia.Color(r, g, b), AntiAlias=True))
    img = surf.makeImageSnapshot().toarray()  # BGRA
    return img[..., [2, 1, 0]]
