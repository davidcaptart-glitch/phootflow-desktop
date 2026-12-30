"""FORMS: la distribución «Taller» (lámina «FORMS A», D-200): barra de contexto, herramientas grandes a dos columnas, el
lienzo con una o cuatro vistas, la barra de vistas y «Árbol y propiedades». Aquí solo se enseña y se pregunta; todo lo que
cambia algo está en `forms_view.FormsView`."""
from __future__ import annotations

import copy
import os
import time

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QProgressBar, QPushButton,
                               QScrollArea, QStackedLayout, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QStyle, QStyleOptionFrame)

import brand_icons as BI
import fold_panel as FP
from forms import sheet_fix as FX
import forms_colors_ui as CUI
import forms_combine_card as CC
import forms_bend_card as BE
import forms_thread_card as TD
import forms_sizes_ui as SU
import forms_fit_card as FI
import forms_gear_card as GA
import forms_limits_ui as LIM
import forms_gem_card as GC
import forms_jewel as JW
import forms_jewel_ui as JU
import forms_helper_card as AX
import forms_loft_card as LO
import forms_split_card as PT
import forms_sketch_card as SK
import forms_sketch_place as SPL
import forms_sketch_start as SKN
import forms_free_card as FR
import forms_sweep_card as SW
import forms_relief_card as RC
import forms_hole_card as HC
import forms_move_card as MC
import forms_prefs as FPR
import icons
import render_icons as RI
import settings_link as SL
import qt_gc
import shell_inside_old as OLD
import theme as T
from actions import bind as AB
from actions import forms as AF
from forms import colors as CO
from forms import doc as D
from forms import draft as DR
from forms import export as X
from forms import holes as HO
from forms import importer as IM
from forms import params as PA
from forms import recognize as RZ
from forms import solve as FSV
from forms import tree as TR
import forms_mass_ui as MSU
import forms_section_ui as SCU
from forms_canvas import ACCENT, FormsViewer, title
from render3d.gizmo import show
from render3d.pbr import grid_step
from render3d.views import VIEWS
from trip_band import TripBand

tr = SL.tr
EYE = 3                                       # en el árbol: la columna del ojo
GROUP = Qt.UserRole + 3                       # en el árbol: el id del grupo de operaciones de la fila
# (grupo, [(clave, nombre, ayuda, tecla, ¿se pulsa?)])
GROUPS = (
    ("Joyería", (("jadd", "Añadir", "Una forma o la copia de otro diseño, pegada a la joya", "", 1), ("jstone", "Piedra", "Toca la joya donde la quieras: se engasta sola. Una, en fila, en círculo o en una zona", "", 1))),
    ("Chapa", (("flange", "Pestaña", "Toca las aristas de una chapa y escribe el largo y el ángulo", "", 1),
               ("bend", "Doblar", "Dobla la chapa por una línea dibujada encima", "", 1),
               ("fold", "Desde un perfil", "Una chapa ya doblada: dibuja su canto con líneas y dale el ancho", "", 1),
               ("unfold", "Desplegar", "Abre una chapa plegada, para cortarla: a VECTOR o a DXF", "", 1))),
    ("Superficies", (("stretch", "Estirar", "Coge un punto, un borde o una zona de la superficie y arrastra", "", 1),
                     ("fr_solid", "Maciza", "Rellena la superficie por dentro y tapa sus bocas", "", 1), ("fr_wall", "Grosor", "Le da pared a la superficie: ya se puede fabricar", "", 1))),
    ("Croquis", (("sketch", "Croquis", "Elige una cara plana o un plano y dibuja de frente", "", 1),
                 ("helper", "Plano, eje o punto auxiliar", "Para apoyarte al diseñar. No es parte de la pieza: ni se fabrica ni pesa", "", 1),
                 ("vector", "Croquis de VECTOR", "Un dibujo de VECTOR o un SVG, en el suelo o en la cara elegida", "", 1))),
    ("Volumen", (("push", "Empujar / tirar", "Tira de una cara o de un croquis y escribe cuánto", "P", 1),
                 ("sweep", "Barrido", "Una forma que sigue un recorrido: un asa, un gancho, una moldura", "Shift+P", 1),
                 ("revolve", "Revolución", "Gira un croquis alrededor de un eje", "Shift+R", 1), ("loft", "Transición", "De una forma a otra, a distintas alturas: un jarrón, una tolva", "", 1),
                 ("gear", "Engranajes", "Una pareja que engrana, con la distancia entre sus ejes", "", 1))),
    ("Colocar", (("move", "Mover", "Lleva un cuerpo a otro sitio, con el ratón o con la medida", "M", 1),
                 ("rotate", "Girar", "Gira un cuerpo alrededor de X, Y o Z", "Q", 1))),
    ("Combinar y acabar", (("union", "Unir", "Dos o más cuerpos en uno", "Ctrl+Shift+U", 1), ("subtract", "Restar", "Quita a la pieza lo que ocupa otro cuerpo", "Ctrl+Shift+R", 1),
                           ("intersect", "Intersecar", "Deja solo lo que comparten dos cuerpos", "Ctrl+Shift+N", 1),
                           ("split", "Partir", "En dos piezas que encajan, para imprimir lo que no cabe entero", "", 1),
                           ("fit", "Ajuste para imprimir", "La holgura entre dos piezas que encajan, y una plaquita para saber cuál pide tu impresora", "", 1),
                           ("fillet", "Redondeo", "Toca las aristas, escribe el radio y pulsa Intro", "Shift+F", 1),
                           ("chamfer", "Chaflán", "Bisela aristas a 45°", "Shift+C", 1),
                           ("shell", "Vaciado", "Toca las caras que quedan abiertas y pulsa Intro", "", 1),
                           ("hole", "Agujero", "Liso, con rosca o para la cabeza de un tornillo", "", 1),
                           ("thread", "Rosca por fuera", "En un cilindro: un tornillo, o el cuello de un bote con su tapa", "", 1),
                           ("slot", "Ranura", "De punta a punta, con los extremos redondos", "", 1))),
    ("Repetir", (("linear", "Patrón lineal", "Copias en fila o en rejilla", "", 1),
                 ("circular", "Patrón circular", "Copias alrededor de un eje", "", 1), ("mirror", "Simetría", "Al otro lado de un plano", "", 1))),
    ("Gemas", (("gem_one", "Engastar una", "Una gema en la cara que toques, con su asiento", "", 1), ("gem_many", "Engastar varias", "Una hilera en la cara que toques, de un tamaño a otro", "", 1),
               ("gem_size", "Cambiar tamaño", "Toca una gema: su tarjeta sale a la derecha", "", 1), ("gem_off", "Quitar", "Toca una gema: se quita su hilera, con sus asientos", "", 1))),
    ("Cotas", (("dim", "Medir", "De punta a punta, en mm. Entre dos caras planas dice también su ángulo, o lo que las separa. Las cotas se cambian en el árbol", "D", 1),
               ("section", "Sección", "Abre la pieza por un plano para verla por dentro. Solo cambia lo que ves", "", 1),
               ("text3d", "Grabar y relieve", "Un texto o un dibujo hundido o en relieve, en la cara que toques", "Shift+X", 1))),
    ("Pintar y pasar", (("material", "Material", "De qué está hecha: cuánto pesa y cómo se verá en RENDER", "", 1), ("bucket", "Color", "Pinta la pieza, una operación, un grupo o la cara que toques, para trabajar mejor", "B", 1), ("erase", "Borrar", "Borra la operación elegida en el árbol", "E", 1),
                        ("to_sculpt", "Pasar a SCULPT", "Una copia para esculpirla, con el color de su material. La pieza de aquí no cambia", "", 1), ("to_render", "Llevar a RENDER", "Para hacerle una foto. Llega con sus materiales puestos; allí puedes cambiarlos y la pieza de FORMS no cambia. Queda enlazada: si la cambias, avisa", "", 1))),
    ("Taller", (("mass", "Peso y centro", "Lo que pesa, dónde tiene el centro y qué falta por saber", "", 1),
                ("laser", "Piezas para láser", "El contorno de cada pieza, en bruto o acabada, para VECTOR o DXF", "", 1))),
)
# solo con un croquis abierto
DRAW = (("Dibujar", (("line", "Línea", "Punto a punto; cierra en el primero o pulsa Intro", "L", 1),
                     ("rect", "Rectángulo", "De esquina a esquina; escribe 60 × 40", "R", 1), ("circle", "Círculo", "Centro y diámetro", "C", 1),
                     ("arc", "Arco", "Inicio, final y por dónde pasa", "A", 1), ("polygon", "Polígono", "Centro y una esquina", "Y", 1))),)
INFO = {k: (n, tip, key, ok) for _g, ts in (*GROUPS, *DRAW) for k, n, tip, key, ok in ts} | {"select": ("Elegir", "Clic elige. El botón central o el derecho giran la vista", "V", 1)}
TABS = (("draw", "Croquis", "sketch", ("sketch", "line", "rect", "circle", "arc", "polygon")), ("volume", "Volumen", "push", ("push", "sweep", "loft", "revolve", "gear")),
        ("combine", "Combinar", "fillet", (*MC.TOOLS, *CC.TOOLS, "split", "fit", "fillet", "chamfer", "shell", "hole", "thread", "slot", "linear", "circular", "mirror")), ("dims", "Cotas", "dim", ("dim",)), ("sheet", "Chapa", "unfold", ("unfold", "flange", "bend", "fold")),
        ("shop", "Taller", "laser", ("laser", "mass")))
WIDE_BAR = 1160                              # px del lienzo desde los que la barra de abajo lleva los rótulos enteros
STYLES = (("tech", "Técnico"), ("shaded", "Sombreado"), ("wire", "Alambre"), ("xray", "Rayos X"))
VIEW_BTNS = (("persp", "Perspectiva"), ("top", "Planta"), ("front", "Alzado"), ("left", "Perfil"), ("iso", "Iso"))
AXES = (("X", "Eje X"), ("Y", "Eje Y"), ("Z", "Eje Z"))
OPS = (("new", "Cuerpo aparte"), ("add", "Suma"), ("cut", "Corta"))
AS = ("draw.as", "Lo que dibujas es", (("part", "De la pieza"), ("aux", "Auxiliar")), "")      # auxiliar: a trazos, para apoyarse; no hace volumen (tecla Q)
# barra de contexto: (clave, rótulo, opciones o None si se escribe, unidad)
OPTIONS = {
    "push": (("push.op", "Un croquis", (("auto", "Suma o corta"), ("new", "Cuerpo aparte")), ""),),
    "circle": (AS, ("circle.by", "Se mide por", (("d", "Diámetro"), ("r", "Radio")), "")),
    "polygon": (AS, ("polygon.sides", "Lados", None, "")), "line": (AS,), "rect": (AS,), "arc": (AS,),
    "round": (("round.r", "Radio", None, "mm"),),
    "hole": (("hole.d", "Diámetro", None, "mm"), ("hole.depth", "Fondo", None, "pasante")),
    "slot": (("slot.w", "Ancho", None, "mm"), ("slot.depth", "Fondo", None, "pasante")),
    "revolve": (("revolve.axis", "Eje", (("Y", "Vertical del croquis"), ("X", "Horizontal del croquis"), ("line", "Su línea suelta")), ""),
                ("revolve.angle", "Ángulo", None, "°"), ("revolve.op", "", (("add", "Suma"), ("cut", "Corta"), ("new", "Cuerpo aparte")), "")),
    "fillet": (("fillet.r", "Radio", None, "mm"),), "chamfer": (("chamfer.d", "Chaflán", None, "mm"),),
    "shell": (("shell.t", "Pared", None, "mm"),), "skim": (("skim.d", "Quitar", None, "mm"),),
    "linear": (("what", "", (("op", "La operación elegida"), ("body", "Toda la pieza")), ""),
               ("linear.dir", "Hacia", (*AXES, ("edge", "La arista elegida")), ""), ("linear.count", "Copias", None, ""), ("linear.step", "cada", None, "mm"),
               ("linear.dir2", "y", (("", "nada más"), *AXES), ""), ("linear.count2", "", None, ""), ("linear.step2", "cada", None, "mm")),
    "circular": (("what", "", (("op", "La operación elegida"), ("body", "Toda la pieza")), ""),
                 ("circular.axis", "Alrededor de", (*AXES, ("edge", "Lo elegido (arista o cilindro)")), ""), ("circular.count", "Copias", None, ""),
                 ("circular.angle", "Repartidas en", None, "°")),
    "mirror": (("what", "", (("op", "La operación elegida"), ("body", "Toda la pieza")), ""),
               ("mirror.plane", "Plano", (("YZ", "Izquierda y derecha"), ("XZ", "Delante y detrás"), ("XY", "Arriba y abajo"), ("face", "La cara elegida")), ""),
               ("mirror.offset", "a", None, "mm")),
}
APPLY = ("text3d", "helper", *SW.WAYS, *GC.PUT, *MC.TOOLS, *CC.TOOLS, "fillet", "chamfer", "shell", "skim", "linear", "circular", "mirror")
HINT = {**GC.HINT, **JW.HINT, "stretch": "Coge un punto, un borde o una zona y arrastra", "sketch": "Toca una cara plana o elige un plano", "trim": "Toca el trozo de línea que sobra", "round": "Toca una esquina del croquis", "helper": "Toca dónde se apoya", "sweep": "Toca la forma y luego el recorrido", "loft": "Toca las formas en el orden en que se recorren", "split": "Arrastra el plano o escribe la medida", "gear": "Toca dónde va el eje", "fit": "Toca las dos piezas que encajan", "bend": "Toca la línea por donde se dobla", "fold": "Toca el dibujo del canto", "thread": "Toca la pared de un cilindro", "text3d": "Toca una cara de la pieza y escribe", "flange": "Toca las aristas donde quieres una pestaña", "move": "Tira de una flecha, o escribe la medida", "rotate": "Tira de un aro, o escribe los grados", **{k: "Toca la pieza y luego la herramienta" for k in CC.TOOLS}, "select": "Clic elige una cara o una arista", "push": "Toca una cara o un croquis y tira", "line": "Escribe el largo mientras dibujas",
        "rect": "De esquina a esquina; escribe 60 × 40", "circle": "Escribe el diámetro mientras dibujas", "arc": "Inicio, final y por dónde pasa",
        "revolve": "Toca el croquis", "hole": "Toca la cara donde va", "slot": "Marca de punta a punta", "fillet": "Toca las aristas",
        "chamfer": "Toca las aristas", "shell": "Toca las caras abiertas", "skim": "Toca la cara de fuera que se deja lisa", "dim": "Toca dos puntos", "project": "Toca tu cara y luego la arista de la otra pieza"}

