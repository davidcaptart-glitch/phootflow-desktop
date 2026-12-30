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

import flow_baseline as FBL
import flow_model as FM
import flow_suggest as FSG
import flow_table as FTB
import flow_toc as FTOC
from textos import claro

TOC_TITLE = "ÍNDICE Y TABLAS"
SUGGEST_TITLE = "SUGERENCIAS DE COMPOSICIÓN"
BASELINE_TITLE = "CUADRÍCULA BASE"
TIMELINE_TITLE = "LÍNEA TEMPORAL"
VIDEO_TITLE = "VÍDEO"
FONTS_TITLE = "TIPOGRAFÍAS DEL DOCUMENTO"
NOTES_TITLE = "NOTAS AL PIE"

# título de sección → grupo de FlowMezcla (para `flow_layout.SECTION_GROUP`)
GROUPS = {TOC_TITLE: "text", SUGGEST_TITLE: "design", BASELINE_TITLE: "text",
          TIMELINE_TITLE: "design", VIDEO_TITLE: "design", FONTS_TITLE: "production",
          NOTES_TITLE: "text"}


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
    lay.addWidget(label(NOTES_TITLE, "blockTitle"))
    lay.addLayout(_grid(v, (
        ("Nota al pie…", "En el editor del artículo elegido: la llamada va donde esté el cursor",
         lambda: note_in_editor(v)),
        ("Notas del artículo…", "Editar o quitar las notas del artículo elegido", lambda: notes_dialog(v)))))
    _baseline_section(v, lay)
    lay.addSpacing(8)
    lay.addWidget(label(SUGGEST_TITLE, "blockTitle"))
    lay.addLayout(_grid(v, (
        ("Otras distribuciones…", "Para las fotos de esta página: distribuciones que recortan menos",
         lambda: suggest_dialog(v)),)))
    lay.addSpacing(8)
    lay.addWidget(label(TIMELINE_TITLE, "blockTitle"))
    lay.addLayout(_grid(v, (
        ("Línea temporal…", "La jornada como una línea con sus momentos, su hora y sus mejores fotos, con las fotos "
                            "elegidas en Fotos", lambda: timeline_dialog(v)),
        ("Quitar línea temporal", "La de la selección (o la última), con sus páginas si quedan vacías",
         lambda: remove_timeline(v)))))
    lay.addSpacing(8)
    lay.addWidget(label(VIDEO_TITLE, "blockTitle"))
    lay.addLayout(_grid(v, (
        ("Colocar vídeo…", "El vídeo elegido en Fotos (o uno del disco) como marco con su cartel; en papel sale el "
                           "cartel, en el EPUB y al presentar se reproduce", lambda: place_video(v)),
        ("Cartel y opciones…", "Qué fotograma hace de cartel, bucle, sonido y reproducción del vídeo elegido",
         lambda: video_dialog(v)))))
    lay.addSpacing(8)
    lay.addWidget(label(FONTS_TITLE, "blockTitle"))
    lay.addLayout(_grid(v, (
        ("Añadir fuentes…", "Las tipografías elegidas en Fotos (o un archivo .ttf/.otf) viajan con el documento y se "
                            "copian al empaquetar", lambda: add_fonts(v)),
        ("Revisar fuentes", "Qué fuentes usa el documento, cuáles faltan en este equipo y cuáles sobran",
         lambda: fonts_report(v)))))
    v.fx_fonts_lbl = label("", "meta")
    lay.addWidget(v.fx_fonts_lbl)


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
    _baseline_refresh(v)
    _fonts_refresh(v)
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
        QMessageBox.warning(v, "Flow", f"No se pudo hacer la tabla:\n{claro(ex)}")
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


# ================================================================ cuadrícula base
def _baseline_section(v, lay) -> None:
    from PySide6.QtWidgets import QDoubleSpinBox
    btn, label = _ui()
    lay.addSpacing(8)
    lay.addWidget(label(BASELINE_TITLE, "blockTitle"))
    h = QHBoxLayout()
    v.fx_bl_on = QCheckBox("Usar")
    v.fx_bl_on.setToolTip("Líneas horizontales cada tantos px desde el margen de arriba: el texto se alinea a ellas")
    v.fx_bl_size = QDoubleSpinBox()
    v.fx_bl_size.setRange(1, 400)
    v.fx_bl_size.setDecimals(1)
    v.fx_bl_size.setSuffix(" px")
    v.fx_bl_size.setToolTip("Paso de la cuadrícula (lo habitual: el interlineado del cuerpo)")
    v.fx_bl_show = QCheckBox("Ver")
    v.fx_bl_show.setToolTip("Enseñar las líneas en el lienzo (no se imprimen)")
    for w in (v.fx_bl_on, v.fx_bl_size, v.fx_bl_show):
        h.addWidget(w)
    h.addStretch(1)
    lay.addLayout(h)
    v.fx_bl_on.toggled.connect(lambda on: set_baseline(v, on))
    v.fx_bl_size.editingFinished.connect(lambda: set_baseline(v, True))
    v.fx_bl_show.toggled.connect(lambda on: set_baseline(v, True, show=on))
    lay.addLayout(_grid(v, (
        ("Ajustar textos de la página", "Interlineado múltiplo del paso y primera línea en la cuadrícula",
         lambda: snap_page(v)),
        ("Ajustar estilos de párrafo", "El interlineado de cada estilo, múltiplo del paso", lambda: snap_styles(v)))))


