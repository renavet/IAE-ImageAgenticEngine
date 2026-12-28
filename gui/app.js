// GUI dell'Image Agentic Engine.
// Mostra il PNG renderizzato dal server (un solo renderer) e traduce ogni gesto
// in un'operazione con autore "human". Le modifiche dell'agente arrivano via WebSocket.
"use strict";

const $ = (s) => document.querySelector(s);
const state = { doc: null, rev: -1, info: null, sel: null, busy: false, zoom: 1, crit: null };

// ------------------------------------------------------------------ API
async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok || data.ok === false) throw new Error(data.error || r.statusText);
  return data;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// ogni gesto diventa un'operazione; la risposta porta già il documento nuovo (una richiesta in meno)
async function op(name, params) {
  const t0 = performance.now();
  const slow = setTimeout(() => setStatus(`${name}…`), 150);  // niente scritte per le operazioni rapide
  let r = null;
  state.inflight = (state.inflight || 0) + 1;
  try {
    r = await post("/api/op", { op: name, params, author: "human", with_doc: true });
    state.ownRev = r.revision;
    clearTimeout(slow); setStatus("");
  } catch (e) {
    clearTimeout(slow); setStatus("Errore: " + e.message, true);
  }
  state.inflight--;
  await refresh(false, r && r.doc ? { doc: r.doc, revision: r.revision } : null);
  state.lastOpMs = Math.round(performance.now() - t0);
}

function setStatus(msg, err = false) {
  const s = $("#status");
  s.textContent = msg;
  s.style.color = err ? "#ff6b6b" : "";
}

// ------------------------------------------------------------------ refresh
// Aggiornamento in due tempi: subito documento + immagine + ingombri (in parallelo), poi con calma
// critica e cronologia (solo se i pannelli sono aperti). L'immagine arriva già alla misura dello schermo.
let refreshing = null;
function viewWidth() {
  const wrap = $("#stageWrap");
  const cw = state.doc ? state.doc.canvas.width : 1280, ch = state.doc ? state.doc.canvas.height : 720;
  const maxW = wrap.clientWidth - 32, maxH = window.innerHeight - 130;
  const css = Math.max(120, Math.min(maxW, maxH * cw / ch, cw * state.zoom));
  return Math.round(css * Math.min(2, window.devicePixelRatio || 1));
}
async function refresh(fromAgent = false, given = null) {
  if (refreshing) { refreshing.again = true; return; }
  refreshing = { again: false };
  try {
    const d = given || await api("/api/doc");
    if (d.path) {
      $("#projectPath").textContent = d.path;
      state.projectName = d.path.split(/[\\/]/).filter(Boolean).pop();
    }
    state.doc = d.doc;
    state.rev = d.revision;
    if (state.sel && !state.doc.layers.find((l) => l.id === state.sel)) state.sel = null;
    renderLayers();  // la lista livelli non aspetta l'immagine
    const w = viewWidth();
    const imgP = new Promise((res) => {  // carica fuori schermo e scambia: niente sfarfallio
      const im = new Image();
      im.onload = () => { const r = $("#render"); r.src = im.src; r.style.width = (w / Math.min(2, window.devicePixelRatio || 1)) + "px"; res(); };
      im.onerror = res;
      im.src = `/api/view.jpg?w=${w}&rev=${d.revision}`;
    });
    const infoP = api("/api/inspect").then((x) => { state.info = x; });
    await Promise.all([imgP, infoP]);
    renderOverlay();
    renderProps();
    renderProfile();
    renderTimeline();
    if (!$("#thumbsWrap").hidden) $("#thumbs").src = `/api/thumbs.png?rev=${d.revision}`;
    scheduleSlow();
    if (fromAgent) { const st = $("#stage"); st.classList.remove("flash"); void st.offsetWidth; st.classList.add("flash"); }
  } finally {
    const again = refreshing.again;
    refreshing = null;
    if (again) refresh();
  }
}
let slowTimer = null;
function scheduleSlow() {  // critica e cronologia: dopo una pausa, così i gesti rapidi restano rapidi
  clearTimeout(slowTimer);
  slowTimer = setTimeout(async () => {
    const rev = state.rev;
    if ($("#critPanel").open) {
      const c = await api("/api/critique").catch(() => null);
      if (c && rev === state.rev) { state.crit = c; renderWarnings(); }
    }
    if ($("#histPanel").open && rev === state.rev) renderHistory();
  }, 700);
}

