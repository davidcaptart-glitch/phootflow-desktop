"""Ventanas de álbumes de laboratorio y presupuesto (FLW-13) sobre `flow_albums`. Solo estilos comunes.

- Filas en «Perfiles de fabricante» (`add_profile_rows`/`load_profile`/`store_profile`, como `flow_panels_ui`):
  álbumes del laboratorio, extras con precio y ajustes del presupuesto.
- `AlbumDialog`: un álbum (medida, páginas, papel, precios) tal como lo diga el laboratorio.
- `QuoteDialog`/`quote_dialog(view)`: presupuesto del documento abierto (o de cualquier álbum) por páginas y tirada.
- `new_album(view)`: documento nuevo con la medida de un álbum del perfil.
"""
from __future__ import annotations

from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import flow_albums as FAL
import production as PR

NOTE = ("Escribe lo que te diga tu laboratorio: PhootFlow no trae medidas ni precios de nadie. Lo que dejes "
        "vacío no se supone.")


def _muted(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setWordWrap(True)
    return lab


def _price(maxv: float = 1e7) -> QDoubleSpinBox:
    e = QDoubleSpinBox()
    e.setRange(-0.01, maxv)
    e.setDecimals(2)
    e.setSpecialValueText("Sin decir")       # −0,01 = vacío
    e.setValue(-0.01)
    return e


def _pget(e: QDoubleSpinBox):
    return None if e.value() < 0 else round(e.value(), 2)


def _pset(e: QDoubleSpinBox, v) -> None:
    e.setValue(-0.01 if v is None else float(v))


# ------------------------------------------------------------------ un álbum
class AlbumDialog(QDialog):
    def __init__(self, a: dict | None = None, currency: str = "€", parent=None):
        super().__init__(parent)
        self.a = FAL.normalize_album(a or {})
        self.setWindowTitle("Álbum del laboratorio")
        f = QFormLayout(self)
        f.addRow(_muted(NOTE))
        self.name = QLineEdit(self.a["name"])
        self.name.setPlaceholderText("Álbum 30×30 tapa dura")
        f.addRow("Nombre", self.name)
        self.w, self.h = QDoubleSpinBox(), QDoubleSpinBox()
        for e, v in ((self.w, self.a["w_mm"]), (self.h, self.a["h_mm"])):
            e.setRange(0, 2000)
            e.setDecimals(1)
            e.setSuffix(" mm")
            e.setSpecialValueText("Sin decir")
            e.setValue(v)
        r = QHBoxLayout()
        r.addWidget(self.w)
        r.addWidget(QLabel("×"))
        r.addWidget(self.h)
        f.addRow("Página (cerrada)", r)
        self.minp, self.maxp, self.step = QSpinBox(), QSpinBox(), QSpinBox()
        for e, v in ((self.minp, self.a["min_pages"]), (self.maxp, self.a["max_pages"])):
            e.setRange(0, 2000)
            e.setSpecialValueText("Sin decir")
            e.setValue(v)
        self.step.setRange(1, 64)
        self.step.setValue(self.a["step"])
        f.addRow("Páginas: mínimo", self.minp)
        f.addRow("Páginas: máximo", self.maxp)
        f.addRow("Páginas: de cuántas en cuántas", self.step)
        self.cover = QComboBox()
        for k, v in FAL.COVERS.items():
            self.cover.addItem(v, k)
        self.cover.setCurrentIndex(max(0, self.cover.findData(self.a["cover"])))
        f.addRow("Cubierta", self.cover)
        self.paper = QLineEdit(self.a["paper"])
        f.addRow("Papel", self.paper)
        self.leaf = QDoubleSpinBox()
        self.leaf.setRange(0, 10)
        self.leaf.setDecimals(3)
        self.leaf.setSuffix(" mm")
        self.leaf.setSpecialValueText("Sin decir (se usa el del perfil)")
        self.leaf.setValue(self.a["leaf_mm"])
        f.addRow("Grosor de hoja (para el lomo)", self.leaf)
        pr = self.a["price"]
        self.base, self.per, self.cov = _price(), _price(), _price()
        _pset(self.base, pr.get("base"))
        _pset(self.per, pr.get("per_step"))
        _pset(self.cov, pr.get("cover"))
        self.base_pages = QSpinBox()
        self.base_pages.setRange(0, 2000)
        self.base_pages.setValue(int(pr.get("base_pages") or 0))
        for e in (self.base, self.per, self.cov):
            e.setSuffix(f" {currency}")
        f.addRow("Precio base", self.base)
        f.addRow("Páginas que incluye el precio base", self.base_pages)
        self.per_lbl = QLabel()
        f.addRow(self.per_lbl, self.per)
        self.step.valueChanged.connect(self._per_label)
        self._per_label()
        f.addRow("Cubierta aparte (si la cobra)", self.cov)
        self.notes = QPlainTextEdit(self.a["notes"])
        self.notes.setMaximumHeight(60)
        f.addRow("Notas", self.notes)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _per_label(self):
        self.per_lbl.setText(f"Precio de cada {self.step.value()} páginas más")

    def _ok(self):
        if not self.name.text().strip():
            return QMessageBox.warning(self, "Álbum", "Ponle un nombre.")
        self.accept()

    def value(self) -> dict:
        a = dict(self.a)
        a.update(name=self.name.text().strip(), w_mm=self.w.value(), h_mm=self.h.value(),
                 min_pages=self.minp.value(), max_pages=self.maxp.value(), step=self.step.value(),
                 cover=self.cover.currentData(), paper=self.paper.text().strip(), leaf_mm=self.leaf.value(),
                 notes=self.notes.toPlainText())
        a["price"] = {"base": _pget(self.base), "base_pages": self.base_pages.value(), "per_step": _pget(self.per),
                      "cover": _pget(self.cov)}
        return FAL.normalize_album(a)


# ------------------------------------------------------------------ filas del perfil
def add_profile_rows(dlg) -> None:
    f = dlg.form
    t = QLabel("ÁLBUMES Y PRESUPUESTO")
    t.setObjectName("blockTitle")
    f.addRow(t)
    f.addRow(_muted(NOTE))
    dlg.alb_list = QListWidget()
    dlg.alb_list.setMaximumHeight(110)
    dlg.alb_list.itemDoubleClicked.connect(lambda _: _edit_album(dlg))
    f.addRow("Álbumes", dlg.alb_list)
    r = QHBoxLayout()
    for text, fn in (("Añadir álbum…", lambda: _edit_album(dlg, new=True)), ("Editar…", lambda: _edit_album(dlg)),
                     ("Quitar", lambda: _remove_album(dlg))):
        b = QPushButton(text)
        b.setObjectName("ghost")
        b.clicked.connect(fn)
        r.addWidget(b)
    r.addStretch(1)
    f.addRow("", r)
    dlg.alb_extras = QTableWidget(0, 3)
    dlg.alb_extras.setHorizontalHeaderLabels(["Extra (caja, estuche…)", "Precio", "Se cobra"])
    hh = dlg.alb_extras.horizontalHeader()
    hh.setSectionResizeMode(0, QHeaderView.Stretch)
    for c, w in ((1, 110), (2, 120)):
        hh.setSectionResizeMode(c, QHeaderView.Fixed)
        dlg.alb_extras.setColumnWidth(c, w)
    dlg.alb_extras.verticalHeader().hide()
    dlg.alb_extras.setMinimumWidth(380)
    dlg.alb_extras.setMaximumHeight(120)
    dlg.alb_extras.setSelectionBehavior(QAbstractItemView.SelectRows)
    f.addRow("Extras", dlg.alb_extras)
    r = QHBoxLayout()
    b = QPushButton("Añadir extra")
    b.setObjectName("ghost")
    b.clicked.connect(lambda: _extra_row(dlg, {"name": "", "price": None, "per": "album"}))
    r.addWidget(b)
    b = QPushButton("Quitar extra")
    b.setObjectName("ghost")
    b.clicked.connect(lambda: dlg.alb_extras.removeRow(dlg.alb_extras.currentRow())
                      if dlg.alb_extras.currentRow() >= 0 else None)
    r.addWidget(b)
    r.addStretch(1)
    f.addRow("", r)
    dlg.q_cur = QLineEdit()
    dlg.q_cur.setMaximumWidth(80)
    f.addRow("Moneda", dlg.q_cur)
    dlg.q_tax_name = QLineEdit()
    dlg.q_tax = QDoubleSpinBox()
    dlg.q_tax.setRange(0, 100)
    dlg.q_tax.setSuffix(" %")
    r = QHBoxLayout()
    r.addWidget(dlg.q_tax_name)
    r.addWidget(dlg.q_tax)
    f.addRow("Impuesto", r)
    dlg.q_ship = _price()
    f.addRow("Envío por pedido", dlg.q_ship)
    dlg.q_breaks = QLineEdit()
    dlg.q_breaks.setPlaceholderText("10:5; 25:10  (desde 10 álbumes, 5 % menos…)")
    f.addRow("Descuento por cantidad", dlg.q_breaks)
    dlg.alb_data = []


def _extra_row(dlg, e: dict) -> None:
    t = dlg.alb_extras
    r = t.rowCount()
    t.insertRow(r)
    it = QTableWidgetItem(e.get("name", ""))
    it.setData(256, e.get("id", ""))
    t.setItem(r, 0, it)
    p = _price()
    _pset(p, e.get("price"))
    t.setCellWidget(r, 1, p)
    c = QComboBox()
    for k, v in FAL.PER.items():
        c.addItem(v, k)
    c.setCurrentIndex(max(0, c.findData(e.get("per", "album"))))
    t.setCellWidget(r, 2, c)


def _fill_albums(dlg) -> None:
    dlg.alb_list.clear()
    for a in dlg.alb_data:
        size = f"{a['w_mm']:g} × {a['h_mm']:g} mm" if a["w_mm"] and a["h_mm"] else "sin medida"
        it = QListWidgetItem(f"{a['name']} · {size}")
        it.setData(256, a["id"])
        dlg.alb_list.addItem(it)


def _edit_album(dlg, new: bool = False) -> None:
    row = dlg.alb_list.currentRow()
    if not new and row < 0:
        return
    a = None if new else dlg.alb_data[row]
    d = AlbumDialog(a, dlg.q_cur.text().strip() or "€", dlg)
    if d.exec() != QDialog.Accepted:
        return
    v = d.value()
    if new:
        dlg.alb_data.append(v)
    else:
        dlg.alb_data[row] = v
    _fill_albums(dlg)


def _remove_album(dlg) -> None:
    row = dlg.alb_list.currentRow()
    if row >= 0:
        del dlg.alb_data[row]
        _fill_albums(dlg)


def load_profile(dlg, p: dict) -> None:
    dlg.alb_data = FAL.albums(p)
    _fill_albums(dlg)
    dlg.alb_extras.setRowCount(0)
    for e in FAL.extras(p):
        _extra_row(dlg, e)
    q = FAL.quote_settings(p)
    dlg.q_cur.setText(q["currency"])
    dlg.q_tax_name.setText(q["tax_name"])
    dlg.q_tax.setValue(q["tax_pct"])
    _pset(dlg.q_ship, q["shipping"])
    dlg.q_breaks.setText("; ".join(f"{n}:{pct:g}" for n, pct in q["breaks"]))


def parse_breaks(text: str) -> list:
    out = []
    for part in text.replace(",", ".").split(";"):
        if ":" in part:
            try:
                n, pct = part.split(":", 1)
                out.append([int(float(n)), float(pct.replace("%", ""))])
            except ValueError:
                pass
    return sorted(out)


def store_profile(dlg, p: dict) -> None:
    p["albums"] = [dict(a) for a in dlg.alb_data]
    ex = []
    t = dlg.alb_extras
    for r in range(t.rowCount()):
        name = (t.item(r, 0).text() if t.item(r, 0) else "").strip()
        if not name:
            continue
        ex.append({"id": (t.item(r, 0).data(256) or ""), "name": name, "price": _pget(t.cellWidget(r, 1)),
                   "per": t.cellWidget(r, 2).currentData()})
    p["album_extras"] = FAL.extras({"album_extras": ex})
    p["quote"] = {"currency": dlg.q_cur.text().strip(), "tax_pct": dlg.q_tax.value(),
                  "tax_name": dlg.q_tax_name.text().strip() or "Impuesto", "shipping": _pget(dlg.q_ship),
                  "breaks": parse_breaks(dlg.q_breaks.text())}


# ------------------------------------------------------------------ presupuesto
def _all_albums(view) -> list[tuple[dict, dict]]:
    return [(p, a) for p in view.profiles.all() for a in FAL.albums(p)]


class QuoteDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent or view)
        self.view = view
        self.setWindowTitle("Presupuesto")
        self.resize(560, 520)
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.pairs = _all_albums(view)
        self.alb = QComboBox()
        for p, a in self.pairs:
            self.alb.addItem(f"{a['name']} — {p['name']}")
        doc = view.doc
        cur_aid = (doc or {}).get("production", {}).get("album") if doc else None
        for k, (_p, a) in enumerate(self.pairs):
            if a["id"] == cur_aid:
                self.alb.setCurrentIndex(k)
        f.addRow("Álbum", self.alb)
        self.pages = QSpinBox()
        self.pages.setRange(1, 2000)
        inner = sum(1 for pg in doc["pages"] if not pg.get("cover")) if doc else 20
        self.pages.setValue(inner)
        f.addRow("Páginas", self.pages)
        self.qty = QSpinBox()
        self.qty.setRange(1, 100000)
        f.addRow("Tirada (álbumes)", self.qty)
        self.extras_box = QVBoxLayout()
        ew = QWidget()
        ew.setLayout(self.extras_box)
        f.addRow("Extras", ew)
        lay.addLayout(f)
        self.doc_note = _muted("")
        lay.addWidget(self.doc_note)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        lay.addWidget(self.out, 1)
        r = QHBoxLayout()
        b = self.copy_btn = QPushButton("Copiar")
        b.setToolTip("Copia el presupuesto para pegarlo en un correo o un mensaje")
        b.clicked.connect(lambda: QApplication.clipboard().setText(self.out.toPlainText()))
        r.addWidget(b)
        r.addStretch(1)
        b = QPushButton("Cerrar")
        b.setObjectName("primary")
        b.clicked.connect(self.accept)
        r.addWidget(b)
        lay.addLayout(r)
        self.checks = []
        self.alb.currentIndexChanged.connect(self._album_changed)
        self.pages.valueChanged.connect(self.update_quote)
        self.qty.valueChanged.connect(self.update_quote)
        self._album_changed()

    def _album_changed(self):
        while self.extras_box.count():
            w = self.extras_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.checks = []
        if self.pairs:
            p, a = self.pairs[self.alb.currentIndex()]
            for e in FAL.extras(p):
                c = QCheckBox(f"{e['name']} ({FAL.PER[e['per']]})")
                c.setProperty("xid", e["id"])
                c.toggled.connect(self.update_quote)
                self.extras_box.addWidget(c)
                self.checks.append(c)
        if not self.checks:            # nunca un hueco en blanco: se dice por qué no hay
            self.extras_box.addWidget(_muted("Este álbum no tiene extras en el perfil del laboratorio." if self.pairs
                                             else "Sin laboratorio: los extras salen de su perfil."))
        for w in (self.alb, self.pages, self.qty, self.copy_btn):
            w.setEnabled(bool(self.pairs))
        if not self.pairs:
            self.alb.setPlaceholderText("Ningún álbum todavía")
        self.update_quote()

    def update_quote(self):
        if not self.pairs:
            self.out.setPlainText("No hay álbumes en ningún perfil de fabricante.\n\nAñádelos en Imprenta › "
                                  "Fabricantes… › Álbumes y presupuesto, con las medidas y los precios de tu "
                                  "laboratorio.")
            return
        p, a = self.pairs[self.alb.currentIndex()]
        xs = [c.property("xid") for c in self.checks if c.isChecked()]
        self.result = FAL.quote(p, a["id"], self.pages.value(), self.qty.value(), xs)
        self.out.setPlainText(self.result["text"])
        doc = self.view.doc
        self.doc_note.setText(" ".join(FAL.doc_issues(doc, a)) if doc and doc.get("unit") == "mm" else "")


