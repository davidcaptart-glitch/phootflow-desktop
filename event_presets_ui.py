"""Pantalla «Presets» de EVENTS (lámina aprobada PresetsEventos, D-391 y D-398). El motor es `event_presets`.

`install(main, …)` pone el botón «Presets» en la barra Revisión; la pantalla se crea al abrirla la primera vez y ocupa la zona
de trabajo de Events: a la izquierda la biblioteca (`_nav`), en el centro la rejilla, «Verlo en grande», «Un preset para cada
parte», «Importar presets» o «Los míos» (`PAGES`) y a la derecha lo que se puede hacer. Todo se ve sobre tres fotos de la sesión
y se pinta en un hilo (`Painter`). Poner un preset pasa por `EP.plan`/`put`; se deshace aquí o con Ctrl+Z.

`Painter`, `Card` y `Curtain` los usa también En directo (`live/look_view.py`)."""
from __future__ import annotations

import itertools
import os
import queue
import threading

import cv2
import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget,
                               QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import event_presets as EP
import shell_inside_old as OLD
import theme as T

PAGES = ("grid", "big", "parts", "import", "mine")
SMALL, BIG = 330, 1400                  # píxeles de las fotos de prueba en las fichas y en grande
DEFAULT_PCT = 80
PATH = Qt.UserRole + 1

QSS = f"""
QWidget#epPage {{ background: {T.BG}; }}
QFrame#epSide, QFrame#epRight {{ background: {T.SURFACE}; }}
QFrame#epSide {{ border-right: 1px solid {T.LINE}; }}
QFrame#epRight {{ border-left: 1px solid {T.LINE}; }}
QLabel#epTitle {{ color: {T.TEXT_STRONG}; font-size: 17px; font-weight: 600; }}
QLabel#epSub {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#epCap {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QLabel#epText {{ color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#epNav {{ text-align: left; padding: 6px 10px; border: 0; border-left: 2px solid transparent; border-radius: 0;
    background: transparent; color: {T.TEXT_SOFT}; font-size: 12.5px; }}
QPushButton#epNav:hover {{ color: {T.TEXT_STRONG}; background: {T.SURFACE_2}; }}
QPushButton#epNav:checked {{ color: {T.TEXT_STRONG}; background: {T.SURFACE_3}; border-left-color: {T.ACCENT}; }}
QFrame#epNote {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 9px; }}
QFrame#epNote[st="ok"] {{ border-color: {T.OK}; }}
QFrame#epNote[st="warn"] {{ border-color: {T.WARN}; }}
QPushButton#epRadio {{ text-align: left; padding: 9px 11px; border: 1px solid {T.EDGE}; border-radius: 9px;
    background: {T.SURFACE_2}; color: {T.TEXT}; font-size: 12.5px; }}
QPushButton#epRadio:hover {{ border-color: {T.EDGE_HOVER}; }}
QPushButton#epRadio:checked {{ border-color: {T.ACCENT}; color: {T.TEXT_STRONG}; }}
QFrame#epRow {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#epRow[on="true"] {{ border-color: {T.ACCENT}; }}
QFrame#epRow[st="full"] {{ border-left: 3px solid {T.OK}; }}
QFrame#epRow[st="partial"], QFrame#epRow[st="color"] {{ border-left: 3px solid {T.WARN}; }}
QFrame#epRow[st="bad"] {{ border-left: 3px solid {T.DANGER}; }}
QLabel#epTag {{ background: {T.SURFACE_3}; color: {T.TEXT_SOFT}; border-radius: 5px; padding: 1px 7px; font-size: 11px; }}
QLabel#epDrop {{ color: {T.MUTED}; border: 1px dashed {T.EDGE}; border-radius: 9px; font-size: 12.5px; }}
"""


# ------------------------------------------------------------------------------------------ pintar en un hilo

def to_image(a: np.ndarray) -> QImage:
    if a.dtype != np.uint8:
        a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    a = np.ascontiguousarray(a)
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 3, QImage.Format_RGB888).copy()


def fit(a: np.ndarray, side: int) -> np.ndarray:
    f = side / max(a.shape[:2])
    return a if f >= 1 else cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)


def _px(w: QWidget, before: int, now: int) -> int:
    """La letra que se pinta: un punto más con el marco nuevo."""
    return now if OLD.tone(w, "") else before


class Painter(QObject):
    """Pinta imágenes en un solo hilo, lo último que se pide primero, y guarda las más recientes. `image(clave, fn)` da el
    QPixmap o None; al llegar, `ready`. `sync`: al momento (pruebas)."""
    ready = Signal(object)
    _done = Signal(object, object, int)
    sync = False

    def __init__(self, parent=None, keep: int = 500):
        super().__init__(parent)
        self.keep, self.have, self.wait = keep, {}, set()
        self.gen, self._n, self._q, self._t = 0, itertools.count(), queue.PriorityQueue(), None
        self._stop = False
        self._done.connect(self._arrived)

    def image(self, key, fn) -> QPixmap | None:
        if key in self.have:
            self.have[key] = pm = self.have.pop(key)            # la más reciente, al final
            return pm
        if key in self.wait:
            return None
        if self.sync:
            self._store(key, self._run(fn))
            return self.have.get(key)
        self.wait.add(key)
        self._q.put((-next(self._n), self.gen, key, fn))
        if self._t is None or not self._t.is_alive():
            self._t = threading.Thread(target=self._loop, daemon=True, name="presets")
            self._t.start()
        return None

    @staticmethod
    def _run(fn):
        try:
            a = fn()
            return None if a is None else to_image(a)
        except Exception:  # noqa: BLE001 — una foto que no se puede leer deja su hueco vacío
            return None

    def _loop(self):
        while not self._stop:
            _n, gen, key, fn = self._q.get()
            if self._stop or fn is None:
                return
            if gen != self.gen:
                continue
            img = self._run(fn)
            try:
                self._done.emit(key, img, gen)
            except RuntimeError:                                 # la ventana ya no está
                return

    def _arrived(self, key, img, gen):
        if gen == self.gen:
            self.wait.discard(key)
            self._store(key, img)
            self.ready.emit(key)

    def _store(self, key, img):
        self.have[key] = QPixmap.fromImage(img) if img is not None else QPixmap()
        while len(self.have) > self.keep:
            self.have.pop(next(iter(self.have)))

    def clear(self):
        self.gen += 1
        self.have.clear()
        self.wait.clear()

    def stop(self):
        self._stop = True
        self._q.put((float("-inf"), 0, None, None))


def cover(p: QPainter, r: QRectF, pm: QPixmap | None, radius: float = 0) -> None:
    """La foto llenando `r`; sin foto, un hueco."""
    p.save()
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.setClipPath(path)
    if pm is None or pm.isNull():
        p.fillRect(r, QColor(T.SURFACE_2))
    else:
        f = max(r.width() / pm.width(), r.height() / pm.height())
        w, h = r.width() / f, r.height() / f
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(r, pm, QRectF((pm.width() - w) / 2, (pm.height() - h) / 2, w, h))
    p.restore()


