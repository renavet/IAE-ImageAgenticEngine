"""Figure umane senza pixel inventati: il manichino da artista.

Come i pittori neoclassici (che lavoravano da manichini, gessi e statue), l'engine costruisce un manichino 3D
fatto di sfere ed ellissoidi lungo uno scheletro in posa, lo illumina con la luce della scena e lo rende in
marmo, legno, argilla, bronzo o "dipinto" (pelle, capelli, veste con pieghe vere). Le proporzioni sono quelle
canoniche (circa 7,5 teste), le pose sono pronte (in piedi, contrapposto, indica, braccia alzate, seduto,
cammina) oppure prese da una foto con il rilevatore di posa. Il manichino è anche la base per:
  - figure da riferimenti di pubblico dominio (statue, dipinti pre-1929) deformati sulla sua posa
  - una rifinitura generativa opzionale, che parte da lui ed è dichiarata.
Proiezione ortografica: x a destra, y in alto, z verso chi guarda; unità = altezza della figura.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .light import light_vector

# ---------------------------------------------------------------- scheletro

BASE = {  # persona di fronte: la sua sinistra (sx) sta a destra nell'immagine (+x)
    "testa": (0, 0.935, 0), "collo": (0, 0.855, -0.005), "collo_base": (0, 0.825, -0.01),
    "spalla_sx": (0.112, 0.812, -0.01), "spalla_dx": (-0.112, 0.812, -0.01),
    "gomito_sx": (0.135, 0.632, -0.02), "gomito_dx": (-0.135, 0.632, -0.02),
    "polso_sx": (0.142, 0.478, 0.01), "polso_dx": (-0.142, 0.478, 0.01),
    "mano_sx": (0.142, 0.405, 0.015), "mano_dx": (-0.142, 0.405, 0.015),
    "petto": (0, 0.745, 0.01), "vita": (0, 0.625, 0), "bacino": (0, 0.535, 0),
    "anca_sx": (0.058, 0.52, 0), "anca_dx": (-0.058, 0.52, 0),
    "ginocchio_sx": (0.06, 0.285, 0.012), "ginocchio_dx": (-0.06, 0.285, 0.012),
    "caviglia_sx": (0.062, 0.045, -0.01), "caviglia_dx": (-0.062, 0.045, -0.01),
    "punta_sx": (0.075, 0.012, 0.085), "punta_dx": (-0.075, 0.012, 0.085),
}


def _with(**chg):
    j = {k: np.array(v, np.float32) for k, v in BASE.items()}
    for k, v in chg.items():
        j[k] = np.array(v, np.float32)
    return j


POSES = {
    "in_piedi": lambda: _with(),
    "contrapposto": lambda: _with(  # peso sulla gamba destra: bacino inclinato, spalle al contrario
        anca_dx=(-0.056, 0.532, 0), anca_sx=(0.06, 0.508, 0), bacino=(0.004, 0.53, 0),
        ginocchio_sx=(0.045, 0.28, 0.06), caviglia_sx=(0.075, 0.05, 0.03), punta_sx=(0.1, 0.012, 0.11),
        ginocchio_dx=(-0.05, 0.29, 0.0), caviglia_dx=(-0.04, 0.045, -0.01), punta_dx=(-0.05, 0.012, 0.085),
        spalla_dx=(-0.11, 0.803, -0.01), spalla_sx=(0.113, 0.82, -0.01),
        gomito_sx=(0.17, 0.66, 0.03), polso_sx=(0.12, 0.56, 0.12), mano_sx=(0.08, 0.53, 0.14),
        testa=(-0.012, 0.935, 0.005)),
    "indica": lambda: _with(  # braccio destro teso in avanti a indicare
        gomito_dx=(-0.24, 0.84, 0.08), polso_dx=(-0.37, 0.88, 0.16), mano_dx=(-0.43, 0.9, 0.19),
        testa=(-0.01, 0.935, 0.01)),
    "braccia_alzate": lambda: _with(
        gomito_sx=(0.2, 0.97, 0), polso_sx=(0.24, 1.12, 0.02), mano_sx=(0.25, 1.19, 0.02),
        gomito_dx=(-0.2, 0.97, 0), polso_dx=(-0.24, 1.12, 0.02), mano_dx=(-0.25, 1.19, 0.02)),
    "seduto": lambda: _with(
        bacino=(0, 0.36, -0.05), vita=(0, 0.46, -0.04), petto=(0, 0.58, -0.02), collo_base=(0, 0.66, -0.02),
        collo=(0, 0.69, -0.01), testa=(0, 0.77, 0), spalla_sx=(0.112, 0.647, -0.02), spalla_dx=(-0.112, 0.647, -0.02),
        gomito_sx=(0.14, 0.47, 0.02), gomito_dx=(-0.14, 0.47, 0.02), polso_sx=(0.11, 0.37, 0.16),
        polso_dx=(-0.11, 0.37, 0.16), mano_sx=(0.1, 0.36, 0.22), mano_dx=(-0.1, 0.36, 0.22),
        anca_sx=(0.058, 0.35, -0.04), anca_dx=(-0.058, 0.35, -0.04), ginocchio_sx=(0.07, 0.33, 0.2),
        ginocchio_dx=(-0.07, 0.33, 0.2), caviglia_sx=(0.07, 0.06, 0.2), caviglia_dx=(-0.07, 0.06, 0.2),
        punta_sx=(0.08, 0.012, 0.29), punta_dx=(-0.08, 0.012, 0.29)),
    "cammina": lambda: _with(
        ginocchio_sx=(0.06, 0.29, 0.1), caviglia_sx=(0.06, 0.06, 0.16), punta_sx=(0.07, 0.015, 0.25),
        ginocchio_dx=(-0.06, 0.285, -0.03), caviglia_dx=(-0.06, 0.08, -0.14), punta_dx=(-0.065, 0.012, -0.07),
        gomito_sx=(0.13, 0.64, -0.08), polso_sx=(0.135, 0.49, -0.12), mano_sx=(0.135, 0.42, -0.13),
        gomito_dx=(-0.13, 0.64, 0.07), polso_dx=(-0.135, 0.49, 0.12), mano_dx=(-0.135, 0.42, 0.14)),
}


def pose_from_keypoints(kp: dict) -> dict:
    """Scheletro dalla posa rilevata in una foto (BlazePose, coordinate immagine). Profondità a zero: la posa
    si vede come nella foto (vista frontale)."""
    P = {k: np.array(v[:2], np.float32) for k, v in kp.items()}
    need = ["spalla_sx", "spalla_dx", "anca_sx", "anca_dx", "caviglia_sx", "caviglia_dx"]
    if any(k not in P for k in need):
        raise ValueError("posa incompleta: servono spalle, anche e caviglie visibili")
    sh = (P["spalla_sx"] + P["spalla_dx"]) / 2
    hp = (P["anca_sx"] + P["anca_dx"]) / 2
    feet_y = max(P["caviglia_sx"][1], P["caviglia_dx"][1]) + 0.045 * np.linalg.norm(sh - hp) / 0.28
    head = P.get("naso", sh + (sh - hp) * 0.45)
    top = head[1] - 0.6 * np.linalg.norm(sh - hp) * 0.45
    H = feet_y - top
    cx = (P["caviglia_sx"][0] + P["caviglia_dx"][0]) / 2

    def J(p, z=0.0):  # immagine -> unità del manichino
        return np.array([(p[0] - cx) / H, (feet_y - p[1]) / H, z], np.float32)

    j = {k: J(P[k]) for k in ("spalla_sx", "spalla_dx", "gomito_sx", "gomito_dx", "polso_sx", "polso_dx",
                              "anca_sx", "anca_dx", "ginocchio_sx", "ginocchio_dx", "caviglia_sx", "caviglia_dx")
         if k in P}
    for s in ("sx", "dx"):
        w, e = j.get(f"polso_{s}"), j.get(f"gomito_{s}")
        if w is not None and e is not None:
            j[f"mano_{s}"] = w + (w - e) * 0.42
        tip = P.get(f"punta_{s}")
        j[f"punta_{s}"] = J(tip, 0.08) if tip is not None else j[f"caviglia_{s}"] + np.float32([0.01, -0.03, 0.08])
    S, Hh = (j["spalla_sx"] + j["spalla_dx"]) / 2, (j["anca_sx"] + j["anca_dx"]) / 2
    j["bacino"] = Hh + (S - Hh) * 0.05
    j["vita"] = Hh + (S - Hh) * 0.32
    j["petto"] = Hh + (S - Hh) * 0.74
    j["collo_base"] = S + np.float32([0, 0.013, 0])
    j["collo"] = S + np.float32([0, 0.045, 0])
    j["testa"] = J(head) + np.float32([0, 0.015, -0.01])
    for k, v in BASE.items():
        j.setdefault(k, np.array(v, np.float32))
    return j


def rotate(j: dict, yaw: float) -> dict:
    """Ruota la figura attorno all'asse verticale (0 = di fronte, 90 = di profilo verso destra)."""
    a = math.radians(yaw)
    c, s = math.cos(a), math.sin(a)
    out = {}
    for k, (x, y, z) in j.items():
        out[k] = np.array([x * c + z * s, y, -x * s + z * c], np.float32)
    return out


