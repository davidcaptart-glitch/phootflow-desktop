"""Events con la distribución aprobada, tal cual el tablero «B + C · vista única» (MezclaUna) del lienzo
«PhootFlow · Estilo común por módulos»:

- barra REVISIÓN: Lupa / Rejilla / Comparar 2 · Aprobar · Descartar · Recorte <formato> · Enderezar · B/N ·
  Mejorar con IA · «412 / 1 248»;
- la foto grande con el aviso «Menú radial: …», el menú radial (barra espaciadora, clic derecho o botón inferior
  del lápiz; el superior deshace) y la ventana flotante «Exportar lo que ves»;
- la tira de miniaturas (112 × 75, punto verde/rojo, la elegida con borde magenta);
- a la derecha (300 px): nombre y estado, histograma, «Ajustes de la sesión» (Exposición, Contraste, Temperatura,
  Grano), «Esta foto también está en» (diseños de Graphics y documentos de Flow que la usan) y la caja «Lápiz».

No crea otra lógica para lo que ya existe: recoloca los controles de `Main` (mismos objetos y señales) y los que no
salen en la maqueta van a los menús (Sesión: analizar, revisar, exportar…; Foto: exposición, look, B/N, LUT,
filtros, antes/después). Los ajustes de la sesión se suman al estilo (`Main.settings` envuelto): se ven en la vista
previa y se exportan; se guardan en `<salida>/.phootflow/ajustes_vista.json`.
`install(main)` se llama una vez, después de construir `Main`."""
from __future__ import annotations

import copy
import glob
import json
import math
import os
import sys
import time

import numpy as np
import fold_panel as FP
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QIcon, QImage, QKeySequence, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QListView, QMenu, QPushButton,
                               QSizePolicy, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget, QWidgetAction)
import menu_place as MP
import theme as T

ACCENT, VIOLET = T.ACCENT, T.VIOLET
GRAPHICS_C, FLOW_C = T.VIOLET_LIGHT, T.either("#2EC4D6", "TECH")
OK_C, DROP_C = T.OK, T.DANGER
ON_PHOTO = T.fixed(T.NIGHT)                        # los signos sobre una foto van sobre un cuadro oscuro, también de día

QSS = f"""
QFrame#evCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QLabel#evLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QPushButton#evAct {{ min-height: 28px; max-height: 28px; padding: 0 11px; border: 1px solid {T.EDGE};
    border-radius: 7px; background: {T.SURFACE_2}; color: {T.TEXT}; font-size: 12.5px; }}
QPushButton#evAct:hover {{ border-color: {T.EDGE_HOVER}; color: {T.either('#FFFFFF', 'TEXT_STRONG')}; }}
QPushButton#evAct:checked {{ border-color: {T.ACCENT}; color: {T.either('#FFFFFF', 'TEXT_STRONG')}; background: {T.veil(T.ACCENT, 0.10)}; }}
QPushButton#evAct:disabled {{ color: {T.FAINT}; border-color: {T.LINE}; }}
QLabel#evCount {{ color: {T.MUTED}; font-size: 12px; }}
QFrame#evSep {{ background: {T.LINE}; }}
QWidget#evCenter {{ background: {T.BG}; }}
QFrame#evRight {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}
QLabel#evName {{ color: {T.TEXT_STRONG}; font-size: 14px; font-weight: 600; }}
QLabel#evState {{ font-size: 11.5px; color: {T.OK}; }}
QLabel#evState[st="drop"] {{ color: {T.DANGER}; }}
QLabel#evState[st="none"] {{ color: {T.MUTED}; }}
QLabel#evSName {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#evSVal {{ color: {T.TEXT}; font-size: 12px; }}
QFrame#evLine {{ background: {T.LINE}; }}
QFrame#evPen {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 9px; }}
QLabel#evPenText {{ color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#evUse {{ text-align: left; padding: 8px 10px; border: 0; border-radius: 7px; background: {T.SURFACE_2};
    color: {T.TEXT}; font-size: 12px; }}
QPushButton#evUse:hover {{ background: {T.SURFACE_3}; }}
QLabel#evNone {{ color: {T.FAINT}; font-size: 12px; }}
QFrame#evStrip {{ background: {T.SURFACE}; border-top: 1px solid {T.LINE}; }}
QLabel#evHint {{ color: {T.MUTED}; font-size: 11.5px; background: {T.either('rgba(5, 7, 15, 0.75)', 'SURFACE')}; padding: 6px 10px;
    border-radius: 6px; }}
QFrame#evExport {{ background: {T.either('rgba(13, 16, 24, 0.96)', 'SURFACE')}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QPushButton#evExRow {{ text-align: left; padding: 8px 10px; border: 0; border-radius: 8px; background: {T.SURFACE_2};
    color: {T.TEXT}; font-size: 12px; }}
QPushButton#evExRow:hover, QPushButton#evExRow[first="true"] {{ background: {T.SURFACE_3}; color: {T.either('#FFFFFF', 'TEXT_STRONG')}; }}
QPushButton#evExRow:disabled {{ color: {T.FAINT}; }}
QLabel#evRowText {{ background: transparent; color: {T.TEXT}; font-size: 12px; }}
QLabel#evRowSide {{ background: transparent; color: {T.MUTED}; font-size: 12px; }}
QLabel#evToast {{ color: {T.TEXT}; font-size: 11.5px; background: {T.either('rgba(5, 7, 15, 0.85)', 'SURFACE')}; padding: 6px 10px;
    border-radius: 6px; }}
QFrame#evPop {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 10px; }}
"""

ADJ_DEFAULT = {"ev": 0.0, "contrast": 0.0, "warmth": 0.0, "grain": 0.0}
GRAIN_NAMES = ((0, "Sin grano"), (1, "Suave"), (35, "Medio"), (70, "Fuerte"))


def _app_module(m):
    """El módulo de `Main` (con `python app.py` es __main__, no «app»)."""
    return sys.modules[type(m).__module__]


def _num(v: float, dec: int) -> str:
    return f"{v:+.{dec}f}".replace(".", ",")


def fmt_adj(key: str, v: float) -> str:
    """El valor como lo enseña la maqueta: «+0,35 EV», «+12», la temperatura y el grano con palabras."""
    if key == "ev":
        return "0 EV" if abs(v) < 0.005 else f"{_num(v, 2)} EV"
    if key == "contrast":
        return "0" if abs(v) < 0.5 else f"{int(round(v)):+d}"
    if key == "warmth":
        if abs(v) < 0.25:
            return "Neutra"
        return f"{_num(v, 1)} {'cálida' if v > 0 else 'fría'}"
    return next(n for g, n in reversed(GRAIN_NAMES) if v >= g)


# ------------------------------------------------------------------ reguladores de la maqueta
class SessionSlider(QWidget):
    """Nombre y valor arriba; pista de 6 px con un mando blanco de borde magenta (como en la maqueta)."""
    moved = Signal(float)
    released = Signal(float)
    mc = ""             # en el marco nuevo, el color del módulo: raya fina con su tirador (`events_frame`)
    on_drag = None      # on_drag(regulador, moviéndose): en el marco nuevo se queda solo el que se mueve

    def __init__(self, key: str, name: str, lo: float, hi: float, step: float):
        super().__init__()
        self.key, self.lo, self.hi, self.step = key, lo, hi, step
        self.value = 0.0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        row = QHBoxLayout()
        self.name = QLabel(name)
        self.name.setObjectName("evSName")
        self.val = QLabel("")
        self.val.setObjectName("evSVal")
        row.addWidget(self.name)
        row.addStretch(1)
        row.addWidget(self.val)
        v.addLayout(row)
        self.track = _Track(self)
        v.addWidget(self.track)
        self.setToolTip("Arrastra para cambiarlo en toda la sesión · doble clic = 0")

    def set_value(self, x: float, emit: bool = False) -> None:
        x = min(self.hi, max(self.lo, round(x / self.step) * self.step))
        self.value = x
        self.val.setText(fmt_adj(self.key, x))
        self.track.update()
        if emit:
            self.moved.emit(x)

    def frac(self) -> float:
        return (self.value - self.lo) / (self.hi - self.lo)


