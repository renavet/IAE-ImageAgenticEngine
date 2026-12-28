"""Modello del documento: livelli, effetti, trasformazioni.

Il documento è la "verità": renderer, GUI e agente leggono e scrivono solo questo.
"""
from __future__ import annotations

from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1  # formato di doc.json: vedi engine/migrate.py prima di cambiarlo

BlendMode = Literal["normal", "multiply", "screen", "overlay", "darken", "lighten", "color_dodge", "color_burn",
                    "hard_light", "soft_light", "difference", "exclusion", "hue", "saturation", "color",
                    "luminosity"]  # i 16 metodi W3C/PDF: identici nel raster e nell'export vettoriale


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Transform(_Base):
    """Posizione dell'angolo in alto a sinistra del contenuto (prima della rotazione).

    La rotazione (gradi, senso antiorario positivo) avviene attorno al centro.
    """
    x: float = 0
    y: float = 0
    scale: float = Field(1.0, gt=0)
    rotation: float = 0


class Adjust(_Base):
    brightness: float = Field(0, ge=-100, le=100)
    contrast: float = Field(0, ge=-100, le=100)
    saturation: float = Field(0, ge=-100, le=100)
    blur: float = Field(0, ge=0, le=200, description="raggio sfocatura in px")
    temperature: float = Field(0, ge=-100, le=100, description="<0 più freddo (blu), >0 più caldo (arancio)")
    vibrance: float = Field(0, ge=-100, le=100, description="saturazione che protegge i colori già saturi e la pelle")
    sharpen: float = Field(0, ge=0, le=100)
    vignette: float = Field(0, ge=0, le=100, description="scurisce i bordi del livello")
    curves: Optional[dict[Literal["rgb", "r", "g", "b"], list[tuple[float, float]]]] = Field(
        None, description="curve come in Photoshop: per canale ('rgb' = tutti, poi 'r','g','b') una lista di punti "
                          "[ingresso, uscita] 0-255, es. {'rgb': [[0,0],[64,50],[192,210],[255,255]]} = più contrasto")


# ---------------------------------------------------------------- effetti
class StrokeEffect(_Base):
    type: Literal["stroke"] = "stroke"
    width: float = Field(8, gt=0, le=200)
    color: str = "#FFFFFF"


class DropShadowEffect(_Base):
    type: Literal["drop_shadow"] = "drop_shadow"
    dx: float = 0
    dy: float = 8
    blur: float = Field(16, ge=0, le=200)
    color: str = "#000000AA"


class OuterGlowEffect(_Base):
    type: Literal["outer_glow"] = "outer_glow"
    size: float = Field(20, gt=0, le=300)
    color: str = "#FFFFFFCC"


Effect = Annotated[Union[StrokeEffect, DropShadowEffect, OuterGlowEffect], Field(discriminator="type")]


class Gradient(_Base):
    kind: Literal["linear", "radial"] = "linear"
    stops: list[tuple[float, str]] = Field(
        default_factory=lambda: [(0.0, "#FFE600"), (1.0, "#FF8A00")],
        description="[(posizione 0..1, colore)], almeno 2")
    angle: float = Field(90, description="gradi, solo linear: 90 = dall'alto verso il basso, 0 = da sinistra a destra")
    center: tuple[float, float] = Field((0.5, 0.5), description="solo radial, in frazioni della larghezza/altezza")
    radius: float = Field(0.75, gt=0, description="solo radial, in frazioni della diagonale/2")


class Highlight(_Base):
    """Evidenzia una parola o frase dentro un testo."""
    match: str = Field(description="parola o frase da evidenziare (maiuscole/minuscole ignorate)")
    color: Optional[str] = Field(None, description="colore delle lettere")
    background: Optional[str] = Field(None, description="riquadro dietro la parola (effetto pennarello)")
    padding: float = Field(0.12, ge=0, le=1, description="margine del riquadro, in frazioni della dimensione font")
    radius: float = Field(0.08, ge=0, le=1)


class TextBox(_Base):
    """Riquadro dietro l'intero testo (badge/etichetta)."""
    color: str = "#E11D2E"
    padding_x: float = Field(0.35, ge=0, le=3, description="in frazioni della dimensione font")
    padding_y: float = Field(0.15, ge=0, le=3)
    radius: float = Field(0.15, ge=0, le=2)


# ---------------------------------------------------------------- livelli
Ease = Literal["linear", "ease_in", "ease_out", "ease_in_out", "back_out", "elastic_out", "bounce_out", "hold"]
AnimProp = Literal["dx", "dy", "scale", "rotation", "opacity", "blur", "reveal", "x", "y"]