// ------------------------------------------------------------------ livelli
function renderLayers() {
  const ul = $("#layers");
  ul.innerHTML = "";
  const byId = Object.fromEntries(state.doc.layers.map((x) => [x.id, x]));
  const depth = (l) => { let d = 0, g = l.group; while (g && byId[g] && d < 8) { d++; g = byId[g].group; } return d; };
  [...state.doc.layers].reverse().forEach((l) => {
    const li = document.createElement("li");
    li.className = (l.id === state.sel ? "sel " : "") + (l.visible ? "" : "hidden");
    li.style.paddingLeft = (4 + depth(l) * 14) + "px";
    const kind = l.generated ? "AI" : l.type === "group" ? (l.meta?.component ? "comp" : l.meta?.instance_of ? "ist" : "grp")
      : l.type === "image" ? (l.mask ? "sogg" : "img") : l.type === "text" ? "txt"
      : l.type === "gradient" ? "grad" : l.source?.text ? "curvo" : l.source?.mockup ? "mock" : "forma";
    li.innerHTML = `<span class="type${l.generated ? " gen" : ""}" title="${l.generated ? "Pixel generati: " + l.generated.backend : ""}">${kind}</span>
      <span class="name"></span>
      <button data-a="vis" title="Mostra/nascondi">${l.visible ? "👁" : "–"}</button>
      <button data-a="up" title="Su">▲</button><button data-a="down" title="Giù">▼</button>`;
    li.querySelector(".name").textContent = l.name || l.id;
    li.onclick = (ev) => {
      const a = ev.target.dataset.a;
      if (a === "vis") return op("set_visibility", { layer_id: l.id, visible: !l.visible });
      if (a === "up") return op("reorder_layer", { layer_id: l.id, position: "up" });
      if (a === "down") return op("reorder_layer", { layer_id: l.id, position: "down" });
      select(l.id);
    };
    ul.appendChild(li);
  });
}

function select(id) {
  state.sel = id;
  renderLayers(); renderOverlay(); renderProps(true);
}

// ------------------------------------------------------------------ overlay e trascinamento
function scaleK() {
  const img = $("#render");
  return img.clientWidth / state.doc.canvas.width;  // vale anche quando l'immagine è limitata in altezza
}
function geom(id) { return state.info?.layers.find((l) => l.id === id); }

function renderOverlay() {
  const ov = $("#overlay");
  ov.innerHTML = "";
  if (!player || !player.playing) ov.style.visibility = "";
  if (!state.info) return;
  const k = scaleK();
  for (const f of state.info.faces) {
    const d = document.createElement("div");
    d.className = "face";
    place(d, f.box, k);
    ov.appendChild(d);
  }
  for (const a of state.doc.artboards || []) {  // tavole: contorno e nome
    const d = document.createElement("div");
    d.className = "artboard";
    place(d, [a.x, a.y, a.x + a.width, a.y + a.height], k);
    d.dataset.name = a.name || a.id;
    ov.appendChild(d);
  }
  const g = state.sel && geom(state.sel);
  if (!g || !g.visible_box) return;
  const box = document.createElement("div");
  box.className = "box";
  place(box, g.visible_box, k);
  const h = document.createElement("div");
  h.className = "handle";
  box.appendChild(h);
  ov.appendChild(box);
  box.addEventListener("pointerdown", (ev) => startDrag(ev, box, g, ev.target === h ? "scale" : "move"));
}

function place(el, b, k) {
  el.style.left = b[0] * k + "px";
  el.style.top = b[1] * k + "px";
  el.style.width = (b[2] - b[0]) * k + "px";
  el.style.height = (b[3] - b[1]) * k + "px";
}

function startDrag(ev, box, g, mode) {
  ev.preventDefault(); ev.stopPropagation();
  box.setPointerCapture(ev.pointerId);
  const k = scaleK();
  const sx = ev.clientX, sy = ev.clientY;
  const b0 = g.visible_box;
  let dx = 0, dy = 0, factor = 1;
  const onMove = (e) => {
    dx = (e.clientX - sx) / k; dy = (e.clientY - sy) / k;
    if (mode === "move") {
      place(box, [b0[0] + dx, b0[1] + dy, b0[2] + dx, b0[3] + dy], k);
    } else {
      const w0 = b0[2] - b0[0];
      factor = Math.max(0.05, (w0 + dx) / w0);
      const cx = (b0[0] + b0[2]) / 2, cy = (b0[1] + b0[3]) / 2;
      const hw = (b0[2] - b0[0]) * factor / 2, hh = (b0[3] - b0[1]) * factor / 2;
      place(box, [cx - hw, cy - hh, cx + hw, cy + hh], k);
    }
  };
  const onUp = () => {
    box.removeEventListener("pointermove", onMove);
    box.removeEventListener("pointerup", onUp);
    if (mode === "move" && (Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5))
      op("move_layer", { layer_id: g.id, dx: Math.round(dx), dy: Math.round(dy) });
    else if (mode === "scale" && Math.abs(factor - 1) > 0.005)
      op("scale_layer", { layer_id: g.id, factor: +factor.toFixed(4) });
  };
  box.addEventListener("pointermove", onMove);
  box.addEventListener("pointerup", onUp);
}

