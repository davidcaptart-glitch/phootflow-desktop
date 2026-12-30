"""FORMS: la pieza soldada en su ventana (lámina «FormsSoldada», D-285). Es la misma mesa de una pieza (`forms_view.FormsView`) con sus pestañas
—Líneas, Trozos, Esquinas, Soldar, Después y Lista—, sus herramientas y su panel; «Después» usa el árbol, las propiedades y las herramientas de
siempre, sobre la pieza ya soldada. Las cuentas son de `forms.weld` y `forms.weld_pick`; el lienzo, de `forms_weld_canvas.Layer`.

Todo cambio pasa por `do(nombre, fn)`: un paso que se deshace. Si no cambia ningún sólido (dibujar líneas), no se llama al motor.
"""
from __future__ import annotations

import copy
import json
import math

import numpy as np
from PySide6.QtCore import QObject, QRect, QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem, QTreeWidgetItem, QVBoxLayout, QWidget)

import forms_prefs as FPR
import forms_weld_art as WA
import render_icons as RI
import shell_inside_old as OLD
import theme as T
from forms import doc as D
from forms import mass as MA
from forms import materials as FMT
from forms import params as PA
from forms import profiles as PF
from forms import shops as SH
from forms import weld as W
from forms import weld_bend as WB
from forms import weld_pick as WP
from forms import weld_sketch as WS
from forms_canvas import ACCENT, UP
from forms_weld_canvas import DRAW, LETTERS, SEAM, WORKS, Layer
from settings_link import tr
from textos import claro

TABS = (("lines", "Líneas"), ("members", "Trozos"), ("corners", "Esquinas"), ("weld", "Soldar"), ("after", "Después"), ("list", "Lista"))
GO = {"lines": "wl_line", "members": "wl_member", "corners": "wl_corner", "weld": "wl_bead", "after": "select", "list": "wl_list"}
TAB_OF = {"wl_line": "lines", "wl_rect": "lines", "wl_member": "members", "wl_gusset": "members", "wl_end": "members", "wl_corner": "corners",
          "wl_bead": "weld", "wl_list": "list", "mass": "list", "laser": "list", "bucket": "after"}
TOOLS = (
    ("Líneas", (("wl_line", "Línea en 3D", "De punto a punto, en el espacio. Escribe el largo; Esc acaba", "", 1),
                ("wl_rect", "Rectángulo de líneas", "Cuatro líneas de una vez; escribe 1200 × 600", "", 1))),
    ("Trozos", (("wl_member", "Perfil", "Toca las líneas y elige con qué tubo o perfil se hacen", "", 1),
                ("wl_gusset", "Cartela", "Refuerza una esquina por dentro", "", 1),
                ("wl_end", "Tapa, pie o placa", "Cierra la punta de un tubo, o ponle una placa para apoyar o atornillar", "", 1))),
    ("Unir", (("wl_corner", "Esquina", "Cómo se encuentran dos trozos", "", 1), ("wl_bead", "Cordón", "Dónde se suelda, y con qué grosor", "", 1))),
    ("Después", (("hole", "Agujero", "Taladra la pieza ya soldada", "", 1), ("skim", "Refrentar", "Deja lisa toda una cara, ya soldada", "", 1),
                 ("sketch", "Croquis", "En una cara de la pieza ya soldada, para cortar", "", 1),
                 ("push", "Empujar / tirar", "Hacia dentro corta en todo lo que toca", "P", 1))),
    ("Taller", (("wl_list", "Lista de corte", "Qué cortar y cómo sacarlo de las barras", "", 1),
                ("mass", "Peso y centro", "Lo que pesa, dónde tiene el centro y qué falta por saber", "", 1),
                ("laser", "Piezas para láser", "El contorno de cada pieza, en bruto o acabada, para VECTOR o DXF", "", 1),
                ("bucket", "Color", "Pinta un trozo, una operación o la cara que toques, para trabajar mejor", "B", 1),
                ("material", "Material", "De qué está hecha: cuánto pesa y cómo se verá en RENDER", "", 1))),
)
INFO = {k: (n, tip, key, ok) for _g, ts in TOOLS for k, n, tip, key, ok in ts}
FAMS = (("shs", "Tubo cuadrado", ("shs",)), ("rhs", "Tubo rectangular", ("rhs",)), ("chs", "Tubo redondo", ("chs",)), ("l", "Ángulo en L", ("la", "lu")),
        ("u", "Perfil en U", ("upn",)), ("flat", "Pletina", ("flat",)), ("beam", "Viga", ("ipe", "hea", "heb")))
FIRST = {"shs": "40x40x3", "rhs": "60x40x3", "chs": "33,7x2,6", "l": "L 40x40x4", "u": "UPN 80", "flat": "40x5", "beam": "IPE 100"}
SPLIT = ("tube", "pipe", "flat", "angle")                     # su espesor se elige aparte
HINT = {"lines": "Dibuja, o elige líneas", "members": "Elige las líneas que llevan el mismo perfil", "corners": "Toca una esquina para cambiar cómo se encuentran",
        "weld": "Toca donde se tocan dos trozos, o suelda todo de una vez", "after": "Lo que hagas aquí va sobre la pieza ya soldada", "list": "Toca una fila para verla en la pieza"}
NOTE = "Ni la soldadura ni los perfiles. Que lo decida quien la fabrica o la calcula."

QSS = f"""
QPushButton#fwCard {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; text-align: left; }}
QPushButton#fwCard:hover {{ border-color: {T.EDGE_HOVER}; }}
QPushButton#fwCard:checked {{ border: 1.5px solid {ACCENT}; background: {RI.veil(ACCENT, 24)}; }}
QPushButton#fwCard:disabled {{ background: {T.SURFACE}; }}
QPushButton#fwKind {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QPushButton#fwKind:hover {{ border-color: {T.EDGE_HOVER}; }}
QPushButton#fwKind:checked {{ border: 1.5px solid {ACCENT}; background: {RI.veil(ACCENT, 24)}; }}
QFrame#fwNine {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#fwNine QPushButton {{ min-width: 12px; max-width: 12px; min-height: 12px; max-height: 12px; padding: 0; border-radius: 7px; border: 1px solid {T.EDGE_HOVER}; background: {T.CHROME}; }}
QFrame#fwNine QPushButton:hover {{ border-color: {RI.STRONG}; }}
QFrame#fwNine QPushButton:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QPushButton#fwLink {{ border: 0; background: transparent; color: {ACCENT}; padding: 0 2px; min-height: 22px; font-weight: 600; text-align: left; }}
QFrame#fwTable {{ background: {T.SURFACE}; border-top: 1px solid {T.LINE}; }}
QFrame#fmGood {{ background: {RI.veil(T.OK, 26)}; border: 1px solid {T.OK}; border-radius: 10px; }}
QFrame#fmInfo {{ background: {RI.veil(T.TECH, 24)}; border: 1px solid {T.TECH}; border-radius: 10px; }}
QTableWidget#fwRows {{ background: transparent; border: 0; outline: 0; }}
QTableWidget#fwRows::item {{ border: 0; padding: 0 8px; }}
QTableWidget#fwRows::item:selected {{ background: {RI.veil(ACCENT, 36)}; color: {RI.STRONG}; }}
QTableWidget#fwRows QHeaderView::section {{ background: transparent; border: 0; color: {T.MUTED}; padding: 3px 8px; font-size: 11.5px; }}
QFrame#fwBox {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
"""


def _w():
    import forms_panels as FPN
    return FPN


def size_of(p: dict) -> str:
    """La medida sin el espesor: «40 × 40», «IPE 100»."""
    if p["kind"] not in SPLIT:
        return p["name"] if p["family"] not in ("ipe", "hea", "heb", "upn") else p["size"] if p["size"][0].isalpha() else p["name"]
    d = p["dims"]
    n = WP.num
    return f"Ø {n(d['d'], 1)}" if p["kind"] == "pipe" else n(d["b"], 1) if p["kind"] == "flat" else f"{n(d['h'], 1)} × {n(d['b'], 1)}"


class Card(QPushButton):
    """Un botón con dibujo, nombre y una frase: mide lo que ocupan, sea cual sea la letra (la hoja de estilo manda sobre `setMinimumHeight`)."""

    def __init__(self):
        super().__init__()
        p = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)        # con «Fixed» no pasaría de lo que pide un botón sin texto
        p.setHeightForWidth(True)
        self.setSizePolicy(p)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, w: int) -> int:
        return max(62, self.layout().heightForWidth(w)) if self.layout() else 62


