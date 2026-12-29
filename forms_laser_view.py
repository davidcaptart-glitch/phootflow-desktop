"""«Piezas para láser» en la ventana de FORMS (lámina FormsLaser, D-300): la misma mesa en la pieza, la soldada y el ensamblaje.

Una pieza: su bruto alrededor de ella en el 3D («Bruto»), o el contorno al lado y qué se hace con cada agujero («Agujeros»). Varias: la
tabla por material y grueso, con las que no van al láser. Las cuentas son de `forms.laser`, en el proceso del motor y con Cancelar; lo que elige el
usuario se guarda con la pieza (`part["laser"]`) y se deshace. La pieza no cambia nunca.
"""
from __future__ import annotations

import json
import os
import time


import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLineEdit,
                               QPushButton, QRadioButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import qt_gc
import render_icons as RI
import shell_inside_old as OLD
import theme as T
from forms import laser as L
from forms import laser_out as LO
from forms import materials as FM
from forms import nest as NS
from forms.engine import EngineError
from forms.shops import Shops
from forms_nest_ui import NestBox
from forms_sheet_view import ACCENT, QSS, Flat, pill, tr
from render3d import gizmo as GZ
from textos import claro

num = L.num
TONES = (T.OK, T.TECH, "#B48CF2", T.WARN, "#5BC0C8", "#E58FB5")
HEAD = ("", "Pieza", "Del láser sale", "Cuántas", "Medida", "Una", "Todas", "Para el láser")
WAYS = {"raw": "En bruto", "flat": "Acabada", "sheet": "Acabada"}
MORE = f"""
QPushButton#flWay {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 9px; color: {RI.STRONG}; padding: 8px 4px; font-size: 12px; }}
QPushButton#flWay:hover {{ border-color: {T.MUTED}; }}
QPushButton#flWay:checked {{ background: {RI.veil(ACCENT, 34)}; border: 2px solid {ACCENT}; font-weight: 700; }}
QPushButton#fsLink {{ background: transparent; border: 0; color: {ACCENT}; font-weight: 700; padding: 3px 6px; }}
QFrame#flRow {{ background: transparent; border: 0; border-bottom: 1px solid {T.LINE}; }}
"""


def kg(v: float | None) -> str:
    from forms_mass_ui import kg as f
    return f(v)


class Plan(Flat):
    """El contorno que corta el láser, con las marcas y, a trazos, lo que no se corta."""

    def show_row(self, r: dict | None) -> None:
        self.row = r if r and r["sketch"] else None
        self.numbers = False
        if self.row is None:
            return self.show_unfold(None)
        u = r.get("u")
        if u is None:
            if getattr(self, "_of", None) is not r["sketch"]:
                self._of, self._u = r["sketch"], {"size": r["size"], "sketch": r["sketch"], "bends": [], "notes": [], "ok": True}
            u = self._u
        self.draw = self._things
        self.show_unfold(u)

    def _things(self, p, _me) -> None:
        r = self.row
        if not r.get("p"):
            return
        at, s = r["r"]["origin"], self._scale()
        busy: list = []
        for i, t in enumerate(r["p"]["things"]):
            c = QColor(TONES[i % len(TONES)])
            for x in t["spots"]:
                q = self.at((x["c"][0] - at[0], x["c"][1] - at[1]))
                rad = x.get("r", 0) * s
                p.setBrush(Qt.NoBrush)
                if t["do"] == "mark":
                    p.setPen(QPen(QColor(T.CROSS_WARN), 1.8))
                    k = max(5.0, L.CROSS * s)
                    p.drawLine(q - QPointF(k, 0), q + QPointF(k, 0))
                    p.drawLine(q - QPointF(0, k), q + QPointF(0, k))
                elif rad:
                    p.setPen(QPen(c, 2) if t["do"] == "cut" else QPen(c, 1.3, Qt.DashLine))
                    p.drawEllipse(q, rad, rad)
            x = t["spots"][0]
            q = self.at((x["c"][0] - at[0], x["c"][1] - at[1])) - QPointF(0, x.get("r", 0) * s + 20)
            while any(abs(q.x() - b.x()) < 90 and abs(q.y() - b.y()) < 27 for b in busy):
                q -= QPointF(0, 27)
            busy.append(q)
            pill(p, q, next(o["text"] for o in t["options"] if o["id"] == t["do"]), c, self.width())