def _baseline_refresh(v) -> None:
    if not hasattr(v, "fx_bl_on"):
        return
    g = FBL.grid(v.doc) if v.doc else None
    for w in (v.fx_bl_on, v.fx_bl_size, v.fx_bl_show):
        w.blockSignals(True)
    v.fx_bl_on.setChecked(bool(g))
    v.fx_bl_size.setEnabled(bool(g))
    v.fx_bl_show.setEnabled(bool(g))
    v.fx_bl_show.setChecked(bool(g and g.get("show", True)))
    if g:
        v.fx_bl_size.setValue(float(g["size"]))
    elif v.doc:
        v.fx_bl_size.setValue(FBL.suggest_size(v.doc))
    for w in (v.fx_bl_on, v.fx_bl_size, v.fx_bl_show):
        w.blockSignals(False)


def set_baseline(v, on: bool, size: float | None = None, show: bool | None = None) -> dict | None:
    """Pone o quita la cuadrícula base del documento (un paso de deshacer)."""
    if not v.doc:
        return None
    old = FBL.grid(v.doc)
    if not on:
        if old is None:
            return None
        FBL.set_grid(v.doc, None)
    else:
        size = size or (v.fx_bl_size.value() if hasattr(v, "fx_bl_size") else 0) or FBL.suggest_size(v.doc)
        show = (old.get("show", True) if old else True) if show is None else show
        offset = old.get("offset", 0.0) if old else 0.0
        if old and (old["size"], old.get("show", True)) == (float(size), bool(show)):
            return old
        FBL.set_grid(v.doc, size, offset, show)
    _done(v, "Cuadrícula base")
    return FBL.grid(v.doc)


def _need_grid(v) -> bool:
    if v.doc and FBL.grid(v.doc):
        return True
    if v.doc:
        _info(v, "Activa antes la cuadrícula base («Usar»).")
    return False


def snap_page(v) -> int:
    if not _need_grid(v):
        return 0
    n = FBL.snap_page(v.doc, v.page)
    if n:
        _done(v, "Ajustar a la cuadrícula base")
    return n


def snap_styles(v) -> list[str]:
    if not _need_grid(v):
        return []
    out = FBL.snap_styles(v.doc)
    if out:
        _done(v, "Estilos a la cuadrícula base")
    return out


def paint_baseline(v, p, j: int, w: float) -> None:   # v = el lienzo (tiene doc y scale)
    """Las líneas de la cuadrícula en la página j del lienzo (no se exportan)."""
    g = FBL.grid(v.doc) if v.doc else None
    if not g or not g.get("show", True) or g["size"] * v.scale < 4:
        return
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPen
    import theme as T
    c = QColor(T.OK)
    c.setAlpha(70)
    p.setPen(QPen(c, 1.0 / v.scale))
    t, r, b, l = FM.margins(v.doc, j)
    for y in FBL.lines(v.doc, j):
        p.drawLine(QPointF(l, y), QPointF(w - r, y))


# ================================================================ EPUB
EPUB_KEY = "epub"
EPUB_NAME = "Libro electrónico EPUB 3 (diseño fijo)…"


def note_exports(v, files) -> None:
    """Cuenta a LIBRARY lo que Flow acaba de exportar, derivado del `.pfflow` (P6). Nunca falla."""
    try:
        import export_visible as EV
        EV.note_exports([f for f in files or () if f], getattr(v, "path", "") or None, "flow")
    except Exception:  # noqa: BLE001
        pass


