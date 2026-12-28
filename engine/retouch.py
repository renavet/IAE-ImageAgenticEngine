"""Ritocco classico, senza modelli generativi: ogni pixel nuovo viene da un'altra parte della stessa foto.

- heal  (pennello correttivo): cerca vicino una zona sana con bordi simili e la innesta con la fusione di
  Poisson, che adatta luce e colore ai bordi (come il pennello correttivo di Photoshop);
- clone (timbro clone): copia una zona sana tale e quale, con bordi sfumati; sorgente scelta da sola o data;
- fill  (riempimento): ricostruzione dai bordi (Telea), per graffi, polvere, fili sottili.
Più schivare/bruciare: una mappa con segno (+ schiarisce, - scurisce) pesata sui toni scelti.
"""
from __future__ import annotations

import math

import cv2
import numpy as np


def build_mask(h: int, w: int, spots=None, lines=None, polygons=None) -> np.ndarray:
    """spots: [[x, y, r]]; lines: [{"points": [[x,y],...], "width": w}]; polygons: [[[x,y],...]]."""
    m = np.zeros((h, w), np.uint8)
    for s in spots or []:
        x, y, r = s[:3]
        cv2.circle(m, (int(round(x)), int(round(y))), max(1, int(round(r))), 255, -1, cv2.LINE_AA)
    for ln in lines or []:
        pts = np.array(ln["points"], np.float32).reshape(-1, 1, 2)
        cv2.polylines(m, [np.round(pts).astype(np.int32)], False, 255, max(1, int(round(ln.get("width", 6)))),
                      cv2.LINE_AA)
    for pg in polygons or []:
        cv2.fillPoly(m, [np.round(np.array(pg, np.float32)).astype(np.int32)], 255, cv2.LINE_AA)
    return (m > 64).astype(np.uint8) * 255


def _shift(img: np.ndarray, dx: float, dy: float) -> np.ndarray:
    """Immagine spostata in modo che il pixel (x+dx, y+dy) finisca in (x, y): la sorgente è a +dx,+dy."""
    M = np.float32([[1, 0, -dx], [0, 1, -dy]])
    return cv2.warpAffine(img, M, (img.shape[1], img.shape[0]), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REFLECT)


def find_source(img: np.ndarray, comp: np.ndarray, forbidden: np.ndarray, valid: np.ndarray | None = None):
    """Spostamento (dx, dy) verso una zona sana i cui dintorni somigliano ai dintorni del difetto."""
    h, w = comp.shape
    ys, xs = np.nonzero(comp)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    size = max(x1 - x0, y1 - y0)
    ring_w = max(4, int(size * 0.35))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring_w + 1, 2 * ring_w + 1))
    ring = (cv2.dilate(comp, k) > 0) & (comp == 0) & (forbidden == 0)
    ry, rx = np.nonzero(ring)
    if not len(rx):
        return None
    if len(rx) > 4000:  # campione: il confronto resta veloce anche su difetti grandi
        sel = np.random.default_rng(0).choice(len(rx), 4000, replace=False)
        rx, ry = rx[sel], ry[sel]
    tgt = img[ry, rx].astype(np.float32)
    # orientamento del difetto: per un filo conviene prendere la sorgente lungo il filo
    cnt = np.stack([xs, ys], 1).astype(np.float32)
    ang0 = 0.0
    if len(cnt) > 5:
        _, ev = cv2.PCACompute(cnt, mean=None)
        ang0 = math.atan2(ev[0, 1], ev[0, 0])
    best = None
    for dist_k in (1.15, 1.6, 2.3, 3.2):
        dist = size * dist_k + 2
        for a in range(24):
            ang = ang0 + a * math.pi / 12
            dx, dy = dist * math.cos(ang), dist * math.sin(ang)
            sx0, sx1, sy0, sy1 = x0 + dx, x1 + dx, y0 + dy, y1 + dy
            if sx0 < 0 or sy0 < 0 or sx1 > w or sy1 > h:
                continue
            ix = np.clip((xs + dx).round().astype(int), 0, w - 1)
            iy = np.clip((ys + dy).round().astype(int), 0, h - 1)
            bad = forbidden[iy, ix].mean() / 255
            if valid is not None:
                bad += 1 - valid[iy, ix].mean()
            if bad > 0.02:
                continue
            jx = np.clip((rx + dx).round().astype(int), 0, w - 1)
            jy = np.clip((ry + dy).round().astype(int), 0, h - 1)
            cost = np.abs(img[jy, jx].astype(np.float32) - tgt).mean() + 0.02 * dist_k * size
            if best is None or cost < best[0]:
                best = (cost, dx, dy)
    return None if best is None else (best[1], best[2], best[0])


