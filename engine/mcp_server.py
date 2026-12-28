"""Server MCP: espone le operazioni dell'engine agli agenti (Claude, ecc.).

È un client sottile del server HTTP, così agente e GUI condividono lo stesso documento
e la GUI vede in tempo reale cosa fa l'agente.

Avvio (lo lancia il client MCP via stdio):  python -m engine.mcp_server
Variabile IAE_URL (default http://127.0.0.1:8765).
"""
from __future__ import annotations

import inspect as _inspect
import json
import os
import typing

import logging

import httpx

try:  # mcp >= 2
    from mcp.server.mcpserver import Image, MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server, Image  # type: ignore

from . import ops

logging.getLogger("httpx").setLevel(logging.WARNING)

URL = os.environ.get("IAE_URL", "http://127.0.0.1:8765")
AUTHOR = os.environ.get("IAE_AUTHOR", "agent")

INSTRUCTIONS = """Editor di design a livelli, non distruttivo: copertine, post e storie social, banner, loghi,
merchandising (mockup di magliette, felpe, tazze, shopper, cappellini, poster, borracce).
Di base non genera pixel: componi foto reali, testo (anche lungo curve: add_text_on_path), tracciati vettoriali,
forme, gradienti ed effetti. Esporta JPG/PNG e PDF/SVG vettoriali.
Modulo generativo (generative_fill, generate_image): solo come ultima risorsa, per ciò che non esiste nella
foto; ogni livello generato è dichiarato. Motori locali (comfyui, a1111) o cloud (openai): per il cloud chiedi
sempre prima all'utente, perché l'immagine esce dal computer (confirm_cloud=true solo dopo il suo sì).
Controlla i motori disponibili con `generative_status`.
Pittura e illustrazione: una sola luce per la scena (set_light), volume sulle sagome piatte (add_relief), ombre
portate coerenti (cast_shadow), e alla fine paint_strokes per ridipingere a pennellate con punti focali.
Foto: correct_perspective (verticali che convergono), enhance_photo (rumore, ombre, contrasto locale, colore),
poi per uno stile: gradient_map (poster, duotoni), halftone (retino), engrave (incisione), paint_strokes (quadro).
Figure umane: add_figure (manichino 3D in posa, marmo/legno/argilla/bronzo o dipinto con veste), poi
facoltativi figure_from_reference (statua o dipinto di pubblico dominio deformato sulla posa) e refine_figure
(rifinitura generativa dichiarata, parte dalla figura; se ComfyUI ha un ControlNet depth la posa è tenuta
dalla profondità del manichino e si può usare strength 0.7-0.85).
Struttura: group_layers raggruppa (poi move_layer/scale_layer/rotate_layer/align_layer/duplicate_layer/
delete_layer sul gruppo agiscono su tutti, ungroup scioglie); make_component fa di un gruppo un componente,
place_component ne piazza istanze (overrides per testo/colori propri), sync_component aggiorna tutte le istanze
dopo una modifica all'originale. add_artboard aggiunge tavole (fronte/retro, carosello, formati);
duplicate_artboard copia una tavola anche in un altro formato; export(..., artboard="nome" o "all") esporta
una tavola o tutte (PDF = una pagina per tavola); align_layer(..., artboard=...) allinea dentro la tavola.
Disegnare con il codice: se scrivi tu un SVG (icona, logo, illustrazione), passalo prima a judge_svg (con
reference se devi ricreare un'immagine): ti dice se è valido, cosa il motore non disegna, il punteggio e le
critiche per zona con i colori giusti; correggi e ripeti finché il punteggio smette di salire, poi import_svg.
Video (motion design): set_timeline(duration, fps), poi animate_preset sui livelli (fade_in, slide_in_*, pop_in,
typewriter, ken_burns sullo sfondo...), stagger per le cascate (elenchi, cast, parole), animate per keyframe su
misura (dx, dy, scale, rotation, opacity, blur, reveal con easing back_out/elastic_out/bounce_out...).
Controlla con filmstrip e render_frame, poi export .mp4 (social), .webm, .gif, .mov (trasparente).
Regole: ingressi 0,4-0,8 s, uscite più brevi, una cosa per volta in ordine di gerarchia, il messaggio
leggibile fermo per almeno 1,5-2 s, ultima schermata (logo/call to action) tenuta 1-2 s.
Serie e stampa: make_variants crea una versione per ogni riga di un CSV o di rows (colonne = nomi dei livelli,
"nome.campo" per colore/visibilità; testo lungo ridotto da solo; un file per riga, PDF unico, print_pdf per la
tipografia). export_print fa il PDF per la tipografia: formato in mm, abbondanza (sfondi allargati da soli),
segni di taglio, CMYK con controllo dei colori fuori gamma, più copie su A4/A3 (sheet).
Forme: combine_paths (unisci/sottrai/interseca/escludi tra tracciati, forme e testi: es. cerchio meno scritta)
e repeat_layer (motivo a griglia/mattoni/mezza caduta dentro una zona, copie radiali per rosoni e loghi
circolari, simmetria: disegna metà e specchia). Producono un solo livello, vettoriale se possibile.
Ritocco senza generativo: find_defects trova fili/cavi o macchioline (non indovinare i pixel), retouch li
toglie (heal = pennello correttivo, clone, fill) su un livello separato; dodge_burn schiarisce/scurisce a zone;
adjust.curves = curve per canale; blend ha i 16 metodi di fusione (soft_light, color, luminosity...). Per oggetti
grandi su fondi strutturati retouch avvisa: lì serve generative_fill, dichiarato.
Vettoriale: import_svg per un SVG (anche scritto da te: logo, icona) che diventa livelli modificabili;
vectorize per trasformare una foto o un disegno in tracciati vettoriali (export .svg/.pdf); con
remove_background=true resta solo il soggetto, pronto per place_on_mockup. In paint_strokes
refine aggiunge pennellate che avvicinano al modello, relax corregge quelle già stese; guarda errore_medio.
Il documento è condiviso con una persona che lo vede e lo modifica in una GUI.

Metodo consigliato (da grafico senior: leggi `designer_playbook` una volta per sessione):
0. All'inizio di un lavoro leggi `design_guide` (regole del formato).
1. `look` (immagine con gli id dei livelli sugli ingombri) e `inspect` per i numeri.
2. Concept: con `compare` prova 2-4 impostazioni diverse senza applicarle, scegli guardando il foglio.
3. Applica con `batch` (più operazioni, un solo annulla; "$0.layer_id" = id creato al passo 0).
   `try_ops` fa vedere una modifica rischiosa senza applicarla.
4. Rifinisci: `eye` (quasi-allineamenti con il dx/dy esatto, spaziature, margini, scala tipografica,
   tangenze, equilibrio, palette), `look region=[x0,y0,x1,y1]` per lo zoom sui dettagli.
5. `critique` + `preview` alla misura reale; correggi alta e media.
6. Se la persona ha spostato o cambiato qualcosa (vedi `history`, autore "human"), rispetta la sua scelta.

Coordinate in pixel del canvas, origine in alto a sinistra. Per un lavoro nuovo: open_project con un
`profile` (vedi `profiles`), che imposta misure e zone coperte dall'interfaccia.
Ricetta tipica: import_image -> cutout_subject -> adjust sullo sfondo (blur 15-25, brightness -30) ->
stroke bianco + drop_shadow sul soggetto -> add_text con uno stile (text_styles) in una zona libera."""

