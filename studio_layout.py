"""Studio con la distribución aprobada (maqueta «StudioMezcla» del lienzo «PhootFlow · Estilo común por módulos»).

Encima, la barra de contexto: REVELADO con los grupos Luz · Color · Efectos · Detalle · Máscaras · IA (el elegido en
dorado, el color de Studio) y, a la derecha, «Ver máscara · O», «Antes / después» y «Propagar a fotos de Events…».
En el centro, la foto grande con la paleta flotante de herramientas (mano, recortar, pincel de máscara, borrar de la
máscara y cuentagotas), el histograma flotante arriba a la derecha y, con el pincel, la píldora «Pincel · N px ·
presión = opacidad · Alt o botón del lápiz = restar». A la derecha, el panel del grupo elegido con reguladores de
barra (arrastrar = cambiar, doble clic a la izquierda = restablecer, doble clic en el valor = escribirlo). El grupo
Máscaras es el de la maqueta: seis botones para añadir, la máscara elegida con sus zonas (Suma / Resta / Interseca),
«Ajustes dentro de la máscara» y las demás máscaras plegadas.

No reescribe studio.py: coloca sus piezas (los mismos SliderRow, Section y métodos) donde dice la maqueta. Lo que la
maqueta no pone a la vista sigue en los menús (Foto y Ventana del Shell): valoración, marcas, copiar y pegar ajustes,
presets e historial, tira de fotos, versión ilustrada, retocar en Edits.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QByteArray, QEvent, QObject, QPointF, QRectF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFrame,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QMenu, QPushButton,
                               QRadioButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import fold_panel as FP
import masks as M
import settings_link as SLK
import studio as ST
import theme as T

GOLD = "#E8B04A"
THEME_FIXED = ("GOLD", "SWATCH")      # el oro de Studio y los colores de las máscaras: iguales de noche y de día
WHITE = T.either("#FFFFFF", "TEXT_STRONG")          # de día, blanco sobre blanco no se leía
GLASS = {a: T.either(f"rgba(13,16,24,{a})", "SURFACE") for a in (230, 235, 240)}      # lo que flota sobre la foto, con su transparencia
_BaseRow = ST.SliderRow  # el de siempre (Edits lo sigue usando tal cual)

GROUPS = [("light", "Luz"), ("color", "Color"), ("effects", "Efectos"), ("detail", "Detalle"),
          ("masks", "Máscaras"), ("ai", "IA")]
TITLES = dict(GROUPS, crop="Recorte y geometría")
# a qué grupo va cada sección de studio.py (por su título); lo que no esté aquí, al grupo de su antigua pestaña
SECTION_GROUP = {"Básico": "light", "Presencia": "light", "Curva tonal": "light",
                 "Perfil, LUT y B/N": "color", "Color selectivo": "color", "Mezcla de color (HSL)": "color",
                 "Gradación de color": "color",
                 "Efectos": "effects", "Flash, grano y película": "effects", "Desenfocar fondo y velocidad": "effects",
                 "Detalle": "detail",
                 "Mejorar con IA": "ai",
                 "Recorte": "crop", "Geometría": "crop"}
OLD_PAGE = ["light", "color", "detail", "masks", "crop"]   # pestañas de antes (para studio.py: pages.setCurrentIndex)
ADD_KINDS = [("person", "＋ Persona IA"), ("sky", "＋ Cielo"), ("linear", "＋ Lineal"), ("radial", "＋ Radial"),
             ("brush", "＋ Pincel"), ("color", "＋ Color")]
OPS = {"add": "Suma", "sub": "Resta", "inter": "Interseca"}
SWATCH = ["#E5484D", GOLD, "#4C8DF6", "#4CC38A", "#9B6BFF", "#2EC4D6", "#FF7A59"]

# iconos de la paleta, los de la maqueta
_TOOL_SVG = {
    "hand": '<path d="M8 13V5a1.5 1.5 0 0 1 3 0v6"/><path d="M11 10V4a1.5 1.5 0 0 1 3 0v6"/><path d="M14 10V6a1.5 '
            '1.5 0 0 1 3 0v8a7 7 0 0 1-7 7c-3 0-4.5-1.5-6-4l-2-3a1.5 1.5 0 0 1 2.5-1.6L8 15"/>',
    "crop": '<path d="M6 2v16h16"/><path d="M2 6h16v16"/>',
    "brush": '<path d="M18 3 9 12"/><path d="M9 12c-3 0-4 2-4 4s-1 3-2 3c2 2 8 2 8-3"/>',
    "erase": '<path d="m7 21-4-4L14 6l7 7-8 8z"/><path d="M7 21h14"/>',
    "dropper": '<path d="m14 4 6 6"/><path d="M17 7 6 18l-3 1 1-3L15 5"/>',
}
TOOLS = [("hand", "Mano: mover la foto ampliada"), ("crop", "Recortar y enderezar (R)"),
         ("brush", "Pincel de máscara (B): pinta la zona de la máscara elegida"),
         ("erase", "Borrar de la máscara (E): quita zona; también Alt o el botón del lápiz con el pincel"),
         ("dropper", "Cuentagotas (I): toma el color de la foto para una máscara de color")]

QSS = f"""
QFrame#stCtx {{ background: {T.SURFACE}; border: none; border-bottom: 1px solid {T.LINE}; }}
QLabel#stLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QFrame#stSeg {{ background: {T.BORDER}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QPushButton#stGroup {{ height: 34px; min-height: 34px; padding: 0 16px; border: none; border-radius: 7px;
    font-size: 13px; font-weight: 600; background: transparent; color: {T.ICON}; }}
QPushButton#stGroup:hover {{ color: {WHITE}; }}
QPushButton#stGroup:checked {{ background: {GOLD}; color: #05070E; }}
QPushButton#stChip {{ height: 30px; min-height: 30px; padding: 0 12px; border: 1px solid {T.EDGE}; border-radius: 8px;
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#stChip:hover {{ color: {WHITE}; border-color: #34405A; }}
QPushButton#stChip:checked {{ color: {WHITE}; border-color: {GOLD}; }}
QPushButton#stChip:disabled {{ color: {T.FAINT}; }}
QPushButton#stChipHot {{ height: 30px; min-height: 30px; padding: 0 12px; border: 1px solid {T.ACCENT}; border-radius: 8px;
    background: {T.SURFACE_2}; color: {WHITE}; font-size: 12px; }}
QPushButton#stChipHot:disabled {{ color: {T.FAINT}; border-color: {T.EDGE}; }}
QFrame#stPanel {{ background: {T.SURFACE}; border: none; border-left: 1px solid {T.LINE}; }}
QFrame#stPanel QScrollArea, QFrame#stPanel QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel#stPTitle {{ color: {T.TEXT_STRONG}; font-size: 15px; font-weight: 600; }}
QLabel#stPMeta {{ color: {T.MUTED}; font-size: 11.5px; }}
QFrame#stPanel QPushButton#section {{ background: transparent; border: none; color: {T.MUTED}; font-size: 10.5px;
    font-weight: 600; letter-spacing: 1px; text-align: left; padding: 10px 0 4px 0; }}
QFrame#stPanel QPushButton#section:hover {{ color: {T.TEXT}; }}
QPushButton#stAdd {{ height: 40px; min-height: 40px; border-radius: 9px; border: 1px solid {T.EDGE}; background: {T.SURFACE_2};
    color: {T.TEXT_SOFT}; font-size: 12px; padding: 0 4px; }}