// clic sull'immagine: seleziona il livello più in alto sotto il cursore (preferendo testo/forme/soggetti)
$("#stage").addEventListener("pointerdown", (ev) => {
  if (ev.target.closest(".box")) return;
  const r = $("#render").getBoundingClientRect();
  const k = scaleK();
  const x = (ev.clientX - r.left) / k, y = (ev.clientY - r.top) / k;
  const hits = [...state.info.layers].reverse().filter((l) => l.type !== "group" && l.visible && l.visible_box &&
    x >= l.visible_box[0] && x <= l.visible_box[2] && y >= l.visible_box[1] && y <= l.visible_box[3]);
  if (!hits.length) return select(null);
  // clic su un livello di un gruppo: si seleziona il gruppo (come in Figma); con il gruppo già selezionato,
  // un secondo clic entra nel gruppo e seleziona il livello
  const byId = Object.fromEntries(state.doc.layers.map((x) => [x.id, x]));
  const outer = (id) => { let l = byId[id]; while (l && l.group && byId[l.group] && l.group !== state.sel) l = byId[l.group]; return l; };
  const top = hits.find((h) => h.type !== "group");
  if (top && byId[top.id]?.group) {
    const o = outer(top.id);
    if (o && o.id !== top.id && state.sel !== o.id) return select(o.id);
  }
  // preferisci testi, forme e soggetti a sfondi e gradienti a tutto canvas
  const pri = (l) => (l.type === "gradient" ? 2 : l.type === "image" && !l.has_mask ? 1 : 0);
  hits.sort((a, b) => pri(a) - pri(b));
  select(hits[0].id);
  // permette di trascinare subito
  const box = $("#overlay .box");
  if (box) startDrag(ev, box, geom(hits[0].id), "move");
});
let resizeT = null;
window.addEventListener("resize", () => { renderOverlay(); clearTimeout(resizeT); resizeT = setTimeout(() => refresh(), 250); });

// ------------------------------------------------------------------ proprietà
function hex6(c) { return (c || "#000000").slice(0, 7); }
function alphaOf(c) { return c && c.length === 9 ? c.slice(7) : ""; }

function field(label, input) {
  const row = document.createElement("div");
  row.className = "row";
  const lab = document.createElement("label");
  lab.textContent = label;
  row.append(lab, input);
  return row;
}

function inp(type, value, onchange, attrs = {}) {
  const el = document.createElement(type === "textarea" ? "textarea" : "input");
  if (type !== "textarea") el.type = type;
  Object.assign(el, attrs);
  el.value = value ?? "";
  el.addEventListener("change", () => onchange(type === "number" || type === "range" ? parseFloat(el.value) : el.value));
  return el;
}

function sel(options, value, onchange) {
  const el = document.createElement("select");
  for (const [v, t] of options) {
    const o = document.createElement("option");
    o.value = v; o.textContent = t; if (v === value) o.selected = true;
    el.appendChild(o);
  }
  el.addEventListener("change", () => onchange(el.value));
  return el;
}

function colorInput(value, onchange) {
  return inp("color", hex6(value), (v) => onchange(v.toUpperCase() + alphaOf(value)));
}

