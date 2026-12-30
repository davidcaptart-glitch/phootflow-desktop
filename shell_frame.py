"""El marco nuevo del Shell: dirección C, «Tu trabajo a toda pantalla» (D-493). APAGADO de fábrica.

Un solo interruptor: QSettings `shell/marco_c` (`set_on`), o la variable de entorno `PHOOTFLOW_MARCO_C` (1 / 0), que
manda sobre él (pruebas y capturas). Apagado, nada de este archivo se crea y el programa es el de siempre. Se enciende y
se apaga con el programa abierto: solo cambia lo que rodea a la zona de trabajo; las vistas no se tocan.

Encendido, el carril, la fila de menús y las pestañas se esconden (siguen vivos: guardan el estado y hacen el trabajo) y
encima de la zona de trabajo salen estos grupos:

- arriba a la izquierda, la **P** (barra de módulos + menú: entorno, espacio, buscar, menús de siempre, cuenta) y el
  **nombre** del trabajo (lo abierto y «Seguir en»);
- arriba a la derecha, **Vista**, **modo** y **Exportar**;
- abajo a la izquierda, **deshacer**, **rehacer** e **Historial** (en los módulos que lo llevan);
- abajo a la derecha, **Atajos** y **Colaboración**, con el número de lo nuevo. Los últimos trabajos están en el nombre (`shell_name`).

Cada botón de aquí pulsa el de siempre: ningún estado se guarda dos veces. Lo que otros ponen en la fila de menús (agentes,
tableta, la cuenta) se muda aquí mientras está encendido y vuelve a su sitio al apagarlo; los avisos de las pestañas salen
en su propio grupo.

Los botones son `shell_buttons.FrameButton`: pequeños, en una línea y con su dibujo (D-497). Lo elegido, en el color del módulo (D-496,
`key`); el magenta queda en la P y en Exportar. La letra es la de `theme.ui_font` (D-498), solo aquí: cada módulo la toma al repartirse.

El Historial levanta el trabajo y Colaboración lo estrecha: nunca tapan lo que se edita. Atajos y Últimos trabajos salen encima y se van.

**Franja o flotando.** Una vista que ya reparte sus mandos para el marco nuevo lo dice con `marco_flota = True` y ocupa
toda la ventana, con los grupos encima. Las demás tienen sus propios botones pegados arriba, así que se les deja una
franja de 62 px arriba y otra abajo para los grupos: nunca se tapa un botón. Cada módulo la pierde cuando se reparte (STUDIO, el primero).

Tab esconde todo menos la P (en los módulos; al escribir, y donde el lienzo usa Tab, sigue siendo suyo). F6 y Mayús+F6
pasan de un grupo a otro, las flechas se mueven dentro y Esc cierra lo abierto.

Técnica, medida a 1920×1080 con cinco grupos: sobre un lienzo OpenGL no cuesta nada (Qt no repinta los grupos); sobre uno
normal que se repinte entero, unos 2,5 ms por cuadro. La sombra es una imagen pintada una vez en un widget aparte que no
recibe el ratón (`Shade`); `QGraphicsDropShadowEffect` sale más caro."""
from __future__ import annotations

