"""Catalogo delle operazioni: categoria, stabilità, nomi deprecati, riferimento generato.

- **stabile**: nome e parametri non cambiano senza un periodo di deprecazione (vale la promessa della 1.0)
- **sperimentale**: può cambiare o sparire tra una versione e l'altra

Ogni operazione registrata con @op deve comparire qui (lo controlla un test): chi ne aggiunge una deve
decidere subito dove sta e quanto è stabile.

Rigenerare il riferimento:  python -m engine.catalog > docs/OPERAZIONI.md
"""
from __future__ import annotations

import inspect
import sys
import typing

STABLE, EXPERIMENTAL = "stabile", "sperimentale"

CATEGORIES = {
    "documento": "Documento e formato",
    "livelli": "Livelli: posizione, ordine, visibilità",
    "testo": "Testo e tipografia",
    "forme": "Forme e tracciati",
    "foto": "Foto: scontorno, regolazioni, ritocco",
    "effetti": "Effetti, luce e stile",
    "struttura": "Gruppi, tavole e componenti",
    "serie": "Serie, mockup e stampa",
    "arte": "Pittura, incisione e figure",
    "generativo": "Generativo (opzionale, dichiarato)",
    "animazione": "Animazione e video",
}

# nome -> (categoria, stabilità)
CATALOG: dict[str, tuple[str, str]] = {
    # documento
    "set_canvas": ("documento", STABLE),
    "set_light": ("documento", STABLE),
    "import_image": ("documento", STABLE),
    "import_svg": ("documento", STABLE),
    "merge_visible": ("documento", STABLE),
    "judge_svg": ("documento", EXPERIMENTAL),
    # livelli
    "move_layer": ("livelli", STABLE),
    "scale_layer": ("livelli", STABLE),
    "rotate_layer": ("livelli", STABLE),
    "align_layer": ("livelli", STABLE),
    "reorder_layer": ("livelli", STABLE),
    "duplicate_layer": ("livelli", STABLE),
    "delete_layer": ("livelli", STABLE),
    "set_visibility": ("livelli", STABLE),
    "update_layer": ("livelli", STABLE),
    # testo
    "add_text": ("testo", STABLE),
    "apply_text_style": ("testo", STABLE),
    "add_text_on_path": ("testo", STABLE),
    "edit_text_on_path": ("testo", STABLE),
    # forme
    "add_shape": ("forme", STABLE),
    "add_path": ("forme", STABLE),
    "add_arrow": ("forme", STABLE),
    "add_gradient": ("forme", STABLE),
    "combine_paths": ("forme", STABLE),
    "repeat_layer": ("forme", STABLE),
    "add_texture": ("forme", STABLE),
    "vectorize": ("forme", EXPERIMENTAL),
    # foto
    "cutout_subject": ("foto", STABLE),
    "adjust_layer": ("foto", STABLE),
    "enhance_photo": ("foto", STABLE),
    "mask_edit": ("foto", STABLE),
    "select_color": ("foto", STABLE),
    "extract_channel": ("foto", STABLE),
    "retouch": ("foto", STABLE),
    "find_defects": ("foto", STABLE),
    "dodge_burn": ("foto", STABLE),
    "correct_perspective": ("foto", STABLE),
    "gradient_map": ("foto", STABLE),
    "warp_onto": ("foto", EXPERIMENTAL),
    # effetti
    "add_effect": ("effetti", STABLE),
    "clear_effects": ("effetti", STABLE),
    "cast_shadow": ("effetti", EXPERIMENTAL),
    "add_relief": ("effetti", EXPERIMENTAL),
    "halftone": ("effetti", STABLE),
    # struttura
    "group_layers": ("struttura", STABLE),
    "ungroup": ("struttura", STABLE),
    "add_artboard": ("struttura", STABLE),
    "move_artboard": ("struttura", STABLE),
    "duplicate_artboard": ("struttura", STABLE),
    "delete_artboard": ("struttura", STABLE),
    "make_component": ("struttura", STABLE),
    "place_component": ("struttura", STABLE),
    "set_instance_overrides": ("struttura", STABLE),
    "sync_component": ("struttura", STABLE),
    # serie
    "make_variants": ("serie", STABLE),
    "export_print": ("serie", STABLE),
    "add_mockup": ("serie", STABLE),
    "place_on_mockup": ("serie", STABLE),
    "garment_swap": ("serie", EXPERIMENTAL),
    # arte
    "paint_strokes": ("arte", EXPERIMENTAL),
    "oil_paint": ("arte", EXPERIMENTAL),
    "engrave": ("arte", EXPERIMENTAL),
    "add_figure": ("arte", EXPERIMENTAL),
    "figure_from_reference": ("arte", EXPERIMENTAL),
    # generativo
    "generate_image": ("generativo", EXPERIMENTAL),
    "generative_fill": ("generativo", EXPERIMENTAL),
    "refine_figure": ("generativo", EXPERIMENTAL),
    # animazione (sperimentale finché il video non è completo: clip, audio, sottotitoli)
    "set_timeline": ("animazione", EXPERIMENTAL),
    "animate": ("animazione", EXPERIMENTAL),
    "animate_preset": ("animazione", EXPERIMENTAL),
    "stagger": ("animazione", EXPERIMENTAL),
    "clear_animation": ("animazione", EXPERIMENTAL),
}

