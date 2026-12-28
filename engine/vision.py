"""Visione: scontorno (rembg), volti (YuNet) e `inspect` per l'agente.

Nulla qui genera pixel: la segmentazione sceglie quali pixel tenere.
I modelli si caricano solo quando servono e si rilasciano subito (RAM limitata).
"""
from __future__ import annotations

import gc
import hashlib
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import render as R
from .model import ImageLayer, PathLayer, ShapeLayer, TextLayer
from . import models as _models
from .project import PACKAGE_ROOT, Project

DEFAULT_SEG_MODEL = os.environ.get("IAE_SEG_MODEL", "isnet-general-use")


# ---------------------------------------------------------------- scontorno


def segment_subject(project: Project, src_rel: str, model: str | None = None) -> str:
    """Calcola (o riusa) la maschera del soggetto principale. Restituisce il percorso relativo."""
    model = model or DEFAULT_SEG_MODEL
    src = project.resolve(src_rel)
    digest = hashlib.sha1(src.read_bytes()).hexdigest()[:10]
    rel = f"assets/mask_{Path(src_rel).stem}_{model}_{digest}.png"
    out = project.path / rel
    if out.exists():
        return rel
    try:
        from rembg import new_session, remove  # import lento: solo quando serve
    except ImportError as e:
        raise RuntimeError("lo scontorno richiede rembg: pip install 'image-agentic-engine[cutout]'") from e
    session = new_session(model)
    try:
        im = Image.open(src)
        from PIL import ImageOps
        im = ImageOps.exif_transpose(im).convert("RGB")
        mask = remove(im, session=session, only_mask=True, post_process_mask=True)
        _drop_specks(np.asarray(mask.convert("L"))).save(out)
    finally:
        del session
        gc.collect()
    return rel