def tilt(j: dict, angle: float) -> dict:
    """Ruota la figura nel piano del quadro attorno ai piedi (90 = distesa con la testa a sinistra,
    -90 = testa a destra; piccoli angoli = figura che si sbilancia)."""
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    return {k: np.array([x * c - y * s, x * s + y * c, z], np.float32) for k, (x, y, z) in j.items()}


# ---------------------------------------------------------------- corpo: ossa come sfere in sequenza

#             da, a, raggio iniziale, raggio finale, profondità relativa, gruppo
BONES = [
    ("collo_base", "collo", 0.032, 0.028, 1.0, "pelle"),
    ("spalla_dx", "spalla_sx", 0.046, 0.046, 0.85, "busto"),
    ("petto", "vita", 0.098, 0.082, 0.62, "busto"),
    ("vita", "bacino", 0.082, 0.092, 0.66, "busto"),
    ("anca_dx", "anca_sx", 0.07, 0.07, 0.8, "busto"),
    ("spalla_sx", "gomito_sx", 0.04, 0.031, 1.0, "braccio"), ("spalla_dx", "gomito_dx", 0.04, 0.031, 1.0, "braccio"),
    ("gomito_sx", "polso_sx", 0.031, 0.022, 1.0, "avambraccio"), ("gomito_dx", "polso_dx", 0.031, 0.022, 1.0, "avambraccio"),
    ("polso_sx", "mano_sx", 0.022, 0.017, 0.6, "pelle"), ("polso_dx", "mano_dx", 0.022, 0.017, 0.6, "pelle"),
    ("anca_sx", "ginocchio_sx", 0.064, 0.044, 1.0, "gamba"), ("anca_dx", "ginocchio_dx", 0.064, 0.044, 1.0, "gamba"),
    ("ginocchio_sx", "caviglia_sx", 0.043, 0.027, 1.0, "gamba"),
    ("ginocchio_dx", "caviglia_dx", 0.043, 0.027, 1.0, "gamba"),
    ("caviglia_sx", "punta_sx", 0.027, 0.022, 0.7, "piede"), ("caviglia_dx", "punta_dx", 0.027, 0.022, 0.7, "piede"),
]

