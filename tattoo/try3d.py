"""«Probar en 3D» de TATTOO STUDIO (láminas D-305, D-314 y D-318).

A un lado el dibujo (la misma VectorView del Shell, prestada) y al otro la piel. En el 3D el tatuaje se mueve, se agranda y se gira; el
dibujo se cambia en el 2D, y la piel lo sigue sola (D-306, D-309). Mover el cuerpo no cambia el tatuaje: la medida que vale para la hoja es
siempre la de la postura normal.

Aquí solo hay ventana. Lo que se ve lo prepara `live3d.Engine` en su hilo; lo que se guarda pasa por `placement` y por el historial del
proyecto (`TattooView._changed`). Mientras se arrastra, el tatuaje es un borrador (`draft`) que no está en el proyecto: si se suelta donde
no hay piel, se queda en rojo y no se guarda.
"""
from __future__ import annotations

import copy
import os
import time

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget)

import icons as I
import shell_buttons as SBU
import tattoo.model as TM
import tattoo.store as TS
import tattoo.styles as ST
import tattoo.thumbs as TT
import theme as T
import ui as UI
import vector_live as VL
import workspaces.view_kit as VK
from body3d import bodies as BB
from body3d import figure as BF
from body3d.fit import NAMES as BF_NAMES
from tattoo import body_ui as BU
from tattoo import client_ui as CU
from tattoo import clients as CL
from tattoo import ink as INK
from tattoo import joints as J
from tattoo import placement as PL
from tattoo.canvas3d import TattooCanvas
from tattoo.designer import stroke_style
from tattoo.live3d import Engine
from tattoo.split import Split
from tattoo.wear_ui import WearMenu, names
from textos import claro

MODES = (("2d", "Dibujo"), ("both", "2D + 3D"), ("3d", "3D"))
MODE_ICONS = {"2d": "pluma", "both": "comparar", "3d": "modelo_3d"}
DRESS = ((True, "Con ropa interior"), (False, "Sin ropa interior"))
IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
SIDE_W = 336
LEAST = (400, 380)                           # px útiles del dibujo y de la piel: la división no pasa de ahí
ROOMY = 540                                  # px del lado de la piel con los que cabe la frase de la deformación
SPLIT = "tattoo/split"                       # dónde se recuerda
NARROW = "QPushButton { padding: 0 5px; }"    # los nombres de la barra de VECTOR, a media pantalla
FAR = 5.0                                    # cuántas veces el tatuaje cabe en la vista al mover el cuerpo: que se vea el miembro
PICS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "body3d", "posturas")


def _spin(suffix: str, lo: float, hi: float, dec: int = 0) -> QDoubleSpinBox:
    s = QDoubleSpinBox(decimals=dec, minimum=lo, maximum=hi, suffix=suffix)
    s.setKeyboardTracking(False)
    s.setFixedWidth(88)
    return s


def _draw(b, name: str) -> None:
    """El dibujo de la barra nueva en un botón: con el color del espacio y, pulsado, en su tinta."""
    c = VK.space_color(VK._ws("tattoo"))
    ic = QIcon(SBU.task_icon(name, 20, c))
    ic.addPixmap(SBU.task_icon(name, 20, c, "on"), QIcon.Normal, QIcon.On)
    ic.addPixmap(SBU.task_icon(name, 20, c, "off"), QIcon.Disabled)
    b.setIcon(ic)
    b.setIconSize(QSize(20, 20))


def _seg(items, fn) -> tuple[QFrame, dict]:
    f = QFrame()
    f.setObjectName("segBar")
    h = QHBoxLayout(f)
    h.setContentsMargins(3, 3, 3, 3)
    h.setSpacing(2)
    g, out = QButtonGroup(f), {}
    for k, name in items:
        b = QPushButton(name)
        b.setObjectName("seg")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, x=k: fn(x))
        g.addButton(b)
        h.addWidget(b)
        out[k] = b
    return f, out


class _Head(QFrame):
    """La cabecera de cada lado: su nombre, y cuál manda (qué deshace Ctrl+Z)."""
    pressed = Signal()

    def __init__(self, icon: str, title: str, meta: str, undo: str, color: str):
        super().__init__()
        self.setObjectName("wsBand")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.strip = VK._Strip(color)
        v.addWidget(self.strip)
        h = QHBoxLayout()
        h.setContentsMargins(12, 6, 10, 6)
        h.setSpacing(8)
        i = QLabel()
        i.setPixmap(I.pixmap(icon, 18, T.ICON))
        t = QLabel(title)
        t.setObjectName("h1")
        self.meta = QLabel(meta)
        self.meta.setObjectName("muted")
        self.meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.undo = QLabel("Ctrl+Z: " + undo)
        h.addWidget(i)
        h.addWidget(t)
        h.addWidget(self.meta, 1)
        h.addWidget(self.undo)
        v.addLayout(h)
        self.set_on(False)

    def set_on(self, on: bool) -> None:
        self.strip.setVisible(on)
        self.undo.setObjectName("chipAccent" if on else "faint")
        self.undo.style().unpolish(self.undo)
        self.undo.style().polish(self.undo)
        QApplication.sendEvent(self.undo, QEvent(QEvent.StyleChange))             # que mida otra vez, ya con su relleno: si no, el texto quedaba pegado al borde


class _List(QListWidget):
    dropped = Signal()

    def dropEvent(self, e) -> None:
        super().dropEvent(e)
        self.dropped.emit()


