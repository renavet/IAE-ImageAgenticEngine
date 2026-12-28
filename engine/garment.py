"""Cambio d'abito automatico: una grafica di maglia (vista frontale, su sfondo uniforme) indossata dalla
persona di una foto.

Niente pixel inventati: la posa e le sagome servono solo a calcolare dove spostare i pixel della grafica.
Passi:
  1. posa (BlazePose) -> spalle, gomiti, anche della persona
  2. maschera della maglia nella foto: gamma di colore campionata sul petto
  3. sagoma della grafica: tutto ciò che non è sfondo; punti chiave dalla geometria (difetti di convessità)
  4. corrispondenze grafica -> foto, deformazione thin-plate a pezzi (corpo, manica sx, manica dx)
  5. spostamento (filtro "Muovi"): il motivo segue le pieghe della foto
  6. luci e pieghe: canale "valore" della foto in overlay, luminosità tarata in automatico
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import render as R
from . import vision


# ---------------------------------------------------------------- maschere

def color_mask(rgb: np.ndarray, sample_rgb, hue_tol=22, min_sat=0.3, lab_tol=22.0) -> np.ndarray:
    """Maschera del colore campionato: per tinta se il colore è saturo, per distanza Lab se è neutro
    (maglie bianche, nere, grigie)."""
    s = np.uint8([[sample_rgb]])
    hsv_s = cv2.cvtColor(s, cv2.COLOR_RGB2HSV_FULL)[0, 0].astype(float)
    if hsv_s[1] / 255 >= 0.25:
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV_FULL).astype(np.float32)
        hue = hsv[..., 0] * 360 / 256
        dh = np.abs((hue - hsv_s[0] * 360 / 256 + 180) % 360 - 180)
        m = (dh <= hue_tol) & (hsv[..., 1] / 255 >= min_sat)
    else:
        lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
        ls = cv2.cvtColor(s, cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)
        m = np.linalg.norm(lab - ls, axis=-1) <= lab_tol
    return m.astype(np.uint8) * 255


def largest_filled(m: np.ndarray, seed_xy=None) -> np.ndarray:
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats((m > 0).astype(np.uint8), 8)
    if n <= 1:
        return m
    if seed_xy is not None and lab[int(seed_xy[1]), int(seed_xy[0])] > 0:
        k = lab[int(seed_xy[1]), int(seed_xy[0])]
    else:
        k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    m = np.where(lab == k, 255, 0).astype(np.uint8)
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = np.zeros_like(m)
    cv2.drawContours(out, cnts, -1, 255, -1)
    return out


def background_mask(rgb: np.ndarray, tol=28.0) -> np.ndarray:
    """Sagoma dell'oggetto su sfondo uniforme (mockup): tutto ciò che si discosta dal colore degli angoli."""
    h, w = rgb.shape[:2]
    k = max(4, min(h, w) // 30)
    corners = np.concatenate([rgb[:k, :k].reshape(-1, 3), rgb[:k, -k:].reshape(-1, 3),
                              rgb[-k:, :k].reshape(-1, 3), rgb[-k:, -k:].reshape(-1, 3)])
    bg = np.median(corners, axis=0).astype(np.uint8)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    lb = cv2.cvtColor(np.uint8([[bg]]), cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)
    m = (np.linalg.norm(lab - lb, axis=-1) > tol).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    return largest_filled(m, seed_xy=(w / 2, h / 2))


def clear_armpits(rgb: np.ndarray, mask: np.ndarray, gl: dict, tol=28.0) -> np.ndarray:
    """La sagoma piena chiude le ascelle quando la manica è vicina al corpo: lì c'è sfondo vero, che finirebbe
    sulla foto come una macchia del colore dello sfondo. Toglie le zone color sfondo attaccate alle ascelle."""
    h, w = mask.shape
    k = max(4, min(h, w) // 30)
    corners = np.concatenate([rgb[:k, :k].reshape(-1, 3), rgb[:k, -k:].reshape(-1, 3)])
    bg = np.median(corners, axis=0).astype(np.uint8)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    lb = cv2.cvtColor(np.uint8([[bg]]), cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)
    bgish = ((np.linalg.norm(lab - lb, axis=-1) <= tol) & (mask > 0)).astype(np.uint8) * 255
    n, cc = cv2.connectedComponents(bgish, 8)
    out = mask.copy()
    r = max(6, int(0.04 * w))
    for side in ("l", "r"):
        x, y = gl[f"armpit_def_{side}"]
        x0, x1, y0, y1 = int(max(0, x - r)), int(min(w, x + r)), int(max(0, y - r)), int(min(h, y + r))
        for i in np.unique(cc[y0:y1, x0:x1]):
            if i:
                out[cc == i] = 0
    return out


# ---------------------------------------------------------------- punti chiave della grafica

def garment_landmarks(mask: np.ndarray) -> dict:
    """Punti della maglia (vista frontale) dalla sola sagoma. Sinistra/destra = dell'immagine."""
    ys, xs = np.nonzero(mask)
    y_top, y_bot = ys.min(), ys.max()
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cnts, key=cv2.contourArea)
    pts = c[:, 0, :]
    hull = cv2.convexHull(c, returnPoints=False)
    defects = cv2.convexityDefects(c, hull)
    cx = (xs.min() + xs.max()) / 2
    W = xs.max() - xs.min()
    H = y_bot - y_top
    # ascelle: difetti più profondi a sinistra e a destra, sotto il colletto
    cand_l, cand_r = [], []
    for s, e, f, d in defects.reshape(-1, 4):
        fx, fy = pts[f]
        if fy < y_top + 0.12 * H or fy > y_top + 0.75 * H:
            continue
        (cand_l if fx < cx else cand_r).append((d, s, e, f))
    if not cand_l or not cand_r:
        raise ValueError("sagoma della maglia non riconosciuta (servono maniche visibili, vista frontale)")
    out = {}
    for side, cand in (("l", cand_l), ("r", cand_r)):
        d, s, e, f = max(cand)
        arm = pts[f]
        ends = [pts[s], pts[e]]
        cuff_in = min(ends, key=lambda p: p[1])  # l'estremo più alto è l'angolo interno del polsino
        hem = max(ends, key=lambda p: p[1])
        sel = pts[:, 0] <= pts[:, 0].min() + 3 if side == "l" else pts[:, 0] >= pts[:, 0].max() - 3
        tip = pts[sel][np.argmax(pts[sel][:, 1])]  # punta della manica, in basso
        out[f"armpit_{side}"] = arm
        # angolo interno del polsino: il punto più basso del bordo inferiore della manica
        lo, hi = sorted((tip[0], arm[0]))
        sel_b = (pts[:, 0] > lo + 2) & (pts[:, 0] < hi - 2) & (pts[:, 1] > tip[1] - 5) & (pts[:, 1] < arm[1] + 0.12 * H)
        if sel_b.any():
            cand = pts[sel_b]
            cuff_in = cand[np.argmax(cand[:, 1])]
        out[f"cuff_in_{side}"] = cuff_in
        out[f"cuff_out_{side}"] = tip
        out[f"hem_{side}"] = (hem[0], y_bot)
    # colletto
    yn = int(y_top + 0.024 * H)
    row = np.nonzero(mask[yn, int(cx - 0.3 * W):int(cx + 0.3 * W)])[0] + int(cx - 0.3 * W)
    out["neck_l"] = (row.min(), yn)
    out["neck_r"] = (row.max(), yn)
    nw = row.max() - row.min()
    out["collar_front"] = (cx, y_top + 0.34 * nw)

    def top_at(x):
        col = np.nonzero(mask[:, int(np.clip(x, 0, mask.shape[1] - 1))])[0]
        return col.min() if len(col) else y_top

    for side in ("l", "r"):
        a, t = out[f"armpit_{side}"], out[f"cuff_out_{side}"]
        sx = a[0] - 0.25 * (a[0] - t[0])
        out[f"shoulder_{side}"] = (sx, top_at(sx))
    # il difetto di convessità cade dove il bordo inferiore della manica incontra il corpo, più in basso
    # dell'ascella vera: la riporto a circa un terzo verso la spalla, sul fianco
    for side in ("l", "r"):
        a, sh = out[f"armpit_{side}"], out[f"shoulder_{side}"]
        y = a[1] - 0.3 * (a[1] - sh[1])
        r = np.nonzero(mask[int(y)])[0]
        body = r[(r > cx - 0.45 * W) & (r < cx + 0.45 * W)]
        out[f"armpit_def_{side}"] = (float(a[0]), float(a[1]))
        out[f"armpit_{side}"] = (float(a[0]), float(y))
        mx = (out[f"shoulder_{side}"][0] + out[f"cuff_out_{side}"][0]) / 2
        out[f"sleeve_top_{side}"] = (mx, top_at(mx))
    for side in ("l", "r"):
        sh, a = np.array(out[f"shoulder_{side}"], float), np.array(out[f"armpit_def_{side}"], float)
        out[f"seam_{side}"] = tuple((sh + a) / 2)
        # bordo superiore tra collo e spalla: la linea delle spalle della maglia nuova segue quella vecchia
        nx, sx_ = out[f"neck_{side}"][0], out[f"shoulder_{side}"][0]
        for i, t in enumerate((0.35, 0.7)):
            x = nx + t * (sx_ - nx)
            out[f"top_{side}_{i}"] = (x, top_at(x))
    neck_y = (out["neck_l"][1] + out["neck_r"][1]) / 2
    for k in (0.25, 0.5, 0.8):
        out[f"center_{k}"] = (cx, neck_y + k * (y_bot - neck_y))
    out["center_arm"] = (cx, (out["armpit_l"][1] + out["armpit_r"][1]) / 2)
    arm_y = (out["armpit_l"][1] + out["armpit_r"][1]) / 2
    for k in (0.45, 0.7):  # fianchi, tra le ascelle e l'orlo
        y = int(arm_y + (k - 0.2) * (y_bot - arm_y))
        r = np.nonzero(mask[y])[0]
        out[f"side_l_{k}"] = (r.min(), y)
        out[f"side_r_{k}"] = (r.max(), y)
    return {k: (float(v[0]), float(v[1])) for k, v in out.items()}


# ---------------------------------------------------------------- punti chiave sulla persona

def person_landmarks(kp: dict, mask: np.ndarray, collar: np.ndarray | None = None, cuff_shift: float = 22) -> dict:
    """Gli stessi punti, sulla persona: dalla posa (articolazioni) e dalla maschera della maglia (bordi)."""
    P = {k: np.array(v[:2], float) for k, v in kp.items()}
    # sinistra/destra dell'immagine (persona di fronte): la spalla dx della persona sta a sinistra
    SL, SR = P["spalla_dx"], P["spalla_sx"]
    EL, ER = P["gomito_dx"], P["gomito_sx"]
    HL, HR = P["anca_dx"], P["anca_sx"]
    if SL[0] > SR[0]:  # persona di spalle o immagine specchiata
        SL, SR, EL, ER, HL, HR = SR, SL, ER, EL, HR, HL
    h, w = mask.shape
    sw = np.linalg.norm(SR - SL)
    sc = (SL + SR) / 2
    hc = (HL + HR) / 2
    out = {}
    # attaccatura del collo: sotto il mento (stimato da naso e bocca), mai sopra la linea delle spalle - 0.24
    neck_y = sc[1] - 0.22 * sw
    if all(k in P for k in ("naso", "bocca_sx", "bocca_dx")):
        mouth = (P["bocca_sx"] + P["bocca_dx"]) / 2
        chin_y = mouth[1] + 1.1 * max(mouth[1] - P["naso"][1], 0.05 * sw)
        neck_y = max(neck_y, chin_y + 0.04 * sw)
    neck_y = min(neck_y, sc[1] - 0.12 * sw)
    out["neck_l"] = (sc[0] - 0.24 * sw, neck_y)
    out["neck_r"] = (sc[0] + 0.24 * sw, neck_y)
    out["collar_front"] = (sc[0], neck_y + 0.13 * sw)
    if collar is not None and collar.any():
        # la maglia vecchia ha un colletto alto: quello nuovo sale dietro il collo fin dove arrivava il vecchio,
        # così lo copre (davanti resta all'attaccatura del collo)
        ys_, xs_ = np.nonzero(collar)
        for side, sel in (("l", xs_ < sc[0]), ("r", xs_ >= sc[0])):
            if sel.sum() < 20:
                continue
            yy, xx = ys_[sel], xs_[sel]
            ytop = max(np.percentile(yy, 5), out["neck_" + side][1] - 0.2 * sw)
            top = xx[yy <= ytop + 2]
            x_out = top.min() if side == "l" else top.max()  # bordo esterno del colletto in cima
            if ytop < out[f"neck_{side}"][1]:
                out[f"neck_{side}"] = (float(x_out), float(ytop - 2))

    def inside(p):
        x, y = int(round(p[0])), int(round(p[1]))
        return 0 <= x < w and 0 <= y < h and mask[y, x] > 0

    for side, S, E, Hh in (("l", SL, EL, HL), ("r", SR, ER, HR)):
        out_dir = -1 if side == "l" else 1
        sx_ = S[0] + out_dir * 0.20 * sw
        col = np.nonzero(mask[:, int(np.clip(sx_, 0, w - 1))])[0]
        sy_ = S[1] - 0.13 * sw
        if len(col) and abs(col.min() - sy_) < 0.25 * sw:
            sy_ = col.min() - 3  # il bordo vero della maglia, se è plausibile
        out[f"shoulder_{side}"] = (sx_, sy_)
        # fine della manica: lungo spalla->gomito, dove finisce la maglia
        d = E - S
        t_end = 0.9
        for t in np.linspace(0.3, 1.25, 60):
            p = S + d * t
            if not (0 <= p[0] < w and 0 <= p[1] < h):
                t_end = t
                break
            if not inside(p):
                t_end = t
                break
            t_end = t
        cc = S + d * t_end
        perp = np.array([-d[1], d[0]]) / (np.linalg.norm(d) + 1e-6)
        if perp[0] * out_dir < 0:
            perp = -perp

        du = d / (np.linalg.norm(d) + 1e-6)
        base = cc - du * 14  # poco sopra la fine della manica, dove la manica è intera

        def walk(direction):
            p = base.copy()
            for _ in range(int(sw)):
                q = p + direction
                if not inside(q):
                    break
                p = q
            return p
        outer = walk(perp) + perp * 12   # un po' oltre il bordo: la maschera ritaglia
        inner = walk(-perp)
        out[f"cuff_out_{side}"] = tuple(outer + du * cuff_shift)
        out[f"cuff_in_{side}"] = tuple(inner + du * cuff_shift)
        out[f"sleeve_top_{side}"] = tuple((np.array(out[f"shoulder_{side}"]) + outer) / 2 + perp * 10)
        out[f"armpit_{side}"] = (S[0] - out_dir * 0.10 * sw, S[1] + 0.42 * (Hh[1] - S[1]))
        out[f"armpit_def_{side}"] = out[f"armpit_{side}"]
        out[f"seam_{side}"] = tuple((np.array(out[f"shoulder_{side}"]) + np.array(out[f"armpit_{side}"])) / 2)
    for side in ("l", "r"):
        nx, sx_ = out[f"neck_{side}"][0], out[f"shoulder_{side}"][0]
        ny, sy_ = out[f"neck_{side}"][1], out[f"shoulder_{side}"][1]
        for i, t in enumerate((0.35, 0.7)):
            x = nx + t * (sx_ - nx)
            y = ny + t * (sy_ - ny)
            col = np.nonzero(mask[:, int(np.clip(x, 0, w - 1))])[0]
            if len(col) and col.min() < y + 0.15 * sw:
                y = min(y, col.min() - 3)  # più in alto se la maglia vecchia sale di più
            out[f"top_{side}_{i}"] = (x, y)
    bottom = int(np.nonzero(mask.any(1))[0].max())
    hem_y = max(bottom, hc[1] + 0.25 * sw)
    if bottom >= h - 3:  # la foto taglia la maglia: l'orlo è fuori quadro
        hem_y = max(hem_y, h + 0.1 * sw)
    for k in (0.25, 0.5, 0.8):
        out[f"center_{k}"] = (sc[0] + (hc[0] - sc[0]) * k, neck_y + k * (hem_y - neck_y))
    cuff_y = max(out["cuff_in_l"][1], out["cuff_in_r"][1])
    arm_y = (out["armpit_l"][1] + out["armpit_r"][1]) / 2
    out["center_arm"] = (sc[0] + (hc[0] - sc[0]) * 0.4, arm_y)
    for k in (0.45, 0.7):
        y = arm_y + (k - 0.2) * (hem_y - arm_y)
        yy = int(np.clip(max(y, cuff_y + 12), 0, h - 1))
        r = np.nonzero(mask[yy])[0]
        l_ = (r.min() if len(r) else HL[0] - 0.3 * sw) - 10
        r_ = (r.max() if len(r) else HR[0] + 0.3 * sw) + 10
        out[f"side_l_{k}"] = (l_, y)
        out[f"side_r_{k}"] = (r_, y)
    yy = int(np.clip(min(hc[1], bottom - 2), 0, h - 1))  # larghezza misurata all'altezza delle anche
    r = np.nonzero(mask[yy])[0]
    out["hem_l"] = ((r.min() if len(r) else HL[0] - 0.4 * sw) - 12, hem_y)
    out["hem_r"] = ((r.max() if len(r) else HR[0] + 0.4 * sw) + 12, hem_y)
    return {k: (float(v[0]), float(v[1])) for k, v in out.items()}


BODY_KEYS = ["neck_l", "neck_r", "collar_front", "shoulder_l", "shoulder_r", "center_arm",
             "top_l_0", "top_l_1", "top_r_0", "top_r_1",
             "center_0.8", "side_l_0.45", "side_r_0.45", "side_l_0.7", "side_r_0.7", "hem_l", "hem_r"]


def sleeve_keys(side):
    return [f"shoulder_{side}", f"sleeve_top_{side}", f"cuff_out_{side}", f"cuff_in_{side}", f"armpit_def_{side}",
            f"seam_{side}"]


def sleeve_source_mask(gmask: np.ndarray, gl: dict, side: str) -> np.ndarray:
    """Solo la manica, nella grafica: la deformazione della manica non deve trascinarsi dietro il corpo."""
    poly = np.array([gl[f"shoulder_{side}"], gl[f"sleeve_top_{side}"], gl[f"cuff_out_{side}"], gl[f"cuff_in_{side}"],
                     gl[f"armpit_def_{side}"]], np.float32)
    c = poly.mean(0)
    poly = c + (poly - c) * 1.25  # largo: i bordi veri li dà la sagoma
    m = np.zeros_like(gmask)
    cv2.fillPoly(m, [np.round(poly).astype(np.int32)], 255, cv2.LINE_AA)
    return np.minimum(m, cv2.dilate(gmask, np.ones((5, 5), np.uint8)))


# ---------------------------------------------------------------- deformazione + spostamento

def tps_warp(src_rgba: np.ndarray, src_pts, dst_pts, out_shape) -> np.ndarray:
    from .ops import _tps_fit
    h, w = out_shape
    f = _tps_fit(src_pts, dst_pts)
    step = 4
    gy, gx = np.mgrid[0:h:step, 0:w:step]
    mp = f(np.stack([gx.ravel(), gy.ravel()], 1).astype(np.float64)).astype(np.float32)
    mx = cv2.resize(mp[:, 0].reshape(gx.shape), (w, h), interpolation=cv2.INTER_CUBIC)
    my = cv2.resize(mp[:, 1].reshape(gy.shape), (w, h), interpolation=cv2.INTER_CUBIC)
    return mx, my


def displace_maps(mx, my, gray: np.ndarray, mask: np.ndarray, amount: float):
    """Filtro "Muovi": sposta la grafica secondo il rilievo della foto, così il motivo segue le pieghe."""
    if amount <= 0:
        return mx, my
    g = cv2.GaussianBlur(gray.astype(np.float32) / 255, (0, 0), 3)
    sel = mask > 127
    g = (g - (g[sel].mean() if sel.any() else 0.5))
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=5)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=5)
    norm = np.percentile(np.hypot(gx, gy)[sel], 95) + 1e-6 if sel.any() else 1
    return mx - amount * gx / norm, my - amount * gy / norm


