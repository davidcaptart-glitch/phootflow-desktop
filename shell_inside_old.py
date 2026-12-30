"""Una pantalla o un diálogo de antes, con la cara de la dirección C. La pieza TRADUCE su hoja de estilo; no toca qué hace ni dónde está cada cosa.

`wear(w)` en la pantalla (al final de su `__init__`): con el marco encendido la viste con la letra, las medidas y el color del módulo que se ve;
apagado no hace nada. Se repasa sola cada vez que se enseña, así que vale también para lo que no se cierra (Ajustes, Library, un espacio).

Qué cambia al traducir (`modern`): el magenta y el violeta pasan al color del módulo, con letra oscura encima si el fondo va lleno; la letra es la
nueva y nunca por debajo de 13; los rótulos en mayúsculas espaciadas pasan a títulos normales; botones y campos, a 34 de alto y esquinas de 9.
Lo que se pinta con código (un icono, una barra) lo cambia su clase en `retone(tono)`, si lo tiene. Un botón que de verdad exporta sigue magenta:
`w.setProperty("exports", True)`.

El color y la forma son de `shell_inside` y `shell_buttons` (NORMAS_C.md §2 bis y §3)."""
from __future__ import annotations

import functools
import re
import weakref

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QAbstractSpinBox, QComboBox, QColorDialog, QDateTimeEdit, QDialog, QFormLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QProgressDialog, QPushButton,
                               QScrollArea, QStyle, QStyledItemDelegate, QStyleOptionFrame, QStyleOptionViewItem, QTableView, QTableWidget, QToolTip, QWidget)

import shell_buttons as B
import shell_inside as IN
import theme as T

PINKS = ("#F50D8A", "#FF3DA3", "#C90A71", "#FF6BB0", "#FF2E9E", "#FF8CC6")          # el magenta de antes y sus vecinos
VIOLETS = ("#7B2FF7", "#9150FF", "#B886FF", "#9B6BFF")
THEME_FIXED = ("PINKS", "VIOLETS")


def _hexes() -> re.Pattern:
    """Los de antes, escritos a mano, y los del tema de ahora (las pantallas que se cargan después piden alguno más)."""
    return _pattern(T.THEME["id"], len(T._rows))


@functools.lru_cache(maxsize=8)
def _pattern(_tid: str, _n: int) -> re.Pattern:
    return re.compile("|".join(PINKS + VIOLETS + T.alike("ACCENT", "ACCENT_FILL", "ACCENT_HOVER", "ACCENT_PRESS", "VIOLET", "VIOLET_LIGHT")), re.I)


TINTS = re.compile("#(?:24102b|3a1030|2a1233|2a0d24|1d0f22|1a0b1c|120b22)", re.I)                    # el velo magenta sobre negro de lo elegido, escrito a mano

def _new_colors(was: str, _now: str) -> None:
    """Al cambiar entre noche y día: lo que cada pantalla guarda de cómo venía, con los colores de ahora, y su hoja, hecha otra vez desde ahí."""
    import shiboken6
    import theme_live as TL
    TL.after(_tint)
    for k in list(KEPT):
        if shiboken6.isValid(k) and shiboken6.isValid(k.w) and k.now is not None:
            tone, mode = k.now = T.moved(k.now[0], was), k.now[1]
            k.was = {c: T.moved(css, was) for c, css in k.was.items() if shiboken6.isValid(c)}
            for c, css in k.was.items():
                TL.instead(c, lambda c=c, css=css, k=k: c.setStyleSheet((sheet(*k.now) if c is k.w else "") + modern(css, *k.now) + k.tall.get(c, "")))
            for pics in (k.icons, k.boxes):                 # los dibujos teñidos: el suyo, que ya se sabe rehacer, y se tiñe al repasarla
                for c, (own, _x) in list(pics.items()):
                    if shiboken6.isValid(c):
                        c.setIcon(own)
                        if pics is k.boxes:
                            c.toggled.disconnect(k._box)
                pics.clear()


def _tint(*_a) -> None:
    """Con todo ya cambiado: los dibujos de los botones, en su tinta antes de que se vean. Su repaso espera a que se repinte todo, y salían grises un momento."""
    import shiboken6
    for k in list(KEPT):
        if shiboken6.isValid(k) and shiboken6.isValid(k.w) and k.now is not None:
            k.fresh()


T.on_change(_new_colors)


def _veils() -> re.Pattern:
    """Los velos del magenta y del violeta: los de antes, escritos a mano, y los del tema de ahora."""
    return _veil_pattern(T.THEME["id"], len(T._rows))


@functools.lru_cache(maxsize=8)
def _veil_pattern(_tid: str, _n: int) -> re.Pattern:
    rgb = {(245, 13, 138), (123, 47, 247), *(QColor(c).getRgb()[:3] for c in T.alike("ACCENT", "VIOLET"))}
    return re.compile(r"rgba\(\s*(?:%s)\s*,\s*([\d.]+%%?)\s*\)" % "|".join(r"\s*,\s*".join(map(str, c)) for c in sorted(rgb)))