function renderProps(force = false) {
  const box = $("#props");
  const l = state.sel && state.doc.layers.find((x) => x.id === state.sel);
  const key = l ? JSON.stringify(l) : "";
  if (!force && key === state.propsKey && box.childElementCount) return;
  state.propsKey = key;
  box.innerHTML = "";
  box.className = l ? "" : "muted";
  if (!l) { box.textContent = "Seleziona un livello"; return; }
  const upd = (patch) => op("update_layer", { layer_id: l.id, patch });
  const t = l.transform;

  box.append(field("Nome", inp("text", l.name, (v) => upd({ name: v }))));
  if (l.generated) {
    const g = l.generated, p = document.createElement("div");
    p.className = "genbox";
    p.textContent = `Generato con ${g.backend} (${g.model}) · seed ${g.seed} · "${g.prompt}"`;
    box.append(p);
  }
  if (l.type === "path" && l.source?.text) {
    const ed = (changes) => op("edit_text_on_path", { layer_id: l.id, changes });
    box.append(field("Testo", inp("text", l.source.text, (v) => ed({ text: v }))));
    box.append(field("Dimensione", inp("number", l.source.size, (v) => ed({ size: v }), { min: 4, step: 2 })));
    box.append(field("Spaziatura", inp("number", l.source.letter_spacing, (v) => ed({ letter_spacing: v }), { step: 0.01, min: -0.2, max: 1 })));
    if (l.source.circle) box.append(field("Raggio", inp("number", l.source.circle.r, (v) => ed({ circle: { ...l.source.circle, r: v } }), { min: 10, step: 5 })));
    box.append(field("Colore", colorInput(l.fill || "#FFFFFF", (v) => upd({ fill: v }))));
  }
  if (l.type === "text") {
    box.append(field("Testo", inp("textarea", l.text, (v) => upd({ text: v }))));
    box.append(field("Font", sel([["fonts/Anton-Regular.ttf", "Anton"], ["fonts/ArchivoBlack-Regular.ttf", "Archivo Black"],
      ["fonts/Poppins-Bold.ttf", "Poppins Bold"]], l.font, (v) => upd({ font: v }))));
    box.append(field("Dimensione", inp("number", l.size, (v) => upd({ size: v }), { min: 4, step: 2 })));
    box.append(field("Colore", colorInput(l.color, (v) => upd({ color: v }))));
    box.append(field("Larg. max", inp("number", l.max_width ?? "", (v) => upd({ max_width: isNaN(v) ? null : v }), { min: 10, step: 10 })));
    box.append(field("Allinea", sel([["left", "sinistra"], ["center", "centro"], ["right", "destra"]], l.align, (v) => upd({ align: v }))));
    box.append(field("Spaziatura", inp("number", l.letter_spacing, (v) => upd({ letter_spacing: v }), { step: 0.01, min: -0.2, max: 1 })));
    box.append(field("Inclinazione", inp("number", l.skew, (v) => upd({ skew: v }), { step: 1, min: -30, max: 30 })));
    const styleSel = sel([["", "— applica stile —"], ...(state.styles || []).map((x) => [x.name, x.name])], "",
      (v) => v && op("apply_text_style", { layer_id: l.id, style: v }));
    styleSel.title = (state.styles || []).map((x) => `${x.name}: ${x.description}`).join("\n");
    box.append(field("Stile", styleSel));
    const h0 = l.highlights[0] || {};
    box.append(field("Evidenzia", inp("text", h0.match || "", (v) => upd({ highlights: v ? [{ ...h0, match: v, color: h0.color || "#FFE600" }] : [] }), { placeholder: "parola chiave" })));
    if (l.highlights.length) {
      box.append(field("Colore evid.", colorInput(h0.color || "#FFE600", (v) => upd({ highlights: [{ ...h0, color: v }, ...l.highlights.slice(1)] }))));
      const bgOn = document.createElement("input"); bgOn.type = "checkbox"; bgOn.checked = !!h0.background;
      bgOn.onchange = () => upd({ highlights: [{ ...h0, background: bgOn.checked ? "#E11D2E" : null }, ...l.highlights.slice(1)] });
      box.append(field("Riquadro evid.", bgOn));
      if (h0.background) box.append(field("Colore riq.", colorInput(h0.background, (v) => upd({ highlights: [{ ...h0, background: v }, ...l.highlights.slice(1)] }))));
    }
    const boxOn = document.createElement("input"); boxOn.type = "checkbox"; boxOn.checked = !!l.box;
    boxOn.onchange = () => upd({ box: boxOn.checked ? { color: "#E11D2E" } : null });
    box.append(field("Etichetta", boxOn));
    if (l.box) box.append(field("Colore etich.", colorInput(l.box.color, (v) => upd({ box: { ...l.box, color: v } }))));
  }
  if (l.type === "gradient") {
    const g = l.gradient;
    box.append(field("Tipo", sel([["linear", "lineare"], ["radial", "radiale"]], g.kind, (v) => upd({ gradient: { ...g, kind: v } }))));
    if (g.kind === "linear") box.append(field("Angolo", inp("number", g.angle, (v) => upd({ gradient: { ...g, angle: v } }), { step: 15 })));
    else box.append(field("Raggio", inp("number", g.radius, (v) => upd({ gradient: { ...g, radius: v } }), { step: 0.05, min: 0.05 })));
    g.stops.forEach(([pos, col], i) => {
      const wrap = document.createElement("div"); wrap.style.display = "flex"; wrap.style.gap = "4px";
      const setStop = (np, nc) => { const stops = g.stops.map((s, j) => (j === i ? [np, nc] : s)); upd({ gradient: { ...g, stops } }); };
      wrap.append(inp("number", pos, (v) => setStop(v, col), { step: 0.05, min: 0, max: 1 }), colorInput(col, (v) => setStop(pos, v)));
      box.append(field(`Stop ${i + 1}`, wrap));
    });
  }
  if (l.type === "shape") {
    box.append(field("Riempimento", colorInput(l.fill || "#FF2D2D", (v) => upd({ fill: v }))));
    box.append(field("Larghezza", inp("number", Math.round(l.width), (v) => upd({ width: v }))));
    box.append(field("Altezza", inp("number", Math.round(l.height), (v) => upd({ height: v }))));
  }
  box.append(field("X", inp("number", Math.round(t.x), (v) => upd({ transform: { x: v } }))));
  box.append(field("Y", inp("number", Math.round(t.y), (v) => upd({ transform: { y: v } }))));
  box.append(field("Scala", inp("number", +t.scale.toFixed(3), (v) => upd({ transform: { scale: v } }), { step: 0.05, min: 0.01 })));
  box.append(field("Rotazione", inp("number", +t.rotation.toFixed(1), (v) => upd({ transform: { rotation: v } }), { step: 1 })));
  box.append(field("Opacità", inp("range", l.opacity, (v) => upd({ opacity: v }), { min: 0, max: 1, step: 0.05 })));
  box.append(field("Fusione", sel([["normal", "normale"], ["multiply", "moltiplica"], ["screen", "scherma"], ["overlay", "sovrapponi"],
    ["darken", "scurisci"], ["lighten", "schiarisci"], ["color_dodge", "colore scherma"], ["color_burn", "colore brucia"],
    ["soft_light", "luce soffusa"], ["hard_light", "luce intensa"], ["difference", "differenza"], ["exclusion", "esclusione"],
    ["hue", "tonalità"], ["saturation", "saturazione"], ["color", "colore"], ["luminosity", "luminosità"]],
    l.blend, (v) => upd({ blend: v }))));

  const h = document.createElement("h3"); h.textContent = "Regolazioni"; box.append(h);
  for (const [k, label, min, max] of [["brightness", "Luminosità", -100, 100], ["contrast", "Contrasto", -100, 100],
    ["saturation", "Saturazione", -100, 100], ["vibrance", "Vividezza", -100, 100], ["temperature", "Temperatura", -100, 100],
    ["sharpen", "Nitidezza", 0, 100], ["vignette", "Vignettatura", 0, 100], ["blur", "Sfocatura", 0, 60]]) {
    box.append(field(label, inp("range", l.adjust[k], (v) => op("adjust_layer", { layer_id: l.id, [k]: v }), { min, max, step: 1 })));
  }

  const he = document.createElement("h3"); he.textContent = "Effetti"; box.append(he);
  l.effects.forEach((e, i) => {
    const div = document.createElement("div");
    div.className = "effect";
    const title = document.createElement("div");
    title.className = "title";
    title.innerHTML = `<span>${{ stroke: "Contorno", drop_shadow: "Ombra", outer_glow: "Bagliore" }[e.type]}</span>`;
    const rm = document.createElement("button"); rm.textContent = "✕"; rm.className = "danger";
    rm.onclick = () => { const effects = l.effects.filter((_, j) => j !== i); upd({ effects }); };
    title.append(rm); div.append(title);
    const setE = (patch) => { const effects = l.effects.map((x, j) => (j === i ? { ...x, ...patch } : x)); upd({ effects }); };
    div.append(field("Colore", colorInput(e.color, (v) => setE({ color: v }))));
    if (e.type === "stroke") div.append(field("Spessore", inp("number", e.width, (v) => setE({ width: v }), { min: 1 })));
    if (e.type === "drop_shadow") {
      div.append(field("Sfocatura", inp("number", e.blur, (v) => setE({ blur: v }), { min: 0 })));
      div.append(field("Spost. Y", inp("number", e.dy, (v) => setE({ dy: v }))));
    }
    if (e.type === "outer_glow") div.append(field("Ampiezza", inp("number", e.size, (v) => setE({ size: v }), { min: 1 })));
    box.append(div);
  });
  const btns = document.createElement("div"); btns.className = "btnrow";
  for (const [type, label, eff] of [["stroke", "+ Contorno", { type: "stroke", width: 8, color: "#FFFFFF" }],
    ["drop_shadow", "+ Ombra", { type: "drop_shadow", dx: 0, dy: 8, blur: 16, color: "#000000AA" }],
    ["outer_glow", "+ Bagliore", { type: "outer_glow", size: 20, color: "#FFFFFFCC" }]]) {
    const b = document.createElement("button"); b.textContent = label;
    b.onclick = () => op("add_effect", { layer_id: l.id, effect: eff });
    btns.append(b);
  }
  box.append(btns);

  const ha = document.createElement("h3"); ha.textContent = "Azioni"; box.append(ha);
  const act = document.createElement("div"); act.className = "btnrow";
  const mk = (label, fn, cls) => { const b = document.createElement("button"); b.textContent = label; b.onclick = fn; if (cls) b.className = cls; act.append(b); };
  if (l.type === "image" && !l.mask) mk("Scontorna soggetto", () => op("cutout_subject", { layer_id: l.id }));
  mk("Duplica", () => op("duplicate_layer", { layer_id: l.id }));
  mk("Centra orizz.", () => op("align_layer", { layer_id: l.id, horizontal: "center" }));
  mk("Elimina", () => op("delete_layer", { layer_id: l.id }), "danger");
  box.append(act);
}