def heal(img: np.ndarray, mask: np.ndarray, mode: str = "heal", source_offset=None, feather: float = 2.0,
         valid: np.ndarray | None = None):
    """img RGB uint8 (canvas), mask uint8 0/255. Restituisce (immagine corretta, alpha 0-1 dei pixel cambiati,
    rapporto per ogni zona)."""
    if mode == "shiftmap":
        return shiftmap(img, mask, feather)
    out = img.copy()
    h, w = mask.shape
    changed = np.zeros((h, w), np.float32)
    # zone lunghe (fili) a pezzi: ogni pezzo prende la sorgente più vicina e simile, non una lontana
    tile = 64
    m01 = (mask > 0).astype(np.uint8)
    n0, lab0, st0, _ = cv2.connectedComponentsWithStats(m01, 8)
    cut = m01.copy()
    for i in range(1, n0):
        big_side = max(st0[i, cv2.CC_STAT_WIDTH], st0[i, cv2.CC_STAT_HEIGHT])
        thickness = st0[i, cv2.CC_STAT_AREA] / max(big_side, 1)  # solo zone sottili e lunghe (fili, graffi)
        if big_side > 2 * tile and thickness < 24:
            sel = lab0 == i
            cut[sel & ((np.arange(h)[:, None] % tile) == 0)] = 0
            cut[sel & ((np.arange(w)[None, :] % tile) == 0)] = 0
    n, lab, stats, _ = cv2.connectedComponentsWithStats(cut, 4)
    leftover = (m01 > 0) & (cut == 0)  # le righe di taglio: si sistemano dopo, con i vicini già corretti
    report = []
    order = sorted(range(1, n), key=lambda i: -stats[i, cv2.CC_STAT_AREA])
    for i in order:
        comp = (lab == i).astype(np.uint8) * 255
        if mode == "fill":
            r = max(3, int(math.sqrt(stats[i, cv2.CC_STAT_AREA]) * 0.15))
            out = cv2.inpaint(out, comp, r, cv2.INPAINT_TELEA)
            a = cv2.GaussianBlur(cv2.dilate(comp, None, iterations=2).astype(np.float32) / 255, (0, 0), feather)
            changed = np.maximum(changed, a)
            report.append({"metodo": "fill", "area": int(stats[i, cv2.CC_STAT_AREA])})
            continue
        if source_offset is not None:
            dx, dy, cost = float(source_offset[0]), float(source_offset[1]), None
        else:
            found = find_source(out, comp, mask, valid)
            if found is None:  # niente zona sana adatta: si ricostruisce dai bordi
                out = cv2.inpaint(out, comp, 5, cv2.INPAINT_TELEA)
                changed = np.maximum(changed, comp.astype(np.float32) / 255)
                report.append({"metodo": "fill (nessuna sorgente adatta)", "area": int(stats[i, cv2.CC_STAT_AREA])})
                continue
            dx, dy, cost = found
        src = _shift(out, dx, dy)
        grow = max(2, int(round(feather * 1.5)))
        big = cv2.dilate(comp, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1)))
        if mode == "heal":
            # pennello correttivo "a membrana": la zona sana viene copiata e poi corretta con la differenza di
            # luce/colore misurata su una fascia attorno al difetto, interpolata dolcemente verso l'interno
            # (stesso risultato pratico della fusione di Poisson, ma stabile anche su zone sottili e lunghe)
            ys, xs = np.nonzero(big)
            size = max(xs.max() - xs.min(), ys.max() - ys.min()) + 1
            band_w = max(3, int(round(size * 0.15)))
            outer = cv2.dilate(big, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band_w + 1, 2 * band_w + 1)))
            band = ((outer > 0) & (big == 0) & (mask == 0)).astype(np.float32)
            if valid is not None:
                band *= (valid > 0.5)
            pad = band_w + 2 + int(size)
            X0, Y0 = max(0, xs.min() - pad), max(0, ys.min() - pad)
            X1, Y1 = min(w, xs.max() + 1 + pad), min(h, ys.max() + 1 + pad)
            sd = out[Y0:Y1, X0:X1].astype(np.float32)
            ss = src[Y0:Y1, X0:X1].astype(np.float32)
            bd = band[Y0:Y1, X0:X1]
            sig = max(2.0, min(size * 0.5, 60.0))
            num = cv2.GaussianBlur((sd - ss) * bd[..., None], (0, 0), sig)
            den = cv2.GaussianBlur(bd, (0, 0), sig)[..., None]
            corr = num / np.maximum(den, 1e-4)
            if (den < 1e-3).any():  # dove la fascia non arriva: correzione media
                mean = ((sd - ss) * bd[..., None]).sum((0, 1)) / max(bd.sum(), 1.0)
                corr = np.where(den < 1e-3, mean, corr)
            patch = np.clip(ss + corr, 0, 255)
            al = cv2.GaussianBlur(big[Y0:Y1, X0:X1].astype(np.float32) / 255, (0, 0), max(0.5, feather))
            al = np.maximum(al, comp[Y0:Y1, X0:X1].astype(np.float32) / 255)[..., None]
            out[Y0:Y1, X0:X1] = (patch * al + sd * (1 - al) + 0.5).astype(np.uint8)
            changed[Y0:Y1, X0:X1] = np.maximum(changed[Y0:Y1, X0:X1], al[..., 0])
        else:  # clone: copia diretta con bordo sfumato
            a = cv2.GaussianBlur(big.astype(np.float32) / 255, (0, 0), max(0.5, feather))
            a = np.maximum(a, comp.astype(np.float32) / 255)
            out = (src * a[..., None] + out * (1 - a[..., None])).astype(np.uint8)
            changed = np.maximum(changed, a)
        report.append({"metodo": mode, "area": int(stats[i, cv2.CC_STAT_AREA]),
                       "sorgente": [round(dx, 1), round(dy, 1)],
                       **({"somiglianza_bordi": round(float(cost), 1)} if cost is not None else {})})
    if leftover.any():
        lm = cv2.dilate(leftover.astype(np.uint8) * 255, None, iterations=1)
        out = cv2.inpaint(out, lm, 3, cv2.INPAINT_TELEA)
        changed = np.maximum(changed, lm.astype(np.float32) / 255)
    return out, changed, report


