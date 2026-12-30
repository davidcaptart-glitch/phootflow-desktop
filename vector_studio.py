"""VECTOR: el «estudio» de la ventana, al estilo de Affinity (código e iconos propios).

- Tema gris neutro (`QSS`, `PALETTE`): el color de la obra se juzga mejor sobre gris que sobre el azul del resto.
- `DockHost`: un QMainWindow interno con los paneles (QDockWidget) en grupos de pestañas a la derecha, que se
  pueden arrastrar, separar y volver a juntar. Cada modo guarda su propia distribución.
- Paneles nuevos: `ColorPanel` (relleno/trazo en dos círculos, cuadro de saturación y brillo, tono, opacidad,
  hexadecimal), `SwatchPanel` (paleta base, colores del documento y muestras guardadas), `HistoryPanel` (saltar a
  cualquier paso), `NavigatorPanel` (miniatura con el rectángulo de la vista) y `ExportPanel` (modo Exportar: mesas
  a PNG/SVG en varios tamaños de una vez).
- `ToolGroupButton`: herramientas agrupadas; mantener pulsado (o clic derecho) abre el menú del grupo.
- `ContextBar`: la barra que cambia con la herramienta y lo elegido.
"""
from __future__ import annotations

import base64
import colorsys
import json
import os

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QDockWidget, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QPushButton, QSizePolicy, QSlider,
                               QTabWidget, QToolButton, QVBoxLayout, QWidget)

import icons as I
import theme as T
import vector_model as VM
import vector_paint as VP

# ------------------------------------------------------------------ tema
# los tokens del estilo común (theme.py, docs/estilo_comun.md): antes era un gris propio al estilo de Affinity
PALETTE = {
    "canvas": T.PASTEBOARD,  # alrededor de las mesas (pasteboard): el gris de la maqueta aprobada
    "chrome": T.CHROME,    # barras
    "panel": T.SURFACE,    # paneles
    "field": T.SURFACE_2,  # campos
    "hover": T.SURFACE_3,
    "edge": T.BORDER,      # cortes entre zonas
    "line": T.LINE,
    "text": T.TEXT,
    "muted": T.MUTED,
    "faint": T.FAINT,
    "ruler": T.CHROME,
}
P = PALETTE
ACC = T.ACCENT          # la acción principal (estilo común: magenta → violeta)
ACTIVE = T.OK           # lo activo en Vector: el verde de la maqueta VectorMezcla
_ACTIVE_RGB = ", ".join(str(int(ACTIVE[i:i + 2], 16)) for i in (1, 3, 5))

QSS = f"""
QFrame#vecBar, QFrame#vecCtx, QFrame#vecTools, QFrame#vecStatus {{ background: {P['chrome']}; }}
QFrame#vecBar {{ border-bottom: 1px solid {P['edge']}; }}
QFrame#vecCtx {{ border-bottom: 1px solid {P['edge']}; }}
QFrame#vecTools {{ border-right: 1px solid {P['edge']}; }}
QFrame#vecStatus {{ border-top: 1px solid {P['edge']}; }}
QMainWindow#vecDockHost, QMainWindow#vecDockHost::separator {{ background: {P['edge']}; }}
QMainWindow#vecDockHost::separator {{ width: 3px; height: 3px; }}
QDockWidget {{ color: {P['text']}; font-size: 8.5pt; }}
QDockWidget > QWidget, QWidget#vecPage {{ background: {P['panel']}; }}
QScrollArea#vecPageScroll {{ background: {P['panel']}; border: none; }}
QTabBar {{ background: {P['chrome']}; }}
QTabBar::tab {{ background: {P['chrome']}; color: {P['muted']}; padding: 5px 8px; border: none;
                font-size: 8.5pt; }}
QTabBar::tab:selected {{ background: {P['panel']}; color: {P['text']}; }}
QTabBar::tab:hover:!selected {{ color: {P['text']}; }}
QToolButton#vecTool {{ background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 4px; }}
QToolButton#vecTool:hover {{ background: {P['hover']}; }}
QToolButton#vecTool:checked {{ background: {P['field']}; border: 1px solid {P['line']}; }}
QToolButton#vecPersona {{ background: transparent; border: 1px solid transparent; border-radius: 7px;
                          padding: 3px 5px; }}
QToolButton#vecPersona:hover {{ background: {P['hover']}; }}
QToolButton#vecPersona:checked {{ background: {P['field']}; border: 1px solid {P['line']}; }}
QLineEdit#vecName {{ background: transparent; border: 1px solid transparent; font-size: 10pt; font-weight: 600;
                     color: {P['text']}; padding: 3px 6px; }}
QLineEdit#vecName:hover, QLineEdit#vecName:focus {{ border: 1px solid {P['line']}; background: {P['field']}; }}
QTreeWidget#vecLayers, QListWidget#vecList {{ background: {P['panel']}; border: none; color: {P['text']}; }}
QTreeWidget#vecLayers::item, QListWidget#vecList::item {{ padding: 3px 0; }}
QTreeWidget#vecLayers::item:selected, QListWidget#vecList::item:selected {{ background: rgba({_ACTIVE_RGB}, 0.22);
                                                                          color: {T.TEXT_STRONG}; }}
QTreeWidget#vecLayers::branch:selected {{ background: rgba({_ACTIVE_RGB}, 0.22); }}
QLabel#vecDockTitle {{ background: {P['chrome']}; color: {P['text']}; padding: 5px 8px; font-size: 8.5pt; }}
QFrame#vecCtx QCheckBox, QWidget#vecPage QCheckBox {{ color: {P['text']}; }}
QLabel#vecField {{ color: {P['muted']}; font-size: 8pt; }}
QLabel#vecCtxTitle {{ color: {P['text']}; font-weight: 600; padding-right: 6px; }}
QLabel#vecHint {{ color: {P['faint']}; }}
QFrame#vecBar QComboBox, QFrame#vecCtx QComboBox, QFrame#vecCtx QAbstractSpinBox, QFrame#vecCtx QLineEdit,
QWidget#vecPage QComboBox, QWidget#vecPage QAbstractSpinBox, QWidget#vecPage QLineEdit {{
    background: {P['field']}; border: 1px solid {T.EDGE}; border-radius: 6px; color: {P['text']};
    padding: 2px 5px; min-height: 20px; }}
QFrame#vecCtx QComboBox:hover, QFrame#vecCtx QAbstractSpinBox:hover,
QWidget#vecPage QComboBox:hover, QWidget#vecPage QAbstractSpinBox:hover {{ border: 1px solid {T.EDGE_HOVER}; }}
QWidget#vecPage QPushButton, QFrame#vecCtx QPushButton {{ background: {P['hover']}; border: 1px solid {T.EDGE};
    border-radius: 7px; color: {T.TEXT_SOFT}; padding: 3px 10px; }}
QWidget#vecPage QPushButton:hover, QFrame#vecCtx QPushButton:hover {{ border: 1px solid {T.EDGE_HOVER}; }}
QWidget#vecPage QPushButton#primary, QFrame#vecCtx QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACC}, stop:1 {T.VIOLET}); color: {T.WHITE};
    border: none; font-weight: 600; }}
QFrame#vecSep {{ background: {P['line']}; }}
"""