class _Track(QWidget):
    def __init__(self, s: SessionSlider):
        super().__init__(s)
        self.s = s
        self.setFixedHeight(16)
        self.setCursor(Qt.PointingHandCursor)

    def _x(self, f: float) -> float:
        return self._pad() + f * (self.width() - 2 * self._pad())

    def _pad(self) -> int:
        """Medio tirador: en los extremos no se corta."""
        return 16 if self.s.mc and self.height() > 30 else 8

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.s.mc:
            big = self.height() > 30
            y, line, x = self.height() / 2, 10 if big else 4, self._x(self.s.frac())
            zero = self._x((min(self.s.hi, max(self.s.lo, 0.0)) - self.s.lo) / (self.s.hi - self.s.lo))
            p.setPen(QPen(QColor(T.either("#39425A", "EDGE")), line, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(line / 2, y), QPointF(self.width() - line / 2, y))
            if abs(x - zero) > .5:
                p.setPen(QPen(QColor(self.s.mc), line, Qt.SolidLine, Qt.FlatCap))
                p.drawLine(QPointF(zero, y), QPointF(x, y))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.TEXT_STRONG))
            p.drawEllipse(QPointF(x, y), 16.0 if big else 8.0, 16.0 if big else 8.0)
            return
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.LINE))
        p.drawRoundedRect(QRectF(0, 5, self.width(), 6), 3, 3)
        p.setBrush(QColor(T.TEXT_STRONG))
        p.setPen(QPen(QColor(ACCENT), 2))
        p.drawEllipse(QPointF(self._x(self.s.frac()), 8), 7, 7)

    def _set(self, e):
        f = (e.position().x() - self._pad()) / max(1, self.width() - 2 * self._pad())
        self.s.set_value(self.s.lo + min(1, max(0, f)) * (self.s.hi - self.s.lo), emit=True)

    def mousePressEvent(self, e):
        self._set(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            if self.s.on_drag is not None:
                self.s.on_drag(self.s, True)
            self._set(e)

    def mouseReleaseEvent(self, _e):
        if self.s.on_drag is not None:
            self.s.on_drag(self.s, False)
        self.s.released.emit(self.s.value)

    def mouseDoubleClickEvent(self, _e):
        self.s.set_value(0.0, emit=True)
        self.s.released.emit(0.0)


class Histogram(QWidget):
    """Histograma de luminancia de lo que se ve: 40 barras sobre `SURFACE_2`, como la maqueta."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(70)
        self.bins = np.zeros(40)

    def set_pixmap(self, pm) -> None:
        self.bins = np.zeros(40)
        if pm is not None and not pm.isNull():
            img = pm.toImage().scaled(160, 160, Qt.KeepAspectRatio).convertToFormat(QImage.Format_RGB888)
            w, h, bpl = img.width(), img.height(), img.bytesPerLine()
            if w and h:
                a = np.frombuffer(img.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)[:, :w * 3]
                a = a.reshape(h, w, 3).astype(np.float32)
                y = a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722
                self.bins = np.histogram(y, bins=40, range=(0, 256))[0].astype(np.float64)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.LINE), 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        m = self.bins.max()
        if m <= 0:
            return
        n, pad, gap = len(self.bins), 8, 2
        bw = (self.width() - 2 * pad - gap * (n - 1)) / n
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.either("#5A6278", "MUTED")))
        for i, v in enumerate(self.bins):
            hh = max(1.0, (self.height() - 2 * pad) * (v / m) ** 0.6)
            p.drawRoundedRect(QRectF(pad + i * (bw + gap), self.height() - pad - hh, bw, hh), 1, 1)


# ------------------------------------------------------------------ tira de miniaturas
class StripDelegate(QStyledItemDelegate):
    """Miniatura de 112 × 75 con el punto de estado arriba a la derecha (verde aprobada, rojo descartada)."""
    SIZE = QSize(120, 83)

    def __init__(self, m):
        super().__init__(m)
        self.m = m

    def sizeHint(self, option, index):
        return self.SIZE

    def paint(self, p: QPainter, option, index):
        A = _app_module(self.m)
        ph = self.m.photos[index.data(A.ROLE_IDX)]
        r = QRectF(option.rect).adjusted(4, 4, -4, -4)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        sel = bool(option.state & QStyle.State_Selected)
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        pm = self.m.thumb_pixmap(ph)
        p.setOpacity(1.0 if sel or T.THEME["id"] != T.NIGHT else 0.85)       # de día, a medias salían deslavadas
        p.setClipPath(path)
        if pm:
            s = pm.size().scaled(r.size().toSize(), Qt.KeepAspectRatioByExpanding)
            p.drawPixmap(QRectF(r.center().x() - s.width() / 2, r.center().y() - s.height() / 2,
                                s.width(), s.height()).toRect(), pm)
        else:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor("#2f3a45"))
            g.setColorAt(1, QColor("#121212"))
            p.fillRect(r, g)
        p.setClipping(False)
        p.setOpacity(1.0)
        tone = self.m.mc.fc.color("events") if getattr(self.m, "mc", None) is not None else ""
        if tone:                                          # marco nuevo: ✓ o × en la esquina y la elegida, en el color del módulo
            if pm and not ph.error:
                b = QRectF(r.right() - 20, r.top(), 20, 20)
                c = QColor(OK_C if ph.keep else DROP_C)          # lleno, lo has decidido tú; apagado, lo propone el análisis
                p.fillRect(b, c if ph.reviewed else QColor(5, 7, 15, 150))
                if not ph.reviewed:
                    c = QColor(ON_PHOTO["OK" if ph.keep else "DANGER_TEXT"])
                    c.setAlpha(200)
                p.setPen(QPen(QColor(5, 7, 15) if ph.reviewed else c, 2.6 if ph.reviewed else 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                x, y = b.center().x(), b.center().y()
                if ph.keep:
                    p.drawPolyline([QPointF(x - 5, y), QPointF(x - 1.5, y + 4), QPointF(x + 5, y - 4)])
                else:
                    p.drawLine(QPointF(x - 4, y - 4), QPointF(x + 4, y + 4))
                    p.drawLine(QPointF(x + 4, y - 4), QPointF(x - 4, y + 4))
            if pm and ph.fav:
                p.setPen(QPen(QColor(5, 7, 15), 1))
                p.setBrush(QColor("#FFB42D"))
                p.drawText(QRectF(r.left() + 5, r.top() + 1, 18, 18), Qt.AlignCenter, "★")
            if sel:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(tone), 3))
                p.drawRect(r.adjusted(-2, -2, 2, 2))
            p.restore()
            return
        if pm and not ph.error:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(OK_C if ph.keep else DROP_C))
            p.drawEllipse(QPointF(r.right() - 9, r.top() + 9), 4, 4)
        if sel:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(ACCENT), 2))
            p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 7, 7)
        p.restore()


# ------------------------------------------------------------------ menú radial
class RadialMenu(QWidget):
    """Círculo de 300 px con seis acciones y el centro con el degradado (cerrar), como la maqueta."""
    ITEMS = (("approve", "Aprobar", 121, 8), ("crop", "Recortar", 220, 62), ("bw", "B/N", 220, 178),
             ("undo", "Deshacer", 121, 232), ("studio", "Enviar a\nStudio", 22, 178),
             ("discard", "Descartar", 22, 62))
    chosen = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(300, 300)
        self.hover = ""
        self.setMouseTracking(True)
        self.hide()

    def at(self, pos) -> str:
        for key, _t, x, y in self.ITEMS:
            if math.hypot(pos.x() - (x + 28), pos.y() - (y + 28)) <= 29:
                return key
        if math.hypot(pos.x() - 150, pos.y() - 150) <= 24:
            return "close"
        return ""

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.EDGE), 1))
        p.setBrush(QColor(13, 16, 24, 199))
        p.drawEllipse(QRectF(0.5, 0.5, 299, 299))
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        for key, text, x, y in self.ITEMS:
            rr = QRectF(x, y, 56, 56)
            p.setBrush(QColor(T.SURFACE_3) if key == self.hover else QColor(T.SURFACE_2))
            edge = DROP_C if key == "discard" else (ACCENT if key == self.hover else T.EDGE)
            p.setPen(QPen(QColor(edge), 1))
            p.drawEllipse(rr)
            p.setPen(QColor(T.either("#FFFFFF", "TEXT_STRONG")))
            p.drawText(rr, Qt.AlignCenter, text)
        g = QLinearGradient(QPointF(126, 126), QPointF(174, 174))
        g.setColorAt(0, QColor(ACCENT))
        g.setColorAt(1, QColor(VIOLET))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QRectF(126, 126, 48, 48))

    def mouseMoveEvent(self, e):
        h = self.at(e.position())
        if h != self.hover:
            self.hover = h
            self.update()

    def mouseReleaseEvent(self, e):
        k = self.at(e.position())
        self.hide()
        if k and k != "close":
            self.chosen.emit(k)

    def open_at(self, center: QPoint) -> None:
        par = self.parentWidget()
        self.move(min(max(0, center.x() - 150), max(0, par.width() - 300)),
                  min(max(0, center.y() - 150), max(0, par.height() - 300)))
        self.hover = ""
        self.show()
        self.raise_()


# ------------------------------------------------------------------ comparar 2
def fit_strip(m) -> int:
    """La tira mide lo que lleva dentro: las fotos y, si están, las caras de «Personas» (o su aviso)."""
    pb = m.people_bar
    rows = [w for w in (pb, getattr(pb, "off_note", None)) if w is not None and w.isVisibleTo(m.ev_strip)]
    tall = 104 + sum(w.layout().totalSizeHint().height() + 6 for w in rows)
    if m.ev_strip.height() != tall or m.ev_strip.maximumHeight() != tall:
        m.ev_strip.setFixedHeight(tall)
    return tall


class FacesRow(QObject):
    """Las caras aparecen, se pliegan y se van estando ya en la Lupa: la tira va con ellas."""

    def __init__(self, m):
        super().__init__(m)
        self.m = m
        self.soon = QTimer(self)
        self.soon.setSingleShot(True)
        self.soon.timeout.connect(self.fit)
        m.people_bar.installEventFilter(self)

    def fit(self) -> None:
        if not self.m.ev_mode_btn["grid"].isChecked() and getattr(self.m, "mc", None) is None:      # el marco nuevo lo hace él
            fit_strip(self.m)

    def eventFilter(self, _obj, e):
        if e.type() in (QEvent.ShowToParent, QEvent.HideToParent, QEvent.LayoutRequest):
            self.soon.start(0)
        return False


def state_text(m, ph) -> str:
    """Cómo está la foto. En el marco nuevo, lo que nadie ha revisado se dice; no cambia qué se exporta."""
    if getattr(m, "mc", None) is not None and not ph.reviewed:
        return "Sin revisar · se entregará" if ph.keep else "Sin revisar · se descartará"
    return "Aprobada" if ph.keep else "Descartada"


class CompareTwo(QWidget):
    """Dos fotos lado a lado: la fija (la que estaba elegida al entrar) y la que eliges en la tira."""

    def __init__(self, m):
        super().__init__()
        self.m = m
        self.a = None
        self.setMinimumSize(200, 200)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        half = (w - 36) / 2
        for i, ph in enumerate((self.a, self.m.cur)):
            if ph is None:
                continue
            box = QRectF(12 + i * (half + 12), 54, half, h - 84)
            pm = render_cached(self.m, ph)
            if pm is not None and not pm.isNull():
                s = pm.size().scaled(box.size().toSize(), Qt.KeepAspectRatio)
                tr = QRectF(box.center().x() - s.width() / 2, box.center().y() - s.height() / 2, s.width(), s.height())
                p.drawPixmap(tr.toRect(), pm)
                if not ph.keep:
                    p.fillRect(tr, QColor(5, 7, 15, 120))
            p.setPen(QColor(T.TEXT))
            tag = ("Fija" if i == 0 else "Elegida") + " · " + state_text(self.m, ph)
            p.drawText(QRectF(box.x(), box.bottom() + 6, box.width(), 18), Qt.AlignHCenter,
                       f"{os.path.basename(ph.path)}  ·  {tag}")


def render_cached(m, ph):
    """La foto con la edición de la sesión (la misma que la vista grande), en caché por foto y ajustes."""
    A = _app_module(m)
    key = (ph.path, round(ph.ev, 2), round(ph.angle, 2), ph.look, ph.bw_style, ph.keep,
           json.dumps(m.session_adj, sort_keys=True))
    cache = m.__dict__.setdefault("_ev_cmp_cache", {})
    if key in cache:
        return cache[key]
    if not (ph.preview or ph.preview_path):
        return m.thumb_pixmap(ph)
    try:
        pm = A.np_to_pixmap(A.render_preview(ph, m.settings().style))
    except Exception:
        pm = m.thumb_pixmap(ph)
    if len(cache) > 12:
        cache.clear()
    cache[key] = pm
    return pm


# ------------------------------------------------------------------ «Esta foto también está en»
def _index(m) -> list:
    """Diseños de Graphics y páginas de documentos de Flow con las rutas de foto que usan (se relee si cambian)."""
    cfg = getattr(_app_module(m), "CFG_DIR", "")
    files = sorted(glob.glob(os.path.join(cfg, "diseños", "*.json"))) + \
        sorted(glob.glob(os.path.join(cfg, "flow", "documentos", "*.pfflow")))
    sig = tuple((f, os.path.getmtime(f)) for f in files if os.path.isfile(f))
    cached = m.__dict__.get("_ev_uses_idx")
    if cached and cached[0] == sig:
        return cached[1]
    lib = {}
    try:
        with open(os.path.join(cfg, "flow", "biblioteca.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        recs = data.get("assets", data) if isinstance(data, dict) else data
        for r in (recs.values() if isinstance(recs, dict) else recs) or []:
            if isinstance(r, dict) and r.get("id"):
                lib[r["id"]] = r.get("path", "")
    except Exception:
        pass
    idx = []
    for f, _t in sig:
        try:
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        if f.endswith(".json"):          # Graphics: la ruta va en el elemento (la foto queda incrustada)
            paths = [e.get("path", "") for pg in (d.get("pages") or [d]) for e in pg.get("elements", [])
                     if isinstance(e, dict) and e.get("type") == "image"]
            if paths:
                idx.append(("graphics", d.get("name") or os.path.basename(f), "incrustada", f, paths))
        else:                            # Flow: por recurso de la biblioteca (vinculada), con su página
            for i, pg in enumerate(d.get("pages") or []):
                paths = [lib.get(e.get("asset"), "") or e.get("path", "") for e in pg.get("elements", [])
                         if isinstance(e, dict) and (e.get("asset") or e.get("path"))]
                if any(paths):
                    idx.append(("flow", f"{d.get('name') or 'Documento'} · pág. {i + 1}", "vinculada", f, paths))
    m._ev_uses_idx = (sig, idx)
    return idx


def uses_of(m, ph) -> list[tuple[str, str, str, str]]:
    """(módulo, título, «incrustada»/«vinculada», documento) de lo que usa esta foto o su JPG de entrega."""
    if ph is None:
        return []
    stem = (ph.name or os.path.splitext(os.path.basename(ph.path))[0]).lower()
    roots = [os.path.normcase(os.path.abspath(d)) for d in (os.path.dirname(ph.path), m.out.text()) if d]

    def mine(path: str) -> bool:
        if not path:
            return False
        ap = os.path.normcase(os.path.abspath(path))
        if ph.same_name and ap == os.path.normcase(os.path.abspath(ph.path)):
            return True
        return os.path.splitext(os.path.basename(ap))[0].lower() == stem and any(ap.startswith(r) for r in roots)

    return [(mod, title, how, doc) for mod, title, how, doc, paths in _index(m) if any(mine(x) for x in paths)]


# ------------------------------------------------------------------ piezas
def _act(text: str, tip: str, checkable: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("evAct")
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    return b


def _lbl(text: str) -> QLabel:
    l_ = QLabel(text.upper())
    l_.setObjectName("evLbl")
    return l_


@T.picture
def _dot(color: str, square: bool) -> QIcon:
    pm = QPixmap(16, 16)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    if square:
        p.drawRoundedRect(QRectF(0, 0, 16, 16), 4, 4)
    else:
        p.drawEllipse(QRectF(0, 0, 16, 16))
    p.end()
    return QIcon(pm)


def _row(name: str, color: str, side: str, square: bool, obj: str) -> QPushButton:
    """Fila de lista de la maqueta: punto de color, texto y, a la derecha, un dato en gris."""
    b = QPushButton()
    b.setObjectName(obj)
    b.setCursor(Qt.PointingHandCursor)
    b.setMinimumHeight(32)
    lay = QHBoxLayout(b)
    lay.setContentsMargins(10, 0, 10, 0)
    lay.setSpacing(8)
    dot = QLabel()
    dot.setPixmap(_dot(color, square).pixmap(8, 8))
    dot.setStyleSheet("background: transparent;")
    t = QLabel(name)
    t.setObjectName("evRowText")
    r = QLabel(side)
    r.setObjectName("evRowSide")
    for w in (dot, t, r):
        w.setAttribute(Qt.WA_TransparentForMouseEvents)
    lay.addWidget(dot)
    lay.addWidget(t)
    lay.addStretch(1)
    lay.addWidget(r)
    b.name_lbl, b.side_lbl = t, r
    return b


class _Center(QWidget):
    """La zona de la foto; recoloca encima el aviso, el menú radial, «Exportar lo que ves» y lo que se está haciendo."""

    def __init__(self, m):
        super().__init__()
        self.m = m
        self.setObjectName("evCenter")
        self.setAttribute(Qt.WA_StyledBackground, True)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        place_overlays(self.m)


def place_overlays(m) -> None:
    c = m.ev_center
    m.ev_hint.adjustSize()
    m.ev_hint.move(24, 16)
    m.ev_export.adjustSize()
    m.ev_export.move(14, max(0, c.height() - m.ev_export.height() - 16))
    m.ev_toast.adjustSize()
    m.ev_toast.move(max(0, c.width() - m.ev_toast.width() - 16), 16)
    for w in (m.ev_hint, m.ev_export, m.ev_toast, m.ev_radial):
        w.raise_()
    if getattr(m, "mc", None) is not None:
        m.mc.float_toast()


class _MouseFilter(QObject):
    """Clic derecho / botón inferior del lápiz = menú radial; botón superior (central) = deshacer."""

    def __init__(self, m):
        super().__init__(m)
        self.m = m

    def eventFilter(self, obj, e):
        t = e.type()
        if t in (QEvent.MouseButtonPress, QEvent.TabletPress):
            b = e.button()
            if b == Qt.LeftButton and getattr(self.m, "ev_fold", None) is not None:
                self.m.ev_fold.touch()
            if b == Qt.RightButton:
                self.m.ev_radial.open_at(obj.mapTo(self.m.ev_center, e.position().toPoint()))
                return True
            if b == Qt.MiddleButton:
                do(self.m, "undo")
                return True
        return False


# ------------------------------------------------------------------ instalación
def install(m) -> None:
    """Recoloca la ventana de Events como la maqueta aprobada."""
    A = _app_module(m)
    root = m.centralWidget()
    old = root.layout()
    old.itemAt(0).widget().hide()   # columna de ajustes: «¿Cómo editar esta sesión?», ⚙ y los reguladores
    old.itemAt(1).widget().hide()   # contenido antiguo (sus piezas se recolocan aquí)
    m.setStyleSheet(QSS)
    m.session_adj = dict(ADJ_DEFAULT)
    m._ev_undo = []
    m._ev_last = (None, {}, "", 0.0)                  # lo decidido en la foto elegida, para Ctrl+Z

    page = QWidget()
    pv = QVBoxLayout(page)
    pv.setContentsMargins(0, 0, 0, 0)
    pv.setSpacing(0)
    pv.addWidget(m.banner)

    # ---- barra REVISIÓN
    ctx = QFrame()
    ctx.setObjectName("evCtx")
    ctx.setFixedHeight(46)
    ch = QHBoxLayout(ctx)
    ch.setContentsMargins(14, 0, 14, 0)
    ch.setSpacing(8)
    ch.addWidget(_lbl("Revisión"))
    m.ev_mode = QButtonGroup(m)
    m.ev_mode_btn = {}
    for key, text, tip in (("loupe", "Lupa", "La foto grande con la tira debajo"),
                           ("grid", "Rejilla", "Todas las fotos en rejilla"),
                           ("compare", "Comparar 2", "Dos fotos lado a lado: la que tenías elegida queda fija y "
                                                     "la otra es la que eliges en la tira")):
        b = _act(text, tip, True)
        m.ev_mode.addButton(b)
        m.ev_mode_btn[key] = b
        ch.addWidget(b)
    sep = QFrame()
    sep.setObjectName("evSep")
    sep.setFixedSize(1, 22)
    ch.addSpacing(4)
    ch.addWidget(sep)
    ch.addSpacing(4)
    m.ev_ok = _act("Aprobar", "Conservar y editar (P)", True)
    m.ev_no = _act("Descartar", "Descartar (X)", True)
    m.ev_crop = _act("Recorte", "Formato de la entrega de esta foto (el recorte a mano, en la revisión con C)")
    m.ev_level = _act("Enderezar", "Girar esta foto (el horizonte a mano, en la revisión)")
    m.ev_bw = _act("B/N", "Esta foto en blanco y negro (el estilo de B/N de la sesión)", True)
    m.ev_ai = _act("Mejorar con IA", "Enfoca, limpia, restaura caras y aclara esta foto", True)
    m.ev_ok.clicked.connect(lambda: do(m, "approve"))
    m.ev_no.clicked.connect(lambda: do(m, "discard"))
    m.ev_crop.clicked.connect(lambda: crop_menu(m))
    m.ev_level.clicked.connect(lambda: level_popup(m))
    m.ev_bw.clicked.connect(lambda: do(m, "bw"))
    m.ev_ai.clicked.connect(lambda: do(m, "ai"))
    for b in (m.ev_ok, m.ev_no, m.ev_crop, m.ev_level, m.ev_bw, m.ev_ai):
        ch.addWidget(b)
    m.ev_presets = _act("Presets", "Presets para eventos: elegir cómo se ven las fotos de la sesión")
    m.ev_presets.clicked.connect(lambda: open_presets(m))
    ch.addWidget(m.ev_presets)
    m.ev_pick = _act("Entrégame…", "Dices cuántas fotos quieres entregar y te propongo cuáles")
    m.ev_pick.clicked.connect(lambda: __import__("events_pick_ui").open_pick(m))
    ch.addWidget(m.ev_pick)
    ch.addStretch(1)
    m.ev_count = QLabel("")
    m.ev_count.setObjectName("evCount")
    ch.addWidget(m.ev_count)
    pv.addWidget(ctx)
    # lo de la cabecera y la ficha antiguas sigue vivo (menús Sesión y Foto, pruebas), fuera de la vista
    m.ev_hidden = QWidget(page)
    hl = QHBoxLayout(m.ev_hidden)
    for w in (m.b_save, m.b_open, m.b_prog, m.b_ca, m.b_an, m.b_rev, m.b_ex, m.b_auto, m.cmp_bar, m.p_card,
              m.status, m.pb, m.p_info):
        hl.addWidget(w)
    m.ev_hidden.hide()

    # ---- centro: foto (o comparar 2) y tira
    body = QHBoxLayout()
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(0)
    col = QWidget()
    cv = QVBoxLayout(col)
    cv.setContentsMargins(0, 0, 0, 0)
    cv.setSpacing(0)
    m.ev_center = _Center(m)
    cl = QVBoxLayout(m.ev_center)
    cl.setContentsMargins(0, 0, 0, 0)
    m.preview.setMinimumSize(200, 200)
    cl.addWidget(m.preview, 1)
    m.ev_cmp2 = CompareTwo(m)
    m.ev_cmp2.hide()
    cl.addWidget(m.ev_cmp2, 1)
    cv.addWidget(m.ev_center, 1)
    m.ev_hint = QLabel("Menú radial: botón lateral del lápiz o barra espaciadora", m.ev_center)
    m.ev_hint.setObjectName("evHint")
    m.ev_toast = QLabel("", m.ev_center)
    m.ev_toast.setObjectName("evToast")
    m.ev_toast.hide()
    m.ev_radial = RadialMenu(m.ev_center)
    m.ev_radial.chosen.connect(lambda k: do(m, k))
    _build_export(m)

    m.ev_strip = QFrame()
    m.ev_strip.setObjectName("evStrip")
    sv = QVBoxLayout(m.ev_strip)
    sv.setContentsMargins(14, 0, 14, 0)
    sv.setSpacing(0)
    sv.addWidget(m.people_bar)     # Personas: solo con el reconocimiento de caras encendido
    m.grid.setFrameShape(QFrame.NoFrame)
    sv.addWidget(m.grid, 1)
    cv.addWidget(m.ev_strip)
    # la tira se pliega (Tab o ﹀) para revisar a pantalla completa; por defecto, fijada: es donde se trabaja
    m.ev_fold = FP.Fold("events", "strip", m.ev_strip, "Fotos de la sesión", "bottom", default_open=True,
                        default_pin=True)
    ch.addSpacing(6)
    m.ev_fold.attach_header(ch)
    m.ev_fold.changed.connect(lambda _on: QTimer.singleShot(0, m, lambda: place_overlays(m)))
    body.addWidget(col, 1)

    # ---- ficha de la derecha
    right = QFrame()
    right.setObjectName("evRight")
    right.setProperty("assistantAvoid", True)   # la mascota se aparta a su izquierda
    right.setFixedWidth(300)
    iv = QVBoxLayout(right)
    iv.setContentsMargins(16, 16, 16, 16)
    iv.setSpacing(14)
    head = QHBoxLayout()
    m.p_title.setObjectName("evName")
    m.p_title.setWordWrap(False)
    head.addWidget(m.p_title, 1)
    m.ev_state = QLabel("")
    m.ev_state.setObjectName("evState")
    head.addWidget(m.ev_state)
    iv.addLayout(head)
    m.ev_histo = Histogram()
    iv.addWidget(m.ev_histo)
    iv.addWidget(_lbl("Ajustes de la sesión"))
    m.ev_sliders = {}
    for key, name, lo, hi, step in (("ev", "Exposición", -1.5, 1.5, 0.05), ("contrast", "Contraste", -50, 50, 1),
                                    ("warmth", "Temperatura", -20, 20, 0.5), ("grain", "Grano", 0, 100, 1)):
        s = SessionSlider(key, name, lo, hi, step)
        s.set_value(0)
        s.moved.connect(lambda v, k=key: adj_moved(m, k, v))
        s.released.connect(lambda _v: adj_commit(m))
        m.ev_sliders[key] = s
        iv.addWidget(s)
    line = QFrame()
    line.setObjectName("evLine")
    line.setFixedHeight(1)
    iv.addWidget(line)
    iv.addWidget(_lbl("Esta foto también está en"))
    m.ev_uses = QVBoxLayout()
    m.ev_uses.setSpacing(6)
    iv.addLayout(m.ev_uses)
    iv.addStretch(1)
    m.ev_pen = QFrame()
    m.ev_pen.setObjectName("evPen")
    pl = QVBoxLayout(m.ev_pen)
    pl.setContentsMargins(12, 12, 12, 12)
    pl.setSpacing(8)
    pl.addWidget(_lbl("Lápiz"))
    d = QLabel("Presión → tamaño del pincel en Edits. Botón inferior = menú radial, superior = deshacer.")
    d.setWordWrap(True)
    d.setObjectName("evPenText")
    pl.addWidget(d)
    iv.addWidget(m.ev_pen)
    body.addWidget(right)
    # Referencias, a la derecha de la ficha y plegado; el tablero es el de la carpeta de la sesión
    import references_hook as RH
    if not getattr(m, "cfg_dir", ""):
        from storage import home
        m.cfg_dir = home.data(fallback="~/.config")
    RH.attach(m, body, "events", lambda v: v.src.text().strip() or None, "open_session")
    m.src.textChanged.connect(lambda _t: RH.sync(m, m.refs_folder))
    FP.install_tab(m, [m.ev_fold, m.refs_fold])
    pv.addLayout(body, 1)
    old.addWidget(page, 1)
    m._ev_root, m._ev_page = old, page
    m.h1.hide()
    m.sub.hide()

    # ---- teclas y ratón
    for sc in m.findChildren(QShortcut):          # el espacio ya no cambia conservar: abre el menú radial
        if sc.key() == QKeySequence(Qt.Key_Space):
            sc.setEnabled(False)
    QShortcut(QKeySequence(Qt.Key_Space), m, lambda: toggle_radial(m))
    QShortcut(QKeySequence(Qt.Key_Escape), m, lambda: escape(m))
    QShortcut(QKeySequence("Ctrl+E"), m, lambda: export_session(m))
    QShortcut(QKeySequence("Ctrl+Z"), m, lambda: do(m, "undo"))
    m.ev_filter = _MouseFilter(m)
    m.preview.installEventFilter(m.ev_filter)
    m.ev_cmp2.installEventFilter(m.ev_filter)

    m.grid_delegate_big = m.grid.itemDelegate()
    m.grid_delegate_strip = StripDelegate(m)
    m.ev_mode.buttonClicked.connect(lambda b: set_mode(m, next(k for k, v in m.ev_mode_btn.items() if v is b)))

    # ---- envolturas: la vista y la exportación llevan los ajustes de la sesión; deshacer conservar
    orig_show = m.show_preview

    def show_preview(*a, **k):
        r = orig_show(*a, **k)
        refresh(m)
        return r
    m.show_preview = show_preview

    orig_settings = m.settings

    def settings(*a, **k):
        st = orig_settings(*a, **k)
        st.style = with_adj(st.style, m.session_adj)
        return st
    m.settings = settings

    orig_render = A.render_preview
    if not getattr(orig_render, "_ev_adj", False):
        def render_preview(ph, style=None):
            return preview_adj(A, orig_render(ph, style), (style or {}).get("_adj"), ph)
        render_preview._ev_adj = True
        A.render_preview = render_preview

    orig_keep = m.set_keep

    def set_keep(on, *a, **k):
        ph = m.cur
        r = orig_keep(on, *a, **k)
        if m.cur is ph:
            noted(m, "keep")
        return r
    m.set_keep = set_keep
    orig_fav = m.set_fav

    def set_fav(on):
        ph = m.cur
        orig_fav(on)
        if m.cur is ph:
            noted(m, "fav")
    m.set_fav = set_fav
    for sig, kind in ((m.p_ev.valueChanged, "ev"), (m.p_ang.valueChanged, "angle"), (m.p_fmt.currentTextChanged, "fmt"), (m.p_look.currentTextChanged, "look"),
                      (m.p_lut.valueChanged, "lut"), (m.p_bw.currentTextChanged, "bw"), (m.p_enh.toggled, "ai")):
        sig.connect(lambda _v, kind=kind: noted(m, kind))

    orig_status = m.status.setText

    def status_text(t):
        orig_status(t)
        toast(m, t)
    m.status.setText = status_text
    # un solo repaso por tanda: llenar la rejilla añade una fila cada vez y `refresh` recorre la sesión entera
    # (con 2 000 fotos, uno por fila dejaba la ventana parada 27 s al acabar de analizar)
    soon = m._ev_refresh_timer = QTimer(m)
    soon.setSingleShot(True)
    soon.setInterval(0)
    soon.timeout.connect(lambda: refresh(m))
    m._ev_base = QTimer(m, singleShot=True, interval=0)
    m._ev_base.timeout.connect(lambda: rebase(m))
    m.grid.currentRowChanged.connect(lambda _r: (rebase(m), soon.start()))
    m.grid.model().rowsInserted.connect(lambda *_: soon.start())
    m.grid.model().rowsRemoved.connect(lambda *_: soon.start())
    m.out.textChanged.connect(lambda _t: load_adj(m))
    set_mode(m, m.s.value("events_view", "loupe") or "loupe")
    refresh(m)
    QTimer.singleShot(0, m, lambda: place_overlays(m))
    m.ev_faces_row = FacesRow(m)
    m.st_ready = True                    # el marco nuevo ya puede repartirla (`events_frame`)


def set_input_mode(m, mode: str) -> None:
    """La maqueta enseña siempre el aviso y la caja del lápiz; con el ratón también valen (clic derecho)."""
    if hasattr(m, "ev_pen"):
        m.ev_pen.setVisible(True)


def toggle_radial(m) -> None:
    if not m.isVisible() or not m.ev_center.isVisible():
        return
    if m.ev_radial.isVisible():
        m.ev_radial.hide()
    else:
        m.ev_radial.open_at(m.ev_center.rect().center())


def toast(m, text: str) -> None:
    """Lo que se está haciendo (analizar, exportar…), arriba a la derecha de la foto; se va solo."""
    if not hasattr(m, "ev_toast"):
        return
    if not text or text == "Listo.":
        m.ev_toast.hide()
        return
    pct = ""
    if getattr(m, "worker", None) and m.pb.maximum() > 0:
        pct = f"  ·  {int(100 * m.pb.value() / max(1, m.pb.maximum()))} %"
    m.ev_toast.setText(text[:140] + pct)
    m.ev_toast.show()
    place_overlays(m)
    t = m.__dict__.get("_ev_toast_t")
    if t is None:
        t = QTimer(m)
        t.setSingleShot(True)
        t.timeout.connect(lambda: m.ev_toast.hide() if not getattr(m, "worker", None) else t.start(4000))
        m._ev_toast_t = t
    t.start(6000)


# ------------------------------------------------------------------ «Exportar lo que ves»
def _build_export(m) -> None:
    f = QFrame(m.ev_center)
    f.setObjectName("evExport")
    f.setFixedWidth(270)
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 14, 14, 14)
    v.setSpacing(10)
    v.addWidget(_lbl("Exportar lo que ves"))
    rows = QVBoxLayout()
    rows.setSpacing(6)
    v.addLayout(rows)
    m.ev_export = f
    m.ev_ex_session = _row("", ACCENT, "Ctrl+E", False, "evExRow")
    m.ev_ex_session.setProperty("first", True)
    m.ev_ex_session.setToolTip("Exporta las aprobadas de la sesión como está configurada")
    m.ev_ex_session.clicked.connect(lambda: export_session(m))
    m.ev_ex_print = _row("", GRAPHICS_C, "", False, "evExRow")
    m.ev_ex_print.setToolTip("Abre en Graphics el diseño que usa fotos de esta sesión y su exportación")
    m.ev_ex_print.clicked.connect(lambda: export_print(m))
    m.ev_ex_drive = _row("Todo el recorrido a Drive", FLOW_C, "", False, "evExRow")
    m.ev_ex_drive.setToolTip("Exporta la sesión y la sube a Google Drive con su enlace (⚙ › Nube)")
    m.ev_ex_drive.clicked.connect(lambda: export_drive(m))
    m.ev_ex_adelanto = _row("Adelanto…", ACCENT, "", False, "evExRow")
    m.ev_ex_adelanto.setToolTip("Unas pocas fotos, hoy mismo, mientras preparas el resto")
    m.ev_ex_adelanto.clicked.connect(lambda: open_adelanto(m))
    for b in (m.ev_ex_session, m.ev_ex_adelanto, m.ev_ex_print, m.ev_ex_drive):
        rows.addWidget(b)


def _shell(m):
    w = m.parentWidget()
    while w is not None and not hasattr(w, "open_from_flow"):
        w = w.parentWidget()
    return w


def export_session(m) -> None:
    import free_export_ui as FEU
    if not m.worker and m.photos and FEU.ask(m, "events"):   # versión gratuita (D-274): qué sale limitado, una vez
        m.start_export()


def open_adelanto(m) -> bool:
    """«Adelanto» (events_adelanto): 24 fotos hoy mismo. No cuentan como entregadas."""
    import events_pick_ui as EPK
    return EPK.open_pick(m, adelanto=True)


def export_print(m) -> None:
    doc, sh = m.__dict__.get("_ev_print_doc"), _shell(m)
    if doc and sh is not None and sh.switch("graphics"):
        sh.graphics.open_path(doc)
        QTimer.singleShot(0, sh.graphics, sh.graphics.export)


def export_drive(m) -> None:
    if m.worker or not m.photos:
        return
    import free_export_ui as FEU
    if not FEU.ask(m, "events"):         # versión gratuita (D-274)
        return
    if m.cloud.currentIndex() != 1:
        m.cloud.setCurrentIndex(1)       # Google Drive: sube y crea el enlace al terminar de exportar
    m.start_export()


def refresh_export(m) -> None:
    kept = sum(1 for p in m.photos if p.keep and not p.error and p.thumb is not None)
    fmt = "JPG + B/N" if m.c_bw.isChecked() else "JPG"
    n = f"{kept:,}".replace(",", " ")
    m.ev_ex_session.name_lbl.setText(f"{n} fotos · {fmt}" if kept else f"Ninguna aprobada · {fmt}")
    m.ev_ex_session.setEnabled(kept > 0 and not m.worker)
    best, n_best = None, 0
    if m.photos:
        stems = {x.lower() for p in m.photos for x in (p.name, os.path.splitext(os.path.basename(p.path))[0])}
        for mod, title, _how, doc, paths in _index(m):
            if mod == "graphics":
                c = sum(1 for x in paths if x and os.path.splitext(os.path.basename(x))[0].lower() in stems)
                if c > n_best:
                    best, n_best = (title, doc), c
    if best:
        m.ev_ex_print.name_lbl.setText(f"{best[0]} · PDF imprenta")
        m._ev_print_doc = best[1]
    m.ev_ex_print.setVisible(bool(best))
    m.ev_ex_drive.setEnabled(kept > 0 and not m.worker)
    m.ev_ex_adelanto.setEnabled(kept > 0 and not m.worker)
    m.ev_export.setVisible(bool(m.photos) and m.ev_center.isVisible() and getattr(m, "mc", None) is None)     # en el marco, tarea
    place_overlays(m)


# ------------------------------------------------------------------ acciones (barra y menú radial)
def open_presets(m):
    """La pantalla «Presets» (event_presets_ui), en el sitio de la revisión."""
    import event_presets_ui as EPU
    m.ev_radial.hide()
    return EPU.open_page(m)


def escape(m) -> None:
    page = getattr(m, "presets_page", None)
    if page is not None and not page.isHidden():
        return page.back()
    m.ev_radial.hide()


def do(m, key: str) -> None:
    ph = m.cur
    if key == "undo":
        return undo(m)
    if ph is None or ph.error or ph.thumb is None:
        return
    if key == "approve":
        m.set_keep(True)
    elif key == "discard":
        m.set_keep(False)
    elif key == "crop":
        crop_menu(m)
    elif key == "bw":
        plain = m.p_bw.currentIndex() in (0, m.p_bw.count() - 1)
        m.p_bw.setCurrentIndex(1 if plain else 0)
    elif key == "ai":
        m.p_enh.setChecked(not m.p_enh.isChecked())
    elif key == "studio":
        m.request_studio.emit(ph)
    refresh(m)


DECIDED = ("keep", "reason", "reviewed", "fav", "ev", "angle", "best", "look", "bw_style", "lut_strength", "enhance", "warn", "hand")


def _decided(ph) -> dict:
    return {k: copy.deepcopy(getattr(ph, k, None)) for k in DECIDED}


def noted(m, kind: str) -> None:
    """Apunta para Ctrl+Z lo que acaba de cambiar en la foto elegida. Un regulador que se arrastra es un solo paso."""
    ph, (was, old, last, at) = m.cur, m._ev_last
    if ph is None or m.__dict__.get("_ev_undoing"):
        return
    now = _decided(ph)
    t = time.monotonic()
    if was is ph and now != old:
        if not (last == kind and kind in ("ev", "angle", "lut") and t - at < .9 and m._ev_undo):
            m._ev_undo.append((kind, ph, old))
        m._ev_last = (ph, now, kind, t)
    elif was is not ph:
        m._ev_last = (ph, now, "", 0.0)


def rebase(m) -> None:
    """Desde aquí se cuenta el próximo cambio de la foto elegida."""
    ph = m.cur
    m._ev_last = (ph, _decided(ph) if ph is not None else {}, *(m._ev_last[2:] if m._ev_last[0] is ph else ("", 0.0)))


def undo(m) -> None:
    A = _app_module(m)
    while m._ev_undo:
        kind, ph, old = m._ev_undo.pop()
        if kind == "preset":
            import event_presets_ui as EPU
            page = getattr(m, "presets_page", None) or EPU.open_page(m)
            page.undo_put(ph)
            return refresh(m)
        if ph not in m.photos:
            continue
        for k, v in old.items():
            setattr(ph, k, v)
        m._ev_undoing = True
        try:
            m.refresh_counts()
            m.apply_filter()
            for i in range(m.grid.count()):
                if m.photos[m.grid.item(i).data(A.ROLE_IDX)] is ph:
                    if m.grid.currentRow() != i:
                        m.grid.setCurrentRow(i)
                    else:
                        m.on_select(i)
                    break
            m.grid.viewport().update()
            m.b_ex.setEnabled(any(p.keep for p in m.photos))
            m.save_review()
        finally:
            m._ev_undoing = False
        rebase(m)
        refresh(m)
        return


def crop_menu(m) -> None:
    if m.cur is None:
        return
    if getattr(m, "mc", None) is not None:
        return m.mc.open("crop")
    menu = QMenu(m)
    cur = m.p_fmt.currentText()
    for i in range(m.p_fmt.count()):
        t = m.p_fmt.itemText(i)
        a = menu.addAction(t)
        a.setCheckable(True)
        a.setChecked(t == cur)
        a.triggered.connect(lambda _=False, t=t: (m.p_fmt.setCurrentText(t), refresh(m)))
    menu.addSeparator()
    menu.addAction("Recortar a mano en la revisión…", lambda: review_here(m))
    menu.exec(m.ev_crop.mapToGlobal(QPoint(0, m.ev_crop.height() + 4)))


def level_popup(m) -> None:
    """Giro de esta foto con el control de siempre (`p_ang`) y 0°; el horizonte a mano, en la revisión."""
    if m.cur is None:
        return
    menu = QMenu(m)
    box = QFrame()
    box.setObjectName("evPop")
    v = QVBoxLayout(box)
    v.setContentsMargins(12, 10, 12, 10)
    v.setSpacing(8)
    v.addWidget(_lbl("Enderezar"))
    row = QHBoxLayout()
    row.addWidget(m.p_ang, 1)
    b0 = _act("0°", "Sin giro")
    b0.clicked.connect(lambda: m.p_ang.setValue(0.0))
    row.addWidget(b0)
    v.addLayout(row)
    bh = _act("Trazar el horizonte en la revisión…", "")
    bh.clicked.connect(lambda: (menu.close(), review_here(m)))
    v.addWidget(bh)
    wa = QWidgetAction(menu)
    wa.setDefaultWidget(box)
    menu.addAction(wa)

    def done():
        m.ev_hidden.layout().addWidget(m.p_ang)
    menu.aboutToHide.connect(done)
    menu.exec(MP.at(m, m.ev_level, menu, m.ev_level.mapToGlobal(QPoint(0, m.ev_level.height() + 4))))


def review_here(m) -> None:
    if m.cur is None:
        return
    photos = [p for p in m.photos if p.thumb and not p.error]
    m.open_review(photos.index(m.cur) if m.cur in photos else None)


# ------------------------------------------------------------------ ajustes de la sesión
def with_adj(style: dict, adj: dict) -> dict:
    """El estilo con los ajustes de la sesión sumados (sin tocar el original): exposición y contraste sobre los del
    estilo, temperatura sobre su calidez y grano propio (`grain_s`, 0..100, el grano común de night_fx)."""
    if not adj or not any(adj.get(k) for k in ADJ_DEFAULT):
        return style
    from styles import BASE
    s = dict(style)
    if adj.get("ev"):
        s["ev_bias"] = float(s.get("ev_bias", BASE["ev_bias"])) + float(adj["ev"])
    if adj.get("contrast"):
        s["contrast"] = max(0.0, float(s.get("contrast", BASE["contrast"])) + float(adj["contrast"]) / 100.0)
    if adj.get("warmth"):
        s["warmth"] = float(s.get("warmth", 0.0)) + float(adj["warmth"])
    if adj.get("grain"):
        s["grain_s"] = float(adj["grain"])
    s["_adj"] = dict(adj)
    return s


def preview_adj(A, arr, adj, ph):
    """La vista previa no pasa por el revelado completo: aquí se aproxima la exposición, el contraste y el grano
    (la temperatura ya la aplica `apply_color`)."""
    if not adj or arr is None:
        return arr
    a = arr.astype(np.float32) / 255 if arr.dtype == np.uint8 else np.clip(arr.astype(np.float32), 0, 1)
    if adj.get("ev"):
        lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
        a = A.E.tone(lin, float(adj["ev"]))
    if adj.get("contrast"):
        k = float(adj["contrast"]) / 100.0 * 0.6
        a = np.clip(a * (1 - k) + (a * a * (3 - 2 * a)) * k, 0, 1)
    if adj.get("grain"):
        import night_fx as NF
        a = NF.studio_classic(a, float(adj["grain"]), seed=int(ph.dhash) & 0xFFFFFFFF)
    if arr.dtype == np.uint8:           # como llegó: la ventana pinta bytes
        return np.ascontiguousarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
    return np.ascontiguousarray(a, dtype=np.float32)


def adj_moved(m, key: str, v: float) -> None:
    m.session_adj[key] = v
    t = m.__dict__.get("_ev_adj_t")
    if t is None:
        t = QTimer(m)
        t.setSingleShot(True)
        t.timeout.connect(m.show_preview)
        m._ev_adj_t = t
    t.start(120)


def adj_commit(m) -> None:
    m.dirty = True
    save_adj(m)
    m.show_preview()


def _adj_path(m) -> str:
    out = m.out.text().strip()
    return os.path.join(_app_module(m).work_dir(out), "ajustes_vista.json") if out else ""


def save_adj(m) -> None:
    p = _adj_path(m)
    if not p:
        return
    try:
        _app_module(m).E.need_session(os.path.dirname(p))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(m.session_adj, fh)
    except OSError:
        pass


def load_adj(m) -> None:
    adj = dict(ADJ_DEFAULT)
    p = _adj_path(m)
    if p and os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as fh:
                got = json.load(fh)
            adj.update({k: float(got[k]) for k in ADJ_DEFAULT if isinstance(got.get(k), (int, float))})
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    m.session_adj = adj
    for k, s in m.ev_sliders.items():
        s.set_value(adj[k])


# ------------------------------------------------------------------ modos y estado
def set_mode(m, mode: str) -> None:
    """Lupa: foto grande y tira. Rejilla: todas las fotos. Comparar 2: dos fotos lado a lado y la tira."""
    if mode not in m.ev_mode_btn:
        mode = "loupe"
    m.ev_mode_btn[mode].setChecked(True)
    m.s.setValue("events_view", mode)
    grid = mode == "grid"
    m.ev_radial.hide()
    if hasattr(m, "ev_fold"):
        m.ev_fold.set_enabled(not grid)     # en Rejilla la tira es el contenido: no se pliega
    m.ev_center.setVisible(not grid)
    m.preview.setVisible(mode == "loupe")
    m.ev_cmp2.setVisible(mode == "compare")
    if mode == "compare":
        m.ev_cmp2.a = m.cur
    m.grid.setItemDelegate(m.grid_delegate_big if grid else m.grid_delegate_strip)
    m.grid.setFlow(QListView.LeftToRight)
    m.grid.setWrapping(grid)
    m.grid.setSpacing(2 if grid else 0)
    m.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff if grid else Qt.ScrollBarAsNeeded)
    m.grid.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if grid else Qt.ScrollBarAlwaysOff)
    if grid:
        m.grid.setMinimumHeight(0)
        m.grid.setMaximumHeight(16777215)
        m.ev_strip.setMinimumHeight(0)
        m.ev_strip.setMaximumHeight(16777215)
        m.ev_strip.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
    else:
        m.grid.setFixedHeight(StripDelegate.SIZE.height() + 12)
        fit_strip(m)
        m.ev_strip.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    m.grid.doItemsLayout()
    if m.grid.currentItem() is not None:
        m.grid.scrollToItem(m.grid.currentItem())
    if hasattr(m, "ev_count"):
        refresh(m)


def refresh(m) -> None:
    """Contador, estado y botones de la foto, histograma, «También está en» y «Exportar lo que ves»."""
    ph = m.cur
    if m._ev_last[0] is ph:                               # después de que `noted` haya comparado lo que se está cambiando ahora mismo
        m._ev_base.start()
    else:
        rebase(m)
    vis = sum(1 for i in range(m.grid.count()) if not m.grid.item(i).isHidden())
    row = m.grid.currentRow()
    n = lambda x: f"{x:,}".replace(",", " ")  # noqa: E731  (412 / 1 248, como la maqueta)
    m.ev_count.setText(f"{n(row + 1)} / {n(vis)}" if ph is not None and row >= 0 and vis else (n(vis) if vis else ""))
    has = ph is not None and not getattr(ph, "error", None) and getattr(ph, "thumb", None) is not None
    for b in (m.ev_ok, m.ev_no, m.ev_crop, m.ev_level, m.ev_bw, m.ev_ai):
        b.setEnabled(bool(has))
    if has:
        m.p_title.setText(os.path.basename(ph.path))
        m.p_title.setToolTip(m.p_info.text())
        m.ev_ok.setChecked(bool(ph.keep))
        m.ev_no.setChecked(not ph.keep)
        m.ev_state.setText(state_text(m, ph))
        undecided = getattr(m, "mc", None) is not None and not ph.reviewed
        m.ev_state.setProperty("st", "none" if undecided else "ok" if ph.keep else "drop")
        fmt = m.p_fmt.currentText()
        m.ev_crop.setText(f"Recorte {fmt}" if fmt and fmt != "Original" else "Recorte")
        m.ev_bw.setChecked(m.p_bw.currentIndex() not in (0, m.p_bw.count() - 1))
        m.ev_ai.setChecked(m.p_enh.isChecked())
    else:
        m.ev_state.setText("")
        m.ev_state.setProperty("st", "none")
        for b in (m.ev_ok, m.ev_no, m.ev_bw, m.ev_ai):
            b.setChecked(False)
    m.ev_state.style().unpolish(m.ev_state)
    m.ev_state.style().polish(m.ev_state)
    m.ev_histo.set_pixmap(getattr(m.preview, "pm", None))
    while m.ev_uses.count():
        w = m.ev_uses.takeAt(0).widget()
        if w is not None:
            w.hide()
            w.deleteLater()
    uses = uses_of(m, ph) if has else []
    for mod, title, how, doc in uses[:6]:
        b = _row(title, GRAPHICS_C if mod == "graphics" else FLOW_C, how, True, "evUse")
        b.setToolTip("Abrir en " + ("Graphics" if mod == "graphics" else "Flow"))
        b.clicked.connect(lambda _=False, mod=mod, doc=doc: _open_use(m, mod, doc))
        m.ev_uses.addWidget(b)
    if not uses:
        none = QLabel("En ningún diseño de Graphics ni de Flow" if has else "Elige una foto")
        none.setObjectName("evNone")
        m.ev_uses.addWidget(none)
    if m.ev_cmp2.isVisible():
        m.ev_cmp2.update()
    refresh_export(m)
    if getattr(m, "mc", None) is not None:
        m.mc.soon.start()


def _open_use(m, mod: str, doc: str) -> None:
    sh = _shell(m)
    if sh is not None:
        sh.open_from_flow(mod, doc)
