"""Piezas de la ventana de ILLUSTRATION STUDIO (Qt): tarjetas con dibujo, reguladores y el papel donde se arrastra el muñeco."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QHBoxLayout, QLabel, QSizePolicy, QSlider, QVBoxLayout, QWidget)

import icons as I
import theme as T
import vector_geom as VG
import vector_compose as VCP
import vector_render as VR
import workspaces.view_kit as VK
from illustration import anatomy as AN
from illustration import figure as FG
from illustration import guide as GD
from illustration import scene as SC

WS = "illustration"
SOFT = .35                    # «Mi dibujo, suave»


def paint_nodes(p: QPainter, nodes: list[dict]) -> None:
    VCP.paint_children(p, nodes, 1.0, None, VR.paint_node)


def picture(nodes: list[dict], w: int, h: int, box: tuple, dpr: float = 1.0, bg: str = SC.PAPER) -> QPixmap:
    """Los nodos, con lo que hay en `box` (x0, y0, x1, y1) centrado y entero."""
    pm = QPixmap(round(w * dpr), round(h * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(QColor(bg) if bg else Qt.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    x0, y0, x1, y1 = box
    k = min(w / (x1 - x0), h / (y1 - y0))
    p.translate(w / 2 - (x0 + x1) / 2 * k, h / 2 - (y0 + y1) / 2 * k)
    p.scale(k, k)
    paint_nodes(p, nodes)
    p.end()
    return pm


def figure_picture(char: dict, w: int, h: int, dpr: float = 1.0) -> QPixmap:
    n = FG.draw(char, 1000, 0, 0)
    b = VG.node_bbox(n) or (0, 0, 0, 0)
    side = max(420, -b[0] + 25, b[2] + 25)                         # lo que lleva en la mano, entero
    return picture([n], w, h, (-side, min(-1130, b[1] - 25), side, 45), dpr)


def guide_picture(char: dict, w: int, h: int, dpr: float = 1.0, pad: float = 60) -> QPixmap:
    c = AN.clean_character(char)
    J = AN.skeleton(c["body"], c["pose"], 1000, 0, 0)
    xs = [q[0] for k in "SEWHKA" for q in J[k]]
    ys = [q[1] for k in "SEWHKA" for q in J[k]] + [J["C"][1] - J["u"] / 2]
    return picture(GD.body(c, J, 7), w, h, (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad), dpr)


class PicCard(QAbstractButton):
    """Una tarjeta con dibujo, nombre y, si cabe, el grupo a la derecha. `make(w, h, dpr)` pinta el dibujo cuando se ve."""

    def __init__(self, title: str, make=None, sub: str = "", size=(120, 150), text: str = "", tip: str = "", dark: bool = False):
        super().__init__()
        self.title, self.sub, self.make, self.text_, self.dark = title, sub, make, text, dark
        self.base = QSize(*size)
        self.color = VK.space_color(VK._ws(WS))
        self._pm, self._key = None, None
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        if tip:
            self.setToolTip(tip)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return self.base

    def minimumSizeHint(self) -> QSize:
        return QSize(min(56, self.base.width()), self.base.height())

    def refresh(self, make=None) -> None:
        self.make, self._key = make or self.make, None
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(r, 9, 9)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor(T.SURFACE_2))
        foot = 24 if self.title else 0
        pic = QRectF(r.left(), r.top(), r.width(), r.height() - foot)
        if self.make:
            key = (int(pic.width()), int(pic.height()), self.devicePixelRatioF())
            if key != self._key and key[0] > 4 and key[1] > 4:
                self._pm, self._key = self.make(*key), key
            if self._pm is not None:
                p.drawPixmap(pic.topLeft(), self._pm)
        elif self.text_:
            p.setPen(QPen(QColor(self.color), 2, Qt.SolidLine, Qt.RoundCap))
            c = QPointF(pic.center().x(), pic.center().y() - 14)
            p.drawLine(c - QPointF(9, 0), c + QPointF(9, 0))
            p.drawLine(c - QPointF(0, 9), c + QPointF(0, 9))
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(pic.left() + 6, c.y() + 18, pic.width() - 12, 40), Qt.AlignHCenter | Qt.TextWordWrap, self.text_)
        if foot:
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(T.TEXT_STRONG))
            m = 8 if self.sub else 3
            t = QRectF(r.left() + m, r.bottom() - foot, r.width() - 2 * m, foot)
            fm = p.fontMetrics()
            wide = fm.horizontalAdvance(self.title)
            room = bool(self.sub) and wide + 16 + fm.horizontalAdvance(self.sub) < t.width()
            p.drawText(t, (Qt.AlignLeft if self.sub else Qt.AlignHCenter) | Qt.AlignVCenter, fm.elidedText(self.title, Qt.ElideRight, int(t.width())))
            if room:
                f.setBold(False)
                p.setFont(f)
                p.setPen(QColor(T.MUTED))
                p.drawText(t, Qt.AlignRight | Qt.AlignVCenter, self.sub)
        p.setClipping(False)
        on = self.isChecked()
        p.setPen(QPen(QColor(self.color if on else T.LINE), 2 if on else 1, Qt.SolidLine if self.make or on else Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 9, 9)
        if self.hasFocus() and not on:                             # con el teclado: se ve dónde estás sin parecer elegida
            p.setPen(QPen(QColor(T.MUTED), 1, Qt.DotLine))
            p.drawRoundedRect(r.adjusted(3, 3, -3, -3), 7, 7)
        p.end()


class Option(QAbstractButton):
    """Una opción en su tarjeta: icono, nombre y una línea que la explica."""

    def __init__(self, title: str, text: str, icon: str):
        super().__init__()
        self.title, self.text_, self.icon_ = title, text, icon
        self.color = VK.space_color(VK._ws(WS))
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(f"{title}: {text}")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        lines = fm.boundingRect(0, 0, 176, 200, Qt.TextWordWrap, self.text_).height()
        return QSize(200, fm.height() + lines + 20)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        p.setPen(QPen(QColor(self.color if on else T.TEXT if self.hasFocus() else T.LINE), 2 if on else 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(r, 9, 9)
        p.drawPixmap(QPointF(12, 11), I.icon(self.icon_, 18, self.color if on else T.MUTED).pixmap(18, 18))
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        h = p.fontMetrics().height()
        p.drawText(QRectF(40, 9, r.width() - 46, h), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(self.font())
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(40, 11 + h, r.width() - 50, r.height() - h - 12), Qt.AlignLeft | Qt.TextWordWrap, self.text_)
        p.end()


class Bar(QWidget):
    """Nombre a la izquierda, lo que vale en palabras a la derecha y el regulador debajo."""
    changed = Signal(float)

    def __init__(self, title: str, lo: float, hi: float, say, step: float = .01):
        super().__init__()
        self.say, self.step = say, step
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        h = QHBoxLayout()
        self.lab, self.val = QLabel(title), QLabel()
        self.val.setObjectName("muted")
        h.addWidget(self.lab)
        h.addStretch(1)
        h.addWidget(self.val)
        v.addLayout(h)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(round(lo / step), round(hi / step))
        self.s.setAccessibleName(title)
        self.s.valueChanged.connect(self._moved)
        v.addWidget(self.s)

    def _moved(self, n: int) -> None:
        self.val.setText(self.say(n * self.step))
        self.changed.emit(n * self.step)

    def set(self, v: float) -> None:
        self.s.blockSignals(True)
        self.s.setValue(round(v / self.step))
        self.s.blockSignals(False)
        self.val.setText(self.say(v))

    def value(self) -> float:
        return self.s.value() * self.step


class Stage(QWidget):
    """El papel con el personaje, su guía y los puntos que se arrastran. `mode`: «body» (medidas) o «pose» (posturas).

    No cambia nada por su cuenta: `moved(parte)` lleva las medidas o la postura nuevas y `dropped()` cierra el arrastre."""
    moved = Signal(dict)
    dropped = Signal()
    picked = Signal(str)

    VIEW = QRectF(330, 330, SC.SIDE - 660, SC.SIDE - 480)          # lo que se ve del papel sin acercarse

    def __init__(self, mode: str):
        super().__init__()
        self.mode, self.char, self.paint = mode, None, None
        self.guide, self.mine, self.floor, self.keep = True, True, True, True
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.hot = self.drag = ""
        self.focus_key = "W1" if mode == "pose" else ""
        self.opacity = SOFT
        self._panning = None
        self.setMouseTracking(True)
        self.setMinimumSize(320, 260)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("El muñeco: arrastra un punto azul")

    def set_char(self, char: dict | None, paint=None) -> None:
        self.char, self.paint = char, paint
        self.update()

    # ---------------------------------------------------------------- papel ↔ ventana
    def _k(self) -> float:
        return min((self.width() - 20) / self.VIEW.width(), (self.height() - 20) / self.VIEW.height()) * self.zoom

    def to_view(self, x: float, y: float) -> QPointF:
        k, c = self._k(), self.VIEW.center()
        return QPointF(self.width() / 2 + (x - c.x()) * k + self.pan.x(), self.height() / 2 + (y - c.y()) * k + self.pan.y())

    def to_paper(self, q) -> tuple[float, float]:
        k, c = self._k(), self.VIEW.center()
        return ((q.x() - self.width() / 2 - self.pan.x()) / k + c.x(), (q.y() - self.height() / 2 - self.pan.y()) / k + c.y())

    def set_zoom(self, z: float, at=None) -> None:
        z = min(5.0, max(1.0, z))
        at = at or QPointF(self.width() / 2, self.height() / 2)
        x, y = self.to_paper(at)
        self.zoom = z
        self.pan = QPointF(0, 0) if z <= 1.001 else self.pan + (at - self.to_view(x, y))
        self.update()

    # ---------------------------------------------------------------- pintar
    def joints(self) -> dict:
        return SC.skeleton(self.char)

    def keys(self) -> list[str]:
        return [k for k in AN.handles(self.joints()) if not (self.mode == "body" and k == "neck")] if self.char else []

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        a = self.to_view(0, 0)
        k = self._k()
        paper = QRectF(a.x(), a.y(), SC.SIDE * k, SC.SIDE * k).intersected(QRectF(self.rect()).adjusted(6, 6, -6, -6))
        p.fillRect(paper, QColor(SC.PAPER))
        if self.char is None:
            p.setPen(QColor(SC.FG.INK))
            p.drawText(paper, Qt.AlignCenter | Qt.TextWordWrap, "La hoja está en blanco: no hay muñeco que mover.\nVe a «Pintar» para dibujar.")
            p.end()
            return
        p.setClipRect(paper)
        J = self.joints()
        p.save()
        p.translate(a)
        p.scale(k, k)
        if self.mine:
            pm = QPixmap(self.size() * self.devicePixelRatioF())   # junto y suave: sin que se transparenten las piezas entre sí
            pm.setDevicePixelRatio(self.devicePixelRatioF())
            pm.fill(Qt.transparent)
            q = QPainter(pm)
            q.setRenderHints(p.renderHints())
            q.setTransform(p.transform())
            paint_nodes(q, [FG.draw(self.char, SC.HEIGHT, SC.SIDE / 2, SC.FLOOR)])
            if self.paint is not None:
                q.drawImage(QRectF(0, 0, SC.SIDE, SC.SIDE), self.paint)
            q.end()
            p.save()
            p.resetTransform()
            p.setOpacity(self.opacity if self.guide else 1.0)
            p.drawPixmap(0, 0, pm)
            p.restore()
        w = 2.2 / k
        if self.guide:
            c = AN.clean_character(self.char)
            nodes = GD.body(c, J, w)
            if self.mode == "body":
                nodes = GD.heads(J, 0, SC.SIDE, .9 / k)[:-1] + nodes
            paint_nodes(p, nodes)
        if self.floor:
            p.setPen(QPen(QColor(GD.COLOR), 1.4 / k, Qt.DashLine))
            p.drawLine(QPointF(0, SC.FLOOR), QPointF(SC.SIDE, SC.FLOOR))
        p.restore()
        if self.guide and self.mode == "body":
            p.setPen(QColor(GD.COLOR))
            for i in range(1, int(J["N"] + 1e-6) + 1):
                y = self.to_view(0, J["base"] - J["h"] + i * J["u"]).y()
                p.drawText(QPointF(paper.left() + 8, y - 3), str(i))
        key = self.drag or self.focus_key
        if self.mode == "pose" and key:
            self._arc(p, J, key)
        bad = {x["key"] for x in AN.strained(self.char["pose"])} if self.mode == "pose" else set()
        for h in self.keys():
            q = self.to_view(*AN.point(J, h))
            on = h in (self.drag, self.hot) or (self.mode == "pose" and h == self.focus_key)
            p.setPen(QPen(QColor(SC.FG.INK if on else GD.COLOR), 1.8))
            p.setBrush(QColor(T.WARN if h in bad or on and self.mode == "pose" else GD.COLOR if on else "white"))
            p.drawEllipse(q, 6.5 if on else 4.6, 6.5 if on else 4.6)
        p.end()

    def _arc(self, p: QPainter, J: dict, key: str) -> None:
        """Hasta dónde llega ese punto sin forzarlo."""
        lim = AN.limit(self.char["pose"], key)
        if not lim or key[0] not in AN.LIMBS:
            return
        o = self.to_view(*J[AN.LIMBS[key[0]][1]][int(key[1])])
        q = self.to_view(*AN.point(J, key))
        r = math.hypot(q.x() - o.x(), q.y() - o.y())
        lo, hi = lim
        path = QPainterPath()
        for i in range(41):
            t = math.radians(lo + (hi - lo) * i / 40)
            z = QPointF(o.x() + math.sin(t) * r, o.y() + math.cos(t) * r)
            path.moveTo(z) if i == 0 else path.lineTo(z)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(T.WARN), 2, Qt.DashLine))
        p.drawPath(path)

    # ---------------------------------------------------------------- ratón y teclas
    def _near(self, q) -> str:
        if not self.char:
            return ""
        J, best = self.joints(), ("", 14.0)
        for h in self.keys():
            z = self.to_view(*AN.point(J, h))
            d = math.hypot(z.x() - q.x(), z.y() - q.y())
            if d < best[1]:
                best = (h, d)
        return best[0]

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.LeftButton:
            return
        self.drag = self._near(e.position())
        if self.drag:
            self.focus_key = self.drag
            self.picked.emit(self.drag)
        elif self.zoom > 1.001:
            self._panning = e.position() - self.pan
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self.drag:
            self._to(self.drag, self.to_paper(e.position()))
        elif self._panning is not None:
            self.pan = e.position() - self._panning
            self.update()
        else:
            h = self._near(e.position())
            if h != self.hot:
                self.hot = h
                self.setCursor(Qt.OpenHandCursor if h else Qt.ArrowCursor)
                self.update()

    def _to(self, key: str, xy: tuple) -> None:
        J = self.joints()
        if self.mode == "body":
            self.moved.emit({"body": AN.drag_body(self.char["body"], self.char["pose"], key, xy, J)})
        else:
            self.moved.emit({"pose": AN.drag_pose(self.char["body"], self.char["pose"], key, xy, J, self.keep)})

    def mouseReleaseEvent(self, _e) -> None:
        was, self.drag, self._panning = self.drag, "", None
        if was:
            self.dropped.emit()
        self.update()

    def wheelEvent(self, e) -> None:
        self.set_zoom(self.zoom * 1.15 ** (e.angleDelta().y() / 120), e.position())

    def keyPressEvent(self, e) -> None:
        """Flechas: mueven el punto elegido. Más y menos: acercar."""
        step = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(e.key())
        if step and self.focus_key and self.char:
            x, y = AN.point(self.joints(), self.focus_key)
            n = 40 if e.modifiers() & Qt.ShiftModifier else 12
            self._to(self.focus_key, (x + step[0] * n, y + step[1] * n))
            self.dropped.emit()
        elif e.key() in (Qt.Key_Plus, Qt.Key_Minus):
            self.set_zoom(self.zoom * (1.25 if e.key() == Qt.Key_Plus else .8))
        else:
            super().keyPressEvent(e)


class FacePanel(QWidget):
    """La cabeza grande: su guía o el dibujo. Arrastrar gira la cabeza."""
    turned = Signal(float, float)
    dropped = Signal()

    def __init__(self, title: str, guide: bool):
        super().__init__()
        self.title, self.is_guide, self.char, self._from = title, guide, None, None
        self.setMinimumSize(160, 160)
        self.setCursor(Qt.OpenHandCursor)

    def set_char(self, char: dict | None) -> None:
        self.char = char
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(SC.PAPER))
        if self.char:
            from illustration import face as F
            w, h = self.width(), self.height()
            on = {"bruja": (1.5, 2.2, .36), "gorro": (1.25, 1.95, .24), "sombrero": (1.72, 1.7, .08)}      # con gorro, que quepa entero
            a, b, down = next((v for k, v in on.items() if not self.is_guide and k in self.char["look"]["with"]), (1.25, 1.55, 0))
            size = min(w / a, h / b)
            node = SC.VM.group(F.guide(F.clean(self.char["face"]), GD.COLOR, 2 / size), "") if self.is_guide else FG.draw_head(self.char, 1, 0, 0)
            p.save()
            p.translate(w / 2, h / 2 + (0 if self.is_guide else (down - .02) * size))
            p.scale(size, size)
            paint_nodes(p, [node])
            p.restore()
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(GD.COLOR))
        p.drawText(12, 22, self.title)
        p.end()

    def mousePressEvent(self, e) -> None:
        if self.char and e.button() == Qt.LeftButton:
            self._from = (e.position(), self.char["face"]["yaw"], self.char["face"]["pitch"])

    def mouseMoveEvent(self, e) -> None:
        if self._from:
            q, y, t = self._from
            d = e.position() - q
            self.turned.emit(y + d.x() * .25, t - d.y() * .2)

    def mouseReleaseEvent(self, _e) -> None:
        if self._from:
            self._from = None
            self.dropped.emit()