def export_epub(v, pages: list[int] | None = None, path: str | None = None) -> dict | None:
    """EPUB de diseño fijo: cada página como imagen con su texto en una capa invisible (buscar, leer en voz alta)."""
    import free_export as FE
    import free_export_ui as FEU
    if FEU.deny(v, "flow", FE.VECTOR, "Exportar en EPUB"):      # versión gratuita (D-274)
        return None
    import os
    import flow_epub as FEP
    from PySide6.QtWidgets import QApplication, QProgressDialog
    if not v.doc:
        return None
    if not path:
        base = v.doc.get("name") or "documento"
        path, _ = QFileDialog.getSaveFileName(v, "Exportar EPUB", os.path.join(os.path.expanduser("~"),
                                                                              f"{base}.epub"), "EPUB (*.epub)")
        if not path:
            return None
    n = len(pages) if pages else len(v.doc["pages"])
    dlg = QProgressDialog("Escribiendo el EPUB…", "", 0, n, v)
    dlg.setCancelButton(None)
    dlg.setMinimumDuration(400)

    def prog(k, total):
        dlg.setMaximum(total)
        dlg.setValue(k)
        QApplication.processEvents()
    try:
        r = FEP.export(v.doc, path, v.cache, pages=pages, progress=prog)
    except Exception as ex:
        dlg.close()
        QMessageBox.warning(v, "Flow", f"No se pudo escribir el EPUB:\n{claro(ex)}")
        return None
    dlg.close()
    v.commit("Exportar EPUB")     # guarda el id del libro (`epub_id`) para la próxima vez
    note_exports(v, [path])
    return r


# ================================================================ comentarios sin leer
def mark_seen(v, share: dict | None, file_id: str | None) -> int:
    """Al ver los comentarios de un archivo compartido, dejan de contar como sin leer."""
    import flow_notify as FNO
    if not v.doc or not share or not file_id:
        return 0
    n = FNO.mark_seen(share, file_id, getattr(v, "cfg_dir", None))     # también en la bandeja común
    if n:
        v.autosave_timer.start()     # lo compartido no pasa por deshacer
    return n


def check_comments(v, on_found=None) -> bool:
    """Si Google Drive ya está conectado, lee en segundo plano los comentarios de las comparticiones publicadas
    (nunca pide permiso ni abre el navegador). Lo nuevo se anuncia en el estado del documento."""
    import flow_notify as FNO
    import flow_share as SH
    doc = v.doc
    if not doc or not SH.shares(doc):
        return False
    try:
        d = v._drive()
        if not d.connected():
            return False
    except Exception:
        return False
    work = {"shares": copy.deepcopy(doc.get("shares"))}
    import flow as F

    def ok(found):
        if v.doc is not doc:
            return
        doc["shares"] = work["shares"]
        v.autosave_timer.start()
        msg = FNO.message(doc, found)
        if msg:
            v.state_lbl.setText(msg)
            v.state_lbl.setToolTip(msg)
        if on_found:
            on_found(found)
        try:
            v.refresh_shares()
        except Exception:
            pass
    v._notify_task = F._Task(v, lambda: FNO.check(d, work), ok, lambda m: None)
    return True


# ================================================================ momentos (IA local) y línea temporal
def chosen_recs(v) -> list[dict]:
    """Las fichas elegidas en la biblioteca (pestaña Fotos)."""
    ids = [it.data(Qt.UserRole) for it in v.lib_list.selectedItems()]
    return [v.lib.assets[i] for i in ids if i in v.lib.assets]


def _size_of(v):
    return v.cache.full_size if hasattr(v, "cache") else None


def moments_ready() -> bool:
    """¿Están los textos de los momentos? (el modelo de CLIP se busca al usarlo)."""
    import flow_moments as FMO
    return FMO.available()


def analyze_moments(parent, recs: list[dict], size_of=None, ai=None) -> dict | None:
    """`flow_moments.analyze` de las fotos en un hilo, con progreso y Cancelar. None si no hay modelo o se cancela."""
    import threading
    import flow_moments as FMO
    import flow_story as FST
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QProgressDialog
    ai = ai or FMO.classifier()
    if ai is None:
        QMessageBox.information(parent, "Flow", "Para reconocer los momentos falta un modelo de IA. Se descarga "
                                                "en Ajustes › IA y modelos («Tipo de escena»); mientras, los capítulos van por la hora.")
        return None
    photos = FST.photo_info(recs, size_of)
    if not photos:
        return {}
    state = {"n": 0, "done": False, "out": None, "err": None, "cancel": False}

    def work():
        try:
            state["out"] = FMO.analyze(photos, ai, cache=FMO.default_cache(),
                                       progress=lambda n, t: state.__setitem__("n", n),
                                       cancel=lambda: state["cancel"])
        except Exception as ex:      # noqa: BLE001 — se enseña tal cual
            state["err"] = str(ex)
        state["done"] = True
    dlg = QProgressDialog("Reconociendo los momentos del evento…", "Cancelar", 0, len(photos), parent)
    dlg.setMinimumDuration(300)
    dlg.canceled.connect(lambda: state["done"] or state.__setitem__("cancel", True))   # cerrarla al acabar también lo emite
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(80)

    def tick():
        dlg.setValue(state["n"])
        if state["done"]:
            timer.stop()
            loop.quit()
    timer.timeout.connect(tick)
    threading.Thread(target=work, daemon=True).start()
    timer.start()
    loop.exec()
    dlg.close()
    if state["err"]:
        QMessageBox.warning(parent, "Flow", f"No se pudieron reconocer los momentos:\n{state['err']}")
        return None
    return None if state["cancel"] else state["out"]