mcp = _Server("image-agentic-engine", instructions=INSTRUCTIONS)
_client = httpx.Client(base_url=URL, timeout=120)


def _post(path: str, payload: dict) -> dict:
    try:
        r = _client.post(path, json=payload)
    except httpx.ConnectError:
        return {"ok": False, "error": f"server dell'engine non raggiungibile su {URL}: avvialo con "
                                      f"`python -m engine.server`"}
    return r.json()


def _get(path: str, **params):
    try:
        r = _client.get(path, params=params)
    except httpx.ConnectError:
        return {"ok": False, "error": f"server dell'engine non raggiungibile su {URL}"}
    return r


# ---------------------------------------------------------------- operazioni (generate dal registro)


def _make_tool(name: str, fn):
    raw = fn._raw
    hints = typing.get_type_hints(raw)
    params = []
    for pname, p in list(_inspect.signature(raw).parameters.items())[1:]:  # salta `project`
        params.append(p.replace(annotation=hints.get(pname, typing.Any)))

    def tool(**kwargs):
        clean = {k: v for k, v in kwargs.items()}
        return json.dumps(_post("/api/op", {"op": name, "params": clean, "author": AUTHOR}), ensure_ascii=False)

    tool.__signature__ = _inspect.Signature(params, return_annotation=str)
    tool.__annotations__ = {p.name: p.annotation for p in params} | {"return": str}
    tool.__name__ = name
    tool.__doc__ = raw.__doc__
    return tool


from . import catalog as _catalog

for _name, _fn in ops.OPS.items():
    _desc = (_fn.__doc__ or _name).strip()
    if _catalog.info(_name)["stability"] == _catalog.EXPERIMENTAL:
        _desc = "[sperimentale] " + _desc
    mcp.add_tool(_make_tool(_name, _fn), name=_name, description=_desc)


@mcp.tool()
def catalog() -> str:
    """Tutte le operazioni raggruppate per categoria (documento, livelli, testo, forme, foto, effetti, struttura,
    serie, arte, generativo, animazione), una riga ciascuna, con la stabilità. Utile per orientarsi."""
    return json.dumps(_catalog.overview(), ensure_ascii=False)


