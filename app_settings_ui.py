"""Ajustes de PhootFlow: pantalla en el Shell (propuesta B aprobada en el lienzo «Estilo común por módulos»).

Como Library: ocupa la zona de trabajo con su pestaña «Ajustes · <sección>». A la izquierda el buscador y las diez
secciones; en el centro la sección (título, grupos de filas con su control y la nota «Aquí, cómo funciona PhootFlow»);
a la derecha la ayuda de la sección, lo que sigue en el ⚙ de cada sesión y la leyenda de las etiquetas.

Los controles leen y escriben donde vive cada ajuste (ver `app_settings`); los que eran del ⚙ de Events se sincronizan
en los dos sentidos con los controles de Events, que siguen existiendo (los perfiles de ajustes los usan)."""
from __future__ import annotations

import os
import sys
import threading

from PySide6.QtCore import QByteArray, QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QSlider, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget)

import app_settings as AS
import shell_inside_old as OLD
import theme as T
import settings_link as SL
from textos import claro
import sistema

PINK, VIOLET = T.ACCENT, T.VIOLET
WHITE = T.either("#FFFFFF", "TEXT_STRONG")
KNOB = T.either("#FFFFFF", "MUTED")            # la bolita del interruptor
# Sin token en theme.py todavía (los mismos tonos que el carril y las maquetas). Lista para la fase de temas:
PANEL_DEEP, FIELD, EDGE, SELECTED = T.either("#0B0E15", "SURFACE"), T.SURFACE_2, T.EDGE, T.SURFACE_3
EDGE_HI, EDGE_HOVER, TEXT_SOFT, DIM = T.either("#34405A", "EDGE_HOVER"), T.EDGE_HOVER, T.TEXT_SOFT, T.FAINT
PINK_SOFT, VIOLET_SOFT = T.either("#FF6BB0", "ACCENT"), T.either("#B886FF", "VIOLET")

ICONS = {
    "general": '<path d="M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "input": '<path d="M12 19l7-7 3 3-7 7z"/><path d="M18 13l-1.5-7.5L2 2l3.5 14.5L13 18z"/><circle cx="11" cy="11" r="2"/>',
    "screens": '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
    "storage": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/>'
               '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "share": '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/>'
             '<path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4"/>',
    "privacy": '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/>',
    "ai": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
    "assistant": '<circle cx="12" cy="15" r="3.5"/><circle cx="6.5" cy="10" r="1.8"/><circle cx="10" cy="6.5" r="1.8"/>'
                 '<circle cx="14" cy="6.5" r="1.8"/><circle cx="17.5" cy="10" r="1.8"/>',
    "perf": '<path d="M12 14l4-4"/><path d="M3.3 19a10 10 0 1 1 17.4 0"/>',
    "color": '<circle cx="12" cy="12" r="9"/><circle cx="8.5" cy="10" r="1.3"/><circle cx="12" cy="7.5" r="1.3"/>'
             '<circle cx="15.5" cy="10" r="1.3"/><path d="M12 21a3 3 0 0 1 0-6h2"/>',
    "account": '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
    "modules": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/>'
               '<rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "forms": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
    "keys": '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 '
            '0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8'
            '-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1'
            '.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1'
            '.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 '
            '0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
}


@T.picture
def svg_pixmap(name: str, size: int, color: str = T.ICON) -> QPixmap:
    from PySide6.QtSvg import QSvgRenderer
    body = ICONS.get(name, ICONS["gear"])
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>').encode()
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(data)).render(p)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


@T.picture
def gear_icon(size: int = 22, color: str = T.ICON):
    from PySide6.QtGui import QIcon
    ic = QIcon()
    ic.addPixmap(svg_pixmap("gear", size, color), QIcon.Normal, QIcon.Off)
    ic.addPixmap(svg_pixmap("gear", size, PINK_SOFT), QIcon.Normal, QIcon.On)
    return ic


QSS = f"""
QWidget#ajScreen {{ background: {T.CHROME}; }}
QFrame#ajNav {{ background: {PANEL_DEEP}; border-right: 1px solid {T.LINE}; }}
QFrame#ajHelp {{ background: {PANEL_DEEP}; border-left: 1px solid {T.LINE}; }}
QFrame#ajSearch {{ background: {FIELD}; border: 1px solid {EDGE}; border-radius: 9px; }}
QFrame#ajSearch[on="true"] {{ border-color: {PINK}; }}
QFrame#ajSearch QLineEdit {{ background: transparent; border: 0; color: {WHITE}; font-size: 12.5px; padding: 0; }}
QToolButton#ajNavBtn {{ border: 0; border-radius: 8px; padding: 0 10px; color: {T.ICON}; font-size: 13px;
    text-align: left; min-height: 36px; max-height: 36px; }}
QToolButton#ajNavBtn:hover {{ background: {FIELD}; color: {WHITE}; }}
QToolButton#ajNavBtn:checked {{ background: {SELECTED}; color: {WHITE}; border-left: 3px solid {PINK}; }}
QToolButton#ajNavBtn[dim="true"] {{ color: {DIM}; }}
QLabel#ajCount {{ background: {EDGE}; color: {WHITE}; font-size: 11px; border-radius: 8px; padding: 1px 7px; }}
QLabel#ajH1 {{ color: {WHITE}; font-size: 21px; font-weight: 700; }}
QLabel#ajSub {{ color: {T.MUTED}; font-size: 12.5px; }}
QLabel#ajLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QFrame#ajRow {{ border: 0; border-bottom: 1px solid {SELECTED}; }}
QFrame#ajRow[last="true"] {{ border-bottom: 0; }}
QFrame#ajRow[hl="true"] {{ background: rgba(245,13,138,0.10); border-radius: 8px; }}
QLabel#ajTitle {{ color: {T.TEXT_STRONG}; font-size: 13.5px; font-weight: 600; }}
QLabel#ajDesc {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#ajMoved {{ border: 1px solid rgba(245,13,138,0.55); color: {PINK_SOFT}; font-size: 10.5px; font-weight: 600;
    border-radius: 9px; padding: 1px 7px; }}
QLabel#ajNew {{ background: {T.veil(T.VIOLET, 0.22)}; color: {VIOLET_SOFT}; font-size: 10.5px; font-weight: 700;
    border-radius: 9px; padding: 1px 7px; }}
QComboBox#ajSelect, QLineEdit#ajField {{ min-height: 32px; max-height: 32px; border: 1px solid {EDGE};
    border-radius: 8px; background: {FIELD}; color: {T.TEXT_STRONG}; font-size: 12.5px; padding: 0 10px; }}
QComboBox#ajSelect::drop-down {{ border: 0; width: 22px; }}
QComboBox#ajSelect:disabled {{ color: {T.MUTED}; }}
QPushButton#ajBtn {{ min-height: 30px; max-height: 34px; border: 1px solid {EDGE}; border-radius: 8px;
    background: {FIELD}; color: {T.TEXT}; font-size: 12.5px; font-weight: 600; padding: 0 13px; }}
QPushButton#ajBtn:hover {{ border-color: {EDGE_HOVER}; color: {WHITE}; }}
QPushButton#ajBtn:disabled {{ color: {DIM}; }}
QFrame#ajSeg {{ border: 1px solid {EDGE}; border-radius: 8px; }}
QFrame#ajSeg QPushButton {{ border: 0; border-radius: 6px; padding: 5px 11px; color: {T.MUTED}; font-size: 12px;
    background: transparent; }}
QFrame#ajSeg QPushButton:checked {{ background: {SELECTED}; color: {WHITE}; border: 1px solid {EDGE_HI}; }}
QSlider#ajSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {EDGE}; }}
QSlider#ajSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_FILL}, stop:1 {VIOLET}); }}
QSlider#ajSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;
    background: {WHITE}; }}
QSlider#ajSlider::sub-page:horizontal:disabled {{ background: {EDGE}; }}
QLabel#ajVal {{ color: {T.TEXT}; font-size: 12px; }}
QFrame#ajNote {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QLabel#ajNoteText {{ color: {T.ICON}; font-size: 12px; }}
QLabel#ajHelpText {{ color: {T.ICON}; font-size: 12.5px; }}
QFrame#ajItem {{ background: {FIELD}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QLabel#ajItemText {{ color: {TEXT_SOFT}; font-size: 12px; }}
QLabel#ajLegend {{ color: {DIM}; font-size: 11.5px; }}
QFrame#ajTable {{ border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#ajTableRow {{ border: 0; border-top: 1px solid {SELECTED}; }}
QFrame#ajTableRow[first="true"] {{ border-top: 0; }}
QLabel#ajCell {{ color: {T.TEXT_STRONG}; font-size: 12.5px; }}
QLabel#ajCellMuted {{ color: {T.MUTED}; font-size: 12px; }}
QTableWidget#ajKeys {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 10px; color: {T.TEXT_STRONG};
    font-size: 12.5px; gridline-color: {SELECTED}; }}
QTableWidget#ajKeys QHeaderView::section {{ background: {T.SURFACE}; color: {T.MUTED}; border: 0;
    border-bottom: 1px solid {T.LINE}; padding: 6px 8px; font-size: 11px; font-weight: 600; }}
QScrollArea#ajScroll {{ background: transparent; border: 0; }}
QWidget#ajPage {{ background: transparent; }}
"""


# ------------------------------------------------------------------ piezas
class Toggle(QAbstractButton):
    """Interruptor de 36 × 20 con el degradado de PhootFlow cuando está encendido."""

    def __init__(self, on: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(on)
        self.setFixedSize(36, 20)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        return QSize(36, 20)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, 36, 20)
        if self.isChecked():
            g = QLinearGradient(0, 0, 36, 20)
            g.setColorAt(0, QColor(OLD.tone(self, PINK)))
            g.setColorAt(1, QColor(OLD.tone(self, VIOLET)))
            p.setBrush(g)
        else:
            p.setBrush(QColor(T.SURFACE_4))          # apagado: hueco y con borde, que no parezca encendido
        p.setPen(Qt.NoPen if self.isChecked() else QPen(QColor(EDGE), 1))
        if not self.isEnabled():
            p.setOpacity(0.45)
        p.drawRoundedRect(r if self.isChecked() else r.adjusted(.5, .5, -.5, -.5), 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.CHROME if self.isChecked() and OLD.frame_of(self) is not None else KNOB))
        p.drawEllipse(QRectF(18 if self.isChecked() else 2, 2, 16, 16))
        p.end()


