"""FORMS: los paneles de un ensamblaje (lámina «FormsEnsamblaje», D-264). La misma distribución que una pieza (`forms_panels.Ui`) con lo suyo:
pestañas Piezas · Unir · Choques · Materiales, sus herramientas, «Piezas y uniones» a la derecha, «Añadir pieza» encima del lienzo y la lista de
materiales debajo. Aquí solo se enseña y se pregunta; lo que cambia algo está en `forms_assembly_view.AssemblyView`.
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QSize, QTimer, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QProgressBar, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import render_icons as RI
import qt_gc
import shell_inside_old as OLD
import theme as T
import forms_gear_asm as GQ
import forms_gear_card as GA
import forms_mass_ui as MSU
import forms_section_ui as SCU
import forms_stops_ui as STP
from forms import assembly as A
from forms import mass as MA
from forms import importer as IM
from forms import tree as TR
from forms_assembly_canvas import JOIN, TYPED, AssemblyCanvas
from forms_pictures import plain
from forms_panels import ACCENT, Measure, Ui, button, label, put, tr, written
from ui import FlowLayout

TOOLS = (
    ("Piezas", (("add", "Añadir pieza", "De tus piezas de FORMS, o de un archivo: STEP, IGES, SolidWorks…", "", 1),
                ("copy", "Otra copia", "Otra vez la pieza elegida", "", 1),
                ("gears", "Engranajes", "Una pareja que engrana: cada rueda, una pieza", "", 1))),
    ("Unir", (("fixed", "Fija", "Dos piezas que van siempre juntas, tal como están", "", 1),
              ("faces", "Cara con cara", "Dos caras planas que se tocan, o a la distancia que escribas", "", 1),
              ("axes", "Eje con eje", "Un tornillo en su agujero: los dos ejes en la misma línea", "", 1),
              ("angle", "Ángulo", "Dos caras o dos aristas, con los grados que escribas", "", 1),
              ("gear", "Engrane", "Dos engranajes: encajan y giran juntos", "", 1))),
    ("Colocar", (("move", "Mover", "Tira de una flecha; las uniones se respetan", "", 1),
                 ("rotate", "Girar", "Tira de un aro; las uniones se respetan", "", 1))),
    ("Comprobar", (("clash", "Choques", "Qué piezas se meten una en otra, y cuánto", "", 1),
                   ("section", "Sección", "Abre el montaje por un plano para verlo por dentro. Solo cambia lo que ves", "", 1),
                   ("see", "Transparencia", "Deja ver lo que hay detrás de una pieza", "", 1),
                   ("list", "Lista de materiales", "Una fila por pieza, con todas sus copias", "", 1),
                   ("mass", "Peso y centro", "Lo que pesa, dónde tiene el centro y qué falta por saber", "", 1),
                   ("laser", "Piezas para láser", "El contorno de cada pieza, en bruto o acabada, para VECTOR o DXF", "", 1))),
)
ACTION = {"select": "edit.select", "move": "edit.move", "rotate": "edit.rotate", "add": "asm.add", "copy": "asm.copy", "fixed": "asm.fixed",
          "faces": "asm.faces", "axes": "asm.axes", "angle": "asm.angle", "gear": "asm.gear", "gears": "asm.gears", "clash": "asm.clash", "list": "asm.list", "mass": "asm.mass", "section": "asm.section", "see": "asm.see", "laser": "asm.laser"}
TABS = (("piezas", "Piezas"), ("unir", "Unir"), ("choques", "Choques"), ("materiales", "Materiales"))
JOINT, COPIES, FOLD = (Qt.UserRole + k for k in (1, 2, 3))      # en el árbol: la unión de la fila, las copias que junta y con qué nombre se pliega
MANY = 60                                                      # uniones que se enseñan de una vez
ASK = {"fixed": ("una pieza", "Toca la primera pieza", "Ahora, la otra pieza"),
       "faces": ("una cara", "Toca una cara plana de la primera pieza", "Ahora, una cara plana de la otra pieza"),
       "axes": ("un eje", "Toca algo redondo o una arista de la primera pieza", "Ahora, algo redondo o una arista de la otra pieza"),
       "angle": ("una cara", "Toca una cara o una arista de la primera pieza", "Ahora, una cara o una arista de la otra pieza"),
       "gear": ("una rueda", "Toca un engranaje", "Ahora, el otro engranaje")}
SAY = {"fixed": "Las dos se mueven juntas, tal como están ahora.",
       "faces": "Con 0 mm se tocan. Escribe otra medida y se separan.",
       "axes": "Los dos ejes quedan en la misma línea. La pieza aún puede girar y deslizarse.",
       "angle": "Sin escribir nada se queda el ángulo que tienen ahora.", "gear": GQ.SAY}
CORNER = {"ok": (T.LINE, T.SURFACE), "on": (ACCENT, T.SURFACE), "bad": (T.DANGER, RI.over(T.DANGER, .07)), "warn": (T.WARN, RI.over(T.WARN, .06)),
          "info": (T.EDGE_HOVER, T.SURFACE_2), "good": (T.OK, T.SURFACE)}

QSS = f"""
QFrame#faAdd {{ background: {RI.veil(T.SURFACE, 250)}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QFrame#faFirst {{ background: {RI.veil(T.SURFACE, 240)}; border: 1.5px dashed {T.EDGE_HOVER}; border-radius: 14px; }}
QPushButton#faTab {{ border: 0; border-bottom: 2px solid transparent; border-radius: 0; background: transparent; color: {T.MUTED}; padding: 4px 2px; }}
QPushButton#faTab:checked {{ color: {RI.STRONG}; border-bottom-color: {ACCENT}; font-weight: 700; }}
QPushButton#faLink, QToolButton#faLink {{ border: 0; background: transparent; color: {ACCENT}; padding: 0 2px; min-height: 20px; font-weight: 600; }}
QPushButton#faX {{ border: 0; background: transparent; color: {T.MUTED}; padding: 0; min-width: 20px; max-width: 20px; min-height: 22px; }}
QPushButton#faX:hover {{ color: {RI.STRONG}; }}
QListWidget#faList {{ background: transparent; border: 0; outline: 0; }}
QListWidget#faList::item {{ border: 1px solid {T.LINE}; border-radius: 9px; background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; padding: 5px 0; }}
QListWidget#faList::item:selected {{ border: 2px solid {ACCENT}; }}
QFrame#faTable {{ background: {T.SURFACE}; border-top: 1px solid {T.LINE}; }}
QTableWidget#faRows {{ background: transparent; border: 0; outline: 0; }}
QTableWidget#faRows::item {{ border-top: 1px solid {T.LINE}; padding: 0 12px; }}
QTableWidget#faRows::item:selected {{ background: {T.SURFACE_4}; color: {RI.STRONG}; }}
QTableWidget#faRows QHeaderView::section {{ background: {T.SURFACE}; border: 0; color: {T.MUTED}; padding: 4px 12px; font-size: 11.5px; }}
"""


def build(view) -> "AssemblyUi":
    return AssemblyUi(view)


def dot(color: str) -> QLabel:
    w = QLabel()
    w.setFixedSize(8, 8)
    w.setStyleSheet(f"background: {color}; border-radius: 4px;")
    return w


def card(tone: str = "ok") -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("faCard")
    a, b = CORNER[tone]
    f.setStyleSheet(f"QFrame#faCard {{ border: 1px solid {a}; background: {b}; border-radius: 10px; }}")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 10, 12, 10)
    lay.setSpacing(8)
    return f, lay


def line(*ws) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(8)
    for w in ws:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, tuple):
            h.addWidget(*w)
        else:
            h.addWidget(w)
    return h


def flow(*bs) -> FlowLayout:
    """Botones en fila que bajan de línea si no caben."""
    f = FlowLayout(spacing=8)
    for b in bs:
        f.addWidget(b)
    return f


class Adder(QFrame):
    """«Añadir pieza»: tus piezas de FORMS con su dibujo, o un archivo; y qué cuerpo entra si el archivo trae varios."""

    def __init__(self, ui):
        super().__init__(ui.viewer)
        self.ui, self.v = ui, ui.v
        self.setObjectName("faAdd")
        OLD.wear(self, "forms")                               # con el marco nuevo, su letra, sus medidas y el color de FORMS
        self.pics = self.v.host.pictures                      # van aparte: no tienen la ventana ocupada
        self.pics.ready.connect(self._put)
        self.look: tuple | None = None                        # (ruta, lo que trae) mientras se elige un cuerpo
        self.rows: list[dict] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lay.addWidget(label("Añadir pieza", "fmTitle", False))
        self.b_forms = button("Tus piezas de FORMS", self.open, name="faTab")
        self.b_file = button("Un archivo de otro programa…", self.file, name="faTab")
        self.b_hard = button("Tornillería…", self.hardware, name="faTab")
        for b in (self.b_forms, self.b_file, self.b_hard):
            b.setCheckable(True)
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(b.text()) + 26)      # en negrita, elegida, ocupa más
        lay.addLayout(flow(self.b_forms, self.b_file, self.b_hard))
        self.head = label("", "fmBody")
        lay.addWidget(self.head)
        self.list = QListWidget()
        self.list.setObjectName("faList")
        self.list.setMovement(QListWidget.Static)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setWordWrap(True)
        self.list.setSpacing(3)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemDoubleClicked.connect(lambda _i: self.add())
        self.list.currentRowChanged.connect(self._row)
        lay.addWidget(self.list, 1)
        import forms_hardware_ui as FHW
        self.hard = FHW.Picker()
        self.hard.hide()
        lay.addWidget(self.hard, 1)
        self.foot = label("La pieza se enlaza: la original no cambia. Si más adelante la cambias, aquí te avisa.")
        lay.addWidget(self.foot)
        self.ok = button("Añadir", self.add, primary=True)
        self.hard.changed = lambda: self._row(0)
        lay.addLayout(line(None, button("Cancelar", self.shut), self.ok))
        self.hide()

    def hardware(self) -> None:
        """Tornillos, tuercas y rodamientos, por medida."""
        self.look = None
        self.pics.want([])
        self.head.setText("")
        self._show(True)
        self._row(0)

    def open(self) -> None:
        self.look = None
        self.rows = self.v.pieces()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setMovement(QListWidget.Static)
        self.list.setIconSize(QSize(112, 74))
        self._fill([(r["name"], tr("otra copia") if r["here"] else "") for r in self.rows])
        self.head.setText("" if self.rows else tr("Aún no tienes piezas con volumen. Dibuja una en FORMS, o trae un archivo de otro programa."))
        for r in self.rows:
            if self.pics.of(r):
                self._put(r["id"], self.pics.of(r))
        self._show()
        self.pics.want(self.rows)

    def file(self) -> None:
        self._marks()
        p = self.v._open_path(tr("Qué archivo quieres traer"), f"{IM.programs()} ({IM.masks()})")
        if p:
            self.hide()
            self.v.add_file(p)

    def choose(self, path: str, look: dict) -> None:
        """El archivo trae varios cuerpos."""
        self.look = (path, look)
        n = len(look["bodies"])
        self.head.setText(f"<b>«{os.path.basename(path)}»</b> " + tr("trae {} cuerpos: elige cuál entra").format(n))
        self.list.setViewMode(QListWidget.ListMode)
        self.list.setIconSize(QSize(16, 16))
        self._fill([(IM.describe(b, k), "") for k, b in enumerate(look["bodies"])])
        for k in range(n):
            self.list.item(k).setIcon(RI.icon("asm_add", ACCENT, 16))
        self._show()

    def _fill(self, texts) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for name, under in texts:
            it = QListWidgetItem(name + (f"\n{under}" if under else ""))
            if self.look is None:
                it.setSizeHint(QSize(129, 172))
                it.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.list.setCurrentRow(0 if texts else -1)
        self._row(self.list.currentRow())

    def _show(self, hard: bool = False) -> None:
        self.hard.setVisible(hard)
        self.list.setVisible(not hard)
        self._marks()
        self.head.setVisible(bool(self.head.text()))
        self.show()
        self.raise_()
        self.ui.place()
        self.ui.empty_show()
        (self.hard.kind if hard else self.list).setFocus()

    def _marks(self) -> None:
        put(self.b_forms, self.look is None and self.hard.isHidden())
        put(self.b_hard, not self.hard.isHidden())
        put(self.b_file, self.look is not None)

    def _row(self, i: int) -> None:
        if not self.hard.isHidden():
            self.ok.setEnabled(self.hard.picked() is not None)
            self.ok.setText(tr("Añadir"))
            return
        self.ok.setEnabled(i >= 0)
        name = "" if i < 0 else self.look[1]["bodies"][i]["name"] or f"Cuerpo {i + 1}" if self.look else self.rows[i]["name"]
        self.ok.setText(tr("Añadir") + (f" «{name if len(name) < 24 else name[:23] + '…'}»" if name else ""))

    def add(self) -> None:
        if not self.hard.isHidden():
            got = self.hard.picked()
            if got and not self.v.busy:
                self.hide()
                self.v.add_hardware(*got)
            return
        i = self.list.currentRow()
        if i < 0 or self.v.busy:
            return
        look, self.look = self.look, None
        self.hide()
        if look:
            self.v.add_body(look[0], look[1], i)
        else:
            self.v.add_form(self.rows[i]["id"])

    def shut(self) -> None:
        self.hide()
        self.look = None
        self.pics.want([])
        if self.v.tool == "add":
            self.v.set_tool("select")

    def _put(self, fid: str, pic: dict) -> None:
        if self.look is not None:
            return
        for k, r in enumerate(self.rows):
            it = self.list.item(k)
            if r["id"] == fid and it is not None:
                it.setIcon(plain(pic["pixmap"]) if not pic["pixmap"].isNull() else QIcon())
                if not r["here"]:
                    it.setText(r["name"] + "\n" + (size_text(pic["size"]) if pic["size"] else tr("no se puede medir")))


def size_text(size) -> str:
    from forms_assembly_view import size_text as f
    return f(size)


class AssemblyUi(Ui):
    Viewer = AssemblyCanvas
    PANEL = ("asm", "Piezas y uniones")
    GROUPS = TOOLS
    INFO = {k: (n, tip, key, ok) for _g, ts in TOOLS for k, n, tip, key, ok in ts} | {"select": ("Elegir", "Clic elige una pieza. El botón central o el derecho giran la vista", "V", 1)}
    THREADS_ON = False                                       # las de un ensamblaje van siempre simplificadas
    ICONS = {k: "asm_" + k for k in ("add", "copy", "fixed", "faces", "axes", "angle", "clash", "list")} | {"gears": "gear"}      # «mass» es el mismo en los dos

    def __init__(self, v):
        super().__init__(v)
        v.setStyleSheet(v.styleSheet() + QSS)

    @staticmethod
    def action_of(k: str) -> str | None:
        return ACTION.get(k)

    # --- arriba
    def _context(self) -> QFrame:
        f = QFrame()
        f.setObjectName("fmCtx")
        f.setFixedHeight(52)
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 0, 12, 0)
        h.setSpacing(8)
        h.addWidget(label("ENSAMBLAJE", "fmLbl", False))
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
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, k=k: (self.v.set_tab(k), self._tabs()))
            s.addWidget(b)
            self.tabs[k] = b
        h.addWidget(seg)
        self.hint = label("", "fmHint", False)
        self.hint.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.hint.setMinimumWidth(1)                          # si no cabe se corta: nunca ensancha la ventana
        h.addWidget(self.hint, 1)
        self.main = button("Unir", self._main, primary=True)
        h.addWidget(self.main)
        self.name = QToolButton()
        self.name.setObjectName("fmBtn")
        self.name.setPopupMode(QToolButton.InstantPopup)
        self.name.setToolTip(tr("El ensamblaje abierto: nombre, deshacer y versiones"))
        m = QMenu(self.name)
        m.aboutToShow.connect(lambda: self.fill_file(m))
        self.name.setMenu(m)
        h.addWidget(self.name)
        return f

    def _main(self) -> None:
        if self.v.tool in JOIN:
            self.v._did("join", None)
        elif self.v.tab == "choques":
            self.v.search()

    def fill_file(self, m: QMenu) -> None:
        v = self.v
        m.clear()
        h = v.host
        m.addAction(tr("Nueva pieza") + "\tCtrl+N", h.new_doc)
        m.addAction(tr("Nuevo ensamblaje"), h.new_assembly)
        m.addAction(tr("Abrir…"), h.open_dialog)
        m.addAction(tr("Cambiar el nombre…"), v.rename)
        m.addSeparator()
        m.addAction(tr("Deshacer") + "\tCtrl+Z", v.undo)
        m.addAction(tr("Rehacer") + "\tCtrl+Y", v.redo)
        m.addSeparator()
        m.addAction(tr("Guardar") + "\tCtrl+S", lambda: v.save_now(True))
        m.addAction(tr("Guardar en una carpeta…") + "\tCtrl+Mayús+S", v.save_as)
        m.addAction(tr("Guardar para otros programas…") + "\tCtrl+E", v.export_dialog)
        m.addSeparator()
        m.addAction(tr("Llevar a RENDER"), v.to_render)
        m.addAction(tr("Llevar a IMPRESIÓN 3D"), v.to_print)
        m.addAction(tr("Pasar a SCULPT"), v.to_sculpt)
        m.addSeparator()
        old = m.addMenu(tr("Volver a una versión"))
        for r in v.versions()[:15]:
            when = time.strftime("%d/%m · %H:%M", time.localtime(r["when"]))
            old.addAction(when + (f" · {r['label']}" if r["label"] else ""), lambda p=r["path"]: v.restore(p))
        old.setEnabled(not old.isEmpty())

    def options(self) -> None:
        """La pista de la derecha y el botón principal."""
        v = self.v
        joining, tone = v.tool in JOIN, T.MUTED
        say, main = "", ""
        if joining:
            j = v.j
            say, main = "Toca las dos piezas" if v.tool in ("fixed", "gear") else "Toca una cara de cada pieza" if v.tool == "faces" else "Toca un sitio de cada pieza", "Unir"
            if j["note"]:
                say, tone = j["note"], T.WARN
        elif v.tab == "piezas":
            n = len(self._troubles())
            if not v.doc["copies"]:
                say = "Añade la primera pieza"
            elif v.tool == "gears":
                say = "Elige la pareja y sus dientes"
            elif v.tool == "add":
                say = "Elige la pieza que quieres traer"
            elif n:
                say = "Una pieza necesita que la mires" if n == 1 else f"{n} piezas necesitan que las mires"
            elif not v.sel:
                say = "Elige una pieza"
        elif v.tab == "unir":
            say = "Elige una pieza para ver qué le queda libre"
        elif v.tab == "choques":
            say, main = "Se buscan cuando tú lo pides", "Volver a buscar" if v.hits else "Buscar choques"
        elif v.tab == "materiales":
            say = "Toca una pieza para ver lo que pesa ella sola" if v.tool == "mass" else "" if v.tool == "laser" else "Toca una fila para verla en el montaje"
        self.hint.setText(tr(say))
        self.hint.setToolTip(tr(say))
        self.hint.setStyleSheet(f"color: {tone};")
        self.main.setVisible(bool(main))
        self.main.setText(tr(main))
        self.main.setEnabled(not v.busy and (all(v.j["ends"]) if joining else True))

    def _tabs(self) -> None:
        for k, b in self.tabs.items():
            put(b, k == self.v.tab)

    def _tool(self, tool: str) -> None:
        for k, b in self.tool_btn.items():
            put(b, k == ("add" if not self.v.doc["copies"] else tool))      # sin piezas, lo primero es añadir una
        self._tabs()
        if tool != "add" and not self.adder.isHidden():
            self.adder.hide()
        self.options()
        self.empty_show()

    # --- lo que flota
    def _floats(self) -> None:
        super()._floats()
        self.adder = Adder(self)
        self.table = self._table()
        self.mid.insertWidget(1, self.table)
        import forms_laser_view as FLV
        self.laser = FLV.LaserDesk(self)                       # «Piezas para láser»: el contorno al lado del montaje y su tabla debajo
        self.mid.removeWidget(self.viewer)
        row = QHBoxLayout()
        row.setSpacing(0)
        row.addWidget(self.viewer, 5)
        row.addWidget(self.laser.pane, 4)
        self.mid.insertLayout(0, row, 1)
        self.mid.insertWidget(2, self.laser.list)
        self.right.layout().insertWidget(1, self.laser.panel, 1)

    def _bottom(self) -> QFrame:
        f = super()._bottom()
        self.th_btn.hide()                                    # las roscas de un ensamblaje van siempre simplificadas
        return f

    def threads(self) -> None:
        pass

    def _magnet(self) -> None:
        self.magnet.setText(tr("Imán" if self.viewer.magnet else "Imán apagado"))
        put(self.magnet, self.viewer.magnet)

    def _empty(self, host) -> QFrame:
        v = self.v
        f = QFrame(host)
        f.setObjectName("faFirst")
        f.setFixedWidth(480)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(RI.pixmap("asm_add", 40, ACCENT))
        lay.addWidget(ic, 0, Qt.AlignHCenter)
        lay.addWidget(label("Añade la primera pieza", "fmTitle", False), 0, Qt.AlignHCenter)
        t = label("Se queda quieta y las demás se colocan respecto a ella. Empieza por la más grande: la caja, no el tornillo.")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        lay.addLayout(line(None, button("De tus piezas de FORMS…", lambda: v.set_tool("add"), primary=True),
                           button("Un archivo de otro programa…", lambda: self.adder.file()), None))
        d = label("O suelta aquí una pieza o un archivo", wrap=False)
        d.setAlignment(Qt.AlignCenter)
        lay.addWidget(d)
        return f

    def empty_show(self) -> None:
        self.empty.setVisible(not self.v.doc["copies"] and self.adder.isHidden() and not self.v.busy)
        self.place()

    def place(self) -> None:
        super().place()
        a = getattr(self, "adder", None)
        if a is not None and not a.isHidden():
            w, h = self.viewer.width(), self.viewer.height()
            a.setGeometry(max(8, w - 470), 12, min(450, w - 16), min(440, h - 24))

    def working(self, text: str) -> None:
        super().working(text)
        if getattr(self, "p_lay", None) is not None and self.v.tab == "choques":
            self.busy.hide()
            self._late.stop()                                 # en «Choques» el progreso va en su panel
            self.sync()
        self.options()

    def _progress(self, v: float, text: str) -> None:
        super()._progress(v, text)
        bar = getattr(self, "c_bar", None)
        if bar is not None and self.v.busy:
            bar.setRange(0, 100)
            bar.setValue(round(100 * v))

    # --- debajo del lienzo
    def _table(self) -> QFrame:
        f = QFrame()
        f.setObjectName("faTable")
        f.setFixedHeight(262)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(2, 8, 2, 0)
        lay.setSpacing(4)
        self.t_head = label("", "fmHint", False)
        box = line(label("Lista de materiales", "fmTitle", False), self.t_head, None)
        box.setContentsMargins(12, 0, 12, 0)
        self.t_total = label("", "fmBody", False)
        box.addWidget(self.t_total)
        lay.addLayout(box)
        t = self.rows = QTableWidget(0, 6)
        t.setObjectName("faRows")
        t.cellClicked.connect(self._cell)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(38)
        t.setShowGrid(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setMinimumWidth(1)
        h = t.horizontalHeader()
        h.setHighlightSections(False)
        t.itemSelectionChanged.connect(self._row_picked)
        t.setAccessibleName(tr("Lista de materiales"))
        lay.addWidget(t, 1)
        f.hide()
        return f

    def _cell(self, row: int, col: int) -> None:
        """«Falta · Poner…»"""
        it = self.rows.item(row, col)
        if it is not None and it.data(Qt.UserRole + 1):
            MSU.AssemblyAct(self.v, None).material([self.rows.item(row, 0).data(Qt.UserRole)])

    def _row_picked(self) -> None:
        rows = self.rows.selectionModel().selectedRows()
        if rows:
            pid = self.rows.item(rows[0].row(), 0).data(Qt.UserRole)
            self.v.select([c["id"] for c in self.v.doc["copies"] if c["part"] == pid])

    def _fill_table(self) -> None:
        on = self.v.tab == "materiales" and self.v.tool != "laser"
        if on != (not self.table.isHidden()):
            self.table.setVisible(on)
        if not on:
            return
        t, rows = self.rows, self.v.got["rows"]
        t.blockSignals(True)
        t.clearSelection()
        t.setRowCount(len(rows))
        mass = MSU.whole(self.v)
        rows, mass_of = MA.in_materials(rows, mass), {x["part"]: x for x in mass.rows}
        weigh = self.v.tool == "mass"
        heads = ("Pieza", "Cuántas", "Material", "Peso", "De una", "De todas") if weigh else ("Pieza", "Cantidad", "Medidas (x × y × z)", "Volumen", "Material", "Peso de todas", "De dónde sale")
        right, wide = (1, 4, 5) if weigh else (1, 3, 5), (0, 2) if weigh else (0, 2, 6)
        t.setColumnCount(len(heads))
        t.setHorizontalHeaderLabels([tr(x) for x in heads])
        for k in range(len(heads)):
            t.horizontalHeaderItem(k).setTextAlignment((Qt.AlignRight if k in right else Qt.AlignLeft) | Qt.AlignVCenter)
            t.horizontalHeader().setSectionResizeMode(k, QHeaderView.Stretch if k in wide else QHeaderView.ResizeToContents)
        welded = {k for k, p in self.v.got["recipes"].items() if p.get("weld")}
        for k, r in enumerate(rows):
            pm = QPixmap(14, 14)
            pm.fill(QColor(r["color"]))
            x = mass_of.get(r["part"]) or {}
            mat = x.get("material") or r["material"]
            lack = r["each"] is None and r["by"] != "hand" and not mat and r["part"] not in welded
            how = "A mano" if r["by"] == "hand" else "Calculado" if r["each"] is not None else "Sin calcular"
            if weigh:
                cells = (r["name"], str(r["count"]), tr("Falta · Poner…") if lack else tr(mat) if mat else "—", tr(how), MSU.kg(r["each"]), MSU.kg(r["kg"]))
            else:
                cells = (r["name"], str(r["count"]), size_text(r["size"]) if r["size"] else tr("Sin medidas: no se ha podido calcular"),
                     A._volume(r["volume"]) if r["volume"] is not None else "—", tr(mat) if mat else tr("Sin decir"), MSU.kg(r["kg"]), r["origin"])
            warn = r["each"] is None if weigh else not r["size"]
            for c, x in enumerate(cells):
                it = QTableWidgetItem(x)
                it.setTextAlignment((Qt.AlignRight if c in right else Qt.AlignLeft) | Qt.AlignVCenter)
                it.setToolTip(r["error"] if c == 2 and r["error"] else tr("Clic para elegirlo") if weigh and c == 2 and lack else x)
                it.setData(Qt.UserRole + 1, weigh and c == 2 and lack)
                if c == 0:
                    it.setIcon(plain(pm))
                    it.setData(Qt.UserRole, r["part"])
                it.setForeground(QColor(T.WARN if c == 2 and warn else RI.STRONG if c < 2 else T.MUTED if c == (3 if weigh else 6) else T.TEXT_SOFT))
                t.setItem(k, c, it)
            if set(self.v.sel) == {c["id"] for c in self.v.doc["copies"] if c["part"] == r["part"]}:
                t.selectRow(k)
        t.blockSignals(False)
        n, m = len(rows), sum(r["count"] for r in rows)
        total = (tr("Total parcial") if mass.partial else tr("Total")) + " · " + MSU.kg(mass.kg) if mass.kg is not None else tr("Sin peso: faltan los materiales") if rows else ""
        self.t_total.setText(total)
        self.t_total.setStyleSheet(f"color: {T.WARN if mass.partial else RI.STRONG}; font-weight: 700;")
        self.t_head.setText(f"{n} {tr('pieza distinta' if n == 1 else 'piezas distintas')} · {m} {tr('en total')}")

    # --- derecha
    def _right(self) -> None:
        lay = QVBoxLayout(self.right)
        lay.setContentsMargins(14, 12, 12, 10)
        lay.setSpacing(6)
        self.title = label("", "fmTitle")
        lay.addLayout(line((self.title, 1), self.folds[0].header()))
        self.cap = QWidget()
        h = line(label("PIEZAS", "fmLbl", False), None, button("＋ " + tr("Añadir"), lambda: self.v.set_tool("add"), name="faLink"))
        h.setContentsMargins(0, 0, 0, 0)
        self.cap.setLayout(h)
        lay.addWidget(self.cap)
        t = self.tree = QTreeWidget()
        t.setObjectName("fmTree")
        t.setColumnCount(2)
        t.setHeaderHidden(True)
        t.setRootIsDecorated(False)
        t.setIndentation(14)
        t.setIconSize(QSize(16, 16))
        self.shut_rows: set[str] = set()                       # copias o uniones plegadas
        for sig, shut in ((t.itemCollapsed, True), (t.itemExpanded, False)):
            sig.connect(lambda it, shut=shut: (self._folded(it.data(0, FOLD), shut)))
        t.setUniformRowHeights(True)
        t.setSelectionMode(QAbstractItemView.ExtendedSelection)
        t.header().setStretchLastSection(False)
        t.header().setSectionResizeMode(0, QHeaderView.Stretch)
        t.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(self._tree_menu)
        t.itemSelectionChanged.connect(self._tree_picked)
        t.itemDoubleClicked.connect(lambda i, _c: i.data(0, Qt.UserRole) and QTimer.singleShot(0, self, lambda k=i.data(0, Qt.UserRole): self.v.edit_here(k)))
        t.setAccessibleName(tr("Piezas del ensamblaje"))
        lay.addWidget(t)
        area = self.area = QScrollArea()
        area.setObjectName("fmScroll")
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.props = QWidget()
        self.props.setObjectName("fmTools")
        self.p_lay = QVBoxLayout(self.props)
        self.p_lay.setContentsMargins(0, 4, 4, 0)
        self.p_lay.setSpacing(7)
        area.setWidget(self.props)
        lay.addWidget(area, 1)
        self.fields: dict[str, QLineEdit] = {}
        self.c_bar = None

    def _chosen(self, *_a) -> None:
        pass                                                  # lo elegido lo dice `did`

    def _folded(self, key: str, shut: bool) -> None:
        if key:
            (self.shut_rows.add if shut else self.shut_rows.discard)(key)
            self._tree_high()

    def _tree_picked(self) -> None:
        """Una copia, todas las de una pieza o una unión."""
        its = self.tree.selectedItems()
        js = [i.data(0, JOINT) for i in its if i.data(0, JOINT)]
        ids = [k for i in its for k in ([i.data(0, Qt.UserRole)] if i.data(0, Qt.UserRole) else i.data(0, COPIES) or [])]
        if js and not ids:
            QTimer.singleShot(0, self, lambda: self._pick_joint(js[-1]))
        elif ids or not its:
            want = list(dict.fromkeys(ids))
            QTimer.singleShot(0, self, lambda: self.v.select([k for k in want if any(c["id"] == k for c in self.v.doc["copies"])]))      # rehace el árbol: no mientras Qt elige la fila

    def _pick_joint(self, jid: str) -> None:
        if any(j["id"] == jid for j in self.v.doc["joints"]):
            if self.v.tab != "unir":
                self.v.set_tab("unir")
            self.v.select([], jid)

    def _joint_menu(self, jid: str) -> QMenu:
        m = QMenu(self.tree)
        m.addAction(tr("Quitar esta unión"), lambda: self.v.remove_joint(jid))
        return m

    def _tree_menu(self, pos) -> None:
        it = self.tree.itemAt(pos)
        if it is not None and it.data(0, JOINT):
            self._joint_menu(it.data(0, JOINT)).exec(self.tree.viewport().mapToGlobal(pos))
        elif it is not None and it.data(0, Qt.UserRole):
            self.copy_menu(it.data(0, Qt.UserRole)).exec(self.tree.viewport().mapToGlobal(pos))

    def copy_menu(self, cid: str) -> QMenu:
        v, m = self.v, QMenu(self.tree)
        c = A.item(v.doc, "copies", cid)
        m.addAction(tr("Editar aquí") + "\t" + tr("doble clic"), lambda: v.edit_here(cid))
        m.addAction(tr("Soltar" if c.get("fixed") else "Dejar quieta"), lambda: v.hold(cid))
        m.addAction(tr("Otra copia"), lambda: v.another(cid))
        if (A.item(v.doc, "parts", c["part"]).get("link") or {}).get("kind") == "form":
            m.addAction(tr("Abrir en FORMS"), lambda: v.open_part(c["part"]))
        m.addSeparator()
        m.addAction(tr("Quitar") + "\tSupr", lambda: (v.select([cid]), v.remove()))
        return m

    def sync(self) -> None:
        self._doc()
        v = self.v
        on = v.tool == "mass" and bool(v.doc["copies"])
        self.title.setText(tr("Peso y centro" if on else "Choques" if v.tab == "choques" else "Piezas y uniones"))
        laser = v.tool == "laser" and bool(v.doc["copies"])
        self.area.setVisible(not laser)
        on = on or laser
        self.cap.setVisible(v.tab != "choques" and not on)
        self.tree.setVisible(v.tab != "choques" and not on and bool(v.doc["copies"]))
        for k, b in self.tool_btn.items():
            put(b, k == ("add" if not v.doc["copies"] else v.tool))
        self._tabs()
        self.options()
        self._fill_tree()
        self._fill_table()
        keep = self._typing()
        self._clear()
        self.c_bar = None
        on = on and not laser
        m = MSU.of_assembly(v) if on else None
        self.viewer.balance = MSU.mark(m, v.mass["mark"])
        self.viewer.update()
        if v.got["trouble"]:
            self._text(v.got["trouble"], "bad")
        if v.after and not on and v.tool not in JOIN:
            import forms_inplace_view as FIV
            FIV.fill(self)
        if on:
            MSU.fill(self, m, MSU.AssemblyAct(v, m))
        elif v.tool in (SCU.TOOL, SCU.SEE):
            self._head("VISTA EN SECCIÓN" if v.tool == SCU.TOOL else "TRANSPARENCIA")
            (SCU.fill if v.tool == SCU.TOOL else SCU.fill_see)(self)
        elif v.tab == "choques":
            self._clashes()
        elif v.tool in JOIN:
            self._joining()
        elif v.tab == "materiales":
            self._about_list()
        elif v.tab == "unir":
            self._free()
            self._joints()
        elif v.tool == GQ.TOOL:
            self._head("ENGRANAJES")
            GA.fill(self, v.gr)
        elif not v.doc["copies"]:
            self.p_lay.addWidget(label("Todavía no hay ninguna."))
            self._head("UNIONES")
            self.p_lay.addWidget(label("Harán falta al menos dos piezas."))
            if v.fresh:
                self._text("Se guarda solo en cuanto añades la primera pieza. Si lo dejas vacío, no queda nada en la lista.", "info")
        else:
            self._piece()
            self._warnings()
            self._joints()
            STP.poses(self)
        for w in qt_gc.widgets(self.p_lay):                   # ya, y no en la vuelta siguiente: se puede seguir escribiendo
            w.setVisible(not (w.property("mass_hidden") or w.property("shut")))
        self.p_lay.addStretch(1)
        self._type_on(keep)
        self._magnet()
        self._camera()
        self.empty_show()
        self.laser.tool()
        self.laser.look()

    # el panel se rehace entero: lo que se esté escribiendo sigue como estaba
    def _clear(self) -> None:
        for e in self.fields.values():
            e.blockSignals(True)                              # dejar de verse no es haber terminado de escribir
        self.fields = {}
        while self.p_lay.count():
            it = self.p_lay.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
                w.deleteLater()

    def _typing(self) -> tuple | None:
        for k, e in self.fields.items():
            if e.hasFocus():
                return k, e.text(), e.cursorPosition(), e.selectionStart(), len(e.selectedText())
        return None

    def _type_on(self, keep) -> None:
        e = self.fields.get(keep[0]) if keep else None
        if e is not None:
            e.setText(keep[1])
            e.setFocus()
            e.setCursorPosition(keep[2])
            if keep[4]:
                e.setSelection(keep[3], keep[4])

    def _head(self, text: str, right: str = "") -> None:
        w = QWidget()
        h = line(label(text, "fmLbl", False), None, label(right, "fmHint", False))
        h.setContentsMargins(0, 6, 0, 0)
        w.setLayout(h)
        self.p_lay.addWidget(w)

    def _text(self, text: str, tone: str, *buttons) -> QVBoxLayout:
        f, lay = card(tone)
        lay.addWidget(label(text, "fmBody"))
        if buttons:
            lay.addLayout(flow(*buttons))
        self.p_lay.addWidget(f)
        return lay

    def _fill_tree(self) -> None:
        t, v = self.tree, self.v
        of = {p["id"]: p for p in v.doc["parts"]}
        names = v.names
        t.blockSignals(True)
        t.clear()
        say = {"changed": ("ha cambiado", T.WARN), "missing": ("falta el archivo", T.WARN), "damaged": ("no se puede leer", T.DANGER)}
        heads, now = {}, None

        def head(text, note, key, name="component"):
            it = QTreeWidgetItem([text, note])
            it.setIcon(0, plain(RI.pixmap(name, 16, ACCENT)))
            it.setForeground(1, QColor(T.MUTED))
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            it.setData(0, FOLD, key)
            t.addTopLevelItem(it)
            return it
        same = dict(TR.copies(v.doc))
        for c in sorted(v.doc["copies"], key=lambda c: list(same).index(c["part"])):
            mine = same[c["part"]]
            if len(mine) > 1 and c["part"] not in heads:       # las copias iguales, juntas
                heads[c["part"]] = head(of[c["part"]]["name"], tr("{} copias").format(len(mine)), c["part"])
                heads[c["part"]].setData(0, COPIES, mine)
            st = v.got["states"].get(c["part"], "ok")
            text, col = say.get(st, ("quieta" if c.get("fixed") else "", T.MUTED))
            if st == "missing" and (of[c["part"]].get("link") or {}).get("kind") == "form":
                text = "falta la pieza"
            it = QTreeWidgetItem([names[c["id"]], tr(text)])
            it.setData(0, Qt.UserRole, c["id"])
            it.setIcon(0, plain(RI.pixmap("component", 16, ACCENT)))
            it.setForeground(1, QColor(col))
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            it.setToolTip(0, names[c["id"]])
            if c.get("fixed"):
                it.setIcon(1, plain(RI.pixmap("asm_pin", 16, ACCENT)))
                it.setToolTip(1, tr("Quieta: las demás se colocan respecto a ella"))
            up = heads.get(c["part"])
            up.addChild(it) if up else t.addTopLevelItem(it)
            it.setSelected(c["id"] in v.sel)
            now = it if v.sel and c["id"] == v.sel[-1] else now
        for k, it in heads.items():
            it.setExpanded(k not in self.shut_rows or any(x in v.sel for x in same[k]))
        js = v.doc["joints"]
        if js:                                                 # y las uniones, dentro
            r, kinds = v.got["report"], A.joint_names(v.doc)
            up = head(tr("Uniones"), str(len(js)), "joints", "asm_faces")
            for j in js:
                it = QTreeWidgetItem([f"{names[j['a']['copy']]} {tr('y')} {names[j['b']['copy']]}", self._joint_note(j, r)])
                it.setData(0, JOINT, j["id"])
                it.setForeground(1, QColor(T.DANGER if j["id"] in r.failed else T.MUTED))
                it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                it.setToolTip(0, r.failed.get(j["id"]) or kinds[j["id"]])
                up.addChild(it)
                it.setSelected(j["id"] == v.joint)
                now = it if j["id"] == v.joint else now
            up.setExpanded("joints" not in self.shut_rows or bool(v.joint))
        t.setRootIsDecorated(bool(heads or js))                # las flechas de plegar, solo si hay algo que plegar
        self._tree_high()
        if now:
            t.scrollToItem(now)
        t.blockSignals(False)

    def _tree_high(self) -> None:
        """Alto para lo desplegado, hasta diez filas."""
        t = self.tree
        tops = [t.topLevelItem(k) for k in range(t.topLevelItemCount())]
        n = sum(1 + (it.childCount() if it.isExpanded() else 0) for it in tops)
        t.setFixedHeight(max(1, min(10, n)) * 32 + 6)

    def worth(self, v) -> str:
        v = v.get("expr", v.get("value")) if isinstance(v, dict) else v
        return written(v) if not isinstance(v, str) else self.reads(v) or v

    def _joint_note(self, j: dict, r) -> str:
        if j["id"] in r.failed:
            return tr("no se cumple")
        if j["type"] == "fixed":
            return tr("fija")
        if j["type"] == "gear":
            return tr("engrane")
        key = A.VALUE.get(j["type"])
        return (key and self.worth(j.get(key))) + (" mm" if key == "distance" else "°") if key else tr("eje")

    # --- la pieza elegida y sus avisos
    def _piece(self) -> None:
        v = self.v
        if len(v.sel) != 1:
            if len(v.sel) > 1:
                self._text(f"{len(v.sel)} {tr('piezas elegidas')}", "ok", button("Quitar", v.remove, "Supr"))
            return
        cid = v.sel[0]
        c = A.item(v.doc, "copies", cid)
        self._head(v.names[cid].upper())
        if v.is_wheel(cid) and cid in v.a.train().copies:
            say = ("Su eje está quieto. " if c.get("fixed") else "") + ("Con «Mover» avanza y gira la rueda que engrana con ella." if v.gear_kind(next(k for k in v.gear_solved() if k.startswith(cid + "/"))) == "rack"
                                                                       else "Con «Girar» giran también las que engranan con ella.")
        elif c.get("fixed"):
            say = "La primera pieza se queda quieta y las demás se colocan respecto a ella." if c is v.doc["copies"][0] else "Está quieta: las demás se colocan respecto a ella."
        else:
            f = v.got["report"].free.get(cid)
            say = f["text"] + "." if f else "Se mueve con «Mover» y «Girar», o al unirla."
        bs = [button("Editar aquí", lambda: v.edit_here(cid), "La cambia en su sitio, viendo las demás. También con doble clic", not v.after),
              button("Soltar" if c.get("fixed") else "Dejar quieta", lambda: v.hold(cid)), button("Otra copia", lambda: v.another(cid))]
        if (A.item(v.doc, "parts", c["part"]).get("link") or {}).get("kind") == "form":
            bs.append(button("Abrir en FORMS", lambda: v.open_part(c["part"]), "Para volver aquí, «Abrir…» en el menú del nombre"))
        self._text(say, "ok", *bs)

    def _troubles(self) -> list[tuple[str, str]]:
        have = {c["part"] for c in self.v.doc["copies"]}
        return [(k, st) for k, st in self.v.got["states"].items() if st != "ok" and k in have]

    def _warnings(self) -> None:
        v, bad = self.v, self._troubles()
        errors = {k: e for k, e in v.got["errors"].items() if k not in dict(bad)}
        have = {c["part"]: c["id"] for c in reversed(v.doc["copies"])}
        stopped = {k: x for k, x in v.got["stopped"].items() if k in have}
        if not bad and not errors and not stopped:
            return
        n = len({*dict(bad), *errors, *stopped})
        self._head("AVISOS", f"{n} {tr('pieza' if n == 1 else 'piezas')}")
        for pid, st in bad:
            form = A.item(v.doc, "parts", pid)["link"]["kind"] == "form"
            see = button("Abrir en FORMS", lambda pid=pid: v.open_part(pid))
            if st == "changed":
                bs = [button("Actualizar", lambda pid=pid: v.refresh(pid), primary=True)] + [see] * form
            else:
                bs = [see] if form and st == "damaged" else [] if form else [button("Buscar…" if st == "missing" else "Buscar otra…", lambda pid=pid: v.find_part(pid))]
            self._text(A.say_state(v.doc, pid, st), "bad" if st == "damaged" else "warn", *bs)
        for e in errors.values():
            self._text(e, "bad")
        import forms_inplace_view as FIV
        for pid, fs in stopped.items():
            say = f"«{A.item(v.doc, 'parts', pid)['name']}»: " + FIV.stopped(v.got["recipes"][pid], fs)
            self._text(say, "bad", button("Editar aquí", lambda k=have[pid]: v.edit_here(k), "Para arreglarla o quitarla"))

    # --- lo que queda libre y las uniones
    def _free(self) -> None:
        v, f = self.v, self.v.free_of()
        if f is None:
            return
        self._head("QUÉ QUEDA LIBRE")
        t = f["text"]
        self._text(f"«{v.names[v.sel[0]]}»: {t[0].lower()}{t[1:]}.", "info").addWidget(label("Es información, no un fallo."))

    def _joints(self) -> None:
        v, r = self.v, self.v.got["report"]
        js = sorted(v.doc["joints"], key=lambda j: j["id"] not in r.failed)
        bad = len(r.failed)
        self.stops = {}
        self._head("UNIONES", " · ".join([str(len(js))] * bool(js) + ([tr("una no se cumple") if bad == 1 else f"{bad} {tr('no se cumplen')}"] if bad else [])))
        if not js:
            self.p_lay.addWidget(label("Aún no hay ninguna. Añade otra pieza y elige cómo se unen." if len(v.doc["copies"]) < 2
                                       else "Aún no hay ninguna. Elige cómo se unen dos piezas."))
            return
        js = [j for j in js if j["id"] in r.failed or j["id"] == v.joint or {j["a"]["copy"], j["b"]["copy"]} & set(v.sel)]      # las demás, en el árbol
        if not js:
            self.p_lay.addWidget(label("Elige una en el árbol para cambiar su medida."))
        more = len(js) - MANY
        names = A.joint_names(v.doc)
        for j in js[:MANY]:
            self._joint(j, names, r)
        if more > 0:
            self.p_lay.addWidget(label(tr("Hay {} más: están en el árbol, en «Uniones».").format(more)))

    def _joint(self, j: dict, names: dict, r) -> None:
        v, jid = self.v, j["id"]
        bad = jid in r.failed
        f = QFrame()
        f.setObjectName("faJoint")
        on = v.joint == jid
        f.setStyleSheet(f"QFrame#faJoint {{ border: 0; border-left: 2px solid {(T.DANGER if bad else T.OK) if on else 'transparent'}; border-radius: 4px; "
                        f"background: {T.SURFACE_4 if on else 'transparent'}; }}")
        f.setCursor(Qt.PointingHandCursor)
        f.mousePressEvent = lambda _e: v.select([], jid)
        col = T.DANGER if bad else T.FAINT if jid in r.extra else T.OK
        text = QLabel(f"<span style='color:{RI.STRONG}'>{names[jid]}</span><br><span style='color:{T.MUTED};font-size:11px'>{v.names[j['a']['copy']]} {tr('y')} {v.names[j['b']['copy']]}</span>")
        text.setMinimumWidth(1)
        text.setToolTip(tr("Se cumple, pero no añade nada: las otras ya la dejaban así") if jid in r.extra else "")
        h = line(dot(col), (text, 1))
        h.setContentsMargins(8, 4, 4, 4)
        key = A.VALUE.get(j["type"])
        if key:
            e = Measure(j.get(key), self.reads, "", True)
            e.setFixedWidth(62)
            e.setToolTip(tr("Un número o una cuenta con tus parámetros") + (" (mm)" if key == "distance" else " (°)"))
            e.setAccessibleName(names[jid])
            was = e.text()
            e.editingFinished.connect(lambda: e.text().strip() != was and (v.set_joint_value(jid, e.text()) or e.setText(was)))
            self.fields[jid] = e
            h.addWidget(e)
            h.addWidget(label("mm" if key == "distance" else "°", "fmHint", False))
        if j["type"] == "gear":
            self.fields[jid] = button("Cambiar", lambda: v.open_gears(jid), "Los dientes, el módulo, la distancia y hacia dónde queda", name="faLink")
            h.addWidget(self.fields[jid])
        h.addWidget(button("×", lambda: v.remove_joint(jid), "Quitar esta unión", name="faX"))
        f.setLayout(h)
        self.p_lay.addWidget(f)
        if key and (on or not v.joint):
            STP.joint_row(self, j, names[jid], e)
        if bad:
            other = next(iter(r.clash.get(jid) or []), "")
            bs = [button("Quitar esta", lambda: v.remove_joint(jid))] + ([button("Ver la otra", lambda: v.select([], other))] if other else [])
            self._text(r.failed[jid], "bad", *bs)

    # --- unir
    def _joining(self) -> None:
        v, j = self.v, self.v.j
        k = j["kind"]
        self._head(A.JOINTS[k].upper())
        f, lay = card("on")
        one, *ask = ASK[k]
        for n, e in enumerate(j["ends"]):
            now = e is None and (n == 0 or j["ends"][0] is not None)
            ball = QLabel(str(n + 1))
            ball.setFixedSize(20, 20)
            ball.setAlignment(Qt.AlignCenter)
            ball.setStyleSheet(f"border: 1.5px solid {ACCENT if e or now else T.EDGE}; border-radius: 10px; color: {RI.STRONG}; font-size: 11px; font-weight: 700;")
            if e:
                what = "Una arista" if "edge" in e else one[0].upper() + one[1:]
                t = f"«{v.names[e['copy']]}»" if k in ("fixed", "gear") else f"{tr(what)} {tr('de')} «{v.names[e['copy']]}»"
                lay.addLayout(line(ball, (label(t, "fmBody"), 1), button("Cambiar", lambda n=n: v.change_end(n), name="faLink")))
            else:
                lay.addLayout(line(ball, (label(ask[n] if now else "La otra pieza", "fmBody" if now else "fmHint"), 1)))
        t = j["trial"]
        if k in TYPED:
            e = QLineEdit(j["value"])
            shown = t and isinstance(t["value"], (int, float))
            e.setPlaceholderText(written(t["value"]) if shown else "")
            e.setAccessibleName(tr("Distancia" if k == "faces" else "Ángulo"))
            e.setToolTip(tr("Un número o una cuenta con tus parámetros"))
            e.textEdited.connect(v.set_value)
            e.returnPressed.connect(lambda: v._did("join", None))
            self.fields["join"] = e
            lay.addLayout(line(label("Distancia" if k == "faces" else "Ángulo", "fmHint", False), (e, 1), label("mm" if k == "faces" else "°", "fmHint", False)))
        if k in ("faces", "axes"):
            c = QCheckBox(tr("Mirando al mismo lado"))
            c.setChecked(bool(t["flip"] if t else j["flip"]))
            c.toggled.connect(v.set_flip)
            lay.addWidget(c)
        lay.addWidget(label(SAY[k]))
        if j["note"]:
            w = label(j["note"], "fmBody")
            w.setStyleSheet(f"color: {T.WARN};")
            lay.addWidget(w)
        if t and t["bad"]:
            w = label(t["bad"], "fmBody")
            w.setStyleSheet(f"color: {T.DANGER};")
            lay.addWidget(w)
        b = button("Unir", lambda: v._did("join", None), "Intro", True)
        b.setEnabled(all(j["ends"]))
        lay.addWidget(b)
        self.p_lay.addWidget(f)

    def join_value(self, text: str) -> None:
        """La medida escrita en el lienzo, también en su casilla."""
        e = self.fields.get("join")
        if e is not None and e.text() != text and not e.hasFocus():
            e.setText(text)

    # --- choques
    def _clashes(self) -> None:
        v = self.v
        if v.busy and v.hits is None:
            f, lay = card("ok")
            lay.addLayout(line((label("Comparando piezas…", "fmBody"), 1), button("Cancelar", v.cancel.set)))
            self.c_bar = QProgressBar()
            self.c_bar.setObjectName("fmProg")
            self.c_bar.setTextVisible(False)
            self.c_bar.setRange(0, 0)
            lay.addWidget(self.c_bar)
            self.p_lay.addWidget(f)
            return
        if v.hits is None:
            self.p_lay.addWidget(label("Aún no se han buscado. Compara todas las piezas y dice cuáles se meten una en otra, y cuánto."))
            return
        if v.stale_hits:
            self._text("El montaje ha cambiado desde la última búsqueda.", "warn", button("Volver a buscar", v.search))
        names, pairs = v.names, v.hits["pairs"]

        def who(x):
            return names.get(x["a"], "—"), names.get(x["b"], "—")
        look = [k for k, x in enumerate(pairs) if not x["accepted"]]
        okay = [k for k, x in enumerate(pairs) if x["accepted"]]
        if look:
            self._head("CHOQUES", f"{len(look)} {tr('por mirar')}")
        elif not v.hits["failed"]:
            f, lay = card("good")
            lay.addLayout(line(dot(T.OK), (label("Ninguna pieza se mete en otra" if not okay else "Ningún choque por mirar", "fmBody"), 1)))
            self.p_lay.addWidget(f)
        for k in look[:MANY]:
            x = pairs[k]
            f, lay = card("bad" if k == v.hit else "ok")
            much = label(A._volume(x["volume"]), "fmBody", False)
            much.setStyleSheet(f"color: {T.DANGER}; font-weight: 700;")
            lay.addLayout(line(dot(T.DANGER), (label("«{}» y «{}» se meten una en otra".format(*who(x)), "fmBody"), 1), much))
            if x.get("odd"):
                lay.addWidget(label(tr("Las roscas no son la misma: {} y {}").format(*x["odd"])))
            if not v.stale_hits:
                lay.addLayout(flow(button("Ir al sitio", lambda k=k: v.go_hit(k)), button("Es a propósito", lambda k=k: v.accept([k], True))))
            self.p_lay.addWidget(f)
        if len(look) > MANY:
            self.p_lay.addWidget(label(tr("Hay {} más. Arregla estos y vuelve a buscar.").format(len(look) - MANY)))
        if look:
            self.p_lay.addWidget(label("La cifra es lo que ocupan las dos a la vez. Tocarse no cuenta como choque."))
        if okay:
            self._head("A PROPÓSITO", str(len(okay)))
            f, lay = card("ok")
            for k in okay[:MANY]:
                x = pairs[k]
                lay.addLayout(line(dot(T.FAINT), (label("{} y {}".format(*who(x))), 1), label(A._volume(x["volume"]), "fmHint", False),
                                   button("×", lambda k=k: v.accept([k], False), "Volver a avisar de este", name="faX")))
            lay.addLayout(line((label("Si se meten más, vuelve a avisar."), 1), button("Volver a avisar", lambda: v.accept(okay, False), name="faLink")))
            self.p_lay.addWidget(f)
        screwed = v.hits.get("threads") or []
        if screwed:
            self._head("ENROSCADAS", str(len(screwed)))
            f, lay = card("ok")
            for x in screwed[:MANY]:
                lay.addLayout(line(dot(T.OK), (label("{} y {}".format(*who(x))), 1), label(x["label"], "fmHint", False)))
            lay.addWidget(label("La misma rosca, en el mismo eje: no chocan."))
            self.p_lay.addWidget(f)
        if v.hits["failed"]:
            self._head("SIN COMPARAR", str(len(v.hits["failed"])))
            for x in v.hits["failed"][:MANY]:
                self._text("«{}» y «{}»: no se han podido comparar".format(*who(x)), "warn")

    # --- materiales
    def _about_list(self) -> None:
        v = self.v
        ps = {c["part"] for c in v.doc["copies"] if c["id"] in v.sel}
        if len(ps) == 1:
            self._head(A.item(v.doc, "parts", next(iter(ps)))["name"].upper())
        self._text("Una fila por pieza, con todas sus copias. Al tocarla se marcan todas en el montaje.", "ok").addWidget(
            label("Las medidas son las de su caja, y el volumen, el de una sola."))
        self._text("La lista sale sola de las piezas: no se escribe a mano. Lo que pesa cada cosa, con más detalle, en «Peso y centro».", "ok")