class Try3DPage(QStackedWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view                                                                     # TattooView: proyecto, historial y Shell
        self.map_id, self.pick, self.side, self.mode = "", "", "3d", "3d"
        self.draft: dict | None = None                                                       # lo que se está moviendo, aún sin guardar
        self.new = False                                                                     # el borrador es un tatuaje nuevo
        self.settle = ""                                                                     # nombre del paso que se guardará cuando se sepa que cabe
        self.pose: dict = {}
        self.part, self.hand = "arm", "L"
        self.tone, self.light = "3", (40, 70)
        self.colors, self.gen, self.last = False, 0, None
        self.live: dict = {}                                                                 # {ruta: foto} de lo abierto en VECTOR sin guardar
        self.vector, self.watch, self.timing = None, None, []
        self._busy_fill, self._refit, self._look_at = False, False, 0.0
        self._was_open = ""
        self._pull, self._fits, self._low = None, "", 0
        self.for_client = ""                                                                 # se viene de la ficha de un cliente que aún no tiene su cuerpo
        self._fit_on, self._mark, self._kept, self._first_want = False, False, {}, {}
        self.engine = Engine(self)
        self.engine.ready.connect(self._show, Qt.QueuedConnection)
        self.engine.failed.connect(self._failed, Qt.QueuedConnection)
        self.addWidget(self._empty())
        self.addWidget(self._work())
        from tattoo.sheet_ui import SheetPage
        self.sheet = SheetPage(self)
        self.addWidget(self.sheet)
        QApplication.instance().installEventFilter(self)
        self._modes()
        self._panel("")

    # ------------------------------------------------------------------ construcción
    def _empty(self) -> QWidget:
        page = VK.Page("Probar en 3D", "El tatuaje a su tamaño real sobre la piel, antes de tocarla.")
        b = page.primary("  Elegir dónde probarlo…", "part3d")
        b.clicked.connect(self.new_model)
        self.empty_say = VK.note("Elige un cuerpo, un escaneo, una figura o un objeto, y coloca encima los diseños del proyecto. Se guarda con él.", "empty")
        page.card().add(self.empty_say)
        return page

    def _work(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._bar())
        row = QHBoxLayout()
        row.setSpacing(0)
        self.split = Split(VK.space_color(VK._ws("tattoo")), LEAST)
        self.split.addWidget(self._left())
        self.split.addWidget(self._right())
        self.split.shared.connect(lambda x: self.view.qs.setValue(SPLIT, round(x, 4)))
        row.addWidget(self.split, 1)
        self.panel = QStackedWidget()
        self.panel.setFixedWidth(SIDE_W)
        self.panel.setProperty("assistantAvoid", True)                                       # la mascota no lo tapa
        self.panels = {}
        for k, make in (("list", self._p_list), ("look", self._p_look), ("body", self._p_body), ("setup", self._p_setup), ("fit", self._p_fit)):
            s = QScrollArea()
            s.setWidgetResizable(True)
            s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            s.setFrameShape(QFrame.NoFrame)
            inner = make()
            inner.setObjectName("sidebar")
            inner.setAttribute(Qt.WA_StyledBackground, True)
            s.setWidget(inner)
            self.panels[k] = self.panel.addWidget(s)
        row.addWidget(self.panel)
        v.addLayout(row, 1)
        return w

    def _bar(self) -> QWidget:
        f = QFrame()
        f.setObjectName("wsBand")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 7, 12, 7)
        h.setSpacing(8)
        self.b_model = VK.button("Modelo", "ghost")
        self.b_model.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.model_menu = QMenu(self.b_model)
        self.model_menu.aboutToShow.connect(self._fill_models)
        self.b_model.setMenu(self.model_menu)
        h.addWidget(self.b_model)
        self.private = QLabel("Privado · solo en este PC")
        self.private.setObjectName("chipAccent")
        h.addWidget(self.private)
        h.addStretch(1)
        seg, self.b_mode = _seg(MODES, self.set_mode)
        for k, b in self.b_mode.items():
            _draw(b, MODE_ICONS[k])
        h.addWidget(seg)
        h.addStretch(1)
        self.b_list = VK.button("Tatuajes", "ghost")
        self.b_look = VK.button("Cómo se ve", "ghost")
        self.b_panel = {"list": self.b_list, "look": self.b_look}
        for k, b in self.b_panel.items():
            b.setCheckable(True)
            b.clicked.connect(lambda on, x=k: self._panel(x if on else ""))
            h.addWidget(b)
        self.b_more = VK.button("Más", "ghost")
        m = QMenu(self.b_more)
        for k, b in self.b_panel.items():
            m.addAction(b.text(), lambda x=k: self._panel(x))
        self.b_more.setMenu(m)
        self.b_more.hide()
        h.addWidget(self.b_more)
        self.b_sheet = VK.button("Hoja para el stencil…", "primary")
        self.b_sheet.clicked.connect(self.open_sheet)
        h.addWidget(self.b_sheet)
        self.b_client = VK.button("Guardar en el cliente…", "primary")
        self.b_client.clicked.connect(self.save_client)
        self.b_client.hide()
        h.addWidget(self.b_client)
        return f

    def _left(self) -> QWidget:
        w = self.left = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        import theme as T
        self.h2 = _Head("vector", "Dibujo · 2D", "", "deshace el último trazo", T.OK)
        v.addWidget(self.h2)
        f = self.inks = QFrame()
        f.setObjectName("wsBand")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 6, 12, 6)
        h.setSpacing(6)
        self.s_line = _spin(" mm", 0.05, 20, 2)
        self.s_line.setSingleStep(0.05)
        self.s_line.setAccessibleName("Trazo")
        self.s_line.valueChanged.connect(lambda x: self._ink("stroke_w", round(x * TM.MM_PX, 4)))
        h.addWidget(VK.note("Trazo", "muted"))
        h.addWidget(self.s_line)
        h.addWidget(VK.note("Tinta", "muted"))
        self.ink_row = QHBoxLayout()
        self.ink_row.setSpacing(2)
        h.addLayout(self.ink_row)
        h.addStretch(1)
        b = VK.button("Abrir en VECTOR ›", "ghost")
        b.clicked.connect(self._to_vector)
        h.addWidget(b)
        v.addWidget(f)
        self.slot = QVBoxLayout()
        v.addLayout(self.slot, 1000)
        self.no2d = VK.note("", "empty")
        self.b_no2d = VK.button("Abrir en su editor", "ghost", "open")
        self.b_no2d.clicked.connect(self.edit_design)
        self.no2d.setAlignment(Qt.AlignCenter)
        self.b_convert = VK.button("Convertir en vector…", "primary", "vector")
        self.b_convert.clicked.connect(self.convert)
        v.addStretch(1)
        v.addWidget(self.no2d)
        v.addSpacing(12)
        v.addWidget(self.b_convert, 0, Qt.AlignHCenter)
        v.addSpacing(6)
        v.addWidget(self.b_no2d, 0, Qt.AlignHCenter)
        v.addStretch(1)
        return w

    def _right(self) -> QWidget:
        w = self.right = QWidget()
        w.setMinimumWidth(360)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.h3 = _Head("part3d", "En la piel · 3D", "mover, tamaño y giro", "deshace mover, tamaño o giro", VK.space_color(VK._ws("tattoo")))
        v.addWidget(self.h3)
        f = QFrame()
        f.setObjectName("wsBand")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 6, 12, 6)
        h.setSpacing(6)
        self.s_w, self.s_h, self.s_rot = _spin(" mm", 3, PL.MAX_SIDE), _spin(" mm", 1, PL.MAX_SIDE), _spin("°", -360, 360)
        self.s_h.setToolTip("El alto va siempre con el ancho.")
        for t, s in (("Ancho", self.s_w), ("Alto", self.s_h), ("Giro", self.s_rot)):
            lab = QLabel(t)
            lab.setObjectName("muted")
            lab.setBuddy(s)
            h.addWidget(lab)
            h.addWidget(s)
            s.setAccessibleName(t)
        self.s_w.valueChanged.connect(lambda x: self._typed("w", x))
        self.s_h.valueChanged.connect(lambda x: self._typed("h", x))
        self.s_rot.valueChanged.connect(lambda x: self._typed("rot", x))
        h.addStretch(1)
        self.b_fit = VK.button("", "flat")
        self.b_fit.setCheckable(True)
        self.b_fit.setMinimumWidth(30)
        self.b_fit.setToolTip("Ver la deformación en colores")
        self.b_fit.toggled.connect(self.set_colors)
        h.addWidget(self.b_fit)
        self.props, self.right_lay = f, v
        v.addWidget(f)
        self.canvas = TattooCanvas()
        self.canvas.moved.connect(self._moved)
        self.canvas.chosen.connect(self.choose)
        self.canvas.dropped.connect(lambda: self._release("Colocar un tatuaje"))
        self.canvas.cancelled.connect(self.cancel)
        self.canvas.bent.connect(self._bent)
        self.canvas.setFocusPolicy(Qt.StrongFocus)
        v.addWidget(self.canvas, 1)
        self.inset = BU.Inset(self.canvas)
        q = self.views = QFrame(self.canvas)
        q.setObjectName("sessionChip")
        b = QHBoxLayout(q)
        b.setContentsMargins(6, 3, 6, 3)
        b.setSpacing(0)
        q.setProperty("assistantAvoid", True)
        for name, fn in (("Frente", lambda: self._look(0)), ("Detrás", lambda: self._look(180)), ("Lado", self._sides), ("Ver el tatuaje", self.see_tattoo),
                         ("−", lambda: self.canvas.step_zoom(1.2)), ("+", lambda: self.canvas.step_zoom(1 / 1.2)), ("Encajar", self.canvas.see_all)):
            x = VK.button(name, "flat")
            x.clicked.connect(fn)
            if name in "−+":
                x.setAccessibleName("Alejar" if name == "−" else "Acercar")
            b.addWidget(x)
        self._tools()
        self.wait = QLabel("Preparando el modelo…", self.canvas)
        self.wait.setObjectName("chip")
        self.wait.hide()
        self.b_lost = VK.button("Buscar el archivo del modelo…", "primary", "folder")
        self.b_lost.setParent(self.canvas)
        self.b_lost.clicked.connect(self.find_model)
        self.b_lost.hide()
        self.canvas.installEventFilter(self)
        return w

    def _tools(self) -> None:
        """Sobre la propia piel, lo que se le hace al cuerpo: moverlo y la ropa interior (D-311, D-322, D-532)."""
        f = self.tools = QFrame(self.canvas)
        f.setObjectName("sessionChip")
        f.setProperty("assistantAvoid", True)
        g = self.tools_lay = QGridLayout(f)
        g.setContentsMargins(8, 6, 8, 6)
        g.setSpacing(8)
        self.b_body = VK.button("Mover el cuerpo", "ghost", tip="Dobla el brazo, la pierna, el torso o la cabeza: el tatuaje va con la piel")
        self.b_body.setCheckable(True)
        _draw(self.b_body, "posturas")
        self.b_body.clicked.connect(self._body_pressed)
        self.b_panel["body"] = self.b_body
        self.b_adjust = VK.button("Ajustar el cuerpo", "ghost", tip="Con lo que mide la cinta, hasta que se parezca a tu cliente. El tatuaje no cambia de sitio ni de tamaño")
        self.b_adjust.setCheckable(True)
        _draw(self.b_adjust, "cinta_metrica")
        self.b_adjust.clicked.connect(lambda on: self._panel("fit" if on else ""))
        self.b_panel["fit"] = self.b_adjust
        self.seg_dress, self.b_dress = _seg(DRESS, self.set_underwear)
        _draw(self.b_dress[True], "camiseta")
        _draw(self.b_dress[False], "cuerpo")
        self.b_dress[False].setToolTip("Para colocar tatuajes en la cadera, la ingle, el glúteo o el bajo vientre. El cuerpo es liso, como un maniquí.")
        self.b_wear = VK.button("Prendas", "ghost", tip="Qué ropa interior lleva, arriba y abajo por separado")
        self.wear_menu = WearMenu(self.b_wear)
        self.wear_menu.aboutToShow.connect(self._fill_wear)
        self.wear_menu.chosen.connect(self.set_garment)
        self.b_wear.setMenu(self.wear_menu)
        self._stack = None

    def _body_pressed(self, on: bool) -> None:
        """Lo que no es un cuerpo no se dobla: ahí el botón lo lleva a uno."""
        m = self.map()
        if m is not None and not isinstance(m.get("body"), dict):
            self.b_body.setChecked(False)
            self.new_model()
            return
        self._panel("body" if on else "")

    @staticmethod
    def _side(title: str) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(9)
        t = QLabel(title)
        t.setObjectName("h1")
        v.addWidget(t)
        return w, v

    def _p_list(self) -> QWidget:
        w, v = self._side("Tatuajes")
        self.lst = _List()
        self.lst.setObjectName("list")
        self.lst.setIconSize(QSize(44, 44))
        self.lst.setDragDropMode(QAbstractItemView.InternalMove)
        self.lst.setDefaultDropAction(Qt.MoveAction)
        self.lst.setMinimumHeight(120)
        self.lst.currentItemChanged.connect(lambda it, _o: it is not None and not self._busy_fill and self.choose(it.data(Qt.UserRole)))
        self.lst.dropped.connect(self._reordered)
        v.addWidget(self.lst, 1)
        v.addWidget(VK.note("El de arriba tapa a los demás. Arrastra para cambiar el orden.", "faint"))
        self.b_add = VK.button("Poner un diseño", "ghost", "plus")
        self.add_menu = QMenu(self.b_add)
        self.add_menu.aboutToShow.connect(self._fill_add)
        self.b_add.setMenu(self.add_menu)
        v.addWidget(self.b_add)
        self.one = QWidget()
        o = QVBoxLayout(self.one)
        o.setContentsMargins(0, 6, 0, 0)
        o.setSpacing(8)
        self.one_name = QLabel("")
        self.one_name.setObjectName("h1")
        self.one_name.setWordWrap(True)
        o.addWidget(self.one_name)
        self.one_say = VK.note("", "warn")
        o.addWidget(self.one_say)
        self.one_real = VK.note("", "muted")
        o.addWidget(self.one_real)
        self.one_fit = VK.note("", "muted")
        o.addWidget(self.one_fit)
        self.b_colors = VK.button("Ver la deformación en colores", "ghost", "eye")
        self.b_colors.setCheckable(True)
        self.b_colors.toggled.connect(self.set_colors)
        o.addWidget(self.b_colors)
        h = QHBoxLayout()
        h.addWidget(VK.note("Opacidad", "muted"))
        self.s_op = QSlider(Qt.Horizontal)
        self.s_op.setRange(10, 100)
        self.s_op.setAccessibleName("Opacidad")
        self.s_op.valueChanged.connect(self._opacity)
        self.l_op = QLabel("100 %")
        h.addWidget(self.s_op, 1)
        h.addWidget(self.l_op)
        o.addLayout(h)
        h = QHBoxLayout()
        self.b_eye = UI.icon_button("eye", "Ocultar o enseñar este tatuaje")
        self.b_eye.clicked.connect(lambda: self._flag("visible"))
        self.b_lock = UI.icon_button("unlock", "Con candado no se mueve ni cambia aunque cambies su dibujo")
        self.b_lock.clicked.connect(lambda: self._flag("locked"))
        self.b_edit = VK.button("Dibujo", "ghost", "pen", "Cambiar el dibujo: se abre al lado, en 2D")
        self.b_edit.clicked.connect(self.edit_design)
        self.b_del = VK.button("Quitar", "ghost", "x")
        self.b_del.clicked.connect(self.remove)
        for x in (self.b_eye, self.b_lock, self.b_edit, self.b_del):
            h.addWidget(x)
        o.addLayout(h)
        self.b_find = VK.button("Buscar el archivo…", "ghost", "search")
        self.b_find.clicked.connect(self.relink)
        o.addWidget(self.b_find)
        v.addWidget(self.one)
        v.addStretch(1)
        return w

    def _p_look(self) -> QWidget:
        w, v = self._side("Cómo se ve")
        v.addWidget(VK.note("Tono de piel", "muted"))
        g = QGridLayout()
        g.setSpacing(6)
        self.b_tone = {}
        grp = QButtonGroup(w)
        for i, (k, c) in enumerate(INK.TONES.items()):
            b = QPushButton(k)
            b.setObjectName("chip")
            b.setCheckable(True)
            px = QPixmap(26, 26)
            px.fill(QColor(c))
            b.setIcon(QIcon(px))
            b.setAccessibleName(f"Tono {k}")
            b.clicked.connect(lambda _=False, x=k: self.set_tone(x))
            grp.addButton(b)
            g.addWidget(b, i // 3, i % 3)
            self.b_tone[k] = b
        self.b_tone[self.tone].setChecked(True)
        v.addLayout(g)
        self.look_say = VK.note("En pieles oscuras los colores se apagan; aquí se nota.", "muted")
        v.addWidget(self.look_say)
        self.s_from, self.s_power = QSlider(Qt.Horizontal), QSlider(Qt.Horizontal)
        self.s_from.setRange(-90, 90)
        self.s_power.setRange(20, 120)
        for t, s, x in (("Luz desde", self.s_from, self.light[0]), ("Fuerza de la luz", self.s_power, self.light[1])):
            v.addWidget(VK.note(t, "muted"))
            s.setValue(x)
            s.setAccessibleName(t)
            s.valueChanged.connect(lambda _: self.canvas.set_light(self.s_from.value(), self.s_power.value() / 100))
            v.addWidget(s)
        b = VK.button("Guardar imagen…", "ghost", "image")
        b.clicked.connect(self.save_image)
        v.addWidget(b)
        v.addWidget(VK.note("Es una simulación orientativa: la tinta de verdad cambia con cada piel y con el tiempo.", "faint"))
        v.addStretch(1)
        return w

    def _p_body(self) -> QWidget:
        w, v = self._side("Mover el cuerpo")
        self.fixed = VK.note("Un escaneo o un objeto es una forma fija: no se dobla. Para ver cómo se estira el dibujo, pruébalo en el cuerpo.", "empty")
        v.addWidget(self.fixed)
        self.b_onbody = VK.button("Probarlo en el cuerpo", "ghost")
        self.b_onbody.clicked.connect(self.new_model)
        v.addWidget(self.b_onbody)
        self.bend = QWidget()
        o = QVBoxLayout(self.bend)
        o.setContentsMargins(0, 0, 0, 0)
        o.setSpacing(8)
        self.b_on = QCheckBox("Encendido")
        self.b_on.setChecked(True)
        self.b_on.setToolTip("Apagado, se esconden los puntos y el cuerpo se queda como está.")
        self.b_on.toggled.connect(self._bending)
        o.addWidget(self.b_on)
        h = QHBoxLayout()
        self.c_part = QComboBox()
        for k, x in J.PARTS.items():
            self.c_part.addItem(x[0], k)
        self.c_part.setAccessibleName("Parte del cuerpo")
        self.c_part.activated.connect(lambda _: self._part(self.c_part.currentData()))
        h.addWidget(self.c_part, 1)
        self.seg_hand, self.b_hand = _seg((("L", "Izquierdo"), ("R", "Derecho")), lambda k: self._part(self.part, k))
        h.addWidget(self.seg_hand)
        o.addLayout(h)
        self.rows = QGridLayout()
        o.addLayout(self.rows)
        o.addWidget(VK.note("Posturas rápidas", "muted"))
        self.quick = QGridLayout()
        self.quick.setSpacing(6)
        o.addLayout(self.quick)
        self.bend_mm = QWidget()
        h = QHBoxLayout(self.bend_mm)
        h.setContentsMargins(0, 0, 0, 0)
        self.mm = {}
        for k, t in (("rest", "Medida normal"), ("bent", "Doblado")):
            c = VK.Card()
            c.lay.setContentsMargins(10, 7, 10, 7)
            c.lay.setSpacing(2)
            c.add(VK.note(t, "muted"))
            self.mm[k] = QLabel("")
            self.mm[k].setObjectName("h1")
            self.mm[k].setAccessibleName(t)
            c.add(self.mm[k])
            h.addWidget(c, 1)
        o.addWidget(self.bend_mm)
        o.addWidget(VK.note("El stencil usa siempre la medida normal.", "muted"))
        self.bend_say = VK.note("", "warn")
        o.addWidget(self.bend_say)
        o.addWidget(VK.note("También así puedes mover el tatuaje, cambiar su tamaño y girarlo. Los pliegues son orientativos.", "faint"))
        self.b_normal = VK.button("Volver a la postura normal", "ghost", "undo")
        self.b_normal.clicked.connect(lambda: self.set_pose({}, "Volver a la postura normal"))
        o.addWidget(self.b_normal)
        v.addWidget(self.bend)
        v.addStretch(1)
        self.sliders: dict = {}
        self.b_quick: list = []
        return w

    def _p_setup(self) -> QWidget:
        w = self.setup = BU.BodySetup(_seg)
        w.changed.connect(lambda s, k: self.set_body(s, key=f"body-{self.map_id}-{k}" if k else None))
        w.under.connect(self.set_underwear)
        w.save.connect(self.save_body)
        w.look.connect(lambda: self._panel("look"))
        w.done.connect(lambda: self._panel(""))
        return w

    def _p_fit(self) -> QWidget:
        from tattoo.fit_ui import FitPanel
        w = self.fit = FitPanel()
        w.changed.connect(lambda s, k, how: self.set_body(s, "Ajustar el cuerpo", key=f"fit-{self.map_id}-{k}" if how == "eye" else None))
        w.back.connect(self._fit_back)
        w.other.connect(lambda: self._panel("setup"))
        w.focus.connect(self._tape_on)
        self.canvas.tugged.connect(self._tugged)
        return w

    # ------------------------------------------------------------------ ajustarlo al cliente (D-533)
    def _fit_back(self) -> None:
        self.fit.want = {}
        self.fit._known[self.fit._id(self.fit.start)] = dict(self._first_want)
        self.set_body(self.fit.start, "Volver al cuerpo de antes")
        self.fit.show_spec(self.fit.start)

    def _tape_on(self, k: str) -> None:
        self.canvas.tape = k
        self.canvas.update()

    def _tugged(self, k: str, mm: float, done: bool) -> None:
        from tattoo.fit_ui import cm
        if done:
            self.ask()
        elif self.fit.put(k, mm, "eye"):
            for t in self.canvas.tapes:
                t.update(mm=self.fit.now[t["key"]], text=f"{BF_NAMES[t['key']]} {cm(self.fit.now[t['key']])} cm")

    def _fitting(self, on: bool) -> None:
        """Se ajusta con el cuerpo en su postura normal, que es como se mide; al salir vuelve la que tenía."""
        c = self.canvas
        if on == self._fit_on:
            return
        self._fit_on = on
        self.b_sheet.setVisible(not on)
        self.b_client.setVisible(on)
        self.props.setVisible(not on)                                                        # el tamaño del tatuaje, después: taparía la cabeza
        c.tapes, c.before = [], None
        if on:
            m = self.map()
            want = {}
            if m.get("client"):
                try:
                    want = (CL.load(self.view.cfg, m["client"])["body"] or {}).get("measured") or {}
                except CL.ClientError:
                    pass
            self._kept, self.pose, self._mark = dict(self.pose), {}, True
            self._first_want = want
            self.fit.begin(m["body"], want)
            c.tape = self.fit.key
            self._client_button()
            self.choose("")                                                                  # sus tiradores taparían los de la cinta
        else:
            self.pose, self._mark, self.for_client = self._kept, False, ""
        self._sync_pose()
        self._place()
        self.ask()

    def _client_button(self) -> None:
        m = self.map()
        cid = m and (m.get("client") or self.for_client)
        who = CU.name_of(self.view.cfg, cid) if cid else ""
        self.b_client.setText(f"Guardar en {who}" if who else "Guardar en el cliente…")
        self.fit.say_saved(f"Lo que cambies se guarda en la ficha de {who}, cifrado y solo en este equipo." if m and m.get("client") else
                           "Hasta que lo guardes en un cliente, estas medidas no son de nadie.")

    def save_client(self) -> None:
        """El cuerpo ajustado pasa a la ficha del cliente, con sus medidas y los tatuajes que lleva colocados."""
        m, cfg = self.map(), self.view.cfg
        if m is None or not isinstance(m.get("body"), dict):
            return
        cid = m.get("client") or self.for_client or CU.pick(self, cfg)
        if not cid:
            return
        try:
            old = CL.load(cfg, cid)["body"]
            if not m.get("client") and old and not self._sure(f"{CU.name_of(cfg, cid)} ya tiene su cuerpo guardado. ¿Lo cambias por este?", "Cambiarlo"):
                return
            b = BB.named(cfg, m["name"])                                                     # guardado antes con nombre: es el suyo y se borrará con lo demás
            CL.save_body(cfg, cid, m["body"], self.fit.want, b["id"] if b and BF.clean(b["spec"]) == BF.clean(m["body"]) else "")
            CL.wear(cfg, cid, self.doc, m["id"])
        except (CL.ClientError, BF.BodyError, OSError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", f"No se ha podido guardar en el cliente. {claro(e)}")
            return
        self.view.forget_history()                                                           # deshacer no puede devolver ese cuerpo al proyecto como si no fuera de nadie
        self._client_button()
        self.fit.say_saved(f"✓ Guardado en la ficha de {CU.name_of(cfg, cid)}, cifrado y solo en este equipo.")
        self.fill()

    def use_client(self, cid: str) -> None:
        """El cuerpo guardado de un cliente, en este proyecto."""
        from tattoo import body as TB
        m = next((x for x in self.doc["bodymaps"] if x.get("client") == cid), None)
        if m is None:
            m = TB.add(self.doc, {}, "Cuerpo del cliente")
            try:
                CL.wear(self.view.cfg, cid, self.doc, m["id"])
            except CL.ClientError as e:
                self.doc["bodymaps"].remove(m)
                QMessageBox.information(self, "TATTOO STUDIO", str(e))
                return
            self.view._changed("Añadir dónde probarlo")
        self.open_map(m["id"])

    # ------------------------------------------------------------------ el modelo
    @property
    def doc(self) -> dict | None:
        return self.view.doc

    def map(self) -> dict | None:
        return next((m for m in self.doc["bodymaps"] if m["id"] == self.map_id), None) if self.doc else None

    def placed(self) -> dict | None:
        m = self.map()
        return next((p for p in m["placements"] if p["id"] == self.pick), None) if m else None

    def folder(self) -> str:
        return TS.drawings_dir(self.view.cfg, self.doc["id"])

    def refresh(self) -> None:
        """El proyecto ha cambiado (otro abierto, deshacer…)."""
        self.draft, self.new, self.settle = None, False, ""
        self.canvas.carry = False
        maps = self.doc["bodymaps"] if self.doc else []
        if not maps:
            self.map_id = ""
            self.canvas.stage = self.canvas.surface = None
            self._detach()
            self.setCurrentIndex(0)
            return
        if self.map() is None:
            self._use(maps[-1]["id"])
        self._back_to_pose()
        if self.currentIndex() == 0:
            self.setCurrentIndex(1)
        self._follow()
        self.fill()
        self.ask()

    def open_map(self, mid: str) -> None:
        self._use(mid)
        self.setCurrentIndex(1)
        self.refresh()

    def _use(self, mid: str) -> None:
        self.map_id, self._refit = mid, True
        m = self.map()
        self.pose = J.kept(m.get("pose")) if m and isinstance(m.get("body"), dict) else {}   # como se dejó
        self.pick = m["placements"][-1]["id"] if m and m["placements"] else ""
        self.canvas.stage = None
        self._look_at = 1.8 if self.pick else 0.0

    def new_model(self, kind: str = "body") -> bool:
        if self.doc is None:
            return False
        from tattoo.model_ui import ModelDialog
        d = ModelDialog(self.view.cfg, self.doc, self)
        d.choose(kind or "body")                                                             # un botón manda False
        ok = d.exec() == d.DialogCode.Accepted
        if d.scan:
            import scan_ui
            scan_ui.open_scan(self.view.host or self.window(), "forearm" if d.kind == "scan" else "object")
        if not ok or d.map is None:
            return False
        self.view._changed("Añadir dónde probarlo")
        self.open_map(d.map["id"])
        did = self.view._cur_design()
        if did is not None and not d.map["placements"]:
            self.carry(did["id"])
        return True

    def _fill_models(self) -> None:
        m = self.model_menu
        m.clear()
        m.addSection("En este proyecto")
        for x in self.doc["bodymaps"]:
            a = m.addAction(I.icon("check", 16) if x["id"] == self.map_id else QIcon(), self._model_name(x), lambda k=x["id"]: self.open_map(k))
            a.setData(x["id"])
        cur, mine = self.map(), BB.listing(self.view.cfg)
        people = [x for x in CL.listing(self.view.cfg) if "error" not in x]
        if people:
            m.addSection("El cuerpo de un cliente")
            for x in people:
                m.addAction(I.icon("lock", 16), x["name"], lambda k=x["id"]: self.use_client(k))
        if mine:
            m.addSection("Tus cuerpos")
            for b in mine:
                m.addAction(I.icon("part3d", 16), f"{b['name']}, {b['spec']['height_mm'] / 10:.0f} cm", lambda x=b: self.use_body(x))
        m.addSeparator()
        if cur and isinstance(cur.get("body"), dict):
            m.addAction(I.icon("sliders", 16), "Configurar el cuerpo…", lambda: self._panel("setup"))
            m.addAction(I.icon("rulers", 16), "Ajustar el cuerpo a tu cliente…", lambda: self._panel("fit"))
        m.addAction(I.icon("lock", 16), "Usar un escaneo…", lambda: self.new_model("scan"))
        m.addAction(I.icon("plus", 16), "Otro modelo…", self.new_model)
        if mine:
            sub = m.addMenu("Quitar de tus cuerpos")
            for b in mine:
                sub.addAction(b["name"], lambda x=b: self.forget_body(x))
        if cur:
            m.addAction(I.icon("trash", 16), "Borrar este escaneo…" if cur["private"] else "Quitar este modelo…", self.forget_model)

    def _model_name(self, m: dict) -> str:
        s = m.get("body")
        if not isinstance(s, dict):
            return f"{m['name']} · {PL.KINDS[m['kind']]}"
        from tattoo import body as TB
        s = BF.clean(s)
        who = CU.name_of(self.view.cfg, m["client"]) if m.get("client") else BF.SEX[s["sex"]].lower() if m["name"] == TB.auto_name(s) else m["name"]
        return f"Cuerpo · {who}, {s['height_mm'] / 10:.0f} cm"

    # ------------------------------------------------------------------ configurar el cuerpo
    def set_body(self, spec: dict, label: str = "Cambiar el cuerpo", name: str = "", key: str | None = None) -> None:
        """Otro cuerpo debajo de los mismos tatuajes: ni su sitio ni sus milímetros cambian (D-319)."""
        from tattoo import body as TB
        m = self.map()
        if m is None or not isinstance(m.get("body"), dict):
            return
        self.cancel()
        TB.configure(m, spec, name)
        self.view._changed(label, key)
        self._dress(m)
        self.b_model.setText(self.b_model.fontMetrics().elidedText(self._model_name(m), Qt.ElideRight, 210))
        self.ask()

    def set_underwear(self, on: bool) -> None:
        """«Ropa interior» (D-322), solo en el cuerpo de PhootFlow: los tatuajes no se mueven."""
        from tattoo import body as TB
        m = self.map()
        if m is None or not isinstance(m.get("body"), dict) or TB.dressed(m) == on:
            return
        self.cancel()
        TB.dress(m, on)
        self.view._changed("Poner la ropa interior" if on else "Quitar la ropa interior")
        self._dress(m)
        self.ask()

    def set_garment(self, part: str, key: str) -> None:
        """Otra prenda, arriba o abajo (D-532): los tatuajes no se mueven y la vista tampoco."""
        from tattoo import body as TB
        m = self.map()
        if m is None or not isinstance(m.get("body"), dict) or TB.garments(m)[part] == key:
            return
        self.cancel()
        TB.wear(m, part, key)
        self.view._changed("Cambiar la prenda de arriba" if part == "top" else "Cambiar la prenda de abajo")
        self._dress(m)
        self.ask()

    def _fill_wear(self) -> None:
        from tattoo import body as TB
        m = self.map()
        if m is not None and isinstance(m.get("body"), dict):
            self.wear_menu.show_wear(BF.clean(m["body"])["sex"], TB.garments(m))

    def _dress(self, m: dict) -> None:
        """Los botones de la ropa, como está el proyecto."""
        from tattoo import body as TB
        moves = isinstance(m.get("body"), dict)
        for w in (self.seg_dress, self.b_wear, self.b_adjust):
            w.setVisible(moves)
        self.setup.b_save.setVisible(not m.get("client"))                                    # el de un cliente no se guarda con los demás, que no van cifrados
        self.b_body.setText("Mover el cuerpo" if moves else "Probarlo en el cuerpo")
        self.b_body.setToolTip("Dobla el brazo, la pierna, el torso o la cabeza: el tatuaje va con la piel" if moves else
                               "Esto es una forma fija: no se dobla. Para ver cómo se estira el dibujo, pruébalo en el cuerpo.")
        if moves:
            on = TB.dressed(m)
            self.b_dress[on].setChecked(True)
            self.setup.b_under.setChecked(on)
            self.b_wear.setEnabled(on)
            sex, now = BF.clean(m["body"])["sex"], TB.garments(m)
            self.b_wear.setAccessibleDescription(", ".join(names(sex, k)[now[k]] for k in (("top", "bottom") if sex == "female" else ("bottom",))))
            self._fill_wear()
        self._place()

    def use_body(self, b: dict) -> None:
        """Uno de los guardados: cambia el cuerpo que hay o, sobre un escaneo o un objeto, se añade al proyecto."""
        from tattoo import body as TB
        m = self.map()
        if m is not None and isinstance(m.get("body"), dict):
            if m.pop("client", None):                                                        # deja de ser el del cliente; su ficha no cambia
                m["name"] = ""
            self.set_body(b["spec"], "Cambiar el cuerpo", b["name"])
            self.setup.show_spec(m["body"])
            return
        m = TB.add(self.doc, b["spec"], b["name"])
        self.view._changed("Añadir dónde probarlo")
        self.open_map(m["id"])

    def save_body(self) -> None:
        from tattoo import body as TB
        m = self.map()
        s = BF.clean(m["body"])
        name = self._ask_name("" if m["name"] == TB.auto_name(s) else m["name"])
        if not name:
            return
        old = BB.named(self.view.cfg, name)
        if old is not None and old["name"] != m["name"] and not self._sure(f"Ya tienes un cuerpo que se llama «{old['name']}». ¿Lo cambias por este?", "Cambiarlo"):
            return
        try:
            b = BB.save(self.view.cfg, name, s)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", f"No se ha podido guardar: {claro(e)}")
            return
        if m["name"] != b["name"]:
            m["name"] = b["name"]
            self.view._changed("Poner nombre al cuerpo")
        self.fill()

    def _ask_name(self, now: str) -> str:
        t, ok = QInputDialog.getText(self, "Guardar cuerpo", "Nombre. Se queda en este ordenador.", text=now)
        return " ".join(t.split()) if ok else ""

    def forget_body(self, b: dict) -> None:
        if self._sure(f"«{b['name']}» deja de salir en tus cuerpos. Los proyectos que lo usan no cambian.", "Quitar"):
            BB.remove(self.view.cfg, b["id"])

    def _inset(self) -> None:
        """El tatuaje de cerca mientras se configura el cuerpo; no sale si taparía demasiado."""
        la = self.canvas.current()
        on = self.panel_key == "setup" and la is not None and self.draft is None and self.canvas.width() > 560 and self.canvas.height() > 420
        if on:
            self.inset.put(self.canvas.close_up(round(BU.INSET * self.devicePixelRatioF())), la["size_mm"])
            self._place()
        self.inset.setVisible(on)

    def forget_model(self) -> None:
        m = self.map()
        if m is None:
            return
        if m["private"]:
            text = "Se borra el escaneo de este PC, con los tatuajes colocados en él. Tus diseños no se tocan. No se puede deshacer."
            yes = "Borrar el escaneo"
        else:
            text, yes = "Se quita del proyecto con los tatuajes colocados en él. Tus diseños y el archivo del modelo no se tocan.", "Quitar"
        if not self._sure(text, yes):
            return
        if m["private"]:
            try:
                left = TS.forget_scan(self.view.cfg, self.doc, m["id"])
            except OSError as e:
                QMessageBox.warning(self, "TATTOO STUDIO", f"No se ha podido borrar: {claro(e)}")
                return
            self.view.forget_history()                                                       # deshacer no puede traer de vuelta un escaneo borrado
            if left:
                QMessageBox.information(self, "TATTOO STUDIO", f"Borrado del proyecto. El archivo que elegiste sigue donde estaba:\n{left}")
        else:
            self.doc["bodymaps"].remove(m)
            self.view._changed("Quitar el modelo")
        self.refresh()
        self.view._refresh_project()

    def _sure(self, text: str, yes: str) -> bool:
        b = QMessageBox(QMessageBox.Question, "TATTOO STUDIO", text, parent=self)
        b.addButton("Cancelar", QMessageBox.RejectRole)
        ok = b.addButton(yes, QMessageBox.DestructiveRole)
        b.exec()
        return b.clickedButton() is ok

    # ------------------------------------------------------------------ pedir y enseñar
    def ask(self) -> None:
        m = self.map()
        if m is None or self.view.frame.current() != "body_mapping":
            return
        m = copy.deepcopy(m)
        if self.draft is not None:
            i = next((i for i, p in enumerate(m["placements"]) if p["id"] == self.draft["id"]), None)
            if i is None:
                m["placements"].append(self.draft)
            else:
                m["placements"][i] = self.draft
        self.gen += 1
        self.wait.setVisible(self.canvas.stage is None)
        self.b_lost.hide()
        self._place()
        self.engine.ask({"gen": self.gen, "map": m, "assets": copy.deepcopy(self.doc["assets"]), "folder": self.folder(), "pose": dict(self.pose), "tone": self.tone,
                         "pick": self.draft["id"] if self.draft else self.pick, "colors": self.colors, "live": dict(self.live), "tape": self._fit_on})

    def _failed(self, mid: str, why: str) -> None:
        if mid == self.map_id:
            m = self.map()
            self.canvas.stage = self.canvas.surface = None
            self.canvas.show_result(None, None, [])                                          # lo de antes no es este modelo: no se queda a la vista
            self.canvas.say = ""
            self._refit = True
            self.wait.setText(why)
            self.wait.show()
            self.b_lost.setVisible(m is not None and not m["private"] and not isinstance(m.get("body"), dict) and not os.path.isfile(m["path"]))
            self._place()

    def find_model(self) -> None:
        """El archivo del modelo se ha movido: se dice dónde está ahora y los tatuajes siguen en su sitio."""
        from tattoo import stage as S
        from tattoo.model_ui import FILES
        m = self.map()
        if m is None:
            return
        f, _ = QFileDialog.getOpenFileName(self, "Buscar el archivo del modelo", os.path.dirname(m["path"]), FILES)
        if not f:
            return
        try:
            topo = S.from_scene(S.read_model(f, m.get("units"))[0]).topo
        except (PL.SurfaceError, ValueError, OSError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
            return
        if any(p["anchor"]["topo"] != topo for p in m["placements"]) and not self._sure(
                "Ese archivo no es el mismo modelo: los tatuajes que tenías colocados no se verán en él. ¿Usarlo de todos modos?", "Usarlo"):
            return
        m["path"] = os.path.abspath(f)
        self.view._changed("Buscar el archivo del modelo")
        self.refresh()

    def _show(self, r: dict) -> None:
        if r["map"] != self.map_id or self.map() is None:
            return
        first = self.canvas.stage is None or self._refit
        self.wait.hide()
        self.wait.setText("Preparando el modelo…")
        self.last = r
        c = self.canvas
        c.stage, c.person = r["stage"], r["stage"].moves
        ids = {x["id"] for x in r["layers"]}
        c.pick_id = self.draft["id"] if self.draft else self.pick if self.pick in ids else ""
        rep = r["report"]
        c.red = bool(rep) and not rep["can"]
        c.legend = self.colors and rep is not None and rep["can"]
        hid = rep.get("covered", 0) if rep else 0
        c.warn = ("Aproximado. Comprueba el tamaño sobre la piel" if self.map()["kind"] == "scan" else
                  f"La prenda tapa un {hid * 100:.0f} % del tatuaje" if hid >= 0.01 else r["notes"].get(self.pick, "").split(":")[0] if rep is None else "")
        self._tape(r)
        c.show_result(r["scene"], r["surface"], r["layers"], first, (r["pose"], r["stage"]) != getattr(self, "_seen", None) and self._pull is None)
        self._seen = (r["pose"], r["stage"])
        if first:
            self._refit = False
        if self._look_at and c.current() is not None:
            if c.look_at_tattoo(self._look_at):                                             # si no, con el siguiente resultado
                self._look_at = 0.0
        self._joints()
        self._say(r)
        self._inset()
        if r["gen"] == self.gen and not r["quick"]:
            if self.settle:
                self._commit(rep)
            for t in self.timing:
                if t.get("shown") is None:
                    t["shown"] = time.perf_counter()

    def _tape(self, r: dict) -> None:
        """La cinta, donde cae en el cuerpo que se ve, y el perfil del de antes."""
        c = self.canvas
        if not self._fit_on or not r.get("tape"):
            return
        from tattoo import tape as TA
        from tattoo.fit_ui import cm
        c.tapes = [{"key": k, "p": q, "mm": self.fit.now[k], "both": k in TA.SIDES, "text": f"{BF_NAMES[k]} {cm(self.fit.now[k])} cm"} for k, q in r["tape"].items()]
        s = r["surface"]
        if self._mark and not r["pose"] and self.fit._id(r["stage"].map["body"]) == self.fit._id(self.fit.start):
            self._mark, c.before = False, (s.p, s.wt, TA.edges(s.wt))
            if c.current() is None:
                c.see_all()

    def _say(self, r: dict) -> None:
        rep, p = r["report"], self.draft or self.placed()
        la = next((x for x in r["layers"] if p and x["id"] == p["id"]), None)
        self._busy_fill = True
        for s in (self.s_w, self.s_h, self.s_rot):
            s.setEnabled(p is not None and not p["locked"])
        for s in (self.s_w, self.s_h):                                                       # sin tatuaje no hay medida que enseñar
            s.setSpecialValueText("" if p else "—")
            if not p:
                s.setValue(s.minimum())
        if la:
            for s, x in ((self.s_w, la["size_mm"][0]), (self.s_h, la["size_mm"][1]), (self.s_rot, la["rot"] if la["rot"] <= 180 else la["rot"] - 360)):
                if not s.hasFocus() or self.draft is not None:
                    s.setValue(x)
        self._busy_fill = False
        note = r["notes"].get(p["id"], "") if p else ""
        if rep:
            bad = next((n for n in rep["notes"] if n["level"] == "error"), None)
            first = bad or next(iter(rep["notes"]), None)
            blank = rep["ink_mm2"] <= 0                                                      # recién empezado: no es un mal sitio
            self._fits = ("Aún sin dibujar" if blank else "✕ Aquí no se puede" if bad else "✓ Se adapta bien" if rep["worst"] < PL.NOTICE else
                          f"Se deforma {'mucho' if rep['worst'] >= PL.STRONG else 'un poco'}")
            self._fit_text()
            self.one_fit.setText("Aún sin dibujar: lo que dibujes aparece aquí." if blank else "✓ Se adapta bien." if first is None else first["text"] + (" Mientras esté en rojo no se queda colocado." if bad else
                                                                                              " Puedes dejarlo así: solo es un aviso."))
            a, b = rep["real_mm"]
            self.one_real.setText("" if a is None or b is None else f"Medida real sobre la piel: {a:.0f} × {b:.0f} mm")
        else:
            self._fits = ""
            self._fit_text()
            self.one_fit.setText(note)
            self.one_real.setText("")
        self.b_fit.setVisible(rep is not None)
        c = self.canvas
        if c.carry and c.red and first:
            c.say = first["text"].rstrip(".") + " · llévalo a otro sitio y haz clic"
        elif self.canvas.carry:
            c.say = "Lleva el dibujo a su sitio y haz clic para dejarlo"
        elif c.red and first:
            c.say = "Aún sin dibujar: lo que dibujes aparece aquí" if blank else first["text"]
        elif c.joints:
            c.say = f"Los puntos doblan {J.WHO[self.part]}; las asas cambian el tatuaje" if p else "Agarra un punto y arrastra: el cuerpo se dobla"
        elif self.draft is not None or r["quick"]:
            c.say = "Afinando el dibujo…"
        elif p and p["locked"]:
            c.say = "Con candado: no cambia aunque cambies su dibujo"
        elif self.mode == "both" and self.vector is not None:
            c.say = "✓ Al día con el dibujo"
        elif p:
            c.say = "Arrastra el tatuaje para moverlo · fuera de él, giras el modelo · la rueda acerca"
        else:
            c.say = "Arrastra para girar el modelo · la rueda acerca"
        if self.pose and rep and not r["quick"]:
            self.bend_say.setText("\n".join(J.tell(self.pose, rep)))
            b = r["bent"]
            ok = la is not None and b and all(x == x for x in b)
            self.mm["rest"].setText(f"{la['size_mm'][0]:.0f} × {la['size_mm'][1]:.0f} mm" if la else "")
            self.mm["bent"].setText(f"{b[0]:.0f} × {b[1]:.0f} mm" if ok else "—")             # una línea que cruza un pliegue o un hueco no se puede medir
        elif not self.pose:
            self.bend_say.setText("")
        self.setup.tell("" if la or p is None or not p["visible"] else note)                 # en este cuerpo no se ve: se dice donde se está mirando
        self.bend_say.setVisible(bool(self.bend_say.text()))
        self.bend_mm.setVisible(bool(self.pose) and la is not None)
        c.update()

    def _fit_text(self) -> None:
        """La frase entera si cabe; en un lado estrecho, solo su señal."""
        short = {"✓": "✓", "✕": "✕", "A": "…"}.get(self._fits[:1], "!") if self._fits else ""
        self.b_fit.setText(short if self.mode == "both" and self.right.width() < ROOMY else self._fits)
        self.b_fit.setToolTip(f"{self._fits}. Ver la deformación en colores" if self._fits else "Ver la deformación en colores")
        self.b_fit.setAccessibleName(self._fits)

    # ------------------------------------------------------------------ colocar
    def carry(self, did: str) -> None:
        """Lleva un diseño nuevo con el ratón hasta que se deja con un clic."""
        if self.map() is None:
            return
        self.cancel()
        self.new, self._new_did = True, did
        self.canvas.carry = True
        self.canvas.setFocus()
        self.canvas.say = "Lleva el dibujo a su sitio y haz clic para dejarlo"
        self.canvas.update()

    def _begin(self) -> dict | None:
        if self.draft is None:
            p = self.placed()
            if p is None or p["locked"]:
                return None
            self.draft = copy.deepcopy(p)
        return self.draft

    def _moved(self, ch: dict, done: bool) -> None:
        if self.new and self.draft is None:
            if "anchor" not in ch:
                return
            tmp = {**self.map(), "placements": []}
            try:
                self.draft = PL.place(self.doc, tmp, self._new_did, ch["anchor"])
            except (PL.SurfaceError, OSError, KeyError, ValueError) as e:
                self.cancel()
                QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
                return
        elif self._begin() is None:
            return
        self._last = next(iter(ch), getattr(self, "_last", "anchor"))
        if ch:
            tmp = {"placements": [self.draft]}
            try:
                PL.change(tmp, self.draft["id"], **ch)
            except PL.SurfaceError:
                return
        if done:
            self._release({"anchor": "Mover el tatuaje", "w_mm": "Cambiar el tamaño", "rot": "Girar el tatuaje"}[self._last])
        else:
            self.settle = ""
            self.ask()

    def _release(self, label: str) -> None:
        if self.draft is None:
            return
        self.canvas.carry = False
        self.settle = label
        self.ask()

    def _commit(self, rep: dict | None) -> None:
        """Ya se sabe cómo queda: si hay piel debajo, entra en el proyecto; si no, se queda en rojo, sin guardar."""
        label, self.settle = self.settle, ""
        if rep is None or not rep["can"] or self.draft is None:
            if self.new and self.draft is not None:                                          # uno nuevo sigue en la mano hasta que cabe o se cancela
                self.canvas.carry = True
                self._say(self.last)
            return
        m, p = self.map(), self.draft
        i = next((i for i, x in enumerate(m["placements"]) if x["id"] == p["id"]), None)
        if i is None:
            m["placements"].append(p)
        else:
            m["placements"][i] = p
        self.pick, self.draft, self.new = p["id"], None, False
        try:
            PL.keep_copy(self.doc, p, self.folder())
        except (PL.SurfaceError, OSError, ValueError):
            pass
        self.view._changed(label, key=f"{label}-{p['id']}" if label != "Colocar un tatuaje" else None)
        self.fill()
        self.view._refresh_project()
        self._say(self.last)
        self._sync2d()

    def cancel(self) -> None:
        had = self.draft is not None
        self.draft, self.new, self.settle = None, False, ""
        self.canvas.carry = False
        if had:
            self.ask()

    def _typed(self, what: str, x: float) -> None:
        if self._busy_fill:
            return
        p = self.draft or self.placed()
        if p is None:
            return
        la = next((y for y in (self.last or {}).get("layers", ()) if y["id"] == p["id"]), None)
        w, h = la["size_mm"] if la else p["size_mm"]
        self._moved({"rot": x % 360} if what == "rot" else {"w_mm": max(3.0, x if what == "w" else x * w / h)}, True)

    def choose(self, pid: str) -> None:
        if self.draft is not None and pid != self.draft["id"]:
            self.cancel()
        self.pick = pid
        self.canvas.choose(pid)
        self.fill()
        self.ask()
        self._sync2d()

    def remove(self) -> None:
        if self.draft is not None and self.new:
            self.cancel()
            return
        m, p = self.map(), self.placed()
        if p is None:
            return
        PL.remove(m, p["id"])
        self.draft = None
        self.pick = m["placements"][-1]["id"] if m["placements"] else ""
        self.view._changed("Quitar el tatuaje")
        self.fill()
        self.ask()
        self.view._refresh_project()

    def _flag(self, k: str) -> None:
        p = self.placed()
        if p is None:
            return
        self.cancel()
        PL.change(self.map(), p["id"], **{k: not p[k]})
        self.view._changed({"visible": "Ver u ocultar el tatuaje", "locked": "Candado del tatuaje"}[k])
        if k == "locked":
            self._follow()
        self.fill()
        self.ask()

    def _opacity(self, x: int) -> None:
        self.l_op.setText(f"{x} %")
        p = self.placed()
        if self._busy_fill or p is None or p["locked"]:
            return
        PL.change(self.map(), p["id"], opacity=x / 100)
        self.view._changed("Opacidad del tatuaje", key="op-" + p["id"])
        self.ask()

    def _reordered(self) -> None:
        m = self.map()
        ids = [self.lst.item(i).data(Qt.UserRole) for i in range(self.lst.count())][::-1]
        m["placements"].sort(key=lambda p: ids.index(p["id"]))
        self.view._changed("Ordenar los tatuajes")
        self.ask()

    def relink(self) -> None:
        p = self.placed()
        if p is None:
            return
        f, _ = QFileDialog.getOpenFileName(self, "Buscar el archivo", "", "Diseños (*.pfvector *.svg *.png *.jpg *.jpeg *.tif *.tiff *.webp);;Todos (*)")
        d = next((d for d in self.doc["designs"] if d["asset"] == p["asset"]), None)
        if not f or d is None:
            return
        old = d["asset"]
        try:
            PL.natural_mm(f)
            TM.relink(self.doc, d["id"], f)
        except (PL.SurfaceError, ValueError, OSError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
            return
        for m in self.doc["bodymaps"]:
            for q in m["placements"]:
                if q["asset"] == old:
                    q["asset"] = d["asset"]
        self.view._changed("Volver a enlazar")
        self._follow()
        self.fill()
        self.ask()

    # ------------------------------------------------------------------ la lista y los paneles
    def fill(self) -> None:
        m = self.map()
        if m is None:
            return
        fm = self.b_model.fontMetrics()
        self.b_model.setText(fm.elidedText(self._model_name(m), Qt.ElideRight, 210))
        self.private.setVisible(m["private"])
        self.b_list.setText(f"Tatuajes · {len(m['placements'])}")
        moves = isinstance(m.get("body"), dict)
        if not moves and self.panel_key in ("body", "fit"):                                            # se ha deshecho el cuerpo: aquí no hay nada que doblar
            self._panel("")
        self.fixed.setVisible(not moves)
        self.b_onbody.setVisible(not moves)
        self.bend.setVisible(moves)
        self.setup.show_spec(m["body"] if moves else None, self.setup.say.text(), m.get("underwear") is not False)
        if self.panel_key == "fit":
            self.fit.show_spec(m["body"])
        self._dress(m)
        self._busy_fill = True
        self.lst.clear()
        for p in reversed(m["placements"]):
            rec = self.doc["assets"].get(p["asset"]) or {}
            t = TT.thumbnail(self.view.cfg, rec) if rec else None
            if t is None and p.get("copy"):
                t = os.path.join(self.folder(), p["copy"])
            tags = [f"{p['size_mm'][0]:.0f} × {p['size_mm'][1]:.0f} mm · {p['opacity'] * 100:.0f} %"] + ["oculto"] * (not p["visible"]) + ["con candado"] * p["locked"]
            it = QListWidgetItem(TT.icon(QPixmap(t)) if t else I.icon("image", 44), f"{p['name']}\n{' · '.join(tags)}")
            it.setData(Qt.UserRole, p["id"])
            self.lst.addItem(it)
            if p["id"] == self.pick:
                self.lst.setCurrentItem(it)
        p = self.placed()
        self.one.setVisible(p is not None)
        self.b_sheet.setEnabled(p is not None)
        if p is not None:
            st = PL.state(self.doc, p)
            self.one_name.setText(p["name"])
            self.one_say.setText(f"No se encuentra «{p['name']}». Se sigue viendo su último dibujo." if st == "missing" else
                                 "Con candado: su dibujo ha cambiado, pero aquí no cambia." if st == "changed" and p["locked"] else "")
            self.one_say.setVisible(bool(self.one_say.text()))
            self.b_find.setVisible(st == "missing")
            self.b_edit.setEnabled(st != "missing")
            self.s_op.setValue(round(p["opacity"] * 100))
            self.s_op.setEnabled(not p["locked"])
            self.l_op.setText(f"{p['opacity'] * 100:.0f} %")
            self.b_eye.setIcon(I.icon("eye" if p["visible"] else "eye_off", 18))
            self.b_lock.setIcon(I.icon("lock" if p["locked"] else "unlock", 18))
        self._busy_fill = False
        self._part(self.part, self.hand)

    def _fill_add(self) -> None:
        m = self.add_menu
        m.clear()
        n = 0
        for d in self.doc["designs"]:
            rec = TM.design_asset(self.doc, d)
            if d["status"] == "descartado" or rec["kind"] == "design":
                continue
            t = TT.thumbnail(self.view.cfg, rec)
            m.addAction(QIcon(QPixmap(t)) if t else I.icon("image", 16), d["name"], lambda k=d["id"]: self.carry(k))
            n += 1
        if not n:
            m.addAction("Este proyecto aún no tiene diseños").setEnabled(False)

    def _panel(self, key: str) -> None:
        if key == "fit" and (self.map() is None or not isinstance(self.map().get("body"), dict)):
            key = ""
        self.panel_key = key
        self._fitting(key == "fit")
        for k, b in self.b_panel.items():
            b.setChecked(k == key)
        self.panel.setVisible(bool(key))
        if key:
            self.panel.setCurrentIndex(self.panels[key])
        if key == "body":
            self.b_on.setChecked(True)
        if key == "body" and self.canvas.stage is not None and self.canvas.current() is not None:
            self.canvas.look_at_tattoo(FAR)
        self._joints()
        if key in ("setup", "fit") and self.canvas.stage is not None and self.canvas.current() is not None:
            self.canvas.look_at_tattoo(FAR)                                                  # que se vea el cuerpo cambiar
        if self.last and self.map() is not None:
            self._say(self.last)
        self._inset()

    def set_colors(self, on: bool) -> None:
        self.colors = on
        for b in (self.b_fit, self.b_colors):
            b.blockSignals(True)
            b.setChecked(on)
            b.blockSignals(False)
        self.b_colors.setText("Quitar los colores" if on else "Ver la deformación en colores")
        self.ask()

    def set_tone(self, k: str) -> None:
        self.tone = k
        self.b_tone[k].setChecked(True)
        self.ask()

    def save_image(self) -> None:
        f, _ = QFileDialog.getSaveFileName(self, "Guardar imagen", f"{self.doc['name']} en 3D.png", "Imagen (*.png *.jpg)")
        if f:
            if not os.path.splitext(f)[1]:
                f += ".png"
            if not self.canvas.grab_image(2.0).save(f):
                QMessageBox.warning(self, "TATTOO STUDIO", "No se ha podido guardar la imagen.")

    # ------------------------------------------------------------------ las vistas
    def _look(self, yaw: float) -> None:
        cam = self.canvas.layout3d.cams[self.canvas.layout3d.main]
        cam.yaw, cam.pitch = yaw, 0.0
        self.canvas.cameraChanged.emit(self.canvas.layout3d.main)
        self.canvas.update()

    def _sides(self) -> None:
        cam = self.canvas.layout3d.cams[self.canvas.layout3d.main]
        self._look(-90 if abs(cam.yaw - 90) < 1 else 90)

    def see_tattoo(self) -> None:
        self.canvas.look_at_tattoo()

    # ------------------------------------------------------------------ mover el cuerpo
    def _part(self, part: str, hand: str | None = None) -> None:
        fresh = (part, hand or self.hand) != getattr(self, "_shown_part", None)
        self.part, self.hand = part, hand or self.hand
        self.c_part.setCurrentIndex(self.c_part.findData(part))
        _n, two, stems, _p = J.PARTS[part]
        self.seg_hand.setVisible(two)
        self.b_hand["L"].setText("Izquierda" if part == "leg" else "Izquierdo")
        self.b_hand["R"].setText("Derecha" if part == "leg" else "Derecho")
        self.b_hand[self.hand].setChecked(True)
        if fresh:
            self._shown_part = (self.part, self.hand)
            VK.clear_layout(self.rows)
            VK.clear_layout(self.quick)
            self.sliders, self.b_quick = {}, []
            for i, stem in enumerate(stems):
                k = J.key(stem, self.hand)
                lo, hi = J.limits(stem)
                s = QSlider(Qt.Horizontal)
                s.setRange(round(lo), round(hi))
                n = _spin("°", lo, hi)
                n.setFixedWidth(68)
                for w in (s, n):
                    w.setAccessibleName(J.SHORT[stem])
                s.valueChanged.connect(lambda x, y=k: self._slid(y, x))
                n.valueChanged.connect(lambda x, y=k: self._slid(y, x))
                self.rows.addWidget(VK.note(J.SHORT[stem], "muted"), i, 0)
                self.rows.addWidget(s, i, 1)
                self.rows.addWidget(n, i, 2)
                self.sliders[k] = (s, n)
            for i, (pic, name, values) in enumerate(J.QUICK[part]):
                b = QToolButton()
                b.setObjectName("personChip")
                b.setText(name.replace(" ", "\n", 1))                                       # en dos líneas: en una se cortaba
                b.setAccessibleName(name)
                b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
                f = os.path.join(PICS, pic + ".png")
                b.setIcon(QIcon(f) if os.path.isfile(f) else I.icon("part3d", 40))
                b.setIconSize(QSize(64, 64))
                b.setCheckable(True)
                b.clicked.connect(lambda _=False, x=values: self._quick(x))
                self.b_quick.append((b, values))
                self.quick.addWidget(b, i // 3, i % 3)
        self._sync_pose()

    def _bending(self, _on: bool) -> None:
        """El interruptor: apagado, se esconden los puntos y el cuerpo se queda como está (D-318)."""
        self._joints()
        if self.last and self.map() is not None:
            self._say(self.last)

    def _slid(self, k: str, x: float) -> None:
        if not self._busy_fill:
            self.set_pose(J.put(self.pose, k, x), key="pose-" + k)

    def _quick(self, values: dict) -> None:
        self._look_at = FAR
        self.set_pose(J.quick(self.pose, self.part, self.hand, values), "Cambiar la postura")

    def set_pose(self, pose: dict, label: str = "Mover el cuerpo", key: str | None = None) -> None:
        self.pose = {} if J.is_normal(pose) else pose
        self._sync_pose()
        self._keep_pose(label, key)
        self.ask()

    def _keep_pose(self, label: str, key: str | None = None) -> None:
        """La postura va en el proyecto, al momento, y es un paso de Ctrl+Z; un arrastre, uno solo, al soltar."""
        m = self.map()
        if self._pull is None and not self._fit_on and m is not None and isinstance(m.get("body"), dict) and J.kept(m.get("pose")) != self.pose:
            m["pose"] = dict(self.pose)
            self.view._changed(label, key)

    def _back_to_pose(self) -> None:
        """La del proyecto (se ha deshecho o rehecho algo)."""
        m = self.map()
        if self._fit_on or m is None or not isinstance(m.get("body"), dict):
            return
        self._pull, pose = None, J.kept(m.get("pose"))
        if pose != self.pose:
            self.pose, self._look_at = pose, FAR
            self._sync_pose()

    def _sync_pose(self) -> None:
        was, self._busy_fill = self._busy_fill, True
        for k, (s, n) in self.sliders.items():
            v = J.value(self.pose, k)
            s.setValue(round(v))
            n.setValue(v)
        self._busy_fill = was
        for b, values in self.b_quick:
            b.setChecked(J.same(J.quick(self.pose, self.part, self.hand, values), self.pose))
        self.b_normal.setEnabled(bool(self.pose))
        self._joints()

    def _joints(self) -> None:
        """Los puntos que se agarran, donde están en lo que se ve ahora."""
        c, r = self.canvas, self.last
        on = self.panel_key == "body" and self.b_on.isChecked() and c.stage is not None and c.stage.moves and r is not None
        c.joints = [] if not on else J.places(c.stage.body, self.pose if self._pull is None else self._pull[1], self.part, self.hand)
        for j in c.joints:
            j["deg"] = J.value(self.pose, j["controls"][0])
        c.update()

    def _bent(self, j: dict, delta, done: bool) -> None:
        if done:
            self._pull = None
            self._keep_pose("Mover el cuerpo")
            self.ask()
            return
        if delta is None:
            self._pull = (dict(self.pose), dict(self.pose), self.canvas.see())
            return
        if self._pull is None:                                                               # Ctrl+Z a mitad de arrastre
            return
        pose = J.pull(self.canvas.stage.body, self._pull[0], j, self._pull[2], delta)
        self._pull = (self._pull[0], pose, self._pull[2])
        self.set_pose(pose)

    # ------------------------------------------------------------------ el dibujo, a la vez
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._modes()
        if mode != "3d":
            self._attach()
            self._side_on("2d")
        else:
            self._detach()
            self._side_on("3d")
        if self.last and self.map() is not None:
            self._say(self.last)

    def _modes(self) -> None:
        self.b_mode[self.mode].setChecked(True)
        self.left.setVisible(self.mode != "3d")
        self.right.setVisible(self.mode != "2d")
        self.h2.setVisible(self.mode != "3d")
        self.h3.setVisible(self.mode == "both")
        self._float(self.mode == "3d")
        if self.mode == "both":
            try:
                self.split.set_share(float(self.view.qs.value(SPLIT, 0.45)))
            except (TypeError, ValueError):
                self.split.set_share(0.45)
        self._narrow()

    def _float(self, on: bool) -> None:
        """En 3D las medidas van sobre la piel, sin otra barra; con el dibujo al lado, en la cabecera de su mitad."""
        f = self.props
        if (f.parentWidget() is self.canvas) == on:
            return
        f.setObjectName("sessionChip" if on else "wsBand")
        if on:
            self.right_lay.removeWidget(f)
            f.setParent(self.canvas)
        else:
            self.right_lay.insertWidget(1, f)
        f.style().unpolish(f)
        f.style().polish(f)
        f.show()
        self._place()

    def bleed(self, low: int) -> None:
        """El marco: la piel llega hasta el borde de abajo y pasa por detrás de su barra; lo demás se queda por encima (`space_frame`)."""
        if low == self._low:
            return
        self._low = low
        self.left.layout().setContentsMargins(0, 0, 0, low)
        for w in (self.panel, self.widget(0), self.sheet):
            w.setContentsMargins(0, 0, 0, low)
        self._place()

    def _design_path(self) -> str:
        p = self.placed()
        return (self.doc["assets"].get(p["asset"]) or {}).get("path", "") if p else ""

    def _attach(self) -> None:
        """Pide prestada la vista de VECTOR con el dibujo del tatuaje elegido."""
        path, fresh = self._design_path(), False
        ok = path.lower().endswith(".pfvector") and os.path.isfile(path)
        host = self.view.host
        if ok and self.vector is None and hasattr(host, "borrow_view"):
            v = host.borrow_view("vector", self.view)
            if v is not None:
                self.vector, fresh = v, True
                self._compact(v, True)
                self.slot.addWidget(v)
                v.show()
                self.watch = VL.Watch(v, self._mine, self._stroke, self)
        if self.vector is not None and ok and not VL.same(self.vector.path or "", path):
            self.vector.save_now()
            self.vector.open_path(path, True)
            fresh = True
        if fresh and ok:                                                                     # también si VECTOR ya tenía abierto este dibujo
            QTimer.singleShot(0, self.vector, lambda v=self.vector: getattr(v, "canvas", None) and v.canvas.fit_artboard())    # el hueco es otro: sin esto podía quedar fuera de la vista
            self._inks(self.placed().get("design", ""))
        show = ok and self.vector is not None
        if self.vector is not None:
            self.vector.setVisible(show)
        self.inks.setVisible(show)
        self.no2d.setVisible(not show)
        ext, there = os.path.splitext(path)[1].lower(), os.path.isfile(path)
        self.no2d.setText("Elige un tatuaje para ver su dibujo." if not path else "No se encuentra el dibujo." if not there else
                          "Este diseño es un SVG. Para retocarlo aquí se hace una copia como dibujo de VECTOR: el tuyo no cambia." if ext == ".svg" else
                          "Este diseño es una imagen: no tiene líneas que se puedan mover. Conviértelo en vector para retocarlo aquí; la imagen no cambia."
                          if ext in IMAGES else "Este diseño se cambia en su editor, y al volver se actualiza aquí.")
        self.b_convert.setVisible(not show and there and ext in (".svg", *IMAGES))
        self.b_convert.setText("Retocarlo aquí" if ext == ".svg" else "Convertir en vector…")
        self.b_no2d.setVisible(not show and there and ext != ".svg")
        p = self.placed()
        self.h2.meta.setText(f"{p['name']} · {p['size_mm'][0]:.0f} × {p['size_mm'][1]:.0f} mm" if p else "")

    def _compact(self, v, on: bool) -> None:
        """En media pantalla, de VECTOR quedan sus herramientas y el dibujo. Al devolverlo, todo como estaba."""
        cv = getattr(v, "canvas", None)
        if on:
            docks = list(getattr(getattr(v, "host", None), "docks", {}).values())
            self._hidden = [w for w in [getattr(v, k, None) for k in ("vx_prec", "vx_sym", "vx_snap", "vx_undo", "vx_redo")] + docks + v.findChildren(QLabel, "vxLbl")
                            if w is not None and not w.isHidden()]
            self._groups = [(b, b.styleSheet(), b.minimumWidth()) for b in getattr(v, "vx_group_btn", {}).values()]
            for b, css, _w in self._groups:                                                  # los nombres de la barra, más juntos: dejan bajar el mínimo de este lado
                f = QFont(b.font())
                f.setBold(True)
                b.setStyleSheet(css + NARROW)
                b.setMinimumWidth(QFontMetrics(f).horizontalAdvance(b.text()) + 12)
            self._folds = [(f, f.is_open()) for f in (getattr(v, "refs_fold", None), getattr(v, "vx_fold", None)) if f is not None]
            for w in self._hidden:
                w.hide()
            for f, _o in self._folds:
                f.set_open(False, remember=False)
            self._style = copy.deepcopy(cv.current_style) if cv is not None else None
        else:
            for w in self._hidden:
                w.show()
            for f, o in self._folds:
                f.set_open(o, remember=False)
            for b, css, w in self._groups:
                now = b.styleSheet()                                                         # la de ahora, por si entretanto ha cambiado de noche a día
                b.setStyleSheet(now.removesuffix(NARROW) if now.endswith(NARROW) else css)
                b.setMinimumWidth(w)
            if self._style is not None and cv is not None:
                cv.current_style.clear()
                cv.current_style.update(self._style)
        v.vx_half = on
        mc = getattr(v, "mc", None)
        if on and mc is not None and getattr(mc, "at", ""):                                  # sus paneles, cerrados: en media pantalla taparían el dibujo
            self._was_open = mc.at
            super(type(mc), mc).close()
        elif not on and mc is not None and self._was_open:
            mc.open(self._was_open)
        if not on:
            self._was_open = ""
        card = getattr(v, "vx_card", None)
        if card is not None:                                                                 # trazo y tinta están en la fila de arriba
            card.setMaximumSize(*((0, 0) if on else (16777215, 16777215)))

    def _inks(self, did: str) -> None:
        """Trazo y tintas del estilo de este diseño."""
        d = TM.design(self.doc, did)
        st = ST.get(self.view.cfg, d["style"] if d else self.doc["style"])
        if self.vector is not None and getattr(self.vector, "canvas", None) is not None:
            self.vector.canvas.current_style.update(stroke_style(st))
        self._busy_fill = True
        self.s_line.setValue(st["tools"]["stroke_mm"])
        self._busy_fill = False
        VK.clear_layout(self.ink_row)
        for c in (st["tools"]["palette"] or ["#000000"])[:5]:
            b = QToolButton()
            b.setObjectName("iconBtn")
            px = QPixmap(18, 18)
            px.fill(QColor(c))
            b.setIcon(QIcon(px))
            b.setToolTip(f"Tinta {c}")
            b.clicked.connect(lambda _=False, x=c: self._ink("stroke", x))
            self.ink_row.addWidget(b)

    def _ink(self, k: str, x) -> None:
        if not self._busy_fill and self.vector is not None:
            self.vector._style(k, x)

    def _to_vector(self) -> None:
        path = self._design_path()
        self._detach()
        self.view.save_now()
        if self.view.open_in:
            self.view.open_in("vector", path)

    def _sync2d(self) -> None:
        if self.mode != "3d":
            self._attach()

    def _detach(self) -> None:
        if self.vector is not None and hasattr(self.view.host, "return_views"):
            self.view.host.return_views()

    def release(self, v) -> None:
        """El Shell recoge la vista prestada: se guarda y se sigue desde el archivo."""
        v.save_now()
        self.watch.stop()
        self.watch = None
        self._compact(v, False)
        self.slot.removeWidget(v)
        v.setParent(None)
        self.vector = None
        self.live.clear()
        self._follow()
        self.fill()
        self.ask()

    def _mine(self, path: str) -> bool:
        m = self.map()
        return bool(m) and any(VL.same((self.doc["assets"].get(p["asset"]) or {}).get("path", ""), path) for p in m["placements"])

    def convert(self) -> None:
        """Un tatuaje sin líneas que retocar: el SVG pasa a dibujo; una imagen, se vectoriza (el original no cambia)."""
        p, path = self.placed(), self._design_path()
        d = TM.design(self.doc, p.get("design", "")) if p else None
        if d is None:
            return
        if path.lower().endswith(".svg"):
            self.edit_design()
            return
        import vectorize_ui as VU
        action, job = VU.convert_to_vector(self, path, "tattoo", (("insert", "Usarlo en el tatuaje"),), name=d["name"], profile="logo_icon")
        if action == "insert":
            self.use_vector(d, VU.VE.get_engine().import_as(job, "svg"))

    def use_vector(self, d: dict, svg: str) -> None:
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".svg")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(svg)
            TM.svg_to_vector(self.doc, d["id"], TS.designs_dir(self.view.cfg, self.doc["id"]), tmp)
        except (OSError, ValueError, SyntaxError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", "No se ha podido convertir. " + claro(e))
            return
        finally:
            os.remove(tmp)
        self.view._changed("Convertir la imagen en vector")
        self.refresh()
        self._sync2d()

    def _stroke(self, path: str, photo: bytes) -> None:
        """Se ha soltado un trazo en VECTOR."""
        self.timing = self.timing[-20:] + [{"at": time.perf_counter(), "shown": None}]
        self.live = {path: photo}
        self.canvas.say = "Actualizando con el dibujo…"
        self.canvas.update()
        self.ask()

    def _follow(self) -> None:
        """Pone al día los tatuajes con sus archivos: no es un paso de Ctrl+Z, porque no lo has hecho aquí."""
        m = self.map()
        if m is None:
            return
        was = copy.deepcopy(m["placements"])
        PL.follow(self.doc, m, self.folder())
        if was != m["placements"]:
            for p in m["placements"]:
                d = TM.design(self.doc, p.get("design", ""))
                if d is not None and not p["locked"]:
                    TM.accept_change(self.doc, d["id"])
            self.view.quiet_change()

    def edit_design(self) -> None:
        p = self.placed()
        if p is None:
            return
        path = self._design_path()
        if path.lower().endswith((".pfvector", ".svg")) and hasattr(self.view.host, "borrow_view"):
            d = TM.design(self.doc, p.get("design", ""))
            if path.lower().endswith(".svg"):
                if d is None or not self.view.own_drawing(d):
                    return
                self.refresh()
            self.set_mode("both")
            return
        env = {".svg": "vector"}.get(os.path.splitext(path)[1].lower(), "edits")
        if self.view.open_in:
            self.view.save_now()
            self.view.open_in(env, path)

    # ------------------------------------------------------------------ la hoja
    def open_sheet(self) -> None:
        if self.placed() is None:
            return
        self.cancel()
        self.sheet.load(self.placed())
        self.setCurrentIndex(2)

    def close_sheet(self) -> None:
        self.setCurrentIndex(1)
        self.fill()
        self.ask()

    # ------------------------------------------------------------------ cuál manda y tamaños de ventana
    def _side_on(self, side: str) -> None:
        self.side = side
        self.h2.set_on(self.mode == "both" and side == "2d")
        self.h3.set_on(self.mode == "both" and side == "3d")
        self.view.set_undo_here(side == "3d" or self.vector is None)

    def eventFilter(self, o, e) -> bool:
        t = e.type()
        if t == QEvent.MouseButtonPress and self.mode == "both" and self.isVisible() and isinstance(o, QWidget):
            if self.left.isAncestorOf(o):
                self._side_on("2d")
            elif self.right.isAncestorOf(o):
                self._side_on("3d")
        elif t == QEvent.Resize and o is getattr(self, "canvas", None):
            self._place()
            self._fit_text()
        elif t == QEvent.Resize and self.vector is not None and o is getattr(self.vector, "canvas", None):
            a, b = e.oldSize(), e.size()                                                     # el dibujo sigue centrado, con su mismo zoom
            mc = getattr(self.vector, "mc", None)
            fit = getattr(mc, "_fit", None)
            if fit is not None and fit[0] == mc._where():                                    # si estaba encajado, se vuelve a encajar
                QTimer.singleShot(0, mc, lambda: mc._fit and mc._fit[1]())
            elif a.width() > 0 and hasattr(o, "pan"):
                o.pan = [o.pan[0] + (b.width() - a.width()) / 2, o.pan[1] + (b.height() - a.height()) / 2]
        return False

    def _place(self) -> None:
        w, h = self.canvas.width(), self.canvas.height() - self._low
        self.views.adjustSize()
        one = sum(x.sizeHint().width() + 8 for x in (self.b_body, self.b_adjust, self.seg_dress, self.b_wear) if not x.isHidden()) + 16
        stack = one > w - 28
        if stack != self._stack:                                                             # en media ventana, en dos filas
            self._stack = stack
            for x, at in ((self.b_body, (0, 0)), (self.b_adjust, (0, 1)), (self.b_wear, (1, 1) if stack else (0, 3)), (self.seg_dress, (1, 0) if stack else (0, 2))):
                self.tools_lay.addWidget(x, *at)
        self.tools_lay.activate()
        self.tools.adjustSize()
        t, v = self.tools, self.views
        apart = t.width() + v.width() + 40 <= w
        v.move(max(8, w - v.width() - 12), h - v.height() - 12)
        t.move(12, h - t.height() - 12 if apart else v.y() - t.height() - 8)
        self.canvas.low = self.canvas.height() - t.y() + 36
        top = 14
        if self.props.parentWidget() is self.canvas and not self._fit_on:
            self.props.adjustSize()
            self.props.move(12, 12)
            top = self.props.height() + 22
        self.canvas.top = top
        self.inset.move(14, max(top + 38, t.y() - self.inset.height() - 44))
        self.wait.adjustSize()
        self.wait.move(max(8, (w - self.wait.width()) // 2), h // 2)
        self.wait.raise_()
        self.b_lost.adjustSize()
        self.b_lost.move(max(8, (w - self.b_lost.width()) // 2), self.wait.geometry().bottom() + 10)
        self.b_lost.raise_()

    def _narrow(self) -> None:
        small = self.width() < 1060
        for b in (self.b_list, self.b_look):
            b.setVisible(not small)
        self.b_more.setVisible(small)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._narrow()

    def shutdown(self) -> None:
        QApplication.instance().removeEventFilter(self)
        if self.watch is not None:
            self.watch.stop()
        self.engine.stop()
        self.canvas.release_gl()