def field(text: str, w: QWidget) -> QWidget:
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2)
    lab = QLabel(text)
    lab.setObjectName("vecField")
    v.addWidget(lab)
    v.addWidget(w)
    return box


def vsep() -> QFrame:
    s = QFrame()
    s.setObjectName("vecSep")
    s.setFixedWidth(1)
    s.setFixedHeight(20)
    return s


def page(margins=(10, 8, 10, 8)) -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    w.setObjectName("vecPage")
    v = QVBoxLayout(w)
    v.setContentsMargins(*margins)
    v.setSpacing(6)
    return w, v


# ------------------------------------------------------------------ paneles acoplables
class DockHost(QMainWindow):
    """Contenedor de paneles: centro = herramientas + lienzo; derecha = grupos de pestañas."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("vecDockHost")
        self.setWindowFlags(Qt.Widget)
        self.setDockOptions(QMainWindow.AllowTabbedDocks | QMainWindow.AnimatedDocks)
        self.setTabPosition(Qt.AllDockWidgetAreas, QTabWidget.North)
        self.docks: dict[str, QDockWidget] = {}

    def add_panel(self, key: str, title: str, widget: QWidget, scroll: bool = True) -> QDockWidget:
        from PySide6.QtWidgets import QScrollArea
        d = QDockWidget(title, self)
        d.setObjectName(f"vecDock_{key}")
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable |
                      QDockWidget.DockWidgetClosable)
        if scroll:
            sc = QScrollArea()
            sc.setObjectName("vecPageScroll")
            sc.setWidgetResizable(True)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            sc.setWidget(widget)
            d.setWidget(sc)
        else:
            d.setWidget(widget)
        d.setTitleBarWidget(QWidget())  # en grupo: el nombre ya va en la pestaña
        d.topLevelChanged.connect(lambda floating, d=d: (d.setTitleBarWidget(None if floating else QWidget()),
                                                         QTimer.singleShot(0, self, self.fix_tabs)))
        d.dockLocationChanged.connect(lambda *_: QTimer.singleShot(0, self, self.fix_tabs))
        d.visibilityChanged.connect(lambda *_: QTimer.singleShot(0, self, self.fix_tabs))
        d.setMinimumWidth(250)
        self.docks[key] = d
        return d

    def arrange(self, groups: list[list[str]], width: int = 290) -> None:
        """Coloca los paneles pedidos en grupos de pestañas, uno debajo de otro; esconde el resto."""
        for d in self.docks.values():  # empezar de cero: fuera de grupos y en el orden pedido
            if d.isFloating():
                d.setFloating(False)
            self.removeDockWidget(d)
        for g in groups:
            ds = [self.docks[k] for k in g if k in self.docks]
            if not ds:
                continue
            self.addDockWidget(Qt.RightDockWidgetArea, ds[0], Qt.Vertical)
            ds[0].show()
            for d in ds[1:]:
                self.tabifyDockWidget(ds[0], d)
                d.show()
            ds[0].raise_()
        firsts = [self.docks[g[0]] for g in groups if g and g[0] in self.docks]
        if firsts:
            self.resizeDocks(firsts, [width] * len(firsts), Qt.Horizontal)
        self.fix_tabs()

    def fix_tabs(self) -> None:
        """Pestañas con el nombre entero (Qt las recorta por defecto) y con flechas si no caben."""
        from PySide6.QtWidgets import QTabBar
        for tb in self.findChildren(QTabBar):
            tb.setElideMode(Qt.ElideNone)
            tb.setExpanding(False)
            tb.setUsesScrollButtons(True)
            tb.setDrawBase(False)
        for d in self.docks.values():  # un panel solo, sin pestañas: su nombre en una cabecera
            if d.isFloating():
                continue
            alone = not self.tabifiedDockWidgets(d)
            bar = d.titleBarWidget()
            if alone and not isinstance(bar, QLabel):
                lab = QLabel(d.windowTitle())
                lab.setObjectName("vecDockTitle")
                d.setTitleBarWidget(lab)
            elif not alone and isinstance(bar, QLabel):
                d.setTitleBarWidget(QWidget())

    def state(self) -> str:
        """Distribución guardable; lleva los paneles que había para no restaurar una de otra versión."""
        return ",".join(sorted(self.docks)) + "|" + base64.b64encode(bytes(self.saveState())).decode("ascii")

    def restore(self, s: str) -> bool:
        keys, _, b64 = (s or "").rpartition("|")
        if keys != ",".join(sorted(self.docks)):  # hay paneles nuevos (o es de antes): la de fábrica
            return False
        try:
            ok = self.restoreState(QByteArray(base64.b64decode(b64)))
            self.fix_tabs()
            return ok
        except (ValueError, TypeError):
            return False


# ------------------------------------------------------------------ color
def _qc(v) -> QColor | None:
    if v is None:
        return None
    if isinstance(v, dict):
        v = VP.main_color(v)
    r, g, b, a = VP.rgba(v)
    return QColor(r, g, b, a)


class FillStrokeDots(QWidget):
    """Dos círculos como en Affinity: relleno detrás a la izquierda, trazo (anillo) delante. Clic = activo."""
    picked = Signal(str)
    swapped = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedSize(64, 52)
        self.fill = None
        self.stroke = None
        self.active = "fill"
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Clic: editar el relleno o el trazo · doble clic: intercambiarlos")

    def set(self, fill, stroke, active=None):
        self.fill, self.stroke = fill, stroke
        if active:
            self.active = active
        self.update()

    def _rects(self):
        return QRectF(4, 4, 34, 34), QRectF(24, 14, 34, 34)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rf, rs = self._rects()
        order = [("stroke", rs), ("fill", rf)] if self.active == "fill" else [("fill", rf), ("stroke", rs)]
        for key, r in order:
            c = _qc(self.fill if key == "fill" else self.stroke)
            if key == "fill":
                self._disc(p, r, c, ring=False)
            else:
                self._disc(p, r, c, ring=True)
            if key == self.active:
                p.setPen(QPen(QColor("#ffffff"), 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(r.adjusted(-2, -2, 2, 2))
        p.end()

    def _disc(self, p, r, c, ring):
        path = QPainterPath()
        path.addEllipse(r)
        if ring:
            inner = QPainterPath()
            inner.addEllipse(r.adjusted(8, 8, -8, -8))
            path = path.subtracted(inner)
        if c is None:
            p.setBrush(QColor("#ffffff"))
            p.setPen(QPen(QColor(P["edge"]), 1))
            p.drawPath(path)
            p.setPen(QPen(QColor("#e0245e"), 2))
            p.drawLine(QPointF(r.left() + 5, r.bottom() - 5), QPointF(r.right() - 5, r.top() + 5))
            return
        if c.alpha() < 255:  # damero bajo los colores con transparencia
            p.save()
            p.setClipPath(path)
            for i in range(0, int(r.width()) + 6, 6):
                for j in range(0, int(r.height()) + 6, 6):
                    p.fillRect(QRectF(r.left() + i, r.top() + j, 6, 6),
                               QColor("#bbbbbb") if (i // 6 + j // 6) % 2 else QColor("#ffffff"))
            p.restore()
        p.setBrush(c)
        p.setPen(QPen(QColor(P["edge"]), 1))
        p.drawPath(path)

    def mousePressEvent(self, e):
        rf, rs = self._rects()
        pt = e.position()
        inside_s = rs.contains(pt)
        inside_f = rf.contains(pt)
        if inside_s and (not inside_f or self.active == "stroke" or pt.x() > rf.right() - 6):
            self.active = "stroke"
        elif inside_f:
            self.active = "fill"
        self.update()
        self.picked.emit(self.active)

    def mouseDoubleClickEvent(self, _e):
        self.swapped.emit()


class SVPlane(QWidget):
    """Cuadro de saturación (horizontal) y brillo (vertical) para un tono."""
    moved = Signal(float, float, bool)  # s, v, terminado

    def __init__(self):
        super().__init__()
        self.h, self.s, self.v = 0.0, 1.0, 1.0
        self.setMinimumHeight(120)
        self.setCursor(Qt.CrossCursor)
        self._img = None
        self._img_key = None

    def set_hsv(self, h, s, v):
        self.h, self.s, self.v = h, s, v
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        base = QColor.fromHsvF(self.h % 1.0, 1.0, 1.0)
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, QColor("#ffffff"))
        g.setColorAt(1, base)
        p.fillRect(r, g)
        g2 = QLinearGradient(r.topLeft(), r.bottomLeft())
        g2.setColorAt(0, QColor(0, 0, 0, 0))
        g2.setColorAt(1, QColor(0, 0, 0, 255))
        p.fillRect(r, g2)
        p.setRenderHint(QPainter.Antialiasing)
        x = r.left() + self.s * r.width()
        y = r.top() + (1 - self.v) * r.height()
        p.setPen(QPen(QColor("#000000"), 2.5))
        p.drawEllipse(QPointF(x, y), 5, 5)
        p.setPen(QPen(QColor("#ffffff"), 1.5))
        p.drawEllipse(QPointF(x, y), 5, 5)
        p.end()

    def _at(self, e, done=False):
        w, h = max(1, self.width() - 1), max(1, self.height() - 1)
        self.s = min(1.0, max(0.0, e.position().x() / w))
        self.v = min(1.0, max(0.0, 1 - e.position().y() / h))
        self.update()
        self.moved.emit(self.s, self.v, done)

    def mousePressEvent(self, e):
        self._at(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._at(e)

    def mouseReleaseEvent(self, e):
        self._at(e, True)


class StripSlider(QWidget):
    """Barra de tono o de opacidad (0..1) con un tirador."""
    moved = Signal(float, bool)

    def __init__(self, kind: str):
        super().__init__()
        self.kind = kind
        self.value = 0.0
        self.color = QColor("#F50D8A")
        self.setFixedHeight(14)
        self.setCursor(Qt.PointingHandCursor)

    def set_value(self, v, color=None):
        self.value = v
        if color is not None:
            self.color = color
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 2, -1, -2)
        path = QPainterPath()
        path.addRoundedRect(r, 4, 4)
        p.save()
        p.setClipPath(path)
        if self.kind == "hue":
            g = QLinearGradient(r.topLeft(), r.topRight())
            for k in range(7):
                g.setColorAt(k / 6, QColor.fromHsvF((k / 6) % 1.0, 1, 1))
            p.fillRect(r, g)
        else:
            for i in range(0, int(r.width()) + 5, 5):
                for j in range(0, int(r.height()) + 5, 5):
                    p.fillRect(QRectF(r.left() + i, r.top() + j, 5, 5),
                               QColor("#bbbbbb") if (i // 5 + j // 5) % 2 else QColor("#ffffff"))
            c0, c1 = QColor(self.color), QColor(self.color)
            c0.setAlpha(0)
            c1.setAlpha(255)
            g = QLinearGradient(r.topLeft(), r.topRight())
            g.setColorAt(0, c0)
            g.setColorAt(1, c1)
            p.fillRect(r, g)
        p.restore()
        x = r.left() + self.value * r.width()
        p.setPen(QPen(QColor("#000000"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(x - 3, 0.5, 6, self.height() - 1), 2, 2)
        p.setPen(QPen(QColor("#ffffff"), 1))
        p.drawRoundedRect(QRectF(x - 3, 0.5, 6, self.height() - 1), 2, 2)
        p.end()

    def _at(self, e, done=False):
        self.value = min(1.0, max(0.0, (e.position().x() - 1) / max(1, self.width() - 2)))
        self.update()
        self.moved.emit(self.value, done)

    def mousePressEvent(self, e):
        self._at(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._at(e)

    def mouseReleaseEvent(self, e):
        self._at(e, True)


class ColorPanel(QWidget):
    """Panel Color. Emite `changed(objetivo, valor, fusión)`: objetivo «fill» o «stroke», valor None o
    «#RRGGBB[AA]», fusión = clave para juntar en un paso del historial lo que se arrastra."""
    changed = Signal(str, object, str)
    targetChanged = Signal(str)
    swapRequested = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("vecPage")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        top = QHBoxLayout()
        self.dots = FillStrokeDots()
        self.dots.picked.connect(self._target)
        self.dots.swapped.connect(self.swapRequested)
        top.addWidget(self.dots)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.hex = QLineEdit()
        self.hex.setMaxLength(9)
        self.hex.setToolTip("Color en hexadecimal (#RRGGBB o #RRGGBBAA)")
        self.hex.editingFinished.connect(self._hex_typed)
        col.addWidget(field("Hex", self.hex))
        b_none = QPushButton("Sin color")
        b_none.setToolTip("Quitar el relleno o el trazo")
        b_none.clicked.connect(lambda: self._emit(None, ""))
        col.addWidget(b_none)
        top.addLayout(col, 1)
        v.addLayout(top)
        self.plane = SVPlane()
        self.plane.moved.connect(self._sv)
        v.addWidget(self.plane, 1)
        self.hue = StripSlider("hue")
        self.hue.moved.connect(self._hue)
        v.addWidget(self.hue)
        self.alpha = StripSlider("alpha")
        self.alpha.setToolTip("Opacidad de este color")
        self.alpha.moved.connect(self._alpha)
        v.addWidget(self.alpha)
        self.target = "fill"
        self.h, self.s, self.vv, self.a = 0.92, 0.95, 0.96, 1.0
        self._values = {"fill": None, "stroke": None}
        self._drag_key = 0

    # estado mostrado
    def set_values(self, fill, stroke, target=None):
        if target:
            self.target = target
        self._values = {"fill": fill, "stroke": stroke}
        self.dots.set(fill, stroke, self.target)
        cur = self._values[self.target]
        c = _qc(cur)
        if c is not None:
            h, s, vv = colorsys.rgb_to_hsv(c.redF(), c.greenF(), c.blueF())
            if s > 0.001 and vv > 0.001:
                self.h = h
            self.s, self.vv, self.a = s, vv, c.alphaF()
            self.hex.setText(c.name().upper() + (f"{c.alpha():02X}" if c.alpha() < 255 else ""))
        else:
            self.hex.setText("")
        self.plane.set_hsv(self.h, self.s, self.vv)
        self.hue.set_value(self.h)
        self.alpha.set_value(self.a, QColor.fromHsvF(self.h % 1.0, self.s, self.vv))
        grad = VP.is_grad(cur)
        self.plane.setEnabled(not grad)
        self.hex.setToolTip("Es un patrón: cámbialo en Objeto › Patrón" if VP.is_pattern(cur) else
                            "Es un degradado: edítalo en el panel Degradado" if grad else
                            "Color en hexadecimal (#RRGGBB o #RRGGBBAA)")

    def _target(self, t):
        self.target = t
        self.set_values(self._values["fill"], self._values["stroke"], t)
        self.targetChanged.emit(t)

    def current_hex(self) -> str:
        c = QColor.fromHsvF(self.h % 1.0, self.s, self.vv)
        c.setAlphaF(self.a)
        return c.name().upper() + (f"{c.alpha():02X}" if c.alpha() < 255 else "")

    def _emit(self, value, merge):
        self.changed.emit(self.target, value, merge)

    def _merge(self, done):
        key = f"color-{self._drag_key}"
        if done:
            self._drag_key += 1
        return key

    def _sv(self, s, v, done):
        self.s, self.vv = s, v
        self.alpha.set_value(self.a, QColor.fromHsvF(self.h % 1.0, s, v))
        self._emit(self.current_hex(), self._merge(done))

    def _hue(self, h, done):
        self.h = h
        self.plane.set_hsv(h, self.s, self.vv)
        self.alpha.set_value(self.a, QColor.fromHsvF(h % 1.0, self.s, self.vv))
        self._emit(self.current_hex(), self._merge(done))

    def _alpha(self, a, done):
        self.a = a
        self._emit(self.current_hex(), self._merge(done))

    def _hex_typed(self):
        t = self.hex.text().strip()
        if not t:
            return
        if not t.startswith("#"):
            t = "#" + t
        try:
            VP.rgba(t)
        except (ValueError, IndexError):
            return
        if len(t) in (7, 9):
            self._emit(t.upper(), "")