// ------------------------------------------------------------------ avvisi e cronologia
function renderWarnings() {
  const ul = $("#warnings");
  ul.innerHTML = "";
  const c = state.crit;
  if (!c) return;
  const sc = $("#score");
  sc.textContent = c.score;
  sc.style.background = c.score >= 85 ? "#4fd18b" : c.score >= 65 ? "#ffb347" : "#ff6b6b";
  sc.title = c.verdict;
  if (!c.issues.length) { ul.innerHTML = '<li class="muted">Nessun problema</li>'; return; }
  for (const w of c.issues) {
    const li = document.createElement("li");
    li.className = w.severity;
    li.textContent = (w.layer ? w.layer + ": " : "") + w.msg;
    const fix = document.createElement("span"); fix.className = "fix"; fix.textContent = "→ " + w.fix;
    li.append(fix);
    if (w.layer) li.onclick = () => select(w.layer);
    ul.appendChild(li);
  }
}

async function renderHistory() {
  if (!$("#histPanel").open) return;
  const h = await api("/api/history?limit=60");
  const ol = $("#history");
  ol.innerHTML = "";
  for (const e of h.reverse()) {
    const li = document.createElement("li");
    const who = e.author === "human" ? "tu" : e.author;
    li.innerHTML = `<span class="${e.author === "human" ? "human" : "agent"}">${who}</span> · `;
    li.append(e.op + (e.params?.layer_id ? ` (${e.params.layer_id})` : ""));
    ol.appendChild(li);
  }
}

