"""Ritocco classico senza generativo."""
from __future__ import annotations

import uuid
from typing import Literal, Optional
import cv2
import numpy as np
from .. import render as R
from ..model import ImageLayer, Transform
from ..project import Project

from .core import OpError, op


def _target_rgb(project: Project, layer_id: str):
    """Livello reso a misura di canvas: RGB uint8 e alpha 0-1."""
    W, H = project.doc.canvas.width, project.doc.canvas.height
    L, _ = R.render_layer(project.doc.get(layer_id), project.resolve, W, H)
    u8 = R._unpremul_u8(L)
    return u8[..., :3].copy(), L[..., 3]

def _add_patch_layer(project: Project, rgb: np.ndarray, alpha: np.ndarray, above: str, name: str, **extra) -> str:
    from PIL import Image
    ys, xs = np.nonzero(alpha > 0.004)
    if not len(xs):
        raise OpError("nessun pixel cambiato")
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    rgba = np.dstack([rgb[y0:y1, x0:x1], (np.clip(alpha[y0:y1, x0:x1], 0, 1) * 255 + 0.5).astype(np.uint8)])
    rel = f"assets/ritocco_{uuid.uuid4().hex[:8]}.png"
    Image.fromarray(rgba).save(project.path / rel)
    lid = project.doc.new_id("image")
    project.doc.layers.insert(project.doc.index(above) + 1,
                              ImageLayer(id=lid, name=name, src=rel, transform=Transform(x=float(x0), y=float(y0)),
                                         **extra))
    return lid

@op
def retouch(project: Project, layer_id: str, spots: Optional[list[list[float]]] = None,
            lines: Optional[list[dict]] = None, polygons: Optional[list[list[list[float]]]] = None,
            mode: Literal["heal", "clone", "fill", "shiftmap"] = "heal", source_offset: Optional[list[float]] = None,
            feather: float = 2.0, name: str = "") -> dict:
    """Toglie difetti SENZA generativo: ogni pixel nuovo viene dalla stessa foto. Zone da correggere:
    spots=[[x,y,raggio]] (macchie, brufoli, polvere), lines=[{"points":[[x,y],...],"width":w}] (fili, cavi,
    graffi), polygons=[[[x,y],...]] (oggetti). mode: heal = pennello correttivo (cerca da solo una zona sana con
    bordi simili e la fonde adattando luce e colore: il default giusto quasi sempre); clone = timbro clone
    (copia identica, utile per trame regolari; source_offset=[dx,dy] per scegliere tu la sorgente);
    fill = ricostruzione dai bordi (graffi e fili sottili su fondi uniformi); shiftmap = ricompone zone GRANDI
    (una persona, un'auto) con pezzi della stessa foto scelti senza cuciture visibili: ottimo su neve, prato,
    montagne, cielo (serve opencv-contrib-python-headless).
    Non distruttivo: il risultato è un livello "ritocco" sopra, con solo i pixel cambiati (spegnilo per
    confrontare). Ritocca un livello immagine; per cose grandi e complesse c'è generative_fill (dichiarato)."""
    from .. import retouch as RT
    W, H = project.doc.canvas.width, project.doc.canvas.height
    if not (spots or lines or polygons):
        raise OpError("indica almeno una zona: spots, lines o polygons")
    rgb, a = _target_rgb(project, layer_id)
    mask = RT.build_mask(H, W, spots, lines, polygons)
    mask[a < 0.5] = 0
    if not mask.any():
        raise OpError("le zone indicate non cadono sul livello")
    try:
        out, changed, report = RT.heal(rgb, mask, mode, source_offset, feather, valid=(a > 0.5).astype(np.float32))
    except RuntimeError as e:
        raise OpError(str(e))
    changed *= np.clip(a, 0, 1)
    lid = _add_patch_layer(project, out, changed, layer_id, name or f"ritocco ({mode})", clip_to=None)
    res = {"layer_id": lid, "zone": report}
    hard = [z for z in report if z.get("somiglianza_bordi", 0) > 30 or z["area"] > 0.004 * W * H]
    if hard and mode in ("heal", "clone"):
        res["avviso"] = (f"{len(hard)} zona/e grandi o con dintorni diversi dalla sorgente: controlla il risultato. "
                         "Il ritocco classico rende bene su macchie, fili, graffi e fondi uniformi; per oggetti grandi "
                         "su fondi con strutture (righe, prospettiva) usa generative_fill, dichiarato.")
    return res

@op
def dodge_burn(project: Project, layer_id: str, areas: list[dict],
               tone: Literal["all", "shadows", "midtones", "highlights"] = "all", feather: float = 25,
               name: str = "") -> dict:
    """Schivare/bruciare: schiarisce o scurisce a zone per guidare lo sguardo (volto più luminoso, bordi più
    scuri, volumi). areas: lista di {x, y, r, amount} (cerchio), {points: [[x,y],...], width, amount}
    (pennellata) o {polygon: [[x,y],...], amount}; amount da -100 (brucia, scurisce) a +100 (schiva,
    schiarisce), di solito 15-40. tone limita l'effetto alle ombre, ai mezzitoni o alle luci; feather sfuma i
    bordi (px). Non distruttivo: livello grigio in "luce soffusa" ritagliato sul livello (come in Photoshop),
    regolabile con opacity o da spegnere."""
    from .. import retouch as RT
    W, H = project.doc.canvas.width, project.doc.canvas.height
    rgb, a = _target_rgb(project, layer_id)
    try:
        m = RT.dodge_burn_map(H, W, areas, feather)
    except (KeyError, TypeError, ValueError) as e:
        raise OpError(f"area non valida: {e}")
    m *= RT.tone_weight(rgb, tone)
    if not np.abs(m).max() > 0.004:
        raise OpError("le aree non producono nessun effetto")
    gray = np.clip(0.5 + 0.5 * m, 0, 1)
    g8 = (gray * 255 + 0.5).astype(np.uint8)
    act = (np.abs(m) > 0.004).astype(np.float32)
    act = cv2.dilate(act, None, iterations=2)
    lid = _add_patch_layer(project, np.dstack([g8] * 3), act, layer_id, name or "schivare/bruciare",
                           blend="soft_light", clip_to=layer_id)
    return {"layer_id": lid, "schiarisce_max": round(float(m.max()) * 100), "scurisce_max": round(float(-m.min()) * 100)}

@op
def find_defects(project: Project, layer_id: str, kind: Literal["wires", "spots"] = "wires",
                 region: Optional[list[float]] = None, sensitivity: float = 0.6, max_size: int = 30) -> dict:
    """Trova i difetti al posto tuo (non serve indovinare le coordinate dei pixel): kind="wires" = fili e cavi
    sottili su cielo o fondi lisci; kind="spots" = macchioline, polvere, puntini (max_size px). region=[x,y,w,h]
    limita la ricerca, sensitivity 0-1 (più alta = trova di più, anche falsi). NON modifica nulla: restituisce
    lines o spots da passare a retouch, e quanti sono; guarda il risultato prima di correggere."""
    from .. import retouch as RT
    if not 0 <= sensitivity <= 1:
        raise OpError("sensitivity tra 0 e 1")
    rgb, a = _target_rgb(project, layer_id)
    if kind == "wires":
        lines = RT.find_wires(rgb, region, sensitivity)
        return {"lines": lines, "trovati": len(lines)}
    spots = RT.find_spots(rgb, region, sensitivity, max_size)
    return {"spots": spots, "trovati": len(spots)}


# ---------------------------------------------------------------- gruppi