_GRAD = re.compile(r"qlineargradient\([^()]*(?:\([^()]*\)[^()]*)*\)")
_SIZE = re.compile(r"font-size:\s*([\d.]+)(pt|px)")
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_WHITE = re.compile(r"(?<![-\w])color:\s*(?:white|#fff(?:fff)?|#f5f6fa)", re.I)
_ACRONYMS = {"ia", "xmp", "zip", "raw", "lut", "jpg", "png", "pdf", "svg", "dxf", "dtf", "3d", "2d", "b/n", "cmyk", "rgb", "icc", "qr", "sku", "html", "hdr", "uv", "insights",
             "sat", "pc", "id", "url", "csv", "epub", "gif", "mp4", "usb", "glb", "stl", "obj", "rip", "ppp", "cnc", "grbl", "dcp", "nif", "kb", "mb", "gb", "tb"}
_NAMES = {"events", "studio", "edits", "graphics", "vector", "fashion", "flow", "library", "academy", "forms", "sculpt", "render", "video", "motion", "music", "podcast", "compose", "phootflow",
          "drive", "google", "lightroom", "photoshop"}


def _size(m) -> str:
    """12 y menos era el texto normal de antes: hoy 14; lo que era grande crece igual."""
    px = float(m[1]) * (4 / 3 if m[2] == "pt" else 1)
    return f"font-size: {13 if px < 11 else 14 if px < 12.8 else 15 if px < 15 else 19 if px < 19 else round(px)}px"


def _full(block: str, tone: str) -> bool:
    """El fondo va lleno del color del módulo (no un velo)."""
    m = re.search(r"background(?:-color)?:\s*([^;]+)", block)
    return bool(m) and tone.lower() in m[1].lower() and "rgba" not in m[1]


@functools.lru_cache(maxsize=512)
def modern(css: str, tone: str, mode: str = "mouse") -> str:
    """La hoja de una pantalla de antes, con las letras, medidas y colores de ahora. Una hoja sin selectores («color: red») vale también."""
    hit = IN.HIT.get(mode, 34)
    r, g, b, _a = QColor(tone).getRgb()
    veil = f"rgba({r}, {g}, {b}, "

    def body(sel: str, block: str) -> str:
        if "#chip:checked" in sel and "background" in block:               # la opción elegida de un espacio: llena de su color, como en los módulos
            return f" background: {tone}; border: 1px solid {tone}; color: {B.on_fill(tone)}; "
        def grad(m):
            s = m[0]
            if _veils().search(s):
                return veil + (_veils().search(s)[1]) + ")"
            if _hexes().search(s) and "transparent" in s:                     # un reflejo que se apaga, no un relleno
                return veil + ".16)"
            return tone if _hexes().search(s) else s
        block = TINTS.sub(veil + ".2)", _GRAD.sub(grad, block))
        block = _veils().sub(lambda m: veil + m[1] + ")", _hexes().sub(tone, block))
        block = re.sub(rf"(?<![-\w])color:\s*{tone}", f"color: {B.tone_of(tone)}", block, flags=re.I)      # escrito, no relleno: de día, el tono oscuro
        caps = "letter-spacing" in block and "QPushButton" not in sel
        block = re.sub(r"letter-spacing:[^;}]*", "letter-spacing: 0px", _SIZE.sub(_size, block))
        if caps:
            block = re.sub(r"(?<![-\w])color:[^;]*;?", "", re.sub(r"font-(?:size|weight):[^;]*;?", "", block))
            block += f" {T.ui_css(T.UI_TITLE)} font-size: 14px; font-weight: 600; padding-top: 3px; qproperty-indent: 0; color: {T.TEXT_SOFT};"
        elif "font-size: 19px" in block or re.search(r"font-size: (?:2\d|3\d)px", block):
            block += f" {T.ui_css(T.UI_TITLE)} font-weight: 600;"
        if _full(block, tone):
            block = _WHITE.sub(f"color: {B.on_fill(tone)}", block)
            if not re.search(r"(?<![-\w])color:", block) and "Button" in sel:
                block += f" color: {B.on_fill(tone)};"
        if re.search(r"Button|LineEdit|ComboBox|SpinBox", sel) and "::" not in sel:
            block = re.sub(r"border-radius:\s*(?:[4-9]|1\d)px", "border-radius: 9px", block)
            for k in ("min-height", "max-height"):
                block = re.sub(k + r":\s*(\d+)px", lambda m, k=k: f"{k}: {max(int(m[1]), hit - 2) if int(m[1]) >= 18 else int(m[1])}px", block)
        # lo gris sobre negro que no se lee: un punto más claro
        block = re.sub(rf"(?<![-\w])color:\s*{T.MUTED}", f"color: {T.TEXT_SOFT}", block, flags=re.I)
        block = re.sub(rf"(?<![-\w])color:\s*{T.FAINT}", f"color: {T.MUTED}", block, flags=re.I)
        # la muestra de un color era el borde izquierdo del botón: con la esquina redonda se salía
        return re.sub(r"(border-left:\s*1\dpx solid #\w+)", r"\1; border-top-left-radius: 0px; border-bottom-left-radius: 0px; padding-left: 8px", block)

    if "{" not in css:
        return body("", css)
    return _RULE.sub(lambda m: m[1] + "{" + body(m[1], m[2]) + "}", re.sub(r"/\*.*?\*/", "", css, flags=re.S))