class Keyframe(_Base):
    t: float = Field(ge=0, description="secondi")
    v: float
    ease: Ease = Field("ease_in_out", description="curva del tratto che arriva a questo keyframe")


class Timeline(_Base):
    duration: float = Field(5.0, gt=0, le=600, description="secondi")
    fps: int = Field(30, ge=1, le=120)


class _LayerBase(_Base):
    id: str
    name: str = ""
    transform: Transform = Field(default_factory=Transform)
    opacity: float = Field(1.0, ge=0, le=1)
    blend: BlendMode = "normal"
    visible: bool = True
    adjust: Adjust = Field(default_factory=Adjust)
    effects: list[Effect] = Field(default_factory=list)
    clip_to: Optional[str] = Field(None, description="maschera di ritaglio: il livello si vede solo dentro la forma "
                                                     "del livello indicato (che deve stare più in basso)")
    meta: Optional[dict] = Field(None, description="dati dell'operazione che ha creato il livello (es. posa e punti "
                                                   "di una figura), per poterlo rifare o modificare")
    generated: Optional[dict] = Field(None, description="pixel creati da un modello generativo: motore, modello, "
                                                        "descrizione, seed. Dichiarato in critica ed export")
    group: Optional[str] = Field(None, description="id del gruppo a cui appartiene (vedi group_layers)")
    keyframes: Optional[dict[AnimProp, list[Keyframe]]] = Field(
        None, description="animazione: per proprietà, keyframe ordinati per tempo (vedi animate)")


class ImageLayer(_LayerBase):
    type: Literal["image"] = "image"
    src: str = Field(description="percorso relativo dentro il progetto, es. assets/foto.jpg")
    mask: Optional[str] = Field(None, description="PNG in scala di grigi, stessa dimensione di src")
    crop: Optional[tuple[int, int, int, int]] = Field(
        None, description="(x, y, w, h) in pixel della sorgente, applicato prima del resto"
    )


class TextLayer(_LayerBase):
    type: Literal["text"] = "text"
    text: str
    font: str = "fonts/Anton-Regular.ttf"
    size: float = Field(120, gt=1, le=2000)
    color: str = "#FFFFFF"
    align: Literal["left", "center", "right"] = "left"
    max_width: Optional[float] = Field(None, gt=0, description="a capo automatico oltre questa larghezza")
    line_spacing: float = Field(1.0, gt=0, le=5)
    uppercase: bool = False
    letter_spacing: float = Field(0, ge=-0.2, le=1, description="spazio extra tra le lettere, in frazioni del font")
    skew: float = Field(0, ge=-30, le=30, description="inclinazione in gradi (>0 corsivo verso destra)")
    gradient: Optional[Gradient] = Field(None, description="riempimento a gradiente al posto di color")
    highlights: list[Highlight] = Field(default_factory=list)
    box: Optional[TextBox] = None


class ShapeLayer(_LayerBase):
    type: Literal["shape"] = "shape"
    shape: Literal["rect", "ellipse", "arrow", "circle_outline"]
    gradient: Optional[Gradient] = Field(None, description="riempimento a gradiente al posto di fill")
    width: float = Field(200, gt=0)
    height: float = Field(100, gt=0)
    fill: Optional[str] = "#FF2D2D"
    stroke_width: float = Field(0, ge=0)
    stroke_color: Optional[str] = None
    corner_radius: float = Field(0, ge=0)


class GradientLayer(_LayerBase):
    """Riempimento a gradiente: vignettature, luci, velature di colore."""
    type: Literal["gradient"] = "gradient"
    width: Optional[float] = Field(None, gt=0, description="default: larghezza canvas")
    height: Optional[float] = Field(None, gt=0, description="default: altezza canvas")
    gradient: Gradient = Field(default_factory=Gradient)


class PathLayer(_LayerBase):
    """Tracciato vettoriale libero (strumento penna), in sintassi SVG: M L H V C S Q T A Z.
    Coordinate locali: (0,0) è l'angolo del livello; ciò che esce da width x height non si vede."""
    type: Literal["path"] = "path"
    d: str = Field(description="dati del percorso SVG, es. 'M 0 0 L 100 0 L 50 80 Z'")
    width: Optional[float] = Field(None, gt=0, description="default: bordo destro del tracciato")
    height: Optional[float] = Field(None, gt=0, description="default: bordo inferiore del tracciato")
    fill: Optional[str] = "#FFFFFF"
    gradient: Optional[Gradient] = None
    stroke_width: float = Field(0, ge=0)
    stroke_color: Optional[str] = None
    line_cap: Literal["butt", "round", "square"] = "round"
    line_join: Literal["miter", "round", "bevel"] = "round"
    fill_rule: Literal["nonzero", "evenodd"] = "nonzero"
    dash: Optional[list[float]] = Field(None, description="tratteggio del contorno, es. [12, 8]")
    source: Optional[dict] = Field(None, description="se il tracciato è un testo lungo una curva: i parametri "
                                                     "per rigenerarlo (vedi edit_text_on_path)")