QSS = f"""
QFrame#fmCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QFrame#fmSeg, QFrame#fmStyle {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#fmSeg QPushButton {{ border: 0; border-radius: 7px; background: transparent; color: {T.TEXT_SOFT}; padding: 0 14px; min-height: 30px;
    font-size: 13px; font-weight: 600; }}
QFrame#fmSeg QPushButton:hover {{ color: {RI.STRONG}; }}
QFrame#fmSeg QPushButton:disabled {{ color: {T.FAINT}; }}
QFrame#fmSeg QPushButton:checked {{ background: {ACCENT}; color: {T.INK}; }}
QFrame#fmStyle QPushButton {{ border: 1px solid transparent; border-radius: 7px; background: transparent; color: {T.MUTED}; padding: 0 11px; min-height: 26px; }}
QFrame#fmStyle QPushButton:checked {{ background: {T.SURFACE_3}; border-color: {T.EDGE_HOVER}; color: {RI.STRONG}; font-weight: 600; }}
QLabel#fmLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; }}
QLabel#fmHint {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#fmTitle {{ color: {RI.STRONG}; font-size: 14px; font-weight: 700; }}
QLabel#fmBody {{ color: {T.TEXT_SOFT}; font-size: 13px; }}
QWidget#fmCover {{ background: {T.BG}; }}
QLabel#fmMagnet {{ color: {T.OK}; font-size: 11.5px; }}
QFrame#fmSide, QWidget#fmTools {{ background: {T.SURFACE}; border: 0; }}
QScrollArea#fmScroll {{ background: {T.SURFACE}; border: 0; }}
QFrame#fmBar {{ background: {T.SURFACE}; border-top: 1px solid {T.LINE}; }}
QWidget#fmTools QToolButton {{ border: 1px solid transparent; border-radius: 9px; background: transparent; min-width: 38px; min-height: 38px;
    max-width: 38px; max-height: 38px; }}
QWidget#fmTools QToolButton:hover {{ background: {T.SURFACE_3}; }}
QWidget#fmTools QToolButton:checked {{ background: {T.SURFACE_4}; border-color: {ACCENT}; }}
QFrame#fmFloat {{ background: {RI.veil(T.SURFACE, 235)}; border: 1px solid {T.EDGE}; border-radius: 12px; }}
QFrame#fmFloat QPushButton {{ border: 0; border-radius: 6px; background: transparent; color: {T.TEXT_SOFT}; padding: 0 9px; min-height: 26px; }}
QFrame#fmFloat QPushButton:hover {{ color: {RI.STRONG}; background: {T.SURFACE_3}; }}
QFrame#fmFloat QPushButton:checked {{ background: {T.SURFACE_3}; color: {RI.STRONG}; border-bottom: 2px solid {ACCENT}; }}
QFrame#fmMeasure {{ background: {RI.veil(T.SURFACE, 240)}; border: 1px solid {ACCENT}; border-radius: 9px; }}
QLabel#fmValue {{ background: {T.CHROME}; border-radius: 6px; color: {RI.STRONG}; font-weight: 700; padding: 4px 10px; min-width: 76px; }}
QPushButton#fmPill {{ background: transparent; border: 1px solid {T.EDGE}; border-radius: 14px; color: {T.TEXT_SOFT}; padding: 0 13px; min-height: 28px; }}
QPushButton#fmPill:hover {{ color: {RI.STRONG}; }}
QPushButton#fmPill:checked {{ color: {RI.STRONG}; border-color: {ACCENT}; }}
QToolButton#fmBtn {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 7px; color: {T.TEXT_SOFT}; padding: 0 10px; min-height: 28px; }}
QToolButton#fmBtn:hover {{ color: {RI.STRONG}; border-color: {T.EDGE_HOVER}; }}
QToolButton#fmBtn:disabled {{ color: {T.FAINT}; }}
QToolButton#fmBtn::menu-indicator {{ image: none; }}
QToolButton#fmView {{ background: {RI.veil(T.SURFACE, 235)}; border: 1px solid {T.EDGE}; border-radius: 7px; color: {T.TEXT_STRONG}; padding: 0 10px; min-height: 24px; }}
QToolButton#fmView::menu-indicator {{ image: none; }}
QTreeWidget#fmTree {{ background: transparent; border: 0; outline: 0; }}
QTreeWidget#fmTree::item {{ min-height: 32px; }}
QTreeWidget#fmTree::item:selected {{ background: {T.SURFACE_4}; color: {RI.STRONG}; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QLabel#fmBad {{ color: {T.DANGER}; font-size: 12px; }}
QFrame#fmWarn {{ background: {RI.veil(T.DANGER, 28)}; border: 1px solid {T.DANGER}; border-radius: 10px; }}
QFrame#fmNote {{ background: {RI.veil(T.WARN, 26)}; border: 1px solid {T.WARN}; border-radius: 10px; }}
QFrame#fmEmpty {{ background: {RI.veil(T.SURFACE, 240)}; border: 1px solid {T.EDGE}; border-radius: 16px; }}
QLabel#fmSay {{ background: {RI.veil(T.SURFACE, 240)}; border: 1px solid {ACCENT}; border-radius: 14px; color: {RI.STRONG}; padding: 6px 14px; {T.ui_css(T.UI_TEXT)} font-size: 14px; }}
QPushButton#primary {{ min-height: 30px; padding: 0 14px; font-weight: 700; }}
QProgressBar#fmProg {{ background: {T.SURFACE_3}; border: 0; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar#fmProg::chunk {{ background: {ACCENT}; border-radius: 3px; }}
"""


def tape(m: dict) -> str:
    """Lo medido: de punta a punta y, si se han tocado dos caras planas, su ángulo o lo que las separa."""
    f = m.get("faces") or {}
    more = f"{tr('caras a')} {round(f['angle'], 2):g}°".replace(".", ",") if "angle" in f else f"{tr('caras paralelas, a')} {show(f['gap'])}" if f.get("gap", 0) > 1e-6 else ""
    return show(m["mm"]) + (f" · {more}" if more else "")


def label(text: str, name: str = "fmHint", wrap: bool = True) -> QLabel:
    w = QLabel(tr(text))
    w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text: str, fn, tip: str = "", primary: bool = False, name: str = "") -> QPushButton:
    b = QPushButton(tr(text))
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tr(tip))
    if primary or name:
        b.setObjectName("primary" if primary else name)
    b.clicked.connect(lambda *_: fn())
    return b


def put(w, on: bool) -> None:
    w.blockSignals(True)
    w.setChecked(bool(on))
    w.blockSignals(False)


def written(v) -> str:
    """Una medida de la receta como se escribe: «12,5» o la cuenta."""
    if isinstance(v, dict):
        v = v.get("expr", v.get("value"))
    if v is None:
        return ""
    return v if isinstance(v, str) else (f"{v:.4f}".rstrip("0").rstrip(".") or "0").replace(".", ",")


class Measure(QLineEdit):
    """Una medida. Mientras no se escribe, se lee lo que mide («60 mm») y, al lado, de qué sale («= ancho»). `text()` es siempre lo escrito."""

    def __init__(self, value, worth, unit: str = "mm", expr_only: bool = False):
        super().__init__(written(value))
        self.worth, self.unit, self.expr_only, self.live = worth, unit, expr_only, ""      # `live` = lo que mide mientras se tira de ella

    def said(self) -> tuple[str, str]:
        """(lo que mide, de qué sale). («», «») = se enseña lo escrito tal cual."""
        t = self.text().strip()
        n = DR.number(t)
        if not t or n is not None and self.expr_only:
            return "", ""
        much = self.live or (written(n) if n is not None else self.worth(t))
        if not much:
            return "", ""
        return much + ({"": "", "°": "°"}.get(self.unit, " " + self.unit)), "" if n is not None else "= " + t

    def now(self, much: str) -> None:
        self.live = much
        self.update()

    def paintEvent(self, e) -> None:
        much, whence = ("", "") if self.hasFocus() else self.said()
        if not much:
            return super().paintEvent(e)
        o = QStyleOptionFrame()
        self.initStyleOption(o)
        p = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_PanelLineEdit, o, p, self)
        r = self.style().subElementRect(QStyle.SE_LineEditContents, o, self).adjusted(2, 0, -2, 0)
        fm = self.fontMetrics()
        p.setPen(self.palette().color(QPalette.Text))
        p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, much)
        left = r.adjusted(fm.horizontalAdvance(much) + 10, 0, 0, 0)
        if whence and left.width() > 24:
            p.setPen(QColor(T.MUTED))
            p.drawText(left, Qt.AlignVCenter | Qt.AlignRight, fm.elidedText(whence, Qt.ElideRight, left.width()))
        p.end()


def num_cm3(mm3: float) -> str:
    from forms_view import num
    return f"{num(mm3 / 1000)} cm³"


def build(view) -> "Ui":
    return Ui(view)