class Seg(QFrame):
    """Segmentado: una opción de varias. `changed(clave)`."""
    changed = Signal(str)

    def __init__(self, items, current: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("ajSeg")
        h = QHBoxLayout(self)
        h.setContentsMargins(2, 2, 2, 2)
        h.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key, text in items:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(key == current)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            h.addWidget(b)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def set_current(self, key: str) -> None:
        b = self.buttons.get(key)
        if b is not None:
            b.setChecked(True)

    def current(self) -> str:
        for k, b in self.buttons.items():
            if b.isChecked():
                return k
        return ""


class Select(QComboBox):
    """Desplegable con la flecha «▾» de las maquetas a la derecha. Un texto largo se corta con «…»: en la lista se lee entero."""

    def initStyleOption(self, o):       # noqa: N802
        super().initStyleOption(o)
        o.currentText = self.fontMetrics().elidedText(o.currentText, Qt.ElideRight, self.width() - 40)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setPen(QColor(T.MUTED if self.isEnabled() else DIM))
        p.drawText(self.rect().adjusted(0, 0, -11, 0), Qt.AlignRight | Qt.AlignVCenter, "▾")
        p.end()


def select(items, current=None, width: int = 230) -> QComboBox:
    """Desplegable con [(dato, texto)]."""
    c = Select()
    c.setObjectName("ajSelect")
    c.setFixedWidth(width)
    c.setProperty("inWide", 216)                 # a 1366, uno más ancho sacaba de la pantalla los botones de su sección
    for data, text in items:
        c.addItem(text, data)
    if current is not None:
        i = c.findData(current)
        if i >= 0:
            c.setCurrentIndex(i)
    return c


class Slider(QWidget):
    """Barra con el valor escrito a la derecha. `fmt(valor) -> texto`."""

    def __init__(self, lo: int, hi: int, value: int, fmt=str, width: int = 170, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        self.s = QSlider(Qt.Horizontal)
        self.s.setObjectName("ajSlider")
        self.s.setFixedWidth(width)
        self.s.setRange(lo, hi)
        self.s.setValue(value)
        self.fmt = fmt
        self.val = QLabel(fmt(value))
        self.val.setObjectName("ajVal")
        self.val.setMinimumWidth(56)
        self.s.valueChanged.connect(lambda v: self.val.setText(self.fmt(v)))
        h.addWidget(self.s)
        h.addWidget(self.val)


def button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("ajBtn")
    b.setCursor(Qt.PointingHandCursor)
    return b


def label(text: str, name: str, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def legend_text(tone: str = "") -> str:
    return (f"<b style='color:{tone or PINK_SOFT}'>antes en ⚙ de Events</b> = se muda a Ajustes y deja de estar en "
            f"el panel de la sesión. <b style='color:{tone or VIOLET_SOFT}'>NUEVO</b> = ya existe por dentro y aquí "
            "tiene por fin dónde cambiarse.")


def tag(kind: str) -> QLabel | None:
    if kind == "moved":
        return label(AS.LEGEND[0], "ajMoved")
    if kind == "new":
        return label(AS.LEGEND[1], "ajNew")
    return None


class ScreensMap(QWidget):
    """Los monitores conectados como en la mesa (escala del escritorio virtual), la principal con el acento."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(150)
        self.items: list = []
        self.primary = ""

    def set_screens(self, screens, primary: str) -> None:
        self.items, self.primary = list(screens), primary
        self.update()

    def paintEvent(self, _e):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QFont, QPainter, QPen
        pa = QPainter(self)
        pa.setRenderHint(QPainter.Antialiasing)
        pa.setPen(QPen(QColor(T.LINE), 1))
        pa.setBrush(QColor(T.CHROME))
        pa.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        if not self.items:
            return
        x0 = min(s.x for s in self.items)
        y0 = min(s.y for s in self.items)
        x1 = max(s.x + s.w for s in self.items)
        y1 = max(s.y + s.h for s in self.items)
        k = min((self.width() - 40) / max(1, x1 - x0), (self.height() - 30) / max(1, y1 - y0))
        ox = (self.width() - (x1 - x0) * k) / 2
        oy = (self.height() - (y1 - y0) * k) / 2
        order = sorted(self.items, key=lambda s: (s.x, s.y))
        for n, s in enumerate(order, 1):
            r = QRectF(ox + (s.x - x0) * k + 3, oy + (s.y - y0) * k + 3, s.w * k - 6, s.h * k - 6)
            on = s.id == self.primary
            pa.setPen(QPen(QColor(OLD.tone(self) if on else EDGE_HI), 2))
            pa.setBrush(QColor(T.SURFACE))
            pa.drawRoundedRect(r, 7, 7)
            f = QFont(self.font())
            f.setPixelSize(20)
            f.setBold(True)
            pa.setFont(f)
            pa.setPen(QColor(T.TEXT_STRONG))
            pa.drawText(r.adjusted(0, 0, 0, -14), Qt.AlignCenter, str(n))
            f.setPixelSize(10)
            f.setBold(False)
            pa.setFont(f)
            pa.setPen(QColor(T.MUTED))
            import shell_detach as SD
            name = "principal" if on else (SD.display_name(s.id) or f"{s.w} × {s.h}")
            pa.drawText(r.adjusted(4, 26, -4, 0), Qt.AlignCenter, name[:22])
        pa.end()


class Row(QFrame):
    """Una fila: título (+ etiqueta), descripción y el control a la derecha."""

    def __init__(self, title: str, desc: str, control: QWidget | None = None, kind: str = "", group: str = "",
                 key: str = ""):
        super().__init__()
        self.setObjectName("ajRow")
        self.key = key
        self.words = (title, desc, group)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 13, 0, 13)
        h.setSpacing(18)
        col = QVBoxLayout()
        col.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.title = label(title, "ajTitle")
        top.addWidget(self.title)
        t = tag(kind)
        if t is not None:
            top.addWidget(t)
        top.addStretch(1)
        col.addLayout(top)
        self.desc = label(desc, "ajDesc", True)
        self.desc.setVisible(bool(desc))
        col.addWidget(self.desc)
        h.addLayout(col, 1)
        self.control = control
        if control is not None:
            h.addWidget(control, 0, Qt.AlignVCenter)

    def set_last(self, on: bool) -> None:
        self.setProperty("last", bool(on))
        self.style().unpolish(self)
        self.style().polish(self)


class Group(QWidget):
    def __init__(self, title: str):
        super().__init__()
        self.title = title
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.lbl = label(title.upper(), "ajLbl")
        self.lbl.setContentsMargins(0, 14, 0, 2)
        v.addWidget(self.lbl)
        self.rows: list[Row] = []
        self.extra: list[QWidget] = []
        self.v = v

    def add(self, title, desc, control=None, kind="", key="") -> Row:
        r = Row(title, desc, control, kind, self.title, key)
        self.rows.append(r)
        self.v.addWidget(r)
        self._last()
        return r

    def add_widget(self, w: QWidget) -> QWidget:
        self.extra.append(w)
        self.v.addWidget(w)
        return w

    def _last(self) -> None:
        vis = [r for r in self.rows if not r.isHidden()]
        for r in self.rows:
            r.set_last(bool(vis) and r is vis[-1])


class Page(QWidget):
    """Una sección: título grande con su icono, grupos y la nota del pie."""

    def __init__(self, key: str):
        super().__init__()
        self.key = key
        self.setObjectName("ajPage")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 8, 30, 16)
        outer.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(0, 16, 0, 2)
        head.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(svg_pixmap(key, 24, PINK_SOFT))
        ic.retone = lambda tone: ic.setPixmap(svg_pixmap(key, 24, tone or PINK_SOFT))
        head.addWidget(ic, 0, Qt.AlignTop)
        tv = QVBoxLayout()
        tv.setSpacing(3)
        tv.addWidget(label(AS.TITLES[key], "ajH1"))
        tv.addWidget(label(AS.SUBTITLES.get(key, ""), "ajSub", True))
        head.addLayout(tv, 1)
        outer.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("ajScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("ajPage")
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(0, 0, 4, 12)
        self.body.setSpacing(0)
        self.body.addStretch(1)
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)
        outer.addSpacing(10)
        outer.addWidget(work_note())
        self.groups: list[Group] = []

    def group(self, title: str) -> Group:
        g = Group(title)
        self.groups.append(g)
        self.body.insertWidget(self.body.count() - 1, g)
        return g

    def add_widget(self, w: QWidget) -> None:
        self.body.insertWidget(self.body.count() - 1, w)

    def rows(self) -> list[Row]:
        return [r for g in self.groups for r in g.rows]

    def filter(self, query: str) -> int:
        n = 0
        for g in self.groups:
            k = 0
            for r in g.rows:
                ok = not query or AS.matches(query, *r.words)
                r.setVisible(ok)
                k += ok
            for w in g.extra:
                w.setVisible(not query)
            g.setVisible(k > 0 or (not query and bool(g.extra)))
            g._last()
            n += k
        return n


def work_note() -> QFrame:
    f = QFrame()
    f.setObjectName("ajNote")
    h = QHBoxLayout(f)
    h.setContentsMargins(12, 10, 12, 10)
    h.setSpacing(10)
    ic = QLabel()
    ic.setPixmap(svg_pixmap("gear", 16, T.MUTED))
    h.addWidget(ic, 0, Qt.AlignTop)
    f.setProperty("assistantAvoid", True)       # la mascota no tapa la nota
    t = label(f"<b style='color:{WHITE}'>Aquí, cómo funciona PhootFlow.</b> Cómo se edita cada trabajo (LUT, revelado, "
              "B/N, formatos, qué exportar) sigue en ⚙ de su sesión, con sus perfiles.", "ajNoteText", True)
    h.addWidget(t, 1)
    return f


class _Bridge(QObject):
    done = Signal(str, str)       # id del modelo, error ('' = bien)
    progress = Signal(str, int)


# ------------------------------------------------------------------ la pantalla
class SettingsScreen(QWidget):
    """Ajustes de PhootFlow. `titleChanged` = «Ajustes · <sección>» para la pestaña del Shell."""
    titleChanged = Signal(str)

    def __init__(self, cfg_dir: str, shell=None, parent=None):
        super().__init__(parent)
        self.cfg = cfg_dir
        self.shell = shell
        self.setObjectName("ajScreen")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(QSS)
        self._bridge = _Bridge()
        self._bridge.done.connect(self._model_done)
        self._bridge.progress.connect(self._model_progress)
        self._busy: set[str] = set()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._nav())
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.help = QStackedWidget()
        self.help.setFixedWidth(286)
        h.addWidget(self.help)
        # Cada sección se rellena al verse la primera vez (o, sin prisa, poco después de abrir): abrir los Ajustes
        # no construye las catorce de golpe. Lo que necesita todas (buscar, resaltar un ajuste, `pages`, un control
        # de otra sección) las termina antes.
        self._pages: dict[str, Page] = {}
        self._unbuilt: list[str] = []
        for key, _t, _s in AS.SECTIONS:
            p = Page(key)
            self._pages[key] = p
            self._unbuilt.append(key)
            self.stack.addWidget(p)
            self.help.addWidget(self._help(key))
        self.current = ""
        self.show_section("general")
        self._later = QTimer(self, singleShot=True, interval=400, timeout=self._build_next)
        self._later.start()
        OLD.wear(self)

    def _ensure(self, key: str) -> None:
        if key in self._unbuilt:
            self._unbuilt.remove(key)
            getattr(self, "_build_" + key)(self._pages[key])

    def _ensure_all(self) -> None:
        for key in list(self.__dict__.get("_unbuilt") or ()):
            self._ensure(key)

    def _build_next(self) -> None:
        """Una sección por vuelta, sin parar la ventana más de lo que tarda una."""
        if self._unbuilt:
            self._ensure(self._unbuilt[0])
            if self._unbuilt:
                self._later.setInterval(0)
                self._later.start()

    @property
    def pages(self) -> dict:
        self._ensure_all()
        return self._pages

    @property
    def rows_by_key(self) -> dict:
        return {r.key: (k, r) for k, pg in self.pages.items() for r in pg.rows() if r.key}

    def __getattr__(self, name: str):
        """Un control de una sección que aún no se ha rellenado: se rellenan todas y se busca otra vez."""
        d = self.__dict__
        if name.startswith("__") or not d.get("_unbuilt"):
            raise AttributeError(name)
        self._ensure_all()
        return object.__getattribute__(self, name)

    # ---------------------------------------------------------- columnas
    def _nav(self) -> QFrame:
        nav = QFrame()
        nav.setObjectName("ajNav")
        nav.setFixedWidth(248)
        v = QVBoxLayout(nav)
        v.setContentsMargins(12, 14, 12, 14)
        v.setSpacing(2)
        self.search_box = QFrame()
        self.search_box.setObjectName("ajSearch")
        self.search_box.setFixedHeight(36)
        sh = QHBoxLayout(self.search_box)
        sh.setContentsMargins(10, 0, 10, 0)
        sh.setSpacing(8)
        self.search_icon = QLabel()
        self.search_icon.setPixmap(svg_pixmap("search", 15, T.MUTED))
        sh.addWidget(self.search_icon)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar un ajuste…")
        self.search.textChanged.connect(self.filter)
        sh.addWidget(self.search, 1)
        v.addWidget(self.search_box)
        v.addSpacing(10)
        self.nav_btns: dict[str, QToolButton] = {}
        self.counts: dict[str, QLabel] = {}
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for key, title, sub in AS.SECTIONS:
            b = QToolButton()
            b.setObjectName("ajNavBtn")
            b.setCheckable(True)
            b.setToolTip(sub)
            b.setText("  " + title)
            b.setIcon(self._nav_icon(key))
            b.setIconSize(QSize(17, 17))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.show_section(k))
            grp.addButton(b)
            row = QHBoxLayout(b)
            row.setContentsMargins(0, 0, 8, 0)
            row.addStretch(1)
            c = label("", "ajCount")
            c.hide()
            row.addWidget(c)
            self.counts[key] = c
            self.nav_btns[key] = b
            v.addWidget(b)
        v.addStretch(1)
        return nav

    @staticmethod
    def _nav_icon(key: str, lit: str = PINK_SOFT):
        from PySide6.QtGui import QIcon
        ic = QIcon()
        ic.addPixmap(svg_pixmap(key, 17, T.ICON), QIcon.Normal, QIcon.Off)
        ic.addPixmap(svg_pixmap(key, 17, lit), QIcon.Normal, QIcon.On)
        ic.addPixmap(svg_pixmap(key, 17, lit), QIcon.Active, QIcon.On)
        return ic

    def retone(self, tone: str) -> None:
        """Con el marco nuevo (`shell_inside_old`): los dibujos y la leyenda, sin magenta; apagado, los de siempre."""
        for key, b in self.nav_btns.items():
            b.setIcon(self._nav_icon(key, tone or PINK_SOFT))
        self.search_box.setFixedHeight(OLD.wide(self, 36, 38, 48))
        self.search.setStyleSheet("QLineEdit { min-height: 0; border: 0; padding: 0; background: transparent; }" if tone else "")
        for lb in self.findChildren(QLabel, "ajLegend"):
            lb.setText(legend_text(tone))

    def _help(self, key: str) -> QFrame:
        title, text, items = AS.HELP[key]
        f = QFrame()
        f.setObjectName("ajHelp")
        v = QVBoxLayout(f)
        v.setContentsMargins(18, 20, 18, 20)
        v.setSpacing(12)
        v.addWidget(label(title.upper(), "ajLbl"))
        v.addWidget(label(text, "ajHelpText", True))
        if items:
            v.addSpacing(10)
            v.addWidget(label("EN CADA SESIÓN, NO AQUÍ", "ajLbl"))
            import brand_icons as BI
            for mod, t in items:
                it = QFrame()
                it.setObjectName("ajItem")
                ih = QHBoxLayout(it)
                ih.setContentsMargins(10, 8, 10, 8)
                ih.setSpacing(10)
                ic = QLabel()
                try:
                    ic.setPixmap(BI.pixmap(mod, 18))
                except Exception:
                    pass
                ih.addWidget(ic)
                ih.addWidget(label(t, "ajItemText", True), 1)
                v.addWidget(it)
        v.addStretch(1)
        legend = label(legend_text(), "ajLegend", True)
        legend.setProperty("assistantAvoid", True)   # la mascota se queda en el hueco de la ayuda, encima de esto,
        v.addWidget(legend)                          # fuera de la lista de ajustes
        return f

    # ---------------------------------------------------------- navegar y buscar
    def show_section(self, key: str) -> None:
        if key not in self._pages:
            return
        self._ensure(key)
        self.current = key
        self.nav_btns[key].setChecked(True)
        self.stack.setCurrentWidget(self._pages[key])
        self.help.setCurrentIndex([k for k, _t, _s in AS.SECTIONS].index(key))
        refresh = getattr(self, "_refresh_" + key, None)
        if refresh is not None:
            refresh()
        self.titleChanged.emit(self.title())

    def highlight(self, key: str) -> bool:
        """Lleva a la sección del ajuste `key`, lo enseña y lo resalta un momento (lo usa `settings_link`)."""
        hit = self.rows_by_key.get(key or "")
        if hit is None:
            return False
        sec, row = hit
        if self.search.text():
            self.search.clear()
        if sec != self.current:
            self.show_section(sec)
        QTimer.singleShot(0, lambda: self.pages[sec].scroll.ensureWidgetVisible(row, 0, 60))      # recién abierta, aún no tiene medidas
        row.setProperty("hl", True)
        row.style().unpolish(row)
        row.style().polish(row)

        def off():
            row.setProperty("hl", False)
            row.style().unpolish(row)
            row.style().polish(row)
        QTimer.singleShot(2600, off)
        return True

    def title(self) -> str:
        return "Ajustes · " + AS.TITLES.get(self.current, "")

    def filter(self, query: str) -> None:
        q = (query or "").strip()
        self.search_box.setProperty("on", bool(q))
        self.search_box.style().unpolish(self.search_box)
        self.search_box.style().polish(self.search_box)
        self.search_icon.setPixmap(svg_pixmap("search", 15, OLD.tone(self, PINK_SOFT) if q else T.MUTED))
        first = ""
        pages = self.pages if q else self._pages     # buscar mira en todas: se terminan de rellenar
        for key, _t, _s in AS.SECTIONS:
            n = pages[key].filter(q)
            if key == "keys" and q:
                n += self._filter_keys(q)
            c = self.counts[key]
            c.setText(str(n))
            c.setVisible(bool(q) and n > 0)
            b = self.nav_btns[key]
            b.setProperty("dim", bool(q) and n == 0)
            b.style().unpolish(b)
            b.style().polish(b)
            if q and n and not first:
                first = key
        if not q:
            self._filter_keys("")
        if q and first and not self.counts[self.current].isVisible():
            self.show_section(first)

    # ---------------------------------------------------------- utilidades
    def _s(self):
        sh = self.shell
        if sh is not None and hasattr(sh, "s"):
            return sh.s
        from PySide6.QtCore import QSettings
        return QSettings("PhootFlow", "PhootFlow")

    def _events(self):
        return getattr(self.shell, "events", None)

    def _ask(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def _info(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    # ================================================================== secciones
    # ---------------------------------------------------------- General
    def _open_visor(self) -> None:
        """La pregunta de los formatos, en su ventana (el Visor es otro programa: `visor/formats.py`)."""
        import subprocess
        frozen = getattr(sys, "frozen", False)
        here = os.path.dirname(os.path.abspath(__file__))
        try:
            subprocess.Popen([sys.executable, "--formatos"] if frozen else
                             [sys.executable, os.path.join(here, "phootflow_visor.py"), "--formatos"])
        except OSError as e:
            self._info("PhootFlow Visor", f"No se ha podido abrir: {claro(e)}")

    def _build_general(self, p: Page) -> None:
        import shell_welcome as SWL
        import video_shell as VS
        s = self._s()
        g = p.group("Al abrir")
        cur = SWL.start_value(s.value("start_env") if s.contains("start_env") else None)
        items = [(SWL.WELCOME, "Bienvenida: ¿qué quieres hacer?"), ("", "La última en la que trabajé")] + \
                [(k, k.capitalize()) for k in ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt", *(r[0] for r in VS.rail()))]
        self.w_start = select(items, cur, 250)
        self.w_start.currentIndexChanged.connect(lambda _i: self._s().setValue("start_env", self.w_start.currentData()))
        g.add("Pantalla al abrir PhootFlow", "La bienvenida, la última en la que trabajaste o un módulo concreto",
              self.w_start, key="start_env")
        self.w_wstyle = Seg([(k, t) for k, t, _d in SWL.STYLES], SWL.style_of(s.value(SWL.STYLE_KEY, SWL.DEFAULT_STYLE)))
        self.w_wstyle.changed.connect(self._set_welcome_style)
        g.add("Estilo de la bienvenida", "El que elegiste la primera vez; se cambia también desde la propia bienvenida",
              self.w_wstyle, key="welcome_style")
        self.w_name = QLineEdit(str(s.value("user_name", "") or ""))
        self.w_name.setObjectName("ajField")
        self.w_name.setFixedWidth(230)
        self.w_name.setPlaceholderText("Cómo quieres que te salude")
        self.w_name.editingFinished.connect(lambda: self._s().setValue("user_name", self.w_name.text().strip()))
        g.add("Tu nombre", "Para el saludo de la bienvenida", self.w_name, "new", key="user_name")
        g = p.group("Trabajo")
        ev = self._events()
        self.w_autosave = Toggle(bool(getattr(ev, "autosave", str(s.value("autosave", True)).lower() in ("true", "1"))))
        self.w_autosave.toggled.connect(self._set_autosave)
        g.add("Autoguardado", "Cada decisión se guarda al momento, en todos los módulos", self.w_autosave,
              key="autosave")
        self.w_visor = QPushButton("Elegir formatos…")
        self.w_visor.setObjectName("ghost")
        self.w_visor.clicked.connect(lambda: self._open_visor())
        g.add("PhootFlow Visor", "Qué archivos ofreces abrir con el Visor al hacer doble clic en Windows. Lo confirmas tú en Windows",
              self.w_visor, key="visor_formats")
        # Idioma y Apariencia: solo lectura hasta que haya inglés al 100 % y modo claro o temas (David, 17/12)
        lang = select([("es", "Español")], "es", 160)
        lang.setEnabled(False)
        g.add("Idioma", "Por ahora PhootFlow está en español; el inglés llegará cuando esté completo", lang,
              key="language")
        import shell_theme as ST
        if ST.offered() and self.shell is not None:
            self.w_look = select([(k, n) for k, n, _i in ST.CHOICES], ST.chosen(self._s()), 160)
            self.w_look.currentIndexChanged.connect(lambda _i: ST.choose(self.shell, self.w_look.currentData()))
            g.add("Apariencia", "De noche o de día. Cambia al momento, sin cerrar nada, y tu trabajo no se toca", self.w_look, key="appearance")
        else:
            look = select([("dark", "Oscuro")], "dark", 160)
            look.setEnabled(False)
            g.add("Apariencia", "Oscuro por defecto; el modo claro y otros temas, más adelante", look, key="appearance")
        import shell_frame as SFR
        if self.shell is not None and hasattr(self.shell, "frame_c"):
            on, forced = SFR.wanted(self._s()), bool(os.environ.get(SFR.ENV_VAR, "").strip())
            self.w_marco = Toggle(on)
            self.w_marco.setEnabled(not forced)
            self.w_marco.toggled.connect(lambda v: v != self.shell.frame_c.on and QTimer.singleShot(0, lambda: SFR.set_on(self.shell, v)))
            g.add("Imagen nueva", "Tu trabajo a toda pantalla, con los mandos alrededor. En pruebas: puedes volver a la de siempre cuando quieras y tu trabajo no cambia",
                  self.w_marco, "new", key="marco_c")
        g = p.group("Actualizaciones")
        try:
            import updater
            mode = updater.mode()
        except Exception:
            mode = ""
        version = getattr(__import__("sys").modules.get("__main__"), "__version__", "") or self._version()
        desc = {"source": "Instalado desde el código (modo «source»): las actualizaciones se descargan y comprueban "
                          "con su huella",
                "exe": "Programa de un solo archivo: las actualizaciones lo sustituyen al reiniciar",
                "setup": "Instalado con el instalador: las actualizaciones se descargan y comprueban con su huella",
                "dev": "Copia de desarrollo (git): solo se avisa de que hay una versión nueva"}.get(mode, "")
        b = button("Buscar actualizaciones")
        b.clicked.connect(self._check_update)
        g.add(f"Versión {version}".strip(), desc, b)

    @staticmethod
    def _version() -> str:
        import sys
        for name in ("__main__", "app"):
            v = getattr(sys.modules.get(name), "__version__", "")
            if v:
                return v
        return ""

    def _refresh_general(self) -> None:
        ev = self._events()
        if ev is not None:
            self.w_autosave.blockSignals(True)
            self.w_autosave.setChecked(bool(ev.autosave))
            self.w_autosave.blockSignals(False)
            self.w_autosave.update()

    def _set_welcome_style(self, key: str) -> None:
        import shell_welcome as SWL
        self._s().setValue(SWL.STYLE_KEY, SWL.style_of(key))
        scr = getattr(self.shell, "welcome", None)
        if scr is not None and hasattr(scr, "set_style"):
            try:
                scr.set_style(SWL.style_of(key))
            except Exception:
                pass

    def _set_autosave(self, on: bool) -> None:
        ev = self._events()
        a = getattr(self.shell, "a_autosave", None)
        if a is not None:
            a.setChecked(bool(on))     # el menú ⚙ de la cabecera llama a set_autosave de Events
        elif ev is not None:
            ev.set_autosave(on)
        else:
            self._s().setValue("autosave", bool(on))

    def _check_update(self) -> None:
        sh = self.shell
        ev = self._events()
        if ev is None or not hasattr(ev, "check_update"):
            return
        if hasattr(sh, "switch"):
            sh.switch("events", quiet=True)
        ev.check_update(True)

    # ---------------------------------------------------------- Entrada y tableta
    def _build_input(self, p: Page) -> None:
        import shell_bars as SB
        g = p.group("Cómo trabajas")
        mode = self._s().value("input_mode", SB.AUTO) or SB.AUTO
        self.w_input = Seg([(SB.AUTO, "Automático")] + [(k, t) for k, t, _d in SB.MODES], mode)
        self.w_input.changed.connect(self._set_input)
        g.add("Modo de entrada", "Automático cambia solo al tocar con el lápiz o el dedo; los fijos agrandan lo que "
              "se pulsa", self.w_input, key="input_mode")
        from render3d import nav as NV
        g = p.group("Moverse en 3D (FORMS, SCULPT y RENDER)")
        self.w_wheel = Seg([("", "Hacia ti"), ("1", "Hacia delante")], "1" if NV.reversed_wheel() else "")
        self.w_wheel.changed.connect(lambda k: NV.set_reversed_wheel(bool(k)))
        g.add("La rueda acerca", "Hacia ti, como en SolidWorks. Botón central: girar; con Ctrl, mover; con Mayús, acercar; con Alt, ladear. "
              "Sin botón central, el derecho hace lo mismo", self.w_wheel, key="wheel3d")
        from render3d import spacemouse as SM
        self.w_space = Seg([("slow", "Lento"), ("", "Normal"), ("fast", "Rápido")], SM.speed())
        self.w_space.changed.connect(SM.set_speed)
        g.add("Ratón 3D", "SpaceMouse y parecidos, sin instalar nada más: la pieza hace lo que hace la mano. Sus dos botones abren las vistas y encajan",
              self.w_space, key="space3d")
        self.w_spaceinv = Toggle(SM.inverted())
        self.w_spaceinv.toggled.connect(SM.set_inverted)
        g.add("Ratón 3D, al revés", "Si la pieza va al contrario que tu mano", self.w_spaceinv, key="space3d_inv")
        self.g_tablet = p.group("Tableta detectada (Windows Ink)")
        self.w_curve = Slider(0, 100, 50, lambda v: AS.curve_label(v / 100))
        self.w_curve.s.sliderReleased.connect(lambda: AS.apply_tablet(self.cfg, amount=self.w_curve.s.value() / 100))
        self.g_tablet.add("Curva de presión", "Cuánta presión hace falta para el trazo más grueso", self.w_curve, "new",
              key="pressure")
        self.w_thr = Slider(0, 30, 0, lambda v: f"{v} %")
        self.w_thr.s.sliderReleased.connect(lambda: AS.apply_tablet(self.cfg, threshold=self.w_thr.s.value() / 100))
        self.g_tablet.add("Umbral", "Por debajo, la punta no pinta", self.w_thr, "new", key="threshold")
        self.w_eraser = Toggle(True)
        self.w_eraser.toggled.connect(lambda on: AS.apply_tablet(self.cfg, eraser="tip" if on else "none"))
        self.g_tablet.add("Borrador con la punta de atrás", "Y con el botón de abajo del lápiz", self.w_eraser, "new",
              key="eraser")

    def _refresh_input(self) -> None:
        import shell_bars as SB
        self.w_input.set_current(self._s().value("input_mode", SB.AUTO) or SB.AUTO)
        from render3d import nav as NV
        self.w_wheel.set_current("1" if NV.reversed_wheel() else "")
        try:
            _st, ps = AS.pens(self.cfg)
        except Exception:
            ps = []
        on = bool(ps)
        self.g_tablet.lbl.setText(("TABLETA DETECTADA (WINDOWS INK)" if on else
                                   "TABLETA: AÚN NO HAS DIBUJADO CON UN LÁPIZ EN PHOOTFLOW"))
        for w in (self.w_curve, self.w_thr, self.w_eraser):
            w.setEnabled(on)
        if ps:
            p0 = ps[0]
            for w, v in ((self.w_curve.s, int(round(AS.curve_amount(p0.curve.c1, p0.curve.c2) * 100))),
                         (self.w_thr.s, int(round(p0.threshold * 100)))):
                w.blockSignals(True)
                w.setValue(v)
                w.blockSignals(False)
            self.w_curve.val.setText(self.w_curve.fmt(self.w_curve.s.value()))
            self.w_thr.val.setText(self.w_thr.fmt(self.w_thr.s.value()))
            self.w_eraser.blockSignals(True)
            self.w_eraser.setChecked(p0.eraser != "none")
            self.w_eraser.blockSignals(False)

    def _set_input(self, mode: str) -> None:
        sh = self.shell
        if sh is not None and hasattr(sh, "menus"):
            import shell_wiring as SW
            SW.set_input_mode(sh, mode)
            try:
                sh.menus.input.set_mode(mode)
            except Exception:
                pass
        else:
            self._s().setValue("input_mode", mode)

    # ---------------------------------------------------------- Pantallas (ventanas sueltas, shell_detach)
    def _build_screens(self, p: Page) -> None:
        import shell_detach as SD
        g = p.group("Monitores conectados")
        self.w_screens_map = ScreensMap()
        g.add_widget(self.w_screens_map)
        b = button("Configuración de pantalla de Windows…")
        b.clicked.connect(self._windows_display)
        g.add("Colocación de los monitores", "La decide Windows; PhootFlow la sigue y la recuerda", b,
              key="screens_layout")
        g = p.group("Ventanas sueltas")
        self.w_new_win = Seg([("other", "En otra pantalla"), ("same", "En esta pantalla")],
                             SD.new_window_pref(self._s()))
        self.w_new_win.changed.connect(lambda k: self._s().setValue(SD.KEY_NEW, k))
        g.add("Al abrir algo en otra ventana", "Con un solo monitor va siempre encima de PhootFlow", self.w_new_win,
              "new", key="screens_new")
        self.w_restore = Toggle(SD.restore_pref(self._s()))
        self.w_restore.toggled.connect(lambda on: self._s().setValue(SD.KEY_RESTORE, bool(on)))
        g.add("Al abrir PhootFlow", "Volver a abrir las ventanas sueltas donde estaban", self.w_restore, "new",
              key="screens_restore")
        self.w_open = button("Traer todo a la principal")
        self.w_open.clicked.connect(self._dock_all)
        self.r_open = g.add("Abiertas ahora", "Ninguna", self.w_open, key="screens_open")
        g.add("Al desconectar una pantalla", "Sus ventanas vuelven a esta y, al conectarla otra vez, a su sitio. "
              "Nada se cierra", label("Siempre", "ajVal"), key="screens_unplug")
        self.w_forget = button("Olvidar…")
        self.w_forget.clicked.connect(self._forget_screens)
        self.r_combos = g.add("Combinaciones recordadas", "Ninguna todavía", self.w_forget, key="screens_combos")

    def _refresh_screens(self) -> None:
        import shell_detach as SD
        scr, prim = SD.screens()
        self.w_screens_map.set_screens(scr, prim)
        self.w_new_win.set_current(SD.new_window_pref(self._s()))
        self.w_restore.blockSignals(True)
        self.w_restore.setChecked(SD.restore_pref(self._s()))
        self.w_restore.blockSignals(False)
        d = getattr(self.shell, "detach", None)
        names = SD.open_names(d)
        self.r_open.desc.setText(", ".join(names) if names else "Ninguna")
        self.w_open.setEnabled(bool(names))
        combos = SD.remembered(self._s(), d)
        self.r_combos.desc.setText(" · ".join(combos) if combos else "Ninguna todavía")
        self.w_forget.setEnabled(bool(combos))

    def _windows_display(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl("ms-settings:display"))

    def _dock_all(self) -> None:
        d = getattr(self.shell, "detach", None)
        if d is not None:
            d.dock_all()
        self._refresh_screens()

    def _forget_screens(self) -> None:
        import shell_detach as SD
        if not self._ask("Olvidar las combinaciones", "PhootFlow olvidará dónde iban las ventanas en las otras "
                         "combinaciones de monitores. Las que tienes abiertas siguen como están."):
            return
        SD.forget_others(self._s(), getattr(self.shell, "detach", None))
        self._refresh_screens()

    # ---------------------------------------------------------- Almacenamiento y nube
    def _storage_cfg(self) -> dict:
        import storage.config as SC
        return SC.load(self.cfg)

    def _build_storage(self, p: Page) -> None:
        """Dónde trabajas, tu carpeta, tus nubes, qué se copia, el estado y recuperar (`storage_settings_ui`, D-428/
        D-429); debajo, lo de siempre que sí hace algo."""
        import storage_settings_ui as SSU
        self.storage_ui = SSU.build(self, p)
        g = p.group("Más opciones")
        ev = self._events()
        import app_settings_events as ASE
        self.w_cloud = select(list(enumerate(ASE.clouds(ev))), ASE.cloud_index(ev), 240)
        self.w_cloud.currentIndexChanged.connect(lambda i: ASE.set_cloud(ev, i))
        g.add("Dónde se comparte la entrega", "La carpeta de tu nube donde Events deja lo que entregas al cliente",
              self.w_cloud, "moved", key="cloud")
        self.cloud_box = g.add_widget(ASE.cloud_details(ev))
        if ev is not None and hasattr(ev, "cloud"):
            ev.cloud.currentIndexChanged.connect(self._sync_cloud)
        self.r_drive = self.storage_ui.r_drive
        self.w_drive_btn = self.storage_ui.b_drive
        self.r_synced = self.storage_ui.r_synced
        self.w_pexels = button("Cambiar…")
        self.w_pexels.clicked.connect(self._pexels_change)
        self.r_pexels = g.add("Clave de Pexels", "", self.w_pexels, key="pexels")
        g = p.group("Historial de versiones")
        pr = AS.load_prefs(self.cfg)["history"]
        steps = AS.HISTORY_PER_FILE
        self.w_hfile = Slider(0, len(steps) - 1, _nearest(steps, pr.get("per_file_mb", 250)),
                              lambda i: AS.human_size(steps[i] * 1024 * 1024))
        self.w_hfile.s.valueChanged.connect(lambda i: AS.set_pref(self.cfg, "history", "per_file_mb", steps[i]))
        self.r_hfile = g.add("Espacio por archivo", "Las versiones más antiguas se juntan antes de borrarse",
                             self.w_hfile, "new", key="history_file")
        tot = AS.HISTORY_TOTAL
        self.w_htot = Slider(0, len(tot) - 1, _nearest(tot, pr.get("total_gb", 5)), lambda i: f"{tot[i]} GB")
        self.w_htot.s.valueChanged.connect(lambda i: (AS.set_pref(self.cfg, "history", "total_gb", tot[i]),
                                                      self._refresh_history()))
        self.r_htot = g.add("Espacio total", "", self.w_htot, "new", key="history_total")
        self._refresh_history()

    def _refresh_history(self) -> None:
        """Lo que ocupa ahora el historial frente al tope (`history_shell.budget`, el mismo que avisa al 90 %)."""
        try:
            import history_shell as HSH
            b = HSH.budget(self.cfg)
        except Exception:
            return
        txt = SL.tr("Ocupa {u} de {t}").format(u=AS.human_size(b["used"]), t=AS.human_size(b["limit"]))
        if b["full"]:
            txt += SL.tr(" · lleno: no se guardan más pasos automáticos")
        elif b["warn"]:
            txt += SL.tr(" · casi lleno")
        self.r_htot.desc.setText(txt)
        self.r_htot.desc.show()

    def _refresh_storage(self) -> None:
        self._refresh_history()
        if getattr(self, "storage_ui", None) is not None:
            self.storage_ui.refresh()
        try:
            from storage.providers import synced
            found = synced.detect()
        except Exception:
            found = []
        cfg = self._storage_cfg()
        mine = [a.get("label") or a.get("root") for a in cfg.get("accounts", []) if a.get("provider") == "synced"]
        txt = (("Encontradas: " + ", ".join(f["label"] for f in found)) if found else
               "Si ya la tienes instalada, elige su carpeta")
        if mine:
            txt += " · Añadidas: " + ", ".join(mine)
        self.r_synced.desc.setText(txt)
        self.r_synced.desc.show()
        self.r_pexels.desc.setText("Guardada, cifrada en este equipo · Graphics › Elementos › Fotos"
                                   if self._pexels_store().pexels_key() else
                                   "Sin clave: Graphics la pide al buscar fotos en Pexels (gratis en pexels.com/api)")
        self.r_pexels.desc.show()
        self._sync_cloud()

    def _sync_cloud(self, *_a) -> None:
        import app_settings_events as ASE
        i = ASE.cloud_index(self._events())
        if i is not None and i != self.w_cloud.currentIndex():
            self.w_cloud.blockSignals(True)
            self.w_cloud.setCurrentIndex(i)
            self.w_cloud.blockSignals(False)

    def _pexels_store(self):
        import graphics_online as GO
        return GO.Store(self.cfg)

    def _pexels_change(self) -> None:
        """Clave de la API de Pexels (fotos de Graphics): cifrada con DPAPI; vacía = quitarla."""
        from PySide6.QtWidgets import QInputDialog
        st = self._pexels_store()
        key, ok = QInputDialog.getText(self, "Clave de Pexels", "Crea una clave gratis en pexels.com/api y pégala "
                                       "aquí.\nSe guarda cifrada, solo en este equipo. Vacía, se quita.",
                                       QLineEdit.Password, st.pexels_key())
        if ok:
            st.set_pexels_key(key)
            self._refresh_storage()

    # ---------------------------------------------------------- Compartir y protección
    def _build_share(self, p: Page) -> None:
        days = [(7, "7 días"), (15, "15 días"), (30, "30 días"), (60, "60 días"), (90, "90 días"), (180, "180 días"),
                (365, "1 año"), (None, "Sin caducidad")]
        cur = self._link_defaults()
        g = p.group("Los enlaces caducan")
        self.w_exp = {}
        for kind, title, desc in (("delivery", "Entrega de fotos", "Pasada la fecha se quita el enlace; nada se borra"),
                                  ("gallery", "Galería", "Para que el cliente elija y comente"),
                                  ("review", "Revisión de páginas", "Álbumes y documentos de Flow")):
            w = select(days, cur.get(kind), 130)
            w.currentIndexChanged.connect(lambda _i, k=kind, w=w: self._set_expiry(k, w.currentData()))
            self.w_exp[kind] = w
            g.add(title, desc, w, "new", key="expiry_" + kind)
        pr = AS.load_prefs(self.cfg).get("share", {})
        self.w_warn = select([(3, "3 días"), (7, "7 días"), (14, "14 días")], int(pr.get("warn_days", 7)), 130)
        self.w_warn.currentIndexChanged.connect(
            lambda _i: AS.set_pref(self.cfg, "share", "warn_days", self.w_warn.currentData()))
        g.add("Avisar antes", "En Library y en la sesión", self.w_warn, "new", key="warn")
        g = p.group("Marca de agua en lo que compartes")
        try:
            from collab.transport import protection_prefs as PPF
            ch = [(c["id"], c["label"]) for c in PPF.choices(self.cfg)]
            dfl = PPF.defaults(self.cfg)
        except Exception:
            ch, dfl = [], {}
        self.w_mark = {}
        for kind, title, desc in (("gallery", "Galería", "Copia reducida con la marca quemada; el original no se toca"),
                                  ("review", "Revisión", "Páginas de Flow que mandas a revisar")):
            w = select(ch, dfl.get(kind), 170)
            w.currentIndexChanged.connect(lambda _i, k=kind, w=w: self._set_mark(k, w.currentData()))
            self.w_mark[kind] = w
            g.add(title, desc, w, "new", key="mark_" + kind)
        final = select([("none", "Sin marca")], "none", 170)
        final.setEnabled(False)
        g.add("Entrega final", "Nunca lleva marca", final, key="mark_delivery")

    def _link_defaults(self) -> dict:
        from collab.transport import drive as CD
        if not os.path.exists(os.path.join(self.cfg, "colaboracion", "colab.db")):
            return dict(CD.EXPIRY_DAYS)       # leer no crea la base de datos
        links = CD.Links.for_cfg(self.cfg)
        try:
            return links.defaults()
        finally:
            links.close()

    def _set_expiry(self, kind: str, days) -> None:
        from collab.transport import drive as CD
        links = CD.Links.for_cfg(self.cfg)
        try:
            links.set_defaults({kind: days})
        finally:
            links.close()

    def _set_mark(self, kind: str, pid) -> None:
        if not pid:
            return
        from collab.transport import protection_prefs as PPF
        try:
            PPF.set_default(self.cfg, kind, pid)
        except Exception as e:
            self._info("Marca de agua", claro(e))

    # ---------------------------------------------------------- Privacidad
    def _build_privacy(self, p: Page) -> None:
        ev = self._events()
        g = p.group("Caras")
        self.w_faces = Toggle(bool(getattr(getattr(ev, "c_faces", None), "isChecked", lambda: False)()))
        self.w_faces.clicked.connect(self._set_faces)
        if ev is not None and hasattr(ev, "c_faces"):
            ev.c_faces.toggled.connect(self._sync_faces)
        import people as PE
        g.add("Reconocer caras (Personas y SPORTS)", PE.NOTICE, self.w_faces, "moved", key="faces")
        b = button("Borrar…")
        b.clicked.connect(lambda: ev.forget_faces() if ev is not None else None)
        b.setEnabled(ev is not None)
        g.add("Borrar datos de caras…", "De esta sesión y de las personas conocidas", b, "moved", key="forget_faces")
        import insights_consent as IC
        g = p.group("Ayúdanos a mejorar PhootFlow (INSIGHTS)")
        perms = IC.perms(self.cfg)
        self.w_insights = {}
        for k, title, text in IC.PERMS:
            if k == "diagnostics":      # D-148: es el interruptor de «Informes de errores», abajo
                continue
            t = Toggle(perms[k])
            t.clicked.connect(self._set_insights)
            self.w_insights[k] = t
            g.add(title, text, t, "new", key="insights_" + k)
        st = IC.load(self.cfg)
        self.l_insights = QLabel()
        self.l_insights.setObjectName("ajVal")
        g.add("Lo que contestaste", "Se guarda solo en este equipo; todavía no se envía nada", self.l_insights,
              key="insights_state")
        self._show_insights(st)
        import errores_ui as EU
        self.errors = EU.SettingsRows(p, self, self.cfg, lambda: self._show_insights(IC.load(self.cfg)))
        self.w_errors, self.r_errors = self.errors.toggle, self.errors.row    # = «Diagnóstico técnico» (D-148)

    def _set_insights(self, *_a) -> None:
        import insights_consent as IC
        p = IC.perms(self.cfg)            # conserva «Diagnóstico técnico», que está en Informes de errores
        p.update({k: t.isChecked() for k, t in self.w_insights.items()})
        self._show_insights(IC.save(self.cfg, p, "ajustes"))

    def _show_insights(self, st) -> None:
        if not st:
            self.l_insights.setText(SL.tr("Sin contestar: todo apagado"))
            return
        self.l_insights.setText(SL.tr("Texto {v} · {cuando}").format(v=st.get("texto_version", ""),
                                                                     cuando=str(st.get("cuando", ""))[:16]
                                                                     .replace("T", " ")))

    def _set_faces(self, on: bool) -> None:
        ev = self._events()
        if ev is None or not hasattr(ev, "c_faces"):
            return
        ev.c_faces.setChecked(bool(on))
        self._sync_faces()

    def _sync_faces(self, *_a) -> None:
        ev = self._events()
        if ev is not None and hasattr(ev, "c_faces"):
            self.w_faces.blockSignals(True)
            self.w_faces.setChecked(ev.c_faces.isChecked())
            self.w_faces.blockSignals(False)
            self.w_faces.update()

    # ---------------------------------------------------------- IA y modelos
    def _build_ai(self, p: Page) -> None:
        import ai_mode as AM
        g = p.group("Modo de trabajo")
        self.w_ai_mode = Seg([(k, n) for k, n, _d in AM.MODES], AM.get(self._s()))
        self.w_ai_mode.changed.connect(self._set_ai_mode)
        g.add("Modo de trabajo con la IA", "Manual: trabajas tú · Híbrido: con tu asistente a mano · IA: la IA lo "
              "hace y tú apruebas. También arriba, junto a Espacio, y con Ctrl+Alt+H", self.w_ai_mode, "new",
              key="ai_mode")
        g = p.group("Modelos en este equipo")
        self.table = QFrame()
        self.table.setObjectName("ajTable")
        self.table_v = QVBoxLayout(self.table)
        self.table_v.setContentsMargins(0, 0, 0, 0)
        self.table_v.setSpacing(0)
        box = QWidget()
        bv = QVBoxLayout(box)
        bv.setContentsMargins(0, 6, 0, 0)
        bv.addWidget(self.table)
        g.add_widget(box)
        self.model_cells: dict[str, tuple] = {}
        for i, m in enumerate(AS.MODELS):
            row = QFrame()
            row.setObjectName("ajTableRow")
            row.setProperty("first", i == 0)
            h = QHBoxLayout(row)
            h.setContentsMargins(12, 9, 12, 9)
            h.setSpacing(12)
            h.addWidget(label(m.name, "ajCell"), 1)
            size = label("", "ajCellMuted")
            size.setFixedWidth(64)
            st = label("", "ajCellMuted")
            st.setFixedWidth(110)
            act = button("")
            act.setFixedSize(96, 30)
            sp = act.sizePolicy()
            sp.setRetainSizeWhenHidden(True)     # las columnas no se mueven en las filas sin botón
            act.setSizePolicy(sp)
            row.setFixedHeight(48)
            act.clicked.connect(lambda _=False, mid=m.id: self._model_action(mid))
            h.addWidget(size)
            h.addWidget(st)
            h.addWidget(act)
            self.table_v.addWidget(row)
            self.model_cells[m.id] = (size, st, act)
        try:   # agentes externos (A2): interruptor, estado, «Cortar ya» y lo que han hecho
            import sys as _sys
            from ai_system import bridge_ui as BU
            BU.build_group(p, getattr(self.shell, "agents", None), self._s(), _sys.modules[__name__])
        except Exception:
            import traceback
            traceback.print_exc()
        try:   # prueba de encargos en Graphics (D-250): solo con PHOOTFLOW_IA_PRUEBA=1
            import sys as _sys
            from ai_system import trial_ui as TU
            TU.build_group(p, self._s(), self.cfg, _sys.modules[__name__])
        except Exception:
            import traceback
            traceback.print_exc()
        g = p.group("Espacio")
        b = button("Abrir la carpeta")
        b.clicked.connect(self._open_models)
        self.r_models = g.add("Carpeta de los modelos", AS.models_dir(self.cfg), b, key="models")

    def _faces_on(self) -> bool:
        ev = self._events()
        return bool(ev is not None and hasattr(ev, "c_faces") and ev.c_faces.isChecked())

    def _set_ai_mode(self, mode: str) -> None:
        sh = self.shell
        if sh is not None and hasattr(sh, "ai_mode_seg"):
            import ai_mode_ui as AMU
            AMU.set_mode(sh, mode)
        else:
            import ai_mode as AM
            AM.put(self._s(), mode)

    # ---------------------------------------------------------- Asistente
    def _build_assistant(self, p: Page) -> None:
        import assistant_prefs as AP
        import mascots as MS
        import mascots_ui as MU
        s = self._s()
        g = p.group("Tu asistente")
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        self.w_mascots = {}
        chosen = MS.chosen(s)
        for m in MS.all_mascots(self.cfg):
            c = MU.MascotCard(m, m.id == chosen, 84, compact=True)
            c.chosen.connect(self._set_mascot)
            self.w_mascots[m.id] = c
            h.addWidget(c)
        h.addStretch(1)
        g.add("Mascota", "Solo aparece en el modo Híbrido. Las que aún no tienen sus animaciones lo dicen", None, "new",
              key="ai_mascot")
        g.add_widget(box)
        self.w_behavior = Seg([(k, n) for k, n, _d in MS.BEHAVIORS], MS.behavior(s))
        self.w_behavior.changed.connect(lambda v: (MS.set_behavior(self._s(), v), self._assistant_changed()))
        g.add("Cuándo aparece", "Oculto: no se ve · A demanda: solo cuando lo llamas · Proactivo: sugiere cuando ve "
              "algo útil", self.w_behavior, "new", key="ai_assistant")
        self.w_size = Seg(AP.SIZES, AP.size(s))
        self.w_size.changed.connect(lambda v: (AP.set_size(self._s(), v), self._assistant_changed()))
        g.add("Tamaño", "Si estás dibujando cerca, se aparta sola", self.w_size, "new", key="ai_size")
        g = p.group("Sugerencias")
        self.w_every = Slider(AP.EVERY_MIN, 60, min(60, AP.every(s)), lambda v: SL.tr("{n} min").format(n=v))
        self.w_every.s.valueChanged.connect(lambda v: AP.set_every(self._s(), v))
        g.add("Como mucho una cada", "Nunca mientras dibujas, escribes o arrastras", self.w_every, "new",
              key="ai_every")
        self.b_unmute = button("Volver a sugerirlas")
        self.b_unmute.clicked.connect(self._unmute)
        self.r_unmute = g.add("Sugerencias silenciadas", "", self.b_unmute, "new", key="ai_muted")
        g = p.group("Cómo te habla")
        self.w_tone = Seg(AP.TONES, AP.tone(s))
        self.w_tone.changed.connect(lambda v: AP.set_tone(self._s(), v))
        g.add("Tono", "Cercano: con frases completas · Neutro: sin adornos · Breve: lo justo", self.w_tone, "new",
              key="ai_tone")
        self.w_motion = Seg(AP.MOTIONS, AP.motion(s))
        self.w_motion.changed.connect(lambda v: AP.set_motion(self._s(), v))
        g.add("Animación", "Reducida: solo la primera imagen de cada gesto. «Como Windows» sigue Accesibilidad › "
              "Efectos de animación", self.w_motion, "new", key="ai_motion")
        self.w_sound = Toggle(AP.sound(s))
        self.w_sound.clicked.connect(lambda on: AP.set_sound(self._s(), on))
        g.add("Sonido", "Apagado por defecto", self.w_sound, "new", key="ai_sound")
        self._refresh_assistant()

    def _set_mascot(self, mid: str) -> None:
        import mascots as MS
        mid = MS.choose(self._s(), mid)
        for k, c in self.w_mascots.items():
            c.set_on(k == mid)
        self._assistant_changed()

    def _assistant_changed(self) -> None:
        """La mascota en pantalla sigue a lo que se elige aquí."""
        if self.shell is not None and getattr(self.shell, "assistant", None) is not None:
            import assistant_ui as AU
            AU.refresh(self.shell)

    def _unmute(self) -> None:
        import assistant_prefs as AP
        AP.unmute_all(self._s())
        self._refresh_assistant()

    def _refresh_assistant(self) -> None:
        import assistant_prefs as AP
        import mascots as MS
        s = self._s()
        n = len(AP.muted(s))
        self.r_unmute.desc.setText(SL.tr("Ninguna") if not n else SL.tr("{n} con «No sugerir esto»").format(n=n))
        self.r_unmute.desc.setVisible(True)
        self.b_unmute.setEnabled(bool(n))
        self.w_behavior.set_current(MS.behavior(s))
        if self.w_mascots:
            self._set_mascot(MS.chosen(s))

    def _refresh_ai(self) -> None:
        import ai_mode as AM
        self.w_ai_mode.set_current(AM.get(self._s()))
        rows = AS.model_rows(self.cfg, self._faces_on())
        total = 0
        for r in rows:
            size, st, act = self.model_cells[r["id"]]
            total += r["bytes"]
            size.setText(AS.human_size(r["bytes"]) if r["bytes"] else
                         (f"{r['mb']:g} MB".replace(".", ",")))
            state = "descargando…" if r["id"] in self._busy else r["state"]
            color = {"descargado": T.OK, "apagado": DIM}.get(state, T.MUTED)
            st.setText(state)
            st.setStyleSheet(f"color: {color}; font-size: 12px;")
            if r["kind"] == "bundled" or (r["kind"] == "faces" and state == "apagado") or r["id"] in self._busy:
                act.hide()
            else:
                act.show()
                act.setText("Quitar" if state == "descargado" else "Descargar")
        self.r_models.desc.setText(f"{AS.models_dir(self.cfg)} · {AS.human_size(total)} en total")

    def _model_action(self, mid: str) -> None:
        state, _size = AS.model_state(next(m for m in AS.MODELS if m.id == mid), self.cfg, self._faces_on())
        name = next(m.name for m in AS.MODELS if m.id == mid)
        if state == "descargado":
            if not self._ask("Quitar el modelo", f"«{name}» irá a la Papelera. Se volverá a descargar la próxima vez "
                             "que haga falta.\n\n¿Quitarlo?"):
                return
            try:
                AS.remove_model(mid, self.cfg)
            except OSError as e:
                self._info("Quitar el modelo", claro(e))
            self._refresh_ai()
            return
        self._busy.add(mid)
        self._refresh_ai()

        def job():
            err = ""
            try:
                AS.ensure_model(mid, self.cfg, lambda a, b: b and self._bridge.progress.emit(mid, int(a * 100 / b)))
            except Exception as e:      # sin red, suma que no cuadra…
                err = claro(e)
            self._bridge.done.emit(mid, err)

        threading.Thread(target=job, daemon=True).start()

    def _model_progress(self, mid: str, pct: int) -> None:
        cell = self.model_cells.get(mid)
        if cell is not None:
            cell[1].setText(f"descargando {pct} %")

    def _model_done(self, mid: str, err: str) -> None:
        self._busy.discard(mid)
        self._refresh_ai()
        if err:
            self._info("Descargar el modelo", f"No se pudo descargar: {err}")

    def _open_models(self) -> None:
        d = AS.models_dir(self.cfg)
        os.makedirs(d, exist_ok=True)
        sistema.open_path(d)

    # ---------------------------------------------------------- Rendimiento
    def _build_perf(self, p: Page) -> None:
        ev = self._events()
        g = p.group("Velocidad")
        wk = getattr(ev, "workers", None)
        lo, hi = (wk.minimum(), wk.maximum()) if wk is not None else (1, max(1, min(8, os.cpu_count() or 2)))
        self.w_workers = Slider(lo, hi, wk.value() if wk is not None else 3,
                                lambda v: f"{v} hilo" + ("" if v == 1 else "s"))
        g.add("Fotos a la vez", "Más va más rápido y usa más memoria", self.w_workers, "moved", key="workers")
        q = getattr(ev, "q", None)
        self.w_quality = Slider(q.minimum() if q is not None else 60, q.maximum() if q is not None else 100,
                                q.value() if q is not None else 92, str)
        g.add("Calidad del JPG de entrega", "La de Entrega/Color y B/N al exportar en Events; más = archivos más "
              "grandes", self.w_quality, "moved", key="quality")
        import gpu
        self.w_gpu = Toggle(gpu.enabled())
        self.w_gpu.clicked.connect(lambda _on=False: gpu.set_enabled(self.w_gpu.isChecked()))
        d = gpu.device()
        self.w_gpu.setEnabled(d is not None)
        g.add("Usar la gráfica para revelar", f"{d['name']}: solo en lo que sale más rápido y da la misma foto; si falla, sigue el procesador" if d else
              "No se ha encontrado una gráfica que sirva para esto: trabaja el procesador, con el mismo resultado", self.w_gpu, "new", key="gpu")
        if wk is not None:
            _link_spin(self.w_workers.s, wk)
        if q is not None:
            _link_spin(self.w_quality.s, q)

    # ---------------------------------------------------------- Color (Studio, S7)
    def _build_color(self, p: Page) -> None:
        import color_prefs as CP
        import softproof as SPF
        g = p.group("Studio")
        self.w_ws = select(CP.working_choices(), CP.work_space())
        self.w_ws.currentIndexChanged.connect(lambda _i: CP.set_work_space(self.w_ws.currentData()))
        g.add("Espacio de trabajo", "El de las fotos que empiezas a editar; las que ya tenían ajustes conservan el suyo "
              "(se cambia en Studio: Foto › «Prueba de color: perfil y espacio de trabajo…»)",
              self.w_ws, "new", key="work_space")
        self.w_out = select(CP.output_choices(), CP.out_space())
        self.w_out.currentIndexChanged.connect(lambda _i: CP.set_out_space(self.w_out.currentData()))
        g.add("Espacio de color al exportar", "El de los archivos que exporta Studio, con su perfil ICC incrustado. "
              "Events y la web: sRGB", self.w_out, "new", key="out_space")
        g = p.group("Prueba de color")
        pr = CP.proof()
        items = [("", "Ninguno")] + [(x["path"], f"{x['name']} · {x['space']}") for x in SPF.list_profiles()]
        self.w_proof = select(items, pr["icc"], width=300)
        self.w_proof.currentIndexChanged.connect(lambda _i: CP.set_proof({"icc": self.w_proof.currentData()}))
        g.add("Perfil", "Impresora, papel o imprenta con que Studio simula la foto en pantalla "
              "(Foto › «Prueba de color»)",
              self.w_proof, "new", key="proof_icc")
        self.w_intent = select(CP.INTENTS, pr["intent"])
        self.w_intent.currentIndexChanged.connect(lambda _i: CP.set_proof({"intent": self.w_intent.currentData()}))
        g.add("Intención", "Cómo se acercan los colores que el perfil no alcanza", self.w_intent, "new",
              key="proof_intent")

    def _refresh_color(self) -> None:
        import color_prefs as CP
        pr = CP.proof()
        for w, v in ((self.w_ws, CP.work_space()), (self.w_out, CP.out_space()), (self.w_proof, pr["icc"]),
                     (self.w_intent, pr["intent"])):
            i = w.findData(v)
            if i >= 0 and i != w.currentIndex():
                w.blockSignals(True)
                w.setCurrentIndex(i)
                w.blockSignals(False)

    # ---------------------------------------------------------- Forms
    def _build_forms(self, p: Page) -> None:
        import forms_prefs as FPR
        g = p.group("Vista 3D")
        self.w_threads = select(FPR.THREADS, FPR.threads())
        self.w_threads.currentIndexChanged.connect(lambda _i: FPR.set_threads(self.w_threads.currentData()))
        g.add("Roscas en 3D", "Simplificadas (el agujero con su halo) o detalladas (la hélice de verdad). No cambia la pieza ni lo que se "
              "exporta", self.w_threads, "new", key="threads")

    def _refresh_forms(self) -> None:
        import forms_prefs as FPR
        self.w_threads.blockSignals(True)
        self.w_threads.setCurrentIndex(self.w_threads.findData(FPR.threads()))
        self.w_threads.blockSignals(False)

    # ---------------------------------------------------------- Cuenta y licencia
    def _build_account(self, p: Page) -> None:
        import cuenta_ui as CU                       # «Cuenta PhootFlow»: sin servidor configurado, nada
        self.account_box = CU.install(p, self.cfg)
        g = p.group("Licencia")
        b = button("Ver la licencia…")
        b.clicked.connect(self._show_license)
        self.r_lic = g.add("Licencia", "", b, key="license")
        self.r_key = g.add("Clave", "")
        self.r_until = g.add("Sin conexión hasta", "")
        g = p.group("Este equipo")
        try:
            import license as LIC
            name = LIC.machine_name()
        except Exception:
            name = ""
        self.r_pc = g.add(name or "Este equipo", "La licencia queda ligada a este equipo por su huella; cambiarla de "
                          "equipo se hace desde «Ver la licencia…»")
        try:
            import usuario_clave_ui as UK          # «Pedir la clave» (D-464); sin llave en este equipo, nada
            self.r_ask_key = UK.settings_rows(p, self.cfg)
        except Exception:
            self.r_ask_key = None

    def _refresh_account(self) -> None:
        if getattr(self, "account_box", None) is not None:
            self.account_box.check()
        try:
            import license as LIC
            e = LIC.evaluate()
        except Exception as ex:
            self.r_lic.desc.setText(f"No se pudo leer: {claro(ex)}")
            self.r_lic.desc.show()
            return
        # Lo contratado («Todo incluido», «Photography · hasta el …», «Gratuita»…), nunca la clave; la clave, solo para
        # quien sigue con una de las de antes (D-463).
        self.r_lic.desc.setText("\n".join(LIC.plan(e)) + (f" · {e.titular}" if e.titular and e.ok else ""))
        key = LIC.shows_key(e)
        self.r_key.desc.setText(LIC.mask(e.clave) if key else "—")
        self.r_key.setVisible(key)
        self.r_until.desc.setText(LIC._fmt(e.hasta) if e.hasta else "—")
        for r in (self.r_lic, self.r_key, self.r_until):
            r.desc.show()

    def _show_license(self) -> None:
        import license as LIC
        LIC.show_status(self.shell or self)
        self._refresh_account()

    # ---------------------------------------------------------- Módulos y espacios
    def _build_modules(self, p: Page) -> None:
        g = p.group("Espacios")
        b = button("Ver todos los espacios…")
        b.clicked.connect(self._show_spaces)
        self.r_pins = g.add("Espacios añadidos", "", b, key="pins")
        g = p.group("Al abrir una carpeta")
        for key, (title, desc, fn) in zip(("profiles", "rules", "memory"), (
                                ("Perfiles de trabajo", "Destino y ajustes guardados que se aplican al abrir",
                                 self._profiles),
                                ("Reglas de carpetas", "Si el nombre o la ruta dicen algo, se abre siempre en un sitio",
                                 self._rules),
                                ("Lo aprendido", "Lo que PhootFlow recuerda de tus elecciones; se puede olvidar",
                                 self._memory))):
            bb = button("Abrir…")
            bb.clicked.connect(fn)
            g.add(title, desc, bb, key=key)

    def _refresh_modules(self) -> None:
        try:
            import shell_wiring as SW
            import shell_spaces as SS
            pins = SW._pins(self.shell) if self.shell is not None else []
            names = [SS.nice_name(pid) for pid in pins]
        except Exception:
            names = []
        self.r_pins.desc.setText(", ".join(names) if names else "Ninguno: añádelos desde «Ver todos los espacios…»")
        self.r_pins.desc.show()

    def _show_spaces(self) -> None:
        if self.shell is not None and hasattr(self.shell, "spaces"):
            import shell_wiring as SW
            SW.show_spaces(self.shell)

    def _disc(self):
        import workspace_context.targets as T
        ent = self.shell._entitlements() if self.shell is not None and hasattr(self.shell, "_entitlements") else None
        return T.discover(ent)

    def _profiles(self) -> None:
        import workspace_context.profiles as PF
        import workspace_context_ui as WCU
        WCU.ProfileManager(PF.Store(self.cfg), self._disc(), self).exec()

    def _rules(self) -> None:
        import workspace_context.profiles as PF
        import workspace_context_ui as WCU
        WCU.RulesManager(self.cfg, self._disc(), PF.Store(self.cfg), self).exec()

    def _memory(self) -> None:
        import workspace_context_ui as WCU
        WCU.MemoryDialog(self.cfg, self).exec()

    # ---------------------------------------------------------- Atajos de teclado
    def _build_keys(self, p: Page) -> None:
        g = p.group("Por módulo")
        envs = []
        try:
            envs = AS.key_envs()
        except Exception:
            pass
        self.w_kenv = select([("", "Todos")] + [(e, AS.ENV_NAMES.get(e, e)) for e in envs], "", 170)
        self.w_kenv.currentIndexChanged.connect(lambda _i: self._fill_keys(self.search.text()))
        g.add("Módulo", "Las teclas de cada módulo y las de todo PhootFlow. Doble clic en una acción para "
              "cambiar su tecla; los cambios van en el perfil en uso", self.w_kenv, key="keys")
        import shortcuts_ui as SU
        self.keys_ed = SU.ShortcutsEditor(self.cfg)
        # el buscador y el módulo son los de Ajustes: los del editor no se ven
        for w in (self.keys_ed.search, self.keys_ed.module):
            w.hide()
        self.keys = self.keys_ed.table
        self.keys.setObjectName("ajKeys")
        self.keys.setMinimumHeight(420)
        for name in ("new", "duplicate", "delete", "export", "import", "reset"):
            b = getattr(self.keys_ed, "btn_" + name, None)
            if b is not None:
                b.setObjectName("ajBtn")
        self.keys_ed.changed.connect(lambda: self._fill_keys(self.search.text()))
        box = QWidget()
        bv = QVBoxLayout(box)
        bv.setContentsMargins(0, 8, 0, 0)
        bv.addWidget(self.keys_ed)
        p.add_widget(box)
        self._keys_filled = False

    def _refresh_keys(self) -> None:
        if not self._keys_filled:
            self._fill_keys(self.search.text())

    def _fill_keys(self, query: str = "") -> int:
        ed = self.keys_ed
        env = self.w_kenv.currentData() or None
        for w in (ed.search, ed.module):
            w.blockSignals(True)
        ed.search.setText(query)
        i = ed.module.findData(env)
        ed.module.setCurrentIndex(i if i >= 0 else 0)
        for w in (ed.search, ed.module):
            w.blockSignals(False)
        try:
            ed.refresh()
        except Exception:
            self.keys.setRowCount(0)
        self._keys_filled = True
        return self.keys.rowCount()

    def _filter_keys(self, query: str) -> int:
        return self._fill_keys(query) if (query or self._keys_filled) else 0


# ------------------------------------------------------------------ ayudas
def _nearest(steps, value) -> int:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0
    return min(range(len(steps)), key=lambda i: abs(steps[i] - v))


def _link_spin(slider: QSlider, spin) -> None:
    """Barra de Ajustes ↔ control de Events, en los dos sentidos (los perfiles de sesión siguen usando el de Events)."""
    def to_spin(v):
        if spin.value() != v:
            spin.setValue(v)

    def to_slider(v):
        if slider.value() != v:
            slider.blockSignals(True)
            slider.setValue(v)
            slider.blockSignals(False)
            par = slider.parent()
            if hasattr(par, "val"):
                par.val.setText(par.fmt(v))

    slider.valueChanged.connect(to_spin)
    spin.valueChanged.connect(to_slider)
