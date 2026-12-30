"""VECTOR: perfil de anchura del trazo en la ventana — acciones y editor (`WidthProfileEditor(view)`).

El editor enseña el perfil del primer objeto elegido como una franja que se estrecha y ensancha: arrastrar un punto
lo mueve (los extremos solo en vertical), doble clic añade uno, clic derecho lo quita. Arriba, los perfiles hechos
(`vector_width.PRESETS`). Un arrastre = un paso del historial (`merge`). Se aplica a todos los objetos elegidos que
tienen trazo. Menús y panel acoplado, la sesión de diseño.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QLabel, QVBoxLayout, QWidget

import vector_ops as VO
import vector_width as VW


def _targets(view) -> list[dict]:
    c = view.canvas
    if c.doc is None:
        return []
    return [n for n in VO.leaves(c.doc, c.sel) if VW.can_carry(n) and (n.get("style") or {}).get("stroke")]


def apply(view, profile, merge: str = "") -> bool:
    """Pone el perfil (lista, nombre de PRESETS o None) a lo elegido con trazo."""
    ids = [n["id"] for n in _targets(view)]
    if not ids:
        view.canvas.message.emit("Elige un trazado, forma o línea con trazo")
        return False
    n = view.canvas.do("Perfil de anchura", lambda tx: VW.set_profile(tx, view.canvas.doc, ids, profile), merge=merge)
    if n == 0 and not merge:
        view.canvas.message.emit("El trazo ya es así")
    return True


class ProfileCurve(QWidget):
    """La franja del perfil con sus puntos."""
    changed = Signal(list, bool)   # perfil, terminado (al soltar)
    R = 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 70)
        self.profile = [[0.0, 1.0], [1.0, 1.0]]
        self.drag = None

    def set_profile(self, prof) -> None:
        self.profile = [list(p) for p in (VW.clean(prof) or [[0.0, 1.0], [1.0, 1.0]])]
        self.drag = None
        self.update()

    def _area(self) -> QRectF:
        return QRectF(self.R + 2, self.R + 2, self.width() - 2 * self.R - 4, self.height() - 2 * self.R - 4)

    def _pos(self, t, w) -> QPointF:
        a = self._area()
        return QPointF(a.left() + t * a.width(), a.center().y() - w * a.height() / 2)

    def _value(self, pt: QPointF):
        a = self._area()
        t = (pt.x() - a.left()) / max(a.width(), 1)
        w = (a.center().y() - pt.y()) / max(a.height() / 2, 1)
        return max(0.0, min(1.0, t)), max(0.0, min(1.0, abs(w)))

    def _hit(self, pt: QPointF):
        for i, (t, w) in enumerate(self.profile):
            q = self._pos(t, w)
            if (q - pt).manhattanLength() <= self.R * 2.5:
                return i
        return None

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a = self._area()
        p.setPen(QPen(QColor(128, 128, 128, 90), 1, Qt.DashLine))
        p.drawLine(QPointF(a.left(), a.center().y()), QPointF(a.right(), a.center().y()))
        top, bot = QPainterPath(), []
        steps = 80
        for i in range(steps + 1):
            t = i / steps
            q = self._pos(t, VW.value(self.profile, t))
            (top.moveTo if i == 0 else top.lineTo)(q)
            bot.append(QPointF(q.x(), 2 * a.center().y() - q.y()))
        for q in reversed(bot):
            top.lineTo(q)
        top.closeSubpath()
        p.fillPath(top, QColor(120, 140, 200, 150))
        p.setPen(QPen(self.palette().text().color(), 1))
        for t, w in self.profile:
            p.setBrush(self.palette().base())
            p.drawEllipse(self._pos(t, w), self.R, self.R)

    def mousePressEvent(self, e):
        i = self._hit(e.position())
        if e.button() == Qt.RightButton:
            if i is not None and 0 < i < len(self.profile) - 1:
                del self.profile[i]
                self.update()
                self.changed.emit([list(p) for p in self.profile], True)
            return
        self.drag = i

    def mouseMoveEvent(self, e):
        if self.drag is None:
            return
        t, w = self._value(e.position())
        i = self.drag
        if i in (0, len(self.profile) - 1):
            t = self.profile[i][0]
        else:
            t = max(self.profile[i - 1][0] + 0.01, min(self.profile[i + 1][0] - 0.01, t))
        self.profile[i] = [round(t, 4), round(w, 4)]
        self.update()
        self.changed.emit([list(p) for p in self.profile], False)

    def mouseReleaseEvent(self, _e):
        if self.drag is not None:
            self.drag = None
            self.changed.emit([list(p) for p in self.profile], True)

    def mouseDoubleClickEvent(self, e):
        t, _w = self._value(e.position())
        if self._hit(e.position()) is not None:
            return
        self.profile.append([round(t, 4), round(VW.value(self.profile, t), 4)])
        self.profile.sort(key=lambda p: p[0])
        self.update()
        self.changed.emit([list(p) for p in self.profile], True)


class WidthProfileEditor(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self._busy = False
        self._drag_n = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.combo = QComboBox()
        for k, (name, _v) in VW.PRESETS.items():
            self.combo.addItem(name, k)
        self.combo.addItem("Personalizado", "")
        self.combo.activated.connect(self._preset)
        lay.addWidget(self.combo)
        self.curve = ProfileCurve()
        self.curve.changed.connect(self._edited)
        lay.addWidget(self.curve)
        self.hint = QLabel("Arrastra los puntos · doble clic: añadir · clic derecho: quitar")
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        view.canvas.selectionChanged.connect(self.refresh)
        view.canvas.docChanged.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        if self._busy:
            return
        ts = _targets(self.view)
        self.setEnabled(bool(ts))
        prof = VW.profile_of(ts[0].get("style")) if ts else None
        if self.curve.drag is None:
            self.curve.set_profile(prof)
        k = VW.preset_of(prof) if prof else "uniform"
        self.combo.setCurrentIndex(max(0, self.combo.findData(k if k is not None else "")))

    def _preset(self, _i=None) -> None:
        k = self.combo.currentData()
        if not k:
            return
        self._busy = True
        try:
            apply(self.view, k)
        finally:
            self._busy = False
        self.refresh()

    def _edited(self, prof: list, done: bool) -> None:
        self._busy = True
        try:
            apply(self.view, prof, merge=f"width:{self._drag_n}")
        finally:
            self._busy = False
        if done:
            self._drag_n += 1   # el siguiente arrastre, otro paso
            self.refresh()