def _drop_specks(m: np.ndarray, min_frac: float = 0.01) -> Image.Image:
    """Toglie le isole della maschera molto più piccole del soggetto principale
    (coriandoli, pezzi di sfondo) che con il contorno bianco si vedrebbero."""
    n, labels, stats, _ = cv2.connectedComponentsWithStats((m > 127).astype(np.uint8), 8)
    if n <= 2:
        return Image.fromarray(m)
    areas = stats[1:, cv2.CC_STAT_AREA]
    keep = np.zeros(n, bool)
    keep[1:] = areas >= areas.max() * min_frac
    out = np.where(keep[labels] | (m <= 127) & (cv2.dilate(keep[labels].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0), m, 0)
    return Image.fromarray(out.astype(np.uint8))


# ---------------------------------------------------------------- volti

_face_cache: dict[tuple, list] = {}


def detect_faces(path: Path, min_score: float = 0.7) -> list[dict]:
    """Volti nell'immagine sorgente: [{box:[x0,y0,x1,y1], score}] in pixel della sorgente."""
    key = (str(path), path.stat().st_mtime_ns)
    if key in _face_cache:
        return _face_cache[key]
    rgba = R.load_rgba(path)
    bgr = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    # YuNet lavora meglio su immagini non enormi
    s = min(1.0, 1280 / max(w, h))
    small = cv2.resize(bgr, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else bgr
    det = cv2.FaceDetectorYN.create(str(_models.path("face_yunet")), "", (small.shape[1], small.shape[0]), min_score, 0.3, 50)
    _, faces = det.detect(small)
    out = []
    if faces is not None:
        for f in faces:
            x, y, fw, fh = (f[:4] / s).tolist()
            out.append({"box": [round(x), round(y), round(x + fw), round(y + fh)], "score": round(float(f[14]), 3)})
    _face_cache[key] = out
    return out


def _map_box(layer, box, content_wh) -> list[float]:
    """Box in coordinate sorgente -> bbox asse-allineata nel canvas."""
    M = R.layer_matrix(layer.transform, content_wh[0], content_wh[1])
    x0, y0, x1, y1 = box
    if isinstance(layer, ImageLayer) and layer.crop:
        cx, cy = layer.crop[0], layer.crop[1]
        x0, x1, y0, y1 = x0 - cx, x1 - cx, y0 - cy, y1 - cy
    pts = np.array([[x0, y0, 1], [x1, y0, 1], [x0, y1, 1], [x1, y1, 1]], np.float64) @ M.T
    return [round(float(pts[:, 0].min()), 1), round(float(pts[:, 1].min()), 1),
            round(float(pts[:, 0].max()), 1), round(float(pts[:, 1].max()), 1)]


# ---------------------------------------------------------------- inspect


def _lum(rgb) -> float:
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb[:3]
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def _area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _inter(a, b):
    return _area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


def snapshot_ids(doc) -> set[str]:
    """Testi di cui serve l'immagine sottostante (per misurarne il contrasto)."""
    from .model import TextLayer as _TL
    return {l.id for l in doc.layers if isinstance(l, _TL) and not l.box
            and not any(e.type == "stroke" and e.width >= 3 for e in l.effects)}


def inspect(project: Project, thumb_width: int | None = None) -> dict:
    """Stato del documento in numeri, pensato per l'agente.

    - layers: bbox (box = contenuto trasformato, visible_box = pixel visibili con effetti)
    - faces: volti in coordinate canvas
    - free_regions: celle di una griglia 3x3 senza testo/soggetti/volti (buone per il testo)
    - warnings: problemi concreti (testo tagliato, sopra un volto, illeggibile da piccolo, poco contrasto)
    """
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    from . import profiles as PR
    prof = PR.get(doc.canvas.profile or PR.guess(W, H))
    if thumb_width is None:  # larghezza a cui il pubblico vede il lavoro, dal profilo
        thumb_width = prof["view_width"] if prof else 390
    min_cap = (prof or {}).get("min_cap_px", PR.MIN_CAP_DEFAULT)
    from .model import TextLayer as _TL
    need_below = snapshot_ids(doc)
    with project.lock:  # un solo passaggio: le immagini "sotto ai testi" si fotografano durante il render
        res = (project.rendered(keep_alpha=True, snapshot_before=need_below) if doc is project.doc
               else R.render(doc, project.resolve, keep_alpha=True, snapshot_before=need_below))
    layers_out, faces, warnings = [], [], []
    occupancy = np.zeros((H, W), np.uint8)

    for layer in doc.layers:
        g = res.geoms.get(layer.id)
        info = {"id": layer.id, "type": layer.type, "name": layer.name, "visible": layer.visible}
        if layer.group:
            info["group"] = layer.group
        if layer.type == "group":
            info["members"] = [m.id for m in doc.members(layer.id, recursive=False)]
            vbs = [res.geoms[m.id].visible_box for m in doc.members(layer.id)
                   if m.id in res.geoms and res.geoms[m.id].visible_box]
            if vbs:  # ingombro del gruppo: serve alla GUI per selezionarlo e trascinarlo
                info["visible_box"] = [min(b[0] for b in vbs), min(b[1] for b in vbs),
                                       max(b[2] for b in vbs), max(b[3] for b in vbs)]
                info["box"] = info["visible_box"]
            if (layer.meta or {}).get("component"):
                info["component"] = True
            if (layer.meta or {}).get("instance_of"):
                info["instance_of"] = layer.meta["instance_of"]
            layers_out.append(info)
            continue
        if not doc.effective(layer)[0]:
            info["hidden_by_group"] = layer.visible
            layers_out.append(info)
            continue
        if g:
            info.update(box=g.box, visible_box=g.visible_box, content_size=list(g.content_size))
        if isinstance(layer, TextLayer):
            info.update(text=layer.text, size=layer.size, color=layer.color)
        if isinstance(layer, ImageLayer):
            info.update(src=layer.src, has_mask=bool(layer.mask))
        layers_out.append(info)
        if not g or not layer.visible:
            continue
        alpha = res.layer_alpha[layer.id]
        is_subject = isinstance(layer, ImageLayer) and layer.mask
        is_object = isinstance(layer, PathLayer) and bool(layer.effects)  # tracciato in primo piano (con ombra ecc.)
        if isinstance(layer, (TextLayer, ShapeLayer)) or is_subject or is_object:
            occupancy |= (alpha > 0.3)
        if isinstance(layer, ImageLayer) and layer.adjust.blur < 8:  # sfocato = volti irriconoscibili
            for f in detect_faces(project.resolve(layer.src)):
                cb = _map_box(layer, f["box"], g.content_size)
                if _area([max(0, cb[0]), max(0, cb[1]), min(W, cb[2]), min(H, cb[3])]) < 0.5 * _area(cb):
                    continue  # volto fuori canvas
                # se il livello ha maschera, il volto conta solo se è dentro la maschera
                cx, cy = int((cb[0] + cb[2]) / 2), int((cb[1] + cb[3]) / 2)
                if 0 <= cx < W and 0 <= cy < H and alpha[cy, cx] < 0.5:
                    continue
                # stesso volto visto da due livelli (sfondo + soggetto): vale quello più in alto
                faces = [o for o in faces if _inter(cb, o["box"]) <= 0.5 * _area(cb)]
                faces.append({"box": cb, "layer": layer.id, "score": f["score"]})

    # un volto coperto da un'immagine più in alto (es. sfondo dietro al soggetto) non conta
    order = {l.id: i for i, l in enumerate(doc.layers)}
    visible_faces = []
    for f in faces:
        cx, cy = int((f["box"][0] + f["box"][2]) / 2), int((f["box"][1] + f["box"][3]) / 2)
        cx, cy = min(max(cx, 0), W - 1), min(max(cy, 0), H - 1)
        hidden = any(isinstance(l, ImageLayer) and doc.effective(l)[0] and order[l.id] > order[f["layer"]]
                     and l.id in res.layer_alpha and res.layer_alpha[l.id][cy, cx] > 0.5
                     for l in doc.layers)
        if not hidden:
            visible_faces.append(f)
    faces = visible_faces
    for f in faces:
        x0, y0, x1, y1 = (int(max(0, v)) for v in f["box"])
        occupancy[y0:y1, x0:x1] = 1

    # ---- avvisi sul testo
    for layer in doc.layers:
        if not isinstance(layer, TextLayer) or not layer.visible or layer.id not in res.geoms:
            continue
        g = res.geoms[layer.id]
        b, vb0 = g.box, g.visible_box or [0, 0, 0, 0]
        touches = vb0[0] <= 0 or vb0[1] <= 0 or vb0[2] >= W or vb0[3] >= H
        if touches and (b[0] < 0 or b[1] < 0 or b[2] > W or b[3] > H):
            warnings.append({"layer": layer.id, "type": "text_cut",
                             "msg": f"il testo esce dal canvas (box {b}, canvas {W}x{H})"})
        cap_px = layer.size * layer.transform.scale * 0.72 * thumb_width / W
        if cap_px < min_cap:
            warnings.append({"layer": layer.id, "type": "text_small",
                             "msg": f"visto a {thumb_width}px di larghezza le lettere sono alte ~{cap_px:.1f}px: "
                                    f"poco leggibile, serve size >= {min_cap * W / (thumb_width * 0.72 * layer.transform.scale):.0f}"})
        vb = g.visible_box
        if vb:
            for f in faces:
                ov = _inter(vb, f["box"]) / max(1, _area(f["box"]))
                if ov > 0.15:
                    warnings.append({"layer": layer.id, "type": "text_over_face",
                                     "msg": f"il testo copre il {ov:.0%} del volto {f['box']}"})
        # contrasto: colore del testo contro ciò che sta subito attorno
        tc = R.parse_color(layer.color)
        stroke = next((e for e in layer.effects if e.type == "stroke" and e.width >= 3), None)
        if layer.box:
            cr = contrast_ratio(tc, R.parse_color(layer.box.color))
            against = f"riquadro {layer.box.color}"
        elif stroke:
            cr = contrast_ratio(tc, R.parse_color(stroke.color))
            against = f"contorno {stroke.color}"
        else:
            below = res.before.get(layer.id)
            if below is None:
                below = R.render(doc, project.resolve, stop_before=layer.id).image
            a = res.layer_alpha[layer.id] > 0.5
            ring = cv2.dilate(a.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
            sel = below[ring]
            if not len(sel):
                continue
            bg = sel[:, :3].mean(axis=0) / max(1e-6, float(sel[:, 3].mean()))
            cr = contrast_ratio(tc, bg)
            against = "sfondo sotto il testo"
        if cr < 3:
            warnings.append({"layer": layer.id, "type": "low_contrast",
                             "msg": f"contrasto {cr}:1 contro {against}; consigliato >= 3 (meglio >= 4.5) "
                                    f"o un contorno spesso"})

    # ---- zone libere (griglia 3x3)
    free = []
    names = [["alto-sinistra", "alto-centro", "alto-destra"],
             ["centro-sinistra", "centro", "centro-destra"],
             ["basso-sinistra", "basso-centro", "basso-destra"]]
    for r in range(3):
        for c in range(3):
            x0, x1 = c * W // 3, (c + 1) * W // 3
            y0, y1 = r * H // 3, (r + 1) * H // 3
            occ = float(occupancy[y0:y1, x0:x1].mean())
            if occ < 0.05:
                free.append({"region": names[r][c], "box": [x0, y0, x1, y1]})

    return {"canvas": [W, H], "layers": layers_out, "faces": faces,
            "free_regions": free, "warnings": warnings, "revision": project.revision}


# ---------------------------------------------------------------- posa del corpo (BlazePose, via OpenCV Zoo)

KEYPOINTS = ["naso", "occhio_sx_int", "occhio_sx", "occhio_sx_est", "occhio_dx_int", "occhio_dx", "occhio_dx_est",
             "orecchio_sx", "orecchio_dx", "bocca_sx", "bocca_dx", "spalla_sx", "spalla_dx", "gomito_sx", "gomito_dx",
             "polso_sx", "polso_dx", "mignolo_sx", "mignolo_dx", "indice_sx", "indice_dx", "pollice_sx", "pollice_dx",
             "anca_sx", "anca_dx", "ginocchio_sx", "ginocchio_dx", "caviglia_sx", "caviglia_dx", "tallone_sx",
             "tallone_dx", "punta_sx", "punta_dx"]
# sx/dx sono quelli DELLA PERSONA (la sua spalla sinistra sta a destra nell'immagine se è di fronte)
_pose_models = {}
_pose_cache: dict[tuple, list] = {}


def _pose_nets():
    if not _pose_models:
        from .third_party.mp_persondet import MPPersonDet
        from .third_party.mp_pose import MPPose
        _pose_models["det"] = MPPersonDet(str(_models.path("person_mediapipe")),
                                          scoreThreshold=0.4)
        _pose_models["pose"] = MPPose(str(_models.path("pose_mediapipe")))
    return _pose_models["det"], _pose_models["pose"]


def detect_poses(path: Path, max_people: int = 5) -> list[dict]:
    """Persone nella foto con 33 punti del corpo, in pixel della sorgente.
    Ogni punto: [x, y, visibilità 0..1]. Restituisce anche il riquadro e la confidenza."""
    key = (str(path), path.stat().st_mtime_ns, max_people)
    if key in _pose_cache:
        return _pose_cache[key]
    rgba = R.load_rgba(path)
    bgr = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2BGR)
    det, pose = _pose_nets()
    out = []
    for p in det.infer(bgr)[:max_people]:
        r = pose.infer(bgr, p)
        if r is None:
            continue
        bbox, lm, _, _, _, conf = r
        kp = {name: [round(float(lm[i, 0]), 1), round(float(lm[i, 1]), 1), round(float(lm[i, 3]), 2)]
              for i, name in enumerate(KEYPOINTS)}
        out.append({"keypoints": kp, "box": [round(float(v), 1) for v in bbox.ravel()], "confidence": round(float(conf), 3)})
    _pose_cache[key] = out
    return out


def poses_on_canvas(project: Project, layer_id: str) -> list[dict]:
    """Come detect_poses, ma con le coordinate anche nel canvas (tenendo conto di posizione e scala del livello)."""
    layer = project.doc.get(layer_id)
    if not isinstance(layer, ImageLayer):
        raise ValueError(f"'{layer_id}' non è un livello immagine")
    src = project.resolve(layer.src)
    h, w = R.load_rgba(src).shape[:2]
    cw, ch = (layer.crop[2], layer.crop[3]) if layer.crop else (w, h)
    M = R.layer_matrix(layer.transform, cw, ch)
    out = []
    for p in detect_poses(src):
        kp = {}
        for name, (x, y, v) in p["keypoints"].items():
            xx, yy = (x - layer.crop[0], y - layer.crop[1]) if layer.crop else (x, y)
            cx, cy = M @ np.array([xx, yy, 1.0])
            kp[name] = {"source": [x, y], "canvas": [round(float(cx), 1), round(float(cy), 1)], "visibility": v}
        out.append({"keypoints": kp, "confidence": p["confidence"]})
    return out
