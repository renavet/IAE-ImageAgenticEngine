"""Modulo generativo opzionale: crea pixel solo dove gli si dice, su un livello separato e dichiarato.

Motori (backend):
  - "comfyui"  locale: ComfyUI (http://127.0.0.1:8188 o IAE_COMFYUI_URL), sul portatile o su un altro PC.
               Usa un workflow in formato API: quello incluso (models/workflows/inpaint_api.json) o uno proprio,
               con i segnaposto {{image}} {{mask}} {{prompt}} {{negative}} {{seed}} {{denoise}} {{checkpoint}}.
  - "a1111"    locale: Stable Diffusion WebUI / Forge con --api (http://127.0.0.1:7860 o IAE_A1111_URL).
  - "openai"   cloud: API immagini di OpenAI (chiave in OPENAI_API_KEY, modello in IAE_OPENAI_IMAGE_MODEL), o un
               servizio compatibile indicando IAE_OPENAI_BASE_URL.
  - "prova"    nessun modello: riempie con i colori dei bordi (inpainting classico). Per test e anteprime.

Regole: le chiavi stanno solo nelle variabili d'ambiente, mai nel progetto; col cloud la prima generazione di
ogni progetto richiede conferma esplicita (l'immagine esce dal computer); ogni livello generato porta con sé
motore, modello, descrizione e seed, che finiscono nella critica e nei metadati dell'export.
"""
from __future__ import annotations

import base64
import io
import json
import os
import random
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

CLOUD = {"openai"}
LOCAL = {"comfyui", "a1111", "prova"}
BACKENDS = sorted(CLOUD | LOCAL)
DEFAULT_OPENAI_MODEL = "gpt-image-2.5-sunburst"
WORKFLOWS = Path(__file__).resolve().parent.parent / "models" / "workflows"


class GenError(RuntimeError):
    pass


_LAST_CKPT: dict = {}


def model_label(backend: str, model=None, workflow=None, checkpoint=None) -> str:
    """Nome del modello usato, per i metadati: chi guarda l'immagine deve sapere cosa l'ha generata."""
    if model:
        return model
    if backend == "openai":
        return os.environ.get("IAE_OPENAI_IMAGE_MODEL", DEFAULT_OPENAI_MODEL)
    if backend == "comfyui":
        ck = checkpoint or _LAST_CKPT.get("name") or os.environ.get("IAE_COMFYUI_CHECKPOINT", "?")
        return ck + (f" ({Path(workflow).name})" if workflow else "")
    return workflow or "predefinito"


def default_backend() -> str:
    return os.environ.get("IAE_GEN_BACKEND", "comfyui")


def status() -> dict:
    """Quali motori sono configurati / raggiungibili (senza generare niente)."""
    out = {}
    for name, url in (("comfyui", os.environ.get("IAE_COMFYUI_URL", "http://127.0.0.1:8188")),
                      ("a1111", os.environ.get("IAE_A1111_URL", "http://127.0.0.1:7860"))):
        probe = "/system_stats" if name == "comfyui" else "/sdapi/v1/sd-models"
        try:
            with urllib.request.urlopen(url.rstrip("/") + probe, timeout=1.5) as r:
                out[name] = {"url": url, "raggiungibile": r.status == 200, "tipo": "locale"}
        except Exception as e:  # noqa: BLE001
            out[name] = {"url": url, "raggiungibile": False, "tipo": "locale", "errore": type(e).__name__}
    out["openai"] = {"tipo": "cloud", "chiave_presente": bool(os.environ.get("OPENAI_API_KEY")),
                     "modello": os.environ.get("IAE_OPENAI_IMAGE_MODEL", DEFAULT_OPENAI_MODEL)}
    out["prova"] = {"tipo": "locale", "raggiungibile": True, "nota": "nessun modello: solo per test"}
    out["predefinito"] = default_backend()
    return out


# ---------------------------------------------------------------- utilità

