"""Un biglietto animato: gli stessi livelli di un'immagine, più una timeline. Esporta GIF (e MP4 se c'è ffmpeg).

    python examples/biglietto_animato.py            -> examples/out/biglietto.iae/export/
"""
from pathlib import Path

from engine import motion
from engine.ops import apply_batch, export
from engine.project import Project

OUT = Path(__file__).resolve().parent / "out" / "biglietto.iae"
p = Project.create(OUT, width=800, height=800, background="#FFF4E6", overwrite=True)
apply_batch(p, [
    {"op": "add_shape", "params": {"shape": "ellipse", "x": 250, "y": 120, "width": 300, "height": 300, "fill": "#FF6B6B"}},
    {"op": "add_text", "params": {"text": "BUON", "x": 120, "y": 470, "size": 110, "font": "fonts/Anton-Regular.ttf", "color": "#2D3047"}},
    {"op": "add_text", "params": {"text": "ANNO", "x": 400, "y": 470, "size": 110, "font": "fonts/Anton-Regular.ttf", "color": "#2D3047"}},
    {"op": "add_text", "params": {"text": "da tutti noi", "x": 300, "y": 640, "size": 36, "color": "#7A7D8C"}},
    {"op": "set_timeline", "params": {"duration": 3.5, "fps": 20}},
    {"op": "animate_preset", "params": {"layer_id": "$0.layer_id", "preset": "pop_in", "start": 0.1, "duration": 0.7}},
    {"op": "stagger", "params": {"layer_ids": ["$1.layer_id", "$2.layer_id"], "preset": "slide_in_up", "start": 0.6, "step": 0.2}},
    {"op": "animate_preset", "params": {"layer_id": "$3.layer_id", "preset": "typewriter", "start": 1.4, "duration": 0.8}},
    {"op": "animate_preset", "params": {"layer_id": "$0.layer_id", "preset": "pulse", "start": 2.6, "duration": 0.6}},
])
(OUT / "export").mkdir(exist_ok=True)
(OUT / "export" / "fotogrammi.jpg").write_bytes(motion.filmstrip(p, n=8, width=200))
if motion.ffmpeg_exe():
    print(export(p, "export/biglietto.gif"))
    print(export(p, "export/biglietto.mp4"))
else:
    print("ffmpeg non trovato: c'è solo export/fotogrammi.jpg (pip install 'image-agentic-engine[video]')")
