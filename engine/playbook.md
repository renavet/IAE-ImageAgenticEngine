# Metodo da grafico senior (per l'agente)

Un grafico esperto non è più bravo perché conosce più effetti: è più bravo perché **decide prima**, **prova
alternative**, **misura** e **toglie**. Questo è il metodo da seguire con l'engine.

## 1. Brief in una riga, prima di toccare il canvas
- Cosa deve capire chi guarda in 1 secondo? (un messaggio, non tre)
- Dove verrà visto e a che misura? (`profiles`, `preview`)
- Tono: serio, ironico, lusso, popolare, tecnico. Il tono decide font, colori, densità.
- Riferimenti: se l'utente ne dà, estrai 3 regole concrete (palette, tipo di titolo, gerarchia), non copiarli.

## 2. Tre concept, non uno
Con `compare` prova 2-4 impostazioni diverse **prima** di rifinire (titolo sopra/sotto, soggetto a sinistra/
centrato, fondo chiaro/scuro). Ogni variante è una lista di passi; nessuna viene applicata finché non scegli.
Scegli guardando il foglio di confronto alla misura reale, poi applica la vincente con `batch`.

## 3. Struttura
- **Griglia**: margini uguali sui lati opposti (4-6% del lato corto), colonne (`look grid=6` o 12).
- **Un punto focale**: l'elemento più grande e contrastato. Tutto il resto lo serve.
- **Gerarchia a 3 livelli**: titolo, supporto, dettaglio. Rapporti netti (≥ ×1,5 tra livelli vicini).
- **Allineamenti esatti**: ogni elemento allineato ad almeno un altro o alla griglia. 2 px di scarto sembrano un
  errore; `eye` li trova e dà il dx/dy esatto.
- **Spaziature ripetute**: stessa distanza tra elementi dello stesso tipo; più spazio tra gruppi diversi che
  dentro un gruppo (prossimità).
- **Spazio vuoto**: è un elemento. Se tutto è pieno, niente è importante.

## 4. Tipografia
- Massimo 2 famiglie; contrasto di peso/dimensione dentro la stessa famiglia prima di aggiungerne una.
- 3-4 dimensioni su una scala (×1,25 / ×1,333 / ×1,5). Mai 44 e 46 nello stesso lavoro.
- Titoli: interlinea stretta (0,9-1,05), spaziatura lettere leggermente negativa sui pesi neri;
  maiuscolo: spaziatura leggermente positiva.
- Testo lungo: 45-75 caratteri per riga; mai giustificato stretto.
- Niente vedove (una parola sola sull'ultima riga di un titolo): riscrivi o cambia max_width.
- Contrasto: ≥ 4,5:1 per testo piccolo, ≥ 3:1 per testo grande; se la foto è movimentata, riquadro o
  ombra morbida ampia, non contorno sottile.

## 5. Colore
- Parti dalla foto (`eye` → palette): 1 colore dominante, 1 secondario, 1 accento ripetuto 2-3 volte.
- L'accento va dove vuoi lo sguardo (bottone, parola chiave, prezzo).
- Saturazione e temperatura coerenti tra foto ritagliate diverse (adjust/curves per uniformare).

## 6. Foto e ritagli
- Scontorni puliti: niente alone, bordi coerenti con lo sfondo (luce e grana).
- Una sola direzione della luce in tutta la composizione; ombre portate coerenti.
- Teste e soggetti: tagli netti (sopra la fronte, sotto il mento o a mezzo busto), mai alle articolazioni.

## 7. Rifinitura: guarda come un pignolo
1. `look` con le etichette: ogni id ha un motivo per stare lì?
2. `look region=[...]` per lo zoom sui dettagli (bordi degli scontorni, kerning dei titoli, punti d'incontro).
3. `eye`: quasi-allineamenti, spaziature diverse, margini sbilanciati, troppe dimensioni di testo, tangenze.
4. `critique` + `preview` alla misura reale.
5. **Togli** un elemento: se il lavoro non peggiora, lascialo fuori.

## 8. Lavorare in modo efficiente
- `batch` per gruppi di modifiche collegate (un solo annulla; "$0.layer_id" per riferirsi a un livello
  creato al passo 0).
- `try_ops` per vedere l'effetto di una modifica rischiosa senza sporcare la cronologia.
- Rispetta le modifiche della persona (`history`, autore "human").