def shiftmap(img: np.ndarray, mask: np.ndarray, feather: float = 2.0):
    """Riempimento "a mappa di spostamenti" (OpenCV contrib): ricompone la zona con pezzi presi dal resto della
    foto, scegliendo per ogni pixel da dove copiare in modo che le cuciture non si vedano. Molto meglio di heal
    per oggetti grandi su fondi naturali (neve, prato, montagne, cielo). Nessun pixel inventato."""
    if not hasattr(cv2, "xphoto"):
        raise RuntimeError("serve OpenCV contrib: pip install opencv-contrib-python-headless "
                           "(sostituisce opencv-python-headless)")
    m = (mask > 0).astype(np.uint8) * 255
    dst = np.zeros_like(img)
    cv2.xphoto.inpaint(cv2.cvtColor(img, cv2.COLOR_RGB2BGR), 255 - m, dst, cv2.xphoto.INPAINT_SHIFTMAP)
    out = cv2.cvtColor(dst, cv2.COLOR_BGR2RGB)
    for _ in range(3):  # a volte restano pixel non riempiti (neri a zero): si ripassano solo quelli
        left = ((m > 0) & (out.max(-1) == 0)).astype(np.uint8) * 255
        if not left.any():
            break
        left = cv2.dilate(left, None, iterations=2)
        d2 = np.zeros_like(out)
        cv2.xphoto.inpaint(cv2.cvtColor(out, cv2.COLOR_RGB2BGR), 255 - left, d2, cv2.xphoto.INPAINT_SHIFTMAP)
        d2 = cv2.cvtColor(d2, cv2.COLOR_BGR2RGB)
        out = np.where(left[..., None] > 0, d2, out)
    left = ((m > 0) & (out.max(-1) == 0)).astype(np.uint8) * 255
    if left.any():
        out = cv2.inpaint(out, cv2.dilate(left, None, iterations=1), 5, cv2.INPAINT_TELEA)
    a = cv2.GaussianBlur(cv2.dilate(m, None, iterations=1).astype(np.float32) / 255, (0, 0), max(0.5, feather))
    a = np.maximum(a, m.astype(np.float32) / 255)
    res = (out * a[..., None] + img * (1 - a[..., None])).astype(np.uint8)
    return res, a, [{"metodo": "shiftmap", "area": int((m > 0).sum())}]


