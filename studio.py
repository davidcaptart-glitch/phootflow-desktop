"""PhootFlow Studio: edición foto a foto tipo Lightroom (biblioteca, revelado en vivo, historial, exportar)."""
from __future__ import annotations

import copy
import math
import io
import json
import os
import queue
import threading
import time
from collections import OrderedDict

import cv2
import numpy as np
from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QMenu,
                               QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QListView, QListWidget,
                               QListWidgetItem, QMessageBox, QProgressBar, QProgressDialog, QPushButton, QScrollArea, QSizePolicy,
                               QSlider, QSpinBox, QStyle, QStyledItemDelegate, QTabWidget, QToolButton, QVBoxLayout,
                               QWidget)

import color_prefs as CP
import engine as E
import luts as L
import ratings as RT
import studio_actions as SA
import studio_ai_core as SAC
import studio_engine as SE
import compare as CMP
import zoomview as Z
import cropview as CV
import icons as I
import masks as M
import menu_place as MP
import textos
import theme as T
from history import live as HL
import sistema

DRAFT_PX, FULL_PX = 860, 1600
STOP_S = 3.0  # al cerrar, lo que se espera como mucho a los hilos (entre todos)
SURVEY_PX = 1200  # lado largo de cada foto de la encuesta
CURVE_NAMES = {"curve_pts": "Curva de puntos", "curve_r": "Curva roja", "curve_g": "Curva verde",
               "curve_b": "Curva azul"}
ROLE = Qt.UserRole + 7

ON_PHOTO = T.load_theme(T.NIGHT)["colors"]          # los signos sobre una foto van sobre un cuadro oscuro, también de día


def _pixmap(rgb01: np.ndarray) -> QPixmap:
    a = np.ascontiguousarray((np.clip(rgb01, 0, 1) * 255 + 0.5).astype(np.uint8))
    h, w = a.shape[:2]
    return QPixmap.fromImage(QImage(a.data, w, h, 3 * w, QImage.Format_RGB888).copy())


def _btn(text, kind="", tip=""):
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    return b


def _ibtn(icon: str, tip: str, checkable: bool = False, text: str = "") -> QPushButton:
    """Botón de icono (con texto opcional): menos letras en las barras, la explicación en el tooltip."""
    b = _btn(("  " + text) if text else "", "iconBtn" if not text else "ghost", tip)
    b.setIcon(I.icon(icon, 17))
    b.setIconSize(QSize(17, 17))
    b.setCheckable(checkable)
    return b


def quick_thumb(path: str, size: int = 320) -> bytes:
    """Miniatura rápida: el JPEG que lleva el RAW (o el propio JPG), reducida."""
    from PIL import Image, ImageOps
    try:
        if E.is_raw(path) and E.rawpy is not None:
            with E.rawpy.imread(path) as r:
                th = r.extract_thumb()
            im = Image.open(io.BytesIO(th.data)) if th.format == E.rawpy.ThumbFormat.JPEG else \
                Image.fromarray(th.data)
        else:
            im = Image.open(path)
        im.draft("RGB", (size * 2, size * 2))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((size, size))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=82)
        return b.getvalue()
    except Exception:
        return b""


# lo que decide «Ajuste automático»
AUTO_KEYS = ("exposure", "highlights", "shadows", "nr_luma", "nr_color")
KEPT = (*RT.MARK_KEYS, "_events_override")   # no son ajustes: ni Ctrl+Z ni el historial los cambian
NOT_COPIED = (*RT.MARK_KEYS, "crop", "crop_ratio", "angle", "cam_look")   # de cada foto: no viajan al copiar ajustes


def open_error(path: str, e: Exception) -> str:
    """Lo que se dice cuando una foto no se abre, en palabras (como en Edits)."""
    name = os.path.basename(path)
    if not os.path.exists(path):
        return f"No se encuentra «{name}»: se ha movido o borrado."
    if isinstance(e, (MemoryError, PermissionError)):
        return f"No se pudo abrir «{name}»: {textos.claro(e)}"
    return f"No se pudo abrir «{name}»: el archivo está dañado o no es una foto que PhootFlow sepa leer."


def plain(s: dict) -> dict:
    """Los ajustes tal como quedan en el archivo, para compararlos."""
    return dict(SE.DEFAULTS, **json.loads(json.dumps(s)))


def keep_marks(new: dict, now: dict) -> dict:
    """`new` (un paso de antes) con la valoración y el «se usa en Events» de ahora."""
    out = {k: v for k, v in new.items() if k not in KEPT}
    out.update({k: now[k] for k in KEPT if k in now})
    return out


class Item:
    def __init__(self, path, copy: int = 0, name: str = ""):
        self.path = path
        self.copy = int(copy)  # 0 = la foto; 1, 2… = copias virtuales (otra edición de la misma foto, S6)
        # con DSC1.ARW y DSC1.NEF en la carpeta, el nombre lleva la extensión (`engine.list_photos`): dos archivos al exportar
        self.name = SE.copy_name(name or os.path.splitext(os.path.basename(path))[0], self.copy)
        self.thumb = b""
        self.settings: dict | None = None
        self.disk: dict | None = None      # lo último que se sabe que hay en su archivo
        self.fresh = False                 # solo valorada: aún sin abrir en Studio
        self.needs_auto_ev = False         # a la espera de la foto para poner su exposición
        self.history: list[dict] = []
        self.redo: list[dict] = []


# ------------------------------------------------------------------ piezas visuales

class FilmDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, *_):
        return QSize(126, 96)

    def paint(self, p: QPainter, opt, idx):
        it: Item = self.view.items[idx.data(ROLE)]
        r = opt.rect.adjusted(4, 4, -4, -4)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        sel = bool(opt.state & QStyle.State_Selected)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(r, 8, 8)
        pm = self.view.thumb_pm(it)
        img = r.adjusted(3, 3, -3, -18)
        if pm:
            s = pm.size().scaled(img.size(), Qt.KeepAspectRatio)
            tr = QRectF(img.x() + (img.width() - s.width()) / 2, img.y() + (img.height() - s.height()) / 2,
                        s.width(), s.height())
            p.drawPixmap(tr.toRect(), pm)
            st = it.settings or {}
            if st.get("flag") == -1:
                p.fillRect(tr, QColor(5, 7, 15, 150))
        st = it.settings or {}
        f = QFont(p.font())
        f.setPointSizeF(8)
        p.setFont(f)
        foot = r.adjusted(5, r.height() - 17, -5, -2)
        p.setPen(QColor(T.MUTED))
        p.drawText(foot, Qt.AlignLeft | Qt.AlignVCenter, it.name)
        stars = "★" * int(st.get("rating", 0))
        if st.get("flag") == 1:
            stars = "⚑ " + stars
        elif st.get("flag") == -1:
            stars = "✕ " + stars
        p.setPen(QColor(T.WARN if st.get("flag", 0) >= 0 else T.DANGER))
        p.drawText(foot, Qt.AlignRight | Qt.AlignVCenter, stars)
        if it.settings and it.settings != SE.DEFAULTS:
            p.setBrush(QColor(self.view.film.property("mcTone") or T.ACCENT))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(img.right() - 10, img.y() + 4, 7, 7))  # editada
        if st.get("client"):                     # la eligió el cliente (confirmado en la bandeja): discreto
            tag = QRectF(img.x() + 3, img.y() + 3, 15, 13)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(5, 7, 15, 170))
            p.drawRoundedRect(tag, 3, 3)
            p.setPen(QColor(ON_PHOTO["OK"]))        # sobre un cuadro oscuro, también de día
            p.drawText(tag, Qt.AlignCenter, "♥")
        if sel:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(self.view.film.property("mcTone") or T.ACCENT), 2))
            p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 3, 3)
        p.restore()


