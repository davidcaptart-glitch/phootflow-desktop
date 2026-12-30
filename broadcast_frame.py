"""BROADCAST en el marco nuevo (dirección C): arriba, Una pantalla · Multipantalla; abajo, sus tareas; el trabajo, en medio (`broadcast.view.Cast`)."""
from __future__ import annotations

from PySide6.QtCore import QRect

import broadcast.module as BM
import shell_frame_tasks as FT
from settings_link import tr
from shell_frame import EDGE_GAP


class CastDeck(FT.Deck):
    env = "ws:broadcast"
    parts = BM.PARTS
    specs = tuple((k, tr(w), tr(t), s, None) for k, w, t, s in BM.TASKS)
    icons = {"bset": "camara", "bdesk": "claqueta", "bdone": "a_video", "btv": "vista_previa"}

    def build(self) -> None:
        v = self.view
        self._selector()                                         # con pocas tareas el marco no lo pone solo
        self.part = v.part
        self.add_tasks(self.specs)
        v.turned.connect(self._turned)
        self._undo.append(lambda: v.turned.disconnect(self._turned))

    def alone(self) -> bool:
        s = self.fc.shell
        return self.view.window() is s and self.view.isVisible() and s.stack.currentWidget().isAncestorOf(self.view)

    def showing(self) -> bool:
        return not self.tucked and self.view.isVisible() and (self.alone() or self.view.window() is not self.fc.shell)

    def _turned(self) -> None:
        self.part = self.view.part
        self.soon.start()

    def away(self) -> list[str]:
        mine = next(ts for k, _w, ts in self.parts if k == self.part)
        return [t[0] for t in self.specs if t[0] not in mine]

    def part_of(self, key: str) -> str:
        return self.part

    def set_part(self, part: str) -> None:
        self.view.set_part(part)
        self.part = self.view.part                               # grabando, o sin cámaras, se queda donde está

    def value(self, key: str) -> str:
        return self.view.value(key)

    def is_on(self, key: str) -> bool:
        return self.view.is_on(key)

    def press(self, key: str) -> None:
        self.view.press(key)

    def has_panel(self) -> bool:
        return False

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        r, side = d["r"], self.pen_side()
        x0, x1 = d["left"], r.right() + 1 - EDGE_GAP
        if side == "left":
            x0 += self.side_w() + 12
        elif side:
            x1 -= self.side_w() + 12
        floor = d["bottom"] - self.fc.low - 4 if side else d["floor"]
        box = QRect(x0, d["top"], max(200, x1 - x0), max(120, floor - 12 - d["top"]))
        m[:] = [box.x() - r.x(), box.y() - r.y(), r.right() - box.right(), r.bottom() - box.bottom()]

    def sync(self) -> None:
        self.bt["bdesk"].setEnabled(self.view.has())
        super().sync()

    def paint(self, _tone: str) -> None:
        self.view.cast.dress()
