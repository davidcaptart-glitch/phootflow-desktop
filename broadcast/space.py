"""BROADCAST como espacio de trabajo de Video, sobre el marco común (`workspaces.view_kit`). Se entra directo a la mesa: no hay inicio que cruzar.
La pantalla (`module.BroadcastView`) presta sus tareas al marco (`broadcast_frame.CastDeck`), como la escena de CINEMATICS."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

import workspaces.view_kit as VK
from broadcast.module import BroadcastView


class _Stage(QWidget):
    def __init__(self, film):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(film)

    def lends(self) -> bool:
        return True

    def bleed(self, _px: int) -> None:
        """Llega a los cuatro bordes."""


class BroadcastSpace(QWidget):
    renamed = Signal()

    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg, self.host = cfg_dir, host
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.frame = VK.WorkspaceFrame("broadcast", layout="route")
        v.addWidget(self.frame)
        self.film = BroadcastView(cfg_dir)
        self.film.renamed.connect(self._named)
        self.frame.add_page("panel", "Broadcast", "play", _Stage(self.film))
        self.frame.go("panel")

    def _named(self) -> None:
        self.renamed.emit()
        fc = getattr(self.window(), "frame_c", None)             # el nombre de arriba
        if fc is not None and fc.on:
            fc._soon.start()

    def set_air(self, _m) -> None:
        """Sus grupos ya dejan sitio al marco."""

    # ------------------------------------------------------------ lo que pide el programa
    @property
    def doc(self) -> dict | None:
        return {"name": self.film.title()} if self.film.has() else None

    def set_name(self, name: str) -> None:
        self.film.set_name(name.removeprefix("●").strip())

    def export_current(self) -> None:
        self.film.export()

    def save_now(self) -> None:
        self.film.save_now()

    def may_close(self) -> bool:
        return self.film.may_close()

    def shutdown(self) -> None:
        self.film.shutdown()

    def theme_changed(self) -> None:
        self.film.cast.dress()
