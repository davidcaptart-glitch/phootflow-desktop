"""Las ventanas de SCULPT con el marco nuevo: abrir una figura, exportar, el color de una parte y los atajos.

`fits(v)` dice si tocan: con el marco apagado, SCULPT sigue con las de siempre. Las viste la pieza común (`shell_inside_old.wear`) y sus colores
salen siempre de `theme` y del color del módulo: aquí no hay ninguno escrito.
"""
from __future__ import annotations

import colorsys
import threading
import time

import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QSizePolicy, QTextBrowser, QVBoxLayout)

import settings_link as SL
import shell_inside as IN
import shell_inside_old as OLD
import theme as T
from forms_panels import button, label
from sculpt import picture as PC
from sculpt import skin as SK
from sculpt import store as ST
from sculpt_color_ui import MOST, Swatches
from vector_studio import StripSlider, SVPlane

tr = SL.tr
STATE = {"damaged": "Dañada: se abrirá lo último bueno", "unsaved": "Sin guardar: se abrirá el autoguardado"}
FORMATS = ((".glb", "GLB", "Con sus colores y lo pintado, en un solo archivo. Para enseñarla en la web, en RENDER o en otro programa 3D."),
           (".obj", "OBJ", "Con sus colores, en varios archivos que van juntos. Para programas 3D que no leen GLB."),
           (".3mf", "3MF", "Para imprimir en 3D: medidas reales, de pie y con sus colores."),
           (".stl", "STL", "Para imprimir en 3D: medidas reales y de pie. Solo la forma, sin colores."))


def _tone(v) -> str:
    return (OLD.look_of(v, "sculpt") or (T.TEXT_STRONG,))[0]


def say_css() -> str:
    """Lo que flota sobre la figura y dice algo."""
    return (f"QLabel#fmSay, QFrame#fmFloat, QFrame#scWell {{ {T.ui_css(T.UI_TEXT)} background: {T.SURFACE}; border: 1px solid {T.EDGE_HOVER}; border-radius: 11px; "
            f"color: {T.TEXT_STRONG}; font-size: 14px; }} QLabel#fmSay {{ padding: 8px 14px; }}")


def fits(v) -> bool:
    return IN.on(v)


def _soft(text: str) -> QLabel:
    q = label(text)
    q.setObjectName("muted")
    return q


class _Window(QDialog):
    def __init__(self, v, title: str, width: int, extra: str = ""):
        super().__init__(v)
        from sculpt_panels import QSS                     # aquí: `sculpt_panels` llega antes que la vista
        self.v = v
        self.setWindowTitle("Sculpt")
        self.setMinimumWidth(width)
        self.setStyleSheet(QSS + extra)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(20, 18, 20, 16)
        self.lay.setSpacing(12)
        self.head = label(title, "h1", False)
        self.lay.addWidget(self.head)
        self.lay.setAlignment(self.head, Qt.AlignTop)

    def foot(self, text: str, fn, *left: QPushButton) -> QPushButton:
        h = QHBoxLayout()
        h.setSpacing(8)
        for b in left:
            b.setAutoDefault(False)
            h.addWidget(b)
        h.addStretch(1)
        no = button("Cancelar", self.reject)
        no.setAutoDefault(False)
        h.addWidget(no)
        ok = button(text, fn, "", True)
        ok.setDefault(True)
        h.addWidget(ok)
        self.lay.addLayout(h)
        OLD.wear(self, "sculpt")
        return ok


# ---------------------------------------------------------------- abrir
def _when(t: float) -> str:
    a, b = time.localtime(t), time.localtime()
    if a[:3] == b[:3]:
        return tr("Hoy") + time.strftime(" · %H:%M", a)
    return time.strftime("%d/%m · %H:%M" if a[0] == b[0] else "%d/%m/%Y", a)


