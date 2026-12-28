"""Fotoritocco classico, senza pixel inventati: prospettiva, esposizione, contrasto locale, rumore, colore;
più due trasformazioni artistiche (mappa a gradiente posterizzata, incisione a tratteggio).
Tutto lavora su array RGB uint8 e restituisce array: le operazioni dell'engine li salvano come nuovi livelli.
"""
from __future__ import annotations

import math

import cv2
import numpy as np


# ---------------------------------------------------------------- prospettiva

def vertical_lines(rgb: np.ndarray, max_tilt: float = 12.0):
    """Segmenti quasi verticali (spigoli di edifici), lunghi almeno 1/15 dell'altezza."""
    h, w = rgb.shape[:2]
    k = 1200 / max(h, w)
    small = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else rgb
    k = min(k, 1.0)
    g = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    g = cv2.GaussianBlur(g, (3, 3), 0)
    edges = cv2.Canny(g, 60, 160)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 360, threshold=40, minLineLength=int(small.shape[0] / 22), maxLineGap=5)
    out = []
    if lines is None:
        return out
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        dx, dy = x2 - x1, y2 - y1
        ang = math.degrees(math.atan2(dx, dy))  # 0 = verticale
        ang = (ang + 90) % 180 - 90
        if abs(ang) <= max_tilt:
            out.append((x1 / k, y1 / k, x2 / k, y2 / k, math.hypot(dx, dy) / k))
    return out


def vanishing_point(lines, iters: int = 400, seed: int = 0):
    """Punto di fuga delle verticali: RANSAC sulle intersezioni di coppie di segmenti, poi minimi quadrati
    sugli inlier (le guglie e le diagonali non contano)."""
    if len(lines) < 4:
        return None
    rng = np.random.default_rng(seed)
    N, C, Wt = [], [], []
    for x1, y1, x2, y2, L in lines:
        n = np.array([y2 - y1, -(x2 - x1)], np.float64)
        n /= np.linalg.norm(n) + 1e-9
        N.append(n); C.append(n @ np.array([x1, y1])); Wt.append(L)
    N, C, Wt = np.array(N), np.array(C), np.array(Wt)
    dirs = np.stack([N[:, 1], -N[:, 0]], 1)
    mids = np.array([[(l[0] + l[2]) / 2, (l[1] + l[3]) / 2] for l in lines])
    best, best_score = None, -1
    for _ in range(iters):
        i, j = rng.choice(len(lines), 2, replace=False)
        A = N[[i, j]]
        if abs(np.linalg.det(A)) < 1e-6:
            continue
        vp = np.linalg.solve(A, C[[i, j]])
        # inlier: il segmento punta verso il punto di fuga (angolo < 1.2 gradi)
        to = vp - mids
        to /= np.linalg.norm(to, axis=1, keepdims=True) + 1e-9
        cosang = np.abs((to * dirs).sum(1))
        inl = cosang > math.cos(math.radians(1.2))
        score = Wt[inl].sum()
        if score > best_score:
            best, best_score, best_inl = vp, score, inl
    if best is None or best_inl.sum() < 8:
        return None  # troppo poche verticali concordi: meglio non toccare
    Wq = np.sqrt(Wt[best_inl])
    vp, *_ = np.linalg.lstsq(N[best_inl] * Wq[:, None], C[best_inl] * Wq, rcond=None)
    # se le verticali sono quasi parallele il punto di fuga è lontanissimo: va bene, vuol dire "già dritte"
    return vp


def _clamp_width(a, b, w, min_frac=0.5):
    """Con grandangoli estremi la correzione completa stirerebbe troppo: il lato stretto resta >= min_frac."""
    if b - a >= min_frac * w:
        return a, b
    c = (a + b) / 2
    return c - min_frac * w / 2, c + min_frac * w / 2


