"""SCULPT: la distribución «Estudio de escultura» (lámina «SCULPT A»): barra de contexto, botones redondos a dos columnas, el
lienzo, la barra de vistas y «Malla y capas». Aquí se enseña y se pregunta; lo que cambia algo está en `sculpt_view`.

El primer paso con un dibujo es la **profundidad**: los tres reguladores de cada parte (grosor, relieve y adelanto), con la
figura delante y el porqué de lo propuesto.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QEventLoop, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QMenu, QProgressBar, QPushButton, QScrollArea, QSlider, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

import brand_icons as BI
import fold_panel as FP
import forms_panels as FPN
import icons as IC
import render_icons as RI
import settings_link as SL
import shell_inside_old as OLD
from shell_rename import NameEdit
import sculpt_look as LK
import theme as T
from forms_canvas import ACCENT as _FORMS
from forms_panels import button, label, put
from render3d import model_import as MI
from render3d.gizmo import show
from render3d.pbr import grid_step
from render3d.views import VIEWS
from sculpt import doc as D
from sculpt import ai as AI
from sculpt import lathe as LA
from sculpt_ai_ui import QSS as AI_QSS
from sculpt_canvas import ACCENT, COLOR_TOOLS, LINES, MAX_PX, MIN_PX, WARPS, SculptViewer
from sculpt_color_ui import ColorSide
from textos import coma
from sculpt.shapes import SHAPES
from sculpt_jewel import JewelCard
from trip_band import TripBand

tr = SL.tr
# (grupo, [(clave, nombre, ayuda)])
GROUPS = (
    ("Color", (("paint", "Pincel de color", "Pinta sobre la figura; con Ctrl, borra lo pintado"),
               ("pick", "Cuentagotas", "Coge un color de la figura. Con el pincel, Alt + clic hace lo mismo"),
               ("fill", "Rellenar", "Cambia de color la zona que tocas, hasta donde empieza otro color"),
               ("erase", "Borrar lo pintado", "Vuelve a verse el color de debajo"))),
    ("Pinceles", (("clay", "Arcilla", "Añade una capa: rellena lo hundido y queda llana; con Ctrl, la quita"),
                  ("draw", "Dibujar", "Saca un cordón por donde pasas; con Ctrl, un surco"),
                  ("smooth", "Suavizar", "Quita bultos. Con Mayús suaviza cualquier pincel"),
                  ("grab", "Estirar", "Coge la zona y llévala con el ratón"),
                  ("inflate", "Inflar", "Saca volumen; con Ctrl, lo hunde"), 
                  ("flatten", "Aplanar", "Alisa hasta dejar la zona plana; con Ctrl, marca más el relieve"),
                  ("pinch", "Pellizcar", "Junta hacia el centro y marca aristas; con Ctrl, abre"), 
                  ("plane_cut", "Recortar plano", "Corta lo que asoma por encima del plano del primer toque; con Ctrl, rellena hasta él"),
                  ("texture", "Textura", "Escamas, poros, cuero… o el relieve de una foto tuya; con Ctrl, hacia dentro"))),
    ("Colocar", (("move", "Mover", "Lleva la parte a su sitio con el asa; puedes escribir los milímetros"),
                 ("rotate", "Girar", "Gira la parte por sus aros, de 15 en 15 grados; con Ctrl, libre"),
                 ("scale", "Escalar", "Más grande o más pequeña; por un solo eje, la estira"),
                 ("bend", "Doblar", "Toca por dónde y arrastra: un codo, una rodilla, una cola. Se ven los grados"),
                 ("twist", "Retorcer", "Toca y arrastra de lado: gira un extremo respecto al otro"),
                 ("copy", "Duplicar", "Una copia al lado, con lo que lleva encima"),
                 ("flip", "Al otro lado", "Una copia reflejada al otro lado del eje: el otro ojo, el otro brazo"))),
    ("Por una línea", (("tube", "Tubo", "Dibuja una línea sobre la figura y sale un tubo: un cable, un ribete, una manga"),
                       ("lock", "Mechón", "Pelo macizo: dibuja el mechón desde la raíz y acaba en punta. Los siguientes se juntan en la misma parte"),
                       ("rope", "Cuerda", "Tres cabos retorcidos a lo largo de la línea"),
                       ("braid", "Trenza", "Tres mechones que se cruzan a lo largo de la línea"),
                       ("beads", "Cuentas", "Bolas una detrás de otra: un collar, unos remaches, unos botones"))),
    ("Malla y simetría", (("symmetry", "Simetría X", "Repite cada trazo al otro lado del eje"),
                          ("mask", "Máscara", "Pinta lo que no se debe mover; con Ctrl, lo quita"),
                          ("remesh", "Remallar", "Reparte la malla de la parte para seguir esculpiendo"),
                          ("subdivide", "Subdividir", "Más detalle: cada triángulo de la parte, en cuatro"),
                          ("reduce", "Reducir", "Menos triángulos, la misma forma. Lo tapado con la máscara no cambia"))),
    ("Desde VECTOR", (("puff", "Inflar un dibujo", "Un dibujo de VECTOR o un SVG: cada capa, una parte"),
                      ("lathe", "Tornear un perfil", "Un perfil girado alrededor de un eje: un jarrón, una seta, un sombrero"),
                      ("ribbon", "Extruir un trazo", "Un trazo con grosor: cada capa, una parte llana"))),
)
NAMES = {k: n for _g, ts in GROUPS for k, n, _t in ts}
PLACE = ("move", "rotate", "scale")
BRUSHES = ("clay", "draw", "smooth", "grab", "inflate", "flatten", "pinch", "plane_cut", "texture", "mask")
TABS = (("brush", "Pinceles"), ("mesh", "Malla"), ("color", "Color"), ("vector", "Crear"))
STYLES = (("matte", "Mate"), ("clay", "Arcilla"), ("wire", "Alambre"), ("xray", "Rayos X"), ("shape", "Silueta"))
VIEW_BTNS = (("persp", "Perspectiva"), ("top", "Planta"), ("front", "Alzado"), ("left", "Perfil"), ("iso", "Iso"))
DETAILS = ((30_000, "Ligera"), (100_000, "Media"), (250_000, "Fina"), (500_000, "Muy fina"))
MESHES = {"reduce": (("Tres cuartas partes", 0.75), ("La mitad", 0.5), ("Una cuarta parte", 0.25), ("Una décima parte", 0.1)),
          "remesh": (("Los mismos", 1.0), ("El doble", 2.0), ("La mitad", 0.5))}
OWN = "Tiene su propia malla: ya no cambia con el grosor ni el relieve. «Quitar lo esculpido» la devuelve a su dibujo."
SEATS = (("plane", "En su plano, sin apoyarse"), ("wrap", "Sobre otra, siguiendo su curva"), ("surface", "Sobre otra, sin doblarse"))
HINT = {"stamp": "Toca para estampar; sin soltar, arrastra para girarla · Ctrl, hacia dentro", "": "Clic elige una parte; arrastrar por fuera gira la vista", "smooth": "Arrastra sobre la figura", "grab": "Coge una zona y tira",
        "inflate": "Arrastra sobre la figura · Ctrl hunde · Mayús suaviza", "pinch": "Arrastra por la arista · Ctrl abre",
        "clay": "Arrastra para poner una capa · Ctrl quita · Mayús suaviza", "draw": "Arrastra y dibuja un cordón · Ctrl, un surco",
        "flatten": "Arrastra para dejarlo plano · Ctrl marca el relieve",
        "plane_cut": "El primer toque pone el plano; arrastra para cortar · Ctrl rellena",
        "texture": "Arrastra para llenar · Ctrl, hacia dentro · Mayús suaviza",
        "mask": "Lo pintado no se mueve · Ctrl lo quita", "paint": "Pinta sobre la figura · Alt + clic coge un color de ella",
        "pick": "Toca la figura para coger su color", "fill": "Toca una zona para cambiarla de color", "erase": "Arrastra para volver al color de debajo",
        **dict.fromkeys(LINES, "Dibuja la línea sobre la figura · Alt + rueda, más gordo · con lápiz, la presión da el grosor"),
        "bend": "Toca por dónde se dobla y arrastra · Ctrl, sin saltos de 5°", "twist": "Toca la figura y arrastra de lado · Ctrl, sin saltos de 5°",
        "lock": "Dibuja el mechón desde la raíz hasta la punta; puede salirse y colgar · Alt + rueda, más gordo"}
HINT_PLACE = {"move": "Arrastra una flecha · Ctrl sin imán · escribe la medida y pulsa Intro", "rotate": "Arrastra un aro · Ctrl sin saltos · escribe los grados y pulsa Intro",
              "scale": "Arrastra el centro, o un eje para estirarla · escribe 150 % o los mm y pulsa Intro"}
AYUDAS = ("symmetry", "mask")                 # lo de esculpir que también sirve al pintar

QSS = FPN.QSS.replace(_FORMS, ACCENT) + f"""
QWidget#scTool QToolButton {{ border: 1px solid {T.EDGE}; border-radius: 23px; background: {T.SURFACE_2}; min-width: 44px; max-width: 44px;
    min-height: 44px; max-height: 44px; }}