class Open(_Window):
    """Las figuras guardadas con su dibujo, que se va haciendo en otro hilo. `chosen` = la elegida."""
    drawn = Signal(str, object)

    def __init__(self, v, rows: list[dict]):
        super().__init__(v, "Abrir una figura", 760, f"""
QListWidget#scCards {{ background: transparent; border: 0; outline: 0; }}
QListWidget#scCards::item {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 9px; padding: 8px; margin: 4px; color: {T.TEXT_STRONG}; }}
QListWidget#scCards::item:hover {{ border-color: {T.EDGE_HOVER}; }}
QListWidget#scCards::item:selected {{ background: {T.SURFACE_3}; border: 2px solid {_tone(v)}; color: {T.TEXT_STRONG}; }}
QListWidget#scCards::item:disabled {{ color: {T.MUTED}; }}
""")
        self.rows, self.chosen, self._stop = rows, None, threading.Event()
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Buscar por nombre"))
        self.find.setAccessibleName(tr("Buscar por nombre"))
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self.fill)
        self.lay.addWidget(self.find)
        self.cards = QListWidget()
        self.cards.setObjectName("scCards")
        self.cards.setAccessibleName(tr("Figuras guardadas"))
        self.cards.setViewMode(QListWidget.IconMode)
        self.cards.setMovement(QListWidget.Static)
        self.cards.setResizeMode(QListWidget.Adjust)
        self.cards.setWordWrap(True)
        self.cards.setIconSize(QSize(*PC.SIZE))
        self.cards.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cards.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.cards.itemActivated.connect(lambda _i: self.go())
        self.lay.addWidget(self.cards, 1)
        self.none = _soft("Ninguna figura se llama así.")
        self.none.setAlignment(Qt.AlignCenter)
        self.lay.addWidget(self.none, 1)
        self.items = {}
        blank = QPixmap(*PC.SIZE)
        blank.fill(Qt.transparent)
        for r in rows:
            say = "" if r["state"] == "newer" else tr(STATE[r["state"]]) if r["state"] in STATE else _when(r["modified"]) + (f" · {r['parts']} {tr('parte' if r['parts'] == 1 else 'partes')}")
            it = QListWidgetItem(QIcon(blank), self.cards.fontMetrics().elidedText(r["name"], Qt.ElideRight, 190) + ("\n" + say if say else ""))
            it.setData(Qt.UserRole, r)
            it.setToolTip(r["name"])
            it.setTextAlignment(Qt.AlignHCenter)
            it.setSizeHint(QSize(PC.SIZE[0] + 28, PC.SIZE[1] + (84 if r["state"] in STATE else 66)))
            if r["state"] == "newer":                     # el nombre ya dice que es de una versión más nueva
                it.setFlags(Qt.NoItemFlags)
            self.cards.addItem(it)
            self.items[r["id"]] = it
        self.ok = self.foot("Abrir", self.go)
        self.cards.itemSelectionChanged.connect(self._ok)
        self.drawn.connect(self._put)
        self.finished.connect(lambda _r: self._stop.set())
        self.resize(800, min(620, max(420, v.height() - 80)))
        self.fill("")
        self.cards.setFocus()
        threading.Thread(target=self._draw, name="sculpt-miniaturas", daemon=True).start()

    def _draw(self) -> None:
        for r in self.rows:
            if self._stop.is_set():
                return
            if r["state"] == "newer":
                continue
            try:
                im = PC.of(self.v.cfg, r)
            except Exception:                             # noqa: BLE001 — sin dibujo, la ficha vale igual
                im = None
            if im is not None and not self._stop.is_set():
                try:
                    self.drawn.emit(r["id"], im)
                except RuntimeError:                      # la ventana ya no está
                    return

    def _put(self, pid: str, im: np.ndarray) -> None:
        q = QImage(im.data, im.shape[1], im.shape[0], 4 * im.shape[1], QImage.Format_RGBA8888).copy()
        ic, pm = QIcon(), QPixmap.fromImage(q)
        for mode in (QIcon.Normal, QIcon.Selected, QIcon.Active):      # si no, Qt tiñe la elegida y engaña con sus colores
            ic.addPixmap(pm, mode)
        self.items[pid].setIcon(ic)

    def fill(self, text: str) -> None:
        from ui import _fold
        want, first = _fold(text), None
        for it in self.items.values():
            it.setHidden(want not in _fold(it.data(Qt.UserRole)["name"]))
            if first is None and not it.isHidden() and it.flags() & Qt.ItemIsSelectable:
                first = it
        self.cards.setCurrentItem(first)
        some = any(not it.isHidden() for it in self.items.values())
        self.cards.setVisible(some)
        self.none.setVisible(not some)
        self._ok()

    def _now(self):
        it = self.cards.currentItem()
        return it if it is not None and it.isSelected() and not it.isHidden() else None

    def _ok(self) -> None:
        if hasattr(self, "ok"):
            self.ok.setEnabled(self._now() is not None)

    def go(self) -> None:
        if self._now() is not None:
            self.chosen = self._now().data(Qt.UserRole)["id"]
            self.accept()