# ---------------------------------------------------------------------------------------------- las cifras del taller
class ShopDialog(QDialog):
    """Qué planchas tiene el taller y lo que corta, por material. Vacío = no se sabe, y no se supone."""

    def __init__(self, view, shops: Shops, sid: str, material: str, t: float | None):
        from forms_panels import button, label
        super().__init__(view)
        self.v, self.shops, self.t = view, shops, t
        self.setWindowTitle(tr("Cifras del taller para el láser"))
        self.setStyleSheet(view.styleSheet() + QSS)
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(9)
        lay.addWidget(label("Lo que corta tu taller", "fmTitle", False))
        lay.addWidget(label("Lo que no escribas se queda sin decir: no se descarta ninguna pieza por ello.", "fmBody"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)
        g.setColumnStretch(1, 1)
        self.shop, self.mat = QComboBox(), QComboBox()
        self.f = {k: QLineEdit() for k in ("plates", "max", "hole", "edge", "face")}
        hole = tr("Agujero más pequeño") + (f" {tr('en')} {num(t, 3)} mm" if t else "")
        rows = (("Taller", self.shop, ""), ("Material", self.mat, ""), ("Planchas que tiene, en mm", self.f["plates"], tr("por ejemplo: 5, 8, 10, 12")),
                ("Grueso máximo que corta", self.f["max"], "mm"), (hole, self.f["hole"], "mm"), ("Creces por canto", self.f["edge"], num(L.EDGE)), ("Creces por cara", self.f["face"], num(L.FACE)))
        for i, (name, w, ph) in enumerate(rows):
            g.addWidget(label(name, "fmHint", False), i, 0)
            g.addWidget(w, i, 1)
            w.setAccessibleName(tr(name))
            if isinstance(w, QLineEdit):
                w.setPlaceholderText(ph)
        self.f["hole"].setEnabled(bool(t))
        lay.addLayout(g)
        lay.addWidget(label("Las creces valen para todos los materiales de ese taller.", "fmHint"))
        self.bad = label("", "fsBad")
        self.bad.hide()
        lay.addWidget(self.bad)
        h = QHBoxLayout()
        h.addStretch(1)
        for b in (button("Cancelar", self.reject), button("Guardar", self.save, "", True)):
            b.setAutoDefault(False)
            h.addWidget(b)
        lay.addLayout(h)
        have = shops.materials(sid)
        self._fill(sid, material if material in have or not material else next((m for m in have if material.startswith(m)), material))
        self.shop.activated.connect(self._shop)
        self.mat.activated.connect(lambda _i: self._fill(self.at[0], self.mat.currentData()))
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS

    def _fill(self, sid: str, mat: str) -> None:
        self.shop.clear()
        for p in self.shops.all() or [{"id": "", "name": tr("Mi taller")}]:                    # el primero se crea al guardar
            self.shop.addItem(p["name"], p["id"])
        self.shop.addItem(tr("Añadir taller…"), "+")
        self.shop.setCurrentIndex(max(0, self.shop.findData(sid)))
        self.mat.clear()
        names = self.shops.materials(self.shop.currentData())
        for m in names + ([mat] if mat and mat not in names else []):
            self.mat.addItem(tr(m), m)
        self.mat.setCurrentIndex(max(0, self.mat.findData(mat)))
        sid, mat = self.at = self.shop.currentData(), self.mat.currentData()
        c = self.shops.laser(sid, mat)
        self.f["plates"].setText(" · ".join(num(x, 3) for x in c["plates"]))
        for k in ("max", "edge", "face"):
            self.f[k].setText("" if c[k] is None else num(c[k], 3))
        own = ((self.shops.look(sid, mat, self.t) if self.t and sid else None) or {}).get("mins", {}).get("hole")
        self.f["hole"].setText("" if own is None else num(own, 3))

    def _shop(self, _i=0) -> None:
        sid = self.shop.currentData()
        try:
            if sid == "+":
                name = self.v._name(tr("Nombre del taller"), "")
                sid = self.shops.add(name)["id"] if name else self.at[0]
        except (OSError, ValueError) as e:
            self.v._warn(claro(e))
            sid = self.at[0]
        self._fill(sid, self.at[1])

    def _read(self, k: str) -> float | None:
        from forms import draft as DR
        t = self.f[k].text().strip().removesuffix("mm").strip()
        n = DR.number(t) if t else None
        if t and n is None:
            raise ValueError(f"«{t}» {tr('no es un número')}")
        return n

    def save(self) -> None:
        from forms import draft as DR
        try:
            t = self.f["plates"].text().replace("·", ";").replace(", ", ";").replace(" ", ";")
            parts = [x for x in t.split(";") if x and x != "mm"]
            plates = [DR.number(x) for x in parts]
            if None in plates:
                raise ValueError(tr("Escribe los gruesos separados por espacios: 5 8 10 12"))
            most, edge, face, hole = (self._read(k) for k in ("max", "edge", "face", "hole"))
            sid, mat = self.at
            sid = sid or self.shops.add(tr("Mi taller"))["id"]
            self.shops.set_laser(sid, mat, plates, most, edge, face)
            if hole is not None and self.t:
                old = self.shops.look(sid, mat, self.t) or {"mins": {}, "rule": {}}
                self.shops.save(sid, mat, self.t, {**old["mins"], "hole": hole}, old["rule"])
            self.shops.remember(sid, mat)
        except (OSError, ValueError) as e:
            self.bad.setText(claro(e))
            self.bad.show()
            return
        self.accept()


class DxfDialog(QDialog):
    """Un archivo por pieza, uno por grueso (pantalla 7) o uno por plancha, con las piezas repartidas (`forms_nest_ui`)."""

    def __init__(self, view, rows: list[dict]):
        from forms_panels import button, label
        super().__init__(view)
        self.setWindowTitle(tr("Guardar DXF para el láser"))
        self.setStyleSheet(view.styleSheet() + QSS)
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS
        self.setMinimumWidth(680)
        self.rows = rows
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(12)
        lay.addWidget(label("Guardar DXF para el láser", "fmTitle", False))
        h = QHBoxLayout()
        h.setSpacing(12)
        self.by = {}
        g = QButtonGroup(self)
        for k, t, say in (("piece", "Un archivo por pieza", "Cada contorno una vez, con cuántas hacen falta en el nombre."),
                          ("thickness", "Un archivo por grueso", "Las piezas del mismo material y grueso juntas, con todas sus copias."),
                          ("sheets", "Repartidas en planchas", "Un archivo por plancha, con las piezas colocadas para gastar menos.")):
            f = QFrame()
            f.setObjectName("fsCard")
            q = QVBoxLayout(f)
            q.setContentsMargins(14, 12, 14, 12)
            b = self.by[k] = QRadioButton(tr(t))
            b.setStyleSheet(f"QRadioButton {{ color: {RI.STRONG}; font-weight: 700; }} QRadioButton::indicator {{ width: 10px; height: 10px; border-radius: 7px; border: 2px solid {T.MUTED}; }}"
                            f" QRadioButton::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}")
            g.addButton(b)
            b.toggled.connect(self._say)
            q.addWidget(b)
            q.addWidget(label(say))
            names = [n for n, _r in LO.files(rows, k)] if k != "sheets" else []
            for n in names[:5]:
                q.addWidget(label(n, "fmBody"))
            if len(names) > 5:
                q.addWidget(label(f"{tr('Y otros')} {len(names) - 5}."))
            q.addStretch(1)
            h.addWidget(f, 1)
        lay.addLayout(h)
        self.nest = NestBox(rows, view.cfg)
        self.nest.hide()
        self.nest.changed.connect(self._say)
        lay.addWidget(self.nest, 1)
        layers = {e.get("layer") for r in rows for e in r["sketch"]["entities"]}
        self.marks, self.bends = QCheckBox(tr("Las marcas, en su propia capa")), QCheckBox(tr("Las líneas de pliegue, en su propia capa"))
        h = QHBoxLayout()
        for c, on in ((self.marks, L.MARKS in layers), (self.bends, bool({L.S.UP, L.S.DOWN} & layers))):
            c.setChecked(True)
            c.setVisible(on)
            h.addWidget(c)
        h.addStretch(1)
        lay.addLayout(h)
        lay.addWidget(label("En milímetros y a tamaño real. El DXF lleva solo líneas: los rótulos no van, y el láser no los corta. «Por grueso» pone las piezas una al lado de otra: "
                            "no las reparte para ahorrar chapa.", "fmBody"))
        h = QHBoxLayout()
        h.addWidget(label("Se guarda también una lista con cuántas, material y grueso."), 1)
        h.addWidget(button("Cancelar", self.reject))
        self.ok = button("Guardar", self.accept, "", True)
        h.addWidget(self.ok)
        lay.addLayout(h)
        self.by["piece"].setChecked(True)

    def choice(self) -> str:
        return next(k for k, b in self.by.items() if b.isChecked())

    def plates(self) -> dict | None:
        return self.nest.plan if self.choice() == "sheets" else None

    def _say(self, _on=None) -> None:
        if hasattr(self, "ok"):
            on = self.choice() == "sheets"
            self.nest.setVisible(on)
            plan = self.nest.plan or {"sheets": [], "bad": []}
            n = len(plan["sheets"]) if on else len(LO.files(self.rows, self.choice()))
            self.ok.setEnabled(not on or bool(n) and not plan["bad"])
            self.ok.setText(tr("Guardar 1 archivo…") if n == 1 else tr("Guardar {} archivos…").format(n))


# ---------------------------------------------------------------------------------------------- la mesa
class LaserDesk(QObject):
    """La herramienta «Piezas para láser» de una `FormsView` o de una `AssemblyView`."""

    def __init__(self, ui):
        super().__init__(ui)
        self.ui, self.v = ui, ui.v
        self.shops = Shops(self.v.cfg)
        self.rows: list[dict] = []
        self.at, self.sel, self.step = "", "", ""              # la que se ve de cerca; la fila elegida; bruto | cuts
        self.off: set[str] = set()                              # filas sin marcar
        self.error, self.stopped, self.was = "", False, False
        self._got = self._asked = None
        self._seen: dict = {}
        self._done: dict = {}
        self._doc = ""
        self._again = QTimer(self, singleShot=True, interval=80, timeout=self.look)
        self._parts()

    # ------------------------------------------------------------------ piezas de la ventana
    def _parts(self) -> None:
        from forms_panels import button, label
        self.pane = QFrame()
        self.pane.setObjectName("fsPane")
        self.pane.setMinimumWidth(1)
        self.pane.setStyleSheet(QSS)
        lay = QVBoxLayout(self.pane)
        lay.setContentsMargins(1, 0, 0, 0)
        lay.setSpacing(0)
        top = QFrame()
        top.setObjectName("fsHead")
        h = QHBoxLayout(top)
        h.setContentsMargins(14, 8, 12, 8)
        self.t_pane = label("Lo que corta el láser", "fmTitle", False)
        h.addWidget(self.t_pane)
        h.addWidget(label("en milímetros", "fmHint", False), 1)
        self.legend = label("", "fmHint", False)
        self.legend.setText(f"<span style='color:{RI.STRONG}'>━</span> {tr('Corte')}&nbsp;&nbsp;<span style='color:{T.CROSS_WARN}'>+</span> {tr('Marca')}&nbsp;&nbsp;"
                            f"<span style='color:{T.MUTED}'>╍</span> {tr('No se corta')}")
        h.addWidget(self.legend)
        lay.addWidget(top)
        self.plan = Plan()
        lay.addWidget(self.plan, 1)
        # debajo
        self.list = QFrame()
        self.list.setObjectName("fsList")
        self.list.setStyleSheet(QSS + MORE)
        self.list.setFixedHeight(236)
        lay = QVBoxLayout(self.list)
        lay.setContentsMargins(16, 10, 16, 8)
        lay.setSpacing(4)
        h = QHBoxLayout()
        self.t_list = label("", "fmTitle", False)
        self.t_hint = label("", "fmHint", False)
        self.t_hint.setMinimumWidth(1)
        self.t_total = label("", "fsStrong", False)
        h.addWidget(self.t_list)
        h.addWidget(self.t_hint, 1)
        h.addWidget(self.t_total)
        lay.addLayout(h)
        t = self.table = QTableWidget(0, len(HEAD))
        t.setObjectName("fsTable")
        t.setHorizontalHeaderLabels([tr(x) for x in HEAD])
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(28)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        for i in (1, 7):
            t.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setShowGrid(False)
        t.setAccessibleName(tr("Piezas para el láser"))
        t.itemSelectionChanged.connect(self._row)
        t.itemChanged.connect(self._tick)
        t.itemDoubleClicked.connect(lambda i: self.open(i.data(Qt.UserRole)))
        lay.addWidget(t, 1)
        self.things = QScrollArea()
        self.things.setObjectName("fmScroll")
        self.things.setWidgetResizable(True)
        self.things.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.things, 1)
        # el panel
        self.panel = QWidget()
        self.panel.setStyleSheet(QSS + MORE)
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        area = QScrollArea()
        area.setObjectName("fmScroll")
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box = QWidget()
        box.setObjectName("fmTools")
        self.p = QVBoxLayout(box)
        self.p.setContentsMargins(0, 4, 4, 0)
        self.p.setSpacing(8)
        area.setWidget(box)
        lay.addWidget(area, 1)
        self.to_vector = button("Llevar a VECTOR", self.send_vector, "Un dibujo nuevo a tamaño real, con cada grueso en su capa", True)
        self.to_dxf = button("Guardar DXF…", self.save_dxf, "Un archivo por pieza o por grueso, en milímetros, con su lista")
        self.to_dxf.setMinimumHeight(32)
        self.foot = label("En milímetros, a tamaño real")
        self.foot.setAlignment(Qt.AlignCenter)
        for w in (self.to_vector, self.to_dxf, self.foot):
            lay.addWidget(w)
        self.fields: dict[str, QLineEdit] = {}
        for w in (self.pane, self.list, self.panel):
            w.hide()

    @property
    def on(self) -> bool:
        return self.v.tool == "laser"

    @property
    def asm(self) -> bool:
        return "copies" in self.v.doc if hasattr(self.v, "a") else False

    @property
    def doc(self) -> dict:
        return self.v.doc if hasattr(self.v, "a") else self.v.s.doc

    @property
    def single(self) -> bool:
        return not self.asm and not self.v.part.get("weld")

    def tool(self) -> None:
        """La herramienta ha cambiado."""
        on = self.on
        if on == self.was:
            return
        self.was = on
        self.panel.setVisible(on)
        if not on:
            self.pane.hide()
            self.list.hide()
            self.ui.viewer.blank = None
            self.ui.viewer.update()
            self._again.stop()
            self.ui.viewer.laser_click = None
        else:
            self.ui.viewer.laser_click = self.click
            self.at = self.sel = self.step = ""
            self._got = None
            self.look()
        QTimer.singleShot(0, self.ui, self.ui.fit)

    # ------------------------------------------------------------------ calcular
    def _files(self) -> str:
        return self.v.a.folder if self.asm else self.v.s.files

    def _density(self, material: str) -> float | None:
        v = self.v.host if self.asm else self.v
        parts = (*self.v.doc["parts"], *self.v.got["recipes"].values()) if self.asm else (self.v.part,)
        return FM.densities(v.materials(), *parts).get(material)

    @property
    def sid(self) -> str:
        return self.shops.last()[0] or next((p["id"] for p in self.shops.all()), "")

    def look(self) -> None:
        """¿Lo que se ve es lo que toca? Si no, se calcula lo que falte; lo de antes sigue a la vista."""
        if not self.on:
            return
        if self._doc != self.doc["id"]:
            self._doc, self.rows, self._seen, self._done, self.at, self.sel, self.off = self.doc["id"], [], {}, {}, "", "", set()
        if self.v.busy:
            self._again.start()
            return
        try:
            ts = L.targets(self.doc, self._files())
        except (ValueError, OSError) as e:
            self.error, self.rows = str(e), []
            return self.fill()
        sid, jobs = self.sid, []
        for t in ts:
            shop, hole = L.figures(self.shops, sid, t["material"])
            d = self._density(t["material"])
            jobs.append((json.dumps([t, shop, d, (self.shops.get(sid) or {}).get("sheet")], sort_keys=True, default=str), t, shop, hole, d))
        want = [j[0] for j in jobs]
        if want == self._got:
            return self.fill()
        todo = [j for j in jobs if j[0] not in self._done]
        if not todo:
            return self._put(want)
        if self._asked == want and self.stopped:
            return self.fill()
        self._asked, self.stopped = want, False
        eng, cancel, seen, done = self.v.engine, self.v.cancel, self._seen, self._done

        def work():
            for k, t, shop, hole, d in todo:
                done[k] = L.one(eng, t, shop, hole, d, None, cancel, seen)

        def end(_r, err):
            if isinstance(err, EngineError) and err.code == "cancelled":
                self.stopped = True
            elif err is not None:
                self.error, self._got = claro(err), want
                self.rows = []
            if self.on:
                if err is None:
                    self._put(want)
                    self.look()                               # puede haber cambiado mientras tanto
                else:
                    self.fill()
        self.v.work(work, end, "Mirando qué corta el láser…")
        self.fill()

    def _put(self, want: list[str]) -> None:
        self.error, self._got = "", want
        self.rows = L.twins([self._done[k] for k in want])
        self._done = {k: self._done[k] for k in want} | dict(list(self._done.items())[-200:])
        keys = {k for r in self.rows for k in r["same"]}
        self.at, self.sel = (x if x in keys else "" for x in (self.at, self.sel))
        if self.single and self.rows:
            self.at = self.rows[0]["key"]
            r = self.rows[0]
            self.step = self.step or ("raw" if not r["p"] or not r["p"]["flat"] else "cuts")
        self.fill()

    def again(self) -> None:
        self._asked = self._got = None
        self.stopped = False
        self.look()

    # ------------------------------------------------------------------ lo elegido
    def row(self, key: str = "") -> dict | None:
        key = key or self.at or self.sel
        return next((r for r in self.rows if key in r["same"]), None)

    def set(self, name: str, **more) -> None:
        """Cambia lo elegido de la pieza que se ve (None lo quita); en todas las iguales. Un paso que se deshace."""
        r = self.row()
        own = L.clean({k: v for k, v in {**L.clean(r["own"]), **more}.items() if v is not None})
        by: dict[str, list] = {}
        for k in r["same"]:
            pid, body = k.split("/", 1)
            by.setdefault(pid, []).append(body)

        def put(part, bodies):
            rows = dict(part.get("laser") or {})
            for b in bodies:
                rows[b] = own
            part["laser"] = {k: x for k, x in rows.items() if x}
        if self.asm:
            def go(d):
                for p in d["parts"]:
                    if p["id"] in by:
                        put(p, by[p["id"]])
            self.v.do(name, lambda a: a.change(name, go))
        else:
            self.v.keep(name, lambda p: put(p, by[""]))
            self.look()

    def side(self, n) -> None:
        self.set("Por dónde se corta", n=[float(x) for x in n], off=None, edges=None, do=None, plate=None)

    def turn_edge(self, i: int) -> None:
        r = self.row()
        mid, off = r["o"]["edges"][i]["mid"], [p for p in L.clean(r["own"]).get("off") or []]
        same = [p for p in off if L._near(p, mid, 0.01)]
        self.set("Creces de un canto", edges="some", off=[p for p in off if p not in same] if same else [*off, [float(x) for x in mid]])

    def click(self, x: float, y: float) -> bool:
        """Un clic en el 3D: un canto del bruto, o una cara plana para cortarla por ahí."""
        r = self.row() if self.on and self.at and self.step == "raw" else None
        if r is None or not r["p"] or self.v.busy:
            return False
        vw, p = self.ui.viewer, r["p"]
        i = vw.layout3d.at(x, y, vw.width(), vw.height())
        b = vw.blank
        if i is not None and b and p["edges"] == "some":
            a0, b0, w, h = vw._rect(i)
            best, far = -1, 10.0
            for k, pts in enumerate(b["edges"]):
                q, ok = GZ.project(vw.layout3d.cams[i], w, h, np.array(pts, float) @ _up().T)
                if not ok.all():
                    continue
                for s, e in zip(q, q[1:]):
                    d = e - s
                    f = max(0.0, min(1.0, float((np.array([x - a0, y - b0]) - s) @ d) / max(float(d @ d), 1e-9)))
                    m = float(np.hypot(*(s + d * f - np.array([x - a0, y - b0]))))
                    if m < far:
                        best, far = k, m
            if best >= 0:
                self.turn_edge(best)
                return True
        if self.asm:
            return False
        got = vw.face_at(x, y)
        f = vw.shown.faces[got[0]] if got else None
        if f and f["kind"] == "plane" and f.get("frame"):
            if abs(sum(u * v for u, v in zip(f["frame"]["n"], r["o"]["n"]))) < 1 - 1e-6:
                self.side(f["frame"]["n"])
        return True

    def open(self, key: str | None) -> None:
        if key and self.row(key) and self.row(key)["p"]:
            self.at, self.sel, self.step = key, key, "raw"
            self.fill()

    def back(self) -> None:
        self.at = ""
        self.fill()

    def _row(self) -> None:
        got = self.table.selectedItems()
        key = got[0].data(Qt.UserRole) if got else ""
        if key and key != self.sel:
            self.sel = key
            self.fill()
            ids = {k.split("/", 1)[0] for k in self.row()["same"]}
            if self.asm:
                self.v.select([c["id"] for c in self.v.doc["copies"] if c["part"] in ids])
            else:
                self.v.v.mark([k.split("/", 1)[1] for k in self.row()["same"]])

    def _tick(self, it) -> None:
        if it.column() == 0 and it.data(Qt.UserRole):
            k = it.data(Qt.UserRole)
            (self.off.discard if it.checkState() == Qt.Checked else self.off.add)(k)
            self._buttons()
            self._totals()

    def going(self) -> list[dict]:
        """Las que se van a sacar."""
        rows = [self.row()] if self.at and self.row() else self.rows
        return [r for r in rows if r["sketch"] and (not r["r"] or r["r"]["ok"]) and (self.at or r["kind"] != "no" and r["key"] not in self.off)]

    # ------------------------------------------------------------------ enseñar
    def fill(self) -> None:
        if not self.on:
            return
        r = self.row()
        near = bool(self.at and r)
        cuts = near and self.step == "cuts" or not near and bool(self.sel and r and r["sketch"])
        self.plan.show_row(r if cuts else None)
        moved = self.pane.isVisible() != cuts
        self.pane.setVisible(cuts)
        self.t_pane.setText(tr("El bruto" if r and r["kind"] == "raw" else "Lo que corta el láser"))
        self.list.setVisible(not near and bool(self.rows) or near and self.step == "cuts" and bool(r["p"] and r["p"]["things"]))
        self.table.setVisible(not near)
        self.things.setVisible(near)
        if near:
            self._fill_things(r)
        else:
            self._fill_table()
        self._fill_panel(r if near else None)
        self._blank(r if near and self.step == "raw" else None)
        self._buttons()
        t = self.ui.title if self.asm else self.ui.r_title
        t.setText(tr("Piezas para láser"))
        if moved:
            QTimer.singleShot(0, self.ui, self.ui.fit)

    def _buttons(self) -> None:
        rows = self.going()
        good = bool(rows) and not self.v.busy and not self.stopped
        for b in (self.to_vector, self.to_dxf):
            b.setEnabled(good)
        n = len(rows)
        self.foot.setText(tr("En milímetros, a tamaño real") if self.at else tr("Va la marcada") if n == 1 else tr("Van las {} marcadas").format(n) if n else tr("No hay ninguna marcada"))

    def _totals(self) -> None:
        rows = self.going()
        ks = [r["weight"] for r in rows]
        self.t_total.setText(kg(sum(k * r["count"] for k, r in zip(ks, rows))) if rows and None not in ks else "")

    def _blank(self, r: dict | None) -> None:
        """El bruto alrededor de la pieza, para el lienzo: {edges: [polilínea de arriba por canto], loops, on, ok, text}."""
        vw = self.ui.viewer
        vw.blank = None
        if r and r["p"] and r["r"]:
            from forms_sheet_view import polyline
            from sketch2d import geom as GE
            from sketch2d import model as M
            o, p, res = r["o"], r["p"], r["r"]
            m = np.eye(4)
            if self.asm:
                pid = r["key"].split("/", 1)[0]
                c = next((c for c in self.v.doc["copies"] if c["part"] == pid), None)
                m[:3] = np.array(c["m"], float).reshape(3, 4) if c else m[:3]
            x, y, n = (np.array(o[k], float) for k in "xyn")
            mid = (o["lo"][2] + o["hi"][2]) / 2

            def lift(pts, z, d=(0.0, 0.0)):
                q = np.array([(a + d[0]) * x + (b + d[1]) * y + z * n for a, b in pts])
                return q @ m[:3, :3].T + m[:3, 3]
            z0, z1 = mid - p["plate"] / 2, mid + p["plate"] / 2
            sk = res["sketch"]
            outer = _outer([polyline(GE.curve(sk, e), 24) for e in M.curves(sk) if e.get("layer") == L.S.CUT])
            edges = [lift(_flat(e["e"]), z1) for e in o["edges"]]
            vw.blank = {"top": [lift(q, z1, res["origin"]) for q in outer], "low": [lift(q, z0, res["origin"]) for q in outer], "edges": edges,
                        "on": [g > 0 for g in p["grow"]], "pick": p["edges"] == "some", "ok": res["ok"], "text": f"{tr('Plancha de')} {num(p['plate'])} mm"}
        vw.update()

    def _fill_table(self) -> None:
        t = self.table
        t.blockSignals(True)
        t.clearSelection()
        t.clearSpans()
        yes = [r for r in self.rows if r["kind"] != "no"]
        lines: list = []
        for g, rs in LO.groups(yes).items():
            n = sum(r["count"] for r in rs)
            w = [r["weight"] for r in rs]
            lines.append((f"{g}    {n} {tr('pieza' if n == 1 else 'piezas')}" + (f" · {kg(sum(k * r['count'] for k, r in zip(w, rs)))}" if None not in w else ""), None))
            lines += [("", r) for r in rs]
        t.setRowCount(len(lines))
        for i, (head, r) in enumerate(lines):
            if r is None:
                it = QTableWidgetItem(head)
                it.setFlags(Qt.ItemIsEnabled)
                it.setForeground(QColor(RI.STRONG))
                f = QFont(self.table.font())
                f.setBold(True)
                it.setFont(f)
                t.setSpan(i, 0, 1, len(HEAD))
                t.setItem(i, 0, it)
                continue
            w = r["weight"]
            cells = ("", r["name"], tr(WAYS[r["kind"]]), f"× {r['count']}", " × ".join(num(x) for x in r["size"]) + " mm", kg(w), kg(None if w is None else w * r["count"]), tr(r["say"]))
            for j, x in enumerate(cells):
                it = QTableWidgetItem(x)
                it.setData(Qt.UserRole, r["key"])
                it.setForeground(QColor(RI.STRONG if j in (1, 6) else ACCENT if j == 2 and r["kind"] == "raw" else T.TEXT_SOFT))
                it.setToolTip(x)
                if j == 0:
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                    it.setCheckState(Qt.Unchecked if r["key"] in self.off else Qt.Checked)
                t.setItem(i, j, it)
            if self.sel in r["same"]:
                t.selectRow(i)
        t.blockSignals(False)
        n = sum(r["count"] for r in yes)
        self.t_list.setText(tr("Para cortar"))
        self.t_hint.setText(f"{len(yes)} {tr('distinta' if len(yes) == 1 else 'distintas')} · {n} {tr('en total')}")
        self._totals()

    def _fill_things(self, r: dict) -> None:
        from forms_panels import label
        self.t_list.setText(tr("Agujeros y rebajes"))
        self.t_hint.setText(tr("Es una propuesta: cámbiala aquí"))
        self.t_total.setText("")
        box = QWidget()
        box.setObjectName("fmTools")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(0)
        self.pick = {}
        for i, t in enumerate(r["p"]["things"] if r["p"] else ()):
            f = QFrame()
            f.setObjectName("flRow")
            h = QHBoxLayout(f)
            h.setContentsMargins(2, 5, 2, 5)
            h.setSpacing(10)
            d = label("", "fmBody", False)
            d.setText(f"<span style='color:{TONES[i % len(TONES)]}'>■</span>")
            h.addWidget(d)
            a = label(t["name"], "fsStrong", False)
            a.setFixedWidth(160)
            h.addWidget(a)
            s = label(t["say"], "fmHint", False)
            s.setMinimumWidth(1)
            s.setToolTip(tr(t["say"]))
            h.addWidget(s, 1)
            h.addWidget(self._seg([(o["id"], o["text"]) for o in t["options"]], t["do"], lambda k, key=t["key"]: self.set("Qué corta el láser", do={**(L.clean(self.row()["own"]).get("do") or {}), key: k}),
                                  self.pick.setdefault(t["key"], {})))
            lay.addWidget(f)
        lay.addStretch(1)
        at = self.things.verticalScrollBar().value()
        self.things.setWidget(box)
        self.things.verticalScrollBar().setValue(at)

    # --- el panel
    def _seg(self, items, now, fn, keep: dict | None = None) -> QFrame:
        f = QFrame()
        f.setObjectName("fmSeg")
        h = QHBoxLayout(f)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        for k, t in items:
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.setChecked(k == now)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("padding: 0 9px; min-height: 26px; font-size: 12px;")
            b.clicked.connect(lambda _=0, k=k, b=b: (b.setChecked(k == now), k != now and fn(k)))
            h.addWidget(b, 1)
            if keep is not None:
                keep[k] = b
        return f

    def _card(self, kind: str, title: str, text: str, *buttons) -> None:
        from forms_panels import label
        f = QFrame()
        f.setObjectName({"ok": "fsOk", "warn": "fmNote", "bad": "fmWarn"}.get(kind, "fsCard"))
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(5)
        if title:
            t = label("", "fsStrong")
            t.setText({"ok": f"<span style='color:{T.OK}'>✓</span>  ", "warn": f"<span style='color:{T.WARN}'>!</span>  ", "bad": f"<span style='color:{T.DANGER}'>×</span>  "}.get(kind, "") + tr(title))
            lay.addWidget(t)
        if text:
            lay.addWidget(label(text, "fmBody"))
        if buttons:
            h = QHBoxLayout()
            for b in buttons:
                h.addWidget(b)
            h.addStretch(1)
            lay.addLayout(h)
        self.p.addWidget(f)

    def _pair(self, a: str, b: str) -> None:
        from forms_mass_ui import _pair
        _pair(self.p, a, b)

    def _field(self, key: str, name: str, v: float, fn) -> None:
        from forms_panels import label
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label(name, "fmHint", False), 1)
        e = self.fields[key] = QLineEdit(num(v, 3))
        e.setFixedWidth(84)
        e.setAccessibleName(tr(name))

        def done():
            from forms import draft as DR
            if self.fields.get(key) is not e or e.text().strip() == num(v, 3):
                return
            n = DR.number(e.text().strip().removesuffix("mm").strip())
            if n is None or not 0 <= n <= 50:
                self.ui.say("Escribe unas creces entre 0 y 50 mm")
                e.setText(num(v, 3))
                return
            fn(n)
        e.editingFinished.connect(done)
        h.addWidget(e)
        h.addWidget(label("mm", "fmHint", False))
        self.p.addWidget(w)

    def _fill_panel(self, r: dict | None) -> None:
        from forms_panels import button, label
        self.fields = {}
        while self.p.count():
            w = self.p.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        if self.stopped:
            self._card("warn", "Has cancelado el cálculo", "", button("Volver a calcular", self.again))
        if self.error:
            self._card("bad", "No se puede calcular", self.error, button("Volver a intentarlo", self.again))
        elif not self.rows:
            self.p.addWidget(label("Mirando qué corta el láser…" if self.v.busy else "Todavía no hay nada que cortar."))
        elif r is None:
            self._stale()
            self._many()
        else:
            self._stale()
            self._one(r)
        for w in qt_gc.widgets(self.p):                        # ya, y no en la vuelta siguiente
            w.show()
        self.p.addStretch(1)

    def _stale(self) -> None:
        day = self._old(self.rows)
        if day:
            self._card("warn", "", tr("El DXF del {} es de antes del cambio. Vuelve a guardarlo.").format(day))

    def _shop_box(self, r: dict | None) -> None:
        from forms_panels import button, label
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 4, 0, 0)
        h.addWidget(label("TALLER", "fmLbl", False), 1)
        h.addWidget(button("Cambiar cifras…", self.figures, "Planchas, grueso máximo, agujero más pequeño y creces", name="fsLink"))
        self.p.addWidget(w)
        have = self.shops.all()
        if not have:
            self.p.addWidget(label("Aún no has escrito las cifras de ninguno: no se descarta nada por el grueso."))
            return
        c = QComboBox()
        for p in have:
            c.addItem(p["name"], p["id"])
        c.setCurrentIndex(max(0, c.findData(self.sid)))
        c.setAccessibleName(tr("Taller"))
        c.activated.connect(lambda _i: (self.shops.remember(c.currentData(), self.shops.last()[1]), self.look()))
        self.p.addWidget(c)
        mat = r["material"] if r else next((x["material"] for x in self.rows if x["material"]), "")
        f, _h = L.figures(self.shops, self.sid, mat)
        say = [f"{tr('Agujero más pequeño en')} {num(r['p']['plate'])} mm: Ø {num(r['p']['least'])}."] if r and r["p"] and r["p"]["least"] else []
        say.append(f"{tr('Grueso máximo')}: {num(f['max'])} mm." if f["max"] else tr("No has escrito su grueso máximo: no se descarta nada."))
        self.p.addWidget(label(" ".join(say)))

    def figures(self) -> None:
        r = self.row() or next((x for x in self.rows if x["kind"] != "no"), None) or (self.rows[0] if self.rows else None)
        d = ShopDialog(self.v, self.shops, self.sid, r["material"] if r else "", r["t"] if r else None)
        if d.exec():
            self.look()

    def _one(self, r: dict) -> None:
        from forms_panels import button, label
        if not self.single:
            self.p.addWidget(button("‹ " + tr("Todas las piezas"), self.back, name="fsLink"), 0, Qt.AlignLeft)
            self.p.addWidget(label(r["name"] + (f" · × {r['count']}" if r["count"] > 1 else ""), "fsStrong"))
        if r["kind"] == "sheet":
            self._card("ok", "Es una chapa plegada: sale desplegada", tr(r["say"]) + f" · {' × '.join(num(x) for x in r['size'])} mm.",
                       *([button("Abrir en «Desplegar»", lambda: self.v.set_tool("unfold"))] if self.single else []))
            if r["why"]:
                self._card("warn", "", r["why"])
            self._pair("Material", r["material"] or tr("Sin material"))
            self._pair("Grueso", num(r["t"]) + " mm")
            self._pair("Peso", kg(r["weight"]))
            self._shop_box(r)
            return
        if not r["p"]:
            self._card("bad", "No se puede sacar", r["why"])
            return
        p, res, o = r["p"], r["r"], r["o"]
        size = " × ".join(num(x) for x in r["size"])
        if not res["ok"]:
            self._card("bad", "La pieza se sale del bruto", res["why"].partition(": ")[2].capitalize() + ". " + tr("Así no se puede cortar."), button("Volver a lo propuesto", lambda: self.set("Plancha propuesta", plate=None, how=None)))
        elif self.step == "raw":
            self._card("ok", "Sale acabada" if p["flat"] else "El bruto contiene la pieza entera", tr("Se corta de") + f" {size} mm.")
        else:
            n = sum(len(t["spots"]) for t in p["things"] if t["do"] in ("cut", "less"))
            self._card("ok", tr("Sale de plancha de") + f" {num(p['plate'])} mm", (tr("El contorno y") + f" {n} {tr('agujero' if n == 1 else 'agujeros')}." if n else tr("Solo el contorno.")) + " " + tr("Todo cierra bien."))
        self.p.addWidget(self._seg((("raw", "Bruto"), ("cuts", "Agujeros")), self.step, self._go))
        for n in p["notes"]:
            if n["code"] in ("thick", "max", "bar", "rough", "tight") or n["code"] == "side" and self.step == "cuts":
                self._card("warn", "", n["text"] + ("" if n["text"].endswith(".") else "."))
        if self.step == "cuts":
            self._pair("Material", r["material"] or tr("Sin material"))
            self._pair("Medida del bruto" if not p["flat"] else "Medida", f"{size} × {num(p['plate'])} mm")
            self._pair("Peso del bruto" if not p["flat"] else "Peso", kg(res["weight"]))
            if not p["flat"]:
                self._pair("Peso de la pieza", kg(res["piece_weight"]))
                self._pair("Se quita al mecanizar", kg(None if res["weight"] is None else res["weight"] - res["piece_weight"]))
            self._shop_box(r)
            for n in p["notes"]:
                if n["code"] in ("hole_guess", "after"):
                    self.p.addWidget(label(n["text"] + ("" if n["text"].endswith(".") else ".")))
            self.p.addWidget(label("La pieza de FORMS no cambia: esto es solo lo que se manda a cortar."))
            return
        self.p.addWidget(label("DEL LÁSER SALE", "fmLbl"))
        self.p.addWidget(self._seg((("raw", "En bruto"), ("flat", "Acabada")), "flat" if p["flat"] else "raw", lambda k: self.set("Cómo sale del láser", how=k, plate=None, edges=None)))
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label("SE CORTA POR", "fmLbl", False), 1)
        if self.single:
            h.addWidget(label("toca otra cara para cambiarla", "fmHint", False))
        self.p.addWidget(w)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.ways = {}
        for d in p["dirs"]:
            say = tr("No llega") if not d["fits"] else tr("Propuesta") if d["best"] else ""
            b = QPushButton(f"{tr(d['name'])}\n{say}\n{num(d['need'])} mm")
            b.setObjectName("flWay")
            b.setCheckable(True)
            b.setChecked(d["id"] == p["dir"])
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, d=d, b=b: (b.setChecked(d["id"] == p["dir"]), d["id"] != p["dir"] and self.side(d["n"])))
            h.addWidget(b, 1)
            self.ways[d["id"]] = b
        self.p.addWidget(w)
        self.p.addWidget(label("CANTOS CON CRECES", "fmLbl"))
        self.p.addWidget(self._seg((("all", "Todos"), ("some", "Elegir"), ("none", "Ninguno")), p["edges"], lambda k: self.set("Cantos con creces", edges=k)))
        if p["edges"] == "some":
            self.p.addWidget(label("Toca un canto del bruto para quitarle o ponerle sus creces."))
        if p["edges"] != "none":
            self._field("edge", "Creces por canto", p["edge"], lambda n: self.set("Creces por canto", edge=n))
        if not p["flat"]:
            self._field("face", "Creces por cara", p["face"], lambda n: self.set("Creces por cara", face=n, plate=None))
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label("PLANCHA", "fmLbl", False), 1)
        h.addWidget(label(r["material"] or "Sin material", "fmHint", False))
        self.p.addWidget(w)
        have = L.figures(self.shops, self.sid, r["material"])[0]["plates"]
        near = sorted(sorted({*have, p["plate"]}, key=lambda x: abs(x - p["plate"]))[:4])
        self.p.addWidget(self._seg([(x, num(x, 3)) for x in near], p["plate"], lambda x: self.set("Plancha", plate=x)))
        if have:
            left = (p["plate"] - p["h"]) / 2
            self.p.addWidget(label(f"{tr('Hacen falta')} {num(p['need'])} mm." + (f" {tr('Con la de')} {num(p['plate'])} {tr('quedan')} {num(left)} {tr('mm en cada cara')}." if left > 1e-3 else "")))
        else:
            self.p.addWidget(label("No has escrito qué planchas tiene tu taller: es el grueso que hace falta, no uno que exista seguro."))
        self.p.addWidget(label("PESO", "fmLbl"))
        if res["weight"] is None:
            self.p.addWidget(label("Falta el material, o su densidad: no suponemos ninguno."))
        else:
            self._pair("Lo que se corta", kg(res["weight"]))
            if not p["flat"]:
                self._pair("La pieza acabada", kg(res["piece_weight"]))
                self._pair("Se quita al mecanizar", kg(res["weight"] - res["piece_weight"]))
        self._shop_box(None)
        del o

    def _go(self, step: str) -> None:
        self.step = step
        self.fill()

    def _many(self) -> None:
        from forms_panels import button, label
        yes, no = [r for r in self.rows if r["kind"] != "no"], [r for r in self.rows if r["kind"] == "no"]
        n, raw = sum(r["count"] for r in yes), sum(r["count"] for r in yes if r["kind"] == "raw")
        if yes:
            self._card("ok", f"{n} {tr('pieza lista' if n == 1 else 'piezas listas')}",
                       tr("Salen acabadas.") if not raw else f"{n - raw} {tr('acabadas y')} {raw} {tr('en bruto: se mecanizan después.')}")
        else:
            self._card("warn", "Ninguna va al láser", "")
        r = self.row()
        if r and r["p"]:
            b = button("Ver y cambiar «{}»".format(r["name"]), lambda: self.open(self.sel))
            self.p.addWidget(b)
        elif yes:
            self.p.addWidget(label("Toca una fila para ver lo que corta el láser."))
        if no:
            self.p.addWidget(label(f"{tr('NO VAN AL LÁSER')} · {sum(r['count'] for r in no)}", "fmLbl"))
            by: dict[str, list] = {}
            for r in no:
                by.setdefault(r["why"], []).append(r)
            for why, rs in list(by.items())[:6]:
                k = sum(r["count"] for r in rs)
                near = [button("Verla", lambda key=rs[0]["key"]: self.open(key))] if len(rs) == 1 and rs[0]["p"] else []
                self._card("", rs[0]["name"] + (f" × {k}" if len(rs) == 1 and k > 1 else f" {tr('y')} {k - rs[0]['count']} {tr('más')}" if len(rs) > 1 else ""), why + ("" if why.endswith(".") else "."), *near)
        self._shop_box(None)

    # ------------------------------------------------------------------ sacar
    def _name(self) -> str:
        return f"{self.doc['name']} · {tr('láser')}"

    def _ready(self) -> list[dict]:
        rows = self.going()
        if not self.on:
            self.ui.say("Abre antes «Piezas para láser»")
            return []
        if self.v.busy or not rows:
            self.ui.say("Espera un momento: aún está calculando" if self.v.busy else "No hay ninguna pieza que sacar")
            return []
        return rows

    def send_vector(self) -> bool:
        from forms import sheet_out as SO
        rows = self._ready()
        if not rows:
            return False
        self.v.save_now()                                        # el dibujo queda enlazado con lo guardado
        try:
            path = SO.keep(LO.to_vector(rows, self._name(), self.doc, self._files()), self._name(), self.v.cfg)
        except (OSError, ValueError) as e:
            self.v._warn(tr("No se ha podido llevar a VECTOR: ") + claro(e))
            return False
        self._note([path])
        if self.v.shell is None or not hasattr(self.v.shell, "open_in"):
            self.v._info(tr("Guardado en los dibujos de VECTOR: ") + os.path.basename(path))
            return True
        return bool(self.v.shell.open_in("vector", path, "forms", True))

    def _dir(self) -> str:
        return QFileDialog.getExistingDirectory(self.v, tr("Dónde guardar los DXF"))

    def save_dxf(self) -> list[str]:
        import free_export as FE
        import free_export_ui as FEU
        if FEU.deny(self.v, "forms", FE.PRINT, tr("Las piezas para láser en DXF")):     # versión gratuita (D-281)
            return []
        rows = self._ready()
        if not rows:
            return []
        d = DxfDialog(self.v, rows)
        folder = self._dir() if d.exec() else ""
        if not folder:
            return []
        try:
            out = LO.save(rows, folder, d.choice(), d.marks.isChecked(), d.bends.isChecked(), d.plates())
            if d.plates():
                NS.remember(self.v.cfg, d.nest.s)
        except (OSError, ValueError) as e:
            self.v._warn(tr("No se han guardado los DXF: ") + claro(e))
            return []
        self._note(out)
        self._stamp(rows)
        n = len(out) - 1
        self.ui.say(f"{n} {tr('archivo guardado' if n == 1 else 'archivos guardados')}, {tr('con su lista')}: {folder}")
        return out

    # --- «el DXF del 23/12 es de antes del cambio»
    def _stamp_file(self) -> str:
        return os.path.join(self._files(), "laser_dxf.json")

    def _signs(self, rows: list[dict]) -> dict:
        from forms import laser_link as LL
        now = LL.signs(self.doc, self._files())
        return {k: list(now[k]) for r in rows for k in r["same"] if k in now}

    def _stamp(self, rows: list[dict]) -> None:
        """Con qué piezas se guardó el último DXF, para avisar si cambian."""
        try:
            with open(self._stamp_file(), "w", encoding="utf-8") as f:
                json.dump({"when": time.strftime("%d/%m"), "signs": self._signs(rows)}, f)
        except OSError:
            pass

    def _old(self, rows: list[dict]) -> str:
        """De qué día es el DXF que se ha quedado viejo; «» si no hay o vale."""
        try:
            with open(self._stamp_file(), encoding="utf-8") as f:
                d = json.load(f)
            now = self._signs(rows)
            return str(d["when"]) if any(k in now and now[k] != v for k, v in d["signs"].items()) else ""
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return ""

    def _note(self, paths: list[str]) -> None:
        from export_visible import note_exports
        self.v.save_now()
        note_exports(paths, self.v.path() if not self.v.fresh else "", "forms")