def _png_bytes(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    return buf.getvalue()


def _http(url: str, data: bytes | None = None, headers: dict | None = None, timeout: float = 300) -> bytes:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise GenError(f"{url}: HTTP {e.code} {e.read()[:300].decode('utf-8', 'replace')}") from e
    except urllib.error.URLError as e:
        raise GenError(f"{url} non raggiungibile ({e.reason}). Il motore è avviato?") from e
    except (ConnectionError, TimeoutError) as e:  # es. il motore si chiude a metà (memoria finita)
        raise GenError(f"{url}: connessione interrotta ({type(e).__name__}). Il motore si è chiuso? "
                       "Se manca memoria, riavvialo con --lowvram") from e


def _multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    for k, (fname, data, ctype) in files.items():
        out.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\n"
                  f"Content-Type: {ctype}\r\n\r\n".encode())
        out.write(data)
        out.write(b"\r\n")
    out.write(f"--{boundary}--\r\n".encode())
    return out.getvalue(), f"multipart/form-data; boundary={boundary}"


def _fit64(w: int, h: int, max_side: int = 1024) -> tuple[int, int]:
    k = min(1.0, max_side / max(w, h))
    return max(64, int(round(w * k / 64)) * 64), max(64, int(round(h * k / 64)) * 64)


# ---------------------------------------------------------------- motori

def _prova(img: np.ndarray, mask: np.ndarray | None, prompt: str, seed: int, **_) -> np.ndarray:
    if mask is None:  # immagine nuova: gradiente neutro con un po' di grana, per provare i flussi
        h, w = img.shape[:2]
        rng = np.random.default_rng(seed)
        g = np.linspace(90, 170, h, dtype=np.float32)[:, None, None].repeat(w, 1).repeat(3, 2)
        return np.clip(g + rng.normal(0, 6, g.shape), 0, 255).astype(np.uint8)
    bgr = cv2.inpaint(cv2.cvtColor(img, cv2.COLOR_RGB2BGR), (mask > 127).astype(np.uint8) * 255, 9, cv2.INPAINT_TELEA)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _a1111(img, mask, prompt, seed, negative="", strength=0.9, url=None, steps=28, **_):
    url = (url or os.environ.get("IAE_A1111_URL", "http://127.0.0.1:7860")).rstrip("/")
    h, w = img.shape[:2]
    common = {"prompt": prompt, "negative_prompt": negative, "seed": seed, "steps": steps, "width": w, "height": h}
    if mask is None:
        body, ep = common, "/sdapi/v1/txt2img"
    else:
        body = {**common, "init_images": [base64.b64encode(_png_bytes(img)).decode()],
                "mask": base64.b64encode(_png_bytes(mask)).decode(), "denoising_strength": strength,
                "inpainting_fill": 1, "inpaint_full_res": False, "mask_blur": 4}
        ep = "/sdapi/v1/img2img"
    res = json.loads(_http(url + ep, json.dumps(body).encode(), {"Content-Type": "application/json"}))
    if not res.get("images"):
        raise GenError("A1111 non ha restituito immagini")
    return np.array(Image.open(io.BytesIO(base64.b64decode(res["images"][0]))).convert("RGB").resize((w, h)))