# ---------------------------------------------------------------- exportar
class _Pick(QPushButton):
    """Un formato: su nombre y para qué sirve, con el alto que pida la frase."""

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(300, max(56, self.layout().totalHeightForWidth(max(300, self.width()))))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self.updateGeometry()


class Export(_Window):
    """Para qué es el archivo, antes de decir dónde va. `ext` = el elegido."""

    def __init__(self, v, now: str = ".glb"):
        super().__init__(v, "Exportar la figura", 520, f"""
QPushButton#scPick {{ text-align: left; background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 9px; padding: 0; }}
QPushButton#scPick:hover, QPushButton#scPick:focus {{ border-color: {T.EDGE_HOVER}; }}
QPushButton#scPick:checked {{ background: {T.SURFACE_3}; border: 2px solid {_tone(v)}; }}
QLabel#scKind {{ color: {T.TEXT_STRONG}; font-size: 16px; font-weight: 700; }}
""")
        n = sum(1 for p in v.model.doc["parts"] if p["visible"])
        ys = [v.model.mesh(p["id"])["pos"][:, 1] for p in v.model.doc["parts"] if p["visible"]]
        tall = f"{max(y.max() for y in ys) - min(y.min() for y in ys):.1f}".rstrip("0").rstrip(".").replace(".", ",") if ys else "0"
        self.lay.addWidget(_soft(f"«{v.model.doc['name']}» · {n} {tr('parte a la vista' if n == 1 else 'partes a la vista')} · {tall} mm {tr('de alto')}"))
        self.group = QButtonGroup(self)
        self.pick = {}
        for ext, name, text in FORMATS:
            b = _Pick()
            b.setObjectName("scPick")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setCursor(Qt.PointingHandCursor)
            b.setAccessibleName(f"{name}. {tr(text)}")
            h = QHBoxLayout(b)
            h.setContentsMargins(14, 10, 14, 10)
            h.setSpacing(14)
            k = label(name, "scKind", False)
            k.setFixedWidth(46)
            h.addWidget(k)
            h.addWidget(_soft(text), 1)
            for w in b.findChildren(QLabel):
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.group.addButton(b)
            self.pick[ext] = b
            self.lay.addWidget(b)
        self.pick.get(now, self.pick[".glb"]).setChecked(True)
        self.lay.addWidget(_soft("Al terminar se vuelve a leer el archivo para comprobar que está entero."))
        self.lay.addStretch(1)
        self.ok = self.foot("Elegir dónde guardarla…", self.accept)
        self.ok.setProperty("exports", True)
        self.ok.style().polish(self.ok)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.resize(self.width(), self.lay.totalHeightForWidth(self.width()))          # con la letra ya puesta, sin hueco debajo

    @property
    def ext(self) -> str:
        return next(e for e, b in self.pick.items() if b.isChecked())