QPushButton#stAdd:hover {{ color: {WHITE}; border-color: {GOLD}; }}
QLabel#stMHead {{ color: {WHITE}; font-size: 12.5px; font-weight: 600; }}
QLabel#stLink {{ color: {T.MUTED}; font-size: 11px; }}
QLabel#stLink:hover {{ color: {WHITE}; }}
QFrame#stZone {{ background: {T.SURFACE_2}; border: none; border-radius: 8px; }}
QFrame#stZone[sel="true"] {{ background: {T.SURFACE_3}; }}
QFrame#stZone QLabel {{ color: {T.TEXT_SOFT}; font-size: 12.5px; }}
QFrame#stZone[sel="true"] QLabel {{ color: {WHITE}; }}
QFrame#stZone[off="true"] QLabel {{ color: {T.FAINT}; }}
QPushButton#stOp {{ font-size: 11px; padding: 2px 7px; border-radius: 4px; border: 1px solid #34405A; color: {T.ICON};
    background: transparent; min-height: 0; }}
QPushButton#stOp:hover {{ color: {WHITE}; border-color: {GOLD}; }}
QFrame#stOther {{ background: transparent; border: none; }}
QFrame#stOther QLabel {{ color: {T.MUTED}; font-size: 12px; }}
QFrame#stOther:hover QLabel {{ color: {WHITE}; }}
QFrame#stTools {{ background: {GLASS[235]}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QPushButton#stTool {{ width: 48px; height: 48px; min-height: 48px; border: none; border-radius: 10px;
    background: transparent; padding: 0; }}
QPushButton#stTool:hover {{ background: {T.SURFACE_3}; }}
QPushButton#stTool:checked {{ background: {T.SURFACE_4}; }}
QFrame#stHisto {{ background: {GLASS[230]}; border: 1px solid {T.EDGE}; border-radius: 10px; }}
QFrame#stPill {{ background: {GLASS[240]}; border: 1px solid {GOLD}; border-radius: 18px; }}
QLabel#stPillMain {{ color: {WHITE}; font-size: 13px; font-weight: 600; }}
QLabel#stPillSub {{ color: {T.MUTED}; font-size: 13px; }}
QLabel#stToast {{ background: {GLASS[240]}; border: 1px solid {T.EDGE}; border-radius: 10px; color: {T.TEXT};
    font-size: 12px; padding: 8px 14px; }}
