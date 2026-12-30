"""RENDER: la distribución «Estudio» (D-213): barra de contexto, árbol de la escena, visor con sus herramientas, panel de la
pestaña y barra de salida. Aquí solo se enseña y se pregunta; todo lo que cambia algo está en `render_view.RenderView`."""
from __future__ import annotations

import math
import os

import numpy as np
from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QListWidget, QListWidgetItem, QMenu, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox,
                               QStackedWidget, QStyledItemDelegate, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import brand_icons as BI
import fold_panel as FP
import render_icons as RI
import settings_link as SL
import theme as T
from brand_core import mockups as BMK
from render3d import exploded as EX
from render3d import finishes as FN
from render3d import glsl
from render3d import lights as LT
from render3d import link as LNK
from render3d import layers as LY
from render3d import queue as Q
from render3d import scene as SC
from render3d import shots as SH
from render3d import still as ST
from render3d.studio_viewer import StudioViewer
from ui import FlowLayout, chip
from textos import coma

tr = SL.tr
ACCENT = BI.ACCENT["render"]
TABS = (("scene", "Escena"), ("light", "Luz"), ("materials", "Materiales"), ("camera", "Cámara"), ("result", "Resultado"))
TOOLS = (("select", "Elegir", "Clic elige; Mayús añade", "V"), ("move", "Mover", "Arrastra una flecha o escribe la medida", "M"),
         ("rotate", "Girar", "Arrastra un aro o escribe los grados", "Q"), ("scale", "Escalar", "Arrastra o escribe el factor", "S"),
         ("measure", "Medir", "De punta a punta, en mm", "T"), ("paint", "Pintar material", "Toca una pieza para ponerle el material elegido", "B"),
         ("dropper", "Copiar material", "Toca una pieza para copiar el suyo", "I"), ("focus", "Enfocar", "Toca donde tiene que salir nítido", ""),
         ("region", "Zona", "Arrastra un recuadro: solo se renderiza esa parte del encuadre. Un clic la quita", "R"))
OUTPUTS = (("image", "Imagen"), ("turntable", "Giro 360°"), ("path", "Vídeo"))
HINTS = {"light": "Arrastra una luz en el visor y se mueve alrededor del objeto sin dejar de mirarlo.",
         "materials": "Elige un material y toca la pieza, o elige antes la pieza.",
         "camera": "Con «Por la cámara», girar y acercar mueven la cámara de verdad.",
         "result": "Cada render recuerda su escena: puedes volver a ella."}

QSS = f"""
QFrame#rdCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QFrame#rdSeg {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#rdSeg QPushButton {{ border: 0; border-radius: 7px; background: transparent; color: {T.TEXT_SOFT}; padding: 0 14px; min-height: 30px;
    font-size: 13px; font-weight: 600; }}
QFrame#rdSeg QPushButton:hover {{ color: {RI.STRONG}; }}
QFrame#rdSeg QPushButton:checked {{ background: {ACCENT}; color: {T.INK}; }}
QLabel#rdLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; }}
QLabel#rdHint {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#rdTitle {{ color: {RI.STRONG}; font-size: 14px; font-weight: 700; }}
QLabel#rdName {{ color: {T.TEXT_STRONG}; font-weight: 600; }}
QFrame#rdSide {{ background: {T.SURFACE}; border: 0; }}
QScrollArea#rdScroll, QScrollArea#rdScroll > QWidget > QWidget {{ background: {T.SURFACE}; border: 0; }}
QFrame#rdBar {{ background: {T.SURFACE}; border-top: 1px solid {T.LINE}; }}
QFrame#rdFloat {{ background: {RI.veil(T.SURFACE, 235)}; border: 1px solid {T.EDGE}; border-radius: 12px; }}
QFrame#rdFloat QToolButton {{ border: 1px solid transparent; border-radius: 9px; background: transparent; min-width: 38px; min-height: 38px; }}
QFrame#rdFloat QToolButton:hover {{ background: {T.SURFACE_3}; }}
QFrame#rdFloat QToolButton:checked {{ background: {T.SURFACE_4}; border-color: {ACCENT}; }}
QFrame#rdFloat QPushButton {{ border: 0; border-radius: 6px; background: transparent; color: {T.MUTED}; padding: 0 10px; min-height: 26px; }}
QFrame#rdFloat QPushButton:checked {{ background: {T.SURFACE_3}; color: {RI.STRONG}; border-bottom: 2px solid {ACCENT}; }}
QPushButton#rdPill {{ background: {RI.veil(T.SURFACE, 230)}; border: 1px solid {T.EDGE}; border-radius: 14px; color: {T.TEXT_SOFT}; padding: 0 12px;
    min-height: 26px; }}
QPushButton#rdPill:checked {{ color: {RI.STRONG}; border-color: {ACCENT}; }}
QPushButton#rdOut {{ background: transparent; border: 1px solid transparent; border-radius: 8px; color: {T.TEXT_SOFT}; padding: 0 10px; min-height: 32px; }}
QPushButton#rdOut:hover {{ color: {RI.STRONG}; }}
QPushButton#rdOut:checked {{ border-color: {ACCENT}; color: {RI.STRONG}; background: {T.SURFACE_2}; }}
QPushButton#primary {{ min-height: 32px; padding: 0 16px; font-weight: 700; }}
QToolButton#rdBtn {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 7px; color: {T.TEXT_SOFT}; padding: 0 10px; min-height: 28px; }}
QToolButton#rdBtn:hover {{ color: {RI.STRONG}; border-color: {T.EDGE_HOVER}; }}
QToolButton#rdBtn:disabled {{ color: {T.FAINT}; }}
QToolButton#rdBtn::menu-indicator {{ image: none; }}
QTreeWidget#rdTree, QListWidget#rdList {{ background: transparent; border: 0; outline: 0; }}
QTreeWidget#rdTree::item {{ min-height: 30px; border-left: 2px solid transparent; }}
QTreeWidget#rdTree::item:selected {{ background: {T.SURFACE_3}; color: {RI.STRONG}; }}
QListWidget#rdList::item {{ border: 1px solid transparent; border-radius: 8px; padding: 4px; }}
QListWidget#rdList::item:selected {{ background: {T.SURFACE_3}; border-color: {ACCENT}; color: {RI.STRONG}; }}
QFrame#rdCard {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 10px; }}
QFrame#rdWarn {{ background: {RI.veil(T.WARN, 26)}; border: 1px solid {T.WARN}; border-radius: 10px; }}
QFrame#rdEmpty {{ background: {RI.veil(T.SURFACE, 240)}; border: 1px solid {T.EDGE}; border-radius: 16px; }}
QLabel#rdSay {{ background: {RI.veil(T.SURFACE, 240)}; border: 1px solid {ACCENT}; border-radius: 14px; color: {RI.STRONG}; padding: 6px 14px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: 0; }}
QProgressBar#rdProg {{ background: {T.SURFACE_3}; border: 0; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar#rdProg::chunk {{ background: {ACCENT}; border-radius: 3px; }}
"""


# ------------------------------------------------------------------ piezas
CUT_INK = "#C8503C"                          # el color del corte al encenderlo: el rojo ladrillo de los dibujos técnicos


def label(text: str, name: str = "rdHint", wrap: bool = True) -> QLabel:
    w = QLabel(tr(text))
    w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text: str, fn, tip: str = "", primary: bool = False) -> QPushButton:
    b = QPushButton(tr(text))
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tr(tip))
    if primary:
        b.setObjectName("primary")
    b.clicked.connect(lambda *_: fn())
    return b


def flow(*widgets) -> QWidget:
    w = QWidget()
    lay = FlowLayout(w, 6)
    for x in widgets:
        lay.addWidget(x)
    return w


class Num(QWidget):
    """Una medida: rótulo, regulador (si tiene sentido) y casilla para escribirla."""

    def __init__(self, text: str, lo: float, hi: float, fn, step: float = 1.0, dec: int = 0, suffix: str = "", slider: bool = True, tip: str = "", log: bool = False):
        super().__init__()
        self.fn, self.log, self.lo, self.hi = fn, log, lo, hi
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        lb = label(text, "rdHint", False)
        lb.setFixedWidth(74)
        h.addWidget(lb)
        self.bar = None
        if slider:
            self.bar = QSlider(Qt.Horizontal)
            self.bar.setRange(0, 1000)
            self.bar.setMinimumWidth(50)
            self.bar.valueChanged.connect(self._slid)
            h.addWidget(self.bar, 1)
        self.box = QDoubleSpinBox()
        self.box.setRange(lo, hi)
        self.box.setDecimals(dec)
        self.box.setSingleStep(step)
        self.box.setSuffix(suffix)
        self.box.setKeyboardTracking(False)
        self.box.setAccessibleName(tr(text))
        self.box.setFixedWidth(82) if slider else None
        self.box.valueChanged.connect(self._typed)
        h.addWidget(self.box, 0 if slider else 1)
        self.setToolTip(tr(tip))

    def _pos(self, v: float) -> int:
        if self.log:
            return round(1000 * math.log(max(v, self.lo) / self.lo) / math.log(self.hi / self.lo))
        return round(1000 * (v - self.lo) / (self.hi - self.lo))

    def _slid(self, k: int) -> None:
        v = self.lo * (self.hi / self.lo) ** (k / 1000) if self.log else self.lo + (self.hi - self.lo) * k / 1000
        self.box.blockSignals(True)
        self.box.setValue(v)
        self.box.blockSignals(False)
        self.fn(self.box.value())

    def _typed(self, v: float) -> None:
        self.set(v)
        self.fn(v)

    def value(self) -> float:
        return self.box.value()

    def set(self, v: float) -> None:
        for w, x in ((self.box, float(v)), (self.bar, self._pos(min(self.hi, max(self.lo, v))))):
            if w is not None and not (w is self.bar and w.isSliderDown()):
                w.blockSignals(True)
                w.setValue(x)
                w.blockSignals(False)


class Pick(QWidget):
    """Un desplegable con su rótulo; `items` = [(clave, texto)]."""

    def __init__(self, text: str, items, fn, tip: str = ""):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        lb = label(text, "rdHint", False)
        lb.setFixedWidth(82)
        h.addWidget(lb)
        self.box = QComboBox()
        self.box.setAccessibleName(tr(text))
        for k, t in items:
            self.box.addItem(tr(t), k)
        self.box.activated.connect(lambda i: fn(self.box.itemData(i)))
        h.addWidget(self.box, 1)
        self.setToolTip(tr(tip))

    def set(self, key) -> None:
        self.box.setCurrentIndex(self.box.findData(key))


def check(text: str, fn, tip: str = "") -> QCheckBox:
    c = QCheckBox(tr(text))
    c.setToolTip(tr(tip))
    c.clicked.connect(lambda on: fn(bool(on)))
    return c


def put(c: QCheckBox | QPushButton, on: bool) -> None:
    c.blockSignals(True)
    c.setChecked(bool(on))
    c.blockSignals(False)


class ColorButton(QPushButton):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.color = fn, "#FFFFFF"
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(tr("Color"))
        self.clicked.connect(self._ask)

    def set(self, c: str) -> None:
        self.color = c
        pm = QPixmap(16, 16)
        pm.fill(QColor(c))
        self.setIcon(QIcon(pm))
        self.setText(c.upper())

    def _ask(self) -> None:
        c = QColorDialog.getColor(QColor(self.color), self, tr("Color"))
        if c.isValid():
            self.set(c.name().upper())
            self.fn(self.color)


def ball(color: str, metal: float = 0.0, rough: float = 0.5, size: int = 56) -> QPixmap:
    """Una muestra rápida, mientras no hay la de verdad."""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QRadialGradient(size * 0.7, size * 0.6, size * 1.4)
    c = QColor(color)
    g.setColorAt(0, c.lighter(150 if metal > 0.5 or rough < 0.3 else 115))
    g.setColorAt(0.45, c)
    g.setColorAt(1, c.darker(230))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawEllipse(6, 6, size * 2 - 12, size * 2 - 12)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def swatches(colours: list[str]) -> QIcon:
    """Hasta cuatro colores en una tira."""
    pm = QPixmap(132, 66)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(1, 1, 130, 64), 12, 12)
    p.setClipPath(clip)
    w = 132 / max(1, len(colours))
    for k, c in enumerate(colours):
        p.fillRect(QRectF(k * w, 0, w + 1, 66), QColor(c))
    p.end()
    return plain(pm)


