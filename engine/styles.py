"""Stili tipografici pronti.

Un buon grafico non sceglie a caso contorni e ombre: li proporziona alla dimensione del
testo e li ripete in modo coerente. Gli stili fanno questo calcolo al posto dell'agente.
"""
from __future__ import annotations

STYLES: dict[str, dict] = {
    "impatto": {
        "desc": "Bianco, condensato, contorno nero spesso e ombra. Il classico da copertina; accento sulle parole chiave.",
        "font": "fonts/Anton-Regular.ttf", "color": "#FFFFFF", "accent": "#FFE600", "uppercase": True,
        "stroke": ("#000000", 0.085), "shadow": ("#000000CC", 0.07, 0.10),
    },
    "giallo": {
        "desc": "Giallo acceso con contorno nero; accento rosso. Massima visibilità su foto scure.",
        "font": "fonts/Anton-Regular.ttf", "color": "#FFE600", "accent": "#FF2D2D", "uppercase": True,
        "stroke": ("#000000", 0.085), "shadow": ("#000000CC", 0.07, 0.10),
    },
    "etichetta": {
        "desc": "Testo bianco su riquadro colorato (badge). Per parole brevi: NUOVO, GRATIS, 24 ORE, una cifra.",
        "font": "fonts/ArchivoBlack-Regular.ttf", "color": "#FFFFFF", "accent": "#E11D2E", "uppercase": True,
        "box": True, "shadow": ("#00000099", 0.05, 0.08), "letter_spacing": 0.02, "hl_color": "#FFE600",
    },
    "pulito": {
        "desc": "Sans geometrico, niente contorno, ombra morbida; parole chiave su riquadro a pennarello. Tech, tutorial.",
        "font": "fonts/Poppins-Bold.ttf", "color": "#FFFFFF", "accent": "#2563EB", "uppercase": False,
        "shadow": ("#000000AA", 0.05, 0.14), "marker": "#FFFFFF",
    },
    "drammatico": {
        "desc": "Bianco con bagliore colorato e ombra profonda. Storie, misteri, notizie.",
        "font": "fonts/Anton-Regular.ttf", "color": "#FFFFFF", "accent": "#FF1E1E", "uppercase": True,
        "glow": 0.18, "shadow": ("#000000EE", 0.06, 0.16), "letter_spacing": 0.02, "marker": "#FFFFFF",
    },
    "sportivo": {
        "desc": "Condensato inclinato in avanti, contorno scuro, accento sulle parole chiave. Sport e azione.",
        "font": "fonts/Anton-Regular.ttf", "color": "#FFFFFF", "accent": "#FFD200", "uppercase": True,
        "stroke": ("#0B1E5B", 0.08), "shadow": ("#000000CC", 0.06, 0.10), "skew": 10,
    },
    "oro": {
        "desc": "Gradiente oro con contorno bruno. Trofei, vittorie, traguardi, soldi.",
        "font": "fonts/Anton-Regular.ttf", "color": "#FFD54F", "accent": "#FFFFFF", "uppercase": True,
        "gradient": {"kind": "linear", "angle": 90, "stops": [[0, "#FFF6C2"], [0.45, "#FFD24A"], [0.55, "#E8A500"], [1, "#FFE38A"]]},
        "stroke": ("#3B2300", 0.075), "shadow": ("#000000CC", 0.07, 0.10),
    },
    "neon": {
        "desc": "Bianco con doppio bagliore colorato. Gaming, notte, tecnologia.",
        "font": "fonts/ArchivoBlack-Regular.ttf", "color": "#FFFFFF", "accent": "#00E5FF", "uppercase": True,
        "glow": 0.25, "glow2": 0.08, "marker": "#06121A",
    },
}


def style_names() -> list[dict]:
    return [{"name": k, "description": v["desc"], "accent": v["accent"]} for k, v in STYLES.items()]


def _alpha(color: str, a: str) -> str:
    return color[:7] + a


def style_patch(style: str, accent: str | None, data: dict) -> dict:
    """Campi del TextLayer da impostare per lo stile, proporzionati a data['size']."""
    if style not in STYLES:
        raise ValueError(f"stile '{style}' sconosciuto. Stili: {list(STYLES)}")
    st = STYLES[style]
    size = float(data.get("size", 120))
    acc = accent or st["accent"]
    effects = []
    if "glow" in st:
        effects.append({"type": "outer_glow", "size": round(size * st["glow"]), "color": _alpha(acc, "DD")})
    if "glow2" in st:
        effects.append({"type": "outer_glow", "size": round(size * st["glow2"]), "color": _alpha(acc, "FF")})
    if "stroke" in st:
        c, k = st["stroke"]
        effects.append({"type": "stroke", "width": max(2, round(size * k)), "color": c})
    if "shadow" in st:
        c, dy, blur = st["shadow"]
        effects.append({"type": "drop_shadow", "dx": 0, "dy": round(size * dy), "blur": round(size * blur), "color": c})
    # gli effetti si applicano in ordine sotto il contenuto: il bagliore va dopo il contorno
    order = {"stroke": 0, "outer_glow": 1, "drop_shadow": 2}
    effects.sort(key=lambda e: order[e["type"]])

    highlights = []
    for h in data.get("highlights") or []:
        h = dict(h)
        if st.get("marker"):  # parola su riquadro colore accento
            h["background"] = h.get("background") or acc
            h["color"] = h.get("color") or st["marker"]
        else:
            h["color"] = h.get("color") or st.get("hl_color", acc)
        highlights.append(h)

    patch = {
        "font": st["font"], "color": st["color"], "uppercase": st["uppercase"], "effects": effects,
        "letter_spacing": st.get("letter_spacing", 0), "skew": st.get("skew", 0),
        "gradient": st.get("gradient"), "highlights": highlights,
        "box": {"color": acc} if st.get("box") else None,
    }
    return patch