# ---------------------------------------------------------------- colletto vecchio e ritocco

def old_collar_mask(rgb: np.ndarray, kp: dict, shirt: np.ndarray, skin_tol=18.0, bg_tol=20.0) -> np.ndarray:
    """Il colletto della maglia vecchia, spesso di un altro colore (bianco, a righe): i pixel sopra la maglia,
    attorno al collo, che non sono né pelle né sfondo e toccano la maglia."""
    h, w = shirt.shape
    P = {k: np.array(v[:2], float) for k, v in kp.items()}
    SL, SR = P["spalla_dx"], P["spalla_sx"]
    sw = np.linalg.norm(SR - SL)
    sc = (SL + SR) / 2
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)

    def sample(p, r=3):
        x, y = int(np.clip(p[0], r, w - r - 1)), int(np.clip(p[1], r, h - r - 1))
        return np.median(lab[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3), 0)

    skins = []
    if all(k in P for k in ("naso", "bocca_sx", "bocca_dx")):
        mouth = (P["bocca_sx"] + P["bocca_dx"]) / 2
        nm = mouth[1] - P["naso"][1]
        chin_y = mouth[1] + 1.1 * max(nm, 0.05 * sw)
        skins += [sample((sc[0], chin_y + 0.06 * sw)),
                  sample(P["bocca_sx"] + (P["bocca_sx"] - mouth) * 0.8 - (0, 0.4 * nm)),
                  sample(P["bocca_dx"] + (P["bocca_dx"] - mouth) * 0.8 - (0, 0.4 * nm))]
    else:
        chin_y = sc[1] - 0.35 * sw
    k = max(4, min(h, w) // 30)
    bg = np.median(np.concatenate([lab[:k, :k].reshape(-1, 3), lab[:k, -k:].reshape(-1, 3)]), 0)
    d_skin = np.min([np.linalg.norm(lab - s_, axis=-1) for s_ in skins], 0) if skins else np.full((h, w), 99.0)
    cand = (d_skin > skin_tol) & (np.linalg.norm(lab - bg, axis=-1) > bg_tol)
    zone = np.zeros((h, w), bool)
    x0, x1 = int(max(0, sc[0] - 0.5 * sw)), int(min(w, sc[0] + 0.5 * sw))
    y0, y1 = int(max(0, chin_y - 0.15 * sw)), int(min(h, sc[1] + 0.2 * sw))
    zone[y0:y1, x0:x1] = True
    cand = (cand & zone & (shirt == 0)).astype(np.uint8) * 255
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # solo ciò che tocca la maglia
    n, lab_cc = cv2.connectedComponents(cand, 8)
    touch = cv2.dilate(shirt, np.ones((5, 5), np.uint8)) > 0
    keep = np.unique(lab_cc[touch & (cand > 0)])
    out = np.isin(lab_cc, keep[keep > 0]).astype(np.uint8) * 255
    return cv2.morphologyEx(out, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))


