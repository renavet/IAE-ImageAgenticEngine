"""Modelli di visione: scaricati al primo uso e verificati con SHA-256.

Si cercano, nell'ordine: la cartella `models/` del repo (chi li ha già), `IAE_MODELS_DIR`, poi la cache utente
(`~/.cache/image-agentic-engine/models`, su Windows `%LOCALAPPDATA%`). Se mancano vengono scaricati dalla
OpenCV Zoo. Per scaricarli tutti in anticipo (es. prima di lavorare offline):

    python -m engine.models
"""
from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

from .project import PACKAGE_ROOT

_ZOO = "https://github.com/opencv/opencv_zoo/raw/main/models/"

MODELS: dict[str, dict] = {
    "face_yunet": {
        "file": "face_detection_yunet_2023mar.onnx",
        "url": _ZOO + "face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "sha256": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        "use": "volti (inspect, testo sopra i volti, teste)",
    },
    "person_mediapipe": {
        "file": "person_detection_mediapipe_2023mar.onnx",
        "url": _ZOO + "person_detection_mediapipe/person_detection_mediapipe_2023mar.onnx",
        "sha256": "47fd5599d6fa17608f03e0eb0ae230baa6e597d7e8a2c8199fe00abea55a701f",
        "use": "persone (pose)",
    },
    "pose_mediapipe": {
        "file": "pose_estimation_mediapipe_2023mar.onnx",
        "url": _ZOO + "pose_estimation_mediapipe/pose_estimation_mediapipe_2023mar.onnx",
        "sha256": "9d89c599319a18fb7d2e28451a883476164543182bafca5f09eb2cf767ed2f3f",
        "use": "pose (figure, maglie)",
    },
}


class ModelError(RuntimeError):
    pass


def cache_dir() -> Path:
    env = os.environ.get("IAE_MODELS_DIR")
    if env:
        return Path(env).expanduser()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "image-agentic-engine" / "models"


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def path(name: str, download: bool = True) -> Path:
    """Percorso locale del modello `name`, scaricandolo se serve."""
    m = MODELS[name]
    for d in (PACKAGE_ROOT / "models", cache_dir()):
        p = d / m["file"]
        if p.exists():
            return p
    if not download:
        raise ModelError(f"modello {m['file']} non presente")
    dest = cache_dir() / m["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    try:
        with urllib.request.urlopen(m["url"], timeout=60) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise ModelError(f"non riesco a scaricare {m['file']} ({e}). Scaricalo a mano da {m['url']} "
                         f"e mettilo in {dest.parent}") from e
    got = _sha256(tmp)
    if got != m["sha256"]:
        tmp.unlink(missing_ok=True)
        raise ModelError(f"{m['file']}: il file scaricato non corrisponde (sha256 {got[:12]}…)")
    os.replace(tmp, dest)
    return dest


def main() -> int:
    ok = True
    for name, m in MODELS.items():
        try:
            print(f"{m['file']}: {path(name)}  [{m['use']}]")
        except ModelError as e:
            ok = False
            print(f"ERRORE {e}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