QWidget#scTool QToolButton:hover {{ border-color: {T.EDGE_HOVER}; background: {T.SURFACE_3}; }}
QWidget#scTool QToolButton:checked {{ border: 2px solid {ACCENT}; background: {T.SURFACE_4}; }}
QWidget#scTool QToolButton:disabled {{ background: transparent; border-color: {T.LINE}; }}
QLabel#scName {{ color: {T.TEXT_SOFT}; font-size: 10.5px; }}
QFrame#scStep {{ background: {T.SURFACE_2}; border: 1px solid {ACCENT}; border-radius: 12px; }}
QToolButton#scTex {{ border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 13px; padding: 2px; }}
QToolButton#scTex:hover {{ border-color: {T.EDGE_HOVER}; }}
QToolButton#scTex:checked {{ border: 2px solid {ACCENT}; color: {LK.STRONG}; }}
QToolButton#fmBtn:checked {{ color: {LK.STRONG}; border-color: {ACCENT}; background: {T.SURFACE_4}; }}
QFrame#fmSeg QPushButton:disabled {{ color: {T.FAINT}; }}
QLabel#scBig {{ color: {LK.STRONG}; font-size: 13px; font-weight: 600; }}
QSlider::handle:horizontal {{ background: {ACCENT}; }}
QPushButton#scAi {{ border-color: {ACCENT}; }}
QFrame#scWell {{ background: {LK.veil(T.SURFACE, 240)}; border: 1px solid {T.OK}; border-radius: 10px; }}
QPushButton#scGo {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 10px; text-align: left; }}
QPushButton#scGo:hover, QPushButton#scGo:focus {{ border-color: {ACCENT}; }}
""" + AI_QSS


class Go(QPushButton):
    """Un botón con icono, título y una línea."""

    def __init__(self, icon: QPixmap, title: str, text: str, fn):
        super().__init__()
        self.setObjectName("scGo")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(56)
        self.setAccessibleName(tr(title))
        g = QGridLayout(self)
        g.setContentsMargins(12, 8, 12, 8)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(0)
        ic = QLabel()
        ic.setPixmap(icon)
        for w, at in ((ic, (0, 0, 2, 1)), (label(title, "scBig", False), (0, 1)), (label(text, "fmHint", False), (1, 1)), (label("›", "fmHint", False), (0, 2, 2, 1))):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            g.addWidget(w, *at)
        g.setColumnStretch(1, 1)
        self.clicked.connect(lambda *_: fn())


class Amount(QWidget):
    """Un regulador con su número al lado: `moved` mientras se arrastra."""
    moved = Signal(float)

    def __init__(self, text: str, lo: float, hi: float, unit: str, tip: str, dec: int = 1):
        super().__init__()
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setVerticalSpacing(1)
        self.k = 10 ** dec
        self.bar, self.num = QSlider(Qt.Horizontal), QDoubleSpinBox()
        self.num.setDecimals(dec)
        self.num.setSuffix(" " + unit)
        self.num.setFixedWidth(96)
        self.num.setKeyboardTracking(False)
        self.range(lo, hi)
        lb = label(text, "fmBody", False)
        g.addWidget(lb, 0, 0)
        g.addWidget(self.num, 0, 1)
        g.addWidget(self.bar, 1, 0, 1, 2)
        for w in (self, self.bar, self.num):
            w.setToolTip(tr(tip))
        self.bar.setAccessibleName(tr(text))
        self.num.setAccessibleName(tr(text))
        self.bar.valueChanged.connect(lambda v: self._go(v / self.k))
        self.num.valueChanged.connect(self._go)

    def range(self, lo: float, hi: float) -> None:
        for w, k in ((self.bar, self.k), (self.num, 1)):
            w.blockSignals(True)
            w.setRange(*((round(lo * k), round(hi * k)) if w is self.bar else (lo, max(hi * 4, hi))))
            w.blockSignals(False)

    def _go(self, v: float) -> None:
        self.put(v)
        self.moved.emit(float(v))

    def put(self, v: float) -> None:
        for w, x in ((self.bar, round(v * self.k)), (self.num, v)):
            w.blockSignals(True)
            w.setValue(x)
            w.blockSignals(False)

    def value(self) -> float:
        return self.num.value()


class PartTree(QTreeWidget):
    """Las partes, la de delante arriba. Se ordenan arrastrando; ojo y candado, con un clic."""
    ordered = Signal(str, int)                # parte, sitio nuevo contado desde arriba

    def __init__(self):
        super().__init__()
        self.setObjectName("fmTree")
        self.setColumnCount(3)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setIconSize(QSize(18, 18))
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setAccessibleName(tr("Partes de la figura"))
        h = self.header()
        h.setStretchLastSection(False)
        h.setMinimumSectionSize(28)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2):
            h.setSectionResizeMode(c, QHeaderView.Fixed)
            h.resizeSection(c, 32)

    def dropEvent(self, e) -> None:
        it, to = self.currentItem(), self.itemAt(e.position().toPoint())
        n = self.indexOfTopLevelItem(to) if to else self.topLevelItemCount()
        if to and self.dropIndicatorPosition() == QAbstractItemView.BelowItem:
            n += 1
        e.setDropAction(Qt.IgnoreAction)
        e.accept()
        if it:
            was = self.indexOfTopLevelItem(it)
            n -= n > was
            if n != was:
                self.ordered.emit(it.data(0, Qt.UserRole), n)


class PartName(NameEdit):
    """El nombre de una parte, escrito encima de su fila: Intro lo guarda y Esc deja el de antes."""

    def __init__(self, tree: PartTree, it, text: str, apply):
        self.tree, self.row = tree, it.data(0, Qt.UserRole)
        super().__init__(tree.viewport(), text, apply, height=28, font=13)
        self.setAccessibleName(tr("Nombre de la parte"))
        tree.verticalScrollBar().valueChanged.connect(self.put)

    def put(self, *_a) -> None:
        t = self.tree
        for i in range(t.topLevelItemCount()):
            it = t.topLevelItem(i)
            if it.data(0, Qt.UserRole) == self.row:
                r = t.visualItemRect(it)
                self.setGeometry(26, r.y() + (min(r.height(), 40) - 28) // 2, max(90, t.columnWidth(0) - 28), 28)


def dot(color: str) -> QIcon:
    """El color de una parte. Es del trabajo: va como números, que con el tema no cambian; el borde sí."""
    return _dot(QColor(color).getRgb())


@T.picture
def _dot(rgba: tuple) -> QIcon:
    from PySide6.QtGui import QPainter
    pm = QPixmap(36, 36)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(*rgba))
    p.setPen(QColor(T.EDGE_HOVER))
    p.drawEllipse(4, 4, 28, 28)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


class Ui(QObject):
    def __init__(self, v):
        super().__init__(v)
        self.v = v
        self.extra: list = []                    # lo que flota y ponen otros (la figura en marcha)
        v.setStyleSheet(QSS)
        root = QVBoxLayout(v)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.tab = "brush"
        self.bar = self._context()
        self.trip = TripBand("sculpt", v.shell, v.ready_to_leave)
        root.addWidget(self.trip)
        root.addWidget(self.bar)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)
        body.addWidget(self._tools())
        mid = QWidget()
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        self.viewer = SculptViewer()
        mv.addWidget(self.viewer, 1)
        mv.addWidget(self._bottom())
        body.addWidget(mid, 1)
        self.right = QFrame()
        self.right.setObjectName("fmSide")
        self.right.setProperty("assistantAvoid", True)
        self.right.setFixedWidth(316)
        body.addWidget(self.right)
        self.folds = [FP.Fold("sculpt", "parts", self.right, tr("Malla y capas"), "right", default_pin=True)]
        self._right()
        FP.install_tab(v, self.folds)
        self._floats()
        vw = self.viewer
        vw.layoutChanged.connect(self._views)
        vw.activeChanged.connect(lambda _i: self._views())
        vw.cameraChanged.connect(lambda _i: self._camera())
        vw.sizeWanted.connect(self.set_size)
        vw.installEventFilter(self)
        vw.cfg = v.cfg
        from sculpt_texture_card import Sheet, TextureCard
        self.tex = TextureCard(self)
        self.tex_sheet = Sheet(self, self.tex)
        self.brush()

    # ------------------------------------------------------------------ arriba
    def _context(self) -> QFrame:
        f = QFrame()
        f.setObjectName("fmCtx")
        f.setFixedHeight(52)
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 0, 12, 0)
        h.setSpacing(8)
        h.addWidget(label("ESCULPIR", "fmLbl", False))
        seg = QFrame()
        seg.setObjectName("fmSeg")
        seg.setFixedHeight(38)
        s = QHBoxLayout(seg)
        s.setContentsMargins(3, 3, 3, 3)
        s.setSpacing(2)
        self.tabs = {}
        for k, t in TABS:
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.clicked.connect(lambda _=0, k=k: self.v.pick_tab(k))
            s.addWidget(b)
            self.tabs[k] = b
        h.addWidget(seg)
        box = QWidget()
        self.opts, self.bar_lay = {}, QHBoxLayout(box)
        self.bar_lay.setContentsMargins(0, 0, 0, 0)
        self.bar_lay.addStretch(1)
        area = QScrollArea()                                  # si no cabe se desplaza: nunca ensancha la ventana
        area.setObjectName("fmScroll")
        area.setWidgetResizable(True)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setMinimumWidth(80)
        area.setFixedHeight(46)
        area.setWidget(box)
        h.addWidget(area, 1)
        # --- Pinceles
        w, r = self._opts("brush")
        r.addWidget(label("Tamaño", "fmHint", False))
        self.size = QSlider(Qt.Horizontal)
        self.size.setRange(MIN_PX, MAX_PX)
        self.size.setFixedWidth(110)
        self.size.setToolTip(tr("El círculo que ves en la figura ([ y ], o Alt + rueda)"))
        self.size.setAccessibleName(tr("Tamaño del pincel"))
        self.size.valueChanged.connect(self.set_size)
        self.size_lbl = label("", "fmBody", False)
        self.size_lbl.setFixedWidth(46)
        r.addWidget(self.size)
        r.addWidget(self.size_lbl)
        r.addWidget(label("Fuerza", "fmHint", False))
        self.force = QSlider(Qt.Horizontal)
        self.force.setRange(1, 100)
        self.force.setFixedWidth(90)
        self.force.setToolTip(tr("Con un lápiz, la presión manda dentro de esta fuerza"))
        self.force.setAccessibleName(tr("Fuerza del pincel"))
        self.force.valueChanged.connect(self.set_force)
        self.force_lbl = label("", "fmBody", False)
        self.force_lbl.setFixedWidth(40)
        r.addWidget(self.force)
        r.addWidget(self.force_lbl)
        self.fall = QComboBox()
        self.fall.setToolTip(tr("Cómo se apaga el pincel hacia el borde"))
        for k, t in (("soft", "Suave"), ("linear", "Recta"), ("sharp", "En punta"), ("flat", "Plana")):
            self.fall.addItem(tr(t), k)
        self.fall.activated.connect(lambda _i: self.set_falloff(self.fall.currentData()))
        r.addWidget(self.fall)
        self.edge_box = QWidget()
        e = QHBoxLayout(self.edge_box)
        e.setContentsMargins(0, 0, 0, 0)
        e.setSpacing(6)
        e.addWidget(label("Borde", "fmHint", False))
        self.edge = QSlider(Qt.Horizontal)
        self.edge.setRange(0, 100)
        self.edge.setFixedWidth(70)
        self.edge.setToolTip(tr("0 = borde nítido; 100 = se deshace desde el centro"))
        self.edge.setAccessibleName(tr("Borde del pincel de color"))
        self.edge.valueChanged.connect(self.set_edge)
        self.edge_lbl = label("", "fmBody", False)
        self.edge_lbl.setFixedWidth(40)
        e.addWidget(self.edge)
        e.addWidget(self.edge_lbl)
        r.addWidget(self.edge_box)
        self.tex_btn = button("Escamas", lambda: self.tex_sheet.open_at(self.tex_btn), "Qué dibujo, a qué tamaño y cuánto sale")
        r.addWidget(self.tex_btn)
        # --- Malla
        w, r = self._opts("mesh")
        self.fine = QToolButton()
        self.fine.setObjectName("fmBtn")
        self.fine.setPopupMode(QToolButton.InstantPopup)
        self.fine.setToolTip(tr("Cuántos triángulos: con más caben detalles más pequeños y todo va más despacio"))
        m = QMenu(self.fine)
        for n, t in DETAILS:
            m.addAction(f"{tr(t)} · {n:,}".replace(",", ".") + " " + tr("triángulos"), lambda n=n: self.v.set_detail(n))
        self.fine.setMenu(m)
        r.addWidget(self.fine)
        r.addWidget(button("Subdividir", lambda: self.v.press("subdivide"), "La parte elegida: cada triángulo, en cuatro"))
        self.mesh_btn = {}
        for k, t, tip in (("reduce", "Reducir", "Menos triángulos en la parte elegida"), ("remesh", "Remallar", "Triángulos nuevos y parejos")):
            b = self.mesh_btn[k] = QToolButton()
            b.setObjectName("fmBtn")
            b.setPopupMode(QToolButton.InstantPopup)
            b.setText(tr(t) + "  ▾")
            b.setToolTip(tr(tip))
            m = QMenu(b)
            m.aboutToShow.connect(lambda k=k, m=m: self.fill_mesh(k, m))
            b.setMenu(m)
            r.addWidget(b)
        r.addWidget(button("Quitar la máscara", lambda: self.v.set_mask("clear"), "De la parte elegida"))
        r.addWidget(button("Invertir la máscara", lambda: self.v.set_mask("invert"), "De la parte elegida"))
        r.addWidget(button("Separar la zona", lambda: self.v.split_zone(), "Lo tapado, en otra parte: las dos quedan cerradas y encajan"))
        r.addWidget(button("Sacar con grosor…", lambda: self.v.peel_zone(), "Lo tapado, como una pieza puesta encima: una prenda, una placa"))
        # --- Crear
        w, r = self._opts("vector")
        r.addWidget(button("Traer un dibujo…", self.v.bring_drawing, "De VECTOR o un SVG: cada capa, una parte", True))
        r.addWidget(button("Crear en 3D con IA…", lambda: self.v.create.start(), "De una imagen, en tu equipo", name="scAi"))
        b = self.forms = QToolButton()
        b.setObjectName("fmBtn")
        b.setPopupMode(QToolButton.InstantPopup)
        b.setText(tr("Forma básica") + "  ▾")
        b.setToolTip(tr("Una esfera, un cubo, un cilindro… para empezar sin dibujo o añadirla a la figura"))
        b.setMenu(self.fill_shapes(QMenu(b)))
        r.addWidget(b)
        b = self.more = QToolButton()
        b.setObjectName("fmBtn")
        b.setPopupMode(QToolButton.InstantPopup)
        b.setText(tr("Más") + "  ▾")
        m = QMenu(b)
        for t, fn in (("Tornear un perfil…", lambda: self.v.press("lathe")), ("Extruir un trazo…", lambda: self.v.press("ribbon")), ("Traer un modelo 3D…", self.v.bring_model)):
            m.addAction(tr(t), fn)
        b.setMenu(m)
        r.addWidget(b)
        self.again = button("Poner al día", self.v.refresh_drawing, "Vuelve a leer el dibujo. Lo esculpido no se toca")
        r.addWidget(self.again)
        self.depth_btn = button("Profundidad", lambda: self.v.set_step(True), "Grosor, relieve y adelanto de cada parte")
        r.addWidget(self.depth_btn)
        self.sym = QToolButton()
        self.sym.setObjectName("fmBtn")
        self.sym.setText(tr("Simetría X"))
        self.sym.setCheckable(True)
        self.sym.setToolTip(tr("Repite cada trazo al otro lado del eje (X)"))
        self.sym.clicked.connect(lambda on: self.v.set_symmetry(on))
        h.addWidget(self.sym)
        h.addSpacing(8)
        self.name = QToolButton()
        self.name.setObjectName("fmBtn")
        self.name.setPopupMode(QToolButton.InstantPopup)
        self.name.setToolTip(tr("La figura abierta: nueva, abrir, exportar y versiones"))
        m = QMenu(self.name)
        m.aboutToShow.connect(lambda: self.fill_file(m))
        self.name.setMenu(m)
        h.addWidget(self.name)
        self.out = button("Exportar…", self.v.export_dialog, "GLB, OBJ, 3MF o STL; se vuelve a leer para comprobarlo", True)
        h.addWidget(self.out)
        return f

    def _opts(self, key: str):
        w = QWidget()
        r = QHBoxLayout(w)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(6)
        self.bar_lay.addWidget(w)
        self.opts[key] = w
        return w, r

    def fill_shapes(self, m: QMenu) -> QMenu:
        for k, t in SHAPES.items():
            m.addAction(tr(t), lambda k=k: self.v.add_basic(k))
        return m

    def fill_mesh(self, how: str, m: QMenu) -> None:
        """Con cuántos triángulos se queda la parte elegida: los de ahora y los de después."""
        v, m_ = self.v, m
        m_.clear()
        was = v.tris(v.sel) if v.part else 0
        for t, k in MESHES[how]:
            n = max(4, round(was * k / 2) * 2)
            m_.addAction(f"{tr(t)} · {was:,} → {n:,}".replace(",", "."), lambda n=n: v.remake(how, n)).setEnabled(was > 0)
        m_.addSeparator()

        def other():
            n = v._number(tr("Triángulos de la parte (ahora tiene {n}):").format(n=f"{was:,}".replace(",", ".")), was // 2 if how == "reduce" else was, 4,
                          max(4, was) if how == "reduce" else 1_000_000)
            if n:
                v.remake(how, n)
        m_.addAction(tr("Otra cantidad…"), other).setEnabled(was > 0)

    def ask_mesh(self, how: str) -> None:
        self.set_tab("mesh")
        b = self.tool_btn[how]
        m = QMenu(b)
        self.fill_mesh(how, m)
        self.pop = m                                          # abierto hasta que se elija o se cierre
        m.popup(b.mapToGlobal(b.rect().topRight()))

    def ask_model(self, info: dict) -> tuple[str, str] | None:
        """El archivo no dice sus unidades: se elige viendo lo que mediría."""
        d = QDialog(self.v)
        d.setStyleSheet(QSS)
        OLD.wear(d, "sculpt")
        d.setWindowTitle("SCULPT")
        lay = QVBoxLayout(d)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(label("¿En qué unidades está?", "fmTitle", False))
        lay.addWidget(label("Este archivo no lo dice. Elige con la que salga el tamaño que esperas."))
        units = QComboBox()
        units.setAccessibleName(tr("Unidades del modelo"))
        for u, k in MI.UNITS.items():
            size = " × ".join(f"{coma(x * k):.4g}" for x in info["size"])
            units.addItem(f"{tr(MI.UNIT_NAMES[u]).capitalize()}  →  {size} mm" + (tr("  (lo más probable)") if u == info["suggest"] else ""), u)
        units.setCurrentIndex(units.findData(info["suggest"]))
        lay.addWidget(units)
        up = QCheckBox(tr("Ponerlo de pie: viene con lo de arriba en Z"))
        up.setToolTip(tr("Es lo normal en los archivos para imprimir en 3D"))
        up.setChecked(info["up"] == "Z")
        lay.addWidget(up)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancelar", d.reject))
        ok = button("Traer", d.accept, "", True)
        ok.setDefault(True)
        row.addWidget(ok)
        lay.addLayout(row)
        return (units.currentData(), "Z" if up.isChecked() else "Y") if d.exec() else None

    def ask_shut(self, opened: list[int], options: list[dict]) -> int | None:
        """El modelo viene abierto y al cerrarlo se rehace: antes se dice cuánto detalle pierde y se elige."""
        def dots(n):
            return f"{n:,}".replace(",", ".")
        had = sum(opened)
        d = QDialog(self.v)
        d.setStyleSheet(QSS)
        OLD.wear(d, "sculpt")
        d.setWindowTitle("SCULPT")
        d.setMinimumWidth(440)
        lay = QVBoxLayout(d)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(label("Este modelo tiene la superficie abierta", "fmTitle", False))
        lay.addWidget(label("Para esculpirlo hay que cerrarlo, y se rehace con triángulos nuevos. Tu archivo no cambia."))
        pick = QComboBox()
        pick.setAccessibleName(tr("Detalle al cerrarlo"))
        for o in options:
            if o["fits"]:
                n = o["detail"]
                long = "menos de un minuto" if n <= 60_000 else "un par de minutos" if n <= 250_000 else "varios minutos"
                pick.addItem(f"{dots(o['tris'])} {tr('triángulos')} · {tr(long)}", (n, o["tris"]))
        lay.addWidget(pick)
        said = label("")
        lay.addWidget(said)

        def tell():
            has = pick.currentData()[1]
            said.setText(f"{tr('De')} {dots(had)} {tr('a')} {dots(has)}: " + tr("se pierde detalle" if has < 0.98 * had else "se conserva casi todo el detalle"))
        pick.currentIndexChanged.connect(tell)
        tell()
        if not all(o["fits"] for o in options):
            lay.addWidget(label("Con más detalle no cabe en la memoria libre de este equipo. Cierra otros programas y vuelve a traerlo."))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancelar", d.reject))
        ok = button("Cerrarlo y traer", d.accept, "", True)
        ok.setDefault(True)
        row.addWidget(ok)
        lay.addLayout(row)
        return pick.currentData()[0] if d.exec() else None

    def set_tab(self, k: str) -> None:
        self.tab = k
        for n, b in self.tabs.items():
            put(b, n == k)
        for n, w in self.opts.items():
            w.setVisible(n == k or n == "brush" and k == "color")
        self.fall.setVisible(k != "color")
        self.edge_box.setVisible(k == "color")
        for title, head, items in self.groups:                # a la izquierda, lo de pintar o lo de esculpir
            some = False
            for key, ws in items:
                on = (title == "Color" or key in AYUDAS) if k == "color" else title != "Color"
                some |= on
                for w in ws:
                    w.setVisible(on)
            head.setVisible(some)
            head.setText(tr("Ayudas" if k == "color" and title != "Color" else title).upper())

    def fill_file(self, m: QMenu) -> None:
        v = self.v
        m.clear()
        for it in (("Nueva figura", "Ctrl+N", v.new_doc), ("Abrir…", "", v.open_dialog), ("Cambiar el nombre…", "", v.rename), None,
                   ("Traer un dibujo de VECTOR o un SVG…", "Ctrl+I", v.bring_drawing),
                   ("Crear en 3D con IA…", "", lambda: v.create.start()), ("Traer un modelo 3D…", "", v.bring_model),
                   ("Escanear un objeto con el móvil…", "", v.scan),
                   ("Tornear un perfil…", "", lambda: v.press("lathe")), ("Extruir un trazo…", "", lambda: v.press("ribbon")), ("Exportar…", "Ctrl+E", v.export_dialog),
                   ("Enviar a RENDER", "", v.to_render), ("Llevar a IMPRESIÓN 3D", "", v.to_print), None,
                   ("Deshacer", "Ctrl+Z", v.undo), ("Rehacer", "Ctrl+Y", v.redo), None,
                   ("Guardar una versión", "Ctrl+S", lambda: v.save_now(True)), ("Duplicar la figura", "", v.duplicate)):
            if it is None:
                m.addSeparator()
                continue
            t, key, fn = it
            a = m.addAction(tr(t) + (f"\t{key}" if key else ""), fn)
            if t in ("Llevar a IMPRESIÓN 3D", "Guardar una versión", "Duplicar la figura"):         # sin figura no harían nada
                a.setEnabled(bool(v.model.doc["parts"]))
        old = m.addMenu(tr("Volver a una versión"))
        for r in v.versions()[:15]:
            when = time.strftime("%d/%m · %H:%M", time.localtime(r["when"]))
            old.addAction(when + (f" · {r['label']}" if r.get("label") else ""), lambda p=r["path"]: v.restore(p))
        old.setEnabled(not old.isEmpty())

    # ------------------------------------------------------------------ izquierda
    def _tools(self) -> QScrollArea:
        area = QScrollArea()
        area.setObjectName("fmScroll")
        area.setFixedWidth(148)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        w.setObjectName("scTool")
        g = QGridLayout(w)
        g.setContentsMargins(10, 8, 8, 10)
        g.setHorizontalSpacing(2)
        g.setVerticalSpacing(2)
        self.tool_btn, self.groups, row = {}, [], 0
        for title, items in GROUPS:
            lb = label(title.upper(), "fmLbl")
            lb.setAlignment(Qt.AlignHCenter)
            lb.setContentsMargins(0, 6, 0, 2)
            g.addWidget(lb, row, 0, 1, 2)
            mine = []
            self.groups.append((title, lb, mine))
            for i, (k, name, tip) in enumerate(items):
                row += 2 * (i % 2 == 0) - (i == 0)
                b = QToolButton()
                b.setCheckable(True)
                b.setIcon(RI.icon({"pick": "dropper", "fill": "bucket", "copy": "asm_copy", "flip": "mirror"}.get(k, k), ACCENT, 22))
                b.setIconSize(QSize(22, 22))
                b.setCursor(Qt.PointingHandCursor)
                b.setAccessibleName(tr(name))
                b.clicked.connect(lambda _=0, k=k: self.v.press(k))
                b.tip = f"<b>{tr(name)}</b>%s<br>{tr(tip)}"
                b.setToolTip(b.tip % "")
                g.addWidget(b, row, i % 2, Qt.AlignHCenter)
                n = label(name, "scName")
                n.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
                g.addWidget(n, row + 1, i % 2)
                self.tool_btn[k] = b
                mine.append((k, (b, n)))
            row += 2
        g.setRowStretch(row, 1)
        w.setStyleSheet(f"QWidget#scTool {{ background: {T.SURFACE}; }}")
        area.setWidget(w)
        return area

    def keys(self, of: dict) -> None:
        """Las teclas en uso, en la ayuda de cada botón."""
        for k, key in of.items():
            if k in self.tool_btn and key:
                self.tool_btn[k].setToolTip(self.tool_btn[k].tip % f" · {key}")

    # ------------------------------------------------------------------ lo que flota
    def _floats(self) -> None:
        host = self.viewer
        self.views = QFrame(host)
        self.views.setObjectName("fmFloat")
        h = QHBoxLayout(self.views)
        h.setContentsMargins(10, 3, 4, 3)
        h.setSpacing(4)
        h.addWidget(label("VISTAS DEL MODELO", "fmLbl", False))
        self.modes = {}
        for k, t, ic in (("single", "Solo 3D", "cube"), ("quad", "Cuatro vistas", "grid4")):
            b = QPushButton(QIcon(RI.pixmap(ic, 14, ACCENT)), tr(t))
            b.setCheckable(True)
            b.clicked.connect(lambda _=0, k=k: self.set_mode(k))
            h.addWidget(b)
            self.modes[k] = b
        self.nav = QFrame(host)
        self.nav.setObjectName("fmFloat")
        h = QHBoxLayout(self.nav)
        h.setContentsMargins(6, 3, 12, 3)
        h.setSpacing(2)
        h.addWidget(button("⟲", lambda: self.turn(-45), "Girar la vista a la izquierda"))
        self.view_name = label("", "fmHint", False)
        h.addWidget(self.view_name)
        h.addWidget(button("⟳", lambda: self.turn(45), "Girar la vista a la derecha"))
        h.addWidget(button("−", lambda: self.zoom(1 / 1.25), "Alejar"))
        self.zoom_lbl = label("100 %", "fmHint", False)
        h.addWidget(self.zoom_lbl)
        h.addWidget(button("+", lambda: self.zoom(1.25), "Acercar"))
        h.addWidget(button("Encajar", self.fit, "Ver la figura entera (Ctrl+0)"))
        self.grid_lbl = label("", "fmHint", False)
        h.addWidget(self.grid_lbl)
        self.hint = QLabel(host)
        self.hint.setObjectName("fmHint")
        self.toast = QLabel(host)
        self.toast.setObjectName("fmSay")
        self.toast.setWordWrap(True)
        self.toast.hide()
        self._quiet = QTimer(self, singleShot=True, timeout=self.toast.hide)
        self.busy = QFrame(host)
        self.busy.setObjectName("fmFloat")
        h = QHBoxLayout(self.busy)
        self.busy_lbl, self.prog = label("", "fmHint", False), QProgressBar()
        self.prog.setObjectName("fmProg")
        self.prog.setTextVisible(False)
        self.prog.setFixedWidth(170)
        self.prog.setRange(0, 100)
        h.addWidget(self.busy_lbl)
        h.addWidget(self.prog)
        self.stop = button("Cancelar", lambda: self.v.cancel.set())
        h.addWidget(self.stop)
        self.busy.hide()
        self._late = QTimer(self, singleShot=True, interval=350, timeout=lambda: (self.busy.show(), self.busy.raise_(), self.place()))
        f = self.news = QFrame(host)
        f.setObjectName("fmFloat")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 6, 6, 6)
        h.setSpacing(6)
        self.news_lbl = label("", "fmBody", False)
        h.addWidget(self.news_lbl)
        h.addWidget(button("Poner al día", self.v.refresh_drawing, "Cambia color y contorno. Lo esculpido no se toca", True))
        self.news_add = button("Añadir también las nuevas", lambda: self.v.refresh_drawing(True), "Cada capa nueva del dibujo, una parte más")
        h.addWidget(self.news_add)
        h.addWidget(button("Ahora no", self.v.not_now, "La figura se queda como está"))
        f.hide()
        self.empty = self._empty(host)
        f = self.good = QFrame(host)
        f.setObjectName("scWell")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 8, 14, 8)
        h.addWidget(label("✓", "fmMagnet", False))
        self.good_lbl = label("", "fmBody", False)
        h.addWidget(self.good_lbl)
        f.hide()
        self._views()

    def _empty(self, host) -> QFrame:
        v = self.v
        f = QFrame(host)
        f.setObjectName("fmEmpty")
        f.setFixedWidth(430)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setObjectName("fmLogo")
        ic.setPixmap(BI.pixmap("sculpt", 44))
        lay.addWidget(ic, 0, Qt.AlignHCenter)
        lay.addWidget(label("De tu dibujo a una figura", "fmTitle", False), 0, Qt.AlignHCenter)
        t = label("Trae un dibujo con cada parte en su capa: la cabeza, los ojos, el cuerpo… Le das profundidad a cada una y después la esculpes.")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        lay.addWidget(button("Traer un dibujo de VECTOR o un SVG…", v.bring_drawing, "También puedes soltarlo aquí", True))
        lay.addWidget(button("Crear en 3D con IA desde una imagen…", lambda: v.create.start(), "En tu equipo. Sirve de base para esculpir"))
        t = label("O empieza con una forma", "fmHint", False)
        lay.addWidget(t, 0, Qt.AlignHCenter)
        g = QGridLayout()
        g.setSpacing(6)
        for i, (k, name) in enumerate(SHAPES.items()):
            g.addWidget(button(name, lambda k=k: v.add_basic(k), "Una forma lista para esculpir"), i // 4, i % 4)
        lay.addLayout(g)
        lay.addWidget(button("Traer un modelo 3D…", v.bring_model, "STL, OBJ, GLB, 3MF o PLY"))
        lay.addWidget(button("Escanear un objeto con el móvil…", v.scan, "Con fotos, a tamaño real y con color"))
        lay.addWidget(button("Abrir una figura guardada…", v.open_dialog))
        return f

    def tell(self) -> None:
        """El dibujo de partida ha cambiado: qué, y qué se puede hacer."""
        n, bits = self.v.news, []
        for k, t in (("shape", "contorno"), ("color", "color"), ("new", "capas nuevas"), ("gone", "ya no están")):
            names = n.get(k) or []
            if names:
                bits.append(f"{tr(t)}: {', '.join(names[:3])}" + (f" +{len(names) - 3}" if len(names) > 3 else ""))
        self.news_lbl.setText(tr("Tu dibujo ha cambiado") + " · " + " · ".join(bits))
        self.news_add.setVisible(bool(n.get("new")))
        self.news.setVisible(bool(bits))
        self.news.raise_()
        self.place()

    def eventFilter(self, o, e) -> bool:
        if o is self.viewer and e.type() in (QEvent.Resize, QEvent.Show):
            self.place()
        if o is self.foot and e.type() in (QEvent.Resize, QEvent.Show):
            self.fit_foot()
        return False

    def place(self) -> None:
        vw = self.viewer
        w, h = vw.width(), vw.height()
        self.empty.setVisible(not self.v.model.doc["parts"] and not self.v.busy)
        self.toast.setMaximumWidth(max(220, min(620, w - 60)))
        for f in (self.views, self.nav, self.busy, self.empty, self.hint, self.news, self.good, *self.extra):
            f.adjustSize()
        tw = min(self.toast.maximumWidth(), self.toast.fontMetrics().horizontalAdvance(self.toast.text()) + 36)
        self.toast.resize(tw, self.toast.heightForWidth(tw))
        self.views.move(max(8, (w - self.views.width()) // 2) if vw.layout3d.mode == "quad" else 14, 12)
        self.hint.move(16, 16 + self.views.height() + 4)
        self.hint.setVisible(vw.layout3d.mode != "quad")
        self.good.move(14, 24 + self.views.height() + self.hint.height())
        for f in self.extra:
            f.move(w - f.width() - 14, 12)
        self.nav.move((w - self.nav.width()) // 2, h - self.nav.height() - 14)
        self.toast.move((w - self.toast.width()) // 2, h - self.nav.height() - 28 - self.toast.height())
        self.news.move(max(8, (w - self.news.width()) // 2), 18 + self.views.height() + (0 if self.hint.isHidden() else self.hint.height() + 6))
        self.busy.move((w - self.busy.width()) // 2, 18 + self.views.height() + (self.news.height() + 34 if not self.news.isHidden() else 0))
        self.empty.move(max(0, (w - self.empty.width()) // 2), max(0, (h - self.empty.height()) // 2))

    def say(self, text: str, ms: int = 6000) -> None:
        if text:
            self.toast.setText(tr(text))
            self.toast.show()
            self.toast.raise_()
            self.place()
            self._quiet.start(ms)

    def well(self, text: str) -> None:
        """Una buena noticia que se queda hasta el primer trazo; «» la quita."""
        self.good_lbl.setText(tr(text))
        self.good.setVisible(bool(text))
        self.good.raise_()
        self.place()

    def working(self, text: str) -> None:
        """Lo que tarda, con Cancelar; lo que va rápido no parpadea."""
        self._late.stop()
        self.busy_lbl.setText(text)
        self.prog.setValue(0)
        if text:
            self._late.start()
        else:
            self.busy.hide()
            self.place()

    def progress(self, v: float, text: str) -> None:
        if self.v.busy:
            self.prog.setValue(round(100 * v))
            if text:
                self.busy_lbl.setText(text)
            self.busy.adjustSize()

    # ------------------------------------------------------------------ vistas
    def set_mode(self, mode: str) -> None:
        self.viewer.set_mode(mode)
        self._views()

    def look(self, name: str) -> None:
        self.viewer.set_view(name)
        self._views()

    def fit(self) -> None:
        self.viewer.fit()
        self._camera()

    def turn(self, a: float) -> None:
        cam = self.viewer.layout3d.cams[self.viewer.layout3d.active]
        if cam.ortho and getattr(cam, "view", "") != "iso":
            self.say("Las vistas planas no se giran: hazlo en la perspectiva")
            return
        cam.yaw += a
        self.viewer.update()

    def zoom(self, k: float) -> None:
        self.viewer.layout3d.cams[self.viewer.layout3d.active].zoom(1 / k)
        self.viewer.update()
        self._camera()

    def _views(self) -> None:
        lay = self.viewer.layout3d
        for k, b in self.modes.items():
            put(b, k == lay.mode)
        now = getattr(lay.cams[lay.active], "view", "")
        for k, b in self.view_btn.items():
            put(b, k == now)
        self.view_name.setText(tr("Perspectiva" if now == "persp" else VIEWS[now][0] if now in VIEWS else ""))
        self._camera()
        self.place()

    def _camera(self) -> None:
        lay = self.viewer.layout3d
        i = lay.active
        cam, r = lay.cams[i], self.viewer._rect(i)
        whole = type(cam)(getattr(cam, "view", "persp"))
        whole.yaw, whole.pitch, whole.roll, whole.ortho, whole.fov = cam.yaw, cam.pitch, cam.roll, cam.ortho, cam.fov
        whole.fit(self.viewer.bbox(), r[2] / max(r[3], 1))
        self.zoom_lbl.setText(f"{round(100 * whole.dist / max(cam.dist, 1e-9))} %")
        self.grid_lbl.setText(tr("Rejilla") + f" {show(grid_step(cam.half * 2 / max(r[3], 1)))}")

    # ------------------------------------------------------------------ abajo
    def _bottom(self) -> QFrame:
        f = QFrame()
        f.setObjectName("fmBar")
        f.setFixedHeight(50)
        f.setMinimumWidth(1)
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 0, 14, 0)
        h.setSpacing(8)
        self.view_btn = {}
        for k, t in VIEW_BTNS:
            b = button(t, lambda k=k: self.look(k), "", name="fmPill")
            b.setCheckable(True)
            h.addWidget(b)
            self.view_btn[k] = b
        h.addSpacing(10)
        self.style_lbl = label("Estilo", "fmHint", False)
        h.addWidget(self.style_lbl)
        seg = QFrame()
        seg.setObjectName("fmStyle")
        seg.setFixedHeight(34)
        s = QHBoxLayout(seg)
        s.setContentsMargins(3, 2, 3, 2)
        s.setSpacing(2)
        self.style_btn = {}
        for k, t in STYLES:
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.clicked.connect(lambda _=0, k=k: self.set_style(k))
            s.addWidget(b)
            self.style_btn[k] = b
        h.addWidget(seg)
        h.addSpacing(10)
        self.count = label("", "fmHint", False)
        h.addWidget(self.count)
        h.addStretch(1)                       # abajo a la derecha va la mascota
        self.foot = f
        f.installEventFilter(self)
        put(self.style_btn["matte"], True)
        return f

    def fit_foot(self) -> None:
        """Si no cabe todo, se van los rótulos (la cuenta de triángulos queda en la ayuda de «Estilo»); los botones nunca se cortan."""
        lay = self.foot.layout()
        for lab in (self.count, self.style_lbl):
            lab.setVisible(True)
        for lab in (self.count, self.style_lbl):
            lay.invalidate()
            if lay.minimumSize().width() <= self.foot.width():
                break
            lab.hide()

    def set_style(self, k: str) -> None:
        for n, b in self.style_btn.items():
            put(b, n == k)
        self.viewer.set_option("mode", {"wire": "wire", "clay": "clay", "shape": "shape"}.get(k, "shaded"))
        self.viewer.set_option("xray", k == "xray")

    # ------------------------------------------------------------------ derecha
    def _right(self) -> None:
        lay = QVBoxLayout(self.right)
        lay.setContentsMargins(14, 12, 12, 10)
        lay.setSpacing(7)
        h = QHBoxLayout()
        self.title = label("Malla y capas", "fmTitle")
        h.addWidget(self.title, 1)
        h.addWidget(self.folds[0].header())
        lay.addLayout(h)
        self.jewel = JewelCard(self.v)
        lay.addWidget(self.jewel)
        # --- el primer paso
        f = self.step = QFrame()
        f.setObjectName("scStep")
        s = QVBoxLayout(f)
        s.setContentsMargins(12, 10, 12, 10)
        s.setSpacing(6)
        s.addWidget(label("Primero, la profundidad", "scBig", False))
        t = label("Un dibujo no dice cuánto sobresale cada cosa. Esto es una propuesta por el tamaño y el sitio de cada capa: gira la "
                  "figura y cambia lo que no te cuadre.")
        t.setMinimumHeight(t.heightForWidth(262))
        s.addWidget(t)
        r = QHBoxLayout()
        r.addWidget(label("Alto", "fmHint", False))
        self.tall = QDoubleSpinBox()
        self.tall.setRange(1, 5000)
        self.tall.setDecimals(0)
        self.tall.setSuffix(" mm")
        self.tall.setKeyboardTracking(False)
        self.tall.setAccessibleName(tr("Alto de la figura"))
        self.tall.setToolTip(tr("El alto de la figura entera"))
        self.tall.editingFinished.connect(lambda: self.v.set_height(self.tall.value()))
        r.addWidget(self.tall)
        r.addStretch(1)
        r.addWidget(button("De lado", lambda: self.look("left"), "De perfil es como mejor se ve el grosor"))
        r.addWidget(button("De frente", self.v.look_front, "Como el dibujo, un poco girada"))
        s.addLayout(r)
        r = QHBoxLayout()
        self.which = label("", "fmHint", False)
        r.addWidget(self.which)
        r.addStretch(1)
        r.addWidget(button("‹", lambda: self.v.next_part(-1), "La parte anterior"))
        r.addWidget(button("Siguiente ›", lambda: self.v.next_part(1), "Pasar a la siguiente parte"))
        s.addLayout(r)
        s.addWidget(button("Así está bien: a esculpir", lambda: self.v.set_step(False), "Puedes volver aquí cuando quieras", True))
        lay.addWidget(f)
        self.color_side = ColorSide(self.v, self.viewer.color)
        self.color_area = QScrollArea()
        self.color_area.setObjectName("fmScroll")
        self.color_area.setWidgetResizable(True)
        self.color_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.color_side.setObjectName("fmTools")
        self.color_area.setWidget(self.color_side)
        self.color_area.hide()
        lay.addWidget(self.color_area, 1)
        self.none = label("Aún no hay ninguna figura.", "fmHint")
        lay.addWidget(self.none, 1, Qt.AlignTop)
        self.parts_lbl = label("PARTES · la de arriba, delante", "fmLbl")
        lay.addWidget(self.parts_lbl)
        t = self.tree = PartTree()
        t.currentItemChanged.connect(lambda i, _o: i and self.v.select(i.data(0, Qt.UserRole)))
        t.itemClicked.connect(self._clicked)
        t.itemDoubleClicked.connect(lambda i, c: c == 0 and self.v.rename_part(i.data(0, Qt.UserRole)))
        t.customContextMenuRequested.connect(self._menu)
        t.ordered.connect(self.v.order)
        lay.addWidget(t, 3)
        area = QScrollArea()
        area.setObjectName("fmScroll")
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.props = QWidget()
        self.props.setObjectName("fmTools")
        p = QVBoxLayout(self.props)
        p.setContentsMargins(0, 4, 6, 0)
        p.setSpacing(8)
        self.part_lbl = label("", "scBig")
        p.addWidget(self.part_lbl)
        self.why = label("")
        p.addWidget(self.why)
        p.addWidget(self._born())
        self.amount = {
            "thickness": Amount("Grosor", 0.2, 60, "mm", "De delante a atrás, en su punto más gordo"),
            "inflate": Amount("Relieve", 0, 100, "%", "0 = plano, como un recorte; 100 = redondo", 0),
            "depth": Amount("Adelanto", -40, 40, "mm", "Cuánto va por delante de su sitio (o por detrás)"),
            "back": Amount("Por detrás", 0, 100, "%", "0 = plano por la espalda; 100 = igual que por delante", 0)}
        for k, w in self.amount.items():
            w.moved.connect(lambda x, k=k: self.v.nudge(k, x / 100 if k in ("inflate", "back") else x))
            p.addWidget(w)
        self.seat = QComboBox()
        for k, t_ in SEATS:
            self.seat.addItem(tr(t_), k)
        self.seat.activated.connect(lambda _i: self.v.set_seat(self.seat.currentData(), self.on.currentData()))
        self.seat.setAccessibleName(tr("Dónde se apoya"))
        p.addWidget(self.seat)
        self.on = QComboBox()
        self.on.setAccessibleName(tr("Sobre qué parte"))
        self.on.activated.connect(lambda _i: self.v.set_seat(self.seat.currentData(), self.on.currentData()))
        p.addWidget(self.on)
        self.axis = QComboBox()
        self.axis.setAccessibleName(tr("Eje del torneado"))
        self.axis.setToolTip(tr("Por qué lado del perfil pasa el eje"))
        for k, t_ in LA.AXES.items():
            self.axis.addItem(tr("Eje: ") + tr(t_).lower(), k)
        self.axis.activated.connect(lambda _i: self.v.set_axis(self.axis.currentData()))
        p.addWidget(self.axis)
        from sculpt_line_card import LineCard
        self.line = LineCard(self)
        p.addWidget(self.line)
        from sculpt_warp_card import WarpCard
        self.warp = WarpCard(self)
        p.addWidget(self.warp)
        from sculpt_join_card import JoinCard
        self.join = JoinCard(self)
        p.addWidget(self.join)
        self.twin = QCheckBox(tr("Igual al otro lado"))
        self.twin.setToolTip(tr("Para una oreja o un brazo dibujados una vez, o para que los dos lados sean idénticos"))
        self.twin.clicked.connect(lambda on: self.v.set_twin(on))
        p.addWidget(self.twin)
        r = QHBoxLayout()
        self.color = button("Color…", self.v.pick_color, "El color de la parte y de su espalda")
        r.addWidget(self.color)
        self.paint = QCheckBox(tr("Con su dibujo"))
        self.paint.setToolTip(tr("El dibujo de la capa por delante, o solo su color"))
        self.paint.clicked.connect(lambda on: self.v.change("Pintura de la parte", paint="drawing" if on else "color"))
        r.addWidget(self.paint)
        r.addStretch(1)
        p.addLayout(r)
        self.back_to = button("Volver a lo propuesto", self.v.propose_part, "Los reguladores de esta parte, como al empezar")
        p.addWidget(self.back_to)
        p.addStretch(1)
        area.setWidget(self.props)
        self.props_area = area
        lay.addWidget(area, 5)

    def _born(self) -> QWidget:
        """Una parte hecha con IA: cuánto mide y por dónde seguir."""
        w = self.born = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(9)
        g = QGridLayout()
        g.addWidget(label("Malla", "fmHint", False), 0, 0)
        self.born_mesh = label("", "scBig", False)
        g.addWidget(self.born_mesh, 0, 1, Qt.AlignRight)
        g.addWidget(label("Alto", "fmHint", False), 1, 0)
        self.born_tall = QDoubleSpinBox()
        self.born_tall.setRange(1, 5000)
        self.born_tall.setDecimals(1)
        self.born_tall.setSuffix(" mm")
        self.born_tall.setKeyboardTracking(False)
        self.born_tall.setAccessibleName(tr("Alto de la parte"))
        self.born_tall.editingFinished.connect(lambda: self.v.set_part_height(self.born_tall.value()))
        g.addWidget(self.born_tall, 1, 1, Qt.AlignRight)
        lay.addLayout(g)
        lay.addWidget(label("Y AHORA", "fmLbl", False))
        lay.addWidget(Go(RI.pixmap("clay", 24, ACCENT), "Esculpir", "Arregla la forma con los pinceles", lambda: self.v.set_brush(self.v._sculpting)))
        lay.addWidget(Go(RI.pixmap("paint", 24, ACCENT), "Pintar color", "Cambia o completa los colores", lambda: self.v.set_brush("paint")))
        lay.addWidget(Go(BI.pixmap("render", 26), "Llevar a RENDER", "Luz, materiales y la imagen final", self.v.to_render))
        lay.addWidget(Go(BI.pixmap("print3d", 26), "Llevar a IMPRESIÓN 3D", "Entera, para revisarla e imprimirla", self.v.to_print))
        lay.addWidget(label("Es una sola pieza: el pelo y la camiseta no se mueven por separado. Para eso, parte de un dibujo de VECTOR con capas.", "fmHint"))
        return w

    def _clicked(self, it, col: int) -> None:
        pid = it.data(0, Qt.UserRole)
        if col == 1:
            self.v.flip(pid, "visible")
        elif col == 2:
            self.v.flip(pid, "locked")

    def _menu(self, at) -> None:
        it = self.tree.itemAt(at)
        if it:
            self.part_menu(it.data(0, Qt.UserRole)).exec(self.tree.viewport().mapToGlobal(at))

    def name_part(self, pid: str, was: str, put) -> bool:
        """Escribir el nombre encima de su fila. False si la lista no está a la vista ni se puede abrir."""
        import shell_frame_tasks as FT
        import shell_rename as SRN
        t, fc = self.tree, SRN._frame(self.v)
        if not t.isVisible() and fc is not None and (d := FT.here(fc)) is not None and "parts" in d.bt:
            d.open("parts")
            QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
        it = next((t.topLevelItem(i) for i in range(t.topLevelItemCount()) if t.topLevelItem(i).data(0, Qt.UserRole) == pid), None)
        if it is None or not t.isVisible():
            return False
        t.scrollToItem(it)
        PartName(t, it, was, put)
        return True

    def part_menu(self, pid: str) -> QMenu:
        v, m = self.v, QMenu(self.tree)
        p, n = D.get(v.model.doc, pid), v.place_of(pid)
        m.addAction(tr("Cambiar el nombre…"), lambda: v.rename_part(pid))
        m.addAction(tr("Ocultar" if p["visible"] else "Enseñar"), lambda: v.flip(pid, "visible"))
        m.addAction(tr("Quitar el candado" if p["locked"] else "Bloquear"), lambda: v.flip(pid, "locked"))
        m.addAction(tr("Ver solo esta" if not v.viewer.isolated else "Ver todas"), lambda: v.alone(pid))
        m.addSeparator()
        a = m.addAction(tr("Más adelante"), lambda: v.order(pid, n - 1))
        a.setEnabled(n > 0)
        a = m.addAction(tr("Más atrás"), lambda: v.order(pid, n + 1))
        a.setEnabled(n < len(v.model.doc["parts"]) - 1)
        m.addSeparator()
        for k in (*PLACE, "copy", "flip"):
            m.addAction(tr({"copy": "Duplicar", "flip": "Copiar al otro lado"}.get(k, NAMES[k])), lambda k=k: (v.select(pid), v.press(k))).setEnabled(not p["locked"])
        m.addSeparator()
        m.addAction(tr("Quitar lo esculpido"), lambda: v.unsculpt(pid)).setEnabled(v.is_sculpted(pid))
        m.addAction(tr("Borrar la parte"), lambda: v.remove(pid))
        return m

    # ------------------------------------------------------------------ poner al día
    def sync(self) -> None:
        v = self.v
        doc = v.model.doc
        self.name.setText(self.name.fontMetrics().elidedText(doc["name"], Qt.ElideRight, 150) + "  ▾")
        have = bool(doc["parts"])
        self.out.setEnabled(have)
        self.again.setVisible(bool(D.sources(doc)))
        self.depth_btn.setVisible(any(not p["own"] for p in doc["parts"]))
        painting = have and self.tab == "color"
        self.step.setVisible(v.step and have)
        self.title.setText(tr("Color" if painting else "Profundidad" if v.step and have else "Malla y capas"))
        for w in (self.parts_lbl, self.tree, self.props):
            w.setVisible(have and not painting)
        self.props_area.setVisible(have and not painting)
        self.none.setVisible(not have)
        self.color_area.setVisible(painting)
        if painting:
            self.color_side.sync()
        t = self.tree
        t.blockSignals(True)
        t.clear()
        for p in reversed(doc["parts"]):
            image = ((p["own"] or {}).get("ai") or {}).get("image")
            it = QTreeWidgetItem([p["name"] + (f"\n{tr('Creada con IA desde')} {image}" if image else ""), "", ""])
            it.setData(0, Qt.UserRole, p["id"])
            it.setFlags(it.flags() & ~Qt.ItemIsDropEnabled)
            it.setIcon(0, dot(p["color"]))
            it.setIcon(1, IC.icon("eye" if p["visible"] else "eye_off", 16, T.TEXT_SOFT if p["visible"] else T.FAINT))
            it.setIcon(2, IC.icon("lock" if p["locked"] else "unlock", 15, ACCENT if p["locked"] else T.FAINT))
            it.setToolTip(1, tr("Ocultar" if p["visible"] else "Enseñar"))
            it.setToolTip(2, tr("Bloqueada: no se esculpe ni se cambia" if p["locked"] else "Bloquear"))
            if not p["visible"]:
                it.setForeground(0, QColor(T.FAINT))
            t.addTopLevelItem(it)
            if p["id"] == v.sel:
                t.setCurrentItem(it)
        t.blockSignals(False)
        alone = len(doc["parts"]) == 1                        # una sola parte no necesita media columna
        t.setMaximumHeight(64 if alone else 16_777_215)
        self.part()
        n = sum(len(m["tri"]) for k, m in v.model._mesh.items())
        self.count.setText(f"{tr('Malla')} {n:,} ".replace(",", ".") + tr("triángulos") + " · " + tr("cerrada") if have else "")
        self.style_btn["matte"].parentWidget().setToolTip(self.count.text())
        self.fit_foot()
        self.fine.setText(f"{tr('Detalle')}: {n:,}".replace(",", ".") + "  ▾")
        drawn = any(not p["own"] for p in doc["parts"])
        self.fine.setEnabled(have and drawn)
        self.fine.setToolTip(tr("Cuántos triángulos: con más caben detalles más pequeños y todo va más despacio" if drawn or not have
                                else "Estas partes tienen su propia malla: usa Subdividir, Reducir o Remallar"))
        put(self.sym, v.viewer.symmetry is not None)
        put(self.tool_btn["symmetry"], v.viewer.symmetry is not None)
        self._camera()
        self.place()

    def part(self) -> None:
        """Los reguladores de la parte elegida."""
        v, p = self.v, self.v.part
        self.props.setEnabled(p is not None and not p["locked"])
        if p is None:
            self.part_lbl.setText("")
            self.why.setText("")
            self.line.sync()
            self.warp.sync()
            self.join.sync()
            return
        n = v.place_of(p["id"])
        self.which.setText(f"{n + 1} {tr('de')} {len(v.model.doc['parts'])}")
        self.part_lbl.setText(p["name"] + (" · " + tr("bloqueada") if p["locked"] else ""))
        self.why.setText((tr("Propuesta: ") + tr(p["why"])) if p["why"] else "")
        own = p["own"]
        if own:
            self.why.setText(tr(OWN) if own["kind"] == "mesh" else tr("Torneada") if own["kind"] == "lathe" else tr("Forma básica: esculpe en ella, o llévala a su sitio con Mover, Girar y Escalar") if own.get("shape") else tr("De un modelo 3D: conserva su propia malla") if own["kind"] == "model" else "")
        ai = bool(own and own.get("ai"))
        self.born.setVisible(ai)
        if ai:
            self.why.setText(tr(AI.told(own)))
            pos = v.model.mesh(p["id"])["pos"]
            self.born_mesh.setText(f"{v.tris(p['id']):,} ".replace(",", ".") + tr("triángulos"))
            self.born_tall.blockSignals(True)
            self.born_tall.setValue(float(pos[:, 1].max() - pos[:, 1].min()))
            self.born_tall.blockSignals(False)
        self.part_lbl.setVisible(not ai or p["locked"])
        self.amount["depth"].setVisible(not ai or len(v.model.doc["parts"]) > 1)
        for w in (self.color, self.paint):
            w.setVisible(not ai)
        lathed = bool(own) and own["kind"] == "lathe"
        self.axis.setVisible(lathed)
        if lathed:
            self.axis.setCurrentIndex(max(0, self.axis.findData(own["axis"])))
            self.axis.setEnabled(not v.is_sculpted(p["id"]))
            self.axis.setToolTip(tr("Ya está esculpida: para cambiar el eje, quita antes lo esculpido" if v.is_sculpted(p["id"]) else
                                    "Por qué lado del perfil pasa el eje"))
        self.line.sync()
        self.warp.sync()
        self.join.sync()
        if own and own.get("curves"):
            self.why.setText("")
        self.why.setVisible(bool(self.why.text()))
        self.back_to.setVisible(bool(p["why"]) and not own)
        for w in (self.amount["thickness"], self.amount["inflate"], self.amount["back"], self.seat, self.twin):
            w.setVisible(not own)
        th, big = v.model.thickness(p["id"]), v.size() * 0.5
        if self.amount["thickness"].bar.maximum() != round(big * 10):
            self.amount["thickness"].range(0.2, big)
            self.amount["depth"].range(-big, big)
        for k, x in (("thickness", th), ("inflate", p["recipe"]["inflate"] * 100), ("depth", p["depth"]), ("back", p["recipe"]["back"] * 100)):
            self.amount[k].put(x)
        doc = v.model.doc["parts"]
        behind = doc[:doc.index(p)]
        self.seat.setCurrentIndex(max(0, self.seat.findData(p["seat"])))
        self.seat.setEnabled(bool(behind))
        self.on.clear()
        for q in reversed(behind):
            self.on.addItem(tr("Sobre: ") + q["name"], q["id"])
        self.on.setCurrentIndex(max(0, self.on.findData(p["on"])))
        self.on.setVisible(p["seat"] != "plane" and bool(behind) and not own)
        put(self.twin, p["mirror"] is not None)
        self.color.setIcon(dot(p["color"]))
        put(self.paint, p["paint"] == "drawing" and bool(p["tex"]))
        self.paint.setEnabled(bool(p["tex"]))
        self.part_lbl.setToolTip(f"{v.tris(p['id']):,} ".replace(",", ".") + tr("triángulos"))

    # ------------------------------------------------------------------ pincel
    def set_size(self, px: int) -> None:
        self.viewer.px = min(MAX_PX, max(MIN_PX, int(px)))
        self.brush()
        self.viewer.update()

    def set_force(self, v: int) -> None:
        self.viewer.strength = min(100, max(1, int(v))) / 100
        self.brush()

    def set_edge(self, v: int) -> None:
        self.viewer.edge = min(100, max(0, int(v))) / 100
        self.brush()
        self.viewer.update()

    def set_falloff(self, k: str) -> None:
        self.viewer.falloff = k
        self.brush()
        self.viewer.update()

    def brush(self) -> None:
        """El pincel de ahora, en los botones y en la barra."""
        vw = self.viewer
        for k in (*BRUSHES, *COLOR_TOOLS, *LINES, *WARPS):
            put(self.tool_btn[k], vw.kind == k)
        for k in (*PLACE, "copy", "flip"):
            put(self.tool_btn[k], vw.tool == k)
        for w, x in ((self.size, vw.px), (self.force, round(vw.strength * 100)), (self.edge, round(vw.edge * 100))):
            w.blockSignals(True)
            w.setValue(x)
            w.blockSignals(False)
        self.size_lbl.setText(f"{vw.px} px")
        self.force_lbl.setText(f"{round(vw.strength * 100)} %")
        self.edge_lbl.setText(f"{round(vw.edge * 100)} %")
        self.fall.setCurrentIndex(max(0, self.fall.findData(vw.falloff)))
        self.hint.setText(tr(HINT_PLACE.get(vw.tool) or HINT["stamp" if vw.kind == "texture" and vw.relief["stamp"] else vw.kind]))
        self.tex_btn.setVisible(vw.kind == "texture")
        if vw.kind == "texture":
            self.tex.sync()
            self.tex_btn.setText(self.tex.items[vw.relief["id"]].toolTip() + "  ▾")
        self.place()