def build_timeline(v, recs: list[dict], info: dict | None = None, **kw) -> dict:
    import flow_timeline as FTL
    r = FTL.build(v.doc, recs, at=v.page, size_of=_size_of(v), info=info, **kw)
    if r["pages"]:
        v.commit("Línea temporal")
        v.refresh_pages()
        v.set_page(r["pages"][0])
        refresh(v)
    return r


def timeline_dialog(v) -> dict | None:
    from PySide6.QtWidgets import QSpinBox
    if not v.doc:
        return None
    recs = chosen_recs(v)
    if not any(r.get("kind") in ("photo", "image") for r in recs):
        _info(v, "Elige primero las fotos en Fotos (biblioteca): la línea temporal sale de su hora.")
        return None
    dlg = QDialog(v)
    dlg.setWindowTitle("Línea temporal")
    f = QFormLayout(dlg)
    title = QLineEdit(v.doc.get("name", ""))
    gap = QSpinBox()
    gap.setRange(5, 600)
    gap.setValue(40)
    gap.setSuffix(" min")
    gap.setToolTip("Un momento nuevo cuando entre dos fotos seguidas pasa más de este tiempo")
    per_page = QSpinBox()
    per_page.setRange(1, 12)
    per_page.setValue(5)
    per_stop = QSpinBox()
    per_stop.setRange(0, 6)
    per_stop.setValue(2)
    ai = QCheckBox("Momentos con la IA (ceremonia, cóctel, baile…)")
    ai.setEnabled(moments_ready())
    ai.setToolTip("Local, con la IA de escenas de Events: nombra y parte los momentos por lo que se ve"
                  if moments_ready() else "Faltan los textos de los momentos de la IA")
    f.addRow("Título", title)
    f.addRow("Momento nuevo tras una pausa de", gap)
    if v.doc.get("kind") != FM.CANVAS:
        f.addRow("Momentos por página", per_page)
    f.addRow("Fotos por momento", per_stop)
    f.addRow("", ai)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    f.addRow(bb)
    if dlg.exec() != QDialog.Accepted:
        return None
    info = analyze_moments(v, recs, _size_of(v)) if ai.isChecked() else None
    r = build_timeline(v, recs, info, gap_min=gap.value(), per_page=per_page.value(), per_stop=per_stop.value(),
                       title=title.text().strip())
    if not r["pages"]:
        _info(v, "Las fotos elegidas no tienen hora de la toma.")
    return r


def remove_timeline(v, tid: str | None = None) -> int:
    import flow_timeline as FTL
    if not v.doc:
        return 0
    if not tid:
        sel = [e.get("timeline") for e in v.canvas.selected() if e.get("timeline")]
        ids = [e.get("timeline") for pg in v.doc["pages"] for e in pg["elements"] if e.get("timeline")]
        tid = (sel or ids[-1:] or [None])[0]
    if not tid:
        _info(v, "El documento no tiene línea temporal.")
        return 0
    n = FTL.remove(v.doc, tid)
    v.page = min(v.page, len(v.doc["pages"]) - 1)
    v.canvas.sel = []
    _done(v, "Quitar línea temporal", pages=True)
    return n


# ================================================================ vídeo
def _media():
    import flow_media as FMD
    return FMD


def selected_video(v) -> dict | None:
    return next((e for e in v.canvas.selected() if _media().is_video(e)), None)


def place_video(v, rec: dict | None = None) -> dict | None:
    """Coloca el vídeo en el centro de la página actual. Sin `rec`: el elegido en Fotos o uno del disco."""
    import flow_assets as FA
    FMD = _media()
    if not v.doc:
        return None
    if rec is None:
        rec = next((r for r in chosen_recs(v) if r.get("kind") == "video"), None)
    if rec is None:
        p, _ = QFileDialog.getOpenFileName(v, "Colocar vídeo", "", "Vídeo (*.mp4 *.m4v *.mov *.webm *.avi *.mkv)")
        if not p:
            return None
        rec = v.lib.add(FA.asset_record(p))
        v.refresh_library()
    pw, ph = FM.page_size(v.doc, v.doc["pages"][v.page])
    el = FMD.add_video(v.doc, v.page, rec, pw * 0.25, ph * 0.25)
    if el is None:
        _info(v, "No se pudo leer el vídeo (formato o archivo dañado).")
        return None
    el["y"] = max(0.0, (ph - el["h"]) / 2)
    v._added(el, "Colocar vídeo")
    return el