// ------------------------------------------------------------------ toolbar
$("#btnUndo").onclick = async () => { await post("/api/undo", { author: "human" }); refresh(); };
$("#btnRedo").onclick = async () => { await post("/api/redo", { author: "human" }); refresh(); };
$("#btnText").onclick = () => op("add_text", { text: "TITOLO", x: 80, y: 80, size: 140, style: "impatto" });
$("#mockupSel").onchange = async (e) => {
  const kind = e.target.value; e.target.value = "";
  if (!kind) return;
  const W = state.doc.canvas.width, H = state.doc.canvas.height, w = Math.round(Math.min(W, H) * 0.5);
  await op("add_mockup", { kind, x: Math.round((W - w) / 2), y: Math.round(H * 0.15), width: w });
};
$("#btnGen").onclick = async () => {
  const prompt = window.prompt("Cosa generare? (solo dentro il livello selezionato; senza selezione: immagine nuova)");
  if (!prompt) return;
  const g = state.sel && geom(state.sel);
  const run = async (confirm_cloud) => {
    const params = { prompt, confirm_cloud };
    if (g?.visible_box) {
      const [x0, y0, x1, y1] = g.visible_box;
      params.region = [x0, y0, x1 - x0, y1 - y0];
    }
    setStatus("generazione…");
    try {
      await post("/api/op", { op: g?.visible_box ? "generative_fill" : "generate_image", params, author: "human" });
      setStatus("");
    } catch (e) {
      if (String(e.message).includes("confirm_cloud") &&
          window.confirm("Il motore scelto è nel cloud: l'immagine verrà inviata fuori dal computer. Procedere per questo progetto?"))
        return run(true);
      setStatus("Errore: " + e.message, true);
    }
    await refresh();
  };
  run(false);
};
$("#btnVignette").onclick = () => op("add_gradient", { kind: "radial", stops: [[0.55, "#00000000"], [1, "#000000CC"]],
  position: 1, name: "vignettatura" });