def _comfy_fill(node, values):
    if isinstance(node, dict):
        return {k: _comfy_fill(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [_comfy_fill(v, values) for v in node]
    if isinstance(node, str) and node.startswith("{{") and node.endswith("}}"):
        return values.get(node[2:-2], node)
    if isinstance(node, str) and "{{" in node:
        for k, v in values.items():
            node = node.replace("{{" + k + "}}", str(v))
    return node


def last_controlnet():
    return _LAST_CKPT.get("controlnet")


def _comfy_list(url, node, field):
    try:
        info = json.loads(_http(f"{url}/object_info/{node}", timeout=10))
        v = info[node]["input"]["required"][field][0]
        return v if isinstance(v, list) else []
    except Exception:  # noqa: BLE001
        return []


def _comfyui(img, mask, prompt, seed, negative="", strength=1.0, url=None, workflow=None, checkpoint=None,
             control=None, control_strength=0.8, **_):
    url = (url or os.environ.get("IAE_COMFYUI_URL", "http://127.0.0.1:8188")).rstrip("/")
    h, w = img.shape[:2]
    if workflow:
        wf_path = Path(workflow)
    elif mask is None:
        wf_path = WORKFLOWS / "txt2img_api.json"
    else:  # forza piena: rifà la zona; forza parziale: parte dall'immagine (rifinitura)
        wf_path = WORKFLOWS / ("inpaint_api.json" if strength >= 0.95 else "img2img_mask_api.json")
    _LAST_CKPT["controlnet"] = None
    cn = None
    if control is not None and mask is not None and not workflow:
        nets = _comfy_list(url, "ControlNetLoader", "control_net_name")
        want = os.environ.get("IAE_COMFYUI_CONTROLNET")
        cn = want if want in nets else next((n for n in nets if "depth" in n.lower()), None)
        if cn:  # la posa la tiene la profondità: stesso flusso per ritocco e rifacimento
            wf_path = WORKFLOWS / "mask_depth_api.json"
    if not wf_path.exists():
        raise GenError(f"workflow non trovato: {wf_path}")
    tag = uuid.uuid4().hex[:8]

    def upload(arr, name):
        body, ctype = _multipart({"type": "input", "overwrite": "true"}, {"image": (name, _png_bytes(arr), "image/png")})
        return json.loads(_http(url + "/upload/image", body, {"Content-Type": ctype}))["name"]

    values = {"prompt": prompt, "negative": negative, "seed": seed, "denoise": strength, "width": w, "height": h,
              "checkpoint": checkpoint or os.environ.get("IAE_COMFYUI_CHECKPOINT", "sd_xl_base_1.0.safetensors")}
    try:  # controllo amichevole: il checkpoint richiesto c'è davvero in ComfyUI?
        info = json.loads(_http(url + "/object_info/CheckpointLoaderSimple", timeout=10))
        avail = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        avail = avail if isinstance(avail, list) else []
    except Exception:  # noqa: BLE001
        avail = []
    if avail and not checkpoint and not os.environ.get("IAE_COMFYUI_CHECKPOINT"):
        # nessuna scelta esplicita: per riempire una zona meglio un modello "inpainting", altrimenti il primo
        inp = [c for c in avail if "inpaint" in c.lower()]
        rest = [c for c in avail if c not in inp]
        values["checkpoint"] = (inp or rest)[0] if (mask is not None and strength >= 0.95) else (rest or inp)[0]
    if avail and values["checkpoint"] not in avail:
        raise GenError(f"ComfyUI non ha il checkpoint '{values['checkpoint']}'. Disponibili: {avail}. "
                       "Imposta IAE_COMFYUI_CHECKPOINT con uno di questi.")
    _LAST_CKPT["name"] = values["checkpoint"]
    if mask is not None:
        values["image"] = upload(img, f"iae_{tag}.png")
        values["mask"] = upload(np.dstack([mask] * 3), f"iae_{tag}_mask.png")
    if cn:
        values.update({"control": upload(np.dstack([control] * 3), f"iae_{tag}_depth.png"), "controlnet": cn,
                       "control_strength": float(control_strength)})
        _LAST_CKPT["controlnet"] = cn
    wf = _comfy_fill(json.loads(wf_path.read_text()), values)
    if os.environ.get("IAE_COMFYUI_STEPS"):  # meno passi: prove veloci o GPU lente
        for node in wf.values():
            if isinstance(node, dict) and "steps" in node.get("inputs", {}):
                node["inputs"]["steps"] = int(os.environ["IAE_COMFYUI_STEPS"])
    pid = json.loads(_http(url + "/prompt", json.dumps({"prompt": wf}).encode(),
                           {"Content-Type": "application/json"}))["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < 600:
        hist = json.loads(_http(f"{url}/history/{pid}", timeout=30))
        if pid in hist:
            for out in hist[pid].get("outputs", {}).values():
                for im in out.get("images", []):
                    q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""),
                                                "type": im.get("type", "output")})
                    data = _http(f"{url}/view?{q}", timeout=60)
                    return np.array(Image.open(io.BytesIO(data)).convert("RGB").resize((w, h)))
            raise GenError("ComfyUI ha finito senza immagini in uscita (manca un nodo SaveImage?)")
        time.sleep(1.0)
    raise GenError("ComfyUI: tempo scaduto (10 minuti)")