THEME_FIXED = ("BASE_SWATCHES",)      # muestras para el dibujo: iguales de noche y de día
BASE_SWATCHES = (
    ["#000000", "#262626", "#4D4D4D", "#737373", "#999999", "#BFBFBF", "#E6E6E6", "#FFFFFF"] +
    ["#F50D8A", "#E0245E", "#FF3B30", "#FF6B00", "#FF9F0A", "#FFD60A", "#C5E200", "#34C759",
     "#00C2A8", "#00B7EB", "#0A84FF", "#3D5AFE", "#6C4DFF", "#A259FF", "#D063FF", "#8E5A3C"] +
    ["#FFD6E8", "#FFE1D1", "#FFF3C4", "#DFF5D8", "#D3F4F0", "#D6ECFF", "#E3DEFF", "#F2E0FF"]
)


class SwatchGrid(QWidget):
    picked = Signal(str)
    removeRequested = Signal(str)

    def __init__(self, cell=18, removable=False):
        super().__init__()
        self.colors: list[str] = []
        self.cell = cell
        self.removable = removable
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def set_colors(self, colors):
        self.colors = list(colors)
        self.updateGeometry()
        self.update()

    def _cols(self):
        return max(1, (self.width() + 3) // (self.cell + 3))

    def sizeHint(self):
        return QSize(240, self.heightForWidth(240))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        cols = max(1, (w + 3) // (self.cell + 3))
        rows = max(1, -(-len(self.colors) // cols))
        return rows * (self.cell + 3)

    def resizeEvent(self, e):
        self.setMinimumHeight(self.heightForWidth(self.width()))
        super().resizeEvent(e)

    def _rect(self, k):
        cols = self._cols()
        return QRectF((k % cols) * (self.cell + 3), (k // cols) * (self.cell + 3), self.cell, self.cell)

    def paintEvent(self, _e):
        p = QPainter(self)
        for k, c in enumerate(self.colors):
            r = self._rect(k)
            qc = _qc(c)
            if qc.alpha() < 255:
                p.fillRect(r, QColor("#ffffff"))
                p.fillRect(QRectF(r.left(), r.top(), r.width() / 2, r.height() / 2), QColor("#bbbbbb"))
                p.fillRect(QRectF(r.center().x(), r.center().y(), r.width() / 2, r.height() / 2),
                           QColor("#bbbbbb"))
            p.fillRect(r, qc)
            p.setPen(QPen(QColor(P["edge"]), 1))
            p.drawRect(r)
        p.end()

    def _hit(self, pos):
        for k in range(len(self.colors)):
            if self._rect(k).contains(pos):
                return k
        return None

    def mouseMoveEvent(self, e):
        k = self._hit(e.position())
        self.setToolTip(self.colors[k] + ("  · clic derecho: quitar" if self.removable else "")
                        if k is not None else "")

    def mousePressEvent(self, e):
        k = self._hit(e.position())
        if k is None:
            return
        if e.button() == Qt.RightButton and self.removable:
            self.removeRequested.emit(self.colors[k])
        elif e.button() == Qt.LeftButton:
            self.picked.emit(self.colors[k])


class SwatchPanel(QWidget):
    picked = Signal(str)
    patternPicked = Signal(str)
    addRequested = Signal()
    removeRequested = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("vecPage")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(4)
        head = QHBoxLayout()
        lab = QLabel("Muestras del documento")
        lab.setObjectName("vecField")
        head.addWidget(lab, 1)
        b_add = QToolButton()
        b_add.setObjectName("vecTool")
        b_add.setIcon(I.icon("plus", 14))
        b_add.setToolTip("Guardar el color actual como muestra del documento")
        b_add.clicked.connect(self.addRequested)
        head.addWidget(b_add)
        v.addLayout(head)
        self.saved = SwatchGrid(removable=True)
        self.saved.picked.connect(self.picked)
        self.saved.removeRequested.connect(self.removeRequested)
        v.addWidget(self.saved)
        self.lab_doc = QLabel("Usados en el documento")
        self.lab_doc.setObjectName("vecField")
        v.addWidget(self.lab_doc)
        self.used = SwatchGrid()
        self.used.picked.connect(self.picked)
        v.addWidget(self.used)
        self.lab_pat = QLabel("Patrones")
        self.lab_pat.setObjectName("vecField")
        v.addWidget(self.lab_pat)
        import vector_pattern_ui as VPTU
        self.pats = VPTU.PatternGrid()
        self.pats.picked.connect(self.patternPicked)
        v.addWidget(self.pats)
        lab = QLabel("Paleta")
        lab.setObjectName("vecField")
        v.addWidget(lab)
        self.base = SwatchGrid()
        self.base.set_colors(BASE_SWATCHES)
        self.base.picked.connect(self.picked)
        v.addWidget(self.base)
        v.addStretch(1)

    def set_doc(self, doc: dict):
        self.saved.set_colors(doc.get("swatches", []))
        used = [c for c in VM.doc_colors(doc)][:48]
        self.used.set_colors(used)
        self.lab_doc.setVisible(bool(used))
        self.used.setVisible(bool(used))
        has = self.pats.set_doc(doc)
        self.pats.setVisible(has)
        self.lab_pat.setVisible(has)


class HistoryPanel(QListWidget):
    """Pasos del historial: el de arriba es el documento al abrir; clic = volver a ese punto."""
    jump = Signal(int)  # cuántos pasos deshechos deben quedar hechos

    def __init__(self):
        super().__init__()
        self.setObjectName("vecList")
        self.itemClicked.connect(lambda it: self.jump.emit(int(it.data(Qt.UserRole))))
        self._key = None

    def refresh(self, history):
        key = (tuple(id(t) for t in history.undo_stack), tuple(id(t) for t in history.redo_stack))
        if key == self._key:
            return
        self._key = key
        self.blockSignals(True)
        self.clear()
        it = QListWidgetItem("Documento abierto")
        it.setData(Qt.UserRole, 0)
        self.addItem(it)
        for k, t in enumerate(history.undo_stack):
            it = QListWidgetItem(t.label)
            it.setData(Qt.UserRole, k + 1)
            self.addItem(it)
        n = len(history.undo_stack)
        for k, t in enumerate(reversed(history.redo_stack)):
            it = QListWidgetItem(t.label)
            it.setData(Qt.UserRole, n + k + 1)
            it.setForeground(QColor(P["faint"]))
            self.addItem(it)
        self.setCurrentRow(n)
        self.scrollToItem(self.item(n))
        self.blockSignals(False)


class NavigatorPanel(QWidget):
    """Miniatura del documento con el rectángulo de lo que se ve. Clic o arrastrar = mover la vista;
    regulador = zoom."""

    def __init__(self, canvas, render_doc):
        super().__init__()
        self.setObjectName("vecPage")
        self.canvas = canvas
        self.render_doc = render_doc  # (doc, QPainter, matriz) -> None
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        self.view = _NavView(self)
        v.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(0, 1000)
        self.zoom.valueChanged.connect(self._zoom)
        self.lab = QLabel("")
        self.lab.setObjectName("vecField")
        self.lab.setFixedWidth(44)
        row.addWidget(self.zoom, 1)
        row.addWidget(self.lab)
        v.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.view.rebuild)

    @staticmethod
    def _z_to_slider(z):
        import math
        return round((math.log(z / 0.02) / math.log(64 / 0.02)) * 1000)

    @staticmethod
    def _slider_to_z(v):
        return 0.02 * (64 / 0.02) ** (v / 1000)

    def doc_changed(self):
        if self.isVisible():
            self._timer.start()

    def view_changed(self):
        self.zoom.blockSignals(True)
        self.zoom.setValue(self._z_to_slider(self.canvas.zoom))
        self.zoom.blockSignals(False)
        self.lab.setText(f"{round(self.canvas.zoom * 100)} %")
        self.view.update()

    def _zoom(self, v):
        self.canvas.set_zoom(self._slider_to_z(v))

    def showEvent(self, e):
        super().showEvent(e)
        self.view.rebuild()
        self.view_changed()


class _NavView(QWidget):
    def __init__(self, nav: NavigatorPanel):
        super().__init__()
        self.nav = nav
        self.setMinimumHeight(130)
        self.setCursor(Qt.OpenHandCursor)
        self._pm = None
        self._map = None  # (escala, dx, dy, caja del mundo)

    def _world_box(self):
        doc = self.nav.canvas.doc
        if doc is None:
            return None
        import vector_geom as VG
        xs, ys = [], []
        for a in doc["artboards"]:
            xs += [a["x"], a["x"] + a["w"]]
            ys += [a["y"], a["y"] + a["h"]]
        for lay in VM.layers(doc):
            b = VG.world_bbox(doc, lay["id"])
            if b:
                xs += [b[0], b[2]]
                ys += [b[1], b[3]]
        if not xs:
            return None
        return min(xs), min(ys), max(xs), max(ys)

    def theme_changed(self):
        self.rebuild()

    def rebuild(self):
        box = self._world_box()
        if box is None or self.width() < 10 or self.height() < 10:
            self._pm = None
            self.update()
            return
        bw, bh = max(1e-6, box[2] - box[0]), max(1e-6, box[3] - box[1])
        s = min((self.width() - 8) / bw, (self.height() - 8) / bh)
        dx = (self.width() - bw * s) / 2 - box[0] * s
        dy = (self.height() - bh * s) / 2 - box[1] * s
        self._map = (s, dx, dy, box)
        pm = QPixmap(self.size())
        pm.fill(QColor(P["canvas"]))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        doc = self.nav.canvas.doc
        for a in doc["artboards"]:
            r = QRectF(a["x"] * s + dx, a["y"] * s + dy, a["w"] * s, a["h"] * s)
            bg = a.get("bg")
            p.fillRect(r, _qc(bg) if bg else QColor("#ffffff"))
        self.nav.render_doc(doc, p, [s, 0, 0, s, dx, dy])
        p.end()
        self._pm = pm
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.rebuild()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(P["canvas"]))
        if self._pm is not None:
            p.drawPixmap(0, 0, self._pm)
        if self._map is not None:
            s, dx, dy, _ = self._map
            c = self.nav.canvas
            corners = [c.to_world(x, y) for x, y in ((0, 0), (c.width(), 0), (c.width(), c.height()),
                                                     (0, c.height()))]  # con la vista girada, un rombo
            poly = QPolygonF([QPointF(x * s + dx, y * s + dy) for x, y in corners])
            p.setPen(QPen(QColor(ACTIVE), 1.5))
            fill = QColor(ACTIVE)
            fill.setAlpha(30)
            p.setBrush(fill)
            p.drawPolygon(poly)
        p.end()

    def _center_at(self, pos):
        if self._map is None:
            return
        s, dx, dy, _ = self._map
        wx, wy = (pos.x() - dx) / s, (pos.y() - dy) / s
        c = self.nav.canvas
        c.pan = [c.width() / 2 - wx * c.zoom, c.height() / 2 - wy * c.zoom]
        c._view_moved()
        self.update()

    def mousePressEvent(self, e):
        self.setCursor(Qt.ClosedHandCursor)
        self._center_at(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._center_at(e.position())

    def mouseReleaseEvent(self, _e):
        self.setCursor(Qt.OpenHandCursor)


class ExportPanel(QWidget):
    """Modo Exportar: elegir mesas, formatos y tamaños, y exportarlo todo de una vez a una carpeta."""
    exportRequested = Signal(dict)
    chooseFolder = Signal()

    SCALES = ((0.5, "0,5×"), (1.0, "1×"), (2.0, "2×"), (3.0, "3×"), (4.0, "4×"))

    def __init__(self):
        super().__init__()
        self.setObjectName("vecPage")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 10)
        v.setSpacing(6)
        lab = QLabel("Mesas")
        lab.setObjectName("vecField")
        v.addWidget(lab)
        self.boards = QListWidget()
        self.boards.setObjectName("vecList")
        self.boards.setMinimumHeight(90)
        v.addWidget(self.boards, 1)
        lab = QLabel("Formatos")
        lab.setObjectName("vecField")
        v.addWidget(lab)
        row = QHBoxLayout()
        self.f_png = QCheckBox("PNG")
        self.f_png.setChecked(True)
        self.f_svg = QCheckBox("SVG")
        row.addWidget(self.f_png)
        row.addWidget(self.f_svg)
        row.addStretch(1)
        v.addLayout(row)
        lab = QLabel("Tamaños (PNG)")
        lab.setObjectName("vecField")
        v.addWidget(lab)
        row = QHBoxLayout()
        self.scales = {}
        for s, name in self.SCALES:
            c = QCheckBox(name)
            c.setChecked(s == 1.0)
            self.scales[s] = c
            row.addWidget(c)
        row.addStretch(1)
        v.addLayout(row)
        self.transparent = QCheckBox("PNG con fondo transparente")
        self.outline = QCheckBox("SVG con los textos en contornos")
        v.addWidget(self.transparent)
        v.addWidget(self.outline)
        frow = QHBoxLayout()
        self.folder = QLineEdit()
        self.folder.setReadOnly(True)
        self.folder.setPlaceholderText("Carpeta de destino")
        b_f = QPushButton("…")
        b_f.setFixedWidth(30)
        b_f.setToolTip("Elegir la carpeta")
        b_f.clicked.connect(self.chooseFolder)
        frow.addWidget(self.folder, 1)
        frow.addWidget(b_f)
        v.addLayout(frow)
        self.b_go = QPushButton("Exportar")
        self.b_go.setObjectName("primary")
        self.b_go.clicked.connect(self._go)
        v.addWidget(self.b_go)
        self.summary = QLabel("")
        self.summary.setObjectName("vecField")
        self.summary.setWordWrap(True)
        v.addWidget(self.summary)
        for w in (self.f_png, self.f_svg, *self.scales.values()):
            w.toggled.connect(self._sync)
        self.boards.itemChanged.connect(self._sync)

    def set_doc(self, doc: dict):
        off = {self.boards.item(k).text() for k in range(self.boards.count()) if self.boards.item(k).checkState() != Qt.Checked}
        if doc.get("id") != getattr(self, "_doc_id", None):        # otro dibujo: todas sus mesas marcadas
            self._doc_id, off = doc.get("id"), set()
        self.boards.blockSignals(True)
        self.boards.clear()
        for k, a in enumerate(doc["artboards"]):
            it = QListWidgetItem(f"{a['name']}   {round(a['w'])} × {round(a['h'])}")
            it.setData(Qt.UserRole, k)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked if it.text() in off else Qt.Checked)
            self.boards.addItem(it)
        self.boards.blockSignals(False)
        self._sync()

    def options(self) -> dict:
        return {"boards": [self.boards.item(k).data(Qt.UserRole) for k in range(self.boards.count())
                           if self.boards.item(k).checkState() == Qt.Checked],
                "png": self.f_png.isChecked(), "svg": self.f_svg.isChecked(),
                "scales": [s for s, c in self.scales.items() if c.isChecked()],
                "transparent": self.transparent.isChecked(), "outline": self.outline.isChecked(),
                "folder": self.folder.text()}

    def count(self) -> int:
        o = self.options()
        return len(o["boards"]) * ((len(o["scales"]) if o["png"] else 0) + (1 if o["svg"] else 0))

    def _sync(self, *_):
        n = self.count()
        self.b_go.setEnabled(n > 0)
        self.b_go.setText(f"Exportar {n} archivo{'s' if n != 1 else ''}" if n else "Marca una mesa y un formato")

    def _go(self):
        if not self.folder.text():
            self.chooseFolder.emit()
            if not self.folder.text():
                return
        self.exportRequested.emit(self.options())


def export_names(doc: dict, opts: dict) -> list[tuple[str, int, str, float]]:
    """(nombre de archivo, mesa, formato, escala) de cada archivo de la exportación por lotes."""
    base = "".join(ch for ch in doc.get("name", "diseño") if ch not in '<>:"/\\|?*').strip() or "diseño"
    out = []
    many = len(doc["artboards"]) > 1
    for k in opts["boards"]:
        a = doc["artboards"][k]
        stem = base + (f" - {a['name']}" if many else "")
        stem = "".join(ch for ch in stem if ch not in '<>:"/\\|?*')
        if opts.get("png"):
            for s in opts["scales"]:
                tag = "" if s == 1.0 else f"@{('%g' % s).replace('.', ',')}x"
                out.append((f"{stem}{tag}.png", k, "png", s))
        if opts.get("svg"):
            out.append((f"{stem}.svg", k, "svg", 1.0))
    return out


# ------------------------------------------------------------------ herramientas agrupadas
class ToolGroupButton(QToolButton):
    """Botón de un grupo de herramientas: muestra la última elegida; mantener pulsado o clic derecho abre el
    menú con todas. Una marca en la esquina dice que hay más."""
    chosen = Signal(str)

    def __init__(self, tools: list[str], names: dict, icons: dict):
        super().__init__()
        self.tools = tools
        self.names = names
        self.icons = icons
        self.current = tools[0]
        self.setObjectName("vecTool")
        self.setCheckable(True)
        self.setIconSize(QSize(20, 20))
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoRaise(True)
        if len(tools) > 1:
            m = QMenu(self)
            for t in tools:
                name, key = names[t]
                a = m.addAction(I.icon(icons[t], 16), f"{name}\t{key}")
                a.triggered.connect(lambda _=False, t=t: self._pick(t))
            self.setMenu(m)
            self.setPopupMode(QToolButton.DelayedPopup)
            self.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        self.clicked.connect(lambda: self.chosen.emit(self.current))
        self.show_tool(self.current)

    def _pick(self, t):
        self.show_tool(t)
        self.chosen.emit(t)

    def show_tool(self, t):
        if t not in self.tools:
            return
        self.current = t
        self.setIcon(I.icon(self.icons[t], 20))
        name, key = self.names[t]
        more = "  · mantén pulsado para ver el grupo" if len(self.tools) > 1 else ""
        self.setToolTip(f"{name} ({key}){more}")

    def contextMenuEvent(self, e):
        if self.menu():
            self.menu().exec(e.globalPos())

    def paintEvent(self, e):
        super().paintEvent(e)
        if len(self.tools) > 1:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(P["muted"]))
            w, h = self.width(), self.height()
            p.drawPolygon([QPointF(w - 3, h - 8), QPointF(w - 3, h - 3), QPointF(w - 8, h - 3)])
            p.end()


# ------------------------------------------------------------------ barra de contexto
class ContextBar(QFrame):
    """Fila de grupos de controles; `show_groups` enseña los que tocan y pone el título y la pista."""

    def __init__(self):
        super().__init__()
        self.setObjectName("vecCtx")
        self.setFixedHeight(38)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(10, 3, 10, 3)
        self.lay.setSpacing(6)
        self.title = QLabel("")
        self.title.setObjectName("vecCtxTitle")
        self.lay.addWidget(self.title)
        self.groups: dict[str, QWidget] = {}
        self.hint = QLabel("")
        self.hint.setObjectName("vecHint")
        self.hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._end = QHBoxLayout()
        self._end.setSpacing(6)

    def add_group(self, key: str, widgets: list, labels: dict | None = None) -> QWidget:
        """widgets: lista de QWidget, o (texto, QWidget) para ponerle una etiqueta delante, o None = separador."""
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(5)
        h.addWidget(vsep())
        for w in widgets:
            if w is None:
                h.addWidget(vsep())
            elif isinstance(w, tuple):
                lab = QLabel(w[0])
                lab.setObjectName("vecField")
                h.addWidget(lab)
                h.addWidget(w[1])
            else:
                h.addWidget(w)
        self.lay.addWidget(box)
        self.groups[key] = box
        return box

    def finish(self):
        self.lay.addWidget(self.hint, 1)
        self.lay.addLayout(self._end)

    def show_groups(self, title: str, keys: set, hint: str = "") -> None:
        self.title.setText(title)
        for k, g in self.groups.items():
            g.setVisible(k in keys)
        self.hint.setText(hint)
        self.hint.setToolTip(hint)


# ------------------------------------------------------------------ modos (personas)
# ------------------------------------------------------------------ pinceles
@T.picture
def brush_sample(prm: dict, w: int = 220, h: int = 34, color: str = "", size: float | None = None) -> QPixmap:
    """Una «S» pintada con el pincel (miniatura de la lista)."""
    import vector_brush as VB
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color or T.TEXT))
    sz = size if size is not None else min(h * 0.45, max(2.0, float(prm.get("size", 6)) * 1.2))
    for poly in VB.outline(VB.sample_points(w, h), sz, prm):
        path = QPainterPath()
        path.moveTo(*poly[0])
        for x, y in poly[1:]:
            path.lineTo(x, y)
        path.closeSubpath()
        p.drawPath(path)
    p.end()
    return pm