def set_video(v, el: dict, t: float | None = None, **opts) -> bool:
    """Cartel en el segundo `t` y opciones (loop, muted, autoplay, controls); un paso de deshacer."""
    FMD = _media()
    if t is not None and abs(float(t) - float(el["video"].get("t") or 0)) > 1e-3:
        if not FMD.set_poster(v.doc, el, t):
            return False
    for k, val in opts.items():
        if k in FMD.VIDEO_DEFAULTS and k != "t":
            el["video"][k] = bool(val)
    _done(v, "Vídeo")
    return True


def video_dialog(v) -> None:
    from PySide6.QtWidgets import QDoubleSpinBox
    el = selected_video(v) if v.doc else None
    if not el:
        return _info(v, "Elige un vídeo en el lienzo.")
    vd = el["video"]
    dlg = QDialog(v)
    dlg.setWindowTitle("Vídeo")
    f = QFormLayout(dlg)
    t = QDoubleSpinBox()
    t.setRange(0, max(0.0, float(vd.get("duration") or 0)))
    t.setDecimals(1)
    t.setSuffix(" s")
    t.setValue(float(vd.get("t") or 0))
    f.addRow("Cartel en el segundo", t)
    checks = {}
    for k, name in (("autoplay", "Empezar solo"), ("loop", "En bucle"), ("muted", "Sin sonido"),
                    ("controls", "Con controles")):
        c = QCheckBox(name)
        c.setChecked(bool(vd.get(k)))
        checks[k] = c
        f.addRow("", c)
    _, label = _ui()
    f.addRow(label("En papel, PDF e imagen sale el cartel; en el EPUB y en la presentación, el vídeo.", "muted"))
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    f.addRow(bb)
    if dlg.exec() == QDialog.Accepted:
        if not set_video(v, el, t.value(), **{k: c.isChecked() for k, c in checks.items()}):
            _info(v, "No se pudo sacar ese fotograma del vídeo.")


def video_at(presenter, pos) -> dict | None:
    """El vídeo de la página de la presentación bajo el punto de la pantalla (o None)."""
    FMD = _media()
    doc, i = presenter.doc, presenter.i
    pw, ph = FM.page_size(doc, doc["pages"][i])
    s = min(presenter.width() / pw, presenter.height() / ph)
    ox, oy = (presenter.width() - pw * s) / 2, (presenter.height() - ph * s) / 2
    x, y = (pos.x() - ox) / s, (pos.y() - oy) / s
    for el in reversed(doc["pages"][i]["elements"]):
        if FMD.is_video(el) and el["x"] <= x <= el["x"] + el["w"] and el["y"] <= y <= el["y"] + el["h"]:
            return el
    return None


def multimedia() -> bool:
    """¿Trae esta instalación QtMultimedia (PySide6-Addons)? Sin él, los vídeos se abren con el reproductor de
    Windows."""
    try:
        from PySide6 import QtMultimedia, QtMultimediaWidgets   # noqa: F401
        return True
    except Exception:
        return False


def _screen_rect(presenter, el: dict):
    from PySide6.QtCore import QRect
    doc, i = presenter.doc, presenter.i
    pw, ph = FM.page_size(doc, doc["pages"][i])
    s = min(presenter.width() / pw, presenter.height() / ph)
    ox, oy = (presenter.width() - pw * s) / 2, (presenter.height() - ph * s) / 2
    return QRect(round(ox + el["x"] * s), round(oy + el["y"] * s), max(1, round(el["w"] * s)),
                 max(1, round(el["h"] * s)))


def start_video(presenter, el: dict):
    """Reproduce el vídeo encima de su cartel, en su sitio de la página (QtMultimedia). Devuelve el reproductor."""
    import os
    from PySide6.QtCore import QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    path = _media().video_path(presenter.doc, el)
    if not os.path.isfile(path):
        return None
    clips = presenter.__dict__.setdefault("_clips", {})
    old = clips.pop(el["id"], None)
    if old:
        _drop(old)
    vd = el.get("video") or {}
    w = QVideoWidget(presenter)
    w.setAspectRatioMode(Qt.KeepAspectRatioByExpanding)     # como el marco: llena y recorta
    w.setGeometry(_screen_rect(presenter, el))
    w.setCursor(Qt.BlankCursor)
    w.mousePressEvent = lambda e, el=el: (toggle_video(presenter, el) if e.button() == Qt.LeftButton
                                          else presenter.mousePressEvent(e))
    player = QMediaPlayer(presenter)
    audio = QAudioOutput(presenter)
    audio.setMuted(bool(vd.get("muted", True)))
    player.setAudioOutput(audio)
    player.setVideoOutput(w)
    player.setLoops(QMediaPlayer.Infinite if vd.get("loop") else 1)
    player.setSource(QUrl.fromLocalFile(path))
    if vd.get("t"):
        player.setPosition(int(float(vd["t"]) * 1000))
    w.setVisible(not presenter.black)
    player.play()
    clips[el["id"]] = {"el": el, "player": player, "audio": audio, "widget": w}
    return player


