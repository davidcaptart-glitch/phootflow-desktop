"""PODCAST como espacio de trabajo de Video, sobre el marco común (`workspaces.view_kit`). Se entra directo a la charla: no hay inicio que cruzar.
La vista (`podcast.view.PodcastView`) presta sus tareas al marco (`podcast_frame.PodcastDeck`), como la mesa de BROADCAST."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

import workspaces.view_kit as VK
from podcast.view import PodcastView


class _Talk(QWidget):
    def __init__(self, film):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(film)

    def lends(self) -> bool:
        return True

    def bleed(self, _px: int) -> None:
        """Llega a los cuatro bordes."""


class PodcastSpace(QWidget):
    renamed = Signal()

    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg, self.host = cfg_dir, host
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.frame = VK.WorkspaceFrame("podcast", layout="route")
        v.addWidget(self.frame)
        self.film = PodcastView(cfg_dir)
        self.film.renamed.connect(self._named)
        self.frame.add_page("panel", "Podcast", "play", _Talk(self.film))
        self.frame.go("panel")

    def _named(self) -> None:
        self.renamed.emit()
        fc = getattr(self.window(), "frame_c", None)             # el nombre de arriba
        if fc is not None and fc.on:
            fc._soon.start()

    def set_air(self, _m) -> None:
        """Sus grupos ya dejan sitio al marco."""

    # ------------------------------------------------------------ lo que pide el programa
    doc = property(lambda self: None if self.film.fresh else self.film.doc)

    def set_name(self, name: str) -> None:
        self.film.set_name(name)

    def new_doc(self) -> None:
        self.film.new_doc()

    def open_project(self, pid: str) -> bool:
        return pid == self.film.doc["id"] or self.film.open_project(pid)

    def open_path(self, path: str) -> bool:
        return self.film.open_path(path)

    def export_current(self) -> None:
        self.film.export()

    def save_now(self) -> bool:
        return self.film.save_now()

    def may_close(self) -> bool:
        return self.film.may_close()

    def shutdown(self) -> None:
        self.film.shutdown()

    def theme_changed(self) -> None:
        self.film.theme_changed()
