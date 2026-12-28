"""Progetto su disco (cartella .iae) + cronologia con undo/redo."""
from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path

from .model import Canvas, Document

PACKAGE_ROOT = Path(__file__).resolve().parent.parent  # cartella del repo
MAX_UNDO = 200


class Project:
    """Una cartella `nome.iae/` con doc.json, history.jsonl e assets/."""

    def __init__(self, path: str | Path, doc: Document):
        self.path = Path(path).resolve()
        self.doc = doc
        self.revision = 0  # cresce a ogni modifica: la GUI la usa per sapere quando aggiornarsi
        self._undo: list[str] = []
        self._redo: list[str] = []
        self.lock = threading.RLock()
        self._rcache = None  # (revision, snapshot_ids, keep_alpha, RenderResult): un render per revisione

    # ------------------------------------------------------------ disco
    @classmethod
    def create(cls, path: str | Path, width=1280, height=720, background="#000000", overwrite=False,
               profile: str | None = None) -> "Project":
        path = Path(path)
        if (path / "doc.json").exists():
            if not overwrite:
                raise FileExistsError(f"{path} contiene già un progetto")
            shutil.rmtree(path)
        (path / "assets").mkdir(parents=True, exist_ok=True)
        if profile:
            from .profiles import get
            width, height = get(profile)["size"]
        p = cls(path, Document(canvas=Canvas(width=width, height=height, background=background, profile=profile)))
        p.save()
        return p

    @classmethod
    def open(cls, path: str | Path) -> "Project":
        """Apre un progetto, aggiornando i formati vecchi (vedi migrate.py). Il doc.json originale di una
        versione precedente resta accanto come doc.v<N>.json."""
        from pydantic import ValidationError
        from .migrate import FormatError, describe_validation_error, upgrade
        path = Path(path)
        f = path / "doc.json"
        if not f.exists():
            raise FileNotFoundError(f"{path} non contiene un progetto (manca doc.json)")
        raw = f.read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            bak = path / "doc.json.bak"
            hint = " (c'è una copia precedente in doc.json.bak)" if bak.exists() else ""
            raise FormatError(f"doc.json è danneggiato alla riga {e.lineno}{hint}") from e
        data, start, notes = upgrade(data)
        try:
            doc = Document.model_validate(data)
        except ValidationError as e:
            raise FormatError(f"{path.name}: {describe_validation_error(e)}") from e
        (path / "assets").mkdir(exist_ok=True)
        p = cls(path, doc)
        if start != doc.version:
            keep = path / f"doc.v{start}.json"
            if not keep.exists():
                keep.write_text(raw, encoding="utf-8")
            p.save()
            p.log("migrate", {"from": start, "to": doc.version}, "engine", {"notes": notes} if notes else None)
        return p

    @classmethod
    def open_or_create(cls, path: str | Path, **kw) -> "Project":
        return cls.open(path) if (Path(path) / "doc.json").exists() else cls.create(path, **kw)

    def save(self) -> None:
        """Salvataggio atomico: si scrive un file temporaneo, lo si forza su disco e solo allora si sostituisce
        doc.json. La versione precedente resta in doc.json.bak. Un crash a metà non lascia mai un doc.json
        a metà."""
        import os
        f = self.path / "doc.json"
        tmp = self.path / "doc.json.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(self.doc.model_dump_json(indent=2))
            fh.flush()
            os.fsync(fh.fileno())
        if f.exists():  # doc.json non sparisce mai, nemmeno per un istante: la copia è un collegamento
            bak = self.path / "doc.json.bak"
            try:
                bak.unlink(missing_ok=True)
                os.link(f, bak)
            except OSError:
                shutil.copy2(f, bak)
        os.replace(tmp, f)

    def resolve(self, rel: str) -> Path:
        """Percorso di un asset: prima nel progetto, poi nel repo (font inclusi)."""
        p = Path(rel)
        if p.is_absolute():
            return p
        for base in (self.path, PACKAGE_ROOT):
            cand = base / p
            if cand.exists():
                return cand
        return self.path / p

    def log(self, op: str, params: dict, author: str, result: dict | None = None) -> None:
        entry = {"t": round(time.time(), 3), "author": author, "op": op, "params": params}
        if result:
            entry["result"] = result
        with open(self.path / "history.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def history(self, limit: int = 100) -> list[dict]:
        f = self.path / "history.jsonl"
        if not f.exists():
            return []
        lines = f.read_text(encoding="utf-8").splitlines()[-limit:]
        return [json.loads(l) for l in lines if l.strip()]

    # ------------------------------------------------------------ undo
    def checkpoint(self) -> None:
        """Da chiamare PRIMA di una modifica."""
        self._undo.append(self.doc.model_dump_json())
        if len(self._undo) > MAX_UNDO:
            self._undo.pop(0)
        self._redo.clear()

    def rendered(self, *, keep_alpha: bool = False, snapshot_before=None):
        """Render del documento corrente, memorizzato per revisione: anteprima GUI, inspect, critique ed
        export della stessa revisione condividono un solo passaggio. Non modificare il risultato."""
        from . import render as R
        if snapshot_before is None and not keep_alpha:
            # un solo render "completo" per revisione: serve sia all'anteprima sia a inspect/critique,
            # così le richieste parallele della GUI non lo rifanno due volte
            from .vision import snapshot_ids
            snapshot_before, keep_alpha = snapshot_ids(self.doc), True
        need = frozenset(snapshot_before or ())
        with self.lock:
            c = self._rcache
            if c and c[0] == self.revision and c[4] is self.doc and need <= c[1] and (c[2] or not keep_alpha):
                return c[3]
            if c and c[0] == self.revision and c[4] is self.doc:  # stessa revisione ma serve di più: unisce le richieste
                need, keep_alpha = need | c[1], keep_alpha or c[2]
            if getattr(self, "_ckpt", None) is None:
                self._ckpt = R.Checkpoints()
            res = R.render(self.doc, self.resolve, keep_alpha=keep_alpha, snapshot_before=set(need),
                           checkpoints=self._ckpt)
            self._rcache = (self.revision, need, keep_alpha, res, self.doc)
            return res

    def commit(self) -> None:
        self.revision += 1
        self.save()

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self.doc.model_dump_json())
        self.doc = Document.model_validate_json(self._undo.pop())
        self.commit()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self.doc.model_dump_json())
        self.doc = Document.model_validate_json(self._redo.pop())
        self.commit()
        return True