def _drop(clip: dict) -> None:
    """Para y borra un vídeo. El reproductor suelta antes su salida y su archivo, y se borra en el acto: con
    `deleteLater`, si otro reproductor empezaba antes de que se borrara (cerrar y abrir otra presentación, pasar de
    página con vídeos en las dos), el hilo de FFmpeg de QtMultimedia abortaba el proceso."""
    from PySide6.QtCore import QUrl
    p = clip["player"]
    p.stop()
    p.setVideoOutput(None)
    p.setAudioOutput(None)
    p.setSource(QUrl())
    clip["widget"].hide()
    import shiboken6        # al momento, no con deleteLater: uno que se borra mientras otro empieza aborta FFmpeg
    for o in (p, clip["audio"], clip["widget"]):
        if shiboken6.isValid(o):
            shiboken6.delete(o)


def toggle_video(presenter, el: dict) -> None:
    from PySide6.QtMultimedia import QMediaPlayer
    clip = presenter.__dict__.get("_clips", {}).get(el["id"])
    if clip is None:
        start_video(presenter, el)
    elif clip["player"].playbackState() == QMediaPlayer.PlayingState:
        clip["player"].pause()
    else:
        clip["player"].play()


def stop_videos(presenter) -> None:
    for clip in presenter.__dict__.pop("_clips", {}).values():
        _drop(clip)


def present_page(presenter) -> None:
    """Al cambiar de página: se paran los vídeos de la anterior y empiezan los que tienen «Empezar solo»."""
    stop_videos(presenter)
    if not multimedia():
        return
    for el in presenter.doc["pages"][presenter.i]["elements"]:
        if _media().is_video(el) and (el.get("video") or {}).get("autoplay"):
            start_video(presenter, el)


def place_videos(presenter) -> None:
    """Tras cambiar de tamaño o con la pantalla en negro."""
    for clip in presenter.__dict__.get("_clips", {}).values():
        clip["widget"].setGeometry(_screen_rect(presenter, clip["el"]))
        clip["widget"].setVisible(not presenter.black)


def play_video(presenter, el: dict) -> bool:
    """Clic en un vídeo al presentar: se reproduce (o se pausa) en su sitio; sin QtMultimedia, con el reproductor
    de Windows."""
    import os
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    if multimedia():
        toggle_video(presenter, el)
        return True
    p = _media().video_path(presenter.doc, el)
    if not os.path.isfile(p):
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(p))


def video_notices(doc: dict, target: str) -> list[dict]:
    """Los avisos de `flow_media.notices` como incidencias del preflight."""
    return [{"level": n["level"], "message": n["text"], "page": n.get("page"), "element": n.get("element"),
             "code": n.get("code")} for n in _media().notices(doc, target)]


# ================================================================ tipografías
def on_open(v) -> list[str]:
    """Al abrir: fuentes del documento registradas y carteles que faltan rehechos. Devuelve las que no cargaron."""
    FMD = _media()
    if not v.doc:
        return []
    bad = FMD.load_fonts(v.doc)
    import font_list_ui
    font_list_ui.offer(v, "flow")
    try:
        FMD.refresh_posters(v.doc)
    except Exception:
        pass
    return bad


def add_fonts(v, recs: list[dict] | None = None) -> dict:
    import flow_assets as FA
    FMD = _media()
    if not v.doc:
        return {}
    if recs is None:
        recs = [r for r in chosen_recs(v) if r.get("kind") == "font"]
        if not recs:
            ps, _ = QFileDialog.getOpenFileNames(v, "Añadir fuentes", "", "Fuentes (*.ttf *.otf *.ttc)")
            recs = [v.lib.add(FA.asset_record(p)) for p in ps]
            if recs:
                v.refresh_library()
    if not recs:
        return {}
    got = FMD.attach_fonts(v.doc, recs)
    if got:
        _done(v, "Fuentes del documento")
    else:
        _info(v, "No se reconoció ninguna fuente en esos archivos.")
    return got


def fonts_report(v, show: bool = True) -> str:
    FMD = _media()
    if not v.doc:
        return ""
    used = sorted(FMD.used_families(v.doc))
    miss = FMD.missing(v.doc)
    extra = FMD.unused_fonts(v.doc)
    mine = sorted((v.doc.get("fonts") or {}).keys())
    lines = [f"Usa {len(used)}: " + (", ".join(used) or "—")]
    lines.append("Faltan en este equipo: " + (", ".join(miss) if miss else "ninguna"))
    lines.append("Viajan con el documento: " + (", ".join(mine) if mine else "ninguna"))
    if extra:
        lines.append("Anotadas y sin usar: " + ", ".join(extra))
    text = "\n".join(lines)
    if show:
        _info(v, text)
    return text