class GroupLayer(_LayerBase):
    """Gruppo: non disegna niente, raccoglie livelli (campo `group` dei membri). Visibilità e opacità del gruppo
    valgono per tutti i membri; spostare/scalare/ruotare/duplicare/eliminare il gruppo agisce su tutti.
    meta può dire che è un componente ({"component": {...}}) o un'istanza ({"instance_of": id, ...})."""
    type: Literal["group"] = "group"


Layer = Annotated[Union[ImageLayer, TextLayer, ShapeLayer, GradientLayer, PathLayer, GroupLayer],
                  Field(discriminator="type")]


class Artboard(_Base):
    """Tavola: una zona del canvas esportata come immagine o pagina a sé (fronte/retro, carosello, formati)."""
    id: str
    name: str = ""
    x: float = 0
    y: float = 0
    width: int = Field(gt=0, le=8192)
    height: int = Field(gt=0, le=8192)
    background: Optional[str] = Field(None, description="colore di fondo della tavola (None = quello del canvas)")


class Light(_Base):
    angle: float = Field(135, description="da dove viene la luce, in gradi: 0 = da destra, 90 = dall'alto, "
                                          "180 = da sinistra (135 = in alto a sinistra)")
    elevation: float = Field(45, ge=1, le=90, description="altezza del sole sull'orizzonte: bassa = ombre lunghe")
    color: str = "#FFF4E0"


class Canvas(_Base):
    width: int = Field(1280, gt=0, le=8192)
    height: int = Field(720, gt=0, le=8192)
    background: str = "#000000"
    profile: Optional[str] = Field(None, description="formato di destinazione (vedi profiles.py), es. instagram_story")
    light: "Light" = Field(default_factory=lambda: Light(), description="la luce della scena, unica per tutto il "
                                                                       "documento: rilievi, ombre portate, impasto")


class Document(_Base):
    version: int = SCHEMA_VERSION
    canvas: Canvas = Field(default_factory=Canvas)
    layers: list[Layer] = Field(default_factory=list)
    artboards: list[Artboard] = Field(default_factory=list)
    timeline: Optional[Timeline] = Field(None, description="se presente il documento è anche un video")

    def artboard(self, ab_id: str) -> "Artboard":
        for a in self.artboards:
            if a.id == ab_id or a.name == ab_id:
                return a
        raise KeyError(f"tavola '{ab_id}' non trovata. Tavole: {[(a.id, a.name) for a in self.artboards]}")

    def effective(self, layer) -> tuple[bool, float]:
        """Visibilità e opacità reali di un livello, tenendo conto dei gruppi che lo contengono."""
        vis, op = layer.visible, layer.opacity
        seen = {layer.id}
        g = layer.group
        while g and g not in seen:
            seen.add(g)
            try:
                gl = self.get(g)
            except KeyError:
                break
            vis = vis and gl.visible
            op *= gl.opacity
            g = gl.group
        return vis, op

    def drawable(self):
        """I livelli da disegnare, in ordine, già con visibilità/opacità dei gruppi applicate (i gruppi no)."""
        for l in self.layers:
            if l.type == "group":
                continue
            vis, op = self.effective(l)
            yield l if (vis == l.visible and op == l.opacity) else l.model_copy(update={"visible": vis, "opacity": op})

    def members(self, group_id: str, recursive: bool = True) -> list:
        """Membri di un gruppo nell'ordine del documento (con recursive anche quelli dei sottogruppi)."""
        ids = {group_id}
        if recursive:
            changed = True
            while changed:
                changed = False
                for l in self.layers:
                    if l.type == "group" and l.group in ids and l.id not in ids:
                        ids.add(l.id)
                        changed = True
        return [l for l in self.layers if l.group in ids]

    def get(self, layer_id: str):
        for layer in self.layers:
            if layer.id == layer_id:
                return layer
        raise KeyError(f"livello '{layer_id}' non trovato. Livelli: {[l.id for l in self.layers]}")

    def index(self, layer_id: str) -> int:
        for i, layer in enumerate(self.layers):
            if layer.id == layer_id:
                return i
        raise KeyError(f"livello '{layer_id}' non trovato")

    def new_id(self, prefix: str) -> str:
        used = {l.id for l in self.layers}
        n = 1
        while f"{prefix}{n}" in used:
            n += 1
        return f"{prefix}{n}"