def plain(pm: QPixmap) -> QIcon:
    """La miniatura con sus colores también cuando está elegida (Qt la tiñe con el color de la selección)."""
    i = QIcon(pm)
    i.addPixmap(pm, QIcon.Selected)
    return i


class Samples(QObject):
    """Las esferas de la biblioteca, hechas con el pintor de verdad, de una en una y guardadas en el disco."""

    def __init__(self, view, ready):
        super().__init__(view)
        self.v, self.ready, self.todo, self.off, self.failed = view, ready, [], None, False
        self.dir = os.path.join(view.cfg, "render", "muestras")
        self.timer = QTimer(self, interval=15, timeout=self._one)

    def path(self, m: dict) -> str:
        import hashlib
        import json
        h = hashlib.sha256(json.dumps([4, m["material"], m.get("texture"), m.get("maps")], sort_keys=True).encode()).hexdigest()[:12]
        return os.path.join(self.dir, f"{m['id']}-{h}.png")

    def get(self, m: dict) -> QPixmap | None:
        pm = QPixmap(self.path(m))
        if not pm.isNull():
            pm.setDevicePixelRatio(2)
            return pm
        if not self.failed and m not in self.todo:
            self.todo.append(m)
            self.timer.start()
        return None

    def _one(self) -> None:
        if not self.todo:
            self.stop()
            return
        m = self.todo.pop(0)
        try:
            if self.off is None:
                from render3d.pbr import SceneOffscreen
                self.off = SceneOffscreen()
                self.failed = not self.off.ok
            if self.failed:
                self.todo.clear()
                return
            sc, mid = self.v.lib.scene_of(m["id"])
            SC.add_object(sc, SC.prim(*_sphere(50), mat=mid), "Muestra")
            for spec in next(r for r in LT.recipes() if r["id"] == "product")["lights"]:
                sc["lights"].append(LT.make(spec, *LT.subject(sc)[:2]))
            sc["env"] = SC.environment({"kind": "showroom", "strength": 0.9})
            shot = SH.new(sc, size=[128, 128], focal=135) | {"transparent": True}
            shot["view"]["dist"] *= 0.72                          # que la esfera llene la muestra
            img = ST.render(self.off, sc, shot, 24)
            os.makedirs(self.dir, exist_ok=True)
            img.save(self.path(m), "PNG")
            self.ready(m["id"], self.get(m))
        except (RuntimeError, OSError, KeyError, ValueError):
            self.failed = True

    def stop(self) -> None:
        self.timer.stop()
        self.todo.clear()
        self.off = None


def _sphere(r: float, n: int = 40):
    a, b = np.meshgrid(np.linspace(0, 2 * np.pi, 2 * n + 1), np.linspace(0, np.pi, n + 1))
    nrm = np.stack([np.sin(b) * np.sin(a), np.cos(b), np.sin(b) * np.cos(a)], -1).reshape(-1, 3)
    uv = np.stack([a / (2 * np.pi) * 2, b / np.pi], -1).reshape(-1, 2)
    w = 2 * n + 1
    i = (np.arange(n)[:, None] * w + np.arange(2 * n)).ravel()
    tri = np.concatenate([np.c_[i, i + w, i + 1], np.c_[i + 1, i + w, i + w + 1]])
    return nrm * r, tri, nrm, uv


class Picture(QWidget):
    """Un render a pantalla, con la cortina «Antes / después» frente al anterior."""

    def __init__(self):
        super().__init__()
        self.img, self.other, self.cut, self.names = QImage(), None, 0.5, ("", "")
        self.setMouseTracking(True)

    def set(self, img: QImage, other: QImage | None = None, names=("", "")) -> None:
        self.img, self.other, self.names = img, other, names
        self.update()

    def rect_of(self, img: QImage) -> QRectF:
        k = min((self.width() - 32) / max(img.width(), 1), (self.height() - 32) / max(img.height(), 1))
        w, h = img.width() * k, img.height() * k
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))
        if self.img.isNull():
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, tr("Aún no hay ningún render de esta escena."))
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self.rect_of(self.img)
        if self.img.hasAlphaChannel():
            from render3d.studio_viewer import _checker
            p.fillRect(r, _checker())
        p.drawImage(r, self.img)
        if self.other is not None:
            x = r.x() + r.width() * self.cut
            p.save()
            p.setClipRect(QRectF(0, 0, x, self.height()))
            p.fillRect(self.rect(), QColor(T.BG))
            p.drawImage(self.rect_of(self.other), self.other)
            p.restore()
            p.setPen(QPen(QColor(ACCENT), 2))
            p.drawLine(int(x), int(r.y()), int(x), int(r.bottom()))
            p.setPen(QColor(RI.STRONG))
            for t, a in zip(self.names, (Qt.AlignLeft, Qt.AlignRight)):
                b = p.boundingRect(r.adjusted(10, 8, -10, 0).toRect(), a | Qt.AlignTop, t)
                p.fillRect(b.adjusted(-6, -3, 6, 3), QColor(5, 7, 15, 190))
                p.drawText(b, a | Qt.AlignTop, t)

    def mouseMoveEvent(self, e) -> None:
        if self.other is not None:
            r = self.rect_of(self.img)
            self.cut = min(1.0, max(0.0, (e.position().x() - r.x()) / max(r.width(), 1)))
            self.update()


class _Pills(QStyledItemDelegate):
    """Las columnas Luz, Brillo y Sombra: rellena la que sí, sin relleno la que no."""

    def paint(self, p, opt, ix) -> None:
        t = self.parent()
        on = ix.data(Qt.UserRole)
        if ix.column() == 0 or on is None:
            super().paint(p, opt, ix)
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(2, 3, -2, -3)
        p.setPen(QPen(QColor(t.tone if on else T.EDGE), 1))
        p.setBrush(QColor(t.tone) if on else Qt.NoBrush)
        p.setOpacity(1.0 if ix.data(Qt.UserRole + 1) else 0.4)
        p.drawRoundedRect(r, 9, 9)
        f = QFont(opt.font)
        f.setPixelSize(13)
        f.setWeight(QFont.DemiBold if on else QFont.Normal)
        p.setFont(f)
        p.setPen(QColor(t.ink if on else T.TEXT_SOFT))
        p.drawText(r, Qt.AlignCenter, ix.data(Qt.AccessibleTextRole).split(":")[0])
        p.restore()


class LightPieces(QTreeWidget):
    """A qué piezas da una luz: una fila por pieza, y si le da, si brilla en ella y si saca su sombra."""
    WHAT = (("light", "Luz"), ("shine", "Brillo"), ("shadow", "Sombra"))
    THEMED = ("tone", "ink")

    def __init__(self, v):
        super().__init__()
        self.v, self.tone, self.ink, self._was = v, ACCENT, T.BG, None
        self.setObjectName("rdTree")
        self.setAccessibleName(tr("A qué piezas da esta luz"))
        self.setColumnCount(4)
        self.setHeaderHidden(True)
        self.setIndentation(12)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        h = self.header()
        h.setStretchLastSection(False)
        h.setMinimumSectionSize(20)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        for c, w in ((1, 44), (2, 54), (3, 64)):
            h.setSectionResizeMode(c, QHeaderView.Fixed)
            self.setColumnWidth(c, w)
        self.setItemDelegate(_Pills(self))
        self.itemClicked.connect(self._hit)
        self.itemExpanded.connect(lambda _i: self._fit())
        self.itemCollapsed.connect(lambda _i: self._fit())

    def _hit(self, i, c: int) -> None:
        if c and i.data(c, Qt.UserRole + 1):
            self.v.light_piece(i.data(0, Qt.UserRole + 2), self.WHAT[c - 1][0])

    def show_for(self, li: dict) -> None:
        nodes, skip = self.v.doc["nodes"], li.get("skip") or {}
        shape = [(n["id"], n["name"], n.get("parent")) for n in nodes]
        if shape != self._was:
            self._was, by = shape, {}
            self.clear()
            for nid, name, up in shape:
                i = by[nid] = QTreeWidgetItem([name])
                i.setToolTip(0, name)
                i.setData(0, Qt.UserRole + 2, nid)
            for nid, _name, up in shape:
                by[up].addChild(by[nid]) if up in by else self.addTopLevelItem(by[nid])
            for k in range(self.topLevelItemCount()):
                self.topLevelItem(k).setExpanded(self.topLevelItemCount() <= 3)

        def fill(i, upper):
            nid = i.data(0, Qt.UserRole + 2)
            mine = {k: nid in skip.get(k, []) for k, _t in self.WHAT}
            for c, (k, t) in enumerate(self.WHAT, 1):
                on = not mine[k] and not upper[k] and not (k == "shine" and (mine["light"] or upper["light"])) and not (k == "shadow" and not li["shadow"])
                can = not upper[k] and not (k == "shine" and (mine["light"] or upper["light"])) and not (k == "shadow" and not li["shadow"])
                i.setData(c, Qt.UserRole, on)
                i.setData(c, Qt.UserRole + 1, can)
                i.setData(c, Qt.AccessibleTextRole, f"{tr(t)}: {tr('sí') if on else tr('no')}")
                i.setToolTip(c, tr({"light": "Si esta luz le da", "shine": "Si se ve su brillo en ella", "shadow": "Si saca su sombra"}[k]) if can else
                             tr("Lo decide el grupo que la lleva" if upper[k] or upper["light"] else "No le da: tampoco brilla" if k == "shine" else "Esta luz no hace sombra"))
            for k in range(i.childCount()):
                fill(i.child(k), {k: mine[k] or upper[k] for k in mine})
        for k in range(self.topLevelItemCount()):
            fill(self.topLevelItem(k), dict.fromkeys(("light", "shine", "shadow"), False))
        self._fit()

    def _fit(self) -> None:
        n, i = 0, self.topLevelItem(0)
        while i is not None and n < 8:
            n, i = n + 1, self.itemBelow(i)
        self.setFixedHeight(max(1, n) * max(30, self.sizeHintForRow(0)) + 4)


# ------------------------------------------------------------------ la ventana
def build(view) -> "Ui":
    return Ui(view)