def tone_weight(img: np.ndarray, tone: str) -> np.ndarray:
    L = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    if tone == "shadows":
        return np.clip(1 - L / 0.55, 0, 1) ** 1.2
    if tone == "highlights":
        return np.clip((L - 0.45) / 0.55, 0, 1) ** 1.2
    if tone == "midtones":
        return np.clip(1 - np.abs(L - 0.5) / 0.4, 0, 1)
    return np.ones_like(L)


def dodge_burn_map(h: int, w: int, areas: list[dict], feather: float) -> np.ndarray:
    """Mappa con segno in [-1, 1]: + schiarisce, - scurisce. areas: {x, y, r, amount} oppure
    {points, width, amount} (pennellata) oppure {polygon, amount}; amount da -100 a 100."""
    acc = np.zeros((h, w), np.float32)
    for a in areas:
        m = np.zeros((h, w), np.float32)
        if "polygon" in a:
            cv2.fillPoly(m, [np.round(np.array(a["polygon"], np.float32)).astype(np.int32)], 1.0, cv2.LINE_AA)
        elif "points" in a:
            pts = np.round(np.array(a["points"], np.float32)).astype(np.int32).reshape(-1, 1, 2)
            cv2.polylines(m, [pts], False, 1.0, max(1, int(a.get("width", 30))), cv2.LINE_AA)
        else:
            cv2.circle(m, (int(round(a["x"])), int(round(a["y"]))), max(1, int(round(a["r"]))), 1.0, -1,
                       cv2.LINE_AA)
        f = a.get("feather", feather)
        if f > 0:
            m = cv2.GaussianBlur(m, (0, 0), f)
        acc += m * float(a.get("amount", 30)) / 100.0
    return np.clip(acc, -1, 1)


# ---------------------------------------------------------------- trovare i difetti (gli agenti non vedono i pixel)

def _smooth_bg(g: np.ndarray, k: int = 9) -> np.ndarray:
    """Quanto è liscio lo sfondo attorno a ogni pixel (deviazione standard locale): cielo ~1-3, mattoni >8."""
    f = g.astype(np.float32)
    mu = cv2.blur(f, (k, k))
    return np.sqrt(np.maximum(cv2.blur(f * f, (k, k)) - mu * mu, 0))