$("#btnThumbs").onclick = () => {
  const w = $("#thumbsWrap");
  w.hidden = !w.hidden;
  if (!w.hidden) $("#thumbs").src = `/api/thumbs.png?rev=${state.rev}`;
};
$("#adaptSel").onchange = async (ev) => {
  const prof = ev.target.value; ev.target.value = "";
  if (!prof) return;
  setStatus("Adatto a " + prof + "…");
  try {
    const r = await post("/api/formats", { formats: [prof] });
    setStatus(`Creato ${r[0].project} — apri con "Progetto…" per rifinirlo`);
  } catch (e) { setStatus("Errore: " + e.message, true); }
};
$("#exportSel").onchange = (ev) => { const ext = ev.target.value; ev.target.value = ""; if (ext) doExport(ext); };
async function doExport(ext) {
  const base = (state.projectName || state.doc.canvas.profile || "design").replace(/\.iae$/, "").replace(/[^\w\-]+/g, "_");
  const name = base + "." + ext;
  setStatus("Esporto " + name + "…");
  try {
    const r = await post("/api/export", { path: "export/" + name });
    // scarica il file nel browser (finisce in Download), oltre a lasciarlo in <progetto>/export/
    const a = document.createElement("a");
    a.href = `/api/file?download=1&path=${encodeURIComponent(r.rel || ("export/" + name))}&t=${Date.now()}`;
    a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setStatus(`Esportato e scaricato: ${name} (${Math.round(r.bytes / 1024)} KB) — copia anche in ${r.path}`);
  }
  catch (e) { setStatus("Errore nell'esportazione: " + e.message, true); }
}
$("#profileSel").onchange = (ev) => {
  const v = ev.target.value;
  if (v && confirm("Cambiare il formato del canvas? I livelli restano dove sono (per un adattamento automatico usa 'Adatta a…').")) op("set_canvas", { profile: v });
  else renderProfile();
};
$("#btnOpen").onclick = async () => {
  const path = prompt("Percorso del progetto (viene creato se non esiste):", "progetti/nuovo.iae");
  if (!path) return;
  const prof = prompt("Formato per un progetto nuovo (" + (state.profiles || []).map((p) => p.name).join(", ") + "):", state.doc?.canvas.profile || "instagram_post");
  try { await post("/api/project/open", { path, profile: prof || null }); state.sel = null; refresh(); }
  catch (e) { setStatus("Errore: " + e.message, true); }
};
function renderProfile() {
  const ps = state.profiles || [];
  const cur = state.doc?.canvas.profile || "";
  const sel = $("#profileSel");
  sel.innerHTML = `<option value="">${cur ? "" : "formato libero " + state.doc?.canvas.width + "×" + state.doc?.canvas.height}</option>` +
    ps.map((p) => `<option value="${p.name}" ${p.name === cur ? "selected" : ""}>${p.label} ${p.size[0]}×${p.size[1]}</option>`).join("");
  const ex = $("#exportSel");
  if (state.doc?.timeline && !ex.querySelector('option[value="mp4"]'))
    ex.insertAdjacentHTML("beforeend", '<option value="mp4">Video MP4</option><option value="gif">GIF animata</option><option value="webm">Video WEBM</option>');
  $("#adaptSel").innerHTML = '<option value="">Adatta a…</option>' +
    ps.filter((p) => p.name !== cur).map((p) => `<option value="${p.name}">${p.label}</option>`).join("");
}
$("#fileInput").onchange = async (ev) => {
  const f = ev.target.files[0];
  if (!f) return;
  setStatus("Importo " + f.name + "…");
  try { await api(`/api/upload?filename=${encodeURIComponent(f.name)}`, { method: "POST", body: f }); setStatus(""); }
  catch (e) { setStatus("Errore: " + e.message, true); }
  ev.target.value = "";
  refresh();
};
const nudge = { dx: 0, dy: 0, timer: null, id: null };
function flushNudge() {
  clearTimeout(nudge.timer); nudge.timer = null;
  if (!nudge.id || (!nudge.dx && !nudge.dy)) return;
  const p = { layer_id: nudge.id, dx: nudge.dx, dy: nudge.dy };
  nudge.dx = nudge.dy = 0;
  op("move_layer", p);
}
window.addEventListener("keydown", (e) => {
  if (e.target.closest("input, textarea, select")) return;
  const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  if (mod && k === "z") { e.preventDefault(); (e.shiftKey ? $("#btnRedo") : $("#btnUndo")).click(); return; }
  if (mod && k === "y") { e.preventDefault(); $("#btnRedo").click(); return; }
  if (mod && k === "d" && state.sel) { e.preventDefault(); op("duplicate_layer", { layer_id: state.sel }); return; }
  if (mod && k === "e") { e.preventDefault(); doExport("png"); return; }
  if (mod) return;
  if ((e.key === "Delete" || e.key === "Backspace") && state.sel) { op("delete_layer", { layer_id: state.sel }); return; }
  if (e.key === "Escape") { select(null); $("#help").hidden = true; return; }
  if (e.key === "?") { $("#help").hidden = !$("#help").hidden; return; }
  if (k === "t") { $("#btnText").click(); return; }
  if (state.sel && k === "h") { const l = state.doc.layers.find((x) => x.id === state.sel); op("set_visibility", { layer_id: state.sel, visible: !l.visible }); return; }
  if (state.sel && (e.key === "]" || e.key === "[")) { op("reorder_layer", { layer_id: state.sel, position: e.key === "]" ? "up" : "down" }); return; }
  if (k === "c" && state.sel) { op("align_layer", { layer_id: state.sel, horizontal: "center" }); return; }
  if (e.key === "+" || e.key === "=") { setZoom(state.zoom * 1.25); return; }
  if (e.key === "-") { setZoom(state.zoom / 1.25); return; }
  if (e.key === "0") { setZoom(1); return; }
  const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  if (arrows[e.key] && state.sel) {
    e.preventDefault();
    const m = e.shiftKey ? 10 : 1;
    if (nudge.id !== state.sel) { flushNudge(); nudge.id = state.sel; }
    nudge.dx += arrows[e.key][0] * m; nudge.dy += arrows[e.key][1] * m;
    const g = geom(state.sel), box = $("#overlay .box");  // il riquadro si sposta subito
    if (g && box) { const b = g.visible_box; place(box, [b[0] + nudge.dx, b[1] + nudge.dy, b[2] + nudge.dx, b[3] + nudge.dy], scaleK()); }
    clearTimeout(nudge.timer); nudge.timer = setTimeout(flushNudge, 280);
  }
});
function setZoom(z) {
  state.zoom = Math.max(0.1, Math.min(4, z));
  $("#zoomLbl").textContent = state.zoom === 1 ? "adatta" : Math.round(state.zoom * 100) + "%";
  $("#stage").classList.toggle("zoomed", state.zoom > 1);
  refresh();
}