def _fonts_refresh(v) -> None:
    lbl = getattr(v, "fx_fonts_lbl", None)
    if lbl is None:
        return
    miss = _media().missing(v.doc) if v.doc else []
    lbl.setVisible(bool(miss))
    lbl.setText(("⚠ Faltan: " + ", ".join(miss)) if miss else "")


def package_fonts(v, result: dict, folder: str) -> list[str]:
    """Tras `production.export_package`: copia las fuentes del documento a «Fuentes» y las añade al ZIP."""
    import os
    import zipfile
    FMD = _media()
    out = FMD.collect(v.doc, os.path.join(folder, "Fuentes"))
    if out and result.get("zip") and os.path.isfile(result["zip"]):
        with zipfile.ZipFile(result["zip"], "a", zipfile.ZIP_DEFLATED) as z:
            names = set(z.namelist())
            for p in out:
                arc = os.path.relpath(p, folder).replace(os.sep, "/")
                if arc not in names:
                    z.write(p, arc)
        result.setdefault("files", []).extend(out)
    return out


# ================================================================ preflight
def fonts_available(doc: dict) -> set | None:
    """Las familias que este equipo puede pintar (para `production.preflight(..., fonts=)`)."""
    try:
        return _media().available(doc)
    except Exception:
        return None


def extra_issues(doc: dict, target: str = "pdf") -> list[dict]:
    """Lo que el preflight de producción no sabe: vídeos (y, más adelante, notas al pie)."""
    out = []
    try:
        out += video_notices(doc, target)
    except Exception:
        pass
    try:
        import flow_notes as FN
        out += [{"level": "warning", "message": f"Notas al pie: {m}.", "code": "footnotes"} for m in FN.preflight(doc)]
    except Exception:
        pass
    return out


# ================================================================ notas al pie
def _sel_story(v):
    el, story = v._story_sel() if v.doc else (None, None)
    return story


def note_in_editor(v) -> None:
    if not _sel_story(v):
        return _info(v, "Elige un marco de artículo (texto largo) y escribe la nota en su editor, donde vaya la "
                        "llamada.")
    v.edit_story()


def _call_fragments(ed):
    """[(QTextCursor que abarca la llamada, nid)] del editor, en orden."""
    from PySide6.QtGui import QTextCursor
    import flow as F
    out = []
    b = ed.document().begin()
    while b.isValid():
        it = b.begin()
        while not it.atEnd():
            fr = it.fragment()
            nid = fr.charFormat().property(F._UP_FN)
            if nid:
                c = QTextCursor(ed.document())
                c.setPosition(fr.position())
                c.setPosition(fr.position() + fr.length(), QTextCursor.KeepAnchor)
                out.append((c, nid))
            it += 1
        b = b.next()
    return out


def renumber_editor(editor) -> None:
    """Números de las llamadas del editor por orden de aparición."""
    for n, (c, nid) in enumerate(_call_fragments(editor.ed), 1):
        if c.selectedText() != str(n):
            c.insertText(str(n), editor._fmt({"fn": nid, "sup": True}))
    _notes_fill(editor)


def insert_note(editor, text: str | None = None) -> str | None:
    """Llamada en el cursor del editor de artículos y su nota (`editor.notes`, se guarda al aceptar)."""
    from PySide6.QtWidgets import QInputDialog
    if text is None:
        text, ok = QInputDialog.getMultiLineText(editor, "Nota al pie", "Texto de la nota")
        if not ok:
            return None
    text = (text or "").strip()
    if not text:
        return None
    import flow_notes as FN
    nid = FN._nid({"notes": editor.notes})
    editor.notes[nid] = {"text": text}
    c = editor.ed.textCursor()
    c.clearSelection()
    c.insertText("0", editor._fmt({"fn": nid, "sup": True}))
    editor.ed.setTextCursor(c)
    editor.ed.setCurrentCharFormat(editor._fmt({}))      # lo que se escriba después no es parte de la llamada
    renumber_editor(editor)
    return nid