class Ui(QObject):
    def __init__(self, v):
        super().__init__(v)
        self.v, self.tab, self.after, self.compare, self.t0 = v, "scene", {}, False, 0.0
        self.cards: dict[str, QListWidgetItem] = {}
        self.category = ""
        v.setStyleSheet(QSS)
        root = QVBoxLayout(v)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._context())
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)
        self.left = self._left()
        body.addWidget(self.left)
        mid = QWidget()
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        self.center = QStackedWidget()
        self.viewer = StudioViewer()
        self.picture = Picture()
        self.center.addWidget(self.viewer)
        self.center.addWidget(self.picture)
        mv.addWidget(self.center, 1)
        mv.addWidget(self._bottom())
        body.addWidget(mid, 1)
        self.right = QFrame()
        self.right.setObjectName("rdSide")
        self.right.setProperty("assistantAvoid", True)   # la mascota se aparta a su izquierda
        self.right.setFixedWidth(312)
        body.addWidget(self.right)
        self.folds = [FP.Fold("render", "scene", self.left, tr("Escena"), "left", default_pin=True),
                      FP.Fold("render", "panel", self.right, tr("Panel"), "right", default_pin=True)]
        self.left_head.addWidget(self.folds[0].header())
        self._right()
        FP.install_tab(v, self.folds)
        self._floats()
        self.samples = Samples(v, self._sample)
        v.changed.connect(self.sync)
        v.selected.connect(self.sync)
        v.busy.connect(self._busy)
        v.docChanged.connect(self._doc)
        self.viewer.layoutChanged.connect(self._modes)
        self.viewer.picked.connect(lambda h: h is None and [f.touch() for f in self.folds])
        self.center.installEventFilter(self)

    # --- arriba
    def _context(self) -> QFrame:
        f = QFrame()
        f.setObjectName("rdCtx")
        f.setFixedHeight(52)
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 0, 12, 0)
        h.setSpacing(8)
        seg = QFrame()
        seg.setObjectName("rdSeg")
        seg.setFixedHeight(38)
        s = QHBoxLayout(seg)
        s.setContentsMargins(3, 3, 3, 3)
        s.setSpacing(2)
        g = QButtonGroup(self)
        self.tabs = {}
        for k, t in TABS:
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, k=k: self.show_tab(k))
            g.addButton(b)
            s.addWidget(b)
            self.tabs[k] = b
        self.tabs["scene"].setChecked(True)
        h.addWidget(seg)
        h.addStretch(1)
        self.name = QToolButton()
        self.name.setObjectName("rdBtn")
        self.name.setPopupMode(QToolButton.InstantPopup)
        self.name.setToolTip(tr("La escena abierta: nueva, abrir, duplicar o cambiarle el nombre"))
        m = QMenu(self.name)
        m.aboutToShow.connect(lambda: self._fill_file(m))
        self.name.setMenu(m)
        h.addWidget(self.name)
        self.ready = QToolButton()
        self.ready.setObjectName("rdBtn")
        self.ready.setPopupMode(QToolButton.InstantPopup)
        self.ready.setText(tr("Escena lista") + "  ▾")
        self.ready.setToolTip(tr("Luz, fondo y cámara ya puestos; el modelo no cambia"))
        from render_view import READY
        r = QMenu(self.ready)
        for k, t, *_x in READY:
            r.addAction(tr(t), lambda k=k: self.v.ready(k))
        self.ready.setMenu(r)
        h.addWidget(self.ready)
        return f

    def _fill_file(self, m: QMenu) -> None:
        from actions import bind as AB
        m.clear()
        for a in ("new", "open", "rename", "duplicate", None, "save_version", None, "import", "garment", "vehicle", "piece", "figure"):
            self.entry(m, "render.file." + a, AB) if a else m.addSeparator()

    @staticmethod
    def entry(m: QMenu, aid: str, AB):
        from actions import registry as R
        a = R.get(aid)
        keys = AB.display_keys(AB.keys_for(aid))
        return m.addAction(a.name + (f"\t{keys}" if keys else ""), lambda: AB.run(aid, external=False))

    # --- izquierda
    def _left(self) -> QFrame:
        f = QFrame()
        f.setObjectName("rdSide")
        f.setFixedWidth(276)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 10, 10, 8)
        lay.setSpacing(6)
        h = self.left_head = QHBoxLayout()
        h.addWidget(label("Escena", "rdTitle"), 1)
        add = QToolButton()
        add.setObjectName("rdBtn")
        add.setText("＋")
        add.setToolTip(tr("Añadir un modelo, una luz, un fondo o una cámara"))
        add.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(add)
        m.aboutToShow.connect(lambda: self._fill_add(m))
        add.setMenu(m)
        h.addWidget(add)
        lay.addLayout(h)
        t = self.tree = QTreeWidget()
        t.setObjectName("rdTree")
        t.setColumnCount(2)
        t.setHeaderHidden(True)
        t.setIndentation(14)
        t.setIconSize(QSize(17, 17))
        t.header().setStretchLastSection(True)
        t.setColumnWidth(0, 156)
        t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(self._tree_menu)
        t.currentItemChanged.connect(lambda i, _o: i and self.v.select(*i.data(0, Qt.UserRole)))
        t.itemClicked.connect(self._tree_click)
        t.itemDoubleClicked.connect(lambda *_: self.v.rename_item())
        t.setAccessibleName(tr("Lo que hay en la escena"))
        lay.addWidget(t, 1)
        return f

    def _fill_add(self, m: QMenu) -> None:
        from actions import bind as AB
        m.clear()
        for a in ("file.import", "file.garment", "file.vehicle", "file.piece", "file.figure", None, "scene.area", "scene.sun", "scene.spot", "scene.point", "scene.gobo", "scene.hdri", None,
                  "scene.backdrop", "scene.gradient", "scene.camera"):
            self.entry(m, "render." + a, AB) if a else m.addSeparator()

    def _fill_tree(self) -> None:
        v, t = self.v, self.tree
        t.blockSignals(True)
        shut = {i.data(0, Qt.UserRole)[1] for i in self._items() if i.childCount() and not i.isExpanded()}
        t.clear()
        cur, kids = None, {}
        for n in v.doc["nodes"]:
            kids.setdefault(n.get("parent"), []).append(n)

        def row(up, text, right, icon, key, dim=False):
            nonlocal cur
            i = QTreeWidgetItem([text, right])
            i.setIcon(0, QIcon(RI.pixmap(icon, 17, T.FAINT if dim else ACCENT, T.FAINT if dim else "")))
            i.setForeground(1, QColor(T.MUTED))
            i.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            i.setToolTip(0, text)
            if dim:
                i.setForeground(0, QColor(T.FAINT))
            i.setData(0, Qt.UserRole, key)
            up.addChild(i) if up else t.addTopLevelItem(i)
            if key == v.item:
                cur = i
            return i

        def add(n, up, off):
            off = off or not n["visible"]
            mats = [p["mat"] for p in v.doc["meshes"][n["mesh"]]["prims"]] if n["mesh"] else []
            m = v.model_of(n["id"]) if not n.get("parent") else ""
            state = v.states.get(m)
            right = {"modified": tr("ha cambiado"), "missing": tr("no se encuentra")}.get(state) or (
                SOURCES.get(LNK.source(v.doc, m).get("kind"), tr("archivo")) if m else v.doc["materials"][mats[0]]["name"] if mats and mats[0] in v.doc["materials"]
                and len(set(mats)) == 1 else f"{len(set(mats))} materiales" if mats else "")
            i = row(up, n["name"], right, "backdrop" if n.get("role") == "backdrop" else "cube" if kids.get(n["id"]) or m else "paint", ("node", n["id"]), off)
            if state in ("modified", "missing"):
                i.setForeground(1, QColor(T.WARN))
            for k in kids.get(n["id"], []):
                add(k, i, off)
            i.setExpanded(n["id"] not in shut and (up is None or len(kids.get(n["id"], [])) <= 12))
        for n in kids.get(None, []):
            add(n, None, False)
        for li in v.doc["lights"]:
            what = f"{li['kelvin']:.0f} K" if li["kelvin"] else LT.TYPE_NAMES[li["type"]].lower()
            row(None, li["name"], (f"{li['ev']:+.1f} EV".replace(".", ",") if li["ev"] else what), li["type"], ("light", li["id"]), not li["on"])
        env = v.doc["env"]
        row(None, tr("Entorno"), tr("Foto de 360°") if env["kind"] == "photo" else glsl.ENVIRONMENTS.get(env["kind"], {}).get("name", ""), "env", ("env", ""))
        for s in v.doc["shots"]:
            row(None, s["name"], f"{s['focal']:.0f} mm" + (f" · f/{coma(s['fstop']):g}" if s["fstop"] else ""), "camera", ("shot", s["id"]))
        t.setCurrentItem(cur)
        if cur:
            t.scrollToItem(cur)
        t.blockSignals(False)

    def _items(self):
        def walk(i):
            yield i
            for k in range(i.childCount()):
                yield from walk(i.child(k))
        for k in range(self.tree.topLevelItemCount()):
            yield from walk(self.tree.topLevelItem(k))

    def _tree_click(self, i, _c) -> None:
        kind = i.data(0, Qt.UserRole)[0]
        self.show_tab({"light": "light", "env": "light", "shot": "camera"}.get(kind, self.tab if self.tab in ("scene", "materials") else "scene"))

    def _tree_menu(self, pos) -> None:
        i = self.tree.itemAt(pos)
        if i is None:
            return
        kind, x = i.data(0, Qt.UserRole)
        self.v.select(kind, x)
        m = self.item_menu(kind, x)
        if m.actions():
            m.exec(self.tree.viewport().mapToGlobal(pos))

    def item_menu(self, kind: str, x: str) -> QMenu:
        v, m = self.v, QMenu(self.tree)
        if kind == "node":
            on = SC.node(v.doc, x)["visible"]
            m.addAction(tr("Ocultar") if on else tr("Enseñar"), lambda: v.set_visible(x, not on))
            m.addAction(tr("Volver a verlo todo") if v.viewer.isolated else tr("Ver solo esto"), v.isolate)
            m.addAction(tr("Apoyar en el suelo"), v.to_floor)
        if kind == "light":
            on = v.light()["on"]
            m.addAction(tr("Apagar") if on else tr("Encender"), lambda: v.edit_light("on", on=not on))
        if kind in ("light", "shot"):
            m.addAction(tr("Duplicar"), v.duplicate_item)
        if kind != "env":
            m.addAction(tr("Cambiar el nombre…"), v.rename_item)
            m.addSeparator()
            m.addAction(tr("Quitar"), v.delete_item)
        return m

    # --- centro
    def _floats(self) -> None:
        v, host = self.v, self.center
        self.tools = QFrame(host)
        self.tools.setObjectName("rdFloat")
        lay = QVBoxLayout(self.tools)
        lay.setContentsMargins(5, 5, 5, 5)
        lay.setSpacing(2)
        self.tool_btn = {}
        for k, t, tip, key in TOOLS:
            b = QToolButton()
            b.setCheckable(True)
            b.setIcon(RI.icon(k, ACCENT))
            b.setIconSize(QSize(20, 20))
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"<b>{tr(t)}</b>{f' · {key}' if key else ''}<br>{tr(tip)}")
            b.setAccessibleName(tr(t))
            b.clicked.connect(lambda _=0, k=k: v.set_tool("select" if v.tool() == k else k))
            lay.addWidget(b)
            self.tool_btn[k] = b
        self.views = QFrame(host)
        self.views.setObjectName("rdFloat")
        h = QHBoxLayout(self.views)
        h.setContentsMargins(8, 3, 4, 3)
        h.setSpacing(4)
        h.addWidget(label("VISTAS DEL MODELO", "rdLbl", False))
        self.modes = {}
        for k, t, ic in (("single", "Solo 3D", "cube"), ("quad", "Cuatro vistas", "grid4")):
            b = QPushButton(QIcon(RI.pixmap(ic, 14, ACCENT)), tr(t))
            b.setCheckable(True)
            b.clicked.connect(lambda _=0, k=k: self.set_views(k))
            h.addWidget(b)
            self.modes[k] = b
        self.pills = QWidget(host)
        p = QHBoxLayout(self.pills)
        p.setContentsMargins(0, 0, 0, 0)
        p.setSpacing(8)
        self.live_btn = self._pill("Vista en vivo", "Al parar, la imagen se ve como saldrá (Mayús+V)", self.set_live)
        self.cam_btn = self._pill("Por la cámara", "Ver y mover por la cámara elegida, con su encuadre", v.look_through)
        p.addWidget(self.live_btn)
        p.addWidget(self.cam_btn)
        put(self.live_btn, True)
        self.toast = QLabel(host)
        self.toast.setObjectName("rdSay")
        self.toast.hide()
        self._quiet = QTimer(self, singleShot=True, timeout=self.toast.hide)
        self.empty = self._empty(host)
        self._modes()

    def _pill(self, text, tip, fn) -> QPushButton:
        b = QPushButton(tr(text))
        b.setObjectName("rdPill")
        b.setCheckable(True)
        b.setToolTip(tr(tip))
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda on: fn(bool(on)))
        return b

    def set_live(self, on: bool) -> None:
        put(self.live_btn, on)
        self.viewer.set_live(on)

    def set_views(self, mode: str) -> None:
        self.viewer.set_mode(mode)
        self.viewer.touch()
        self._modes()

    def _modes(self) -> None:
        for k, b in self.modes.items():
            put(b, k == self.viewer.layout3d.mode)

    def _empty(self, host) -> QFrame:
        from render_view import READY
        v = self.v
        f = QFrame(host)
        f.setObjectName("rdEmpty")
        f.setFixedWidth(470)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setObjectName("rdLogo")
        ic.setPixmap(BI.pixmap("render", 44))
        lay.addWidget(ic, 0, Qt.AlignHCenter)
        lay.addWidget(label("Aún no hay nada que renderizar", "rdTitle", False), 0, Qt.AlignHCenter)
        t = label("Trae un modelo y RENDER le pone luz, materiales y cámara. El original no se toca.")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        lay.addWidget(button("Importar un archivo 3D (GLB u OBJ)…", v.import_dialog, "También puedes soltarlo aquí", True))
        r = QGridLayout()
        for i, (t, fn, tip) in enumerate((("Traer una pieza de FORMS…", v.bring_piece, "Una pieza o un ensamblaje, con sus materiales; queda enlazado"),
                                          ("Traer una figura de SCULPT…", v.bring_figure, "Con sus colores, y queda enlazada"),
                                          ("Traer una prenda de FASHION…", v.bring_garment, "Entra ya caída, con su arte, y queda enlazada"),
                                          ("Traer un vehículo de SIGNAGE…", v.bring_vehicle, "Entra con sus láminas y queda enlazado"))):
            r.addWidget(button(t, fn, tip), i // 2, i % 2)
        lay.addLayout(r)
        lay.addWidget(label("ESCENA CON LA QUE EMPEZAR", "rdLbl"))
        self.start = {}
        g = QGridLayout()
        for i, (k, t, *_x) in enumerate(READY):
            b = chip(tr(t))
            b.clicked.connect(lambda _=0, k=k: v.ready(k))
            g.addWidget(b, i // 2, i % 2)
            self.start[k] = b
        lay.addLayout(g)
        return f

    def fit_bar(self) -> None:
        """La barra de abajo, a lo que hay: sin el rótulo, con el nombre solo en la salida elegida y sin la tecla en «Renderizar»."""
        for small in range(4):
            self.go.setText(self._go_text.split(" · ")[0] if small == 3 else self._go_text)
            room = 9999 if not self.bar.isVisible() else self.bar.width() - self.go.sizeHint().width() - 8
            self.out_lbl.setVisible(small == 0)
            for k, b in self.outs.items():
                t = "" if small >= 2 and not b.isChecked() else b.accessibleName()
                if b.text() != t:
                    b.setText(t)
            self.out_box.layout().invalidate()
            if self.out_box.layout().minimumSize().width() <= room:
                break

    def eventFilter(self, o, e) -> bool:
        if o is self.bar and e.type() in (QEvent.Resize, QEvent.Show):
            self.fit_bar()
        if o is self.center and e.type() in (QEvent.Resize, QEvent.Show):
            self.place()
        return False

    def place(self) -> None:
        w, h = self.center.width(), self.center.height()
        for f in (self.tools, self.views, self.pills, self.toast, self.empty):
            f.adjustSize()
        self.tools.move(12, 12)
        self.views.move(24 + self.tools.width(), 12)
        self.pills.move(w - self.pills.width() - 14, h - self.pills.height() - 14)
        self.toast.move((w - self.toast.width()) // 2, h - self.toast.height() - 54)
        self.empty.move(max(0, (w - self.empty.width()) // 2), max(0, (h - self.empty.height()) // 2))

    def say(self, text: str, ms: int = 5000) -> None:
        self.toast.setText(text)
        self.toast.show()
        self.toast.raise_()
        self.place()
        self._quiet.start(ms) if ms else self._quiet.stop()

    def _busy(self, text: str) -> None:
        self.say(text, 0) if text else self.toast.hide()

    # --- abajo
    def _bottom(self) -> QFrame:
        v = self.v
        f = QFrame()
        f.setObjectName("rdBar")
        f.setFixedHeight(56)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 0, 12, 0)
        self.bar = QStackedWidget()
        lay.addWidget(self.bar)
        a = QWidget()
        row = QHBoxLayout(a)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        self.out_box = QWidget()
        h = QHBoxLayout(self.out_box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(7)
        self.out_area = QScrollArea()                         # si no cabe se encoge y, si aún no, se desplaza: nunca ensancha la ventana
        self.out_area.setObjectName("rdScroll")
        self.out_area.setWidgetResizable(True)
        self.out_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.out_area.setMinimumWidth(120)
        self.out_area.setFixedHeight(48)
        self.out_area.setWidget(self.out_box)
        self.bar.installEventFilter(self)
        row.addWidget(self.out_area, 1)
        self.out_lbl = label("SALIDA", "rdLbl", False)
        h.addWidget(self.out_lbl)
        self.outs = {}
        g = QButtonGroup(self)
        for k, t in OUTPUTS:
            b = QPushButton(QIcon(RI.pixmap(k, 17, ACCENT)), tr(t))
            b.setObjectName("rdOut")
            b.setAccessibleName(tr(t))
            b.setToolTip(tr(t))
            b.setCheckable(True)
            b.clicked.connect(lambda _=0, k=k: v.set_output(kind=k))
            g.addButton(b)
            h.addWidget(b)
            self.outs[k] = b
        self.outs["path"].setToolTip(tr("Un vídeo que va de una cámara a la siguiente"))
        self.size_btn = QPushButton()
        self.size_btn.setToolTip(tr("El tamaño se cambia en Cámara"))
        self.size_btn.clicked.connect(lambda: self.show_tab("camera"))
        h.addWidget(self.size_btn)
        self.fmt = QComboBox()
        for k, t in Q.OUT.items():
            self.fmt.addItem(t, k)
        self.fmt.setAccessibleName(tr("Formato"))
        self.fmt.setItemData(self.fmt.count() - 1, tr("La imagen y, en capas apagadas, cada objeto recortado, cada luz, las sombras y la profundidad. Tarda varias veces más"), Qt.ToolTipRole)
        self.fmt.activated.connect(lambda i: v.set_output(format=self.fmt.itemData(i)))
        h.addWidget(self.fmt)
        self.turn = QComboBox()
        for t, s, n in (("Vídeo de 6 s", 6, 0), ("Vídeo de 10 s", 10, 0), ("24 fotos", 6, 24), ("36 fotos", 6, 36), ("72 fotos", 6, 72), ("Página web", 6, -36)):
            self.turn.addItem(tr(t), (s, n))
        self.turn.setItemData(self.turn.count() - 1, tr("Un archivo .html que se gira con el dedo o el ratón: para tu web o tu tienda. Lo lleva todo dentro"), Qt.ToolTipRole)
        self.turn.setAccessibleName(tr("Cómo sale el giro"))
        self.turn.activated.connect(lambda i: v.set_output(seconds=float(self.turn.itemData(i)[0]), photos=self.turn.itemData(i)[1]))
        h.addWidget(self.turn)
        self.opens = QCheckBox(tr("Abrir y cerrar"))
        self.opens.setToolTip(tr("Mientras gira, las piezas salen y vuelven a su sitio, y el corte entra y sale"))
        self.opens.clicked.connect(lambda on: v.set_output(open=bool(on)))
        h.addWidget(self.opens)
        self.secs = QSpinBox()
        self.secs.setRange(1, 30)
        self.secs.setSuffix(tr(" s por tramo"))
        self.secs.setKeyboardTracking(False)
        self.secs.setFixedWidth(112)
        self.secs.valueChanged.connect(lambda n: v.set_output(seconds=n * 2.0))
        h.addWidget(self.secs)
        self.sim = QCheckBox(tr("Simulación"))
        self.sim.setToolTip(tr("Pone «Simulación, no válida para producción» en la imagen guardada. En el programa se ve siempre"))
        self.sim.clicked.connect(lambda on: v.set_output(label=bool(on)))
        h.addWidget(self.sim)
        seg = QFrame()
        seg.setObjectName("rdSeg")
        seg.setFixedHeight(34)
        s = QHBoxLayout(seg)
        s.setContentsMargins(2, 2, 2, 2)
        s.setSpacing(1)
        self.quality = {}
        g2 = QButtonGroup(self)
        for k, (t, n) in ST.QUALITY.items():
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.setStyleSheet("min-height: 26px; padding: 0 10px; font-size: 12px;")
            b.setToolTip(tr("Rápido, para probar") if k == "draft" else tr("Sombras y bordes limpios, para entregar"))
            b.clicked.connect(lambda _=0, k=k: v.set_output(quality=k))
            g2.addButton(b)
            s.addWidget(b)
            self.quality[k] = b
        h.addWidget(seg)
        h.addStretch(1)
        self.go = button("Renderizar · F12", v.render, "", True)
        self._go_text = self.go.text()
        row.addWidget(self.go)
        self.bar.addWidget(a)
        w = QWidget()
        j = QHBoxLayout(w)
        j.setContentsMargins(0, 0, 0, 0)
        j.setSpacing(12)
        j.addWidget(label("RENDERIZANDO", "rdLbl", False))
        self.prog = QProgressBar()
        self.prog.setObjectName("rdProg")
        self.prog.setTextVisible(False)
        self.prog.setRange(0, 1000)
        j.addWidget(self.prog, 1)
        self.left_txt = label("", "rdName", False)
        j.addWidget(self.left_txt)
        self.pause = button("Pausar", v.pause_render)
        j.addWidget(self.pause)
        j.addWidget(button("Cancelar", v.cancel_render))
        self.bar.addWidget(w)
        return f

    # --- derecha
    def _right(self) -> None:
        lay = QVBoxLayout(self.right)
        lay.setContentsMargins(14, 10, 8, 8)
        lay.setSpacing(6)
        h = QHBoxLayout()
        self.title = label("Objeto", "rdTitle", False)
        h.addWidget(self.title, 1)
        self.folds[1].attach_header(h)
        lay.addLayout(h)
        self.pages = QStackedWidget()
        lay.addWidget(self.pages, 1)
        self.page = {}
        for k, fn in (("scene", self._p_object), ("light", self._p_light), ("materials", self._p_materials), ("camera", self._p_camera), ("result", self._p_result)):
            a = QScrollArea()
            a.setWidgetResizable(True)
            a.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            w = QWidget()
            pv = QVBoxLayout(w)
            pv.setContentsMargins(0, 0, 6, 10)
            pv.setSpacing(8)
            if k in HINTS:
                pv.addWidget(label(HINTS[k]))
            fn(pv)
            if k != "result":
                pv.addStretch(1)
            a.setWidget(w)
            self.pages.addWidget(a)
            self.page[k] = a

    def _group(self, lay, title: str = "") -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        g = QVBoxLayout(w)
        g.setContentsMargins(0, 4, 0, 0)
        g.setSpacing(7)
        if title:
            g.addWidget(label(title, "rdLbl"))
        lay.addWidget(w)
        return w, g

    def _p_object(self, lay) -> None:
        v = self.v
        self.o_none = label("Elige algo en el árbol o en el visor para colocarlo.")
        lay.addWidget(self.o_none)
        self.o_box, g = self._group(lay)
        self.o_name = label("", "rdName")
        g.addWidget(self.o_name)
        self.o_size = label("")
        g.addWidget(self.o_size)

        def pos(_=0):
            v.place_node(v.item[1], pos=[n.value() for n in self.o_pos])

        def turn(_=0):
            v.place_node(v.item[1], turn=[n.value() for n in self.o_turn])
        g.addWidget(label("POSICIÓN", "rdLbl"))
        self.o_pos = [Num(t, -1e6, 1e6, pos, 1, 1, " mm", False, tip) for t, tip in (
            ("De lado", "Del centro del objeto"), ("De alto", "De su base al suelo"), ("De fondo", "Hacia ti, positivo"))]
        g.addWidget(self.o_pos[0])
        g.addWidget(self.o_pos[1])
        g.addWidget(self.o_pos[2])
        g.addWidget(label("GIRO Y TAMAÑO", "rdLbl"))
        self.o_turn = [Num(t, -180, 180, turn, 5, 1, "°") for t in ("Cabeceo", "Giro", "Vuelco")]
        for n in (self.o_turn[1], self.o_turn[0], self.o_turn[2]):
            g.addWidget(n)
        self.o_scale = Num("Escala", 1, 100000, lambda s: v.place_node(v.item[1], scale=s / 100), 5, 1, " %", False)
        g.addWidget(self.o_scale)
        g.addWidget(flow(button("Apoyar en el suelo", v.to_floor), button("Elegir el modelo entero", lambda: v.select("node", v.top_of(v.item[1])))))
        self.o_src, s = self._group(lay, "DE DÓNDE VIENE")
        self.o_file = label("", "rdName")
        s.addWidget(self.o_file)
        self.o_where = label("")
        s.addWidget(self.o_where)
        self.o_about = label("")
        s.addWidget(self.o_about)
        self.o_warn = QFrame()
        self.o_warn.setObjectName("rdWarn")
        w = QVBoxLayout(self.o_warn)
        self.o_msg = label("", "rdName")
        w.addWidget(self.o_msg)
        self.o_see = QPushButton(tr("Ver cómo queda"))
        self.o_see.setCheckable(True)
        self.o_see.setToolTip(tr("Enseña el cambio sin guardarlo; otra vez, vuelve"))
        self.o_see.clicked.connect(lambda on: v.preview_update(self._mid(), bool(on)))
        self.o_upd = button("Actualizar", lambda: v.update_model(self._mid()), "Materiales cambiados, luces y cámara se quedan como están", True)
        w.addWidget(flow(self.o_see, self.o_upd))
        s.addWidget(self.o_warn)
        s.addWidget(label("Nada se actualiza solo."))
        self.o_open = button("Abrir en su módulo ›", lambda: v.open_source(self._mid()))
        self.o_unlink = button("Dejar de enlazar", lambda: v.unlink_model(self._mid()), "Se queda como está y ya no avisa")
        s.addWidget(flow(self.o_open, self.o_unlink))

    def _mid(self) -> str:
        return self.v.model_of(self.v.top_of(self.v.item[1])) if self.v.item[0] == "node" else ""

    def _p_light(self, lay) -> None:
        v = self.v
        _w, g = self._group(lay, "LUZ PREPARADA")
        self.l_rec = []
        for r in LT.recipes():
            b = chip(tr(r["name"]), checkable=False)
            b.clicked.connect(lambda _=0, i=r["id"]: v.recipe(i))
            self.l_rec.append(b)
        g.addWidget(flow(*self.l_rec))
        self.l_box, g = self._group(lay, "LUZ ELEGIDA")
        self.l_name = label("", "rdName")
        g.addWidget(self.l_name)
        self.l_on = check("Encendida", lambda on: v.edit_light("on", on=on))
        g.addWidget(self.l_on)
        self.l_ev = Num("Potencia", -6, 6, lambda x: v.edit_light("ev", ev=x), 0.5, 1, " EV", tip="Un punto más es el doble de luz")
        self.l_k = Num("Color", 2000, 12000, lambda x: v.edit_light("kelvin", kelvin=x), 100, 0, " K", tip="Bajo es cálido, alto es frío")
        self.l_soft = Num("Suavidad", 0, 100, lambda x: v.edit_light("soft", soft=x / 100), 5, 0, " %", tip="Más suave es una luz más grande: sombra más difusa")
        self.l_dist = Num("Distancia", 1, 100000, lambda x: v.edit_light("dist", dist=x), 50, 0, " mm", log=True, tip="Con la misma luz sobre el objeto")
        self.l_cone = Num("Cono", 2, 85, lambda x: v.edit_light("outer", outer=x, inner=x * 0.7), 2, 0, "°")
        for n in (self.l_ev, self.l_k, self.l_soft, self.l_dist, self.l_cone):
            g.addWidget(n)
        self.l_gobo = Pick("Sombra de", [*glsl.GOBOS.items(), ("image", "Tu imagen…")], v.pick_gobo, "Lo que hay delante de la luz")
        g.addWidget(self.l_gobo)
        self.l_gobo_k = Num("Fuerza", 0, 100, lambda x: v.edit_light("gobo_strength", gobo_strength=x / 100), 5, 0, " %", tip="Lo oscura que es esa sombra")
        g.addWidget(self.l_gobo_k)
        self.l_img = QWidget()
        gi = QVBoxLayout(self.l_img)
        gi.setContentsMargins(0, 0, 0, 0)
        gi.setSpacing(7)
        self.l_img_name = label("", "rdHint")
        gi.addWidget(self.l_img_name)
        self.l_img_size = Num("Tamaño", 5, 1000, lambda x: v.edit_light("gobo_size", gobo_size=x / 100), 10, 0, " %", log=True)
        self.l_img_turn = Num("Giro", -180, 180, lambda x: v.edit_light("gobo_turn", gobo_turn=x), 5, 0, "°")
        gi.addWidget(self.l_img_size)
        gi.addWidget(self.l_img_turn)
        self.l_img_inv = check("Al revés: el dibujo es luz", lambda on: v.edit_light("gobo_invert", gobo_invert=on), "Cambia sombra por luz: tu logotipo iluminado sobre la pared")
        gi.addWidget(self.l_img_inv)
        gi.addWidget(flow(button("Cambiar la imagen…", v.gobo_dialog, "PNG, JPG, TIFF, WebP o SVG. Se copia en la escena; la tuya no se toca")))
        g.addWidget(self.l_img)
        self.l_sh = check("Hace sombra", lambda on: v.edit_light("shadow", shadow=on))
        g.addWidget(self.l_sh)
        self.l_parts = QPushButton()
        self.l_parts.setCheckable(True)
        self.l_parts.setToolTip(tr("Quita la luz, el brillo o la sombra de una pieza sin tocar las demás"))
        self.l_parts.clicked.connect(lambda _on: self.light_values())
        g.addWidget(self.l_parts)
        self.l_list = LightPieces(v)
        g.addWidget(self.l_list)
        self.l_solo = QPushButton(tr("Ver solo esta luz"))
        self.l_solo.setCheckable(True)
        self.l_solo.clicked.connect(lambda on: v.solo_light(bool(on)))
        self.l_shine = QPushButton(tr("Brillo donde toques"))
        self.l_shine.setCheckable(True)
        self.l_shine.setToolTip(tr("Toca la pieza y la luz se coloca para que su brillo caiga ahí"))
        self.l_shine.clicked.connect(lambda on: v.set_tool("shine" if on else "select"))
        for b in (self.l_shine, self.l_solo):         # elegido va en negrita: que no se le corten las letras
            f = QFont(b.font())
            f.setPixelSize(13)
            f.setBold(True)
            b.setMinimumWidth(QFontMetrics(f).horizontalAdvance(b.text()) + 32)
        g.addWidget(flow(self.l_shine, button("Apuntar al objeto", v.aim_light), self.l_solo))
        _w, g = self._group(lay, "ENTORNO")
        self.e_kind = Pick("Luz de", [(k, e["name"]) for k, e in glsl.ENVIRONMENTS.items()] + [("photo", "Foto de 360°…")], self._env_kind)
        g.addWidget(self.e_kind)
        self.e_str = Num("Intensidad", 0, 4, lambda x: v.edit_env(strength=x), 0.1, 2)
        self.e_rot = Num("Giro", -180, 180, lambda x: v.edit_env(rotation=x), 5, 0, "°")
        g.addWidget(self.e_str)
        g.addWidget(self.e_rot)
        self.e_show = check("Se ve detrás", lambda on: v.edit_env(show=on), "Si no, solo ilumina y se refleja")
        g.addWidget(self.e_show)
        self.e_blur = Num("Desenfoque", 0, 1, lambda x: v.edit_env(blur=x), 0.05, 2)
        g.addWidget(self.e_blur)
        g.addWidget(label("COLOR DEL FONDO", "rdLbl"))
        self.b_kind = Pick("Fondo", [("", "El de siempre"), ("up", "Degradado hacia arriba"), ("center", "Degradado desde el centro")], v.set_gradient,
                           "Detrás de la pieza. Con el fondo infinito puesto se pinta en él y la sombra se queda")
        g.addWidget(self.b_kind)
        self.b_ready = []
        for k, name, *_x in LT.GRADIENTS:
            b = chip(tr(name), checkable=False)
            b.clicked.connect(lambda _=0, k=k: v.ready_gradient(k))
            self.b_ready.append(b)
        g.addWidget(flow(*self.b_ready))
        self.b_box = QWidget()
        bg = QVBoxLayout(self.b_box)
        bg.setContentsMargins(0, 0, 0, 0)
        bg.setSpacing(7)
        self.b_names, self.b_colors = [], []
        for k in ("a", "b"):
            row = QHBoxLayout()
            lb = label("", "rdHint", False)
            lb.setFixedWidth(82)
            row.addWidget(lb)
            c = ColorButton(lambda c, k=k: v.edit_gradient(**{k: c}))
            row.addWidget(c, 1)
            bg.addLayout(row)
            self.b_names.append(lb)
            self.b_colors.append(c)
        bg.addWidget(flow(button("Cambiar uno por otro", v.swap_gradient, "El color de arriba, abajo; el del centro, a los bordes")))
        g.addWidget(self.b_box)

    def _env_kind(self, k: str) -> None:
        self.v.photo_dialog() if k == "photo" else self.v.edit_env(kind=k)
        self.sync()

    def _p_materials(self, lay) -> None:
        v = self.v
        self.m_photo = button("Con tus fotos…", v.photo_material,
                              "Una foto tuya de una tela, una madera… o las imágenes de una textura (color, relieve, rugosidad): eligiendo una, vienen las demás")
        lay.addWidget(flow(self.m_photo))
        self.m_chips = QWidget()
        FlowLayout(self.m_chips, 6)
        lay.addWidget(self.m_chips)
        self.m_list = QListWidget()
        self.m_list.setObjectName("rdList")
        self.m_list.setViewMode(QListWidget.IconMode)
        self.m_list.setIconSize(QSize(56, 56))
        self.m_list.setGridSize(QSize(90, 98))
        self.m_list.setResizeMode(QListWidget.Adjust)
        self.m_list.setMovement(QListWidget.Static)
        self.m_list.setWordWrap(True)
        self.m_list.setFixedHeight(204)
        self.m_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.m_list.itemClicked.connect(lambda i: v.use_material(i.data(Qt.UserRole)))
        self.m_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.m_list.customContextMenuRequested.connect(self._mat_menu)
        self.m_list.setAccessibleName(tr("Materiales"))
        lay.addWidget(self.m_list)
        self.m_box, g = self._group(lay, "MATERIAL DE LA ESCENA")
        self.m_name = label("", "rdName")
        g.addWidget(self.m_name)
        row = QHBoxLayout()
        lb = label("Color", "rdHint", False)
        lb.setFixedWidth(82)
        row.addWidget(lb)
        self.m_color = ColorButton(lambda c: v.edit_material(color=c))
        row.addWidget(self.m_color, 1)
        g.addLayout(row)
        self.m_rough = Num("Rugosidad", 0, 1, lambda x: v.edit_material(roughness=x), 0.05, 2, tip="0 es un espejo; 1, mate del todo")
        self.m_metal = check("Metálico", lambda on: v.edit_material(metallic=1.0 if on else 0.0))
        self.m_coat = Num("Barniz", 0, 1, lambda x: v.edit_material(clearcoat=x), 0.1, 2)
        self.m_glass = Num("Cristal", 0, 1, lambda x: v.edit_material(transmission=x), 0.1, 2, tip="Deja pasar la luz, como el cristal")
        self.m_glow = Num("Brilla", 0, 50, lambda x: v.edit_material(emissive_strength=x), 1, 1, tip="Da luz propia")
        for w in (self.m_rough, self.m_metal, self.m_coat, self.m_glass, self.m_glow):
            g.addWidget(w)
        self.m_scale = Num("Dibujo", 5, 2000, self._zoom, 10, 0, " %", tip="Tamaño del dibujo; al 100 %, el real", log=True)
        self.m_rot = Num("Giro", -180, 180, lambda x: self._place(rotation=x), 5, 0, "°")
        self.m_wide = Num("Mide", 0.1, 100000, self._wide, 5, 1, " mm", False, tip="El ancho de tu foto en la realidad: así el dibujo sale a su tamaño")
        self.m_bump = Num("Relieve", 0, 400, lambda x: v.edit_material(normal_scale=x / 100), 10, 0, " %")
        g.addWidget(self.m_wide)
        g.addWidget(self.m_bump)
        g.addWidget(self.m_scale)
        g.addWidget(self.m_rot)
        g.addWidget(flow(button("Duplicar y cambiar", v.split_material, "La pieza elegida pasa a tener el suyo"),
                         button("Guardar en mis materiales", v.save_material)))
        self.f_box, g = self._group(lay, "ACABADOS")
        self.f_hint = label("El mismo producto en varios colores o materiales. Ponlo como lo quieres y guárdalo; luego cambia y guarda el siguiente.")
        g.addWidget(self.f_hint)
        self.f_list = QListWidget()
        self.f_list.setObjectName("rdList")
        self.f_list.setIconSize(QSize(44, 22))
        self.f_list.setAccessibleName(tr("Acabados"))
        self.f_list.itemClicked.connect(lambda i: v.put_finish(i.data(Qt.UserRole)))
        self.f_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.f_list.customContextMenuRequested.connect(self._finish_menu)
        g.addWidget(self.f_list)
        self.f_all = button("Renderizar todos", lambda: v.render(all_finishes=True), "Una imagen, o un giro, de cada acabado: lo que esté elegido en la salida")
        g.addWidget(flow(button("Guardar este acabado", v.save_finish, "Los materiales de todas las piezas, como están ahora"), self.f_all))

    def _finish_menu(self, pos) -> None:
        i = self.f_list.itemAt(pos)
        if i is None:
            return
        v, fid, menu = self.v, i.data(Qt.UserRole), QMenu(self.f_list)
        for t, fn in (("Guardar aquí lo de ahora", v.save_finish), ("Cambiar el nombre…", v.rename_finish), ("Quitar", v.drop_finish)):
            menu.addAction(tr(t), lambda fn=fn: fn(fid))
        menu.exec(self.f_list.viewport().mapToGlobal(pos))

    def finish_values(self) -> None:
        """Los acabados guardados, con el que está puesto marcado."""
        doc = self.v.doc
        got, on = doc.get("finishes") or [], FN.current(doc)
        self.f_box.setVisible(not self.v.empty)
        self.f_list.clear()
        for f in got:
            i = QListWidgetItem(swatches(FN.colours(f)), f["name"])
            i.setData(Qt.UserRole, f["id"])
            i.setToolTip(tr("Clic: ponerlo. Botón derecho: guardar aquí lo de ahora, cambiar el nombre o quitarlo"))
            self.f_list.addItem(i)
            if f["id"] == on:
                self.f_list.setCurrentItem(i)
        self.f_list.setVisible(bool(got))
        self.f_list.setFixedHeight(min(6, max(1, len(got))) * max(34, self.f_list.sizeHintForRow(0)) + 6)
        self.f_hint.setVisible(len(got) < 2)
        self.f_all.setVisible(bool(got))

    def _zoom(self, x: float) -> None:
        """Lo grande que se ve el dibujo: en mm sobre la pieza, o las veces que se repite."""
        m = self.v.doc["materials"].get(self.v.mat_id)
        if m:
            self._place(**({"zoom": x / 100} if m["tex"]["map"] == "real" else {"scale": [100 / x, 100 / x]}))

    def _wide(self, mm: float) -> None:
        m = self.v.doc["materials"].get(self.v.mat_id)
        if m:
            w, h = m["tex"]["size"]
            self._place(size=[mm, h * mm / w])

    def _place(self, **kw) -> None:
        m = self.v.doc["materials"].get(self.v.mat_id)
        if m:
            self.v.edit_material(tex={**m["tex"], **kw})

    def _mat_menu(self, pos) -> None:
        i = self.m_list.itemAt(pos)
        m = next((x for x in self.v.lib.all() if i and x["id"] == i.data(Qt.UserRole)), None)
        if m and m["mine"]:
            menu = QMenu(self.m_list)
            menu.addAction(tr("Quitar de mis materiales"), lambda: (self.v.lib.delete(m["id"]), self.fill_library(self.category)))
            menu.exec(self.m_list.viewport().mapToGlobal(pos))

    def fill_library(self, category: str = "") -> None:
        items = self.v.lib.all()
        cats = list(dict.fromkeys(m["category"] for m in items))
        self.category = category if category in cats else (cats[0] if cats else "")
        lay = self.m_chips.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for c in cats:
            b = chip(tr(c))
            put(b, c == self.category)
            b.clicked.connect(lambda _=0, c=c: self.fill_library(c))
            lay.addWidget(b)
            b.show()
        self.m_list.clear()
        self.cards = {}
        for m in items:
            if m["category"] == self.category:
                x = m["material"]
                pm = self.samples.get(m) or ball(x.get("color", "#CCCCCC"), x.get("metallic", 0), x.get("roughness", 0.5))
                i = QListWidgetItem(plain(pm), m["name"])
                i.setData(Qt.UserRole, m["id"])
                i.setToolTip(m["name"])
                i.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
                self.m_list.addItem(i)
                self.cards[m["id"]] = i

    def _sample(self, lib_id: str, pm: QPixmap) -> None:
        if lib_id in self.cards and pm is not None:
            self.cards[lib_id].setIcon(plain(pm))

    def _p_camera(self, lay) -> None:
        v = self.v
        lay.addWidget(flow(button("＋ Cámara", v.add_camera, "Donde estás mirando"), button("Desde esta vista", v.from_view, "Trae la cámara a lo que ves"),
                           button("Encuadrar", v.fit_camera, "Todo dentro del encuadre")))
        self.c_box, g = self._group(lay)
        self.c_name = label("", "rdName")
        g.addWidget(self.c_name)
        g.addWidget(label("ENCUADRE", "rdLbl"))
        self.c_focal = Num("Objetivo", 14, 300, lambda x: v.edit_shot(focal=x), 5, 0, " mm", log=True, tip="El objeto no cambia de tamaño; cambia la perspectiva")
        self.c_dist = Num("Distancia", 1, 1e6, lambda x: self._cam(dist=x), 50, 0, " mm", False)
        self.c_high = Num("Altura", -1e6, 1e6, lambda x: self._cam(high=x), 50, 0, " mm", False, "De la cámara al suelo")
        for n in (self.c_focal, self.c_dist, self.c_high):
            g.addWidget(n)
        self.c_lock = check("Bloquear la cámara", lambda on: v.edit_shot(locked=on), "Girar la vista ya no la mueve")
        self.c_thirds = check("Guías de tercios", self._thirds)
        g.addWidget(self.c_lock)
        g.addWidget(self.c_thirds)
        g.addWidget(label("TAMAÑO", "rdLbl"))
        self.c_ratio = {}
        for k in SH.RATIOS:
            b = chip(k)
            b.clicked.connect(lambda _=0, k=k: v.edit_shot(size=SH.ratio_size(k, max(v.shot()["size"]))))
            self.c_ratio[k] = b
        g.addWidget(flow(*self.c_ratio.values()))
        row = QHBoxLayout()
        self.c_size = []
        for i in (0, 1):
            s = QSpinBox()
            s.setRange(SH.MIN_PX, SH.MAX_PX)
            s.setSuffix(" px")
            s.setKeyboardTracking(False)
            s.setAccessibleName(tr("Ancho") if i == 0 else tr("Alto"))
            s.valueChanged.connect(lambda _=0: v.edit_shot(size=[x.value() for x in self.c_size]))
            row.addWidget(s, 1)
            self.c_size.append(s)
        g.addLayout(row)
        g.addWidget(label("ZONA", "rdLbl"))
        self.c_region = label("")
        g.addWidget(self.c_region)
        self.c_region_off = button("Renderizar todo", lambda: v.set_region(None))
        g.addWidget(flow(button("Elegir una zona", lambda: v.set_tool("region"), "Solo se renderiza esa parte, en la vista y en la imagen"), self.c_region_off))
        g.addWidget(label("ENFOQUE", "rdLbl"))
        self.c_f = Pick("Diafragma", [(f, f"f/{coma(f):g}" if f else "Todo nítido") for f in SH.FSTOPS], lambda f: v.edit_shot(fstop=float(f)))
        g.addWidget(self.c_f)
        self.c_dof = label("")
        g.addWidget(self.c_dof)
        g.addWidget(flow(button("Tocar dónde enfocar", lambda: v.set_tool("focus"))))
        g.addWidget(label("EXPOSICIÓN Y COLOR", "rdLbl"))
        self.c_auto = check("Medir la luz sola", lambda on: v.edit_shot(auto=on))
        self.c_ev = Num("Exposición", -5, 5, lambda x: v.edit_shot(exposure=x), 0.5, 1, " EV")
        self.c_tone = Pick("Color", [("neutral", "Fiel"), ("filmic", "De película")], lambda k: v.edit_shot(tone=k),
                           "Fiel: los colores salen como son. De película: con más contraste")
        self.c_glow = Num("Halo", 0, 100, lambda x: v.edit_shot(glow=x), 5, 0, " %",
                          tip="Resplandor alrededor de lo que brilla más que el blanco: neones, reflejos. Se ve en vivo y en la imagen")
        self.c_glow_r = Num("Alcance", 1, 200, lambda x: v.edit_shot(glow_radius=x), 5, 0, " ‰", log=True, tip="Hasta dónde llega el halo, en milésimas del encuadre")
        self.c_mirror = Num("Reflejo", 0, 100, lambda x: v.edit_shot(mirror=x), 5, 0, " %", tip="En el suelo, como sobre un cristal o una mesa lacada. Se ve en la imagen acabada")
        self.c_mirror_b = Num("Difuminado", 0, 100, lambda x: v.edit_shot(mirror_blur=x), 5, 0, " %", tip="0: un espejo. Más: el reflejo se deshace cuanto más arriba está lo reflejado")
        self.c_alpha = check("Fondo transparente", lambda on: v.edit_shot(transparent=on), "En PNG, TIFF o WebP; el JPG no lo guarda")
        self.c_shade = self._shade_num()
        for w in (self.c_auto, self.c_ev, self.c_tone, self.c_glow, self.c_glow_r, self.c_mirror, self.c_mirror_b, self.c_alpha, self.c_shade):
            g.addWidget(w)
        self.p_box, g = self._group(lay, "TU FOTO DETRÁS")
        self.p_hint = label("Pon el producto en una foto tuya: su sombra cae sobre ella.")
        g.addWidget(self.p_hint)
        self.p_on = QWidget()
        q = QVBoxLayout(self.p_on)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(7)
        self.p_name = label("", "rdName")
        self.p_how = label("Gira y acerca la cámara hasta que la rejilla del suelo siga la mesa de tu foto.")
        self.p_zoom = Num("Tamaño", 100, 1000, lambda x: v.edit_plate(zoom=x / 100), 5, 0, " %", log=True, tip="Acerca la foto; la pieza no cambia")
        self.p_x = Num("A lo ancho", -100, 100, lambda x: v.edit_plate(x=x / 100), 5, 0, " %", tip="Qué parte de la foto se ve")
        self.p_y = Num("A lo alto", -100, 100, lambda x: v.edit_plate(y=x / 100), 5, 0, " %", tip="Qué parte de la foto se ve")
        self.p_shade = self._shade_num()
        for w in (self.p_name, self.p_how, self.p_zoom, self.p_x, self.p_y, self.p_shade):
            q.addWidget(w)
        g.addWidget(self.p_on)
        self.p_pick = button("Elegir la foto…", v.plate_dialog, "JPG, PNG, TIFF o RAW. Se copia en la escena, sin sus datos; la tuya no se toca")
        self.p_off = button("Quitar la foto", v.drop_plate)
        g.addWidget(flow(self.p_pick, self.p_off))
        self.x_box, g = self._group(lay, "DESPIECE Y CORTE")
        self.x_box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.x_hint = label("Las piezas separadas, o la mitad fuera para ver el interior. Solo en esta cámara; el modelo no cambia.")
        self.x_open = Num("Separar", 0, 100, lambda x: v.edit_apart(amount=x), 5, 0, " %", tip="Aparta las piezas unas de otras")
        self.x_way = Pick("Hacia dónde", list(EX.WAYS.items()), lambda k: v.edit_apart(way=k), "En fila, sin tocarse; o cada una desde el centro hacia fuera")
        self.x_one = label("Aquí solo hay una pieza: no hay nada que separar.")
        self.x_cut = Num("Cortar", 0, 100, lambda x: v.edit_cut(at=x), 5, 0, " %", tip="Cuánto se quita, para ver lo de dentro. Lo macizo sale macizo; lo hueco, hueco")
        self.x_axis = Pick("Se corta", [("z", "Por delante"), ("x", "Por un lado"), ("y", "Por arriba")], lambda k: v.edit_cut(axis=k))
        self.x_flip = check("Quitar la otra parte", lambda on: v.edit_cut(flip=on))
        self.x_keep = check("Dejar entera la pieza elegida", v.cut_whole, "El corte no la toca: para enseñar un eje, un tornillo o lo que va dentro")
        self.x_tint = check("Pintar el corte", lambda on: v.edit_cut(color=CUT_INK if on else ""), "La cara cortada, de un color que se distinga; sin esto, del color de cada pieza")
        self.x_ink = ColorButton(lambda c: v.edit_cut(color=c))
        for w in (self.x_hint, self.x_open, self.x_way, self.x_one, self.x_cut, self.x_axis, self.x_flip, self.x_keep, self.x_tint, self.x_ink):
            g.addWidget(w)

    def _shade_num(self) -> Num:
        return Num("Su sombra", 0, 100, lambda x: self.v.edit_shot(ground_shadow=x / 100), 5, 0, " %",
                   tip="La sombra del producto sin su suelo: sobre tu foto, o en el PNG transparente para ponerla donde quieras")

    def plate_values(self) -> None:
        """Tu foto detrás: en Cámara y, en el marco nuevo, en Entorno."""
        s = self.v.shot()
        p = s.get("plate") if s else None
        self.p_on.setVisible(p is not None)
        self.p_off.setVisible(p is not None)
        self.p_hint.setVisible(p is None)
        self.p_pick.setText(tr("Cambiar la foto…") if p else tr("Elegir la foto…"))
        k = s.get("ground_shadow", 0) * 100 if s else 0
        self.p_shade.set(k)
        self.c_shade.set(k)
        self.c_shade.setVisible(bool(s) and s["transparent"])
        if p:
            t = self.v.doc["textures"].get(p["tex"])
            hid = s["transparent"]
            self.p_name.setText(tr("Con el fondo transparente, la foto no sale.") if hid else f"«{t['name']}»" if t else tr("Falta la foto: vuelve a elegirla"))
            self.p_zoom.set(p["zoom"] * 100)
            self.p_x.set(p["x"] * 100)
            self.p_y.set(p["y"] * 100)

    def apart_values(self) -> None:
        """El despiece y el corte de esta cámara; lo que no hace falta no se ve."""
        v, s = self.v, self.v.shot()
        self.x_box.setVisible(s is not None and not v.empty)
        if s is None:
            return
        a, c = s.get("apart") or {}, s.get("cut") or {}
        one = len(EX.pieces(v.sc)) < 2
        self.x_open.set(a.get("amount", 0))
        self.x_open.setVisible(not one)
        self.x_one.setVisible(one)
        self.x_way.setVisible(bool(a) and not one)
        self.x_way.set(a.get("way", "y"))
        self.x_cut.set(c.get("at", 0))
        self.x_axis.set(c.get("axis", "z"))
        for w in (self.x_axis, self.x_flip, self.x_tint):
            w.setVisible(bool(c))
        put(self.x_flip, c.get("flip"))
        put(self.x_tint, bool(c.get("color")))
        self.x_ink.setVisible(bool(c.get("color")))
        self.x_ink.set(c.get("color") or CUT_INK)
        self.x_keep.setVisible(bool(c) and v.item[0] == "node")
        if v.item[0] == "node" and c:
            put(self.x_keep, SC.children(v.doc, [v.item[1]]) | {v.item[1]} <= set(c["skip"]))

    def _thirds(self, on: bool) -> None:
        self.viewer.thirds = on
        self.viewer.update()

    def _cam(self, dist: float | None = None, high: float | None = None) -> None:
        """A esa distancia, o a esa altura girando alrededor de lo que se mira."""
        s = self.v.shot()
        c = SH.camera(s)
        if dist is not None:
            c.dist = max(dist, c.radius * 0.01)
        if high is not None:
            c.pitch = math.degrees(math.asin(max(-0.999, min(0.999, (high - c.target[1]) / c.dist))))
        self.v.edit_shot(view=c.state())

    def _p_result(self, lay) -> None:
        v = self.v
        self.r_pend = QFrame()
        self.r_pend.setObjectName("rdWarn")
        w = QVBoxLayout(self.r_pend)
        w.addWidget(label("Quedó un render a medias.", "rdName"))
        w.addWidget(flow(button("Seguir", lambda: v.resume_pending(self._pend)), button("Descartar", self._discard)))
        lay.addWidget(self.r_pend)
        lay.addWidget(label("ESTA ESCENA", "rdLbl"))
        self.r_list = QListWidget()
        self.r_list.setObjectName("rdList")
        self.r_list.setIconSize(QSize(58, 58))
        self.r_list.currentRowChanged.connect(lambda _r: self._show_render())
        self.r_list.itemDoubleClicked.connect(lambda _i: v.open_file(self.chosen_render()["path"]))
        self.r_list.setAccessibleName(tr("Renders de esta escena"))
        lay.addWidget(self.r_list, 1)
        self.r_box, g = self._group(lay)
        self.r_save = button("Guardar copia…", lambda: v.save_render(self.chosen_render()), "", True)
        self.r_open = button("Abrir", lambda: v.open_file(self.chosen_render()["path"]), "Con su programa de Windows")
        self.r_cmp = QPushButton(tr("Antes / después · \\"))
        self.r_cmp.setCheckable(True)
        self.r_cmp.setToolTip(tr("Con el render anterior: mueve el ratón por la imagen"))
        self.r_cmp.clicked.connect(lambda _on: self.toggle_compare())
        g.addWidget(flow(self.r_save, self.r_open, self.r_cmp))
        self.r_send = flow(button("Llevar a GRAPHICS", lambda: v.send_render(self.chosen_render(), "graphics")),
                           button("Llevar a FLOW", lambda: v.send_render(self.chosen_render(), "flow")),
                           button("Retocar en STUDIO", lambda: v.send_render(self.chosen_render(), "studio")))
        g.addWidget(self.r_send)
        self.r_edits = button("Abrir las capas en EDITS", lambda: v.send_render(self.chosen_render(), "edits"), "Un documento nuevo con la imagen, sus objetos y sus luces; el PSD no se toca")
        g.addWidget(self.r_edits)
        g.addWidget(button("Volver a esta escena", lambda: v.back_to(self.chosen_render()), "Todo como estaba en ese render; se puede deshacer"))
        self._rows: list[dict] = []
        self._pend = ""

    def _discard(self) -> None:
        self.v.queue.discard(self._pend)
        self.sync()

    # ------------------------------------------------------------------ ponerse al día
    def show_tab(self, k: str) -> None:
        self.tab = k
        put(self.tabs[k], True)
        self.pages.setCurrentWidget(self.page[k])
        if not self.folds[1].is_open():
            self.folds[1].set_open(True)
        if k == "materials" and not self.cards:
            self.fill_library()
        self.sync()

    def _doc(self) -> None:
        self.compare = False
        sh = self.v.shell
        if sh is not None and getattr(sh, "tabs", None) is not None and getattr(sh, "env", "") == "render":
            sh.tabs.show_module("render", self.v.doc["name"])

    def sync(self) -> None:
        v = self.v
        if v.viewer_ready() is False:
            return
        self.name.setText(v.doc["name"] + "  ▾")
        self._fill_tree()
        for k, b in self.tool_btn.items():
            put(b, k == v.tool())
        result = self.tab == "result"
        self.center.setCurrentWidget(self.picture if result and not v.empty else self.viewer)
        self.viewer.show_lights = self.tab == "light"
        for w in (self.tools, self.views, self.pills):
            w.setVisible(not result and not v.empty)
            w.raise_()
        self.empty.setVisible(v.empty)
        self.empty.raise_()
        for k, b in self.start.items():
            put(b, k == (v.doc.get("ready") or "white"))
        put(self.cam_btn, v.through)
        self.cam_btn.setEnabled(bool(v.doc["shots"]))
        self.ready.setEnabled(not v.empty)
        self.title.setText(tr({"scene": "Objeto", "light": "Luz", "materials": "Materiales", "camera": "Cámara", "result": "Resultado"}[self.tab]))
        {"scene": self._s_object, "light": self.light_values, "materials": self._s_material, "camera": self.camera_values, "result": self._s_result}[self.tab]()
        o, s, j = v.output, v.shot(), v.job()
        put(self.outs[o["kind"]], True)
        put(self.quality[o["quality"]], True)
        cut = s["region"] if s and o["kind"] == "image" else None
        self.size_btn.setText((tr("Zona ") if cut else "") + " × ".join(map(str, SH.region_px(cut, *s["size"])[2:])) if s else tr("Sin cámara"))
        sim = LNK.has_mockup(v.doc)                          # una marca puesta sobre algo que no existe
        self.sim.setVisible(sim)
        put(self.sim, bool(o["label"]))
        self.viewer.note = BMK.LABEL if sim else ""
        self.fmt.setVisible(o["kind"] == "image")
        self.fmt.setCurrentIndex(self.fmt.findData(o["format"]))
        self.turn.setVisible(o["kind"] == "turntable")
        self.turn.setCurrentIndex(next((i for i in range(self.turn.count()) if self.turn.itemData(i) == (round(o["seconds"]), o["photos"])), 0))
        self.opens.setVisible(o["kind"] == "turntable" and bool(s and (s.get("apart") or s.get("cut"))))
        put(self.opens, bool(o.get("open")))
        self.secs.setVisible(o["kind"] == "path")
        self.secs.blockSignals(True)
        self.secs.setValue(max(1, round(o["seconds"] / 2)))
        self.secs.blockSignals(False)
        why = v.why_not()
        self.go.setEnabled(not why)
        from actions import bind as AB
        keys = AB.display_keys(AB.keys_for("render.output." + {"path": "video"}.get(o["kind"], o["kind"])))      # cada salida tiene su tecla
        self._go_text = tr("Renderizar") + (" · " + keys if keys else "")
        self.go.setToolTip(why or self._go_text)
        self.fit_bar()
        self.bar.setCurrentIndex(1 if j is not None and not j.is_final else 0)
        self.place()

    def _s_object(self) -> None:
        v, (kind, i) = self.v, self.v.item
        n = SC.node(v.doc, i) if kind == "node" else None
        self.o_box.setVisible(n is not None)
        self.o_none.setVisible(n is None)
        mid = self._mid() if n else ""
        self.o_src.setVisible(bool(mid))
        if n is None:
            return
        from render_view import parts
        self.o_name.setText(n["name"])
        box = SC.bbox(v.sc, SC.children(v.sc, [i]))
        self.o_size.setText(" × ".join(f"{x:.4g}".replace(".", ",") for x in box[1] - box[0]) + " mm" if box is not None else "")
        for w, x in zip(self.o_pos, v.position(i)):
            w.set(x)
        t, s = parts(n)
        for w, x in zip(self.o_turn, t):
            w.set(x)
        self.o_scale.set(s * 100)
        if not mid:
            return
        src, state = LNK.source(v.doc, mid), v.states.get(mid, "ok")
        mod = src.get("kind") in LNK.KINDS
        self.o_file.setText("" if mod else os.path.basename(src.get("path") or "") or v.doc["models"][mid]["name"])
        self.o_file.setVisible(not mod)                     # lo de un módulo se llama como arriba; su archivo es un código
        self.o_where.setText({"copied": tr("Sin enlazar: esta escena guarda su copia"), "missing": tr("El original ya no está en su sitio; aquí se conserva")}.get(
            state, SOURCES.get(src.get("kind"), tr("Archivo del disco")) + " · " + tr("enlazado")))
        self.o_about.setText(tr(src.get("about") or ""))
        self.o_about.setVisible(bool(src.get("about")))
        self.o_warn.setVisible(state == "modified")
        self.o_msg.setText(tr("Ha cambiado en ") + (SOURCES.get(src.get("kind"), tr("el disco"))) + ".")
        if src.get("kind") == "mockup":
            if state == "modified" and LNK.brand_changed(v.cfg, v.doc, mid):
                self.o_msg.setText(tr("La marca ha cambiado:") + f" «{src.get('brand', '')}».")
        self.o_upd.setText(tr("Traer los cambios" if src.get("kind") == "mockup" else "Actualizar"))
        self.o_see.setVisible(mod)
        put(self.o_see, False) if state != "modified" else None
        self.o_open.setVisible(mod and v.shell is not None)
        self.o_unlink.setVisible(state != "copied")

    def light_values(self) -> None:
        v, li = self.v, self.v.light()
        self.plate_values()
        self.l_box.setVisible(li is not None)
        if li is not None:
            c = LT.subject(v.sc)[0]
            self.l_name.setText(f"{li['name']} · {tr(LT.TYPE_NAMES[li['type']])}")
            put(self.l_on, li["on"])
            put(self.l_shine, v.tool() == "shine")
            put(self.l_sh, li["shadow"])
            off = {i for ids in (li.get("skip") or {}).values() for i in ids}
            self.l_parts.setText(tr("A qué piezas da") + ": " + (tr("todas") if not off else tr("todas menos 1") if len(off) == 1 else tr("cambiada en {n}").format(n=len(off))))
            self.l_list.setVisible(self.l_parts.isChecked())
            if self.l_parts.isChecked():
                self.l_list.show_for(li)
            self.l_ev.set(li["ev"])
            self.l_k.set(li["kelvin"] or 6500)
            self.l_soft.set(LT.softness(li, c) * 100)
            self.l_dist.setVisible(li["type"] != "sun")
            self.l_dist.set(float(np.linalg.norm(np.asarray(li["pos"]) - c)))
            self.l_cone.setVisible(li["type"] == "spot")
            self.l_cone.set(li["outer"])
            self.l_gobo.setVisible(li["type"] in ("sun", "spot"))
            self.l_gobo.set(li["gobo"])
            self.l_gobo_k.setVisible(li["type"] in ("sun", "spot") and bool(li["gobo"]))
            self.l_gobo_k.set(li["gobo_strength"] * 100)
            own = li["gobo"] == "image" and li["type"] in ("sun", "spot")
            self.l_img.setVisible(own)
            if own:
                t = v.doc["textures"].get(li.get("gobo_tex"))
                self.l_img_name.setText(f"«{t['name']}»" if t else tr("Falta la imagen: vuelve a elegirla"))
                self.l_img_size.set(li["gobo_size"] * 100)
                self.l_img_turn.set((li["gobo_turn"] + 180) % 360 - 180)
                put(self.l_img_inv, li["gobo_invert"])
        if self.viewer.sc is v.sc:
            put(self.l_solo, False)
        e = v.doc["env"]
        self.e_kind.set(e["kind"])
        self.e_str.set(e["strength"])
        self.e_rot.set((e["rotation"] + 180) % 360 - 180)
        put(self.e_show, e["show"])
        self.e_blur.set(e["blur"])
        self.e_blur.setVisible(bool(e["show"]))
        b = e.get("grad")
        self.b_kind.set(b["kind"] if b else "")
        self.b_box.setVisible(b is not None)
        if b:
            for lb, c, k, t in zip(self.b_names, self.b_colors, "ab", ("Arriba", "Abajo") if b["kind"] == "up" else ("En el centro", "En los bordes")):
                lb.setText(tr(t))
                c.set(b[k])
                c.setAccessibleName(tr(t))

    def _s_material(self) -> None:
        v = self.v
        self.finish_values()
        m = v.doc["materials"].get(v.mat_id)
        self.m_box.setVisible(m is not None)
        lib = v.brush or (m or {}).get("lib") or ""
        self.m_list.blockSignals(True)
        self.m_list.setCurrentItem(self.cards.get(lib))
        self.m_list.blockSignals(False)
        if m is None:
            return
        self.m_name.setText(m["name"])
        self.m_color.set(m["color"])
        self.m_rough.set(m["roughness"])
        put(self.m_metal, m["metallic"] > 0.5)
        self.m_coat.set(m["clearcoat"])
        self.m_glass.set(m["transmission"])
        glow = QColor(m.get("emissive") or "#000000").lightness() > 0
        self.m_glow.setVisible(glow)
        self.m_glow.set(m["emissive_strength"])
        mine = bool(m.get("photo")) and m["tex"]["map"] == "real"                  # de tu foto manda lo que mide
        self.m_scale.setVisible(bool(m["maps"]) and not mine)
        self.m_rot.setVisible(bool(m["maps"]))
        t = m["tex"]
        self.m_wide.setVisible(mine)
        self.m_wide.set(t["size"][0])
        self.m_bump.setVisible(bool(m.get("photo")) and "normal" in m["maps"])
        self.m_bump.set(m["normal_scale"] * 100)
        self.m_scale.set(100 * t.get("zoom", 1.0) if t["map"] == "real" else 100 / abs(t["scale"][0]))
        self.m_rot.set(m["tex"]["rotation"])

    def camera_values(self) -> None:
        s = self.v.shot()
        self.c_box.setVisible(s is not None)
        if s is None:
            return
        c = SH.camera(s)
        self.c_name.setText(s["name"])
        self.c_focal.set(s["focal"])
        self.c_dist.set(c.dist)
        self.c_high.set(float(c.eye()[1]))
        put(self.c_lock, s.get("locked"))
        put(self.c_thirds, self.viewer.thirds)
        w, h = s["size"]
        for k, b in self.c_ratio.items():
            a, z = SH.RATIOS[k]
            put(b, abs(w / h - a / z) < 0.002)
        for b, x in zip(self.c_size, s["size"]):
            b.blockSignals(True)
            b.setValue(x)
            b.blockSignals(False)
        r = s.get("region")
        self.c_region.setText(tr("Solo {} × {} px del encuadre. El giro y el vídeo salen enteros.").format(*SH.region_px(r, *s["size"])[2:])
                              if r else tr("Se renderiza todo el encuadre."))
        self.c_region_off.setEnabled(bool(r))
        self.c_f.set(s["fstop"])
        d = SH.depth_of_field(s)
        far = "" if d is None else tr("infinito") if math.isinf(d[1]) else f"{d[1]:.0f} mm"
        self.c_dof.setText(tr("Sale nítido todo.") if d is None else tr("Sale nítido de {} mm a {}.").format(f"{d[0]:.0f}", far))
        put(self.c_auto, s["auto"])
        self.c_ev.set(s["exposure"])
        self.c_tone.set(s["tone"])
        self.c_glow.set(s.get("glow", 0))
        self.c_glow_r.setVisible(bool(s.get("glow")))
        self.c_glow_r.set(s.get("glow_radius", SH.GLOW_RADIUS))
        self.c_mirror.set(s.get("mirror", 0))
        self.c_mirror_b.setVisible(bool(s.get("mirror")))
        self.c_mirror_b.set(s.get("mirror_blur", SH.MIRROR_BLUR))
        put(self.c_alpha, s["transparent"])
        self.plate_values()
        self.apart_values()

    # --- resultado
    def _s_result(self) -> None:
        v = self.v
        rows = v.renders()
        pend = [p for p in v.queue.pending() if p["id"] not in self._running()]
        self._pend = pend[0]["id"] if pend else ""
        self.r_pend.setVisible(bool(pend))
        if [r["path"] for r in rows] != [r["path"] for r in self._rows]:
            new = bool(rows) and rows[0] not in self._rows
            old = self.chosen_render()
            self._rows = rows
            self.r_list.blockSignals(True)
            self.r_list.clear()
            for r in rows:
                i = QListWidgetItem(plain(QPixmap.fromImage(thumb(r["path"], 116))),
                                    f"{r['name'].split(' · ', 1)[-1]}\n{v.when(r['when'])} · {tr(ST.QUALITY.get(r['quality'], (r['quality'],))[0])}")
                i.setToolTip(r["path"])
                self.r_list.addItem(i)
            keep = next((k for k, r in enumerate(rows) if old and r["path"] == old["path"]), 0)
            self.r_list.setCurrentRow(0 if new else keep)
            self.r_list.blockSignals(False)
        self._show_render()

    def _running(self) -> set:
        j = self.v.job()
        return {j.id} if j is not None and not j.is_final else set()

    def chosen_render(self) -> dict | None:
        i = self.r_list.currentRow()
        return self._rows[i] if 0 <= i < len(self._rows) else None

    def _show_render(self) -> None:
        r, j = self.chosen_render(), self.v.job()
        live = j is not None and not j.is_final
        self.r_box.setVisible(r is not None)
        i = self.r_list.currentRow()
        can = r is not None and i + 1 < len(self._rows) and not live
        self.r_cmp.setEnabled(can)
        self.compare = self.compare and can
        put(self.r_cmp, self.compare)
        psd = r is not None and r["path"].lower().endswith("." + LY.EXT)
        self.r_send.setVisible(r is not None and r["kind"] == "image" and self.v.shell is not None and not psd)
        self.r_edits.setVisible(psd and self.v.shell is not None)
        if live and isinstance(j.data.get("preview"), QImage):
            self.picture.set(j.data["preview"])
        elif not live:
            o = self._rows[i + 1] if self.compare else None
            self.picture.set(thumb(r["path"], 2400) if r else QImage(), thumb(o["path"], 2400) if o else None, (o["name"], r["name"]) if o else ("", ""))

    def toggle_compare(self) -> None:
        if self.tab != "result":
            self.show_tab("result")
        self.compare = not self.compare
        self._show_render()

    def job_values(self, j) -> None:
        import time
        self.prog.setValue(round(j.progress * 1000))
        paused = bool(j.data.get("paused"))
        self.pause.setText(tr("Seguir") if paused else tr("Pausar"))
        now = time.monotonic()
        if self.after.get("id") != j.id or self.after.get("paused") != paused:
            self.after = {"id": j.id, "paused": paused, "t": now, "p": j.progress}
        done, took = j.progress - self.after["p"], now - self.after["t"]
        eta = tr("en pausa") if paused else tr("calculando…") if done < 0.02 or took < 1 else human((1 - j.progress) * took / done)
        self.left_txt.setText(f"{j.progress * 100:.0f} % · {eta}")
        if self.tab == "result" and not j.is_final:
            self._show_render()

    def release(self) -> None:
        self.samples.stop()
        self.viewer.release_gl()


SOURCES = {"garment": "FASHION", "vehicle": "SIGNAGE", "part": "FORMS", "figure": "SCULPT", "mockup": "BRAND STUDIO"}


def human(s: float) -> str:
    return tr("quedan ~") + (f"{max(1, round(s))} s" if s < 60 else f"{round(s / 60)} min")


def thumb(path: str, side: int) -> QImage:
    """La imagen reducida; de un vídeo, su primer fotograma; de una carpeta de fotos, la primera."""
    if os.path.isdir(path):
        path = next((os.path.join(path, f) for f in sorted(os.listdir(path)) if not f.endswith(".part")), "")
    if path.lower().endswith(".mp4"):
        import cv2
        cap = cv2.VideoCapture(path)
        ok, a = cap.read()
        cap.release()
        if not ok:
            return QImage()
        a = np.ascontiguousarray(a)
        img = QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format_BGR888).copy()
        return img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation) if max(img.width(), img.height()) > side else img
    if path.lower().endswith(".html"):
        from render3d import webturn as WT
        try:
            img = QImage.fromData(WT.first(path))
        except (OSError, ValueError):
            return QImage()
        return img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation) if max(img.width(), img.height()) > side else img
    if path.lower().endswith(".psd"):
        from interchange.psd_read import open_psd
        try:
            a = np.ascontiguousarray(open_psd(path).merged()[..., :3])
        except Exception:  # noqa: BLE001 — sin vista previa; el archivo sigue ahí
            return QImage()
        img = QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format_RGB888).copy()
        return img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation) if max(img.width(), img.height()) > side else img
    r = QImageReader(path)
    s = r.size()
    if s.isValid() and max(s.width(), s.height()) > side:
        r.setScaledSize(s.scaled(side, side, Qt.KeepAspectRatio))
    return r.read()