# ---------------------------------------------------------------- strumenti di lettura


@mcp.tool()
def inspect() -> str:
    """Stato del documento in numeri: livelli con bbox, volti, zone libere per il testo, avvisi."""
    r = _get("/api/inspect")
    return r.text if hasattr(r, "text") else json.dumps(r)


def _img(r, fmt="jpeg"):
    if isinstance(r, dict):
        raise RuntimeError(r["error"])
    if r.status_code >= 400:
        try:
            raise RuntimeError(r.json().get("error", r.text))
        except ValueError:
            raise RuntimeError(r.text)
    return Image(data=r.content, format=fmt)


def _post_raw(path: str, payload: dict):
    try:
        return _client.post(path, json=payload)
    except httpx.ConnectError:
        return {"ok": False, "error": f"server dell'engine non raggiungibile su {URL}"}


@mcp.tool()
def render_preview(scale: float = 0.5) -> Image:
    """Immagine renderizzata del documento (scale 0.5 = metà larghezza). JPEG: leggera e veloce."""
    w = _get("/api/doc")
    width = 0
    if not isinstance(w, dict):
        width = max(64, int(w.json()["doc"]["canvas"]["width"] * max(0.05, min(scale, 2.0))))
    return _img(_get("/api/view.jpg", w=width, q=85))


@mcp.tool()
def look(width: int = 900, region: list[float] | None = None, labels: bool = True, guides: bool = True,
         grid: int = 0) -> Image:
    """Guarda il lavoro come un grafico al computer: render con l'id di ogni livello sul suo ingombro,
    guide condivise (verde acqua) e quasi-allineamenti (riquadro rosso). region=[x0,y0,x1,y1] in pixel
    canvas = zoom su un dettaglio (bordi di scontorni, kerning, incroci). grid=6 o 12 mostra le colonne."""
    params = {"width": width, "labels": labels, "guides": guides, "grid": grid}
    if region:
        params["region"] = ",".join(str(v) for v in region)
    return _img(_get("/api/look", **params))


@mcp.tool()
def eye() -> str:
    """Misure da grafico pignolo: elementi con ingombri, guide condivise, quasi-allineamenti (con la mossa
    esatta da fare), pile con spaziature diverse, margini opposti sbilanciati, scala tipografica,
    tangenze/sovrapposizioni, baricentro del peso visivo, palette del risultato. Ogni problema ha la correzione."""
    r = _get("/api/eye")
    return r.text if hasattr(r, "text") else json.dumps(r)


@mcp.tool()
def batch(steps: list[dict]) -> str:
    """Più operazioni in una volta: [{"op": "add_text", "params": {...}}, {"op": "add_effect", "params":
    {"layer_id": "$0.layer_id", ...}}]. O riescono tutte o il documento resta com'era; un solo annulla.
    "$N.campo" = campo del risultato del passo N (da 0). Molto più veloce di tante chiamate singole."""
    return json.dumps(_post("/api/batch", {"steps": steps, "author": AUTHOR}), ensure_ascii=False)


@mcp.tool()
def try_ops(steps: list[dict], width: int = 900) -> Image:
    """Come batch ma NON applica niente: mostra come verrebbe. Per giudicare una modifica prima di farla."""
    return _img(_post_raw("/api/try", {"steps": steps, "width": width}))


@mcp.tool()
def compare(variants: list[dict], width: int = 480) -> Image:
    """Foglio di confronto tra alternative, senza applicarle: variants = [{"label": "titolo in alto",
    "steps": [...]}, ...]. La casella 0 è lo stato attuale. Usalo per i concept (2-4 impostazioni
    diverse) e per scelte di colore, font, posizione. Poi applica la vincente con batch."""
    return _img(_post_raw("/api/compare", {"variants": variants, "width": width}))


@mcp.tool()
def render_frame(t: float = 0.0, width: int = 900) -> Image:
    """Video: il fotogramma all'istante t (secondi)."""
    return _img(_get("/api/frame.jpg", t=t, w=width))


@mcp.tool()
def filmstrip(n: int = 8, width: int = 260, start: float = 0.0, end: float | None = None) -> Image:
    """Video: n fotogrammi equidistanti in un foglio (con l'istante sopra ciascuno). È il modo per giudicare
    tempi, ingressi e cascate senza guardare il video. Poi export("export/video.mp4")."""
    params = {"n": n, "width": width, "start": start}
    if end is not None:
        params["end"] = end
    return _img(_get("/api/filmstrip", **params))


@mcp.tool()
def designer_playbook() -> str:
    """Il metodo di un grafico senior applicato all'engine: brief, concept a confronto, griglia, gerarchia,
    tipografia, colore, rifinitura da pignolo. Leggilo una volta all'inizio della sessione."""
    from pathlib import Path
    return (Path(__file__).with_name("playbook.md")).read_text(encoding="utf-8")