MATERIALS = {
    "marmo": {"base": "#ECE6DA", "ambient": 0.5, "spec": 0.08, "warm": 0.04},
    "legno": {"base": "#C9A06B", "ambient": 0.35, "spec": 0.12, "warm": 0.0},
    "argilla": {"base": "#B8724D", "ambient": 0.32, "spec": 0.03, "warm": 0.0},
    "bronzo": {"base": "#7A5530", "ambient": 0.25, "spec": 0.45, "warm": 0.0},
    "dipinto": {"base": "#D8A47F", "ambient": 0.42, "spec": 0.05, "warm": 0.03},
}


def _hex(c):
    c = c.lstrip("#")
    return np.array([int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)], np.float32)


class _Buf:
    def __init__(self, w, h):
        self.z = np.full((h, w), -1e9, np.float32)
        self.n = np.zeros((h, w, 3), np.float32)
        self.col = np.zeros((h, w, 3), np.float32)
        self.h, self.w = h, w

    def sphere(self, cx, cy, cz, r, sz, color):
        x0, x1 = int(max(0, cx - r - 1)), int(min(self.w, cx + r + 2))
        y0, y1 = int(max(0, cy - r - 1)), int(min(self.h, cy + r + 2))
        if x0 >= x1 or y0 >= y1:
            return
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        dx, dy = xx - cx, yy - cy
        d2 = dx * dx + dy * dy
        inside = d2 < r * r
        hh = np.sqrt(np.maximum(r * r - d2, 0))
        z = cz + sz * hh
        zb = self.z[y0:y1, x0:x1]
        win = inside & (z > zb)
        if not win.any():
            return
        n = np.dstack([dx, dy, hh / max(sz, 1e-3)])
        n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
        zb[win] = z[win]
        self.n[y0:y1, x0:x1][win] = n[win]
        self.col[y0:y1, x0:x1][win] = color

    def capsule(self, a, b, r0, r1, sz, color):
        L = float(np.linalg.norm(b[:2] - a[:2]))
        n = max(2, int(L / (min(r0, r1) * 0.1)) + 1)
        for t in np.linspace(0, 1, n):
            p = a + (b - a) * t
            self.sphere(p[0], p[1], p[2], r0 + (r1 - r0) * t, sz, color)