def quote_dialog(view) -> QuoteDialog:
    d = QuoteDialog(view)
    view._quote_dlg = d
    d.exec()
    return d


def new_album(view, accept=None):
    """Documento nuevo con la medida de un álbum de un perfil. `accept(diálogo)` = pruebas."""
    pairs = _all_albums(view)
    if not pairs:
        return QMessageBox.information(view, "Álbum de laboratorio",
                                       "Aún no hay álbumes. Añade los de tu laboratorio en Imprenta › "
                                       "Fabricantes… › Álbumes y presupuesto.")
    dlg = QDialog(view)
    dlg.setWindowTitle("Álbum de laboratorio")
    f = QFormLayout(dlg)
    alb = QComboBox()
    for p, a in pairs:
        alb.addItem(f"{a['name']} — {p['name']}")
    f.addRow("Álbum", alb)
    pages = QSpinBox()
    pages.setRange(1, 2000)
    note = _muted("")

    def pick():
        _p, a = pairs[alb.currentIndex()]
        pages.setValue(FAL.fit_pages(a, a["min_pages"] or 20))
        pages.setSingleStep(a["step"])
        note.setText("" if a["w_mm"] and a["h_mm"] else "Este álbum no tiene medida: escríbela en su perfil.")
    alb.currentIndexChanged.connect(lambda _: pick())
    pick()
    f.addRow("Páginas", pages)
    f.addRow(note)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    f.addRow(bb)
    view._album_dlg = dlg
    if not (accept(dlg) if accept else dlg.exec() == QDialog.Accepted):
        return None
    p, a = pairs[alb.currentIndex()]
    try:
        doc = FAL.new_album_document(p, a["id"], pages.value())
    except ValueError as e:
        return QMessageBox.warning(view, "Álbum de laboratorio", str(e))
    import flow_store as FS
    view.load_doc(doc, FS.doc_path(view.cfg_dir, doc["id"]))
    view.save_now()
    return doc