def notes_panel(editor, lay) -> None:
    """Lista de las notas en el editor de artículos: doble clic edita, «Quitar nota» quita nota y llamada."""
    btn, label = _ui()
    editor.notes_list = QListWidget()
    editor.notes_list.setMaximumHeight(110)
    editor.notes_list.setWordWrap(True)
    editor.notes_list.itemDoubleClicked.connect(lambda it: edit_note(editor, it.data(Qt.UserRole)))
    h = QHBoxLayout()
    h.addWidget(label("Notas al pie", "meta"))
    h.addStretch(1)
    b = btn("Quitar nota", "small", "La nota elegida y su llamada")
    b.clicked.connect(lambda: editor.notes_list.currentItem() and
                      remove_note_editor(editor, editor.notes_list.currentItem().data(Qt.UserRole)))
    b.setEnabled(False)
    editor.notes_list.currentItemChanged.connect(lambda it, _was: b.setEnabled(it is not None))
    h.addWidget(b)
    lay.addLayout(h)
    lay.addWidget(editor.notes_list)
    _notes_fill(editor)


def _notes_fill(editor) -> None:
    lst = getattr(editor, "notes_list", None)
    if lst is None:
        return
    lst.clear()
    called = [nid for _, nid in _call_fragments(editor.ed)]
    for n, nid in enumerate(called, 1):
        it = QListWidgetItem(f"{n}. {editor.notes.get(nid, {}).get('text', '(sin texto)')}")
        it.setData(Qt.UserRole, nid)
        lst.addItem(it)
    for nid, note in editor.notes.items():
        if nid not in called:
            it = QListWidgetItem(f"— (sin llamada) {note.get('text', '')}")
            it.setData(Qt.UserRole, nid)
            lst.addItem(it)
    lst.setVisible(bool(lst.count()))


def edit_note(editor, nid: str, text: str | None = None) -> None:
    from PySide6.QtWidgets import QInputDialog
    if text is None:
        text, ok = QInputDialog.getMultiLineText(editor, "Nota al pie", "Texto de la nota",
                                                 editor.notes.get(nid, {}).get("text", ""))
        if not ok:
            return
    editor.notes[nid] = dict(editor.notes.get(nid) or {}, text=text.strip())
    _notes_fill(editor)


def remove_note_editor(editor, nid: str) -> None:
    for c, k in reversed(_call_fragments(editor.ed)):
        if k == nid:
            c.removeSelectedText()
    editor.notes.pop(nid, None)
    renumber_editor(editor)


def store_notes(doc: dict, story: dict, notes: dict) -> None:
    """Al aceptar el editor: las notas del artículo y los números de las llamadas."""
    import flow_notes as FN
    if notes:
        story["notes"] = notes
    else:
        story.pop("notes", None)
    FN.renumber(story)


def notes_dialog(v) -> None:
    """Las notas del artículo elegido, para cambiar su texto o quitarlas (con su llamada)."""
    import flow_notes as FN
    story = _sel_story(v)
    if not story:
        return _info(v, "Elige un marco de artículo (texto largo).")
    if not story.get("notes"):
        return _info(v, "Este artículo no tiene notas: añádelas con «Nota al pie…».")
    dlg = QDialog(v)
    dlg.setWindowTitle("Notas al pie")
    dlg.resize(520, 360)
    lay = QVBoxLayout(dlg)
    lst = QListWidget()
    lst.setWordWrap(True)
    lay.addWidget(lst, 1)

    def fill():
        lst.clear()
        for n, nid, text in FN.notes_list(story):
            it = QListWidgetItem(f"{n}. {text}")
            it.setData(Qt.UserRole, nid)
            lst.addItem(it)
        for nid in FN.orphans(story):
            it = QListWidgetItem(f"— (sin llamada) {story['notes'][nid].get('text', '')}")
            it.setData(Qt.UserRole, nid)
            lst.addItem(it)

    def edit(it):
        from PySide6.QtWidgets import QInputDialog
        nid = it.data(Qt.UserRole)
        text, ok = QInputDialog.getMultiLineText(dlg, "Nota al pie", "Texto de la nota",
                                                 story["notes"].get(nid, {}).get("text", ""))
        if ok:
            set_note(v, story, nid, text)
            fill()

    def remove():
        it = lst.currentItem()
        if it:
            remove_note(v, story, it.data(Qt.UserRole))
            fill()
    lst.itemDoubleClicked.connect(edit)
    btn, _ = _ui()
    h = QHBoxLayout()
    b = btn("Quitar nota", "small", "La nota y su llamada")
    b.clicked.connect(remove)
    h.addWidget(b)
    h.addStretch(1)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.rejected.connect(dlg.reject)
    h.addWidget(bb)
    lay.addLayout(h)
    fill()
    dlg.exec()


def set_note(v, story: dict, nid: str, text: str) -> None:
    import flow_notes as FN
    FN.set_note(v.doc, story["id"], nid, text.strip())
    _done(v, "Nota al pie")


def remove_note(v, story: dict, nid: str) -> None:
    import flow_notes as FN
    FN.remove_note(v.doc, story["id"], nid)
    _done(v, "Quitar nota al pie")