def sentence(s: str) -> str:
    """«CÓMO LO VERÁ EL CLIENTE» → «Cómo lo verá el cliente», respetando siglas y nombres."""
    if not s.isupper() or len(s) < 3:
        return s

    def word(w: str, first: bool) -> str:
        bare = w.strip(".,:;()«»¿?¡!·…").lower()
        if bare in _ACRONYMS or any(c.isdigit() for c in bare):
            return w
        low = w.lower()
        if bare == "phootflow":
            return low.replace("phootflow", "PhootFlow")
        if first or bare in _NAMES:
            i = next((i for i, c in enumerate(low) if c.isalpha()), 0)
            return low[:i] + low[i:i + 1].upper() + low[i + 1:]
        return low
    return " ".join(word(w, i == 0) for i, w in enumerate(s.split(" ")))


def _names(tone: str, mode: str) -> str:
    """Lo que la traducción no puede saber: cómo son ahora los botones, campos y listas con los nombres de siempre."""
    px = {"touch": 17, "pen": 16}.get(mode, 15)
    hit, knob = IN.HIT.get(mode, 34), 24 if mode == "touch" else 16
    text = T.ui_css(T.UI_TEXT)
    veil = "rgba(%d, %d, %d, .16)" % QColor(tone).getRgb()[:3]
    return f"""
QDialog {{ background: {T.SURFACE}; }}
* {{ {text} }}
QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit, QDateTimeEdit, QFontComboBox {{ {text} font-size: {px}px; min-height: {hit - 2}px; padding: 0 8px; border: 1px solid {T.EDGE_HOVER};
    border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; selection-background-color: {tone}; selection-color: {B.on_fill(tone)}; }}
QAbstractSpinBox QLineEdit, QAbstractSpinBox QLineEdit:focus {{ min-height: 0; border: 0; padding: 0; background: transparent; }}
QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QTimeEdit:focus {{ border-color: {T.TEXT_STRONG}; }}
QPlainTextEdit, QTextEdit {{ {text} font-size: 15px; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; background: {T.SURFACE_2}; color: {T.TEXT_STRONG};
    selection-background-color: {tone}; selection-color: {B.on_fill(tone)}; }}
QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {T.TEXT_STRONG}; }}
QLabel#muted, QLabel#meta, QLabel#version, QLabel#empty {{ font-size: 14px; color: {T.TEXT_SOFT}; }}
QLabel#faint {{ font-size: 14px; color: {T.MUTED}; }}
QLabel#h1 {{ {T.ui_css(T.UI_TITLE)} font-size: 19px; font-weight: 600; padding-top: 4px; qproperty-indent: 0; }}
QPushButton#primary, QPushButton#stepNext {{ min-height: {hit - 2}px; padding: 0 16px; border: 1px solid {tone}; border-radius: 9px; background: {tone}; color: {B.on_fill(tone)}; font-weight: 700; }}
QPushButton#primary:hover, QPushButton#stepNext:hover {{ background: {QColor(tone).lighter(112).name()}; }}
QPushButton#primary:focus {{ border: 2px solid {T.TEXT_STRONG}; }}
QPushButton#primary:disabled {{ background: {T.SURFACE_2}; border-color: {T.EDGE}; color: {T.MUTED}; }}
QDialogButtonBox QPushButton {{ padding: 0 16px; font-weight: 600; }}
QDialogButtonBox QPushButton:default {{ background: {tone}; border-color: {tone}; color: {B.on_fill(tone)}; }}
QDialogButtonBox QPushButton:default:disabled {{ background: {T.SURFACE_2}; border-color: {T.EDGE}; color: {T.MUTED}; }}
QPushButton#primary[exports="true"]:enabled, QPushButton#primary[exports="true"]:enabled:hover, QDialogButtonBox QPushButton[exports="true"]:enabled {{
    background: {T.ACCENT_FILL}; border-color: {T.ACCENT_FILL}; color: white; }}
QPushButton#ghost {{ background: transparent; border-color: {T.EDGE_HOVER}; }}
QPushButton#ghost:hover, QPushButton#flat:hover {{ background: {T.SURFACE_3}; }}
QPushButton#ghost:checked {{ background: {tone}; border-color: {tone}; }}
QPushButton#flat {{ background: transparent; border-color: transparent; color: {T.TEXT_SOFT}; padding: 0 6px; }}
QPushButton#flat:checked {{ color: {B.ink_of(tone)}; }}
QPushButton#step, QPushButton#stepDone {{ min-height: {hit - 2}px; font-size: {px - 1}px; font-weight: 500; padding: 0 9px; }}
QPushButton#small {{ min-height: {hit - 6}px; padding: 0 9px; }}
QPushButton:checked {{ font-weight: 500; }}
QPushButton#seg {{ min-height: {hit - 6}px; border: 0; border-radius: 7px; background: transparent; color: {T.TEXT_SOFT}; padding: 0 11px; font-weight: 600; }}
QPushButton#seg:checked, QPushButton#chip:checked, QCheckBox#chip:checked {{ background: {tone}; border-color: {tone}; color: {B.on_fill(tone)}; }}
QFrame#segBar {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; }}
QPushButton#chip, QCheckBox#chip {{ {text} font-size: 14px; min-height: {hit - 6}px; padding: 0 11px; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; background: {T.SURFACE_3};
    color: {T.TEXT_STRONG}; font-weight: 600; }}
QPushButton#chip:hover, QCheckBox#chip:hover {{ background: {T.SURFACE_4}; }}
QPushButton#chip:checked:hover {{ background: {tone}; }}
QPushButton#chip:disabled {{ color: {T.MUTED}; background: {T.SURFACE_2}; border-color: {T.EDGE}; }}
QPushButton#iconBtn, QToolButton#iconBtn {{ min-width: {hit - 12}px; min-height: {hit - 12}px; padding: 4px; border: 1px solid transparent; border-radius: 9px; background: transparent; }}
QPushButton#iconBtn:hover, QToolButton#iconBtn:hover {{ background: {T.SURFACE_3}; }}
QPushButton#iconBtn:checked, QToolButton#iconBtn:checked, QToolButton#personChip:checked {{ background: {veil}; border-color: {B.tone_of(tone)}; }}
QListWidget::item:selected {{ background: {T.SURFACE_3}; }}
QAbstractItemView::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1px solid {T.MUTED}; background: {T.SURFACE_2}; }}
QAbstractItemView::indicator:checked {{ background: {tone}; border-color: {tone}; image: url("{IN.tick(tone)}"); }}
QTabBar::tab {{ {text} font-size: 15px; min-height: {hit - 6}px; padding: 0 12px; color: {T.TEXT_SOFT}; }}
QTabBar::tab:selected {{ color: {T.TEXT_STRONG}; border-bottom: 2px solid {B.tone_of(tone)}; }}
QTableWidget, QTableView, QTreeView {{ {text} font-size: 14px; border-color: {T.EDGE}; selection-background-color: {veil}; }}
QTreeView::item {{ min-height: {hit - 10}px; }}
QHeaderView::section {{ {text} font-size: 14px; color: {T.TEXT_SOFT}; }}
QProgressBar {{ background: {T.SURFACE_3}; max-height: 6px; border-radius: 3px; }}
QProgressBar::chunk {{ background: {B.tone_of(tone)}; border-radius: 3px; }}
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {T.EDGE_HOVER}; }}
QSlider:horizontal {{ min-height: {knob + 4}px; }}
QSlider::handle:horizontal {{ width: {knob}px; height: {knob}px; margin: -{knob // 2 - 2}px 0; border-radius: {knob // 2 - 2}px; background: {T.TEXT_STRONG}; }}
QToolTip {{ {text} font-size: 14px; }}
"""


