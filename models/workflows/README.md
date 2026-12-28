# Workflow ComfyUI per il modulo generativo

File in **formato API** (in ComfyUI: Impostazioni → abilita opzioni sviluppatore → "Save (API format)").
Segnaposto sostituiti dall'engine: `{{image}}` `{{mask}}` (nomi dei file caricati), `{{prompt}}` `{{negative}}`
`{{seed}}` `{{denoise}}` `{{width}}` `{{height}}` `{{checkpoint}}`.

- `inpaint_api.json`: riempimento dentro una maschera (bianco = da generare), checkpoint SD/SDXL qualsiasi.
- `txt2img_api.json`: immagine nuova da descrizione.
- `img2img_mask_api.json`: rifinitura dentro una maschera partendo dall'immagine (forza < 0.95), usata da
  `refine_figure` e da `generative_fill` con `strength` parziale.

Per usare un workflow proprio (ControlNet con la posa, Flux, modelli di inpainting dedicati): passa
`workflow="percorso/mio_workflow_api.json"` a `generative_fill` / `generate_image`.
Variabili utili: `IAE_COMFYUI_URL` (default http://127.0.0.1:8188), `IAE_COMFYUI_CHECKPOINT`.