# ---------------------------------------------------------------- el color de una parte
class Color(_Window):
    """El mismo selector que «Pintar», con el de antes al lado y los que ya tiene la figura. `color` = el elegido."""

    def __init__(self, v, now: str):
        super().__init__(v, "Color de la parte", 380)
        self.was = self.color = QColor(now).name().upper()
        self.h = 0.0
        self.plane = SVPlane()
        self.plane.setFixedHeight(190)
        self.plane.setAccessibleName(tr("Saturación y brillo"))
        self.plane.moved.connect(lambda s, b, _done: self._mix(self.h, s, b))
        self.lay.addWidget(self.plane)
        self.hue = StripSlider("hue")
        self.hue.setAccessibleName(tr("Tono"))
        self.hue.moved.connect(lambda x, _done: self._mix(x, self.s, self.b))
        self.lay.addWidget(self.hue)
        h = QHBoxLayout()
        h.setSpacing(8)
        self.old, self.new = QFrame(), QFrame()
        for f, name in ((self.old, "El de antes"), (self.new, "El nuevo")):
            f.setFixedSize(44, 34)
            f.setToolTip(tr(name))
            h.addWidget(f)
        self.hex = QLineEdit()
        self.hex.setMaxLength(7)
        self.hex.setAccessibleName(tr("Color en hexadecimal"))
        self.hex.textEdited.connect(self._typed)
        h.addWidget(self.hex, 1)
        self.lay.addLayout(h)
        self.sets = []
        used = v.ui.color_side.last if hasattr(v.ui, "color_side") else []
        for name, colors in (("De la figura", [] if v.busy else SK.palette(v.model, most=MOST)), ("Últimos usados", used)):
            if colors:
                self.lay.addWidget(_soft(name))
                s = Swatches(tr(name), self.put)
                self.lay.addWidget(s)
                self.sets.append((s, colors))
        more = button("Más opciones…", self._more, "El selector completo, que también coge un color de la pantalla", name="ghost")
        self.ok = self.foot("Usar este color", self.accept, more)
        self.old.setProperty("ownColors", True)
        self.new.setProperty("ownColors", True)
        self.old.setStyleSheet(self._chip(self.was))
        for s, colors in self.sets:                       # ya vestida: hechas antes, Qt dejaba toda la ventana con la hoja de siempre
            s.put(colors, self.color)
        self.sets = [s for s, _c in self.sets]
        self.put(now)

    @staticmethod
    def _chip(c: str) -> str:
        return f"background: {c}; border: 1px solid {T.EDGE_HOVER}; border-radius: 8px;"

    def put(self, c: str) -> None:
        q = QColor(c)
        h, self.s, self.b = colorsys.rgb_to_hsv(q.redF(), q.greenF(), q.blueF())
        if self.s > 0.001 and self.b > 0.001:             # un gris no tiene tono: se queda el que había
            self.h = h
        self._show(q.name().upper())

    def _mix(self, h: float, s: float, b: float) -> None:
        self.h, self.s, self.b = h, s, b
        self._show(QColor.fromRgbF(*colorsys.hsv_to_rgb(h, s, b)).name().upper())

    def _show(self, c: str, typed: bool = False) -> None:
        was, self.color = self.color, c
        self.plane.set_hsv(self.h, self.s, self.b)
        self.hue.set_value(self.h)
        self.new.setStyleSheet(self._chip(c))
        if not typed:
            self.hex.setText(c)
        for s in self.sets:
            if (c in s.colors) != (was in s.colors) or c != was and c in s.colors:      # solo si cambia el marcado: rehacerlas en cada paso del arrastre sobra
                s.put(s.colors, c)
        self.ok.setEnabled(True)

    def _typed(self, text: str) -> None:
        t = text.strip().lstrip("#")
        good = len(t) == 6 and all(x in "0123456789abcdefABCDEF" for x in t)
        if good:
            q = QColor("#" + t)
            h, self.s, self.b = colorsys.rgb_to_hsv(q.redF(), q.greenF(), q.blueF())
            self.h = h if self.s > 0.001 and self.b > 0.001 else self.h
            self._show(q.name().upper(), True)
        self.ok.setEnabled(good)

    def _more(self) -> None:
        c = self.v._color_full(self.color)
        if c:
            self.put(c)


# ---------------------------------------------------------------- los atajos
def shortcuts(v, html: str) -> QDialog:
    """Con su barra para bajar: la lista entera no cabe en ninguna pantalla."""
    d = _Window(v, "Atajos de Sculpt", 560)
    d.setAttribute(Qt.WA_DeleteOnClose)
    t = QTextBrowser()
    t.setFrameShape(QFrame.NoFrame)
    t.setHtml(html.replace("<td>", "<td style='padding:3px 0'>"))      # a la altura de su tecla
    t.setAccessibleName(tr("Atajos de Sculpt"))
    d.lay.addWidget(t, 1)
    h = QHBoxLayout()
    h.addStretch(1)
    ok = button("Cerrar", d.accept, "", True)
    ok.setDefault(True)
    h.addWidget(ok)
    d.lay.addLayout(h)
    OLD.wear(d, "sculpt")
    d.resize(600, min(680, max(360, v.height() - 60)))
    d.open()
    return d