def render(joints: dict, height_px: float, material: str = "marmo", light=None, skin: str | None = None,
           hair: str | None = "#3B2A1E", robe: dict | None = None, supersample: int | None = None,
           depth_out: dict | None = None):
    """Restituisce (RGBA uint8, punti 2D delle articolazioni nell'immagine resa, (ox, oy) = posizione dei piedi
    nell'immagine)."""
    if material not in MATERIALS:
        raise ValueError(f"materiale sconosciuto '{material}'. Disponibili: {sorted(MATERIALS)}")
    mat = MATERIALS[material]
    if supersample is None:  # figure grandi (ritratti a mezza figura): basta la risoluzione piena
        supersample = 2 if height_px <= 1200 else 1
    s = height_px * supersample
    pts = np.array(list(joints.values()))
    xmin, xmax = pts[:, 0].min() - 0.25, pts[:, 0].max() + 0.25
    ymin, ymax = min(0.0, pts[:, 1].min()) - 0.03, pts[:, 1].max() + 0.1
    W, H = int((xmax - xmin) * s) + 4, int((ymax - ymin) * s) + 4
    ox, oy = -xmin * s + 2, ymax * s + 2  # posizione dei piedi (origine) nell'immagine

    def P(k):
        x, y, z = joints[k]
        return np.array([ox + x * s, oy - y * s, z * s], np.float32)

    buf = _Buf(W, H)
    base = _hex(skin or mat["base"]) if material == "dipinto" else _hex(mat["base"])
    robe_col = _hex(robe.get("color", "#EDE4D3")) if robe else None
    # ordine: tronco e gambe, poi la veste (che li copre sempre), poi braccia, mani e testa con il test di
    # profondità (una mano davanti alla veste resta davanti)
    under = [b for b in BONES if b[5] in ("busto", "gamba", "piede")]
    over = [b for b in BONES if b[5] not in ("busto", "gamba", "piede")]
    long_robe = bool(robe) and robe.get("length", "lunga") == "lunga"
    for a, b, r0, r1, sz, grp in under:
        covered = robe and (grp == "busto" or (long_robe and grp in ("gamba", "piede")))
        buf.capsule(P(a), P(b), r0 * s, r1 * s, sz, robe_col if covered else base)
    if robe:
        _robe(buf, P, s, robe, robe_col)
    sleeve = _hex(robe["sleeves"]) if robe and robe.get("sleeves") else None
    for a, b, r0, r1, sz, grp in over:
        col = sleeve if sleeve is not None and grp in ("braccio", "avambraccio") else base
        k = 1.1 if sleeve is not None and grp in ("braccio", "avambraccio") else 1.0  # le maniche sono larghe
        buf.capsule(P(a), P(b), r0 * s * k, r1 * s * k, sz, col)
    # testa: cranio + viso un po' avanti; capelli (solo dipinto) come calotta dietro e sopra
    hc = P("testa")
    buf.sphere(hc[0], hc[1], hc[2], 0.06 * s, 1.0, base)
    buf.sphere(hc[0], hc[1] + 0.02 * s, hc[2] + 0.018 * s, 0.045 * s, 1.0, base)
    if material == "dipinto" and hair:
        buf.sphere(hc[0], hc[1] - 0.012 * s, hc[2] - 0.012 * s, 0.063 * s, 1.0, _hex(hair))
    # normali un po' smussate: niente gradini tra le sfere
    m = (buf.z > -1e8).astype(np.float32)
    nb = cv2.GaussianBlur(buf.n * m[..., None], (0, 0), 0.006 * s)
    wb = cv2.GaussianBlur(m, (0, 0), 0.006 * s)[..., None]
    nn = nb / np.maximum(wb, 1e-3)
    buf.n = nn / (np.linalg.norm(nn, axis=-1, keepdims=True) + 1e-6)
    alpha = (buf.z > -1e8).astype(np.float32)
    # luce: lambert con la luce della scena + ambiente + occlusione dai salti di profondità
    L = light_vector(light) if light is not None else np.array([-0.5, -0.5, 0.7], np.float32)
    lam = np.clip(buf.n @ L, 0, 1)
    zf = np.where(alpha > 0, buf.z, np.nan)
    zfill = np.where(alpha > 0, buf.z, np.nanmin(zf) if np.isfinite(np.nanmin(zf)) else 0)
    occl = np.clip((cv2.GaussianBlur(zfill, (0, 0), 0.04 * s) - zfill) / (0.03 * s), 0, 1)
    shade = mat["ambient"] + (1 - mat["ambient"]) * lam
    shade *= 1 - 0.45 * occl
    rim = 0.85 + 0.15 * buf.n[..., 2]  # bordi un po' più scuri: si legge il volume
    rgb = buf.col * (shade * rim)[..., None]
    if mat["spec"] > 0:
        hv = L + np.array([0, 0, 1], np.float32)
        hv /= np.linalg.norm(hv)
        spec = np.clip(buf.n @ hv, 0, 1) ** 30 * mat["spec"]
        rgb += spec[..., None]
    if mat["warm"]:  # marmo: le ombre prendono un po' di calore (luce che rimbalza)
        rgb[..., 0] += mat["warm"] * (1 - lam) * alpha
    rgb = np.clip(rgb, 0, 1)
    out = np.dstack([rgb, alpha])
    if supersample > 1:
        out = cv2.resize(out, (W // supersample, H // supersample), interpolation=cv2.INTER_AREA)
    rgba = (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
    if depth_out is not None:  # profondità (vicino = chiaro, sfondo nero): guida ControlNet nella rifinitura
        zmin, zmax = np.nanmin(zf), np.nanmax(zf)
        # equalizzata dentro la sagoma: le mappe dei ControlNet "depth" hanno forte contrasto interno
        zr = np.where(alpha > 0, (buf.z - zmin) / max(zmax - zmin, 1e-6), 0)
        q = np.sort(zr[alpha > 0])
        zr = np.searchsorted(q, zr) / max(len(q), 1)
        dep = np.where(alpha > 0, 0.3 + 0.7 * zr, 0).astype(np.float32)
        if supersample > 1:
            dep = cv2.resize(dep, (W // supersample, H // supersample), interpolation=cv2.INTER_AREA)
        depth_out["depth"] = (np.clip(dep, 0, 1) * 255 + 0.5).astype(np.uint8)
    kp2d = {k: ((ox + v[0] * s) / supersample, (oy - v[1] * s) / supersample) for k, v in joints.items()}
    return rgba, kp2d, (ox / supersample, oy / supersample)


def _robe(buf: _Buf, P, s, robe: dict, color):
    """Veste lunga (chitone) o corta: superficie di rotazione dalla vita all'orlo, con pieghe verticali vere
    (spostamento lungo la normale), più ampie verso il basso; l'orlo ondeggia con le pieghe."""
    top = P("vita").copy()  # dalla cintura in giù (il busto ha già il colore della veste)
    length = robe.get("length", "lunga")
    end_l = P("caviglia_sx") if length == "lunga" else P("ginocchio_sx")
    end_r = P("caviglia_dx") if length == "lunga" else P("ginocchio_dx")
    bottom = (end_l + end_r) / 2
    bottom[1] += 0.01 * s if length == "lunga" else -0.04 * s
    folds = int(robe.get("folds", 13))
    full = float(robe.get("fullness", 1.0))
    r_top = 0.088 * s
    r_bot = max(0.12 * s * full, abs(end_l[0] - end_r[0]) / 2 + 0.06 * s)
    y0, y1 = int(top[1]), int(bottom[1])
    rng = np.random.default_rng(int(robe.get("seed", 3)))
    phase0 = rng.uniform(0, 2 * np.pi)
    for y in range(max(0, y0), min(buf.h, y1 + int(0.03 * s))):
        t = np.clip((y - y0) / max(1, y1 - y0), 0, 1)
        cx = top[0] + (bottom[0] - top[0]) * t
        cz = top[2] + (bottom[2] - top[2]) * t
        R = r_top + (r_bot - r_top) * (t ** 0.8)
        amp = 0.02 + 0.07 * t  # pieghe che si aprono verso l'orlo
        x0, x1 = int(cx - R * (1 + amp)) - 1, int(cx + R * (1 + amp)) + 2
        xs = np.arange(max(0, x0), min(buf.w, x1), dtype=np.float32)
        u = np.clip((xs - cx) / R, -1, 1)
        th = np.arccos(u)
        ph = phase0 + 0.6 * np.sin(t * 3.1 + phase0)
        disp = amp * np.sin(folds * th + ph)
        rr = R * (1 + disp)
        inside = np.abs(xs - cx) <= rr
        # orlo ondulato
        hem = y1 + 0.012 * s * np.sin(folds * th + ph)
        inside &= (y <= hem)
        z = cz + np.sqrt(np.maximum(rr * rr - (xs - cx) ** 2, 0)) * 0.75
        zrow = buf.z[y, xs.astype(int)]
        win = inside  # la veste copre tronco e gambe anche dove un ginocchio sporge
        z = np.maximum(z, zrow + 1)
        if not win.any():
            continue
        xi = xs[win].astype(int)
        buf.z[y, xi] = z[win]
        buf.col[y, xi] = color
        # normale: dalla superficie cilindrica perturbata (derivata della piega rispetto a theta)
        dth = folds * amp * np.cos(folds * th[win] + ph)
        nx = np.cos(th[win]) - dth * np.sin(th[win]) * 0.9
        nz = np.sin(th[win]) + dth * np.cos(th[win]) * 0.9
        ny = np.full_like(nx, -0.12 - 0.2 * t)  # la veste si allarga: guarda un po' in basso
        n = np.stack([nx, ny, nz], 1)
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-6
        buf.n[y, xi] = n
