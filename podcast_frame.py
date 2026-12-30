"""PODCAST en el marco nuevo (dirección C): el de los módulos de Video (`video_frame.VideoDeck`), con sus tareas. Sin selector: solo tiene una parte."""
from __future__ import annotations

from video_frame import VideoDeck


class PodcastDeck(VideoDeck):
    env, rest = "podcast", "Lo demás de Podcast"
    look = "podcast", "PF-VID"
    icons = {"pcams": "camara", "pmics": "grabar", "ptalk": "personas", "pquiet": "partir_clip", "pshots": "claqueta", "pedit": "al_editor", "more": "mas"}
    words = ("pmics", "ptalk", "pshots", "pedit")
    overflow = ("pmics", "ptalk", "pquiet", "pedit")
