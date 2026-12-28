"""Luce della scena: rilievo (volume e chiaroscuro) e ombre portate, con una sola direzione di luce per tutto il
documento (Canvas.light). Niente pixel inventati: si calcolano luci e ombre da una forma che esiste già.
"""
from __future__ import annotations

import math

import cv2
import numpy as np


def light_vector(light) -> np.ndarray:
    """Direzione verso la luce, in coordinate immagine (y verso il basso), z verso chi guarda."""
    a, e = math.radians(light.angle), math.radians(light.elevation)
    return np.array([math.cos(a) * math.cos(e), -math.sin(a) * math.cos(e), math.sin(e)], np.float32)


def fractal_noise(h: int, w: int, scale: float, octaves: int = 5, seed: int = 0, stretch: float = 1.0,
                  ridged: bool = False) -> np.ndarray:
    """Rumore frattale [0,1] fatto di rumore bianco ingrandito (veloce, senza dipendenze). stretch > 1 allunga in
    orizzontale (strati di roccia)."""
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w), np.float32)
    amp, total = 1.0, 0.0
    for o in range(octaves):
        s = max(2.0, scale / (2 ** o))
        gh, gw = max(2, int(h / s) + 2), max(2, int(w / (s * stretch)) + 2)
        g = rng.random((gh, gw), np.float32)
        layer = cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC)
        if ridged:
            layer = 1 - np.abs(layer * 2 - 1)
        out += amp * layer
        total += amp
        amp *= 0.5
    out /= total
    return (out - out.min()) / (np.ptp(out) + 1e-6)


def height_map(alpha: np.ndarray, mode: str, size: float, roughness: float, scale: float, seed: int) -> np.ndarray:
    """Altezza 0..1 dentro la sagoma. dome: forma arrotondata (colline, nuvole, panneggi, chiome);
    rock: arrotondata + rumore a strati (rocce, pareti); cloud: cupole a sbuffi; flat: solo rugosità."""
    inside = (alpha > 0.5).astype(np.uint8)
    d = cv2.distanceTransform(inside, cv2.DIST_L2, 5)
    base = np.clip(d / max(size, 1.0), 0, 1)
    base = 1 - (1 - base) ** 2  # spalla morbida
    h, w = alpha.shape
    if mode == "dome":
        hgt = base + roughness * 0.25 * (fractal_noise(h, w, scale, 4, seed) - 0.5)
    elif mode == "rock":
        n = fractal_noise(h, w, scale, 6, seed, stretch=2.5, ridged=True)
        hgt = 0.6 * base + roughness * n
    elif mode == "cloud":
        n = fractal_noise(h, w, scale, 4, seed, ridged=False)
        hgt = base * (0.7 + 0.6 * roughness * n)
    else:  # flat
        hgt = roughness * fractal_noise(h, w, scale, 5, seed)
    return (hgt * inside).astype(np.float32)


def shade_height(hgt: np.ndarray, light, depth: float, ao: float) -> np.ndarray:
    """Valore di luce (0.5 = neutro) per una mappa d'altezza: lambert con la luce della scena + occlusione."""
    L = light_vector(light)
    k = depth
    gx = cv2.Sobel(hgt, cv2.CV_32F, 1, 0, ksize=3) * k
    gy = cv2.Sobel(hgt, cv2.CV_32F, 0, 1, ksize=3) * k
    n = np.dstack([-gx, -gy, np.ones_like(hgt)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    lam = np.clip(n @ L, 0, 1)
    lam0 = max(L[2], 1e-3)  # superficie piana
    v = 0.5 + 0.5 * (lam - lam0) / max(lam0, 0.35)
    if ao > 0:  # incavi più scuri, creste più chiare
        big = cv2.GaussianBlur(hgt, (0, 0), 6)
        v += ao * np.clip(hgt - big, -0.25, 0.25) * 2
    return np.clip(v, 0, 1)


def ground_shadow(alpha: np.ndarray, light, length: float, squash: float, softness: float,
                  base_y: float | None = None) -> np.ndarray:
    """Ombra portata su un piano orizzontale: la sagoma viene proiettata dalla sua base, in direzione opposta
    alla luce, più lunga col sole basso; si sfuma allontanandosi (penombra)."""
    h, w = alpha.shape
    ys, xs = np.nonzero(alpha > 0.05)
    if len(ys) == 0:
        return np.zeros_like(alpha)
    base = float(base_y if base_y is not None else ys.max())
    L = light_vector(light)
    horiz = math.hypot(L[0], L[1]) or 1e-6
    dirx = -L[0] / horiz  # l'ombra va dalla parte opposta alla luce
    tan_e = max(math.tan(math.radians(light.elevation)), 0.05)
    k = length / tan_e  # quanto si allunga per ogni pixel di altezza
    # punto (x, y) della sagoma -> (x + dirx*k*(base-y), base + (y-base)*squash)
    M = np.float32([[1, -dirx * k, dirx * k * base], [0, squash, base * (1 - squash)]])
    sh = cv2.warpAffine(alpha, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)
    if softness > 0:  # penombra crescente con la distanza dalla base: due sfocature mescolate
        far = cv2.GaussianBlur(sh, (0, 0), softness * 3)
        near = cv2.GaussianBlur(sh, (0, 0), max(0.6, softness * 0.4))
        t = np.clip(np.abs(np.arange(h, dtype=np.float32)[:, None] - base) / (squash * (ys.max() - ys.min() + 1) + 1e-6), 0, 1)
        dx = np.abs(np.arange(w, dtype=np.float32)[None, :] - xs.mean()) / (w * 0.5)
        t = np.clip(np.maximum(t, dx * 0), 0, 1)
        sh = near * (1 - t) + far * t
    return np.clip(sh, 0, 1)


def drop_shadow_light(alpha: np.ndarray, light, distance: float, softness: float) -> np.ndarray:
    """Ombra portata su una parete o un fondo vicino: spostata in direzione opposta alla luce."""
    L = light_vector(light)
    horiz = math.hypot(L[0], L[1]) or 1e-6
    dx, dy = -L[0] / horiz * distance, -L[1] / horiz * distance
    M = np.float32([[1, 0, dx], [0, 1, dy]])
    sh = cv2.warpAffine(alpha, M, (alpha.shape[1], alpha.shape[0]), borderValue=0)
    return cv2.GaussianBlur(sh, (0, 0), max(0.5, softness)) if softness > 0 else sh