def correct_verticals(rgb: np.ndarray, strength: float = 0.85, vp=None):
    """Raddrizza le verticali che convergono (foto fatta guardando in su o in giù). strength 1 = verticali
    perfettamente parallele (spesso troppo: sembra che l'edificio si allarghi in alto), 0.7-0.9 = naturale.
    Allunga un po' in verticale per compensare l'effetto "schiacciato". Non lascia angoli vuoti: ritaglia."""
    h, w = rgb.shape[:2]
    if vp is None:
        vp = vanishing_point(vertical_lines(rgb))
    if vp is None or -0.02 * h < vp[1] < 1.02 * h:
        return rgb, None  # niente verticali affidabili o punto di fuga dentro l'immagine
    vx, vy = vp

    def at_y(x, y):  # dove sta, all'altezza y, la verticale che alla base passa per x
        return vx + (x - vx) * (y - vy) / (h - vy)

    if vy < 0:  # fotografia dal basso: le verticali convergono in alto
        tl, tr = at_y(0, 0), at_y(w, 0)
        tl, tr = tl * strength + 0 * (1 - strength), tr * strength + w * (1 - strength)
        tl, tr = _clamp_width(tl, tr, w)
        src = np.float32([[tl, 0], [tr, 0], [w, h], [0, h]])
    else:  # dall'alto: convergono in basso
        def at_y2(x, y):
            return vx + (x - vx) * (y - vy) / (0 - vy)
        bl, br = at_y2(0, h), at_y2(w, h)
        bl, br = bl * strength, br * strength + w * (1 - strength)
        bl, br = _clamp_width(bl, br, w)
        src = np.float32([[0, 0], [w, 0], [br, h], [bl, h]])
    # la parte in alto si allarga: per non deformare, si allunga in verticale della metà dell'allargamento
    top_w = src[1, 0] - src[0, 0] if vy < 0 else src[2, 0] - src[3, 0]
    stretch = min(1.25, 1 + 0.5 * (w / max(top_w, 1) - 1) * 0.6)
    dst = np.float32([[0, 0], [w, 0], [w, h * stretch], [0, h * stretch]])
    M = cv2.getPerspectiveTransform(src, dst)
    out = cv2.warpPerspective(rgb, M, (w, int(h * stretch)), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    if stretch != 1:  # torna alle proporzioni originali ritagliando un po' i lati (come il ritaglio vincolato)
        H2 = out.shape[0]
        cw = int(round(w * h / H2))
        x0 = (w - cw) // 2
        out = cv2.resize(out[:, x0:x0 + cw], (w, h), interpolation=cv2.INTER_AREA)
    # ritaglio di sicurezza ai lati in basso (il trapezio di partenza non copre gli angoli inferiori estremi)
    return out, (float(vx), float(vy))


def level_horizon(rgb: np.ndarray, max_angle: float = 5.0):
    """Raddrizza un orizzonte storto: angolo dalle linee quasi orizzontali lunghe."""
    h, w = rgb.shape[:2]
    g = cv2.Canny(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), 60, 160)
    lines = cv2.HoughLinesP(g, 1, np.pi / 720, threshold=80, minLineLength=w // 4, maxLineGap=8)
    if lines is None:
        return rgb, 0.0
    angs, wts = [], []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        a = math.degrees(math.atan2(y2 - y1, x2 - x1))
        if abs(a) <= max_angle:
            angs.append(a)
            wts.append(math.hypot(x2 - x1, y2 - y1))
    if not angs:
        return rgb, 0.0
    a = float(np.average(angs, weights=wts))
    if abs(a) < 0.15:
        return rgb, 0.0
    M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
    # zoom per non lasciare angoli vuoti
    r = math.radians(abs(a))
    z = math.cos(r) + max(w, h) / min(w, h) * math.sin(r)
    M = cv2.getRotationMatrix2D((w / 2, h / 2), a, z)
    return cv2.warpAffine(rgb, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT), a


# ---------------------------------------------------------------- tono e colore

def enhance(rgb: np.ndarray, denoise: float = 0.0, shadows: float = 0.3, highlights: float = 0.2,
            local_contrast: float = 0.4, vibrance: float = 0.25, warmth: float = 0.0, white_balance: float = 0.0,
            sharpen: float = 0.3, dehaze: float = 0.0) -> np.ndarray:
    """Miglioramento classico in un passaggio, come in Lightroom: rumore, bilanciamento del bianco, ombre e
    luci, contrasto locale (CLAHE sulla luminosità), foschia, vividezza, nitidezza. Valori 0-1."""
    img = rgb.copy()
    if denoise > 0:
        h_ = 3 + 9 * denoise
        img = cv2.fastNlMeansDenoisingColored(img, None, h_, h_ * 0.8, 5, 15)
    f = img.astype(np.float32) / 255
    if white_balance > 0:  # mondo grigio parziale: toglie dominanti di colore
        m = f.reshape(-1, 3).mean(0)
        gain = m.mean() / (m + 1e-6)
        f = f * (1 + white_balance * (gain - 1))
    if warmth:
        f[..., 0] *= 1 + 0.08 * warmth
        f[..., 2] *= 1 - 0.08 * warmth
    f = np.clip(f, 0, 1)
    lab = cv2.cvtColor(f, cv2.COLOR_RGB2LAB)
    L = lab[..., 0] / 100
    if dehaze > 0:  # foschia: sottrae il velo chiaro (dark channel semplificato)
        dark = cv2.erode(f.min(-1), np.ones((15, 15), np.uint8))
        veil = np.percentile(dark, 95)
        t = np.clip(1 - dehaze * 0.8 * dark / max(veil, 1e-3), 0.35, 1)
        f = np.clip((f - (1 - t[..., None]) * veil) / t[..., None], 0, 1)
        lab = cv2.cvtColor(f, cv2.COLOR_RGB2LAB)
        L = lab[..., 0] / 100
    # ombre su, luci giù (curva morbida pesata sulla luminosità locale)
    base = cv2.GaussianBlur(L, (0, 0), max(3, L.shape[1] / 150))
    # i neri profondi (cielo notturno, ombre nette) restano neri: si alzano solo le ombre "con dettaglio"
    keep_black = np.clip((base - 0.04) / 0.12, 0, 1)
    L = L + shadows * 0.45 * (1 - base) ** 3 * (1 - L) * keep_black - highlights * 0.35 * base ** 3 * L
    if local_contrast > 0:
        u8 = (np.clip(L, 0, 1) * 255).astype(np.uint8)
        cl = cv2.createCLAHE(clipLimit=1.5 + 2 * local_contrast, tileGridSize=(8, 8)).apply(u8).astype(np.float32) / 255
        wk = local_contrast * keep_black  # niente contrasto locale nel nero (farebbe emergere il rumore)
        L = L * (1 - wk) + cl * wk
    lab[..., 0] = np.clip(L, 0, 1) * 100
    if vibrance > 0:  # più colore dove ce n'è poco, senza bruciare i colori già saturi
        chroma = np.sqrt(lab[..., 1] ** 2 + lab[..., 2] ** 2)
        k = 1 + vibrance * (1 - np.clip(chroma / 60, 0, 1))
        lab[..., 1] *= k
        lab[..., 2] *= k
    f = np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1)
    if sharpen > 0:
        blur = cv2.GaussianBlur(f, (0, 0), 1.2)
        f = np.clip(f + sharpen * 0.8 * (f - blur), 0, 1)
    return (f * 255 + 0.5).astype(np.uint8)