class BrushPanel(QWidget):
    """Pinceles: lista con muestra de cada uno y los ajustes del activo (tamaño, estabilizador, opacidad,
    presión mínima, afilado, velocidad, plumilla). `changed(dict)` = el pincel completo (con `key`)."""
    changed = Signal(dict)

    SLIDERS = (("size", "Tamaño", 1, 400, 1.0, " px"), ("stab", "Estabilizador", 0, 10, 1.0, ""),
               ("opacity", "Opacidad", 5, 100, 0.01, " %"), ("min", "Grosor sin presión", 0, 100, 0.01, " %"),
               ("taper_s", "Afilar al empezar", 0, 50, 0.01, " %"), ("taper_e", "Afilar al acabar", 0, 50, 0.01, " %"),
               ("velocity", "Más fino deprisa", 0, 100, 0.01, " %"), ("angle", "Ángulo de la plumilla", 0, 180, 1.0, "°"),
               ("ratio", "Canto de la plumilla", 5, 100, 0.01, " %"))

    def __init__(self):
        super().__init__()
        import vector_brush as VB
        self.VB = VB
        self.brush = dict(VB.PRESETS[VB.DEFAULT], key=VB.DEFAULT, opacity=1.0)
        w, v = page()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(w)
        self.list = QListWidget()
        self.list.setObjectName("vecList")
        self.list.setIconSize(QSize(120, 26))
        self.list.setFixedHeight(len(VB.PRESETS) * 34 + 4)
        for key, pr in VB.PRESETS.items():
            pm = brush_sample(pr, 120, 26)
            ic = QIcon(pm)
            ic.addPixmap(pm, QIcon.Selected)  # sin el tinte azul de la selección
            it = QListWidgetItem(ic, pr["name"])
            it.setData(Qt.UserRole, key)
            it.setSizeHint(QSize(120, 34))
            self.list.addItem(it)
        self.list.currentItemChanged.connect(self._pick)
        v.addWidget(self.list)
        self.preview = QLabel()
        self.preview.setFixedHeight(40)
        self.preview.setAlignment(Qt.AlignCenter)
        v.addWidget(self.preview)
        self.sl = {}
        self.vals = {}
        for key, text, lo, hi, _k, suf in self.SLIDERS:
            row = QHBoxLayout()
            lab = QLabel(text)
            lab.setObjectName("vecField")
            val = QLabel()
            val.setObjectName("vecField")
            val.setFixedWidth(46)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            row.addWidget(lab, 1)
            row.addWidget(val)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.valueChanged.connect(lambda _v, k=key: self._slid(k))
            box = QWidget()
            bv = QVBoxLayout(box)
            bv.setContentsMargins(0, 0, 0, 0)
            bv.setSpacing(0)
            bv.addLayout(row)
            bv.addWidget(sl)
            v.addWidget(box)
            self.sl[key] = (sl, val, box)
        self.calli = QCheckBox("Plumilla de caligrafía (fina de canto)")
        self.calli.toggled.connect(self._calli)
        v.insertWidget(v.count() - 2, self.calli)
        v.addStretch(1)
        self._sync = False
        self.set_brush(self.brush, emit=False)

    def _key_of(self, key: str) -> float:
        for k, _t, _lo, _hi, f, _s in self.SLIDERS:
            if k == key:
                return f
        return 1.0

    def set_brush(self, b: dict, emit: bool = False) -> None:
        self.brush = dict(b)
        self._sync = True
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == b.get("key"):
                self.list.setCurrentRow(i)
        for key, (sl, val, _box) in self.sl.items():
            x = b.get(key)
            if key == "angle" and x is None:
                x = 40.0
            sl.setValue(int(round(float(x if x is not None else 0) / self._key_of(key))))
            self._label(key)
        calli = b.get("angle") is not None
        self.calli.setChecked(calli)
        for k in ("angle", "ratio"):
            self.sl[k][2].setVisible(calli)
        self._sync = False
        self._preview()
        if emit:
            self.changed.emit(dict(self.brush))

    def _label(self, key):
        sl, val, _ = self.sl[key]
        f = self._key_of(key)
        suf = [s for k, _t, _l, _h, _f, s in self.SLIDERS if k == key][0]
        x = sl.value() * f
        val.setText(f"{round(x * 100) if suf == ' %' else (round(x, 1) if f < 1 else int(x))}{suf}")

    def _pick(self, it, _prev=None):
        if it is None or self._sync:
            return
        key = it.data(Qt.UserRole)
        b = dict(self.VB.PRESETS[key], key=key, opacity=self.brush.get("opacity", 1.0))
        self.set_brush(b, emit=True)

    def _slid(self, key):
        self._label(key)
        if self._sync:
            return
        sl = self.sl[key][0]
        x = sl.value() * self._key_of(key)
        self.brush[key] = int(x) if key == "stab" else float(x)
        self._preview()
        self.changed.emit(dict(self.brush))

    def _calli(self, on):
        for k in ("angle", "ratio"):
            self.sl[k][2].setVisible(on)
        if self._sync:
            return
        if on:
            self.brush["angle"] = self.sl["angle"][0].value() * 1.0
            self.brush["ratio"] = max(0.05, self.sl["ratio"][0].value() * 0.01)
        else:
            self.brush["angle"], self.brush["ratio"] = None, 1.0
        self._preview()
        self.changed.emit(dict(self.brush))

    def _preview(self):
        self.preview.setPixmap(brush_sample(self.brush, 230, 40, size=min(30.0, max(1.5, self.brush["size"]))))


PERSONAS = {
    "vector": {"name": "Vector", "icon": "vec_persona", "tip": "Vector: dibujar y editar formas",
               "tools": None,  # todas
               "docks": [["color", "swatches", "stroke", "gradient", "brushes"],
                         ["layers", "transform", "effects", "symbols", "brand", "contours", "dxf", "history", "nav"]]},
    "brush": {"name": "Pincel", "icon": "brush_persona", "tip": "Pincel: dibujar a mano alzada",
              "tools": ["select", "brush", "paint", "pencil", "pen", "line", "erase", "width", "fill", "perspective",
                        "eyedropper", "hand", "zoom"],
              "docks": [["brushes", "paint_brushes", "color", "swatches"], ["layers", "stroke", "effects", "nav"]]},
    "export": {"name": "Exportar", "icon": "export_persona", "tip": "Exportar: mesas a PNG y SVG por lotes",
               "tools": ["select", "artboard", "hand", "zoom"],
               "docks": [["export"], ["layers", "nav"]], "own": ["export"]},
}


def load_ui_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_ui_state(path: str, data: dict) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError:
        pass


def persona_icon(key: str) -> QIcon:
    return I.icon(PERSONAS[key]["icon"], 18)