@functools.lru_cache(maxsize=32)
def sheet(tone: str, mode: str) -> str:
    return modern(T.QSS, tone, mode).replace("QMainWindow, QDialog", "QDialog") + IN.css(tone, mode) + _names(tone, mode)


def _own(w: QWidget, name: str):
    """Lo que lleva apuntado el propio widget. Sin `getattr`: Ajustes rellena sus catorce secciones si se le pregunta por algo que no tiene."""
    return getattr(w, "__dict__", {}).get(name)


def frame_of(w: QWidget | None):
    """El marco nuevo encendido de la ventana de la que cuelga (un diálogo es su propia ventana: se sube por su padre)."""
    while w is not None:
        fc = _own(w, "frame_c")
        if fc is not None:
            return fc if fc.on else None
        w = w.parentWidget() or _own(w, "dressed_by")           # una ventana suelta (Referencias flotante): por su panel
    return None


def look_of(w: QWidget, key: str = "") -> tuple[str, str] | None:
    """(color, modo) con los que va; None = el marco está apagado."""
    fc = frame_of(w)
    if fc is None:
        return None
    return fc.color(key or fc.key()), fc.mode or "mouse"


def _dark(ic: QIcon, size, tone: str) -> QIcon:
    """El mismo dibujo en la tinta que se lee sobre el color del módulo."""
    pm = ic.pixmap(size)
    p = QPainter(pm)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(pm.rect(), QColor(B.on_fill(tone)))
    p.end()
    out = QIcon(pm)
    out.addPixmap(ic.pixmap(size, QIcon.Disabled), QIcon.Disabled)
    return out


def _lit(ic: QIcon, size, tone: str) -> QIcon:
    """Un botón que se marca: su dibujo marcado, en el color del módulo (`icons.icon` lo pinta en magenta)."""
    out = QIcon(ic)
    pm = ic.pixmap(size, QIcon.Normal, QIcon.On)
    p = QPainter(pm)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(pm.rect(), QColor(tone))
    p.end()
    for mode in (QIcon.Normal, QIcon.Active, QIcon.Selected):
        out.addPixmap(pm, mode, QIcon.On)
    return out


def _exports(b: QPushButton) -> bool:
    """El botón principal que dice «Exportar…» exporta: el único que sigue en magenta."""
    import settings_link as SL
    return QAbstractButton.text(b).replace("&", "").strip().startswith(SL.tr("Exportar")) and (b.objectName() in ("primary", "stepNext") or b.isDefault())      # `QAbstractButton.text`: hay tarjetas que llaman `text` a su etiqueta


class Columns(QStyledItemDelegate):
    """Una lista de «qué hace ⇥ su tecla»: el nombre a la izquierda y la tecla a la derecha. Con el tabulador, cada una caía en un sitio."""

    def paint(self, p, opt, ix):
        a, _t, b = str(ix.data() or "").partition("\t")
        o = QStyleOptionViewItem(opt)
        self.initStyleOption(o, ix)
        o.text = ""
        o.widget.style().drawControl(QStyle.CE_ItemViewItem, o, p, o.widget)
        r = opt.rect.adjusted(10, 0, -10, 0)
        p.setFont(o.font)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, a)
        p.setPen(QColor(T.TEXT_SOFT))
        p.drawText(r, Qt.AlignVCenter | Qt.AlignRight, b)

    def sizeHint(self, opt, ix):
        s = super().sizeHint(opt, ix)
        a, _t, b = str(ix.data() or "").partition("\t")
        return QSize(opt.fontMetrics.horizontalAdvance(a + b) + 56, max(s.height(), 26))