QProgressBar#stProg {{ background: transparent; border: none; max-height: 3px; }}
QProgressBar#stProg::chunk {{ background: {GOLD}; }}
"""


@T.picture
def _tool_icon(name: str, color: str) -> QIcon:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{_TOOL_SVG[name]}</svg>')
    pm = QPixmap(40, 40)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    ic = QIcon()
    ic.addPixmap(pm)
    return ic


@T.picture
def _tool_icons(name: str) -> QIcon:
    ic = _tool_icon(name, T.ICON)
    on = _tool_icon(name, "#FFFFFF")
    ic.addPixmap(on.pixmap(40, 40), QIcon.Normal, QIcon.On)
    ic.addPixmap(on.pixmap(40, 40), QIcon.Active, QIcon.Off)
    return ic


# ------------------------------------------------------------------ regulador de barra

class BarSlider(_BaseRow):
    """El regulador de la maqueta: una barra de 44 px con el nombre a la izquierda y el valor a la derecha; la parte
    rellena es el valor. Arrastrar en cualquier punto lo cambia (Mayús = fino), doble clic a la izquierda lo
    restablece y doble clic sobre el valor deja escribirlo. Misma interfaz que studio.SliderRow."""

    H = 44
    ACCENT = GOLD   # el color del módulo (Edits lo cambia por su azul)

    def __init__(self, key, label, lo, hi, step, neutral):
        super().__init__(key, label, lo, hi, step, neutral)
        self.lab.hide()
        self.sl.hide()
        self.val.hide()
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.setFixedHeight(self.H)
        self.setMinimumWidth(120)
        self.setCursor(Qt.SizeHorCursor)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setToolTip(f"{label}: arrastra para cambiar (Mayús = fino) · doble clic: restablecer · "
                        "doble clic en el valor: escribirlo")
        self._hot = False
        self._press = None
        self._dragging = False
        self.val.editingFinished.connect(self.val.hide)

    def _show(self, v):
        super()._show(v)
        self.update()

    def text_value(self) -> str:
        v = self.value()
        s = f"{abs(v):.{self.dec}f}".replace(".", ",")
        if self.lo < 0 and round(v, self.dec) != 0:
            s = ("+" if v > 0 else "−") + s
        return s

    def _frac(self) -> float:
        return max(0.0, min(1.0, (self.value() - self.lo) / ((self.hi - self.lo) or 1)))

    mc = ""             # en el marco nuevo, el color del módulo: raya fina con su tirador (`shell_frame_tasks`)
    on_drag = None      # on_drag(regulador, moviéndose): en el marco nuevo se queda solo el que se mueve

    def _paint_thin(self) -> None:
        import theme as T
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        big = self.height() > self.H                      # con el dedo: 66 de alto, raya y tirador el doble
        w, y, line, knob = self.width(), 46.0 if big else 34.5, 10 if big else 4, 16.0 if big else 8.0
        p.setFont(T.ui_font(T.UI_TEXT, 16 if big else 14, 500))
        p.setPen(QColor(T.TEXT_STRONG))
        val = "" if self.val.isVisible() else self.text_value()
        vw = p.fontMetrics().horizontalAdvance(val)
        p.drawText(QRectF(0, 3, w - vw - 8, 20), Qt.AlignVCenter | Qt.AlignLeft,
                   p.fontMetrics().elidedText(self.lab.text(), Qt.ElideRight, w - vw - 8))
        p.drawText(QRectF(0, 3, w, 20), Qt.AlignVCenter | Qt.AlignRight, val)
        x0, x1, d = knob, w - knob, knob - line / 2
        span = (self.hi - self.lo) or 1
        at = [x0 + (x1 - x0) * max(0.0, min(1.0, (v - self.lo) / span)) for v in (self.value(), self.lo if self.lo >= 0 else self.neutral)]      # de 0 a 100, desde la izquierda; los de ±, desde el centro
        p.setPen(QPen(QColor(T.EDGE_HOVER), line, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(x0 - d, y), QPointF(x1 + d, y))
        if abs(at[0] - at[1]) > 0.5:
            p.setPen(QPen(QColor(self.mc), line, Qt.SolidLine, Qt.FlatCap))
            if self.lo >= 0:                              # llena desde el borde
                p.setPen(QPen(QColor(self.mc), line, Qt.SolidLine, Qt.RoundCap))
                at[1] = x0 - d
            p.drawLine(QPointF(at[1], y), QPointF(at[0], y))
        if self.hasFocus():
            p.setPen(QPen(QColor(self.mc), 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(at[0], y), knob + 1, knob + 1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.TEXT_STRONG if not self._hot else WHITE))
        p.drawEllipse(QPointF(at[0], y), knob, knob)
        p.end()

    def paintEvent(self, e):
        if self.mc:
            return self._paint_thin()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, QColor(T.SURFACE_2))
        p.save()
        p.setClipPath(path)
        w = r.width() * self._frac()
        hot = self._hot or self._dragging
        fill = QColor(self.ACCENT)
        fill.setAlpha(82)
        p.fillRect(QRectF(r.x(), r.y(), w, r.height()), fill if hot else QColor(90, 98, 120, 71))
        p.fillRect(QRectF(r.x() + w - 2, r.y(), 2, r.height()), QColor(self.ACCENT if hot else "#5A6278"))
        p.restore()
        p.setPen(QPen(QColor(T.EDGE), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 10, 10)
        f = p.font()
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(T.TEXT))
        p.drawText(r.adjusted(14, 0, -14, 0), Qt.AlignVCenter | Qt.AlignLeft, self.lab.text())
        if not self.val.isVisible():
            f.setWeight(f.Weight.DemiBold)
            p.setFont(f)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(r.adjusted(14, 0, -14, 0), Qt.AlignVCenter | Qt.AlignRight, self.text_value())

    def enterEvent(self, e):
        self._hot = True
        self.update()

    def leaveEvent(self, e):
        self._hot = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = (e.position().x(), self.value())
            self._dragging = False
        e.accept()

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        dx = e.position().x() - self._press[0]
        if not self._dragging and abs(dx) < 3:
            return
        if not self._dragging and self.on_drag is not None:
            self.on_drag(self, True)
        self._dragging = True
        k = 0.15 if e.modifiers() & Qt.ShiftModifier else 1.0
        nv = self._press[1] + dx / max(1.0, self.width()) * (self.hi - self.lo) * k
        nv = min(self.hi, max(self.lo, round(nv / self.step) * self.step))
        if abs(nv - self.value()) < 1e-9:
            return
        self._mute = True
        self.sl.setValue(int(round(nv * self.k)))
        self._mute = False
        self._show(self.value())
        self.changed.emit(self.key, self.value(), False)

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self.changed.emit(self.key, self.value(), True)
            if self.on_drag is not None:
                self.on_drag(self, False)
        self._press = None
        self._dragging = False
        self.update()

    def mouseDoubleClickEvent(self, e):
        self._press = None
        if e.position().x() > self.width() * 0.62:
            self.val.setGeometry(self.width() - 96, 7, 82, self.H - 14)
            self.val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.val.setStyleSheet(f"QLineEdit {{ background: {T.SURFACE}; border: 1px solid {self.ACCENT}; border-radius: 6px;"
                                   f" color: {WHITE}; padding: 0 8px; font-size: 13px; }}")
            self.val.setText(f"{self.value():.{self.dec}f}".replace(".", ","))
            self.val.show()
            self.val.setFocus()
            self.val.selectAll()
            self.update()
        else:
            self.set_value(self.neutral, emit=True)

    def keyPressEvent(self, e):
        d = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(e.key())
        if d is None:
            return super().keyPressEvent(e)
        nv = min(self.hi, max(self.lo, self.value() + d * self.step * (10 if e.modifiers() & Qt.ShiftModifier else 1)))
        self.set_value(nv, emit=True)

    def wheelEvent(self, e):
        e.ignore()   # la rueda desplaza el panel


def make_view(cfg_dir: str, events_lookup=None):
    """StudioView con los reguladores de barra."""
    steps = make_steps(cfg_dir, events_lookup)
    while True:
        try:
            next(steps)
        except StopIteration as e:
            return e.value


def make_steps(cfg_dir: str, events_lookup=None):
    """`make_view` paso a paso; devuelve la vista. Los reguladores de barra, solo mientras corre cada paso: Edits sigue con los suyos."""
    v = ST.StudioView(cfg_dir, events_lookup, staged=True)
    steps, more = v.build_steps(), True
    while more:
        old, ST.SliderRow = ST.SliderRow, BarSlider
        try:
            next(steps)
        except StopIteration:
            more = False
        finally:
            ST.SliderRow = old
        if more:
            yield
    return v


# ------------------------------------------------------------------ piezas flotantes sobre la foto

class HistoCard(QFrame):
    """Histograma flotante de la maqueta: 48 barras de luminosidad."""

    def __init__(self, view, parent):
        super().__init__(parent)
        self.setObjectName("stHisto")
        self.setFixedSize(220, 82)
        self.view = view
        self.bars = None

    def feed(self):
        h = getattr(self.view.hist, "h", None)
        if not h:
            self.bars = None
        else:
            import numpy as np
            lum = 0.3 * h[0] + 0.59 * h[1] + 0.11 * h[2]
            x = np.interp(np.linspace(0, len(lum) - 1, 48), np.arange(len(lum)), lum)
            self.bars = [float(v) for v in x / max(1e-6, float(x.max()))]
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.bars:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x0, y1, w, hh = 14, self.height() - 14, self.width() - 28, self.height() - 28
        bw = w / len(self.bars)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(90, 98, 120, 230))
        for i, v in enumerate(self.bars):
            h = max(1.5, v * hh)
            p.drawRoundedRect(QRectF(x0 + i * bw, y1 - h, max(1.0, bw - 1), h), 1, 1)


class _CanvasFilter(QObject):
    """Coloca lo flotante al cambiar de tamaño, sigue el ratón para el círculo del pincel y lee la tableta."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def eventFilter(self, obj, ev):
        t = ev.type()
        v = self.view
        if t == QEvent.Resize:
            place(v)
        elif t == QEvent.MouseMove:
            v.st_mouse = ev.position()
            if v.st_tool in ("brush", "erase"):
                obj.update()
        elif t == QEvent.Leave:
            v.st_mouse = None
            obj.update()
        elif t in (QEvent.TabletPress, QEvent.TabletMove, QEvent.TabletRelease):
            v.st_pressure = float(ev.pressure()) if t != QEvent.TabletRelease else 1.0
            v.st_barrel = bool(ev.buttons() & (Qt.MiddleButton | Qt.RightButton))
            ev.ignore()   # que Qt siga con los eventos de ratón de siempre
            return False
        elif t in (QEvent.MouseButtonPress,) and ev.button() == Qt.LeftButton:
            if getattr(v, "st_fold", None) is not None:
                v.st_fold.touch()      # tocar la foto pliega el panel de la izquierda si no está fijado
            if not ev.pointingDevice() or ev.pointingDevice().type().name not in ("Stylus", "Airbrush"):
                v.st_pressure, v.st_barrel = 1.0, False
        return False


