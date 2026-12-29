"""«Más perfiles…»: la biblioteca de perfiles entera (D-286). Buscar por la medida, los que tengo en cada taller con el largo de su barra, y los
propios: dibujados en VECTOR, de un DXF o de la tabla CSV del proveedor. La biblioteca es `forms.profiles`; los talleres, `forms.shops`."""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLineEdit, QMenu, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import forms_prefs as FPR
import forms_weld_art as WA
import render_icons as RI
import shell_inside_old as OLD
import theme as T
from forms import profiles as PF
from forms import weld_pick as WP
from forms_canvas import ACCENT
from forms_panels import QSS, button, label, tr
from textos import claro

GROUPS = (("", "Todos"), ("own", "Los tuyos"), ("shs", "Tubo cuadrado"), ("rhs", "Tubo rectangular"), ("chs", "Tubo redondo"), ("la lu", "Ángulo en L"),
          ("upn", "Perfil en U"), ("flat", "Pletina"), ("bar", "Redondo macizo"), ("t", "Perfil en T"), ("ipe hea heb", "Viga"))


class LibraryDialog(QDialog):
    def __init__(self, view, lib: PF.Library, shops, now: dict | None = None):
        super().__init__(view)
        self.v, self.lib, self.shops, self.now, self.group = view, lib, shops, now, ""
        self.setWindowTitle(tr("Perfiles"))
        self.setStyleSheet(QSS + f"QDialog {{ background: {T.SURFACE}; }} QTreeWidget#fwLib {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 9px; outline: 0; }}"
                           f"QTreeWidget#fwLib::item {{ min-height: 34px; }} QTreeWidget#fwLib::item:selected {{ background: {RI.veil(ACCENT, 36)}; color: {RI.STRONG}; }}"
                           f"QHeaderView::section {{ background: transparent; border: 0; color: {T.MUTED}; padding: 4px 6px; }}")
        self.resize(940, 640)
        out = QVBoxLayout(self)
        out.setContentsMargins(18, 14, 18, 14)
        out.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("Perfiles", "fmTitle", False))
        self.count = label("", "fmHint", False)
        top.addWidget(self.count, 1)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Busca: 40x40x3, IPE 120, tubo redondo 33,7…"))
        self.find.setClearButtonEnabled(True)
        self.find.setFixedWidth(330)
        self.find.textChanged.connect(lambda _t: self.fill())
        top.addWidget(self.find)
        out.addLayout(top)
        mid = QHBoxLayout()
        mid.setSpacing(14)
        out.addLayout(mid, 1)
        left = QVBoxLayout()
        left.setSpacing(3)
        self.kinds = {}
        for k, t in GROUPS:
            b = QPushButton(tr(t))
            b.setObjectName("fmPill")
            b.setCheckable(True)
            b.setChecked(not k)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=0, k=k: self.show_group(k))
            left.addWidget(b)
            self.kinds[k] = b
        left.addStretch(1)
        self.add = button("Añadir uno tuyo", lambda: None)
        m = QMenu(self.add)
        for t, fn in (("Un dibujo de VECTOR o un SVG…", self.from_drawing), ("Un DXF…", self.from_dxf), ("La tabla del proveedor, en CSV…", self.from_csv)):
            m.addAction(tr(t), fn)
        self.add.setMenu(m)
        self.add.setAutoDefault(False)
        left.addWidget(self.add)
        mid.addLayout(left)
        t = self.list = QTreeWidget()
        t.setObjectName("fwLib")
        t.setRootIsDecorated(False)
        t.setUniformRowHeights(True)
        t.setIconSize(QSize(26, 26))
        t.setHeaderLabels([tr("Perfil"), tr("Peso"), tr("Barra")])
        t.header().setStretchLastSection(False)
        t.header().setSectionResizeMode(0, QHeaderView.Stretch)
        t.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        t.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setAccessibleName(tr("Perfiles"))
        t.currentItemChanged.connect(lambda *_: self.card())
        t.itemActivated.connect(lambda *_: self.accept())
        mid.addWidget(t, 1)
        side = QWidget()
        side.setFixedWidth(270)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(7)
        self.pic = label("", "fmHint", False)
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setMinimumHeight(140)
        s.addWidget(self.pic)
        self.name, self.data, self.src = label("", "fmTitle"), label("", "fmBody"), label("")
        self.src.setOpenExternalLinks(True)
        for w in (self.name, self.data, self.src):
            s.addWidget(w)
        ln = QFrame()
        ln.setFixedHeight(1)
        ln.setStyleSheet(f"background: {T.LINE};")
        s.addWidget(ln)
        s.addWidget(label("LOS QUE TENGO EN EL TALLER", "fmLbl"))
        self.shop = QComboBox()
        self.shop.setAccessibleName(tr("Taller"))
        self.shop.activated.connect(lambda _i: self._shop())
        s.addWidget(self.shop)
        self.have = QCheckBox(tr("Este lo tengo"))
        self.have.clicked.connect(self._have)
        s.addWidget(self.have)
        h = QHBoxLayout()
        h.addWidget(label("Largo de la barra", "fmHint", False))
        self.bar = QLineEdit()
        self.bar.setPlaceholderText("6000")
        self.bar.setAccessibleName(tr("Largo de la barra"))
        self.bar.editingFinished.connect(self._bar)
        h.addWidget(self.bar)
        h.addWidget(label("mm", "fmHint", False))
        s.addLayout(h)
        self.only = QCheckBox(tr("Enseñar solo los que tengo"))
        self.only.toggled.connect(lambda _on: self.fill())
        s.addWidget(self.only)
        s.addStretch(1)
        self.drop = button("Borrar este perfil tuyo", self.delete)
        self.drop.setAutoDefault(False)
        s.addWidget(self.drop)
        mid.addWidget(side)
        foot = QHBoxLayout()
        foot.addWidget(label("Las medidas y los pesos son de los catálogos que se citan. Comprueba con tu proveedor antes de cortar."), 1)
        no = button("Cancelar", self.reject)
        no.setAutoDefault(False)
        self.ok = button("Usar este perfil", self.accept, "Intro", True)
        self.ok.setDefault(True)
        foot.addWidget(no)
        foot.addWidget(self.ok)
        out.addLayout(foot)
        self._shops()
        self.fill()
        self.find.setFocus()
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS

    # --- la lista
    def sid(self) -> str:
        return self.shop.currentData() or ""

    def show_group(self, k: str) -> None:
        self.group = k
        for n, b in self.kinds.items():
            b.setChecked(n == k)
        self.fill()

    def rows(self) -> list[dict]:
        mine = self.shops.bars(self.sid()) if self.sid() else {}
        fams = self.group.split()
        return [p for p in self.lib.search(self.find.text(), set(mine)) if (not fams or (p["own"] if self.group == "own" else p["family"] in fams))
                and (not self.only.isChecked() or p["id"] in mine)]

    def fill(self) -> None:
        t, rows = self.list, self.rows()
        keep = (self.pick() or self.now or {}).get("id")
        mine = self.shops.bars(self.sid()) if self.sid() else {}
        t.blockSignals(True)
        t.clear()
        now = None
        for p in rows:
            kg, _c, _w = PF.weight(p) if p.get("kg_m") else (None, 0, "")
            it = QTreeWidgetItem([p["name"], f"{WP.num(kg, 2)} kg/m" if kg else "", f"{WP.num(mine[p['id']])} mm" if p["id"] in mine else ""])
            it.setData(0, Qt.UserRole, p["id"])
            it.setIcon(0, icon(p))
            for c in (1, 2):
                it.setForeground(c, QColor(ACCENT if c == 2 else T.MUTED))
                it.setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
            t.addTopLevelItem(it)
            now = it if p["id"] == keep else now
        t.setCurrentItem(now or t.topLevelItem(0))
        t.blockSignals(False)
        if t.currentItem():
            t.scrollToItem(t.currentItem(), QAbstractItemView.PositionAtCenter if now else QAbstractItemView.EnsureVisible)
        self.count.setText("  " + (f"{len(rows)} perfiles" if len(rows) != 1 else "1 perfil") if rows else "  " + tr("Nada con esa medida. Prueba con menos números, o añade el tuyo"))
        self.card()

    def pick(self) -> dict | None:
        it = self.list.currentItem()
        return self.lib.get(it.data(0, Qt.UserRole)) if it else None

    def card(self) -> None:
        p = self.pick()
        self.ok.setEnabled(p is not None)
        self.drop.setVisible(bool(p and p["own"]))
        if p is None:
            for w in (self.name, self.data, self.src):
                w.setText("")
            self.pic.clear()
            return
        self.pic.setPixmap(WA.section(p, 132, ACCENT))
        self.name.setText(p["name"])
        w, h = PF.box(p)
        kg, calc, warn = PF.weight(p)
        said = p.get("kg_m")
        self.data.setText(f"{WP.num(w, 2)} × {WP.num(h, 2)} mm · {WP.num(PF.area(p) / 100, 2)} cm²<br>{WP.num(kg, 2)} kg por metro" + ("" if said else tr(", calculado con su sección")) + (f"<br>{warn}" if warn else ""))
        s = p.get("source") or {}
        self.src.setText((tr("Norma: ") + p["norm"] + "<br>" if p.get("norm") else "") + (tr("Medida y peso: ") + (f"<a style='color:{ACCENT}' href='{s['url']}'>{s['name']}</a>" if str(s.get("url", "")).startswith("https://") else s.get("name", "")) if s.get("name") else ""))
        sid = self.sid()
        bar = self.shops.bars(sid).get(p["id"]) if sid else None
        self.have.setEnabled(bool(sid))
        self.have.setChecked(bar is not None)
        self.bar.setEnabled(bool(sid) and bar is not None)
        self.bar.setText(WP.num(bar) if bar else "")

    # --- el taller
    def _shops(self, now: str | None = None) -> None:
        now = self.shops.last()[0] if now is None else now
        self.shop.clear()
        rows = self.shops.all()
        if not rows:
            self.shop.addItem(tr("Elige o crea tu taller"), "")
        for s in rows:
            self.shop.addItem(s["name"], s["id"])
        self.shop.addItem(tr("Otro taller…"), None)
        self.shop.setCurrentIndex(max(0, self.shop.findData(now)))
        self.only.setEnabled(bool(rows))

    def _shop(self) -> None:
        if self.shop.currentIndex() == self.shop.count() - 1:
            name = self.v._name(tr("Nombre del taller:"), "")
            try:
                s = self.shops.add(name) if name else None
            except (OSError, ValueError) as e:
                self.v._warn(claro(e))
                s = None
            self._shops(s["id"] if s else None)
        self.fill()

    def _have(self, on: bool) -> None:
        p = self.pick()
        if p and self.sid():
            self.shops.set_bar(self.sid(), p["id"], FPR.bar() if on else None)
            self.fill()

    def _bar(self) -> None:
        p, t = self.pick(), self.bar.text().replace("mm", "").strip().replace(" ", "")
        if not p or not self.sid() or not self.have.isChecked():
            return
        try:
            x = float(t.replace(",", "."))
            if x != self.shops.bars(self.sid()).get(p["id"]):
                self.shops.set_bar(self.sid(), p["id"], x)
                self.fill()
        except ValueError:
            self.v._warn(tr("Ese largo no vale: escríbelo en milímetros, como 6000."))
            self.card()

    # --- los propios
    def _added(self, got) -> None:
        """Enseña lo que se acaba de guardar."""
        ids = {f["id"] for f in got}
        p = next((p for p in self.lib.items if p["family"] in ids), None)
        self.find.blockSignals(True)
        self.find.clear()
        self.find.blockSignals(False)
        self.now = p
        self.list.clear()
        self.show_group("own")

    def _new(self, path: str, make) -> None:
        name = self.v._name(tr("Nombre del perfil:"), os.path.splitext(os.path.basename(path))[0])
        if not name:
            return
        try:
            self._added([make(name)])
        except (OSError, ValueError) as e:
            self.v._warn(tr("No vale como perfil: ") + claro(e))

    def from_drawing(self) -> None:
        from forms import source as SO
        p = self.v._open_path(tr("El dibujo de la sección, a tamaño real"), "Dibujos (*.pfvector *.svg)")
        if p:
            self._new(p, lambda name: self.lib.add_sketch(name, SO.read(p)[0], None, os.path.basename(p)))

    def from_dxf(self) -> None:
        p = self.v._open_path(tr("La sección del perfil"), "DXF (*.dxf)")
        if not p:
            return

        def make(name):
            try:
                return self.lib.add_dxf(p, name)
            except PF.NeedUnits as e:                          # no dice sus unidades: se pregunta, con lo que mediría
                rows = sorted(e.hint["options"], key=lambda o: o["units"] != e.hint["suggest"])
                k = self.v._pick(tr("El DXF no dice en qué medidas está. ¿Cuánto mide de verdad?"),
                                 [f"{tr(UNITS.get(o['units'], o['units']))} · {WP.num(o['w_mm'], 2)} × {WP.num(o['h_mm'], 2)} mm" for o in rows])
                if k < 0:
                    raise ValueError("hay que decir en qué medidas está") from None
                return self.lib.add_dxf(p, name, rows[k]["units"])
        self._new(p, make)

    def from_csv(self) -> None:
        p = self.v._open_path(tr("La tabla del proveedor"), "Tabla CSV (*.csv *.txt)")
        if not p:
            return
        try:
            got, bad = self.lib.add_csv(p)
        except (OSError, ValueError) as e:
            self.v._warn(tr("No se puede usar esa tabla: ") + claro(e))
            return
        if got:
            self._added(got)
        if bad:
            self.v._info(tr("Sin leer ({}):").format(len(bad)) + "\n" + "\n".join(bad[:12]) + ("\n…" if len(bad) > 12 else ""))

    def delete(self) -> None:
        p = self.pick()
        if not p or not p["own"]:
            return
        n = sum(q["family"] == p["family"] for q in self.lib.items)
        if self.v._ask(tr("Se borra de tu biblioteca «{}»{}. Las piezas que ya lo usan lo conservan. ¿Seguir?").format(p["name"], f" y las otras {n - 1} medidas de su tabla" if n > 1 else "")):
            self.lib.delete(p["family"])
            self.now = None
            self.fill()

    def ask(self) -> dict | None:
        return self.pick() if self.exec() else None


UNITS = {"mm": "Milímetros", "cm": "Centímetros", "m": "Metros", "in": "Pulgadas", "ft": "Pies"}
_ICONS: dict[str, QIcon] = {}


def icon(p: dict) -> QIcon:
    if p["own"]:
        return QIcon(WA.section(p, 26, ACCENT))
    if p["id"] not in _ICONS:
        _ICONS[p["id"]] = QIcon(WA.section(p, 26, T.TEXT_SOFT))
    return _ICONS[p["id"]]