def _pink(ic: QIcon, size) -> bool:
    """¿El dibujo marcado es el magenta de siempre? Uno con sus propios colores no se toca."""
    im = ic.pixmap(size, QIcon.Normal, QIcon.On).toImage()
    seen = [im.pixelColor(x, y) for x in range(im.width()) for y in range(im.height())]
    seen = [c for c in seen if c.alpha() > 200]
    own = [QColor(T.ACCENT), QColor(T.ACCENT_HOVER)]
    near = sum(any(abs(c.red() - o.red()) + abs(c.green() - o.green()) + abs(c.blue() - o.blue()) < 40 for o in own) for c in seen)
    return bool(seen) and near > len(seen) * .8 and len(seen) < im.width() * im.height() * .5      # un círculo lleno no es un trazo: su dibujo se perdía


class _Long(QObject):
    """Un campo con un nombre que no cabe: sin escribir en él, enseña el principio y «…», y el nombre entero al pasar por encima. Al pulsarlo, el campo de siempre."""

    @staticmethod
    def room(c: QLineEdit):
        o = QStyleOptionFrame()
        c.initStyleOption(o)
        m = c.textMargins()
        return o, c.style().subElementRect(QStyle.SE_LineEditContents, o, c).adjusted(m.left() + 2, m.top(), -m.right() - 2, -m.bottom())

    def cut(self, c) -> bool:
        return bool(c.text()) and not c.hasFocus() and c.echoMode() == QLineEdit.Normal and bool(tone(c, "")) \
            and c.fontMetrics().horizontalAdvance(c.text()) > self.room(c)[1].width()

    def eventFilter(self, c, e):      # noqa: N802
        t = e.type()
        if t not in (QEvent.Paint, QEvent.ToolTip) or not isinstance(c, QLineEdit) or not self.cut(c):
            return False
        if t == QEvent.ToolTip:
            QToolTip.showText(e.globalPos(), "\n".join(x for x in (c.text(), c.toolTip()) if x), c)
            return True
        o, r = self.room(c)
        p = QPainter(c)
        c.style().drawPrimitive(QStyle.PE_PanelLineEdit, o, p, c)
        p.setFont(c.font())
        p.setPen(c.palette().color(QPalette.Text))
        p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, c.fontMetrics().elidedText(c.text(), Qt.ElideRight, r.width()))
        p.end()
        return True


_LONG = _Long()
KEPT: "weakref.WeakSet" = weakref.WeakSet()


