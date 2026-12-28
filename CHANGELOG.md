# Cronologia delle versioni

Le novità di ogni versione, dalla più recente.

## v0.22 — codice e installazione da progetto pubblico

- `engine/ops.py` diviso nel pacchetto `engine/ops/` (un modulo per categoria), stessa API
- extra opzionali (`cutout`, `video`, `all`, `dev`, `gui-test`), comandi `iae-server`, `iae-mcp`, `iae-migrate`, `iae-models`
- modelli di visione scaricati al primo uso con verifica SHA-256
- GitHub Actions su Linux, Windows e macOS; test di server, MCP e GUI con un browser vero
- esempi senza immagini di terzi; README bilingue; landing page in `docs/` fatta con l'engine
- export SVG: i livelli con opacità o modo di fusione non spariscono più

## v0.21 — formato versionato e catalogo stabile

- `doc.json` alla v1 con migrazioni automatiche e copia dell'originale; salvataggio atomico con `doc.json.bak`
- catalogo delle operazioni: categorie, stabile/sperimentale, nomi deprecati (`reorder` → `reorder_layer`,
  `adjust` → `adjust_layer`), riferimento generato in `docs/OPERAZIONI.md`

## Versioni precedenti

### Occhio da grafico, GUI veloce, primi video (v0.20)

**Per l'agente (MCP)**
- `batch`: più operazioni in una chiamata, tutte o nessuna, un solo annulla; `"$0.layer_id"` riprende un valore
  dal risultato di un passo precedente.
- `try_ops` mostra una modifica senza applicarla; `compare` mette 2-4 alternative in un foglio di confronto
  (la casella 0 è lo stato attuale) per scegliere un concept prima di rifinire.
- `look`: render con l'id di ogni livello sul suo ingombro, guide condivise e quasi-allineamenti in rosso;
  `region=[x0,y0,x1,y1]` fa lo zoom su un dettaglio, `grid=12` mostra le colonne.
- `eye`: quasi-allineamenti di pochi pixel (con la mossa esatta), pile con spaziature diverse, margini opposti
  sbilanciati, scala tipografica, tangenze e sovrapposizioni, baricentro del peso visivo, palette. Gli stessi
  controlli entrano in `critique`.
- `designer_playbook`: il metodo di un grafico senior (brief, concept a confronto, griglia, gerarchia,
  tipografia, colore, rifinitura).

**GUI**
- Un solo render per revisione condiviso da anteprima, `inspect` e critica; anteprima JPEG alla misura dello
  schermo; la risposta di un'operazione porta già il documento.
- Render incrementale: se cambia un solo livello si riparte dalla composizione già pronta sotto di lui, e uno
  spostamento di pixel interi riusa il ritaglio del livello (effetti compresi). Sul poster di prova
  un'operazione passa da circa 1,6 s a circa 0,2 s tra gesto e immagine nuova.