# Nomi vecchi: funzionano ancora (con un avviso nel risultato) e saranno tolti nella 1.0.
DEPRECATED: dict[str, str] = {
    "reorder": "reorder_layer",
    "adjust": "adjust_layer",
}
REMOVE_IN = "1.0"


def resolve(name: str) -> tuple[str, str | None]:
    """(nome attuale, avviso di deprecazione o None)."""
    new = DEPRECATED.get(name)
    if new:
        return new, f"'{name}' è deprecata: usa '{new}' (il vecchio nome sarà tolto nella {REMOVE_IN})"
    return name, None


def info(name: str) -> dict:
    cat, stab = CATALOG.get(name, ("altro", EXPERIMENTAL))
    return {"category": cat, "stability": stab}


def _type_str(t) -> str:
    if t is inspect.Parameter.empty:
        return "?"
    origin = typing.get_origin(t)
    if origin is typing.Literal:
        return " | ".join(repr(a) for a in typing.get_args(t))
    if origin is typing.Union:
        args = [a for a in typing.get_args(t) if a is not type(None)]
        s = " | ".join(_type_str(a) for a in args)
        return s + " | None" if len(args) < len(typing.get_args(t)) else s
    if origin is not None:
        args = typing.get_args(t)
        base = getattr(origin, "__name__", str(origin))
        return f"{base}[{', '.join(_type_str(a) for a in args)}]" if args else base
    return getattr(t, "__name__", str(t)).replace("typing.", "")


def params(fn) -> list[dict]:
    fn = getattr(fn, "_raw", fn)
    hints = typing.get_type_hints(fn, include_extras=False)
    out = []
    for name, p in inspect.signature(fn).parameters.items():
        if name == "project":
            continue
        out.append({"name": name, "type": _type_str(hints.get(name, p.annotation)),
                    "required": p.default is inspect.Parameter.empty,
                    "default": None if p.default is inspect.Parameter.empty else p.default})
    return out


def overview() -> dict:
    """Per l'agente: operazioni raggruppate per categoria con una riga ciascuna."""
    from . import ops
    groups: dict[str, list] = {k: [] for k in CATEGORIES}
    for name, fn in sorted(ops.OPS.items()):
        cat, stab = CATALOG.get(name, ("altro", EXPERIMENTAL))
        doc = (fn.__doc__ or "").strip().split("\n")[0]
        groups.setdefault(cat, []).append({"op": name, "stability": stab, "summary": doc})
    return {"categories": [{"id": k, "title": CATEGORIES.get(k, k), "ops": v} for k, v in groups.items() if v],
            "deprecated": DEPRECATED, "note": "le operazioni 'sperimentale' possono cambiare tra le versioni"}


def reference_markdown() -> str:
    from . import ops
    from .model import SCHEMA_VERSION
    lines = ["# Operazioni dell'engine (riferimento generato)", "",
             "Generato da `python -m engine.catalog > docs/OPERAZIONI.md`: non modificarlo a mano.", "",
             f"Formato documento: v{SCHEMA_VERSION}. Operazioni: {len(ops.OPS)}.", "",
             "**stabile** = nome e parametri non cambiano senza un periodo di deprecazione; "
             "**sperimentale** = può cambiare tra una versione e l'altra.", ""]
    if DEPRECATED:
        lines += ["Nomi deprecati (ancora accettati, tolti nella " + REMOVE_IN + "): " +
                  ", ".join(f"`{a}` → `{b}`" for a, b in sorted(DEPRECATED.items())), ""]
    by_cat: dict[str, list[str]] = {}
    for name in sorted(ops.OPS):
        by_cat.setdefault(CATALOG.get(name, ("altro",))[0], []).append(name)
    lines.append("## Indice")
    for cat, title in CATEGORIES.items():
        if cat in by_cat:
            lines.append(f"- **{title}**: " + ", ".join(f"[`{n}`](#{n})" for n in by_cat[cat]))
    lines.append("")
    for cat, title in CATEGORIES.items():
        if cat not in by_cat:
            continue
        lines += [f"## {title}", ""]
        for name in by_cat[cat]:
            fn = ops.OPS[name]
            stab = CATALOG[name][1]
            lines += [f"### {name}", "", f"*{stab}*", ""]
            doc = inspect.cleandoc(fn.__doc__ or "")
            lines += [doc, ""]
            ps = params(fn)
            if ps:
                lines += ["| parametro | tipo | predefinito |", "|---|---|---|"]
                for p in ps:
                    d = "**obbligatorio**" if p["required"] else f"`{p['default']!r}`"
                    t = p["type"].replace("|", "\\|")
                    lines.append(f"| `{p['name']}` | {t} | {d} |")
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    sys.stdout.write(reference_markdown())