class _Keeper(QObject):
    """Mientras viva la pantalla: la repasa al enseñarse, y viste lo que se le añade después."""

    def __init__(self, w: QWidget, key: str):
        super().__init__(w)
        self.w, self.key, self.now, self.was, self.words, self.icons, self.pads, self.cols, self.seen = w, key, None, {}, {}, {}, {}, {}, set()
        self.boxes: dict = {}                    # casillas-chip: (su dibujo, en tinta)
        self.heads: list = []
        self.tall, self.narrow = {}, {}
        self.soon = QTimer(self, singleShot=True, interval=0)            # lo que llega o cambia después se viste en el mismo respiro
        self.soon.timeout.connect(lambda: self.now is not None and self.fresh())
        self.late = QTimer(self, singleShot=True, interval=0)            # al enseñarse, el Shell aún no ha dicho de quién es (venía de Módulos o de Ajustes)
        self.late.timeout.connect(self.sync)
        w.installEventFilter(self)
        self.sync()

    def eventFilter(self, _o, e):     # noqa: N802
        if e.type() == QEvent.Show:
            self.sync()
            self.late.start()
            if _o is self.w and self.now is not None:
                fit(self.w)
        elif self.now is not None and e.type() in (QEvent.StyleChange, QEvent.LayoutRequest):
            self.soon.start()
        return False

    def _box(self, on: bool, c=None) -> None:
        """El dibujo de una casilla-chip: Qt pinta siempre el de «apagada»; llena de color, va en tinta."""
        c = c or self.sender()
        pair = self.boxes.get(c)
        if pair and c.icon().cacheKey() != pair[bool(on)].cacheKey():
            c.setIcon(pair[bool(on)])

    def sync(self) -> None:
        new = look_of(self.w, self.key)
        if new != self.now:
            if self.now is not None:
                self._off()
            self.now = new
            if new is not None:
                self.was[self.w] = self.w.styleSheet()
                self.w.setProperty("inTone", new[0])
                self.w.setProperty("inMode", new[1])
                self.w.setStyleSheet(sheet(*new) + modern(self.was[self.w], *new))
        if new is not None:
            self.fresh()

    def _labels(self, h: int) -> None:
        """El nombre de cada campo, a la altura del centro de su campo (Qt lo deja arriba)."""
        for f in self.w.findChildren(QFormLayout):
            for i in range(f.rowCount()):
                a, b = f.itemAt(i, QFormLayout.LabelRole), f.itemAt(i, QFormLayout.FieldRole)
                if a and b and a.widget() and (isinstance(b.widget(), (QComboBox, QLineEdit, QAbstractSpinBox, QPushButton)) or b.layout() is not None and b.sizeHint().height() < h * 1.4):
                    a.widget().setMinimumHeight(h)

    def _mine(self) -> list[QWidget]:
        """Lo de dentro, menos lo que ya va vestido por su cuenta (Referencias dentro de un módulo): dos a la vez no acababan nunca. Los menús tampoco:
        los viste `menu`, y vestidos dos veces salían con la letra de los títulos."""
        kids = [c for c in self.w.findChildren(QWidget) if not isinstance(c, QMenu)]
        own = {c for c in kids if _own(c, "_in_old") is not None}
        if not own:
            return kids
        out = []
        for c in kids:
            p = c
            while p is not self.w and p is not None and p not in own:
                p = p.parentWidget()
            if p is self.w:
                out.append(c)
        return out

    def fresh(self) -> None:
        """Los de dentro que traen su propia hoja, rótulos en mayúsculas o algo pintado con código."""
        import theme_live as TL
        tone, mode = self.now
        self._labels(IN.HIT.get(mode, 34))
        for c in [self.w, *self._mine()]:
            if TL.pending(c):                               # a medio pasar de noche a día: vestirla ahora la vestía dos veces
                continue
            css = c.styleSheet() if c is not self.w else ""
            if isinstance(c, QPushButton) and c not in self.tall and not QAbstractButton.text(c):             # una tarjeta que es un botón: su alto, no el de un botón
                high = max(c.maximumHeight() if c.maximumHeight() < 1000 else 0, c.layout().minimumSize().height() if c.layout() is not None else 0)
                if high > IN.HIT.get(mode, 34) + 8:
                    self.tall[c] = f" QPushButton {{ min-height: {high - 2}px; padding-top: 0; padding-bottom: 0; }}" if "{" in css or not css else f"; min-height: {high - 2}px"
                    self.was.setdefault(c, css)
                    c.setStyleSheet(modern(css, tone, mode) + self.tall[c])
                    css = ""
            if css and c.property("inTone") is None and (c not in self.was or css != modern(self.was[c], tone, mode) + self.tall.get(c, "")):
                self.was[c] = css
                c.setStyleSheet(modern(css, tone, mode) + self.tall.get(c, ""))
                self._watch(c)
            if isinstance(c, QLineEdit) and c not in self.seen:
                self.seen.add(c)
                c.installEventFilter(_LONG)
            if isinstance(c, QScrollArea) and c.widget() is not None:
                self._watch(c.widget())
            if isinstance(c, QListWidget) and c not in self.cols and c.count() and "\t" in c.item(0).text():
                self.cols[c] = c.itemDelegate()
                c.setItemDelegate(Columns(c))
            if isinstance(c, QLabel) and c.text().isupper() and sentence(c.text()) != c.text():
                self.words[c] = c.text()
                c.setText(sentence(c.text()))
            if isinstance(c, QPushButton) and c.property("exports") is None and _exports(c):
                c.setProperty("exports", True)
            if isinstance(c, QPushButton) and c.property("exports") and not c.property("inLit"):
                c.setProperty("inLit", True)
                c.style().unpolish(c)
                c.style().polish(c)
            elif isinstance(c, QPushButton) and c.objectName() in ("primary", "stepNext", "shPrimary") and not c.icon().isNull() and not c.property("exports") \
                    and c.icon().cacheKey() != self.icons.get(c, (None, 0))[1]:
                own = c.icon()
                c.setIcon(_dark(own, c.iconSize(), tone))
                self.icons[c] = own, c.icon().cacheKey()
            elif isinstance(c, QCheckBox) and c.objectName() == "chip" and not c.icon().isNull():
                if c not in self.boxes:
                    own = c.icon()
                    self.boxes[c] = own, _dark(own, c.iconSize(), tone)
                    c.toggled.connect(self._box)
                self._box(c.isChecked(), c)
            elif isinstance(c, QAbstractButton) and c.isCheckable() and not c.icon().isNull() \
                    and c.icon().cacheKey() != self.icons.get(c, (None, 0))[1] and _pink(c.icon(), c.iconSize()):
                own = c.icon()
                c.setIcon(_lit(own, c.iconSize(), B.on_fill(tone) if c.objectName() == "chip" else B.tone_of(tone)))       # la opción elegida va llena: su dibujo, en tinta
                self.icons[c] = own, c.icon().cacheKey()
            elif isinstance(c, QAbstractSpinBox) and c not in self.pads:      # Qt no hace caso del relleno de su campo: el número quedaba en el borde
                self.pads[c] = c.lineEdit().textMargins()
                c.lineEdit().setTextMargins(7, 0, 0, 0)
            if isinstance(c, (QAbstractSpinBox, QComboBox)) and c not in self.narrow and c.maximumWidth() < min(c.sizeHint().width(), 260):
                self.narrow[c] = c.minimumWidth(), c.maximumWidth()          # «29/03/202»: la fecha no cabía en su ancho de antes
                c.setFixedWidth(min(c.sizeHint().width(), c.property("inWide") or 9999))
            if isinstance(c, QDateTimeEdit) and c not in self.narrow:         # el margen de su número (`pads`) no lo cuenta Qt al medirse
                self.narrow[c] = c.minimumWidth(), c.maximumWidth()
                c.setMinimumWidth(c.sizeHint().width() + 16)
            if isinstance(c, QTableWidget):
                for i in range(c.columnCount()):
                    it = c.horizontalHeaderItem(i)
                    if it is not None and it.text().isupper() and sentence(it.text()) != it.text():
                        self.heads.append((c, i, it.text()))
                        it.setText(sentence(it.text()))
            if isinstance(c, QTableView):                                    # con la letra nueva, los títulos estrechos se cortaban
                hh = c.horizontalHeader()
                for i in range(hh.count()):
                    if hh.sectionResizeMode(i) != QHeaderView.Stretch and hh.sectionSizeHint(i) > hh.sectionSize(i):
                        hh.resizeSection(i, hh.sectionSizeHint(i))
            fn = getattr(c, "retone", None)
            if callable(fn) and c.property("inDone") != tone:
                c.setProperty("inDone", tone)
                fn(tone)

    def _watch(self, c: QWidget) -> None:
        if c not in self.seen:
            self.seen.add(c)
            c.installEventFilter(self)

    def _off(self) -> None:
        import shiboken6
        self._labels(0)
        for c, css in self.was.items():
            if shiboken6.isValid(c):
                c.setStyleSheet(css)
        for c, s in self.words.items():
            if shiboken6.isValid(c) and c.text() == sentence(s):
                c.setText(s)
        for c, i, s in self.heads:
            if shiboken6.isValid(c) and c.horizontalHeaderItem(i) is not None and c.horizontalHeaderItem(i).text() == sentence(s):
                c.horizontalHeaderItem(i).setText(s)
        self.heads = []
        for c, (a, b) in self.narrow.items():
            if shiboken6.isValid(c):
                c.setMinimumWidth(a)
                c.setMaximumWidth(b)
        self.tall, self.narrow = {}, {}
        for c, m in self.pads.items():
            if shiboken6.isValid(c):
                c.lineEdit().setTextMargins(m)
        for c, (own, _ink) in self.boxes.items():
            if shiboken6.isValid(c):
                c.toggled.disconnect(self._box)
                c.setIcon(own)
        self.boxes = {}
        for c, (own, key) in self.icons.items():
            if shiboken6.isValid(c) and c.icon().cacheKey() == key:
                c.setIcon(own)
        for c in [self.w, *self.w.findChildren(QWidget)]:
            for k in ("inTone", "inMode") if c is self.w else ():
                c.setProperty(k, None)
            fn = getattr(c, "retone", None)
            if callable(fn) and c.property("inDone"):
                c.setProperty("inDone", None)
                fn("")
        for c, d in self.cols.items():
            if shiboken6.isValid(c):
                c.setItemDelegate(d)
        self.was, self.words, self.icons, self.pads, self.cols = {}, {}, {}, {}, {}


