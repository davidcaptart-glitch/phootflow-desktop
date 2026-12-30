"""COMPOSE en el marco (dirección C, D-526): la canción arriba, lo de abajo hasta las tareas y el panel, a todo lo alto, a la derecha."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect

import shell_inside as IN
from shell_frame import EDGE_GAP
from video_frame import GAP, VideoDeck


class MusicDeck(VideoDeck):
    env, rest = "music", "Lo demás de Compose"
    look = "music", "PF-MUS"
    icons = {"pick": "elegir_2d", "pencil": "lapiz", "track": "pistas_mezcla", "sound": "musica", "loops": "bucle", "notes": "notas", "chords": "acordes", "play": "piano",
             "tempo": "pulsos", "key": "tono", "parts": "partes", "split": "partir_clip", "more": "mas"}
    words = ()
    overflow = ("parts", "split", "key", "tempo", "loops", "notes")

    def build(self) -> None:
        import assistant_ui as AU
        super().build()
        v = self.view
        was = v.board.property(AU.AVOID)
        v.board.setProperty(AU.AVOID, True)
        self._undo.append(lambda: v.board.setProperty(AU.AVOID, was))

    def _transport(self) -> list:
        v = self.view
        return [*super()._transport(), v.b_loop, v.b_click, v.b_fit]

    def low_need(self) -> int:
        """Al pasar de lápiz (tareas de pie, a un lado) a dedo, el marco pregunta antes de tumbarlas: su alto de pie no cuenta."""
        return min(super().low_need(), 140)

    def is_on(self, key: str) -> bool:
        return super().is_on(key) or key == self.view.tool

    def lay_extra(self, d: dict, show: bool, m: list) -> None:
        v, r, edge = self.view, d["r"], self.pen_side()
        off = v.mapTo(self.host, QPoint(0, 0)) if self.host is not v else QPoint(0, 0)
        x0, x1 = d["left"], r.right() + 1 - EDGE_GAP
        if edge == "left":
            x0 += self.side_w() + GAP
        elif edge:
            x1 -= self.side_w() + GAP
        floor = d["floor"] if edge or self.host is v else min(d["floor"], d["bottom"] - self.fc.low - 4)
        box = QRect(x0, d["top"], x1 - x0, max(200, floor - 2 - d["top"]))
        if show and self.at and self.has_panel():
            p = self.panel.geometry()
            self.panel.setGeometry(p.x(), box.y(), p.width(), max(140, min(box.height(), self.need_h(p.width()))))
            if box.width() - p.width() - 14 >= 480:              # en una muy estrecha, el panel va encima
                box = QRect(p.right() + 15, box.y(), x1 - p.right() - 15, box.height()) if edge == "left" else QRect(x0, box.y(), p.x() - 14 - x0, box.height())
        for b in self._transport():
            b.set_mode(self.fc.mode or "mouse")
        self.free = box.translated(-off)
        v.lay_song(self.free)
        self.place_notice()

    def paint(self, tone: str) -> None:
        super().paint(tone)
        IN.dress(self.view.seg_grid, *self.look, self.fc.mode or "mouse")
