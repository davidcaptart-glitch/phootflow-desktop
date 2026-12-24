"""El diseño del trabajo a la vista, sin abrir el Designer: la pieza en el centro y sus partes en la tira «Capas».

Solo se mira: pinta con `vector_render` lo que hay guardado y no cambia el documento. Las partes son las capas del
diseño; si solo hay una capa, los objetos que tiene dentro.
"""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPixmap, QColor, QPen
from PySide6.QtWidgets import QWidget

import theme
import vector_model as VM
import vector_render as VR
from engraving import products as PR

MAX_PARTS = 300
THUMB = 480             # lado largo al que se pinta una parte antes de encuadrarla
DIM = 0.22              # las demás partes, mientras se mira una


def parts(vd: dict | None) -> list[dict]:
    """Las partes visibles del diseño, la de más arriba primero. La guía de la pieza no cuenta."""
    if vd is None:
        return []
    layers = [n for n in VM.layers(vd) if not n.get("pf_role") and n.get("visible", True)]
    if len(layers) == 1:
        layers = [n for n in layers[0].get("children", []) if n.get("visible", True)]
    return [n for n in reversed(layers) if n["type"] != "group" or n.get("children")][:MAX_PARTS]


def part_name(n: dict) -> tuple[str, str]:
    """(nombre, qué es) para la tira."""
    kind = VM.TYPE_NAMES.get(n["type"], "Objeto")
    text = " ".join(str(n.get("text") or "").split())
    name = n.get("name") or kind
    if n["type"] == "text" and text and name == kind:
        name = f"«{text[:40]}»"
    return name, "" if name == kind else kind


def render(vd: dict, long_px: int, only: str = "", hide: set | None = None) -> QImage:
    """La mesa del diseño sin la guía, transparente; `only` = solo esa parte."""
    ab = vd["artboards"][0]
    s = long_px / max(1e-6, ab["w"], ab["h"])
    img = QImage(max(1, round(ab["w"] * s)), max(1, round(ab["h"] * s)), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    skip = {n["id"] for n in VM.layers(vd) if n.get("pf_role")} | (hide or set())
    if only:
        skip |= {n["id"] for n in parts(vd) if n["id"] != only}
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.scale(s, s)
    p.translate(-ab["x"], -ab["y"])
    VR.paint_document(p, vd, skip)
    p.end()
    return img


def thumb(vd: dict, pid: str) -> QPixmap | None:
    """Una parte encuadrada sobre blanco (el material), para la tira."""
    import numpy as np
    img = render(vd, THUMB, pid).convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, 3::4]
    ys, xs = np.nonzero(a[:, :img.width()] > 8)
    if not len(xs):
        return None
    box = QRect(int(xs.min()), int(ys.min()), int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1)
    pm = QPixmap(160, 90)
    pm.fill(Qt.white)
    p = QPainter(pm)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    k = min(140 / box.width(), 74 / box.height())
    w, h = box.width() * k, box.height() * k
    p.drawImage(QRectF((160 - w) / 2, (90 - h) / 2, w, h), img, QRectF(box))
    p.end()
    return pm


class DesignStage(QWidget):
    """La pieza a escala con el diseño encima. `focus` = la parte elegida: las demás se ven apagadas."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 220)
        self.vd: dict | None = None
        self.piece: dict | None = None
        self.focus = ""
        self.note = ""
        self._cache: dict = {}

    def show_design(self, vd: dict | None, piece: dict | None, focus: str = "", note: str = "") -> None:
        if vd is not self.vd:
            self._cache.clear()
        self.vd, self.piece, self.focus, self.note = vd, piece, focus, note
        self.update()

    def _image(self, side: int, only: str) -> QImage:
        if (side, only) not in self._cache:
            if len(self._cache) > 6:
                self._cache.clear()
            self._cache[(side, only)] = render(self.vd, side, only)
        return self._cache[(side, only)]

    def paintEvent(self, _e) -> None:
        g = QPainter(self)
        g.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        g.fillRect(self.rect(), QColor(theme.BG))
        if not self.piece:
            return
        w, h = PR.flat_size_mm(self.piece)
        s = min((self.width() - 48) / max(w, 1e-6), (self.height() - 48) / max(h, 1e-6))
        r = QRectF((self.width() - w * s) / 2, (self.height() - h * s) / 2, w * s, h * s)
        path = QPainterPath()
        if self.piece["shape"] == "circle":
            path.addEllipse(r)
        else:
            path.addRoundedRect(r, self.piece["radius_mm"] * s, self.piece["radius_mm"] * s)
        g.fillPath(path, Qt.white)
        if self.vd is not None:
            side = max(1, round(max(r.width(), r.height()) * self.devicePixelRatioF()))
            if self.focus:
                g.setOpacity(DIM)
            g.drawImage(r, self._image(side, ""))
            g.setOpacity(1.0)
            if self.focus:
                g.drawImage(r, self._image(side, self.focus))
        g.setPen(QPen(QColor(PR.GUIDE_COLORS["hole"]), 1.2))
        for x, y, d in self.piece["holes"]:
            c = QRectF(r.x() + (x - d / 2) * s, r.y() + (y - d / 2) * s, d * s, d * s)
            g.setBrush(QColor(theme.BG))
            g.drawEllipse(c)
        if self.note:
            g.setPen(QColor(theme.MUTED) if self.vd is not None else Qt.darkGray)
            g.drawText(r.adjusted(12, 12, -12, -12), Qt.AlignCenter | Qt.TextWordWrap, self.note)