def wear(w: QWidget, key: str = "") -> None:
    """Viste `w` si el marco nuevo está encendido (y cada vez que se enseñe). `key` = de qué módulo; vacío, el que se ve."""
    old = _own(w, "_in_old")
    if old is None:
        w._in_old = _Keeper(w, key)
        KEPT.add(w._in_old)
    else:
        old.sync()


def again() -> None:
    """Lo que está a la vista, al encender o apagar el marco o cambiar de ratón a dedo: lo demás se repasa al enseñarse."""
    import shiboken6
    for k in list(KEPT):
        if shiboken6.isValid(k) and shiboken6.isValid(k.w) and k.w.isVisible():
            k.sync()


def take_off(w: QWidget) -> None:
    """La deja como estaba ya, sin esperar a que se vuelva a enseñar: al apagarse el marco, lo que lleva dentro una vista."""
    old = _own(w, "_in_old")
    if old is not None and old.now is not None:
        old._off()
        old.now = None


ASKS = (QMessageBox, QInputDialog, QProgressDialog, QColorDialog)
OWN = {"forms", "sculpt", "render", "video", "motion", "music", "podcast", "broadcast"}                       # sus ventanas las viste su sesión, con `wear`


def ask(w: QWidget) -> None:
    """Toda ventana que se abre encima del trabajo —un aviso, una pregunta, un nombre, un color o una de un módulo—, la abra quien la abra: la viste
    el marco (`shell_frame.Frame.eventFilter`) justo antes de que mida su tamaño. Los menús, igual. La que ya va vestida (`wear`, `IN.dress`), no."""
    if isinstance(w, QMenu):
        return menu(w)
    if w.parentWidget() is None or w.property("inTone") or not isinstance(w, QDialog):
        return
    if not isinstance(w, ASKS):
        if w.layout() is None and hasattr(type(w), "retone"):                                            # aún se está haciendo (la revisión se maximiza lo primero): ya se vestirá
            return
        fc = frame_of(w)
        if fc is None or fc.key() in OWN:
            return
    wear(w)
    if isinstance(w, ASKS):
        if isinstance(w, QProgressDialog) and look_of(w) is not None:
            w.setMinimumWidth(max(w.minimumWidth(), 400))