def find_wires(img: np.ndarray, region=None, sensitivity: float = 0.5, dark: bool = True) -> list[dict]:
    """Fili e cavi sottili (scuri su cielo o fondo liscio). Restituisce lines per retouch."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = (0, 0, W, H) if region is None else (
        max(0, int(region[0])), max(0, int(region[1])), min(W, int(region[0] + region[2])),
        min(H, int(region[1] + region[3])))
    g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_RGB2GRAY)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    resp = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT if dark else cv2.MORPH_TOPHAT, k)
    thr = 40 - 25 * sensitivity
    t = (resp > thr).astype(np.uint8) * 255
    rw, rh = x1 - x0, y1 - y0
    segs = cv2.HoughLinesP(t, 1, np.pi / 720, threshold=int(40 + 40 * (1 - sensitivity)),
                           minLineLength=int(max(30, min(rw, rh) * 0.15)), maxLineGap=14)
    if segs is None:
        return []
    sd = _smooth_bg(g)
    gm = cv2.medianBlur(g, 9)

    def _wire_ok(xs, ys, px, py):
        """Per ogni punto: risposta da filo, lati lisci (cielo/muro) e filo più scuro di entrambi i lati."""
        xi = np.clip(xs.round().astype(int), 0, rw - 1)
        yi = np.clip(ys.round().astype(int), 0, rh - 1)
        ok = resp[yi, xi] > thr * 0.6
        gl = g[yi, xi].astype(np.float32)
        for side in (-1, 1):  # ogni lato va bene a 13 o a 24 px (due fili vicini non si bocciano a vicenda)
            side_ok = np.zeros(len(xs), bool)
            for o in (13, 24):
                sx = np.clip((xs + side * o * px).round().astype(int), 0, rw - 1)
                sy = np.clip((ys + side * o * py).round().astype(int), 0, rh - 1)
                lum = gm[sy, sx].astype(np.float32)
                contrast = (lum - gl) if dark else (gl - lum)
                side_ok |= (sd[sy, sx] < 3 + 4 * sensitivity) & (contrast > 4)
            ok &= side_ok
        return ok

    keep = []
    for s in segs.reshape(-1, 4).astype(np.float32):
        a, b, c, d = s
        n = max(8, int(np.hypot(c - a, d - b) / 4))
        xs, ys = np.linspace(a, c, n), np.linspace(b, d, n)
        xi, yi = np.clip(xs.round().astype(int), 0, rw - 1), np.clip(ys.round().astype(int), 0, rh - 1)
        L = max(np.hypot(c - a, d - b), 1e-6)
        ux_, uy_ = (c - a) / L, (d - b) / L
        good = _wire_ok(xs, ys, -uy_, ux_)
        best, cur, start, bs = 0, 0, 0, 0
        for i_, v in enumerate(good):
            cur = cur + 1 if v else 0
            if cur == 1:
                start = i_
            if cur > best:
                best, bs = cur, start
        if best < max(4, 0.25 * n):
            continue
        p0 = np.array([xs[bs], ys[bs]])
        p1 = np.array([xs[bs + best - 1], ys[bs + best - 1]])
        # il filo continua oltre il segmento trovato: si allunga finché resta un filo su fondo liscio
        for sign, P in ((-1, p0), (1, p1)):
            miss, q = 0, P.copy()
            while miss <= 3:
                q = q + sign * 4 * np.array([ux_, uy_])
                if not (0 <= q[0] < rw and 0 <= q[1] < rh):
                    break
                if _wire_ok(np.array([q[0]]), np.array([q[1]]), -uy_, ux_)[0]:
                    P[:] = q
                    miss = 0
                else:
                    miss += 1
        keep.append((p0[0], p0[1], p1[0], p1[1]))
    # segmenti dello stesso filo -> uno solo
    lines, used = [], [False] * len(keep)
    for i, (a, b, c, d) in enumerate(keep):
        if used[i]:
            continue
        ang = math.atan2(d - b, c - a)
        ux, uy = math.cos(ang), math.sin(ang)
        group = [(a, b, c, d)]
        used[i] = True
        for j in range(i + 1, len(keep)):
            if used[j]:
                continue
            p, q, r_, s_ = keep[j]
            ang2 = math.atan2(s_ - q, r_ - p)
            dang = abs((ang2 - ang + math.pi / 2) % math.pi - math.pi / 2)
            dist = abs((p - a) * -uy + (q - b) * ux)
            if dang < math.radians(2) and dist < 7:
                group.append(keep[j])
                used[j] = True
        pts = np.array([[g_[0], g_[1]] for g_ in group] + [[g_[2], g_[3]] for g_ in group], np.float32)
        tpar = pts @ np.array([ux, uy], np.float32)
        p0, p1 = pts[tpar.argmin()], pts[tpar.argmax()]
        # spessore: pixel accesi lungo la perpendicolare al centro
        mx, my = (p0 + p1) / 2
        prof = [t[int(np.clip(my + o * ux, 0, rh - 1)), int(np.clip(mx - o * uy, 0, rw - 1))] for o in range(-8, 9)]
        thick = max(1, sum(1 for v in prof if v))
        lines.append({"points": [[round(float(p0[0]) + x0, 1), round(float(p0[1]) + y0, 1)],
                                 [round(float(p1[0]) + x0, 1), round(float(p1[1]) + y0, 1)]],
                      "width": int(thick * 2 + 6)})
    return lines


def find_spots(img: np.ndarray, region=None, sensitivity: float = 0.5, max_size: int = 30) -> list[list[float]]:
    """Macchioline (polvere sul sensore, puntini, brufoli piccoli) su zone lisce. Restituisce spots."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = (0, 0, W, H) if region is None else (
        max(0, int(region[0])), max(0, int(region[1])), min(W, int(region[0] + region[2])),
        min(H, int(region[1] + region[3])))
    g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_RGB2GRAY)
    ks = max(5, int(max_size * 1.3)) | 1
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks))
    resp = np.maximum(cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, k), cv2.morphologyEx(g, cv2.MORPH_TOPHAT, k))
    thr = 30 - 18 * sensitivity
    t = (resp > thr).astype(np.uint8)
    sd = _smooth_bg(g)
    n, lab, st, cen = cv2.connectedComponentsWithStats(t, 8)
    out = []
    for i in range(1, n):
        w_, h_, area = st[i, cv2.CC_STAT_WIDTH], st[i, cv2.CC_STAT_HEIGHT], st[i, cv2.CC_STAT_AREA]
        if area < 3 or max(w_, h_) > max_size or area < 0.35 * w_ * h_:
            continue
        cx, cy = cen[i]
        if sd[int(cy), int(cx)] > 5 + 6 * sensitivity:  # su texture (mattoni, foglie) non è una macchia
            continue
        out.append([round(float(cx) + x0, 1), round(float(cy) + y0, 1), round(max(w_, h_) / 2 + 3, 1)])
    return out