// ------------------------------------------------------------------ websocket
function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.type !== "project" && msg.author === "human" && (state.inflight > 0 || msg.revision <= (state.ownRev || -1))) return;  // è la mia
    if (msg.revision !== state.rev || msg.type === "project") refresh(msg.author !== "human");
  };
  ws.onclose = () => setTimeout(connect, 1000);
}
connect();
api("/api/styles").then((x) => { state.styles = x; });
api("/api/profiles").then((x) => { state.profiles = x; renderProfile(); });
refresh();

// pannelli pigri: si calcolano solo quando li apri
$("#critPanel").addEventListener("toggle", () => { if ($("#critPanel").open) scheduleSlow(); });
$("#histPanel").addEventListener("toggle", () => { if ($("#histPanel").open) renderHistory(); });
// menu "Aggiungi"
document.querySelectorAll("#addMenu [data-add]").forEach((b) => b.addEventListener("click", () => { $("#addMenu").open = false; }));
$("#btnRect").onclick = () => {
  const W = state.doc.canvas.width, H = state.doc.canvas.height;
  op("add_shape", { shape: "rect", x: Math.round(W * 0.1), y: Math.round(H * 0.1), width: Math.round(W * 0.3), height: Math.round(H * 0.12), fill: "#E11D2E", corner_radius: 12 });
};
$("#zoomLbl").onclick = () => setZoom(1);
$("#btnHelp").onclick = () => { $("#help").hidden = !$("#help").hidden; };

// ------------------------------------------------------------------ video: anteprima della timeline
var player = { frames: [], rev: -1, playing: false, raf: 0, t: 0, fps: 12 };
function renderTimeline() {
  const tl = state.doc.timeline;
  $("#timeline").hidden = !tl;
  if (!tl) { stopPlay(); return; }
  $("#scrub").max = tl.duration;
  if (player.rev !== state.rev) { player.frames = []; player.rev = state.rev; }
}
function showFrame(t) {
  player.t = t;
  $("#overlay").style.visibility = t > 0 ? "hidden" : "";
  $("#scrub").value = t; $("#tcode").textContent = t.toFixed(2) + "s";
  const i = Math.round(t * player.fps);
  const cached = player.frames[i];
  if (cached && cached.complete) { $("#render").src = cached.src; return; }
  $("#render").src = `/api/frame.jpg?t=${t.toFixed(3)}&w=${viewWidth()}&rev=${state.rev}`;
}
async function preload() {  // i fotogrammi si chiedono in anticipo, poi la riproduzione è fluida
  const tl = state.doc.timeline, n = Math.ceil(tl.duration * player.fps) + 1, w = viewWidth(), rev = state.rev;
  for (let i = 0; i < n && player.playing && rev === state.rev; i++) {
    if (player.frames[i]) continue;
    const im = new Image();
    im.src = `/api/frame.jpg?t=${(i / player.fps).toFixed(3)}&w=${w}&rev=${rev}`;
    player.frames[i] = im;
    await new Promise((r) => { im.onload = im.onerror = r; });
    if (!player.started) setStatus(`preparo i fotogrammi ${i + 1}/${n}…`);
  }
  setStatus("");
}
function startPlay() {
  const tl = state.doc.timeline;
  player.playing = true; player.started = false; $("#btnPlay").textContent = "❚❚";
  $("#overlay").style.visibility = "hidden";
  preload().then(() => {
    if (!player.playing) return;
    player.started = true;
    let t0 = performance.now() - player.t * 1000;
    const tick = (now) => {
      if (!player.playing) return;
      let t = (now - t0) / 1000;
      if (t > tl.duration) { t0 = now; t = 0; }
      showFrame(t);
      player.raf = requestAnimationFrame(tick);
    };
    player.raf = requestAnimationFrame(tick);
  });
}
function stopPlay() {
  player.playing = false; cancelAnimationFrame(player.raf);
  $("#btnPlay").textContent = "▶"; $("#overlay").style.visibility = "";
}
$("#btnPlay").onclick = () => (player.playing ? stopPlay() : startPlay());
$("#scrub").addEventListener("input", (e) => { stopPlay(); showFrame(parseFloat(e.target.value)); });
$("#btnFilm").onclick = () => window.open(`/api/filmstrip?n=12&width=300&rev=${state.rev}`, "_blank");
window.addEventListener("keydown", (e) => {
  if (e.code === "Space" && state.doc?.timeline && !e.target.closest("input, textarea, select")) {
    e.preventDefault(); player.playing ? stopPlay() : startPlay();
  }
});
