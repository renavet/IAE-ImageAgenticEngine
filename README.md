<h1 align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
  <img src="docs/assets/logo-light.svg" width="560" alt="Image Agentic Engine">
</picture>
</h1>

<p align="center">
<b>Design, one layer at a time.</b> · <b>Il design, un livello alla volta.</b><br>
<a href="https://renavet.github.io/IAE-ImageAgenticEngine/">Website / Sito</a> ·
<a href="docs/OPERAZIONI.md">Operations / Operazioni</a> ·
<a href="CHANGELOG.md">Changelog</a>
</p>

> Click a language to open it. · Clicca su una lingua per aprirla.

<details open>
<summary><h2>🇬🇧 English</h2></summary>

A layered, non-destructive design editor that **AI agents** (via MCP or HTTP) and **people** (web GUI) use on
the same document, live. Posters, social posts and stories, YouTube thumbnails, business cards, print-ready PDFs
and short motion graphics.

An agent should design the way a graphic designer does, with real layers it can move, measure and fix, not by
generating a flat picture. The engine **composes** real photos, text, vector shapes and effects. Generative AI is
optional, always declared in the file, and never needed for the core workflow.

### What it can do

- **Layers as code**: every document is a JSON file (`doc.json`) plus assets. Every edit is an operation with
  undo/redo and a history that records who made it (agent or human).
- **72 operations** in 11 categories:
  - text and typography
  - shapes and paths, with booleans, repeats and symmetry
  - photo cutout and classic retouching without generated pixels
  - effects
  - groups, artboards and reusable components
  - CSV mail merge
  - print export: mm, bleed, crop marks, CMYK
  - animation

  Generated reference: [docs/OPERAZIONI.md](docs/OPERAZIONI.md).
- **A designer's eye for the agent**:
  - `look`: a render annotated with layer ids, with zoom on details
  - `eye`: finds near-misalignments of a few pixels and gives the exact fix; also checks uneven spacing and margins, type scale, tangents, visual balance and palette
  - `critique`: an overall score
  - `compare`: shows alternatives side by side without applying them
  - `try_ops`, and an atomic `batch` with references between steps
- **Vector output**: PDF and SVG with real text and paths, plus JPG/PNG.
- **Motion**: keyframes with easing, 17 presets, staggered entrances, filmstrips, export to MP4/WEBM/GIF/MOV.
- **Fast web GUI**: incremental rendering, keyboard shortcuts, live updates while the agent works.

### Install

Python 3.10+ on Linux, macOS or Windows.

```bash
git clone https://github.com/renavet/IAE-ImageAgenticEngine.git && cd IAE-ImageAgenticEngine
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[all,dev]"        # or just: pip install -e .
python -m engine.models            # optional: download the vision models now (otherwise on first use)
python -m pytest -q
```

Extras:
- `cutout`: subject cutout with rembg
- `video`: bundled ffmpeg
- `all`: both of the above
- `dev`: tests
- `gui-test`: browser tests with Playwright

CMYK print export needs Ghostscript on the system. The optional generative features talk to a local
ComfyUI/Automatic1111, or to a cloud API only with explicit consent.

### Run

```bash
python -m engine.server --project projects/demo.iae
```

Open http://127.0.0.1:8765/. The project is created if it does not exist. Press `?` in the editor for shortcuts.

**Security:** the server listens only on 127.0.0.1 and can read and write files on your machine. Do not expose it
on a network.

### Connect an agent (MCP)

Start the server first, then point your MCP client at `python -m engine.mcp_server`. The MCP server talks to the
HTTP server, so the GUI and the agent edit the same document and you see the agent's changes live.

Claude Code:

```bash
claude mcp add iae -- /path/to/IAE-ImageAgenticEngine/.venv/bin/python -m engine.mcp_server
```

Claude Desktop or any MCP client:

```json
{ "mcpServers": { "iae": { "command": "/path/to/.venv/bin/python", "args": ["-m", "engine.mcp_server"] } } }
```

Try: *"Read the designer playbook, then make an Instagram post for a winter festival. Try three layouts with
compare, pick the best, check it with eye and export PNG and PDF."*

### Examples

No third-party images needed:

```bash
python examples/locandina_da_zero.py   # a poster from code, checked and fixed with `eye`, PNG + vector PDF
python examples/biglietto_animato.py   # an animated greeting card, GIF + MP4
python tools/build_site.py             # every image of the website, made by the engine
```

