"""PODCAST en el marco nuevo (dirección C): el de los módulos de Video (`video_frame.VideoDeck`), con sus tareas. Sin selector: solo tiene una parte.
La vista va dentro de su espacio (`podcast.space.PodcastSpace`)."""
from __future__ import annotations

from video_frame import VideoDeck


class PodcastDeck(VideoDeck):
    env, rest = "ws:podcast", "Lo demás de Podcast"
    look = "podcast", "PF-VID"
    icons = {"pcams": "camara", "pmics": "grabar", "ptalk": "personas", "pquiet": "partir_clip", "pshots": "claqueta", "pedit": "al_editor", "more": "mas"}
    words = ("pmics", "ptalk", "pshots", "pedit")
    overflow = ("pmics", "ptalk", "pquiet", "pedit")

    def alone(self) -> bool:
        s = self.fc.shell
        return self.view.window() is s and self.view.isVisible() and s.stack.currentWidget().isAncestorOf(self.view)

    def showing(self) -> bool:
        return not self.tucked and self.view.isVisible() and (self.alone() or self.view.window() is not self.fc.shell)
