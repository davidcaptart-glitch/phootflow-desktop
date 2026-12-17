"""FLOW · enganche en la ventana de los motores sin interfaz (secciones 10–15 de docs/flow.md).

Cada pieza es una sección de la pestaña Elementos con su título `blockTitle` (la distribución FlowMezcla,
`flow_layout.SECTION_GROUP`, la lleva a su grupo: Texto, Diseño o Producción). Aquí solo hay interfaz: lo que cambia
el documento lo hacen los motores (`flow_toc`, `flow_table`, `flow_suggest`…) y cada cambio es un paso de deshacer
(`FlowView.commit`). Sin colores propios: estilo de `theme.py` por los nombres de objeto de siempre.

`add_sections(view, layout)` las añade (lo llama `FlowView._build_elements`), `after_change(view)` mantiene lo que
depende del documento al hacer un cambio (tablas movidas o borradas en el lienzo) y `refresh(view)` pone al día los
avisos de las secciones (al abrir y tras cada cambio).
"""
from __future__ import annotations

import copy

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGridLayout,
                               QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

import flow_suggest as FSG
import flow_table as FTB
import flow_toc as FTOC

TOC_TITLE = "ÍNDICE Y TABLAS"
SUGGEST_TITLE = "SUGERENCIAS DE COMPOSICIÓN"

# título de sección → grupo de FlowMezcla (para `flow_layout.SECTION_GROUP`)
GROUPS = {TOC_TITLE: "text", SUGGEST_TITLE: "design"}


def _ui():
    import flow   # perezoso: flow importa este módulo
    return flow._btn, flow._label