def _openai(img, mask, prompt, seed, negative="", model=None, size=None, url=None, **_):
    # url / IAE_OPENAI_BASE_URL: anche servizi compatibili con l'API immagini di OpenAI
    base = (url or os.environ.get("IAE_OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise GenError("manca OPENAI_API_KEY nelle variabili d'ambiente")
    model = model or os.environ.get("IAE_OPENAI_IMAGE_MODEL", DEFAULT_OPENAI_MODEL)
    h, w = img.shape[:2]
    full = prompt + (f". Evita: {negative}" if negative else "")
    hdr = {"Authorization": f"Bearer {key}"}
    sz = size or f"{w}x{h}"
    if mask is None:
        body = json.dumps({"model": model, "prompt": full, "size": sz, "n": 1}).encode()
        raw = _http(base + "/images/generations", body, {**hdr, "Content-Type": "application/json"})
    else:
        # maschera OpenAI: trasparente = da modificare, opaco = da tenere
        m = np.dstack([np.zeros_like(mask)] * 3 + [255 - mask]).astype(np.uint8)
        body, ctype = _multipart({"model": model, "prompt": full, "size": sz, "n": "1"},
                                 {"image": ("image.png", _png_bytes(img), "image/png"),
                                  "mask": ("mask.png", _png_bytes(m), "image/png")})
        raw = _http(base + "/images/edits", body, {**hdr, "Content-Type": ctype})
    res = json.loads(raw)
    item = (res.get("data") or [{}])[0]
    if item.get("b64_json"):
        data = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        data = _http(item["url"], timeout=120)
    else:
        raise GenError(f"risposta OpenAI senza immagine: {str(res)[:300]}")
    return np.array(Image.open(io.BytesIO(data)).convert("RGB").resize((w, h)))


_RUN = {"prova": _prova, "a1111": _a1111, "comfyui": _comfyui, "openai": _openai}


def run(backend: str, img: np.ndarray, mask: np.ndarray | None, prompt: str, seed: int | None = None, **kw):
    if backend not in _RUN:
        raise GenError(f"motore sconosciuto '{backend}'. Disponibili: {BACKENDS}")
    seed = int(seed if seed is not None else random.randint(0, 2**31 - 1))
    out = _RUN[backend](img, mask, prompt, seed, **kw)
    if out.shape[:2] != img.shape[:2]:
        out = cv2.resize(out, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_CUBIC)
    return out, seed


# ---------------------------------------------------------------- consenso cloud (per progetto)

def cloud_confirmed(project_path: Path) -> bool:
    f = Path(project_path) / "generative.json"
    return f.exists() and json.loads(f.read_text()).get("cloud_confirmed", False)


def confirm_cloud(project_path: Path) -> None:
    f = Path(project_path) / "generative.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    d["cloud_confirmed"] = True
    d["confirmed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    f.write_text(json.dumps(d, indent=2))


def generated_summary(doc, render_alpha) -> dict | None:
    """Quota dell'immagine finale fatta di pixel generati (per critica ed export)."""
    gl = [l for l in doc.drawable() if l.visible and getattr(l, "generated", None)]
    if not gl:
        return None
    W, H = doc.canvas.width, doc.canvas.height
    cov = np.zeros((H, W), np.float32)
    for l in gl:
        a = render_alpha(l)
        if a is not None:
            cov = np.maximum(cov, a)
    return {"percent": round(float(cov.mean()) * 100, 1),
            "layers": [{"id": l.id, "name": l.name, **{k: l.generated.get(k) for k in ("backend", "model", "prompt", "seed")}}
                       for l in gl]}