class Card(QWidget):
    """Un preset sobre tus tres fotos: la clara arriba, la oscura y la de caras debajo, y su nombre con la estrella."""
    chosen, opened, starred = Signal(str), Signal(str), Signal(str)

    def __init__(self, preset, picture, small: bool = False, star: bool = True):
        super().__init__()
        self.p, self.picture, self.small, self.star = preset, picture, small, star
        self.on, self.fav, self.badge = False, False, ""
        self.setFixedHeight(96 if small else 176)
        self.setMinimumWidth(96 if small else 170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(preset.name)
        self.setToolTip(f"{preset.name}\n{preset.desc}" + (f"\nNo trae: {', '.join(preset.missing)}" if preset.missing else ""))

    def mark(self, on: bool, fav: bool = False, badge: str = ""):
        self.on, self.fav, self.badge = on, fav, badge
        self.update()

    def _star_rect(self) -> QRectF:
        return QRectF(self.width() - 26, self.height() - 26, 22, 22)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        foot = 22 if self.small else 28
        area = r.adjusted(0, 0, 0, -foot)
        if not self.small:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_2))
            p.drawRoundedRect(r, 9, 9)
        if self.small:
            cover(p, area, self.picture(self.p, 0), 7)
        else:
            h = area.height() * 0.64
            half = (area.width() - 2) / 2
            cover(p, QRectF(area.x(), area.y(), area.width(), h - 1), self.picture(self.p, 0), 7)
            cover(p, QRectF(area.x(), area.y() + h + 1, half, area.height() - h - 1), self.picture(self.p, 1), 3)
            cover(p, QRectF(area.x() + half + 2, area.y() + h + 1, half, area.height() - h - 1), self.picture(self.p, 2), 3)
        if self.on or self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(OLD.tone(self) if self.on else T.EDGE_HOVER), 2))
            p.drawRoundedRect(area if self.small else r, 8, 8)
        f = QFont(self.font())
        f.setPixelSize(_px(self, 12, 13))
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        x = r.x() + (2 if self.small else 9)
        room = r.width() - (4 if self.small else 40 if self.star else 16)
        line = QRectF(x, r.bottom() - foot, room, foot)
        name = p.fontMetrics().elidedText(self.p.name, Qt.ElideRight, int(room))
        p.drawText(line, Qt.AlignVCenter | Qt.AlignLeft, name)
        used = p.fontMetrics().horizontalAdvance(name) + 8
        side = self.badge or ("" if self.small else self.p.desc)
        if side and room - used > 24:
            f.setWeight(QFont.Normal)
            f.setPixelSize(_px(self, 11, 12))
            p.setFont(f)
            p.setPen(QColor(OLD.tone(self, T.ACCENT_HOVER) if self.badge else T.MUTED))
            p.drawText(line.adjusted(used, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft,
                       p.fontMetrics().elidedText(side, Qt.ElideRight, int(room - used)))
        if self.star and not self.small:
            f.setPixelSize(15)
            p.setFont(f)
            p.setPen(QColor(T.WARN if self.fav else T.FAINT))
            p.drawText(self._star_rect(), Qt.AlignCenter, "★" if self.fav else "☆")

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        if self.star and not self.small and self._star_rect().contains(e.position()):
            self.starred.emit(self.p.id)
        else:
            self.chosen.emit(self.p.id)

    def mouseDoubleClickEvent(self, _e):
        self.opened.emit(self.p.id)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.chosen.emit(self.p.id)
        else:
            super().keyPressEvent(e)


class Curtain(QWidget):
    """Antes y después de una foto con una cortina que se arrastra. `mode`: curtain | after | side."""
    moved = Signal(float)

    def __init__(self, get, large: bool = False):
        super().__init__()
        self.get, self.pos_, self.mode, self.names = get, 0.5, "curtain", ("Antes", "Después")
        self.setMinimumSize(120, 90)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.SplitHCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Antes y después: arrastra la línea o usa las flechas")
        self.large = large

    def set_pos(self, v: float):
        self.pos_ = min(max(v, 0.0), 1.0)
        self.update()

    def set_mode(self, mode: str, names=("Antes", "Después")):
        self.mode, self.names = mode, names
        self.setCursor(Qt.SplitHCursor if mode == "curtain" else Qt.ArrowCursor)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        a, b = self.get()
        if self.mode == "after":
            cover(p, r, b, 8)
        elif self.mode == "side":
            half = (r.width() - 4) / 2
            cover(p, QRectF(0, 0, half, r.height()), a, 8)
            cover(p, QRectF(half + 4, 0, half, r.height()), b, 8)
        else:
            x = r.width() * self.pos_
            cover(p, r, b, 8)
            p.save()
            p.setClipRect(QRectF(0, 0, x, r.height()))
            cover(p, r, a, 8)
            p.restore()
            p.setPen(QPen(QColor(T.WHITE), 2))
            p.drawLine(QPointF(x, 0), QPointF(x, r.height()))
            p.setBrush(QColor(T.WHITE))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(x, r.height() / 2), 9, 9)
            p.setPen(QColor(T.either(T.SURFACE, "TEXT_STRONG")))
            f = QFont(self.font())
            f.setPixelSize(10)
            p.setFont(f)
            p.drawText(QRectF(x - 9, r.height() / 2 - 9, 18, 18), Qt.AlignCenter, "↔")
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        for text, left in ((self.names[0], True), (self.names[1], False)):
            if left and self.mode == "after":
                continue
            w = p.fontMetrics().horizontalAdvance(text) + 14
            box = QRectF(6 if left else r.width() - w - 6, r.height() - 25, w, 19)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(5, 7, 15, 190))
            p.drawRoundedRect(box, 6, 6)
            p.setPen(QColor(T.WHITE))                      # sobre la foto, siempre claro: de día no se leía
            p.drawText(box, Qt.AlignCenter, text)

    def _drag(self, e):
        if self.mode == "curtain" and self.width():
            self.set_pos(e.position().x() / self.width())
            self.moved.emit(self.pos_)

    def mousePressEvent(self, e):
        self._drag(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._drag(e)

    def keyPressEvent(self, e):
        d = {Qt.Key_Left: -0.05, Qt.Key_Right: 0.05}.get(e.key())
        if d is None or self.mode != "curtain":
            return super().keyPressEvent(e)
        self.set_pos(self.pos_ + d)
        self.moved.emit(self.pos_)


# ------------------------------------------------------------------------------------------ piezas pequeñas

def lbl(text: str, name: str = "epText", wrap: bool = True) -> QLabel:
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.PlainText)
    return w


def btn(text: str, fn, name: str = "ghost", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setMinimumHeight(32)
    b.setToolTip(tip)
    b.clicked.connect(lambda *_: fn())
    return b


def note(title: str, text: str, st: str = "") -> QFrame:
    f = QFrame()
    f.setObjectName("epNote")
    f.setProperty("st", st)
    v = QVBoxLayout(f)
    v.setContentsMargins(11, 9, 11, 9)
    v.setSpacing(3)
    if title:
        t = lbl(title)
        t.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        v.addWidget(t)
    f.body = lbl(text)
    v.addWidget(f.body)
    return f


def clear(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout() is not None:
            clear(it.layout())


class Intensity(QWidget):
    """«Intensidad 80 %»: `changed` al soltar, y mientras se arrastra cada 120 ms."""
    changed = Signal(int)

    def __init__(self, value: int = DEFAULT_PCT):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        h = QHBoxLayout()
        h.addWidget(lbl("Intensidad"), 1)
        self.num = lbl(f"{value} %", wrap=False)
        h.addWidget(self.num)
        v.addLayout(h)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(0, 100)
        self.s.setPageStep(10)
        self.s.setValue(value)
        self.s.setAccessibleName("Intensidad del preset")
        self.t = QTimer(self)
        self.t.setSingleShot(True)
        self.t.setInterval(120)
        self.t.timeout.connect(lambda: self.changed.emit(self.s.value()))
        self.s.valueChanged.connect(lambda n: (self.num.setText(f"{n} %"), self.t.isActive() or self.t.start()))
        v.addWidget(self.s)

    def value(self) -> int:
        return self.s.value()

    def set(self, n: int):
        self.s.blockSignals(True)
        self.s.setValue(n)
        self.s.blockSignals(False)
        self.num.setText(f"{n} %")


def scroll(w: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.NoFrame)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    s.setWidget(w)
    w.setObjectName("epPage")
    return s


# ------------------------------------------------------------------------------------------ el look en los desplegables

def look_of(combo) -> str:
    """El look elegido en un desplegable de Events (un preset va en el dato; los de siempre, en el texto)."""
    return combo.currentData() or combo.currentText()


def set_look(combo, look: str, cfg_dir: str = "") -> bool:
    """Elige `look`. Un preset se añade al final de la lista, uno cada vez. False = ese preset ya no se encuentra."""
    look = look or "Natural"
    if not EP.is_preset(look):
        i = combo.findText(look)
        if i >= 0:
            combo.setCurrentIndex(i)
        _drop_others(combo, "")
        return i >= 0
    if EP.spec_of(look) is None and cfg_dir:
        EP.Library(cfg_dir).all()
    if EP.spec_of(look) is None:
        return False
    if combo.findData(look) < 0:
        combo.addItem(EP.label(look), look)
    combo.setCurrentIndex(combo.findData(look))
    _drop_others(combo, look)
    return True


def _drop_others(combo, look: str) -> None:
    for i in range(combo.count() - 1, -1, -1):
        d = combo.itemData(i)
        if EP.is_preset(d) and d != look:
            combo.removeItem(i)


# ------------------------------------------------------------------------------------------ la pantalla

class PhotoItem(QStyledItemDelegate):
    """Una foto con el preset que lleva debajo; las de Studio lo dicen."""
    SIZE = QSize(158, 128)

    def __init__(self, page):
        super().__init__(page)
        self.page = page

    def sizeHint(self, *_):
        return self.SIZE

    def paint(self, p, opt, index):
        ph = self.page.by_path.get(index.data(PATH))
        if ph is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(5, 4, -5, -4)
        pic = r.adjusted(0, 0, 0, -24)
        studio = self.page.retouched(ph)
        cover(p, pic, self.page.photo_picture(ph, studio), 7)
        sel = bool(opt.state & QStyle.State_Selected)
        if sel:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(OLD.tone(opt.widget)), 2))
            p.drawRoundedRect(pic, 7, 7)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(OLD.tone(opt.widget)))
            p.drawEllipse(QPointF(pic.right() - 10, pic.top() + 10), 7, 7)
            p.setPen(QColor(T.WHITE))
            p.drawText(QRectF(pic.right() - 17, pic.top() + 3, 14, 14), Qt.AlignCenter, "✓")
        p.setPen(QColor(T.TECH if studio else T.TEXT_SOFT))
        text = "Retocada en Studio" if studio else EP.label(ph.look or self.page.session_look())
        p.drawText(QRectF(r.x(), pic.bottom(), r.width(), 24), Qt.AlignCenter,
                   p.fontMetrics().elidedText(text, Qt.ElideRight, int(r.width())))
        p.restore()


