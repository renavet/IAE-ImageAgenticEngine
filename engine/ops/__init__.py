"""Operazioni sul documento.

Ogni operazione modificante è una funzione `fn(project, **params) -> dict` registrata con @op in un modulo per
categoria. `apply_op` gestisce validazione, undo, salvataggio e cronologia: un'operazione o riesce del tutto o
lascia il documento com'era.

Questo pacchetto espone tutto ciò che c'era nel vecchio engine/ops.py (anche gli helper con il trattino basso,
usati da test e script), così `from engine.ops import ...` continua a funzionare.
"""
from __future__ import annotations

from importlib import import_module as _imp

_MODULES = ['core', 'documento', 'immagini', 'testo_forme', 'livelli', 'animazione', 'lettura', 'forme', 'ritocco', 'gruppi', 'tavole', 'componenti', 'varianti', 'stampa', 'svg']

for _m in _MODULES:  # in quest'ordine: l'ordine di registrazione delle operazioni resta quello di sempre
    _mod = _imp(f"{__name__}.{_m}")
    globals().update({k: v for k, v in vars(_mod).items() if not k.startswith("__")})
del _m, _mod, _imp