def _grid(v, items) -> QGridLayout:
    btn, _ = _ui()
    g = QGridLayout()
    for n, (t, tip, fn) in enumerate(items):
        b = btn(t, "small", tip)
        b.clicked.connect(fn)
        g.addWidget(b, n // 2, n % 2)
    return g


# ================================================================ secciones
def add_sections(v, lay) -> None:
    _, label = _ui()
    lay.addSpacing(8)
    lay.addWidget(label(TOC_TITLE, "blockTitle"))
    lay.addLayout(_grid(v, (
        ("Índice…", "Índice de contenidos desde las secciones y los títulos; sigue en páginas nuevas si no cabe",
         lambda: toc_dialog(v)),
        ("Actualizar índice", "Rehace el índice donde está, con los números de página de ahora",
         lambda: update_toc(v)),
        ("Tabla…", "Tabla nueva en la página (o desde una hoja CSV o Excel)", lambda: table_dialog(v)),
        ("Editar tabla…", "Celdas, filas y columnas de la tabla elegida", lambda: edit_table(v)))))
    v.fx_toc_lbl = label("", "meta")
    lay.addWidget(v.fx_toc_lbl)
    lay.addSpacing(8)
    lay.addWidget(label(SUGGEST_TITLE, "blockTitle"))
    lay.addLayout(_grid(v, (
        ("Otras distribuciones…", "Para las fotos de esta página: distribuciones que recortan menos",
         lambda: suggest_dialog(v)),)))


def after_change(v) -> None:
    """Antes de guardar un paso: tablas movidas o escritas en el lienzo y tablas borradas."""
    doc = v.doc
    if not doc or not doc.get("tables"):
        return
    FTB.prune(doc)
    for tid in list(FTB.tables(doc)):
        try:
            FTB.sync_from_elements(doc, tid)
        except Exception:
            pass


def refresh(v) -> None:
    lbl = getattr(v, "fx_toc_lbl", None)
    if lbl is None:
        return
    doc = v.doc
    if not doc or not doc.get("toc"):
        lbl.setText("")
        lbl.setVisible(False)
        return
    lbl.setVisible(True)
    lbl.setText("⚠ El índice no está al día: «Actualizar índice»." if FTOC.outdated(doc) else "Índice al día.")


def _info(v, text: str) -> None:
    QMessageBox.information(v, "Flow", text)


def _done(v, label: str, pages: bool = False) -> None:
    v.commit(label)
    if pages:
        v.refresh_pages()
    v.refresh_props()
    v.canvas.update()
    refresh(v)


# ================================================================ índice
def toc_dialog(v, levels: tuple[str, ...] | None = None, title: str | None = None, ask: bool = True) -> dict | None:
    """Pone el índice en la página actual (si ya había uno, lo sustituye). Devuelve lo de `flow_toc.build`."""
    doc = v.doc
    if not doc:
        return None
    info = doc.get("toc") or {}
    levels = tuple(levels or info.get("levels") or ("section", "titulo"))
    title = info.get("title", "Índice") if title is None else title
    if ask:
        dlg = QDialog(v)
        dlg.setWindowTitle("Índice de contenidos")
        f = QFormLayout(dlg)
        checks = {}
        for n, (k, name_) in enumerate(FTOC.LEVEL_NAMES.items()):
            c = QCheckBox(name_)
            c.setChecked(k in levels)
            checks[k] = c
            f.addRow("" if n else "Entradas", c)
        name = QLineEdit(title)
        f.addRow("Título", name)
        _, label = _ui()
        f.addRow(label("Secciones = el nombre de sección de las páginas; títulos y subtítulos = los textos con ese "
                       "estilo de párrafo. Si ya hay un índice, se sustituye.", "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return None
        levels = tuple(k for k, c in checks.items() if c.isChecked())
        title = name.text().strip()
    if not levels or not FTOC.entries(doc, levels):
        if ask:
            _info(v, "No hay entradas: pon nombre de sección a las páginas (panel de la página) o usa los estilos "
                     "de párrafo «Título» y «Subtítulo» en los textos.")
        return None
    before = len(doc["pages"])
    r = FTOC.build(doc, v.page, levels=levels, title=title)
    els = [e["id"] for e in doc["pages"][v.page]["elements"] if e.get("toc")]
    v.canvas.sel = els[:1]
    _done(v, "Índice", pages=len(doc["pages"]) != before)
    return r


def update_toc(v, ask: bool = True) -> dict | None:
    doc = v.doc
    if not doc:
        return None
    if not doc.get("toc"):
        if ask:
            _info(v, "El documento no tiene índice: créalo con «Índice…».")
        return None
    before = len(doc["pages"])
    r = FTOC.update(doc)
    _done(v, "Actualizar índice", pages=len(doc["pages"]) != before)
    return r


# ================================================================ tablas
def selected_table(v) -> str | None:
    for e in v.canvas.selected():
        if e.get("table") and e["table"] in FTB.tables(v.doc):
            return e["table"]
    return None


def table_dialog(v, rows: int | None = None, cols: int | None = None, path: str | None = None) -> dict | None:
    """Tabla nueva en la página: vacía de filas × columnas, o con el contenido de una hoja (`path`)."""
    doc = v.doc
    if not doc:
        return None
    if rows is None and cols is None and path is None:
        dlg = QDialog(v)
        dlg.setWindowTitle("Tabla")
        f = QFormLayout(dlg)
        from PySide6.QtWidgets import QSpinBox
        sr, sc = QSpinBox(), QSpinBox()
        sr.setRange(1, 200)
        sr.setValue(4)
        sc.setRange(1, 20)
        sc.setValue(3)
        f.addRow("Filas (con la cabecera)", sr)
        f.addRow("Columnas", sc)
        btn, label = _ui()
        b_sheet = btn("Desde una hoja (CSV o Excel)…", "small")
        f.addRow("", b_sheet)
        chosen = {}

        def pick():
            p, _ = QFileDialog.getOpenFileName(dlg, "Hoja de datos", "", "Hojas (*.csv *.txt *.xlsx *.xlsm)")
            if p:
                chosen["path"] = p
                dlg.accept()
        b_sheet.clicked.connect(pick)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return None
        path = chosen.get("path")
        rows, cols = sr.value(), sc.value()
    try:
        if path:
            t = FTB.from_sheet(doc, v.page, path)
        else:
            t = FTB.new_table(doc, v.page, [[""] * int(cols or 1) for _ in range(int(rows or 1))])
    except Exception as ex:
        QMessageBox.warning(v, "Flow", f"No se pudo hacer la tabla:\n{ex}")
        return None
    v.canvas.sel = [e["id"] for e in FTB.elements(doc, t["id"])]
    _done(v, "Tabla")
    return t


class TableEditor(QDialog):
    """Celdas, filas, columnas y cabecera de una tabla. Al aceptar, `rows()` y `header()`."""

    def __init__(self, parent, t: dict):
        super().__init__(parent)
        self.setWindowTitle("Editar tabla")
        self.resize(640, 420)
        btn, _ = _ui()
        lay = QVBoxLayout(self)
        rows = t["rows"]
        self.grid = QTableWidget(len(rows), max(len(r) for r in rows))
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                self.grid.setItem(r, c, QTableWidgetItem(val))
        lay.addWidget(self.grid, 1)
        h = QHBoxLayout()
        for text, fn in (("＋ Fila", self.add_row), ("− Fila", self.del_row), ("＋ Columna", self.add_col),
                         ("− Columna", self.del_col)):
            b = btn(text, "small")
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        self.c_head = QCheckBox("La primera fila es la cabecera")
        self.c_head.setChecked(bool(t.get("header")))
        h.addWidget(self.c_head)
        lay.addLayout(h)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def add_row(self):
        self.grid.insertRow(max(self.grid.currentRow() + 1, 0) if self.grid.currentRow() >= 0
                            else self.grid.rowCount())

    def del_row(self):
        if self.grid.rowCount() > 1:
            self.grid.removeRow(self.grid.currentRow() if self.grid.currentRow() >= 0 else self.grid.rowCount() - 1)

    def add_col(self):
        self.grid.insertColumn(max(self.grid.currentColumn() + 1, 0) if self.grid.currentColumn() >= 0
                               else self.grid.columnCount())

    def del_col(self):
        if self.grid.columnCount() > 1:
            c = self.grid.currentColumn()
            self.grid.removeColumn(c if c >= 0 else self.grid.columnCount() - 1)

    def rows(self) -> list[list[str]]:
        return [[(self.grid.item(r, c).text() if self.grid.item(r, c) else "")
                 for c in range(self.grid.columnCount())] for r in range(self.grid.rowCount())]

    def header(self) -> bool:
        return self.c_head.isChecked()


def set_table(v, tid: str, rows: list[list[str]], header: bool | None = None) -> None:
    """Sustituye el contenido de la tabla (los anchos se conservan si no cambia el número de columnas)."""
    t = FTB.tables(v.doc)[tid]
    ncol = max(len(r) for r in rows) if rows else 1
    rows = [list(r) + [""] * (ncol - len(r)) for r in rows] or [[""]]
    if ncol != len(t["widths"]):
        t["widths"] = [1.0 / ncol] * ncol
    t["rows"] = rows
    if header is not None:
        t["header"] = bool(header)
    FTB.layout(v.doc, tid)
    v.canvas.sel = [e["id"] for e in FTB.elements(v.doc, tid)]
    _done(v, "Editar tabla")


def edit_table(v) -> None:
    tid = selected_table(v) if v.doc else None
    if not tid:
        return _info(v, "Elige una tabla en el lienzo (una de sus celdas).")
    dlg = TableEditor(v, FTB.tables(v.doc)[tid])
    if dlg.exec() == QDialog.Accepted:
        set_table(v, tid, dlg.rows(), dlg.header())


# ================================================================ sugerencias
def _preview(v, i: int, s: dict, side: int = 150) -> QIcon:
    import flow_render as FR
    doc = dict(v.doc)
    doc["pages"] = list(v.doc["pages"])
    doc["pages"][i] = copy.deepcopy(v.doc["pages"][i])
    FSG.apply(doc, i, s)
    try:
        return QIcon(QPixmap.fromImage(FR.thumbnail(doc, i, v.cache, side)))
    except Exception:
        return QIcon()


def suggestions(v) -> list[dict]:
    return FSG.suggest(v.doc, v.page) if v.doc else []


def apply_suggestion(v, s: dict) -> int:
    n = FSG.apply(v.doc, v.page, s)
    if n:
        _done(v, f"Distribución «{s['name']}»")
    return n


def suggest_dialog(v) -> None:
    if not v.doc:
        return
    out = suggestions(v)
    if not out:
        return _info(v, "Esta página no tiene marcos de foto con foto.")
    now = FSG.current_loss(v.doc, v.page)
    dlg = QDialog(v)
    dlg.setWindowTitle("Otras distribuciones")
    dlg.resize(560, 460)
    lay = QVBoxLayout(dlg)
    _, label = _ui()
    lay.addWidget(label(f"Ahora se recorta un {now * 100:.0f} % de las fotos. Solo cambia la caja de los marcos "
                        "(encuadre centrado); se puede deshacer.", "muted"))
    lst = QListWidget()
    lst.setViewMode(QListWidget.IconMode)
    lst.setIconSize(QSize(150, 150))
    lst.setResizeMode(QListWidget.Adjust)
    lst.setSpacing(8)
    lst.setWordWrap(True)
    for s in out:
        it = QListWidgetItem(_preview(v, v.page, s), f"{s['name']}\nrecorta {s['loss'] * 100:.0f} %"
                             + (" · mejor" if s["better"] else ""))
        it.setData(Qt.UserRole, s)
        lst.addItem(it)
    lst.setCurrentRow(0)
    lay.addWidget(lst, 1)
    bb = QDialogButtonBox()
    bb.addButton("Aplicar", QDialogButtonBox.AcceptRole)
    bb.addButton("Cerrar", QDialogButtonBox.RejectRole)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lst.itemDoubleClicked.connect(lambda _it: dlg.accept())
    lay.addWidget(bb)
    if dlg.exec() == QDialog.Accepted and lst.currentItem():
        apply_suggestion(v, lst.currentItem().data(Qt.UserRole))