def place(view):
    if getattr(view, "mc", None) is not None:      # el marco nuevo lo coloca entre sus mandos
        return view.mc.float_canvas()
    c = view.canvas
    view.st_tools.move(18, 18)
    view.st_histo.move(c.width() - view.st_histo.width() - 18, 18)
    view.st_pill.adjustSize()
    view.st_pill.move((c.width() - view.st_pill.width()) // 2, c.height() - view.st_pill.height() - 24)
    view.st_toast.adjustSize()
    view.st_toast.move((c.width() - view.st_toast.width()) // 2, 18)
    view.st_prog.setGeometry(0, 0, c.width(), 3)


# ------------------------------------------------------------------ panel de máscaras

class _Click(QFrame):
    def __init__(self, name, on_click, on_menu=None, on_double=None):
        super().__init__()
        self.setObjectName(name)
        self.setCursor(Qt.PointingHandCursor)
        self._click, self._menu, self._double = on_click, on_menu, on_double

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton and self._menu:
            self._menu(e.globalPosition().toPoint())
        elif e.button() == Qt.LeftButton and self._click:
            self._click()

    def mouseDoubleClickEvent(self, e):
        if self._double:
            self._double()


class _Link(QLabel):
    def __init__(self, text, fn, tip=""):
        super().__init__(text)
        self.setObjectName("stLink")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tip)
        self._fn = fn

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._fn()


class MaskPanel(QWidget):
    """El grupo Máscaras de la maqueta."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (kind, text) in enumerate(ADD_KINDS):
            b = QPushButton(text)
            b.setObjectName("stAdd")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip("Máscara nueva. Con Mayús: la suma a la máscara elegida; con Alt: la resta.")
            b.clicked.connect(lambda _=False, k=kind: self._add(k))
            grid.addWidget(b, i // 3, i % 3)
        v.addLayout(grid)
        more = QHBoxLayout()
        more.addWidget(_Link("Más tipos: cara, piel, pelo, ropa, fondo, luz, punto…  ▾", self._more_types,
                             "Todos los tipos de máscara (los de IA se descargan la primera vez)"))
        more.addStretch(1)
        v.addLayout(more)
        self.cur_box = QWidget()
        cv = QVBoxLayout(self.cur_box)
        cv.setContentsMargins(0, 4, 0, 0)
        cv.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(6)
        self.m_head = QLabel("")
        self.m_head.setObjectName("stMHead")
        self.m_head.setToolTip("Doble clic: cambiar el nombre")
        self.m_head.mouseDoubleClickEvent = lambda e: self._rename()
        head.addWidget(self.m_head, 1)
        head.addWidget(_Link("Invertir", lambda: view._invert_mask(), "Invertir la máscara entera"))
        dot = QLabel("·")
        dot.setObjectName("stLink")
        head.addWidget(dot)
        head.addWidget(_Link("Duplicar", lambda: view._duplicate_mask(), "Duplicar la máscara con sus ajustes"))
        head.addWidget(_Link("  ⋯", lambda: self._mask_menu(self.m_head.mapToGlobal(self.m_head.rect().bottomRight())),
                             "Más: activar o desactivar, ver, sumar o restar zonas, borrar"))
        cv.addLayout(head)
        self.zones = QVBoxLayout()
        self.zones.setSpacing(6)
        cv.addLayout(self.zones)
        lbl = QLabel("AJUSTES DENTRO DE LA MÁSCARA")
        lbl.setObjectName("stLbl")
        cv.addSpacing(4)
        cv.addWidget(lbl)
        view.mask_hint.setParent(None)
        view.mask_hint.setStyleSheet(f"color: {T.MUTED}; font-size: 11.5px;")
        cv.addWidget(view.mask_hint)
        view.mask_box.setParent(None)
        cv.addWidget(view.mask_box)
        v.addWidget(self.cur_box)
        self.others = QVBoxLayout()
        self.others.setSpacing(6)
        v.addLayout(self.others)
        self.empty = QLabel("Añade una máscara para ajustar solo una zona: la persona, el cielo, un degradado…\n"
                            "Con el pincel (B) también se crea una al pintar.")
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"color: {T.MUTED}; font-size: 12px;")
        v.addWidget(self.empty)
        v.addStretch(1)

    # acciones
    def _add(self, kind):
        v = self.view
        mods = QApplication.keyboardModifiers()
        if v._mask() is not None and mods & (Qt.ShiftModifier | Qt.AltModifier):
            v.add_part(kind, "sub" if mods & Qt.AltModifier else "add")
        else:
            v.add_mask(kind)

    def _more_types(self):
        menu = self.view._type_menu(self, self.view.add_mask)
        menu.exec(self.mapToGlobal(self.rect().topLeft()) + self.cur_box.pos())

    def _rename(self):
        m = self.view._mask()
        if m is None:
            return
        name, ok = QInputDialog.getText(self, "Nombre de la máscara", "Nombre:", text=m["name"])
        if ok and name.strip():
            self.view._push_history("Nombre de la máscara")
            m["name"] = name.strip()
            self.view._mask_changed()

    def _mask_menu(self, pos):
        v = self.view
        m = v._mask()
        if m is None:
            return
        menu = QMenu(self)
        a = menu.addAction("Activa  (H)", lambda: (v.b_mon.toggle(), v._toggle_mask_on()))
        a.setCheckable(True)
        a.setChecked(m.get("enabled", True))
        a = menu.addAction("Ver la máscara  (O)", v.b_mshow.toggle)
        a.setCheckable(True)
        a.setChecked(v.b_mshow.isChecked())
        menu.addSeparator()
        for mode, title in (("add", "Sumar una zona"), ("sub", "Restar una zona"), ("inter", "Intersecar con…")):
            menu.addMenu(v._type_menu(menu, lambda k, mode=mode: v.add_part(k, mode))).setText(title)
        menu.addSeparator()
        menu.addAction("Cambiar el nombre…", self._rename)
        menu.addAction("Invertir", v._invert_mask)
        menu.addAction("Duplicar", v._duplicate_mask)
        menu.addAction("Borrar la máscara", v._delete_mask)
        menu.exec(pos)

    def _zone_menu(self, j, pos):
        v = self.view
        v.comp_list.setCurrentRow(j)
        m = v._mask()
        menu = QMenu(self)
        if j > 0:
            c = m["parts"][j - 1]
            a = menu.addAction("Activa", lambda: self._toggle_zone(j))
            a.setCheckable(True)
            a.setChecked(c.get("enabled", True))
        menu.addAction("Invertir esta zona", v._invert_comp)
        menu.addAction("Duplicar esta zona", v._duplicate_comp)
        if j > 0:
            menu.addAction("Quitar esta zona", v._delete_comp)
        menu.exec(pos)

    def _toggle_zone(self, j):
        it = self.view.comp_list.item(j)
        if it is not None:
            it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def _op_menu(self, j, btn):
        v = self.view
        if j == 0:
            return
        v.comp_list.setCurrentRow(j)
        menu = QMenu(self)
        for mode, label in OPS.items():
            menu.addAction(f"{label}  ·  {M.COMBINE.get(mode, label)}",
                           lambda mode=mode: (v.c_mode.setCurrentIndex(max(0, v.c_mode.findData(mode))),
                                              v._comp_mode()))
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    # pintar
    def refresh(self):
        v = self.view
        ms = v._masks() if v.cur else []
        m = v._mask()
        for lay in (self.zones, self.others):
            while lay.count():
                w = lay.takeAt(0).widget()
                if w is not None:
                    w.hide()
                    w.deleteLater()
        self.cur_box.setVisible(m is not None)
        self.empty.setVisible(not ms)
        if m is not None:
            off = "" if m.get("enabled", True) else "  · desactivada"
            self.m_head.setText(f"Máscara {v.mask_i + 1} · {m['name']}{off}"
                                + ("  (invertida)" if m.get("invert_all") else ""))
            zones = [(m.get("name", m["type"]), "add", True, m.get("invert"))] + \
                    [(c.get("name", c["type"]), c.get("mode", "add"), c.get("enabled", True), c.get("invert"))
                     for c in m.get("parts") or []]
            for j, (name, mode, on, inv) in enumerate(zones):
                row = _Click("stZone", lambda j=j: v.comp_list.setCurrentRow(j),
                             lambda pos, j=j: self._zone_menu(j, pos))
                row.setProperty("sel", j == v.comp_i)
                row.setProperty("off", not on)
                row.setFixedHeight(40)
                h = QHBoxLayout(row)
                h.setContentsMargins(8, 0, 8, 0)
                h.setSpacing(10)
                sw = QLabel()
                sw.setFixedSize(24, 24)
                sw.setStyleSheet(f"background: {SWATCH[j % len(SWATCH)]}; border-radius: 6px;")
                h.addWidget(sw)
                h.addWidget(QLabel(name + ("  (invertida)" if inv else "")), 1)
                op = QPushButton(OPS.get(mode, "Suma"))
                op.setObjectName("stOp")
                op.setCursor(Qt.PointingHandCursor if j else Qt.ArrowCursor)
                op.setToolTip("Cómo se combina con las de encima" if j else "La zona principal de la máscara")
                op.clicked.connect(lambda _=False, j=j, b=op: self._op_menu(j, b))
                h.addWidget(op)
                self.zones.addWidget(row)
        for i, mm in enumerate(ms):
            if i == v.mask_i:
                continue
            row = _Click("stOther", lambda i=i: v.mask_list.setCurrentRow(i),
                         lambda pos, i=i: (v.mask_list.setCurrentRow(i), self._mask_menu(pos)))
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 2, 0, 2)
            h.addWidget(QLabel(f"Máscara {i + 1} · {mm['name']}"
                               + ("" if mm.get("enabled", True) else "  · desactivada")), 1)
            h.addWidget(QLabel("▸"))
            self.others.addWidget(row)


# ------------------------------------------------------------------ propagar a Events

class PropagateDialog(QDialog):
    """Qué llevar de esta foto y a qué fotos de la sesión de Events."""

    def __init__(self, parent, name, photos, src_path):
        import propagate as P
        super().__init__(parent)
        self.setWindowTitle(f"Propagar la edición de {name}")
        self.resize(480, 520)
        v = QVBoxLayout(self)
        t = QLabel("QUÉ LLEVAR")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.checks = {}
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(v.spacing())
        v.addLayout(self.grid)
        for gid, label, _, on in P.STUDIO_GROUPS:
            c = QCheckBox(label)
            c.setChecked(on)
            self.checks[gid] = c
        self.retone("")
        t = QLabel("A QUÉ FOTOS")
        t.setObjectName("cardTitle")
        v.addSpacing(6)
        v.addWidget(t)
        src = os.path.normcase(src_path)
        others = [p for p in photos if os.path.normcase(p.path) != src]
        i = next((k for k, p in enumerate(photos) if os.path.normcase(p.path) == src), -1)
        self.options = [("Todas las aprobadas", [p for p in others if p.keep]),
                        ("Las aprobadas siguientes a esta", [p for p in photos[i + 1:] if p.keep]),
                        ("Todas las de la sesión", others)]
        self.group = QButtonGroup(self)
        for k, (label, lst) in enumerate(self.options):
            r = QRadioButton(f"{label}  ({len(lst)})")
            self.group.addButton(r, k)
            v.addWidget(r)
        self.group.button(0).setChecked(True)
        note = QLabel("Lo que depende de la posición en la foto (máscaras dibujadas, recorte) solo se lleva si lo "
                      "marcas. Las máscaras de IA se recalculan en cada foto. Se exportarán con esta edición.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Propagar")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        import shell_inside_old as OLD
        OLD.wear(self)

    def retone(self, tone: str) -> None:
        """Con el marco nuevo, en dos columnas: con la letra de ahora, una sola no cabía en una pantalla baja."""
        rows = (len(self.checks) + 1) // 2 if tone else len(self.checks)
        for i, c in enumerate(self.checks.values()):
            self.grid.addWidget(c, i % rows, i // rows)
        self.resize(self.width(), 300 if tone else 520)                   # crece sola hasta lo que mide (`fit`)

    def groups(self):
        return {g for g, c in self.checks.items() if c.isChecked()}

    def targets(self):
        return self.options[self.group.checkedId()][1]


def propagate(view, shell=None):
    """«Propagar a fotos de Events…»: la edición de esta foto a otras de su sesión de Events."""
    import propagate as P
    import review
    from PySide6.QtWidgets import QMessageBox
    it = view.cur
    ph = view.events_lookup(it.path) if it else None
    ev = getattr(shell, "events", None)
    if ph is None or ev is None:
        return QMessageBox.information(view, "Studio", "Esta foto no es de la sesión abierta en Events.")
    folder = ev.src.text().strip()
    d = PropagateDialog(view, it.name, [p for p in ev.photos if p.thumb and not p.error], it.path)
    if d.exec() != QDialog.Accepted:
        return
    view._save_cur()
    patch = P.studio_patch(it.settings, d.groups())
    if not patch:
        return
    import sys
    app = sys.modules[type(ev).__module__]
    style = ev.settings().style
    overrides = review.pending_studio_paths(folder)
    prop = P.Propagator(folder, lambda p: app.studio_start(p, style), overrides)
    clip = {"id": "studio", "src": os.path.basename(it.path), "studio": patch, "layers": [], "desc": ""}
    n = prop.apply(clip, d.targets())
    for p in d.targets():
        p.keep, p.reviewed = True if p.keep else p.keep, True
    if hasattr(ev, "save_review"):
        ev.save_review(force=True)
    view.status.setText(f"Edición propagada a {n} foto(s) de Events. Se exportarán con ella.")


# ------------------------------------------------------------------ montaje

def install(view, shell=None) -> None:
    """Coloca Studio como la maqueta. `view` = StudioView (hecho con make_view), `shell` = el Shell."""
    for _ in install_steps(view, shell):
        pass


def install_steps(view, shell=None):
    """`install` paso a paso."""
    view.st_shell = shell
    view.st_tool = None
    view.st_mouse = None
    view.st_pressure = 1.0
    view.st_barrel = False
    view.setStyleSheet((view.styleSheet() or "") + QSS)
    s = QSettings("PhootFlow", "PhootFlow")

    # --- estructura: barra de contexto arriba; debajo, panel izquierdo (oculto) · centro · panel derecho
    h = view.layout()
    items = [h.takeAt(0) for _ in range(h.count())]
    left, midlay, dev = items[0].widget(), items[1].layout(), items[2].widget()
    midlay.setParent(None)
    mid = QWidget()
    mid.setLayout(midlay)
    col = QWidget()
    cv = QVBoxLayout(col)
    cv.setContentsMargins(0, 0, 0, 0)
    cv.setSpacing(0)
    h.addWidget(col)
    view.st_ctx = _build_ctx(view)
    cv.addWidget(view.st_ctx)
    body = QHBoxLayout()
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(0)
    body.addWidget(left)
    body.addWidget(mid, 1)
    view.st_panel = yield from _build_panel(view)
    view.st_panel.setProperty("assistantAvoid", True)   # la mascota se aparta a su izquierda
    body.addWidget(view.st_panel)
    yield
    cv.addLayout(body, 1)
    yield
    for k, sec in enumerate(view.findChildren(ST.Section)):   # ya todo cuelga de la vista
        _section_restyle(sec)
        if k % 6 == 5:
            yield
    dev.hide()
    view.st_left = left
    view.st_fold = FP.Fold("studio", "left", left, "Presets e historial", "left", default_open=False,
                           legacy_open="studio/left")
    if left.layout() is not None:
        left.layout().insertWidget(0, view.st_fold.title_bar())
    import references_hook as RH
    RH.attach(view, body, "studio")       # Referencias, a la derecha del panel y plegado
    FP.install_tab(view, [view.st_fold, view.refs_fold])
    film = view.film.parentWidget()
    view.st_strip = film
    film.setVisible(s.value("studio/strip", "0") == "1")
    toolbar = view.b_export.parentWidget()
    toolbar.hide()
    yield

    # --- lo flotante sobre la foto
    c = view.canvas
    view.st_tools = _build_tools(view, c)
    view.st_histo = HistoCard(view, c)
    view.st_pill = QFrame(c)
    view.st_pill.setObjectName("stPill")
    ph = QHBoxLayout(view.st_pill)
    ph.setContentsMargins(16, 10, 16, 10)
    ph.setSpacing(12)
    view.st_pill_main = QLabel("Pincel")
    view.st_pill_main.setObjectName("stPillMain")
    view.st_pill_sub = QLabel("presión = opacidad · Alt o botón del lápiz = restar")
    view.st_pill_sub.setObjectName("stPillSub")
    ph.addWidget(view.st_pill_main)
    ph.addWidget(view.st_pill_sub)
    view.st_pill.hide()
    view.st_toast = QLabel(c)
    view.st_toast.setObjectName("stToast")
    view.st_toast.hide()
    view.st_toast_timer = QTimer(view)
    view.st_toast_timer.setSingleShot(True)
    view.st_toast_timer.timeout.connect(view.st_toast.hide)
    view.pb.setParent(c)
    view.pb.setObjectName("stProg")
    view.pb.setTextVisible(False)
    view.pb.setFixedWidth(16777215)
    view.st_prog = view.pb
    view.pb.hide()
    view.st_filter = _CanvasFilter(view)
    c.installEventFilter(view.st_filter)
    yield
    _wire(view)
    place(view)
    select_group(view, s.value("studio/group", "light") or "light")
    refresh(view)
    view.st_ready = True         # ya se puede repartir en el marco nuevo (`studio_frame`)


def _build_ctx(view) -> QFrame:
    bar = QFrame()
    bar.setObjectName("stCtx")
    bar.setFixedHeight(46)
    hb = QHBoxLayout(bar)
    hb.setContentsMargins(14, 0, 14, 0)
    hb.setSpacing(8)
    lbl = QLabel("REVELADO")
    lbl.setObjectName("stLbl")
    hb.addWidget(lbl)
    seg = QFrame()
    seg.setObjectName("stSeg")
    sh = QHBoxLayout(seg)
    sh.setContentsMargins(3, 3, 3, 3)
    sh.setSpacing(2)
    grp = QButtonGroup(bar)
    grp.setExclusive(True)
    view.st_group_btn = {}
    for key, name in GROUPS:
        b = QPushButton(name)
        b.setObjectName("stGroup")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, k=key: select_group(view, k))
        grp.addButton(b)
        sh.addWidget(b)
        view.st_group_btn[key] = b
    hb.addWidget(seg)
    hb.addStretch(1)
    view.st_mask_chip = QPushButton("Ver máscara · O")
    view.st_mask_chip.setObjectName("stChip")
    view.st_mask_chip.setCheckable(True)
    view.st_mask_chip.setToolTip("Ver en color la zona que coge la máscara elegida (O)")
    view.st_mask_chip.clicked.connect(lambda on: view.b_mshow.setChecked(on))
    view.st_cmp_chip = QPushButton("Antes / después")
    view.st_cmp_chip.setObjectName("stChip")
    view.st_cmp_chip.setCheckable(True)
    view.st_cmp_chip.setToolTip("Antes / después con la ventanilla (Y cambia vertical, horizontal; \\ = la foto "
                                "sin editar entera)")
    view.st_cmp_chip.clicked.connect(lambda on: view.set_compare("v" if on else "off"))
    view.st_prop_chip = QPushButton("Propagar a fotos de Events…")
    view.st_prop_chip.setObjectName("stChipHot")
    view.st_prop_chip.setCursor(Qt.PointingHandCursor)
    view.st_prop_chip.setToolTip("Llevar la edición de esta foto a otras de su sesión de Events")
    view.st_prop_chip.clicked.connect(lambda: propagate(view, view.st_shell))
    for b in (view.st_mask_chip, view.st_cmp_chip, view.st_prop_chip):
        b.setCursor(Qt.PointingHandCursor)
        hb.addWidget(b)
    return bar


def _section_restyle(sec):
    sec.lay.setContentsMargins(0, 4, 0, 8)
    sec.lay.setSpacing(8)
    sec._label = lambda on, s=sec: s.head.setText(("▾  " if on else "▸  ") + s.title.upper())
    sec._label(sec.head.isChecked())


def _build_panel(view):
    """Paso a paso; devuelve el panel."""
    panel = QFrame()
    panel.setObjectName("stPanel")
    panel.setFixedWidth(340)
    v = QVBoxLayout(panel)
    v.setContentsMargins(16, 16, 8, 8)
    v.setSpacing(10)
    head = QHBoxLayout()
    head.setContentsMargins(0, 0, 8, 0)
    view.st_ptitle = QLabel("")
    view.st_ptitle.setObjectName("stPTitle")
    view.st_pmeta = QLabel("")
    view.st_pmeta.setObjectName("stPMeta")
    head.addWidget(view.st_ptitle)
    head.addStretch(1)
    head.addWidget(view.st_pmeta)
    v.addLayout(head)
    stack = QStackedWidget()
    view.st_stack = stack
    view.st_pages = {}
    bodies = {}
    for key in [g for g, _ in GROUPS] + ["crop"]:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setFrameShape(QFrame.NoFrame)
        b = QWidget()
        bl = QVBoxLayout(b)
        bl.setContentsMargins(0, 0, 8, 12)
        bl.setSpacing(6)
        sc.setWidget(b)
        stack.addWidget(sc)
        view.st_pages[key] = sc
        bodies[key] = bl
    # repartir las secciones de las pestañas antiguas
    old = view.pages
    for i in range(old.count()):
        body = old.widget(i).widget()
        lay = body.layout()
        ws = [lay.itemAt(k).widget() for k in range(lay.count()) if lay.itemAt(k).widget() is not None]
        for w in ws:
            title = getattr(w, "title", "")
            if title == "Máscaras":
                view.st_old_masks = w
                w.setParent(None)
                w.hide()
                continue
            g = SECTION_GROUP.get(title, OLD_PAGE[i] if i < len(OLD_PAGE) else "detail")
            w.setParent(None)
            bodies[g].addWidget(w)
            yield
    view.st_mask_panel = MaskPanel(view)
    bodies["masks"].addWidget(view.st_mask_panel)
    # IA: la versión ilustrada (antes en la barra de abajo)
    card = ST.Section("Versión ilustrada", open_=False)
    t = QLabel("Convierte el revelado de esta foto en una ilustración vectorial (SVG) con el motor de vectorizar "
               "de PhootFlow, sin tocar los ajustes.")
    t.setWordWrap(True)
    t.setStyleSheet(f"color: {T.MUTED}; font-size: 12px;")
    card.lay.addWidget(t)
    b = QPushButton("Convertir en vector…")
    b.setObjectName("stChip")
    b.clicked.connect(view.convert_to_vector)
    card.lay.addWidget(b)
    bodies["ai"].addWidget(card)
    for bl in bodies.values():
        bl.addStretch(1)
    old.setCurrentIndex = lambda i: select_group(view, OLD_PAGE[i] if 0 <= i < len(OLD_PAGE) else "light")
    v.addWidget(stack, 1)
    return panel


def _build_tools(view, canvas) -> QFrame:
    box = QFrame(canvas)
    box.setObjectName("stTools")
    v = QVBoxLayout(box)
    v.setContentsMargins(6, 6, 6, 6)
    v.setSpacing(4)
    view.st_tool_btn = {}
    for key, tip in TOOLS:
        b = QPushButton()
        b.setObjectName("stTool")
        b.setCheckable(True)
        b.setFixedSize(48, 48)
        b.setIcon(_tool_icons(key))
        b.setIconSize(QSize(20, 20))
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda on, k=key: set_tool(view, k if on else None))
        v.addWidget(b)
        view.st_tool_btn[key] = b
    box.adjustSize()
    return box


# ------------------------------------------------------------------ comportamiento

def select_group(view, key: str) -> None:
    if key not in view.st_pages:
        key = "light"
    if key != "crop" and view.crop_mode:
        view.b_crop.setChecked(False)
    view.st_group = key
    view.st_stack.setCurrentWidget(view.st_pages[key])
    b = view.st_group_btn.get(key)
    if b is not None:
        b.setChecked(True)
    elif key == "crop":
        for b in view.st_group_btn.values():   # ninguno marcado: el recorte va con su herramienta
            b.group().setExclusive(False)
            b.setChecked(False)
            b.group().setExclusive(True)
    if key != "crop":
        QSettings("PhootFlow", "PhootFlow").setValue("studio/group", key)
    refresh(view)
    if getattr(view, "mc", None) is not None:
        view.mc.shown(key)


def set_tool(view, tool) -> None:
    prev = view.st_tool
    view.st_tool = tool
    for k, b in view.st_tool_btn.items():
        b.setChecked(k == tool)
    if prev == "crop" and tool != "crop" and view.crop_mode:
        view.b_crop.setChecked(False)
    if tool == "crop":
        if not view.crop_mode:
            view.b_crop.setChecked(True)
    elif tool in ("brush", "erase"):
        select_group(view, "masks")
        c = view._comp()
        if c is not None and c.get("type") == "brush" and not view.mask_show:
            view.b_mshow.setChecked(True)
    elif tool == "dropper":
        view.status.setText("Cuentagotas: pincha en la foto el color para una máscara de color "
                            "(con el color selectivo encendido, el color que se queda).")
    view.canvas.setCursor(Qt.OpenHandCursor if tool == "hand" else Qt.CrossCursor if tool else Qt.ArrowCursor)
    _pill(view)
    view.canvas.update()


def _brush_size(view) -> float:
    c = view._comp()
    p = (c or {}).get("params", {}) if c and c.get("type") == "brush" else {}
    return float(p.get("_size", view.mrows["brush"].value() if "brush" in view.mrows else 6))


def _brush_px(view) -> int:
    r = view.canvas.img_rect
    return int(round(_brush_size(view) / 200.0 * max(r.width(), r.height()) * 2)) if r.width() > 0 else 0


def _pill(view) -> None:
    t = view.st_tool
    if t in ("brush", "erase"):
        view.st_pill_main.setText(f"{'Pincel' if t == 'brush' else 'Borrar'} · {_brush_px(view)} px")
        view.st_pill_sub.setText("presión = opacidad · Alt o botón del lápiz = restar" if t == "brush"
                                 else "presión = opacidad · quita zona de la máscara")
        view.st_pill.show()
        view.st_pill.raise_()
    else:
        view.st_pill.hide()
    place(view)


def _brush_resize(view, d: int) -> None:
    if "brush" not in view.mrows:
        return
    r = view.mrows["brush"]
    r.set_value(min(r.hi, max(r.lo, r.value() + d)), emit=True)
    _pill(view)
    view.canvas.update()


def _pick(view, x, y) -> None:
    """Cuentagotas: color de la foto que se ve → máscara de color (o el color selectivo, si está encendido)."""
    pm = view.canvas.pm
    if pm is None:
        return
    if view.cur and view.cur.settings.get("splash"):
        vc = view._view_crop
        if vc:
            x, y = vc[0] + x * (vc[2] - vc[0]), vc[1] + y * (vc[3] - vc[1])
        view._pick_color(x, y, bool(QApplication.keyboardModifiers() & Qt.ShiftModifier))
        return
    img = pm.toImage()
    col = QColor(img.pixel(int(min(img.width() - 1, x * img.width())), int(min(img.height() - 1, y * img.height()))))
    hue = col.hsvHue()
    if hue < 0:
        view.status.setText("Ese punto no tiene color (gris): elige uno con color.")
        return
    c = view._comp()
    if c is None or c.get("type") != "color":
        view.add_mask("color")
        c = view._comp()
    m = view._mask()
    view._push_history(f"{m['name']}: color")
    c.setdefault("params", {})["hue"] = hue
    view._mask_changed()
    view.status.setText(f"Máscara de color en el tono {hue}°. Ajusta «Amplitud» para abarcar más o menos.")


def _on_mouse(view, orig):
    def handler(ev, x, y, right):
        t = view.st_tool
        if t == "hand":
            return
        if t == "dropper":
            if ev == "press" and not right:
                _pick(view, x, y)
            return
        if t in ("brush", "erase"):
            erase = right or t == "erase" or view.st_barrel or bool(QApplication.keyboardModifiers() & Qt.AltModifier)
            if ev == "press":
                c, m = view._comp(), view._mask()
                if c is None or c.get("type") != "brush":
                    if m is None:
                        if erase:
                            view.status.setText("Elige una máscara para borrar de ella, o pinta primero con el "
                                                "pincel (B).")
                            return
                        view.add_mask("brush")
                    else:
                        view.add_part("brush", "sub" if erase else "add")
                        erase = False   # la zona nueva ya resta: se pinta en ella
                    view.b_mshow.setChecked(True)
                view._st_erase = erase
            erase = getattr(view, "_st_erase", erase)
            c = view._comp()
            strokes = (c or {}).get("params", {}).setdefault("strokes", []) if c else []
            n0 = len(strokes)
            orig(ev, x, y, erase)
            pr = max(0.05, min(1.0, view.st_pressure))
            if pr < 0.98:
                for st in strokes[n0:]:
                    if len(st) == 4:
                        st.append(round(pr, 3))
            if ev == "release":
                _pill(view)
            return
        orig(ev, x, y, right)
    return handler


def _overlay(view, orig):
    def paint(p, r):
        orig(p, r)
        if view.st_tool in ("brush", "erase") and view.st_mouse is not None:
            rad = _brush_size(view) / 200.0 * max(r.width(), r.height())
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(5, 7, 15, 150), 3))
            p.drawEllipse(view.st_mouse, rad, rad)
            p.setPen(QPen(QColor(T.TEXT_STRONG) if view.st_tool == "brush" else QColor(T.DANGER), 1.5))
            p.drawEllipse(view.st_mouse, rad, rad)
            p.restore()
    return paint


def _wire(view) -> None:
    c = view.canvas
    c.on_mouse = _on_mouse(view, view._canvas_mouse)
    c.overlay = _overlay(view, view._paint_gizmo)
    md = c.mask_drawing
    c.mask_drawing = lambda: view.st_tool in ("brush", "erase", "dropper") or md()
    wp = c._wants_pan
    c._wants_pan = lambda e: wp(e) or (view.st_tool == "hand" and e.button() == Qt.LeftButton)
    # el histograma flotante sigue al de studio.py
    hs = view.hist.set

    def hist_set(rgb):
        hs(rgb)
        view.st_histo.feed()
    view.hist.set = hist_set
    # mensajes como aviso flotante
    st = view.status.setText

    def status(text):
        st(text)
        if text:
            view.st_toast.setText(text)
            view.st_toast.setMaximumWidth(max(240, c.width() - 360))
            view.st_toast.setWordWrap(True)
            view.st_toast.show()
            view.st_toast.raise_()
            place(view)
            view.st_toast_timer.start(4500)
        else:
            view.st_toast.hide()
    view.status.setText = status
    # recorte: con su herramienta y su página
    view.b_crop.toggled.connect(lambda on: _crop_toggled(view, on))
    view.b_mshow.toggled.connect(lambda on: view.st_mask_chip.setChecked(on))
    sc = view.set_compare

    def set_compare(mode):
        sc(mode)
        view.st_cmp_chip.setChecked(mode != "off")
    view.set_compare = set_compare
    for name in ("_select_mask", "_refresh_comps", "select", "_mask_changed"):
        fn = getattr(view, name)

        def wrapped(*a, _fn=fn, **k):
            r = _fn(*a, **k)
            refresh(view)
            return r
        setattr(view, name, wrapped)
    # las listas antiguas llaman a sus métodos por la conexión hecha al construir: también refrescar
    view.comp_list.currentRowChanged.connect(lambda _i: refresh(view))
    view.mask_list.currentRowChanged.connect(lambda _i: refresh(view))
    view.film.currentRowChanged.connect(lambda _i: refresh(view))
    view.mrows["brush"].changed.connect(lambda *_: _pill(view)) if "brush" in view.mrows else None
    for k, fn in (("B", lambda: set_tool(view, None if view.st_tool == "brush" else "brush")),
                  ("E", lambda: set_tool(view, None if view.st_tool == "erase" else "erase")),
                  ("I", lambda: set_tool(view, None if view.st_tool == "dropper" else "dropper")),
                  ("[", lambda: _brush_resize(view, -1)), ("]", lambda: _brush_resize(view, 1)),
                  ("Left", lambda: _step(view, -1)), ("Right", lambda: _step(view, 1))):
        QShortcut(QKeySequence(k), view, fn)


def _step(view, d: int) -> None:
    f = view.film
    if f.count():
        f.setCurrentRow(max(0, min(f.count() - 1, f.currentRow() + d)))


def _crop_toggled(view, on: bool) -> None:
    for k, b in view.st_tool_btn.items():
        if k == "crop":
            b.setChecked(on)
    if on:
        view.st_tool = "crop"
        view.st_prev_group = view.st_group if view.st_group != "crop" else "light"
        select_group(view, "crop")
    else:
        if view.st_tool == "crop":
            view.st_tool = None
        if view.st_group == "crop":
            select_group(view, getattr(view, "st_prev_group", "light"))
    _pill(view)


def refresh(view) -> None:
    if not hasattr(view, "st_ptitle"):
        return
    g = getattr(view, "st_group", "light")
    view.st_ptitle.setText(TITLES.get(g, ""))
    it = view.cur
    if g == "masks":
        n = len(view._masks()) if it else 0
        view.st_pmeta.setText(f"{n} en esta foto" if n else "")
    else:
        view.st_pmeta.setText(it.name if it else "")
    view.st_mask_panel.refresh() if g == "masks" else None
    has_mask = view._mask() is not None
    view.st_mask_chip.setEnabled(has_mask)
    in_events = bool(it and view.events_lookup(it.path) is not None)
    view.st_prop_chip.setEnabled(in_events)
    view.st_prop_chip.setToolTip("Llevar la edición de esta foto a otras de su sesión de Events" if in_events else
                                 "Esta foto no es de la sesión abierta en Events")


# ------------------------------------------------------------------ menús del Shell (Foto y Ventana)

def fill_photo_menu(view, menu, shell=None) -> list:
    """Lo de Studio que la maqueta no pone a la vista. Devuelve las acciones añadidas."""
    acts = []

    def add(text, fn, checked=None, enabled=True):
        a = menu.addAction(text, fn)
        if checked is not None:
            a.setCheckable(True)
            a.setChecked(bool(checked))
        a.setEnabled(bool(enabled))
        acts.append(a)
        return a

    has = view.cur is not None
    rate = QMenu("Valoración", menu)
    for n in range(6):
        a = rate.addAction("Sin estrellas  (0)" if n == 0 else "★" * n + f"  ({n})", lambda n=n: view.set_rating(n))
        a.setCheckable(True)
        a.setChecked(has and view._rating() == n)
    rate.setEnabled(has)
    acts.append(menu.addMenu(rate))
    f = view._flag() if has else 0
    add("Elegida  (P)", lambda: view.set_flag(0 if view._flag() == 1 else 1), f == 1, has)
    add("Rechazada  (X)", lambda: view.set_flag(0 if view._flag() == -1 else -1), f == -1, has)
    acts.append(menu.addSeparator())
    add("Ajuste automático", view.auto, enabled=has)
    add("Restablecer la foto", view.reset, enabled=has)
    add("Copiar ajustes  (Ctrl+Mayús+C)", view.copy_settings, enabled=has)
    add("Pegar ajustes  (Ctrl+Mayús+V)", view.paste_settings, enabled=has and view.clip is not None)
    add("Sincronizar con las seleccionadas", view.sync_selected, enabled=has)
    acts.append(menu.addSeparator())
    add("Blanco y negro  (V)", lambda: view.set_bw_mode(not view.bw_cb.isChecked()), view.bw_cb.isChecked(), has)
    add("Color selectivo  (C)", lambda: view.set_splash(not view.splash_cb.isChecked()), view.splash_cb.isChecked(),
        has)
    add("Recortar y enderezar  (R)", lambda: view.b_crop.toggle(), view.crop_mode, has)
    add("Ventanilla antes / después  (Y)", view.next_split, enabled=has)
    add("Foto sin editar entera  (\\)", view.toggle_before, enabled=has)
    acts.append(menu.addSeparator())
    many = len(view.film.selectedItems()) > 1
    add(SLK.tr("Encuesta: las elegidas a la vez  (N)"), view.toggle_survey, enabled=many or view.survey.isVisible())
    add(SLK.tr("Combinar en HDR…"), lambda: view.merge_photos("hdr"), enabled=many)
    add(SLK.tr("Combinar en panorama…"), lambda: view.merge_photos("pano"), enabled=many)
    add(SLK.tr("Guardar una instantánea…"), view.take_snapshot, enabled=has)
    add(SLK.tr("Prueba de color"), lambda: view.b_proof.click(), bool(view._proof), has)
    add(SLK.tr("Prueba de color: perfil y espacio de trabajo…"), view._proof_menu, enabled=has)
    acts.append(menu.addSeparator())
    add("Propagar a fotos de Events…", lambda: propagate(view, shell), enabled=view.st_prop_chip.isEnabled())
    add("Versión ilustrada (vector)…", view.convert_to_vector, enabled=has)
    if shell is not None and hasattr(shell, "studio_to_edits"):
        add("Retocar en Edits", lambda: view.cur and shell.studio_to_edits(view.cur.path), enabled=has)
    add("Exportar…  (Ctrl+E)", view.export_dialog, enabled=has)
    return acts


def fill_window_menu(view, menu) -> list:
    acts = []
    a = menu.addAction("Presets, historial y navegador", lambda: _toggle_side(view, "left"))
    a.setCheckable(True)
    a.setChecked(view.st_fold.is_open())
    acts.append(a)
    a = menu.addAction("Tira de fotos", lambda: _toggle_side(view, "strip"))
    a.setCheckable(True)
    a.setChecked(view.mc.film_on if getattr(view, "mc", None) is not None else view.st_strip.isVisible())
    acts.append(a)
    return acts


def _toggle_side(view, which: str) -> None:
    if which == "left":
        view.st_fold.toggle()
        return
    if getattr(view, "mc", None) is not None:
        view.mc.press("photos")
        return
    w = view.st_left if which == "left" else view.st_strip
    w.setVisible(not w.isVisible())
    QSettings("PhootFlow", "PhootFlow").setValue(f"studio/{which}", "1" if w.isVisible() else "0")