class BodyDialog(QDialog):
    """Qué cuerpo del archivo entra y cómo: lo que trae, lo que se ha cosido y lo que solo sirve de referencia."""

    def __init__(self, view, r: dict, has_body: bool):
        super().__init__(view)
        self.r = r
        self.setWindowTitle(tr("Importar"))
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        n = len(r["bodies"])
        lay.addWidget(label("Un cuerpo" if n == 1 else f"{n} cuerpos en el archivo", "fmTitle"))
        for t in IM.notes(r):
            f = QFrame()
            f.setObjectName("fmNote")
            QVBoxLayout(f).addWidget(label(t))
            lay.addWidget(f)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setMinimumHeight(min(320, 40 + 28 * n))
        for k, b in enumerate(r["bodies"]):
            it = QListWidgetItem(IM.describe(b, k))
            if b.get("color"):
                pm = QPixmap(14, 14)
                pm.fill(QColor(b["color"]))
                it.setIcon(QIcon(pm))
            self.list.addItem(it)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.op = QComboBox()
        for k, t in ((("add", "Se suma a la pieza"), ("cut", "Se resta de la pieza"), ("new", "Queda como un cuerpo aparte")) if has_body else (("new", "Empieza la pieza"),)):
            self.op.addItem(tr(t), k)
        self.ref = QCheckBox(tr("Solo como referencia: se ve, pero no es parte de la pieza"))
        row.addWidget(self.op)
        row.addWidget(self.ref, 1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Importar"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("Cancelar"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.list.currentRowChanged.connect(self._row)
        self.list.itemDoubleClicked.connect(lambda *_: self.accept())
        self.ref.toggled.connect(lambda on: self.op.setEnabled(not on))
        self.list.setCurrentRow(0)
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS

    def _row(self, i: int) -> None:
        good = i >= 0 and self.r["bodies"][i]["valid"]
        self.ref.setEnabled(good)
        self.ref.setChecked(not good)

    def ask(self) -> tuple[int, str, bool] | None:
        return (self.list.currentRow(), self.op.currentData(), self.ref.isChecked()) if self.exec() == QDialog.Accepted else None


class Ui(QObject):
    Viewer = FormsViewer                                     # lo que cambia en un ensamblaje (`forms_assembly_panels`)
    PANEL = ("tree", "Árbol y propiedades")
    GROUPS, INFO, ICONS = GROUPS, INFO, {"material": "paint", "sketch": "draw"}
    THREADS_ON = True
    sheet = flange = laser = None                                    # la chapa (`forms_sheet_view`), solo con una pieza
    weld = None                                              # la pieza soldada (`forms_weld_view`), igual

    def __init__(self, v):
        super().__init__(v)
        self.v = v
        self.fit_dist: dict[int, float] = {}
        v.setStyleSheet(QSS + CUI.QSS)
        self.pages = QStackedLayout(v)                       # la mesa de trabajo, o por qué no se puede trabajar
        self.pages.setContentsMargins(0, 0, 0, 0)
        if type(self) is Ui:
            import forms_weld_view as FWV
            self.weld = FWV.WeldDesk(self)
            v.setStyleSheet(QSS + CUI.QSS + FWV.QSS)
        self.work = work = QWidget()
        root = QVBoxLayout(work)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        if type(self) is Ui:
            self.trip = TripBand("forms", v.shell, v.ready_to_leave)
            root.addWidget(self.trip)
        self.ctx = self._context()
        root.addWidget(self.ctx)
        root.addWidget(self._second_row())
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)
        self.tool_btn = {}
        self.tool_area = self._tools(self.GROUPS, self.INFO, self.tool_btn)
        body.addWidget(self.tool_area)
        self.draw_area = None
        if type(self) is Ui:                                 # las de dibujar, en su sitio mientras hay un croquis abierto
            btns: dict = {}
            self.draw_area = self._tools(DRAW, self.INFO, btns)
            self.draw_select = btns.pop("select")
            self.tool_btn.update(btns)
            self.draw_area.hide()
            body.addWidget(self.draw_area)
        if self.weld:
            body.addWidget(self.weld.tools)
        mid = QWidget()
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        self.mid = mv
        self.viewer = self.Viewer()
        self._middle(mv)
        self.bar = self._bottom()
        mv.addWidget(self.bar)
        body.addWidget(mid, 1)
        self.right = QFrame()
        self.right.setObjectName("fmSide")
        self.right.setProperty("assistantAvoid", True)
        self.right.setFixedWidth(322)
        body.addWidget(self.right)
        self.folds = [FP.Fold("forms", self.PANEL[0], self.right, tr(self.PANEL[1]), "right", default_pin=True)]
        self._right()
        FP.install_tab(v, self.folds)
        self._floats()
        self.pages.addWidget(work)
        self.cover = self._cover()
        self.pages.addWidget(self.cover)
        v.changed.connect(self.sync)
        v.toolChanged.connect(self._tool)
        v.docChanged.connect(self._doc)
        v.bg.step.connect(self._progress)
        vw = self.viewer
        vw.layoutChanged.connect(self._views)
        vw.activeChanged.connect(lambda _i: self._views())
        vw.cameraChanged.connect(lambda _i: self._camera())
        vw.measuring.connect(self._measure)
        vw.chosen.connect(self._chosen)
        vw.measured.connect(lambda m: self._measure("Distancia" + (" · roscas simplificadas" if (self.v.s.shown or {}).get("simple") else ""), tape(m)) if m else self._measure("", ""))
        vw.installEventFilter(self)
        self._doc()

    def _middle(self, lay) -> None:
        """El lienzo; con una pieza, también el sitio del desplegado, a su lado y debajo."""
        if type(self) is not Ui:
            lay.addWidget(self.viewer, 1)
            return
        import forms_laser_view as FLV
        import forms_sheet_view as FSV
        self.sheet, self.flange = FSV.SheetDesk(self), FSV.FlangeCard(self)
        self.laser = FLV.LaserDesk(self)
        self.viewer.chosen.connect(self.flange.changed)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(self.sheet.head3d)
        left.addWidget(self.viewer, 1)
        left.addWidget(self.sheet.fix.before, 1)
        row = QHBoxLayout()
        row.setSpacing(0)
        row.addLayout(left, 4)
        row.addWidget(self.sheet.pane, 5)
        row.addWidget(self.laser.pane, 4)
        lay.addLayout(row, 1)
        lay.addWidget(self.sheet.list)
        lay.addWidget(self.weld.table)
        lay.addWidget(self.laser.list)
        for w in (self.sheet.head3d, self.sheet.pane, self.sheet.list):
            w.hide()

    # --- arriba
    def _second_row(self) -> QFrame:
        """Debajo de la barra: ahí bajan las casillas de una herramienta cuando arriba no caben."""
        self.ctx2 = f = QFrame()
        f.setObjectName("fmCtx")
        f.setFixedHeight(48)
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 0, 12, 0)
        f.hide()
        self.ctx.installEventFilter(self)
        return f

    def fit_options(self) -> None:
        """Las casillas, arriba si caben enteras; si no, en su propia fila."""
        if not hasattr(self, "opt_area"):
            return
        up, down = self.ctx.layout(), self.ctx2.layout()
        rest = qt_gc.widgets(up)
        rest = [w for w in rest if w is not None and w is not self.opt_area and not w.isHidden()]
        m = up.contentsMargins()
        have = self.ctx.width() - m.left() - m.right() - sum(w.sizeHint().width() for w in rest) - up.spacing() * len(rest)
        low = self.opt_box.minimumSizeHint().width() > have
        if low != (down.indexOf(self.opt_area) >= 0):
            if low:
                down.addWidget(self.opt_area)
                up.insertStretch(up.indexOf(self.apply_btn), 1)
            else:
                i = up.indexOf(self.apply_btn)
                up.takeAt(i - 1)
                up.insertWidget(i - 1, self.opt_area, 1)
            self.ctx2.setVisible(low)

    def _context(self) -> QFrame:
        f = QFrame()
        f.setObjectName("fmCtx")
        f.setFixedHeight(52)
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 0, 12, 0)
        h.setSpacing(8)
        self.kind_lbl = label("MODELO", "fmLbl", False)
        h.addWidget(self.kind_lbl)
        self.seg = seg = QFrame()
        seg.setObjectName("fmSeg")
        seg.setFixedHeight(38)
        s = QHBoxLayout(seg)
        s.setContentsMargins(3, 3, 3, 3)
        s.setSpacing(2)
        self.tabs, g = {}, QButtonGroup(self)
        g.setExclusive(False)
        for k, t, tool, _all in TABS:
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, tool=tool: self.v.set_tool(tool))
            g.addButton(b)
            s.addWidget(b)
            self.tabs[k] = b
        h.addWidget(seg)
        if self.weld:
            h.addWidget(self.weld.seg)
        self.opt_box = QWidget()
        self.opt_lay = QHBoxLayout(self.opt_box)
        self.opt_lay.setContentsMargins(6, 0, 0, 0)
        self.opt_lay.setSpacing(6)
        self.opt_w: dict = {}
        self.opt_area = QScrollArea()                         # si no cabe se desplaza: nunca ensancha la ventana
        self.opt_area.setObjectName("fmScroll")
        self.opt_area.setWidgetResizable(True)
        self.opt_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.opt_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.opt_area.setMinimumWidth(80)
        self.opt_area.setFixedHeight(46)
        self.opt_area.setWidget(self.opt_box)
        h.addWidget(self.opt_area, 1)
        self.apply_btn = button("Aplicar", self.v.apply, "Intro", True)
        h.addWidget(self.apply_btn)
        self.name = QToolButton()
        self.name.setObjectName("fmBtn")
        self.name.setPopupMode(QToolButton.InstantPopup)
        self.name.setToolTip(tr("La pieza abierta: nueva, abrir, importar, exportar y versiones"))
        m = QMenu(self.name)
        m.aboutToShow.connect(lambda: self.fill_file(m))
        self.name.setMenu(m)
        h.addWidget(self.name)
        self.out = button("Exportar…", self.v.export_dialog, "Guardar para otros programas: STEP, IGES, STL, 3MF, OBJ o GLB. Se vuelve a leer para comprobarlo", True)
        h.addWidget(self.out)
        return f

    def fill_file(self, m: QMenu) -> None:
        v = self.v
        m.clear()
        for it in (("Nueva pieza", "Ctrl+N", v.new_doc), ("Nueva pieza soldada", "", v.new_weld), ("Nuevo ensamblaje", "", v.new_assembly),
                   ("Nuevo ensamblaje con esta pieza", "", v.new_assembly_with), ("Abrir…", "", v.open_dialog), ("Cambiar el nombre…", "", v.rename), None,
                   ("Importar de otro programa…", "Ctrl+I", v.import_dialog), ("Reconocer operaciones", "", v.recognize), ("Traer un dibujo de VECTOR…", "", v.bring_vector),
                   None, ("Deshacer", "Ctrl+Z", v.undo), ("Rehacer", "Ctrl+Y", v.redo), None,
                   ("Guardar", "Ctrl+S", lambda: v.save_now(True)), ("Guardar en una carpeta…", "Ctrl+Mayús+S", v.save_as),
                   ("Guardar para otros programas…", "Ctrl+E", v.export_dialog)):
            if it is None:
                m.addSeparator()
                continue
            t, key, fn = it
            a = m.addAction(tr(t) + (f"\t{key}" if key else ""), fn)
            if fn == v.new_assembly_with:
                a.setEnabled(D.has_body(v.part))              # sin volumen no hay nada que juntar
            elif fn == v.recognize:
                a.setVisible(bool(RZ.target(v.part)))         # solo con una pieza traída
        old = m.addMenu(tr("Volver a una versión"))
        for r in v.versions()[:15]:
            when = time.strftime("%d/%m · %H:%M", time.localtime(r["when"]))
            old.addAction(when + (f" · {r['label']}" if r["label"] else ""), lambda p=r["path"]: v.restore(p))
        old.setEnabled(not old.isEmpty())

    # --- opciones de la herramienta
    def helper_choices(self, key: str) -> list:
        """Los auxiliares que valen en una casilla: de espejo, de eje o de dirección."""
        want = {"mirror.plane": ("plane",), "revolve.axis": ("axis",), "circular.axis": ("axis",), "linear.dir": ("axis", "plane"), "linear.dir2": ("axis", "plane")}.get(key, ())
        return [("aux:" + f["id"], self.v.op_name(f["id"])) for f in self.v.part["features"] if f["type"] == "helper" and f["what"] in want and not f.get("off")] if want else []

    def options(self) -> None:
        """Las casillas de la herramienta de ahora, con lo que hay escrito."""
        second = ("linear.count2", "linear.step2") if not self.v.opts["linear.dir2"] else ()        # solo si hay otra dirección
        if self.v.tool == "hole" and self.v.hole["thread"]:
            second = ("hole.d",)                              # lo pone la rosca
        opts = [o for o in OPTIONS.get(self.v.tool, ()) if o[0] not in second]
        want = [o[0] for o in opts]
        self.apply_btn.setVisible(self.v.tool in APPLY and not self._made())
        what = HO.label(self.v.hole["thread"]) if self.v.tool == "hole" and self.v.hole["thread"] else ""
        first = not getattr(self, "empty", self.opt_box).isHidden() and hasattr(self, "empty")
        now = (self.v.tool, bool(getattr(self.v, "skt", None)), self._made(), what, first, self.weld and self.weld.on and self.weld.tab, [self.helper_choices(k) for k in want])
        if want != list(self.opt_w) or getattr(self, "_opt_tool", None) != now:
            self._opt_tool = now
            while self.opt_lay.count():
                w = self.opt_lay.takeAt(0).widget()
                if w:
                    w.hide()
                    w.deleteLater()
            self.opt_w = {}
            self.opt_lay.addStretch(1)
            if self.v.tool == "unfold":
                self.sheet_hint = label("", "fmHint", False)
                self.opt_lay.addWidget(self.sheet_hint)
            hint = "Elige de qué forma partes" if self.v.tool in FR.TOOLS and FR.feature(self.v.part, self.v.sel) is None else self.weld.hint() if self.weld and self.weld.on else "" if self._made() else "Tira de una línea o un punto, o escribe su medida" if self.v.tool == "select" and getattr(self.v, "skt", None) else HINT.get(self.v.tool, "")
            if hint:
                self.opt_lay.addWidget(label("Dibuja, o elige qué abrir" if first else hint, "fmHint", False))
            if what:
                self.opt_lay.addWidget(label(what, "fmTitle", False))
            for key, text, choices, unit in opts:
                choices = choices and (*choices, *self.helper_choices(key))
                if text:
                    self.opt_lay.addWidget(label(text, "fmHint", False))
                if choices:
                    w = QComboBox()
                    w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                    w.setMinimumContentsLength(min(14, max(len(tr(t)) for _k, t in choices)))
                    for k, t in choices:
                        w.addItem(tr(t), k)
                    w.activated.connect(lambda _i, key=key, w=w: self.v.set_opt(key, w.currentData()))
                else:
                    w = QLineEdit()
                    w.setFixedWidth(60)
                    w.setPlaceholderText(tr(unit))
                    w.setToolTip(tr("Vacío = atraviesa la pieza") if unit == "pasante" else tr("Un número o una cuenta con tus parámetros"))
                    w.textEdited.connect(lambda t, key=key: self.v.opts.__setitem__(key, t))
                    w.editingFinished.connect(lambda key=key, w=w: self.v.set_opt(key, w.text()))
                    if self.v.tool in APPLY:
                        w.returnPressed.connect(self.v.apply)
                w.setAccessibleName(tr(text or key))
                self.opt_lay.addWidget(w)
                self.opt_w[key] = w
        if self.v.tool == "unfold":
            n = self.sheet.sel
            self.sheet_hint.setText(tr("Solo cambia el pliegue") + f" {n}" if n else tr("Pieza traída de un STEP o IGES") if any(
                f["type"] == "import" and f.get("source") for f in self.v.part["features"]) else "")
        for key, w in self.opt_w.items():
            v = self.v.opts[key]
            if isinstance(w, QComboBox):
                w.setCurrentIndex(max(0, w.findData(v)))
            elif w.text() != v:
                w.setText(v)
        self.fit_options()
        QTimer.singleShot(0, self.v, self.fit_options)        # con el estilo ya puesto

    # --- izquierda
    def _tools(self, groups, info, btns: dict) -> QScrollArea:
        """Una barra de herramientas: `groups` como `GROUPS`; deja sus botones en `btns`."""
        area = QScrollArea()
        area.setObjectName("fmScroll")
        area.setFixedWidth(112)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        w.setObjectName("fmTools")
        g = QGridLayout(w)
        g.setContentsMargins(12, 10, 8, 10)
        g.setHorizontalSpacing(4)
        g.setVerticalSpacing(3)
        row = 0

        def add(k, r, c):
            name, tip, _key, ok = info.get(k) or self.INFO[k]
            b = QToolButton()
            b.setCheckable(True)
            b.setIcon(RI.icon(self.ICONS.get(k, k), ACCENT, 22))
            b.setIconSize(QSize(22, 22))
            b.setCursor(Qt.PointingHandCursor)
            aid = self.action_of(k)
            key = AB.display_keys(AB.keys_for("forms." + aid)[:1]) if aid else ""       # las teclas en uso, también las cambiadas
            b.setToolTip(f"<b>{tr(name)}</b>{f' · {key}' if key and ok else ''}<br>{tr(tip)}")
            b.setAccessibleName(tr(name))
            b.setEnabled(bool(ok))
            b.clicked.connect(lambda _=0, k=k: self._press(k))
            g.addWidget(b, r, c)
            btns[k] = b
        def one():
            nonlocal row
            row += 1
            add("select", row, 0)
        if groups[0][0] != "Chapa":
            one()
        for t, items in groups:
            row += 1
            lb = label(t.upper(), "fmLbl")
            lb.setAlignment(Qt.AlignHCenter)
            lb.setContentsMargins(0, 7, 0, 1)
            lb.setStyleSheet("font-size: 9.5px; letter-spacing: 0px;")
            g.addWidget(lb, row, 0, 1, 2)
            if t == "Joyería":
                self.jewel_lbl = lb
            for i, it in enumerate(items):
                row += i % 2 == 0
                add(it[0], row, i % 2)
            if t == "Chapa":                                 # arriba del todo (lámina FormsChapa), y luego «Elegir»
                one()
        g.setRowStretch(row + 1, 1)
        area.setWidget(w)
        return area

    @staticmethod
    def action_of(k: str) -> str | None:
        return AF.TOOLS[k][0] if k in AF.TOOLS else AF.WELD[k][0] if k in AF.WELD else {"select": "edit.select", "bucket": "piece.color", "material": "piece.material", "erase": "edit.delete"}.get(k)

    def _press(self, k: str) -> None:
        self.v.set_tool("select" if k == self.v.tool else k)
        self._tool(self.v.tool)

    def draw_tools(self, on: bool) -> None:
        """Con un croquis abierto, a la izquierda solo lo de dibujar."""
        if self.draw_area and on == self.draw_area.isHidden():
            weld = bool(self.weld and self.weld.on)
            self.draw_area.setVisible(on)
            self.tool_area.setVisible(not on and not weld)
            if weld:
                self.weld.tools.setVisible(not on)

    def _tool(self, tool: str) -> None:
        for k, b in self.tool_btn.items():
            put(b, k == tool)
        for w in (*(self.tool_btn.get(k) for k in JW.TOOLS), getattr(self, "jewel_lbl", None)):
            if w is not None:
                w.setVisible(self.v.is_jewel())
        if self.draw_area:
            put(self.draw_select, tool == "select")
        for k, _t, _f, every in TABS:
            put(self.tabs[k], tool in every)
        self.options()
        if self.sheet:
            self._desk(tool)
        if self.weld:
            self.weld.tool(tool)
        if self.laser:
            self._laser(tool)
        if {"hole", "sketch", "flange", "mass", SCU.TOOL, "bucket", *SK.TOUCH, RC.TOOL, AX.TOOL, *SW.WAYS, *GC.TOOLS, *CC.TOOLS, *MC.TOOLS} & {tool, getattr(self, "_was_tool", "")}:      # la tarjeta del próximo agujero viene y se va con la herramienta
            self._fill_props()
        self._was_tool = tool
        self.empty_show()

    def _laser(self, tool: str) -> None:
        """«Piezas para láser»: su panel en vez del árbol; la vista y sus botones siguen."""
        was = getattr(self, "_was_tool", "") == "laser"
        self.laser.tool()
        if tool == "laser":
            self.std.hide()
        elif was and tool != "unfold" and not self.weld.on:
            self.std.show()

    def _desk(self, tool: str) -> None:
        """«Desplegar» cambia la mesa: el desplegado al lado, la lista debajo y su panel; con «Pestaña», su tarjeta va delante del árbol."""
        on = tool == "unfold"
        for w in (self.bar, self.views, self.nav, self.std):
            w.setVisible(not on)
        self.r_title.setText(tr("Desplegado") if on else self.panel_name())
        if on != (getattr(self, "_was_tool", "") == "unfold"):
            if on:
                self.viewer.set_mode("single")
            self.sheet.show(on)
            QTimer.singleShot(0, self, self.fit)
        self.unfold_btn.setVisible(tool == "flange")
        lay = self.std.layout()
        first = lay.indexOf(self.area) < lay.indexOf(self.tree)
        if (tool == "flange") != first:
            lay.removeWidget(self.area)
            lay.insertWidget(1 if tool == "flange" else lay.count() - 1, self.area, 5)

    # --- lo que flota en el lienzo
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
            b.setToolTip("Alt+4")
            b.clicked.connect(lambda _=0, k=k: self.set_mode(k))
            h.addWidget(b)
            self.modes[k] = b
        self.pane_btn = []
        for i in range(4):
            b = QToolButton(host)
            b.setObjectName("fmView")
            b.setPopupMode(QToolButton.InstantPopup)
            b.setToolTip(tr("Lo que enseña esta vista. Doble clic en ella la amplía"))
            m = QMenu(b)
            for k, (t, *_r) in VIEWS.items():
                m.addAction(tr("Perspectiva" if k == "persp" else t), lambda k=k, i=i: (self.viewer.set_view(k, i), self._views()))
            b.setMenu(m)
            self.pane_btn.append(b)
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
        h.addWidget(button("Encajar", self.fit, "Ver la pieza entera (Ctrl+0)"))
        self.grid_lbl = label("", "fmHint", False)
        h.addWidget(self.grid_lbl)
        self.measure = QFrame(host)
        self.measure.setObjectName("fmMeasure")
        h = QHBoxLayout(self.measure)
        h.setContentsMargins(12, 5, 12, 5)
        self.m_what, self.m_much = label("", "fmHint", False), label("", "fmValue", False)
        for w in (self.m_what, self.m_much, label("Escribe y pulsa Intro", "fmHint", False)):
            h.addWidget(w)
        self.measure.hide()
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
        self.prog.setFixedWidth(150)
        h.addWidget(self.busy_lbl)
        h.addWidget(self.prog)
        self.stop = button("Cancelar", lambda: self.v.cancel.set())
        h.addWidget(self.stop)
        self.busy.hide()
        self._late = QTimer(self, singleShot=True, interval=350, timeout=lambda: (self.busy.show(), self.busy.raise_(), self.place()))
        self.sk_head = SK.Head(host, self.v) if hasattr(self.v, "open_sketch") else None
        self.empty = self._empty(host)
        for w in (self.measure, self.busy):
            OLD.wear(w, "forms")                         # lo que flota sobre el dibujo, con la letra y las medidas del marco
        self._views()

    def _empty(self, host) -> QFrame:
        import forms_open
        return forms_open.Start(host, self.v)

    def empty_show(self, again: bool = False) -> None:
        """El inicio, mientras no se empiece nada. `again` = vuelve a mirar qué es lo último guardado."""
        v = self.v
        on = not (v.started or v.part["features"] or v.part.get("weld") is not None or v.busy or v.why or v.asm) and v.tool == "select"
        if on and (again or self.empty.isHidden()):
            self.empty.look()
        if on != (not self.empty.isHidden()):
            self.empty.setVisible(on)
            self.options()
        self.place()

    def eventFilter(self, o, e) -> bool:
        t = getattr(self, "tree", None)
        if t is not None and o is t.viewport() and e.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and e.button() == Qt.LeftButton:
            at = e.position().toPoint()
            it = t.itemAt(at)
            fid = it.data(EYE, Qt.UserRole) if it and t.columnAt(at.x()) == EYE else ""
            if fid:                                            # el ojo no cambia lo elegido
                QTimer.singleShot(0, self, lambda: self.v.toggle_off(fid))
                return True
        if o is self.viewer and e.type() in (QEvent.Resize, QEvent.Show):
            self.place()
            self.threads()
            self._magnet()
        if o is getattr(self, "bottom_bar", None) and e.type() in (QEvent.Resize, QEvent.Show):
            self.fit_bar()
        if o is self.ctx and e.type() in (QEvent.Resize, QEvent.Show):
            self.fit_options()
        return False

    def place(self) -> None:
        vw = self.viewer
        w, h = vw.width(), vw.height()
        self.toast.setMaximumWidth(max(220, min(620, w - 60)))
        for f in (self.views, self.nav, self.measure, self.busy, self.empty):
            if not hasattr(f, "fit"):
                f.adjustSize()
        tw = min(self.toast.maximumWidth(), self.toast.fontMetrics().horizontalAdvance(self.toast.text()) + 48)
        self.toast.resize(tw, self.toast.heightForWidth(tw))
        quad = vw.layout3d.mode == "quad"
        rects = vw.layout3d.rects(w, h)
        top = 12 if not quad else 8
        self.views.move(max(8, (w - self.views.width()) // 2) if quad else 14, top)
        for i, b in enumerate(self.pane_btn):
            b.setVisible(quad and i in rects)
            if i in rects:
                b.adjustSize()
                x, y = rects[i][0] + 9, rects[i][1] + 9
                over = y < self.views.geometry().bottom() and x < self.views.geometry().right() and x + b.width() > self.views.x()
                b.move(self.views.geometry().right() + 8 if over else x, y)
        if self.weld and self.weld.legend:
            self.weld.legend.adjustSize()
            self.weld.legend.move(14, top + self.views.height() + 8)
        if self.sk_head:                                     # arriba en el centro; si no cabe al lado de las vistas, debajo
            x = (w - self.sk_head.width()) // 2
            self.sk_head.move(x, top if x > self.views.geometry().right() + 12 and not quad else self.views.geometry().bottom() + 8)
        self.nav.move((w - self.nav.width()) // 2, h - self.nav.height() - 14)
        side = w - self.nav.width() > 2 * (self.measure.width() + 26)          # si no cabe al lado, encima
        self.measure.move(w - self.measure.width() - 14, h - self.measure.height() - (16 if side else 24 + self.nav.height()))
        up = h - self.nav.height() - 28
        self.toast.move((w - self.toast.width()) // 2, up - self.toast.height() - (0 if side or self.measure.isHidden() else 44))
        self.busy.move((w - self.busy.width()) // 2, top + self.views.height() + 10)
        if hasattr(self.empty, "fit"):
            self.empty.fit(w, h)
        else:
            self.empty.move(max(0, (w - self.empty.width()) // 2), max(0, (h - self.empty.height()) // 2))

    def say(self, text: str, ms: int = 6000) -> None:
        if not text:
            return
        self.toast.setText(tr(text))
        self.toast.show()
        self.toast.raise_()
        self.place()
        self._quiet.start(ms)

    def working(self, text: str) -> None:
        """Lo que tarda, con Cancelar; lo que va rápido no parpadea."""
        self._late.stop()
        self.busy_lbl.setText(text)
        self.prog.setRange(0, 0)
        self.stop.setVisible(text not in ("", tr("Calculando…")))
        if text and self.sheet and self.sheet.on:              # lo dice el desplegado, a su lado
            self.toast.hide()
        elif text:
            self.toast.hide()
            self._late.start()
        else:
            self.busy.hide()
        self.empty_show()

    def _progress(self, v: float, text: str) -> None:
        if self.v.busy:
            self.prog.setRange(0, 100)
            self.prog.setValue(round(100 * v))
            self.busy_lbl.setText(tr(text) if text else self.busy_lbl.text())
            self.place()

    def _measure(self, what: str, much: str) -> None:
        self.m_what.setText(tr(what))
        self.m_much.setText(much)
        self.measure.setVisible(bool(much))
        self.place()

    # --- vistas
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
        if cam.ortho and getattr(cam, "view", "") not in ("iso", "sketch"):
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
        for i, b in enumerate(self.pane_btn):
            b.setText(tr(title(self.viewer, i)) + "  ▾")
        self.view_name.setText(tr(title(self.viewer, lay.active)))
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
        step = grid_step(cam.half * 2 / max(r[3], 1))
        self.grid_lbl.setText(tr("Rejilla") + f" {show(step)}")

    # --- abajo
    def _bottom(self) -> QFrame:
        f = QFrame()
        f.setObjectName("fmBar")
        f.setFixedHeight(50)
        f.setMinimumWidth(1)                                  # en una ventana estrecha se aprieta, no la ensancha
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 0, 14, 0)
        h.setSpacing(8)
        self.view_btn = {}
        for k, t in VIEW_BTNS:
            b = button(t, lambda k=k: self.look(k), "", name="fmPill")
            b.setCheckable(True)
            h.addWidget(b)
            self.view_btn[k] = b
        self.st_lbl = label("Estilo", "fmHint", False)
        self.st_lbl.setContentsMargins(10, 0, 0, 0)
        h.addWidget(self.st_lbl)
        seg = self.st_seg = QFrame()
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
        self.st_btn = QToolButton()                           # lo mismo en un menú, si no cabe
        self.st_btn.setObjectName("fmBtn")
        self.st_btn.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self.st_btn)
        for k, t in STYLES:
            m.addAction(tr(t), lambda k=k: self.set_style(k))
        self.st_btn.setMenu(m)
        self.st_btn.hide()
        h.addWidget(self.st_btn)
        self.th_btn = QToolButton()
        self.th_btn.setObjectName("fmBtn")
        self.th_btn.setPopupMode(QToolButton.InstantPopup)
        self.th_btn.setToolTip(tr("Cómo se ven las roscas en 3D. No cambia la pieza ni lo que se exporta"))
        m = QMenu(self.th_btn)
        self.th_act = {}
        for k, t, tip in (("simple", "Simplificadas", "El agujero con su halo: calcula y pinta más rápido"),
                          ("detail", "Detalladas", "La hélice de verdad en las modeladas; las del taller siguen con su halo")):
            a = self.th_act[k] = m.addAction(f"{tr(t)} · {tr(tip)}", lambda k=k: FPR.set_threads(k))
            a.setCheckable(True)
        m.addSeparator()
        m.addAction(tr("Cambiar en Ajustes ›"), lambda: SL.open_settings("forms", "threads"))
        self.th_btn.setMenu(m)
        h.addWidget(self.th_btn)
        self.threads()
        h.addStretch(1)
        self.mat_btn = button("Ver materiales", lambda: self.v.show_materials(self.mat_btn.isChecked()), "Enseña cada cosa con su material. Apagado, la pieza se ve de su color", name="fmPill")
        self.mat_btn.setCheckable(True)
        h.addWidget(self.mat_btn)
        self.magnet = button("", self.flip_magnet, "El imán se pega a puntos, ejes y rejilla (Ctrl+U). Ctrl al dibujar lo suelta", name="fmPill")
        self.magnet.setCheckable(True)
        h.addWidget(self.magnet)
        put(self.style_btn["tech"], True)
        self.st_btn.setText(tr("Técnico") + "  ▾")
        self.bottom_bar = f
        f.installEventFilter(self)
        return f

    def fit_bar(self) -> None:
        """Lo que no cabe en la barra de abajo se guarda por orden: el estilo en un menú, las roscas (quedan en Ajustes) y las vistas (están en el cubo)."""
        f = self.bottom_bar
        if not f.isVisible():
            return
        room, gap = f.width() - 28, 8

        def need(small: bool, threads: bool, views: bool) -> int:
            ws = [self.mat_btn, self.magnet, *([self.st_btn] if small else [self.st_lbl, self.st_seg]), *([self.th_btn] if threads else []), *(self.view_btn.values() if views else [])]
            return sum(w.sizeHint().width() + gap for w in ws)

        th = self.THREADS_ON
        small, threads, views = next((s for s in ((False, th, True), (True, th, True), (True, False, True)) if need(*s) <= room), (True, False, False))
        for w, on in ((self.st_lbl, not small), (self.st_seg, not small), (self.st_btn, small), (self.th_btn, threads), *((b, views) for b in self.view_btn.values())):
            if w.isHidden() == on:
                w.setVisible(on)

    def set_style(self, k: str) -> None:
        for n, b in self.style_btn.items():
            put(b, n == k)
        self.st_btn.setText(tr(dict(STYLES)[k]) + "  ▾")
        vw = self.viewer
        vw.set_option("mode", "wire" if k == "wire" else "clay" if k == "tech" and not self.mat_btn.isChecked() else "shaded")      # el técnico, de un color liso
        vw.set_option("edges", k != "shaded")
        vw.set_xray(k == "xray")

    def threads(self) -> None:
        now = FPR.threads()
        for k, a in self.th_act.items():
            a.setChecked(k == now)
        self.th_btn.setText((tr("Roscas") if self.viewer.width() < WIDE_BAR else tr("Roscas: ") + tr(dict(FPR.THREADS)[now]).lower()) + "  ▾")
        if hasattr(self, "bottom_bar"):
            self.fit_bar()

    def show_skins(self, on: bool) -> None:
        put(self.mat_btn, on)
        self.set_style(next((k for k, b in self.style_btn.items() if b.isChecked()), "tech"))

    def flip_magnet(self) -> None:
        self.viewer.magnet = not self.viewer.magnet
        self._magnet()

    def _magnet(self) -> None:
        on = self.viewer.magnet
        self.magnet.setText(tr(("Imán" if self.viewer.width() < WIDE_BAR else "Imán: puntos · ejes · rejilla") if on else "Imán apagado"))
        put(self.magnet, on)
        if hasattr(self, "bottom_bar"):
            self.fit_bar()

    # --- derecha
    def _right(self) -> None:
        lay = QVBoxLayout(self.right)
        lay.setContentsMargins(14, 12, 12, 10)
        lay.setSpacing(6)
        h = QHBoxLayout()
        self.r_title = label("Árbol y propiedades", "fmTitle")
        h.addWidget(self.r_title, 1)
        h.addWidget(self.folds[0].header())
        lay.addLayout(h)
        if self.sheet:
            lay.addWidget(self.sheet.panel, 1)
            self.sheet.panel.hide()
            lay.addWidget(self.weld.panel, 1)
            lay.addWidget(self.laser.panel, 1)
        self.std = QWidget()
        self.std.setObjectName("fmTools")
        lay.addWidget(self.std, 1)
        lay = QVBoxLayout(self.std)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.warn = QFrame()
        self.warn.setObjectName("fmWarn")
        wl = QVBoxLayout(self.warn)
        self.warn_lbl = label("")
        wl.addWidget(self.warn_lbl)
        self.warn_btn = button("Ir a la operación", self._go_bad)
        wl.addWidget(self.warn_btn)
        lay.addWidget(self.warn)
        self.lost = CUI.LostBar(self.v)
        lay.addWidget(self.lost)
        self.ops_lbl = QWidget()
        h = QHBoxLayout(self.ops_lbl)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label("OPERACIONES", "fmLbl", False), 1)
        self.group_btn = button("Agrupar", lambda: CUI.make_group(self.v), "Junta operaciones seguidas con un nombre y un color. Elige varias con Ctrl o Mayús", name="fmLink")
        h.addWidget(self.group_btn)
        lay.addWidget(self.ops_lbl)
        t = self.tree = QTreeWidget()
        t.setObjectName("fmTree")
        t.setColumnCount(4)
        t.viewport().installEventFilter(self)                  # el ojo de la fila
        self.shut_ops: set[str] = set()                        # operaciones con su croquis plegado
        t.setSelectionMode(QAbstractItemView.ExtendedSelection)
        t.setHeaderHidden(True)
        t.setIndentation(14)
        t.setRootIsDecorated(False)
        t.setIconSize(QSize(18, 18))
        t.header().setStretchLastSection(False)
        t.header().setSectionResizeMode(0, QHeaderView.Stretch)
        t.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        t.header().setMinimumSectionSize(20)
        t.header().setSectionResizeMode(2, QHeaderView.Fixed)
        t.header().resizeSection(2, 24)
        t.header().setSectionResizeMode(EYE, QHeaderView.Fixed)
        t.header().resizeSection(EYE, 26)
        t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(self._tree_menu)
        t.currentItemChanged.connect(lambda i, _o: i and (self.weld and self.weld.tree_click(i) or self._tree_pick(i)))
        t.itemSelectionChanged.connect(lambda: QTimer.singleShot(0, self, self._tree_more))
        for sig, shut in ((t.itemCollapsed, True), (t.itemExpanded, False)):
            sig.connect(lambda it, shut=shut: self._folded(it, shut))
        t.itemDoubleClicked.connect(lambda i, _c: self.weld and self.weld.tree_open(i) or i.data(0, GROUP) or self.v.open_jewel(i.data(0, Qt.UserRole)) or self.v.open_split(i.data(0, Qt.UserRole)) or self.v.open_gear(i.data(0, Qt.UserRole)) or self.v.open_fit(i.data(0, Qt.UserRole)) or self.v.open_bend(i.data(0, Qt.UserRole)) or self.v.open_thread(i.data(0, Qt.UserRole)) or self.v.open_sketch(i.data(0, Qt.UserRole)) or self.focus_value())
        t.setAccessibleName(tr("Operaciones de la pieza"))
        lay.addWidget(t, 3)
        area = self.area = QScrollArea()
        area.setObjectName("fmScroll")
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.props = QWidget()
        self.props.setObjectName("fmTools")
        self.p_lay = QVBoxLayout(self.props)
        self.p_lay.setContentsMargins(0, 6, 4, 0)
        self.p_lay.setSpacing(7)
        area.setWidget(self.props)
        lay.addWidget(area, 4)
        self.unfold_btn = button("Desplegar", lambda: self._press("unfold"), "Ver la chapa abierta y sacarla")
        self.unfold_btn.setMinimumHeight(32)
        self.unfold_btn.hide()
        lay.addWidget(self.unfold_btn)
        self.fields: dict[str, QLineEdit] = {}

    def _made(self) -> bool:
        """Con «Partir» en la mano, pero ya partida: se están viendo las dos piezas."""
        return self.v.tool == PT.TOOL and bool(self.v.spl["done"])

    def panel_name(self) -> str:
        if self.v.tool in FR.TOOLS and self.v.skt is None:
            return tr(FR.title(self.v))
        return self.v.inside.name if getattr(self.v, "inside", None) else tr("Árbol y propiedades")

    def _tree_ops(self) -> list[str]:
        """Las operaciones elegidas, en su orden; de un grupo elegido con algo más, las suyas."""
        its = self.tree.selectedItems()
        got = {i.data(0, Qt.UserRole) for i in its} | {k for i in its if i.data(0, GROUP) for k in (CO.get_group(self.v.part, i.data(0, GROUP)) or {"ops": ()})["ops"]}
        return [f["id"] for f in self.v.part["features"] if f["id"] in got]

    def _tree_pick(self, it) -> None:
        """La fila en la que se pulsa: una operación, un grupo o, con Ctrl o Mayús, varias."""
        ids = self._tree_ops()
        if len(self.tree.selectedItems()) > 1 and len(ids) > 1:
            self.v.select_many(ids)
        elif it.data(0, GROUP):
            self.v.select_group(it.data(0, GROUP))
        else:
            self.v.select(it.data(0, Qt.UserRole) or "")

    def _tree_more(self) -> None:
        """Lo que se añade o se quita sin cambiar de fila."""
        ids = self._tree_ops()
        if len(self.tree.selectedItems()) > 1 and len(ids) > 1 and ids != self.v.picked:
            self.v.select_many(ids)
        elif self.v.picked and len(ids) == 1:
            self.v.select(ids[0])

    def _folded(self, it, shut: bool) -> None:
        if it.data(0, GROUP):
            (self.v.shut.add if shut else self.v.shut.discard)(it.data(0, GROUP))
        elif it.data(0, Qt.UserRole):
            (self.shut_ops.add if shut else self.shut_ops.discard)(it.data(0, Qt.UserRole))

    def fold_group(self, gid: str) -> None:
        self.v.shut ^= {gid}
        self._fill_tree()

    def _go_bad(self) -> None:
        bad = self.v.s.failed
        if bad and not (self.weld and self.weld.go_bad(bad[0]["feature"])):
            self.v.select(bad[0]["feature"])

    def _doc(self) -> None:
        self.name.setText(self.v.s.doc["name"] + "  ▾")
        self.name.setToolTip(self.v.file_say())

    def sync(self) -> None:
        self._doc()
        if self.weld:
            self.weld.sync()
        self._fill_tree()
        self._fill_props()
        self._magnet()
        self.out.setEnabled(bool(self.v.s.shown and self.v.s.shown.get("body")))
        bad = self.v.s.failed
        mine = bool(getattr(self, "jw_panel", None))                  # «Añadir» y «Piedra» lo dicen en su sitio
        self.warn.setVisible(bool(bad or self.v.s.error) and not mine)
        self.warn_btn.setVisible(bool(bad))
        if bad:
            f = bad[0]
            old = " " + tr("Se ve lo que sí sale." if self.v.s.shown is self.v.s.result else "Se ve la última pieza buena.") if self.v.s.stale and self.v.s.shown else ""
            more = f" (+{len(bad) - 1})" if len(bad) > 1 else ""
            self.warn_lbl.setText(f"<b>{self.v.op_name(f['feature'])}</b>{more}: {f['message']}.{old}")
        elif self.v.s.error:
            self.warn_lbl.setText(self.v.s.error)
        else:
            say = X.turned_say((self.v.s.shown or {}).get("threads") or [])
            self.warn_lbl.setText("\n".join(say))
            self.warn.setVisible(bool(say) and not mine)
        self._camera()
        self.empty_show()
        self.lost.sync()
        if self.sheet:
            self.sheet.look()
            self.laser.look()

    def _fill_tree(self) -> None:
        t, v = self.tree, self.v
        t.blockSignals(True)
        t.clear()
        root = QTreeWidgetItem([v.part["name"], ""])
        root.setIcon(2, CUI.dot(CO.color(v.part.get("color")) or D.COLOR))
        body = (v.s.shown or {}).get("body")
        n = len((v.s.shown or {}).get("bodies") or [])
        root.setText(1, f"{n} {tr('cuerpos')}" if n > 1 else tr("sólido") if body and body["solids"] == 1 else f"{body['solids']} {tr('sólidos')}" if body else "" if v.part["features"] else tr("vacía"))
        root.setIcon(0, RI.icon("cube", ACCENT, 18))
        root.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        root.setData(0, Qt.UserRole, "")
        t.addTopLevelItem(root)
        up = self.weld.tree(t, root) if self.weld and self.weld.on else root       # en una soldada, tres grupos
        bad = {f["feature"]: f["message"] for f in v.s.failed}
        now, many, under = root, [], {}
        hang = {k: h for h, x in ((v.s.result or {}).get("helpers") or {}).items() if x["lost"] and any(f["id"] == h for f in v.part["features"]) for k in D.uses(v.part, h)}
        gs = CO.groups(v.part)
        home, rows = TR.homes(v.part, gs), {}                  # cada croquis, dentro de lo que sale de él
        for f in v.part["features"]:
            g = next((g for g in gs if f["id"] in g["ops"]), None)
            if g and g["id"] not in under:
                under[g["id"]] = it = QTreeWidgetItem([g["name"], str(len(g["ops"]))])
                it.setData(0, Qt.UserRole, "")
                it.setData(0, GROUP, g["id"])
                it.setIcon(2, CUI.dot(g["color"]))
                it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                it.setForeground(1, QColor(T.MUTED))
                it.setToolTip(0, g["name"] + (tr(" · oculto en la vista") if g["hide"] else ""))
                bold = QFont(t.font())
                bold.setBold(True)
                it.setFont(0, bold)
                if all(D.get(v.part, k).get("off") for k in g["ops"]):
                    it.setForeground(0, QColor(T.FAINT))
                    it.setText(1, tr("apagado"))
                elif g["hide"]:
                    it.setText(1, tr("oculto"))
                if {*g["ops"]} & {*bad}:
                    it.setForeground(0, QColor(T.DANGER))
                up.addChild(it)
                now = it if g["id"] == v.group else now
            it = rows[f["id"]] = QTreeWidgetItem([v.op_name(f["id"]), self.note(f)])
            if f["id"] not in home:
                off = bool(f.get("off"))
                it.setIcon(EYE, icons.icon("eye_off" if off else "eye", 16, *[T.FAINT if off else T.TEXT_SOFT] * 2))
                it.setData(EYE, Qt.UserRole, f["id"])
                it.setToolTip(EYE, tr("Activar" if off else "Desactivar"))
            it.setIcon(2, CUI.dot(CUI.op_color(v.part, f["id"])))
            it.setData(0, Qt.UserRole, f["id"])
            if f.get("twin"):
                it.setToolTip(0, SPL.linked(v, f["id"]))
                it.setToolTip(1, SPL.linked(v, f["id"]))
            it.setIcon(0, RI.icon(self.icon_of(f), ACCENT if not f.get("off") else T.FAINT, 18))
            it.setForeground(1, QColor(T.MUTED))
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            it.setToolTip(0, bad.get(f["id"], v.op_name(f["id"])))
            aux = (v.aux_now(f["id"]) or {}).get("lost", None) if f["type"] == "helper" else None
            if aux is not None:
                it.setForeground(0, QColor(T.DANGER if aux else T.TECH))
                it.setForeground(1, QColor(T.DANGER if aux else T.MUTED))
                it.setToolTip(0, aux or v.op_name(f["id"]))
            elif f["id"] in hang and f["id"] not in bad:
                it.setForeground(1, QColor(T.DANGER))
                it.setText(1, tr("usa ") + v.op_name(hang[f["id"]]))
            if f["id"] in bad:
                it.setForeground(0, QColor(T.DANGER))
                it.setText(1, tr("falla"))
                it.setForeground(1, QColor(T.DANGER))
            elif f.get("off"):
                it.setForeground(0, QColor(T.FAINT))
                it.setText(1, tr("apagada"))
            if f["id"] not in home:
                (under[g["id"]] if g else up).addChild(it)
            now = it if f["id"] == v.sel else now
            many += [it] * (f["id"] in v.picked)
        for k, h in home.items():
            rows[h].addChild(rows[k])
        for h in {*home.values()}:
            kids = [rows[k] for k, x in home.items() if x == h]
            rows[h].setExpanded(h not in self.shut_ops or now in kids or any(k in many for k in kids))
        for k, it in under.items():
            it.setExpanded(k not in v.shut or now is not it and it in (now.parent(), now.parent() and now.parent().parent()))
        if self.flange and self.flange.edges() and not v.busy:
            it = QTreeWidgetItem([tr("Pestaña"), tr("sin aplicar")])
            it.setIcon(0, RI.icon("flange", ACCENT, 18))
            it.setFlags(Qt.NoItemFlags)
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            root.addChild(it)
        root.setExpanded(True)
        up.setExpanded(True)
        t.setCurrentItem(self.weld.tree_now(t) or now if up is not root and now is root else now)
        if many:
            t.setCurrentItem(many[-1])
            t.clearSelection()
            for it in many:
                it.setSelected(True)
        QTimer.singleShot(0, self, lambda: t.currentItem() and t.scrollToItem(t.currentItem()))      # con el panel ya colocado
        t.blockSignals(False)

    @staticmethod
    def icon_of(f: dict) -> str:
        if f["type"] == "sketch":
            kinds = {e["type"] for e in f["sketch"]["entities"] if not e.get("construction")} - {"point"}
            return "circle" if kinds == {"circle"} else "vector" if f.get("source") else "rect"
        k = {"extrude": "push", "import": "cube", "stick": "jadd", "gems": "gem_many", "relief": "text3d", "combine": f.get("op")}.get(f["type"], f["type"])
        return k if k in RI.P else "cube"                      # las que aún no tienen pantalla

    def reads(self, text: str) -> str:
        """Lo que da una cuenta escrita, o «» si no se puede saber."""
        try:
            return written(PA.number(self.v.read(text), self.v._vals()))
        except (ValueError, KeyError):
            return ""

    def worth(self, v) -> str:
        """Lo que vale ahora una medida, aunque sea una cuenta."""
        try:
            return written(PA.number(v.get("expr", v.get("value")) if isinstance(v, dict) else v, D.values(self.v.part, self.v.s.doc["params"])))
        except PA.ParamError:
            return written(v)

    def note(self, f: dict) -> str:
        """Lo que se dice a la derecha en el árbol."""
        if f["type"] == "sketch" and f.get("twin"):
            return tr("enlazado") + " · " + self.note({k: v for k, v in f.items() if k != "twin"})
        t = f["type"]
        if t == "sketch":
            on = f.get("plane")
            ds = f["sketch"]["dims"]
            if AX.only_lines(f):
                return tr("auxiliar")
            if isinstance(on, dict) and "helper" in on:
                return tr("en ") + self.v.op_name(on["helper"])
            if len(ds) == 1 and ds[0]["type"] == "diameter":
                return f"Ø {self.worth(ds[0].get('value'))}"
            kind, much = TR.shape(f["sketch"])
            if kind == "rect":
                kind, much = TR.shape(self._sketch_now(f))
            if kind:
                return self._shape(kind, much)
            return tr("en una cara") if isinstance(on, dict) else tr({"XY": "en el suelo", "XZ": "de frente", "YZ": "de lado"}[on or "XY"])
        if t == "helper":
            return AX.note(self.v, f)
        if t == "gear":
            z = f.get("starts", 1) if f.get("gear") == "worm" else f.get("teeth")
            if z is None:                                      # un cónico hecho para otro: sus dientes los guarda el primero
                z = next((g.get("other") for g in self.v.part["features"] if g["id"] == f.get("mate")), None)
            return f"{self.worth(z)} {tr('dientes' if f.get('gear') != 'worm' else 'entrada' if self.worth(z) == '1' else 'entradas')}"
        if t == "import":
            return tr("referencia") if f.get("ref") else ""
        if t == "combine":
            have = [k for k in (f["target"], *f["tools"]) if any(g["id"] == k for g in self.v.part["features"])]
            return {"union": " + ", "subtract": " − ", "intersect": " ∩ "}[f["op"]].join(self.v.op_name(k) for k in have) if len(have) < 3 else f"{len(have)} {tr('cuerpos')}"
        if t == "move":
            far = [f"{a} {self.worth(v)}" for a, v in zip(MC.AXES, f["by"]) if self.worth(v) != "0"]
            return " · ".join(far) + " mm" if far else ""
        if t == "rotate":
            return " · ".join(f"{x['axis']} {self.worth(x['angle'])}°" for x in f["turns"])
        key = {"extrude": "distance", "push": "distance", "relief": "depth", "chamfer": "distance", "skim": "distance", "fillet": "radius", "shell": "thickness", "hole": "diameter",
               "slot": "width", "revolve": "angle", "tube": "diameter", "flange": "length", "fit": "gap", "bend": "angle", "fold": "length", "cap": "wall"}.get(t)
        if t == "extrude" and f.get("through"):
            return tr("pasante")
        if t == "thread":
            return TD.note(f)
        if t == "hole" and f.get("insert"):
            return tr("inserto") + " " + f["insert"]
        if t == "hole" and f.get("thread"):
            return HO.label(f["thread"]) + (tr(" · modelada") if f["thread"].get("make") == "model" else "")
        if t == "fix":
            return next((x["after"] for x in FX.done({"features": [{**f, "off": False}]})), "")
        if key:
            pre, post = {"hole": ("Ø ", ""), "tube": ("Ø ", ""), "fillet": ("R ", ""), "revolve": ("", "°"), "bend": ("", "°")}.get(t, ("", " mm"))
            return pre + self.worth(f.get(key)) + post
        return "×" + self.worth(f["count"]) if "count" in f else ""

    @staticmethod
    def _shape(kind: str, much: tuple) -> str:
        return tr("{} círculos").format(*much) if kind == "circles" else " × ".join(show(x, "") for x in much)

    def tree_live(self, fid: str, sk: dict | None) -> None:
        """La medida de un croquis en su fila, mientras se tira de él. None = otra vez la suya."""
        todo = [self.tree.topLevelItem(k) for k in range(self.tree.topLevelItemCount())]
        while todo:
            it = todo.pop()
            if it.data(0, Qt.UserRole) == fid:
                kind, much = TR.shape(sk) if sk else ("", ())
                it.setText(1, self._shape(kind, much) if kind else self.note(D.get(self.v.part, fid)))
                return
            todo += [it.child(k) for k in range(it.childCount())]

    def _sketch_now(self, f: dict) -> dict:
        """El croquis con sus cotas ya resueltas, o como está escrito si no se puede."""
        try:
            return FSV.solve(f["sketch"], D.values(self.v.part, self.v.s.doc["params"]))[0]
        except (ValueError, KeyError):
            return f["sketch"]

    def _tree_menu(self, pos) -> None:
        it = self.tree.itemAt(pos)
        fid = it.data(0, Qt.UserRole) if it else ""
        if it and it.data(0, GROUP):
            CUI.menu(self.v, it.data(0, GROUP), self.tree).exec(self.tree.viewport().mapToGlobal(pos))
        elif fid:
            self.op_menu(fid).exec(self.tree.viewport().mapToGlobal(pos))

    def op_menu(self, fid: str) -> QMenu:
        v, m = self.v, QMenu(self.tree)
        SPL.menu(self, m, fid)
        m.addAction(tr("Activar" if D.get(v.part, fid).get("off") else "Desactivar"), lambda: v.toggle_off(fid))
        m.addAction(tr("Cambiar el nombre…"), lambda: v.rename_op(fid))
        m.addAction(tr("Agrupar…"), lambda: (fid in v.picked or v.select(fid), CUI.make_group(v)))
        m.addSeparator()
        m.addAction(tr("Borrar") + "\tSupr", lambda: v.delete(fid))
        return m

    # --- propiedades
    def _clear(self) -> None:
        while self.p_lay.count():
            w = self.p_lay.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.fields = {}

    def _row(self, text: str, w: QWidget) -> None:
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        lb = label(text, "fmHint", False)
        lb.setFixedWidth(98)
        lb.setWordWrap(True)                                  # un nombre largo baja a otra línea, no se corta
        h.addWidget(lb)
        h.addWidget(w, 1)
        w.setAccessibleName(tr(text))
        self.p_lay.addWidget(box)

    def _field(self, key: str, text: str, value, unit: str = "mm", empty: str = "") -> None:
        """Una medida que se escribe: un número o una cuenta con parámetros."""
        fid = self.v.sel
        e = Measure(value, self.reads, unit)
        e.setPlaceholderText(tr(empty or unit))
        e.setToolTip(tr("Un número o una cuenta con tus parámetros") + (f" ({unit})" if unit else ""))
        was = e.text()

        def done():
            t = e.text().strip()
            e.setModified(False)
            if t == done.was:
                self.v.typing(fid, None)
                return
            done.was = t
            if not t and empty:
                self.v.set_value(fid, key, None)
            elif not self.v.type_value(fid, key, t):
                e.setText(was)
                done.was = was
                self.v.typing(fid, None)
        done.was = was
        e.editingFinished.connect(done)
        e.textEdited.connect(lambda t: self.v.type_ahead(fid, key, t))
        self.fields[key] = e
        self._row(text, e)

    def typing(self) -> bool:
        """¿Hay una medida a medio escribir?"""
        return any(e.isModified() and e.hasFocus() for e in self.fields.values() if isinstance(e, QLineEdit))

    def _choice(self, key: str, text: str, value, items) -> None:
        fid = self.v.sel
        c = QComboBox()
        for k, t in items:
            c.addItem(tr(t), k)
        c.setCurrentIndex(max(0, c.findData(value)))
        c.activated.connect(lambda _i: c.currentData() != value and self.v.set_value(fid, key, c.currentData()))
        self._row(text, c)

    def focus_value(self) -> None:
        if self.fields:
            e = next(iter(self.fields.values()))
            e.setFocus()
            e.selectAll()

    def _fill_props(self) -> None:
        keep = next((k for k, e in self.fields.items() if e.hasFocus()), "") if self.v.tool == "flange" else ""
        jewel = self.v.tool in JW.TOOLS and self.v.has_engine and bool(self.v.jw)
        if not jewel:
            JU.drop(self)
            self._clear()
        f = self.v.feature()
        on = self.v.tool == "mass"
        for w in (self.ops_lbl, self.tree):
            w.setVisible(not on and self.v.tool not in (SCU.TOOL, RC.TOOL, AX.TOOL, *SW.WAYS, *JW.TOOLS, *FR.TOOLS))              # al grabar o apoyar, el panel entero es para la tarjeta
        if not (self.weld and self.weld.on):
            self.r_title.setText(tr("Peso y centro") if on else tr(FR.title(self.v)) if self.v.tool in FR.TOOLS else tr(JW.TITLE[self.v.tool]) if self.v.tool in JW.TOOLS else tr("Vista en sección") if self.v.tool == SCU.TOOL else tr("Piezas para láser") if self.v.tool == "laser" else tr("Barrido") if self.v.tool == SW.TOOL else tr(LO.TITLE) if self.v.tool == LO.TOOL else tr(GA.TITLE) if self.v.tool == GA.TOOL else tr(FI.TITLE) if self.v.tool == FI.TOOL else tr(BE.TITLE[self.v.tool]) if self.v.tool in BE.TOOLS else tr(TD.TITLE) if self.v.tool == TD.TOOL else tr("Listas para imprimir" if self.v.spl["done"] else "Partir") if self.v.tool == PT.TOOL else self.panel_name())
        m = MSU.of_piece(self.v) if on else None
        self.paint_of = CUI.target(self.v)[:2]
        self.viewer.balance = MSU.mark(m, self.v.mass["mark"])
        self.viewer.update()
        if on:
            self.sel_lbl, self.mat_of = None, self.v.chosen_bodies()
            MSU.fill(self, m, MSU.PieceAct(self.v, m))
        elif jewel:
            JU.fill(self)
            self.viewer.tags = CUI.tags(self.v)
            return
        elif self.v.tool == SCU.TOOL:
            self.sel_lbl = None
            SCU.fill(self)
        elif self.v.skt and self.v.v.open:
            SK.fill(self)
        elif self.v.tool == SKN.TOOL and self.v.has_engine:
            SKN.fill(self)
        elif self.v.tool == "flange" and self.v.has_engine and f is None:
            self.flange.props()
            if keep in self.fields:
                self.fields[keep].setFocus()
                self.fields[keep].selectAll()
        elif self.v.tool == "hole" and self.v.has_engine and (f is None or f["type"] != "hole"):
            self.p_lay.addWidget(label("EL PRÓXIMO AGUJERO", "fmLbl"))
            HC.fill(self, self.v.next_hole(), self.v.use_hole)
        elif self.v.tool in CC.TOOLS and self.v.has_engine and f is None:
            self.p_lay.addWidget(label(D.COMBINE[self.v.tool].upper(), "fmLbl"))
            CC.fill(self, self.v.tool, self.v.mix, D.alive(self.v.part), self.v.use_mix, True)
        elif self.v.tool == RC.TOOL and self.v.has_engine and f is None:
            self.p_lay.addWidget(label("GRABAR Y RELIEVE", "fmLbl"))
            t = self.v.trial if self.v.trial and self.v.trial["asked"] == self.v.rel else None
            RC.fill(self, self.v.rel, self.v.use_relief, RC.seen(t, t["trial"]) if t else None, self.v.trial_bad() if t else "")
        elif self.v.tool == AX.TOOL and self.v.has_engine:
            self.p_lay.addWidget(label("APOYARLO EN OTRO SITIO" if self.v.aux.get("edit") else "AUXILIARES", "fmLbl"))
            AX.fill(self, self.v.aux)
        elif self.v.tool in FR.TOOLS and self.v.has_engine:
            FR.fill(self)
        elif self.v.tool == SW.TOOL and self.v.has_engine:
            SW.fill(self, self.v.swp)
        elif self.v.tool == LO.TOOL and self.v.has_engine:
            LO.fill(self, self.v.lft)
        elif self.v.tool == PT.TOOL and self.v.has_engine:
            PT.fill(self, self.v.spl)
        elif self.v.tool == GA.TOOL and self.v.has_engine:
            GA.fill(self, self.v.gr)
        elif self.v.tool == FI.TOOL and self.v.has_engine:
            FI.fill(self, self.v.fi)
        elif self.v.tool in BE.TOOLS and self.v.has_engine:
            BE.fill(self, self.v.bd)
        elif self.v.tool == TD.TOOL and self.v.has_engine:
            TD.fill(self, self.v.th)
        elif self.v.tool in GC.PUT and self.v.has_engine and f is None:
            self.p_lay.addWidget(label("ENGASTAR UNA" if self.v.tool == "gem_one" else "ENGASTAR VARIAS", "fmLbl"))
            GC.fill(self, self.v.gem)
        elif self.v.tool in MC.TOOLS and self.v.has_engine and f is None:
            self.p_lay.addWidget(label(D.NAMES[self.v.tool].upper(), "fmLbl"))
            MC.fill(self, self.v.tool, self.v.mv, D.alive(self.v.part))
        elif self.v.group:
            g = CO.get_group(self.v.part, self.v.group)
            self.p_lay.addWidget(label(g["name"], "fmLbl"))
            CUI.fill(self, self.p_lay)
        elif len(self.v.picked) > 1:
            CUI.fill(self, self.p_lay)
        elif f is None:
            self._part_props()
        else:
            self.p_lay.addWidget(label(self.v.op_name(f["id"]).upper(), "fmLbl"))
            if not JU.brief(self, f):
                getattr(self, "_f_" + f["type"], lambda f: None)(f)
            if f.get("seen"):                                  # reconocida por PhootFlow (D-530)
                self.p_lay.addWidget(label("Reconocida por PhootFlow a partir de la forma."))
                self.p_lay.addWidget(button("Dejarla como venía", lambda: self.v.unrecognize(f["id"]), ("La forma de base vuelve a ser la que se trajo, sin sus croquis" if f["seen"] == "whole" else "Sin repetir: cada una se queda en su sitio, con su medida" if RZ.is_repeat(f) else "Solo esta: vuelve a ser parte de la forma") + ". Se puede deshacer"))
            if f.get("source"):
                self._source(f)
            CUI.fill(self, self.p_lay)
        self.viewer.tags = CUI.tags(self.v)
        self.p_lay.addStretch(1)

    def _part_props(self) -> None:
        v, body = self.v, (self.v.s.shown or {}).get("body")
        from forms_view import num
        paints = v.tool == "bucket"
        if body and paints:
            CUI.fill(self, self.p_lay)
        if body:
            lo, hi = body["bbox"]
            self.p_lay.addWidget(label("PIEZA", "fmLbl"))
            self._row("Medidas", label(" × ".join(num(b - a) for a, b in zip(lo, hi)) + " mm"))
            self._row("Volumen", label(f"{num(body['volume'] / 1000)} cm³"))
            if self.weld and self.weld.on:
                self.weld.facts(self._row, body)
            many = [] if self.weld and self.weld.on else v.s.shown.get("bodies") or []
            for b in many if len(many) > 1 else ():
                self._row(v.op_name(b["id"]), label(num_cm3(b["volume"])))
            if v.s.shown.get("simple"):
                self.p_lay.addWidget(label("Cuenta con el agujero simplificado: la hélice de las roscas modeladas se resta al exportar."))
            elif any(m["make"] == "model" for m in v.s.shown.get("threads") or []):
                self.p_lay.addWidget(label("Cuenta con la hélice de las roscas modeladas."))
        self.mat_of = v.chosen_bodies()
        if body:
            self._material_box()
            if not paints:
                CUI.fill(self, self.p_lay)
        self.sel_lbl = label("")
        self.p_lay.addWidget(self.sel_lbl)
        self._chosen()
        self.p_lay.addWidget(label("PARÁMETROS", "fmLbl"))
        LIM.fill(self)
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        n, x = QLineEdit(), QLineEdit()
        n.setPlaceholderText(tr("nombre"))
        x.setPlaceholderText(tr("valor o cuenta"))
        self.new_param = (n, x)
        add = button("＋", lambda: n.text().strip() and v.set_param(n.text().strip(), x.text()), "Añadir el parámetro")
        x.returnPressed.connect(add.click)
        for w in (n, x, add):
            h.addWidget(w)
        self.p_lay.addWidget(box)
        self.p_lay.addWidget(label("Un parámetro vale en cualquier medida: escribe su nombre o una cuenta, como «alto / 2»."))
        SU.fill(self)

    def _material_box(self) -> None:
        """De qué está hecha, y a qué se le pone: a todo o a lo elegido."""
        import forms_materials_ui as MU
        v = self.v
        self.p_lay.addWidget(label("MATERIAL", "fmLbl"))
        some = self.mat_of = v.chosen_bodies()
        n = len((v.s.shown or {}).get("bodies") or [])
        whole = v.mat_all or not some
        if n > 1:
            seg = QFrame()
            seg.setObjectName("fmSeg")
            h = QHBoxLayout(seg)
            h.setContentsMargins(3, 3, 3, 3)
            h.setSpacing(2)
            self.mat_seg = []
            for t, all_ in (("Toda la pieza", True), ("Lo elegido", False)):
                b = QPushButton(tr(t))
                b.setCheckable(True)
                b.setChecked(whole == all_)
                b.setEnabled(all_ or bool(some))
                b.clicked.connect(lambda _=0, a=all_: v.use_all(a))
                h.addWidget(b, 1)
                self.mat_seg.append(b)
            self.p_lay.addWidget(seg)
            self.p_lay.addWidget(label(v.say_bodies(None if whole else some)))
        self.mat_now = MU.NowCard(v.materials(), v.part, v.material_names(None if whole else some), v.pick_material)
        self.p_lay.addWidget(self.mat_now)
        if not v.materials_on:
            self.p_lay.addWidget(label("El material dice cuánto pesa y cómo se verá en RENDER. Para verlo aquí, pulsa «Ver materiales»" + (", en «Vista»." if getattr(self.v, "marco_flota", False) else " abajo.")))

    def _chosen(self) -> None:
        """Lo que se ha tocado en el lienzo, con sus medidas."""
        if self.v.tool == "mass" and self.mat_of != self.v.chosen_bodies():
            self.v.mass["some"] = self.v.mass["some"] and bool(self.v.chosen_bodies())
            QTimer.singleShot(0, self, self._fill_props)
        if getattr(self, "paint_of", None) != CUI.target(self.v)[:2] and self.v.tool not in ("mass", SCU.TOOL, "flange", *CC.TOOLS, *MC.TOOLS):      # el color de lo que se acaba de tocar
            QTimer.singleShot(0, self, self._fill_props)
        lb = getattr(self, "sel_lbl", None)
        if lb is None or self.v.feature() is not None:
            return
        if self.mat_of != self.v.chosen_bodies():             # el material de lo elegido
            self.v.mat_all = False                            # se acaba de elegir algo: es a eso
            QTimer.singleShot(0, self, self._fill_props)
        from forms_view import num
        faces, edges = self.viewer.chosen_faces(), self.viewer.chosen_edges()
        out = []
        if len(faces) == 1:
            f = faces[0]
            kind = {"plane": "Cara plana", "cylinder": "Cilindro", "cone": "Cono", "sphere": "Esfera", "torus": "Toro"}.get(f["kind"], "Cara curva")
            out.append(f"{tr(kind)} · {num(f['area'])} mm²" + (f" · Ø {num(2 * f['radius'])}" if "radius" in f else ""))
            shown, model = self.v.s.shown or {}, {g["id"] for g in self.v.part["features"] if (g.get("thread") or {}).get("make") == "model"}
            if shown.get("simple") and any(k in model for n in f["names"] for k in n.split("/")):
                out.append(tr("Es el agujero simplificado, sin la hélice"))
        elif faces:
            out.append(f"{len(faces)} {tr('caras')}")
        if len(edges) == 1:
            e = edges[0]
            out.append(f"{tr('Arista')} · {num(e['length'])} mm" + (("" if "radius" not in e else f" · Ø {num(2 * e['radius'])}" if e["ends"][0] == e["ends"][1] else f" · R {num(e['radius'])}")))
        elif edges:
            out.append(f"{len(edges)} {tr('aristas')} · {num(sum(e['length'] for e in edges))} mm")
        try:
            lb.setText("\n".join(out))
            lb.setVisible(bool(out))
        except RuntimeError:                                  # el panel se acaba de rehacer
            self.sel_lbl = None

    def _f_sketch(self, f: dict) -> None:
        sk = f["sketch"]
        ents = {e["id"]: e for e in sk["entities"]}
        for d in sk["dims"]:
            if not d.get("driving"):
                continue
            e = ents.get(d["of"][0], {})
            name = {"diameter": "Diámetro", "radius": "Radio", "angle": "Ángulo"}.get(d["type"], "Medida")
            if e.get("type") == "line" and len(d["of"]) == 1:
                a, b = (ents[e[k]]["p"] for k in "ab")
                name = "Ancho" if abs(b[1] - a[1]) < 1e-9 else "Alto" if abs(b[0] - a[0]) < 1e-9 else "Largo"
            self._field(f"dim:{d['id']}", name, d.get("value"), "°" if d["type"] == "angle" else "mm")
        fixed = [c["of"][0] for c in sk["constraints"] if c["type"] == "fixed" and ents.get(c["of"][0], {}).get("type") == "point"]
        if f.get("place"):                                       # colocado en su plano: manda dónde está, no dónde se dibujó
            for k, name, unit in (("x", "Centro X", "mm"), ("y", "Centro Y", "mm"), ("a", "Giro", "°")):
                self._field(f"place:{k}", name, f["place"].get(k, 0.0), unit)
        elif len(fixed) == 1:
            round_ = any(e["type"] == "circle" and e["c"] == fixed[0] for e in sk["entities"]) or len(sk["entities"]) == 1
            at = next(c for c in sk["constraints"] if c["type"] == "fixed" and c["of"] == fixed).get("at") or {}
            for k, ax in enumerate("XY"):
                now, a = ents[fixed[0]]["p"][k], at.get(str(k))
                self._field(f"pt:{fixed[0]}:{k}", f"{'Centro' if round_ else 'Inicio'} {ax}", a[0] if a and FSV.follows(a, now) else now)
        self.p_lay.addWidget(label("Se apoya en una cara y la sigue si cambia." if isinstance(f.get("plane"), dict) else "Dibujado en un plano fijo."))
        SPL.props(self, f)

    def _f_move(self, f: dict) -> None:
        self._which(f)
        for i, a in enumerate(MC.AXES):
            self._field(f"by:{i}", f"En {a} · mm", f["by"][i])

    def _f_rotate(self, f: dict) -> None:
        fid = f["id"]
        self._which(f)

        def use(i, new):
            left = [new if k == i else t for k, t in enumerate(f["turns"]) if k != i or new]
            if not left:
                self.v.ui.say("Es el único giro: para quitarlo, borra la operación")
                return
            self.v.change("Cambiar el giro", lambda p: D.get(p, fid).update(turns=left))
        for i, t in enumerate(f["turns"]):
            MC.turn_row(self, i, t, use)
        self.p_lay.addWidget(button("＋  Otro giro", lambda: self.v.change(
            "Cambiar el giro", lambda p: D.get(p, fid)["turns"].append({"axis": "X", "angle": 90.0})), "Después de los de arriba, alrededor del mismo punto"))
        self.p_lay.addWidget(label("ALREDEDOR DE ESTE PUNTO", "fmLbl"))
        for i, a in enumerate(MC.AXES):
            self._field(f"about:{i}", f"{a} · mm", f["about"][i])

    def _which(self, f: dict) -> None:
        have = D.alive(self.v.part, f["id"])
        if len(have) > 1:
            self._choice("body", "Cuerpo", f.get("body") or have[0], [(k, self.v.op_name(k)) for k in have])
        elif have:
            self._row("Cuerpo", label(self.v.op_name(have[0])))

    def _f_combine(self, f: dict) -> None:
        fid = f["id"]

        def use(op, m):
            self.v.change("Cambiar la combinación", lambda p: D.get(p, fid).update(op=op, **m))
        m = {**CC.fresh(), **{k: f[k] for k in ("target", "tools", "keep", "pieces") if k in f}}
        CC.fill(self, f["op"], m, D.alive(self.v.part, fid), use)
        if any(x["make"] == "model" and x["body"] == f["target"] for x in (self.v.s.shown or {}).get("threads") or []):
            self.p_lay.addWidget(label("Se calcula con el agujero simplificado: la hélice de las roscas modeladas se hace al final, con su mano."))

    def _body_of(self, f: dict) -> None:
        """Sumar o cortar sin apoyarse en una cara: en cuál de los cuerpos."""
        have = D.alive(self.v.part, f["id"])
        if f.get("op") in ("add", "cut") and len(have) > 1 and not isinstance(D.get(self.v.part, f["sketch"]).get("plane"), dict):
            self._choice("body", "En el cuerpo", f.get("body") or have[0], [(k, self.v.op_name(k)) for k in have])

    def _threads_last(self, f: dict) -> None:
        """Al sumar o cortar: con qué agujero se hace la cuenta."""
        if f.get("op") in ("add", "cut") and any((g.get("thread") or {}).get("make") == "model" for g in self.v.part["features"]):
            self.p_lay.addWidget(label("Se calcula con el agujero simplificado: la hélice de las roscas modeladas se hace al final, en lo que quede de pared."))

    def _f_extrude(self, f: dict) -> None:
        if not f.get("through"):
            self._field("distance", "Distancia", f["distance"])
        self._choice("op", "Qué hace", f.get("op", "new"), OPS)
        self._body_of(f)
        if f.get("op") == "cut":
            fid, c = f["id"], QCheckBox(tr("Atraviesa toda la pieza"))
            c.setChecked(bool(f.get("through")))
            c.clicked.connect(lambda on: self.v.change("Pasante", lambda p: D.get(p, fid).update(through=bool(on), back=bool(on))))
            self.p_lay.addWidget(c)
        self._threads_last(f)

    def _f_push(self, f: dict) -> None:
        self._field("distance", "Distancia", f["distance"])

    _f_chamfer = _f_push

    def _f_fillet(self, f: dict) -> None:
        self._field("radius", "Radio", f["radius"])
        self.p_lay.addWidget(label("Una arista" if len(f["edges"]) == 1 else tr("{} aristas").format(len(f["edges"]))))

    def _f_fix(self, f: dict) -> None:
        x = next((x for x in FX.done({"features": [{**f, "off": False}]})), None)
        if x:
            self._row("Qué arregla", label(x["what"]))
            self._row("Antes", label(x["before"]))
            self._row("Ahora", label(x["after"]))
        self.p_lay.addWidget(label("Se quita como cualquier operación, o con «Deshacer» en Chapa › Desplegar.", "fmHint"))

    def _f_flange(self, f: dict) -> None:
        self._field("length", "Largo por fuera", f["length"])
        self._field("angle", "Ángulo", f.get("angle", 90), "°")
        self._field("radius", "Radio interior", f["radius"])
        self._field("from", "Al empezar", f.get("from") or 0)
        self._field("to", "Al acabar", f.get("to") or 0)
        self.p_lay.addWidget(label("Al empezar y al acabar: lo que se separa de cada esquina."))
        n = len(f["edges"])
        self.p_lay.addWidget(label("En una arista" if n == 1 else f"En {n} aristas, todas iguales"))

    def _f_shell(self, f: dict) -> None:
        self._field("thickness", "Pared", f["thickness"])
        self.p_lay.addWidget(label("Hueca y cerrada" if not f.get("open") else "Abierta por una cara" if len(f["open"]) == 1 else tr("Abierta por {} caras").format(len(f["open"]))))

    def _f_skim(self, f: dict) -> None:
        self._field("distance", "Lo que se quita", f["distance"])
        self.p_lay.addWidget(label("Deja lisa toda la pieza por ese lado, ya soldada."))

    def _f_helper(self, f: dict) -> None:
        AX.props(self, f)

    def _f_tube(self, f: dict) -> None:
        self._field("diameter", "Diámetro", f["diameter"])
        self._field("wall", "Pared", f.get("wall"), "mm", "macizo")
        if f.get("bend") is not None:                          # si no, los codos son los arcos de su croquis
            self._field("bend", "Codos", f["bend"])

    def _f_sweep(self, f: dict) -> None:
        SW.props(self, f)

    def _f_loft(self, f: dict) -> None:
        LO.props(self, f)

    def _f_fit(self, f: dict) -> None:
        FI.props(self, f)

    def _f_bend(self, f: dict) -> None:
        BE.props(self, f)

    _f_fold = _f_bend

    def _f_thread(self, f: dict) -> None:
        TD.props(self, f)

    _f_cap = _f_thread

    def _f_gear(self, f: dict) -> None:
        GA.props(self, f)

    def _f_split(self, f: dict) -> None:
        PT.props(self, f)

    def _f_relief(self, f: dict) -> None:
        bad = next((x["message"] for x in self.v.s.failed if x["feature"] == f["id"]), "")
        RC.fill(self, RC.of(f), lambda m, k=f["id"]: self.v.change_relief(k, m), RC.seen(self.v.s.result, f["id"]), bad, f["id"])

    def _f_gems(self, f: dict) -> None:
        GC.props(self, f)

    def _f_hole(self, f: dict) -> None:
        HC.fill(self, HO.of(f), lambda h, fid=f["id"]: self.v.use_hole(h, fid),
                lambda h, fid=f["id"]: self.v.typing(fid, h and (lambda p: D.get(p, fid).update(copy.deepcopy(h)))))

    def _f_slot(self, f: dict) -> None:
        self._field("width", "Ancho", f["width"])
        self._field("depth", "Fondo", f.get("depth"), "mm", "pasante")

    def _f_revolve(self, f: dict) -> None:
        self._field("angle", "Ángulo", f.get("angle", 360), "°")
        self._choice("op", "Qué hace", f.get("op", "new"), OPS)
        self._body_of(f)
        self._threads_last(f)

    def _of(self, f: dict) -> None:
        what = tr("toda la pieza") if f["of"] == "body" else ", ".join(self.v.op_name(k) for k in f["of"] if any(g["id"] == k for g in self.v.part["features"]))
        self.p_lay.addWidget(label(tr("Repite: ") + what))

    def _f_linear(self, f: dict) -> None:
        self._of(f)
        self._field("count", "Copias", f["count"], "")
        self._field("step", "Cada", f["step"])
        if f.get("dir2") is not None:
            self._field("count2", "Copias (2.º)", f["count2"], "")
            self._field("step2", "Cada (2.º)", f["step2"])

    def _f_circular(self, f: dict) -> None:
        self._of(f)
        self._field("count", "Copias", f["count"], "")
        self._field("angle", "Repartidas en", f.get("angle", 360), "°")

    def _f_mirror(self, f: dict) -> None:
        self._of(f)
        self._field("offset", "Plano a", f.get("offset") or 0)

    def _f_import(self, f: dict) -> None:
        src, _st = self.v.source_of(f)
        if src and src.get("tol"):
            self.p_lay.addWidget(label(f"Las caras se cosieron a {written(src['tol'])} mm"))
        if f.get("ref"):
            why = (src or {}).get("why")
            self.p_lay.addWidget(label((f"Está {why}. " if why else "") + "Solo se mira: no es parte de la pieza."))
        elif f.get("original"):
            self.p_lay.addWidget(label(RZ.LEAD))
            self.p_lay.addWidget(button("Quitar lo reconocido", self.v.unrecognize, "La pieza queda otra vez tal como se trajo. Se puede deshacer"))
        elif not RZ.can(self.v.part, f["id"]):
            self.p_lay.addWidget(button("Reconocer operaciones", self.v.recognize, "Busca extrusiones, revoluciones, tubos, barridos, transiciones, cortes, vaciados, agujeros, chaflanes, redondeos y lo que se repite, y los pone como operaciones que se pueden cambiar"))

    def _source(self, f: dict) -> None:
        import os
        src, st = self.v.source_of(f)
        if src is None:
            return
        lb = label(tr("De ") + os.path.basename(src["path"]))
        lb.setToolTip(src["path"])
        self.p_lay.addWidget(lb)
        if st != "ok":
            box = QFrame()
            box.setObjectName("fmNote")
            b = QVBoxLayout(box)
            gone = any(x["feature"] == f["id"] and x["code"] == "lost" for x in self.v.s.failed) if f["type"] == "import" else False
            b.addWidget(label("La copia de este cuerpo se ha perdido, y el original ha cambiado: bórralo y vuelve a importarlo." if gone and st == "modified" else
                              "La copia de este cuerpo se ha perdido y el original no está en su sitio. Vuelve a ponerlo ahí y abre otra vez la pieza." if gone else
                              "El original ha cambiado. Aquí sigue como estaba hasta que lo actualices." if st == "modified" else
                              "El original ya no está en su sitio. La pieza sigue bien: usa su copia."))
            if st == "modified" and not gone:
                b.addWidget(button("Actualizar desde el original", lambda: self.v.refresh_source(f), "Se puede deshacer"))
            self.p_lay.addWidget(box)

    # --- sin motor
    def _cover(self) -> QWidget:
        """Lo que se ve si FORMS no puede trabajar aquí: por qué, y que lo guardado está bien. Solo se instala si se pulsa."""
        w = QWidget()
        w.setObjectName("fmCover")
        out = QVBoxLayout(w)
        f = QFrame()
        f.setObjectName("fmEmpty")
        f.setFixedWidth(520)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(32, 28, 32, 28)
        lay.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(BI.pixmap("forms", 56))
        lay.addWidget(ic, 0, Qt.AlignHCenter)
        self.c_title, self.c_text, self.c_file = label("", "fmTitle", False), label("", "fmBody"), label("", "fmBody")
        self.c_where, self.c_err = label(""), label("", "fmBad")
        for x in (self.c_title, self.c_text, self.c_file, self.c_err):
            x.setAlignment(Qt.AlignCenter)
            lay.addWidget(x)
        self.c_prog = QProgressBar()
        self.c_prog.setObjectName("fmProg")
        self.c_prog.setTextVisible(False)
        self.c_prog.setRange(0, 100)
        lay.addWidget(self.c_prog)
        row = QHBoxLayout()
        row.addStretch(1)
        self.c_put = button("Instalar el motor", self.v.install_engine, "Lo descarga, lo comprueba y lo deja listo", True)
        self.c_stop = button("Cancelar", self._stop_install)
        self.c_again = button("Volver a comprobarlo", self._again, "Mira otra vez si el motor funciona en este equipo")
        self.c_what = button("Qué hace FORMS", self._what, "Su ficha")
        for b in (self.c_put, self.c_stop, self.c_again, self.c_what):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.c_where.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.c_where)
        out.addWidget(f, 0, Qt.AlignCenter)
        return w

    def cover_show(self, asked: str = "") -> None:
        """La mesa de trabajo o la pantalla sin motor. `asked` = el archivo que se quería abrir."""
        why, on = self.v.why, self.v.installing
        self.pages.setCurrentWidget(self.cover if why else getattr(self.v, "asm", None) or self.work)
        if not why:
            return
        from forms import installer as IN
        bad = why == "broken"
        self.c_title.setText(tr("Instalando el motor de FORMS" if on else "El motor de FORMS no arranca" if bad else
                                "Falta el motor de FORMS en este equipo"))
        self.c_text.setText(tr("Está instalado, pero no ha podido arrancar. Vuelve a comprobarlo o instálalo de nuevo. Tus piezas guardadas "
                               "siguen intactas." if bad and not on else
                               "FORMS calcula piezas exactas con un motor de sólidos que se instala aparte, una sola vez. Si tienes piezas "
                               "guardadas, siguen intactas."))
        self.c_file.setText(tr("«{}» no se ha abierto ni se ha tocado.").format(asked) if asked else "")
        self.c_file.setVisible(bool(asked))
        self.c_err.setText("")
        self.c_err.hide()
        self.c_where.setText(tr("Puedes seguir con otra cosa mientras tanto.") if on else
                             tr("Se descargan {} MB de python.org y pypi.org. Instalado ocupa unos 200 MB. No sale nada de tu equipo.")
                             .format(IN.download_mb()))
        no = "" if bad or on else IN.unavailable()
        if no:                                         # en un Mac, por ahora: se dice aquí, sin ofrecer una descarga
            self.c_title.setText(tr("FORMS todavía no funciona en Mac" if no == "mac" else "FORMS no funciona en este equipo"))
            self.c_text.setText(tr("Falta comprobar en Mac el motor que calcula las piezas. Si tienes piezas guardadas, siguen intactas."
                                   if no == "mac" else "El motor que calcula las piezas necesita Windows o un Mac con Apple Silicon. Si "
                                   "tienes piezas guardadas, siguen intactas."))
            self.c_where.setText(tr("No se descarga nada."))
        self.c_put.setText(tr("Instalar de nuevo" if bad else "Instalar el motor"))
        if on and self.c_prog.isHidden():
            self.c_prog.setValue(0)
        self.c_prog.setVisible(on)
        self.c_stop.setVisible(on)
        self.c_stop.setEnabled(on)
        self.c_put.setVisible(not on and not no)
        self.c_again.setVisible(not on and not no)
        self.c_what.setVisible(self.v.shell is not None and not on)

    def cover_step(self, v: float, text: str) -> None:
        if self.v.installing and not self.v.stop_install.is_set():
            self.c_prog.setValue(round(100 * v))
            self.c_where.setText(tr(text) + f" {round(100 * v)} %")

    def cover_error(self, err) -> None:
        """Lo que ha pasado, en claro; el detalle, en la ayuda."""
        code = getattr(err, "code", "")
        self.c_err.setText(tr(str(err)) if code else tr("No se ha podido instalar."))
        self.c_err.setToolTip(getattr(err, "detail", "") or str(err))
        self.c_err.show()

    def _stop_install(self) -> None:
        self.v.stop_install.set()
        self.c_stop.setEnabled(False)
        self.c_where.setText(tr("Cancelando…"))

    def _what(self) -> None:
        import shell_wiring as SW
        SW.show_modules(self.v.shell, "forms")

    def _again(self) -> None:
        self.v.engine.broken = ""
        self.v.look_engine()
        if self.v.why:
            self.c_err.setText(tr("Comprobado: sigue sin estar en ") + ("%APPDATA%\\PhootFlow\\motores\\occt" if os.name == "nt" else
                                                                                  "~/Library/Application Support/PhootFlow/motores/occt"))
            self.c_err.show()