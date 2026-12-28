"""Versioni del formato `.iae` e migrazioni.

Ogni `doc.json` porta `version`. All'apertura i documenti vecchi vengono aggiornati passo per passo
(v0 -> v1 -> ...) prima della validazione; l'originale resta accanto come `doc.v<N>.json`. Un documento
scritto da un engine più recente non viene aperto (né sovrascritto).

Regola per chi cambia il modello: ogni modifica che rende invalido un doc.json esistente (campo rinominato o
tolto, valori con un significato diverso) alza SCHEMA_VERSION in model.py e aggiunge qui la funzione che
porta il JSON dalla versione precedente alla nuova, con un test in tests/test_engine.py. I campi nuovi con
un valore predefinito non richiedono una migrazione.

Uso da riga di comando:  python -m engine.migrate progetto.iae [altri.iae ...] [--write]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable

from .model import SCHEMA_VERSION


class FormatError(Exception):
    """Documento che non si può aprire: troppo nuovo o non valido. Il messaggio è per una persona."""


def _v0_to_v1(d: dict, notes: list[str]) -> dict:
    """v1 (engine 0.20): gruppi, tavole, componenti e animazione sono già campi opzionali, quindi il JSON resta
    lo stesso. Si ripuliscono i riferimenti rotti che le versioni precedenti potevano lasciare (un livello
    ritagliato su un livello eliminato rompeva il render; un livello in un gruppo che non c'è più)."""
    layers = d.get("layers") or []
    ids = {l.get("id") for l in layers}
    groups = {l.get("id") for l in layers if l.get("type") == "group"}
    for l in layers:
        if l.get("clip_to") and l["clip_to"] not in ids:
            notes.append(f"{l.get('id')}: tolto il ritaglio su '{l['clip_to']}', che non esiste più")
            l["clip_to"] = None
        if l.get("group") and l["group"] not in groups:
            notes.append(f"{l.get('id')}: tolto dal gruppo '{l['group']}', che non esiste più")
            l["group"] = None
    return d


MIGRATIONS: dict[int, Callable[[dict, list[str]], dict]] = {
    0: _v0_to_v1,
}


def upgrade(data: dict) -> tuple[dict, int, list[str]]:
    """Porta il JSON grezzo alla versione corrente. Restituisce (dati, versione di partenza, note)."""
    if not isinstance(data, dict):
        raise FormatError("doc.json non contiene un documento")
    start = v = int(data.get("version", 0))
    if v > SCHEMA_VERSION:
        raise FormatError(f"il progetto è nel formato v{v}, questo engine legge fino alla v{SCHEMA_VERSION}: "
                          "aggiorna image-agentic-engine per aprirlo")
    notes: list[str] = []
    while v < SCHEMA_VERSION:
        step = MIGRATIONS.get(v)
        if step is None:
            raise FormatError(f"manca la migrazione dal formato v{v}")
        data = step(data, notes)
        v += 1
        data["version"] = v
    return data, start, notes


def describe_validation_error(e) -> str:
    """Errori di validazione pydantic in italiano leggibile (i primi 5)."""
    out = []
    for err in e.errors()[:5]:
        loc = ".".join(str(x) for x in err.get("loc", ()))
        if err.get("type") == "extra_forbidden":
            out.append(f"campo sconosciuto '{loc}'")
        else:
            out.append(f"{loc}: {err.get('msg')}")
    more = len(e.errors()) - len(out)
    return "; ".join(out) + (f" (e altri {more})" if more > 0 else "")


def check(path: Path, write: bool = False) -> str:
    from .model import Document
    from pydantic import ValidationError
    f = Path(path) / "doc.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    try:
        data, start, notes = upgrade(data)
        Document.model_validate(data)
    except FormatError as e:
        return f"{path}: NON APRIBILE - {e}"
    except ValidationError as e:
        return f"{path}: NON VALIDO - {describe_validation_error(e)}"
    if start == SCHEMA_VERSION:
        return f"{path}: già alla v{SCHEMA_VERSION}"
    if write:
        from .project import Project
        Project.open(path)  # migra, fa la copia di sicurezza e salva
    verb = "aggiornato" if write else "da aggiornare"
    return f"{path}: v{start} -> v{SCHEMA_VERSION} {verb}" + "".join(f"\n  - {n}" for n in notes)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    write = "--write" in argv
    paths = [a for a in argv if a != "--write"]
    if not paths:
        print(__doc__)
        return 2
    for p in paths:
        print(check(Path(p), write))
    if not write:
        print("(prova senza modifiche: aggiungi --write per aggiornare)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