# ---------------------------------------------------------------- trasformazioni artistiche

def _hex(c):
    c = c.lstrip("#")
    return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], np.float32)


def gradient_map(rgb: np.ndarray, colors: list[str], levels: int | None = None, contrast: float = 1.0,
                 edges: float = 0.0, edge_color: str = "#111111", smooth: float = 1.5) -> np.ndarray:
    """Colori dalla luminosità: scuro -> colors[0], chiaro -> colors[-1] (come la mappa sfumatura di Photoshop).
    levels = numero di gradini (posterizzazione da serigrafia), edges = contorni a inchiostro."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    if smooth > 0:
        g = cv2.bilateralFilter(g, 9, 0.08, smooth * 4)  # zone piatte ma bordi netti
    lo, hi = np.percentile(g, 1), np.percentile(g, 99)
    g = np.clip((g - lo) / max(hi - lo, 1e-3), 0, 1)
    g = np.clip(0.5 + (g - 0.5) * contrast, 0, 1)
    if levels:
        g = np.minimum(np.floor(g * levels), levels - 1) / max(levels - 1, 1)
    pal = np.stack([_hex(c) for c in colors])
    pos = g * (len(pal) - 1)
    i0 = np.floor(pos).astype(int)
    i1 = np.minimum(i0 + 1, len(pal) - 1)
    t = (pos - i0)[..., None]
    out = pal[i0] * (1 - t) + pal[i1] * t
    if edges > 0:
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        e = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 130)
        e = cv2.GaussianBlur(e.astype(np.float32) / 255, (0, 0), 0.8) * edges
        out = out * (1 - e[..., None]) + _hex(edge_color) * e[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def engrave(rgb: np.ndarray, spacing: float = 7.0, angle: float = 35.0, cross: float = 0.45, ink: str = "#1C1712",
            paper: str = "#EFE6D2", follow: float = 0.6, contrast: float = 1.15) -> np.ndarray:
    """Incisione a bulino / acquaforte: linee parallele il cui spessore cresce con lo scuro; nelle ombre
    profonde una seconda serie incrociata (cross = soglia). follow: quanto le linee si piegano seguendo le forme
    (ondulano sui rilievi). Disegna solo linee, i toni vengono dalla foto."""
    h, w = rgb.shape[:2]
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    g = cv2.GaussianBlur(g, (0, 0), spacing * 0.25)
    lo, hi = np.percentile(g, 1), np.percentile(g, 99)
    g = np.clip(0.5 + ((g - lo) / max(hi - lo, 1e-3) - 0.5) * contrast, 0, 1)
    dark = 1 - g
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # le linee si spostano con la luminosità smussata: seguono i rilievi come nelle incisioni vere
    warp = cv2.GaussianBlur(g, (0, 0), spacing * 2.5) * spacing * 3 * follow

    def hatch(ang, thresh_shift):
        a = math.radians(ang)
        coord = (xx * math.cos(a) + yy * math.sin(a) + warp) / spacing
        tri = np.abs((coord % 1.0) - 0.5) * 2  # 0 al centro della linea, 1 a metà tra due linee
        width = np.clip(dark - thresh_shift, 0, 1) / max(1 - thresh_shift, 1e-3)
        # inchiostro dove tri < width (antialias con una rampa di ~1 px)
        aa = 1.2 / spacing
        return np.clip((width - tri) / aa + 0.5, 0, 1)

    ink_amt = hatch(angle, 0.04)
    if cross < 1:
        ink_amt = np.maximum(ink_amt, hatch(angle + 90 - 20, cross))
    if cross < 0.75:
        ink_amt = np.maximum(ink_amt, hatch(angle - 45, min(0.95, cross + 0.25)))
    p, k = _hex(paper), _hex(ink)
    out = p * (1 - ink_amt[..., None]) + k * ink_amt[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def halftone(rgb: np.ndarray, cell: float = 8, angle: float = 45, ink: str = "#1A1A1A", paper: str | None = None,
             strength: float = 1.0) -> np.ndarray:
    """Retino a punti (stampa tipografica): restituisce l'immagine con i punti in moltiplica."""
    h, w = rgb.shape[:2]
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = math.radians(angle)
    u = (xx * math.cos(a) + yy * math.sin(a)) / cell
    v = (-xx * math.sin(a) + yy * math.cos(a)) / cell
    d = np.hypot((u % 1) - 0.5, (v % 1) - 0.5)
    r = np.sqrt(np.clip(1 - g, 0, 1)) * 0.62
    dot = np.clip((r - d) * cell / 1.2 + 0.5, 0, 1) * strength
    base = rgb.astype(np.float32) if paper is None else np.broadcast_to(_hex(paper), rgb.shape).astype(np.float32)
    out = base * (1 - dot[..., None]) + _hex(ink) * dot[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)