import json
import os
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QBitmap, QColor, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QRegion, QShortcut
from PySide6.QtWidgets import (QApplication, QAbstractButton, QDialog, QFrame, QGraphicsEffect, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton,
                               QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

import brand_icons as BI
import icons as I
import shell_bars as SB
import shell_buttons as B
import shell_frame_back as FBK
import shell_frame_views as FV
import shell_rail as SR
import shell_rename as SRN
import theme as T
import ui
from settings_link import tr

KEY, ENV_VAR = "shell/marco_c", "PHOOTFLOW_MARCO_C"
ENV_KEY, PIN_KEY, SPACE_KEY = "shell/marco_entorno", "shell/marco_fijado", "shell/marco_espacio"

EDGE_GAP = 16                     # de los grupos al borde de la ventana
BAR_W, MENU_W, NAME_W = 90, 330, 850
RADIUS, CUT, SHADE = 14, 13, 26
ALPHA = 240                       # SURFACE al 94 %: no bajar, el contraste está calculado con esto
SPACE_BAR = {"jewelry": ("forms", "sculpt", "render", "edits"), "print3d": ("forms", "sculpt", "render"),
             "cinematics": ("forms", "sculpt", "render", "fashion", "video"), "engineering": ("forms", "render"), "broadcast": ("video",), "podcast": ("video",)}   # solo qué se ve en la barra: su ficha no
#                                   puede nombrar los módulos 3D (mandan en la licencia)
SOON = ("Video", "Music")         # entornos que aún no existen (D-479)
PIN_MIN = 1280                    # más estrecha, la barra fijada no reserva sitio (la ventana no podría encoger): sale con la P
NARROW = 1100                     # por debajo, Vista y el modo se quedan en su dibujo
HAND_KEY = "input_hand"            # con qué mano se lleva el lápiz («right» o «left»): los grupos de abajo se van al otro lado
SMALL = 1500                      # por debajo, los de abajo se quedan en su dibujo


def dims(mode: str) -> dict:
    """Medidas según se trabaje con ratón, lápiz (nada pulsable por debajo de `MIN_HIT`) o el dedo."""
    if mode == "touch":
        return {"group": 62, "btn": 50, "pad": 15, "main": 22, "band": 78, "font": 17, "row": 50, "pin": 38}
    return {"group": 46, "btn": max(34, SB.MIN_HIT.get(mode, 0)), "pad": 11, "main": 16, "band": 62, "font": 15,
            "row": max(34, SB.MIN_HIT.get(mode, 0)), "pin": 32 if mode == "pen" else 24}


def _rgba(hexa: str, a: float) -> str:
    c = QColor(hexa)
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


PICKED = f"border: 2px solid {T.ACCENT}; background: {_rgba(T.ACCENT, .16)}; color: {T.TEXT_STRONG};"


def qss(d: dict) -> str:
    f, text = d["font"], T.ui_css(T.UI_TEXT)
    return f"""
QLabel {{ color: {T.TEXT_STRONG}; font-size: {f}px; background: transparent; border: 0; {text} }}
QLabel#mcSec {{ padding-top: 3px; color: {T.TEXT_SOFT}; font-size: 13px; font-weight: 600; letter-spacing: .6px; }}
QLabel#mcSoft {{ color: {T.TEXT_SOFT}; font-size: 14px; }}
QFrame#mcLine {{ background: {T.EDGE}; border: 0; }}
QToolButton {{ border: 2px solid transparent; border-radius: 9px; background: transparent; color: {T.TEXT_STRONG};
    font-size: {f}px; font-weight: 500; min-height: 0; margin: 0; {text} }}
QToolButton:hover {{ background: {T.SURFACE_3}; }}
QToolButton:focus {{ border-color: {T.TEXT_STRONG}; }}
QToolButton:disabled {{ color: {T.MUTED}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QToolButton#mcBtn {{ min-height: {d['btn'] - 4}px; max-height: {d['btn'] - 4}px; padding: 0 {d['pad'] - 2}px; }}
QToolButton#mcBtn[on="true"] {{ {PICKED} }}
QToolButton#mcBtn[on="true"]:focus {{ border-color: {T.TEXT_STRONG}; }}
QToolButton[lit="true"], QToolButton[lit="true"]:hover {{ background: transparent; border-color: transparent; }}
QToolButton[lit="true"]:focus {{ border-color: {T.TEXT_STRONG}; }}
QToolButton#mcRow, QToolButton#mcOpen, QToolButton#mcCombo {{ min-height: {d['row'] - 4}px; text-align: left; padding: 0 9px; }}
QToolButton#mcRow[two="true"] {{ min-height: 50px; }}
QToolButton#mcCombo {{ background: {T.SURFACE_3}; min-height: 36px; font-weight: 600; }}
QToolButton#mcCard {{ border-color: {T.EDGE}; border-radius: 11px; background: {T.SURFACE_2}; min-height: 66px; }}
QToolButton#mcCard[lit="true"], QToolButton#mcCard[lit="true"]:hover {{ background: transparent; border-color: transparent; }}
QToolButton#mcCard[tall="true"] {{ min-height: 82px; }}
QToolButton#mcCard[low="true"] {{ min-height: 36px; }}
QToolButton#mcCard:hover {{ background: {T.SURFACE_3}; }}
QToolButton#mcChip {{ border: 1px solid {T.EDGE_HOVER}; background: {T.SURFACE_3}; padding: 0 11px;
    min-height: {d['row']}px; }}
QToolButton#mcChip:focus {{ border: 2px solid {T.TEXT_STRONG}; padding: 0 10px; min-height: {d['row'] - 2}px; }}
QToolButton#mcMod {{ font-size: 13px; min-width: 68px; max-width: 68px; min-height: 58px; max-height: 58px; padding: 0; }}
QToolButton#mcMod[dim="true"] {{ color: {T.MUTED}; }}
QToolButton#mcEnv {{ min-height: 54px; max-height: 54px; min-width: 80px; max-width: 80px; padding: 0; }}
QToolButton#mcPin {{ font-size: 13px; color: {T.TEXT_SOFT}; min-height: {d['pin']}px; padding: 0 6px; }}
QToolButton#mcPin:checked {{ color: {T.TEXT_STRONG}; font-weight: 600; }}
QPushButton#mcLink {{ {text} font-size: 14px; color: {T.TEXT_SOFT}; text-decoration: underline; min-height: 26px; padding: 0; border: 0; background: transparent;
    text-align: left; }}
QPushButton#mcLink:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#mcLink:focus {{ color: {T.TEXT_STRONG}; text-decoration: underline; }}
QToolButton#mcX {{ min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px; padding: 0; }}
QToolTip {{ font-size: 13px; }}
"""


# ---------------------------------------------------------------- interruptor
def _bool(v, default: bool = False) -> bool:
    return default if v is None or v == "" else str(v).lower() in ("true", "1", "yes", "si", "sí")


def wanted(settings) -> bool:
    """¿Encendido? La variable de entorno manda; sin ella, lo guardado; sin nada, apagado."""
    v = os.environ.get(ENV_VAR, "").strip()
    return _bool(v) if v else _bool(settings.value(KEY))


# ---------------------------------------------------------------- entornos (derechos.ENTORNOS_APP)
def environments() -> dict[str, dict]:
    import derechos as D
    import video_shell as VS
    return VS.environments(D.ENTORNOS_APP)


def home_of(module: str) -> str:
    """La casa de un módulo que está en varios entornos: el primero que lo trae (Edits y Flow, Photography; Vector, Graphic Design)."""
    return next((c for c, e in environments().items() if module in e["modulos"]), "")


def modules_of(code: str, order, space: str = "") -> list[str]:
    """Los módulos de un entorno, en su orden (sin entorno, los de `order`). `space` = el espacio elegido: los que usa
    (los que necesita y los que aprovecha, de su ficha), si los tiene."""
    w = _space(space) if space else None
    out = [m for m in dict.fromkeys(SPACE_BAR.get(space) or (*w.requires, *w.optional_envs)) if m in order] if w is not None else []
    e = environments().get(code)
    return out or ([m for m in e["modulos"] if m in order] if e else list(order))


def _space(ws: str):
    import workspaces.registry as R
    return R.get("ws:" + ws)


def space_name(ws: str) -> str:
    import shell_spaces as SS
    w = _space(ws)
    return SS.nice_name(w) if w is not None else ws


def space_badge(ws: str, size: int) -> QPixmap | None:
    import shell_spaces as SS
    w = _space(ws)
    return SS.badge(w, size) if w is not None else None


# ---------------------------------------------------------------- piezas
class Shade(QWidget):
    """La sombra de un grupo: una imagen que se pinta una vez, detrás de él, y que deja pasar el ratón."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self._pm = QPixmap()

    def paintEvent(self, _e):
        dpr = self.devicePixelRatioF()
        if self._pm.isNull() or self._pm.deviceIndependentSize().toSize() != self.size() or self._pm.devicePixelRatio() != dpr:
            pm = QPixmap(QSize(round(self.width() * dpr), round(self.height() * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            n = min(14, SHADE - 3)
            for i in range(n):                               # corta y sin borde: casi nada fuera, un 30 % pegada al grupo; 3 más abajo
                k = SHADE - n + i
                p.setBrush(QColor(0, 0, 0, round(1 + 9 * (i / n) ** 1.6)))
                p.drawRoundedRect(QRectF(self.rect()).adjusted(k, k + 3, -k, 3 - k), RADIUS + SHADE - k, RADIUS + SHADE - k)
            p.end()
            self._pm = pm
        p = QPainter(self)
        p.drawPixmap(0, 0, self._pm)
        p.end()


class Kept(QGraphicsEffect):
    """Mientras el lienzo se mueve seguido (arrastrar, desplazar, zoom), el grupo de encima sale de su última imagen y se rehace
    como mucho cada `EVERY`. Es traslúcido: sin esto, cada imagen del lienzo volvía a pintarlo botón a botón. El que se está
    usando (el ratón encima o el foco dentro) se pinta siempre al momento, y al parar se pone al día."""
    EVERY, NEAR, RUN = .1, .08, 3                        # segundos; `RUN` seguidos a menos de `NEAR` = se está moviendo
    turn = 0.0                                           # cuándo se rehizo el último, de todos

    def __init__(self, group):
        super().__init__(group)
        self.group = group
        self.pm = None
        self.last = self.made = 0.0
        self.run = 0
        self.late = QTimer(self, singleShot=True, interval=round(self.EVERY * 1000))
        self.late.timeout.connect(self._rest)

    def _rest(self) -> None:
        self.pm, self.run = None, 0
        self.group.update()

    def in_use(self) -> bool:
        w = QApplication.focusWidget()
        return self.group.underMouse() or (w is not None and self.group.isAncestorOf(w))

    def draw(self, p) -> None:
        now = time.monotonic()
        self.run = self.run + 1 if now - self.last < self.NEAR else 0
        self.last = now
        if self.run < self.RUN or self.in_use():
            self.pm = None
            self.drawSource(p)
            return
        old = now - self.made > self.EVERY and now - Kept.turn > .015       # de uno en uno, para que no se note
        if self.pm is None or old or self.size != self.group.size():
            Kept.turn = now
            self.at, self.made, self.size = QPoint(), now, self.group.size()
            self.pm = self.sourcePixmap(Qt.LogicalCoordinates, self.at, QGraphicsEffect.NoPad)
        p.drawPixmap(self.at, self.pm)
        self.late.start()


class Group(QFrame):
    """Un grupo flotante: `SURFACE` al 94 %, borde fino, esquinas de 14 (la de abajo a la derecha, cortada) y su sombra."""

    def __init__(self, parent, name: str = ""):
        super().__init__(parent)
        self.cut = CUT                                    # 18 en los paneles
        self.square = False                               # esquinas rectas: las tareas y su selector
        self.setAccessibleName(name)
        self.setGraphicsEffect(Kept(self))
        self.shade = Shade(parent)
        self.shade.hide()
        self.hide()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(T.SURFACE)
        c.setAlpha(ALPHA)
        p.setBrush(c)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.drawPath(B.cut_path(r, self.cut) if self.square else B.frame_path(r, RADIUS, self.cut))
        p.end()

    def _shade(self):
        self.shade.setGeometry(self.geometry().adjusted(-SHADE, -SHADE, SHADE, SHADE))
        self.shade.stackUnder(self)

    def moveEvent(self, _e):
        self._shade()

    def resizeEvent(self, _e):
        self._shade()

    def showEvent(self, _e):
        self._shade()
        self.shade.show()

    def hideEvent(self, _e):
        self.shade.hide()

    def raise_(self):
        super().raise_()
        self.shade.stackUnder(self)

    def buttons(self) -> list[QAbstractButton]:
        """Los que se pueden pulsar ahora, de arriba abajo y de izquierda a derecha (para las flechas)."""
        bs = [b for b in self.findChildren(QAbstractButton) if b.isVisible() and b.isEnabled() and b.focusPolicy() != Qt.NoFocus]
        at = {b: b.mapTo(self, QPoint(0, 0)) for b in bs}
        return sorted(bs, key=lambda b: (at[b].y(), at[b].x()))


def _btn(name: str, text: str = "", icon: str = "", tip: str = "", size: int = 18, color: str | None = None) -> "Pick":
    b = Pick()
    b.setObjectName(name)
    b.setText(" " + text if icon and text else text)       # un poco de aire entre el dibujo y la palabra
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)
    b.setToolTip(tip)
    b.setAccessibleName(text or tip)
    b.setIconSize(QSize(size, size))
    if icon:
        b.setIcon(I.icon(icon, size, color or T.TEXT_STRONG))
    b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if icon and text else Qt.ToolButtonIconOnly if icon else
                         Qt.ToolButtonTextOnly)
    return b


class Pick(QToolButton):
    """Un botón de los paneles que, elegido, se enciende en el color de su módulo (`color`). El borde lo pinta él; la hoja de estilo solo
    pone lo demás (`lit`)."""
    THEMED = ("color", "pm")
    color, round_ = T.TEXT_STRONG, 9

    def lit(self) -> bool:
        return self.isChecked() or bool(self.property("on"))

    def paintEvent(self, e):
        on = self.lit()
        if bool(self.property("lit")) != on:
            _set(self, "lit", on)
        if on and self.objectName() == "mcOpen":           # lo que tienes delante: franja a la izquierda y fondo
            p = QPainter(self)
            p.fillRect(self.rect(), QColor(T.SURFACE_3))
            p.fillRect(QRect(0, 0, 4, self.height()), QColor(self.color))
            p.end()
        elif on:
            B.paint_on(self, self.color, self.round_)
        super().paintEvent(e)


class Row(Pick):
    """Una fila de menú: dibujo, texto a la izquierda y la tecla (o «⌄») a la derecha."""
    high = right = 0          # alto mínimo y sitio que se deja a la derecha (para un botón encima)

    def __init__(self, text: str, icon: str = "", hint: str = "", sub: str = "", name: str = "mcRow", pixmap=None):
        super().__init__()
        self.setObjectName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.pm, self.hint, self.sub, self.full = pixmap, hint, sub, text
        self.setProperty("two", bool(sub))
        if icon:
            self.pm = I.pixmap(icon, 18, T.TEXT_STRONG)
        self.setAccessibleName(" · ".join(x for x in (text, sub, hint if len(hint) > 1 else "") if x))

    def set_text(self, text: str) -> None:
        if text != self.full:
            self.full = text
            self.setAccessibleName(text)
            self.update()

    def sizeHint(self):
        return QSize(200, max(54 if self.sub else self.high, super().sizeHint().height()))

    minimumSizeHint = sizeHint                             # la hoja de estilo no puede aplastar una fila de dos líneas

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self.rect().adjusted(11, 0, -11 - self.right, 0)
        if self.pm is not None and not self.pm.isNull():
            s = self.pm.deviceIndependentSize().toSize()
            p.drawPixmap(QRect(QPoint(r.left(), (self.height() - s.height()) // 2), s), self.pm)
            r.setLeft(r.left() + s.width() + 10)
        col = QColor(T.TEXT_STRONG if self.isEnabled() else T.MUTED)
        f = self.font()
        if self.hint == "chev":
            pm = I.pixmap("chev_down", 14, T.TEXT_SOFT)
            p.drawPixmap(QRect(r.right() - 14, (self.height() - 14) // 2, 14, 14), pm)
            r.setRight(r.right() - 22)
        elif self.hint:
            p.setPen(QColor(T.TEXT_SOFT))
            g = self.font()
            g.setPixelSize(14)
            p.setFont(g)
            p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, self.hint)
            r.setRight(r.right() - p.fontMetrics().horizontalAdvance(self.hint) - 10)
        p.setFont(f)
        p.setPen(col)
        line = lambda t: p.fontMetrics().elidedText(t, Qt.ElideRight, r.width())   # noqa: E731
        if self.sub:
            f.setWeight(f.Weight.DemiBold)
            p.setFont(f)
            p.drawText(QRect(r.left(), 5, r.width(), 22), Qt.AlignVCenter, line(self.full))
            f.setWeight(f.Weight.Normal)
            f.setPixelSize(14)
            p.setFont(f)
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(QRect(r.left(), 26, r.width(), 20), Qt.AlignVCenter, line(self.sub))
        else:
            p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, line(self.full))
        p.end()


class Tall(QScrollArea):
    """Lo de dentro a su alto; si no cabe en la pantalla, se desplaza (nunca filas aplastadas)."""

    def __init__(self):
        super().__init__()
        self.setObjectName("mcTall")
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea#mcTall, QWidget#mcTallBody { background: transparent; border: 0; }")
        b = QWidget()
        b.setObjectName("mcTallBody")
        QVBoxLayout(b).setContentsMargins(0, 0, 0, 0)
        b.layout().setSpacing(8)
        self.setWidget(b)
        p = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        p.setHeightForWidth(True)
        self.setSizePolicy(p)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, w: int) -> int:
        lay = self.widget().layout()
        return lay.totalHeightForWidth(w) if lay.hasHeightForWidth() else lay.totalSizeHint().height()

    def sizeHint(self) -> QSize:
        return QSize(200, self.heightForWidth(MENU_W - 30))

    def minimumSizeHint(self) -> QSize:
        return QSize(100, 100)


def _tall(box) -> QVBoxLayout:
    t = Tall()
    box.addWidget(t)
    return t.widget().layout()


def _sec(text: str) -> QLabel:
    w = QLabel(text.upper())
    w.setObjectName("mcSec")
    return w


def _soft(text: str) -> QLabel:
    w = QLabel(text)
    w.setObjectName("mcSoft")
    w.setWordWrap(True)
    return w


def _line(vertical: bool = False, length: int = 0) -> QFrame:
    w = QFrame()
    w.setObjectName("mcLine")
    if vertical:
        w.setFixedSize(1, length or 26)
    else:
        w.setFixedHeight(1)
        if length:
            w.setFixedWidth(length)
    return w


def _set(w: QWidget, prop: str, v) -> None:
    if w.property(prop) != v:
        w.setProperty(prop, v)
        w.style().unpolish(w)
        w.style().polish(w)


def _empty(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout() is not None:
            _empty(it.layout())


@T.picture
def _view_pixmap(n: int) -> QPixmap:
    """Dibujo de Una, Dividida o Cuatro."""
    pm = QPixmap(104, 68)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(T.MUTED))
    cols, rows = (1, 1) if n == 1 else (2, 1) if n == 2 else (2, 2)
    w, h = (52 - 3 * (cols - 1)) / cols, (34 - 3 * (rows - 1)) / rows
    for i in range(cols):
        for j in range(rows):
            p.drawRoundedRect(QRectF(i * (w + 3), j * (h + 3), w, h), 2, 2)
    p.end()
    return pm


# ---------------------------------------------------------------- barra de módulos
class EnvButton(Pick):
    """Lo primero de la barra: el entorno (o el espacio) cuyos módulos se ven, en una o dos líneas, y su flecha."""

    def __init__(self):
        super().__init__()
        self.setObjectName("mcEnv")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedSize(84, 58)                         # y en la hoja (`mcEnv`): si no, manda la común y lo aplasta
        self.color, self.round_ = T.TEXT_STRONG, 10
        self.text_ = ""

    def sizeHint(self):
        return QSize(84, 58)

    minimumSizeHint = sizeHint

    def set_text(self, text: str, tip: str) -> None:
        text = text.removesuffix(" Studio")               # «Celebration»: el sitio es poco y todos los espacios lo llevan
        if (text, tip) != (self.text_, self.toolTip()):
            self.text_ = text
            self.setToolTip(tip)
            self.setAccessibleName(tr("Entorno: {n}").format(n=text))
            self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setPen(QColor(T.TEXT_STRONG))
        r = QRect(3, 3, self.width() - 6, 38)
        flags = int(Qt.AlignCenter | Qt.TextWordWrap)
        for px in (14, 13, 12):                           # «Photography» cabe a 13; un nombre más largo, a 12
            p.setFont(T.ui_font(T.UI_TEXT, px, 600))
            got = p.fontMetrics().boundingRect(r, flags, self.text_)
            if got.width() <= r.width() and got.height() <= r.height():
                break
        p.drawText(r, flags, self.text_)
        p.translate(self.width() / 2, 48)
        if self.lit():
            p.rotate(180)
        p.drawPixmap(QPoint(-5, -5), B.sign("abrir", 10))
        p.end()


class ModuleBar(Group):
    """Inicio, los módulos del entorno, Library, Academy, Ajustes y «Fijar». Cada botón pulsa el suyo del carril."""

    def __init__(self, frame: "Frame"):
        super().__init__(frame.root, tr("Módulos"))
        self.frame, shell = frame, frame.shell
        self.setFixedWidth(BAR_W)
        v = QVBoxLayout(self)
        v.setContentsMargins(3, 6, 3, 6)
        v.setSpacing(2)
        self.env = EnvButton()                            # D-501: a la vista; con él se cambia qué módulos salen
        self.env.clicked.connect(lambda: frame.toggle("env"))
        v.addWidget(self.env, 0, Qt.AlignHCenter)
        v.addWidget(_line(length=56), 0, Qt.AlignHCenter)
        v.addSpacing(3)
        self.home = self._mod(tr("Inicio"), "home", tr("La pantalla de inicio: tus trabajos y qué quieres hacer"))
        self.home.clicked.connect(frame.go_home)
        v.addWidget(self.home, 0, Qt.AlignHCenter)
        v.addSpacing(3)
        v.addWidget(_line(length=56), 0, Qt.AlignHCenter)
        v.addSpacing(3)
        self.scroll = SR.ModuleScroll()
        self.scroll.setStyleSheet(SR.QSS + f"QToolButton#railMore[edge=\"top\"], QToolButton#railMore[edge=\"bottom\"] "
                                           f"{{ background: {T.SURFACE_3}; border-radius: 6px; }}")
        self.scroll.setFixedWidth(BAR_W - 16)
        v.addWidget(self.scroll, 0, Qt.AlignHCenter)
        self.buttons_: dict[str, QToolButton] = {}
        self.coming_buttons: dict[str, QToolButton] = {}
        for key, src in shell.env_btn.items():
            b = self._mod(SB.NAMES.get(key, src.text()), tip=src.toolTip() or src.accessibleDescription())
            b.setCheckable(True)
            b.color = B.color_of(key)
            b.clicked.connect(lambda _=False, k=key: frame.go(k))
            self.scroll.add(b)
            self.buttons_[key] = b
        for key, src in shell.rail.coming_buttons.items():
            b = self._mod(src.text(), tip=src.toolTip() or tr("Próximamente"))
            b.setIcon(src.icon())
            b.setProperty("dim", True)
            b.clicked.connect(lambda _=False, k=key: self._coming(k))
            self.scroll.add(b)
            self.coming_buttons[key] = b
        v.addSpacing(3)
        v.addWidget(_line(length=56), 0, Qt.AlignHCenter)
        v.addSpacing(3)
        rail = shell.rail
        self.library = self._mod("Library", "library", rail.b_library.toolTip())
        self.library.clicked.connect(lambda: frame.leave(rail.b_library.click))
        self.academy = self._mod("Academy", "academy", rail.b_academy.toolTip())
        self.academy.clicked.connect(lambda: frame.leave(rail.b_academy.click))
        self.settings = self._mod(tr("Ajustes"), "gear", rail.b_settings.toolTip())
        self.settings.clicked.connect(lambda: frame.leave(rail.b_settings.click))
        for b in (self.library, self.academy, self.settings):
            v.addWidget(b, 0, Qt.AlignHCenter)
        self.pin = _btn("mcPin", tr("Fijar"), "unlock", tr("Dejar esta barra siempre a la vista"), 14, T.TEXT_SOFT)
        self.pin.setCheckable(True)
        self.pin.toggled.connect(self._pinned)
        v.addWidget(self.pin, 0, Qt.AlignHCenter)
        try:                      # la misma tarjeta de ayuda del carril, junto a esta barra
            import shell_rail_help as RH
            import shell_wiring as SW
            self.help = RH.Controller(_HelpSide(self), lambda m: SW.show_modules(shell, m),
                                      lambda: shell._entitlements() if hasattr(shell, "_entitlements") else None)
        except Exception:         # noqa: BLE001 — sin la tarjeta, la barra sigue valiendo
            self.help = None

    @staticmethod
    def _mod(text: str, icon: str = "", tip: str = "") -> QToolButton:
        b = _btn("mcMod", text, icon, tip, 26)
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setIconSize(QSize(30, 30) if not icon else QSize(24, 24))
        b.setFixedSize(72, 62)
        b.round_ = 10
        return b

    def _coming(self, key: str) -> None:
        card = SR.ComingCard(key, self.frame.shell)
        self.frame.shell._coming_card = card
        card.show_by(self.coming_buttons[key])

    def _pinned(self, on: bool) -> None:
        self.pin.setText(tr("Fijado") if on else tr("Fijar"))
        self.pin.setIcon(QIcon(I.pixmap("lock" if on else "unlock", 14, T.TEXT_STRONG if on else T.TEXT_SOFT)))   # `icon` pone el magenta al marcarlo
        self.frame.set_pinned(on)

    def paint(self) -> None:
        """Logos y colores del entorno elegido."""
        for k, b in self.buttons_.items():
            env = self.frame.shade(k)
            if b.property("tone") != env:
                b.setProperty("tone", env)
                b.color = B.color_of(k, env)
                b.setProperty("lockIcon", None)           # `sync` pone el logo
                b.update()

    def sync(self, keys: list[str]) -> None:
        """Lo marcado, lo que la licencia no da y qué módulos salen: siempre lo que diga el carril."""
        shell = self.frame.shell
        self.paint()
        for k, b in self.buttons_.items():
            src = shell.env_btn[k]
            locked = bool(src.property("locked"))
            _set(b, "dim", locked)
            if b.property("lockIcon") != locked:
                b.setProperty("lockIcon", locked)
                b.setIcon(I.icon("lock", 24, T.MUTED) if locked else BI.qicon(k, 30, env=self.frame.shade(k)))
            b.setChecked(src.isChecked() if self.frame.env == shell.env else k == self.frame.env)
            b.setVisible(k in keys)
        for i, k in enumerate(keys):
            self.scroll.lay.removeWidget(self.buttons_[k])
            self.scroll.lay.insertWidget(i, self.buttons_[k], 0, Qt.AlignHCenter)
        import shell_welcome_host as WH
        _set(self.home, "on", WH.is_shown(shell))
        _set(self.library, "on", bool(shell.rail.b_library.property("active")))
        _set(self.settings, "on", bool(shell.rail.b_settings.property("active")))

    def fit(self, room: int) -> None:
        """El alto: el de todos sus módulos si caben; si no, los módulos se desplazan."""
        n = sum(not b.isHidden() for b in (*self.buttons_.values(), *self.coming_buttons.values()))
        rest = self._rest()
        h = max(62, min(n * SR.STEP, room - rest))
        self.scroll.setFixedHeight(h)
        self.setFixedHeight(rest + h)

    def _rest(self) -> int:
        lay, n = self.layout(), 0
        m = lay.contentsMargins()
        for i in range(lay.count()):
            it = lay.itemAt(i)
            n += 0 if it.widget() is self.scroll else it.sizeHint().height()
        return n + lay.spacing() * (lay.count() - 1) + m.top() + m.bottom()

    def buttons(self):
        """Con los módulos en su orden (dentro de la zona que se desplaza)."""
        mods = [b for b in (*self.scroll.inner.findChildren(QToolButton, options=Qt.FindDirectChildrenOnly),) if b.isVisible()]
        mods.sort(key=lambda b: b.y())
        return [self.env, self.home, *mods, self.library, self.academy, self.settings, self.pin]


class _HelpSide(QObject):
    """Lo que `shell_rail_help.Controller` espera de un carril: sus botones y su borde derecho."""

    def __init__(self, bar: ModuleBar):
        super().__init__(bar)
        self.bar, self.buttons, self.coming_buttons = bar, bar.buttons_, bar.coming_buttons
        self.mapToGlobal, self.width = bar.mapToGlobal, bar.width


# ---------------------------------------------------------------- el marco
class Frame(QObject):
    """Todo el marco nuevo. `install` lo deja en `shell.frame_c`; apagado no tiene ni un widget."""

    def __init__(self, shell):
        super().__init__(shell)
        self.shell, self.root = shell, shell.centralWidget()
        self.col = shell.tabs.parentWidget().layout()      # la columna: menús, pestañas, avisos, zona de trabajo y barra
        self.on = self.tucked = self.adding = False
        self.pop: Group | None = None
        self.pop_key = ""
        self.mode = ""
        self._moved: list = []
        self.works = None
        self._recent: list[str] = []                      # módulos, el último que se ha mirado al final
        self.opened_in: dict[str, str] = {}               # en qué entorno se abrió lo que hay en cada módulo
        self._where: dict | None = None
        self._at = ""                                     # el espacio que se veía la última vez
        self.host, self._lows = None, (False, False)
        self.has_left = False
        self.top = self.low = 0
        self._folds: list = []
        self.hushed, self._hush = False, []
        self._canvas_tab = self._late = False
        self._tick = QTimer(self)
        self._tick.setInterval(1000)                        # el nombre de la foto cambia sin avisar a nadie
        self._tick.timeout.connect(self.refresh)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(0)
        self._soon.timeout.connect(self.refresh)

    # ------------------------------------------------------------ encender y apagar
    def set_on(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        BI.SCHEME = self if on else None
        (self._build if on else self._drop)()
        self._home_logos()
        import shell_inside_old as OLD
        OLD.menus(self.shell, on)
        OLD.again()

    def _build(self) -> None:
        s = self.shell
        T.load_ui_fonts()
        self.mode = ""
        self.tucked = False
        self.left = Group(self.root, tr("PhootFlow y el trabajo abierto"))
        h = QHBoxLayout(self.left)
        h.setContentsMargins(6, 0, 6, 0)
        h.setSpacing(4)
        self.b_p = _btn("mcBtn", "", "", tr("Módulos, entorno, espacios y menús"))
        self.b_p.setIcon(self._mark())
        self.b_p.setIconSize(QSize(46, 28))
        self.b_p.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.b_p.setAccessibleName(tr("PhootFlow: módulos y menús"))
        self.b_p.clicked.connect(lambda: self.toggle("p"))
        self.sep = _line(True)
        self.b_name = B.FrameButton(arrow=True, weight=600)
        self.b_name.clicked.connect(lambda: SRN.clicked(self))          # las letras, cambiarlo; la flecha, tus trabajos
        self.taps = SRN.Taps(self)
        self.b_back = FBK.button(self)                    # «Volver a Motion», con un viaje pendiente
        self.sep_user = _line(True)                       # D-537: P | tú | el trabajo
        for w in (self.b_p, self.sep, self.sep_user, self.b_name, self.b_back):
            h.addWidget(w)
        if getattr(s, "user", None) is not None:
            s.user.place_left(h, 2)
        FBK.build(self)
        self.right = Group(self.root, tr("Vista, modo y exportar"))
        h = QHBoxLayout(self.right)
        h.setContentsMargins(6, 0, 6, 0)
        h.setSpacing(2)
        self.extras = QHBoxLayout()
        self.extras.setSpacing(6)
        h.addLayout(self.extras)
        self.b_view = B.FrameButton(tr("Vista"), "vista", tr("Una, dividida, cuatro u otras pantallas"))
        self.b_view.clicked.connect(lambda: self.toggle("view"))
        self.b_mode = B.FrameButton()
        self.b_mode.clicked.connect(lambda: self.toggle("mode"))
        self.b_export = B.FrameButton(tr("Exportar"), "exportar", s.rail.b_export.toolTip(), primary=True)
        self.b_export.clicked.connect(lambda: self.leave(s.rail.b_export.click))
        import shell_theme as ST
        self.b_look = ST.button(self)                     # noche o día (D-536)
        for w in (self.b_look, self.b_view, self.b_mode, self.b_export):
            h.addWidget(w)
        self._build_bottom()
        self.bar = ModuleBar(self)
        self.bar.pin.blockSignals(True)
        self.bar.pin.setChecked(self.pinned())
        self.bar.pin.blockSignals(False)
        self.bar._pinned(self.pinned())
        self.notice = Group(self.root, tr("Aviso"))
        n = QHBoxLayout(self.notice)
        n.setContentsMargins(14, 4, 8, 4)
        self._old_notice = s.tabs._notice_box           # los avisos de las pestañas salen en su propio grupo
        while self._old_notice.count():
            n.addWidget(self._old_notice.takeAt(0).widget())
        s.tabs._notice_box = n
        s.rail.hide()
        s.menus.hide()
        s.tabs.hide()
        self.a_back = QAction(tr("Volver a la imagen de siempre"), self)      # solo existe con el marco encendido
        self.a_back.triggered.connect(lambda: QTimer.singleShot(0, lambda: set_on(s, False)))
        for a in s.menus.menubar.actions():
            if a.text() == "Ventana":
                a.menu().addAction(self.a_back)
        self._keys = []
        for seq, d in (("F6", 1), ("Shift+F6", -1)):
            sc = QShortcut(QKeySequence(seq), s)
            sc.activated.connect(lambda d=d: self.next_group(d))
            self._keys.append(sc)
        s.tabs.changed.connect(self._soon.start)
        s.stack.currentChanged.connect(self._screen)
        s.stack.setMinimumSize(700, 400)                     # un módulo enseña un instante sus barras de siempre, más anchas que la pantalla: que no agranden la ventana
        s.menus.input.changed.connect(self._soon.start)
        import ai_mode_ui as AMU
        if not self._late:
            self._late = True
            from actions import bind as AB
            AB.set_palette_source("environments", self._palette)
            AMU.on_change(s, lambda _m: self.on and self._soon.start())
        self.root.installEventFilter(self)
        QApplication.instance().installEventFilter(self)
        self._tick.start()
        self.refresh()

    def _build_bottom(self) -> None:
        """Lo de la barra de abajo de siempre (`history_ui.HistoryBar`), en dos grupos. Cada uno pulsa el suyo y copia su estado."""
        host = getattr(self.shell, "history_host", None)
        self.low_left, self.low_right = Group(self.root, tr("Deshacer e historial")), Group(self.root, tr("Atajos y colaboración"))
        self.b_undo = B.FrameButton("", "deshacer", tr("Deshacer (Ctrl+Z)"), name=tr("Deshacer"))
        self.b_redo = B.FrameButton("", "rehacer", tr("Rehacer (Ctrl+Y)"), name=tr("Rehacer"))
        self.b_undo.clicked.connect(lambda: self._edit("undo"))
        self.b_redo.clicked.connect(lambda: self._edit("redo"))
        self.b_hist = B.FrameButton(tr("Historial"), "historial")
        self.b_keys = B.FrameButton(tr("Atajos"), "atajos", tr("Tus atajos: ir a tus pantallas preparadas desde cualquier sitio"))
        self.b_collab = B.FrameButton(tr("Colaboración"), "colaboracion")
        for g, bs in ((self.low_left, (self.b_undo, self.b_redo, self.b_hist)), (self.low_right, (self.b_keys, self.b_collab))):
            h = QHBoxLayout(g)
            h.setContentsMargins(6, 0, 6, 0)
            h.setSpacing(2)
            for w in bs:
                h.addWidget(w)
        import assistant_ui as AU
        self.low_right.setProperty(AU.BESIDE, True)       # la mascota encogida se sienta a su izquierda
        for g in (self.low_left, self.low_right):
            g.setProperty(AU.AVOID, True)
        self.host = host
        if host is None:
            return
        self.b_hist.clicked.connect(host.bar.btn.click)
        self.b_keys.clicked.connect(host.bar.shortcuts.click)
        self.b_collab.clicked.connect(host.bar.collab.btn.click)
        host.frame = self                                 # la barra de siempre no sale; la tira y los paneles se colocan aquí
        keys, works = getattr(self.shell, "shortcuts", None), getattr(self.shell, "recent_works", None)
        if keys is not None:
            keys.stand_in = self.low_right
        if works is not None:                             # su orden de Ctrl+K y los enlaces del inicio abren el nombre
            works.close_panel()
            works.opener = lambda: self.open_pop("name")
        B.skin(host.strip, True, "hsTitle")
        B.skin(host.collab_panel, True, "cbTitle")
        import shell_inside_old as OLD
        for w in (host.strip, host.collab_panel):
            OLD.wear(w)
        self._heard = [host.bar.btn.toggled, host.bar.shortcuts.toggled, host.bar.collab.btn.toggled, host.seenReady]
        for sig in self._heard:
            sig.connect(self._soon_any)
        host.strip.installEventFilter(self)
        host.collab_panel.installEventFilter(self)

    def _soon_any(self, *_a) -> None:
        self._soon.start()

    def _edit(self, what: str) -> None:
        """Deshacer o rehacer del módulo, el mismo de su tecla."""
        from actions import bind as AB
        self.close_pop()
        page = getattr(self.shell.made(self.env), "flat_page", None) if self.env == "graphics" else None
        own = getattr(page if page is not None and page.isVisible() else FT.undoer(self), what, None)      # repasando un cartel, lo suyo
        if own is not None:
            return own()
        AB.run(f"{self.env}.edit.{what}")
        self._soon.start()

    def _drop_bottom(self) -> None:
        host = self.host
        if host is None:
            return
        for sig in self._heard:
            sig.disconnect(self._soon_any)
        host.strip.removeEventFilter(self)
        host.collab_panel.removeEventFilter(self)
        host.frame = None
        host.fit_floating()
        keys, works = getattr(self.shell, "shortcuts", None), getattr(self.shell, "recent_works", None)
        if keys is not None:
            keys.close_panel()
            keys.stand_in = None
            if keys.panel is not None:
                B.skin(keys.panel, False)
        if works is not None:
            works.opener = None
        import shell_inside_old as OLD
        for w in (host.strip, host.collab_panel):
            OLD.take_off(w)
        B.skin(host.strip, False)
        B.skin(host.collab_panel, False)

    def _sync_bottom(self) -> None:
        """Lo que diga la barra de siempre."""
        host = self.host
        if host is None:
            return
        bar = host.bar
        import shell_welcome_host as WH
        hist = host.history_on() and (self.strip_shown() or not WH.is_shown(self.shell))      # en Inicio no hay historial de nada
        from actions import bind as AB
        deck = FT.undoer(self)
        own = getattr(deck, "undo", None)                 # Events lleva el suyo, sin rehacer
        can = own is not None or self.in_module() and AB.handler(f"{self.env}.edit.undo") is not None
        self.b_undo.setVisible(can)
        self.b_undo.setEnabled(own is None or deck.can_undo())
        self.b_redo.setVisible(can)
        self.b_redo.setEnabled(own is None or hasattr(deck, "can_redo") and deck.can_redo())
        self.b_hist.setVisible(hist)
        self.has_left = hist or can
        self.b_hist.set_on(bar.btn.isChecked())
        self.b_hist.setToolTip("\n".join(x for x in (bar.btn.toolTip(), bar.sum.text()) if x))
        self.b_keys.set_on(bar.shortcuts.isChecked())
        c, st = self.b_collab, bar.collab.state
        c.set_on(host.collab_panel.isVisible())
        c.set_badge(st.get("badge") or ("•" if st.get("dot") else ""))
        c.set_off(bool(st.get("off")))
        tip = st.get("tip", "")
        if tip != c.toolTip():
            c.setToolTip(tip)
        c.setAccessibleName(tr("Colaboración") + (f", {st['badge']}" if st.get("badge") else ""))

    def strip_shown(self) -> bool:
        return self.host is not None and not self.host.strip.isHidden()

    def strip_h(self) -> int:
        """Su alto: el de siempre, o menos si el módulo no cabría encima (nunca agranda la ventana)."""
        import history_ui as HU
        w = self.shell.stack.currentWidget()
        need = w.minimumSizeHint().height() if w is not None else 0
        return min(HU.STRIP_H, max(160, self.root.height() - self.d["band"] - self.low - 8 - need))

    def strip_rect(self) -> QRect:
        """El sitio de la tira del Historial (en coordenadas del Shell): de lado a lado, justo encima de los grupos de abajo."""
        W, H = self.root.width(), self.root.height()
        x = EDGE_GAP + BAR_W + 8 if not self.bar.isHidden() and self.pinned() else EDGE_GAP
        right = W - EDGE_GAP
        cp = self.host.collab_panel
        if cp.isVisible():
            right = min(right, cp.mapTo(self.root, QPoint(0, 0)).x() - 8)
        h = self.strip_h()
        at = self.root.mapTo(self.shell, QPoint(x, H - self.low - h))
        return QRect(at, QSize(max(320, right - x), h))

    def _drop(self) -> None:
        s = self.shell
        FT.drop(s)
        FV.drop(s)
        FV.unmascot(s)
        self.close_pop()
        if getattr(s, "user", None) is not None:
            s.user.place_back()
        self._tuck_folds(False)
        self.tucked = False
        self._tick.stop()
        self._soon.stop()
        QApplication.instance().removeEventFilter(self)
        self.root.removeEventFilter(self)
        s.tabs.changed.disconnect(self._soon.start)
        s.stack.currentChanged.disconnect(self._screen)
        s.stack.setMinimumSize(0, 0)
        self._warn_back()
        s.menus.input.changed.disconnect(self._soon.start)
        for sc in self._keys:
            sc.setEnabled(False)
            sc.deleteLater()
        box = self.notice.layout()
        while box.count():
            self._old_notice.addWidget(box.takeAt(0).widget())
        s.tabs._notice_box = self._old_notice
        for w, lay, i, shown in reversed(self._moved):      # lo prestado, a su sitio
            shown = not w.isHidden()
            lay.insertWidget(min(i, lay.count()), w)
            w.setVisible(shown)
            if hasattr(w, "set_hit"):
                w.set_hit(0)
        self._moved = []
        self._drop_bottom()
        FBK.drop(self)
        for g in (self.left, self.right, self.bar, self.notice, self.low_left, self.low_right):
            if g is self.bar and self.bar.help is not None:
                self.bar.help.hide()
                self.bar.help.card.deleteLater()
            g.hide()
            g.shade.deleteLater()
            g.deleteLater()
        for a in s.menus.menubar.actions():
            if a.text() == "Ventana":
                a.menu().removeAction(self.a_back)
        self.a_back.deleteLater()
        self.col.setContentsMargins(0, 0, 0, 0)
        s.rail.show()
        s.menus.show()
        s.tabs.show()
        self._bottom(True)

    # ------------------------------------------------------------ estado
    @property
    def env(self) -> str:
        """El módulo que enseña **esta** ventana: con uno suelto delante, el actual del programa es el de la otra."""
        s, d = self.shell, getattr(self.shell, "detach", None)
        e = getattr(s, "env", "")
        return d.main_env() if d is not None and e in getattr(d, "wins", {}) else e

    def pinned(self) -> bool:
        return _bool(self.shell.s.value(PIN_KEY), True)       # a la vista al estrenarla; se suelta con «Fijar»

    def set_pinned(self, on: bool) -> None:
        self.shell.s.setValue(PIN_KEY, bool(on))
        self.place()

    def environment(self) -> str:
        """Siempre hay uno (D-504): el último elegido; si no (o si había «todos»), la casa del último módulo que la licencia abre."""
        v = str(self.shell.s.value(ENV_KEY, "") or "")
        if v in environments():
            return v
        s = self.shell
        v = next((home_of(m) for m in (s.env, str(s.s.value("last_module", "") or ""), str(s.s.value("env", "") or ""))
                  if m in SB.NAMES and home_of(m) and m in s.env_btn and not s.env_btn[m].property("locked")), "")
        v = v or next((home_of(m) for m, w in s.env_btn.items() if home_of(m) and not w.property("locked")), next(iter(environments())))
        s.s.setValue(ENV_KEY, v)
        return v

    def set_environment(self, code: str) -> None:
        """Lo abierto sigue abierto (D-480). Lo que está delante, si no es de ese entorno, deja paso a lo último abierto de él o a Inicio. Si
        había un espacio elegido, la barra deja de ser la suya. No es la licencia: solo qué módulos se ven."""
        if code not in environments():
            return
        import shell_wiring as SW
        s, e = self.shell, environments()[code]
        old = self.environment()
        s.s.setValue(ENV_KEY, code)
        s.s.setValue(SPACE_KEY, "")
        ws = self._at = SW.current_space(s)
        if ws not in e["espacios"] if ws else self.in_module() and self.env not in e["modulos"]:
            back = next((m for m in reversed(self._recent) if m in e["modulos"] and s.made(m) is not None), "")
            if not (back and s.switch(back)):
                self.go_home()
        elif old != code:
            self._home_logos()
        self.refresh()
        self._reopen("p")

    def _home_logos(self) -> None:
        """Los logos de Inicio se ponen al montarla: con otro entorno (o al encender y apagar), otra vez si está a la vista."""
        scr = getattr(self.shell, "welcome", None)
        if scr is not None and scr.isVisible():
            scr.rebuild()

    # en qué entorno se trabajó cada cosa: {«módulo|ruta»: entorno}, en este equipo
    def _notes_file(self) -> str:
        return os.path.join(self.shell.recent_works.cfg, "marco_entornos.json")

    def _notes(self) -> dict:
        if self._where is None:
            try:
                with open(self._notes_file(), encoding="utf-8") as f:
                    d = json.load(f)
                self._where = {k: v for k, v in d.items() if v in environments()} if isinstance(d, dict) else {}
            except (OSError, ValueError, AttributeError):
                self._where = {}
        return self._where

    def work_env(self, module: str, path: str = "") -> str:
        """El entorno de un trabajo: aquel en que se hizo por última vez; si no se sabe, la casa de su módulo."""
        v = self._notes().get(f"{module}|{os.path.normcase(path)}", "") if path else ""
        return v if v and module in environments()[v]["modulos"] else home_of(module)

    def shade(self, module: str) -> str:
        """En qué entorno se pinta un módulo: el elegido; si no es de él, el de su casa (D-503)."""
        code = self.environment()
        return code if module in environments()[code]["modulos"] else home_of(module)

    def color(self, key: str | None) -> str:
        return B.color_of(key, self.shade(key) if key in SB.NAMES else "")

    def _here(self) -> str:
        """La ruta de lo que está delante, como la dan los últimos trabajos (una sesión, su carpeta)."""
        s = self.shell
        if self.env in SB.SESSION_MODULES:
            return s.events.src.text().strip().rstrip("\\/") if self.env == "events" else str(getattr(s.made(self.env), "folder", "") or "")
        import shell_open as SO
        return SO.current_ref(s) or ""

    def _follow_env(self) -> None:
        """Abrir algo de otro entorno (un trabajo, un atajo, «Seguir en») cambia a su entorno; se apunta dónde se trabaja."""
        if not self.in_module():
            return
        env, code = self.env, self.environment()
        path = self._here()
        if env not in environments()[code]["modulos"]:
            ws = self.space()
            if ws and env in modules_of(code, list(self.bar.buttons_), ws):
                return                                    # de la barra del espacio: el entorno espera a que se salga
            code = self.work_env(env, path)
            self.shell.s.setValue(ENV_KEY, code)
        if self._recent[-1:] != [env]:
            self._recent = [m for m in self._recent if m != env] + [env]
        self.opened_in[env] = code
        k = f"{env}|{os.path.normcase(path)}"
        d = self._notes()
        if path and d.get(k) != code:
            d.pop(k, None)
            d[k] = code
            for old in list(d)[:-400]:
                del d[old]
            try:
                p = self._notes_file()
                with open(p + ".part", "w", encoding="utf-8") as f:
                    json.dump(d, f, ensure_ascii=False)
                os.replace(p + ".part", p)
            except OSError:
                pass                                      # sin apuntarlo: se abrirá en la casa de su módulo

    def space(self) -> str:
        """El espacio elegido: sus módulos son los de la barra, también mientras se trabaja en uno de ellos."""
        v = str(self.shell.s.value(SPACE_KEY, "") or "")
        return v if v and _space(v) is not None else ""

    def forget_space(self) -> None:
        """Se sale del espacio: vuelve el entorno que había."""
        self.set_environment(self.environment())

    def _follow_space(self) -> None:
        """Entrar en un espacio lo elige; abrir un módulo que no usa, lo suelta."""
        import shell_wiring as SW
        env, ws, cur = self.env, SW.current_space(self.shell), self.space()
        if ws != self._at:
            self._at = ws
            if ws:
                self.shell.s.setValue(SPACE_KEY, ws)
        elif cur and env in SB.NAMES and env not in modules_of("", list(self.bar.buttons_), cur):
            self.shell.s.setValue(SPACE_KEY, "")

    def _palette(self) -> list[tuple]:
        """Ctrl+K: los entornos, solo con el marco encendido."""
        if not self.on:
            return []
        names = {c: e["nombre"] for c, e in environments().items()}
        return [("star", tr("Entorno: {n}").format(n=n), "entorno espacio cambiar modulos barra ver profesion",
                 lambda c=c: self.set_environment(c)) for c, n in names.items()] + FT.palette(self)

    def floats(self) -> bool:
        """¿La vista a la vista reparte ya sus mandos para este marco y puede ocupar toda la ventana?"""
        return bool(getattr(self.shell.stack.currentWidget(), "marco_flota", False))

    def in_module(self) -> bool:
        """Un módulo delante (no Library, Ajustes, Inicio ni un espacio, donde Tab va de un campo a otro)."""
        s = self.shell
        w = s.stack.currentWidget()
        host = getattr(getattr(s, "panes", None), "host", None)
        return self.env in SB.NAMES and w is not None and (w is s.made(self.env) or w is host)

    @staticmethod
    def _plain(key: str, pm: QPixmap) -> QPixmap:
        """El dibujo de Ajustes, de los enlaces o de «¿Qué hace cada módulo?», en claro: en su pestaña de siempre va en magenta."""
        if key not in ("settings", "links", "modules") or pm.isNull():
            return pm
        out = QPixmap(pm)
        p = QPainter(out)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(out.rect(), QColor(T.TEXT_STRONG))
        p.end()
        return out

    def _title(self) -> tuple[str, QPixmap | None, str]:
        """Lo que se ve ahora: nombre, dibujo y módulo."""
        import shell_wiring as SW
        import shell_welcome_host as WH
        s, t = self.shell, self.shell.tabs
        if WH.is_shown(s):
            return tr("Abrir un trabajo"), None, ""
        tab = t.tabs.get(t.current)
        if t.current and t.current not in SB.NAMES and tab is not None:            # Library, Ajustes, Inicio…
            return tab.name.text(), self._plain(t.current, tab.icon.pixmap()), ""
        if s.stack.currentWidget() is getattr(s, "library_screen", None) and "library" in t.tabs:      # con una ventana suelta delante
            return t.tabs["library"].name.text(), t.tabs["library"].icon.pixmap(), ""
        ws = SW.current_space(s)
        if ws:
            import shell_spaces as SS
            import workspaces.registry as R
            w = R.get("ws:" + ws)
            if w is not None:
                doc = getattr(getattr(s.stack.currentWidget(), "frame", None) and s.stack.currentWidget(), "doc", None)
                name = str(doc.get("name") or "").strip() if isinstance(doc, dict) else ""
                return name or SS.nice_name(w), SS.badge(w, 26), SS.nice_name(w) if name else ""
        if s.stack.currentWidget() is getattr(s, "spaces", None):
            return tr("Espacios"), I.pixmap("star", 24, T.TEXT_STRONG), ""
        env = self.env if self.env in SB.NAMES else "events"
        name = self.doc(env)
        if not name:
            return tr("Abrir un trabajo"), None, ""
        return name, BI.pixmap(env, 26, env=self.shade(env)), SB.NAMES[env]

    def doc(self, env: str) -> str:
        """Lo que tiene abierto ese módulo; "" = nada."""
        import shell_wiring as SW
        name = SW._doc_title(self.shell, env)
        return self.session() if env == "events" or (not name and env in SB.SESSION_MODULES) else name

    def key(self) -> str:
        """De quién es lo que se ve: el módulo, «ws:<espacio>» o nadie (Library, Ajustes, Inicio). Da el color."""
        import shell_wiring as SW
        t = self.shell.tabs
        if t.current and t.current not in SB.NAMES and t.current in t.tabs:
            return ""
        ws = SW.current_space(self.shell)
        return "ws:" + ws if ws else self.env if self.env in SB.NAMES else ""

    def words(self) -> list:
        return [w for g in (self.left, self.right, self.low_left, self.low_right, self.back_note) for w in g.findChildren(B.FrameButton)]

    def session(self) -> str:
        f = (self.shell.events.src.text().strip() if hasattr(self.shell, "events") else "").rstrip("\\/")
        return os.path.basename(f) if f else ""

    # ------------------------------------------------------------ poner al día
    def quiet(self, on: bool) -> None:
        """Mientras se mueve un ajuste, solo se ve ese ajuste y el trabajo (`shell_frame_tasks.Deck.lone`)."""
        self.hushed = on
        if on:
            a = getattr(self.shell, "assistant", None)
            self._hush = [w for w in (self.left, self.right, self.bar, self.notice, self.low_left, self.low_right, a) if w is not None and w.isVisible()]
            for w in self._hush:
                w.hide()
        else:
            for w in self._hush:
                w.show()
            self._hush = []
            self._soon.start()

    def refresh(self) -> None:
        if not self.on or self.hushed or not hasattr(self.shell, "env"):       # aún montándose
            return
        s = self.shell
        eff = s.menus.input.active
        if eff != self.mode:
            self.mode = eff
            self.d = dims(eff)
            css = qss(self.d)
            for g in (self.left, self.right, self.bar, self.notice, self.low_left, self.low_right, self.back_note):
                g.setStyleSheet(css)
            for g in (self.left, self.right, self.notice, self.low_left, self.low_right, self.back_note):
                g.setFixedHeight(self.d["group"])
            for w in self.words():
                w.set_mode(eff)
            import shell_inside_old as OLD
            OLD.again()                                   # Ajustes, Inicio, Library…: con las medidas del dedo o del lápiz
        self._follow_space()
        self._follow_env()
        self._borrow()
        FBK.sync(self)
        name, pm, mod = self._title()
        tone = self.shade(self.env) if self.env in SB.NAMES else ""
        if (name, mod, tone, T.THEME["id"]) != self.b_name.property("mcName"):
            self.b_name.setProperty("mcName", (name, mod, tone, T.THEME["id"]))
            self.b_name.set_icon(pm if pm is not None else "trabajos")
            self.b_name.setToolTip(f"{name}\n" + (tr("Pincha en el nombre para cambiarlo; en la flecha, tus últimos trabajos") if SRN.target(self.shell)
                                                   else tr("Lo que tienes abierto y tus últimos trabajos")))
            self.b_name.setAccessibleName(name + (f" · {mod}" if mod else ""))
        import ai_mode as AM
        ai = AM.get(s.s)
        import mascots as MS
        now = (eff, ai, MS.chosen(s.s), T.THEME["id"])
        if now != self.b_mode.property("mcMode"):
            self.b_mode.setProperty("mcMode", now)
            self.b_mode.set_text(tr(AM.NAMES[ai]))
            self.b_mode.set_icon(self._mode_icon(eff, ai, self._face()))
            how = next(t for k, t, _x in SB.MODES if k == eff)
            self.b_mode.setToolTip(tr("Con qué trabajas y quién hace el trabajo") + f"\n{how} · {AM.NAMES[ai]}")
            self.b_mode.setAccessibleName(f"{AM.NAMES[ai]}, {how}")
        key = self.key()
        for w in self.words():
            w.set_key(key, self.shade(key) if key in SB.NAMES else "")
        view = next((x.text() for x in s.tabs.view_buttons.values() if x.isChecked()), "")
        self.b_view.setAccessibleName(", ".join(x for x in (tr("Vista"), view) if x))
        self.b_view.setToolTip(tr("Una, dividida, cuatro u otras pantallas") + (f"\n{view}" if view else ""))
        self._sync_bottom()
        code, ws = self.environment(), self.space()
        keys = modules_of(code, list(self.bar.buttons_), ws)
        self.bar.env.set_text(space_name(ws) if ws else environments()[code]["nombre"],
                              tr("Qué módulos salen aquí: elige un entorno o un espacio") + "\n" + " · ".join(SB.NAMES[k] for k in keys))
        self.bar.sync(keys)
        import shell_welcome_host as WH
        self.b_export.setVisible(not WH.is_shown(s))        # en Inicio no hay nada que exportar
        self._keys[1].setEnabled(self.env != "edits")          # Mayús+F6 es «Calar la selección» en Edits
        self._bottom(not self.tucked)
        FV.sync(self)                                       # las cabeceras de los paneles y las ventanas sueltas
        self.place()
        FT.sync(self)                                       # las tareas de cada módulo

    def _screen(self, _i: int = 0) -> None:
        """Otra pantalla delante: lo que se abre y se va, se va; y si estaba todo escondido, vuelve."""
        self.close_pop()
        if self.tucked and not self.in_module():
            self.tuck(False)
        self._soon.start()

    def _bottom(self, on: bool) -> None:
        """La barra de abajo de siempre: solo con el marco apagado (o si no hay grupos que la sustituyan)."""
        h = getattr(self.shell, "history_host", None)
        on = on and not self.on
        if h is not None and h.bar.isHidden() == on and getattr(self.shell, "env", ""):
            h.bar.setVisible(on)

    def _borrow(self) -> None:
        """Lo que otros ponen en la fila de menús (agentes, tableta…) se muda al grupo de arriba a la derecha."""
        s = self.shell
        user = getattr(s, "user", None)
        known = {s.menus.menubar, s.menus.input, getattr(s, "ai_mode_seg", None), getattr(s, "ws_label", None),
                 getattr(s, "ws_btn", None), getattr(user, "button", None), getattr(user, "enter_btn", None)}
        for lay in (s.menus.extra, s.menus.layout()):
            for i in reversed(range(lay.count())):
                w = lay.itemAt(i).widget()
                if w is None or w in known or (isinstance(w, QLabel) and not w.text() and w.pixmap().isNull()):
                    continue
                shown = not w.isHidden()
                self._moved.append((w, lay, i, shown))
                self.extras.addWidget(w)
                w.setVisible(shown)
        for w, *_x in self._moved:                         # con el dedo o el lápiz, tan altos como los de al lado
            if hasattr(w, "set_hit"):
                w.set_hit(SB.MIN_HIT.get(self.mode, 0))

    def extras_has(self, w: QWidget) -> bool:
        """¿Es de los que otros ponen (agentes, tableta) y están aquí de prestado?"""
        return any(x is w or x.isAncestorOf(w) for x, _l, _i, _s in self._moved)

    # ------------------------------------------------------------ colocar
    def place(self) -> None:
        if not self.on or not self.mode or self.hushed:
            return
        W, H = self.root.width(), self.root.height()
        band = not self.floats()
        y = (self.d["band"] - self.d["group"]) // 2 if band else EDGE_GAP
        self.top = y + self.d["group"] + 16
        self.low = self.d["group"] + 2 * y                # lo que ocupan los grupos de abajo, con su aire
        deck = FT.here(self)
        if deck is not None:
            self.low = max(self.low, deck.low_need())
        pin = self.pinned() and not self.tucked and W >= PIN_MIN
        cp = self.host.collab_panel if self.host is not None else None
        collab = cp is not None and cp.isVisible() and not self.tucked
        if collab:
            band = True                                   # el panel de Colaboración va entre los grupos de arriba y los de abajo
        strip = 0
        if self.strip_shown() and not self.tucked:        # el trabajo sube: nunca queda debajo de la tira
            strip = self.strip_h() + 8
        self.shell.stack.setMinimumHeight(300 if strip else 400)          # con la tira abierta, lo que ella cuenta (`strip_h`): que no agrande la ventana
        side = self.d["band"] if band and not self.tucked else 0
        warn = self._warn_place(self.d_left(pin), rw=440 if deck is not None else EDGE_GAP)
        self.warn = warn + 8 if warn else 0               # una pantalla del módulo con sus mandos arriba baja lo que ocupa
        if side and warn:                                 # en una pantalla entera, el aviso tiene su franja; sobre un lienzo, flota
            side += warn + 8
        m = (BAR_W + EDGE_GAP + 8 if pin else 0, side, 0, max(side, self.low if strip or collab else 0) + strip)
        if self.col.getContentsMargins() != m:
            self.col.setContentsMargins(*m)
            self.col.activate()                           # ya: el panel de Colaboración se coloca en la zona que queda
        wide = W >= NARROW
        for b in (self.b_view, self.b_mode):
            b.set_compact(not wide)
        pen = self.mode == "pen"
        lefty = pen and self.shell.s.value(HAND_KEY, "right") == "left"
        small = W < SMALL or self.mode in ("pen", "touch")
        for b in (self.b_hist, self.b_keys, self.b_collab):
            b.set_compact(small)
        self.right.layout().invalidate()
        self.right.adjustSize()
        rw = self.right.sizeHint().width()
        self.right.setGeometry(W - EDGE_GAP - rw, y, rw, self.d["group"])
        for w in (self.sep, self.b_name):
            w.setVisible(not self.tucked)
        user = getattr(self.shell, "user", None)
        self.sep_user.setVisible(user is not None and not self.tucked)
        if user is not None:
            z = {"touch": 44, "pen": 38}.get(self.mode, 32)
            user.button.setFixedSize(z + 10, z)
            user.button.setVisible(not self.tucked)
        name = (self.b_name.property("mcName") or ("", ""))[0]
        noted = self.notice.layout().count() > 0
        back = FBK.fit(self, not wide)
        room = max(60, min(420, W - rw - 2 * EDGE_GAP - 190 - (0 if user is None else z + 16) - back - (260 if noted else 0)))
        self.b_name.setMinimumWidth(0)
        self.b_name.setMaximumWidth(16777215)
        self.b_name.set_text(name)
        self.b_name.setFixedWidth(min(room + 56, -(-self.b_name.sizeHint().width() // 24) * 24))       # a saltos: no baila
        lay = self.left.layout()
        lay.invalidate()
        lw = lay.sizeHint().width()
        if FBK.shorten(self, lw):
            lay.invalidate()
            lw = lay.sizeHint().width()
        self.left.setGeometry(EDGE_GAP, y, lw, self.d["group"])
        x = EDGE_GAP + lw + 12
        nw = min(self.notice.sizeHint().width(), W - EDGE_GAP - rw - 12 - x)
        self.notice.setGeometry(x, y, max(40, nw), self.d["group"])
        for g, on in ((self.low_left, self.has_left), (self.low_right, self.host is not None)):
            g.layout().invalidate()
            g.resize(g.sizeHint().width(), self.d["group"])
        lw, rw = self.low_left.width() if self.has_left else -8, self.low_right.width()
        x0, x1 = self.d_left(pin), W - EDGE_GAP - rw
        if pen and lefty:                                 # el lápiz tapa su lado: los dos juntos en el contrario de la mano
            x0 = x1 - lw - 8
        elif pen:
            x1 = x0 + lw + 8
        import assistant_ui as AU
        self.low_right.setProperty(AU.BESIDE, "right" if pen and not lefty else None if lefty and self.has_left else True)
        self.low_left.setProperty(AU.BESIDE, True if lefty and self.has_left else None)
        for g, at, on in ((self.low_left, x0, self.has_left), (self.low_right, x1, self.host is not None)):
            g.move(at, H - y - self.d["group"])
            g.setVisible(on and not self.tucked)
        self.bar.fit(H - self.top - (EDGE_GAP if pin else self.low))      # fijada baja hasta el final: los grupos van a su derecha
        self.bar.move(EDGE_GAP, self.top)
        self._place_pop()
        self.left.show()
        self.right.setVisible(not self.tucked)
        self.notice.setVisible(noted and not self.tucked)
        self.bar.setVisible(pin or self.pop_key in ("p", "env"))
        for g in (self.left, self.right, self.notice, self.low_left, self.low_right, self.bar, self.pop):
            if g is not None:
                g.raise_()
        if self.strip_shown():
            self.host.place()
        if self.host is not None:
            self.host.fit_floating()
            FV.mascot(self)
            self.host._mascot()
        FT.place(self)
        FBK.place_note(self)

    # ------------------------------------------------ los avisos de arriba (`settings_link.NoticeBar`)
    def _warn_place(self, x: int, rw: int) -> int:
        """La barra de avisos, debajo de los grupos de arriba: en su sitio de siempre quedaba tapada por ellos. Su alto, o 0 si no hay ninguno."""
        nb = getattr(self.shell, "notice_bar", None)
        if nb is None:
            return 0
        if not nb.property("mcFloat"):
            self.col.removeWidget(nb)
            nb.setParent(self.root)
            nb.setProperty("mcFloat", True)
            nb.changed.connect(self._soon.start)
            nb.restyle()
        nb.setVisible(nb.cur is not None and not self.tucked)
        if nb.isHidden():
            return 0
        room = self.root.width() - x - rw - 12
        w = min(nb.sizeHint().width() + 4, room)
        h = max(self.d["group"] - 4, nb.layout().heightForWidth(w))
        nb.setGeometry(x + 8 + max(0, (room - 8 - w) // 2), self.top, w, h)
        nb.raise_()
        return h

    def _warn_back(self) -> None:
        nb, s = getattr(self.shell, "notice_bar", None), self.shell
        if nb is None or not nb.property("mcFloat"):
            return
        nb.changed.disconnect(self._soon.start)
        nb.setProperty("mcFloat", False)
        box = s.stack.parentWidget()
        self.col.insertWidget(max(0, self.col.indexOf(box if self.col.indexOf(box) >= 0 else s.stack)), nb)
        nb.restyle()
        nb.setVisible(nb.cur is not None)

    @staticmethod
    def d_left(pin: bool) -> int:
        return EDGE_GAP + BAR_W + 8 if pin else EDGE_GAP

    def _place_pop(self) -> None:
        g = self.pop
        if g is None:
            return
        W, H = self.root.width(), self.root.height()
        w = {"p": MENU_W, "env": MENU_W, "name": NAME_W if W >= SMALL else 810, "view": MENU_W, "mode": 390}[self.pop_key]
        side = BAR_W + 8 if self.pop_key == "name" and self.bar.isVisible() else 0
        g.setFixedWidth(min(w, W - 2 * EDGE_GAP - side))
        g.layout().activate()
        room = H - self.top - (8 if self.pop_key in ("p", "env") else self.low)
        if self.pop_key == "name":                        # alto fijo: al buscar o filtrar no baila
            g.setFixedHeight(min(room, 830))
        else:
            g.setFixedHeight(min(g.layout().totalHeightForWidth(g.width()) if g.layout().hasHeightForWidth()
                                 else g.sizeHint().height(), room))
        x = {"p": EDGE_GAP + BAR_W + 8, "env": EDGE_GAP + BAR_W + 8, "name": EDGE_GAP}.get(self.pop_key)
        if self.pop_key == "name" and self.bar.isVisible():
            x = max(x, EDGE_GAP + BAR_W + 8)              # sin pisar la barra fijada
        if x is None:
            x = W - EDGE_GAP - g.width()
            if self.pop_key == "view":
                x = min(x, self.b_view.mapTo(self.root, QPoint(-96, 0)).x())
        g.move(max(EDGE_GAP, min(x, W - EDGE_GAP - g.width())), self.top)

    # ------------------------------------------------------------ lo que se abre y se va
    def toggle(self, key: str) -> None:
        self.adding = False
        if self.pop_key == key:
            self.close_pop()
        else:
            self.open_pop(key)

    def open_pop(self, key: str) -> None:
        self.close_pop()
        if self.tucked:
            self.tuck(False)
        g = self.pop = Group(self.root, {"p": tr("Menú de PhootFlow"), "env": tr("Entorno"), "name": tr("Tus trabajos"), "view": tr("Vista"),
                                         "mode": tr("Modo")}[key])
        self.pop_key = key
        g.cut = 18
        g.setStyleSheet(qss(self.d))
        v = QVBoxLayout(g)
        v.setContentsMargins(15, 14, 15, 14)
        v.setSpacing(8)
        {"p": self._fill_p, "env": lambda box: self._fill_env(_tall(box)), "name": self._fill_name, "view": self._fill_view, "mode": self._fill_mode}[key](v)
        self.place()
        g.show()
        g.raise_()
        self._mark_on(key, True)
        if key == "name":
            self.works.e_find.setFocus(Qt.PopupFocusReason)

    def close_pop(self) -> None:
        g, self.pop = self.pop, None
        had = g is not None and g.isAncestorOf(QApplication.focusWidget() or g) and QApplication.focusWidget() is not None
        self.pop_key, key = "", self.pop_key
        if g is None:
            return
        if key == "name":
            for sig, fn in ((self.works.ctl.changed, self.works._again), (self.works.ctl.pictured, self.works._pictured)):
                sig.disconnect(fn)
            self.works = None
        g.hide()
        g.shade.deleteLater()
        g.deleteLater()
        anchor = {"p": self.b_p, "env": self.bar.env if self.pinned() else self.b_p, "name": self.b_name, "view": self.b_view, "mode": self.b_mode}[key]
        self._mark_on(key, False)
        if had:
            anchor.setFocus(Qt.OtherFocusReason)
        self.place()

    def _mark_on(self, key: str, on: bool) -> None:
        if key in ("p", "env"):
            _set(self.b_p if key == "p" else self.bar.env, "on", on)
        else:
            {"name": self.b_name, "view": self.b_view, "mode": self.b_mode}[key].set_on(on)

    def _reopen(self, key: str) -> None:
        if self.pop_key == key:
            QTimer.singleShot(0, lambda: self.on and self.pop_key == key and self.open_pop(key))

    def leave(self, fn) -> None:
        """Cierra lo abierto y hace lo pedido."""
        self.close_pop()
        fn()
        self._soon.start()

    def go(self, env: str) -> None:
        """Un módulo de la barra: por la puerta de siempre (dice lo que la licencia no da); si no se entra, sigue
        marcado donde se estaba."""
        self.leave(lambda: self.shell.switch(env))
        for k, b in self.bar.buttons_.items():
            b.setChecked(self.shell.env_btn[k].isChecked())

    def go_home(self) -> None:
        import shell_welcome_host as WH
        self.leave(lambda: WH.home(self.shell))

    def _menu(self, menu: QMenu, by: QWidget) -> None:
        if not menu.property("mcClose"):
            menu.setProperty("mcClose", True)
            menu.triggered.connect(lambda _a: self.on and self.close_pop())
        menu.popup(by.mapToGlobal(QPoint(0, by.height() + 4)))

    def _fill_p(self, v) -> None:
        import shell_wiring as SW
        s = self.shell
        envs = environments()
        v.addWidget(_sec(tr("Entorno")))
        cur = self.environment()
        b = self.c_env = Row(envs[cur]["nombre"], hint="chev", name="mcCombo")
        b.setToolTip(tr("Qué módulos salen en la barra. Lo que tienes abierto sigue abierto."))
        b.clicked.connect(lambda: self.open_pop("env"))
        v.addWidget(b)
        v.addWidget(_sec(tr("Espacio")))
        v.addWidget(self._space_row())
        v.addWidget(_line())
        for text, icon, hint, fn in (
                (tr("Buscar cualquier mando"), "search", "Ctrl+K", s.command_palette),
                (tr("Abrir carpeta…"), "folder", "Ctrl+O", s.open_folder),
                (tr("Esconder los mandos"), "eye_off", "Tab", lambda: self.tuck(True)),
                (tr("Ver todos los atajos"), "info", "", lambda: SW.show_settings(s, "keys"))):
            r = Row(text, icon, hint)
            r.clicked.connect(lambda _=False, fn=fn: self.leave(fn))
            v.addWidget(r)
        v.addWidget(_line())
        v.addWidget(_sec(tr("Menús de siempre")))
        g = QGridLayout()
        g.setSpacing(0)
        self.menu_rows = {}
        for i, a in enumerate(x for x in s.menus.menubar.actions() if x.menu() is not None and x.isVisible()):
            r = Row(a.text().replace("&", ""))
            r.clicked.connect(lambda _=False, a=a, r=r: self._menu(a.menu(), r))
            g.addWidget(r, i // 2, i % 2)
            self.menu_rows[r.full] = r
        v.addLayout(g)
        v.addStretch(1)

    def _space_row(self) -> "Row":
        """El desplegable de los espacios: el de siempre."""
        import shell_wiring as SW
        s, ws = self.shell, self.space()
        c = self.c_space = Row(space_name(ws) if ws else tr("Ninguno"), hint="chev", name="mcCombo")
        _set(c, "on", bool(ws))
        c.color = B.color_of("ws:" + ws) if ws else T.TEXT_STRONG
        m = QMenu(self.pop)
        m.setToolTipsVisible(True)
        m.aboutToShow.connect(lambda: SW.fill_space_menu(s, m))
        c.clicked.connect(lambda: self._menu(m, c))
        return c

    def _fill_env(self, v) -> None:
        """Qué módulos salen en la barra: un entorno (`derechos.ENTORNOS_APP`) o los de un espacio. Los que no existen aún, en gris."""
        cur, ws, self.env_rows = self.environment(), self.space(), {}
        if self.adding:
            self._fill_add(v, cur)
            return
        v.addWidget(_sec(tr("Entorno")))
        for code, e in environments().items():
            name, sub = e["nombre"], " · ".join(SB.NAMES[m] for m in e["modulos"])
            r = self.env_rows[code] = Row(name, sub=sub, name="mcOpen")
            r.color = T.TEXT_STRONG
            _set(r, "on", code == cur and not ws)
            r.clicked.connect(lambda _=False, c=code: self._pick_env(c))
            v.addWidget(r)
        for name in (n for n in SOON if n not in [e["nombre"] for e in environments().values()]):
            r = self.env_rows[name] = Row(name, hint=tr("Próximamente"), name="mcOpen")
            r.high = 40
            r.setEnabled(False)
            v.addWidget(r)
        v.addWidget(_line())
        v.addWidget(_sec(tr("Espacio de trabajo")))
        v.addWidget(self._space_row())
        self._my_spaces(v, cur)
        self.c_back = None
        if ws and self.env != "ws:" + ws:
            b = self.c_back = Row(tr("Ir a {n}").format(n=space_name(ws)), pixmap=space_badge(ws, 22))
            b.clicked.connect(lambda: self.leave(lambda: self.shell.switch("ws:" + ws)))
            v.addWidget(b)
        v.addWidget(_soft(tr("Cambia los módulos de la barra. Lo que tienes abierto sigue abierto.")))
        v.addStretch(1)

    def _my_spaces(self, v, code: str) -> None:
        """D-535: los espacios no vienen con el entorno. Los que has añadido a este, y «Añadir un espacio»."""
        import shell_spaces as SS
        import shell_wiring as SW
        s = self.shell
        mine, more = SS.of_env(s._entitlements(), code, SW._pins(s))
        self.space_rows, self.c_add = {}, None
        for w, _st, _why in mine:
            sid = SS.short_id(w)
            r = self.space_rows[sid] = Row(SS.nice_name(w), pixmap=SS.badge(w, 22))
            r.setToolTip(w.tip)
            _set(r, "on", sid == self.space())
            r.clicked.connect(lambda _=False, i=w.id: self.leave(lambda: SW.choose_space(s, i)))
            if not SS.included(w, code):
                r.setContextMenuPolicy(Qt.CustomContextMenu)
                r.customContextMenuRequested.connect(lambda at, i=w.id, b=r: self._space_menu(i, b, at))
            v.addWidget(r)
        if not more:
            return
        b = self.c_add = Row(tr("Añadir un espacio"), "plus", "chev")
        b.clicked.connect(self._toggle_adding)
        v.addWidget(b)

    def _fill_add(self, v, code: str) -> None:
        """La hoja de «Añadir un espacio»: los de ese entorno que aún no están entre los tuyos."""
        import shell_spaces as SS
        import shell_wiring as SW
        s, self.add_rows = self.shell, {}
        b = self.c_add_back = Row(tr("Volver"), "back")
        b.clicked.connect(self._toggle_adding)
        v.addWidget(b)
        v.addWidget(_line())
        v.addWidget(_sec(tr("Añadir a {n}").format(n=environments()[code]["nombre"])))
        for w, st, why in SS.of_env(s._entitlements(), code, SW._pins(s))[1]:
            r = self.add_rows[SS.short_id(w)] = Row(SS.nice_name(w), sub=tr("Lo tienes: pulsa para añadirlo") if st == "ok" else tr("Aún no está a la venta"),
                                                    pixmap=SS.badge(w, 26, dim=st != "ok"), name="mcOpen")
            r.setToolTip(w.tip if st == "ok" else why)
            r.setEnabled(st == "ok")
            r.clicked.connect(lambda _=False, i=w.id: self._add_space(i))
            v.addWidget(r)
        v.addWidget(_soft(tr("Cada espacio se paga aparte. PhootFlow Completo los trae todos.")))
        v.addStretch(1)

    def _toggle_adding(self) -> None:
        self.adding = not self.adding
        self._reopen("env")

    def _add_space(self, wid: str, on: bool = True) -> None:
        """A tus espacios, o fuera de ellos (sus trabajos no se tocan). Es una sola lista: en los dos entornos en que esté, y en «Espacios»."""
        import shell_wiring as SW
        pins = [p for p in SW._pins(self.shell) if p != wid]
        SW._set_pins(self.shell, pins + [wid] if on else pins)
        self.adding = False
        self._reopen("env")

    def _space_menu(self, wid: str, row, at) -> None:
        m = QMenu(self.pop)
        m.addAction(tr("Quitar de tus espacios"), lambda: self._add_space(wid, False))
        m.exec(row.mapToGlobal(at))

    def _pick_env(self, code: str) -> None:
        import derechos as D
        import entorno_gratuito_ui as EGU
        if code not in D.ENTORNOS_APP or not EGU.pick(self.shell, code, lambda: (self.set_environment(code), self.close_pop())):      # con el gratuito, elegir otro pregunta antes
            self._env_picked(code)

    def _env_picked(self, code: str) -> None:
        import env_choice as EC
        self.shell.s.setValue(EC.ASKED, "1")                # ya lo ha elegido: no se le pregunta al abrir
        self.set_environment(code)
        if self.bar.isVisible() and self.pinned():
            self.close_pop()
        else:
            self.open_pop("p")                            # la barra suelta se ve con su menú: ahí están ya los módulos nuevos

    def opened(self) -> list[tuple[str, str, str, QPixmap | None]]:
        """Lo abierto: (clave, nombre, módulo, dibujo), en el orden en que se ha usado."""
        import shell_wiring as SW
        t = self.shell.tabs
        keys = list(dict.fromkeys([k for k in t.order if k in SB.NAMES] + list(t.tabs)))
        if self.env in SB.NAMES and self.env not in keys:
            keys.append(self.env)
        out = []
        for k in keys:
            if k in SB.NAMES:
                if SW.made(self.shell, k) is None:
                    name = ""                                 # de la ruta guardada, aún sin abrir: no se crea por mirarlo
                else:
                    name = SW._doc_title(self.shell, k) if k != "events" else self.session()
                out.append((k, name or SB.NAMES[k], SB.NAMES[k] if name else tr("Sin nada abierto"),
                            BI.pixmap(k, 26, env=self.opened_in.get(k) or self.shade(k))))
            else:
                out.append((k, t.tabs[k].name.text(), tr("Pantalla"), self._plain(k, t.tabs[k].icon.pixmap())))
        return out

    def _fill_name(self, v) -> None:
        import shell_name as SN
        side = QWidget()
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(4)
        self._fill_open(s)
        self.works = SN.NamePanel(self, side)
        v.addWidget(self.works, 1)

    def _fill_open(self, v) -> None:
        """La columna de la derecha: abiertos ahora, seguir en y empezar."""
        import shell_name as SN
        import shell_wiring as SW
        from actions import bind as AB
        t, env, high = self.shell.tabs, self.env, SN.dims(self.mode)["open"]
        self.open_rows = {}
        rows = self.opened()
        if rows:
            v.addWidget(SN.sec(tr("Abiertos ahora")))
        for k, name, sub, pm in rows:
            r = Row(name, sub="", pixmap=pm, name="mcOpen")
            _set(r, "on", k == t.current)
            r.color, r.high = B.color_of(k, self.opened_in.get(k) or self.shade(k)) if k in SB.NAMES else B.color_of(k), high
            r.setAccessibleName(f"{name} · {sub}")
            r.setToolTip(f"{name}\n{sub}")
            r.clicked.connect(lambda _=False, k=k: self.leave(lambda: t.activated.emit(k)))
            if k in t.tabs:                               # las que ya se podían quitar de la fila de pestañas
                x = _btn("mcX", "", "", tr("Quitar de la lista (no se cierra ni se borra nada)"))
                x.setIcon(B.sign("cerrar", 12))
                x.setToolButtonStyle(Qt.ToolButtonIconOnly)
                x.setAccessibleName(tr("Quitar {n} de la lista").format(n=name))
                x.clicked.connect(lambda _=False, k=k: self._close_tab(k))
                h = QHBoxLayout(r)
                h.setContentsMargins(0, 0, 6, 0)
                h.addStretch(1)
                h.addWidget(x)
                r.right = 30
            v.addWidget(r)
            self.open_rows[k] = r
        self.next_rows = {}

        def flow(*bs):
            w = QWidget()
            f = ui.FlowLayout(w, 6)
            for b in bs:
                f.addWidget(b)
            v.addWidget(w)
        if t.next_keys:
            v.addSpacing(8)
            v.addWidget(SN.sec(tr("Seguir en")))
            for k in t.next_keys:
                b = _btn("mcChip", SW._step_name(k), "" if k in BI.MODULES else "library" if k == "library" else "star", "", 20)
                if k in BI.MODULES:
                    b.setText(" " + b.text())
                    b.setIcon(BI.qicon(k, 20, env=self.shade(k)))
                    b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                b.clicked.connect(lambda _=False, k=k: self.leave(lambda: t.activated.emit(k)))
                self.next_rows[k] = b
            flow(*self.next_rows.values())
        v.addSpacing(8)
        v.addWidget(SN.sec(tr("Empezar")))
        self.c_session = _btn("mcChip", tr("Abrir…") + "   Ctrl+O", "", tr("Elegir una carpeta de fotos"))
        self.c_session.setAccessibleName(tr("Abrir una carpeta"))
        self.c_session.clicked.connect(lambda: self.leave(t.pill.click))
        new = next((f"{env}.{a}" for a in SN.NEW if AB.handler(f"{env}.{a}") is not None), "") if self.in_module() else ""
        self.c_new = _btn("mcChip", tr("Nuevo"), "", tr("Empezar uno nuevo en {m}").format(m=SB.NAMES.get(env, "")))
        self.c_new.clicked.connect(lambda: self.leave(lambda: AB.run(new)))
        flow(*([self.c_session, self.c_new] if new else [self.c_session]))
        v.addStretch(1)

    def _close_tab(self, key: str) -> None:
        tab = self.shell.tabs.tabs.get(key)
        if tab is not None:
            tab.close.click()                             # el × de siempre, con lo que cada módulo le haya puesto
        self._reopen("name")

    def _fill_view(self, v) -> None:
        s = self.shell
        v.addWidget(_sec(tr("Vista")))
        h = QHBoxLayout()
        h.setSpacing(8)
        self.view_cards = {}
        for (k, src), n in zip(s.tabs.view_buttons.items(), (1, 2, 4)):
            b = _btn("mcCard", tr(src.text()), "", src.toolTip())
            b.setIcon(_view_pixmap(n))
            b.setIconSize(QSize(52, 34))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setProperty("tall", True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setCheckable(True)
            b.setChecked(src.isChecked())
            b.color, b.round_ = self.color(self.key()), 11
            b.setEnabled(src.isEnabled())
            b.clicked.connect(lambda _=False, src=src: self.leave(src.click))
            h.addWidget(b, 1)
            self.view_cards[k] = b
        v.addLayout(h)
        deck = FT.here(self)
        if deck is not None and hasattr(deck, "zoom"):
            v.addWidget(_sec(tr("Zoom")))
            h = QHBoxLayout()
            h.setSpacing(8)
            for k, text, tip in (("fit", tr("Encajar"), getattr(deck, "whole", tr("La foto entera"))), ("100", "100 %", tr("Tamaño real")), ("-", "−", tr("Alejar")), ("+", "+", tr("Acercar"))):
                b = _btn("mcCard", text, "", tip)
                b.setProperty("low", True)
                b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                b.clicked.connect(lambda _=False, k=k: deck.zoom(k))
                h.addWidget(b, 1)
            v.addLayout(h)
        marks = deck.view_marks() if deck is not None and hasattr(deck, "view_marks") else []
        if marks:                                             # las casillas del módulo: las mismas, no otras
            v.addWidget(_sec(tr("En la página")))
            g = QGridLayout()
            g.setSpacing(8)
            self.view_marks = {}
            for i, src in enumerate(marks):
                b = _btn("mcCard", tr(src.text()), "", src.toolTip())
                b.setProperty("low", True)
                b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                b.setCheckable(True)
                b.setChecked(src.isChecked())
                b.color, b.round_ = self.color(self.key()), 11
                b.toggled.connect(src.setChecked)
                g.addWidget(b, i // 2, i % 2)
                self.view_marks[src.text()] = b
            v.addLayout(g)
        d = getattr(s, "detach", None)
        if d is not None:
            v.addWidget(_sec(tr("Otras pantallas")))
            cur = d._current()
            if cur and cur not in d.wins:
                import shell_detach as SD
                r = self.c_detach = Row(tr("Abrir {m} en otra pantalla").format(m=SD._names().get(cur, cur)), "monitor")
                r.setEnabled(d.can_detach(cur))
                r.clicked.connect(lambda: self.leave(lambda: d.detach(cur)))
                v.addWidget(r)
                v.addWidget(_soft(tr("O pulsa Ctrl+Mayús+→")))
            text = tr("Ventanas sueltas ({n})").format(n=len(d.wins)) if d.wins else tr("Pantallas y ventanas")
            r = self.c_windows = Row(text, "expand", "chev")
            m = QMenu(self.pop)
            m.aboutToShow.connect(lambda: (m.clear(), d.fill_menu(m)))
            r.clicked.connect(lambda: self._menu(m, r))
            v.addWidget(r)
        v.addStretch(1)

    def _fill_mode(self, v) -> None:
        import ai_mode as AM
        import ai_mode_ui as AMU
        import settings_link as SL
        s = self.shell
        inp = s.menus.input

        def cards(items, cur, pick):
            h = QHBoxLayout()
            h.setSpacing(4)
            out = {}
            for k, text, icon, tip in items:
                b = _btn("mcCard", tr(text), icon, tr(tip), 22)
                b.setText(tr(text))
                b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
                b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                b.setCheckable(True)
                b.setChecked(k == cur)
                b.color, b.round_ = self.color(self.key()), 11
                b.clicked.connect(lambda _=False, k=k: (self.leave(lambda: pick(k))))
                h.addWidget(b, 1)
                out[k] = b
            v.addLayout(h)
            return out

        def link(text, *where):
            b = QPushButton(text)
            b.setObjectName("mcLink")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda: self.leave(lambda: SL.open_settings(*where)))
            v.addWidget(b, 0, Qt.AlignLeft)
        tips = {k: x for k, _t, x in SB.MODES}
        v.addWidget(_sec(tr("Con qué trabajas")))
        self.input_cards = cards(((SB.AUTO, "Automático", "auto" if "auto" in I._P else "spark", "Cambia solo, según uses el ratón, el lápiz o el dedo"),
                                  ("mouse", "Ratón", "cursor", tips["mouse"]), ("pen", "Lápiz", "pen", tips["pen"]),
                                  ("touch", "Táctil", "hand", tips["touch"])), inp.mode, lambda k: inp.set_mode(k, emit=True))
        v.addWidget(_soft(tr("En Automático cambia solo, según lo que uses.")))
        self.hand_cards = {}
        if "pen" in (inp.mode, inp.active):
            v.addWidget(_sec(tr("Con qué mano lo llevas")))
            self.hand_cards = cards((("left", "Izquierda", "hand", "Los mandos de abajo, a la derecha"), ("right", "Derecha", "hand", "Los mandos de abajo, a la izquierda")),
                                    s.s.value(HAND_KEY, "right"), self._hand)
        link(tr("Presión y tableta en Ajustes ›"), "input", "input_mode")
        v.addWidget(_sec(tr("Quién hace el trabajo")))
        cur = AM.get(s.s)
        icons = {AM.MANUAL: "hand", AM.HYBRID: "paw", AM.AUTONOMOUS: "spark"}
        self.ai_cards = cards([(k, n, icons[k], x) for k, n, x in AM.MODES], cur, lambda k: AMU.choose(s, k))
        v.addWidget(_soft(tr(next(x for k, _n, x in AM.MODES if k == cur))))
        link(tr("Lo que la IA puede hacer sola, en Ajustes ›"), "ai", "ai_mode")
        v.addStretch(1)

    def _hand(self, side: str) -> None:
        self.shell.s.setValue(HAND_KEY, side)
        self.refresh()

    # ------------------------------------------------------------ esconder, grupos y teclas
    def tuck(self, on: bool) -> None:
        """Esconder o traer todo. La P se queda (y con ella se vuelve, sin saber la tecla)."""
        if on == self.tucked:
            return
        self.close_pop()
        self.tucked = on
        self._tuck_folds(on)
        self._tuck_low(on)
        self.b_p.setToolTip(tr("Pulsa para traer los mandos (Tab)") if on else tr("Módulos, entorno, espacios y menús"))
        self.refresh()

    def _tuck_low(self, on: bool) -> None:
        """La tira del Historial y Colaboración, igual."""
        h = self.host
        if h is None:
            return
        if on:
            self._lows = (self.strip_shown(), h.collab_panel.isVisible())
        strip, collab = self._lows
        if strip:
            h.show_strip(not on)
            h.bar.btn.setChecked(not on)
        if collab:
            h.show_collab(not on)

    def _tuck_folds(self, on: bool) -> None:
        """Los paneles del módulo se esconden con los mandos y vuelven los que estaban abiertos."""
        if on:
            view = self.shell.made(self.env) if self.in_module() else None
            self._folds = [f for f in getattr(view, "fold_panels", []) if f.enabled and f.is_open()]
        for f in self._folds:
            f.set_open(not on, remember=False)
        if not on:
            self._folds = []

    def groups(self) -> list[Group]:
        return [g for g in (self.left, self.bar, self.pop, self.notice, self.right, self.back_note, *FV.groups(self.shell), *FT.groups(self), self.low_left, self.low_right)
                if g is not None and g.isVisible()]

    def next_group(self, d: int) -> None:
        """F6: de un grupo al siguiente, pasando por la zona de trabajo."""
        gs = [g for g in self.groups() if g.buttons()]
        fw = QApplication.focusWidget()
        i = next((k for k, g in enumerate(gs) if fw is not None and g.isAncestorOf(fw)), -1 if d > 0 else len(gs))
        i += d
        if 0 <= i < len(gs):
            gs[i].buttons()[0].setFocus(Qt.ShortcutFocusReason)
        else:
            w = self.shell.stack.currentWidget()
            (w.focusWidget() or w).setFocus(Qt.ShortcutFocusReason)

    def _arrows(self, e) -> bool:
        """Flechas e Intro dentro de un grupo."""
        fw = QApplication.focusWidget()
        g = next((g for g in self.groups() if fw is not None and g.isAncestorOf(fw)), None)
        if g is None or not isinstance(fw, QAbstractButton):
            return False
        k = e.key()
        if k in (Qt.Key_Return, Qt.Key_Enter):
            fw.click()
            return True
        step = {Qt.Key_Right: 1, Qt.Key_Down: 1, Qt.Key_Left: -1, Qt.Key_Up: -1}.get(k)
        bs = g.buttons()
        if step is None or fw not in bs:
            return False
        bs[(bs.index(fw) + step) % len(bs)].setFocus(Qt.TabFocusReason)
        return True

    def _tab(self, obj, e) -> bool:
        """Tab (tecla pedida por la ventana): True si es del marco. Al escribir es del campo; si el lienzo la quiere
        (una medida en Vector, cambiar de plano en Forms), del lienzo."""
        import fold_panel as FP
        self._canvas_tab = True
        if FP._is_text(obj) or FP._is_text(QApplication.focusWidget()):
            e.accept()                                    # del campo: que ningún atajo de los módulos se la quede
            return True
        if self.works is not None and self.works.isAncestorOf(QApplication.focusWidget() or self.root):
            e.accept()                                    # en los trabajos, Tab pasa a los filtros y a la columna de la derecha
            return True
        if not self.in_module():
            return False
        e.ignore()
        obj.event(e)
        if e.isAccepted():
            return True
        self._canvas_tab = False
        self.tuck(not self.tucked)
        e.accept()
        return True

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.Resize and obj is self.root:
            self.place()
        elif t in (QEvent.Show, QEvent.Hide) and self.host is not None and obj in (self.host.strip, self.host.collab_panel):
            self._soon.start()                            # el trabajo se aparta, o vuelve
        elif t == QEvent.MouseButtonPress and self.pop is not None and isinstance(obj, QWidget):
            if obj.window() is self.shell and not any(g is obj or g.isAncestorOf(obj) for g in (self.pop, self.left, self.right, self.bar)):
                self.close_pop()                          # tocar fuera lo cierra (y el toque llega a donde iba)
        elif t in (QEvent.ShortcutOverride, QEvent.KeyPress) and isinstance(obj, QWidget) and obj.window() is self.shell \
                and QApplication.activePopupWidget() is None:
            key, mod = e.key(), e.modifiers() & ~Qt.KeypadModifier
            if key == Qt.Key_Tab and not mod:
                if t == QEvent.ShortcutOverride:
                    return self._tab(obj, e)
                return not self._canvas_tab               # la pulsación que ya ha hecho lo suyo no mueve el foco
            if key == Qt.Key_Escape and not mod and self.pop is not None:
                if t == QEvent.KeyPress and not (self.works is not None and self.works.escape()):
                    self.close_pop()
                e.accept()
                return True
            if t == QEvent.KeyPress and not mod:
                return self._arrows(e)
        elif t == QEvent.Polish and isinstance(obj, (QDialog, QMenu)):
            import shell_inside_old as OLD
            OLD.ask(obj)                                 # avisos, preguntas y menús, con la cara del marco
        return False

    # ------------------------------------------------------------ dibujos
    @staticmethod
    @T.picture
    def _mark() -> QPixmap:
        """La P real y la flecha de «se abre»."""
        import marca_app as MA
        pm = QPixmap(92, 56)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        m = QPixmap(MA.mark())
        if not m.isNull():
            m = m.scaled(56, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawPixmap(0, (56 - m.height()) // 2, m)
        p.drawPixmap(QRect(66, 17, 22, 22), B.sign("abrir", 11))
        p.end()
        pm.setDevicePixelRatio(2)
        return pm

    def _face(self) -> QPixmap | None:
        """La cara de la mascota elegida (de su imagen quieta), 25 × 25 con las esquinas de 7."""
        import mascots as MS
        m = MS.get(getattr(getattr(self.shell, "assistant", None), "cfg", "") or "", MS.chosen(self.shell.s))
        im = QImage(m.still) if m is not None and m.still else QImage()
        if im.isNull():
            return None
        box = QRegion(QBitmap.fromImage(im.createAlphaMask())).boundingRect() if im.hasAlphaChannel() else im.rect()
        side = min(box.width(), round(box.height() * .52))
        head = im.copy(QRect(box.center().x() - side // 2, box.top(), side, side))
        pm = QPixmap(50, 50)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, 50, 50), 14, 14)
        p.setClipPath(path)
        p.drawImage(QRectF(0, 0, 50, 50), head)
        p.end()
        return pm

    @staticmethod
    def _mode_icon(eff: str, ai: str, face: QPixmap | None = None) -> QPixmap:
        """Con qué se trabaja y quién lo hace, los dos dibujos juntos."""
        pm = QPixmap(98, 50)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(QRect(0, 8, 34, 34), B.sign({"pen": "lapiz", "touch": "dedo"}.get(eff, "raton"), 17))
        if ai == "hybrid" and face is not None:
            p.drawPixmap(QRect(48, 0, 50, 50), face)
        else:
            p.drawPixmap(QRect(54, 6, 38, 38), B.sign("mano" if ai != "autonomous" else "encargo", 19))
        p.end()
        pm.setDevicePixelRatio(2)
        return pm


# ---------------------------------------------------------------- enganche
def install(shell) -> Frame:
    """Lo llama `shell_wiring` con la zona de trabajo ya creada. Apagado no hace nada más."""
    f = shell.frame_c = Frame(shell)
    if wanted(shell.s):
        f.set_on(True)
    import shell_theme as ST
    ST.install(shell)
    return f


def set_on(shell, on: bool) -> None:
    """Enciende o apaga el marco nuevo y lo recuerda."""
    shell.s.setValue(KEY, bool(on))
    shell.frame_c.set_on(bool(on))
    b = getattr(getattr(shell, "settings_screen", None), "w_marco", None)      # Ajustes › General, aunque se cambie desde el menú
    if b is not None and b.isChecked() != bool(on):
        b.setChecked(bool(on))


import shell_frame_tasks as FT  # noqa: E402  (al final: usa los grupos y las medidas de aquí)
