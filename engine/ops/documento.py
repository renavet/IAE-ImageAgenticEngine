"""Operazioni sul documento: canvas e luce."""
from __future__ import annotations

from typing import Optional
from .. import render as R
from ..project import Project

from .core import op


@op
def set_canvas(project: Project, width: Optional[int] = None, height: Optional[int] = None,
               background: Optional[str] = None, profile: Optional[str] = None) -> dict:
    """Cambia dimensioni, colore di sfondo o profilo del canvas. `profile` (vedi `profiles`) imposta le
    misure giuste e attiva critica e anteprime specifiche: instagram_post, instagram_story, tiktok, ..."""
    c = project.doc.canvas
    if profile:
        from .. import profiles
        prof = profiles.get(profile)
        c.profile = profile
        c.width, c.height = prof["size"]
    if width:
        c.width = width
    if height:
        c.height = height
    if background:
        R.parse_color(background)
        c.background = background
    return {}


# ================================================================ immagini