class WeldDesk(QObject):
    def __init__(self, ui):
        super().__init__(ui)
        F = _w()
        self.ui, self.v = ui, ui.v
        self.tab, self.on, self.layer = "lines", False, None
        self.lib = PF.Library(self.v.cfg)
        self.shops = SH.Shops(self.v.cfg)
        p = self.lib.search(FIRST["shs"])[0]
        self.m = {"profile": p, "align": "out", "angle": 0, "material": "Acero S235", "name": ""}        # None = cada uno, lo suyo
        self.g = {"size": [60.0, 60.0], "t": 5.0, "snip": 0.0, "fold": False, "flange": None, "radius": None}
        self.e = {"what": "foot", "size": [80.0, 80.0], "t": 5.0, "holes": False, "d": 9.0, "edge": 12.0, "n": 4, "cap": 3.0}
        self.b = {"type": "fillet", "size": 3.0, "len": None, "pitch": None, "both": True}
        self.c = {"i": 0, "how": "", "gap": 0, "all": True}
        self.sel: set[str] = set()                             # líneas elegidas
        self.spots: set = set()                                # sitios elegidos para una placa
        self.edit = ""                                         # la placa que se cambia
        self.all_same = True
        self.beads: set = set()                                # sitios elegidos para soldar
        self.two: list[str] = []                               # dos cosas tocadas que no se tocan entre sí
        self.gap = ""
        self.row = -1
        self._doc = None
        self._touch: tuple = ("", [])                          # (de qué pieza, dónde se toca)
        self.psel, self.clash = set(), []
        self._empty_state()
        # arriba
        self.seg = QFrame()
        self.seg.setObjectName("fmSeg")
        self.seg.setFixedHeight(38)
        h = QHBoxLayout(self.seg)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        self.tabs = {}
        for k, t in TABS:
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, k=k: self.go(k))
            h.addWidget(b)
            self.tabs[k] = b
        self.btn: dict = {}
        self.tools = ui._tools(TOOLS, INFO, self.btn)
        # a la derecha
        self.panel = QWidget()
        self.panel.setObjectName("fmTools")
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.area = QScrollArea()
        self.area.setObjectName("fmScroll")
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.area, 1)
        self.foot = QVBoxLayout()
        self.foot.setSpacing(6)
        lay.addLayout(self.foot)
        self.lay = None
        self.fields: dict[str, QWidget] = {}
        self._late = QTimer(self, singleShot=True, interval=0, timeout=self._fill)
        # debajo del lienzo
        self.table = QFrame()
        self.table.setObjectName("fwTable")
        lay = QVBoxLayout(self.table)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(6)
        self.t_head = F.label("", "fmHint", False)
        top = QHBoxLayout()
        top.addWidget(F.label("Lista de corte", "fmTitle", False))
        top.addWidget(self.t_head, 1)
        lay.addLayout(top)
        t = self.rows = QTableWidget(0, 6)
        t.setObjectName("fwRows")
        t.setHorizontalHeaderLabels(["", tr("Trozo"), tr("Cuántos"), tr("Largo"), tr("Cortes"), tr("Peso")])
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(27)
        t.setShowGrid(False)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        t.horizontalHeaderItem(1).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        t.horizontalHeader().setHighlightSections(False)
        t.setAccessibleName(tr("Lista de corte"))
        t.currentCellChanged.connect(lambda r, *_: self._row(r))
        lay.addWidget(t, 3)
        self.also = F.label("", "fmBody")
        lay.addWidget(self.also)
        self.b_head = F.label("Cómo salen de las barras", "fmTitle", False)
        lay.addWidget(self.b_head)
        self.bars = WA.Bars(self.color_of)
        ba = QScrollArea()
        ba.setObjectName("fmScroll")
        ba.setWidgetResizable(True)
        ba.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        ba.setWidget(self.bars)
        ba.setMinimumHeight(58)
        lay.addWidget(ba, 2)
        for w in (self.seg, self.tools, self.panel, self.table):
            w.hide()
        self.legend = None

    def _empty_state(self) -> None:
        self.s = {"members": {}, "plates": {}, "errors": {}}
        self.lines, self.corner, self.spot, self.cut, self.plan = {}, [], [], {"rows": [], "plates": [], "kg": 0.0}, []
        self.nodes, self.rep = {}, WS.S.Report()

    # ------------------------------------------------------------------ montaje
    def attach(self, viewer) -> None:
        self.layer = viewer.skel = Layer(viewer)
        F = _w()
        self.legend = QFrame(viewer)
        self.legend.setObjectName("fmFloat")
        g = QGridLayout(self.legend)
        g.setContentsMargins(10, 6, 12, 6)
        g.setVerticalSpacing(3)
        for i, (c, t) in enumerate(((T.TEXT_SOFT, "Trozos"), (SEAM, "Soldadura"), (T.TECH, "Después de soldar"))):
            d = QLabel()
            d.setFixedSize(9, 9)
            d.setStyleSheet(f"background: {c}; border-radius: 2px;")
            g.addWidget(d, i, 0)
            g.addWidget(F.label(t, "fmHint", False), i, 1)
        self.legend.hide()
        OLD.wear(self.legend, "forms")                                # con el marco nuevo, su letra y sus medidas
        viewer.picked.connect(lambda _g: setattr(self, "tree_id", ()))

    @property
    def w(self) -> dict:
        w = self.v.part["weld"]
        w.setdefault("rules", [])                              # las de antes del croquis 3D no lo traen
        return w

    def vals(self) -> dict:
        return self.v._vals()

    @property
    def names(self) -> dict:
        return W.names(self.w)

    def reset(self) -> None:
        """Otro documento."""
        self.tab, self.sel, self.spots, self.edit, self.beads, self.two, self.gap, self.row, self._doc = "lines", set(), set(), "", set(), [], "", -1, None
        self.psel, self.clash = set(), []
        self._empty_state()
        w = self.v.part.get("weld")
        if self.layer:
            self.layer.clear()                                  # las líneas de antes no cuentan al encuadrar lo que se abre
        if w is None and self.on:                              # se abre otra cosa: la mesa se quita antes de que nadie la mire
            self._late.stop()
            self.pick(False)
        if w and w["beads"]:
            self.tab = "after"
        elif w and w["members"]:
            self.tab = "members"

    # ------------------------------------------------------------------ cambiar
    def do(self, name: str, fn, then=None, refit: bool = False) -> bool:
        """`fn(weld, valores)` en un paso. Si no cambia ningún sólido, sin motor."""
        v = self.v
        if v.busy:
            self.ui.say("Espera un momento: aún está calculando")
            return False

        def go(part):
            vals = D.values(part, v.s.doc["params"])
            bad = not WS.solved(part["weld"], vals)[1].ok
            fn(part["weld"], vals)
            if not (bad and not WS.solved(part["weld"], vals)[1].ok):      # si un parámetro ya lo tenía mal, se puede ir arreglando
                WS.settle(part["weld"], vals)
            mats = {m.get("material") or "" for m in part["weld"]["members"]}
            part["material"] = mats.pop() if len(mats) == 1 else ""
            FMT.refresh(part, v.materials())
        test = copy.deepcopy(v.s.doc)
        try:
            go(D.first(test))
            same = self._plan(D.first(test)) == self._plan(v.part)
        except (ValueError, KeyError) as e:
            self.ui.say(claro(e) if isinstance(e, ValueError) else "Eso ya no está en la pieza")
            return False
        if same:
            if v.keep(name, go) and then:
                then()
            return True
        return v.change(name, lambda p: go(p), refit, then)

    def _plan(self, part: dict) -> str:
        return json.dumps(D.plan(part, common=self.v.s.doc["params"], files=self.v.s.files), sort_keys=True)

    def number(self, text: str, least: float | None = 0.0):
        """Una medida escrita; una cuenta con parámetros se guarda como cuenta."""
        x = self.v.read(text)
        n = PA.number(x, self.vals())
        if least is not None and n <= least:
            raise ValueError("Tiene que ser mayor que cero" if least == 0 else f"Tiene que ser mayor que {WP.num(least)}")
        return x

    # ------------------------------------------------------------------ pestañas y herramientas
    def go(self, tab: str) -> None:
        self.tab = tab
        self.v.set_tool(GO[tab])

    def tool(self, tool: str) -> None:
        """La herramienta ha cambiado."""
        if not self.on:
            return
        was = self.tab
        self.tab = TAB_OF.get(tool, "after" if tool not in ("select", "dim") else self.tab)
        if tool in ("wl_gusset", "wl_end") and getattr(self, "_tool", "") != tool:
            self.spots, self.edit = set(), ""
        self._tool = tool
        for k, b in self.btn.items():
            _w().put(b, k == tool)
        if self.tab == "list" and was != "list" or self.tab != "list" and was == "list":
            QTimer.singleShot(0, self.ui, self.ui.fit)
        self.show()

    def pick(self, on: bool) -> None:
        self.on = on
        if self.layer:
            self.layer.on = on
        self.ui.kind_lbl.setText(tr("SOLDADA" if on else "MODELO"))
        for w, y in ((self.ui.seg, not on), (self.ui.tool_area, not on), (self.seg, on), (self.tools, on)):
            w.setVisible(y)
        if not on:
            self.panel.hide()
            self.table.hide()
            self.legend.hide()

    def show(self) -> None:
        """Qué se ve en cada pestaña."""
        std = self.tab == "after" or self.v.tool == "mass"
        laser = self.v.tool == "laser"
        self.panel.setVisible(not std and not laser)
        self.ui.std.setVisible(std)
        self.table.setVisible(self.tab == "list" and self.v.tool not in ("mass", "laser"))
        self.legend.setVisible(self.tab in ("weld", "after") and bool(self.w["members"]))
        for k, b in self.tabs.items():
            _w().put(b, k == self.tab)
        self.ui.r_title.setText(tr("Peso y centro") if self.v.tool == "mass" else tr("Piezas para láser") if laser else tr({"lines": "Líneas", "corners": "Esquinas", "weld": "Cordón", "after": "Árbol", "list": "Lista de corte"}.get(
            self.tab, {"wl_gusset": "Cartela", "wl_end": "Tapa, pie o placa"}.get(self.v.tool, "Perfil"))))
        if self.tab == "weld":
            self.look_touch()
        self.fill()
        self.marks()
        self.v.show_grips()                                    # la línea elegida enseña su asa

    def sync(self) -> None:
        """La pieza ha cambiado, o lo que se enseña de ella."""
        on = self.v.part.get("weld") is not None
        if on != self.on:
            self.pick(on)
            if on:
                self.tool(self.v.tool)
        if not on:
            return
        if self._doc is not self.v.s.doc:
            self._doc = self.v.s.doc
            self._compute()
        self._weigh()
        self.show()

    def _compute(self) -> None:
        w = self.w
        try:
            vals = self.vals()
            pts = W.xyz(w, vals)
            self.s = W.solve(w, vals)
        except (ValueError, KeyError) as e:
            self._empty_state()
            self.ui.say(claro(e))
            return
        s, has = self.s, WB.cover(w)
        rep = self.rep = WS.solved(w, vals)[1]
        self.nodes = {k: (p, k in rep.free) for k, p in pts.items()}
        self.psel &= set(self.nodes)
        self.lines = {x["id"]: (pts[x["a"]], pts[x["b"]], x["id"] in has) for x in w["lines"]}
        self.corner = WP.corners(s)
        self.cut = W.cutlist(w, s, self.rho())
        self.plan = W.bars(w, self.cut, self.shops.bars(w.get("shop") or ""))
        self.sel &= set(self.lines)
        ids = set(W.bodies(w))
        self.edit = self.edit if self.edit in ids else ""
        self.two = [k for k in self.two if k in ids]
        self.gap = self.gap if len(self.two) == 2 else ""
        self.c["i"] = min(self.c["i"], max(0, len(self.corner) - 1))
        self.row = self.row if self.row < len(self.cut["rows"]) else -1

    def _weigh(self) -> None:
        """La lista, con lo que pesa cada cosa ya acabada (taladros y refrentados quitados), en cuanto está el sólido de esta receta."""
        s, bodies = self.v.s, (self.v.s.shown or {}).get("bodies") or []
        ids = {i for r in (*self.cut["rows"], *self.cut["plates"]) for i in r["ids"]}
        if not self.v.busy and not s.stale and ids <= {b["id"] for b in bodies} and all("center" in b for b in bodies):
            self.cut = MA.in_cutlist(self.cut, MA.part(self.v.part, bodies, self.rho()))

    # ------------------------------------------------------------------ lo que se pinta
    def color_of(self, letter: str) -> str:
        k = next((i for i, r in enumerate(self.cut["rows"]) if r["letter"] == letter), 0)
        return LETTERS[k % len(LETTERS)]

    def _sites(self) -> list[dict]:
        t = self.v.tool
        if t == "wl_gusset":
            sides = [v for v in self.g["size"] if isinstance(v, (int, float))]
            return WP.nooks(self.s, min(sides, default=60))
        return WP.tips(self.s) if t == "wl_end" and self.e["what"] != "side" else []

    def marks(self) -> None:
        y, v, t = self.layer, self.v, self.v.tool
        y.lines, y.sel = self.lines, set(self.sel) if self.tab in ("lines", "members") and t not in ("wl_gusset", "wl_end") else set()
        y.dims = self.tab in ("lines", "members")
        y.arcs = [_arc(self.lines, self.w, b, self.vals()) for b in self.w.get("bends") or ()] if self.tab == "lines" else []
        y.nodes, y.psel = (self.nodes, set(self.psel)) if self.tab == "lines" else ({}, set())
        y.tags, y.spots, y.seams, y.ghosts, y.corners, tint = [], [], [], [], [], {}
        w = self.w
        if self.tab == "lines" and t == "select" and not self.sel:
            y.tags += self._dim_tags()
        if self.tab == "corners" and self.corner:
            c = self.corner[self.c["i"]]
            tint = {c["a"]: LETTERS[0], **{k: LETTERS[1] for k in c["b"]}}
            y.corners = list({tuple(round(x, 5) for x in q["p"]): (i, q["p"]) for i, q in enumerate(self.corner)}.values())
            for i, k in enumerate([c["a"], c["b"][0]]):
                me = self.s["members"][k]
                e = c["ea"] if not i else c["eb"]
                ang = ("" if not e or not hasattr(me, "angles") else " · " + W.angle_text(me.angles["ab".index(e)]))
                out = me.away(e) if e else me.leg(c["p"]).d
                y.tags.append((W.add(c["p"], out, min(me.long * 0.4, 8 * max(me.sec["w"], me.sec["h"]))), "AB"[i] + ang, LETTERS[i]))
        elif t in ("wl_gusset", "wl_end"):
            have = {WP.spot_of(w, g): g["id"] for g in w["plates"]}
            self.spot = self._sites()
            for q in self.spot:
                y.spots.append((q["key"], q["p"], "on" if q["key"] in self.spots or have.get(q["key"]) == self.edit != "" else "done" if q["key"] in have else ""))
            y.ghosts = self._ghosts()
        elif self.tab == "list":
            for i, r in enumerate(self.cut["rows"]):
                if self.row in (-1, i):
                    tint.update({k: LETTERS[i % len(LETTERS)] for k in r["ids"]})
        if self.tab in ("weld", "after"):
            done = (v.s.shown or {}).get("seams") or {}
            y.seams += [{"key": b["id"], "lines": W.lay(b, done[b["id"]])[0], "state": "done"} for b in w["beads"] if b["id"] in done]
        if self.tab == "weld":
            have = {q["key"]: k for k, q in enumerate(y.seams)}
            for q in self.places():
                on = q["key"] in self.beads
                if q["bead"] in have:
                    y.seams[have[q["bead"]]].update(key=q["key"], state="on" if on else "done")
                elif not self.two:
                    y.seams.append({"key": q["key"], "lines": q["lines"], "state": "on" if on else ""})
            y.seams = [q for q in y.seams if isinstance(q["key"], tuple)] if self.touch_ok() else y.seams
            tint = {k: LETTERS[i] for i, k in enumerate(self.two)}
        if tint != y.tint:
            y.tint = tint
            v.v.show_result(v.s.shown, v._sketches())
        v.v._halos()
        v.v.update()

    def _ghosts(self) -> list:
        """El contorno de lo que se pondría, antes de ponerlo."""
        if not self.spots:
            return []
        w = copy.deepcopy(self.w)
        try:
            ids = self._put_plates(w)
            s = W.solve(w, self.vals())
        except (ValueError, KeyError):
            return []
        out = []
        for i in ids:
            p = s["plates"].get(i)
            if p and "pts" in p:
                fr, y = p["frame"], W.cross(p["frame"]["n"], p["frame"]["x"])
                for t in (0.0, p["t"]):
                    pts = [W.add(W.add(W.add(fr["o"], fr["x"], a), y, b), fr["n"], t) for a, b in p["pts"]]
                    out.append(pts + pts[:1])
        return out

    # ------------------------------------------------------------------ lo que se toca
    def did(self, kind: str, d) -> bool:
        """True si el gesto es de aquí."""
        if not self.on:
            return False
        t = self.v.tool
        if kind == "wl_draw":
            self.do("Línea", lambda w, vals: self._drawn(w, vals, [W.add_line(w, d[0], d[1], vals)], *d[2:]), refit=not self.lines)
        elif kind == "wl_rect":
            self.do("Rectángulo", lambda w, vals: self._drawn(w, vals, [W.add_line(w, d[i], d[(i + 1) % 4], vals) for i in range(4)], *d[4:]), refit=not self.lines,
                    then=self.ui.fit if not self.lines else None)
        elif kind == "wl_back":
            self._back()
        elif kind == "wl_none":
            self._back(False)
        elif kind == "wl_line":
            self.sel ^= {d}
            self._load_member()
            self.show()
        elif kind == "wl_point":
            self.psel ^= {d}
            self.show()
        elif kind == "wl_spot":
            self._spot(d)
        elif kind == "wl_seam":
            self._seam(d)
        elif kind == "wl_corner":
            here = [i for i, c in enumerate(self.corner) if math.dist(c["p"], self.corner[d]["p"]) < W.NEAR]
            self.corner_go(here[(here.index(self.c["i"]) + 1) % len(here)] if self.c["i"] in here else here[0], False)
        elif kind == "wl_body":
            self._body(d)
        elif kind == "enter" and t in WORKS:
            self.main()
        else:
            return False
        return True

    def _back(self, leave: bool = True) -> None:
        """Esc: suelta lo elegido; sin nada elegido, a «Elegir»."""
        if self.sel or self.psel or self.spots or self.edit or self.beads or self.two:
            self.psel, self.clash = set(), []
            self.sel, self.spots, self.edit, self.beads, self.two, self.gap = set(), set(), "", set(), [], ""
            self.show()
        elif leave:
            self.v.set_tool("select")

    def _body(self, d: dict) -> None:
        w, k = self.w, d["body"]
        ids = {m["id"]: {x for x, _ in WB.chain(w, m["line"])} for m in w["members"]}
        t = self.v.tool
        if t == "wl_member" and k in ids:
            self.sel ^= ids[k]
            self._load_member()
        elif t == "wl_corner":
            rows = [(math.dist(c["p"], d["at"]), i) for i, c in enumerate(self.corner) if k in (c["a"], *c["b"])]
            if rows:
                return self.corner_go(min(rows)[1], False)
        elif t == "wl_bead":
            self.beads = set()
            self.two = [x for x in self.two if x != k][-1:] + [k] * (k not in self.two)
            self.gap = ""
            if len(self.two) == 2:
                mine = [q["key"] for q in self.places() if {q["a"], q["b"]} == set(self.two)]
                if mine:
                    self.beads, self.two = {mine[0]}, []
                    self.b["type"] = mine[0][2]
                    self._load_bead()
                else:
                    self._why_not()
        elif t == "wl_list" and k in ids:
            self.row = next((i for i, r in enumerate(self.cut["rows"]) if k in r["ids"]), -1)
        elif t in ("wl_gusset", "wl_end") and k not in ids:
            self._load_plate(k)
        elif t == "wl_end" and self.e["what"] == "side" and k in ids:
            return self._side(k, d)
        self.show()

    # ------------------------------------------------------------------ líneas: el croquis en 3D (D-292)
    def _drawn(self, w: dict, vals: dict, new: list[str], info: dict | None = None) -> None:
        """Lo que se sabe al dibujar queda puesto: por qué eje va, a qué se ha pegado y la medida escrita."""
        info, ls = info or {}, {x["id"]: x for x in w["lines"]}
        pts = W.xyz(w, vals)
        if not any(r["type"] == "fixed" for r in w["rules"]):
            for k in dict.fromkeys(ls[i][e] for i in new for e in "ab"):
                if math.dist(pts[k], (0, 0, 0)) < W.NEAR:      # sobre el origen: ahí se queda
                    WS.add(w, "fixed", [k], vals=vals, quiet=True)
        WS.infer(w, vals, new)
        for i, held in zip(new, [info.get("ends") or ()]):
            near = [k for e in held for k in e.values()]
            for k in near:
                node = min((ls[i]["a"], ls[i]["b"]), key=lambda n: _off(pts[n], pts[ls[k]["a"]], pts[ls[k]["b"]])) if k in ls else None
                kind = "middle" if any(e.get("mid") == k for e in held) else "on"
                if node and node not in (ls[k]["a"], ls[k]["b"]):
                    WS.add(w, kind, [node, k], vals=vals, quiet=True)
        if info.get("long"):
            for i in new[:2]:
                WS.add(w, "length", [i], round(math.dist(pts[ls[i]["a"]], pts[ls[i]["b"]]), 6), vals, quiet=True)

    def line_name(self, i: str) -> str:
        """Una línea por el nombre de su trozo, o por su número."""
        m = next((m for m in self.w["members"] if m["line"] == i), None) if len(WB.chain(self.w, i)) == 1 else None
        if m and m.get("name"):
            return self.names.get(m["id"], m["name"])
        return f"{tr('línea')} {list(self.lines).index(i) + 1}" if i in self.lines else "?"

    def part_name(self, i: str) -> str:
        return self.line_name(i) if i in self.lines else f"{tr('punto')} {list(self.nodes).index(i) + 1}" if i in self.nodes else "?"

    def rule_text(self, r: dict) -> str:
        what = tr("Por") + " " + "XYZ"[r["axis"]] if r["type"] == "axis" else tr(WS.RULES[r["type"]])
        return what + ": " + (f"{len(r['of'])} {tr('puntos')}" if r["type"] == "plane" else ", ".join(self.part_name(i) for i in r["of"]))

    def rule_value(self, r: dict) -> str:
        n = WP.num(PA.number(r["value"], self.vals()), 2)
        return n + ("°" if r["type"] == "angle" else " mm")

    def _dim_tags(self) -> list:
        """Las cotas que mandan, escritas en su sitio."""
        out, vals = [], self.vals()
        for r in self.w["rules"]:
            if r["type"] not in WS.DIMS or len(out) >= 40:
                continue
            ps = [self.lines[i][:2] if i in self.lines else (self.nodes[i][0],) for i in r["of"]]
            try:
                n = PA.number(r["value"], vals)
            except ValueError:
                continue
            if r["type"] == "angle":
                a, b = ({tuple(p) for p in x} for x in ps)
                at = next(iter(a & b), None) or ps[0][0]
            else:
                flat = [p for x in ps for p in x][:2 if r["type"] == "length" or len(ps[-1]) == 1 else 3]
                at = [sum(c) / len(flat) for c in zip(*flat)]
            out.append((at, WP.num(n, 2) + ("°" if r["type"] == "angle" else ""), None))
        return out

    def pick_rule(self, r: dict) -> None:
        self.sel, self.psel = {i for i in r["of"] if i in self.lines}, {i for i in r["of"] if i in self.nodes}
        self.show()

    def put_rule(self, kind: str, of: list[str], value=None, **more) -> bool:
        """Pone una relación o una cota. Si choca, dice con qué y no cambia nada; si tuerce líneas que no has tocado, pregunta antes."""
        self.clash = []
        w, vals, before = copy.deepcopy(self.w), self.vals(), W.xyz(self.w, self.vals())
        start = WS.stretch(w, of[0], PA.number(value, vals), vals) if kind == "length" else None
        try:
            WS.add(w, kind, of, value, vals, start=start, **more)
        except WS.Clash as e:
            self.clash = [str(e), WS.RULES[kind], [i for i in e.rules]]
            self.show()
            self.ui.say(tr("Choca con lo que hay puesto: no se ha cambiado nada"))
            return False
        long, turned = WS.moved(w, before, W.xyz(w, vals))
        mine = {i for i in of if i in self.lines}
        turned = [i for i in turned if i not in mine]
        if turned and not self.v._ask(tr("Para cumplirlo se tuercen también {}: {}. ¿Seguir?").format(
                "una línea" if len(turned) == 1 else f"{len(turned)} líneas", ", ".join(self.line_name(i) for i in turned[:4]) + ("…" if len(turned) > 4 else ""))):
            return False
        also = [self.line_name(i) for i in long if i not in mine]
        done = self.do(WS.RULES[kind], lambda x, _v: x.update({k: copy.deepcopy(w[k]) for k in ("points", "rules", "next")}))
        if done and also:
            self.ui.say(tr("Cambian también de largo: ") + ", ".join(also[:4]) + ("…" if len(also) > 4 else ""), 6000)
        return done

    def relate(self, kind: str) -> None:
        """La misma relación entre la primera de las elegidas y las demás."""
        ls = [k for k in self.lines if k in self.sel]
        try:
            if kind == "plane":
                x = {x["id"]: x for x in self.w["lines"]}
                pts = list(dict.fromkeys([k for k in self.nodes if k in self.psel] + [x[i][e] for i in ls for e in "ab"]))
                self.put_rule("plane", pts)
                return
            for k in ls[1:]:
                if not self.put_rule(kind, [ls[0], k]):
                    return
        except ValueError as e:
            self.ui.say(claro(e))

    def one(self, kind: str, of: list[str], value=None, **more) -> None:
        """`put_rule` desde un botón."""
        try:
            self.put_rule(kind, of, value, **more)
        except ValueError as e:
            self.ui.say(claro(e))

    def drop_rule(self, i: str) -> None:
        self.clash = []
        self.do("Quitar una relación", lambda w, _v: WS.drop(w, i))

    def infer(self) -> None:
        n = WS.infer(copy.deepcopy(self.w), self.vals())
        if n:
            self.do("Relaciones", lambda w, vals: WS.infer(w, vals) and None)
        self.ui.say(f"{n} puestas: nada se ha movido" if n else "No hay nada nuevo que poner")

    def _bendable(self, ls: list[str], ps: list[str]) -> str:
        """El punto donde se puede doblar con lo elegido: el que comparten dos líneas, o el elegido si es de dos."""
        ends = {x["id"]: {x["a"], x["b"]} for x in self.w["lines"]}
        if len(ls) == 2 and not ps:
            node = next(iter(ends[ls[0]] & ends[ls[1]]), "")
        else:
            node = ps[0] if len(ps) == 1 and not ls else ""
        return node if node and (WB.at(self.w, node) or sum(node in e for e in ends.values()) == 2) else ""

    def bend(self, node: str, text: str) -> None:
        old = WB.at(self.w, node)
        if text:
            r = self.number(text)
            self.do("Doblar el tubo", lambda w, vals: WB.add(w, node, r, vals) and None)
        elif old:
            self.do("Quitar la curva", lambda w, _v: WB.drop(w, old["id"]))

    def join(self) -> None:
        a, b = [k for k in self.nodes if k in self.psel]
        self.do("Juntar dos puntos", lambda w, vals: WS.merge(w, a, b, vals))

    def delete(self) -> bool:
        """Supr: lo elegido aquí. False si no hay nada de la pieza soldada elegido."""
        w = self.w
        gone = set(self.sel) if self.tab in ("lines", "members") else set()
        if self.edit:
            gone = {self.edit}
        if self.tab == "weld":
            gone = {q["bead"] for q in self.places() if q["key"] in self.beads and q["bead"]}
        if self.tab == "after" and self.tree_id and not self.v.sel:
            gone = set(self.tree_id)
        if not gone:
            return False
        if self.v.tool in ("wl_member",):                      # en «Trozos» se quita el perfil; la línea se queda
            has = WB.cover(w)
            gone = {has[k] for k in gone if k in has} or gone
        test = copy.deepcopy(w)
        extra = set()
        for i in gone:
            try:
                extra |= set(W.remove(test, i))
            except KeyError:
                pass
        more = [k for k in extra - gone if k[0] in "mg"]
        if more and self.tab != "lines" and not self.v._ask(tr("También se quitan: ") + ", ".join(self.names.get(k, k) for k in more) + ". " + tr("¿Seguir?")):
            return True
        self.sel, self.edit, self.beads, self.tree_id = set(), "", set(), ()
        self.do("Quitar", lambda w, _v: [W.remove(w, i) for i in gone if any(x["id"] == i for k in ("lines", "members", "plates", "beads") for x in w[k])] and None)
        return True

    # ------------------------------------------------------------------ trozos
    def _load_member(self) -> None:
        """Lo que llevan las líneas elegidas, en el panel; lo que no es igual en todas queda «cada uno, lo suyo»."""
        ms = [m for m in self.w["members"] if {k for k, _ in WB.chain(self.w, m["line"])} & self.sel]
        if not ms:
            for k, x in (("align", "out"), ("angle", 0), ("material", "Acero S235"), ("name", "")):
                self.m[k] = x if self.m[k] is None else self.m[k]
            return
        one = lambda k, d: ms[0].get(k, d) if all(m.get(k, d) == ms[0].get(k, d) for m in ms) else None  # noqa: E731
        pid = one("profile", "")
        if pid:
            self.m["profile"] = self.lib.get(pid) or {**self.w["profiles"][pid]}
        al = one("align", [0, 0])
        self.m.update(align=tuple(al) if al is not None else None, angle=one("angle", 0), material=one("material", ""), name=one("name", ""))

    def put_member(self) -> None:
        ls, m = [x["id"] for x in self.w["lines"] if x["id"] in self.sel], dict(self.m)
        if not ls:
            self.ui.say("Toca antes las líneas que llevan este perfil")
            return

        def go(w, vals):
            out = W.outside(w, [x["id"] for x in w["lines"]], vals) if m["align"] == "out" else {}
            old = {x["line"]: x for x in w["members"]}
            for i, back in dict.fromkeys(WB.chain(w, i)[0] for i in ls):       # un tubo doblado, una vez: por donde empieza
                was = old.get(i, {})
                if back and i in out:
                    out[i] = (-out[i][0], out[i][1])
                W.add_member(w, i, m["profile"], out.get(i) or (was.get("align", (0, 0)) if m["align"] is None else m["align"]),
                             was.get("angle", 0) if m["angle"] is None else m["angle"], was.get("material", "Acero S235") if m["material"] is None else m["material"])
                if m["name"] is not None:
                    W.find(w, next(x["id"] for x in w["members"] if x["line"] == i))["name"] = m["name"]
        new = not any(self.lines[i][2] for i in ls)
        self.do(f"Perfil {m['profile']['name']}" if new else "Cambiar el perfil", go)

    def rho(self) -> dict:
        """Las densidades que se saben: la biblioteca de aquí y lo que trae la pieza."""
        return FMT.densities(self.v.materials(), self.v.part)

    def chosen_ids(self) -> set[str]:
        """Los trozos y placas elegidos, en el lienzo o en el árbol."""
        w = self.w
        out = {m["id"] for m in w["members"] if self.sel & {k for k, _ in WB.chain(w, m["line"])}} if self.sel else set()
        return out | {i for i in (*self.tree_id, self.edit) if any(x["id"] == i for k in ("members", "plates") for x in w[k])}

    def pick_material(self) -> None:
        """El del perfil que se va a poner o a cambiar."""
        d = self.v._materials_dialog(self.m["material"] or "", "Usar este material")
        if d.exec() and d.chosen:
            self.m["material"] = d.chosen["name"]
            self.fill()

    def use_profile(self, p: dict) -> None:
        self.m["profile"] = p
        self.fill()

    def family(self, k: str) -> None:
        ids = next(f for n, _t, f in FAMS if n == k)
        now = self.m["profile"]
        if now["family"] not in ids:
            self.use_profile(next(p for p in self.lib.search(FIRST[k]) if p["family"] in ids))

    def more(self) -> None:
        """«Más perfiles…»: la biblioteca entera."""
        import forms_weld_library as WL
        p = WL.LibraryDialog(self.v, self.lib, self.shops, self.m["profile"]).ask()
        self.lib.reload()
        self._doc = None                                       # el taller puede tener otras barras
        self.sync()
        if p:
            self.use_profile(p)

    # ------------------------------------------------------------------ esquinas
    def corner_go(self, i: int, look: bool = True) -> None:
        if not self.corner:
            return
        self.c["i"] = i % len(self.corner)
        self.c["how"] = ""
        self.show()
        if look:
            c = self.corner[self.c["i"]]
            r = 1.6 * max(max(self.s["members"][k].sec["w"], self.s["members"][k].sec["h"]) for k in (c["a"], *c["b"]))
            self.v.v.go_to([[x - r for x in c["p"]], [x + r for x in c["p"]]])

    def _here(self) -> tuple:
        c = self.corner[self.c["i"]]
        how, gap = WP.now(self.s, c)
        return c, how, gap

    def put_corner(self) -> None:
        if not self.corner:
            return
        c, now, gap = self._here()
        how = self.c["how"] or now
        if not how:
            self.ui.say("Elige antes cómo se encuentran")
            return
        gap = self.c.get("gap_text", gap)
        rows = WP.alike(self.corner, c) if self.c["all"] else [c]
        flip = {}
        if c["pair"] and how in ("a", "b", "cope"):            # que «A» sea en todas el mismo trozo
            kind = WP._sort(self.s["members"][c["a"]])
            flip = {id(r): WP._sort(self.s["members"][r["a"]]) != kind for r in rows}

        def go(w, _vals):
            for r in rows:
                if flip.get(id(r)):
                    r = {**r, "a": r["b"][0], "ea": r["eb"], "b": [r["a"]], "eb": r["ea"]}
                WP.set_corner(w, r, how, gap)
        self.do("Esquinas", go)
        self.c["how"] = ""
        self.c.pop("gap_text", None)

    # ------------------------------------------------------------------ placas
    def _spot(self, key: tuple) -> None:
        have = {WP.spot_of(self.w, g): g["id"] for g in self.w["plates"]}
        if key in have:
            self._load_plate("" if have[key] == self.edit else have[key])
        else:
            self.edit = ""
            self.spots ^= {key}
        self.show()

    def _load_plate(self, i: str) -> None:
        self.edit, self.spots = i, set()
        if not i:
            return
        g = W.find(self.w, i)
        if g["type"] == "gusset":
            self.g.update(size=list(g["size"]), t=g["t"], snip=g.get("snip") or 0, fold=bool(g.get("fold")), flange=g.get("flange"), radius=g.get("radius"))
            want = "wl_gusset"
        else:
            self.e["what"] = g["type"]
            if g["type"] == "cap":
                self.e["cap"] = g["t"]
            else:
                h = g.get("holes")
                self.e.update(size=list(g["size"]), t=g["t"], holes=bool(h), **({"d": h["d"], "edge": h.get("edge", 0), "n": h.get("n", 4)} if h else {}))
            want = "wl_end"
        if self.v.tool != want:
            self._tool = want
            self.v.set_tool(want)
            self.edit = i

    def _plate_data(self) -> dict:
        if self.v.tool == "wl_gusset":
            g = {"size": list(self.g["size"]), "t": self.g["t"], "snip": self.g["snip"]}
            if self.g["fold"]:
                g.update(fold=True, **{k: self.g[k] for k in ("flange", "radius") if self.g[k] is not None})
            return g
        e = self.e
        if e["what"] == "cap":
            return {"t": e["cap"]}
        return {"size": list(e["size"]), "t": e["t"], **({"holes": {"d": e["d"], "edge": e["edge"], "n": e["n"]}} if e["holes"] else {})}

    def _material(self, i: str) -> str:
        return next((m.get("material") or "" for m in self.w["members"] if m["id"] == i), "")

    def _put_plates(self, w: dict) -> list[str]:
        data, out = self._plate_data(), []
        for key in sorted(self.spots):
            if key[0] == "g":
                out.append(W.add_plate(w, "gusset", members=[key[1], key[2]], flip=[key[3], key[4]], material=self._material(key[1]), **data))
            else:
                out.append(W.add_plate(w, self.e["what"], member=key[1], end=key[2], material=self._material(key[1]), **data))
        return out

    def put_plates(self) -> None:
        w, data = self.w, self._plate_data()
        if self.edit:
            g = W.find(w, self.edit)
            ids = WP.same_plates(w, g) if self.all_same else [self.edit]
            keep = ("id", "type", "member", "members", "end", "side", "at", "flip", "material", "name", "offset")
            self.do("Cambiar " + W.PLATES[g["type"]].lower(), lambda w, _v: [x.clear() or x.update(new) for i in ids for x in [W.find(w, i)]
                                                                             for new in [{**{k: x[k] for k in keep if k in x}, **data}]] and None)
            return
        if not self.spots:
            self.ui.say("Toca antes los círculos donde va" if self.e["what"] != "side" or self.v.tool == "wl_gusset" else "Toca el costado de un trozo")
            return
        test = copy.deepcopy(w)
        ids = self._put_plates(test)
        bad = next((e for i, e in W.solve(test, self.vals())["errors"].items() if i in ids), "")
        if bad:
            self.ui.say(bad)
            return
        name = W.PLATES["gusset" if self.v.tool == "wl_gusset" else self.e["what"]] + ("s" if len(ids) > 1 else "")
        self.do(name, lambda w, _v: self._put_plates(w) and None, then=lambda: (self.spots.clear(), self.show()))

    def _side(self, member: str, d: dict) -> None:
        """Una placa en el costado que se ha tocado."""
        me, n = self.s["members"][member], (d["face"].get("frame") or {}).get("n")
        side = next((k for k, x in (("x+", me.x), ("x-", W.mul(me.x, -1)), ("y+", me.y), ("y-", W.mul(me.y, -1))) if n and W.dot(x, n) > 0.999), "")
        if not side:
            self.ui.say("Toca una cara plana del costado: una placa no se apoya en algo curvo")
            return
        at, data, mat = round(W.dot(W.sub(d["at"], me.p), me.d)), self._plate_data(), self._material(member)
        test = copy.deepcopy(self.w)
        i = W.add_plate(test, "side", member=member, side=side, at=at, material=mat, **data)
        bad = W.solve(test, self.vals())["errors"].get(i)
        if bad:
            self.ui.say(bad)
            return
        self.do("Placa", lambda w, _v: W.add_plate(w, "side", member=member, side=side, at=at, material=mat, **data) and None)

    def open_fold(self) -> None:
        """La cartela plegada como pieza de chapa aparte, con su desplegado delante."""
        p = self.s["plates"].get(self.edit) or {}
        if p.get("recipe") and not self.v.busy:
            part = copy.deepcopy(p["recipe"])
            doc = D.new_form(f"{part['name']} · {self.v.s.doc['name']}", part)
            self.v.save_now()
            self.v._set_doc(doc, False)
            self.v._touched("Cartela plegada")
            self.v.started = True
            QTimer.singleShot(0, self.v, self._unfold)

    def _unfold(self) -> None:
        if self.v.busy:
            QTimer.singleShot(80, self.v, self._unfold)
            return
        self.v.set_tool("unfold")
        self.ui.say("Es una copia, en su propia pieza: la soldada sigue como estaba")

    # ------------------------------------------------------------------ cordones
    def _key(self) -> str:
        w = {k: v for k, v in self.w.items() if k not in ("beads", "bar", "kerf", "shop", "next")}
        return json.dumps([w, self.v.part["params"], self.v.s.doc["params"]], sort_keys=True)

    def touch_ok(self) -> bool:
        return self._touch[0] == self._key()

    def places(self) -> list[dict]:
        return WP.places(self.w, self.s, self._touch[1]) if self.touch_ok() else []

    def look_touch(self) -> None:
        """Pregunta al motor dónde se tocan los trozos; no cambia nada."""
        v = self.v
        if self.touch_ok() or not self.w["members"] or v.why:
            return
        if v.busy:
            QTimer.singleShot(120, self, lambda: self.on and self.tab == "weld" and self.look_touch())
            return
        key, part = self._key(), {**v.part, "features": []}
        part["weld"] = {**self.w, "beads": []}
        ask = {**D.plan(part, common=v.s.doc["params"], files=v.s.files), "topology": False, "mesh": None,
               "touch": {i: [f"{q}/side/{e}" for q in W.bend_names(i, len(me.legs)) for e in me.sec["inner"]]
                         for i, me in self.s["members"].items()}}

        def end(r, err):
            if err is not None:
                self._touch = (key, [])
                self.ui.say(claro(err))
            else:
                self._touch = (key, r["touch"])
            if self.on:
                self.show()
        v.work(lambda: v.engine.call("rebuild", ask, 120, None, v.cancel), end, "Mirando dónde se tocan los trozos…")

    def _seam(self, key) -> None:
        if not isinstance(key, tuple):
            return
        self.two, self.gap = [], ""
        self.beads = {k for k in self.beads if k[2] == key[2]} ^ {key}
        self.b["type"] = key[2]
        if key in self.beads:
            self._load_bead()
        self.show()

    def _load_bead(self) -> None:
        have = {q["key"]: q["bead"] for q in self.places()}
        i = next((have[k] for k in self.beads if have.get(k)), "")
        if i:
            b = W.find(self.w, i)
            self.b.update(size=b["size"], len=b.get("len"), pitch=copy.deepcopy(b.get("pitch")), both=b.get("both", True))

    def _bead_data(self) -> dict:
        b = self.b
        return {"size": b["size"], "len": None if b["pitch"] else b["len"], "pitch": copy.deepcopy(b["pitch"]), "both": b["both"] or b["type"] == "butt"}

    def alike_beads(self) -> list[dict]:
        ps = self.places()
        sigs = {q["sig"] for q in ps if q["key"] in self.beads}
        return [q for q in ps if q["sig"] in sigs]

    def put_beads(self, rows=None) -> None:
        rows = [q for q in self.places() if q["key"] in self.beads] if rows is None else rows
        if not rows:
            self.ui.say("Toca antes donde se tocan dos trozos")
            return
        d = self._bead_data()
        self.do("Cordones" if len(rows) > 1 else "Cordón", lambda w, _v: [W.add_bead(w, q["a"], q["b"], q["kind"], **{**d, "both": d["both"] or q["kind"] == "butt"})
                                                                            for q in rows] and None, then=lambda: (self.beads.clear(), self.show()))

    def weld_all(self) -> None:
        rows = [q for q in self.places() if not q["bead"]]
        if not self.touch_ok():
            return self.ui.say("Espera un momento: aún está mirando dónde se tocan")
        if not rows:
            return self.ui.say("Todo lo que se toca ya está soldado" if self.w["beads"] else "No hay trozos que se toquen")
        n = {k: sum(q["kind"] == k for q in rows) for k in W.BEADS}
        m = sum(q["mm"] for q in rows) / 1000
        what = tr(" y ").join(f"{v} {W.BEADS[k].lower()}" for k, v in n.items() if v)
        if self.v._ask(tr("Hay {} sitios sin soldar: {}. Son unos {} m de cordón, de grosor {}. ¿Los pongo todos?").format(len(rows), what, WP.num(m, 2), WP.num(self.b["size"]))):
            self.put_beads(rows)

    def _why_not(self) -> None:
        """Dos trozos que no se tocan: cuánto hay entre ellos."""
        a, b = self.two
        v = self.v
        part = copy.deepcopy(v.part)
        part["features"], part["weld"]["beads"] = [], []
        i = W.add_bead(part["weld"], a, b)

        def end(r, err):
            f = next((f for f in (r or {}).get("failed", []) if f["feature"] == i), None)
            self.gap = f["message"] if f else str(err or "")
            self.gap_at = (f or {}).get("where")
            self.gap_far = bool(f and f["code"] == "gap")
            self.show()
        v.work(lambda: v.engine.call("rebuild", {**D.plan(part, common=v.s.doc["params"], files=v.s.files), "topology": False, "mesh": None}, 120, None, v.cancel), end,
               "Midiendo lo que los separa…")

    def reach(self) -> None:
        a, b = self.two
        self.do("Alargar hasta tocar", lambda w, vals: WP.reach(w, W.solve(w, vals), a, b) and None, then=lambda: (self.two.clear(), self.show()))

    # ------------------------------------------------------------------ lista
    def _row(self, r: int) -> None:
        if self.tab == "list" and r != self.row:
            self.row = r
            self.marks()

    def set_bar(self, text: str) -> None:
        x = float(PA.number(self.number(text), self.vals()))
        if x > SH.MAX_BAR:
            raise ValueError(f"Como mucho {SH.MAX_BAR} mm")
        sid = self.w.get("shop") or ""
        if sid:
            for p in {r["profile"] for r in self.cut["rows"]}:
                self.shops.set_bar(sid, p, x)
        FPR.set_bar(x)
        self._doc = None
        if not self.do("Largo de la barra", lambda w, _v: w.update(bar=x)) or self._doc is None:
            self.sync()

    def set_kerf(self, text: str) -> None:
        x = float(PA.number(self.number(text, None), self.vals()))
        if not 0 <= x <= 20:
            raise ValueError("El corte de la sierra tiene que estar entre 0 y 20 mm")
        if self.w.get("shop"):
            self.shops.set_kerf(self.w["shop"], x)
        FPR.set_kerf(x)
        self.do("Ancho del corte", lambda w, _v: w.update(kerf=x))

    def set_shop(self, sid: str) -> None:
        k = self.shops.kerf(sid) if sid else None
        self.do("Taller", lambda w, _v: w.update(shop=sid, **({"kerf": k} if k is not None else {})))

    def split(self) -> None:
        """«Partir el trozo…»: el primero que no cabe en su barra."""
        bad = next(((g, k) for g in self.plan for k in g["too_long"]), None)
        if not bad:
            return
        g, letter = bad
        r = next(r for r in self.cut["rows"] if r["letter"] == letter)
        me = self.s["members"][r["ids"][0]]
        at = min(me.long / 2 if me.long / 2 < g["bar"] else g["bar"], g["bar"] - 1)
        text = self.v._name(tr("Dónde se corta, en mm desde su principio (mide {})").format(WP.num(me.long)), WP.num(at))
        if not text:
            return
        try:
            x = PA.number(self.number(text), self.vals())
        except ValueError as e:
            self.ui.say(claro(e))
            return

        def go(w, vals):
            for i in r["ids"]:
                W.add_bead(w, i, W.split(w, i, x, vals), "butt", self.b["size"])
        self.do("Partir el trozo", go, then=lambda: self.ui.say("Partido, y con su cordón a tope donde se juntan"))

    def copy_table(self) -> None:
        QApplication.clipboard().setText("\n".join("\t".join(r) for r in WP.table(self.cut)))
        self.ui.say("Copiada: pégala en una hoja de cálculo o en un correo")

    def save_list(self) -> None:
        if not self.cut["rows"] and not self.cut["plates"]:
            return self.ui.say("Aún no hay nada que cortar")
        path = self.v._save_path(tr("Guardar la lista de corte"), f"{self.v.s.doc['name']} · lista de corte.pdf", "PDF para el taller (*.pdf);;Hoja de cálculo (*.csv)")
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                WP.write_csv(path, self.cut, self.plan)
            else:
                import forms_weld_pdf as WD
                path += "" if path.lower().endswith(".pdf") else ".pdf"
                WD.write(path, self.v.s.doc["name"], self.w, self.cut, self.plan, self.color_of, self._picture(), self.beads_say(), self.size_say())
        except OSError as e:
            self.v._warn(tr("No se ha podido guardar: ") + claro(e))
            return
        self.ui.say(tr("Lista guardada: ") + path.replace("\\", "/").rsplit("/", 1)[-1])

    def _picture(self):
        try:
            vw = self.v.v
            if not vw.isVisible() or vw.width() <= 8:
                return None
            k = 2400 / max(vw.width(), vw.height())
            img = vw.grab_image(k)
            b = np.array(vw.bbox(), float)                     # la pieza con algo de aire, sin medio suelo alrededor
            pts = np.array([[b[i][0], b[j][1], b[m][2]] for i in (0, 1) for j in (0, 1) for m in (0, 1)]) @ UP
            q, ok = vw.skel._px(vw.layout3d.active, pts)
            if not ok.all():
                return img
            lo, hi = q.min(axis=0) - 24, q.max(axis=0) + 24
            k = img.width() / vw.width()
            r = QRect(*(int(x * k) for x in (*lo, *(hi - lo)))).intersected(img.rect())
            return img.copy(r) if r.width() > 40 and r.height() > 40 else img
        except Exception:                                      # noqa: BLE001 — sin dibujo, la lista vale igual
            return None

    def size_say(self) -> str:
        b = (self.v.s.shown or {}).get("body")
        return " × ".join(WP.num(x - y) for x, y in zip(b["bbox"][1], b["bbox"][0])) + " mm" if b and b.get("bbox") else ""

    def beads_say(self) -> list[str]:
        """Los cordones, para la lista del taller: «Marco, lado largo + Pata: en ángulo a3, 23 mm × 4»."""
        return [f"{r['name']}: {W.BEADS[r['kind']].lower()}, {r['sym']['size']}, {r['sym']['text']} mm" + (f" · {len(r['ids'])} veces" if len(r["ids"]) > 1 else "")
                for r in self.bead_rows()]

    def bead_rows(self) -> list[dict]:
        """Los cordones iguales, juntos: {name, kind, ids, mm (de todos), sym}."""
        done, short = (self.v.s.shown or {}).get("seams") or {}, {}
        for r in (*self.cut["rows"], *self.cut["plates"]):
            for i in r["ids"]:
                short[i] = r["name"] or r["size"]
        out: dict[tuple, dict] = {}
        for b in self.w["beads"]:
            lines = done.get(b["id"]) or []
            mm = W.lay(b, lines)[1]
            pair = tuple(sorted((short.get(b["a"], "?"), short.get(b["b"], "?"))))
            r = out.setdefault((pair, b["type"], repr(b["size"]), repr(b.get("pitch")), round(mm)),
                               {"name": " + ".join(dict.fromkeys(pair)), "kind": b["type"], "ids": [], "mm": 0.0, "sym": W.symbol(b, lines)})
            r["ids"].append(b["id"])
            r["mm"] += mm
        return list(out.values())

    # ------------------------------------------------------------------ el árbol de «Después»
    tree_id: tuple = ()

    def name_of(self, i: str) -> str:
        """Un trozo, una placa o un cordón, por su nombre."""
        if any(b["id"] == i for b in self.w.get("bends") or ()):
            return tr("Curva")
        r = next((r for r in self.w.get("rules") or () if r["id"] == i), None)
        if r:
            return self.rule_text(r)
        b = next((b for b in self.w["beads"] if b["id"] == i), None)
        if b:
            n = self.names
            return f"{tr('Cordón')} {n.get(b['a'], '?')} + {n.get(b['b'], '?')}"
        return self.names.get(i, i)

    def hint(self) -> str:
        from forms_panels import HINT as ONE
        t = self.v.tool
        return HINT[self.tab] if t in ("select", *WORKS) else ONE.get(t, "")

    def go_bad(self, i: str) -> bool:
        if not self.on or any(f["id"] == i for f in self.v.part["features"]):
            return False
        self.show_one(i)
        return True

    def weighs(self, rows=None) -> str:
        """Lo que pesa la lista; si a algo le falta el material, se dice."""
        got = [r["kg"] for r in (rows if rows is not None else (*self.cut["rows"], *self.cut["plates"]))]
        if got and all(k is None for k in got):
            return tr("falta el material")
        return f"{WP.num(sum(k or 0 for k in got))} kg" + (" · " + tr("parcial") if None in got else "")

    def facts(self, row, body: dict) -> None:
        """Peso y cordones, con las medidas de la pieza."""
        F = _w()
        row("Peso, sin cordones", F.label(self.weighs()))      # antes de taladrar y refrentar
        rows = self.bead_rows()
        if rows:
            row("Cordones", F.label(f"{len(self.w['beads'])} · {WP.num(sum(r['mm'] for r in rows) / 1000, 2)} m"))

    def tree_now(self, t):
        """La fila elegida antes de rehacer el árbol."""
        if not self.tree_id or self.v.sel:
            return None
        for k in range(t.topLevelItemCount()):
            up = t.topLevelItem(k)
            for i in range(up.childCount()):
                if tuple(up.child(i).data(0, Qt.UserRole + 1) or ()) == self.tree_id:
                    return up.child(i)
        return None

    def tree(self, t, root) -> QTreeWidgetItem:
        """Trozos y Soldaduras delante; devuelve el grupo donde van las operaciones."""
        def item(up, text, note, ids, color=None, tab=""):
            it = QTreeWidgetItem([text, note])
            it.setData(0, Qt.UserRole, "")
            it.setData(0, Qt.UserRole + 1, ids)
            it.setData(0, Qt.UserRole + 2, tab)
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            it.setForeground(1, QColor(T.MUTED))
            if color:
                it.setIcon(0, dot(color))
            up.addChild(it) if up else t.addTopLevelItem(it)
            return it
        n = len(W.bodies(self.w))
        a = item(None, tr("Trozos"), str(n), (), T.TEXT_SOFT, "members")
        for r in self.cut["rows"]:
            item(a, r["name"] or r["size"], f"{r['count']} × {WP.num(r['length'])} mm", tuple(r["ids"]), self.color_of(r["letter"]), "wl_member")
        for r in self.cut["plates"]:
            item(a, f"{r['name']} {WP.plate_size(r)}", str(r["count"]), tuple(r["ids"]), ACCENT, "wl_gusset" if r["type"] == "gusset" else "wl_end")
        rows = self.bead_rows()
        b = item(None, tr("Soldaduras"), f"{len(self.w['beads'])} · {WP.num(sum(r['mm'] for r in rows) / 1000, 2)} m" if rows else tr("ninguna"), (), SEAM, "weld")
        bad = {f["feature"] for f in self.v.s.failed}
        for r in rows:
            it = item(b, r["name"], tr("falla") if bad & set(r["ids"]) else str(len(r["ids"])), tuple(r["ids"]), SEAM, "weld")
            if bad & set(r["ids"]):
                it.setForeground(1, QColor(T.DANGER))
        c = item(None, tr("Después de soldar"), str(len(self.v.part["features"])) if self.v.part["features"] else tr("nada"), (), T.TECH)
        for x in (a, b, c):
            x.setExpanded(True)
        return c

    def tree_click(self, it) -> bool:
        if not self.on:
            return False
        self.tree_id = ids = tuple(it.data(0, Qt.UserRole + 1) or ())
        if not ids:
            return False
        vw = self.v.v
        self.v.select("")
        if vw.shown:
            faces = [(vw.shown.oid, 0, i) for i, f in enumerate(vw.shown.faces) if f["body"] in ids]
            vw.select([], faces)
            for s in vw.skel.seams:
                s["state"] = "on" if s["key"] in ids else "done"
            vw._halos()
            vw.update()
        return True

    def tree_open(self, it) -> bool:
        """Doble clic: a su pestaña, con eso elegido."""
        if not self.on:
            return False
        ids, tab = tuple(it.data(0, Qt.UserRole + 1) or ()), it.data(0, Qt.UserRole + 2)
        if not tab:
            return False
        if tab == "wl_member":
            self.sel = {k for m in self.w["members"] if m["id"] in ids for k, _ in WB.chain(self.w, m["line"])}
            self._load_member()
            self.v.set_tool("wl_member")
        elif tab in ("wl_gusset", "wl_end"):
            self._load_plate(ids[0])
        else:
            self.go(tab)
        return True

    # ------------------------------------------------------------------ el panel
    def fill(self) -> None:
        self._late.start()

    def _fill(self) -> None:
        if not self.on:
            return
        self._late.stop()
        keep = next((k for k, e in self.fields.items() if e.hasFocus()), "")
        self.fields = {}
        body = QWidget()
        body.setObjectName("fmTools")
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(0, 2, 6, 0)
        self.lay.setSpacing(8)
        while self.foot.count():
            it = self.foot.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        if self.tab == "list":
            self._table()
        if self.tab != "after":
            self._errors()
            {"wl_gusset": self._p_gusset, "wl_end": self._p_end}.get(self.v.tool, {"lines": self._p_lines, "members": self._p_member, "corners": self._p_corner,
                                                                                    "weld": self._p_bead, "list": self._p_list}[self.tab])()
        self.lay.addStretch(1)
        y = self.area.verticalScrollBar().value()
        self.area.setWidget(body)
        self.area.verticalScrollBar().setValue(y)
        if keep in self.fields:
            self.fields[keep].setFocus()
            if isinstance(self.fields[keep], QLineEdit):
                self.fields[keep].selectAll()
        self.ui.options()

    def main(self) -> None:
        """Intro: el botón principal del panel."""
        b = getattr(self, "primary", None)
        if b is not None and b.isEnabled() and not b.isHidden():
            b.click()

    # --- piezas del panel
    def _add(self, w, stretch=0):
        self.lay.addWidget(w, stretch)
        return w

    def head(self, text: str, right: str = "") -> None:
        F = _w()
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 4, 0, 0)
        h.addWidget(F.label(tr(text).upper(), "fmLbl", False), 1)
        if right:
            h.addWidget(F.label(right, "fmHint", False))
        self._add(box)

    def say(self, text: str, name: str = "fmHint"):
        return self._add(_w().label(text, name))

    def line(self, text: str, *ws) -> None:
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        lb = _w().label(text, "fmHint", False)
        lb.setFixedWidth(92)
        lb.setWordWrap(True)
        h.addWidget(lb)
        for w in ws:
            h.addWidget(w, 1 if isinstance(w, (QLineEdit, QComboBox)) else 0)
            if not isinstance(w, QLabel) and not w.accessibleName():
                w.setAccessibleName(tr(text))
        self._add(box)

    def field(self, key: str, value, use, empty: str = "", tip: str = "Un número o una cuenta con tus parámetros") -> QLineEdit:
        """Una casilla: `use(texto)` al acabar; si no vale, se dice y vuelve lo de antes."""
        e = _w().Measure(value, self.ui.reads, "", True)
        e.setPlaceholderText(tr(empty or "mm"))
        e.setToolTip(tr(tip))
        was = [e.text()]

        def done():
            t = e.text().strip()
            if t == was[0]:
                return
            try:
                use(t)
                was[0] = t
                QTimer.singleShot(0, self, self.show)
            except ValueError as err:
                self.ui.say(claro(err))
                e.setText(was[0])
        e.editingFinished.connect(done)
        self.fields[key] = e
        return e

    def mm(self, d: dict, key: str, least: float | None = 0.0, empty: str = "") -> QLineEdit:
        """Una medida de un diccionario; vacía (si se puede) = None."""
        return self.field(key, d[key], lambda t: d.__setitem__(key, None if not t and empty else self.number(t, least)), empty)

    def combo(self, key: str, items, now, use) -> QComboBox:
        c = QComboBox()
        c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        c.setMinimumContentsLength(6)
        for k, t in items:
            c.addItem(tr(t), k)
        c.setCurrentIndex(max(0, c.findData(now)))
        c.activated.connect(lambda _i: use(c.currentData()))
        self.fields[key] = c
        return c

    def card(self, art: str, title: str, text: str, on: bool, fn, able: bool = True) -> QPushButton:
        F = _w()
        b = Card()
        b.setObjectName("fwCard")
        b.setCheckable(True)
        b.setChecked(on)
        b.setEnabled(able)
        b.setCursor(Qt.PointingHandCursor)
        b.setAccessibleName(tr(title))
        b.setAccessibleDescription(tr(text))
        b.clicked.connect(lambda *_: (b.setChecked(on), fn()))
        h = QHBoxLayout(b)
        h.setContentsMargins(10, 8, 10, 8)
        h.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(WA.art(art))
        h.addWidget(ic, 0, Qt.AlignVCenter)
        v = QVBoxLayout()
        v.setSpacing(1)
        t = F.label(title, "fmBody", False)
        t.setStyleSheet(f"color: {RI.STRONG if able else T.FAINT}; font-weight: 700;")
        v.addWidget(t)
        v.addWidget(F.label(text))
        h.addLayout(v, 1)
        for w in b.findChildren(QLabel):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        return self._add(b)

    def two_way(self, a: str, b: str, right: bool, fn) -> None:
        """Dos opciones, una a cada lado."""
        seg = QFrame()
        seg.setObjectName("fmSeg")
        seg.setFixedHeight(36)
        h = QHBoxLayout(seg)
        h.setContentsMargins(3, 3, 3, 3)
        for k, t in ((False, a), (True, b)):
            x = QPushButton(tr(t))
            x.setCheckable(True)
            x.setChecked(k == right)
            x.setStyleSheet("padding: 0 6px;")
            x.clicked.connect(lambda _=0, k=k: (fn(k), self.show()))
            h.addWidget(x, 1)
        self._add(seg)

    def check(self, text: str, on: bool, fn, foot: bool = False) -> QCheckBox:
        c = QCheckBox(tr(text))
        c.setChecked(on)
        c.toggled.connect(lambda y: (fn(y), self.show()))
        (self.foot if foot else self.lay).addWidget(c)
        return c

    def link(self, text: str, fn):
        return self._add(_w().button(text, fn, name="fwLink"))

    def low(self, text: str) -> None:
        if text:
            self.foot.addWidget(_w().label(text))

    def button(self, text: str, fn, primary: bool = True, able: bool = True):
        b = _w().button(text, fn, primary=primary)
        b.setMinimumHeight(34)
        b.setEnabled(able)
        self.foot.addWidget(b)
        if primary:
            self.primary = b
        return b

    def note(self, title: str, text: str, kind: str = "fmNote", *buttons) -> None:
        F = _w()
        f = QFrame()
        f.setObjectName(kind)
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 9, 12, 9)
        v.addWidget(F.label(f"<b>{tr(title)}</b><br>{tr(text)}", "fmBody"))
        if buttons:
            for b in buttons:
                v.addWidget(b)
        self._add(f)

    def _errors(self) -> None:
        """Lo que no sale, arriba, con a dónde ir."""
        F, mine = _w(), {x["id"] for k in ("members", "plates", "beads", "rules", "bends") for x in self.w.get(k) or ()}
        rows = {**{f["feature"]: f["message"] for f in self.v.s.failed if f["feature"] in mine}, **self.s["errors"]}
        for i, text in list(rows.items())[:3]:
            self.note(self.name_of(i), text + (f" (+{len(rows) - 3})" if len(rows) > 3 and i == list(rows)[2] else ""), "fmWarn", F.button("Ir", lambda i=i: self.show_one(i)))
        if self.v.s.error:
            self.say(self.v.s.error, "fmBad")

    def show_one(self, i: str) -> None:
        if i[0] == "c":
            self.v.set_tool("select")
            self.tab, self.sel, self.psel = "lines", set(), {b["at"] for b in self.w["bends"] if b["id"] == i}
            self.show()
        elif i[0] == "r":
            self.v.set_tool("select")
            self.tab = "lines"
            self.pick_rule(WS.find(self.w, i))
        elif i[0] == "m":
            self.sel = {k for k, _ in WB.chain(self.w, W.find(self.w, i)["line"])}
            self._load_member()
            self.v.set_tool("wl_member")
        elif i[0] == "g":
            self._load_plate(i)
        else:
            b = W.find(self.w, i)
            self.v.set_tool("wl_bead")
            self.beads, self.two = set(), [k for k in (b["a"], b["b"]) if k in W.bodies(self.w)]
            if len(self.two) == 2:
                self._why_not()
        self.show()

    # --- Líneas
    def _p_lines(self) -> None:
        n, w = len(self.lines), self.w
        ls, ps = [k for k in self.lines if k in self.sel], [k for k in self.nodes if k in self.psel]
        if self.clash:
            text, name, bad = self.clash
            F = _w()
            self.note(f"{tr(name)}: {tr('no se puede')}", text + ("." if not bad else tr(". Quita o cambia una de estas:")), "fmWarn",
                      *(F.button(self.name_of(i), lambda i=i: self.pick_rule(WS.find(self.w, i))) for i in bad[:4] if any(r["id"] == i for r in w["rules"])))
        if not n:
            self.say("Dibuja el esqueleto: una línea por cada trozo de tubo o de perfil. Luego se elige con qué se hacen.", "fmBody")
            self._how()
        elif not ls and not ps:
            self._p_state()
            if self.v.tool in DRAW:
                self._how()
        else:
            self.head("Elegido", " · ".join(t for t in (f"{len(ls)} {'líneas' if len(ls) > 1 else 'línea'}" if ls else "", f"{len(ps)} {'puntos' if len(ps) > 1 else 'punto'}" if ps else "") if t))
            self._p_picked(ls, ps)
        if ls:
            self.button(f"Borrar {len(ls)} líneas" if len(ls) > 1 else "Borrar la línea", self.delete, False)
        self.button("Elegir su perfil", lambda: self.v.set_tool("wl_member"), able=bool(n))

    def _how(self) -> None:
        self.say("Clic pone un punto; el siguiente va por un eje, a otro punto, a un medio o a una línea. Escribe la medida y pulsa Intro. Esc acaba.")
        self.say("Tab cambia el plano en el que dibujas, sin parar. El botón central gira la vista.")

    def _p_state(self) -> None:
        """Sin nada elegido: qué falta por fijar y qué hay puesto."""
        n, w, rep = len(self.lines), self.w, self.rep
        bare = sum(not m for _a, _b, m in self.lines.values())
        self.say((f"{n} líneas" if n > 1 else "Una línea") + (f" · {bare} sin perfil" if bare else ""), "fmBody")
        if rep.ok and not rep.dof:
            self.note("Todo fijado", "Cada punto tiene su sitio: solo cambia si cambias una cota.", "fmGood")
        elif rep.ok:
            k = len(rep.free)
            self.note("Queda por fijar", f"{k} de {len(self.nodes)} puntos se pueden mover: están en azul. Ponles una cota o una relación." if k != 1 else "Un punto se puede mover: está en azul. Ponle una cota o una relación.", "fmInfo")
            self.link("Elegir los que faltan", lambda: (self.sel.clear(), self.psel.clear(), self.psel.update(rep.free), self.v.set_tool("select"), self.show()))
        ruled = {r["of"][0] for r in w["rules"] if r["type"] == "axis"}
        if not any(r["type"] == "fixed" for r in w["rules"]) or any(k not in ruled and WS.axis_of(p, q) is not None for k, (p, q, _m) in self.lines.items()):
            self.link("Poner lo que ya se cumple", self.infer)
            self.say("Un punto fijo y qué líneas van por X, Y o Z. No mueve nada.")
        dims = [r for r in w["rules"] if r["type"] in WS.DIMS]
        if dims:
            self.head("Cotas", str(len(dims)))
            for r in dims[:30]:
                self._rule(r)
        rest = [r for r in w["rules"] if r["type"] not in WS.DIMS]
        if rest:
            self.head("Relaciones", str(len(rest)))
            for r in rest[:40]:
                self._rule(r)
        if self.v.tool not in DRAW:
            self.say("Toca una línea o un punto para ponerle una cota o una relación.")

    def _rule(self, r: dict) -> None:
        """Una fila: la relación (clic la enseña) o la cota con su casilla, y × para quitarla."""
        F = _w()
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        b = F.button(self.rule_text(r), lambda: self.pick_rule(r), name="fwLink")
        b.setStyleSheet(f"text-align: left; color: {T.TEXT_SOFT}; font-weight: 500;")
        b.setMinimumWidth(40)
        h.addWidget(b, 1)
        if r["type"] in WS.DIMS:
            e = self.field("dim_" + r["id"], r["value"], lambda t: self._again(r, t), tip="Grados" if r["type"] == "angle" else "Un número o una cuenta con tus parámetros")
            e.setFixedWidth(84)
            e.setAccessibleName(self.rule_text(r))
            h.addWidget(e)
        x = F.button("×", lambda: self.drop_rule(r["id"]), name="fwLink")
        x.setFixedWidth(20)
        x.setToolTip(tr("Quitar"))
        x.setAccessibleName(tr("Quitar") + " " + self.rule_text(r))
        h.addWidget(x)
        self._add(box)

    def _again(self, r: dict, text: str) -> None:
        if not text:
            return self.drop_rule(r["id"])
        self.put_rule(r["type"], r["of"], self.number(text))

    def _p_picked(self, ls: list[str], ps: list[str]) -> None:
        """Lo que se puede poner a lo elegido, y lo que ya tiene."""
        w, pts = self.w, {k: p for k, (p, _f) in self.nodes.items()}

        def dim(text, kind, of, now, deg=False):
            r = next((r for r in w["rules"] if r["type"] == kind and set(r["of"]) == set(of)), None)
            self.line(text, self.field(kind, r["value"] if r else round(now, 6), lambda t: self.put_rule(kind, of, self.number(t)) if t else r and self.drop_rule(r["id"]),
                                       tip="Grados" if deg else "Un número o una cuenta con tus parámetros"))
            self.say("Manda: el resto se adapta." if r else "Lo que mide ahora. Escribe otra para que mande.")
        acts = []
        if len(ls) == 1 and not ps:
            p, q, _m = self.lines[ls[0]]
            dim("Largo", "length", ls, math.dist(p, q))
            acts = [(f"Por {'XYZ'[k]}", lambda k=k: self.one("axis", ls, axis=k)) for k in range(3)]
        elif len(ls) >= 2 and not ps:
            if len(ls) == 2:
                dim("Ángulo", "angle", ls, WS.angle(w, *ls, pts), True)
            acts = [(t, lambda k=k: self.relate(k)) for k, t in (("parallel", "Paralelas"), ("perpendicular", "Perpendiculares"), ("equal", "Iguales"), ("plane", "En un plano"))]
        elif len(ps) == 1 and not ls:
            self.say("X {} · Y {} · Z {}".format(*(WP.num(c, 2) for c in pts[ps[0]])), "fmBody")
            acts = [("Fijarlo aquí", lambda: self.one("fixed", ps))]
        elif len(ps) == 2 and not ls:
            dim("Distancia", "distance", ps, math.dist(pts[ps[0]], pts[ps[1]]))
            acts = [("Juntarlos", self.join)]
        elif len(ps) == 1 and len(ls) == 1:
            a, b, _m = self.lines[ls[0]]
            off = _off(pts[ps[0]], a, b)
            x = W.find(w, ls[0])
            if ps[0] in (x["a"], x["b"]):
                self.say("El punto es una punta de esa línea.")
            else:
                if off > 1e-6:
                    dim("Distancia", "distance", [*ps, *ls], off)
                acts = [("Sobre la línea", lambda: self.one("on", [*ps, *ls])), ("En su medio", lambda: self.one("middle", [*ps, *ls]))]
        elif len(ps) + len(ls) >= 3:
            acts = [("En un plano", lambda: self.relate("plane"))]
        node = self._bendable(ls, ps)
        if node:
            b = WB.at(w, node)
            self.head("Tubo doblado")
            self.line("Radio", self.field("bend", b["r"] if b else "", lambda t: self.bend(node, t), tip="En el centro del tubo. Un número o una cuenta con tus parámetros"))
            self.say("Las dos líneas son un solo tubo, doblado por su centro." if b else "Escribe un radio y las dos líneas serán un solo tubo doblado.")
            if b:
                self.link("Quitar la curva", lambda: self.bend(node, ""))
        if acts:
            F = _w()
            self.head("Relación")
            box = QWidget()
            g = QGridLayout(box)
            g.setContentsMargins(0, 0, 0, 0)
            g.setSpacing(6)
            wide = 3 if len(acts) == 3 else 2
            for i, (t, fn) in enumerate(acts):
                b = F.button(t, fn)
                b.setMinimumHeight(32)
                g.addWidget(b, i // wide, i % wide)
            self._add(box)
        have = [r for r in w["rules"] if set(r["of"]) & {*ls, *ps} and not (r["type"] in WS.DIMS and set(r["of"]) == {*ls, *ps})]
        if have:
            self.head("Ya tiene", str(len(have)))
            for r in have[:20]:
                self._rule(r)

    # --- Trozos
    def _p_member(self) -> None:
        F, m, p = _w(), self.m, self.m["profile"]
        n, total = len(self.sel), len(self.lines)
        self.head("Líneas elegidas", f"{n} de {total}")
        if not total:
            self.say("Dibuja antes las líneas.", "fmBody")
        elif not n:
            self.say("Toca en el dibujo las que llevan el mismo perfil.", "fmBody")
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        for t, fn in (("Todas", lambda: self._some(set(self.lines))), ("Las que no tienen", lambda: self._some({k for k, x in self.lines.items() if not x[2]})),
                      ("Ninguna", lambda: self._some(set()))):
            h.addWidget(F.button(t, fn, name="fwLink"))
        h.addStretch(1)
        self._add(box)
        self.head("Perfil")
        box = QWidget()
        g = QGridLayout(box)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        for i, (k, t, fams) in enumerate((*FAMS, ("", "Más perfiles…", ()))):
            b = QPushButton()
            b.setObjectName("fwKind")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedHeight(64)
            b.setAccessibleName(tr(t))
            on = p["family"] in fams if k else not any(p["family"] in f for _k, _t, f in FAMS)
            b.setChecked(on)
            b.clicked.connect(lambda _=0, k=k, b=b, on=on: (b.setChecked(on), self.family(k) if k else self.more()))
            v = QVBoxLayout(b)
            v.setContentsMargins(2, 5, 2, 4)
            v.setSpacing(1)
            ic = QLabel()
            ic.setAlignment(Qt.AlignCenter)
            if k:
                ic.setPixmap(WA.section(next(q for q in self.lib.items if q["family"] == fams[0] and q["id"] == self._sample(k)), 24, ACCENT if on else T.TEXT_SOFT))
            else:
                ic.setPixmap(WA.section(p, 24, ACCENT) if on else RI.pixmap("asm_list", 22, T.TEXT_SOFT))
            tx = F.label(t, "fmHint")
            tx.setAlignment(Qt.AlignCenter)
            tx.setStyleSheet(f"font-size: 10px; color: {RI.STRONG if on else T.TEXT_SOFT};")
            for x in (ic, tx):
                x.setAttribute(Qt.WA_TransparentForMouseEvents)
                v.addWidget(x)
            g.addWidget(b, i // 4, i % 4)
        self._add(box)
        own = next((f for _k, _t, f in FAMS if p["family"] in f), None)
        if own:
            items = [q for q in self.lib.items if q["family"] in own]
            sizes = dict.fromkeys(size_of(q) for q in items)
            self.line("Medida", self.combo("size", [(x, x) for x in sizes], size_of(p), lambda x: self.use_profile(self._closest(items, x))))
            thick = [q for q in items if size_of(q) == size_of(p)]
            if p["kind"] in SPLIT:
                self.line("Espesor", self.combo("t", [(q["id"], F.written(q["dims"]["t"]) + " mm") for q in thick], p["id"], lambda x: self.use_profile(self.lib.get(x))))
        else:
            self.line("Medida", F.label(p["name"], "fmBody", False))
        b = self.fields["material"] = F.button(tr("Cada uno, el suyo") if m["material"] is None else m["material"] or tr("Sin material"), self.pick_material, "Elegir el material")
        self.line("Material", b)
        self.line("Nombre", self.field("name", m["name"], lambda t: m.update(name=t[:60]), "Pata, marco… (si quieres)" if m["name"] is not None else "cada uno, el suyo", "Sale en el árbol y en la lista de corte"))
        self.head("Por dónde pasa la línea")
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        nine = QFrame()
        nine.setObjectName("fwNine")
        nine.setFixedSize(84, 78)
        g = QGridLayout(nine)
        g.setContentsMargins(10, 9, 10, 9)
        for r, y in enumerate((1, 0, -1)):
            for c, x in enumerate((-1, 0, 1)):
                b = QPushButton()
                b.setCheckable(True)
                b.setChecked(m["align"] == (x, y))
                b.setAccessibleName(tr({1: "Arriba", 0: "En medio", -1: "Abajo"}[y]) + ", " + tr({-1: "izquierda", 0: "centro", 1: "derecha"}[x]))
                b.clicked.connect(lambda _=0, at=(x, y): (m.update(align=at), self.fill()))
                g.addWidget(b, r, c, Qt.AlignCenter)
        h.addWidget(nine)
        h.addWidget(F.label({"out": "Por fuera: las líneas son la medida exterior de la pieza.", None: "Cada trozo, por el punto que ya tiene.", (0, 0): "Por el centro del perfil."}.get(
            m["align"], "Por ese punto de la sección, en todos igual."), "fmHint"), 1)
        self._add(box)
        self.check("Que las líneas sean la medida de fuera", m["align"] == "out", lambda y: m.update(align="out" if y else (0, 0)))
        self.line("Girar", self.field("angle", m["angle"], lambda t: m.update(angle=self.number(t or "0", None)), "°" if m["angle"] is not None else "cada uno, el suyo"))
        kg, _calc, warn = PF.weight(p)
        src = (p.get("source") or {}).get("name", "")
        rho = W.density(m["material"], self.rho())
        self.low((f"Pesa unos {WP.num(kg * rho / PF.DENSITY, 2)} kg por metro." if rho else "Sin la densidad de su material no se sabe lo que pesa.") + (f" Según {src}." if src else " Calculado con su sección.") + (f" {warn}." if warn else ""))
        has = sum(self.lines[k][2] for k in self.sel)
        if has:
            self.button("Quitar el perfil", self.delete, False)
        self.button((f"Cambiar {one} trozos" if (one := len({WB.chain(self.w, k)[0][0] for k in self.sel})) > 1 else "Cambiar el trozo") if has and has == n else f"Poner el perfil en {n} líneas" if n != 1 else "Poner el perfil en la línea",
                    self.put_member, able=bool(n))

    def _some(self, ks: set) -> None:
        self.sel = ks
        self._load_member()
        self.show()

    def _sample(self, k: str) -> str:
        ids = next(f for n, _t, f in FAMS if n == k)
        return next(p["id"] for p in self.lib.search(FIRST[k]) if p["family"] in ids and p["family"] == ids[0])

    def _closest(self, items: list, size: str) -> dict:
        """Esa medida, con el espesor más parecido al de ahora."""
        t = self.m["profile"]["dims"].get("t", 0)
        return min((q for q in items if size_of(q) == size), key=lambda q: abs(q["dims"].get("t", 0) - t))

    # --- Esquinas
    def _p_corner(self) -> None:
        F = _w()
        if not self.corner:
            self.say("Aún no hay dos trozos que se encuentren.", "fmBody")
            return
        c, now, gap = self._here()
        names = {r: x["name"] or x["size"] for x in self.cut["rows"] for r in x["ids"]}
        n = len(self.corner)
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(F.label(tr("ESQUINA") + f" {self.c['i'] + 1} {tr('DE')} {n}", "fmLbl", False), 1)
        for t, d, tip in (("‹", -1, "La anterior"), ("›", 1, "La siguiente")):
            b = F.button(t, lambda d=d: self.corner_go(self.c["i"] + d), tip)
            b.setAccessibleName(tr(tip))
            b.setFixedWidth(30)
            h.addWidget(b)
        self._add(box)
        self.say(f"{names.get(c['a'], '?')} (A) con {' y '.join(dict.fromkeys(names.get(k, '?') for k in c['b']))} (B)" + ("." if c["pair"] else ": solo cambia la punta de A."), "fmBody")
        how = self.c["how"] or now
        for k, t, text in WP.PAIR if c["pair"] else WP.ONE:
            art = {"cope": "cope"}.get(k, k)
            self.card(art, t, text, how == k, lambda k=k: (self.c.update(how=k), self.fill()))
        self.line("Separación", self.field("gap", self.c.get("gap_text", gap), lambda t: self.c.update(gap_text=self.number(t or "0", None)), "0"))
        same = len(WP.alike(self.corner, c))
        if same > 1:
            self.check(f"En las {same} esquinas iguales", self.c["all"], lambda y: self.c.update(all=y), True)
        word = {"miter": "Usar inglete", "a": "Que siga A", "b": "Que siga B", "cope": "Adaptar la punta", "butt": "Cortar a tope"}.get(how, "Usar")
        self.button(word, self.put_corner, able=bool(how) and (how != now or "gap_text" in self.c))

    # --- Placas
    def _where(self, one: str, many: str) -> None:
        """A cuántos sitios va, y el botón."""
        n = len(self.spots)
        if self.edit:
            same = len(WP.same_plates(self.w, W.find(self.w, self.edit)))
            if same > 1:
                self.check(f"En las {same} iguales", self.all_same, lambda y: setattr(self, "all_same", y), True)
            self.button("Quitar", self.delete, False)
            self.button("Guardar el cambio", self.put_plates)
            return
        sig = {q["sig"] for q in self.spot if q["key"] in self.spots}
        have = {WP.spot_of(self.w, g) for g in self.w["plates"]}
        like = {q["key"] for q in self.spot if q["sig"] in sig and q["key"] not in have}
        if n and like - self.spots:
            b = _w().button(f"Elegir los {len(like)} sitios iguales", lambda: (self.spots.update(like), self.show()), name="fwLink")
            self.foot.addWidget(b)
        self.low(f"Va en {n} sitios: toca otro círculo para ponerla o quitarla." if n > 1 else "Va en un sitio: toca otro para añadirlo." if n else "Toca los círculos donde la quieres.")
        self.button(f"Poner {n} {many}" if n != 1 else f"Poner la {one}" if one != "pie" else "Poner el pie", self.put_plates, able=bool(n))

    def _p_gusset(self) -> None:
        g = self.g
        self.say("Refuerza una esquina por dentro.", "fmBody")
        self.two_way("Plana", "De chapa plegada", g["fold"], lambda y: g.update(fold=y))
        self.line("Lados", *self._sides(g))
        self.line("Espesor", self.mm(g, "t"))
        self.check("Punta recortada, para que pase el cordón", bool(g["snip"]), lambda y: g.update(snip=10.0 if y else 0.0))
        if g["snip"]:
            self.line("Recorte", self.mm(g, "snip"))
        if g["fold"]:
            self.line("Pestaña", self.mm(g, "flange", 0.0, "5 × espesor"))
            self.line("Radio", self.mm(g, "radius", 0.0, "como el espesor"))
            self.say("La de chapa plegada se abre en «Chapa» y da su desplegado.")
            if self.edit and (self.s["plates"].get(self.edit) or {}).get("recipe"):
                self.link("Ver el desplegado", self.open_fold)
        self._where("cartela", "cartelas")

    def _sides(self, d: dict) -> list:
        def one(i):
            def use(t):
                d["size"] = [*d["size"][:i], self.number(t), *d["size"][i + 1:]]
            e = self.field(f"side{i}", d["size"][i], use)
            e.setAccessibleName(tr("Lado") + f" {i + 1}")
            return e
        return [one(0), _w().label("×", "fmHint", False), one(1)]

    def _p_end(self) -> None:
        e = self.e
        if not self.edit:
            for k, t, text in (("cap", "Tapa", "Cierra la punta de un tubo."), ("foot", "Pie o placa en la punta", "Para apoyar, atornillar o sujetar algo."),
                               ("side", "Placa en un costado", "Toca el costado del trozo donde la quieres.")):
                self.card("cap" if k == "cap" else "foot", t, text, e["what"] == k, lambda k=k: (e.update(what=k), self.spots.clear(), self.show()))
        if e["what"] == "cap":
            self.line("Espesor", self.mm(e, "cap"))
            self.say("Con el contorno del tubo. El trozo se acorta lo que mide la tapa: la medida total no cambia.")
        else:
            self.line("Lados", *self._sides(e))
            self.line("Espesor", self.mm(e, "t"))
            self.check("Con taladros", e["holes"], lambda y: e.update(holes=y))
            if e["holes"]:
                self.line("Cuántos", self.combo("n", [(4, "4, en las esquinas"), (2, "2, a los lados"), (1, "1, en el centro")], e["n"], lambda x: (e.update(n=x), self.show())))
                self.line("Diámetro", self.mm(e, "d"))
                if e["n"] != 1:
                    self.line("Al borde", self.mm(e, "edge"))
        if e["what"] == "side" and not self.edit:
            self.low("Cada clic en un costado pone una placa ahí.")
        else:
            self._where({"cap": "tapa", "foot": "pie", "side": "placa"}[e["what"]], {"cap": "tapas", "foot": "pies", "side": "placas"}[e["what"]])

    # --- Cordones
    def _p_bead(self) -> None:
        F, b = _w(), self.b
        ps = self.places()
        chosen = [q for q in ps if q["key"] in self.beads]
        if len(self.two) == 2 and self.gap:
            names = self.names
            go = [F.button("Alargar hasta tocar", self.reach, primary=True)] if self.gap_far else []
            if self.gap_at:
                at = self.gap_at
                go.append(F.button("Ir al punto", lambda: self.v.v.go_to([[x - 40 for x in at], [x + 40 for x in at]])))
            self.note(f"{names[self.two[0]]} y {names[self.two[1]]}", self.gap + "." + (" Así no se puede poner un cordón." if self.gap_far else ""), "fmNote", *go)
        self.head("Tipo")
        n = {k: sum(q["kind"] == k for q in ps) for k in W.BEADS}
        for k, art, text in (("fillet", "fillet", "Rellena un rincón."), ("butt", "bead_butt", "Une dos cantos, como en los ingletes.")):
            self.card(art, W.BEADS[k], text, b["type"] == k, lambda k=k: (b.update(type=k), self.beads.clear(), self.show()), able=not self.touch_ok() or bool(n[k]))
        self.line("Grosor (a)" if b["type"] == "fillet" else "Grosor (s)", self.field("bead", b["size"], lambda t: b.update(size=float(PA.number(self.number(t), self.vals())))))
        self.line("Largo", self.field("len", b["len"], lambda t: b.update(len=float(PA.number(self.number(t), self.vals())) if t else None), "todo")) if not b["pitch"] else None
        self.two_way("Continuo", "A tramos", bool(b["pitch"]), lambda y: b.update(pitch={"len": 30.0, "gap": 40.0} if y else None))
        if b["pitch"]:
            for k, t in (("len", "Cada tramo"), ("gap", "Hueco")):
                self.line(t, self.field("pitch_" + k, b["pitch"][k], lambda x, k=k: b["pitch"].update({k: float(PA.number(self.number(x), self.vals()))})))
        if b["type"] == "fillet":
            self.check("Por los dos lados", b["both"], lambda y: b.update(both=y))
        self.head("Símbolo en el plano")
        lines = chosen[0]["lines"] if chosen else [[[0, 0, 0], [60, 0, 0]]]
        self._add(WA.Symbol(W.symbol({**self._bead_data(), "type": b["type"]}, lines)))
        self.note("PhootFlow no calcula si aguanta", NOTE)
        k = len(chosen)
        same = self.alike_beads()
        if k and len(same) > k:
            self.foot.addWidget(F.button(f"Elegir los {len(same)} sitios iguales", lambda: (self.beads.update(q["key"] for q in same), self.show()), name="fwLink"))
        done = sum(bool(q["bead"]) for q in chosen)
        self.low("" if k or not ps else f"{sum(bool(q['bead']) for q in ps)} de {len(ps)} sitios soldados. Toca una línea verde para soldarla.")
        if done:
            self.button(f"Quitar {done} cordones" if done > 1 else "Quitar el cordón", self.delete, False)
        self.button("Soldar todo lo que se toca…", self.weld_all, False, bool(ps))
        self.button((f"Cambiar {k} cordones" if k > 1 else "Cambiar el cordón") if done and done == k else f"Soldar {k} sitios" if k > 1 else "Soldar aquí", self.put_beads, able=bool(k))

    # --- Lista
    def _p_list(self) -> None:
        F, w = _w(), self.w
        self.head("Tus barras")
        shops = self.shops.all()
        if shops:
            self.line("Taller", self.combo("shop", [("", "Sin decir"), *((s["id"], s["name"]) for s in shops)], w.get("shop") or "", self.set_shop))
        lens = {g["bar"] for g in self.plan}
        self.line("Largo", self.field("bar", lens.pop() if len(lens) == 1 else w["bar"], self.set_bar))
        self.line("Corte", self.field("kerf", w["kerf"], self.set_kerf))
        self.say("El ancho del corte es lo que se come la sierra. Se guarda para la próxima vez.")
        long = [(g, k) for g in self.plan for k in g["too_long"]]
        if long:
            g, k = long[0]
            r = next(r for r in self.cut["rows"] if r["letter"] == k)
            self.note("Un trozo no cabe en la barra", f"{r['name'] or r['size']} mide {WP.num(r['length'])} mm y tus barras son de {WP.num(g['bar'])}. Pártelo en dos y suéldalo, o cambia la barra.", "fmWarn",
                      F.button("Partir el trozo…", self.split, primary=True), F.button("Cambiar la barra", lambda: (self.fields["bar"].setFocus(), self.fields["bar"].selectAll())))
        self.head("Hace falta")
        box = QFrame()
        box.setObjectName("fwBox")
        g = QGridLayout(box)
        g.setContentsMargins(12, 8, 12, 8)
        rows = [((f"Barras de {WP.num(p['bar'] / 1000, 2)} m" + (f" · {p['size']}" if len(self.plan) > 1 else "")), str(len(p["bars"]))) for p in self.plan]
        lefts = [b["left"] for p in self.plan for b in p["bars"]]
        rows += [("Sobrante mayor", f"{WP.num(max(lefts))} mm")] if lefts else []
        rows += [("Peso de los trozos", self.weighs(self.cut["rows"])), ("Peso con las placas", self.weighs())]
        for i, (a, b) in enumerate(rows):
            g.addWidget(F.label(a, "fmHint"), i, 0)
            x = F.label(b, "fmBody", False)
            x.setStyleSheet(f"color: {RI.STRONG}; font-weight: 700;")
            g.addWidget(x, i, 1, Qt.AlignRight)
        g.setColumnStretch(0, 1)
        self._add(box)
        self.say("El largo es de punta a punta. En los ingletes, el del lado más largo.")
        if any(r["bends"] for r in self.cut["rows"]):
            self.say("El de un tubo doblado se mide por su centro. Al doblarlo se estira: el ajuste lo pone tu taller.")
        self.say("El reparto es una propuesta: puede haber otro mejor. El peso sale de los kg por metro de cada perfil.")
        some = bool(self.cut["rows"] or self.cut["plates"])
        self.low("En PDF para el taller o en CSV para una hoja de cálculo.")
        self.button("Copiar la tabla", self.copy_table, False, some)
        self.button("Guardar la lista…", self.save_list, able=some)

    def _table(self) -> None:
        t, rows = self.rows, self.cut["rows"]
        t.blockSignals(True)
        t.setRowCount(len(rows))
        many = len({(r["size"], r["material"]) for r in rows}) > 1
        for i, r in enumerate(rows):
            cells = (r["letter"], (r["name"] or r["size"]) + (f" · {r['size']}" if many and r["name"] else ""), str(r["count"]), f"{WP.num(r['length'])} mm", WP.cuts(r), "—" if r["kg"] is None else f"{WP.num(r['kg'])} kg")
            for c, x in enumerate(cells):
                it = QTableWidgetItem(x)
                if c == 0:
                    it.setTextAlignment(Qt.AlignCenter)
                    it.setForeground(QColor(self.color_of(r["letter"])))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                elif c > 1:
                    it.setTextAlignment((Qt.AlignRight if c in (2, 3, 5) else Qt.AlignLeft) | Qt.AlignVCenter)
                t.setItem(i, c, it)
        t.setCurrentCell(self.row, 1 if self.row >= 0 else -1)
        t.blockSignals(False)
        t.setMinimumHeight(min(6, max(2, len(rows))) * 27 + 30)
        one = rows[0] if rows and not many else None
        self.t_head.setText("  " + (f"{one['size']} · {one['material']} · " if one else "") + f"{sum(r['count'] for r in rows)} trozos")
        self.also.setText(tr("Además: ") + " · ".join(f"{r['count']} × {r['name'].lower()} {WP.plate_size(r)} mm" for r in self.cut["plates"]) if self.cut["plates"] else "")
        self.also.setVisible(bool(self.cut["plates"]))
        self.bars.show_plan(self.plan)
        self.b_head.setVisible(any(g["bars"] for g in self.plan))


def dot(color: str):
    from PySide6.QtGui import QIcon, QPixmap
    pm = QPixmap(12, 12)
    pm.fill(QColor(0, 0, 0, 0))
    from PySide6.QtGui import QPainter
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(2, 2, 8, 8, 2, 2)
    p.end()
    return QIcon(pm)


def _off(p, a, b) -> float:
    """Lo que separa un punto de una recta."""
    u = W.unit(W.sub(b, a))
    c = W.cross(u, W.sub(p, a))
    return math.sqrt(W.dot(c, c))


def _arc(lines: dict, w: dict, b: dict, vals: dict) -> list:
    """La curva dibujada entre las dos líneas del croquis."""
    ends = [(x["a"] == b["at"], lines[x["id"]]) for x in w["lines"] if b["at"] in (x["a"], x["b"])]
    if len(ends) != 2:
        return []
    try:
        r = PA.number(b["r"], vals)
        node = ends[0][1][0 if ends[0][0] else 1]
        u, v = (W.unit(W.sub(ln[1 if first else 0], node)) for first, ln in ends)
        half = math.acos(max(-1.0, min(1.0, W.dot(u, v)))) / 2
        mid = W.unit(W.add(u, v))
        c = W.add(node, mid, r / math.sin(half))
        p = W.sub(W.add(node, u, r / math.tan(half)), c)
        axis, turn = W.unit(W.cross(u, v)), math.pi - 2 * half
        return [W.add(c, WB.turned(p, axis, -turn * k / 16)) for k in range(17)]
    except (ValueError, ZeroDivisionError):
        return []