@mcp.tool()
def get_document() -> str:
    """JSON completo del documento (tutti i campi di tutti i livelli)."""
    r = _get("/api/doc")
    return r.text if hasattr(r, "text") else json.dumps(r)


@mcp.tool()
def history(limit: int = 30) -> str:
    """Ultime operazioni con autore ("agent" o "human")."""
    r = _get("/api/history", limit=limit)
    return r.text if hasattr(r, "text") else json.dumps(r)


@mcp.tool()
def undo() -> str:
    """Annulla l'ultima operazione."""
    return json.dumps(_post("/api/undo", {"author": AUTHOR}))


@mcp.tool()
def redo() -> str:
    """Ripristina l'operazione annullata."""
    return json.dumps(_post("/api/redo", {"author": AUTHOR}))


@mcp.tool()
def open_project(path: str, profile: str | None = None, width: int = 1280, height: int = 720,
                 background: str = "#000000") -> str:
    """Apre un progetto .iae (lo crea se non esiste). Per un nuovo lavoro indica il `profile`
    (vedi `profiles`): imposta misure, zone coperte dall'interfaccia, critica e anteprima giuste."""
    return json.dumps(_post("/api/project/open", {"path": path, "create": True, "width": width, "profile": profile,
                                                  "height": height, "background": background}))


@mcp.tool()
def profiles() -> str:
    """Formati disponibili (social, YouTube, banner) con misure e note di design."""
    r = _get("/api/profiles")
    return r.text if hasattr(r, "text") else json.dumps(r)


@mcp.tool()
def export(path: str, quality: int = 90) -> str:
    """Esporta in base all'estensione: .jpg/.png, oppure .pdf/.svg vettoriali (testo vero, scalabile, per
    stampa o per altri programmi), oppure video .mp4/.webm/.gif/.mov se c'è una timeline. Percorso relativo =
    dentro il progetto."""
    return json.dumps(_post("/api/export", {"path": path, "quality": quality}))


@mcp.tool()
def generative_status() -> str:
    """Quali motori generativi sono configurati o raggiungibili (ComfyUI, A1111 locali; OpenAI cloud) e quale
    è il predefinito. Non genera niente."""
    r = _get("/api/generative/status")
    return r.text if hasattr(r, "text") else json.dumps(r)


@mcp.tool()
def critique() -> str:
    """Valutazione da grafico: punteggio 0-100 e problemi (alta/media/bassa) con la correzione da fare.
    Usala dopo ogni gruppo di modifiche e correggi i problemi alta e media."""
    r = _get("/api/critique")
    return r.text if hasattr(r, "text") else json.dumps(r)


@mcp.tool()
def preview() -> Image:
    """Il lavoro come lo vedrà il pubblico, secondo il profilo: copertine YouTube a 360 e 168 px; social
    alla larghezza di un telefono, accanto alla versione con le zone coperte dall'interfaccia.
    È il modo giusto per giudicare leggibilità e impatto."""
    r = _get("/api/thumbs.png")
    if isinstance(r, dict):
        raise RuntimeError(r["error"])
    return Image(data=r.content, format="png")


@mcp.tool()
def detect_pose(layer_id: str) -> str:
    """Persone in una foto con 33 punti del corpo (naso, occhi, spalle, gomiti, polsi, anche, ginocchia...)
    in coordinate canvas, con visibilità 0..1. sx/dx sono della persona. Serve per posizionare elementi
    rispetto al corpo e per garment_swap."""
    r = _get("/api/poses", layer_id=layer_id)
    return r.text if hasattr(r, "text") else json.dumps(r)


@mcp.tool()
def text_styles() -> str:
    """Stili tipografici pronti per add_text(style=...) e apply_text_style."""
    r = _get("/api/styles")
    return r.text if hasattr(r, "text") else json.dumps(r)


@mcp.tool()
def design_guide(profile: str | None = None) -> str:
    """Principi di design + regole specifiche del formato. Leggila all'inizio di un nuovo lavoro."""
    r = _get("/api/design_guide", **({"profile": profile} if profile else {}))
    return r.json()["guide"] if hasattr(r, "json") else json.dumps(r)


@mcp.tool()
def export_formats(formats: list[str] = ["instagram_post", "instagram_story"]) -> str:
    """Adatta ed esporta in altri formati (profili come instagram_story, tiktok, linkedin_post, o rapporti
    16:9, 1:1, 4:5, 9:16). Ogni formato diventa un progetto fratello (nome_<profilo>.iae) da rifinire:
    aprilo con open_project per sistemarlo."""
    return json.dumps(_post("/api/formats", {"formats": formats}), ensure_ascii=False)


def main():
    mcp.run()


if __name__ == "__main__":
    main()