- Critica e cronologia calcolate dopo una pausa e solo se i pannelli sono aperti; frecce accumulate in una sola
  operazione; menu "Aggiungi"; scorciatoie (`?` per l'elenco), zoom con `+`/`-`/`0`.

**Video**
- `set_timeline(duration, fps)`, `animate` (keyframe con easing), `animate_preset` (fade, slide, pop, zoom,
  spin, drop, blur, typewriter, ken burns, pulse, shake, float), `stagger` per le cascate, `clear_animation`.
- `filmstrip` e `render_frame` per controllare il movimento; export `.mp4`, `.webm`, `.gif`, `.mov`
  (trasparente) con ffmpeg. Nella GUI compare una barra con riproduzione e scorrimento.

### Disegnare con il codice: SVG giudicati dal motore (v0.19)

- `judge_svg(svg | path, reference)`: rende l'SVG con il motore, dice se è valido e cosa non sappiamo
  disegnare; con un riferimento misura colore, struttura, contorni e copertura dei colori e scrive le critiche
  a parole per zona ("a metà a destra: manca una forma di colore #F08C28"); senza, usa la critica di design.
  Punteggio 0-100 e `feedback` pronto da rimandare a un modello. Non tocca il progetto.
- `progetti/svg_ai/ciclo_svg.py`: un modello locale con Ollama (default `qwen2.5-coder:7b`) propone più SVG,
  il giudice sceglie il migliore e gli rimanda le critiche finché il punteggio sale; foglio dei progressi e,
  con `--progetto`, import del migliore come livelli vettoriali. `--visivo` per i modelli che vedono il
  riferimento, `--finto` per provare il ciclo senza modello.

### Varianti in serie e stampa (v0.18)

- `make_variants(out, csv_path | rows)`: come la stampa unione. Ogni colonna è il NOME di un livello
  (testo, immagine relativa al CSV, colore di una forma) o `nome.campo` (`titolo.color`, `logo.visible`);
  `_colonne` di servizio per i nomi dei file (`out="export/badge_{_file}.png"`). Il testo più lungo del
  modello si rimpicciolisce per stare nello stesso spazio (larghezza e altezza) e resta centrato. Il
  progetto non viene modificato. `pdf=` un PDF con tutte; `print_pdf={...}` il PDF per la tipografia.
- `export_print(path, width_mm, artboard, bleed_mm=3, marks, cmyk, sheet, copies, gap_mm)`: PDF vettoriale
  con formato in mm, abbondanza (rettangoli di sfondo che toccano il bordo allargati da soli, foto al
  bordo segnalate), segni di taglio, conversione CMYK con Ghostscript (`sudo apt install ghostscript` se
  manca) e controllo dei colori che in stampa cambiano; `sheet="A4"` impagina più copie o varianti.
- Esempio: `progetti/varianti/badge_demo.py`.

### Gruppi, tavole e componenti (v0.17)

- **Gruppi**: `group_layers`, `ungroup`; spostare, scalare, ruotare (`rotate_layer`), allineare, duplicare,
  riordinare, nascondere ed eliminare un gruppo agisce su tutti i membri; opacità del gruppo moltiplicata,
  gruppi annidabili. Nella GUI: membri rientrati, clic = gruppo, secondo clic = livello dentro.
- **Tavole**: `add_artboard` (si dispongono da sole, il canvas si allarga), `move_artboard`,
  `duplicate_artboard` (anche in un altro formato, con contenuti riadattati), `delete_artboard`;
  `export(path, artboard="nome" | "all")`: un file per tavola, oppure PDF con una pagina per tavola.
- **Componenti**: `make_component` (da un gruppo), `place_component` (istanze con posizione, scala e
  `overrides` per testo e colori), `set_instance_overrides`, `sync_component` (propaga le modifiche
  dell'originale a tutte le istanze mantenendo posizione, scala e override).
- Esempio: `progetti/brand_kit/brand_kit.py` (post, story, biglietto fronte/retro con lo stesso logo).

### Ritocco classico senza generativo (v0.16)

- `find_defects(layer_id, kind="wires"|"spots", region)`: trova fili e cavi sottili su cielo o fondi lisci, o
  macchioline e polvere; non modifica nulla, restituisce `lines`/`spots` da passare a `retouch`.
- `retouch(layer_id, spots|lines|polygons, mode)`: `heal` (pennello correttivo: sorgente scelta da sola, poi
  correzione di luce e colore misurata sul bordo), `clone` (timbro clone, `source_offset` facoltativo), `fill`
  (ricostruzione dai bordi). Risultato su un livello "ritocco" separato. Avvisa quando una zona è grande o
  su fondo strutturato: lì il classico sbaglia le geometrie e serve `generative_fill`.
- `dodge_burn(layer_id, areas, tone)`: schivare/bruciare non distruttivo (livello in luce soffusa ritagliato).
- `adjust.curves`: curve per canale come in Photoshop (`rgb`, `r`, `g`, `b`), monotone.
- 16 metodi di fusione W3C/PDF, uguali nel raster e nell'export vettoriale (verificati contro Skia).

### Forme: booleane, motivi, simmetrie (v0.15)

- `combine_paths(layer_ids, mode)`: `union`, `subtract` (il primo meno gli altri), `intersect`, `exclude` tra
  tracciati, forme e testi (che diventano contorni di lettere), con posizione, rotazione e contorni.
- `repeat_layer(layer_id, mode)`: `grid` / `brick` / `half_drop` riempiono una `region` con un motivo;
  `radial` fa `count` copie attorno a un centro; `mirror` specchia su un asse (`vertical`, `horizontal`,
  `both`). Un solo livello nuovo, vettoriale se il livello di partenza lo è (immagine altrimenti).

### Generativo provato sul portatile (v0.14)

Prima prova reale (ComfyUI + SD 1.5 inpainting su GTX 1660 Ti, `progetti/vetrina/vetrina.py`) e correzioni:
- le zone piccole vengono ingrandite alla risoluzione nativa del modello prima di generare (`IAE_GEN_SIZE`,
  default 512; 1024 per SDXL) e poi riportate in scala: prima una zona di 130 px usciva come macchia;
- ritocco a forza parziale con `InpaintModelConditioning` (va con modelli normali e "inpainting");
- `refine_figure` guidata dalla profondità del manichino (salvata da `add_figure`) quando ComfyUI ha un
  ControlNet depth: `bash progetti/aggiungi_controlnet.sh` (~720 MB). Così la posa resta anche a forza 0.8;
- `vectorize(remove_background=true)`: solo il soggetto su trasparente, per loghi e stampe;
- metadati con il nome vero del checkpoint e del ControlNet usati.

### Da foto a vettoriale, pennellate rilassate (v0.13)

- `vectorize(layer_id, colors, detail, smooth)`: la foto o il disegno diventa una pila di tracciati vettoriali
  (colori ridotti in Lab, contorni con buchi, curve morbide che tengono gli spigoli). Esporta in .svg o .pdf
  senza perdita; il risultato riporta zone, punti tracciati ed errore medio rispetto all'originale.
- `paint_strokes(..., relax=N)`: riprova N pennellate già stese (colore del modello sotto la parte visibile, un
  piccolo spostamento), ricomponendo solo la zona toccata; tiene la variante solo se l'errore scende. Corregge
  senza aggiungere pennellate, quindi conserva gesto e impasto. Si combina con `refine`.

### SVG e pennellate ottimizzate (v0.12)

- `import_svg(path | svg, x, y, width)`: un SVG (logo, icona, disegno scritto da un modello) diventa livelli
  nativi: tracciati con riempimenti, contorni, gradienti e trasparenze, e testi.
- `paint_strokes(..., refine=N)`: dopo la stesura, N pennellate proposte dove il dipinto si discosta dal modello,
  tenute solo se lo avvicinano; il risultato riporta l'errore medio prima e dopo.

### Foto: sviluppo e stili (v0.11)

- `correct_perspective`: raddrizza le verticali che convergono (punto di fuga trovato da solo con RANSAC sugli
  spigoli verticali; non tocca nulla se le verticali concordi sono poche), ritaglio vincolato per le proporzioni.
- `enhance_photo`: rumore, bilanciamento del bianco, ombre/luci (i neri profondi restano neri), contrasto
  locale, foschia, vividezza, nitidezza.
- `gradient_map` (poster, duotoni, serigrafia a gradini), `halftone` (retino), `engrave` (incisione a tratteggio
  che segue le forme), `merge_visible` (unisce un collage per filtrarlo).
Esempio: `progetti/foto_viaggio/` (migliora.py, opere.py).

### Figure (v0.10)

- `add_figure(x, y, height, pose, material, robe)`: manichino 3D in posa (in_piedi, contrapposto, indica,
  braccia_alzate, seduto, cammina, o da foto con `pose_from_photo`), girato con `yaw`, in marmo, legno,
  argilla, bronzo o "dipinto" con veste a pieghe; luce della scena.
- `figure_from_reference(figure_id, reference)`: figura presa da una statua o un dipinto (pubblico dominio)
  e piegata sulla posa del manichino osso per osso; `reference_keypoints` per indicare i punti a mano.
- `refine_figure(layer_id, prompt, strength)`: rifinitura generativa facoltativa, dichiarata.
Esempio: `progetti/acropoli_neoclassica.iae/ridipingi_v3.py`.

### Luce, volume e pennellata (v0.9)

- `set_light(angle, elevation)`: la luce della scena, unica per il documento.
- `add_relief(layer_id, mode)`: volume e chiaroscuro su una sagoma piatta (dome, rock, cloud, flat), illuminato
  dalla luce della scena, in un livello di sovrapposizione ritagliato sulla sagoma.
- `cast_shadow(layer_id, mode)`: ombra portata a terra (ground) o su un fondo (wall), coerente con la luce.
- `paint_strokes(brushes, focus, ...)`: ridipinge a pennellate curve, dal pennello grande al piccolo, con
  dettaglio nei punti focali e impasto con setole. Esempio: `progetti/acropoli_neoclassica.iae/ridipingi_v2.py`.

### Loghi, merchandising e modulo generativo (v0.8)

- `add_text_on_path`: testo lungo una curva (bordo di un distintivo, arco, onda). Le lettere diventano tracciati
  vettoriali, perfetti in PDF/SVG; `edit_text_on_path` cambia testo, font, raggio, spaziatura.
- `add_mockup`: prodotti disegnati in vettoriale, vista frontale: maglietta, felpa, tazza, shopper, cappellino,
  poster incorniciato, borraccia (colore del prodotto + colore dei dettagli, ombra e volume).
- `place_on_mockup`: applica un livello qualsiasi (logo, testo, illustrazione) sull'area di stampa; sulle
  superfici curve (tazza, borraccia, cappellino) la grafica si curva e si scurisce ai lati; `ink="multiply"`
  lascia vedere il tessuto. GUI: menu "+ Prodotto…".
- `generative_fill` / `generate_image`: **opzionali, ultima risorsa**. Pixel nuovi solo nella zona indicata, su
  un livello marcato "generato" (motore, modello, descrizione, seed): badge viola nella GUI, nota nella critica,
  metadati nell'export (testo `iae:generated` nei PNG, commento nei JPG). GUI: pulsante "✦ Genera…".

### Motori generativi

| motore | dove | configurazione |
|---|---|---|
| `comfyui` | locale (portatile o PC con RTX) | `IAE_COMFYUI_URL` (default http://127.0.0.1:8188); `IAE_COMFYUI_CHECKPOINT` facoltativo (senza, sceglie tra i checkpoint presenti, "inpainting" per riempire); `IAE_COMFYUI_STEPS` per meno passi; workflow in `models/workflows/` o il proprio (`workflow=`). Installazione: `bash progetti/installa_comfyui.sh`, avvio: `bash progetti/avvia_comfyui.sh`, prova: `python progetti/prova_generativo.py` |
| `a1111` | locale (Stable Diffusion WebUI / Forge avviati con `--api`) | `IAE_A1111_URL` (default http://127.0.0.1:7860) |
| `openai` | cloud | `OPENAI_API_KEY`, `IAE_OPENAI_IMAGE_MODEL`; `IAE_OPENAI_BASE_URL` per servizi compatibili |
| `prova` | nessun modello | riempie coi colori dei bordi: per test |

Motore predefinito: `IAE_GEN_BACKEND`. Le chiavi stanno solo nelle variabili d'ambiente, mai nel progetto.
Col cloud, la prima generazione di ogni progetto richiede `confirm_cloud=true` (la GUI chiede conferma; un agente
deve chiederla all'utente): il consenso resta in `generative.json` dentro il progetto.
`generative_status` (MCP) o `GET /api/generative/status` dice quali motori sono raggiungibili.

### Posa del corpo e cambio d'abito automatico (v0.7)

- **Rilevatore di posa** (`detect_pose`): 33 punti del corpo per persona (BlazePose di Google, versione ONNX di
  OpenCV Zoo, licenza Apache 2.0; modelli in `models/`, ~17 MB, solo CPU). Misura, non disegna
- **Cambio d'abito** (`garment_swap`): una grafica di maglia frontale su sfondo uniforme viene "indossata" dalla
  persona della foto, senza punti a mano: posa + maschera della maglia + punti ricavati dalla sagoma della
  grafica, deformazione a pezzi (corpo con spline, maniche affini), spostamento lungo le pieghe, luci della foto.
  Restituisce i punti usati, per controllo o ritocco
- Limiti: persona di fronte o di tre quarti, maglia di colore uniforme nella foto; colletti molto diversi
  (polo -> girocollo) restano approssimativi

### Pittura e materia (v0.6)

- **Filtro pittura a olio** (`oil_paint`): pennellate orientate lungo le forme con i colori del lavoro, in due
  passate (pennello grande + pennello fine sui dettagli). Algoritmico e deterministico
- **Texture procedurali** (`add_texture`): tela, lino, carta, grana, da fondere in overlay
- La sfocatura dei livelli non viene più tagliata ai bordi del livello
- Esempio completo: `progetti/acropoli_neoclassica.iae/costruzione_quadro.py`, un quadro dipinto interamente in codice

### Fotoritocco senza pixel inventati (v0.5)

- **Selezione per colore** (`select_color`): come "Intervallo colori", con riempimento dei buchi (scritte, loghi)
- **Deformazione morbida** (`warp_onto`): adatta una grafica a una superficie con coppie di punti
  (thin-plate spline), come "Alterazione marionetta". Per pose complesse: un livello per pezzo (corpo, maniche)
- **Canali** (`extract_channel`): luminanza, valore, R/G/B, saturazione; in fusione overlay riporta luci e
  pieghe dell'originale sulla grafica
- `mask_edit` con `invert` per tenere solo l'interno di un poligono

### Tracciati e maschere di ritaglio (v0.4)

- **Tracciati vettoriali** (`add_path`): forme libere in sintassi SVG (M L H V C S Q T A Z), con riempimento,
  gradiente, contorno, tratteggio. Servono per sagome, illustrazioni, loghi, motivi
- **Maschere di ritaglio** (`clip_to`): un livello si vede solo dentro la forma di un livello più in basso
  (es. righe dentro la sagoma di una maglia). Restano vettoriali anche nel PDF
- Helper per chi genera tracciati in codice: `engine/paths.py` (`wave`, `circle`, `fmt`)

### Formati e vettoriale (v0.3)

- **Profili di formato** (`profiles`): youtube_thumbnail, instagram_post (4:5), instagram_square, instagram_story,
  instagram_reel, tiktok, youtube_short, linkedin_post, x_post, facebook_cover, pinterest_pin.
  Ogni profilo ha misure, zone coperte dall'interfaccia (barre, pulsanti, didascalie), ritagli (griglia 3:4
  di Instagram, lati della copertina Facebook su mobile) e la larghezza a cui il pubblico lo vede.
  Le zone sono approssimazioni prudenti delle linee guida delle piattaforme: prova comunque sul telefono.
- **Critica per profilo**: testo sotto l'interfaccia, parole massime, leggibilità alla dimensione reale
- **Anteprima per profilo** (`preview`): alla larghezza di un telefono, accanto alla versione con le zone evidenziate
- **Adatta a…**: da un formato all'altro come progetto fratello (testi nella zona sicura)
- **Export vettoriale** (`export` con .pdf o .svg): testi, forme e gradienti restano vettori (PDF con font
  incorporati, SVG con testo in tracciati), le foto sono incorporate già lavorate. Un test verifica che il
  vettoriale abbia lo stesso aspetto del raster
- **Guida di design generalista** + regole per famiglia di formato (`design_guide`)

### Strumenti da grafico (v0.2)

- **Tipografia**: parole evidenziate (`highlights`, anche su riquadro "a pennarello"), etichette/badge (`box`),
  spaziatura (`letter_spacing`), inclinazione (`skew`), testo a gradiente (`gradient`)
- **8 stili pronti** (`text_styles`): impatto, giallo, etichetta, pulito, drammatico, sportivo, oro, neon.
  Contorni e ombre sono proporzionati alla dimensione del testo
- **Livelli gradiente** (lineare/radiale): vignettature, sfumature per il testo, luci colorate
- **Color grading**: temperatura, vividezza, nitidezza, vignettatura
- **Critica di design** (`critique`): punteggio 0-100 e problemi con la correzione da fare
  (leggibilità in miniatura, testo sopra volti o sotto la durata, troppe parole, gerarchia, contrasto, disordine, colori)
- **Anteprima come su YouTube**: 360 e 168 px, tema chiaro e scuro, con la durata sopra
- **Formati multipli** (`export_formats`): progetti fratelli modificabili
- Render con cache per livello: si ricalcola solo ciò che è cambiato