class PresetsPage(QWidget):
    """La pantalla de Presets sobre la ventana de Events `m` (`app.Main`)."""
    closed = Signal()

    def __init__(self, m, cfg_dir: str):
        super().__init__()
        self.m, self.cfg = m, cfg_dir
        self.lib = EP.Library(cfg_dir)
        self.painter = Painter(self)
        self.painter.ready.connect(self._painted)
        self.section, self.cur_id, self.pct = "session", "", DEFAULT_PCT
        self.other = ""                       # «Lado a lado con otro»
        self.temp: EP.Preset | None = None    # uno que aún no se ha traído, mirándolo en grande
        self.photos3: list = []
        self._own3 = False                    # las ha elegido la persona
        self._folder, self._bases, self._base_lock = None, {}, threading.Lock()
        self.by_path, self._studio = {}, set()
        self.last: EP.Put | None = None
        self.incoming: list[EP.Incoming] = []
        self.pre: set = set()                 # elegidas en otro espacio, para «Solo en unas fotos…»
        self.setObjectName("epPage")
        self.setStyleSheet(QSS)
        self.setAcceptDrops(True)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_side())
        self.center, self.right = QStackedWidget(), QStackedWidget()
        self.right.setObjectName("epRight")
        self.right.setFixedWidth(290)
        h.addWidget(self.center, 1)
        h.addWidget(self.right)
        self.cards: dict[str, Card] = {}
        self.strip: dict[str, Card] = {}
        for name in PAGES:
            c, r = getattr(self, "_build_" + name)()
            self.center.addWidget(c)
            f = QFrame()
            f.setObjectName("epRight")
            v = QVBoxLayout(f)
            v.setContentsMargins(0, 0, 0, 0)
            v.addWidget(r)
            self.right.addWidget(f)
        self.page = "grid"

    def retone(self, _tone: str) -> None:
        """Con la letra nueva, las dos columnas necesitan más sitio."""
        self.side.setFixedWidth(OLD.wide(self, 196, 232, 252))
        self.right.setFixedWidth(OLD.wide(self, 290, 330, 350))

    # ------------------------------------------------------------------ sesión
    def folder(self) -> str:
        return self.m.src.text().strip()

    def session_look(self) -> str:
        return look_of(self.m.look_cb)

    def alive(self) -> list:
        return [p for p in self.m.photos if p.thumb and not p.error]

    def retouched(self, ph) -> bool:
        return os.path.basename(ph.path).lower() in self._studio

    def refresh(self) -> None:
        """Al abrir la pantalla o cambiar de sesión."""
        self._studio = EP.retouched_names(self.folder())
        self.by_path = {p.path: p for p in self.alive()}
        style = self.m.settings().style
        sig = (self.folder(), repr(sorted((k, str(v)) for k, v in style.items())),
               tuple((p.path, round(p.ev, 2), round(p.angle, 2)) for p in self.photos3))
        if self._folder is None or sig[0] != self._folder[0] or not all(p.path in self.by_path for p in self.photos3):
            self._own3, self.last, self.pre = False, None, set()
            if self._folder is None or sig[0] != self._folder[0]:
                event = EP.event_of_style(self.m.resolved_style()[0])
                self.section = event or "session"
        if not self._own3:
            self.photos3 = EP.samples([p for p in self.alive() if not self.retouched(p)]) or EP.samples(self.alive())
        if sig != self._folder:
            self._folder = sig
            self._new_photos()
        self.lib.reload()
        self._fill_nav()
        self.show_section(self.section)

    def _new_photos(self) -> None:
        with self._base_lock:
            self._bases.clear()
        self.painter.clear()
        for i, w in enumerate(self.minis):
            w.setPixmap(self._mini(i))

    def theme_changed(self) -> None:
        for i, w in enumerate(self.minis):            # sin foto, el hueco es del color del aspecto
            w.setPixmap(self._mini(i))

    def _mini(self, i: int) -> QPixmap:
        pm = self.m.thumb_pixmap(self.photos3[i]) if i < len(self.photos3) else None
        out = QPixmap(40, 26)
        out.fill(QColor(T.SURFACE_2))
        if pm is not None:
            p = QPainter(out)
            cover(p, QRectF(0, 0, 40, 26), pm)
            p.end()
        return out

    # ------------------------------------------------------------------ fotos con su preset (en el hilo del pintor)
    def _base(self, ph, side: int, style: dict) -> np.ndarray:
        """La foto como la deja EVENTS, sin look (con su exposición, su color de sesión y su giro)."""
        k = (ph.path, side)
        with self._base_lock:
            if k in self._bases:
                return self._bases[k]
        import sys
        a = sys.modules[type(self.m).__module__].render_preview(ph, style).astype(np.float32) / 255
        with self._base_lock:
            for s in (SMALL, BIG):
                self._bases[(ph.path, s)] = fit(a, s)
            return self._bases[k]

    def _style(self) -> dict:
        return dict(self.m.settings().style, _no_look=True, _adj=None, bw=False)

    def picture(self, preset, i: int, side: int = SMALL, pct: int | None = None) -> QPixmap | None:
        """La foto de prueba `i` con el preset (None = tal como está)."""
        if i >= len(self.photos3) or (preset is not None and not preset.spec and preset.kind not in ("style", "session")):
            return QPixmap()
        ph, style = self.photos3[i], self._style()
        pct = self.pct if pct is None else pct
        sig = ("" if preset is None else preset.id if not preset.spec else EP.signature(preset.spec), pct if preset else 0)

        def make():
            if preset is not None and not preset.spec:
                return self._not_color(preset, ph, side)
            a = self._base(ph, side, style)
            return a if preset is None else EP.apply_spec(a, preset.spec, pct, seed=ph.dhash & 0xFFFFFFFF)
        return self.painter.image((ph.path, side, *sig), make)

    def _not_color(self, preset, ph, side):
        """Un estilo aprendido o unos ajustes de sesión: la foto con su estilo entero."""
        import sys

        import styles as ST
        d = preset.data
        if preset.kind == "session":
            style = dict(ST.all_styles(self.cfg).get(d.get("style"), ST.BASE))
            if d.get("lut"):
                style.update(cube=d["lut"], cube_strength=float(d.get("lutk", 100)) / 100)
            if d.get("look"):
                style["look"] = d["look"]
        else:
            style = dict(d)
        a = sys.modules[type(self.m).__module__].render_preview(ph, dict(style, _adj=None)).astype(np.float32) / 255
        return fit(a, side)

    def photo_picture(self, ph, studio: bool) -> QPixmap | None:
        """Miniatura de una foto de la sesión con el preset que lleva."""
        look = "" if studio else ph.look or self.session_look()
        if not look or look == "Natural":
            return self.m.thumb_pixmap(ph)
        import engine as E

        def make():
            a = cv2.imdecode(np.frombuffer(ph.thumb, np.uint8), cv2.IMREAD_COLOR)[..., ::-1].astype(np.float32) / 255
            return E.apply_look(a, look, seed=ph.dhash & 0xFFFFFFFF)
        return self.painter.image((ph.path, "mini", look), make)

    def _painted(self, key) -> None:
        if key[1] == "mini":
            self.plist.viewport().update()
        else:
            for c in (*self.cards.values(), *self.strip.values(), self.side_cur, *self.big_cur, *self.thumbs):
                c.update()

    # ------------------------------------------------------------------ columna de la izquierda
    def _build_side(self) -> QWidget:
        f = QFrame()
        f.setObjectName("epSide")
        f.setFixedWidth(196)
        self.side = f
        v = QVBoxLayout(f)
        v.setContentsMargins(10, 12, 10, 12)
        v.setSpacing(2)
        v.addWidget(btn("‹ Volver a las fotos", self.close_page, "flat", "Volver a la revisión (Esc)"), 0, Qt.AlignLeft)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar un preset")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda t: self.show_section(self.section))
        v.addWidget(self.search)
        v.addSpacing(6)
        self.nav_group, self.nav = QButtonGroup(self), {}
        for k, name in (("session", "Para esta sesión"), ("favorites", "Favoritos"), ("recents", "Recientes"),
                        ("mine", "Los míos"), (None, "Por evento"), *EP.EVENTS.items()):
            if k is None:
                v.addSpacing(8)
                v.addWidget(lbl(name.upper(), "epCap"))
                continue
            b = QPushButton(name)
            b.setObjectName("epNav")
            b.setCheckable(True)
            hb = QHBoxLayout(b)
            hb.setContentsMargins(0, 0, 8, 0)
            hb.addStretch(1)
            b.count = lbl("", "epSub", False)
            b.count.setAttribute(Qt.WA_TransparentForMouseEvents)
            hb.addWidget(b.count)
            b.setMinimumHeight(30)
            b.clicked.connect(lambda _=False, k=k: (self.search.clear(), self.show_section(k)))
            self.nav_group.addButton(b)
            self.nav[k] = b
            v.addWidget(b)
        v.addStretch(1)
        v.addWidget(btn("Importar…", self.open_import, tip="Presets de Lightroom (.xmp, .lrtemplate) y colores .cube"))
        return f

    def _fill_nav(self) -> None:
        n = self.lib.counts(EP.event_of_style(self.m.resolved_style()[0]))
        for k, b in self.nav.items():
            b.count.setText(str(n[k]) if n[k] else "")

    def close_page(self) -> None:
        self.closed.emit()

    def go(self, page: str) -> None:
        self.page = page
        i = PAGES.index(page)
        self.center.setCurrentIndex(i)
        self.right.setCurrentIndex(i)

    # ------------------------------------------------------------------ 1 · la rejilla
    def _build_grid(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 14, 18, 0)
        v.setSpacing(8)
        h = QHBoxLayout()
        t = QVBoxLayout()
        self.g_title, self.g_sub = lbl("", "epTitle"), lbl("", "epSub")
        t.addWidget(self.g_title)
        t.addWidget(self.g_sub)
        h.addLayout(t, 1)
        h.addWidget(lbl("Tus fotos:", "epSub", False))
        self.minis = [QLabel() for _ in range(3)]
        for x in self.minis:
            x.setFixedSize(40, 26)
            h.addWidget(x)
        h.addWidget(btn("Cambiar", self.choose_photos, tip="Elegir otras tres fotos para probar los presets"))
        v.addLayout(h)
        body = QWidget()
        self.g_lay = QGridLayout(body)
        self.g_lay.setContentsMargins(0, 0, 8, 14)
        self.g_lay.setSpacing(12)
        self.g_scroll = scroll(body)
        v.addWidget(self.g_scroll, 1)

        r = QWidget()
        rv = QVBoxLayout(r)
        rv.setContentsMargins(16, 14, 16, 14)
        rv.setSpacing(10)
        self.r_name, self.r_star, head = self._head()
        rv.addLayout(head)
        self.r_desc = lbl("", "epSub")
        rv.addWidget(self.r_desc)
        self.side_cur = Curtain(lambda: self._pair(2))
        self.side_cur.setFixedHeight(190)
        rv.addWidget(self.side_cur)
        self.k_grid = Intensity()
        self.k_grid.changed.connect(self.set_pct)
        rv.addWidget(self.k_grid)
        rv.addWidget(lbl("QUÉ HACE", "epCap"))
        self.r_what = lbl("")
        rv.addWidget(self.r_what)
        self.r_missing = note("Hay cosas que no se han podido traer", "", "warn")
        rv.addWidget(self.r_missing)
        rv.addWidget(note("Lo tuyo no se toca", "La luz de cada foto, el recorte y lo que retocaste en Studio siguen igual.",
                          "ok"))
        rv.addStretch(1)
        self.b_all = btn("", self.put_all, "primary")
        self.b_some = btn("Solo en unas fotos…", self.open_parts)
        self.b_big = btn("Verlo en grande", self.open_big)
        self.b_undo = btn("Deshacer lo último", self.undo_last, "flat")
        for b in (self.b_all, self.b_some, self.b_big, self.b_undo):
            rv.addWidget(b)
        return w, scroll(r)

    def _head(self):
        h = QHBoxLayout()
        name = lbl("", "epTitle")
        star = btn("☆", lambda: self.toggle_star(self.cur_id), "flat", "Favorito")
        star.setFixedWidth(34)
        h.addWidget(name, 1)
        h.addWidget(star)
        return name, star, h

    def shown(self) -> list:
        q = self.search.text().strip()
        if q:
            return self.lib.search(q)
        event = EP.event_of_style(self.m.resolved_style()[0])
        return {"session": lambda: self.lib.for_session(event, 12), "favorites": self.lib.favorites,
                "recents": self.lib.recents, "mine": self.lib.mine}.get(self.section,
                                                                       lambda: self.lib.by_event(self.section))()

    def show_section(self, key: str) -> None:
        self.section = key if key in self.nav else "session"
        self.nav[self.section].setChecked(True)
        self.temp = None
        if self.section == "mine" and not self.search.text().strip():
            self._fill_mine()
            return self.go("mine")
        items = [p for p in self.shown() if p.spec]
        clear(self.g_lay)
        self.cards = {}
        for p in items:
            c = Card(p, self.picture)
            c.chosen.connect(self.pick)
            c.opened.connect(lambda i: (self.pick(i), self.open_big()))
            c.starred.connect(self.toggle_star)
            self.cards[p.id] = c
        self._place_cards()
        q = self.search.text().strip()
        self.g_title.setText(f"Buscar «{q}»" if q else self.nav[self.section].text())
        n = len(items)
        words = f"{n} preset{'s' if n != 1 else ''}. "
        if not self.photos3:
            words += "Analiza la sesión para verlos sobre tus fotos."
        elif not n:
            words = {"favorites": "Marca la estrella de un preset y saldrá aquí.",
                     "recents": "Aquí salen los que vas usando."}.get(self.section, "No hay ninguno con eso.")
        else:
            words += "Se ven sobre una foto clara, una oscura y una con caras." if not self._own3 else \
                "Se ven sobre las fotos que has elegido."
        self.g_sub.setText(words)
        if self.cur_id not in self.cards and items:
            now = EP.parse(self.session_look())[0] if EP.is_preset(self.session_look()) else "look:" + self.session_look()
            self.cur_id = now if now in self.cards else items[0].id
        self.go("grid")
        self._sync()

    def _place_cards(self) -> None:
        cols = max(1, (self.g_scroll.viewport().width() + 4) // 200)
        self._cols = cols
        for i in range(16):
            self.g_lay.setColumnStretch(i, 1 if i < cols else 0)
            self.g_lay.setRowStretch(i, 0)
        for i, c in enumerate(self.cards.values()):
            self.g_lay.addWidget(c, i // cols, i % cols)
        self.g_lay.setRowStretch(len(self.cards) // cols + 1, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.cards and max(1, (self.g_scroll.viewport().width() + 4) // 200) != getattr(self, "_cols", 0):
            QTimer.singleShot(0, self, self._place_cards)

    def current(self) -> EP.Preset | None:
        return self.temp or self.lib.get(self.cur_id)

    def pick(self, pid: str) -> None:
        self.cur_id, self.temp = pid, None
        self._sync()

    def set_pct(self, n: int) -> None:
        self.pct = n
        for k in (self.k_grid, self.k_big):
            k.set(n)
        for c in (*self.cards.values(), *self.strip.values(), self.side_cur, *self.big_cur):
            c.update()
        self._sync()

    def toggle_star(self, pid: str) -> None:
        if self.lib.get(pid) is None:
            return
        self.lib.set_favorite(pid, not self.lib.is_favorite(pid))
        self._fill_nav()
        self._sync()

    def _pair(self, i: int, side: int = SMALL * 2):
        p = self.current()
        if p is None:
            return None, None
        side = BIG if side > SMALL else side
        other = self.lib.get(self.other) if self.other and self.page == "big" and self._how == "side" else None
        return self.picture(other, i, side), self.picture(p, i, side)

    def _sync(self) -> None:
        """Lo elegido, en todas partes."""
        p = self.current()
        fav = bool(p) and self.lib.is_favorite(p.id)
        for cards in (self.cards, self.strip):
            for pid, c in cards.items():
                c.mark(bool(p) and pid == p.id, self.lib.is_favorite(pid))
        for name, star in ((self.r_name, self.r_star), (self.b_name, self.b_star)):
            name.setText(p.name if p else "Elige un preset")
            star.setText("★" if fav else "☆")
            star.setEnabled(bool(p) and self.temp is None)
        self.r_desc.setText(p.desc if p else "")
        self.r_what.setText(what_it_does(p.spec) if p and p.spec else "")
        self.r_missing.setVisible(bool(p and p.missing))
        self.r_missing.body.setText("Falta: " + ", ".join(p.missing) + "." if p and p.missing else "")
        n = sum(1 for x in self.alive() if not self.retouched(x))
        text = f"Ponerlo en las {n} fotos" if n != 1 else "Ponerlo en la foto"
        for b in (self.b_all, self.b_all2):
            b.setText(text)
            b.setEnabled(bool(p and p.spec and n and self.temp is None))
        for b in (self.b_some, self.b_some2, self.b_big):
            b.setEnabled(bool(p and p.spec and n and self.temp is None))
        for b in (self.b_undo, self.b_undo2):
            b.setVisible(self.last is not None)
        self.side_cur.update()
        if self.page == "big":
            self._sync_big()
        if self.page == "parts":
            self._sync_parts()

    # ------------------------------------------------------------------ elegir otras tres fotos
    def choose_photos(self) -> None:
        got = self._ask_photos()
        if got:
            self.photos3, self._own3 = got[:3], True
            self._folder = (*self._folder[:2], tuple((p.path, round(p.ev, 2), round(p.angle, 2)) for p in self.photos3))
            self._new_photos()
            page = self.page
            if page == "grid":
                self.show_section(self.section)
            self._sync()

    def _ask_photos(self) -> list:
        d = QDialog(self)
        d.setWindowTitle("Fotos para probar los presets")
        d.resize(720, 520)
        v = QVBoxLayout(d)
        v.addWidget(lbl("Elige hasta tres. Lo mejor es una con mucho blanco, una de noche y una con caras."))
        lw = QListWidget()
        lw.setViewMode(QListWidget.IconMode)
        lw.setResizeMode(QListWidget.Adjust)
        lw.setMovement(QListWidget.Static)
        lw.setUniformItemSizes(True)
        lw.setIconSize(QSize(150, 104))
        lw.setSelectionMode(QAbstractItemView.MultiSelection)
        for p in self.alive():
            it = QListWidgetItem(p.name)
            it.setData(PATH, p.path)
            it.setSizeHint(QSize(162, 128))
            lw.addItem(it)
        lw.setItemDelegate(_Icons(self, lw))

        def few():
            for it in lw.selectedItems()[:-3] if len(lw.selectedItems()) > 3 else ():
                it.setSelected(False)
        lw.itemSelectionChanged.connect(few)
        v.addWidget(lw, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Usar estas")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        v.addWidget(bb)
        return [self.by_path[i.data(PATH)] for i in lw.selectedItems()] if d.exec() else []

    # ------------------------------------------------------------------ 2 · verlo en grande
    def _build_big(self):
        w = QWidget()
        w.setObjectName("epPage")
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 14, 18, 12)
        v.setSpacing(10)
        h = QHBoxLayout()
        t = QVBoxLayout()
        t.addWidget(lbl("Verlo en grande", "epTitle"))
        self.big_sub = lbl("", "epSub")
        t.addWidget(self.big_sub)
        h.addLayout(t, 1)
        self.b_back = btn("‹ Volver a los presets", self.back_from_big)
        h.addWidget(self.b_back)
        v.addLayout(h)
        three = QHBoxLayout()
        three.setSpacing(6)
        self.big_cur = [Curtain(lambda i=i: self._pair(i, BIG), i == 0) for i in range(3)]
        for c in self.big_cur:
            c.moved.connect(lambda x: [o.set_pos(x) for o in self.big_cur])
        three.addWidget(self.big_cur[0], 2)
        col = QVBoxLayout()
        col.setSpacing(6)
        col.addWidget(self.big_cur[1])
        col.addWidget(self.big_cur[2])
        three.addLayout(col, 1)
        v.addLayout(three, 1)
        row = QWidget()
        self.s_lay = QHBoxLayout(row)
        self.s_lay.setContentsMargins(0, 0, 0, 0)
        self.s_lay.setSpacing(8)
        self.s_area = QScrollArea()
        self.s_area.setWidgetResizable(True)
        self.s_area.setFrameShape(QFrame.NoFrame)
        self.s_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.s_area.setWidget(row)
        row.setObjectName("epPage")
        self.s_area.setFixedHeight(112)
        v.addWidget(self.s_area)

        r = QWidget()
        rv = QVBoxLayout(r)
        rv.setContentsMargins(16, 14, 16, 14)
        rv.setSpacing(10)
        self.b_name, self.b_star, head = self._head()
        rv.addLayout(head)
        self.big_pos = lbl("", "epSub")
        rv.addWidget(self.big_pos)
        self.k_big = Intensity()
        self.k_big.changed.connect(self.set_pct)
        rv.addWidget(self.k_big)
        rv.addWidget(lbl("Al 0 % queda tu foto tal como estaba.", "epSub"))
        rv.addWidget(lbl("CÓMO SE VE", "epCap"))
        import ui as UI
        self.how_group, self.how_b, self._how = QButtonGroup(self), {}, "curtain"
        for k, text in (("curtain", "Con cortina"), ("after", "Solo después"), ("side", "Lado a lado con otro")):
            b = UI.chip(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: self.set_how(k))
            self.how_group.addButton(b)
            self.how_b[k] = b
        self.how_b["curtain"].setChecked(True)
        rv.addWidget(UI.flow(list(self.how_b.values())))
        self.b_other = btn("", self._other_menu)
        rv.addWidget(self.b_other)
        rv.addWidget(lbl("LAS TRES FOTOS", "epCap"))
        rv.addWidget(lbl("Las elige solas para que veas lo difícil: blancos, noche y piel."))
        rv.addWidget(btn("Elegir otras…", self.choose_photos))
        rv.addStretch(1)
        self.b_all2 = btn("", self.put_all, "primary")
        self.b_some2 = btn("Solo en unas fotos…", self.open_parts)
        self.b_undo2 = btn("Deshacer lo último", self.undo_last, "flat")
        for b in (self.b_all2, self.b_some2, self.b_undo2):
            rv.addWidget(b)
        return w, scroll(r)

    def open_big(self) -> None:
        if self.current() is None or not self.photos3:
            return
        clear(self.s_lay)
        self.strip = {}
        for p in [] if self.temp else [x for x in self.shown() if x.spec]:
            c = Card(p, lambda q, i: self.picture(q, 0), small=True, star=False)
            c.setFixedWidth(104)
            c.chosen.connect(self.pick)
            self.strip[p.id] = c
            self.s_lay.addWidget(c)
        self.s_lay.addStretch(1)
        self.s_area.setVisible(bool(self.strip))
        self.b_back.setText("‹ Volver a importar" if self.temp else "‹ Volver a los presets")
        for i, c in enumerate(self.big_cur):
            c.setVisible(i < len(self.photos3))
        self.go("big")
        self._sync()

    def back_from_big(self) -> None:
        if self.temp:
            self.temp = None
            return self.go("import")
        self.go("grid")
        self._sync()

    def set_how(self, k: str) -> None:
        self._how = k
        self.how_b[k].setChecked(True)
        if k == "side" and (not self.other or self.other == self.cur_id):
            self.other = next((i for i in self.strip if i != self.cur_id), "")
        self._sync()

    def _other_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("La foto sin preset", lambda: self._set_other(""))
        for p in self.shown():
            if p.spec and p.id != self.cur_id:
                menu.addAction(p.name, lambda p=p: self._set_other(p.id))
        menu.exec(self.b_other.mapToGlobal(self.b_other.rect().bottomLeft()))

    def _set_other(self, pid: str) -> None:
        self.other = pid
        self._sync()

    def _sync_big(self) -> None:
        p, o = self.current(), self.lib.get(self.other) if self.other else None
        names = (o.name if o else "Antes", p.name if p else "") if self._how == "side" else ("Antes", "Después")
        for c in self.big_cur:
            c.set_mode(self._how, names)
        self.b_other.setVisible(self._how == "side")
        self.b_other.setText(f"Con: {o.name if o else 'la foto sin preset'} ▾")
        self.big_sub.setText({"curtain": "Mueve la cortina en una foto y se mueve en las tres.", "after": "Con el preset puesto.",
                              "side": "El otro a la izquierda y este a la derecha."}[self._how])
        ids = list(self.strip)
        self.big_pos.setText(f"{ids.index(self.cur_id) + 1} de {len(ids)}" if self.cur_id in ids and not self.temp else "")

    # ------------------------------------------------------------------ 3 · un preset para cada parte
    def _build_parts(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 14, 18, 12)
        v.setSpacing(8)
        h = QHBoxLayout()
        t = QVBoxLayout()
        t.addWidget(lbl("Un preset para cada parte", "epTitle"))
        t.addWidget(lbl("Debajo de cada foto pone cuál lleva. Elige varias con Mayús o Ctrl.", "epSub"))
        h.addLayout(t, 1)
        h.addWidget(btn("‹ Volver a los presets", lambda: self.show_section(self.section)))
        v.addLayout(h)
        self.p_chips = QHBoxLayout()
        self.p_chips.setSpacing(6)
        v.addLayout(self.p_chips)
        self.plist = QListWidget()
        self.plist.setViewMode(QListWidget.IconMode)
        self.plist.setResizeMode(QListWidget.Adjust)
        self.plist.setMovement(QListWidget.Static)
        self.plist.setUniformItemSizes(True)
        self.plist.setFrameShape(QFrame.NoFrame)
        self.plist.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.plist.setItemDelegate(PhotoItem(self))
        self.plist.itemSelectionChanged.connect(self._selected)
        v.addWidget(self.plist, 1)
        self.p_total = lbl("", "epText")
        v.addWidget(self.p_total)

        r = QWidget()
        rv = QVBoxLayout(r)
        rv.setContentsMargins(16, 14, 16, 14)
        rv.setSpacing(8)
        self.p_cap = lbl("", "epCap")
        rv.addWidget(self.p_cap)
        self.where, self.where_b = "pick", {}
        g = QButtonGroup(self)
        for k in ("all", "part", "pick"):
            b = QPushButton()
            b.setObjectName("epRadio")
            b.setCheckable(True)
            b.setMinimumHeight(48)
            b.clicked.connect(lambda _=False, k=k: self.set_where(k))
            g.addButton(b)
            self.where_b[k] = b
            rv.addWidget(b)
        self.p_pct = Intensity()
        self.p_pct.changed.connect(self.set_pct)
        rv.addWidget(self.p_pct)
        rv.addWidget(lbl("SI YA TIENEN OTRO", "epCap"))
        import ui as UI
        self.c_replace, self.c_leave = UI.chip("Cambiarlo"), UI.chip("Dejarlas")
        g2 = QButtonGroup(self)
        for b in (self.c_replace, self.c_leave):
            b.setCheckable(True)
            g2.addButton(b)
            b.clicked.connect(lambda *_: self._sync_parts())
        self.c_replace.setChecked(True)
        rv.addWidget(UI.flow([self.c_replace, self.c_leave]))
        self.p_studio = note(" ", "Se quedan como están.", "warn")
        rv.addWidget(self.p_studio)
        rv.addStretch(1)
        self.p_go = btn("", self.put_some, "primary")
        rv.addWidget(self.p_go)
        self.p_undo = btn("Deshacer lo último", self.undo_last, "flat")
        rv.addWidget(self.p_undo)
        rv.addWidget(lbl("Se puede deshacer. Tus originales no cambian.", "epSub"))
        return w, scroll(r)

    def open_parts(self) -> None:
        if self.current() is None:
            return
        self.parts = EP.parts(self.alive())
        clear(self.p_chips)
        self.part, self.part_b = -1, []
        import ui as UI
        g = self._part_group = QButtonGroup(self)
        for i, text in enumerate(["Todas"] + [p["name"] for p in self.parts][:8]):
            b = UI.chip(text)
            b.setCheckable(True)
            b.setChecked(i == 0)
            g.addButton(b)
            b.clicked.connect(lambda _=False, i=i: self.set_part(i - 1))
            self.part_b.append(b)
            self.p_chips.addWidget(b)
        self.p_chips.addStretch(1)
        self.p_pct.set(self.pct)
        self.set_part(-1)
        self.go("parts")
        self.set_where("pick")
        for i in range(self.plist.count()):             # las que ya venían elegidas de un espacio (`open_for`)
            it = self.plist.item(i)
            it.setSelected(os.path.normcase(it.data(PATH)) in self.pre)

    def set_part(self, i: int) -> None:
        """Enseña un momento de la sesión (−1 = todas)."""
        self.part = i
        self.part_b[i + 1].setChecked(True) if i + 1 < len(self.part_b) else None
        self.plist.blockSignals(True)
        self.plist.clear()
        for ph in self.alive() if i < 0 else self.parts[i]["photos"]:
            it = QListWidgetItem()
            it.setData(PATH, ph.path)
            it.setSizeHint(PhotoItem.SIZE)
            it.setToolTip(ph.name)
            self.plist.addItem(it)
        self.plist.blockSignals(False)
        if self.where == "part" and i < 0:
            self.where = "pick"
        self._sync_parts()

    def set_where(self, k: str) -> None:
        self.where = k
        if k == "part" and self.part < 0:
            menu = QMenu(self)
            for i, p in enumerate(self.parts):
                menu.addAction(f"{p['name']} · {_photos(len(p['photos']))}", lambda i=i: self.set_part(i))
            menu.exec(self.where_b["part"].mapToGlobal(self.where_b["part"].rect().bottomLeft()))
            if self.part < 0:
                self.where = "pick"
        self._sync_parts()

    def _selected(self) -> None:
        if self.plist.selectedItems():
            self.where = "pick"
        self._sync_parts()

    def _target(self) -> list | None:
        if self.where == "all":
            return None
        if self.where == "part" and self.part >= 0:
            return self.parts[self.part]["photos"]
        return [self.by_path[i.data(PATH)] for i in self.plist.selectedItems()]

    def _plan(self) -> EP.Put:
        return EP.plan(self.alive(), self.current().look(self.pct), self._target(), self.c_replace.isChecked(), self.retouched)

    def _sync_parts(self) -> None:
        p = self.current()
        if p is None or not p.spec or not hasattr(self, "parts"):
            return
        self.where_b[self.where].setChecked(True)
        self.p_cap.setText(f"PONER «{p.name.upper()}» EN")
        sel = len(self.plist.selectedItems())
        part = self.parts[self.part]["name"] if self.part >= 0 else "Elígelo por la hora"
        self.where_b["all"].setText(f"Toda la sesión\n{_photos(len(self.alive()))}")
        self.where_b["part"].setText(f"Un momento\n{part}")
        self.where_b["part"].setEnabled(len(self.parts) > 1)
        self.where_b["pick"].setText(f"Las que he elegido\n{_photos(sel) if sel else 'Ninguna todavía'}")
        pl = self._plan()
        n, st = len(pl.targets), len(pl.studio)
        self.p_studio.setVisible(st > 0)
        self.p_studio.findChildren(QLabel)[0].setText(f"{st} la{'s' if st != 1 else ''} retocaste en Studio o en Edits")
        self.p_studio.body.setText(f"Se queda{'n' if st != 1 else ''} como está{'n' if st != 1 else ''}. No cuenta"
                                   f"{'n' if st != 1 else ''} en el total.")
        self.p_go.setText(f"Ponerlo en {_photos(n)}" if n else "Elige las fotos")
        self.p_go.setEnabled(n > 0)
        self.p_undo.setVisible(self.last is not None)
        use = EP.usage(self.alive(), self.session_look(), self.retouched)
        self.p_total.setText("     ".join(f"{name}  {_photos(k)}" for name, k in use[:8]))
        self.plist.viewport().update()

    # ------------------------------------------------------------------ poner y deshacer
    def put_all(self) -> None:
        p = self.current()
        if p and p.spec and self.alive():
            self._put(EP.plan(self.alive(), p.look(self.pct), None, True, self.retouched), p)

    def put_some(self) -> None:
        p = self.current()
        pl = self._plan()
        if pl.targets:
            self._put(pl, p)

    def _put(self, pl: EP.Put, p) -> None:
        after = EP.put(pl, self.session_look())
        EP.forget_exports(self.m.out_dir(), pl.targets)
        self.last = pl
        self.m._ev_undo.append(("preset", pl, None))
        self.lib.note_used(p.id)
        self._changed(after)
        n = len(pl.targets)
        extra = f" {len(pl.studio)} de Studio se quedan como están." if pl.studio else ""
        self._say(f"«{p.name}» puesto en {_photos(n)}.{extra} Se puede deshacer.")

    def undo_last(self) -> None:
        if self.last is None:
            return
        self.undo_put(self.last)

    def undo_put(self, pl: EP.Put) -> None:
        look = EP.undo(pl, self.m.photos)
        EP.forget_exports(self.m.out_dir(), pl.targets)
        self.m._ev_undo[:] = [u for u in self.m._ev_undo if u[1] is not pl]
        self.last = next((u[1] for u in reversed(self.m._ev_undo) if u[0] == "preset"), None)
        self._changed(look)
        self._say("Deshecho.")

    def _changed(self, session_look: str) -> None:
        self.m.set_session_look(session_look)
        self._fill_nav()
        self._sync()

    def _say(self, text: str) -> None:
        self.m.status.setText(text)
        self.g_sub.setText(text)

    # ------------------------------------------------------------------ 5 · importar
    def _build_import(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(8)
        h = QHBoxLayout()
        t = QVBoxLayout()
        t.addWidget(lbl("Importar presets", "epTitle"))
        t.addWidget(lbl("De Lightroom (.xmp y .lrtemplate) y colores en archivo .cube. Suéltalos aquí o elígelos.", "epSub"))
        h.addLayout(t, 1)
        h.addWidget(btn("Elegir archivos…", self.pick_files))
        v.addLayout(h)
        body = QWidget()
        self.i_lay = QVBoxLayout(body)
        self.i_lay.setContentsMargins(0, 0, 6, 0)
        self.i_lay.setSpacing(8)
        v.addWidget(scroll(body), 1)
        self.thumbs: list = []

        r = QWidget()
        rv = QVBoxLayout(r)
        rv.setContentsMargins(16, 14, 16, 14)
        rv.setSpacing(9)
        rv.addWidget(lbl("GUARDARLOS EN", "epCap"))
        rv.addWidget(lbl("Los míos ›", "epSub"))
        self.i_folder = QLineEdit()
        self.i_folder.setPlaceholderText("Nombre del grupo (opcional)")
        rv.addWidget(self.i_folder)
        rv.addWidget(lbl("TAMBIÉN EN", "epCap"))
        import ui as UI
        self.i_events = {}
        for k, name in EP.EVENTS.items():
            if k != "bn":                                     # un blanco y negro se reconoce solo
                b = self.i_events[k] = UI.chip(name)
                b.setCheckable(True)
        rv.addWidget(UI.flow(list(self.i_events.values())))
        self.i_light_cap = lbl("¿TRAÍAN SU PROPIA LUZ?", "epCap")
        rv.addWidget(self.i_light_cap)
        self.i_light = QCheckBox("Quitar el «más claro» o «más oscuro»")
        self.i_light.setChecked(True)
        rv.addWidget(self.i_light)
        self.i_light_note = lbl("EVENTS ya ajusta la luz de cada foto.", "epSub")
        rv.addWidget(self.i_light_note)
        rv.addWidget(note("Tus archivos no se tocan", "Se guarda una copia dentro de PhootFlow.", "ok"))
        rv.addStretch(1)
        self.i_go = btn("", self.bring, "primary")
        rv.addWidget(self.i_go)
        rv.addWidget(btn("Cancelar", self.cancel_import))
        return w, scroll(r)

    def open_import(self) -> None:
        self.temp = None
        self._fill_import()
        self.go("import")

    def pick_files(self) -> None:
        got = self._ask_files()
        if got:
            self.add_files(got)

    def _ask_files(self) -> list[str]:
        return QFileDialog.getOpenFileNames(self, "Elegir presets", "", "Presets y colores (*.xmp *.lrtemplate *.cube *.json)")[0]

    def add_files(self, paths) -> None:
        have = {i.path for i in self.incoming}
        self.incoming += [EP.inspect(p) for p in EP.expand(paths) if p not in have]
        self._fill_import()
        self.go("import")

    def _fill_import(self) -> None:
        clear(self.i_lay)
        self.thumbs = []
        for it in self.incoming:
            self.i_lay.addWidget(self._incoming_row(it))
        n = sum(i.state != "bad" for i in self.incoming)
        drop = lbl("Suelta más presets, o una carpeta entera" if self.incoming else
                   "Suelta aquí tus presets, o una carpeta entera", "epDrop")
        drop.setAlignment(Qt.AlignCenter)
        drop.setMinimumHeight(150)
        self.i_lay.addWidget(drop, 1)
        light = any(i.own_light for i in self.incoming)
        for w in (self.i_light_cap, self.i_light, self.i_light_note):
            w.setVisible(light)
        self.i_go.setText("Traer el que se puede leer" if n == 1 and len(self.incoming) > 1 else
                          "Traer el preset" if n == 1 else f"Traer los {n}" if n else "Traer")
        self.i_go.setEnabled(n > 0)

    def _incoming_row(self, it: EP.Incoming) -> QFrame:
        file = os.path.basename(it.path)
        where = "De Lightroom" if it.path.lower().endswith((".xmp", ".lrtemplate")) else "De un archivo .cube" \
            if it.state == "color" else "De PhootFlow"
        k = len(it.missing)
        tag, text = {"full": ("traído entero", f"{where} · {file}"),
                     "partial": (f"falta{'n' if k != 1 else ''} {k} ajuste{'s' if k != 1 else ''}",
                                 "No se ha podido traer: " + ", ".join(it.missing) + "."),
                     "color": ("es solo un color", f"{where}. Cambia el color; no lleva contraste, grano ni nitidez por separado."),
                     "bad": ("no se puede leer", f"{it.why}. No se trae nada de él.")}[it.state]
        color = {"full": T.OK, "bad": T.DANGER}.get(it.state, T.WARN)
        p = EP.Preset("nuevo:" + it.path, it.name, "studio", (), text, it.spec, missing=it.missing) if it.spec else None
        see = [("Ver sin ellos", lambda: self._see(p))] if it.state == "partial" and self.photos3 else []
        return self._row(p, it.name, tag, color, text, see, it.state)

    def _see(self, p) -> None:
        self.temp = p
        self.open_big()

    def _row(self, p, name, tag, color, text, buttons, st="") -> QFrame:
        f = QFrame()
        f.setObjectName("epRow")
        f.setProperty("st", st)
        h = QHBoxLayout(f)
        h.setContentsMargins(9, 9, 11, 9)
        h.setSpacing(11)
        t = Curtain(lambda: (None, self.picture(p, 0)) if p else (None, None))
        t.set_mode("after", ("", ""))
        t.paintEvent = lambda e, t=t: self._paint_thumb(t)
        t.setFixedSize(96, 62)
        t.setFocusPolicy(Qt.NoFocus)
        self.thumbs.append(t)
        h.addWidget(t)
        v = QVBoxLayout()
        v.setSpacing(3)
        top = QHBoxLayout()
        a = lbl(name, wrap=False)
        a.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600; font-size: 13px;")
        top.addWidget(a)
        if tag:
            b = lbl(tag, "epSub" if color else "epTag", False)
            if color:
                b.setStyleSheet(f"color: {color};")
            top.addWidget(b)
        top.addStretch(1)
        v.addLayout(top)
        v.addWidget(lbl(text, "epSub"))
        h.addLayout(v, 1)
        for text_, fn in buttons:
            h.addWidget(btn(text_, fn))
        return f

    @staticmethod
    def _paint_thumb(t) -> None:
        q = QPainter(t)
        q.setRenderHint(QPainter.Antialiasing)
        pm = t.get()[1]
        cover(q, QRectF(t.rect()), pm, 7)
        if pm is None or pm.isNull():
            q.setPen(QColor(T.FAINT))
            q.drawText(t.rect(), Qt.AlignCenter, "?")

    def bring(self) -> None:
        ev = [k for k, b in self.i_events.items() if b.isChecked()]
        got = self.lib.bring(self.incoming, ev, self.i_folder.text(), self.i_light.isChecked())
        self.incoming = []
        self._fill_nav()
        self.cur_id = next((i for i in got if self.lib.get(i)), self.cur_id)
        self.show_section("mine")
        self._say(f"{len(got)} preset{'s' if len(got) != 1 else ''} en Los míos." if got else "")

    def cancel_import(self) -> None:
        self.incoming = []
        self.show_section(self.section)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and EP.expand(u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()

    # ------------------------------------------------------------------ 6 · los míos
    def _build_mine(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(18, 14, 18, 12)
        v.setSpacing(8)
        v.addWidget(lbl("Los míos", "epTitle"))
        v.addWidget(lbl("Todo lo que has guardado, traído o aprendido, junto.", "epSub"))
        self.m_chips = QHBoxLayout()
        self.m_chips.setSpacing(6)
        v.addLayout(self.m_chips)
        body = QWidget()
        self.m_lay = QVBoxLayout(body)
        self.m_lay.setContentsMargins(0, 0, 6, 0)
        self.m_lay.setSpacing(8)
        v.addWidget(scroll(body), 1)
        self.m_event, self.rows = "", {}

        r = QWidget()
        rv = QVBoxLayout(r)
        rv.setContentsMargins(16, 14, 16, 14)
        rv.setSpacing(9)
        rv.addWidget(lbl("CREAR UNO", "epCap"))
        for title, sub, fn in (("De esta foto", "Guarda cómo la has dejado en Studio.", self.create_from_photo),
                               ("De fotos que ya edité", "Aprende tu estilo de una carpeta tuya.", self.learn),
                               ("Desde archivos", "De Lightroom o un color .cube.", self.open_import)):
            b = QPushButton(f"{title}\n{sub}")
            b.setObjectName("epRadio")
            b.setMinimumHeight(48)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            rv.addWidget(b)
        rv.addWidget(lbl("DÓNDE ESTÁ LO DE ANTES", "epCap"))
        rv.addWidget(lbl("Todo está aquí: los colores, los de noche y tus ajustes guardados. Repartidos por evento, para que "
                         "solo tengas que mirar y elegir."))
        rv.addStretch(1)
        self.m_use = btn("", self.use_mine, "primary")
        rv.addWidget(self.m_use)
        rv.addWidget(lbl("Clic derecho en uno: cambiar el nombre, duplicar, exportar o borrar.", "epSub"))
        return w, scroll(r)

    def _fill_mine(self) -> None:
        mine = self.lib.mine()
        clear(self.m_chips)
        import ui as UI
        g = self._mine_group = QButtonGroup(self)
        have = [k for k in EP.EVENTS if any(k in p.events for p in mine)]
        self.m_event = self.m_event if self.m_event in have else ""
        for k in [""] + have if have else ():
            b = UI.chip(EP.EVENTS.get(k, "Todos"))
            b.setCheckable(True)
            b.setChecked(k == self.m_event)
            g.addButton(b)
            b.clicked.connect(lambda _=False, k=k: (setattr(self, "m_event", k), self._fill_mine()))
            self.m_chips.addWidget(b)
        self.m_chips.addStretch(1)
        clear(self.m_lay)
        self.thumbs, self.rows = [], {}
        items = [p for p in mine if not self.m_event or self.m_event in p.events]
        for p in items:
            text = p.desc + (f" · {p.folder}" if p.folder else "")
            if p.missing:
                text += f"\nNo trae: {', '.join(p.missing)}."
            buttons = [("Solo el color", lambda p=p: self.use_session(p, True)), ("Todo", lambda p=p: self.use_session(p))] \
                if p.kind == "session" else []
            f = self._row(p, p.name, p.origin, "", text, buttons)
            f.setContextMenuPolicy(Qt.CustomContextMenu)
            f.customContextMenuRequested.connect(lambda pos, f=f, p=p: self.mine_menu(p).exec(f.mapToGlobal(pos)))
            f.mousePressEvent = lambda e, p=p: self.pick_mine(p.id)
            f.setCursor(Qt.PointingHandCursor)
            self.rows[p.id] = f
            self.m_lay.addWidget(f)
        if not items:
            self.m_lay.addWidget(lbl("Aún no tienes ninguno. Créalo a la derecha o trae los tuyos con «Importar…».", "epSub"))
        self.m_lay.addStretch(1)
        self.pick_mine(self.cur_id if self.cur_id in self.rows else next(iter(self.rows), ""))

    def pick_mine(self, pid: str) -> None:
        if pid:
            self.cur_id = pid
        for k, f in self.rows.items():
            f.setProperty("on", "true" if k == pid else "false")
            f.style().unpolish(f)
            f.style().polish(f)
        p = self.lib.get(pid) if pid else None
        self.m_use.setText(f"Usar «{p.name}»" if p else "Elige uno")
        self.m_use.setEnabled(bool(p) and (p.kind in ("session", "style") or bool(self.alive())))

    def use_mine(self) -> None:
        p = self.lib.get(self.cur_id)
        if p is None:
            return
        if p.kind == "session":
            return self.use_session(p)
        if p.kind == "style":
            self.m.apply_snapshot({"style": p.id.partition(":")[2]})
            self.lib.note_used(p.id)
            self.m.show_preview()
            return self._say(f"«{p.name}» es ahora el estilo de la sesión.")
        self.section = "mine"
        self.open_big()

    def use_session(self, p, only_color: bool = False) -> None:
        d = {k: v for k, v in p.data.items() if not k.startswith("_") and (not only_color or k in EP.COLOR_KEYS)}
        self.m.apply_snapshot(d)
        if not only_color:
            self.m.preset_name = p.name
        self.lib.note_used(p.id)
        self.m.show_preview()
        self._fill_nav()
        self._say(f"Puesto {'el color' if only_color else 'todo'} de «{p.name}».")

    def mine_menu(self, p) -> QMenu:
        menu = QMenu(self)
        if p.kind == "studio":
            menu.addAction("Cambiar el nombre…", lambda: self.rename(p))
            menu.addAction("Duplicar", lambda: self._after(self.lib.duplicate(p.id)))
        if p.kind in ("studio", "lut"):
            menu.addAction("Exportar…", lambda: self.export(p))
        sub = menu.addMenu("Para qué evento")
        for k, name in EP.EVENTS.items():
            if k == "bn":
                continue
            a = sub.addAction(name)
            a.setCheckable(True)
            a.setChecked(k in p.events)
            a.triggered.connect(lambda on, k=k: (self.lib.set_events(p.id, set(p.events) - {k} | ({k} if on else set())),
                                                 self._after(p.id)))
        fav = self.lib.is_favorite(p.id)
        menu.addAction("Quitar de favoritos" if fav else "Favorito", lambda: (self.toggle_star(p.id), self._fill_mine()))
        if p.kind in ("studio", "lut"):
            menu.addSeparator()
            menu.addAction("Borrar…", lambda: self.delete(p))
        return menu

    def _after(self, pid: str) -> None:
        self.cur_id = pid
        self._fill_nav()
        self._fill_mine()

    def rename(self, p) -> None:
        new = self._ask_text("Cambiar el nombre", "Nombre del preset:", p.name)
        if new:
            self._after(self.lib.rename(p.id, new))

    def export(self, p) -> None:
        ext = ".cube" if p.kind == "lut" else ".json"
        dest = self._ask_save(p.name + ext, f"Preset (*{ext})")
        if dest:
            try:
                self.lib.export(p.id, dest)
            except OSError as e:
                return self._warn(f"No se pudo guardar: {e.strerror or e}")
            self._say(f"«{p.name}» guardado en {os.path.basename(dest)}.")

    def delete(self, p) -> None:
        if self._confirm(f"¿Borrar «{p.name}»?\n\nVa a la Papelera de Windows. Las sesiones que lo usan se quedan como están."):
            self.lib.delete(p.id)
            self._after("")

    def create_from_photo(self) -> None:
        ph = self.m.cur
        import studio_engine as SE
        s = SE.load(self.folder(), ph.path) if ph is not None else None
        if not s or not EP.split(s)[0]:
            return self._warn("Primero retoca la foto en Studio. Después vuelve aquí y guarda cómo ha quedado.")
        name = self._ask_text("Guardar como preset", "Nombre del preset:", "Mi preset")
        if name:
            ev = EP.event_of_style(self.m.resolved_style()[0])
            self._after(self.lib.create(name, s, [ev] if ev else ()))

    def learn(self) -> None:
        self.m.learn_style()
        self.lib.reload()
        self._fill_nav()
        self._fill_mine()

    # ------------------------------------------------------------------ preguntas (se cambian en las pruebas)
    def _ask_text(self, title, text, value):
        t, ok = QInputDialog.getText(self, title, text, text=value)
        return t.strip() if ok else ""

    def _ask_save(self, name, filt):
        return QFileDialog.getSaveFileName(self, "Exportar el preset", name, filt)[0]

    def _confirm(self, text) -> bool:
        b = QMessageBox(QMessageBox.Question, "Presets", text, parent=self)
        yes = b.addButton("Borrar", QMessageBox.DestructiveRole)
        b.addButton("Cancelar", QMessageBox.RejectRole)
        b.exec()
        return b.clickedButton() is yes

    def _warn(self, text) -> None:
        QMessageBox.information(self, "Presets", text)

    def back(self) -> None:
        """Esc: un paso atrás."""
        if self.page == "big":
            return self.back_from_big()
        if self.page in ("parts", "import"):
            return self.show_section(self.section)
        self.close_page()


class _Icons(QStyledItemDelegate):
    """Miniaturas de la sesión, solo las que se ven."""

    def __init__(self, page, parent):
        super().__init__(parent)
        self.page = page

    def paint(self, p, opt, index):
        ph = self.page.by_path.get(index.data(PATH))
        r = QRectF(opt.rect).adjusted(4, 4, -4, -4)
        cover(p, r, self.page.m.thumb_pixmap(ph) if ph else None, 7)
        if opt.state & QStyle.State_Selected:
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(OLD.tone(opt.widget)), 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 7, 7)
            p.restore()


def _photos(n: int) -> str:
    return f"{n:,} foto{'s' if n != 1 else ''}".replace(",", " ")


def what_it_does(spec: dict) -> str:
    """«Color, contraste y grano.»"""
    k, s = spec.get("k"), spec.get("s") or {}
    if k == "lut":
        return "Solo color."
    if k == "bw":
        return "Blanco y negro, contraste y grano."
    if k == "look":
        return "Nada: la foto como la deja EVENTS." if spec["look"] == "Natural" else "Color y contraste."
    bits = []
    if EP.is_mono(spec):
        bits.append("blanco y negro")
    elif any(x in s for x in ("saturation", "vibrance", "temp", "tint", "lut", "curve_r", "curve_g", "curve_b")) or \
            any(x.startswith(("hsl_", "grade_", "cal_")) for x in s):
        bits.append("color")
    for name, keys in (("contraste", ("contrast", "curve_pts", "whites", "blacks", "highlights", "shadows")),
                       ("detalle", ("clarity", "texture", "dehaze")), ("bordes oscuros", ("vignette",)), ("grano", ("grain",))):
        if any(x in s for x in keys):
            bits.append(name)
    text = ", ".join(bits[:-1]) + (" y " if len(bits) > 1 else "") + bits[-1] if bits else "muy poco"
    return text[:1].upper() + text[1:] + "."


# ------------------------------------------------------------------------------------------ enganche en Events

def open_page(m) -> PresetsPage:
    page = getattr(m, "presets_page", None)
    if page is None:
        page = m.presets_page = PresetsPage(m, m.cfg_dir)
        m._ev_root.addWidget(page, 1)
        OLD.wear(page, "events")
        page.closed.connect(lambda: close_page(m))
    m._ev_page.hide()
    page.show()
    page.refresh()
    return page


def open_for(m, folder: str, section: str = "", paths=()) -> None:
    """Desde un espacio (NIGHTLIFE): la biblioteca sobre la sesión que se está abriendo, en cuanto estén sus fotos, en su
    apartado y con `paths` ya elegidas en «Solo en unas fotos…». Si se cambia de carpeta, no hace nada."""
    here = lambda p: os.path.normcase(os.path.abspath(p))  # noqa: E731
    m._resume = False                                       # se viene a los presets: que no se abra sola la revisión

    def go():
        if not m.src.text().strip() or here(m.src.text().strip()) != here(folder):
            return
        if m.worker:
            QTimer.singleShot(200, go)
        elif any(p.thumb and not p.error for p in m.photos):
            page = open_page(m)
            page.pre = {os.path.normcase(p) for p in paths}
            if section:
                page.show_section(section)
    go()


def close_page(m) -> None:
    if getattr(m, "presets_page", None) is not None:
        m.presets_page.hide()
    m._ev_page.show()
    m.show_preview()


def is_open(m) -> bool:
    page = getattr(m, "presets_page", None)
    return page is not None and not page.isHidden()
