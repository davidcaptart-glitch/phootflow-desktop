"""TATTOO STUDIO: la ventana del espacio (Qt). Lógica en tattoo/model, store y styles.

Secciones de esta versión (las que existen de verdad; el resto de pasos del flujo se ven, pero no se pulsan):
- Proyecto: los pasos del flujo con su estado real, alias del cliente, notas, estilo y la lista de proyectos.
- Diseños: los diseños del proyecto (por referencia), su estilo, zona, tamaño en mm y estado; se crean en Vector y
  se abren en su editor de siempre (Vector, Graphics o Edits) con el `open_in` del Shell.
- Estilos: los 14 predefinidos y los propios; editar y guardar crea un estilo propio.
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSplitter, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

import flow_history as FH
import icons as I
import tattoo.designer as TD
import tattoo.model as TM
import tattoo.store as TS
import tattoo.styles as ST
import tattoo.thumbs as TT
import ui as UI

APP = "PhootFlow"
OPEN_ENV = {"vector": "vector", "design": "graphics", "image": "edits", "photo": "edits"}
OPEN_NAME = {"vector": "Vector", "graphics": "Graphics", "edits": "Edits"}
LINK_TEXT = {"ok": "", "modified": "El archivo ha cambiado desde que se añadió.",
             "missing": "No se encuentra el archivo (se movió o se borró)."}

QSS = """
QFrame#tatBar { background: #0B0F1A; border-bottom: 1px solid #1B2133; }
QLineEdit#tatName { background: transparent; border: none; font-size: 12pt; font-weight: 600; }
QLineEdit#tatName:focus { background: #121826; border-radius: 4px; }
QListWidget#tatNav { background: #0B0F1A; border: none; border-right: 1px solid #1B2133; padding-top: 8px; }
QListWidget#tatNav::item { padding: 9px 14px; color: #9AA3B8; }
QListWidget#tatNav::item:selected { background: rgba(245, 13, 138, 0.14); color: #FFFFFF; border-radius: 0; }
QLabel#tatTitle { font-size: 14pt; font-weight: 600; }
QLabel#tatWarn { color: #F2C14E; }
QLabel#tatEmpty { color: #7D869C; font-size: 11pt; }
"""


def _btn(text: str, kind: str = "ghost", icon: str | None = None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        b.setIcon(I.icon(icon, 16))
    if tip:
        b.setToolTip(tip)
    return b


def _label(text: str, kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


class NewDesignDialog(QDialog):
    def __init__(self, parent, style: dict):
        super().__init__(parent)
        self.setWindowTitle("Nuevo diseño")
        f = QFormLayout(self)
        self.name = QLineEdit("Diseño")
        self.w = QDoubleSpinBox(decimals=1, minimum=1, maximum=TM.MAX_SIZE_MM, value=80, suffix=" mm")
        self.h = QDoubleSpinBox(decimals=1, minimum=1, maximum=TM.MAX_SIZE_MM, value=120, suffix=" mm")
        f.addRow("Nombre", self.name)
        f.addRow("Ancho", self.w)
        f.addRow("Alto", self.h)
        f.addRow(_label(f"Se crea en Vector con una mesa de trabajo de ese tamaño real. Estilo: {style['name']} "
                        f"(trazo de {style['tools']['stroke_mm']:g} mm).", "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class TattooView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.open_in = getattr(host, "open_from_flow", None)
        self.setStyleSheet(QSS)
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._topbar())
        split = QSplitter(Qt.Horizontal)
        self.nav = QListWidget()
        self.nav.setObjectName("tatNav")
        self.nav.setIconSize(QSize(18, 18))
        for icon, text in (("info", "Proyecto"), ("pen", "Diseños"), ("palette", "Estilos")):
            self.nav.addItem(QListWidgetItem(I.icon(icon, 18), text))
        self.nav.setFixedWidth(170)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._project_page())
        self.pages.addWidget(self._designs_page())
        self.pages.addWidget(self._styles_page())
        self.designer = TD.DesignerPage()
        self.designer.back.connect(self.close_designer)
        self.pages.addWidget(self.designer)   # 3: fuera de la navegación; se entra al abrir un diseño vectorial
        self._designing: str | None = None
        self.nav.currentRowChanged.connect(self._go)
        split.addWidget(self.nav)
        split.addWidget(self.pages)
        split.setStretchFactor(1, 1)
        v.addWidget(split, 1)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.nav.setCurrentRow(0)
        self._fill_styles()
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("tatBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(6)
        b = UI.icon_button("folder", "Proyectos: nuevo, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nuevo proyecto", self.new_project)
        m.addAction(I.icon("open", 16), "Abrir un archivo de proyecto…", self.open_file)
        m.addAction("Duplicar este proyecto", self.duplicate_project)
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Eliminar este proyecto (a la papelera)", self.delete_project)
        m.addAction("Recuperar un proyecto eliminado…", self.restore_deleted)
        b.setMenu(m)
        b.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        h.addWidget(b)
        self.name = QLineEdit()
        self.name.setObjectName("tatName")
        self.name.setMinimumWidth(260)
        self.name.setToolTip("Nombre del proyecto")
        self.name.editingFinished.connect(self._rename)
        h.addWidget(self.name)
        self.saved_lbl = _label("", "faint")
        self.saved_lbl.setWordWrap(False)
        h.addWidget(self.saved_lbl)
        h.addStretch(1)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Y)")
        self.b_redo.clicked.connect(self.redo)
        h.addWidget(self.b_undo)
        h.addWidget(self.b_redo)
        return bar

    def _project_page(self) -> QWidget:
        page = QWidget()
        g = QHBoxLayout(page)
        g.setContentsMargins(24, 20, 24, 20)
        g.setSpacing(28)
        left = QVBoxLayout()
        self.p_title = _label("", "tatTitle")
        left.addWidget(self.p_title)
        self.steps_row = QHBoxLayout()
        self.steps_row.setSpacing(6)
        left.addLayout(self.steps_row)
        self.p_summary = _label("", "muted")
        left.addWidget(self.p_summary)
        self.p_form = QWidget()
        f = QFormLayout(self.p_form)
        f.setContentsMargins(0, 12, 0, 0)
        self.alias = QLineEdit()
        self.alias.setPlaceholderText("Un alias basta: no guardes aquí datos personales")
        self.alias.editingFinished.connect(lambda: self._set_client("alias", self.alias.text().strip()))
        self.p_notes = QPlainTextEdit()
        self.p_notes.setPlaceholderText("Idea, zona, referencias que trajo, fechas de sesión…")
        self.p_notes.setMaximumHeight(140)
        self.p_notes.textChanged.connect(lambda: self._set_client("notes", self.p_notes.toPlainText()))
        self.p_style = QComboBox()
        self.p_style.activated.connect(lambda _: self._set_project_style(self.p_style.currentData()))
        f.addRow("Cliente", self.alias)
        f.addRow("Notas", self.p_notes)
        f.addRow("Estilo del proyecto", self.p_style)
        left.addWidget(self.p_form)
        self.p_empty = QWidget()
        ev = QVBoxLayout(self.p_empty)
        ev.addWidget(_label("Todavía no hay ningún proyecto abierto. Un proyecto reúne los diseños de un tatuaje "
                            "o de un cliente: créalo y añade o dibuja el primer diseño.", "tatEmpty"))
        b_new = _btn("  Nuevo proyecto", "primary", "plus")
        b_new.clicked.connect(self.new_project)
        ev.addWidget(b_new, 0, Qt.AlignLeft)
        left.addWidget(self.p_empty)
        left.addStretch(1)
        g.addLayout(left, 3)

        right = QVBoxLayout()
        right.addWidget(_label("PROYECTOS", "blockTitle"))
        self.proj_list = QListWidget()
        self.proj_list.setObjectName("list")
        self.proj_list.itemDoubleClicked.connect(lambda it: self.open_project(it.data(Qt.UserRole)))
        right.addWidget(self.proj_list, 1)
        row = QHBoxLayout()
        b_open = _btn("Abrir", "ghost", "open")
        b_open.clicked.connect(lambda: self.proj_list.currentItem() and
                               self.open_project(self.proj_list.currentItem().data(Qt.UserRole)))
        b_new2 = _btn("Nuevo", "ghost", "plus")
        b_new2.clicked.connect(self.new_project)
        row.addWidget(b_open)
        row.addWidget(b_new2)
        row.addStretch(1)
        right.addLayout(row)
        g.addLayout(right, 2)
        return page

    def _designs_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(20, 16, 20, 16)
        row = QHBoxLayout()
        row.addWidget(_label("Diseños", "tatTitle"))
        row.addStretch(1)
        self.b_new_design = _btn("  Nuevo diseño en Vector…", "primary", "plus",
                                 "Documento de Vector con una mesa de trabajo del tamaño real del tatuaje")
        self.b_new_design.clicked.connect(self.new_design)
        self.b_add = _btn("  Añadir archivos…", "ghost", "image",
                          "Vectores (.pfvector, .svg), diseños de Graphics o imágenes. Se enlazan: no se copian")
        self.b_add.clicked.connect(self.add_files)
        row.addWidget(self.b_new_design)
        row.addWidget(self.b_add)
        v.addLayout(row)
        split = QSplitter(Qt.Horizontal)
        self.d_list = QListWidget()
        self.d_list.setObjectName("grid")
        self.d_list.setViewMode(QListWidget.IconMode)
        self.d_list.setIconSize(QSize(TT.SIDE, TT.SIDE))
        self.d_list.setGridSize(QSize(TT.SIDE + 30, TT.SIDE + 44))
        self.d_list.setResizeMode(QListWidget.Adjust)
        self.d_list.setMovement(QListWidget.Static)
        self.d_list.setWordWrap(True)
        self.d_list.currentItemChanged.connect(lambda *_: self._load_design_props())
        self.d_list.itemDoubleClicked.connect(lambda *_: self.open_design())
        split.addWidget(self.d_list)

        props = QWidget()
        pv = QVBoxLayout(props)
        pv.setContentsMargins(12, 0, 0, 0)
        self.d_empty = _label("Aún no hay diseños en este proyecto. Crea uno en Vector o añade archivos que ya "
                              "tengas.", "tatEmpty")
        pv.addWidget(self.d_empty)
        self.d_form = QWidget()
        f = QFormLayout(self.d_form)
        f.setContentsMargins(0, 0, 0, 0)
        self.d_name = QLineEdit()
        self.d_name.editingFinished.connect(lambda: self._set_design(name=self.d_name.text().strip()))
        self.d_style = QComboBox()
        self.d_style.activated.connect(lambda _: self._set_design(style=self.d_style.currentData()))
        self.d_zone = QComboBox()
        for k, name in TM.ZONES.items():
            self.d_zone.addItem(name, k)
        self.d_zone.activated.connect(lambda _: self._set_design(zone=self.d_zone.currentData()))
        self.d_w = QDoubleSpinBox(decimals=1, minimum=0, maximum=TM.MAX_SIZE_MM, suffix=" mm")
        self.d_h = QDoubleSpinBox(decimals=1, minimum=0, maximum=TM.MAX_SIZE_MM, suffix=" mm")
        self.d_w.setSpecialValueText("—")
        self.d_h.setSpecialValueText("—")
        for sp in (self.d_w, self.d_h):
            sp.editingFinished.connect(self._set_size)
        size = QWidget()
        sh = QHBoxLayout(size)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.addWidget(self.d_w)
        sh.addWidget(QLabel("×"))
        sh.addWidget(self.d_h)
        self.d_status = QComboBox()
        for k, name in TM.STATUSES.items():
            self.d_status.addItem(name, k)
        self.d_status.activated.connect(lambda _: self._set_design(status=self.d_status.currentData()))
        self.d_notes = QPlainTextEdit()
        self.d_notes.setMaximumHeight(110)
        self.d_notes.textChanged.connect(self._set_design_notes)
        self.d_file = _label("", "meta")
        f.addRow("Nombre", self.d_name)
        f.addRow("Estilo", self.d_style)
        f.addRow("Zona", self.d_zone)
        f.addRow("Tamaño real", size)
        f.addRow("Estado", self.d_status)
        f.addRow("Notas", self.d_notes)
        f.addRow("Archivo", self.d_file)
        pv.addWidget(self.d_form)
        self.d_link = _label("", "tatWarn")
        pv.addWidget(self.d_link)
        lrow = QHBoxLayout()
        self.b_accept = _btn("Aceptar el cambio", "ghost", "check")
        self.b_accept.clicked.connect(self._accept_change)
        self.b_relink = _btn("Buscar el archivo…", "ghost", "search")
        self.b_relink.clicked.connect(self._relink)
        lrow.addWidget(self.b_accept)
        lrow.addWidget(self.b_relink)
        lrow.addStretch(1)
        pv.addLayout(lrow)
        arow = QHBoxLayout()
        self.b_open = _btn("Abrir en su editor", "primary", "open")
        self.b_open.clicked.connect(self.open_design)
        self.b_remove = _btn("Quitar del proyecto", "ghost", "x", "El archivo no se borra: solo deja de estar "
                                                                   "en este proyecto")
        self.b_remove.clicked.connect(self.remove_design)
        arow.addWidget(self.b_open)
        arow.addWidget(self.b_remove)
        arow.addStretch(1)
        pv.addLayout(arow)
        pv.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(props)
        scroll.setMinimumWidth(320)
        split.addWidget(scroll)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        v.addWidget(split, 1)
        return page

    def _styles_page(self) -> QWidget:
        page = QWidget()
        g = QHBoxLayout(page)
        g.setContentsMargins(20, 16, 20, 16)
        g.setSpacing(20)
        lv = QVBoxLayout()
        lv.addWidget(_label("Estilos", "tatTitle"))
        lv.addWidget(_label("Perfiles de trabajo: fijan grosores, color y el punto de partida del stencil. No "
                            "cambian ningún diseño. Los predefinidos son valores de partida: ajústalos a tu "
                            "forma de trabajar.", "muted"))
        self.s_list = QListWidget()
        self.s_list.setObjectName("list")
        self.s_list.currentItemChanged.connect(lambda *_: self._load_style())
        lv.addWidget(self.s_list, 1)
        g.addLayout(lv, 2)

        form = QWidget()
        f = QGridLayout(form)
        f.setColumnStretch(1, 1)
        self.s_name = QLineEdit()
        self.s_stroke = QDoubleSpinBox(decimals=2, minimum=0.05, maximum=20, singleStep=0.05, suffix=" mm")
        self.s_lo = QDoubleSpinBox(decimals=2, minimum=0.05, maximum=20, singleStep=0.05, suffix=" mm")
        self.s_hi = QDoubleSpinBox(decimals=2, minimum=0.05, maximum=20, singleStep=0.05, suffix=" mm")
        self.s_cap = QComboBox()
        for k, n in ST.CAPS.items():
            self.s_cap.addItem(n, k)
        self.s_mode = QComboBox()
        for k, n in ST.COLOR_MODES.items():
            self.s_mode.addItem(n, k)
        self.s_palette = QLineEdit()
        self.s_palette.setToolTip("Colores en hexadecimal separados por comas (#000000, #C8102E…)")
        self.s_profile = QComboBox()
        from ai_core.vectorize import profiles as VP
        for p in VP.PROFILES.values():
            self.s_profile.addItem(p.name, p.id)
        self.s_stencil = QComboBox()
        for k, n in ST.STENCIL_MODES.items():
            self.s_stencil.addItem(n, k)
        self.s_minline = QDoubleSpinBox(decimals=2, minimum=0.05, maximum=10, singleStep=0.05, suffix=" mm")
        self.s_mindetail = QDoubleSpinBox(decimals=1, minimum=0.1, maximum=50, singleStep=0.1, suffix=" mm")
        self.s_gray = QComboBox()
        for k, n in ST.GRAYS.items():
            self.s_gray.addItem(n, k)
        self.s_notes = QPlainTextEdit()
        self.s_notes.setMaximumHeight(90)
        rows = (("Nombre", self.s_name), ("Trazo", self.s_stroke), ("Trazo mínimo", self.s_lo),
                ("Trazo máximo", self.s_hi), ("Remate", self.s_cap), ("Color", self.s_mode),
                ("Paleta", self.s_palette), ("Vectorizar con", self.s_profile), ("Stencil", self.s_stencil),
                ("Línea mínima del stencil", self.s_minline), ("Detalle mínimo", self.s_mindetail),
                ("Grises en el stencil", self.s_gray), ("Notas", self.s_notes))
        for i, (t, w) in enumerate(rows):
            f.addWidget(QLabel(t), i, 0)
            f.addWidget(w, i, 1)
        self.s_kind = _label("", "meta")
        f.addWidget(self.s_kind, len(rows), 0, 1, 2)
        brow = QHBoxLayout()
        self.b_s_save = _btn("Guardar", "primary", "save", "Guarda el estilo como tuyo (un predefinido "
                                                          "modificado sustituye al de fábrica)")
        self.b_s_save.clicked.connect(self._save_style)
        self.b_s_dup = _btn("Duplicar", "ghost", "plus")
        self.b_s_dup.clicked.connect(self._dup_style)
        self.b_s_del = _btn("Eliminar", "ghost", "trash")
        self.b_s_del.clicked.connect(self._del_style)
        self.b_s_use = _btn("Usar en este proyecto", "ghost", "check")
        self.b_s_use.clicked.connect(lambda: self.s_list.currentItem() and
                                     self._set_project_style(self.s_list.currentItem().data(Qt.UserRole)))
        for b in (self.b_s_save, self.b_s_dup, self.b_s_del, self.b_s_use):
            brow.addWidget(b)
        brow.addStretch(1)
        f.addLayout(brow, len(rows) + 1, 0, 1, 2)
        f.setRowStretch(len(rows) + 2, 1)
        g.addWidget(form, 3)
        return page

    # ------------------------------------------------------------------ navegación
    def _go(self, row: int) -> None:
        if row < 0:
            return
        if self._designing:
            self.close_designer(go=False)
        self.pages.setCurrentIndex(row)
        if row == 0:
            self._fill_projects()

    def show_section(self, key: str) -> None:
        self.nav.setCurrentRow({"project": 0, "design": 1, "styles": 2}.get(key, 0))

    # ------------------------------------------------------------------ proyectos
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("tattoo/last", "")
        known = {p["id"] for p in TS.list_projects(self.cfg)}
        if last in known:
            self.open_project(last)
        else:
            self._fill_projects()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("tattoo/last", doc["id"])
        self._refresh_all()

    def new_project(self) -> None:
        self.save_now()
        name, ok = QInputDialog.getText(self, "Nuevo proyecto", "Nombre del proyecto:", text="Proyecto sin título")
        if not ok:
            return
        doc = TM.new_project(name.strip() or "Proyecto sin título", self.p_style.currentData() or ST.DEFAULT)
        TS.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("design")

    def open_project(self, pid: str) -> None:
        if not pid:
            return
        self.save_now()
        try:
            doc = TS.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", f"No se pudo abrir el proyecto:\n{e}")
            return
        rec = TS.recovery(self.cfg, pid)
        if rec is not None:
            r = QMessageBox.question(self, "TATTOO STUDIO", "Este proyecto tiene cambios que no se llegaron a "
                                     "guardar (PhootFlow se cerró antes). ¿Recuperarlos?")
            if r == QMessageBox.Yes:
                doc = rec
            TS.discard_recovery(self.cfg, pid)
        self._set_doc(doc)
        if rec is not None and doc is rec:
            self._changed("Recuperar cambios")

    def open_path(self, path: str) -> bool:
        """Abrir un .pftattoo (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc = TS.read(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", f"No se pudo abrir el archivo:\n{e}")
            return False
        if os.path.normcase(os.path.abspath(path)) != os.path.normcase(TS.path_of(self.cfg, doc["id"])):
            if os.path.exists(TS.path_of(self.cfg, doc["id"])):
                doc["id"] = TM.new_id("tp")
            TS.save(self.cfg, doc)
        self.open_project(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir proyecto", "", f"Proyectos de tatuaje (*{TM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_project(self) -> None:
        if not self.doc:
            return
        self.save_now()
        self._set_doc(TS.duplicate(self.cfg, self.doc))

    def delete_project(self) -> None:
        if not self.doc:
            return
        r = QMessageBox.question(self, "TATTOO STUDIO", f"¿Mover «{self.doc['name']}» a la papelera de TATTOO "
                                 "STUDIO? Se puede recuperar desde el menú de proyectos. Los archivos enlazados "
                                 "desde fuera del proyecto no se tocan.")
        if r != QMessageBox.Yes:
            return
        self.save_timer.stop()
        TS.save(self.cfg, self.doc, version=False)
        TS.delete(self.cfg, self.doc["id"])
        self.qs.remove("tattoo/last")
        self._set_doc(None)
        self.show_section("project")

    def restore_deleted(self) -> None:
        items = TS.deleted_projects(self.cfg)
        if not items:
            QMessageBox.information(self, "TATTOO STUDIO", "La papelera de TATTOO STUDIO está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar proyecto", "Proyecto eliminado:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            TS.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", str(e))
            return
        self.open_project(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            TS.snapshot(self.cfg, self.doc, label.strip())
            self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = TS.versions(self.cfg, self.doc["id"])
        if not vs:
            QMessageBox.information(self, "TATTOO STUDIO", "Este proyecto todavía no tiene versiones guardadas.")
            return
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) + (f"  ·  {x['label']}" if x["label"]
                                                                                 else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        self.save_now()
        TS.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        doc = TS.restore_version(vs[names.index(choice)]["path"])
        doc["id"] = self.doc["id"]
        self.doc.clear()
        self.doc.update(doc)
        self._changed("Volver a una versión")
        self._refresh_all()

    # ------------------------------------------------------------------ cambios, deshacer, guardar
    def _changed(self, label: str, key: str | None = None) -> None:
        if self.doc is None or self.hist is None:
            return
        if self.hist.commit(self.doc, label, key):
            self.saved_lbl.setText("Cambios sin guardar…")
            self.save_timer.start()
        self._refresh_actions()

    def undo(self) -> None:
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        self.doc.clear()
        self.doc.update(TM.normalize(doc))
        self.save_timer.start()
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        try:
            TS.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            TS.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {e}")

    def shutdown(self) -> None:
        if self.designer.view is not None:
            self.close_designer(go=False)
        self.save_now()

    # ------------------------------------------------------------------ proyecto
    def _rename(self) -> None:
        if self.doc and self.name.text().strip() and self.name.text().strip() != self.doc["name"]:
            self.doc["name"] = self.name.text().strip()[:120]
            self._changed("Renombrar")
            self._refresh_project()

    def _set_client(self, key: str, value: str) -> None:
        if self._loading or not self.doc or self.doc["client"][key] == value:
            return
        self.doc["client"][key] = value
        self._changed("Datos del proyecto", key="client-" + key)

    def _set_project_style(self, sid: str | None) -> None:
        if not self.doc or not sid or self.doc["style"] == sid:
            return
        self.doc["style"] = sid
        self._changed("Estilo del proyecto")
        self._refresh_project()

    # ------------------------------------------------------------------ diseños
    def _cur_design(self) -> dict | None:
        it = self.d_list.currentItem()
        return TM.design(self.doc, it.data(Qt.UserRole)) if (it and self.doc) else None

    def new_design(self) -> None:
        if not self.doc:
            return
        dlg = NewDesignDialog(self, ST.get(self.cfg, self.doc["style"]))
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            d = TM.new_vector_design(self.doc, TS.designs_dir(self.cfg, self.doc["id"]), dlg.name.text(),
                                     dlg.w.value(), dlg.h.value(), self.doc["style"],
                                     palette=ST.get(self.cfg, self.doc["style"])["tools"]["palette"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", str(e))
            return
        self._changed("Nuevo diseño")
        self._refresh_designs(select=d["id"])
        self.open_design()

    def add_files(self) -> None:
        if not self.doc:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Añadir diseños", "", "Diseños (*.pfvector *.svg *.png *.jpg *.jpeg *.tif *.tiff *.webp *.json);;"
                                        "Todos los archivos (*)")
        bad, last = [], None
        for p in paths:
            try:
                if p.lower().endswith(".svg"):
                    from ai_core.vectorize.sanitize import sanitize
                    with open(p, "rb") as f:
                        sanitize(f.read())   # un SVG roto o peligroso no entra
                last = TM.add_design(self.doc, p, module="file", style=self.doc["style"])
            except Exception as e:  # noqa: BLE001
                bad.append(f"{os.path.basename(p)}: {e}")
        if last is not None:
            self._changed("Añadir diseños")
            self._refresh_designs(select=last["id"])
        if bad:
            QMessageBox.warning(self, "TATTOO STUDIO", "No se añadieron:\n" + "\n".join(bad))

    def open_design(self) -> None:
        d = self._cur_design()
        if d is None:
            return
        rec = TM.design_asset(self.doc, d)
        if not os.path.isfile(rec["path"]):
            QMessageBox.warning(self, "TATTOO STUDIO", "No se encuentra el archivo. Usa «Buscar el archivo…».")
            return
        env = OPEN_ENV.get(rec["kind"])
        if env == "vector" and self.open_designer(d, rec["path"]):
            return
        if env is None or self.open_in is None:
            QMessageBox.information(self, "TATTOO STUDIO", rec["path"])
            return
        self.save_now()
        self.open_in(env, rec["path"])

    # ------------------------------------------------------------------ Designer (la VectorView del Shell)
    def open_designer(self, d: dict, path: str) -> bool:
        borrow = getattr(self.host, "borrow_view", None)
        view = borrow("vector", self) if borrow else None
        if view is None:
            return False   # sin Shell (pruebas) o sin Vector: se abre en el entorno, como antes
        self.save_now()
        if not view.open_path(path):
            self.host.return_views()
            return False
        self.designer.attach(view, d, ST.get(self.cfg, d["style"]), self.doc["name"])
        self._designing = d["id"]
        self.pages.setCurrentWidget(self.designer)
        self.nav.blockSignals(True)
        self.nav.clearSelection()
        self.nav.setCurrentRow(-1)
        self.nav.blockSignals(False)
        return True

    def release_view(self, env: str, view) -> None:
        """El Shell recoge la vista prestada (al cambiar de entorno o desde «Volver al proyecto»)."""
        if self.designer.view is view:
            view.save_now()
            self.designer.detach()
            self._after_design()

    def close_designer(self, go: bool = True) -> None:
        if self.designer.view is not None and hasattr(self.host, "return_views"):
            self.host.return_views()
        elif self.designer.view is not None:
            self.designer.view.save_now()
            self.designer.detach()
            self._after_design()
        if go:
            self.show_section("design")

    def _after_design(self) -> None:
        did, self._designing = self._designing, None
        if did and self.doc and TM.design(self.doc, did):
            TM.accept_change(self.doc, did)   # lo cambiado aquí no es un «archivo cambiado fuera»
            self._changed("Editar diseño", key=f"edit-{did}")
            self._refresh_designs(select=did)

    def remove_design(self) -> None:
        d = self._cur_design()
        if d and TM.remove_design(self.doc, d["id"]):
            self._changed("Quitar diseño")
            self._refresh_designs()

    def _set_design(self, **fields) -> None:
        d = self._cur_design()
        if self._loading or d is None or all(d.get(k) == v for k, v in fields.items()):
            return
        TM.set_design(self.doc, d["id"], **fields)
        self._changed("Cambiar diseño", key=f"design-{d['id']}-{','.join(fields)}")
        it = self.d_list.currentItem()
        if it and "name" in fields:
            it.setText(d["name"])
        self._refresh_project()

    def _set_size(self) -> None:
        w, h = self.d_w.value(), self.d_h.value()
        self._set_design(size_mm=[w, h] if w and h else None)

    def _set_design_notes(self) -> None:
        self._set_design(notes=self.d_notes.toPlainText())

    def _accept_change(self) -> None:
        d = self._cur_design()
        if d:
            TM.accept_change(self.doc, d["id"])
            self._changed("Aceptar cambio del archivo")
            self._refresh_designs(select=d["id"])

    def _relink(self) -> None:
        d = self._cur_design()
        if not d:
            return
        p, _ = QFileDialog.getOpenFileName(self, "Buscar el archivo", "", "Todos los archivos (*)")
        if p:
            try:
                TM.relink(self.doc, d["id"], p)
            except ValueError as e:
                QMessageBox.warning(self, "TATTOO STUDIO", str(e))
                return
            self._changed("Volver a enlazar")
            self._refresh_designs(select=d["id"])

    # ------------------------------------------------------------------ estilos
    def _fill_styles(self, select: str | None = None) -> None:
        styles = ST.all_styles(self.cfg)
        cur = select or (self.s_list.currentItem().data(Qt.UserRole) if self.s_list.currentItem() else None)
        self.s_list.blockSignals(True)
        self.s_list.clear()
        for s in styles:
            tag = "predefinido, modificado" if s["builtin"] and s["custom"] else \
                ("predefinido" if s["builtin"] else "propio")
            it = QListWidgetItem(f"{s['name']}   ·   {tag}")
            it.setData(Qt.UserRole, s["id"])
            self.s_list.addItem(it)
            if s["id"] == cur:
                self.s_list.setCurrentItem(it)
        if self.s_list.currentItem() is None and self.s_list.count():
            self.s_list.setCurrentRow(0)
        self.s_list.blockSignals(False)
        for combo in (self.p_style, self.d_style):
            keep = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for s in styles:
                combo.addItem(s["name"], s["id"])
            i = combo.findData(keep)
            combo.setCurrentIndex(max(0, i))
            combo.blockSignals(False)
        self._load_style()

    def _load_style(self) -> None:
        it = self.s_list.currentItem()
        if not it:
            return
        s = ST.get(self.cfg, it.data(Qt.UserRole))
        t, sc = s["tools"], s["stencil"]
        self.s_name.setText(s["name"])
        self.s_lo.setValue(t["stroke_range_mm"][0])
        self.s_hi.setValue(t["stroke_range_mm"][1])
        self.s_stroke.setValue(t["stroke_mm"])
        for combo, val in ((self.s_cap, t["cap"]), (self.s_mode, t["color_mode"]),
                           (self.s_profile, s["vectorize_profile"]), (self.s_stencil, s["stencil_mode"]),
                           (self.s_gray, sc["gray"])):
            combo.setCurrentIndex(max(0, combo.findData(val)))
        self.s_palette.setText(", ".join(t["palette"]))
        self.s_minline.setValue(sc["min_line_mm"])
        self.s_mindetail.setValue(sc["min_detail_mm"])
        self.s_notes.setPlainText(s["notes"])
        self.s_kind.setText("Predefinido modificado por ti: «Eliminar» vuelve al de fábrica." if s["builtin"] and
                            s["custom"] else "Predefinido: al guardar se crea tu versión." if s["builtin"]
                            else "Estilo propio.")
        self.b_s_del.setEnabled(s["custom"])
        self.b_s_del.setText("Volver al de fábrica" if s["builtin"] else "Eliminar")

    def _style_from_form(self, sid: str) -> dict:
        return {"id": sid, "name": self.s_name.text(),
                "tools": {"stroke_mm": self.s_stroke.value(),
                          "stroke_range_mm": [self.s_lo.value(), self.s_hi.value()],
                          "cap": self.s_cap.currentData(), "color_mode": self.s_mode.currentData(),
                          "palette": [c.strip() for c in self.s_palette.text().split(",") if c.strip()]},
                "vectorize_profile": self.s_profile.currentData(), "stencil_mode": self.s_stencil.currentData(),
                "stencil": {"min_line_mm": self.s_minline.value(), "min_detail_mm": self.s_mindetail.value(),
                            "gray": self.s_gray.currentData()},
                "notes": self.s_notes.toPlainText(),
                "references": ST.get(self.cfg, sid)["references"]}

    def _save_style(self) -> None:
        it = self.s_list.currentItem()
        if it:
            s = ST.save_style(self.cfg, self._style_from_form(it.data(Qt.UserRole)))
            self._fill_styles(select=s["id"])

    def _dup_style(self) -> None:
        it = self.s_list.currentItem()
        if not it:
            return
        name, ok = QInputDialog.getText(self, "Duplicar estilo", "Nombre del estilo nuevo:",
                                        text=self.s_name.text() + " (mío)")
        if ok and name.strip():
            s = ST.duplicate(self.cfg, it.data(Qt.UserRole), name.strip())
            self._fill_styles(select=s["id"])

    def _del_style(self) -> None:
        it = self.s_list.currentItem()
        if not it:
            return
        sid = it.data(Qt.UserRole)
        builtin = sid in ST.BUILTIN_IDS
        q = "¿Volver a los valores de fábrica de este estilo?" if builtin else "¿Eliminar este estilo propio?"
        if QMessageBox.question(self, "TATTOO STUDIO", q) == QMessageBox.Yes:
            ST.delete_style(self.cfg, sid)
            self._fill_styles(select=sid if builtin else None)

    # ------------------------------------------------------------------ refrescos
    def _refresh_all(self) -> None:
        has = self.doc is not None
        self.name.setEnabled(has)
        self.name.setText(self.doc["name"] if has else "TATTOO STUDIO")
        if not has:
            self.saved_lbl.setText("")
        for i in (1,):
            self.nav.item(i).setFlags(self.nav.item(i).flags() | Qt.ItemIsEnabled if has
                                      else self.nav.item(i).flags() & ~Qt.ItemIsEnabled)
        if not has and self.nav.currentRow() == 1:
            self.nav.setCurrentRow(0)
        self._refresh_project()
        self._refresh_designs()
        self._fill_projects()
        self._refresh_actions()

    def _refresh_actions(self) -> None:
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        if self.hist:
            self.b_undo.setToolTip("Deshacer " + self.hist.next_undo().lower() + " (Ctrl+Z)")
            self.b_redo.setToolTip("Rehacer " + self.hist.next_redo().lower() + " (Ctrl+Y)")

    def _refresh_project(self) -> None:
        has = self.doc is not None
        self.p_form.setVisible(has)
        self.p_empty.setVisible(not has)
        while self.steps_row.count():
            w = self.steps_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not has:
            self.p_title.setText("TATTOO STUDIO")
            self.p_summary.setText("")
            return
        self._loading = True
        self.p_title.setText(self.doc["name"])
        for i, step in enumerate(TM.pipeline(self.doc)):
            if i:
                self.steps_row.addWidget(_label("›", "stepLine"))
            b = QPushButton(("✓ " if step["state"] == "done" else "") + step["label"])
            b.setObjectName({"done": "stepDone", "next": "stepNext"}.get(step["state"], "step"))
            b.setEnabled(step["state"] != "unavailable")
            b.setToolTip(step["detail"] if step["state"] != "unavailable"
                         else "Todavía no está en esta versión de TATTOO STUDIO")
            if step["key"] == "design":
                b.clicked.connect(lambda: self.show_section("design"))
            self.steps_row.addWidget(b)
        self.steps_row.addStretch(1)
        s = TM.summary(self.doc)
        parts = [f"{s['designs']} diseño(s)"] + [f"{n} {TM.STATUSES[k].lower()}" for k, n in s["by_status"].items()
                                                if n]
        if s["broken_links"]:
            parts.append(f"⚠ {s['broken_links']} con el archivo cambiado o perdido")
        self.p_summary.setText("  ·  ".join(parts))
        if not self.alias.hasFocus():
            self.alias.setText(self.doc["client"]["alias"])
        if self.p_notes.toPlainText() != self.doc["client"]["notes"]:
            self.p_notes.setPlainText(self.doc["client"]["notes"])
        self.p_style.setCurrentIndex(max(0, self.p_style.findData(self.doc["style"])))
        self._loading = False

    def _fill_projects(self) -> None:
        self.proj_list.clear()
        for p in TS.list_projects(self.cfg):
            when = time.strftime("%d/%m/%Y", time.localtime(p["modified"]))
            extra = f" · {p['alias']}" if p["alias"] else ""
            it = QListWidgetItem(f"{p['name']}{extra}\n{p['designs']} diseño(s) · {when}")
            it.setData(Qt.UserRole, p["id"])
            if self.doc and p["id"] == self.doc["id"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.proj_list.addItem(it)

    def _refresh_designs(self, select: str | None = None) -> None:
        cur = select or (self.d_list.currentItem().data(Qt.UserRole) if self.d_list.currentItem() else None)
        self.d_list.blockSignals(True)
        self.d_list.clear()
        links = TM.links(self.doc) if self.doc else {}
        for d in (self.doc["designs"] if self.doc else []):
            rec = TM.design_asset(self.doc, d)
            thumb = TT.thumbnail(self.cfg, rec)
            icon = QIcon(QPixmap(thumb)) if thumb else I.icon({"vector": "vector", "design": "graphics"}
                                                               .get(rec["kind"], "image"), 64)
            text = d["name"] + ("  ⚠" if links.get(d["id"]) != "ok" else "")
            it = QListWidgetItem(icon, text)
            it.setData(Qt.UserRole, d["id"])
            it.setToolTip(f"{TM.STATUSES[d['status']]} · {rec['path']}")
            self.d_list.addItem(it)
            if d["id"] == cur:
                self.d_list.setCurrentItem(it)
        if self.d_list.currentItem() is None and self.d_list.count():
            self.d_list.setCurrentRow(0)
        self.d_list.blockSignals(False)
        for b in (self.b_new_design, self.b_add):
            b.setEnabled(self.doc is not None)
        self._load_design_props()
        self._refresh_project()

    def _load_design_props(self) -> None:
        d = self._cur_design()
        self.d_form.setVisible(d is not None)
        self.d_empty.setVisible(d is None)
        for b in (self.b_open, self.b_remove):
            b.setVisible(d is not None)
        if d is None:
            self.d_link.setText("")
            self.b_accept.hide()
            self.b_relink.hide()
            return
        self._loading = True
        rec = TM.design_asset(self.doc, d)
        self.d_name.setText(d["name"])
        self.d_style.setCurrentIndex(max(0, self.d_style.findData(d["style"])))
        self.d_zone.setCurrentIndex(max(0, self.d_zone.findData(d["zone"])))
        w, h = d["size_mm"] or (0, 0)
        self.d_w.setValue(w)
        self.d_h.setValue(h)
        self.d_status.setCurrentIndex(max(0, self.d_status.findData(d["status"])))
        if self.d_notes.toPlainText() != d["notes"]:
            self.d_notes.setPlainText(d["notes"])
        env = OPEN_ENV.get(rec["kind"])
        self.d_file.setText(rec["path"])
        self.b_open.setText(f"Abrir en {OPEN_NAME.get(env, 'su editor')}")
        st = TM.links(self.doc)[d["id"]]
        self.d_link.setText(LINK_TEXT[st])
        self.b_accept.setVisible(st == "modified")
        self.b_relink.setVisible(st != "ok")
        self._loading = False