### Compatibility

- **Project format** is versioned (`doc.json` → `version`, now 1). Older projects are upgraded when opened, and
  the original is kept as `doc.v0.json`. A project from a newer engine is refused, not overwritten. Saves are
  atomic; the previous save stays in `doc.json.bak`. Bulk check or upgrade:
  `python -m engine.migrate projects/*.iae [--write]`.
- **Operations** are *stable* (name and parameters change only after a deprecation period) or *experimental*
  (generative, figures, painting filters, animation). Deprecated names keep working with a warning until 1.0:
  `reorder` → `reorder_layer`, `adjust` → `adjust_layer`.

### Project layout

```
engine/        document model, renderer, server, MCP server, vision, print, motion
engine/ops/    operations, one module per category; catalog.py classifies them
gui/           web GUI (plain JS, no build step)
docs/          website (GitHub Pages) and the generated operation reference
examples/      runnable examples
tools/         build_site.py
tests/         engine, server, MCP and GUI tests
```

### Known limitations

- Mostly tested on Linux. Windows and macOS run in CI but have seen little real use.
- The optional generative features need a GPU; 6 GB is the bare minimum.
- Video is young: no video clips or audio as layers yet.
- The editor's interface and the operation reference are in Italian.

### Roadmap to 1.0

Freeze the operation API, a benchmark of real design briefs rated by human designers, richer typography (text in
shapes, columns, widows and orphans), video clips/audio/subtitles, easier installers. What changed in each
version: [CHANGELOG.md](CHANGELOG.md).

</details>

<details>
<summary><h2>🇮🇹 Italiano</h2></summary>

Editor di design a livelli, non distruttivo, che usano **sia un agente AI** (via MCP o HTTP) **sia una persona**
(GUI web), sullo stesso documento e in tempo reale. Locandine, post e storie social, copertine YouTube, biglietti
da visita, PDF pronti per la tipografia e brevi animazioni.

L'idea: un agente deve progettare come un grafico, con livelli veri da spostare, misurare e correggere, non
generando un'immagine piatta. L'engine **compone** foto reali, testo, forme vettoriali ed effetti. Il generativo è
facoltativo, sempre dichiarato nel file, e non serve al flusso principale.

### Cosa sa fare

- **Livelli come codice**: ogni documento è un file JSON (`doc.json`) più le risorse. Ogni modifica è
  un'operazione con annulla/ripristina e una cronologia che registra chi l'ha fatta (agente o persona).
- **72 operazioni** in 11 categorie:
  - testo e tipografia
  - forme e tracciati, con booleane, ripetizioni e simmetrie
  - scontorno e ritocco classico senza pixel generati
  - effetti
  - gruppi, tavole e componenti riutilizzabili
  - stampa unione da CSV
  - export per la tipografia: mm, abbondanza, segni di taglio, CMYK
  - animazione

  Riferimento generato: [docs/OPERAZIONI.md](docs/OPERAZIONI.md).
- **L'occhio del grafico per l'agente**:
  - `look`: render con l'id dei livelli e zoom sui dettagli
  - `eye`: trova i quasi-allineamenti di pochi pixel e dà la correzione esatta; controlla anche spaziature e margini irregolari, scala tipografica, tangenze, equilibrio e palette
  - `critique`: un punteggio complessivo
  - `compare`: alternative a confronto senza applicarle
  - `try_ops`, e un `batch` atomico con riferimenti tra passi
- **Uscita vettoriale**: PDF e SVG con testo e tracciati veri, oltre a JPG/PNG.
- **Video**: keyframe con easing, 17 movimenti pronti, ingressi a cascata, fogli di fotogrammi, export
  MP4/WEBM/GIF/MOV.
- **GUI web veloce**: render incrementale, scorciatoie da tastiera, aggiornamenti in diretta mentre lavora
  l'agente.

### Installazione

Python 3.10+ su Linux, macOS o Windows.

```bash
git clone https://github.com/renavet/IAE-ImageAgenticEngine.git && cd IAE-ImageAgenticEngine
python -m venv .venv
source .venv/bin/activate          # fish: source .venv/bin/activate.fish · Windows: .venv\Scripts\activate
pip install -e ".[all,dev]"        # oppure solo: pip install -e .
python -m engine.models            # facoltativo: scarica ora i modelli di visione (altrimenti al primo uso)
python -m pytest -q
```

