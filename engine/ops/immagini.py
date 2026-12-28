"""Foto: import, scontorno, regolazioni, maschere, filtri, figure e generativo."""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Literal, Optional
import cv2
import numpy as np
from .. import render as R
from ..model import Adjust, BlendMode, ImageLayer, Transform
from ..project import Project

from .core import OpError, op
from .ritocco import retouch


@op
def import_image(project: Project, path: str, name: str = "",
                 fit: Literal["cover", "contain", "none"] = "cover",
                 x: Optional[float] = None, y: Optional[float] = None) -> dict:
    """Importa una foto come nuovo livello in cima. `path` può essere assoluto o già dentro assets/.

    fit=cover riempie il canvas (ritagliando), contain la fa stare tutta, none la lascia a 100%.
    """
    src = Path(path).expanduser()
    if not src.is_absolute():
        src = project.resolve(path)
    if not src.exists():
        raise FileNotFoundError(f"file non trovato: {path}")
    assets = project.path / "assets"
    if src.resolve().parent != assets.resolve():
        dst = assets / src.name
        if dst.exists():
            dst = assets / f"{src.stem}_{uuid.uuid4().hex[:6]}{src.suffix}"
        shutil.copy2(src, dst)
        src = dst
    rel = f"assets/{src.name}"
    h, w = R.load_rgba(src).shape[:2]
    W, H = project.doc.canvas.width, project.doc.canvas.height
    if fit == "cover":
        s = max(W / w, H / h) * 1.002  # un filo di margine: niente bordi semitrasparenti
    elif fit == "contain":
        s = min(W / w, H / h)
    else:
        s = 1.0
    tx = (W - w * s) / 2 if x is None else x
    ty = (H - h * s) / 2 if y is None else y
    lid = project.doc.new_id("img")
    project.doc.layers.append(ImageLayer(id=lid, name=name or src.stem, src=rel,
                                         transform=Transform(x=tx, y=ty, scale=s)))
    return {"layer_id": lid, "source_size": [w, h]}

@op
def cutout_subject(project: Project, layer_id: str,
                   mode: Literal["new_layer", "in_place"] = "new_layer",
                   model: str = "") -> dict:
    """Scontorna il soggetto principale di un livello immagine (segmentazione, nessun pixel generato).

    mode=new_layer (consigliato): crea sopra un livello "Soggetto" con la maschera e lascia
    l'originale come sfondo. mode=in_place: applica la maschera al livello stesso.
    """
    from .. import vision
    layer = project.doc.get(layer_id)
    if not isinstance(layer, ImageLayer):
        raise OpError(f"'{layer_id}' non è un livello immagine")
    mask_path = vision.segment_subject(project, layer.src, model or None)
    if mode == "in_place":
        layer.mask = mask_path
        return {"layer_id": layer_id, "mask": mask_path}
    data = layer.model_dump()
    new_id = project.doc.new_id("subject")
    data.update(id=new_id, name="Soggetto", mask=mask_path, effects=[], adjust=Adjust().model_dump())
    from pydantic import TypeAdapter
    from ..model import Layer
    project.doc.layers.insert(project.doc.index(layer_id) + 1, TypeAdapter(Layer).validate_python(data))
    return {"layer_id": new_id, "mask": mask_path}