def menu(m: QMenu, on: bool = True) -> None:
    """Un menú (el botón derecho, «Más»…) con la letra y el alto de ahora; al apagar el marco, como estaba."""
    was = m.property("inWas")
    look = look_of(m) if on else None
    if look is None:
        if was is not None:
            m.setStyleSheet(was)
            m.setProperty("inWas", None)
        return
    if was is None:
        m.setProperty("inWas", was := m.styleSheet())
    px, pad = {"touch": (17, 12), "pen": (15, 9)}.get(look[1], (15, 7))
    m.setStyleSheet(modern(was, *look) + f"""
QMenu {{ {T.ui_css(T.UI_TEXT)} font-size: {px}px; background: {T.SURFACE}; border: 1px solid {T.EDGE_HOVER}; border-radius: 11px; padding: 6px; }}
QMenu::item {{ color: {T.TEXT_STRONG}; padding: {pad}px 28px {pad}px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QMenu::item:disabled {{ color: {T.MUTED}; }}
QMenu::separator {{ height: 1px; background: {T.EDGE}; margin: 6px 10px; }}
QMenu::section {{ {T.ui_css(T.UI_TITLE)} font-size: 14px; color: {T.TEXT_SOFT}; padding: 8px 12px 3px; }}""")


T.redo["inWas"] = menu


def menus(root: QWidget, on: bool) -> None:
    """Los que ya existían al encender o apagar el marco (los nuevos llegan solos)."""
    for m in root.findChildren(QMenu):
        menu(m, on)


def _short(w: QWidget) -> int:
    """Lo que le falta de ancho a lo que va dentro de un panel que se desplaza (sus campos se cortaban) y a una lista de frases, sin pasarse."""
    out = 0
    for a in w.findChildren(QScrollArea):
        if a.isVisibleTo(w) and a.widget() is not None and a.widgetResizable():
            out = max(out, a.widget().minimumSizeHint().width() + 14 - a.viewport().width())
    for a in w.findChildren(QListWidget):
        if a.isVisibleTo(w) and a.count() and a.viewMode() == QListWidget.ListMode and not a.wordWrap():
            out = max(out, min(a.sizeHintForColumn(0) + 14 - a.viewport().width(), max(0, 860 - w.width())))
    return min(out, 420)


def fit(w: QWidget) -> None:
    """Una ventana con su tamaño puesto a mano: con la letra nueva crece lo que le falte para que nada se corte, sin salirse de la pantalla."""
    lay = w.layout()
    if not isinstance(w, QDialog) or lay is None or w.isMaximized() or w.isFullScreen():
        return
    if isinstance(w, QInputDialog):                                       # mide lo que midan sus piezas, no lo que se le diga
        for c in w.findChildren(QLineEdit):
            c.setMinimumWidth(360)
        return
    room = w.screen().availableGeometry()
    for c in w.findChildren(QWidget):                                     # una columna de ancho fijo, con botones que ya no caben
        if c.layout() is not None and c.maximumWidth() < c.layout().minimumSize().width():
            c.setMaximumWidth(c.layout().minimumSize().width())
            c.setMinimumWidth(c.maximumWidth())
        elif isinstance(c, QListWidget) and c.maximumWidth() < 400 and c.count() and c.viewMode() == QListWidget.ListMode and c.isVisibleTo(w):
            more = c.sizeHintForColumn(0) + c.verticalScrollBar().sizeHint().width() + 8
            if c.maximumWidth() < more:
                c.setMaximumWidth(min(more, 420))
                c.setMinimumWidth(c.maximumWidth())
    for b in w.findChildren(QPushButton):                                 # un botón nunca enseña media palabra
        if QAbstractButton.text(b) and b.isVisibleTo(w) and b.width() < b.fontMetrics().horizontalAdvance(QAbstractButton.text(b).replace("&", "")) + 14:
            b.setMinimumWidth(b.sizeHint().width())
    for _i in range(4):                                                   # lo que se añade se reparte: hasta que llega a quien le falta
        lay.activate()
        wide_ = min(max(w.width(), lay.minimumSize().width()) + _short(w), room.width() - 16)
        if wide_ <= w.width():
            break
        w.resize(wide_, w.height())
    for a in w.findChildren(QListWidget):                                 # frases que ni así caben: en dos líneas
        if a.isVisibleTo(w) and a.count() and a.viewMode() == QListWidget.ListMode and " " in a.item(0).text() and "\t" not in a.item(0).text() \
                and a.sizeHintForColumn(0) > a.viewport().width() > 240:
            a.setWordWrap(True)
            a.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    need = lay.totalHeightForWidth(wide_) if lay.hasHeightForWidth() else lay.minimumSize().height()
    high = min(max(w.height(), need), room.height() - 32)                 # 32: la barra de título
    if (wide_, high) != (w.width(), w.height()):
        w.resize(wide_, high)


def wide(w: QWidget, before: int, now: int, touch: int = 0) -> int:
    """Un ancho fijo de una pantalla de antes: `now` con la letra nueva (`touch` con el dedo, que trae barras más anchas); apagado, el de siempre."""
    m = w.property("inMode")
    return before if not m else touch or now if m == "touch" else now


def tone(w: QWidget, before: str = T.ACCENT) -> str:
    """El color con el que pinta un widget de una pantalla de antes: el del módulo, o el de siempre (`before`) con el marco apagado."""
    while w is not None:
        t = w.property("inTone")
        if t:
            return t
        w = w.parentWidget()
    return before
