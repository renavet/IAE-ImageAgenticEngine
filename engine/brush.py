"""Pittura a pennellate con intenzione (metodo dei raffinamenti successivi di Hertzmann, 1998, più impasto).

Come lavora un pittore: prima pennelli grandi su tutto, poi pennelli sempre più piccoli SOLO dove il dipinto si
discosta ancora dal modello, e più vicino ai punti focali che sui margini. Le pennellate sono curve: seguono il
flusso delle forme (perpendicolari al gradiente) finché il colore resta quello giusto. Ogni pennellata lascia
anche spessore (impasto) con le tracce delle setole, illuminato dalla luce della scena.
Algoritmico e deterministico (seed): i colori vengono tutti dall'immagine di partenza.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .light import light_vector


def importance_map(h: int, w: int, focus: list, margin: float) -> np.ndarray:
    """1 nei punti focali, `margin` lontano da tutti. focus: [[x, y, raggio], ...]."""
    if not focus:
        return np.ones((h, w), np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    imp = np.zeros((h, w), np.float32)
    for f in focus:
        x, y = f[0], f[1]
        r = f[2] if len(f) > 2 else 0.2 * max(h, w)
        imp = np.maximum(imp, np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * r * r)))
    return margin + (1 - margin) * imp


def _orientation(ref_lum: np.ndarray, smooth: float) -> tuple[np.ndarray, np.ndarray]:
    gx = cv2.Sobel(ref_lum, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(ref_lum, cv2.CV_32F, 0, 1, ksize=3)
    # tensore di struttura smussato: direzione stabile anche dove il gradiente è debole
    jxx = cv2.GaussianBlur(gx * gx, (0, 0), smooth)
    jyy = cv2.GaussianBlur(gy * gy, (0, 0), smooth)
    jxy = cv2.GaussianBlur(gx * gy, (0, 0), smooth)
    ang = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + np.pi / 2  # lungo i contorni
    strength = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2)
    return np.cos(ang).astype(np.float32), np.sin(ang).astype(np.float32), strength


def paint(src: np.ndarray, brushes=(32, 16, 8, 4), threshold: float = 0.08, curvature: float = 1.0,
          max_length: int = 16, min_length: int = 4, focus=None, margin: float = 0.35, jitter: float = 0.03,
          impasto: float = 0.35, bristles: float = 0.5, light=None, seed: int = 0, flow_angle: float | None = None,
          flow_weight: float = 0.0, refine: int = 0, relax: int = 0, stats: dict | None = None):
    """src: RGB float32 0..1. Restituisce (RGB uint8 dipinto, numero di pennellate per pennello).
    refine > 0: dopo la prima stesura, quel numero di pennellate "proposte" in più, ognuna tenuta solo se
    avvicina davvero il dipinto al modello (ottimizzazione greedy, vedi refine_strokes)."""
    rng = np.random.default_rng(seed)
    h, w = src.shape[:2]
    imp = importance_map(h, w, focus or [], margin)
    canvas = np.zeros((h, w, 3), np.float32)
    painted = np.zeros((h, w), bool)
    height = np.zeros((h, w), np.float32)
    counts = []
    record = []  # pennellate come parametri (punti, colore, raggio): servono al rilassamento
    base_ref = None
    brushes = sorted(brushes, reverse=True)
    for bi, R in enumerate(brushes):
        ref = cv2.GaussianBlur(src, (0, 0), max(0.5, R * 0.5))
        lum = cv2.cvtColor(ref, cv2.COLOR_RGB2GRAY)
        ux, uy, stren = _orientation(lum, max(2.0, R * 0.8))
        if flow_angle is not None and flow_weight > 0:
            # direzione d'insieme voluta (es. cielo a pennellate orizzontali), solo dove le forme sono deboli:
            # dove c'è un contorno netto la pennellata continua a seguirlo
            sn = np.clip(stren / (np.percentile(stren, 90) + 1e-9), 0, 1)
            wgt = flow_weight * (1 - sn)
            fx, fy = math.cos(math.radians(flow_angle)), -math.sin(math.radians(flow_angle))
            sgn = np.where(ux * fx + uy * fy >= 0, 1.0, -1.0).astype(np.float32)
            ux, uy = ux * sgn * (1 - wgt) + fx * wgt, uy * sgn * (1 - wgt) + fy * wgt
            n = np.sqrt(ux * ux + uy * uy) + 1e-6
            ux, uy = (ux / n).astype(np.float32), (uy / n).astype(np.float32)
        diff = np.linalg.norm(canvas - ref, axis=-1)
        diff[~painted] = 1e3
        step = max(2, int(R))
        # sui margini (importanza bassa) i pennelli fini lavorano molto meno: soglia più alta
        last = bi == len(brushes) - 1
        thr_map = threshold / np.maximum(imp, 1e-3) ** (1.0 + 1.5 * bi / max(1, len(brushes) - 1))
        strokes = []
        for y0 in range(0, h, step):
            for x0 in range(0, w, step):
                cell = diff[y0:y0 + step, x0:x0 + step]
                err = float(cell.mean())
                if err <= float(thr_map[min(h - 1, y0 + step // 2), min(w - 1, x0 + step // 2)]):
                    continue
                iy, ix = np.unravel_index(int(np.argmax(cell)), cell.shape)
                strokes.append((x0 + ix, y0 + iy))
        rng.shuffle(strokes)
        r_px = max(1, int(round(R / 2)))
        for (sx, sy) in strokes:
            col = ref[sy, sx].copy()
            if jitter > 0:
                # variazione soprattutto di valore (come un pittore che rimescola), poco di tinta
                col = np.clip(col * (1 + rng.normal(0, jitter)) + rng.normal(0, jitter * 0.15, 3), 0, 1)
            pts = [(float(sx), float(sy))]
            px, py = float(sx), float(sy)
            dx_prev, dy_prev = 0.0, 0.0
            for i in range(1, max_length):
                ix, iy = int(px), int(py)
                rc = ref[iy, ix]
                d_col = np.abs(rc - col).sum()
                if bi == 0 or not painted[iy, ix]:
                    # prima passata: niente sotto da confrontare, ci si ferma quando il colore cambia troppo
                    if d_col > 0.18 and i >= 2:
                        break
                elif i >= min_length and np.abs(rc - canvas[iy, ix]).sum() < d_col:
                    break
                elif d_col > 0.45:  # mai attraversare un bordo netto
                    break
                dx, dy = float(ux[iy, ix]), float(uy[iy, ix])
                if dx * dx_prev + dy * dy_prev < 0:
                    dx, dy = -dx, -dy
                if i > 1:  # inerzia: la curvatura dipende da `curvature`
                    dx, dy = curvature * dx + (1 - curvature) * dx_prev, curvature * dy + (1 - curvature) * dy_prev
                    n = math.hypot(dx, dy) + 1e-6
                    dx, dy = dx / n, dy / n
                px, py = px + R * dx, py + R * dy
                if not (0 <= px < w and 0 <= py < h):
                    break
                pts.append((px, py))
                dx_prev, dy_prev = dx, dy
            P = np.round(np.array(pts) * 4).astype(np.int32)  # coordinate a 1/4 di pixel (shift=2)
            if len(P) == 1:
                P = np.vstack([P, P + 1])
            color = tuple(float(c) for c in col)
            cv2.polylines(canvas, [P], False, color, thickness=2 * r_px, lineType=cv2.LINE_AA, shift=2)
            record.append([P, np.array(color, np.float32), r_px])
            if impasto > 0:  # spessore: la pennellata copre quella sotto, le setole lasciano solchi
                base = 0.45 + 0.1 * rng.random()
                cv2.polylines(height, [P], False, base, thickness=2 * r_px, lineType=cv2.LINE_8, shift=2)
                if bristles > 0 and len(pts) > 1 and r_px >= 2:
                    arr = np.array(pts, np.float32)
                    tan = np.gradient(arr, axis=0)
                    nrm = np.stack([-tan[:, 1], tan[:, 0]], 1)
                    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-6
                    nb = int(min(7, max(2, r_px // 2)))
                    for off in np.linspace(-0.8, 0.8, nb) * r_px:
                        Q = np.round((arr + nrm * (off + rng.normal(0, 0.15 * r_px))) * 4).astype(np.int32)
                        v = base + bristles * (0.25 + 0.35 * rng.random())
                        cv2.polylines(height, [Q], False, v, thickness=max(1, r_px // 3), lineType=cv2.LINE_AA, shift=2)
        if bi == 0:
            painted[:] = True
            # dove la prima passata non è arrivata (zone uniformi senza pennellate) resta il riferimento
            hole = np.all(canvas == 0, axis=-1)
            canvas[hole] = ref[hole]
            base_ref = ref.copy()
        counts.append(len(strokes))
    if stats is not None:
        stats["errore_prima"] = float(np.abs(canvas - src).mean())
    if relax > 0 and record:
        moved = relax_strokes(canvas, base_ref, record, src, imp, relax, rng)
        if stats is not None:
            stats["rilassate"] = moved
            stats["errore_dopo_rilassamento"] = float(np.abs(canvas - src).mean())
    if refine > 0:
        acc = refine_strokes(canvas, height, src, brushes, imp, refine, rng, curvature, max_length,
                             impasto, bristles, flow_angle, flow_weight)
        counts.append(acc)
    if stats is not None:
        stats["errore_dopo"] = float(np.abs(canvas - src).mean())
    out = canvas
    if impasto > 0 and light is not None:
        hh = cv2.GaussianBlur(height, (0, 0), 1.2)
        # la pittura sulla tela è illuminata come in una stanza: stessa direzione della scena, ma dall'alto
        from types import SimpleNamespace
        L = light_vector(SimpleNamespace(angle=light.angle, elevation=max(light.elevation, 55)))
        gx = cv2.Sobel(hh, cv2.CV_32F, 1, 0, ksize=3) * 1.2
        gy = cv2.Sobel(hh, cv2.CV_32F, 0, 1, ksize=3) * 1.2
        nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1)
        lam = (-gx * L[0] - gy * L[1] + L[2]) * nz
        shade = 1 + impasto * (lam - L[2]) * 0.9
        spec = np.clip(lam - 0.97, 0, 1) * 8 * impasto  # piccoli riflessi sulle creste della pittura
        out = np.clip(out * shade[..., None] + spec[..., None] * 0.25, 0, 1)
    return (out * 255 + 0.5).astype(np.uint8), counts


def _flow(lum, R, flow_angle, flow_weight):
    ux, uy, stren = _orientation(lum, max(2.0, R * 0.8))
    if flow_angle is not None and flow_weight > 0:
        sn = np.clip(stren / (np.percentile(stren, 90) + 1e-9), 0, 1)
        wgt = flow_weight * (1 - sn)
        fx, fy = math.cos(math.radians(flow_angle)), -math.sin(math.radians(flow_angle))
        sgn = np.where(ux * fx + uy * fy >= 0, 1.0, -1.0).astype(np.float32)
        ux, uy = ux * sgn * (1 - wgt) + fx * wgt, uy * sgn * (1 - wgt) + fy * wgt
        n = np.sqrt(ux * ux + uy * uy) + 1e-6
        ux, uy = (ux / n).astype(np.float32), (uy / n).astype(np.float32)
    return ux, uy


def refine_strokes(canvas, height, target, brushes, imp, n, rng, curvature=0.7, max_length=16, impasto=0.35,
                   bristles=0.5, flow_angle=None, flow_weight=0.0):
    """Ottimizzazione greedy delle pennellate: dove il dipinto si discosta di più dal modello (pesato con
    l'importanza) si prova una pennellata; il colore è la media del modello sotto la pennellata (non un punto
    a caso); si provano tre varianti (corta, media, lunga) e si tiene la migliore SOLO se l'errore locale
    scende. Le pennellate tenute vanno sopra, quindi non serve ricomporre: ogni passo è locale e veloce.
    Restituisce il numero di pennellate accettate."""
    h, w = canvas.shape[:2]
    lum = cv2.cvtColor(target, cv2.COLOR_RGB2GRAY)
    small_r = sorted(brushes)[: max(1, len(brushes) - 1)]  # pennelli medi e piccoli
    fields = {R: _flow(cv2.GaussianBlur(lum, (0, 0), max(0.5, R * 0.5)), R, flow_angle, flow_weight) for R in small_r}
    accepted = 0
    batch = 256
    done = 0
    while done < n:
        err = (np.abs(canvas - target).sum(-1) * imp).astype(np.float32)
        # campiona i punti in proporzione all'errore (a bassa risoluzione, veloce)
        f = 4
        es = cv2.resize(err, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA).ravel()
        tot = es.sum()
        if tot <= 1e-6:
            break
        idx = rng.choice(len(es), size=min(batch, n - done), p=es / tot)
        for k in idx:
            done += 1
            cy, cx = divmod(int(k), max(1, w // f))
            sx = min(w - 1, cx * f + int(rng.integers(0, f)))
            sy = min(h - 1, cy * f + int(rng.integers(0, f)))
            # pennello: più piccolo dove l'errore è fatto di dettagli (bordi), più grande dove è uniforme
            R = small_r[int(rng.integers(0, len(small_r)))]
            ux, uy = fields[R]
            r_px = max(1, int(round(R / 2)))
            best = None
            for L in (max(2, max_length // 4), max_length // 2, max_length):
                pts = [(float(sx), float(sy))]
                px, py, dxp, dyp = float(sx), float(sy), 0.0, 0.0
                for i in range(1, L):
                    ix, iy = int(px), int(py)
                    dx, dy = float(ux[iy, ix]), float(uy[iy, ix])
                    if dx * dxp + dy * dyp < 0:
                        dx, dy = -dx, -dy
                    if i > 1:
                        dx, dy = curvature * dx + (1 - curvature) * dxp, curvature * dy + (1 - curvature) * dyp
                        nn = math.hypot(dx, dy) + 1e-6
                        dx, dy = dx / nn, dy / nn
                    px, py = px + R * 0.8 * dx, py + R * 0.8 * dy
                    if not (0 <= px < w and 0 <= py < h):
                        break
                    pts.append((px, py))
                    dxp, dyp = dx, dy
                P = np.array(pts, np.float32)
                x0 = int(max(0, P[:, 0].min() - r_px - 2)); x1 = int(min(w, P[:, 0].max() + r_px + 3))
                y0 = int(max(0, P[:, 1].min() - r_px - 2)); y1 = int(min(h, P[:, 1].max() + r_px + 3))
                mask = np.zeros((y1 - y0, x1 - x0), np.float32)
                Q = np.round((P - [x0, y0]) * 4).astype(np.int32)
                if len(Q) == 1:
                    Q = np.vstack([Q, Q + 1])
                cv2.polylines(mask, [Q], False, 1.0, thickness=2 * r_px, lineType=cv2.LINE_AA, shift=2)
                msum = mask.sum()
                if msum < 1:
                    continue
                tgt = target[y0:y1, x0:x1]
                col = (tgt * mask[..., None]).sum((0, 1)) / msum  # colore medio del modello sotto la pennellata
                cur = canvas[y0:y1, x0:x1]
                new = cur * (1 - mask[..., None]) + col * mask[..., None]
                gain = (np.abs(cur - tgt).sum(-1) - np.abs(new - tgt).sum(-1)).sum()
                if best is None or gain > best[0]:
                    best = (gain, new, (y0, y1, x0, x1), Q, col)
            if best is None or best[0] <= 0:
                continue
            gain, new, (y0, y1, x0, x1), Q, col = best
            canvas[y0:y1, x0:x1] = new
            accepted += 1
            if impasto > 0:
                hreg = height[y0:y1, x0:x1]
                base = 0.45 + 0.1 * rng.random()
                cv2.polylines(hreg, [Q], False, base, thickness=2 * r_px, lineType=cv2.LINE_8, shift=2)
    return accepted


def relax_strokes(canvas, base, strokes, target, imp, n, rng, cell: int = 48):
    """Rilassamento (Hertzmann 2001, semplificato): le pennellate già stese sono parametri; per ognuna si
    provano un nuovo colore (media del modello sotto la parte visibile) e un piccolo spostamento, ricomponendo
    solo la zona toccata con tutte le pennellate che la attraversano, nel loro ordine. Si tiene la variante
    solo se l'errore della zona scende. Restituisce quante pennellate sono cambiate."""
    h, w = canvas.shape[:2]
    gw, gh = (w + cell - 1) // cell, (h + cell - 1) // cell
    grid = [[] for _ in range(gw * gh)]
    boxes = []
    for i, (P, col, r) in enumerate(strokes):
        q = P / 4.0
        x0 = max(0, int(q[:, 0].min() - r - 2)); x1 = min(w, int(q[:, 0].max() + r + 3))
        y0 = max(0, int(q[:, 1].min() - r - 2)); y1 = min(h, int(q[:, 1].max() + r + 3))
        boxes.append((x0, y0, x1, y1))
        for gy in range(y0 // cell, min(gh, (y1 - 1) // cell + 1)):
            for gx in range(x0 // cell, min(gw, (x1 - 1) // cell + 1)):
                grid[gy * gw + gx].append(i)
    wimp = imp[..., None]

    def recompose(x0, y0, x1, y1, override=None):
        reg = base[y0:y1, x0:x1].copy()
        ids = set()
        for gy in range(y0 // cell, min(gh, (y1 - 1) // cell + 1)):
            for gx in range(x0 // cell, min(gw, (x1 - 1) // cell + 1)):
                ids.update(grid[gy * gw + gx])
        off = np.array([x0 * 4, y0 * 4], np.int32)
        for j in sorted(ids):
            bx0, by0, bx1, by1 = boxes[j]
            if bx1 <= x0 or bx0 >= x1 or by1 <= y0 or by0 >= y1:
                continue
            P, col, r = override if (override is not None and override[0] == j) and False else strokes[j]
            if override is not None and override[0] == j:
                P, col = override[1], override[2]
            cv2.polylines(reg, [P - off], False, tuple(float(c) for c in col), thickness=2 * r,
                          lineType=cv2.LINE_AA, shift=2)
        return reg

    changed = 0
    order = rng.permutation(len(strokes))[:n]
    for i in order:
        P, col, r = strokes[i]
        x0, y0, x1, y1 = boxes[i]
        pad = r + 2
        X0, Y0, X1, Y1 = max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)
        tgt = target[Y0:Y1, X0:X1]
        cur = canvas[Y0:Y1, X0:X1]
        wi = wimp[Y0:Y1, X0:X1]
        e_cur = float((np.abs(cur - tgt) * wi).sum())
        # parte visibile della pennellata: dove ricomporla senza di lei cambierebbe il risultato
        mask = np.zeros((Y1 - Y0, X1 - X0), np.float32)
        cv2.polylines(mask, [P - np.array([X0 * 4, Y0 * 4], np.int32)], False, 1.0, thickness=2 * r,
                      lineType=cv2.LINE_AA, shift=2)
        if mask.sum() < 1:
            continue
        mcol = (tgt * mask[..., None]).sum((0, 1)) / mask.sum()
        best = None
        cands = [(P, mcol), (P, 0.5 * col + 0.5 * mcol)]
        sh = (rng.normal(0, max(1.0, r * 0.5), 2) * 4).astype(np.int32)
        cands.append((P + sh, mcol))
        for Pn, cn in cands:
            reg = recompose(X0, Y0, X1, Y1, override=(i, Pn, cn))
            e = float((np.abs(reg - tgt) * wi).sum())
            if e < e_cur - 1e-6 and (best is None or e < best[0]):
                best = (e, Pn, cn, reg)
        if best is not None:
            _, Pn, cn, reg = best
            strokes[i] = [Pn, cn.astype(np.float32), r]
            q = Pn / 4.0
            boxes[i] = (max(0, int(q[:, 0].min() - r - 2)), max(0, int(q[:, 1].min() - r - 2)),
                        min(w, int(q[:, 0].max() + r + 3)), min(h, int(q[:, 1].max() + r + 3)))
            nb = boxes[i]
            for gy in range(nb[1] // cell, min(gh, (nb[3] - 1) // cell + 1)):
                for gx in range(nb[0] // cell, min(gw, (nb[2] - 1) // cell + 1)):
                    lst = grid[gy * gw + gx]
                    if i not in lst:
                        lst.append(i)
                        lst.sort()
            canvas[Y0:Y1, X0:X1] = reg
            changed += 1
    return changed