@op
def mask_edit(project: Project, layer_id: str, polygon: list[tuple[float, float]],
              mode: Literal["erase", "restore"] = "erase", feather: float = 1.5, invert: bool = False) -> dict:
    """Gomma/pennello sulla maschera di un livello immagine: cancella (erase) o ripristina (restore)
    l'area del poligono, con coordinate in pixel del CANVAS. Utile per togliere pezzi di sfondo
    rimasti nello scontorno. invert=True agisce fuori dal poligono (es. tenere solo una manica).
    Non genera pixel: cambia solo quali pixel della foto si vedono."""
    import cv2
    import numpy as np
    from PIL import Image
    layer = project.doc.get(layer_id)
    if not isinstance(layer, ImageLayer):
        raise OpError(f"'{layer_id}' non è un livello immagine")
    if len(polygon) < 3:
        raise OpError("servono almeno 3 punti")
    src = R.load_rgba(project.resolve(layer.src))
    h, w = src.shape[:2]
    m = (R.load_gray(project.resolve(layer.mask)).copy() if layer.mask else np.full((h, w), 255, np.uint8))
    if m.shape != (h, w):
        m = cv2.resize(m, (w, h))
    cw, ch = (layer.crop[2], layer.crop[3]) if layer.crop else (w, h)
    Minv = cv2.invertAffineTransform(R.layer_matrix(layer.transform, cw, ch))
    pts = np.array([[x, y, 1] for x, y in polygon], np.float64) @ Minv.T
    if layer.crop:
        pts += [layer.crop[0], layer.crop[1]]
    shape = np.zeros((h, w), np.uint8)
    cv2.fillPoly(shape, [np.round(pts).astype(np.int32)], 255, lineType=cv2.LINE_AA)
    if invert:  # agisce su tutto ciò che sta FUORI dal poligono
        shape = 255 - shape
    if feather > 0:
        shape = cv2.GaussianBlur(shape, (0, 0), feather / max(layer.transform.scale, 1e-3))
    if mode == "erase":
        m = (m.astype(np.uint16) * (255 - shape) // 255).astype(np.uint8)
    else:
        m = np.maximum(m, shape)
    rel = f"assets/mask_{layer_id}_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(m).save(project.path / rel)
    layer.mask = rel  # la maschera precedente resta su disco: undo funziona
    return {"layer_id": layer_id, "mask": rel}

@op
def select_color(project: Project, layer_id: str, color: str, hue_tolerance: float = 20,
                 min_saturation: float = 0.25, min_value: float = 0.08,
                 fill_holes: bool = True, largest_only: bool = True, grow: float = 0, feather: float = 1.2,
                 mode: Literal["replace", "add", "subtract", "intersect"] = "replace",
                 apply_to: Optional[str] = None) -> dict:
    """Selezione per gamma di colore (come "Intervallo colori" di Photoshop) sui pixel della foto del livello.
    Seleziona i pixel con tinta vicina a `color` (± hue_tolerance gradi) e abbastanza saturi: utile per
    isolare un capo d'abbigliamento, il cielo, un muro. fill_holes include scritte e loghi dentro l'area;
    largest_only tiene solo la zona più grande. Il risultato diventa la maschera di `apply_to`
    (default: il livello stesso), combinata secondo `mode` con quella esistente."""
    import cv2
    import numpy as np
    from PIL import Image
    layer = project.doc.get(layer_id)
    if not isinstance(layer, ImageLayer):
        raise OpError(f"'{layer_id}' non è un livello immagine")
    target = project.doc.get(apply_to) if apply_to else layer
    if not isinstance(target, ImageLayer):
        raise OpError("apply_to deve essere un livello immagine")
    rgb = R.load_rgba(project.resolve(layer.src))[..., :3]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV_FULL).astype(np.float32)
    r, g, b, _ = R.parse_color(color)
    th = float(cv2.cvtColor(np.uint8([[[round(r * 255), round(g * 255), round(b * 255)]]]), cv2.COLOR_RGB2HSV_FULL)[0, 0, 0]) * 360 / 256
    hue = hsv[..., 0] * 360 / 256
    dh = np.abs((hue - th + 180) % 360 - 180)
    sel = (dh <= hue_tolerance) & (hsv[..., 1] / 255 >= min_saturation) & (hsv[..., 2] / 255 >= min_value)
    m = sel.astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    if largest_only:
        n, lab, st, _ = cv2.connectedComponentsWithStats((m > 0).astype(np.uint8), 8)
        if n > 1:
            k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
            m = np.where(lab == k, 255, 0).astype(np.uint8)
    if fill_holes:
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        m = np.zeros_like(m)
        cv2.drawContours(m, cnts, -1, 255, -1)
    if grow:
        k = int(abs(grow)) * 2 + 1
        el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        m = cv2.dilate(m, el) if grow > 0 else cv2.erode(m, el)
    if feather > 0:
        m = cv2.GaussianBlur(m, (0, 0), feather)
    h, w = m.shape
    if target.mask and mode != "replace":
        old = R.load_gray(project.resolve(target.mask))
        old = cv2.resize(old, (w, h)) if old.shape != (h, w) else old
        if mode == "add":
            m = np.maximum(old, m)
        elif mode == "subtract":
            m = (old.astype(np.uint16) * (255 - m) // 255).astype(np.uint8)
        else:
            m = np.minimum(old, m)
    rel = f"assets/sel_{target.id}_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(m).save(project.path / rel)
    target.mask = rel
    return {"layer_id": target.id, "mask": rel, "selected": round(float((m > 127).mean()), 4)}

def _tps_fit(src, dst):
    """Thin-plate spline che porta i punti dst sui punti src (mappa inversa per cv2.remap)."""
    import numpy as np
    P = np.asarray(dst, np.float64)
    V = np.asarray(src, np.float64)
    n = len(P)
    d = np.linalg.norm(P[:, None] - P[None], axis=-1)
    K = np.where(d > 0, d ** 2 * np.log(d + 1e-12), 0)
    Pm = np.hstack([np.ones((n, 1)), P])
    A = np.zeros((n + 3, n + 3))
    A[:n, :n] = K + np.eye(n) * 1e-6
    A[:n, n:] = Pm
    A[n:, :n] = Pm.T
    rhs = np.zeros((n + 3, 2))
    rhs[:n] = V
    coef = np.linalg.solve(A, rhs)

    def f(xy):
        dd = np.linalg.norm(xy[:, None] - P[None], axis=-1)
        U = np.where(dd > 0, dd ** 2 * np.log(dd + 1e-12), 0)
        return U @ coef[:n] + coef[n] + xy @ coef[n + 1:]
    return f

@op
def warp_onto(project: Project, source_layer_id: str, target_layer_id: str,
              src_points: list[tuple[float, float]], dst_points: list[tuple[float, float]],
              name: str = "", mask: Optional[str] = None) -> dict:
    """Deforma la foto di un livello sopra un altro (come "Alterazione marionetta"/"Fluidifica"):
    ogni punto src (pixel della foto sorgente) va sul punto dst corrispondente (pixel della foto del
    livello di destinazione), con una deformazione morbida (thin-plate spline). Serve per adattare
    una grafica a una superficie: una maglia su una persona, un'etichetta su una bottiglia.
    Crea un nuovo livello sopra la destinazione, allineato a essa; `mask` = maschera da applicare
    (es. quella di una selezione). Non genera pixel: riposiziona quelli della sorgente."""
    import cv2
    import numpy as np
    from PIL import Image
    src_l, dst_l = project.doc.get(source_layer_id), project.doc.get(target_layer_id)
    if not isinstance(src_l, ImageLayer) or not isinstance(dst_l, ImageLayer):
        raise OpError("warp_onto lavora tra livelli immagine")
    if len(src_points) != len(dst_points) or len(src_points) < 4:
        raise OpError("servono almeno 4 coppie di punti, stesse quantità in src e dst")
    S = R.load_rgba(project.resolve(src_l.src))
    T = R.load_rgba(project.resolve(dst_l.src))
    h, w = T.shape[:2]
    f = _tps_fit(src_points, dst_points)
    step = 4
    gy, gx = np.mgrid[0:h:step, 0:w:step]
    pts = np.stack([gx.ravel(), gy.ravel()], 1).astype(np.float64)
    mp = f(pts).astype(np.float32)
    mx = cv2.resize(mp[:, 0].reshape(gx.shape), (w, h), interpolation=cv2.INTER_CUBIC)
    my = cv2.resize(mp[:, 1].reshape(gy.shape), (w, h), interpolation=cv2.INTER_CUBIC)
    out = cv2.remap(S, mx, my, interpolation=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    rel = f"assets/warp_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(out).save(project.path / rel)
    data = dst_l.model_dump()
    new_id = project.doc.new_id("warp")
    data.update(id=new_id, name=name or f"{src_l.name} deformata", src=rel, mask=mask, effects=[], crop=None,
                clip_to=None, adjust=Adjust().model_dump(), opacity=1.0, blend="normal")
    from pydantic import TypeAdapter
    from ..model import Layer
    project.doc.layers.insert(project.doc.index(target_layer_id) + 1, TypeAdapter(Layer).validate_python(data))
    return {"layer_id": new_id, "src": rel}

@op
def extract_channel(project: Project, layer_id: str,
                    channel: Literal["luminance", "value", "red", "green", "blue", "saturation"] = "luminance",
                    name: str = "") -> dict:
    """Crea un livello in scala di grigi con un canale della foto (come la palette Canali), allineato
    all'originale. Utile per riportare luci e pieghe su una grafica (fusione overlay/multiply):
    "value" (massimo tra R,G,B) ignora le scritte bianche su un tessuto colorato."""
    import cv2
    import numpy as np
    from PIL import Image
    layer = project.doc.get(layer_id)
    if not isinstance(layer, ImageLayer):
        raise OpError(f"'{layer_id}' non è un livello immagine")
    rgb = R.load_rgba(project.resolve(layer.src))[..., :3]
    if channel == "luminance":
        g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    elif channel == "value":
        g = rgb.max(-1)
    elif channel == "saturation":
        g = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[..., 1]
    else:
        g = rgb[..., {"red": 0, "green": 1, "blue": 2}[channel]]
    rel = f"assets/channel_{channel}_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(np.ascontiguousarray(g)).convert("RGB").save(project.path / rel)
    data = layer.model_dump()
    new_id = project.doc.new_id("channel")
    data.update(id=new_id, name=name or f"canale {channel}", src=rel, effects=[], adjust=Adjust().model_dump(),
                clip_to=None)
    from pydantic import TypeAdapter
    from ..model import Layer
    project.doc.layers.insert(project.doc.index(layer_id) + 1, TypeAdapter(Layer).validate_python(data))
    return {"layer_id": new_id, "mean": round(float(g.mean()) / 255, 3)}

@op
def add_texture(project: Project, kind: Literal["canvas", "grain", "paper", "linen"] = "canvas",
                scale: float = 1.0, seed: int = 7, blend: BlendMode = "overlay",
                opacity: float = 0.35, x: float = 0, y: float = 0, width: Optional[int] = None,
                height: Optional[int] = None, name: str = "") -> dict:
    """Texture procedurale in scala di grigi (tela, grana, carta, lino), deterministica (seed), da usare in
    fusione overlay/multiply sopra il lavoro: dà materia a illustrazioni e "quadri". Non è generativa:
    è un pattern matematico, sempre uguale a parità di parametri."""
    import cv2
    import numpy as np
    from PIL import Image
    W = int(width or project.doc.canvas.width)
    H = int(height or project.doc.canvas.height)
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def noise(sigma):
        n = rng.standard_normal((H, W)).astype(np.float32)
        n = cv2.GaussianBlur(n, (0, 0), sigma) if sigma > 0 else n
        return n / (n.std() + 1e-6)

    if kind in ("canvas", "linen"):
        p = (5.0 if kind == "canvas" else 3.2) * scale
        jit = noise(6 * scale) * 0.6
        warp = np.sin((xx + jit * 2) * 2 * np.pi / p)
        weft = np.sin((yy + jit * 2) * 2 * np.pi / p)
        g = 0.45 * warp * np.sign(weft) * np.abs(weft) ** 0.5 + 0.25 * noise(0.7) + 0.35 * noise(18 * scale)
    elif kind == "grain":
        g = noise(0.6 * scale) + 0.3 * noise(3 * scale)
    else:  # paper
        g = 0.6 * noise(1.2 * scale) + 0.6 * noise(12 * scale)
        fib = cv2.GaussianBlur(rng.standard_normal((H, W)).astype(np.float32), (0, 0), sigmaX=6 * scale, sigmaY=0.8)
        g += 0.5 * fib / (fib.std() + 1e-6)
    g = (g - g.mean()) / (g.std() + 1e-6)
    u8 = np.clip(128 + g * 38, 0, 255).astype(np.uint8)
    rel = f"assets/texture_{kind}_{seed}_{W}x{H}.png"
    Image.fromarray(u8).convert("RGB").save(project.path / rel)
    lid = project.doc.new_id("texture")
    project.doc.layers.append(ImageLayer(id=lid, name=name or f"texture {kind}", src=rel, blend=blend,
                                         opacity=opacity, transform=Transform(x=x, y=y)))
    return {"layer_id": lid}

@op
def oil_paint(project: Project, brush: float = 7, detail_brush: float = 3, detail_threshold: float = 0.12,
              stroke_length: float = 2.6, opacity: float = 0.9, seed: int = 11,
              below_layer: Optional[str] = None, name: str = "") -> dict:
    """Filtro "pittura a olio" (come i filtri artistici di Photoshop): rende il lavoro sottostante con
    pennellate orientate lungo le forme, prendendo i colori dal lavoro stesso. Due passate: pennello
    grande ovunque, pennello fine dove ci sono dettagli (bordi), così templi e figure restano leggibili.
    Algoritmico e deterministico (seed), non generativo. Crea un nuovo livello raster sopra ciò che
    copia; below_layer = primo livello da escludere (es. la cornice), il filtro va sotto di lui."""
    import cv2
    import numpy as np
    from PIL import Image
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    with project.lock:
        res = R.render(doc, project.resolve, stop_before=below_layer)
    src = np.asarray(res.to_pil()).astype(np.float32) / 255.0
    rng = np.random.default_rng(seed)
    lum = cv2.cvtColor(src, cv2.COLOR_RGB2GRAY)
    sm = cv2.GaussianBlur(lum, (0, 0), 2.5)
    gx = cv2.Sobel(sm, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(sm, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    mag_n = mag / (np.percentile(mag, 99) + 1e-6)
    # direzione delle pennellate: lungo i contorni (perpendicolare al gradiente), smussata
    ang = np.arctan2(gy, gx) + np.pi / 2
    c2, s2 = cv2.GaussianBlur(np.cos(2 * ang), (0, 0), 6), cv2.GaussianBlur(np.sin(2 * ang), (0, 0), 6)
    ang = 0.5 * np.arctan2(s2, c2)
    canvas = (src * 255).astype(np.uint8)[..., ::-1].copy()  # BGR per OpenCV
    blurred = cv2.GaussianBlur(src, (0, 0), 1.2)

    def pass_(b, mask_fn):
        step = max(1.5, b * 0.75)
        ys, xs = np.mgrid[0:H:step, 0:W:step]
        xs = (xs + rng.uniform(-step / 2, step / 2, xs.shape)).ravel()
        ys = (ys + rng.uniform(-step / 2, step / 2, ys.shape)).ravel()
        keep = (xs >= 0) & (xs < W) & (ys >= 0) & (ys < H)
        xs, ys = xs[keep], ys[keep]
        xi, yi = xs.astype(int), ys.astype(int)
        sel = mask_fn(yi, xi)
        xs, ys, xi, yi = xs[sel], ys[sel], xi[sel], yi[sel]
        order = rng.permutation(len(xs))
        for k in order:
            x, y = xs[k], ys[k]
            col = blurred[yi[k], xi[k]]
            col = np.clip(col * rng.uniform(0.96, 1.04) + rng.normal(0, 0.012, 3), 0, 1)
            a = np.degrees(ang[yi[k], xi[k]]) + rng.normal(0, 8)
            L = b * stroke_length * rng.uniform(0.7, 1.3)
            cv2.ellipse(canvas, (int(x * 16), int(y * 16)), (int(L * 8), int(b * 0.5 * 16)), a, 0, 360,
                        tuple(float(v) for v in (col[::-1] * 255)), -1, cv2.LINE_AA, 4)

    pass_(brush, lambda yi, xi: mag_n[yi, xi] < detail_threshold * 3)
    pass_(detail_brush, lambda yi, xi: mag_n[yi, xi] >= detail_threshold)
    out = canvas[..., ::-1]
    rel = f"assets/oil_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(out).save(project.path / rel)
    lid = project.doc.new_id("oil")
    layer = ImageLayer(id=lid, name=name or "pittura a olio", src=rel, opacity=opacity)
    if below_layer:
        project.doc.layers.insert(project.doc.index(below_layer), layer)
    else:
        project.doc.layers.append(layer)
    return {"layer_id": lid}

@op
def garment_swap(project: Project, photo_layer_id: str, garment_layer_id: str, person: int = 0,
                 cover_collar: bool = True, displace: float = 3.0, shading: float = 0.9,
                 hue_tolerance: float = 22, retouch: bool = True) -> dict:
    """Fa indossare alla persona della foto la maglia di un'altra immagine (grafica o mockup in vista
    frontale, su sfondo uniforme). Tutto automatico: posa del corpo, maschera della maglia, punti
    corrispondenti, deformazione a pezzi (fondo, corpo e maniche), spostamento lungo le pieghe (displace, px),
    luci e ombre della foto (shading = opacità). Non genera pixel: sposta quelli della grafica.
    retouch: i resti della maglia vecchia non coperti (colletto alto, strisce ai polsini) vengono riempiti con i
    pixel vicini (inpainting classico, livello separato "ritocco bordi"); niente se i resti sono troppi.
    Crea 5-6 livelli sopra la foto e restituisce i punti usati, per controllo o ritocco."""
    import cv2
    import numpy as np
    from PIL import Image
    from .. import garment as G, vision
    photo, gar = project.doc.get(photo_layer_id), project.doc.get(garment_layer_id)
    if not isinstance(photo, ImageLayer) or not isinstance(gar, ImageLayer):
        raise OpError("servono due livelli immagine: la foto e la grafica della maglia")
    prgba = R.load_rgba(project.resolve(photo.src))
    grgba = R.load_rgba(project.resolve(gar.src))
    h, w = prgba.shape[:2]
    poses = vision.detect_poses(project.resolve(photo.src))
    if len(poses) <= person:
        raise OpError("nessuna persona riconosciuta nella foto (serve busto visibile, di fronte o di tre quarti)")
    kp = poses[person]["keypoints"]
    low = [k for k in ("spalla_sx", "spalla_dx", "anca_sx", "anca_dx") if kp[k][2] < 0.5]
    # 1. maschera della maglia nella foto: colore campionato sul petto
    S = (np.array(kp["spalla_sx"][:2]) + np.array(kp["spalla_dx"][:2])) / 2
    Hc = (np.array(kp["anca_sx"][:2]) + np.array(kp["anca_dx"][:2])) / 2
    c = S + 0.35 * (Hc - S)
    cx, cy = int(np.clip(c[0], 4, w - 5)), int(np.clip(c[1], 4, h - 5))
    patch = prgba[cy - 4:cy + 5, cx - 4:cx + 5, :3].reshape(-1, 3)
    sample = np.median(patch, axis=0).astype(np.uint8)
    pmask = G.largest_filled(G.color_mask(prgba[..., :3], sample, hue_tol=hue_tolerance), seed_xy=(cx, cy))
    # 2. sagoma e punti della grafica, punti sulla persona
    gmask = G.background_mask(grgba[..., :3])  # sagoma piena, per i punti chiave
    try:
        gl = G.garment_landmarks(gmask)
    except ValueError as e:
        raise OpError(str(e))
    gpix = G.clear_armpits(grgba[..., :3], gmask, gl)  # pixel veri della maglia, per l'immagine
    collar_old = G.old_collar_mask(prgba[..., :3], kp, pmask)
    pl = G.person_landmarks(kp, pmask, collar_old)
    # 3. pezzi: corpo, poi le due maniche sopra
    gray = prgba[..., :3].max(-1)
    gal = np.dstack([grgba[..., :3], gpix])  # fuori dalla sagoma: trasparente
    # prima le maniche: il corpo poi riempie tutto ciò che le maniche non coprono (niente buchi tra i pezzi)
    pieces = ([(f"manica {n}", G.sleeve_keys(sd)) for n, sd in (("sinistra", "l"), ("destra", "r"))] +
              [("corpo", G.BODY_KEYS)])
    sleeves_alpha = np.zeros((h, w), np.uint8)
    # zone delle maniche sulla persona
    sleeve_zone = {}
    for sd in ("l", "r"):
        z = np.zeros_like(pmask)
        poly = np.array([pl[f"shoulder_{sd}"], pl[f"sleeve_top_{sd}"], pl[f"cuff_out_{sd}"], pl[f"cuff_in_{sd}"],
                         pl[f"armpit_{sd}"], pl[f"seam_{sd}"]], np.float32)
        cv2.fillPoly(z, [np.round(poly).astype(np.int32)], 255, cv2.LINE_AA)
        sleeve_zone[sd] = z
    created = []
    for name, keys in pieces:
        src_pts = [gl[k] for k in keys]
        dst_pts = [pl[k] for k in keys]
        if name.startswith("manica"):
            # la manica è quasi un tubo rigido: una trasformazione affine (rotazione, scala, taglio) non
            # si ripiega mai su se stessa, a differenza della spline con punti così vicini
            # minimi quadrati pesati: il polsino (bordo visibile, spesso con una banda decorata) deve cadere
            # esattamente dove finisce la manica; LMEDS su 6 punti lo scartava come "anomalo"
            wts = np.array([3.0 if "cuff" in k else 1.0 for k in keys])
            D = np.hstack([np.float64(dst_pts), np.ones((len(keys), 1))]) * wts[:, None]
            A = np.linalg.lstsq(D, np.float64(src_pts) * wts[:, None], rcond=None)[0].T
            gy, gx = np.mgrid[0:h, 0:w].astype(np.float32)
            mx = (A[0, 0] * gx + A[0, 1] * gy + A[0, 2]).astype(np.float32)
            my = (A[1, 0] * gx + A[1, 1] * gy + A[1, 2]).astype(np.float32)
        else:
            mx, my = G.tps_warp(gal, src_pts, dst_pts, (h, w))
        mx, my = G.displace_maps(mx, my, gray, pmask, displace)
        src_img = (G.extend_edges(grgba[..., :3], gpix, y_min=min(gl["armpit_l"][1], gl["armpit_r"][1]))
                   if name == "corpo" else gal)
        if name.startswith("manica"):  # la manica porta con sé solo i propri pixel, mai pezzi del corpo
            sd_ = "l" if "sinistra" in name else "r"
            src_img = np.dstack([grgba[..., :3], G.sleeve_source_mask(gpix, gl, sd_)])
        warped = cv2.remap(src_img, mx, my, interpolation=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        m = pmask.copy()
        if name.startswith("manica"):
            sd = "l" if "sinistra" in name else "r"
            m = np.minimum(m, cv2.dilate(sleeve_zone[sd], np.ones((9, 9), np.uint8)))
        else:
            m = np.maximum(m, collar_old)
            # sotto le maniche il corpo non serve (e mostrerebbe pezzi di manica deformati ai bordi)
            m = np.minimum(m, 255 - cv2.erode(sleeves_alpha, np.ones((7, 7), np.uint8)))
        if name == "corpo" and cover_collar:
            nl, nr, cf = pl["neck_l"], pl["neck_r"], pl["collar_front"]
            sw = nr[0] - nl[0]
            top = 0.18 * sw  # il nuovo colletto copre anche quello vecchio che sale sul collo
            poly = np.array([(nl[0] - 0.1 * sw, nl[1] + 0.25 * sw), (nl[0], nl[1] - top), (nl[0] + 0.08 * sw, nl[1] - top * 0.6),
                             (cf[0], cf[1] - 0.22 * sw), (nr[0] - 0.08 * sw, nr[1] - top * 0.6), (nr[0], nr[1] - top),
                             (nr[0] + 0.1 * sw, nr[1] + 0.25 * sw), (cf[0], cf[1] + 0.35 * sw)], np.int32)
            cv2.fillPoly(m, [poly], 255, cv2.LINE_AA)
        if name != "corpo":
            sd = "l" if "sinistra" in name else "r"
            pass  # la manica porta con sé solo i propri pixel (maschera nella grafica)
        m = cv2.GaussianBlur(m, (0, 0), 1.0)
        warped[..., 3] = (warped[..., 3].astype(np.uint16) * m // 255).astype(np.uint8)
        covered = warped[..., 3] if not created else np.maximum(covered, warped[..., 3])
        if name.startswith("manica"):
            sleeves_alpha = np.maximum(sleeves_alpha, warped[..., 3])
        rel = f"assets/garment_{uuid.uuid4().hex[:8]}.png"
        Image.fromarray(warped).save(project.path / rel)
        data = photo.model_dump()
        lid = project.doc.new_id("garment")
        data.update(id=lid, name=f"maglia: {name}", src=rel, mask=None, effects=[], clip_to=None,
                    adjust=Adjust().model_dump(), opacity=1.0, blend="normal")
        from pydantic import TypeAdapter
        from ..model import Layer
        if name == "corpo":  # il corpo sta sotto le maniche
            project.doc.layers.insert(project.doc.index(photo_layer_id) + 1, TypeAdapter(Layer).validate_python(data))
            created.insert(0, lid)
        else:
            project.doc.layers.insert(project.doc.index(photo_layer_id) + 1 + len(created),
                                      TypeAdapter(Layer).validate_python(data))
            created.append(lid)
    # 4. ritocco: ciò che resta della maglia vecchia (colletto alto, strisce ai bordi) riempito coi pixel vicini
    retouched = 0
    if retouch:
        old_all = np.maximum(pmask, collar_old)
        rimg, retouched = G.retouch_leftovers(prgba[..., :3], old_all, covered)
        if rimg is not None:
            rel = f"assets/garment_retouch_{uuid.uuid4().hex[:8]}.png"
            Image.fromarray(rimg).save(project.path / rel)
            data = photo.model_dump()
            lid = project.doc.new_id("garment")
            data.update(id=lid, name="maglia: ritocco bordi", src=rel, mask=None, effects=[], clip_to=None,
                        adjust=Adjust().model_dump(), opacity=1.0, blend="normal")
            from pydantic import TypeAdapter
            from ..model import Layer
            project.doc.layers.insert(project.doc.index(photo_layer_id) + 1, TypeAdapter(Layer).validate_python(data))
            created.insert(0, lid)
    # 5. luci e pieghe dalla foto
    sel = pmask > 127
    mean_v = float(gray[sel].mean()) / 255 if sel.any() else 0.5
    shade = np.dstack([gray, gray, gray, cv2.GaussianBlur(pmask, (0, 0), 1.0)])
    rel = f"assets/garment_shading_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(shade).save(project.path / rel)
    data = photo.model_dump()
    lid = project.doc.new_id("garment")
    data.update(id=lid, name="maglia: luci e pieghe", src=rel, mask=None, effects=[], clip_to=None, blend="overlay",
                opacity=shading, adjust=Adjust(brightness=round((0.5 / max(mean_v, 0.05) - 1) * 100, 1), contrast=30).model_dump())
    from pydantic import TypeAdapter
    from ..model import Layer
    project.doc.layers.insert(project.doc.index(created[-1]) + 1, TypeAdapter(Layer).validate_python(data))
    created.append(lid)
    return {"layers": created, "sampled_color": "#%02X%02X%02X" % tuple(int(v) for v in sample),
            "uncertain_keypoints": low, "retouched_px": retouched,
            "garment_points": {k: [round(v[0]), round(v[1])] for k, v in gl.items()},
            "person_points": {k: [round(v[0]), round(v[1])] for k, v in pl.items()}}


# ================================================================ testo e forme