Extra:
- `cutout`: scontorno con rembg; al primo uso scarica `isnet-general-use`, circa 180 MB
- `video`: ffmpeg incluso
- `all`: entrambi i precedenti
- `dev`: test
- `gui-test`: test della GUI con Playwright

Il CMYK per la tipografia richiede Ghostscript nel sistema. Il generativo facoltativo usa ComfyUI/Automatic1111
in locale, oppure un'API cloud solo con consenso esplicito.

I modelli di visione (volti, persone, pose) non sono nel repo. Si cercano, nell'ordine:
1. nella cartella `models/`
2. in `IAE_MODELS_DIR`
3. nella cache utente

Se mancano si scaricano dalla OpenCV Zoo, verificandone l'hash.

### Avvio

```bash
python -m engine.server --project progetti/demo.iae
```

Apri http://127.0.0.1:8765/. Il progetto viene creato se non esiste. Nell'editor premi `?` per le scorciatoie.

**Sicurezza:** il server ascolta solo su 127.0.0.1 e può leggere e scrivere file sul computer. Non esporlo in rete.

### Collegare un agente (MCP)

Avvia prima il server, poi collega il client MCP a `python -m engine.mcp_server`. Il server MCP parla con il server
HTTP, quindi GUI e agente lavorano sullo stesso documento e vedi le modifiche dell'agente in tempo reale.

Claude Code:

```bash
claude mcp add iae -- ~/IAE-ImageAgenticEngine/.venv/bin/python -m engine.mcp_server
```

App desktop di Claude (Impostazioni → Sviluppatore → Modifica configurazione) o qualunque client MCP:

```json
{ "mcpServers": { "iae": { "command": "/percorso/.venv/bin/python", "args": ["-m", "engine.mcp_server"] } } }
```

Prova: *"Leggi il designer playbook, poi fammi un post Instagram per un festival d'inverno. Prova tre
impaginazioni con compare, scegli la migliore, controllala con eye ed esporta PNG e PDF."*

### Esempi

Senza immagini di terzi:

```bash
python examples/locandina_da_zero.py   # locandina dal codice, controllata e corretta con `eye`, PNG + PDF vettoriale
python examples/biglietto_animato.py   # biglietto animato, GIF + MP4
python tools/build_site.py             # tutte le immagini del sito, fatte dall'engine
```

### Compatibilità

- **Il formato dei progetti** ha una versione (`doc.json` → `version`, ora 1). I progetti vecchi si aggiornano
  all'apertura e l'originale resta come `doc.v0.json`. Un progetto di un engine più recente viene rifiutato, non
  sovrascritto. Il salvataggio è atomico: quello precedente resta in `doc.json.bak`. Per controllare o aggiornare
  in blocco: `python -m engine.migrate progetti/*.iae [--write]`.
- **Le operazioni** sono *stabili* (nome e parametri cambiano solo dopo un periodo di deprecazione) o
  *sperimentali* (generativo, figure, filtri pittorici, animazione). I nomi deprecati funzionano con un avviso
  fino alla 1.0: `reorder` → `reorder_layer`, `adjust` → `adjust_layer`.

### Struttura

```
engine/        modello del documento, renderer, server, server MCP, visione, stampa, video
engine/ops/    operazioni, un modulo per categoria; catalog.py le classifica
gui/           GUI web (JS semplice, senza build)
docs/          sito (GitHub Pages) e riferimento generato delle operazioni
examples/      esempi eseguibili
tools/         build_site.py
tests/         test di motore, server, MCP e GUI
```

Un progetto è una cartella:

```
demo.iae/
  doc.json        il documento (la "verità"), con la versione del formato
  doc.json.bak    il salvataggio precedente
  history.jsonl   ogni operazione, con autore (agent / human)
  assets/         foto originali e maschere
  export/
```

### Limiti noti

- Provato soprattutto su Linux. Windows e macOS girano nei test automatici ma sono poco usati.
- Il generativo facoltativo richiede una GPU; 6 GB sono il minimo indispensabile.
- Il video è agli inizi: mancano clip video e audio come livelli.

### Verso la 1.0

API delle operazioni congelata, un banco di prova con brief reali valutati da grafici, tipografia più ricca (testo
dentro forme, colonne, vedove e orfane), clip video, audio e sottotitoli, installazione più semplice. Le novità di
ogni versione sono in [CHANGELOG.md](CHANGELOG.md).

</details>
