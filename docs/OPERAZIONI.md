# Operazioni dell'engine (riferimento generato)

Generato da `python -m engine.catalog > docs/OPERAZIONI.md`: non modificarlo a mano.

Formato documento: v1. Operazioni: 72.

**stabile** = nome e parametri non cambiano senza un periodo di deprecazione; **sperimentale** = può cambiare tra una versione e l'altra.

Nomi deprecati (ancora accettati, tolti nella 1.0): `adjust` → `adjust_layer`, `reorder` → `reorder_layer`

## Indice
- **Documento e formato**: [`import_image`](#import_image), [`import_svg`](#import_svg), [`judge_svg`](#judge_svg), [`merge_visible`](#merge_visible), [`set_canvas`](#set_canvas), [`set_light`](#set_light)
- **Livelli: posizione, ordine, visibilità**: [`align_layer`](#align_layer), [`delete_layer`](#delete_layer), [`duplicate_layer`](#duplicate_layer), [`move_layer`](#move_layer), [`reorder_layer`](#reorder_layer), [`rotate_layer`](#rotate_layer), [`scale_layer`](#scale_layer), [`set_visibility`](#set_visibility), [`update_layer`](#update_layer)
- **Testo e tipografia**: [`add_text`](#add_text), [`add_text_on_path`](#add_text_on_path), [`apply_text_style`](#apply_text_style), [`edit_text_on_path`](#edit_text_on_path)
- **Forme e tracciati**: [`add_arrow`](#add_arrow), [`add_gradient`](#add_gradient), [`add_path`](#add_path), [`add_shape`](#add_shape), [`add_texture`](#add_texture), [`combine_paths`](#combine_paths), [`repeat_layer`](#repeat_layer), [`vectorize`](#vectorize)
- **Foto: scontorno, regolazioni, ritocco**: [`adjust_layer`](#adjust_layer), [`correct_perspective`](#correct_perspective), [`cutout_subject`](#cutout_subject), [`dodge_burn`](#dodge_burn), [`enhance_photo`](#enhance_photo), [`extract_channel`](#extract_channel), [`find_defects`](#find_defects), [`gradient_map`](#gradient_map), [`mask_edit`](#mask_edit), [`retouch`](#retouch), [`select_color`](#select_color), [`warp_onto`](#warp_onto)
- **Effetti, luce e stile**: [`add_effect`](#add_effect), [`add_relief`](#add_relief), [`cast_shadow`](#cast_shadow), [`clear_effects`](#clear_effects), [`halftone`](#halftone)
- **Gruppi, tavole e componenti**: [`add_artboard`](#add_artboard), [`delete_artboard`](#delete_artboard), [`duplicate_artboard`](#duplicate_artboard), [`group_layers`](#group_layers), [`make_component`](#make_component), [`move_artboard`](#move_artboard), [`place_component`](#place_component), [`set_instance_overrides`](#set_instance_overrides), [`sync_component`](#sync_component), [`ungroup`](#ungroup)
- **Serie, mockup e stampa**: [`add_mockup`](#add_mockup), [`export_print`](#export_print), [`garment_swap`](#garment_swap), [`make_variants`](#make_variants), [`place_on_mockup`](#place_on_mockup)
- **Pittura, incisione e figure**: [`add_figure`](#add_figure), [`engrave`](#engrave), [`figure_from_reference`](#figure_from_reference), [`oil_paint`](#oil_paint), [`paint_strokes`](#paint_strokes)
- **Generativo (opzionale, dichiarato)**: [`generate_image`](#generate_image), [`generative_fill`](#generative_fill), [`refine_figure`](#refine_figure)
- **Animazione e video**: [`animate`](#animate), [`animate_preset`](#animate_preset), [`clear_animation`](#clear_animation), [`set_timeline`](#set_timeline), [`stagger`](#stagger)

## Documento e formato

### import_image

*stabile*

Importa una foto come nuovo livello in cima. `path` può essere assoluto o già dentro assets/.

fit=cover riempie il canvas (ritagliando), contain la fa stare tutta, none la lascia a 100%.

| parametro | tipo | predefinito |
|---|---|---|
| `path` | str | **obbligatorio** |
| `name` | str | `''` |
| `fit` | 'cover' \| 'contain' \| 'none' | `'cover'` |
| `x` | float \| None | `None` |
| `y` | float \| None | `None` |

### import_svg

*stabile*

Importa un SVG (file `path` o testo `svg`) come livelli nativi modificabili: ogni forma diventa un
tracciato (con riempimento, contorno, gradiente, trasparenza), ogni testo un livello di testo. width/height:
dimensione a cui portarlo (proporzioni mantenute), x,y: posizione nel canvas. Utile per loghi e icone
esistenti e per disegni scritti in SVG da un modello (che così si rifiniscono con gli strumenti
dell'engine). Filtri, maschere, pattern e immagini incorporate vengono ignorati e segnalati.

| parametro | tipo | predefinito |
|---|---|---|
| `path` | str \| None | `None` |
| `svg` | str \| None | `None` |
| `x` | float | `0` |
| `y` | float | `0` |
| `width` | float \| None | `None` |
| `height` | float \| None | `None` |
| `prefix` | str | `''` |

### judge_svg

*sperimentale*

Giudica un SVG (scritto da te o da un altro modello) PRIMA di metterlo nel progetto: lo rende con il
motore e dice se è valido, cosa non sappiamo disegnare e, con `reference` (percorso di un'immagine o id di
un livello del progetto), quanto somiglia al riferimento con critiche a parole per zona e i colori giusti.
Senza riferimento usa la critica di design. Restituisce punteggio 0-100 e `feedback`: correggi l'SVG
seguendolo e richiama judge_svg finché il punteggio smette di salire, poi import_svg.
Non modifica il progetto; l'anteprima resa va in export/giudice.png.

| parametro | tipo | predefinito |
|---|---|---|
| `svg` | str \| None | `None` |
| `path` | str \| None | `None` |
| `reference` | str \| None | `None` |
| `width` | int | `512` |
| `save_preview` | bool | `True` |

### merge_visible

*stabile*

Unisce tutto ciò che si vede in un nuovo livello immagine in cima (gli altri restano, nascosti), per
applicare filtri foto o artistici a un collage.

| parametro | tipo | predefinito |
|---|---|---|
| `name` | str | `'unione'` |

### set_canvas

*stabile*

Cambia dimensioni, colore di sfondo o profilo del canvas. `profile` (vedi `profiles`) imposta le
misure giuste e attiva critica e anteprime specifiche: instagram_post, instagram_story, tiktok, ...

| parametro | tipo | predefinito |
|---|---|---|
| `width` | int \| None | `None` |
| `height` | int \| None | `None` |
| `background` | str \| None | `None` |
| `profile` | str \| None | `None` |

### set_light

*stabile*

Luce della scena, una per tutto il documento (usata da add_relief, cast_shadow, paint_strokes).
angle: da dove viene, in gradi (0 destra, 90 alto, 180 sinistra, 135 alto-sinistra);
elevation: altezza del sole (10-20 tramonto: ombre lunghe; 60-80 mezzogiorno: ombre corte).

| parametro | tipo | predefinito |
|---|---|---|
| `angle` | float \| None | `None` |
| `elevation` | float \| None | `None` |
| `color` | str \| None | `None` |

## Livelli: posizione, ordine, visibilità

### align_layer

*stabile*

Allinea un livello o un GRUPPO ai bordi del canvas (o della tavola `artboard`) usando i pixel visibili
(effetti inclusi).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `horizontal` | 'left' \| 'center' \| 'right' \| None | `None` |
| `vertical` | 'top' \| 'middle' \| 'bottom' \| None | `None` |
| `margin` | float | `40` |
| `artboard` | str \| None | `None` |

### delete_layer

*stabile*

Elimina un livello (i file in assets/ restano). Un GRUPPO viene eliminato con tutti i membri
(per tenerli usa ungroup).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |

### duplicate_layer

*stabile*

Duplica un livello e lo mette subito sopra l'originale. Un GRUPPO viene duplicato con tutti i membri.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `name` | str | `''` |

### move_layer

*stabile*

Sposta un livello o un GRUPPO intero: posizione assoluta (x,y = angolo in alto a sinistra; per un gruppo
del suo ingombro) e/o spostamento relativo (dx,dy).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `x` | float \| None | `None` |
| `y` | float \| None | `None` |
| `dx` | float | `0` |
| `dy` | float | `0` |

### reorder_layer

*stabile*

Cambia l'ordine: top = sopra a tutto, bottom = sotto a tutto, up/down di uno, o indice (0 = fondo).
Un GRUPPO si sposta come blocco con i suoi membri.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `position` | 'top' \| 'bottom' \| 'up' \| 'down' \| int | **obbligatorio** |

### rotate_layer

*stabile*

Ruota di `angle` gradi (positivo = antiorario) un livello attorno al suo centro, o un GRUPPO attorno al
centro del gruppo (i membri girano insieme).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `angle` | float | **obbligatorio** |

### scale_layer

*stabile*

Moltiplica la scala di un livello o di un GRUPPO (factor 1.2 = +20%), mantenendo il centro.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `factor` | float | **obbligatorio** |
| `keep_center` | bool | `True` |

### set_visibility

*stabile*

Mostra o nasconde un livello.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `visible` | bool | **obbligatorio** |

### update_layer

*stabile*

Modifica parziale di un livello, es. {"color": "#FF0", "transform": {"x": 100}}.
Non si possono cambiare `id` e `type`.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `patch` | dict[str, Any] | **obbligatorio** |

## Testo e tipografia

### add_text

*stabile*

Aggiunge un livello di testo. x,y = angolo in alto a sinistra. Font inclusi:
fonts/Anton-Regular.ttf (condensato, stile YouTube), fonts/ArchivoBlack-Regular.ttf, fonts/Poppins-Bold.ttf.

highlights: parole evidenziate, es. [{"match":"5 EURO","color":"#FF2D2D"}] o con riquadro
  [{"match":"GRATIS","color":"#FFFFFF","background":"#E11D2E"}].
box: riquadro dietro tutto il testo (etichetta), es. {"color":"#E11D2E"}.
gradient: {"stops":[[0,"#FFF59D"],[1,"#FFB300"]],"angle":90}.
style: applica uno stile pronto (vedi `text_styles`); i parametri passati esplicitamente vincono.

| parametro | tipo | predefinito |
|---|---|---|
| `text` | str | **obbligatorio** |
| `x` | float | `60` |
| `y` | float | `60` |
| `size` | float | `120` |
| `color` | str | `'#FFFFFF'` |
| `font` | str | `'fonts/Anton-Regular.ttf'` |
| `align` | 'left' \| 'center' \| 'right' | `'left'` |
| `max_width` | float \| None | `None` |
| `rotation` | float | `0` |
| `uppercase` | bool | `False` |
| `line_spacing` | float | `1.0` |
| `effects` | list[dict] \| None | `None` |
| `name` | str | `''` |
| `highlights` | list[dict] \| None | `None` |
| `box` | dict \| None | `None` |
| `letter_spacing` | float | `0` |
| `skew` | float | `0` |
| `gradient` | dict \| None | `None` |
| `style` | str \| None | `None` |
| `accent` | str \| None | `None` |

### add_text_on_path

*stabile*

Testo che segue una curva (bordo di un distintivo, arco, onda). In pixel del canvas.
circle: {"cx":600,"cy":560,"r":330,"side":"top"|"bottom","span":160} -> arco sopra o sotto il centro;
  "top": lettere verso l'esterno; "bottom": leggibile da sinistra a destra, testa verso il centro.
guide: in alternativa, un tracciato SVG qualsiasi (il testo va nel verso del tracciato).
baseline: "on" lettere appoggiate sulla curva, "center" curva a metà altezza, "below" appese sotto.
Diventa un tracciato vettoriale (perfetto in PDF/SVG); si modifica con edit_text_on_path.

| parametro | tipo | predefinito |
|---|---|---|
| `text` | str | **obbligatorio** |
| `circle` | dict \| None | `None` |
| `guide` | str \| None | `None` |
| `font` | str | `'fonts/Anton-Regular.ttf'` |
| `size` | float | `60` |
| `color` | str | `'#FFFFFF'` |
| `letter_spacing` | float | `0.05` |
| `align` | 'left' \| 'center' \| 'right' | `'center'` |
| `offset` | float | `0` |
| `baseline` | 'on' \| 'center' \| 'below' | `'on'` |
| `uppercase` | bool | `False` |
| `stroke_width` | float | `0` |
| `stroke_color` | str \| None | `None` |
| `gradient` | dict \| None | `None` |
| `effects` | list[dict] \| None | `None` |
| `clip_to` | str \| None | `None` |
| `name` | str | `''` |

### apply_text_style

*stabile*

Applica uno stile tipografico pronto a un testo esistente (font, colori, contorni, ombre,
evidenziazioni). Vedi `text_styles` per l'elenco. `accent` sostituisce il colore d'accento.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `style` | str | **obbligatorio** |
| `accent` | str \| None | `None` |

### edit_text_on_path

*stabile*

Cambia un testo curvo creato con add_text_on_path: changes può contenere text, circle, guide, font, size,
letter_spacing, align, offset, baseline, uppercase. Colore ed effetti si cambiano con update_layer (fill).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `changes` | dict[str, Any] | **obbligatorio** |

## Forme e tracciati

### add_arrow

*stabile*

Freccia dal punto (x1,y1) alla punta (x2,y2), in pixel del canvas.

| parametro | tipo | predefinito |
|---|---|---|
| `x1` | float | **obbligatorio** |
| `y1` | float | **obbligatorio** |
| `x2` | float | **obbligatorio** |
| `y2` | float | **obbligatorio** |
| `thickness` | float | `70` |
| `color` | str | `'#FF2D2D'` |
| `effects` | list[dict] \| None | `None` |
| `name` | str | `''` |

### add_gradient

*stabile*

Livello gradiente (default: tutto il canvas). Esempi:
vignettatura -> kind="radial", stops=[[0.55,"#00000000"],[1,"#000000CC"]];
sfumatura scura in basso per far leggere il testo -> stops=[[0.5,"#00000000"],[1,"#000000DD"]], angle=90;
luce colorata -> kind="radial", center=[0.8,0.3], stops=[[0,"#FFB30099"],[1,"#FFB30000"]], blend="screen".
position: indice nella pila (0 = fondo); default in cima.

| parametro | tipo | predefinito |
|---|---|---|
| `stops` | list[tuple[float, str]] | **obbligatorio** |
| `kind` | 'linear' \| 'radial' | `'linear'` |
| `angle` | float | `90` |
| `center` | tuple[float, float] | `(0.5, 0.5)` |
| `radius` | float | `0.75` |
| `x` | float | `0` |
| `y` | float | `0` |
| `width` | float \| None | `None` |
| `height` | float \| None | `None` |
| `blend` | 'normal' \| 'multiply' \| 'screen' \| 'overlay' \| 'darken' \| 'lighten' \| 'color_dodge' \| 'color_burn' \| 'hard_light' \| 'soft_light' \| 'difference' \| 'exclusion' \| 'hue' \| 'saturation' \| 'color' \| 'luminosity' | `'normal'` |
| `opacity` | float | `1.0` |
| `position` | int \| None | `None` |
| `name` | str | `''` |

### add_path

*stabile*

Tracciato vettoriale libero (strumento penna), sintassi SVG: M x y, L x y, H x, V y, C x1 y1 x2 y2 x y,
Q x1 y1 x y, A rx ry rot large sweep x y, Z (minuscole = relative). Coordinate locali del livello,
posizionato con x,y. Per sagome, illustrazioni, loghi, motivi (molte sottoforme nello stesso d).
clip_to: id di un livello più in basso; questo livello si vede solo dentro la sua forma
(es. motivo a righe dentro la sagoma di una maglia). fill=None per solo contorno.

| parametro | tipo | predefinito |
|---|---|---|
| `d` | str | **obbligatorio** |
| `x` | float | `0` |
| `y` | float | `0` |
| `width` | float \| None | `None` |
| `height` | float \| None | `None` |
| `fill` | str \| None | `'#FFFFFF'` |
| `gradient` | dict \| None | `None` |
| `stroke_width` | float | `0` |
| `stroke_color` | str \| None | `None` |
| `line_cap` | 'butt' \| 'round' \| 'square' | `'round'` |
| `fill_rule` | 'nonzero' \| 'evenodd' | `'nonzero'` |
| `dash` | list[float] \| None | `None` |
| `clip_to` | str \| None | `None` |
| `opacity` | float | `1.0` |
| `blend` | 'normal' \| 'multiply' \| 'screen' \| 'overlay' \| 'darken' \| 'lighten' \| 'color_dodge' \| 'color_burn' \| 'hard_light' \| 'soft_light' \| 'difference' \| 'exclusion' \| 'hue' \| 'saturation' \| 'color' \| 'luminosity' | `'normal'` |
| `effects` | list[dict] \| None | `None` |
| `position` | int \| None | `None` |
| `name` | str | `''` |

### add_shape

*stabile*

Aggiunge una forma. circle_outline = cerchio vuoto per evidenziare qualcosa.

| parametro | tipo | predefinito |
|---|---|---|
| `shape` | 'rect' \| 'ellipse' \| 'arrow' \| 'circle_outline' | **obbligatorio** |
| `x` | float | `0` |
| `y` | float | `0` |
| `width` | float | `200` |
| `height` | float | `100` |
| `fill` | str \| None | `'#FF2D2D'` |
| `stroke_width` | float | `0` |
| `stroke_color` | str \| None | `None` |
| `corner_radius` | float | `0` |
| `rotation` | float | `0` |
| `opacity` | float | `1.0` |
| `effects` | list[dict] \| None | `None` |
| `name` | str | `''` |

### add_texture

*stabile*

Texture procedurale in scala di grigi (tela, grana, carta, lino), deterministica (seed), da usare in
fusione overlay/multiply sopra il lavoro: dà materia a illustrazioni e "quadri". Non è generativa:
è un pattern matematico, sempre uguale a parità di parametri.

| parametro | tipo | predefinito |
|---|---|---|
| `kind` | 'canvas' \| 'grain' \| 'paper' \| 'linen' | `'canvas'` |
| `scale` | float | `1.0` |
| `seed` | int | `7` |
| `blend` | 'normal' \| 'multiply' \| 'screen' \| 'overlay' \| 'darken' \| 'lighten' \| 'color_dodge' \| 'color_burn' \| 'hard_light' \| 'soft_light' \| 'difference' \| 'exclusion' \| 'hue' \| 'saturation' \| 'color' \| 'luminosity' | `'overlay'` |
| `opacity` | float | `0.35` |
| `x` | float | `0` |
| `y` | float | `0` |
| `width` | int \| None | `None` |
| `height` | int \| None | `None` |
| `name` | str | `''` |

### combine_paths

*stabile*

Operazioni booleane tra forme vettoriali (tracciati, forme, testi), come il Pathfinder di Illustrator:
union = tutte insieme in una sagoma; subtract = il PRIMO livello meno tutti gli altri (es. buca un cerchio
con una scritta); intersect = solo la parte comune; exclude = dove si sovrappongono resta vuoto.
Posizione, scala, rotazione e contorni contano; i testi diventano contorni di lettere. Il risultato è un
nuovo tracciato (colore ed effetti del primo livello, o `fill`) sopra il primo; gli originali vengono
nascosti (hide_originals=false per tenerli visibili).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_ids` | list[str] | **obbligatorio** |
| `mode` | 'union' \| 'subtract' \| 'intersect' \| 'exclude' | `'union'` |
| `fill` | str \| None | `None` |
| `hide_originals` | bool | `True` |
| `name` | str | `''` |

### repeat_layer

*stabile*

Ripete un livello in UN solo livello nuovo (vettoriale se il livello lo è, altrimenti immagine).
grid / brick (righe sfalsate di mezza cella) / half_drop (colonne sfalsate): motivo a tappeto; passo
dx/dy (default: misura dell'elemento + gap); con region=[x,y,w,h] riempie quella zona e ci ritaglia
(cols/rows calcolati da soli), senza region usa cols x rows (default 4x4). rotate_step ruota ogni copia
di altri N gradi.
radial: `count` copie attorno a center=[x,y] (default centro del canvas), girate come raggi
(rotate_copies=false: girano attorno ma restano dritte) — rosoni, loghi circolari, quadranti.
mirror: simmetria. axis vertical = specchio sinistra/destra attorno alla retta x = at[0] (default centro
del canvas), horizontal = sopra/sotto attorno a y = at[1], both = quattro quarti. Disegni metà, il motore
fa l'altra. Il livello di partenza viene nascosto (hide_original=false per tenerlo).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `mode` | 'grid' \| 'brick' \| 'half_drop' \| 'radial' \| 'mirror' | `'grid'` |
| `cols` | int | `0` |
| `rows` | int | `0` |
| `gap` | float | `20` |
| `dx` | float \| None | `None` |
| `dy` | float \| None | `None` |
| `region` | list[float] \| None | `None` |
| `rotate_step` | float | `0` |
| `count` | int | `8` |
| `center` | list[float] \| None | `None` |
| `rotate_copies` | bool | `True` |
| `axis` | 'vertical' \| 'horizontal' \| 'both' | `'vertical'` |
| `at` | list[float] \| None | `None` |
| `hide_original` | bool | `True` |
| `name` | str | `''` |

### vectorize

*sperimentale*

Trasforma una foto in illustrazione VETTORIALE: zone di colore (quantizzate in Lab, `colors` colori)
diventano tracciati con i loro buchi, con curve morbide che conservano gli angoli vivi. I colori sono la
media della foto in ogni zona. detail 0..1 = fedeltà dei contorni, smooth = zone più piatte, curve 0 =
poligoni / 1 = curve. Il risultato è scalabile all'infinito (export PDF/SVG perfetto) e modificabile zona
per zona. Restituisce anche l'errore medio rispetto alla foto (0-255) per scegliere il dettaglio.
remove_background: toglie le zone del colore dello sfondo (quello dominante sui bordi) e il fondo pieno:
resta solo il soggetto su trasparente, come serve per un logo da stampare su un prodotto.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `colors` | int | `12` |
| `detail` | float | `0.5` |
| `smooth` | float | `0.6` |
| `curve` | float | `1.0` |
| `corner_deg` | float | `55` |
| `max_side` | int | `1400` |
| `hide_original` | bool | `True` |
| `seed` | int | `0` |
| `remove_background` | bool | `False` |
| `name` | str | `''` |

## Foto: scontorno, regolazioni, ritocco

### adjust_layer

*stabile*

Imposta regolazioni (-100..100; blur in px; sharpen e vignette 0..100). I valori omessi restano
invariati. Per foto di persone: vibrance invece di saturation (rispetta la pelle), sharpen 20-40.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `brightness` | float \| None | `None` |
| `contrast` | float \| None | `None` |
| `saturation` | float \| None | `None` |
| `blur` | float \| None | `None` |
| `temperature` | float \| None | `None` |
| `vibrance` | float \| None | `None` |
| `sharpen` | float \| None | `None` |
| `vignette` | float \| None | `None` |

### correct_perspective

*stabile*

Raddrizza le verticali che convergono (edifici fotografati dal basso o dall'alto), come lo strumento
"verticali" di Lightroom: trova gli spigoli verticali, il loro punto di fuga e corregge la prospettiva.
strength 0.7-0.9 sembra naturale, 1 = verticali parallele. Se le verticali concordi sono poche non tocca
nulla (lo dice). level=true raddrizza anche un orizzonte storto. vanishing_point: [x,y] in pixel della
foto per indicarlo a mano.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `strength` | float | `0.9` |
| `level` | bool | `False` |
| `vanishing_point` | list[float] \| None | `None` |

### cutout_subject

*stabile*

Scontorna il soggetto principale di un livello immagine (segmentazione, nessun pixel generato).

mode=new_layer (consigliato): crea sopra un livello "Soggetto" con la maschera e lascia
l'originale come sfondo. mode=in_place: applica la maschera al livello stesso.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `mode` | 'new_layer' \| 'in_place' | `'new_layer'` |
| `model` | str | `''` |

### dodge_burn

*stabile*

Schivare/bruciare: schiarisce o scurisce a zone per guidare lo sguardo (volto più luminoso, bordi più
scuri, volumi). areas: lista di {x, y, r, amount} (cerchio), {points: [[x,y],...], width, amount}
(pennellata) o {polygon: [[x,y],...], amount}; amount da -100 (brucia, scurisce) a +100 (schiva,
schiarisce), di solito 15-40. tone limita l'effetto alle ombre, ai mezzitoni o alle luci; feather sfuma i
bordi (px). Non distruttivo: livello grigio in "luce soffusa" ritagliato sul livello (come in Photoshop),
regolabile con opacity o da spegnere.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `areas` | list[dict] | **obbligatorio** |
| `tone` | 'all' \| 'shadows' \| 'midtones' \| 'highlights' | `'all'` |
| `feather` | float | `25` |
| `name` | str | `''` |

### enhance_photo

*stabile*

Miglioramento fotografico classico in un passaggio (valori 0-1): rumore (denoise, utile di notte),
bilanciamento del bianco, ombre su e luci giù, contrasto locale, foschia, vividezza (più colore dove ce
n'è poco), calore, nitidezza. Nuovo livello sopra l'originale (che resta, nascosto).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `denoise` | float | `0.0` |
| `shadows` | float | `0.3` |
| `highlights` | float | `0.2` |
| `local_contrast` | float | `0.4` |
| `vibrance` | float | `0.25` |
| `warmth` | float | `0.0` |
| `white_balance` | float | `0.0` |
| `sharpen` | float | `0.3` |
| `dehaze` | float | `0.0` |

### extract_channel

*stabile*

Crea un livello in scala di grigi con un canale della foto (come la palette Canali), allineato
all'originale. Utile per riportare luci e pieghe su una grafica (fusione overlay/multiply):
"value" (massimo tra R,G,B) ignora le scritte bianche su un tessuto colorato.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `channel` | 'luminance' \| 'value' \| 'red' \| 'green' \| 'blue' \| 'saturation' | `'luminance'` |
| `name` | str | `''` |

### find_defects

*stabile*

Trova i difetti al posto tuo (non serve indovinare le coordinate dei pixel): kind="wires" = fili e cavi
sottili su cielo o fondi lisci; kind="spots" = macchioline, polvere, puntini (max_size px). region=[x,y,w,h]
limita la ricerca, sensitivity 0-1 (più alta = trova di più, anche falsi). NON modifica nulla: restituisce
lines o spots da passare a retouch, e quanti sono; guarda il risultato prima di correggere.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `kind` | 'wires' \| 'spots' | `'wires'` |
| `region` | list[float] \| None | `None` |
| `sensitivity` | float | `0.6` |
| `max_size` | int | `30` |

### gradient_map

*stabile*

Ricolora una foto con una scala di colori dalla luminosità (scuro -> colors[0], chiaro -> ultimo), come
la mappa sfumatura di Photoshop: duotoni, tritoni, look da poster. levels = gradini netti (serigrafia,
4-6 tipico), edges = contorni a inchiostro (0-1), smooth = zone più piatte.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `colors` | list[str] | **obbligatorio** |
| `levels` | int \| None | `None` |
| `contrast` | float | `1.0` |
| `edges` | float | `0.0` |
| `edge_color` | str | `'#111111'` |
| `smooth` | float | `1.5` |
| `hide_original` | bool | `True` |

### mask_edit

*stabile*

Gomma/pennello sulla maschera di un livello immagine: cancella (erase) o ripristina (restore)
l'area del poligono, con coordinate in pixel del CANVAS. Utile per togliere pezzi di sfondo
rimasti nello scontorno. invert=True agisce fuori dal poligono (es. tenere solo una manica).
Non genera pixel: cambia solo quali pixel della foto si vedono.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `polygon` | list[tuple[float, float]] | **obbligatorio** |
| `mode` | 'erase' \| 'restore' | `'erase'` |
| `feather` | float | `1.5` |
| `invert` | bool | `False` |

### retouch

*stabile*

Toglie difetti SENZA generativo: ogni pixel nuovo viene dalla stessa foto. Zone da correggere:
spots=[[x,y,raggio]] (macchie, brufoli, polvere), lines=[{"points":[[x,y],...],"width":w}] (fili, cavi,
graffi), polygons=[[[x,y],...]] (oggetti). mode: heal = pennello correttivo (cerca da solo una zona sana con
bordi simili e la fonde adattando luce e colore: il default giusto quasi sempre); clone = timbro clone
(copia identica, utile per trame regolari; source_offset=[dx,dy] per scegliere tu la sorgente);
fill = ricostruzione dai bordi (graffi e fili sottili su fondi uniformi); shiftmap = ricompone zone GRANDI
(una persona, un'auto) con pezzi della stessa foto scelti senza cuciture visibili: ottimo su neve, prato,
montagne, cielo (serve opencv-contrib-python-headless).
Non distruttivo: il risultato è un livello "ritocco" sopra, con solo i pixel cambiati (spegnilo per
confrontare). Ritocca un livello immagine; per cose grandi e complesse c'è generative_fill (dichiarato).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `spots` | list[list[float]] \| None | `None` |
| `lines` | list[dict] \| None | `None` |
| `polygons` | list[list[list[float]]] \| None | `None` |
| `mode` | 'heal' \| 'clone' \| 'fill' \| 'shiftmap' | `'heal'` |
| `source_offset` | list[float] \| None | `None` |
| `feather` | float | `2.0` |
| `name` | str | `''` |

### select_color

*stabile*

Selezione per gamma di colore (come "Intervallo colori" di Photoshop) sui pixel della foto del livello.
Seleziona i pixel con tinta vicina a `color` (± hue_tolerance gradi) e abbastanza saturi: utile per
isolare un capo d'abbigliamento, il cielo, un muro. fill_holes include scritte e loghi dentro l'area;
largest_only tiene solo la zona più grande. Il risultato diventa la maschera di `apply_to`
(default: il livello stesso), combinata secondo `mode` con quella esistente.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `color` | str | **obbligatorio** |
| `hue_tolerance` | float | `20` |
| `min_saturation` | float | `0.25` |
| `min_value` | float | `0.08` |
| `fill_holes` | bool | `True` |
| `largest_only` | bool | `True` |
| `grow` | float | `0` |
| `feather` | float | `1.2` |
| `mode` | 'replace' \| 'add' \| 'subtract' \| 'intersect' | `'replace'` |
| `apply_to` | str \| None | `None` |

### warp_onto

*sperimentale*

Deforma la foto di un livello sopra un altro (come "Alterazione marionetta"/"Fluidifica"):
ogni punto src (pixel della foto sorgente) va sul punto dst corrispondente (pixel della foto del
livello di destinazione), con una deformazione morbida (thin-plate spline). Serve per adattare
una grafica a una superficie: una maglia su una persona, un'etichetta su una bottiglia.
Crea un nuovo livello sopra la destinazione, allineato a essa; `mask` = maschera da applicare
(es. quella di una selezione). Non genera pixel: riposiziona quelli della sorgente.

| parametro | tipo | predefinito |
|---|---|---|
| `source_layer_id` | str | **obbligatorio** |
| `target_layer_id` | str | **obbligatorio** |
| `src_points` | list[tuple[float, float]] | **obbligatorio** |
| `dst_points` | list[tuple[float, float]] | **obbligatorio** |
| `name` | str | `''` |
| `mask` | str \| None | `None` |

## Effetti, luce e stile

### add_effect

*stabile*

Aggiunge un effetto. Tipi: {"type":"stroke","width":8,"color":"#FFF"},
{"type":"drop_shadow","dx":0,"dy":8,"blur":16,"color":"#000000AA"},
{"type":"outer_glow","size":20,"color":"#FFFFFFCC"}.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `effect` | dict[str, Any] | **obbligatorio** |

### add_relief

*sperimentale*

Volume e chiaroscuro su una sagoma piatta (tracciato, forma, testo, soggetto scontornato): calcola
un'altezza (dome: colline, nuvole, chiome, panneggi; rock: rocce e pareti a strati; cloud: sbuffi;
flat: solo grana), la illumina con la luce della scena (set_light) e aggiunge un livello di luci e ombre
in sovrapposizione, ritagliato sulla sagoma. size = quanto è arrotondato il bordo (px), depth = quanto è
pronunciato il rilievo, roughness/scale = irregolarità e sua grandezza, ao = incavi più scuri.
above: id di un livello più in alto dopo cui inserirlo (per stare sopra i dettagli disegnati sulla sagoma);
resta comunque ritagliato sulla sagoma di layer_id.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `mode` | 'dome' \| 'rock' \| 'cloud' \| 'flat' | `'dome'` |
| `size` | float | `60` |
| `strength` | float | `0.8` |
| `depth` | float | `6` |
| `roughness` | float | `0.5` |
| `scale` | float | `40` |
| `ao` | float | `0.4` |
| `seed` | int | `0` |
| `above` | str \| None | `None` |
| `name` | str | `''` |

### cast_shadow

*sperimentale*

Ombra portata di un livello, coerente con la luce della scena. ground: proiettata a terra dalla base
dell'oggetto (lunga col sole basso; squash = quanto è schiacciata dalla prospettiva); wall: su un fondo
vicino, spostata di `length` px. onto: id di una superficie su cui l'ombra deve restare (es. la rocca),
altrimenti cade ovunque. L'ombra va sotto l'oggetto, in moltiplica.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `mode` | 'ground' \| 'wall' | `'ground'` |
| `length` | float | `1.0` |
| `squash` | float | `0.35` |
| `softness` | float | `4` |
| `opacity` | float | `0.55` |
| `color` | str | `'#1E1208'` |
| `base_y` | float \| None | `None` |
| `onto` | str \| None | `None` |
| `name` | str | `''` |

### clear_effects

*stabile*

Rimuove tutti gli effetti di un livello.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |

### halftone

*stabile*

Retino a punti da stampa tipografica (fumetti, manifesti): punti più grandi negli scuri. paper =
colore della carta (None = i punti si stampano sopra la foto).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `cell` | float | `8` |
| `angle` | float | `45` |
| `ink` | str | `'#1A1A1A'` |
| `paper` | str \| None | `None` |
| `strength` | float | `1.0` |

## Gruppi, tavole e componenti

### add_artboard

*stabile*

Aggiunge una tavola (zona del canvas che si esporta da sola: fronte e retro di un biglietto, le slide di
un carosello, lo stesso post in più formati). Senza x/y va a destra dell'ultima (a capo se il canvas
supererebbe 8192 px); il canvas si allarga da solo. La prima volta il canvas attuale, se ha già livelli,
diventa la tavola "tavola 1". Poi: export(..., artboard="nome" o "all"), align_layer(..., artboard=...).

| parametro | tipo | predefinito |
|---|---|---|
| `name` | str | **obbligatorio** |
| `width` | int | **obbligatorio** |
| `height` | int | **obbligatorio** |
| `x` | float \| None | `None` |
| `y` | float \| None | `None` |
| `background` | str \| None | `None` |
| `gap` | int | `120` |

### delete_artboard

*stabile*

Toglie una tavola (i livelli restano, a meno di delete_layers=true).

| parametro | tipo | predefinito |
|---|---|---|
| `artboard` | str | **obbligatorio** |
| `delete_layers` | bool | `False` |

### duplicate_artboard

*stabile*

Copia una tavola con tutti i suoi livelli in una nuova tavola (a destra). Con width/height diversi i
contenuti vengono riadattati in proporzione al nuovo formato (scala uniforme, centrati): punto di partenza
per i formati di un post (1:1, 4:5, 9:16), da rifinire con align_layer(..., artboard=...).

| parametro | tipo | predefinito |
|---|---|---|
| `artboard` | str | **obbligatorio** |
| `name` | str | `''` |
| `width` | int \| None | `None` |
| `height` | int \| None | `None` |
| `gap` | int | `120` |

### group_layers

*stabile*

Raggruppa livelli (anche gruppi: si possono annidare). Il gruppo si sposta, scala, ruota, allinea,
duplica, nasconde ed elimina come un solo livello; opacità e visibilità del gruppo valgono per tutti.
I membri vengono messi uno sopra l'altro nella posizione del più alto, mantenendo il loro ordine.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_ids` | list[str] | **obbligatorio** |
| `name` | str | `''` |

### make_component

*stabile*

Trasforma un gruppo in COMPONENTE riutilizzabile (logo, pulsante, firma, badge, intestazione): lo
piazzi quante volte vuoi con place_component e, quando cambi l'originale, sync_component aggiorna tutte le
copie. Un livello singolo viene prima messo in un gruppo.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `name` | str | `''` |

### move_artboard

*stabile*

Sposta una tavola con tutto quello che c'è sopra.

| parametro | tipo | predefinito |
|---|---|---|
| `artboard` | str | **obbligatorio** |
| `x` | float \| None | `None` |
| `y` | float \| None | `None` |
| `dx` | float | `0` |
| `dy` | float | `0` |

### place_component

*stabile*

Piazza un'ISTANZA del componente con l'angolo in alto a sinistra in (x,y) e la scala data.
overrides: cosa cambia in questa istanza, per livello del componente (id o nome), es.
{"titolo": {"text": "Mario Rossi"}, "sfondo": {"fill": "#0A0"}}: resta anche dopo sync_component.
L'istanza è un gruppo: si sposta e si scala come gli altri gruppi.

| parametro | tipo | predefinito |
|---|---|---|
| `component_id` | str | **obbligatorio** |
| `x` | float | **obbligatorio** |
| `y` | float | **obbligatorio** |
| `scale` | float | `1.0` |
| `overrides` | dict[str, dict] \| None | `None` |
| `name` | str | `''` |

### set_instance_overrides

*stabile*

Cambia ciò che è proprio di un'istanza (testo, colori, immagine) senza staccarla dal componente,
es. {"nome": {"text": "Anna Bianchi"}}. Si somma agli override già presenti.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `overrides` | dict[str, dict] | **obbligatorio** |

### sync_component

*stabile*

Aggiorna TUTTE le istanze dopo aver modificato il componente originale (colori, testi, forme,
livelli aggiunti o tolti). Ogni istanza tiene posizione, scala e i suoi override; le modifiche fatte a
mano dentro un'istanza (non come override) vengono rimpiazzate.

| parametro | tipo | predefinito |
|---|---|---|
| `component_id` | str | **obbligatorio** |

### ungroup

*stabile*

Scioglie un gruppo: i membri restano dove sono (passano al gruppo superiore, se c'è).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |

## Serie, mockup e stampa

### add_mockup

*stabile*

Disegna un prodotto in vista frontale (illustrazione vettoriale, non foto): maglietta, felpa, tazza,
shopper, cappellino, poster incorniciato, borraccia. color = colore del prodotto, accent = dettagli
(bordo tazza, visiera, cornice, tappo, lacci). Restituisce l'id della sagoma (base_id) e l'area di stampa:
poi place_on_mockup(layer_id=grafica, mockup_id=base_id) ci applica sopra un logo o una grafica.

| parametro | tipo | predefinito |
|---|---|---|
| `kind` | 'tshirt' \| 'hoodie' \| 'mug' \| 'tote' \| 'cap' \| 'poster' \| 'bottle' | **obbligatorio** |
| `x` | float | `100` |
| `y` | float | `100` |
| `width` | float | `600` |
| `color` | str | `'#F4F1EA'` |
| `accent` | str | `'#E8553D'` |
| `shadow` | bool | `True` |
| `volume` | bool | `True` |
| `name` | str | `''` |

### export_print

*stabile*

PDF PRONTO PER LA TIPOGRAFIA (vettoriale). Formato finito in mm (width_mm/height_mm; se ne dai uno solo
l'altro segue le proporzioni; senza, si ricava dai pixel a `dpi`). artboard = una tavola, "all" = una
pagina per tavola (es. fronte e retro di un biglietto 85x55).
bleed_mm: abbondanza (di solito 3 mm): sfondi e rettangoli che toccano il bordo vengono allargati da soli,
le foto al bordo vengono segnalate. marks: segni di taglio. cmyk: conversione in CMYK con Ghostscript e
controllo dei colori che la stampa non riesce a riprodurre (con i colori critici).
sheet: impagina più copie su un foglio (A4, A3, SRA3) con i segni di taglio sul bordo del foglio;
copies = quante (0 = riempi il foglio); gap_mm = spazio tra i pezzi (default 2×abbondanza+2; 0 = tagli
in comune, più pezzi per foglio ma niente abbondanza tra un pezzo e l'altro). Per stampare varianti diverse (badge per nome) usa make_variants
con print={...}.

| parametro | tipo | predefinito |
|---|---|---|
| `path` | str | **obbligatorio** |
| `width_mm` | float \| None | `None` |
| `height_mm` | float \| None | `None` |
| `artboard` | str \| None | `None` |
| `dpi` | float | `300` |
| `bleed_mm` | float | `3` |
| `marks` | bool | `True` |
| `cmyk` | bool | `True` |
| `sheet` | 'A5' \| 'A4' \| 'A3' \| 'SRA3' \| None | `None` |
| `copies` | int | `0` |
| `gap_mm` | float \| None | `None` |
| `extend_backgrounds` | bool | `True` |

### garment_swap

*sperimentale*

Fa indossare alla persona della foto la maglia di un'altra immagine (grafica o mockup in vista
frontale, su sfondo uniforme). Tutto automatico: posa del corpo, maschera della maglia, punti
corrispondenti, deformazione a pezzi (fondo, corpo e maniche), spostamento lungo le pieghe (displace, px),
luci e ombre della foto (shading = opacità). Non genera pixel: sposta quelli della grafica.
retouch: i resti della maglia vecchia non coperti (colletto alto, strisce ai polsini) vengono riempiti con i
pixel vicini (inpainting classico, livello separato "ritocco bordi"); niente se i resti sono troppi.
Crea 5-6 livelli sopra la foto e restituisce i punti usati, per controllo o ritocco.

| parametro | tipo | predefinito |
|---|---|---|
| `photo_layer_id` | str | **obbligatorio** |
| `garment_layer_id` | str | **obbligatorio** |
| `person` | int | `0` |
| `cover_collar` | bool | `True` |
| `displace` | float | `3.0` |
| `shading` | float | `0.9` |
| `hue_tolerance` | float | `22` |
| `retouch` | bool | `True` |

### make_variants

*stabile*

Crea una versione per ogni riga di dati, come la stampa unione: badge con i nomi, attestati, cartellini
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
{"path": "export/badge_stampa.pdf", "width_mm": 60, "sheet": "A4"} (impaginate sui fogli con i segni).

| parametro | tipo | predefinito |
|---|---|---|
| `out` | str | **obbligatorio** |
| `rows` | list[dict[str, str]] \| None | `None` |
| `csv_path` | str \| None | `None` |
| `artboard` | str \| None | `None` |
| `fit_text` | bool | `True` |
| `pdf` | str \| None | `None` |
| `quality` | int | `92` |
| `print_pdf` | dict \| None | `None` |

### place_on_mockup

*stabile*

Applica una grafica (logo, testo, illustrazione: qualsiasi livello) sull'area di stampa di un mockup
creato con add_mockup, o su un'area [x,y,w,h] del canvas. warp: "cylinder" per tazze, borracce,
cappellini (la grafica si curva e scurisce ai lati), "flat" per il resto; default: quello del mockup.
scale < 1 la rimpicciolisce nell'area, dx/dy la spostano. ink="multiply" fa vedere la trama del prodotto
sotto (stampa su tessuto chiaro). La grafica resta ritagliata dentro la sagoma del prodotto.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `mockup_id` | str \| None | `None` |
| `area` | list[float] \| None | `None` |
| `warp` | 'flat' \| 'cylinder' \| None | `None` |
| `fit` | 'contain' \| 'cover' \| 'width' | `'contain'` |
| `scale` | float | `1.0` |
| `dx` | float | `0` |
| `dy` | float | `0` |
| `ink` | 'normal' \| 'multiply' | `'normal'` |
| `hide_original` | bool | `True` |
| `name` | str | `''` |

## Pittura, incisione e figure

### add_figure

*sperimentale*

Figura umana da manichino 3D (come i gessi e i manichini dei pittori): proporzioni canoniche, posa
pronta o presa da una foto (pose_from_photo = percorso; usa il rilevatore di posa), girata di `yaw` gradi
(0 di fronte, 90 di profilo) e inclinata nel piano di `tilt` gradi (90 = distesa), illuminata con la luce della scena. x,y = punto tra i piedi in pixel del
canvas; height = altezza della figura in px. material: marmo, legno, argilla, bronzo, oppure "dipinto"
(pelle `skin`, capelli `hair`). robe: veste con pieghe vere, es. {"color":"#E9E1CF","length":"lunga"|"corta",
"folds":13,"fullness":1.0,"sleeves":"#8A6A3A"} (sleeves = maniche lunghe di quel colore). pose può anche essere un dizionario articolazione -> [x,y,z] in unità di altezza.
Base per figure_from_reference e refine_figure. Nessun pixel generato.

| parametro | tipo | predefinito |
|---|---|---|
| `x` | float | **obbligatorio** |
| `y` | float | **obbligatorio** |
| `height` | float | **obbligatorio** |
| `pose` | 'in_piedi' \| 'contrapposto' \| 'indica' \| 'braccia_alzate' \| 'seduto' \| 'cammina' \| dict | `'in_piedi'` |
| `yaw` | float | `0` |
| `tilt` | float | `0` |
| `material` | 'marmo' \| 'legno' \| 'argilla' \| 'bronzo' \| 'dipinto' | `'marmo'` |
| `skin` | str \| None | `None` |
| `hair` | str \| None | `'#3B2A1E'` |
| `robe` | dict \| None | `None` |
| `pose_from_photo` | str \| None | `None` |
| `person` | int | `0` |
| `mirror` | bool | `False` |
| `name` | str | `''` |

### engrave

*sperimentale*

Trasforma una foto in incisione (bulino/acquaforte): linee parallele più spesse negli scuri, tratteggio
incrociato nelle ombre profonde (cross = da che scuro parte), linee che ondulano seguendo le forme
(follow). spacing = distanza tra le linee in px.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `spacing` | float | `7` |
| `angle` | float | `35` |
| `cross` | float | `0.45` |
| `ink` | str | `'#1C1712'` |
| `paper` | str | `'#EFE6D2'` |
| `follow` | float | `0.6` |
| `contrast` | float | `1.15` |

### figure_from_reference

*sperimentale*

Veste il manichino (add_figure) con una figura vera presa da un riferimento: statua, dipinto o foto
(per i quadri: opere di pubblico dominio, es. pre-1929). La figura del riferimento viene scontornata
(o usa la trasparenza del PNG), la sua posa rilevata e deformata sui punti del manichino (spline
thin-plate), poi riluminata con le ombre del manichino (relight 0-1) così segue la luce della scena.
Servono almeno 5 articolazioni riconosciute nel riferimento. Su statue e dipinti il rilevatore può
sbagliare: reference_keypoints = {"spalla_sx":[x,y], ...} (pixel del riferimento, sx/dx della figura)
li indica a mano e salta il rilevamento.

| parametro | tipo | predefinito |
|---|---|---|
| `figure_id` | str | **obbligatorio** |
| `reference` | str | **obbligatorio** |
| `person` | int | `0` |
| `relight` | float | `0.5` |
| `min_score` | float | `0.5` |
| `hide_mannequin` | bool | `True` |
| `reference_keypoints` | dict[str, list[float]] \| None | `None` |
| `name` | str | `''` |

### oil_paint

*sperimentale*

Filtro "pittura a olio" (come i filtri artistici di Photoshop): rende il lavoro sottostante con
pennellate orientate lungo le forme, prendendo i colori dal lavoro stesso. Due passate: pennello
grande ovunque, pennello fine dove ci sono dettagli (bordi), così templi e figure restano leggibili.
Algoritmico e deterministico (seed), non generativo. Crea un nuovo livello raster sopra ciò che
copia; below_layer = primo livello da escludere (es. la cornice), il filtro va sotto di lui.

| parametro | tipo | predefinito |
|---|---|---|
| `brush` | float | `7` |
| `detail_brush` | float | `3` |
| `detail_threshold` | float | `0.12` |
| `stroke_length` | float | `2.6` |
| `opacity` | float | `0.9` |
| `seed` | int | `11` |
| `below_layer` | str \| None | `None` |
| `name` | str | `''` |

### paint_strokes

*sperimentale*

Ridipinge il lavoro sottostante a pennellate, come un pittore: pennelli dal più grande al più piccolo
(brushes, px), e i piccoli solo dove il dipinto si discosta ancora dal modello (threshold: più alta = più
sommario). Le pennellate sono curve e seguono le forme (curvature 0 = dritte, 1 = seguono tutto) fino a
max_length tratti. focus: punti focali [[x,y,raggio],...]: lì dettaglio pieno, sui margini pennellata larga
e sommaria (margin = importanza dei margini, 0.2 molto sommario, 1 uniforme). impasto e bristles: spessore e
setole illuminati dalla luce della scena (set_light). flow_angle/flow_weight: direzione d'insieme imposta
(es. 0 con peso 0.4 per un cielo a pennellate orizzontali). Colori tutti dall'immagine, niente generazione.
below_layer: primo livello da escludere (es. cornice); il dipinto va sotto di lui.
refine: pennellate in più proposte dove il dipinto si discosta ancora dal modello, ognuna tenuta solo se lo
avvicina (colore = media del modello sotto la pennellata): più fedele senza perdere il gesto. 20000-60000
per un quadro; il risultato riporta l'errore medio prima e dopo.
relax: quante pennellate già stese riprovare (colore e posizione) ricomponendo la zona: corregge senza
aggiungere pennellate, quindi conserva il gesto e l'impasto. Si può combinare con refine.

| parametro | tipo | predefinito |
|---|---|---|
| `brushes` | list[float] | `[32, 16, 8, 4]` |
| `threshold` | float | `0.08` |
| `curvature` | float | `0.7` |
| `max_length` | int | `16` |
| `focus` | list[list[float]] \| None | `None` |
| `margin` | float | `0.35` |
| `jitter` | float | `0.03` |
| `impasto` | float | `0.35` |
| `bristles` | float | `0.5` |
| `flow_angle` | float \| None | `None` |
| `flow_weight` | float | `0.0` |
| `seed` | int | `7` |
| `below_layer` | str \| None | `None` |
| `opacity` | float | `1.0` |
| `refine` | int | `0` |
| `relax` | int | `0` |
| `name` | str | `''` |

## Generativo (opzionale, dichiarato)

### generate_image

*sperimentale*

Crea un'immagine nuova da una descrizione (sfondo, texture, illustrazione) come livello marcato
"generato". Stesse regole di generative_fill: motori locali o cloud con conferma, tutto dichiarato.
Preferisci foto vere (import_image) e disegno vettoriale quando bastano.

| parametro | tipo | predefinito |
|---|---|---|
| `prompt` | str | **obbligatorio** |
| `x` | float | `0` |
| `y` | float | `0` |
| `width` | int \| None | `None` |
| `height` | int \| None | `None` |
| `negative` | str | `''` |
| `backend` | 'comfyui' \| 'a1111' \| 'openai' \| 'prova' \| None | `None` |
| `seed` | int \| None | `None` |
| `confirm_cloud` | bool | `False` |
| `model` | str \| None | `None` |
| `url` | str \| None | `None` |
| `workflow` | str \| None | `None` |
| `name` | str | `''` |

### generative_fill

*sperimentale*

ULTIMA RISORSA, solo per ciò che nella foto non esiste (allargare uno sfondo, togliere un oggetto, un
dettaglio mancante). Genera pixel SOLO dentro `region` (poligono [[x,y],...] in pixel del canvas, o
rettangolo [x,y,w,h]) su un nuovo livello marcato "generato" (motore, modello, descrizione, seed restano
nel livello, nella critica e nei metadati dell'export). Il modello vede l'immagine attorno (context =
margine in proporzione alla zona) per intonarsi.
backend: comfyui/a1111 (locali: niente esce dal computer), openai (cloud: serve confirm_cloud=true la prima
volta, dopo averlo chiesto all'utente), prova (nessun modello, per test). Default: IAE_GEN_BACKEND o comfyui.

| parametro | tipo | predefinito |
|---|---|---|
| `prompt` | str | **obbligatorio** |
| `region` | list[list[float]] \| list[float] | **obbligatorio** |
| `negative` | str | `''` |
| `backend` | 'comfyui' \| 'a1111' \| 'openai' \| 'prova' \| None | `None` |
| `strength` | float | `0.9` |
| `seed` | int \| None | `None` |
| `context` | float | `0.6` |
| `feather` | float | `6` |
| `confirm_cloud` | bool | `False` |
| `model` | str \| None | `None` |
| `url` | str \| None | `None` |
| `workflow` | str \| None | `None` |
| `name` | str | `''` |

### refine_figure

*sperimentale*

Rifinitura generativa OPZIONALE di una figura (manichino o figura da riferimento): il modello parte dalla
figura com'è (posa, proporzioni, luce restano) e la ridipinge solo dentro la sua sagoma (allargata di
`grow` px), con forza `strength` (0.3 ritocco leggero, 0.6 forte; 1 = rifà da zero). Es. prompt:
"neoclassical oil painting, ancient greek philosopher in white chiton, soft warm light".
guide: se ComfyUI ha un ControlNet di profondità ("depth" nel nome) la posa è tenuta dalla profondità
del manichino, così si può alzare strength (0.7-0.9) senza che il modello cambi posa o proporzioni;
guide_strength = quanto conta (0.5-1). Senza ControlNet si comporta come prima.
Il risultato è un livello marcato "generato" sopra la figura (motore, seed, forza, figura di partenza);
il cloud richiede confirm_cloud come generative_fill.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `prompt` | str | **obbligatorio** |
| `strength` | float | `0.45` |
| `negative` | str | `''` |
| `backend` | 'comfyui' \| 'a1111' \| 'openai' \| 'prova' \| None | `None` |
| `seed` | int \| None | `None` |
| `confirm_cloud` | bool | `False` |
| `model` | str \| None | `None` |
| `url` | str \| None | `None` |
| `workflow` | str \| None | `None` |
| `grow` | float | `6` |
| `guide` | bool | `True` |
| `guide_strength` | float | `0.8` |
| `name` | str | `''` |

## Animazione e video

### animate

*sperimentale*

Keyframe su una proprietà: keys = [[t, valore], [t, valore, "ease"], ...] (t in secondi).
dx/dy = spostamento in px rispetto alla posizione del livello; scale e opacity = moltiplicatori (1 = come
disegnato); rotation = gradi aggiunti; blur = px di sfocatura in più; reveal 0..1 = parte del testo
visibile; x/y = posizione assoluta. ease del tratto che arriva al keyframe: linear, ease_in, ease_out,
ease_in_out (predefinito), back_out (con rimbalzo), elastic_out, bounce_out, hold (scatto).
replace=false aggiunge ai keyframe esistenti.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `prop` | 'dx' \| 'dy' \| 'scale' \| 'rotation' \| 'opacity' \| 'blur' \| 'reveal' \| 'x' \| 'y' | **obbligatorio** |
| `keys` | list[list] | **obbligatorio** |
| `replace` | bool | `True` |

### animate_preset

*sperimentale*

Movimento pronto su un livello (o gruppo, per dx/dy/opacity): entrate (fade_in, slide_in_*, pop_in,
zoom_in, spin_in, drop_in, blur_in, typewriter per i testi), uscite (fade_out, slide_out_left), ciclici
(pulse, shake, float) e ken_burns (zoom lento su tutta la durata, per le foto di sfondo). Si somma alle
altre animazioni del livello sulle proprietà diverse; sulla stessa proprietà sostituisce.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str | **obbligatorio** |
| `preset` | 'fade_in' \| 'fade_out' \| 'slide_in_left' \| 'slide_in_right' \| 'slide_in_up' \| 'slide_in_down' \| 'slide_out_left' \| 'pop_in' \| 'zoom_in' \| 'spin_in' \| 'drop_in' \| 'blur_in' \| 'typewriter' \| 'ken_burns' \| 'pulse' \| 'shake' \| 'float' | **obbligatorio** |
| `start` | float | `0.0` |
| `duration` | float | `0.6` |
| `distance` | float | `0` |

### clear_animation

*sperimentale*

Toglie i keyframe di un livello (solo `prop` se indicata) o di tutti i livelli (layer_id assente).

| parametro | tipo | predefinito |
|---|---|---|
| `layer_id` | str \| None | `None` |
| `prop` | str \| None | `None` |

### set_timeline

*sperimentale*

Trasforma il documento anche in un video: durata in secondi e fotogrammi al secondo. Poi animate /
animate_preset sui livelli, filmstrip per controllare il movimento, export .mp4/.webm/.gif/.mov.

| parametro | tipo | predefinito |
|---|---|---|
| `duration` | float | `5.0` |
| `fps` | int | `30` |

### stagger

*sperimentale*

Lo stesso ingresso su più livelli, uno dopo l'altro (step secondi di scarto): l'effetto "a cascata"
dei motion designer per elenchi, cast, loghi, parole di un titolo.

| parametro | tipo | predefinito |
|---|---|---|
| `layer_ids` | list[str] | **obbligatorio** |
| `preset` | 'fade_in' \| 'slide_in_left' \| 'slide_in_right' \| 'slide_in_up' \| 'slide_in_down' \| 'pop_in' \| 'zoom_in' \| 'spin_in' \| 'drop_in' \| 'blur_in' \| 'typewriter' | `'slide_in_up'` |
| `start` | float | `0.0` |
| `step` | float | `0.12` |
| `duration` | float | `0.6` |
| `distance` | float | `0` |
