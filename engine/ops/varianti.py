"""Varianti in serie (stampa unione)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional
from .. import render as R
from ..project import Project

from .core import OpError, _replace_layer, op
from .lettura import export
from .stampa import _trim_mm


def _read_rows(csv_path: str, project: Project) -> tuple[list[dict], Path]:
    import csv
    p = Path(csv_path).expanduser()
    if not p.is_absolute():
        p = project.resolve(csv_path)
    if not p.exists():
        raise OpError(f"CSV non trovato: {csv_path}")
    raw = p.read_text(encoding="utf-8-sig")
    try:
        dialect = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [dict(r) for r in csv.DictReader(raw.splitlines(), dialect=dialect)]
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items() if k} for r in rows], p.parent

def _apply_row(project: Project, row: dict, base_dir: Path, fit_text: bool, widths: dict) -> list[str]:
    """Applica una riga di dati ai livelli per NOME (o id). Restituisce gli avvisi."""
    doc = project.doc
    W, H = doc.canvas.width, doc.canvas.height
    warns = []
    for key, val in row.items():
        if key.startswith("_"):
            continue  # colonne di servizio (_file = nome del file)
        name, _, field = key.partition(".")
        targets = [l for l in doc.layers if l.name == name or l.id == name]
        if not targets:
            warns.append(f"colonna '{key}': nessun livello si chiama '{name}'")
            continue
        for l in targets:
            f = field or {"text": "text", "image": "src", "shape": "fill", "path": "fill"}.get(l.type)
            if not f or f not in type(l).model_fields:
                warns.append(f"colonna '{key}': il livello '{name}' ({l.type}) non ha '{f or field}'")
                continue
            v: object = val
            if f == "src":
                pth = Path(val).expanduser()
                if not pth.is_absolute():
                    pth = base_dir / pth
                if not pth.exists():
                    warns.append(f"immagine non trovata: {val}")
                    continue
                v = str(pth)
            elif f in ("visible",):
                v = str(val).lower() in ("1", "si", "sì", "true", "yes", "x")
            elif f in ("opacity", "size"):
                v = float(val)
            elif f == "text":
                v = val.replace("\\n", "\n")
            try:
                nl = _replace_layer(project, l.id, {**l.model_dump(), f: v})
            except Exception as e:  # noqa: BLE001
                warns.append(f"colonna '{key}': valore non valido '{val}' ({e})")
                continue
            if f == "text" and fit_text and l.id in widths:
                lw, lh = widths[l.id]
                for _ in range(10):  # il testo lungo si rimpicciolisce finché sta nello spazio del modello
                    b = R.render_layer(nl, project.resolve, W, H)[1].box
                    bw, bh = b[2] - b[0], b[3] - b[1]
                    if bw <= lw + 0.5 and bh <= lh * 1.04 + 0.5:
                        break
                    k = min(lw / max(bw, 1e-6), (lh * 1.04) / max(bh, 1e-6), 0.97)
                    nl = _replace_layer(project, l.id, {**nl.model_dump(), "size": max(4.0, nl.size * k)})
                if nl.size < l.size * 0.999:
                    # stesso centro verticale del modello: il testo ridotto non resta appeso in alto
                    b0 = R.render_layer(l, project.resolve, W, H)[1].box
                    b1 = R.render_layer(nl, project.resolve, W, H)[1].box
                    nl.transform.y += ((b0[1] + b0[3]) - (b1[1] + b1[3])) / 2
                    warns.append(f"'{name}': testo ridotto a {nl.size:.0f} px per stare nello spazio")
            if f == "src" and l.type == "image":
                # la nuova immagine riempie la stessa cornice della vecchia (ritaglio al centro)
                warns.extend(_fit_image_like(project, l, nl))
    return warns

def _fit_image_like(project: Project, old, new) -> list[str]:
    from PIL import Image
    try:
        ow, oh = Image.open(project.resolve(old.src)).size
        nw, nh = Image.open(project.resolve(new.src)).size
    except Exception as e:  # noqa: BLE001
        return [f"immagine illeggibile: {e}"]
    fw, fh = ow * old.transform.scale, oh * old.transform.scale
    s = max(fw / nw, fh / nh)
    t = new.transform
    t.scale = s
    t.x = old.transform.x + (fw - nw * s) / 2
    t.y = old.transform.y + (fh - nh * s) / 2
    return []

@op
def make_variants(project: Project, out: str, rows: Optional[list[dict[str, str]]] = None,
                  csv_path: Optional[str] = None, artboard: Optional[str] = None, fit_text: bool = True,
                  pdf: Optional[str] = None, quality: int = 92, print_pdf: Optional[dict] = None) -> dict:
    """Crea una versione per ogni riga di dati, come la stampa unione: badge con i nomi, attestati, cartellini
    prezzo, post per ogni giocatore. Il progetto fa da MODELLO e resta intatto.
    Dati: csv_path (prima riga = intestazioni; separatore , ; o tab) oppure rows=[{...}, ...].
    Ogni colonna indica un livello per NOME: "nome" cambia il testo di un livello di testo, l'immagine
    (percorso, relativo al CSV) di un livello immagine, il colore di una forma; "nome.campo" sceglie il campo
    (es. "titolo.color", "sfondo.fill", "logo.visible"). Le colonne che iniziano con "_" sono di servizio.
    fit_text: il testo più lungo del modello si rimpicciolisce per stare nello stesso spazio (stessa larghezza e
    stessa altezza: un nome lungo non va a capo sopra la riga sotto).
    out: percorso dei file con segnaposto dalle colonne, es. "export/badge_{nome}.png" ({n} = numero riga);
    artboard: esporta solo quella tavola. pdf: in più, un unico PDF con una pagina per variante.
    print_pdf: in più, un PDF per la tipografia con tutte le varianti, stessi parametri di export_print, es.
    {"path": "export/badge_stampa.pdf", "width_mm": 60, "sheet": "A4"} (impaginate sui fogli con i segni)."""
    import re as _re
    if bool(rows) == bool(csv_path):
        raise OpError("serve csv_path oppure rows (uno dei due)")
    base_dir = project.path
    if csv_path:
        rows, base_dir = _read_rows(csv_path, project)
    if not rows:
        raise OpError("nessuna riga di dati")
    if len(rows) > 2000:
        raise OpError("massimo 2000 varianti per volta")
    original = project.doc
    W, H = original.canvas.width, original.canvas.height
    widths = {}
    for l in original.layers:
        if l.type == "text":
            b = R.render_layer(l, project.resolve, W, H)[1].box
            widths[l.id] = (max(b[2] - b[0], l.max_width or 0), b[3] - b[1])
    region = None
    if artboard:
        try:
            a = original.artboard(artboard)
        except KeyError as e:
            raise OpError(str(e))
        region = (a.x, a.y, a.width, a.height)
    files, warnings, pages = [], {}, []
    try:
        for i, row in enumerate(rows, 1):
            project.doc = original.model_copy(deep=True)
            w = _apply_row(project, row, base_dir, fit_text, widths)
            if w:
                warnings[i] = w
            safe = {k.replace(".", "_"): _re.sub(r"[^\w\- ]+", "", str(v)).strip().replace(" ", "_")[:60] or "x"
                    for k, v in row.items()}
            try:
                target = out.format(n=i, **safe)
            except (KeyError, IndexError) as e:
                raise OpError(f"segnaposto {e} non è una colonna dei dati ({sorted(row)})")
            res = export(project, target, quality=quality, max_bytes=None, artboard=artboard)
            files.append(res["path"])
            if pdf or print_pdf:
                pages.append((project.doc, region or (0, 0, W, H)))
        if pdf:
            from .. import vector
            pp = Path(pdf).expanduser()
            if not pp.is_absolute():
                pp = project.path / pp
            pp.parent.mkdir(parents=True, exist_ok=True)
            vector.export_pdf(project, pp, pages=pages)
        if print_pdf:
            from .. import printing as PR
            pr = dict(print_pdf)
            ppath = Path(pr.pop("path", "export/varianti_stampa.pdf")).expanduser()
            if not ppath.is_absolute():
                ppath = project.path / ppath
            ppath.parent.mkdir(parents=True, exist_ok=True)
            trim = _trim_mm(pages[0][1], pr.pop("width_mm", None), pr.pop("height_mm", None), pr.pop("dpi", 300))
            allowed = {"bleed_mm", "marks", "cmyk", "sheet", "copies", "extend_backgrounds", "gap_mm"}
            if set(pr) - allowed:
                raise OpError(f"print_pdf: campi ammessi path, width_mm, height_mm, dpi, {sorted(allowed)}")
            try:
                stampa = PR.export_print(project, ppath, pages, trim, **pr)
            except ValueError as e:
                raise OpError(str(e))
    finally:
        project.doc = original
    res = {"varianti": len(files), "files": files[:20] + (["..."] if len(files) > 20 else [])}
    if pdf:
        res["pdf"] = str(pp)
    if print_pdf:
        res["stampa"] = stampa
    if warnings:
        res["avvisi"] = {k: v for k, v in list(warnings.items())[:30]}
    return res


# ---------------------------------------------------------------- stampa