def retouch_leftovers(rgb: np.ndarray, old: np.ndarray, covered: np.ndarray, max_frac=0.06, max_width=11):
    """Ciò che resta della maglia vecchia e la nuova non copre (bordi, colletto alto, strisce ai polsini):
    riempito con i pixel vicini (inpainting classico, come il timbro clone). Niente generazione.
    Restituisce (immagine RGBA del ritocco, pixel ritoccati) oppure (None, n) se è troppo da ritoccare."""
    left = ((old > 127) & (covered < 128)).astype(np.uint8) * 255
    left = cv2.morphologyEx(left, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    # solo i resti sottili (strisce, aloni): le zone larghe vanno coperte dalla maglia, non inventate
    thick = cv2.morphologyEx(left, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max_width, max_width)))
    left = cv2.subtract(left, cv2.dilate(thick, np.ones((3, 3), np.uint8)))
    n = int((left > 0).sum())
    if n == 0 or n > max_frac * max(1, int((old > 127).sum())):
        return None, n
    m = cv2.dilate(left, np.ones((5, 5), np.uint8))
    # i pixel della maglia vecchia non devono "colare" nel riempimento: li escludo dalla sorgente
    src = rgb.copy()
    fill = cv2.inpaint(cv2.cvtColor(src, cv2.COLOR_RGB2BGR), m, 7, cv2.INPAINT_TELEA)
    fill = cv2.cvtColor(fill, cv2.COLOR_BGR2RGB)
    a = cv2.GaussianBlur(m, (0, 0), 1.2)
    return np.dstack([fill, a]), n


def extend_edges(rgb: np.ndarray, mask: np.ndarray, px: int = 24, y_min: float = 0) -> np.ndarray:
    """La grafica allargata di qualche pixel oltre la sagoma, coi suoi stessi colori (inpainting classico):
    serve solo sotto le ascelle e ai fianchi, dove la foto ha maglia e la grafica ha sfondo."""
    grow = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1, 2 * px + 1)))
    grow[:int(y_min)] = mask[:int(y_min)]  # sopra le ascelle no: spalle e colletto hanno bordi veri
    hole = cv2.subtract(grow, mask)
    f = 0.5
    small = cv2.resize(rgb, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    hs = cv2.resize(hole, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST)
    bgr = cv2.inpaint(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), hs, 5, cv2.INPAINT_TELEA)
    big = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
    out = rgb.copy()
    out[hole > 0] = big[hole > 0]
    return np.dstack([out, grow])