class Canvas(QWidget):
    """Foto grande con antes/después y marco de recorte."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(400, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.pm = self.before = None
        self.cmp = CMP.CompareState()
        self.zoom = Z.Zoom(self)
        self.crop = CV.CropTool(self)  # marco de recorte (modo Recortar)
        self.msg = "Abre una carpeta y elige una foto"
        self.msg_font = None                  # la letra del marco nuevo (`studio_frame`)
        self.img_rect = QRectF()
        self.on_mouse = None  # callback(evento, x, y) con x, y en 0..1 sobre la foto mostrada
        self.overlay = None   # overlay(painter, rect_foto): guías de la máscara (líneas, elipse, punto)
        self.on_hover = None  # on_hover(x, y) -> cursor (Qt.CursorShape) o None
        self.setMouseTracking(True)

    def _norm(self, e):
        r = self.img_rect
        if r.width() <= 0:
            return None
        p = e.position()
        return (min(1, max(0, (p.x() - r.x()) / r.width())), min(1, max(0, (p.y() - r.y()) / r.height())))

    def _near_line(self, e) -> bool:
        """¿El clic cae sobre la línea de la ventanilla? (si no, el clic es para dibujar máscaras)"""
        st, r, pt = self.cmp, self.img_rect, e.position()
        if not st.split or r.width() <= 0:
            return False
        if self.on_mouse is None or not getattr(self, "mask_drawing", lambda: False)():
            return True  # sin máscara que dibujar: cualquier clic mueve la línea
        if st.mode == "v":
            return abs(pt.x() - (r.x() + r.width() * st.pos)) < 24
        return abs(pt.y() - (r.y() + r.height() * st.pos)) < 24

    def zoom_pixmap(self):
        return self.pm

    pad = (12, 12, 12, 12)       # aire alrededor de la foto: izquierda, arriba, derecha y abajo

    def _area(self):
        a, b, c, d = self.pad
        return QRectF(self.rect()).adjusted(a, b, -c, -d)

    def wheelEvent(self, e):
        if self.pm is not None:
            self.zoom.wheel(e.angleDelta().y(), e.position(), self._area(), self.pm.size())
            self.update()

    def mouseDoubleClickEvent(self, e):
        if self.pm is not None and not self._near_line(e):
            self.zoom.toggle(e.position(), self._area(), self.pm.size())
            self.update()

    def _wants_pan(self, e) -> bool:
        if e.button() == Qt.MiddleButton:
            return True
        drawing = getattr(self, "mask_drawing", lambda: False)()
        return self.zoom.active and e.button() == Qt.LeftButton and not drawing

    def mousePressEvent(self, e):
        if self.crop.active and e.button() == Qt.LeftButton:
            self.crop.press(e.position(), self.img_rect, e.modifiers())
            return
        if self._wants_pan(e) and not (self.cmp.split and self._near_line(e)):
            self.zoom.start_pan(e.position())
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self._near_line(e):
            self.cmp.dragging = True
            CMP.drag(self.cmp, self.img_rect, e.position().x(), e.position().y())
            return self.update()
        n = self._norm(e)
        if n and self.on_mouse:
            self.on_mouse("press", *n, e.button() == Qt.RightButton)

    def mouseMoveEvent(self, e):
        if self.zoom.panning:
            self.zoom.pan(e.position(), self._area(), self.pm.size())
            return self.update()
        if self.crop.active:
            self.crop.move(e.position(), self.img_rect, e.buttons())
            return
        if self.cmp.dragging:
            CMP.drag(self.cmp, self.img_rect, e.position().x(), e.position().y())
            return self.update()
        n = self._norm(e)
        if n and self.on_mouse and e.buttons():
            self.on_mouse("move", *n, bool(e.buttons() & Qt.RightButton))
        elif n and self.on_hover and not e.buttons():
            cur = self.on_hover(*n)
            self.setCursor(cur if cur is not None else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self.zoom.panning:
            self.zoom.end_pan()
            self.setCursor(Qt.ArrowCursor)
            return
        if self.crop.active:
            self.crop.release()
            return
        if self.cmp.dragging:
            self.cmp.dragging = False
            return
        n = self._norm(e)
        if n and self.on_mouse:
            self.on_mouse("release", *n, e.button() == Qt.RightButton)

    def set(self, pm=None, before=None, msg=""):
        if pm is not None:
            self.pm = pm
        if before is not None:
            self.before = before
        self.msg = msg
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(T.BG))
        if self.msg_font is not None:
            p.setFont(self.msg_font)
        pm = self.pm
        if pm is None:
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(self._area(), Qt.AlignCenter | Qt.TextWordWrap, self.msg)
            return
        area = self._area()
        r = self.zoom.rect(area, pm.size())
        self.img_rect = r
        p.setClipRect(area)
        if not (self.crop.active and self.crop.paint_image(p, r, pm)):
            CMP.paint(p, r, pm, self.before, self.cmp)
        if not self.cmp.active:
            self.zoom.draw_tile(p, r)
        self.crop.paint(p, r)
        if self.overlay and not self.crop.active and not self.cmp.active:
            p.save()
            p.setClipRect(r.intersected(area))
            self.overlay(p, r)
            p.restore()
        p.setClipping(False)
        self.zoom.draw_badge(p, area, pm.size(), busy=self.zoom.active and self.zoom.tile is None
                             and self.zoom.pct * max(1, self.zoom.full_size[0]) > pm.width() * 1.15)
        if self.msg:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect().adjusted(0, 0, -20, -6), Qt.AlignRight | Qt.AlignBottom, self.msg)


class Histogram(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(82)
        self.h = None

    def set(self, rgb01):
        small = rgb01[::4, ::4]
        self.h = [np.histogram(small[..., c], 64, (0, 1))[0].astype(np.float32) for c in range(3)]
        m = max(float(np.percentile(np.concatenate(self.h), 98)), 1.0)
        self.h = [np.clip(x / m, 0, 1) for x in self.h]
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.BG))
        p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        if not self.h:
            return
        w, h = self.width() - 12, self.height() - 10
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        for c, col in enumerate((QColor(255, 60, 90, 150), QColor(60, 220, 120, 150), QColor(70, 120, 255, 150))):
            path = QPainterPath()
            path.moveTo(6, 5 + h)
            for i, v in enumerate(self.h[c]):
                path.lineTo(6 + w * i / 63, 5 + h - h * float(v))
            path.lineTo(6 + w, 5 + h)
            p.setBrush(col)
            p.drawPath(path)


class SliderRow(QWidget):
    """Etiqueta + slider + valor. Doble clic en la etiqueta: vuelve al neutro."""
    changed = Signal(str, float, bool)  # clave, valor, ¿definitivo? (False mientras se arrastra)

    def __init__(self, key, label, lo, hi, step, neutral):
        super().__init__()
        self.key, self.neutral, self.step = key, neutral, step
        self.k = int(round(1 / step)) if step < 1 else 1
        g = QGridLayout(self)
        g.setContentsMargins(0, 1, 0, 1)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(0)
        self.lab = QLabel(label)
        self.lab.setFixedWidth(96)
        self.lab.setStyleSheet(f"color: {T.MUTED};")
        self.lab.setToolTip("Doble clic para restablecer")
        self.lab.mouseDoubleClickEvent = lambda e: self.set_value(self.neutral, emit=True)
        self.sl = QSlider(Qt.Horizontal)
        self.sl.setRange(int(lo * self.k), int(hi * self.k))
        self.sl.setPageStep(max(1, int(10 * self.k * step)))
        from PySide6.QtWidgets import QLineEdit
        self.lo, self.hi = lo, hi
        self.dec = 0 if step >= 1 else (2 if step < 0.1 else 1)
        self.val = QLineEdit()
        self.val.setFixedWidth(44)
        self.val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.val.setStyleSheet("QLineEdit { padding: 1px 3px; background: transparent; border: none; }"
                               "QLineEdit:focus { background: #121212; border: 1px solid #555; }")
        self.sl.setStyleSheet(T.slider_qss(key))
        g.addWidget(self.lab, 0, 0)
        g.addWidget(self.sl, 0, 1)
        g.addWidget(self.val, 0, 2)
        g.setColumnStretch(1, 1)
        self.sl.valueChanged.connect(self._from_slider)
        self.sl.sliderReleased.connect(lambda: self.changed.emit(self.key, self.value(), True))
        self.val.editingFinished.connect(self._from_text)
        self._mute = False
        self._show(neutral)

    def _show(self, v):
        self.val.setText(f"{float(v):+.{self.dec}f}" if self.lo < 0 and float(v) else f"{float(v):.{self.dec}f}")

    def _from_text(self):
        try:
            v = float(self.val.text().replace(",", ".").replace("+", ""))
        except ValueError:
            return self._show(self.value())
        self.set_value(min(self.hi, max(self.lo, v)), emit=True)

    def value(self) -> float:
        return self.sl.value() / self.k

    def _from_slider(self, v):
        if self._mute:
            return
        self._show(v / self.k)
        self.changed.emit(self.key, v / self.k, not self.sl.isSliderDown())

    def set_value(self, v, emit=False):
        self._mute = True
        self.sl.setValue(int(round(float(v) * self.k)))
        self._show(v)
        self._mute = False
        if emit:
            self.changed.emit(self.key, float(v), True)


class Section(QWidget):
    """Panel plegable como los de Lightroom / Capture One: cabecera con título y triángulo."""

    def __init__(self, title, open_=True):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.title = title
        self.head = QPushButton()
        self.head.setObjectName("section")
        self.head.setCheckable(True)
        self.head.setChecked(open_)
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.body = QWidget()
        self.lay = QVBoxLayout(self.body)
        self.lay.setContentsMargins(10, 8, 8, 10)
        self.lay.setSpacing(5)
        self.body.setVisible(open_)
        self._label(open_)
        self.head.toggled.connect(lambda on: (self.body.setVisible(on), self._label(on)))
        v.addWidget(self.head)
        v.addWidget(self.body)

    def _label(self, on):
        self.head.setText(("▾   " if on else "▸   ") + self.title)


# ------------------------------------------------------------------ vista Studio

THEME_FIXED = ("CurveEditor.CHANNELS",)      # rojo, verde y azul: iguales de noche y de día


class CurveEditor(QWidget):
    """Curva de puntos (S2) como la de Lightroom: maestra (conserva el tono) y por canal. Clic en la curva o en el
    hueco añade un punto, arrastrar lo mueve, sacarlo por un lado, doble clic o clic derecho lo quita. Los extremos
    se mueven pero no se quitan."""
    changed = Signal(str, object, bool)  # clave, puntos, ¿definitivo?
    CHANNELS = (("curve_pts", "RGB", T.TEXT), ("curve_r", "R", "#e5484d"), ("curve_g", "G", "#4cc38a"),
                ("curve_b", "B", "#4a8ff0"))
    HIT = 7

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 4)
        v.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.btns = {}
        for key, label, color in self.CHANNELS:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setFixedHeight(22)
            b.setToolTip("Curva de todos los canales, conservando el tono" if key == "curve_pts"
                         else f"Curva del canal {label}")
            b.setStyleSheet(f"QPushButton:checked {{ color: {color}; border-bottom: 2px solid {color}; }}")
            b.clicked.connect(lambda _, k=key: self.set_channel(k))
            row.addWidget(b)
            self.btns[key] = b
        row.addStretch(1)
        reset = _btn("Restablecer", "small", "Vuelve esta curva a la diagonal")
        reset.clicked.connect(self.reset)
        row.addWidget(reset)
        v.addLayout(row)
        self.area = QWidget()
        self.area.setMinimumHeight(200)
        self.area.setMouseTracking(True)
        self.area.paintEvent = self._paint
        self.area.mousePressEvent = self._press
        self.area.mouseMoveEvent = self._move
        self.area.mouseReleaseEvent = self._release
        self.area.mouseDoubleClickEvent = self._double
        v.addWidget(self.area)
        self.curves = {k: [list(p) for p in SE.IDENTITY] for k, *_ in self.CHANNELS}
        self.key = "curve_pts"
        self.btns[self.key].setChecked(True)
        self.drag = None
        self.hist = None  # histograma de la vista (luminancia, 0..1)

    # ------------------------------------------------------------------ estado
    def set_settings(self, s: dict):
        for k, *_ in self.CHANNELS:
            self.curves[k] = SE.clean_points(s.get(k) or SE.IDENTITY)
        self._mark()
        self.area.update()

    def set_channel(self, key):
        self.key = key
        for k, b in self.btns.items():
            b.setChecked(k == key)
        self.area.update()

    def _mark(self):  # el canal con curva lleva un punto en su botón
        for k, label, _ in self.CHANNELS:
            self.btns[k].setText(label + ("" if SE.is_identity(self.curves[k]) else " •"))

    def reset(self):
        self.curves[self.key] = [list(p) for p in SE.IDENTITY]
        self._mark()
        self.area.update()
        self.changed.emit(self.key, [list(p) for p in SE.IDENTITY], True)

    # ------------------------------------------------------------------ geometría
    def _box(self):
        r = self.area.rect().adjusted(4, 4, -4, -4)
        side = min(r.width(), r.height())
        return QRectF(r.x() + (r.width() - side) / 2, r.y(), side, side)

    def _to_px(self, x, y):
        b = self._box()
        return QPointF(b.x() + x * b.width(), b.y() + (1 - y) * b.height())

    def _from_px(self, p):
        b = self._box()
        return (p.x() - b.x()) / max(b.width(), 1), 1 - (p.y() - b.y()) / max(b.height(), 1)

    def _hit(self, pos):
        pts = self.curves[self.key]
        for i, (x, y) in enumerate(pts):
            q = self._to_px(x, y)
            if abs(q.x() - pos.x()) <= self.HIT and abs(q.y() - pos.y()) <= self.HIT:
                return i
        return None

    # ------------------------------------------------------------------ ratón
    def _press(self, e):
        pos = e.position()
        i = self._hit(pos)
        pts = self.curves[self.key]
        if e.button() == Qt.RightButton:
            if i is not None and 0 < i < len(pts) - 1:
                del pts[i]
                self._emit(True)
            return
        if i is None:
            x, y = self._from_px(pos)
            if not 0 <= x <= 1:
                return
            x = min(max(x, 0.0), 1.0)
            if any(abs(x - px) < 0.02 for px, _ in pts):
                return
            pts.append([round(x, 4), min(max(y, 0.0), 1.0)])
            pts.sort()
            i = next(k for k, p in enumerate(pts) if abs(p[0] - round(x, 4)) < 1e-9)
            self._emit(False)
        self.drag = i

    def _move(self, e):
        if self.drag is None:
            self.area.setCursor(Qt.PointingHandCursor if self._hit(e.position()) is not None else Qt.CrossCursor)
            return
        pts = self.curves[self.key]
        i = self.drag
        x, y = self._from_px(e.position())
        lo = pts[i - 1][0] + 0.01 if i > 0 else 0.0
        hi = pts[i + 1][0] - 0.01 if i < len(pts) - 1 else 1.0
        inner = 0 < i < len(pts) - 1
        if inner and (y < -0.08 or y > 1.08 or x < lo - 0.06 or x > hi + 0.06):  # sacado de la curva: se quita
            del pts[i]
            self.drag = None
            self._emit(False)
            return
        pts[i] = [round(min(max(x, lo), hi), 4), min(max(y, 0.0), 1.0)]
        self._emit(False)

    def _release(self, e):
        if self.drag is not None or e.button() == Qt.LeftButton:
            self.drag = None
            self._emit(True)

    def _double(self, e):
        i = self._hit(e.position())
        pts = self.curves[self.key]
        if i is not None and 0 < i < len(pts) - 1:
            del pts[i]
            self.drag = None
            self._emit(True)

    def _emit(self, final):
        self._mark()
        self.area.update()
        self.changed.emit(self.key, [list(p) for p in self.curves[self.key]], final)

    # ------------------------------------------------------------------ dibujo
    def _paint(self, _e):
        p = QPainter(self.area)
        p.setRenderHint(QPainter.Antialiasing)
        b = self._box()
        p.fillRect(b, QColor(T.SURFACE))
        if self.hist is not None and len(self.hist):
            h = np.asarray(self.hist, np.float32)
            h = h / max(float(h.max()), 1e-6)
            path = QPainterPath(QPointF(b.left(), b.bottom()))
            for i, v in enumerate(h):
                path.lineTo(b.left() + i / (len(h) - 1) * b.width(), b.bottom() - v * b.height() * 0.9)
            path.lineTo(b.right(), b.bottom())
            p.fillPath(path, QColor(255, 255, 255, 22))
        p.setPen(QPen(QColor(T.LINE), 1))
        for k in range(1, 4):
            p.drawLine(QPointF(b.left() + b.width() * k / 4, b.top()), QPointF(b.left() + b.width() * k / 4, b.bottom()))
            p.drawLine(QPointF(b.left(), b.top() + b.height() * k / 4), QPointF(b.right(), b.top() + b.height() * k / 4))
        p.setPen(QPen(QColor(T.FAINT), 1, Qt.DashLine))
        p.drawLine(self._to_px(0, 0), self._to_px(1, 1))
        color = next(c for k, _, c in self.CHANNELS if k == self.key)
        for k, _, c in self.CHANNELS:  # las otras curvas, tenues
            if k != self.key and not SE.is_identity(self.curves[k]):
                self._draw_curve(p, self.curves[k], QColor(c), 1, 90)
        self._draw_curve(p, self.curves[self.key], QColor(color), 2, 255)
        p.setPen(QPen(QColor(color), 1.5))
        p.setBrush(QColor(T.SURFACE))
        for x, y in self.curves[self.key]:
            p.drawEllipse(self._to_px(x, y), 4, 4)
        p.end()

    def _draw_curve(self, p, pts, col, width, alpha):
        lut = SE.curve_lut(pts, 256)
        col.setAlpha(alpha)
        p.setPen(QPen(col, width))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath(self._to_px(0, float(lut[0])))
        for i in range(1, 256):
            path.lineTo(self._to_px(i / 255, float(lut[i])))
        p.drawPath(path)


class StudioView(QWidget):
    rendered = Signal(int, object, object, bool)  # nº de petición, imagen, «antes», ¿borrador?
    thumbs_ready = Signal(int)
    proxy_ready = Signal(str)
    survey_ready = Signal(int, object, object)  # generación, índice de la foto, imagen (encuesta, S6)
    export_progress = Signal(int, int, str)

    def __init__(self, cfg_dir: str, events_lookup=None, staged: bool = False):
        """`staged` = sin las piezas: las pone quien la crea, paso a paso, con `build_steps` (el Shell, para no parar la ventana)."""
        super().__init__()
        self.cfg_dir = cfg_dir
        SE.BACKUP_CFG = cfg_dir                     # la copia de seguridad de lo editado, con esta carpeta de datos
        self.events_lookup = events_lookup or (lambda path: None)  # devuelve el Photo de Events si existe
        self.folder = ""
        self._gone = False                          # ya se ha dicho que no se puede guardar
        self.items: list[Item] = []
        self.cur: Item | None = None
        self.clip: dict | None = None
        self._pm_cache: OrderedDict = OrderedDict()
        self._proxy: OrderedDict = OrderedDict()  # ruta -> (proxy lineal, antes sRGB)
        self._native: dict = {}  # ruta -> lado largo del original (nitidez y ruido en sus píxeles)
        self._req = 0
        self._first_n = 0
        self._jobs: queue.Queue = queue.Queue()
        self._before_cache: dict = {}
        self._halt, self._threads = threading.Event(), []
        self._spawn(self._render_loop)
        self.mask_i: int | None = None      # máscara seleccionada
        self.comp_i = 0                     # zona elegida de esa máscara (0 = su zona principal)
        self._pending_comp = 0
        self.mask_show = False              # superponer la máscara seleccionada
        self.crop_mode = False              # marco de recorte sobre la foto entera
        self._crop_undo = None
        self._view_crop = None              # recorte de la imagen que se ve ahora (None = foto entera)
        self._drag = None
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._save_cur)
        self._full_timer = QTimer(self)
        self._full_timer.setSingleShot(True)
        self._full_timer.timeout.connect(lambda: self.request(draft=False))

        self._last_label = ""
        if not staged:
            for _ in self.build_steps():
                pass

    def build_steps(self):
        """Construye la vista; cada `yield` es un sitio donde se puede dejar respirar a la ventana. Se usa entera o no se usa."""
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_left())
        yield
        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        mid.addWidget(self._build_center(), 1)
        mid.addWidget(self._build_filmstrip())
        h.addLayout(mid, 1)
        yield
        dev = yield from self._build_develop()
        h.addWidget(dev)
        yield

        self.rendered.connect(self._on_rendered)
        self.survey_ready.connect(self._on_survey_image)
        self.thumbs_ready.connect(lambda i: self.film.viewport().update())
        self.proxy_ready.connect(self._on_proxy)
        self.export_progress.connect(self._on_export_progress)
        # teclas, Ctrl+K y recetas desde el registro común (actions/studio.py, S11)
        SA.attach(self)
        self._crop_keys = []  # solo con el marco de recorte a la vista
        for k, ok in (("Return", True), ("Enter", True), ("Escape", False)):
            sc = QShortcut(QKeySequence(k), self, lambda ok=ok: self._crop_key(ok))
            sc.setEnabled(False)
            self._crop_keys.append(sc)

    # ---------------------------------------------------------- construcción
    def _build_left(self):
        """Panel izquierdo (Lightroom): Navegador, Presets e Historial."""
        w = QFrame()
        w.setObjectName("sidebar")
        w.setFixedWidth(250)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        nav = Section("Navegador")
        self.nav = QLabel()
        self.nav.setAlignment(Qt.AlignCenter)
        self.nav.setMinimumHeight(150)
        self.nav.setStyleSheet(f"background: {T.BG};")
        self.nav_info = QLabel("")
        self.nav_info.setObjectName("meta")
        self.nav_info.setWordWrap(True)
        nav.lay.addWidget(self.nav)
        nav.lay.addWidget(self.nav_info)
        v.addWidget(nav)
        pre = Section("Presets")
        row = QHBoxLayout()
        self.preset_search = QComboBox()
        self.preset_search.addItems(["Todos", "Mis presets", "LightCraft", "Noche"])
        self.preset_search.currentIndexChanged.connect(self.reload_presets)
        b_save = _btn("＋", "small", "Guardar los ajustes actuales como preset")
        b_save.setFixedWidth(30)
        b_save.clicked.connect(self.save_preset)
        b_more = _btn("⋯", "small", "Importar presets de Lightroom o LUT")
        b_more.setFixedWidth(30)
        m = QMenu(b_more)
        m.addAction("Importar presets (Lightroom .xmp, .lrtemplate, PhootFlow .json)…", self.import_presets)
        m.addAction("Importar LUT (.cube)…", self.import_luts)
        m.addSeparator()
        m.addAction("Abrir la carpeta de mis presets", lambda: self._open_dir(SE.user_presets_dir(self.cfg_dir)))
        b_more.clicked.connect(lambda: m.exec(b_more.mapToGlobal(b_more.rect().bottomLeft())))
        row.addWidget(self.preset_search, 1)
        row.addWidget(b_save)
        row.addWidget(b_more)
        pre.lay.addLayout(row)
        self.preset_list = QListWidget()
        self.preset_list.setObjectName("list")
        self.preset_list.setMouseTracking(True)
        self.preset_list.setToolTip("Pasa el ratón para ver cómo queda; clic para aplicarlo.\n"
                                    "Clic derecho en uno tuyo: renombrar, exportar o borrar.")
        self.preset_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.preset_list.customContextMenuRequested.connect(self._preset_menu)
        self.preset_list.itemEntered.connect(self._preview_preset)
        self.preset_list.itemClicked.connect(lambda it: self.apply_preset_data(it.data(ROLE)))
        self.preset_list.leaveEvent = lambda e: self.request(draft=False)
        pre.lay.addWidget(self.preset_list)
        v.addWidget(pre, 1)
        his = Section("Historial")
        self.hist_list = QListWidget()
        self.hist_list.setObjectName("list")
        self.hist_list.setMaximumHeight(190)
        self.hist_list.itemClicked.connect(self._history_jump)
        his.lay.addWidget(self.hist_list)
        v.addWidget(his)
        snp = Section("Instantáneas")
        row = QHBoxLayout()
        row.addWidget(QLabel("Estados con nombre de esta foto"), 1)
        b_snap = _btn("＋", "small", "Guardar los ajustes de ahora como instantánea")
        b_snap.clicked.connect(self.take_snapshot)
        row.addWidget(b_snap)
        snp.lay.addLayout(row)
        self.snap_list = QListWidget()
        self.snap_list.setObjectName("list")
        self.snap_list.setMaximumHeight(120)
        self.snap_list.setToolTip("Clic para volver a una instantánea (se puede deshacer).\n"
                                  "Clic derecho: actualizar, renombrar o borrar.")
        self.snap_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.snap_list.customContextMenuRequested.connect(self._snap_menu)
        self.snap_list.itemClicked.connect(self.apply_snapshot)
        snp.lay.addWidget(self.snap_list)
        v.addWidget(snp)
        self.preset_cb = QComboBox()  # compatibilidad: algunos atajos aplican por índice
        self.preset_cb.hide()
        return w

    def _build_filmstrip(self):
        """Tira de fotos inferior (Lightroom), con filtro y contador."""
        w = QFrame()
        w.setObjectName("filmstrip")
        w.setFixedHeight(142)
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 4, 10, 4)
        v.setSpacing(2)
        top = QHBoxLayout()
        self.lib_info = QLabel("Sin carpeta")
        self.lib_info.setObjectName("meta")
        self.filter = QComboBox()
        self.filter.addItems(["Todas", "Elegidas (P)", "Sin rechazadas", "Con 3★ o más", "Editadas"])
        self.filter.setFixedWidth(150)
        self.filter.currentIndexChanged.connect(self.apply_filter)
        top.addWidget(self.lib_info, 1)
        flt = QLabel("Filtro")
        flt.setObjectName("meta")
        top.addWidget(flt)
        top.addWidget(self.filter)
        v.addLayout(top)
        self.film = QListWidget()
        self.film.setObjectName("grid")
        self.film.setStyleSheet(f"QListWidget#grid {{ background: {T.either('#111111', 'CHROME')}; }}")
        self.film.setViewMode(QListView.IconMode)
        self.film.setFlow(QListView.LeftToRight)
        self.film.setWrapping(False)
        self.film.setUniformItemSizes(True)
        self.film.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.film.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.film.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.film.setItemDelegate(FilmDelegate(self))
        self.film.currentRowChanged.connect(self.select)
        self.film.setContextMenuPolicy(Qt.CustomContextMenu)
        self.film.customContextMenuRequested.connect(self._film_menu)
        v.addWidget(self.film, 1)
        import library_drag as LD  # arrastrar de la tira con la ficha de LIBRARY; soltar fotos o carpetas aquí
        LD.enable_drag(self.film, lambda its: [self.items[i.data(ROLE)].path for i in its], "studio")
        LD.accept_drops(self)
        return w

    def _build_center(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bh = QHBoxLayout(self.banner)
        bh.setContentsMargins(12, 6, 6, 6)
        self.banner_txt = QLabel("")
        self.b_use = _btn("Aprobar y volver a Events", "primary")
        self.b_back = _btn("Volver sin cambios", "ghost")
        bh.addWidget(self.banner_txt, 1)
        bh.addWidget(self.b_back)
        bh.addWidget(self.b_use)
        self.banner.hide()
        self.b_use.clicked.connect(lambda: self._finish_events(True))
        self.b_back.clicked.connect(lambda: self._finish_events(False))
        self._events_cb = None
        bw = QWidget()
        bl = QVBoxLayout(bw)
        bl.setContentsMargins(10, 8, 10, 0)
        bl.addWidget(self.banner)
        v.addWidget(bw)
        self.canvas = Canvas()
        self.canvas.on_mouse = self._canvas_mouse
        self.canvas.overlay = self._paint_gizmo
        self.canvas.on_hover = self._gizmo_cursor
        self.canvas.crop.on_change = self._on_crop
        self.canvas.zoom.provider = self._tile
        self._full: tuple | None = None
        self._picking = False   # cuentagotas del color selectivo armado
        self._splash_view = False  # ver la selección del color selectivo
        self._proof = None  # prueba de color en pantalla (S7): {icc, intent, bpc, paper, gamut} o None
        self.canvas.mask_drawing = lambda: bool(self._picking) or bool(
            self.cur and self.mask_i is not None and self.mask_i < len(self._masks())
            and (self._comp() or {}).get("type") in ("radial", "linear", "brush", "point"))
        v.addWidget(self.canvas, 1)
        import survey as SV
        self.survey = SV.SurveyGrid()      # encuesta: varias fotos a la vez (S6)
        self.survey.hide()
        self.survey.picked.connect(self._survey_pick)
        self.survey.removed.connect(self._survey_removed)
        self.survey.opened.connect(self._survey_open)
        self.survey.closed.connect(lambda: self.set_survey(False))
        v.addWidget(self.survey, 1)
        self._survey_gen = 0
        # barra de herramientas bajo la foto (Lightroom): vista, valoración, marcas y acciones
        bar = QFrame()
        bar.setObjectName("toolbar")
        bar.setFixedHeight(42)
        hb = QHBoxLayout(bar)
        hb.setContentsMargins(10, 4, 10, 4)
        hb.setSpacing(6)
        self.cmp_bar = CMP.CompareBar()
        self.cmp_bar.changed.connect(self.set_compare)
        hb.addWidget(self.cmp_bar)
        self.b_crop_bar = _ibtn("crop", "Recortar: mover y cambiar el tamaño del marco (R)", True)
        self.b_crop_bar.clicked.connect(lambda on: self.b_crop.setChecked(on))
        hb.addWidget(self.b_crop_bar)
        self.b_bw_bar = _ibtn("bw", "Blanco y negro (V): pasa la foto a B/N y retócala en B/N. La mezcla B/N "
                                    "(cuánto aclara u oscurece cada color) está en Color › HSL › Luminancia", True)
        self.b_bw_bar.setText(" B/N")
        self.b_bw_bar.clicked.connect(self.set_bw_mode)
        hb.addWidget(self.b_bw_bar)
        self.b_splash_bar = _ibtn("splash", "Color selectivo (C): un color (p. ej. un jersey rojo) se queda en color y "
                                            "el resto pasa a blanco y negro. Pincha el color en la foto.", True)
        self.b_splash_bar.setText(" Color")
        self.b_splash_bar.clicked.connect(self.set_splash)
        hb.addWidget(self.b_splash_bar)
        self._build_proof_button(hb)  # prueba de color (S7, softproof.py)
        hb.addSpacing(8)
        self.stars = []
        for n in range(1, 6):
            b = QToolButton()
            b.setText("☆")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QToolButton {{ border: none; font-size: 12pt; color: {T.MUTED}; background: transparent; }}"
                            f"QToolButton:hover {{ color: {T.TEXT_STRONG}; }}")
            b.clicked.connect(lambda _, n=n: self.set_rating(0 if self._rating() == n else n))
            self.stars.append(b)
            hb.addWidget(b)
        hb.addSpacing(8)
        self.b_pick = _btn("⚑", "flat", "Elegida (P)")
        self.b_rej = _btn("✕", "flat", "Rechazada (X)")
        self.b_pick.clicked.connect(lambda: self.set_flag(0 if self._flag() == 1 else 1))
        self.b_rej.clicked.connect(lambda: self.set_flag(0 if self._flag() == -1 else -1))
        hb.addWidget(self.b_pick)
        hb.addWidget(self.b_rej)
        self.flag_lbl = QLabel("")
        self.flag_lbl.setObjectName("meta")
        hb.addWidget(self.flag_lbl)
        self.title = QLabel("Studio")
        self.title.setObjectName("meta")
        hb.addSpacing(10)
        hb.addWidget(self.title, 1)
        self.pb = QProgressBar()
        self.pb.setTextVisible(False)
        self.pb.setFixedWidth(160)
        self.pb.hide()
        self.status = QLabel("")
        self.status.setObjectName("meta")
        hb.addWidget(self.status)
        hb.addWidget(self.pb)
        self.b_auto = _ibtn("wand", "Ajuste automático (exposición en caras, giro, recorte)")
        self.b_copy = _ibtn("dupes", "Copiar ajustes (Ctrl+Mayús+C)")
        self.b_paste = _ibtn("paste", "Pegar ajustes en las seleccionadas (Ctrl+Mayús+V)")
        self.b_sync = _ibtn("sync", "Sincronizar: aplicar los ajustes de esta foto a las seleccionadas")
        self.b_reset = _ibtn("undo", "Restablecer: volver a la foto sin ajustes")
        self.b_vector = _ibtn("vector", "Versión ilustrada: convertir el revelado en vector (SVG)")
        self.b_vector.clicked.connect(self.convert_to_vector)
        self.b_vector.setContextMenuPolicy(Qt.CustomContextMenu)
        self.b_vector.customContextMenuRequested.connect(self._vector_menu)
        self.b_export = _btn("  Exportar", "primary", "Exportar (Ctrl+E)")
        self.b_export.setIcon(I.icon("export", 16, "#ffffff"))
        self.b_auto.clicked.connect(self.auto)
        self.b_reset.clicked.connect(self.reset)
        self.b_copy.clicked.connect(self.copy_settings)
        self.b_paste.clicked.connect(self.paste_settings)
        self.b_sync.clicked.connect(self.sync_selected)
        self.b_export.clicked.connect(self.export_dialog)
        for b in (self.b_auto, self.b_copy, self.b_paste, self.b_sync, self.b_reset, self.b_vector, self.b_export):
            hb.addWidget(b)
        v.addWidget(bar)
        return w

    def _build_develop(self):
        """Panel derecho: histograma + pestañas de herramientas a la derecha (Capture One)."""
        from PySide6.QtWidgets import QButtonGroup, QStackedWidget
        outer = QFrame()
        outer.setObjectName("previewPane")
        outer.setFixedWidth(372)
        oh = QHBoxLayout(outer)
        oh.setContentsMargins(0, 0, 0, 0)
        oh.setSpacing(0)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(10, 10, 10, 6)
        tv.setSpacing(4)
        self.hist = Histogram()
        self.exif = QLabel("")
        self.exif.setObjectName("meta")
        self.exif.setAlignment(Qt.AlignCenter)
        tv.addWidget(self.hist)
        tv.addWidget(self.exif)
        col.addWidget(top)
        self.pages = QStackedWidget()
        col.addWidget(self.pages, 1)
        oh.addLayout(col, 1)
        tabs = QFrame()
        tabs.setObjectName("tooltabs")
        tabs.setFixedWidth(40)
        tl = QVBoxLayout(tabs)
        tl.setContentsMargins(0, 10, 0, 10)
        tl.setSpacing(2)
        group = QButtonGroup(self)
        self.rows: dict[str, SliderRow] = {}

        def page(title):
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            body = QWidget()
            bv = QVBoxLayout(body)
            bv.setContentsMargins(0, 0, 0, 0)
            bv.setSpacing(0)
            sc.setWidget(body)
            self.pages.addWidget(sc)
            return bv

        def sliders(sec, ctrls):
            for c in ctrls:
                r = SliderRow(*c)
                r.changed.connect(self._set)
                self.rows[c[0]] = r
                sec.lay.addWidget(r)

        panels = dict(SE.PANELS)
        layout = [("sun", "Luz", ["Básico", "Presencia", "Curva tonal"]),
                  ("palette", "Color", ["_color", "_splash", "_hsl", "Gradación de color", "Calibración de cámara"]),
                  ("detail", "Detalle", ["_ai", "Detalle", "Efectos", "_film", "_blur"]),
                  ("mask", "Máscaras", ["_masks"]),
                  ("crop", "Recorte y geometría", ["_crop", "Corrección de lente", "Geometría"])]
        self._tab_btns = []
        for i, (icon, name, secs) in enumerate(layout):
            bv = page(name)
            for t in secs:
                yield
                if t == "_masks":
                    bv.addWidget(self._build_masks())
                elif t == "_crop":
                    bv.addWidget(self._build_crop())
                elif t == "_splash":
                    bv.addWidget(self._build_splash())
                elif t == "_blur":
                    bv.addWidget(self._build_blur())
                elif t == "_film":
                    bv.addWidget(self._build_film())
                elif t == "_ai":
                    bv.addWidget(self._build_ai())
                elif t == "_color":
                    sec = Section("Perfil, LUT y B/N")
                    row = QHBoxLayout()
                    self.lut_cb = QComboBox()
                    self.lut_cb.setToolTip("LUT (.cube) de todos los tipos de sesión")
                    self.lut_cb.activated.connect(lambda _: self._set("lut", self.lut_cb.currentData() or "", True))
                    row.addWidget(QLabel("LUT"))
                    row.addWidget(self.lut_cb, 1)
                    b_lut = _btn("Importar…", "small", "Añade tus LUT (.cube); quedan para Studio y Events")
                    b_lut.clicked.connect(self.import_luts)
                    row.addWidget(b_lut)
                    sec.lay.addLayout(row)
                    lut_k = SliderRow("lut_strength", "Intensidad", 0, 100, 1, 100)
                    lut_k.changed.connect(self._set)
                    self.rows["lut_strength"] = lut_k
                    sec.lay.addWidget(lut_k)
                    row = QHBoxLayout()
                    self.bw_cb = QCheckBox("Blanco y negro")
                    self.bw_cb.toggled.connect(self._bw_toggled)
                    self.bw_style = QComboBox()
                    self.bw_style.addItems(list(E.BW_STYLES) + [SE.BW_PRESET])
                    self.bw_style.activated.connect(lambda _: self._set("bw_style", self.bw_style.currentText(), True))
                    row.addWidget(self.bw_cb)
                    row.addWidget(self.bw_style, 1)
                    sec.lay.addLayout(row)
                    bv.addWidget(sec)
                    self._bw_sec = sec
                elif t == "_hsl":
                    hsl = Section("Mezcla de color (HSL)")
                    tb = QTabWidget()
                    for p_, nm in (("h", "Tono"), ("s", "Saturación"), ("l", "Luminancia")):
                        pg = QWidget()
                        pv = QVBoxLayout(pg)
                        pv.setContentsMargins(0, 6, 0, 0)
                        pv.setSpacing(5)
                        for b, label, _ in SE.HSL_BANDS:
                            r = SliderRow(f"hsl_{b}_{p_}", label, -100, 100, 1, 0)
                            r.changed.connect(self._set)
                            self.rows[r.key] = r
                            pv.addWidget(r)
                        tb.addTab(pg, nm)
                    hsl.lay.addWidget(tb)
                    bv.addWidget(hsl)
                    self._hsl_sec, self._hsl_tabs = hsl, tb
                else:
                    sec = Section(t)
                    if t == "Curva tonal":  # curva de puntos encima de las cuatro regiones (S2)
                        self.curve_ed = CurveEditor()
                        self.curve_ed.changed.connect(self._set)
                        sec.lay.addWidget(self.curve_ed)
                    if t == "Corrección de lente":  # S4 (lens.py)
                        self._build_lens(sec)
                    sliders(sec, panels[t])
                    if t == "Básico":  # temperatura absoluta de un preset de Lightroom (S9, wb_abs.py)
                        self._build_wb_abs(sec)
                    if t == "Geometría":  # «Upright» de perspective.py y aviso de proporciones (S3)
                        self._build_upright(sec)
                    bv.addWidget(sec)
            bv.addStretch(1)
            b = QPushButton()
            b.setIcon(I.icon(icon, 20))
            b.setIconSize(QSize(20, 20))
            b.setObjectName("tooltab")
            b.setCheckable(True)
            b.setToolTip(name)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _, i=i: self.pages.setCurrentIndex(i))
            group.addButton(b)
            tl.addWidget(b)
            self._tab_btns.append(b)
            if i == 0:
                b.setChecked(True)
        tl.addStretch(1)
        oh.addWidget(tabs)
        self.reload_presets()
        self.reload_luts()
        return outer

    # ---------------------------------------------------------- presets (vista previa al pasar el ratón), historial
    def _preview_preset(self, it):
        s = it.data(ROLE)
        if s and self.cur and self.cur.path in self._proxy:
            self._req += 1
            self._jobs.put((self._req, self.cur.path, dict(copy.deepcopy(self.cur.settings), **s), True, None))

    def apply_preset_data(self, s):
        if s and self.cur:
            self._push_history("Preset")
            self.cur.settings = SE.merge_preset(self.cur.settings, s)
            self._load_controls()
            self.request(draft=False)
            self._save_timer.start(300)

    def _refresh_history(self):
        self.hist_list.clear()
        it = self.cur
        if not it:
            return
        for label, _ in reversed(getattr(it, "timeline", [])):
            self.hist_list.addItem(label)
        self.hist_list.addItem("Importar")

    def _history_jump(self, item):
        it = self.cur
        tl = getattr(it, "timeline", []) if it else []
        row = self.hist_list.row(item)
        idx = len(tl) - 1 - row  # la lista va de lo más reciente a lo más antiguo
        if it is None:
            return
        target = copy.deepcopy(tl[idx][1]) if 0 <= idx < len(tl) else SAC.reset(it.settings)
        it.history.append(copy.deepcopy(it.settings))
        it.settings = keep_marks(target, it.settings)
        self._load_controls(refresh_history=False)
        self.request(draft=False)
        self._store(it)
        HL.note("studio", f"Volver a «{item.text()}»")

    # ---------------------------------------------------------- máscaras
    def _build_masks(self):
        sec = Section("Máscaras", open_=True)
        row = QHBoxLayout()
        add = _btn("  Añadir máscara", "ghost")
        add.setIcon(I.icon("plus", 16))
        add.setMenu(self._type_menu(add, self.add_mask))
        self.b_mon = _ibtn("power", "Activar o desactivar el efecto de esta máscara (H)", True)
        self.b_mon.clicked.connect(self._toggle_mask_on)
        self.b_mshow = _ibtn("eye", "Ver en magenta la zona que coge la máscara (O). Se oculta sola al mover un "
                                    "ajuste, para ver el resultado.")
        self.b_mshow.setCheckable(True)
        self.b_mshow.toggled.connect(self._toggle_mask_view)
        self.b_minv = _ibtn("invert", "Invertir la máscara entera (con lo sumado y restado)")
        self.b_minv.clicked.connect(self._invert_mask)
        self.b_mdup = _ibtn("dupes", "Duplicar la máscara (con sus zonas y ajustes)")
        self.b_mdup.clicked.connect(self._duplicate_mask)
        self.b_mdel = _ibtn("trash", "Borrar la máscara")
        self.b_mdel.clicked.connect(self._delete_mask)
        row.addWidget(add, 1)
        for b in (self.b_mon, self.b_mshow, self.b_minv, self.b_mdup, self.b_mdel):
            row.addWidget(b)
        sec.lay.addLayout(row)
        self.mask_list = QListWidget()
        self.mask_list.setFixedHeight(96)
        self.mask_list.currentRowChanged.connect(self._select_mask)
        self.mask_list.itemChanged.connect(self._mask_checked)
        self.mask_list.setToolTip("La casilla activa o desactiva cada máscara (para comparar con y sin ella)")
        sec.lay.addWidget(self.mask_list)
        # zonas de la máscara: otras de cualquier tipo que suman, restan o intersecan con la principal
        self.comp_box = QWidget()
        cb = QVBoxLayout(self.comp_box)
        cb.setContentsMargins(0, 2, 0, 0)
        cb.setSpacing(4)
        crow = QHBoxLayout()
        self.b_cadd = _btn("  Sumar", "ghost", "Añadir otra zona a esta máscara (cualquier tipo: pincel, lineal, IA…)")
        self.b_cadd.setIcon(I.icon("plus", 16))
        self.b_cadd.setMenu(self._type_menu(self.b_cadd, lambda k: self.add_part(k, "add")))
        self.b_csub = _btn("  Restar", "ghost", "Quitar una zona de esta máscara (cualquier tipo: pincel, lineal, IA…)")
        self.b_csub.setIcon(I.icon("minus", 16))
        self.b_csub.setMenu(self._type_menu(self.b_csub, lambda k: self.add_part(k, "sub")))
        crow.addWidget(self.b_cadd, 1)
        crow.addWidget(self.b_csub, 1)
        cb.addLayout(crow)
        self.comp_list = QListWidget()
        self.comp_list.setFixedHeight(78)
        self.comp_list.setToolTip("Zonas de esta máscara. Elige una para moverla o pintarla en la foto y "
                                  "cambiar sus valores. La casilla la activa o la desactiva.")
        self.comp_list.currentRowChanged.connect(self._select_comp)
        self.comp_list.itemChanged.connect(self._comp_checked)
        cb.addWidget(self.comp_list)
        prow = QHBoxLayout()
        self.c_mode = QComboBox()
        for k, label in M.COMBINE.items():
            self.c_mode.addItem(label, k)
        self.c_mode.setToolTip("Cómo se combina esta zona con las de encima: sumar, restar o solo lo común")
        self.c_mode.activated.connect(self._comp_mode)
        self.b_cinv = _ibtn("invert", "Invertir solo esta zona")
        self.b_cinv.clicked.connect(self._invert_comp)
        self.b_cdup = _ibtn("dupes", "Duplicar esta zona")
        self.b_cdup.clicked.connect(self._duplicate_comp)
        self.b_cdel = _ibtn("trash", "Quitar esta zona de la máscara")
        self.b_cdel.clicked.connect(self._delete_comp)
        prow.addWidget(self.c_mode, 1)
        for b in (self.b_cinv, self.b_cdup, self.b_cdel):
            prow.addWidget(b)
        cb.addLayout(prow)
        self.comp_box.hide()
        sec.lay.addWidget(self.comp_box)
        self.mask_hint = QLabel("")
        self.mask_hint.setObjectName("muted")
        self.mask_hint.setWordWrap(True)
        sec.lay.addWidget(self.mask_hint)
        self.mask_box = QWidget()
        mb = QVBoxLayout(self.mask_box)
        mb.setContentsMargins(0, 0, 0, 0)
        mb.setSpacing(6)
        self.mrows: dict[str, SliderRow] = {}
        for key, label, lo, hi, st, neu in [("amount", "Cantidad", 0, 100, 1, 100), ("feather", "Difuminado", 0, 100, 1, 50),
                                            ("brush", "Tamaño del pincel", 1, 30, 1, 6),
                                            ("lo", "Luz desde", 0, 100, 1, 60), ("hi", "Luz hasta", 0, 100, 1, 100),
                                            ("hue", "Tono", 0, 360, 1, 25), ("range", "Amplitud", 5, 90, 1, 30),
                                            ("size", "Alcance", 1, 100, 1, 25),
                                            ("sim", "Parecido de color", 0, 100, 1, 50)] + \
                [(k, l, a, b, s_, n) for k, l, a, b, s_, n in M.ADJ if k not in ("clarity", "saturation")]:
            r = SliderRow("m_" + key, label, lo, hi, st, neu)
            r.changed.connect(self._mask_value)
            self.mrows[key] = r
            mb.addWidget(r)
        # presencia y curva tonal de la máscara, como los paneles generales
        for title, rows in (("Presencia", M.PRESENCE), ("Curva tonal", M.CURVE)):
            sec_ = Section(title, open_=False)
            for key, label, lo, hi, st, neu in rows:
                r = SliderRow("m_" + key, label, lo, hi, st, neu)
                r.changed.connect(self._mask_value)
                self.mrows[key] = r
                sec_.lay.addWidget(r)
            mb.addWidget(sec_)
        # color de la máscara: por colores (HSL) y por tonos (gradación), solo dentro de la zona
        hsl = Section("Color por colores (HSL)", open_=False)
        tb = QTabWidget()
        for p_, nm in (("h", "Tono"), ("s", "Saturación"), ("l", "Luminancia")):
            pg = QWidget()
            pv = QVBoxLayout(pg)
            pv.setContentsMargins(0, 6, 0, 0)
            pv.setSpacing(5)
            for b, label in M.HSL_BANDS:
                key = f"hsl_{b}_{p_}"
                r = SliderRow("m_" + key, label, -100, 100, 1, 0)
                r.changed.connect(self._mask_value)
                self.mrows[key] = r
                pv.addWidget(r)
            tb.addTab(pg, nm)
        hsl.lay.addWidget(tb)
        mb.addWidget(hsl)
        grade = Section("Color por tonos", open_=False)
        grade.head.setToolTip("Sombras, medios y luces, cada uno con su color")
        for key, label, lo, hi, st, neu in M.GRADE:
            r = SliderRow("m_" + key, label, lo, hi, st, neu)
            r.changed.connect(self._mask_value)
            self.mrows[key] = r
            grade.lay.addWidget(r)
        mb.addWidget(grade)
        self.mask_box.hide()
        sec.lay.addWidget(self.mask_box)
        return sec

    def _masks(self) -> list:
        return self.cur.settings.setdefault("masks", []) if self.cur else []

    def _type_menu(self, parent, fn) -> QMenu:
        menu = QMenu(parent)
        groups = [("Manual", M.MANUAL_TYPES), ("Personas (IA)", M.AI_TYPES),
                  ("Cara (IA)", {**{k: v[0] for k, v in M.FACE_PARTS.items()}, **M.FACE_EXTRA}), ("Otros", M.OTHER_TYPES)]
        for title, items in groups:
            menu.addSection(title)
            for k, label in items.items():
                menu.addAction(label, lambda k=k: fn(k))
        return menu

    def _mask(self) -> dict | None:
        ms = self._masks()
        return ms[self.mask_i] if self.cur and self.mask_i is not None and self.mask_i < len(ms) else None

    def _comp(self) -> dict | None:
        """La zona elegida de la máscara: la principal (la propia máscara) o una de las que suman o restan."""
        m = self._mask()
        if m is None:
            return None
        parts = m.get("parts") or []
        return parts[self.comp_i - 1] if 0 < self.comp_i <= len(parts) else m

    def _mask_changed(self, select_comp=None):
        """Tras cambiar la estructura de una máscara: refresca las listas, vuelve a revelar y guarda."""
        self._refresh_masks(select=self.mask_i, comp=self.comp_i if select_comp is None else select_comp)
        self.request(draft=False)
        self._save_timer.start(400)

    def _refresh_comps(self, select=0):
        m = self._mask()
        self.comp_list.blockSignals(True)
        self.comp_list.clear()
        if m is not None:
            sign = {"add": "+", "sub": "−", "inter": "∩"}
            self.comp_list.addItem(QListWidgetItem(f"Principal: {m['name']}"
                                                   + ("  (invertida)" if m.get("invert") else "")))
            for c in m.get("parts") or []:
                mode = c.get("mode", "add")
                it = QListWidgetItem(f"{sign.get(mode, '+')} {M.COMBINE.get(mode, 'Sumar')}: {c.get('name', c['type'])}"
                                     + ("  (invertida)" if c.get("invert") else ""))
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if c.get("enabled", True) else Qt.Unchecked)
                self.comp_list.addItem(it)
        n = self.comp_list.count()
        if n:
            self.comp_list.setCurrentRow(max(0, min(select, n - 1)))
        self.comp_list.blockSignals(False)
        self._select_comp(self.comp_list.currentRow())

    def _select_comp(self, i):
        m = self._mask()
        if m is None:
            return
        self.comp_i = max(0, i)
        c = self._comp()
        main = c is m
        self.c_mode.setEnabled(not main)
        self.b_cdel.setEnabled(not main)
        if not main:
            self.c_mode.setCurrentIndex(max(0, self.c_mode.findData(c.get("mode", "add"))))
        self._show_comp_controls()

    def add_part(self, kind, mode):
        m = self._mask()
        if m is None:
            return
        self._push_history(f"{m['name']}: {M.COMBINE[mode].lower()} zona")
        m.setdefault("parts", []).append(M.new_part(kind, mode))
        if kind in M.AI_TYPES or kind in M.FACE_PARTS or kind in M.FACE_EXTRA:
            self.status.setText("Zona con IA: la primera vez se descarga el modelo (16 MB)…")
        self.b_mshow.setChecked(True)
        self._mask_changed(select_comp=len(m["parts"]))

    def _comp_mode(self, _=None):
        m, c = self._mask(), self._comp()
        if m is None or c is m:
            return
        self._push_history(f"{m['name']}: combinar")
        c["mode"] = self.c_mode.currentData()
        self._mask_changed()

    def _invert_comp(self):
        m, c = self._mask(), self._comp()
        if c is None:
            return
        self._push_history(f"{m['name']}: invertir zona")
        c["invert"] = not c.get("invert")
        self._mask_changed()

    def _duplicate_comp(self):
        m, c = self._mask(), self._comp()
        if c is None:
            return
        self._push_history(f"{m['name']}: duplicar zona")
        if c is m:  # la principal se duplica como una zona que suma
            nc = {k: copy.deepcopy(m.get(k)) for k in ("name", "type", "params", "invert")}
            nc.update(mode="add", enabled=True)
        else:
            nc = copy.deepcopy(c)
        m.setdefault("parts", []).insert(self.comp_i, nc)
        self._mask_changed(select_comp=self.comp_i + 1)

    def _delete_comp(self):
        m, c = self._mask(), self._comp()
        if c is None or c is m:
            return
        self._push_history(f"{m['name']}: quitar zona")
        del m["parts"][self.comp_i - 1]
        self._mask_changed(select_comp=self.comp_i - 1)

    def _comp_checked(self, item):
        m = self._mask()
        r = self.comp_list.row(item)
        if m is None or r < 1:
            return
        self._push_history(f"{m['name']}: activar zona")
        m["parts"][r - 1]["enabled"] = item.checkState() == Qt.Checked
        self._mask_changed(select_comp=r)

    def _duplicate_mask(self):
        m = self._mask()
        if m is None:
            return
        self._push_history("Duplicar máscara")
        nm = copy.deepcopy(m)
        nm["name"] = m["name"] + " (copia)"
        self._masks().insert(self.mask_i + 1, nm)
        self.mask_i += 1
        self._mask_changed(select_comp=0)

    def _refresh_masks(self, select=None, comp=0):
        self._pending_comp = comp
        self.mask_list.blockSignals(True)
        self.mask_list.clear()
        for m in self._masks():
            on = M.adj_active(m.get("adj", {}))
            nz = len(m.get("parts") or [])
            it = QListWidgetItem(("● " if on else "○ ") + m["name"] + (f"  (+{nz} zonas)" if nz else "")
                                 + ("  (invertida)" if m.get("invert_all") else "")
                                 + ("" if m.get("enabled", True) else "  · desactivada"))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if m.get("enabled", True) else Qt.Unchecked)
            self.mask_list.addItem(it)
        self.mask_list.blockSignals(False)
        n = len(self._masks())
        if select is not None and n:
            row = min(select, n - 1)
            if self.mask_list.currentRow() == row:
                self._select_mask(row)
            else:
                self.mask_list.setCurrentRow(row)
        elif n == 0:
            self._select_mask(-1)
        if hasattr(self, "splash_cb"):
            self._sync_splash_ui()

    def add_mask(self, kind):
        if not self.cur:
            return
        self._push_history()
        self._masks().append(M.new_mask(kind))
        self._refresh_masks(select=len(self._masks()) - 1)
        if kind in M.AI_TYPES or kind in M.FACE_PARTS or kind in M.FACE_EXTRA:
            self.status.setText("Máscara con IA: la primera vez se descarga el modelo (16 MB)…")
        self.b_mshow.setChecked(True)
        self.request(draft=False)
        self._save_timer.start(400)

    def _select_mask(self, i):
        self.mask_i = i if i is not None and i >= 0 else None
        m = self._mask()
        self.mask_box.setVisible(m is not None)
        self.comp_box.setVisible(m is not None)
        for b in (self.b_minv, self.b_mdup, self.b_mdel):
            b.setEnabled(m is not None)
        self.b_mon.setEnabled(m is not None)
        self.b_mon.setChecked(bool(m and m.get("enabled", True)))
        comp, self._pending_comp = self._pending_comp or 0, 0
        if not m:
            self.mask_hint.setText("Añade una máscara para ajustar solo una zona (caras, fondo, cielo…).")
            return
        self._refresh_comps(comp)  # rellena los controles de la zona elegida

    def _show_comp_controls(self):
        m, c = self._mask(), self._comp()
        if m is None or c is None:
            return
        t, p = c["type"], c.setdefault("params", {})
        hints = {"radial": "Arrastra sobre la foto: el punto inicial es el centro.",
                 "linear": "Arrastra sobre la foto: de donde el efecto es completo a donde desaparece.",
                 "brush": "Pinta sobre la foto. Botón derecho: borrar.",
                 "luma": "Elige el rango de luminosidad.", "color": "Elige el tono y su amplitud.",
                 "point": "Pincha en la foto sobre lo que quieres ajustar (cielo, vestido, césped…): coge lo "
                          "que está cerca y tiene un color parecido. Alcance: hasta dónde llega; Parecido: "
                          "cuánto se tiene que parecer el color."}
        how = {"add": "se suma a", "sub": "se resta de", "inter": "se interseca con"}
        self.mask_hint.setText(hints.get(t, "Zona detectada automáticamente con IA.")
                               + ("" if c is m else f"  ·  Esta zona {how.get(c.get('mode', 'add'), 'se suma a')} "
                                                    "la máscara."))
        vis = {"feather": t in ("radial", "brush", "luma", "linear"), "brush": t == "brush", "lo": t == "luma",
               "hi": t == "luma", "hue": t == "color", "range": t == "color", "size": t == "point",
               "sim": t == "point"}
        for k, r in self.mrows.items():
            r.setVisible(vis.get(k, True))
            if k == "amount":
                r.set_value(m.get("amount", 100))
            elif k == "brush":
                r.set_value(p.get("_size", 6))
            elif k == "feather" and t == "linear":
                r.set_value(round(self._linear_width(p) * 100))
            elif k in p:
                r.set_value(p[k])
            else:
                r.set_value(m["adj"].get(k, M.NEUTRAL_ADJ.get(k, 0)))
        if self.mask_show:
            self.request(draft=False)

    def _mask_value(self, key, value, final):
        m, c = self._mask(), self._comp()
        if m is None or c is None:
            return
        p = c.setdefault("params", {})
        k = key[2:]
        if final:
            self._push_history(f"{m['name']}: {self.mrows[k].lab.text()}")
        if k == "amount":
            m["amount"] = value
        elif k == "brush":
            p["_size"] = value
            return
        elif k == "feather" and c.get("type") == "linear":
            self._set_linear_width(p, value / 100)
            self.canvas.update()
        elif k in p:
            p[k] = value
        else:
            m["adj"][k] = value
            if self.mask_show:  # al ajustar, se quita el magenta para ver el resultado (como Lightroom)
                self.b_mshow.blockSignals(True)
                self.b_mshow.setChecked(False)
                self.b_mshow.blockSignals(False)
                self.mask_show = False
        if final:
            self._refresh_masks(select=self.mask_i, comp=self.comp_i)
        self.request(draft=not final)
        self._save_timer.start(600)

    def _toggle_mask_view(self, on):
        if on and self.crop_mode:
            self.b_crop.setChecked(False)
        self.mask_show = on
        self.request(draft=False)

    def _set_mask_enabled(self, i, on):
        if not self.cur or i is None or i >= len(self._masks()):
            return
        self._push_history("Activar máscara" if on else "Desactivar máscara")
        self._masks()[i]["enabled"] = bool(on)
        self._refresh_masks(select=i)
        self.request(draft=False)
        self._save_timer.start(400)

    def _toggle_mask_on(self):
        if self.mask_i is not None:
            self._set_mask_enabled(self.mask_i, self.b_mon.isChecked())

    def _mask_checked(self, item):
        self._set_mask_enabled(self.mask_list.row(item), item.checkState() == Qt.Checked)

    # ---------------------------------------------------------- recorte
    def _build_crop(self):
        sec = Section("Recorte", open_=True)
        row = QHBoxLayout()
        self.b_crop = _ibtn("crop", "Marco sobre la foto entera (R). Intro: aplicar · Esc: cancelar", True,
                            "Recortar")
        self.b_crop.toggled.connect(self.toggle_crop)
        b_reset = _ibtn("undo", "Sin recorte: foto entera (o el mayor marco con la proporción elegida)")
        b_reset.clicked.connect(self._crop_reset)
        row.addWidget(self.b_crop, 1)
        row.addWidget(b_reset)
        sec.lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Proporción"))
        self.ratio_cb = QComboBox()
        self.ratio_cb.addItems(CV.RATIOS)
        self.ratio_cb.activated.connect(self._ratio_changed)
        self.b_flip = _ibtn("sync", "Cambiar entre vertical y horizontal", True)
        self.b_flip.clicked.connect(self._ratio_changed)
        row.addWidget(self.ratio_cb, 1)
        row.addWidget(self.b_flip)
        sec.lay.addLayout(row)
        self.crop_angle = SliderRow("crop_angle", "Enderezar", -45, 45, 0.1, 0)
        self.crop_angle.changed.connect(self._crop_angle_slider)
        sec.lay.addWidget(self.crop_angle)
        row = QHBoxLayout()
        self.b_level = _btn("  Nivel", "ghost", "Traza una línea sobre el horizonte o una vertical y la foto se pone "
                                                "recta (también con Ctrl + arrastrar sobre la foto)")
        self.b_level.setIcon(I.icon("sliders", 16))
        self.b_level.setCheckable(True)
        self.b_level.toggled.connect(self._level_mode)
        b_auto = _btn("  Auto", "ghost", "Enderezar solo: busca las verticales de la foto")
        b_auto.setIcon(I.icon("auto", 16))
        b_auto.clicked.connect(self._auto_straighten)
        b_zero = _btn("0°", "ghost", "Quitar el giro")
        b_zero.clicked.connect(lambda: self._crop_angle(0.0, "end", history=True))
        row.addWidget(self.b_level, 1)
        row.addWidget(b_auto, 1)
        row.addWidget(b_zero)
        sec.lay.addLayout(row)
        hint = QLabel("Arrastra el marco para moverlo, y las esquinas o los lados para cambiar el tamaño. "
                      "Arrastra fuera del marco para girar la foto; Ctrl + arrastrar (o «Nivel») traza el horizonte.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        sec.lay.addWidget(hint)
        return sec

    # ---------------------------------------------------------- enderezar (parte del recorte)
    def _cur_angle(self) -> float:
        return float(self.cur.settings.get("angle", 0) or 0) if self.cur else 0.0

    def _crop_angle(self, a, phase, history=False):
        """Ángulo nuevo desde el marco (girar fuera de él, nivel), el regulador, Auto o 0°."""
        if not self.cur:
            return
        if phase == "start":
            self._push_history("Enderezar")
            return
        a = round(max(-45.0, min(45.0, float(a))), 2)
        if history:
            self._push_history("Enderezar")
        if self.crop_mode:
            self.canvas.crop.target = a
            self.canvas.update()
        self.cur.settings["angle"] = a
        self._sync_angle_rows(a)
        self._refresh_history()
        self.request(draft=False)
        self._save_timer.start(400)

    def _sync_angle_rows(self, a):
        for r in (self.rows.get("angle"), getattr(self, "crop_angle", None)):
            if r is not None:
                r.blockSignals(True)
                r.set_value(a)
                r.blockSignals(False)

    def _crop_angle_slider(self, _key, value, final):
        if not self.cur:
            return
        if self.crop_mode:  # vista previa al momento mientras se arrastra
            self.canvas.crop.target = float(value)
            self.canvas.update()
        if final:
            self._crop_angle(value, "end", history=True)
        else:
            self.cur.settings["angle"] = float(value)
            r = self.rows.get("angle")
            if r is not None:
                r.blockSignals(True)
                r.set_value(value)
                r.blockSignals(False)
            if not self.crop_mode:
                self.request(draft=True)

    def _level_mode(self, on):
        if on and not self.crop_mode:
            self.b_crop.setChecked(True)
        self.canvas.crop.level_mode = bool(on) and self.crop_mode
        self.status.setText("Nivel: traza una línea sobre el horizonte o sobre una vertical" if on else
                            ("Recorte: arrastra el marco · fuera del marco gira · Intro aplica · Esc cancela"
                             if self.crop_mode else ""))
        self.canvas.update()

    def _auto_straighten(self):
        if not self.cur or self.cur.path not in self._proxy:
            return
        a = SAC.vertical_tilt(self._proxy[self.cur.path][0])
        if self.crop_mode:
            self.canvas.crop.target = a
        self._crop_angle(a, "end", history=True)
        self.status.setText(f"Enderezado automático: {-a:+.1f}°" if abs(a) > 0.05 else
                            "No hay verticales claras: la foto se queda como está.")

    def _view_size(self):
        fw, fh = E.full_size(self.cur.path) if self.cur else (3, 2)
        return SE.geo_size(fw or 3, fh or 2, self.cur.settings if self.cur else {})

    def _ratio(self):
        size = self._view_size()
        v = CV.ratio_value(self.ratio_cb.currentText(), self.b_flip.isChecked(), size)
        return None if v is None else v * size[1] / size[0]

    def toggle_crop(self, on):
        self.b_crop_bar.setChecked(on)
        if not self.cur:
            if on:
                self.b_crop.setChecked(False)
            return
        if on == self.crop_mode:
            return
        self.crop_mode = on
        for sc in self._crop_keys:
            sc.setEnabled(on)
        if on:
            if self.canvas.cmp.mode != "off":
                self.set_compare("off")
            if self.mask_show:
                self.b_mshow.setChecked(False)
            self._crop_undo = copy.deepcopy(self.cur.settings.get("crop", [0.0, 0.0, 1.0, 1.0]))
            name, flip = CV.guess_ratio(self._crop_undo, self._view_size())
            if self._crop_undo == [0.0, 0.0, 1.0, 1.0]:
                name, flip = "Original", False
            self.ratio_cb.setCurrentText(name)
            self.b_flip.setChecked(flip)
            self.canvas.zoom.pct = None
            self.canvas.crop.start(self._crop_undo, angle=self._cur_angle())
            self.canvas.crop.rn = self._ratio()
            self.canvas.crop.on_angle = self._crop_angle
            self._sync_angle_rows(self._cur_angle())
            self.pages.setCurrentIndex(4)
            self._tab_btns[4].setChecked(True)
            self.status.setText("Recorte: arrastra el marco · fuera del marco gira · Ctrl+arrastrar: nivel · "
                                "Intro aplica · Esc cancela")
        else:
            self.b_level.setChecked(False)
            self.canvas.crop.stop()
            self.status.setText("")
        self.request(draft=False)

    def _on_crop(self, phase):
        if not self.cur or self.canvas.crop.rect is None:
            return
        if phase == "start":
            self._push_history("Recorte")
            return
        self.cur.settings["crop"] = [round(float(v), 4) for v in self.canvas.crop.rect]
        self.cur.settings["crop_ratio"] = self.ratio_cb.currentText()
        self._refresh_history()
        self._save_timer.start(400)

    def _ratio_changed(self, *_):
        if not self.cur:
            return
        if not self.crop_mode:
            self.b_crop.setChecked(True)
        self._push_history("Recorte")
        self.canvas.crop.set_ratio(self._ratio())
        self._on_crop("end")

    def _crop_reset(self):
        if not self.cur:
            return
        if not self.crop_mode:
            self.b_crop.setChecked(True)
        self._push_history("Recorte")
        self.canvas.crop.reset()
        self._on_crop("end")

    def _crop_key(self, accept: bool):
        if not self.crop_mode or not self.cur:
            return
        if not accept and self._crop_undo is not None:
            self.cur.settings["crop"] = self._crop_undo
            self._save_timer.start(300)
        self.b_crop.setChecked(False)

    def _invert_mask(self):
        if self.cur and self.mask_i is not None:
            self._push_history()
            m = self._masks()[self.mask_i]
            m["invert_all"] = not m.get("invert_all")
            self._mask_changed()

    def _delete_mask(self):
        if self.cur and self.mask_i is not None:
            self._push_history()
            del self._masks()[self.mask_i]
            self._refresh_masks(select=max(0, self.mask_i - 1))
            self.request(draft=False)
            self._save_timer.start(400)

    # ---------------------------------------------------------- guías de las máscaras sobre la foto
    def _gz_frame(self):
        """(rect de la foto en pantalla, recorte de la vista): para pasar de 0..1 de la foto entera a píxeles."""
        return self.canvas.img_rect, (self._view_crop or [0.0, 0.0, 1.0, 1.0])

    def _gz_px(self, x, y):
        r, c = self._gz_frame()
        return (r.x() + (x - c[0]) / max(c[2] - c[0], 1e-6) * r.width(),
                r.y() + (y - c[1]) / max(c[3] - c[1], 1e-6) * r.height())

    def _gz_full(self, px, py):
        r, c = self._gz_frame()
        return (c[0] + (px - r.x()) / max(r.width(), 1e-6) * (c[2] - c[0]),
                c[1] + (py - r.y()) / max(r.height(), 1e-6) * (c[3] - c[1]))

    def _gz_scale(self):
        """Píxeles de pantalla por unidad (0..1) de la foto entera, en x y en y."""
        r, c = self._gz_frame()
        return r.width() / max(c[2] - c[0], 1e-6), r.height() / max(c[3] - c[1], 1e-6)

    def _linear_width(self, p) -> float:
        """Difuminado de la lineal: distancia entre su línea de efecto pleno y la de nada, sobre el lado largo."""
        sx, sy = self._gz_scale()
        if sx <= 0 or sy <= 0:
            sx = sy = 1.0
        d = math.hypot((p["x1"] - p["x0"]) * sx, (p["y1"] - p["y0"]) * sy)
        return min(1.0, d / max(sx, sy))

    def _set_linear_width(self, p, w):
        sx, sy = self._gz_scale()
        if sx <= 0 or sy <= 0:
            sx = sy = 1.0
        mx, my = (p["x0"] + p["x1"]) / 2, (p["y0"] + p["y1"]) / 2
        dx, dy = (p["x1"] - p["x0"]) * sx, (p["y1"] - p["y0"]) * sy
        L = math.hypot(dx, dy) or 1.0
        half = max(0.005, w) * max(sx, sy) / 2
        ux, uy = dx / L * half / sx, dy / L * half / sy
        p.update(x0=round(mx - ux, 4), y0=round(my - uy, 4), x1=round(mx + ux, 4), y1=round(my + uy, 4))

    def _gz_comp(self):
        c = self._comp()
        if c is None or self.crop_mode or c.get("type") not in ("radial", "linear", "point"):
            return None
        return c

    def _gz_hit(self, px, py):
        """Qué parte de la guía hay bajo el ratón: move, p0, p1, rotate, rx, ry, edge, size; o None."""
        c = self._gz_comp()
        if c is None:
            return None
        t, p, tol = c["type"], c["params"], 9
        if t == "linear":
            ax, ay = self._gz_px(p["x0"], p["y0"])
            bx, by = self._gz_px(p["x1"], p["y1"])
            mx, my = (ax + bx) / 2, (ay + by) / 2
            if math.hypot(px - mx, py - my) <= tol + 3:
                return "move"
            dx, dy = bx - ax, by - ay
            L = math.hypot(dx, dy) or 1.0
            ux, uy = dx / L, dy / L
            for name, qx, qy in (("p0", ax, ay), ("p1", bx, by), ("rotate", mx, my)):
                if abs((px - qx) * ux + (py - qy) * uy) <= tol:
                    return name
            return None
        if t == "radial":
            cx, cy = self._gz_px(p["cx"], p["cy"])
            sx, sy = self._gz_scale()
            rx, ry = max(p["rx"] * sx, 1), max(p["ry"] * sy, 1)
            if math.hypot(px - cx, py - cy) <= tol + 3:
                return "move"
            for name, hx, hy in (("rx", cx + rx, cy), ("rx", cx - rx, cy), ("ry", cx, cy + ry), ("ry", cx, cy - ry)):
                if math.hypot(px - hx, py - hy) <= tol + 2:
                    return name
            d = math.hypot((px - cx) / rx, (py - cy) / ry)
            if abs(d - 1) * min(rx, ry) <= tol:
                return "edge"
            return "move" if d < 1 else None
        if t == "point":
            cx, cy = self._gz_px(p["cx"], p["cy"])
            sx, sy = self._gz_scale()
            rad = p.get("size", 25) / 100 * max(sx, sy)
            dist = math.hypot(px - cx, py - cy)
            if dist <= tol + 4:
                return "move"
            if abs(dist - rad) <= tol:
                return "size"
        return None

    def _gizmo_cursor(self, x, y):
        if self._picking:
            return Qt.CrossCursor
        r = self.canvas.img_rect
        h = self._gz_hit(r.x() + x * r.width(), r.y() + y * r.height())
        return {"move": Qt.SizeAllCursor, "rotate": Qt.PointingHandCursor, "p0": Qt.SizeVerCursor,
                "p1": Qt.SizeVerCursor, "rx": Qt.SizeHorCursor, "ry": Qt.SizeVerCursor, "edge": Qt.SizeFDiagCursor,
                "size": Qt.SizeFDiagCursor}.get(h) if h else (Qt.CrossCursor if self._gz_comp() else None)

    def _paint_gizmo(self, p, r):
        """Las guías de la zona elegida, como en Lightroom: líneas de la lineal, elipse de la radial, punto."""
        c = self._gz_comp()
        if c is None:
            return
        t, prm = c["type"], c["params"]
        p.setRenderHint(QPainter.Antialiasing)
        white, shadow = QColor(255, 255, 255, 235), QColor(0, 0, 0, 150)

        def line(x0, y0, x1, y1, dash=False, w=1.5):
            for col, ww in ((shadow, w + 2), (white, w)):
                pen = QPen(col, ww)
                if dash:
                    pen.setStyle(Qt.DashLine)
                p.setPen(pen)
                p.drawLine(QPointF(x0, y0), QPointF(x1, y1))

        def pin(x, y, rad=6):
            p.setPen(QPen(shadow, 3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(x, y), rad, rad)
            p.setPen(QPen(white, 1.5))
            p.setBrush(QColor(self.film.property("mcTone") or T.ACCENT))
            p.drawEllipse(QPointF(x, y), rad, rad)
            p.setBrush(Qt.NoBrush)

        if t == "linear":
            ax, ay = self._gz_px(prm["x0"], prm["y0"])
            bx, by = self._gz_px(prm["x1"], prm["y1"])
            dx, dy = bx - ax, by - ay
            L = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / L, dx / L
            ext = math.hypot(r.width(), r.height()) * 2
            for (qx, qy), dash in (((ax, ay), False), (((ax + bx) / 2, (ay + by) / 2), True), ((bx, by), False)):
                line(qx - nx * ext, qy - ny * ext, qx + nx * ext, qy + ny * ext, dash)
            pin((ax + bx) / 2, (ay + by) / 2)
        elif t == "radial":
            cx, cy = self._gz_px(prm["cx"], prm["cy"])
            sx, sy = self._gz_scale()
            rx, ry = prm["rx"] * sx, prm["ry"] * sy
            f = max(0.02, prm.get("feather", 50) / 100)
            for (ex, ey), dash in (((rx, ry), False), ((rx * (1 - f), ry * (1 - f)), True)):
                for col, ww in ((shadow, 3.5), (white, 1.5)):
                    pen = QPen(col, ww)
                    if dash:
                        pen.setStyle(Qt.DashLine)
                    p.setPen(pen)
                    p.drawEllipse(QPointF(cx, cy), ex, ey)
            for hx, hy in ((cx + rx, cy), (cx - rx, cy), (cx, cy + ry), (cx, cy - ry)):
                p.setPen(QPen(shadow, 3))
                p.setBrush(white)
                p.drawRect(QRectF(hx - 4, hy - 4, 8, 8))
            pin(cx, cy)
        elif t == "point":
            cx, cy = self._gz_px(prm["cx"], prm["cy"])
            sx, sy = self._gz_scale()
            rad = prm.get("size", 25) / 100 * max(sx, sy)
            for col, ww in ((shadow, 3.5), (white, 1.5)):
                pen = QPen(col, ww)
                pen.setStyle(Qt.DashLine)
                p.setPen(pen)
                p.drawEllipse(QPointF(cx, cy), rad, rad)
            pin(cx, cy, 7)

    def _gz_drag(self, mode, x, y, px, py):
        """Arrastre de una parte de la guía (x, y: 0..1 de la foto entera; px, py: píxeles de pantalla)."""
        c = self._comp()
        p, st = c["params"], self._gz_start
        if mode == "move":
            fx, fy = st["at"]
            ddx, ddy = x - fx, y - fy
            for kx, ky in (("x0", "y0"), ("x1", "y1"), ("cx", "cy")):
                if kx in st["p"]:
                    p[kx] = round(st["p"][kx] + ddx, 4)
                    p[ky] = round(st["p"][ky] + ddy, 4)
        elif mode in ("p0", "p1", "rotate"):
            q = st["p"]
            ax, ay = self._gz_px(q["x0"], q["y0"])
            bx, by = self._gz_px(q["x1"], q["y1"])
            mx, my = (ax + bx) / 2, (ay + by) / 2
            dx, dy = bx - ax, by - ay
            L = math.hypot(dx, dy) or 1.0
            ux, uy = dx / L, dy / L
            if mode == "rotate":  # la línea central pasa por el ratón: gira alrededor del centro
                vx, vy = px - mx, py - my
                if math.hypot(vx, vy) < 4:
                    return
                nux, nuy = -vy, vx
                nl = math.hypot(nux, nuy)
                nux, nuy = nux / nl, nuy / nl
                if nux * ux + nuy * uy < 0:
                    nux, nuy = -nux, -nuy
                ax, ay, bx, by = mx - nux * L / 2, my - nuy * L / 2, mx + nux * L / 2, my + nuy * L / 2
            else:  # mover una de las líneas exteriores a lo largo del eje: más o menos difuminado
                s_ = (px - mx) * ux + (py - my) * uy
                if mode == "p0":
                    s_ = min(s_, -2)
                    ax, ay = mx + ux * s_, my + uy * s_
                else:
                    s_ = max(s_, 2)
                    bx, by = mx + ux * s_, my + uy * s_
            p["x0"], p["y0"] = (round(v, 4) for v in self._gz_full(ax, ay))
            p["x1"], p["y1"] = (round(v, 4) for v in self._gz_full(bx, by))
        elif mode in ("rx", "ry", "edge"):
            cx, cy = self._gz_px(p["cx"], p["cy"])
            sx, sy = self._gz_scale()
            if mode == "rx":
                p["rx"] = round(max(0.01, abs(px - cx) / sx), 4)
            elif mode == "ry":
                p["ry"] = round(max(0.01, abs(py - cy) / sy), 4)
            else:
                q = st["p"]
                d0 = math.hypot(*(a - b for a, b in zip(self._gz_px(*st["at"]), (cx, cy)))) or 1.0
                k = max(0.05, math.hypot(px - cx, py - cy) / d0)
                p["rx"], p["ry"] = round(max(0.01, q["rx"] * k), 4), round(max(0.01, q["ry"] * k), 4)
        elif mode == "size":
            cx, cy = self._gz_px(p["cx"], p["cy"])
            sx, sy = self._gz_scale()
            p["size"] = int(min(100, max(1, round(math.hypot(px - cx, py - cy) / max(sx, sy) * 100))))
            if "size" in self.mrows:
                self.mrows["size"].set_value(p["size"])
        self.canvas.update()

    def _canvas_mouse(self, ev, x, y, right):
        """Dibujo de máscaras sobre la foto (las coordenadas son de la foto completa mientras se ve la máscara).
        Sobre las guías (líneas de la lineal, elipse de la radial, círculo del punto) se arrastran; fuera,
        se dibuja una nueva."""
        if self._picking:
            if ev == "press" and not right:
                vc = self._view_crop
                if vc:
                    x, y = vc[0] + x * (vc[2] - vc[0]), vc[1] + y * (vc[3] - vc[1])
                self._pick_color(x, y, bool(QApplication.keyboardModifiers() & Qt.ShiftModifier))
            return
        c = self._comp()
        if c is None:
            return
        t, p = c["type"], c.setdefault("params", {})
        if t not in ("radial", "linear", "brush", "point"):
            return
        r = self.canvas.img_rect
        spx, spy = r.x() + x * r.width(), r.y() + y * r.height()  # píxeles de pantalla
        vc = self._view_crop
        if vc:  # la vista está recortada: coordenadas de la foto entera
            x, y = vc[0] + x * (vc[2] - vc[0]), vc[1] + y * (vc[3] - vc[1])
        if ev == "press":
            self._push_history()
            self._drag = (x, y)
            hit = None if right else self._gz_hit(spx, spy)
            self._gz_mode = hit
            self._gz_start = {"at": (x, y), "p": copy.deepcopy(p)}
            if not self.mask_show and not hit:
                self.b_mshow.setChecked(True)
        if self._drag is None:
            return
        x0, y0 = self._drag
        if getattr(self, "_gz_mode", None):
            if ev != "press":
                self._gz_drag(self._gz_mode, x, y, spx, spy)
        elif t == "point":
            p.update(cx=round(x, 4), cy=round(y, 4))
        elif t == "radial":
            p.update(cx=x0, cy=y0, rx=max(0.02, abs(x - x0)), ry=max(0.02, abs(y - y0)))
        elif t == "linear":
            if ev == "press":
                return
            p.update(x0=x0, y0=y0, x1=x, y1=y)
        elif t == "brush":
            size = p.get("_size", 6) / 200.0
            p.setdefault("strokes", []).append([round(x, 4), round(y, 4), size, -1 if right else 1])
        if ev == "release":
            self._drag = None
            mode, self._gz_mode = getattr(self, "_gz_mode", None), None
            if t == "linear" and not mode and math.hypot(x - x0, y - y0) < 0.005:
                p.update(self._gz_start["p"] if self._gz_start else {})  # un clic suelto no deja la lineal en nada
            if t == "linear" and "feather" in self.mrows:
                self.mrows["feather"].set_value(round(self._linear_width(p) * 100))
            self.canvas.update()
            self.request(draft=False)
            self._save_timer.start(400)
        else:
            self.canvas.update()
            self.request(draft=True)

    # ---------------------------------------------------------- carpeta y miniaturas
    def open_folder(self, folder: str):
        if not os.path.isdir(folder):
            return
        if os.path.normcase(os.path.normpath(folder)) == os.path.normcase(os.path.normpath(self.folder or "~")):
            return self._rescan()
        self._save_cur()
        self.folder = folder
        self._gone = False
        files = E.list_photos(folder)
        self.film.clear()  # antes de cambiar la lista: al vaciarse, la tira avisa con filas de la carpeta anterior
        self.items = [self._item(p.path, n, p.name) for p in files for n in [0, *SE.list_copies(folder, p.path)]]
        self._pm_cache.clear()
        self._fill_film()
        self._count()
        self.title.setText(os.path.basename(folder))
        self.cur = None
        self.canvas.set(msg="Elige una foto")
        self._spawn(self._thumb_loop, list(self.items))
        import camera_look
        self._spawn(camera_look.learn_folder, folder)       # una cámara nueva: aprende su aspecto con estas fotos
        if self.items:
            self.film.setCurrentRow(0)

    def _item(self, path: str, n: int = 0, name: str = "") -> Item:
        """Una foto (o copia virtual) de la tira con lo que tiene guardado."""
        it = Item(path, n, name)
        it.settings = SE.load(self.folder, path, n)
        it.disk = copy.deepcopy(it.settings)
        it.fresh = it.settings is not None and not n and SE.only_marks(self.folder, path)
        return it

    def _count(self):
        n = len({it.path for it in self.items})
        self.lib_info.setText(f"{os.path.basename(self.folder)} · {n} foto" + ("" if n == 1 else "s"))

    def _rescan(self):
        """La misma carpeta otra vez: entran las fotos nuevas y salen las que ya no están (descartadas en Events)."""
        now = {os.path.normcase(p.path): p for p in E.list_photos(self.folder)}
        have = {os.path.normcase(it.path) for it in self.items}
        gone = [it for it in self.items if os.path.normcase(it.path) not in now and not os.path.isfile(it.path)]
        new = [p for k, p in now.items() if k not in have]
        if not gone and not new:
            return
        self._save_cur()
        cur = None if self.cur in gone else self.cur
        added = [self._item(p.path, n, p.name) for p in new for n in [0, *SE.list_copies(self.folder, p.path)]]
        self.set_survey(False)
        self.cur = None
        self.film.clear()
        self.items = sorted([it for it in self.items if it not in gone] + added,
                            key=lambda it: (os.path.basename(it.path), it.copy))
        self._fill_film()
        self._count()
        self.apply_filter()
        self._spawn(self._thumb_loop, added)
        if cur is None:
            self.canvas.set(msg="Elige una foto")
        if self.items:
            self.film.setCurrentRow(self.items.index(cur) if cur else 0)

    def _fill_film(self):
        self.film.clear()
        for i, it in enumerate(self.items):
            li = QListWidgetItem()
            li.setData(ROLE, i)
            li.setSizeHint(QSize(126, 96))
            self.film.addItem(li)

    # ---------------------------------------------------------- copias virtuales (S6)
    def new_virtual_copy(self):
        """Otra edición de la foto actual que empieza con sus ajustes de ahora (Ctrl+'), como en Lightroom."""
        it = self.cur
        if not it or not self.folder or not self._save_cur():
            return
        s = SE.copy_settings(it.settings or SE.new_settings())
        s.pop("_events_override", None)
        if (n := self._try(lambda: SE.new_copy(self.folder, it.path, s))) is None:
            return
        base = next((x.name for x in self.items if x.path == it.path and not x.copy), "")
        new = self._item(it.path, n, base)
        new.thumb = it.thumb
        last = max(i for i, x in enumerate(self.items) if x.path == it.path)
        self.items.insert(last + 1, new)
        self._fill_film()
        self.apply_filter()
        self.film.setCurrentRow(last + 1)
        HL.note("studio", "Copia virtual")   # su rama en el historial de la foto, desde donde está ahora
        self.status.setText(f"Copia virtual creada: {new.name}. La foto no se duplica.")

    def delete_virtual_copy(self, it=None):
        it = it or self.cur
        if not it or not it.copy:
            return
        if QMessageBox.question(self, "Quitar copia virtual",
                                f"¿Quitar «{it.name}»? Se pierden su edición y sus instantáneas; la foto no se toca."
                                ) != QMessageBox.Yes:
            return
        self._save_timer.stop()
        SE.delete_copy(self.folder, it.path, it.copy)
        idx = self.items.index(it)
        self.cur = None
        del self.items[idx]
        self._fill_film()
        self.apply_filter()
        self.film.setCurrentRow(max(0, idx - 1))

    def _film_menu(self, pos):
        li = self.film.itemAt(pos)
        if li is None:
            return
        it = self.items[li.data(ROLE)]
        if it is not self.cur:
            self.film.setCurrentItem(li)
        m = QMenu(self)
        m.addAction("Crear copia virtual\tCtrl+'", self.new_virtual_copy)
        if it.copy:
            m.addAction("Quitar esta copia virtual", lambda: self.delete_virtual_copy(it))
        if E.is_raw(it.path) and it.settings is not None:
            a = m.addAction("Como la cámara", self.toggle_camera)
            a.setCheckable(True)
            a.setChecked(bool(it.settings.get("cam_look")))
        if len(self.film.selectedItems()) > 1:
            m.addSeparator()
            m.addAction("Combinar en HDR…", lambda: self.merge_photos("hdr"))
            m.addAction("Combinar en panorama…", lambda: self.merge_photos("pano"))
            m.addAction("Encuesta: verlas a la vez\tN", lambda: self.set_survey(True))
        m.exec(self.film.viewport().mapToGlobal(pos))

    def toggle_camera(self):
        """Pasa la foto del revelado de antes al de la cámara, o al revés; lo demás de la edición se queda."""
        it = self.cur
        if not it or not it.settings:
            return
        if it.settings.get("cam_look"):
            look, ev = None, round(float(E.estimate_ev(self._proxy[it.path][0])[0]), 2) if it.path in self._proxy else 0.0
        else:
            import camera_look
            look, ev = camera_look.look_for(it.path, "-"), 0.0
            if not look:
                self.status.setText("Aún no se sabe cómo revela esta cámara, o falta su perfil de color.")
                return
        self._push_history("Como la cámara")
        it.settings.update(cam_look=look, exposure=ev)
        self._load_controls()
        self._save_cur()
        if self._has_proxy(it.path, SE.source(it.settings)):
            self.request(draft=False)
        else:
            self._spawn(self._load_proxy, it.path, SE.source(it.settings))

    # ---------------------------------------------------------- combinar fotos (S8)
    def merge_photos(self, kind: str, opts: dict | None = None, ask: bool = True):
        """HDR o panorama con las fotos elegidas en la tira (`studio_merge`): un TIFF de 16 bits nuevo."""
        import studio_merge
        return studio_merge.merge(self, kind, opts, ask)

    def add_photo(self, path: str, after: str | None = None):
        """Añade a la tira una foto nueva de la carpeta (un HDR o un panorama recién hecho), detrás de `after` (la
        primera de las que la forman) o al final, y la elige."""
        if not self.folder or not os.path.isfile(path):
            return
        it = self._item(path)
        idx = max((i + 1 for i, x in enumerate(self.items) if after and x.path == after), default=len(self.items))
        self.items.insert(idx, it)
        self._fill_film()
        self.apply_filter()
        self.film.setCurrentRow(idx)
        self._spawn(self._thumb_loop, [it])

    # ---------------------------------------------------------- instantáneas (S6)
    def _refresh_snapshots(self):
        if not hasattr(self, "snap_list"):
            return
        self.snap_list.clear()
        if not self.cur or not self.folder:
            return
        for sn in reversed(SE.load_snapshots(self.folder, self.cur.path, self.cur.copy)):
            li = QListWidgetItem(sn.get("name", ""))
            li.setData(ROLE, sn.get("name", ""))
            li.setToolTip(f"Guardada el {sn.get('date', '').replace('T', ' a las ')}. Clic para volver a ella.")
            self.snap_list.addItem(li)

    def take_snapshot(self):
        if not self.cur or not self.folder:
            return
        it = self.cur
        names = {x.get("name") for x in SE.load_snapshots(self.folder, it.path, it.copy)}
        n = 1
        while f"Instantánea {n}" in names:
            n += 1
        name, ok = QInputDialog.getText(self, "Instantánea", "Nombre:", text=f"Instantánea {n}")
        if not ok or not name.strip():
            return
        name = name.strip()
        if name in names and QMessageBox.question(
                self, "Instantánea", f"Ya hay una «{name}». ¿Sustituirla por los ajustes de ahora?") != QMessageBox.Yes:
            return
        if self._try(lambda: SE.add_snapshot(self.folder, it.path, name, it.settings, it.copy)) is None:
            return
        self._refresh_snapshots()
        self._hist_snapshot("mark", name)
        self.status.setText(f"Instantánea «{name}» guardada.")

    SNAP_TAG = "studio-snapshot"

    def _hist_snapshot(self, op: str, name: str, new: str = "") -> None:
        """Las instantáneas son hitos del historial de la foto (D-101): guardarla o actualizarla pone el hito en la
        acción de ahora, renombrarla lo renombra y borrarla lo quita. Sin historial instalado, nada."""
        try:
            from history import live as HL
            if op == "mark":
                HL.mark("studio", name, self.SNAP_TAG)
            elif op == "rename":
                HL.rename_mark("studio", name, new, self.SNAP_TAG)
            else:
                HL.unmark("studio", name, self.SNAP_TAG)
        except Exception:  # noqa: BLE001 - el historial nunca impide trabajar
            pass

    def apply_snapshot(self, li):
        it = self.cur
        if not it or li is None:
            return
        sn = next((x for x in SE.load_snapshots(self.folder, it.path, it.copy) if x.get("name") == li.data(ROLE)),
                  None)
        if sn is None:
            return
        self._push_history(f"Instantánea «{sn['name']}»")
        it.settings = SE.apply_snapshot(it.settings, sn)
        self._load_controls()
        self.request(draft=False)
        self._save_timer.start(300)

    def _snap_menu(self, pos):
        li = self.snap_list.itemAt(pos)
        it = self.cur
        if li is None or not it:
            return
        name = li.data(ROLE)
        snaps = SE.load_snapshots(self.folder, it.path, it.copy)

        def store(new):
            self._try(lambda: SE.save_snapshots(self.folder, it.path, new, it.copy))
            self._refresh_snapshots()

        def rename():
            new, ok = QInputDialog.getText(self, "Renombrar instantánea", "Nombre:", text=name)
            new = new.strip()
            if ok and new and new != name and all(x.get("name") != new for x in snaps):
                store([dict(x, name=new) if x.get("name") == name else x for x in snaps])
                self._hist_snapshot("rename", name, new)

        def update():
            store([dict(x, settings=SE.copy_settings(it.settings)) if x.get("name") == name else x for x in snaps])
            self._hist_snapshot("mark", name)

        def remove():
            store([x for x in snaps if x.get("name") != name])
            self._hist_snapshot("unmark", name)

        m = QMenu(self)
        m.addAction("Volver a ella", lambda: self.apply_snapshot(li))
        m.addAction("Actualizar con los ajustes de ahora", update)
        m.addAction("Renombrar…", rename)
        m.addAction("Borrar", remove)
        m.exec(self.snap_list.viewport().mapToGlobal(pos))

    def _thumb_loop(self, items):
        for i, it in enumerate(items):
            if self._halt.is_set() or it not in self.items:
                return
            it.thumb = quick_thumb(it.path)
            if i % 8 == 0 or i == len(items) - 1:
                self.thumbs_ready.emit(i)

    def thumb_pm(self, it: Item):
        if not it.thumb:
            return None
        pm = self._pm_cache.get(it.path)
        if pm is None:
            pm = QPixmap()
            pm.loadFromData(QByteArray(it.thumb))
            pm = pm.scaled(200, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._pm_cache[it.path] = pm
            if len(self._pm_cache) > 800:
                self._pm_cache.popitem(last=False)
        return pm

    def apply_filter(self):
        f = self.filter.currentIndex()
        for row in range(self.film.count()):
            it = self.items[self.film.item(row).data(ROLE)]
            s = it.settings or SE.DEFAULTS
            show = [True, s.get("flag") == 1, s.get("flag") != -1, s.get("rating", 0) >= 3,
                    bool(it.settings) and not it.fresh and it.settings != SE.DEFAULTS][f]
            self.film.item(row).setHidden(not show)

    # ---------------------------------------------------------- selección y proxy
    def select(self, row):
        if row < 0 or row >= self.film.count():
            return
        if self.crop_mode:
            self.b_crop.setChecked(False)
        self._save_cur()
        idx = self.film.item(row).data(ROLE)
        if idx is None or idx >= len(self.items):
            return
        if self.cur is not self.items[idx]:
            SE.drop_kept()                   # lo revelado entero para ampliar la de antes
            self._first_n = self._req + 1    # lo que llegue tarde de la de antes no se enseña con el nombre de esta
        self.cur = self.items[idx]
        it = self.cur
        if it.settings is not None or os.path.isfile(SE.settings_file(self.folder, it.path, it.copy)):
            self._sync_disk(it)              # lo que otro módulo haya guardado de esta foto entretanto
            if it.settings is None:
                QTimer.singleShot(0, lambda n=it.name: self.status.setText(
                    f"El archivo con los ajustes de «{n}» está dañado: se aparta sin borrarlo y se empieza de nuevo."))
        if it.settings is None or it.fresh:
            it.settings = keep_marks(self._initial_settings(it), it.settings or SE.DEFAULTS)
            it.fresh = False
            it.needs_auto_ev = self.events_lookup(it.path) is None  # sin análisis de Events: exposición del proxy
        self.title.setText(it.name)
        self._load_controls()
        self._show_exif(it)
        wide = SE.source(it.settings)
        if self._has_proxy(it.path, wide):
            self._auto_ev(it)
            self.request(draft=False)
        else:
            self.canvas.set(msg="Cargando…")
            self._spawn(self._load_proxy, it.path, wide)

    def _show_exif(self, it: Item):
        ph = E.Photo(path=it.path)
        try:
            E.read_meta(ph)
        except Exception:
            pass
        m, said = ph.meta, E.shot_info(ph)
        bits = [said[k] for k in ("iso", "velocidad", "apertura", "focal") if k in said]
        self.exif.setText("   ".join(bits))
        cam = " ".join(str(m.get(k, "")).strip() for k in ("model",) if m.get(k))
        self.nav_info.setText(f"{it.name}  {('· ' + cam) if cam else ''}")

    def _initial_settings(self, it: Item) -> dict:
        ph = self.events_lookup(it.path)
        known = ph is not None and ph.thumb
        s = SE.auto_settings(ph) if known else SE.new_settings()
        if not known:
            import camera_look
            s["cam_look"] = camera_look.look_for(it.path)
            if s["cam_look"]:
                s.update(SAC.CAM_START)
        s["ws"] = CP.work_space()  # espacio de trabajo de Ajustes › Color (S7); las ya editadas guardan el suyo
        return s

    def _dev(self, path: str, full: np.ndarray | None = None) -> dict:
        """Cómo revelar esta foto: lado largo del original y si ya viene revelada (JPEG…). Con `full` (la foto a
        resolución completa, para una zona ampliada) los planos se miden en la foto entera, no en la zona."""
        kw = {"native": self._native.get(path) or None, "display": SE.is_display(path)}
        if full is not None:
            kw["ppl"] = kw["native"] = max(full.shape[:2])
        return kw

    def _has_proxy(self, path: str, kind: int) -> bool:
        """¿Está ya la imagen de la que parte ese revelado (`SE.source`)?"""
        got = self._proxy.get(path)
        return got is not None and (not kind or (got[2] or {}).get(kind) is not None)

    def _load_proxy(self, path, wide: int = 0):
        """Proxy de la foto como siempre (sRGB recortado, `E.load_linear`) y, si `wide`, también el que no recorta
        (S7: solo para las fotos con un espacio de trabajo amplio; se carga al elegirlas o al cambiar a uno)."""
        try:
            if path not in self._proxy:
                lin = E.load_linear(path, half=True)
                f = FULL_PX / max(lin.shape[:2])
                if f < 1:
                    lin = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                self._native[path] = SE.native_long(path, max(lin.shape[:2]))
                before = SE.render(lin, SE.new_settings(), crop=False, **self._dev(path))
                self._proxy[path] = (lin.astype(np.float32), before, None)
                for old in list(self._proxy)[:-6]:
                    if self.cur is None or old != self.cur.path:     # la que se está viendo no se suelta
                        self._proxy.pop(old, None)
            if wide:
                self._wide_proxy(path, wide)
            self.proxy_ready.emit(path)
        except Exception as e:
            self.proxy_ready.emit("ERROR:" + path + "|" + open_error(path, e))

    def _wide_proxy(self, path: str, kind: int = 1) -> np.ndarray:
        """El proxy sin recortar (`clip=False`) o, con `kind` 2, la escena de la cámara; al tamaño del de siempre y junto a él."""
        lin, before, more = self._proxy[path]
        wide = (more or {}).get(kind)
        if wide is None:
            wide = E.load_linear(path, half=True, **({"scene": True} if kind == 2 else {"clip": False}))
            f = FULL_PX / max(wide.shape[:2])
            if f < 1:  # igual que el de siempre (y que la exportación reducida)
                wide = cv2.resize(wide, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            wide = wide.astype(np.float32)
            if path in self._proxy:
                self._proxy[path] = (lin, before, {**(self._proxy[path][2] or {}), kind: wide})
        return wide

    def _proxy_lin(self, path: str, s: dict | None = None) -> np.ndarray:
        """El proxy para revelar con `s`: sin recortar si su espacio de trabajo es amplio (S7)."""
        k = SE.source(s)
        return self._wide_proxy(path, k) if k else self._proxy[path][0]

    def _on_proxy(self, path):
        if path.startswith("ERROR:"):
            path, msg = path[6:].split("|", 1)
            if self.cur and self.cur.path == path:       # si ya se mira otra, no se tapa con este aviso
                self.canvas.pm = self.canvas.before = None        # la de antes no se queda puesta como si fuera esta
                self.hist.h = None
                self.hist.update()
                self.st_histo.feed() if hasattr(self, "st_histo") else None
                self.canvas.set(msg=msg)
            return
        if self.cur and self.cur.path == path:
            self._auto_ev(self.cur)
            self.canvas.before = None
            self.request(draft=False)

    def _auto_ev(self, it: Item):
        """Primera vez que se abre: exposición automática (un RAW de discoteca sale 3–5 pasos oscuro)."""
        if it.needs_auto_ev and not it.settings.get("cam_look") and it.settings.get("exposure", 0) == 0:
            ev, _, _ = E.estimate_ev(self._proxy[it.path][0])
            it.settings["exposure"] = round(float(ev), 2)
            self.rows["exposure"].set_value(it.settings["exposure"])
        it.needs_auto_ev = False

    # ---------------------------------------------------------- render en segundo plano
    def request(self, draft: bool):
        if not self.cur or self.cur.path not in self._proxy:
            return
        self._req += 1
        self._req_angle = (self._req, self._cur_angle())
        s = copy.deepcopy(self.cur.settings)
        if self._splash_view and s.get("splash"):
            s["_splash_view"] = True
        self._jobs.put((self._req, self.cur.path, s, draft,
                        self.mask_i if self.mask_show else None, self.canvas.cmp.active, self.crop_mode))
        if draft:
            self._full_timer.start(260)

    def _render_loop(self):
        while True:
            job = self._jobs.get()
            while not self._jobs.empty():  # solo cuenta la última petición
                job = self._jobs.get()
            if job is None or self._halt.is_set():
                return
            n, path, s, draft, show = job[:5]
            want_before = len(job) > 5 and job[5]
            cropped = show is None and not (len(job) > 6 and job[6])
            if path not in self._proxy:
                self._load_proxy(path, SE.source(s))     # se soltó entretanto: se vuelve a leer y se pide otra vez
                continue
            t = time.time()
            try:
                lin = self._proxy_lin(path, s)
                if draft:
                    f = DRAFT_PX / max(lin.shape[:2])
                    lin = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else lin
                    s = dict(s, nr_luma=0)  # la limpieza de grano solo en la vista definitiva
                img = SE.render(lin, s, seed=SE.seed_of(path), key=path, show_mask=show,
                                crop=cropped, ai=not draft and show is None, **self._dev(path))
            except Exception as e:
                self.rendered.emit(n, None, textos.claro(e), draft)
                continue
            proof = self._proof
            if proof and show is None:
                img = self._proofed(img, proof)
            before = None
            if want_before:
                geo = {k: s.get(k, SE.DEFAULTS.get(k, 0)) for k in ("angle", "persp_focal") + SE.GEO_KEYS}
                key = (path, lin.shape, SE.source(s), tuple(s.get("crop", (0, 0, 1, 1))), tuple(geo.values()), cropped)
                before = self._before_cache.get(key)
                if before is None:
                    try:
                        neutral = SE.new_settings(crop=s.get("crop", [0.0, 0.0, 1.0, 1.0]), cam_look=s.get("cam_look"), **geo)
                        before = SE.render(lin, neutral, crop=cropped, **self._dev(path))
                        self._before_cache.clear()
                        self._before_cache[key] = before
                    except Exception:
                        before = None
            if before is not None and proof and show is None:
                before = self._proofed(before, proof)
            vc = list(s.get("crop", [0.0, 0.0, 1.0, 1.0])) if cropped else None
            self.rendered.emit(n, img, (time.time() - t, before, vc if vc != [0.0, 0.0, 1.0, 1.0] else None), draft)

    def _tile(self, box):
        """Zona visible a resolución completa con los ajustes actuales (zoom > vista previa)."""
        it = self.cur
        if not it:
            return None
        s = copy.deepcopy(it.settings)
        if self._full is None or self._full[0] != it.path or self._full[2] != SE.source(s):
            self._full = (it.path, SE.load_for(it.path, s, half=False, rebuild_highlights=True), SE.source(s))
        lin = self._lens_full(it.path, self._full[1], s)  # la lente se corrige en la foto entera (S4)
        c = (self._view_crop or [0.0, 0.0, 1.0, 1.0])
        box_rot = (c[0] + box[0] * (c[2] - c[0]), c[1] + box[1] * (c[3] - c[1]),
                   c[0] + box[2] * (c[2] - c[0]), c[1] + box[3] * (c[3] - c[1]))
        out = SE.zone(lin, s, box_rot, it.path, seed=SE.seed_of(it.path), lens_done=True)
        return self._proofed(out, self._proof) if out is not None and self._proof else out

    # ---------------------------------------------------------- prueba de color (S7)
    def _proofed(self, img, proof):
        import softproof as SPF
        try:
            return SPF.view(img, proof)
        except Exception:  # perfil que ya no está o dañado: la vista normal
            return img

    def _build_proof_button(self, hb):
        import settings_link as SL
        self.b_proof = _ibtn("monitor", SL.tr("Prueba de color: ver la foto como saldrá impresa con el perfil de tu "
                                               "impresora, papel o imprenta. Solo cambia lo que ves, no la foto ni "
                                               "lo que exportas. Clic derecho: perfil y opciones"), True)
        self.b_proof.setText(" " + SL.tr("Prueba"))
        self.b_proof.clicked.connect(self._proof_clicked)
        self.b_proof.setContextMenuPolicy(Qt.CustomContextMenu)
        self.b_proof.customContextMenuRequested.connect(lambda _pos: self._proof_menu())
        hb.addWidget(self.b_proof)

    def _proof_prefs(self) -> dict:
        return CP.proof()

    def _save_proof_prefs(self, p: dict):
        CP.set_proof(p)

    def _proof_clicked(self, on: bool):
        """Clic: enciende o apaga la prueba con el último perfil; sin perfil elegido, abre el menú para elegirlo."""
        p = self._proof_prefs()
        if on and not (p["icc"] and os.path.isfile(p["icc"])):
            self.set_proof(None)
            return self._proof_menu()
        self.set_proof(p if on else None)

    def _proof_menu(self):
        import settings_link as SL
        import softproof as SPF
        p = self._proof_prefs()
        m = QMenu(self)
        head = m.addAction(SL.tr("Perfil de la impresora, papel o imprenta"))
        head.setEnabled(False)
        profiles = SPF.list_profiles()
        for pr in profiles:
            a = m.addAction(f"{pr['name']}  ·  {pr['space']}")
            a.setCheckable(True)
            a.setChecked(os.path.normcase(pr["path"]) == os.path.normcase(p["icc"] or ""))
            a.triggered.connect(lambda _=False, path=pr["path"]: self._proof_set(icc=path))
        if not profiles:
            m.addAction(SL.tr("No hay perfiles instalados")).setEnabled(False)
        m.addAction(SL.tr("Añadir un perfil ICC…"), self._proof_add)
        m.addSeparator()
        sub = m.addMenu(SL.tr("Intención"))
        for k, name in SPF.INTENT_NAMES.items():
            a = sub.addAction(SL.tr(name))
            a.setCheckable(True)
            a.setChecked(p["intent"] == k)
            a.triggered.connect(lambda _=False, k=k: self._proof_set(intent=k))
        for key, text in (("bpc", "Compensar el punto negro"), ("paper", "Simular el papel y la tinta"),
                          ("gamut", "Avisar de lo que no se puede imprimir (azul)")):
            a = m.addAction(SL.tr(text))
            a.setCheckable(True)
            a.setChecked(bool(p[key]))
            a.triggered.connect(lambda on, key=key: self._proof_set(**{key: bool(on)}))
        if self._proof:
            m.addSeparator()
            m.addAction(SL.tr("Quitar la prueba"), lambda: self.set_proof(None))
        if self.cur and self.cur.settings:
            m.addSeparator()
            ws = SE.CS.valid(self.cur.settings.get("ws"))
            sub = m.addMenu(SL.tr("Espacio de trabajo de esta foto") + f": {SE.CS.name(ws)}")
            for k, name in CP.working_choices():
                a = sub.addAction(SL.tr(name))
                a.setCheckable(True)
                a.setChecked(k == ws)
                a.triggered.connect(lambda _=False, k=k: self.set_work_space(k))
        m.addAction(SL.tr("Color en Ajustes ›"), lambda: SL.open_settings("color", "work_space"))
        m.exec(MP.at(self, self.b_proof, m))

    def set_work_space(self, e: str):
        """Espacio de trabajo de la foto actual (S7), con deshacer. Con uno amplio, lo que la cámara ve fuera de
        sRGB llega hasta el espacio de salida."""
        it = self.cur
        e = SE.CS.valid(e)
        if not it or not it.settings or SE.CS.valid(it.settings.get("ws")) == e:
            return
        self._push_history("Espacio de trabajo")
        it.settings["ws"] = e
        self._save_cur()
        if it.path in self._proxy and not self._has_proxy(it.path, SE.source(it.settings)):
            self._spawn(self._load_proxy, it.path, SE.source(it.settings))
        else:
            self.request(draft=False)

    def _proof_set(self, **kw):
        p = dict(self._proof_prefs(), **kw)
        self._save_proof_prefs(p)
        self.set_proof(p if p["icc"] else None)

    def _proof_add(self):
        import shutil

        import color_cmyk as CC
        import softproof as SPF
        path, _ = QFileDialog.getOpenFileName(self, "Perfil ICC", "", "Perfiles ICC (*.icc *.icm)")
        if not path:
            return
        info = CC.icc_info(path)
        if not info["ok"] or not SPF.usable(path):
            QMessageBox.warning(self, "Prueba de color", "Ese archivo no es un perfil de salida que se pueda usar.")
            return
        os.makedirs(SPF.user_dir(), exist_ok=True)
        dst = os.path.join(SPF.user_dir(), os.path.basename(path))
        if not os.path.exists(dst):
            shutil.copy2(path, dst)
        self._proof_set(icc=dst)

    def set_proof(self, proof: dict | None):
        """Enciende la prueba de color con `proof` ({icc, intent, bpc, paper, gamut}) o la apaga con None."""
        self._proof = dict(proof) if proof and proof.get("icc") else None
        if hasattr(self, "b_proof"):
            self.b_proof.blockSignals(True)
            self.b_proof.setChecked(self._proof is not None)
            self.b_proof.blockSignals(False)
            if self._proof:
                import color_cmyk as CC
                self.b_proof.setToolTip("Prueba de color: " + CC.icc_info(self._proof["icc"])["name"])
        self._before_cache.clear()
        if hasattr(self.canvas, "zoom"):
            self.canvas.zoom.reset(key=None)
        self.request(draft=False)

    def _on_rendered(self, n, img, info, draft):
        if n < self._first_n or draft and n < self._req:  # llegó tarde: ya hay una petición más nueva en camino
            return
        if img is None:
            return self.canvas.set(msg=f"Error al revelar: {info}")
        pm = _pixmap(img)
        if isinstance(info, tuple) and len(info) > 2:
            self._view_crop = info[2]
        if not draft and self.cur:
            fw, fh = E.full_size(self.cur.path)
            c = self._view_crop or [0.0, 0.0, 1.0, 1.0]
            self.canvas.zoom.reset(key=(self.cur.path, n), full_size=(int(fw * (c[2] - c[0])) or fw, fh))
            self.canvas.zoom.schedule()
        before = info[1] if isinstance(info, tuple) else None
        if before is not None:
            self.canvas.before = _pixmap(before)
        ra = getattr(self, "_req_angle", None)
        if self.canvas.crop.active and ra and n == ra[0]:
            self.canvas.crop.angle = ra[1]  # la imagen nueva ya viene girada
            if self.canvas.crop._rot is None:
                self.canvas.crop.target = self._cur_angle()
        self.canvas.set(pm=pm, msg="" if not draft else "vista rápida")
        self.hist.set(img)
        if not draft:
            self._shown_n = n
            if n == self._req:
                HL.fill_thumb("studio")   # la miniatura de la acción, ya con lo que se ve
        if hasattr(self, "curve_ed") and self.curve_ed.isVisible():
            self.curve_ed.hist = np.histogram(img[::4, ::4].mean(-1), 64, (0, 1))[0]
            self.curve_ed.area.update()
        self.nav.setPixmap(pm.scaled(self.nav.width() - 4, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    # ---------------------------------------------------------- blanco y negro
    def set_bw_mode(self, on: bool):
        """Botón «B/N» (V): la foto pasa a blanco y negro y se abre lo necesario para retocarla en B/N."""
        if not self.cur:
            self.b_bw_bar.setChecked(False)
            return
        self.bw_cb.setChecked(bool(on))  # guarda el ajuste (historial incluido) y sincroniza la interfaz
        if on:
            self.pages.setCurrentIndex(1)
            self._tab_btns[1].setChecked(True)
            self._bw_sec.head.setChecked(True)
            self._hsl_sec.head.setChecked(True)
            self._hsl_tabs.setCurrentIndex(2)
            self.status.setText("Blanco y negro: elige el estilo, retoca luz y contraste en Luz, y aclara u "
                                "oscurece cada color en «Mezcla B/N».")

    def _bw_toggled(self, on: bool):
        if on and self.cur and self.cur.settings.get("splash"):  # B/N entero: fuera el color selectivo
            self.cur.settings["splash"] = False
            self._sync_splash_ui()
        self._set("bw", on, True)
        self._sync_bw_ui(on)

    # ---------------------------------------------------------- color selectivo
    def _build_splash(self):
        sec = Section("Color selectivo", open_=False)
        self._splash_sec = sec
        intro = QLabel("Lo que elijas se queda en color y el resto pasa a blanco y negro (con el estilo de B/N de "
                       "arriba). Pincha el color en la foto o usa los botones; también vale una máscara.")
        intro.setWordWrap(True)
        intro.setObjectName("meta")
        sec.lay.addWidget(intro)
        row = QHBoxLayout()
        self.splash_cb = QCheckBox("Activar (C)")
        self.splash_cb.toggled.connect(self.set_splash)
        self.b_splash_pick = _btn("  Cuentagotas", "ghost",
                                  "Pincha en la foto el color que quieres conservar (p. ej. el jersey). "
                                  "Con Mayús pulsada, añade otro color más.")
        self.b_splash_pick.setIcon(I.icon("dropper", 16))
        self.b_splash_pick.setCheckable(True)
        self.b_splash_pick.toggled.connect(self._arm_picker)
        self.b_splash_view = _ibtn("eye", "Ver la selección: lo que pasa a B/N se tapa en magenta y lo que se queda "
                                          "en color se ve limpio", True)
        self.b_splash_view.toggled.connect(self._toggle_splash_view)
        row.addWidget(self.splash_cb)
        row.addStretch(1)
        row.addWidget(self.b_splash_pick)
        row.addWidget(self.b_splash_view)
        sec.lay.addLayout(row)
        sw = QHBoxLayout()
        sw.setSpacing(3)
        self._swatches = []
        for _b, label, hsv in SE.HSL_BANDS:
            b = QToolButton()
            b.setCheckable(True)
            b.setToolTip(f"Conservar el {label.lower()}")
            b.setFixedSize(30, 22)
            b.setCursor(Qt.PointingHandCursor)
            c = QColor.fromHsv(int(hsv) % 360, 215, 235)
            b.setStyleSheet(f"QToolButton {{ background: {c.name()}; border: 2px solid transparent; border-radius: 4px; }}"
                            f"QToolButton:checked {{ border: 2px solid {T.TEXT_STRONG}; }}"
                            f"QToolButton:hover {{ border: 2px solid {T.MUTED}; }}")
            b.clicked.connect(lambda on, hv=SE.band_hue(hsv): self._toggle_band(hv, on))
            self._swatches.append((b, SE.band_hue(hsv)))
            sw.addWidget(b)
        sw.addStretch(1)
        sec.lay.addLayout(sw)
        row = QHBoxLayout()
        self.splash_lbl = QLabel("")
        self.splash_lbl.setTextFormat(Qt.RichText)
        self.splash_lbl.setWordWrap(True)
        self.splash_lbl.setObjectName("meta")   # con el texto entero en una línea, cortaba el panel
        self.b_splash_clear = _btn("Quitar colores", "flat", "Vaciar la lista de colores elegidos")
        self.b_splash_clear.clicked.connect(lambda: self._set_hues([], "Color selectivo: quitar colores"))
        row.addWidget(self.splash_lbl, 1)
        row.addWidget(self.b_splash_clear)
        sec.lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Se queda"))
        self.splash_mode = QComboBox()
        for k, v in SE.SPLASH_MODES.items():
            self.splash_mode.addItem(v, k)
        self.splash_mode.activated.connect(
            lambda _: (self._set("splash_mode", self.splash_mode.currentData(), True), self._sync_splash_ui()))
        row.addWidget(self.splash_mode, 1)
        sec.lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Máscara"))
        self.splash_mask = QComboBox()
        for cb in (self.splash_mode, self.splash_mask):      # el panel manda en el ancho, no el texto más largo
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
        self.splash_mask.setToolTip("La máscara de la pestaña Máscaras que marca lo que se queda en color "
                                    "(persona, pincel, radial…)")
        self.splash_mask.activated.connect(lambda i: self._set("splash_mask", int(i), True))
        self.b_splash_mask = _btn("  Nueva", "ghost", "Crear una máscara para el color selectivo y dibujarla")
        self.b_splash_mask.setIcon(I.icon("plus", 16))
        self.b_splash_mask.setMenu(self._type_menu(self.b_splash_mask, self._splash_new_mask))
        row.addWidget(self.splash_mask, 1)
        row.addWidget(self.b_splash_mask)
        sec.lay.addLayout(row)
        for c in SE.SPLASH_CTRLS:
            r = SliderRow(*c)
            r.changed.connect(self._set)
            self.rows[c[0]] = r
            sec.lay.addWidget(r)
        self.splash_skin = QCheckBox("Proteger la piel")       # corto: con la frase entera el panel salía cortado por la derecha
        self.splash_skin.setToolTip("Las caras pasan a B/N aunque elijas rojo o naranja")
        self.splash_skin.toggled.connect(lambda on: self._set("splash_skin", bool(on), True))
        sec.lay.addWidget(self.splash_skin)
        return sec

    def _build_ai(self):
        """«Mejorar con IA»: enfocar y limpiar (Real-ESRGAN), caras (GFPGAN) y aclarar. Se ve en la vista definitiva
        (unos segundos) y en el zoom al 100 %, y se aplica al exportar."""
        sec = Section("Mejorar con IA", open_=False)
        intro = QLabel("Para fotos algo blandas, con ruido o caras poco nítidas. La IA reconstruye el detalle que "
                       "falta (pestañas, iris, texturas): compara antes y después. Tarda unos segundos en la vista "
                       "y ≈1 min por foto al exportar.")
        intro.setWordWrap(True)
        intro.setObjectName("meta")
        sec.lay.addWidget(intro)
        self.ai_cb = QCheckBox("Mejorar con IA")
        self.ai_cb.toggled.connect(self._ai_toggled)
        sec.lay.addWidget(self.ai_cb)
        row = QHBoxLayout()
        self.ai_checks = {}
        for key, text, tip in (("ai_detail", "Enfocar y limpiar", "Con IA: quita el ruido y las manchas de compresión y redibuja los bordes"),
                               ("ai_faces", "Caras", "Con IA: arregla las caras blandas; inventa pestañas, iris y dientes"),
                               ("ai_light", "Aclarar", "Sube la luz de lo que sigue oscuro (sin IA)")):
            c = QCheckBox(text)
            c.setToolTip(tip)
            c.toggled.connect(lambda on, k=key: self._ai_opt(k, on))
            self.ai_checks[key] = c
            row.addWidget(c)
        sec.lay.addLayout(row)
        for c in SE.AI_CTRLS:
            r = SliderRow(*c)
            r.changed.connect(self._set)
            self.rows[c[0]] = r
            sec.lay.addWidget(r)
        return sec

    def _sync_ai_ui(self):
        if not hasattr(self, "ai_cb"):
            return
        s = self.cur.settings if self.cur else {}
        on = bool(s.get("ai"))
        self.ai_cb.blockSignals(True)
        self.ai_cb.setChecked(on)
        self.ai_cb.blockSignals(False)
        for k, c in self.ai_checks.items():
            c.blockSignals(True)
            c.setChecked(bool(s.get(k, SE.DEFAULTS[k])))
            c.blockSignals(False)
            c.setEnabled(on)
        self.rows["ai_amount"].setEnabled(on)

    def _ai_ready(self, s: dict) -> bool:
        import fx_ui
        return fx_ui.ensure_enhance_models(self, [SE.ai_opts(s)])

    def _ai_toggled(self, on):
        if not self.cur:
            return
        if on and not self._ai_ready(self.cur.settings):
            self._sync_ai_ui()
            return
        self._set("ai", bool(on), True)
        self._sync_ai_ui()

    def _ai_opt(self, key, on):
        if not self.cur:
            return
        if on and key != "ai_light" and not self._ai_ready(dict(self.cur.settings, **{key: True})):
            self._sync_ai_ui()
            return
        self._set(key, bool(on), True)

    def _build_blur(self):
        """Desenfocar fondo (bokeh con discos en las luces) y Velocidad (barrido con estela): el sujeto nítido."""
        sec = Section("Desenfocar fondo y velocidad", open_=False)
        intro = QLabel("El sujeto queda nítido: el fondo se desenfoca como con un objetivo luminoso (más cuanto más "
                       "lejos y más arriba) o se barre como al seguir un coche con la cámara.")
        intro.setWordWrap(True)
        intro.setObjectName("meta")
        sec.lay.addWidget(intro)
        row = QHBoxLayout()
        row.addWidget(QLabel("Sujeto"))
        self.blur_subject = QComboBox()
        for k, v in SE.BLUR_SUBJECTS.items():
            self.blur_subject.addItem(v, k)
        self.blur_subject.activated.connect(
            lambda _: (self._set("blur_subject", self.blur_subject.currentData(), True), self._sync_blur_ui()))
        row.addWidget(self.blur_subject, 1)
        sec.lay.addLayout(row)
        row = QHBoxLayout()
        self.blur_mask = QComboBox()
        self.blur_mask.setToolTip("La máscara de la pestaña Máscaras que marca el sujeto nítido")
        self.blur_mask.activated.connect(lambda i: self._set("blur_mask", int(i), True))
        row.addWidget(self.blur_mask, 1)
        sec.lay.addLayout(row)
        self._blur_mask_row = self.blur_mask
        for c in SE.BOKEH_CTRLS:
            r = SliderRow(*c)
            r.changed.connect(self._set)
            self.rows[c[0]] = r
            sec.lay.addWidget(r)
        for c in SE.SPEED_CTRLS[:1]:
            r = SliderRow(*c)
            r.changed.connect(self._set)
            self.rows[c[0]] = r
            sec.lay.addWidget(r)
        self.speed_auto = QCheckBox("Dirección automática")
        self.speed_auto.setToolTip("Por la forma y la posición del sujeto")
        self.speed_auto.toggled.connect(lambda on: (self._set("speed_auto", bool(on), True), self._sync_blur_ui()))
        sec.lay.addWidget(self.speed_auto)
        for c in SE.SPEED_CTRLS[1:]:
            r = SliderRow(*c)
            r.changed.connect(self._set)
            self.rows[c[0]] = r
            sec.lay.addWidget(r)
        return sec

    def _build_film(self):
        """Grano y película (night_fx): el tipo de grano y sus ajustes (la cantidad es «Grano» en Efectos), dónde
        va, y halation, bloom, aberración cromática y película caducada."""
        import night_fx as NF
        sec = Section("Flash, grano y película", open_=False)
        intro = QLabel("Para la noche y el aspecto analógico: no arreglan la foto, la llevan a la película. "
                       "El flash es una simulación sobre la persona que se detecta. La cantidad de grano es "
                       "«Grano» en Efectos.")
        intro.setWordWrap(True)
        intro.setObjectName("meta")
        sec.lay.addWidget(intro)
        row = QHBoxLayout()
        row.addWidget(QLabel("Flash simulado"))
        self.flash_mode = QComboBox()
        for k, v in NF.FLASH_MODES.items():
            self.flash_mode.addItem(v, k)
        self.flash_mode.activated.connect(
            lambda _: (self._set("flash_mode", self.flash_mode.currentData(), True), self._sync_film_ui()))
        row.addWidget(self.flash_mode, 1)
        sec.lay.addLayout(row)
        for c in NF.FLASH_CTRLS:
            r = SliderRow(*c)
            r.changed.connect(self._set)
            self.rows[c[0]] = r
            sec.lay.addWidget(r)
        row = QHBoxLayout()
        row.addWidget(QLabel("Grano"))
        self.grain_model = QComboBox()
        for k, v in NF.GRAIN_MODELS.items():
            self.grain_model.addItem(v, k)
        self.grain_model.setToolTip("Clásico: el de siempre. Orgánico: grano de película con racimos, color y "
                                    "respuesta en sombras y luces")
        self.grain_model.activated.connect(
            lambda _: (self._set("grain_model", self.grain_model.currentData(), True), self._sync_film_ui()))
        row.addWidget(self.grain_model, 1)
        sec.lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Dónde"))
        self.grain_mask = QComboBox()
        self.grain_mask.setToolTip("Toda la foto o solo lo que marca una máscara de la pestaña Máscaras")
        self.grain_mask.activated.connect(lambda i: self._set("grain_mask", int(i) - 1, True))
        row.addWidget(self.grain_mask, 1)
        sec.lay.addLayout(row)
        for c in NF.GRAIN_CTRLS + NF.FILM_CTRLS:
            r = SliderRow(*c)
            r.changed.connect(self._set)
            self.rows[c[0]] = r
            sec.lay.addWidget(r)
        row = QHBoxLayout()
        row.addWidget(QLabel("Textura"))
        self.film_texture = QComboBox()
        for k, v in NF.TEXTURES.items():
            self.film_texture.addItem(v, k)
        self.film_texture.activated.connect(
            lambda _: (self._set("film_texture", self.film_texture.currentData(), True), self._sync_film_ui()))
        row.addWidget(self.film_texture, 1)
        sec.lay.addLayout(row)
        for c in NF.TEXTURE_CTRLS:
            r = SliderRow(*c)
            r.changed.connect(self._set)
            self.rows[c[0]] = r
            sec.lay.addWidget(r)
        return sec

    def _sync_film_ui(self):
        if not hasattr(self, "grain_model"):
            return
        import night_fx as NF
        s = self.cur.settings if self.cur else {}
        organic = (s.get("grain_model") or "classic") == "organic"
        self.grain_model.setCurrentIndex(max(0, self.grain_model.findData(s.get("grain_model") or "classic")))
        self.grain_mask.blockSignals(True)
        self.grain_mask.clear()
        self.grain_mask.addItem("Toda la foto")
        ms = s.get("masks") or []
        for i, m in enumerate(ms):
            self.grain_mask.addItem(f"{i + 1}. {m.get('name', 'Máscara')}")
        mi = int(s.get("grain_mask", -1) if s.get("grain_mask") is not None else -1)
        self.grain_mask.setCurrentIndex(mi + 1 if 0 <= mi < len(ms) else 0)
        self.grain_mask.blockSignals(False)
        self.grain_mask.setEnabled(bool(ms))
        for c in NF.GRAIN_CTRLS:
            self.rows[c[0]].setEnabled(organic)
        fm = s.get("flash_mode") or "none"
        self.flash_mode.setCurrentIndex(max(0, self.flash_mode.findData(fm)))
        for c in NF.FLASH_CTRLS:
            if c[0] != "hl_recover":            # recuperar luces vale también sin flash simulado
                self.rows[c[0]].setEnabled(fm != "none")
        self.rows["flash_angle"].setEnabled(fm in ("side", "direct", "front", "overflash", "compact", "snapshot"))
        tx = s.get("film_texture") or "none"
        self.film_texture.setCurrentIndex(max(0, self.film_texture.findData(tx)))
        self.rows["film_texture_amount"].setEnabled(tx != "none")

    def _sync_blur_ui(self):
        if not hasattr(self, "blur_subject"):
            return
        s = self.cur.settings if self.cur else {}
        subj = s.get("blur_subject") or "auto"
        self.blur_subject.setCurrentIndex(max(0, self.blur_subject.findData(subj)))
        self.blur_mask.blockSignals(True)
        self.blur_mask.clear()
        ms = s.get("masks") or []
        for i, m in enumerate(ms):
            self.blur_mask.addItem(f"{i + 1}. {m.get('name', 'Máscara')}")
        if not ms:
            self.blur_mask.addItem("(ninguna: crea una en Máscaras)")
        self.blur_mask.setCurrentIndex(min(int(s.get("blur_mask") or 0), max(0, len(ms) - 1)))
        self.blur_mask.blockSignals(False)
        self.blur_mask.setVisible(subj == "mask")
        self.speed_auto.blockSignals(True)
        self.speed_auto.setChecked(bool(s.get("speed_auto", True)))
        self.speed_auto.blockSignals(False)
        self.rows["speed_angle"].setEnabled(not s.get("speed_auto", True))

    def set_splash(self, on: bool):
        """Botón «Color» (C): activa el color selectivo, abre su panel y arma el cuentagotas si no hay color."""
        if not self.cur:
            self._sync_splash_ui()
            return
        on = bool(on)
        if on == bool(self.cur.settings.get("splash")):
            self._sync_splash_ui()
        else:
            if on and self.cur.settings.get("bw"):  # el resto ya se pasa a B/N: el B/N entero sobra
                self.cur.settings["bw"] = False
                self.bw_cb.blockSignals(True)
                self.bw_cb.setChecked(False)
                self.bw_cb.blockSignals(False)
                self._sync_bw_ui(False)
            self._set("splash", on, True)
            self._sync_splash_ui()
        if on:
            self.pages.setCurrentIndex(1)
            self._tab_btns[1].setChecked(True)
            self._splash_sec.head.setChecked(True)
            s = self.cur.settings
            if not s.get("splash_hues") and (s.get("splash_mode") or "color") != "mask":
                self.b_splash_pick.setChecked(True)
            else:
                self.status.setText("Color selectivo: Mayús+clic con el cuentagotas añade otro color; "
                                    "el ojo muestra qué se queda en color.")
        else:
            self.b_splash_pick.setChecked(False)
            self.b_splash_view.setChecked(False)

    def _arm_picker(self, on: bool):
        self._picking = bool(on) and self.cur is not None
        if self._picking:
            self.status.setText("Cuentagotas: pincha en la foto el color que quieres conservar "
                                "(Mayús+clic añade otro).")
        self.canvas.setCursor(Qt.CrossCursor if self._picking else Qt.ArrowCursor)

    def _pick_color(self, x: float, y: float, add: bool):
        """Toma el tono del punto pinchado (en la foto revelada sin el color selectivo) y lo conserva."""
        it = self.cur
        if not it or it.path not in self._proxy:
            return
        lin = self._proxy_lin(it.path, it.settings)
        f = 720 / max(lin.shape[:2])
        small = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else lin
        s = dict(copy.deepcopy(it.settings), splash=False, bw=False, nr_luma=0)
        try:
            img = SE.render(small, s, crop=False, key=it.path, **self._dev(it.path))
        except Exception as e:
            self.status.setText(f"No se pudo leer el color: {textos.claro(e)}")
            return
        h, w = img.shape[:2]
        px, py = int(round(x * (w - 1))), int(round(y * (h - 1)))
        patch = img[max(0, py - 2):py + 3, max(0, px - 2):px + 3].reshape(-1, 3)
        hue, chroma = SE.hue_of(np.median(patch, axis=0))
        if chroma < 0.03:
            self.status.setText("Ese punto casi no tiene color (gris, blanco o negro): pincha en una zona de color.")
            return
        hues = list(it.settings.get("splash_hues") or []) if add else []
        hues = [hh for hh in hues if abs((hh - hue + 180) % 360 - 180) > 4] + [round(hue, 1)]
        if not it.settings.get("splash"):
            it.settings["splash"] = True
        if (it.settings.get("splash_mode") or "color") == "mask":
            it.settings["splash_mode"] = "both"
        self._set_hues(hues, "Color selectivo: elegir color")
        if not add:
            self.b_splash_pick.setChecked(False)
        self.status.setText("Color elegido. Mayús+clic con el cuentagotas añade otro; «Amplitud» abarca tonos "
                            "parecidos y el ojo muestra qué se queda en color.")

    def _set_hues(self, hues: list, label: str):
        if not self.cur:
            return
        self._push_history(label)
        self.cur.settings["splash_hues"] = hues
        if hues and not self.cur.settings.get("splash"):
            self.cur.settings["splash"] = True
        self._sync_splash_ui()
        self.request(draft=False)
        self._save_timer.start(400)

    def _toggle_band(self, hue: float, on: bool):
        if not self.cur:
            return
        hues = [h for h in (self.cur.settings.get("splash_hues") or []) if abs((h - hue + 180) % 360 - 180) > 12]
        if on:
            hues.append(round(hue, 1))
        self._set_hues(hues, "Color selectivo: " + ("añadir" if on else "quitar") + " color")

    def _toggle_splash_view(self, on: bool):
        self._splash_view = bool(on)
        self.request(draft=False)

    def _splash_new_mask(self, kind: str):
        """Máscara nueva para el color selectivo: se crea, se elige aquí y se abre la pestaña para dibujarla."""
        if not self.cur:
            return
        self.add_mask(kind)  # guarda el historial antes de cambiar nada: un Ctrl+Z lo deshace todo
        s = self.cur.settings
        s["splash"] = True
        if (s.get("splash_mode") or "color") == "color":
            s["splash_mode"] = "mask"
        s["splash_mask"] = len(self._masks()) - 1
        self._sync_splash_ui()
        self.pages.setCurrentIndex(3)
        self._tab_btns[3].setChecked(True)
        self.status.setText("Dibuja o ajusta la máscara: lo que marque se quedará en color y el resto en B/N.")
        self.request(draft=False)
        self._save_timer.start(400)

    def _sync_splash_ui(self):
        if not hasattr(self, "splash_cb"):
            return
        s = self.cur.settings if self.cur else {}
        on = bool(s.get("splash"))
        for w, v in ((self.splash_cb, on), (self.b_splash_bar, on), (self.splash_skin, s.get("splash_skin", True))):
            w.blockSignals(True)
            w.setChecked(bool(v))
            w.blockSignals(False)
        hues = [float(h) for h in s.get("splash_hues") or []]
        for b, hv in self._swatches:
            b.blockSignals(True)
            b.setChecked(any(abs((h - hv + 180) % 360 - 180) <= 12 for h in hues))
            b.blockSignals(False)
        if hues:
            dots = " ".join(f'<span style="color: rgb{SE.hue_rgb(h)}; font-size: 15pt;">■</span>' for h in hues)
            self.splash_lbl.setText(f"Se conservan: {dots}")
        else:
            self.splash_lbl.setText("Ningún color elegido todavía")
        self.b_splash_clear.setEnabled(bool(hues))
        mode = s.get("splash_mode") or "color"
        self.splash_mode.setCurrentIndex(max(0, self.splash_mode.findData(mode)))
        self.splash_mask.blockSignals(True)
        self.splash_mask.clear()
        ms = s.get("masks") or []
        for i, m in enumerate(ms):
            self.splash_mask.addItem(f"{i + 1}. {m.get('name', 'Máscara')}")
        if not ms:
            self.splash_mask.addItem("(ninguna: pulsa «Nueva»)")
        self.splash_mask.setCurrentIndex(min(int(s.get("splash_mask") or 0), max(0, len(ms) - 1)))
        self.splash_mask.blockSignals(False)
        self.splash_mask.setEnabled(mode != "color" and bool(ms))
        self.bw_style.setEnabled(bool(s.get("bw")) or on)
        if not on and self._splash_view:
            self.b_splash_view.setChecked(False)

    def _sync_bw_ui(self, on: bool):
        self.bw_style.setEnabled(on or bool(self.cur and self.cur.settings.get("splash")))
        self.b_bw_bar.blockSignals(True)
        self.b_bw_bar.setChecked(on)
        self.b_bw_bar.blockSignals(False)
        self._hsl_sec.title = "Mezcla B/N (luz de cada color)" if on else "Mezcla de color (HSL)"
        self._hsl_sec._label(self._hsl_sec.head.isChecked())
        self._hsl_tabs.setTabText(2, "Mezcla B/N" if on else "Luminancia")

    # ---------------------------------------------------------- ajustes
    def _load_controls(self, refresh_history: bool = True):
        s = self.cur.settings
        if refresh_history:
            self._refresh_history()
            self._refresh_snapshots()
        for k, r in self.rows.items():
            r.set_value(s.get(k, SE.DEFAULTS.get(k, 0)))
        self.bw_cb.blockSignals(True)
        self.bw_cb.setChecked(bool(s.get("bw")))
        self.bw_cb.blockSignals(False)
        self.bw_style.setCurrentText(s.get("bw_style") or "Editorial")
        self._sync_bw_ui(bool(s.get("bw")))
        self._sync_splash_ui()
        self._sync_blur_ui()
        self._sync_film_ui()
        self._sync_ai_ui()
        if hasattr(self, "curve_ed"):
            self.curve_ed.set_settings(s)
        self._geo_note()
        if hasattr(self, "prof_cb"):
            import lens as LN
            had = s.get("lens_prof_data")
            LN.ensure(s, self.cur.path)  # ajustes copiados de otra foto: el perfil a la focal de esta
            if SE.WB.active(s) and (s.get("wb_asshot") or {}).get("for") != os.path.basename(self.cur.path):
                SE.WB.ensure(s, self.cur.path)  # y la temperatura de la toma de esta (preset de Lightroom en K)
                self._save_timer.start(600)
            self._sync_wb_abs()
            self.prof_cb.blockSignals(True)
            self.prof_cb.setChecked(bool(s.get("lens_prof")))
            self.prof_cb.blockSignals(False)
            self._lens_note("" if s.get("lens_prof_data") or not s.get("lens_prof") else "Sin perfil para esta foto.")
            if had is not s.get("lens_prof_data"):
                self._save_timer.start(600)
        if hasattr(self, "ca_cb"):
            self.ca_cb.blockSignals(True)
            self.ca_cb.setChecked(bool(s.get("lens_ca")))
            self.ca_cb.blockSignals(False)
        if hasattr(self, "crop_angle"):
            self._sync_angle_rows(float(s.get("angle", 0) or 0))
        i = self.lut_cb.findData(s.get("lut") or None)
        self.lut_cb.setCurrentIndex(max(0, i))
        self._show_rating()
        self._refresh_masks(select=0 if s.get("masks") else None)

    def _push_history(self, label: str = ""):
        self._last_label = label or self._last_label or "Ajuste"
        it = self.cur
        it.history.append(copy.deepcopy(it.settings))
        it.history = it.history[-100:]
        it.redo.clear()

    def _set(self, key, value, final=True):
        if not self.cur:
            return
        if final:
            r = self.rows.get(key)
            name = r.lab.text() if r else CURVE_NAMES.get(key, key)
            self._push_history(f"{name} {value:+g}" if isinstance(value, (int, float)) and not isinstance(value, bool)
                               else f"{name}")
        self.cur.settings[key] = value
        if key in SE.GEO_KEYS:
            self._geo_changed()
        if key == "angle":
            if self.crop_mode:
                self.canvas.crop.target = float(value)
                self.canvas.update()
            if hasattr(self, "crop_angle"):
                self.crop_angle.blockSignals(True)
                self.crop_angle.set_value(value)
                self.crop_angle.blockSignals(False)
        self.request(draft=not final)
        self._save_timer.start(600)
        self.film.viewport().update()

    # ---------------------------------------------------------- corrección de lente (S4, lens.py)
    def _build_wb_abs(self, sec):
        import settings_link as SL
        row = QHBoxLayout()
        self.wb_abs_note = QLabel("")
        self.wb_abs_note.setObjectName("muted")
        self.wb_abs_note.setWordWrap(True)
        row.addWidget(self.wb_abs_note, 1)
        self.wb_abs_btn = QPushButton(SL.tr("Quitar"))
        self.wb_abs_btn.setToolTip(SL.tr("Vuelve a la luz de la toma; Temperatura y Matiz siguen como estén"))
        self.wb_abs_btn.clicked.connect(self.clear_wb_abs)
        row.addWidget(self.wb_abs_btn)
        self.wb_abs_row = QWidget()
        self.wb_abs_row.setLayout(row)
        self.wb_abs_row.hide()
        sec.lay.addWidget(self.wb_abs_row)

    def _sync_wb_abs(self):
        """Nota bajo Temperatura cuando un preset de Lightroom fijó la luz en kelvin (wb_k)."""
        if not hasattr(self, "wb_abs_row") or not self.cur:
            return
        import settings_link as SL
        st = self.cur.settings or {}
        on = SE.WB.active(st)
        self.wb_abs_row.setVisible(on)
        if on:
            shot = st.get("wb_asshot") or {}
            txt = SL.tr("Luz fijada por un preset de Lightroom: {k} K").format(k=int(st["wb_k"]))
            if st.get("wb_tint"):
                txt += SL.tr(", matiz {t:+g}").format(t=float(st["wb_tint"]))
            if shot.get("k"):
                txt += SL.tr(" (la toma: {k} K)").format(k=int(shot["k"]))
            self.wb_abs_note.setText(txt)
            self.wb_abs_note.setToolTip(shot.get("why", ""))

    def clear_wb_abs(self):
        if not self.cur or not SE.WB.active(self.cur.settings or {}):
            return
        self._push_history("Sin la luz del preset")
        self.cur.settings.update(wb_k=0, wb_tint=0.0, wb_asshot=None)
        self._sync_wb_abs()
        self.request(draft=False)
        self._save_timer.start(300)

    def _build_lens(self, sec):
        self.prof_cb = QCheckBox("Usar el perfil del objetivo")
        self.prof_cb.setToolTip("Perfiles de lente de Adobe que ya tengas instalados (los pone el Adobe DNG "
                                "Converter): distorsión, viñeteo y aberración medidos para tu objetivo")
        self.prof_cb.toggled.connect(self.use_lens_profile)
        sec.lay.addWidget(self.prof_cb)
        self.prof_note = QLabel("")
        self.prof_note.setObjectName("muted")
        self.prof_note.setWordWrap(True)
        self.prof_note.hide()
        sec.lay.addWidget(self.prof_note)
        self.ca_cb = QCheckBox("Quitar la aberración cromática")
        self.ca_cb.setToolTip("Mide en los bordes de la foto cuánto se separan el rojo y el azul del verde y lo corrige")
        self.ca_cb.toggled.connect(self.auto_ca)
        sec.lay.addWidget(self.ca_cb)

    def use_lens_profile(self, on: bool):
        """«Usar el perfil del objetivo»: busca el .lcp del objetivo de la foto y guarda sus datos a esta focal."""
        if not self.cur:
            return
        import lens as LN
        st = self.cur.settings
        self._push_history("Perfil del objetivo" if on else "Sin perfil del objetivo")
        st["lens_prof"] = bool(on)
        st["lens_prof_data"] = None
        why = ""
        if on:
            self.status.setText("Buscando el perfil del objetivo…")
            QApplication.processEvents()
            st["lens_prof_data"], why = LN.profile_for_photo(self.cur.path, LN.default_cache())
        self._lens_note(why)
        self._refresh_history()
        self.status.setText(why or "Sin perfil del objetivo.")
        self.request(draft=False)
        self._save_timer.start(300)

    def _lens_note(self, why: str = ""):
        if not hasattr(self, "prof_note"):
            return
        st = self.cur.settings if self.cur else {}
        data = st.get("lens_prof_data")
        if st.get("lens_prof") and isinstance(data, dict):
            parts = [p for k, p in (("persp", "distorsión"), ("dng_warp", "distorsión"), ("vig", "viñeteo"),
                                     ("dng_vig", "viñeteo"), ("red", "aberración")) if data.get(k)]
            if len(data.get("dng_warp") or []) > 1:
                parts.append("aberración")
            why = f"{data.get('name') or data.get('profile')}: {', '.join(parts)}."
        self.prof_note.setText(why if st.get("lens_prof") else "")
        self.prof_note.setVisible(bool(st.get("lens_prof") and why))

    def auto_ca(self, on: bool):
        """«Quitar la aberración cromática»: la mide en la foto (lens.estimate_ca) y pone Rojo/cian y Azul/amarillo."""
        if not self.cur or self.cur.path not in self._proxy:
            return
        st = self.cur.settings
        if on:
            import lens as LN
            red, blue = LN.estimate_ca(self._proxy[self.cur.path][0])
            why = (f"Aberración cromática: rojo {red:+d}, azul {blue:+d}." if red or blue
                   else "No se ve aberración cromática en los bordes.")
        else:
            red, blue, why = 0, 0, "Aberración cromática sin corregir."
        self._push_history("Quitar la aberración cromática" if on else "Aberración cromática")
        st.update(lens_ca=bool(on), ca_red=red, ca_blue=blue)
        for k, v in (("ca_red", red), ("ca_blue", blue)):
            r = self.rows.get(k)
            if r is not None:
                r.blockSignals(True)
                r.set_value(v)
                r.blockSignals(False)
        self._refresh_history()
        self.status.setText(why)
        self.request(draft=False)
        self._save_timer.start(300)

    def _lens_full(self, path, lin, s):
        """La foto entera con la corrección de lente, para las zonas ampliadas (en caché por ajustes)."""
        import lens as LN
        if not LN.active(s):
            return lin
        import json
        key = (path, json.dumps([s.get(k, LN.DEFAULTS.get(k)) for k in LN.KEYS], sort_keys=True, default=str))
        if getattr(self, "_lens_cache", (None,))[0] != key:
            self._lens_cache = (key, LN.lens_stage(lin, s))
        return self._lens_cache[1]

    # ---------------------------------------------------------- geometría: perspectiva (S3, perspective.py)
    def _build_upright(self, sec):
        row = QHBoxLayout()
        row.setSpacing(4)
        for mode, label, tip in (("level", "Nivel", "Endereza con las líneas verticales de la foto"),
                                 ("vertical", "Verticales", "Verticales paralelas y enderezar (arquitectura)"),
                                 ("full", "Completo", "Verticales y horizontales (fachadas de frente)"),
                                 ("off", "Quitar", "Quita la perspectiva, la distorsión y el desplazamiento")):
            b = _btn(label, "small", tip)
            b.clicked.connect(lambda _=False, m=mode: self.upright(m))
            row.addWidget(b)
        sec.lay.addLayout(row)
        self.geo_note = QLabel("")
        self.geo_note.setObjectName("muted")
        self.geo_note.setWordWrap(True)
        sec.lay.addWidget(self.geo_note)

    def _geo_changed(self):
        """Al tocar la perspectiva por primera vez se guarda la focal de la toma (la cámara virtual la usa)."""
        st = self.cur.settings
        if SE.geo_active(st) and not st.get("persp_focal"):
            import perspective as PSP
            f = PSP.exif_focal35(self.cur.path)
            if f:
                st["persp_focal"] = f
        self._geo_note()

    def _geo_note(self):
        if not hasattr(self, "geo_note"):
            return
        txt = ""
        if self.cur and SE.geo_active(self.cur.settings):
            import perspective as PSP
            fw, fh = E.full_size(self.cur.path)
            rep = PSP.proportion_report(fw or 3, fh or 2, SE.geo_params(self.cur.settings))
            txt = rep.get("warning") or ""
            if not self.cur.settings.get("persp_focal"):
                txt = (txt + " " if txt else "") + "Sin focal en los datos de la foto: se supone un 24 mm."
        self.geo_note.setText(txt)
        self.geo_note.setVisible(bool(txt))

    def upright(self, mode):
        """Perspectiva automática («Upright»): nivel, verticales o completo; «off» la quita."""
        if not self.cur or self.cur.path not in self._proxy:
            return
        new = SAC.auto_geometry(self.cur.settings, SA.host_of(self).ctx(self.cur), mode)
        ch, why = new.info["set"], new.info["why"]
        if not ch:
            self.status.setText(why)
            return
        self._push_history(new.label)
        self.cur.settings = new.settings
        for k, v in ch.items():
            r = self.rows.get(k)
            if r is not None:
                r.blockSignals(True)
                r.set_value(v)
                r.blockSignals(False)
        if "angle" in ch:
            self._sync_angle_rows(float(ch["angle"]))
        self._geo_note()
        self._refresh_history()
        self.status.setText(why)
        self.request(draft=False)
        self._save_timer.start(400)

    def _try(self, fn):
        """Lo que escribe en la carpeta de la sesión: si no se puede, se dice y devuelve None."""
        try:
            return fn() or True
        except OSError as e:
            self._not_saved(e)
            return None

    def _not_saved(self, e: OSError):
        here = os.path.isdir(self.folder)
        msg = (f"No se han podido guardar los ajustes: {textos.claro(e)}" if here else
               "La carpeta de estas fotos ya no está en su sitio: lo que cambies ahora no se guarda. Vuelve a ponerla "
               "donde estaba, o ábrela en su sitio nuevo.")
        self.status.setText(msg)
        if not self._gone and self.isVisible() and not self._halt.is_set():
            self._gone = True              # una vez; después, solo en la línea de estado
            QTimer.singleShot(0, lambda: self._warn("Sin guardar", msg))

    def _warn(self, title: str, text: str):
        if self.isVisible():
            QMessageBox.warning(self, title, text)

    def _sync_disk(self, it: Item) -> set:
        """Lo que otro módulo (la revisión de Events, Library, el cliente…) haya cambiado en el archivo de esta foto desde
        la última vez entra aquí, salvo lo que se haya cambiado también en Studio. Devuelve las claves que cambian."""
        now = SE.load(self.folder, it.path, it.copy)
        if now is None:
            return set()
        if it.settings is None:
            it.settings, it.disk = now, copy.deepcopy(now)
            it.fresh = not it.copy and SE.only_marks(self.folder, it.path)
            return set(now)
        base, ours, got = it.disk or dict(SE.DEFAULTS), plain(it.settings), set()
        for k in {*now, *base}:
            if now.get(k) != base.get(k) and ours.get(k) == base.get(k):
                got.add(k)
                if k in now:
                    it.settings[k] = copy.deepcopy(now[k])
                else:
                    it.settings.pop(k, None)
        it.disk = now
        if it.fresh:
            it.fresh = SE.only_marks(self.folder, it.path)
        return got

    def _store(self, it: Item) -> bool:
        """Guarda los ajustes de una foto si han cambiado. False si no se ha podido (ya dicho)."""
        try:
            SE.check_folder(self.folder)
            got = self._sync_disk(it)
            ours = plain(it.settings)
            if ours != it.disk:
                SE.save(self.folder, it.path, it.settings, it.copy)
                it.disk = ours
        except OSError as e:
            self._not_saved(e)
            return False
        self._gone = False
        if got and it is self.cur:
            self._show_rating()
            if got - set(RT.MARK_KEYS):
                self._load_controls(refresh_history=False)
                self.request(draft=False)
        return True

    def _save_cur(self) -> bool:
        ok = True
        if self.cur and self.folder and self.cur.settings is not None:
            if self.cur.needs_auto_ev and not self.cur.history:
                return True                # aún «Cargando…» y sin tocar: se guarda cuando tenga su exposición
            ok = self._store(self.cur)
            tl = self.cur.__dict__.setdefault("timeline", [])
            if not tl or tl[-1][1] != self.cur.settings:
                tl.append((self._last_label or "Ajuste", copy.deepcopy(self.cur.settings)))
                del tl[:-60]
                self._refresh_history()
                HL.note("studio", self._last_label or "Ajuste")   # el historial por acciones (H2)
        return ok

    def undo(self):
        it = self.cur
        if it and it.history:
            it.redo.append(copy.deepcopy(it.settings))
            it.settings = keep_marks(it.history.pop(), it.settings)
            self._load_controls()
            self.request(draft=False)
            self._save_timer.start(300)
            HL.note("studio", hint="undo")
        elif it:
            HL.undo("studio")      # sin nada en la pila (recién abierta), sigue por el historial (CO-32)

    def redo(self):
        it = self.cur
        if it and it.redo:
            it.history.append(copy.deepcopy(it.settings))
            it.settings = keep_marks(it.redo.pop(), it.settings)
            self._load_controls()
            self.request(draft=False)
            self._save_timer.start(300)
            HL.note("studio", hint="redo")
        elif it:
            HL.redo("studio")

    def reset(self):
        if self.cur:
            self._push_history()
            self.cur.settings = SAC.reset(self.cur.settings)             # la valoración no es un ajuste
            self._load_controls()
            self.request(draft=False)
            self._save_timer.start(300)

    def auto(self):
        if not self.cur:
            return
        ph = self.events_lookup(self.cur.path)
        if ph is None or not ph.thumb:
            self.status.setText("Analizando la foto…")
            ph = E.Photo(path=self.cur.path, name=self.cur.name)
            E.analyze(ph, E.Settings())
        self._push_history()
        auto = SE.auto_settings(ph, cam=bool(self.cur.settings.get("cam_look")))
        changed = {k: v for k, v in auto.items() if v != SE.DEFAULTS.get(k) or k in AUTO_KEYS}
        if list(self.cur.settings.get("crop") or []) != list(SE.DEFAULTS["crop"]):
            changed = {k: v for k, v in changed.items() if k not in ("crop", "crop_ratio", "angle")}   # el tuyo manda
        self.cur.settings = dict(self.cur.settings, **changed)   # lo demás (máscaras, look, geometría…) se queda
        self._load_controls()
        self.request(draft=False)
        self._save_timer.start(300)
        self.status.setText("Ajuste automático aplicado.")

    def copy_settings(self):
        if self.cur:
            self.clip = {k: copy.deepcopy(v) for k, v in self.cur.settings.items()
                         if k not in NOT_COPIED and not k.startswith("_")}
            self.clip["_cam"] = bool(self.cur.settings.get("cam_look"))
            self.status.setText("Ajustes copiados.")

    def _targets(self):
        if self.survey_on() and self.survey.active is not None:  # en la encuesta, la foto activa
            return [self.items[self.survey.active]]
        rows = [i.row() for i in self.film.selectedIndexes()]
        return [self.items[self.film.item(r).data(ROLE)] for r in rows] or ([self.cur] if self.cur else [])

    def paste_settings(self, src=None):
        src = src or self.clip
        if not src:
            self.status.setText("Copia antes los ajustes de otra foto (Ctrl+Mayús+C).")
            return
        src = dict(src)
        cam = src.pop("_cam", None)
        n, todo = 0, self._targets()
        for it in todo:
            if it.settings is None or it.fresh:        # sin abrir nunca: como la abriría Studio
                it.settings = keep_marks(self._initial_settings(it), it.settings or SE.DEFAULTS)
                it.fresh = False
            base = it.settings
            new = dict(base, **copy.deepcopy(src))
            if cam is not None and cam != bool(base.get("cam_look")):
                new["exposure"] = base["exposure"]     # revelada de otra manera: su luz no vale aquí
            it.needs_auto_ev = False
            if plain(new) == plain(base):
                n += 1
                continue
            it.history = (it.history + [copy.deepcopy(base)])[-100:]
            it.redo.clear()
            it.settings = new
            if it is self.cur:
                self._last_label = "Pegar ajustes"
            if not (self._save_cur() if it is self.cur else self._store(it)):
                return
            n += 1
        if self.cur:
            self._load_controls()
            self.request(draft=False)
        self.film.viewport().update()
        self.status.setText(f"Ajustes aplicados a {n} foto" + ("." if n == 1 else "s."))

    def sync_selected(self):
        if self.cur and all(it is self.cur for it in self._targets()):
            self.status.setText("Elige antes en la tira las fotos que quieres dejar como esta (Ctrl o Mayús + clic).")
        elif self.cur:
            self.copy_settings()
            self.paste_settings()

    # ---------------------------------------------------------- valoración
    def _marked(self) -> dict:
        """Los ajustes de la foto que se valora: la activa de la encuesta o la abierta."""
        it = self.items[self.survey.active] if self.survey_on() and self.survey.active is not None else self.cur
        return (it.settings if it else None) or {}

    def _rating(self):
        return int(self._marked().get("rating", 0))

    def _flag(self):
        return int(self._marked().get("flag", 0))

    def _show_rating(self):
        n = self._rating()
        for i, b in enumerate(self.stars, start=1):
            b.setText("★" if i <= n else "☆")
            b.setStyleSheet(f"QToolButton {{ border: none; font-size: 12pt; background: transparent; "
                            f"color: {T.WARN if i <= n else T.FAINT}; }}")
        fl = self._flag()
        self.b_pick.setStyleSheet(f"color: {T.TEXT_STRONG if fl == 1 else T.FAINT};")
        self.b_rej.setStyleSheet(f"color: {T.DANGER if fl == -1 else T.FAINT};")
        st = self._marked()
        f = st.get("flag", 0)
        txt = {1: "⚑ Elegida", -1: "✕ Rechazada"}.get(f, "")
        if st.get("client"):                     # del cliente, aparte de tu marca y tus estrellas
            txt = (txt + "  ·  " if txt else "") + "♥ Elegida por el cliente"
        self.flag_lbl.setText(txt)
        self.flag_lbl.setToolTip("El cliente la eligió en sus comentarios y tú lo confirmaste en la bandeja. "
                                 "No cambia tus estrellas ni tu marca." if st.get("client") else "")

    def _mark(self, **marks):
        """La valoración de las fotos elegidas. En una sin abrir en Studio se guarda solo eso: al abrirla tendrá su
        exposición automática y el aspecto de su cámara, como cualquier otra."""
        for it in self._targets():
            if it.settings is None or it.fresh or it.needs_auto_ev:
                if self._try(lambda: RT.write(it.path, **marks)) is None:
                    return
                now = SE.load(self.folder, it.path, it.copy)
                it.disk = now
                if it.needs_auto_ev:
                    it.settings.update(marks)
                else:
                    it.settings, it.fresh = copy.deepcopy(now), True
                continue
            it.settings.update(marks)
            if not self._store(it):
                return
        self._show_rating()
        self.film.viewport().update()
        self._survey_meta()

    def set_rating(self, n):
        self._mark(rating=n)

    def set_flag(self, f):
        if not f and self._targets() and not any((it.settings or {}).get("flag") for it in self._targets() if not it.fresh) \
                and not any(it.fresh or it.settings is None for it in self._targets()):
            self.status.setText("No tenía bandera.")
        self._mark(flag=f)

    # ---------------------------------------------------------- encuesta (S6)
    def survey_on(self) -> bool:
        return hasattr(self, "survey") and not self.survey.isHidden()

    def toggle_survey(self):
        self.set_survey(not self.survey_on())

    def set_survey(self, on: bool) -> bool:
        """Encuesta (N): las fotos elegidas en la tira (2 o más) a la vez, cada una con su revelado. False si no hay
        bastantes elegidas."""
        if not on:
            if self.survey_on():
                self._survey_gen += 1
                self.survey.hide()
                self.canvas.show()
                self._show_rating()
                self.status.setText("")
            return True
        rows = sorted(i.row() for i in self.film.selectedIndexes())
        idx = [self.film.item(r).data(ROLE) for r in rows]
        if len(idx) < 2:
            self.status.setText("Encuesta: elige en la tira dos o más fotos (Ctrl o Mayús + clic).")
            return False
        if self.crop_mode:
            self.b_crop.setChecked(False)
        self._save_cur()
        self._survey_gen += 1
        gen = self._survey_gen
        self.survey.images.clear()
        self.survey.set_items([(i, self.items[i].name) for i in idx])
        cur = self.items.index(self.cur) if self.cur in self.items else -1
        self.survey.active = cur if cur in idx else idx[0]
        for i in idx:
            it = self.items[i]
            if it.thumb:
                pm = QPixmap()
                pm.loadFromData(it.thumb)
                self.survey.set_image(i, pm)
        self._survey_meta()
        self.canvas.hide()
        self.survey.show()
        self.survey.setFocus()
        self.status.setText("Encuesta: clic = la activa (0–5, P, X, U la valoran), × la quita, doble clic la abre, "
                            "N o Esc para salir.")
        jobs = []
        for i in idx:
            it = self.items[i]
            s = copy.deepcopy(it.settings if it.settings and not it.fresh else self._initial_settings(it))
            jobs.append((i, it.path, s))
        self._spawn(self._survey_render, gen, jobs)
        return True

    def _survey_render(self, gen, jobs):
        for i, path, s in jobs:
            if self._halt.is_set() or gen != self._survey_gen:
                return
            try:
                if path in self._proxy:
                    lin = self._proxy_lin(path, s)
                else:
                    lin = SE.load_for(path, s, half=True)
                f = SURVEY_PX / max(lin.shape[:2])
                if f < 1:
                    lin = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                dev = self._dev(path)
                if not dev.get("native"):
                    dev["native"] = SE.native_long(path, max(lin.shape[:2]))
                img = SE.render(lin, s, seed=SE.seed_of(path), key=path + "#encuesta", **dev)
                if self._proof:
                    img = self._proofed(img, self._proof)
            except Exception:
                continue
            self.survey_ready.emit(gen, i, img)

    def _on_survey_image(self, gen, i, img):
        if gen == self._survey_gen and img is not None:
            self.survey.set_image(i, _pixmap(img))

    def _survey_meta(self):
        if not self.survey_on():
            return
        for i in (k for k in self.survey.keys if k < len(self.items)):       # las de una encuesta de otra carpeta, no
            st = self.items[i].settings or {}
            self.survey.set_meta(i, st.get("rating", 0), st.get("flag", 0))

    def _survey_pick(self, i):
        self._show_rating()

    def _survey_removed(self, i):
        if len(self.survey.keys) < 1:
            self.set_survey(False)

    def _survey_open(self, i):
        """Doble clic en la encuesta: sale y abre esa foto."""
        self.set_survey(False)
        for row in range(self.film.count()):
            if self.film.item(row).data(ROLE) == i:
                self.film.clearSelection()
                self.film.setCurrentRow(row)
                break

    def toggle_before(self):
        self.set_compare("off" if self.canvas.cmp.mode == "full" else "full")

    def next_split(self):
        self.canvas.cmp.next_split()
        self.set_compare(self.canvas.cmp.mode)

    def set_compare(self, mode):
        self.canvas.cmp.mode = mode
        self.cmp_bar.set_mode(mode)
        if mode != "off" and self.canvas.before is None:
            self.request(draft=False)  # hace falta el «antes» con la misma geometría
        self.canvas.update()

    def _set_before(self, on):
        self.set_compare("full" if on else "off")
        self.canvas.update()

    # ---------------------------------------------------------- presets y LUT
    def reload_presets(self, *_):
        if hasattr(self, "preset_list"):
            self.preset_list.clear()
            which = self.preset_search.currentIndex()
            groups = []
            if which in (0, 1):
                groups.append(("MIS PRESETS", SE.list_presets(self.cfg_dir)))
            if which in (0, 2):
                groups.append(("LIGHTCRAFT", SE.LIGHTCRAFT_PRESETS))
            if which in (0, 3):  # looks nocturnos (night_looks): combinables por grupos
                import night_looks as NL
                groups.append(("NOCHE", NL.PRESETS))
                groups.append(("NOCHE · COLOR", {n: NL.color_look(n) for n in NL.COLORS}))
            for title, items in groups:
                head = QListWidgetItem(title)
                head.setFlags(Qt.NoItemFlags)
                head.setForeground(QColor(T.FAINT))
                self.preset_list.addItem(head)
                for name, st in items.items():
                    it = QListWidgetItem("   " + name)
                    it.setData(ROLE, st)
                    if title == "MIS PRESETS":
                        it.setData(ROLE + 1, name)  # los tuyos: se pueden renombrar, exportar y borrar
                    self.preset_list.addItem(it)
        if not hasattr(self, "preset_cb"):
            return
        self.preset_cb.clear()
        self.preset_cb.addItem("Presets…", None)
        for name, s in SE.list_presets(self.cfg_dir).items():
            self.preset_cb.addItem(name, s)
        for name, s in SE.LIGHTCRAFT_PRESETS.items():  # integrados (LightCraft, Apache-2.0)
            self.preset_cb.addItem("LightCraft · " + name, s)
        import night_looks as NL
        for name, s in NL.PRESETS.items():
            self.preset_cb.addItem("Noche · " + name, s)

    def apply_preset(self, i):
        s = self.preset_cb.itemData(i)
        if s and self.cur:
            self._push_history()
            self.cur.settings = SE.merge_preset(self.cur.settings, s)
            self._load_controls()
            self.request(draft=False)
            self._save_timer.start(300)
        self.preset_cb.setCurrentIndex(0)

    def save_preset(self):
        if not self.cur:
            return
        name, ok = QInputDialog.getText(self, "Guardar preset", "Nombre del preset:")
        if ok and name.strip():
            if SE.preset_name_free(self.cfg_dir, name.strip()) != name.strip() and QMessageBox.question(
                    self, "Guardar preset", f"Ya hay un preset «{name.strip()}». ¿Sustituirlo por los ajustes de ahora?"
                    ) != QMessageBox.Yes:
                return
            SE.save_preset(self.cfg_dir, name.strip(), self.cur.settings)
            self.reload_presets()
            self.status.setText(f"Preset «{name.strip()}» guardado.")

    def _open_dir(self, d: str):
        os.makedirs(d, exist_ok=True)
        sistema.open_path(d)

    def _preset_menu(self, pos):
        it = self.preset_list.itemAt(pos)
        name = it.data(ROLE + 1) if it else None
        if not name:
            return
        m = QMenu(self)
        a_ren = m.addAction("Renombrar…")
        a_exp = m.addAction("Exportar…")
        m.addSeparator()
        a_del = m.addAction("Borrar")
        a = m.exec(self.preset_list.mapToGlobal(pos))
        if a is a_ren:
            new, ok = QInputDialog.getText(self, "Renombrar preset", "Nombre nuevo:", text=name)
            if ok and new.strip():
                final = SE.rename_preset(self.cfg_dir, name, new)
                self.reload_presets()
                self.status.setText(f"Preset renombrado a «{final}».")
        elif a is a_exp:
            dest, _ = QFileDialog.getSaveFileName(self, "Exportar preset", name + ".json", "Preset de PhootFlow (*.json)")
            if dest:
                SE.export_preset(self.cfg_dir, name, dest)
                self.status.setText(f"Preset exportado a {dest}.")
        elif a is a_del:
            if QMessageBox.question(self, "Borrar preset", f"¿Borrar el preset «{name}»?\n"
                                    "Las fotos a las que ya lo aplicaste no cambian.") == QMessageBox.Yes:
                SE.delete_preset(self.cfg_dir, name)
                self.reload_presets()
                self.status.setText(f"Preset «{name}» borrado.")

    def import_presets(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Importar presets", "", "Presets (*.xmp *.lrtemplate *.json);;Todos los archivos (*)")
        if not files:
            return
        names, bad, ignored, lost = [], [], 0, []
        for p in files:
            try:
                n, ig = SE.import_preset_file(self.cfg_dir, p)
                names.append(n)
                ignored += ig
                lost += [x for x in getattr(ig, "names", ()) if x not in lost]
            except Exception as e:
                bad.append(f"{os.path.basename(p)}: {textos.claro(e).removeprefix(os.path.basename(p) + ': ')}")
        self.preset_search.setCurrentIndex(0)
        self.reload_presets()
        msg = ("Un preset importado" if len(names) == 1 else f"{len(names)} presets importados") + " a «Mis presets»."
        if ignored:
            msg += ("\n\n" + ("Un ajuste no tiene equivalente en Studio y no se aplica" if ignored == 1 else
                              f"{ignored} ajustes no tienen equivalente en Studio y no se aplican")
                    + (": " + ", ".join(lost[:12]) + "." if lost else "."))
        if bad:
            msg += "\n\nNo se pudieron importar:\n" + "\n".join(bad[:10])
        QMessageBox.information(self, "Importar presets", msg)

    def import_luts(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Importar LUT", "", "LUT (*.cube)")
        if not files:
            return
        done, bad = [], []
        for p in files:
            try:
                done += L.import_luts(self.cfg_dir, L.COMMON, [p])
            except Exception as e:
                bad.append(f"{os.path.basename(p)}: {textos.claro(e)}")
        self.reload_luts()
        if done and self.cur:  # el primero, aplicado a la foto
            i = self.lut_cb.findData(done[0])
            if i >= 0:
                self.lut_cb.setCurrentIndex(i)
                self._set("lut", done[0], True)
        msg = (("Un LUT importado; está" if len(done) == 1 else f"{len(done)} LUT importados; están")
               + " en el desplegable LUT de Studio y en Events.") if done else "No se ha importado ningún LUT."
        if bad:
            msg += "\n\nNo se pudieron importar:\n" + "\n".join(bad[:10])
        QMessageBox.information(self, "Importar LUT", msg)

    def reload_luts(self):
        self.lut_cb.clear()
        self.lut_cb.addItem("Sin LUT", None)
        root = os.path.join(self.cfg_dir, "luts")
        if os.path.isdir(root):
            for kind in sorted(os.listdir(root)):
                for label, path in L.available(self.cfg_dir, kind) if kind != L.COMMON else []:
                    if not label.startswith("Común: "):
                        self.lut_cb.addItem(f"{kind}: {label}", path)
            for label, path in L.available(self.cfg_dir, L.COMMON):
                self.lut_cb.addItem(label, path)

    # ---------------------------------------------------------- exportar
    def export_dialog(self):
        targets = self._targets()
        if not targets:
            return
        if not os.path.isdir(self.folder):
            return self._warn("Exportar", "La carpeta de estas fotos ya no está en su sitio. Vuelve a ponerla donde "
                                          "estaba, o ábrela en su sitio nuevo.")
        import free_export_ui as FEU
        if not FEU.ask(self, "studio"):    # versión gratuita (D-274): qué sale limitado, una vez
            return
        from PySide6.QtWidgets import QFormLayout

        import settings_link as SL
        import workspaces.view_kit as VK
        dlg = QDialog(self)
        dlg.setObjectName("studioExport")
        dlg.setWindowTitle("Exportar")
        dlg.setMinimumWidth(420)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        title = QLabel(f"Exportar {len(targets)} foto" + ("s" if len(targets) != 1 else "") + " de Studio")
        title.setObjectName("h1")
        v.addWidget(title)
        v.addWidget(VK.note("Con sus ajustes de Studio, en la carpeta «Studio» de la sesión. El original no se toca. Si ya "
                            "habías exportado una foto con el mismo tamaño y formato, se sustituye por la de ahora."))
        size = QComboBox()
        size.addItems(["Original", "2048 px lado largo", "1080 px lado largo",
                       "Ampliada ×2 con IA (copias grandes; unos minutos por foto)"])
        q = QSpinBox()
        q.setRange(70, 100)
        q.setValue(95)
        space = CP.out_space()
        fmt = QComboBox()
        fmt.addItems([SL.tr("JPG"), SL.tr("TIFF de 16 bits (sin pérdida)")])
        if space in ("prophoto", "adobe"):  # tan amplios, en 8 bits salen escalones: mejor 16
            fmt.setCurrentIndex(1)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        form.addRow(QLabel("Tamaño"), size)
        form.addRow(QLabel("Formato"), fmt)
        form.addRow(QLabel("Calidad JPG"), q)
        v.addLayout(form)
        fmt.currentIndexChanged.connect(lambda i: q.setEnabled(i == 0))
        q.setEnabled(fmt.currentIndex() == 0)
        row = QHBoxLayout()
        row.addWidget(VK.note(SL.tr("Espacio de color") + f": {SE.CS.name(space)}"), 1)
        lk = SL.link(SL.tr("Cambiar en Ajustes ›"), "color", "out_space")
        lk.clicked.connect(dlg.reject)
        row.addWidget(lk)
        v.addLayout(row)
        v.addSpacing(4)
        bar = QHBoxLayout()
        bar.addStretch(1)
        no = VK.button("Cancelar", "ghost")
        no.clicked.connect(dlg.reject)
        bar.addWidget(no)
        go = VK.button("Exportar", "primary")
        go.setDefault(True)
        go.setProperty("exports", True)
        go.clicked.connect(dlg.accept)
        bar.addWidget(go)
        v.addLayout(bar)
        import shell_inside_old as OLD
        OLD.wear(dlg)
        if dlg.exec() != QDialog.Accepted:
            return
        self._save_cur()
        long_side = {0: None, 1: 2048, 2: 1080, 3: None}[size.currentIndex()]
        upscale = 2.0 if size.currentIndex() == 3 else 1.0
        if upscale > 1:
            import fx_engine as FX
            FX.configure(os.path.join(self.cfg_dir, "modelos"))
        out = os.path.join(self.folder, "Studio")
        quality = q.value()
        ext = ".tif" if fmt.currentIndex() == 1 else ".jpg"
        size_tag = ".x2" if upscale > 1 else f"-{long_side}" if long_side else ""   # la reducida no pisa la entera
        import export_visible as EXV
        # los ajustes de ahora: seguir editando mientras exporta no cambia lo que sale
        todo = [(it, copy.deepcopy(it.settings) if it.settings and not it.fresh and not it.needs_auto_ev else None)
                for it in targets]

        def job():
            fails = []
            for i, (it, s) in enumerate(todo):
                if self._halt.is_set():
                    return
                self.export_progress.emit(i, len(targets), f"Exportando {it.name}…")
                try:
                    SE.check_folder(self.folder)
                    dst = os.path.join(out, it.name + size_tag + ext)
                    if s is None:                    # sin abrir nunca: como la abriría Studio
                        s = self._initial_settings(it)
                        if self.events_lookup(it.path) is None and not s.get("cam_look"):
                            s["exposure"] = round(float(E.estimate_ev(E.load_linear(it.path, half=True))[0]), 2)
                    SE.export(it.path, s, dst,
                              quality, long_side, upscale,
                              (lambda k, n, i=i, it=it: self.export_progress.emit(
                                  i, len(targets), f"Ampliando {it.name}… {k * 100 // max(n, 1)} %")) if upscale > 1
                              else None, out_space=space)
                    EXV.note_exports([dst], it.path, "studio")
                except Exception as e:
                    fails.append(it.name)
                    self.export_progress.emit(i, len(targets), f"{it.name}: {textos.claro(e)}")
            self.export_progress.emit(len(targets), len(targets), EXV.export_summary(len(targets), fails, "Studio"))

        self.pb.show()
        self._spawn(job)

    def _illustration_rgb(self):
        """El revelado actual (con recorte, sin IA lenta) en RGB uint8, o None si no se pudo (ya avisado)."""
        it = self.cur
        self._save_cur()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            lin = SE.load_for(it.path, it.settings, half=True)
            img = SE.render(lin, it.settings or SE.new_settings(), seed=SE.seed_of(it.path),
                            key=it.path + "#vector", **self._dev(it.path))
            return np.ascontiguousarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))
        except Exception as e:
            QMessageBox.warning(self, "Versión ilustrada", f"No se pudo revelar la foto: {textos.claro(e)}")
            return None
        finally:
            QApplication.restoreOverrideCursor()

    def convert_to_vector(self):
        """Versión ilustrada: el revelado actual (con recorte, sin IA lenta) → diálogo común «Convertir en vector».
        No destructivo: no cambia los ajustes ni el RAW; el resultado se guarda como SVG, PNG o en la biblioteca."""
        it = self.cur
        if it is None:
            return
        import vectorize_ui as VU
        from ai_core.vectorize import profiles as VP
        rgb = self._illustration_rgb()
        if rgb is None:
            return
        VU.convert_to_vector(self, rgb, "studio", (), name=it.name + " (ilustración)",
                             origin={"path": it.path, "studio": True}, profile=VP.FLAT)

    def _vector_menu(self, _pos=None):
        import settings_link as SL
        m = QMenu(self)
        m.addAction(SL.tr("Versión ilustrada…"), self.convert_to_vector)
        a = m.addAction(SL.tr("Abrir directamente en VECTOR"), self.illustration_to_vector)
        a.setEnabled(self.cur is not None and self._shell() is not None)
        m.exec(MP.at(self, self.b_vector, m))

    def illustration_to_vector(self, wait=None) -> str | None:
        """Versión ilustrada con el perfil «Plano» sin pasar por el diálogo: dibujo nuevo de VECTOR, que se abre con
        vuelta a Studio. Devuelve la ruta del .pfvector o None. `wait(job)` sustituye la espera con progreso."""
        it = self.cur
        if it is None:
            return None
        import vectorize_ui as VU
        from ai_core.vectorize import engine as VEng
        from ai_core.vectorize import profiles as VP
        rgb = self._illustration_rgb()
        if rgb is None:
            return None
        eng = VEng.get_engine()
        job = eng.submit(rgb, VP.FLAT, "studio", origin={"path": it.path, "studio": True})
        if wait is not None:
            wait(job)
        else:
            dlg = QProgressDialog("Convirtiendo en vector…", "Cancelar", 0, 100, self)
            dlg.setWindowTitle("Versión ilustrada")
            dlg.setMinimumDuration(300)
            while not job.is_final:
                dlg.setValue(int(job.progress * 100) if job.progress <= 1 else int(job.progress))
                QApplication.processEvents()
                if dlg.wasCanceled():
                    eng.cancel(job.id)
                    break
                time.sleep(0.03)
            dlg.close()
        rec = eng.wait(job.id, 30) or {}
        if rec.get("status") != "done":
            if rec.get("status") not in ("cancelled", None):
                QMessageBox.warning(self, "Versión ilustrada", rec.get("error") or "No se pudo convertir.")
            return None
        cfg = os.path.dirname(os.path.dirname(eng.store.base))
        path = VU.save_as_vector_doc(eng, job.id, cfg, it.name + " (ilustración)")
        shell = self._shell()
        if shell is not None:
            shell.open_in("vector", path, "studio", True)
        return path

    def _on_export_progress(self, i, n, text):
        self.pb.setMaximum(max(n, 1))
        self.pb.setValue(i)
        self.status.setText(text)
        if i >= n:   # sin ocultar la barra de una exportación que empiece entretanto
            QTimer.singleShot(2500, lambda: self.pb.value() >= self.pb.maximum() and self.pb.hide())

    # ---------------------------------------------------------- ida y vuelta con Events
    def edit_for_events(self, path, initial: dict, on_use, on_back):
        """Abre `path` para retocarla y usarla en la exportación de Events."""
        idx = next((i for i, it in enumerate(self.items) if os.path.normcase(it.path) == os.path.normcase(path)), -1)
        if idx < 0:
            self.status.setText(f"«{os.path.basename(path)}» no está en la carpeta abierta en Studio.")
            return False
        self._save_cur()
        it = self.items[idx]
        self._sync_disk(it)
        self._events_item = (it, None if it.fresh else copy.deepcopy(it.settings))     # por si se vuelve sin cambios
        if not it.settings or not it.settings.get("_events_override"):
            if it.settings and not it.fresh:
                it.history = (it.history + [copy.deepcopy(it.settings)])[-100:]    # su edición de Studio: Ctrl+Z
            it.settings = keep_marks(dict(SE.DEFAULTS, **initial), it.settings or SE.DEFAULTS)
            it.fresh = it.needs_auto_ev = False
        self._events_cb = (on_use, on_back)
        self._trip_mode = False
        self.b_use.setText("Aprobar y volver a Events")
        self.b_back.show()
        self.banner_txt.setText(f"<b>Editando {it.name} para Events.</b> Ajusta lo que quieras; al volver, se "
                                "exportará con esta edición.")
        self.banner.show()
        for row in range(self.film.count()):
            if self.film.item(row).data(ROLE) == idx:
                self.film.setCurrentRow(row)
                break
        self.select(self.film.currentRow())

    # ---------------------------------------------------------- ida y vuelta con otros módulos (shell_open)
    def _shell(self):
        w = self.window()
        return w if w is not None and hasattr(w, "open_in") and hasattr(w, "switch") else None

    def showEvent(self, e):
        super().showEvent(e)
        if self.cur and self.folder and self.cur.settings is not None and os.path.isdir(self.folder):
            got = self._sync_disk(self.cur)      # lo guardado en otro módulo mientras Studio no se veía
            if got:
                self._load_controls(refresh_history=False)
                self.request(draft=False)
        QTimer.singleShot(0, self._sync_trip)

    def _sync_trip(self):
        """Si se llegó a Studio con ida y vuelta desde otro módulo (Edits, Graphics, Library…), la banda ofrece
        volver allí (`shell_open.trip`). La de Events la pone `edit_for_events`."""
        if self._events_cb:
            return
        shell = self._shell()
        t = None
        if shell is not None:
            import shell_open as SO
            t = SO.trip(shell)
        import shell_frame_back as FBK
        if t and t.get("destino") == "studio" and not FBK.framed(shell):      # con el marco nuevo, la vuelta la enseña él
            import settings_link as SL
            self._trip_mode = True
            self.b_use.setText(SL.tr(t["label"]))
            self.b_back.hide()
            self.banner_txt.setText(SL.tr("Has venido desde {m}. Tus ajustes se guardan solos.").format(
                m=t["desde"].upper() if t["desde"] != "library" else "Library"))
            self.banner.show()
        elif getattr(self, "_trip_mode", False):
            self._trip_mode = False
            self.banner.hide()

    def _finish_trip(self):
        self._save_cur()
        shell = self._shell()
        self._trip_mode = False
        self.banner.hide()
        if shell is not None:
            import shell_open as SO
            SO.go_back(shell, True)

    def _finish_events(self, use: bool):
        if getattr(self, "_trip_mode", False) and not self._events_cb:
            return self._finish_trip()
        if not self._events_cb or not self.cur:
            return
        self._save_cur()
        it, before = self._events_item            # la que se vino a retocar, aunque ahora se mire otra
        if use:
            it.settings["_events_override"] = True
        elif before is not None:                  # «Volver sin cambios»: como estaba al venir (Ctrl+Z trae lo de ahora)
            it.history = (it.history + [copy.deepcopy(it.settings)])[-100:]
            it.settings = keep_marks(before, it.settings)
        if not self._store(it) and use:
            return                                # sin guardar, Events exportaría la foto sin esta edición
        if it is self.cur:
            self._load_controls()
            self.request(draft=False)
        self.banner.hide()
        cb, self._events_cb = self._events_cb[0 if use else 1], None
        cb()

    def _spawn(self, fn, *args) -> None:
        """Un hilo que se espera al cerrar."""
        t = threading.Thread(target=fn, args=args, daemon=True)
        self._threads = [x for x in self._threads if x.is_alive()] + [t]
        t.start()

    def stop_threads(self, limit: float = STOP_S) -> bool:
        """Avisa a los hilos y los espera, `limit` segundos entre todos (como en Edits): salir o destruir la vista con uno
        a mitad de código nativo o avisando a la ventana tumba el proceso. False si alguno no ha acabado."""
        self._halt.set()
        self._jobs.put(None)
        end = time.monotonic() + limit
        for t in self._threads:
            t.join(max(0.0, end - time.monotonic()))
        self._threads = [t for t in self._threads if t.is_alive()]
        return not self._threads

    def shutdown(self):
        self._save_cur()                                        # lo primero: lo editado, a salvo
        self.stop_threads()

    def closeEvent(self, e):
        if self._save_timer.isActive():
            self._save_cur()
        self.stop_threads()
        super().closeEvent(e)
