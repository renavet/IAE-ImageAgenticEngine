"""Profili di formato: misure, zone coperte dall'interfaccia, dimensione a cui vengono visti.

Le zone sono approssimazioni prudenti delle linee guida delle piattaforme (fine 2026) e cambiano
nel tempo: servono a evitare gli errori grossi, non a sostituire una prova sul telefono.
Coordinate delle zone in frazioni del canvas: (x0, y0, x1, y1).
"""
from __future__ import annotations

PROFILES: dict[str, dict] = {
    "youtube_thumbnail": {
        "label": "Copertina YouTube", "size": (1280, 720), "view_width": 168,
        "zones": [((0.80, 0.84, 1.0, 1.0), "durata del video")],
        "max_words": 6, "family": "thumbnail", "min_cap_px": 9,
        "notes": "Vista minuscola tra decine di altre: 2-5 parole enormi, un volto, contrasto alto.",
    },
    "instagram_post": {
        "label": "Post Instagram 4:5", "size": (1080, 1350), "view_width": 390,
        "zones": [], "soft_zones": [((0.0, 0.0, 1.0, 0.0625), "tagliato nella griglia del profilo (3:4)"),
                                    ((0.0, 0.9375, 1.0, 1.0), "tagliato nella griglia del profilo (3:4)")],
        "max_words": 15, "family": "feed",
        "notes": "Si vede a tutta larghezza nel feed: il primo colpo d'occhio deve dire di cosa si parla.",
    },
    "instagram_square": {
        "label": "Post quadrato", "size": (1080, 1080), "view_width": 390,
        "zones": [], "max_words": 15, "family": "feed",
        "notes": "Formato universale per feed (Instagram, Facebook, LinkedIn).",
    },
    "instagram_story": {
        "label": "Storia Instagram/Facebook", "size": (1080, 1920), "view_width": 390,
        "zones": [((0.0, 0.0, 1.0, 0.14), "barra profilo e avanzamento"),
                  ((0.0, 0.80, 1.0, 1.0), "campo risposta e pulsanti"),
                  ((0.0, 0.0, 0.06, 1.0), "bordo"), ((0.94, 0.0, 1.0, 1.0), "bordo")],
        "max_words": 25, "family": "vertical",
        "notes": "Schermo intero per pochi secondi: un messaggio, leggibile al volo, testo nella fascia centrale.",
    },
    "instagram_reel": {
        "label": "Copertina Reel", "size": (1080, 1920), "view_width": 390,
        "zones": [((0.0, 0.0, 1.0, 0.14), "intestazione"), ((0.0, 0.65, 1.0, 1.0), "didascalia e audio"),
                  ((0.86, 0.45, 1.0, 1.0), "pulsanti like/commenti/condividi"),
                  ((0.0, 0.0, 0.06, 1.0), "bordo"), ((0.94, 0.0, 1.0, 1.0), "bordo")],
        "soft_zones": [((0.0, 0.0, 1.0, 0.21875), "tagliato nella griglia del profilo (3:4)"),
                       ((0.0, 0.78125, 1.0, 1.0), "tagliato nella griglia del profilo (3:4)")],
        "max_words": 8, "family": "vertical",
        "notes": "La copertina appare anche ritagliata nella griglia: titolo al centro.",
    },
    "tiktok": {
        "label": "TikTok 9:16", "size": (1080, 1920), "view_width": 390,
        "zones": [((0.0, 0.0, 1.0, 0.056), "intestazione"), ((0.0, 0.833, 1.0, 1.0), "didascalia e suono"),
                  ((0.889, 0.35, 1.0, 1.0), "pulsanti like/commenti/condividi"),
                  ((0.0, 0.0, 0.056, 1.0), "bordo")],
        "max_words": 10, "family": "vertical",
        "notes": "Il testo va nella fascia centrale-alta, lontano dalla colonna destra dei pulsanti.",
    },
    "youtube_short": {
        "label": "YouTube Shorts", "size": (1080, 1920), "view_width": 390,
        "zones": [((0.0, 0.0, 1.0, 0.11), "intestazione"), ((0.0, 0.78, 1.0, 1.0), "titolo, canale, iscriviti"),
                  ((0.87, 0.40, 1.0, 1.0), "pulsanti"), ((0.0, 0.0, 0.045, 1.0), "bordo")],
        "max_words": 10, "family": "vertical", "notes": "Come TikTok, con la fascia bassa un po' più alta.",
    },
    "linkedin_post": {
        "label": "Post LinkedIn", "size": (1200, 1200), "view_width": 390,
        "zones": [], "max_words": 20, "family": "feed",
        "notes": "Pubblico professionale: chiarezza e dati prima dell'effetto; ok più testo e grafici semplici.",
    },
    "x_post": {
        "label": "Immagine per X/Twitter", "size": (1600, 900), "view_width": 360,
        "zones": [], "max_words": 12, "family": "feed",
        "notes": "Nel feed può essere ritagliata: elementi importanti al centro.",
    },
    "facebook_cover": {
        "label": "Copertina pagina Facebook", "size": (1640, 624), "view_width": 390,
        "zones": [((0.0, 0.70, 0.25, 1.0), "foto profilo (desktop)")],
        "soft_zones": [((0.0, 0.0, 0.135, 1.0), "tagliato su mobile"), ((0.865, 0.0, 1.0, 1.0), "tagliato su mobile")],
        "max_words": 10, "family": "banner", "notes": "Su mobile i lati vengono tagliati: contenuto al centro.",
    },
    "pinterest_pin": {
        "label": "Pin Pinterest 2:3", "size": (1000, 1500), "view_width": 180,
        "zones": [((0.80, 0.90, 1.0, 1.0), "pulsanti")],
        "max_words": 12, "family": "feed", "notes": "Visto in colonne strette: titolo grande nella metà alta.",
    },
}


MIN_CAP_DEFAULT = 6.0  # altezza minima delle maiuscole, in px CSS, alla larghezza di visione (telefono)


def get(name: str | None) -> dict | None:
    if not name:
        return None
    if name not in PROFILES:
        raise ValueError(f"profilo '{name}' sconosciuto. Profili: {list(PROFILES)}")
    return PROFILES[name]


def guess(width: int, height: int) -> str | None:
    """Profilo più probabile dalle dimensioni (per documenti senza profilo)."""
    for k, p in PROFILES.items():
        if p["size"] == (width, height):
            return k
    return None


def zones_px(profile: dict, W: int, H: int, soft: bool = False) -> list[tuple[list[float], str]]:
    key = "soft_zones" if soft else "zones"
    return [([z[0] * W, z[1] * H, z[2] * W, z[3] * H], label) for z, label in profile.get(key, [])]


def catalog() -> list[dict]:
    return [{"name": k, "label": p["label"], "size": list(p["size"]), "notes": p["notes"]} for k, p in PROFILES.items()]