def _up():
    from forms_canvas import UP
    return UP


def _flat(e: dict) -> list:
    """Una arista de `occt_laser` como polilínea."""
    if e["type"] == "bspline":
        from forms_sheet_view import polyline
        from sketch2d import geom as GE
        from sketch2d import model as M
        sk = L.S._sketch([e])
        return polyline(GE.curve(sk, M.curves(sk)[0]), 24)
    if e["type"] == "circle":
        c, r = e["c"], e["r"]
        return [(c[0] + r * np.cos(a), c[1] + r * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 49)]
    return L._ends(e)


def _outer(lines: list) -> list:
    """Los trozos del contorno de fuera (los primeros), en orden y todos en el mismo sentido, hasta que cierra."""
    left, out = [list(q) for q in lines], []

    def near(a, b):
        return np.hypot(a[0] - b[0], a[1] - b[1]) < 1e-3
    if left:
        out.append(left.pop(0))
    while left and not near(out[0][0], out[-1][-1]):
        k = next((k for k, q in enumerate(left) if near(q[0], out[-1][-1]) or near(q[-1], out[-1][-1])), None)
        if k is None:
            break
        q = left.pop(k)
        out.append(q if near(q[0], out[-1][-1]) else q[::-1])
    return out


def paint(p, cam, w: int, h: int, b: dict) -> None:
    """El bruto, transparente, alrededor de la pieza."""
    up = _up()
    tone = QColor(ACCENT if b["ok"] else T.DANGER)

    def flat(pts):
        q, ok = GZ.project(cam, w, h, np.array(pts, float) @ up.T)
        return [QPointF(float(x), float(y)) for x, y in q] if ok.all() else None
    top, low = [flat(q) for q in b["top"]], [flat(q) for q in b["low"]]
    if None in top or None in low:
        return
    fill = QPainterPath()
    fill.setFillRule(Qt.WindingFill)
    for side in (top, low):
        s = QPainterPath(side[0][0])
        for q in side:
            for x in q[1:]:
                s.lineTo(x)
        s.closeSubpath()
        fill = fill.united(s)
    for t, u in zip(top, low):
        for i in range(len(t) - 1):
            s = QPainterPath(t[i])
            for x in (t[i + 1], u[i + 1], u[i]):
                s.lineTo(x)
            s.closeSubpath()
            fill = fill.united(s)
    soft = QColor(tone)
    soft.setAlpha(26)
    p.setPen(Qt.NoPen)
    p.setBrush(soft)
    p.drawPath(fill)
    p.setBrush(Qt.NoBrush)
    for side, pen in ((low, QPen(tone, 1.2, Qt.DashLine)), (top, QPen(tone, 2.2))):
        p.setPen(pen)
        for q in side:
            p.drawPolyline(q)
    p.setPen(QPen(tone, 1.2))
    for t, u in zip(top, low):
        if len(t) == 2 or len(top) > 1:
            p.drawLine(t[0], u[0])
    if b["pick"]:
        for q, on in zip(b["edges"], b["on"]):
            q = flat(q)
            if q:
                p.setPen(QPen(QColor(T.TECH if on else T.MUTED), 3.4 if on else 2, Qt.SolidLine if on else Qt.DotLine))
                p.drawPolyline(q)
    f = QFont(p.font())
    f.setPixelSize(12)
    f.setBold(True)
    p.setFont(f)
    q = max((x for s in low for x in s), key=lambda x: x.y())
    wide = p.fontMetrics().horizontalAdvance(b["text"]) + 20
    box = QRectF(min(max(q.x() - wide / 2, 6), w - wide - 6), min(q.y() + 14, h - 90), wide, 25)
    p.setPen(QPen(tone, 1.4))
    p.setBrush(QColor(T.CHROME))
    p.drawRoundedRect(box, 7, 7)
    p.setPen(QColor(RI.STRONG))
    p.drawText(box, Qt.AlignCenter, b["text"])
