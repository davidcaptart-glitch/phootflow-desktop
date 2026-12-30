"""TATTOO STUDIO: la ventana del espacio (Qt). Lógica en tattoo/model, store y styles.

Secciones de esta versión (las que existen de verdad; el resto de pasos del flujo se ven, pero no se pulsan):
- Panel: los pasos del flujo con su estado real, alias del cliente, notas, estilo y la lista de proyectos.
- Diseños: los diseños del proyecto (por referencia), su estilo, zona, tamaño en mm y estado; se crean en Vector y
  se abren en su editor de siempre (Vector, Graphics o Edits) con el `open_in` del Shell.
- Probar en 3D: el tatuaje sobre un cuerpo, un escaneo o un objeto, y la hoja del stencil (`tattoo.try3d`).
- Estilos: los 14 predefinidos y los propios; editar y guardar crea un estilo propio.

Se monta con el kit común de los workspaces (`workspaces.view_kit`, docs/estilo_comun.md §2): sin QSS propio; las
secciones planificadas del catálogo salen bloqueadas, con «Próximamente».
"""
from __future__ import annotations

import json
import os
import time

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QToolButton,
                               QVBoxLayout, QWidget)

from save_timer import SaveTimer
import flow_history as FH
import icons as I
import tattoo.designer as TD
import tattoo.clients as CL
import tattoo.model as TM
import tattoo.store as TS
import tattoo.styles as ST
import tattoo.thumbs as TT
import tattoo.wall as TW
import ui as UI
import workspaces.project_store as PST
import workspaces.view_kit as VK
from textos import claro, coma

APP = "PhootFlow"
OPEN_ENV = {"vector": "vector", "design": "graphics", "image": "edits", "photo": "edits"}
OPEN_NAME = {"vector": "Vector", "graphics": "Graphics", "edits": "Edits"}
LINK_TEXT = {"ok": "", "modified": "El archivo ha cambiado desde que se añadió.",
             "missing": "No se encuentra el archivo (se movió o se borró)."}



def _btn(text: str, kind: str = "ghost", icon: str | None = None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        b.setIcon(I.icon(icon, 16))
    if tip:
        b.setToolTip(tip)
    return b


def _why(e: Exception) -> str:
    """El motivo en palabras: el de un JSON roto es una frase técnica en inglés."""
    if isinstance(e, OSError):
        return f"Windows no deja leerlo: {e.strerror or e}"
    if isinstance(e, (json.JSONDecodeError, UnicodeDecodeError)):
        return "El archivo está dañado."
    return str(e)


def _apart(names: list[str]) -> list[str]:
    """Dos iguales en una lista no se distinguen y siempre se cogía la primera."""
    out: list[str] = []
    for n in names:
        k, x = 2, n
        while x in out:
            x, k = f"{n}  ({k})", k + 1
        out.append(x)
    return out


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
        line = f"{style['tools']['stroke_mm']:g}".replace(".", ",")
        f.addRow(_label(f"Se crea en Vector con una mesa de trabajo de ese tamaño real. Estilo: {style['name']} "
                        f"(trazo de {line} mm).", "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

NAV_THIN = 52                                # px de la barra cuando se queda en iconos


class TattooView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.open_in = getattr(host, "open_from_flow", None)
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self._thumbs: list = []
        self.save_timer = SaveTimer(self, 1200, self.save_now)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("tattoo")
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.frame.add_page("panel", "Panel", "info", self._project_page())
        self.frame.add_page("designs", "Diseños", "pen", self._designs_page())
        import tattoo.try3d as T3
        self.try3d = T3.Try3DPage(self)
        self.frame.add_page("body_mapping", "Probar en 3D", "part3d", self.try3d)
        from tattoo.client_ui import ClientPage
        self.client = ClientPage(self)
        self.frame.add_page("client", "Cliente", "lock", self.client)
        self.frame.add_page("styles", "Estilos", "palette", self._styles_page())
        self.frame.add_planned()
        self.designer = TD.DesignerPage()
        self.designer.back.connect(self.close_designer)
        self.frame.add_hidden("designer", self.designer)   # se entra al abrir un diseño vectorial
        self._thin_nav()
        self._designing: str | None = None
        self.frame.pageChanged.connect(self._go)
        self._undo_keys = []
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            q = QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
            self._undo_keys.append(q)
        self.frame.go("panel")
        self._fill_styles()
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: proyectos, nombre editable, estado de guardado, deshacer y rehacer."""
        fr = self.frame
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
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(260)
        self.name.setToolTip("Nombre del proyecto")
        self.name.setPlaceholderText("Sin proyecto abierto")
        self.name.editingFinished.connect(self._rename)
        fr.header_left(self.name)
        self.saved_lbl = _label("", "faint")
        self.saved_lbl.setWordWrap(False)
        fr.header_left(self.saved_lbl)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Y)")
        self.b_redo.clicked.connect(self.redo)
        fr.header_right(self.b_undo)
        fr.header_right(self.b_redo)

    @staticmethod
    def _field(text: str, w: QWidget) -> QVBoxLayout:
        """El nombre del dato encima y su campo debajo, a todo el ancho."""
        v = QVBoxLayout()
        v.setSpacing(4)
        lab = _label(text, "muted")
        lab.setBuddy(w)
        v.addWidget(lab)
        v.addWidget(w)
        return v

    @staticmethod
    def _column(*parts, width: int = 330) -> QScrollArea:
        """La columna de la derecha: si no cabe de alto se desplaza ella, y los dibujos siguen enteros."""
        s = QScrollArea()
        s.setWidgetResizable(True)
        s.setFrameShape(QFrame.NoFrame)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        s.setMinimumWidth(width)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        for x, k in parts:
            v.addWidget(x, k)
        s.setWidget(w)
        s.setMinimumWidth(max(width, w.minimumSizeHint().width() + 18))
        return s

    def _beside(self, page: VK.Page, *parts) -> None:
        """Dos partes lado a lado que llegan hasta abajo."""
        h = QHBoxLayout()
        h.setSpacing(16)
        for x, k in parts:
            h.addWidget(x, k)
        page.add(h, 1)
        page.fill()
        page.lay.setContentsMargins(28, 18, 28, 18)

    def _project_page(self) -> QWidget:
        page = VK.Page("Tattoo Studio", "Un proyecto reúne los diseños de un tatuaje o de un cliente.")
        self.p_page = page
        self.p_title = page.h1
        b_new = page.primary("  Nuevo proyecto", "plus")
        b_new.clicked.connect(self.new_project)
        steps = QWidget()
        sv = QVBoxLayout(steps)
        sv.setContentsMargins(0, 0, 0, 0)
        self.steps_row = QHBoxLayout()
        self.steps_row.setSpacing(6)
        sv.addLayout(self.steps_row)
        self.p_steps = steps
        page.add(steps)
        self.p_wall = TW.Wall(VK.space_color(VK._ws("tattoo")))
        self.p_wall.setToolTip("Clic: verlo en Diseños")
        self.p_wall.itemClicked.connect(lambda it: self._from_panel(it.data(Qt.UserRole)))
        self.p_wall.itemActivated.connect(lambda it: self._from_panel(it.data(Qt.UserRole)))
        self.p_blank = VK.Card()
        self.p_empty = VK.note("", "empty")
        blank = self.p_blank.add(VK.Blank("tattoo", "", "", "", lambda: self.new_design() if self.doc else self.new_project()), 1)
        self.p_blank_t, self.p_empty, self.b_blank = blank.title, blank.text, blank.button
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.p_wall, 1)
        lv.addWidget(self.p_blank, 1)

        main, side = VK.Card("Para quién es"), VK.Card("Tus proyectos")
        self.p_form = main
        self.alias = QLineEdit()
        self.alias.setPlaceholderText("Un alias basta, sin datos personales")
        self.alias.editingFinished.connect(lambda: self._set_client("alias", self.alias.text().strip()))
        self.p_notes = QPlainTextEdit()
        self.p_notes.setPlaceholderText("Idea, zona, referencias que trajo, fechas de sesión…")
        self.p_notes.setFixedHeight(96)
        self.p_notes.textChanged.connect(lambda: self._set_client("notes", self.p_notes.toPlainText()))
        self.p_style = QComboBox()
        self.p_style.activated.connect(lambda _: self._set_project_style(self.p_style.currentData()))
        for t, w in (("Cliente", self.alias), ("Estilo del proyecto", self.p_style), ("Notas", self.p_notes)):
            main.add(self._field(t, w))
        self.p_summary = _label("", "muted")
        main.add(self.p_summary)
        self.proj_list = QListWidget()
        self.proj_list.setObjectName("list")
        self.proj_list.setMinimumHeight(130)
        self.proj_list.setSpacing(2)
        self.proj_list.itemDoubleClicked.connect(lambda it: self.open_project(it.data(Qt.UserRole)))
        side.add(self.proj_list, 1)
        b_open = _btn("Abrir", "ghost", "open")
        b_open.clicked.connect(lambda: self.proj_list.currentItem() and
                               self.open_project(self.proj_list.currentItem().data(Qt.UserRole)))
        side.lay.addWidget(b_open, 0, Qt.AlignLeft)
        self._beside(page, (left, 5), (self._column((main, 0), (side, 1)), 2))
        return page

    def _from_panel(self, did: str) -> None:
        """Del dibujo del Panel a su ficha."""
        self.show_section("design")
        self._refresh_designs(select=did)

    def _designs_page(self) -> QWidget:
        page = VK.Page("Diseños", "A la derecha, la ficha del que elijas. El archivo sigue donde está y se edita en su módulo.")
        self.b_add = page.ghost("  Añadir archivos…", "image",
                                "Vectores (.pfvector, .svg), diseños de Graphics o imágenes. Se enlazan: no se copian")
        self.b_add.clicked.connect(self.add_files)
        self.b_new_design = page.primary("  Nuevo diseño en Vector…", "plus",
                                         "Documento de Vector con una mesa de trabajo del tamaño real del tatuaje")
        self.b_new_design.clicked.connect(self.new_design)
        self.d_list = TW.Wall(VK.space_color(VK._ws("tattoo")))
        self.d_list.currentItemChanged.connect(lambda *_: self._load_design_props())
        self.d_list.itemDoubleClicked.connect(lambda *_: self.open_design())

        c_props = VK.Card()
        self.d_empty = VK.note("Aún no hay diseños en este proyecto. Crea uno en Vector o añade archivos que ya "
                               "tengas.", "empty")
        c_props.add(self.d_empty)
        self.b_try = _btn("  Probar en 3D", "ghost", "part3d", "Verlo a su tamaño real sobre un cuerpo, un escaneo o un objeto")
        self.b_try.clicked.connect(self.try_in_3d)
        self.b_open = _btn("Abrir en su editor", "ghost", "open")
        self.b_open.clicked.connect(self.open_design)
        self.d_form = QWidget()
        f = QGridLayout(self.d_form)
        f.setContentsMargins(0, 0, 0, 0)
        f.setHorizontalSpacing(12)
        f.setVerticalSpacing(12)
        f.setColumnStretch(0, 1)
        f.setColumnStretch(1, 1)
        self.d_name = QLineEdit()
        self.d_name.setObjectName("wsTitle")
        self.d_name.setToolTip("El nombre del diseño: haz clic para cambiarlo")
        self.d_name.setAccessibleName("Nombre del diseño")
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
        self.d_status = QComboBox()
        for k, name in TM.STATUSES.items():
            self.d_status.addItem(name, k)
        self.d_status.activated.connect(lambda _: self._set_design(status=self.d_status.currentData()))
        for cb in (self.d_style, self.d_zone, self.d_status):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
        self.d_notes = QPlainTextEdit()
        self.d_notes.setPlaceholderText("Lo que haya que recordar de este dibujo")
        self.d_notes.setFixedHeight(84)
        self.d_notes.textChanged.connect(self._set_design_notes)
        self.d_file = _label("", "meta")
        self.d_size = _label("", "warn")
        self.b_size = _btn("Usar la medida del dibujo", "ghost")
        self.b_size.clicked.connect(self._drawing_size)
        f.addWidget(self.d_name, 0, 0, 1, 2)
        f.addWidget(self.b_try, 1, 0)
        f.addWidget(self.b_open, 1, 1)
        f.addLayout(self._field("Ancho real", self.d_w), 2, 0)
        f.addLayout(self._field("Alto real", self.d_h), 2, 1)
        f.addWidget(self.d_size, 3, 0, 1, 2)
        f.addWidget(self.b_size, 4, 0, 1, 2)
        f.addLayout(self._field("Zona", self.d_zone), 5, 0)
        f.addLayout(self._field("Estado", self.d_status), 5, 1)
        f.addLayout(self._field("Estilo", self.d_style), 6, 0, 1, 2)
        f.addLayout(self._field("Notas", self.d_notes), 7, 0, 1, 2)
        f.addLayout(self._field("Archivo", self.d_file), 8, 0, 1, 2)
        c_props.add(self.d_form)
        self.d_link = VK.note("", "warn")
        c_props.add(self.d_link)
        lrow = QHBoxLayout()
        self.b_accept = _btn("Aceptar el cambio", "ghost", "check")
        self.b_accept.clicked.connect(self._accept_change)
        self.b_relink = _btn("Buscar el archivo…", "ghost", "search")
        self.b_relink.clicked.connect(self._relink)
        lrow.addWidget(self.b_accept)
        lrow.addWidget(self.b_relink)
        lrow.addStretch(1)
        c_props.add(lrow)
        c_props.lay.addStretch(1)
        self.b_remove = _btn("Quitar del proyecto", "ghost", "x", "El archivo no se borra: solo deja de estar "
                                                                   "en este proyecto")
        self.b_remove.clicked.connect(self.remove_design)
        c_props.lay.addWidget(self.b_remove, 0, Qt.AlignLeft)
        self._beside(page, (self.d_list, 5), (self._column((c_props, 1)), 2))
        return page

    def _styles_page(self) -> QWidget:
        page = VK.Page("Estilos", "Perfiles de trabajo: fijan grosores, color y el punto de partida del stencil. No "
                                  "cambian ningún diseño. Los predefinidos son valores de partida: ajústalos a tu "
                                  "forma de trabajar.")
        c_list, c_form = page.row("Estilos", "Ajustes", stretches=(2, 3))
        self.s_list = QListWidget()
        self.s_list.setObjectName("list")
        self.s_list.setMinimumHeight(420)
        self.s_list.setMouseTracking(True)
        self.s_list.setItemDelegate(TW.StyleRow(self.s_list, VK.space_color(VK._ws("tattoo"))))
        self.s_list.currentItemChanged.connect(self._style_picked)
        c_list.add(self.s_list, 1)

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
        self.b_s_save = page.primary("Guardar", "save", "Guarda el estilo como tuyo (un predefinido "
                                                          "modificado sustituye al de fábrica)")
        self.b_s_save.clicked.connect(self._save_style)
        self.b_s_dup = _btn("Duplicar", "ghost", "plus")
        self.b_s_dup.clicked.connect(self._dup_style)
        self.b_s_del = _btn("Eliminar", "ghost", "trash")
        self.b_s_del.clicked.connect(self._del_style)
        self.b_s_use = _btn("Usar en este proyecto", "ghost", "check")
        self.b_s_use.clicked.connect(self._use_style)
        for b in (self.b_s_dup, self.b_s_del, self.b_s_use):
            brow.addWidget(b)
        brow.addStretch(1)
        f.addLayout(brow, len(rows) + 1, 0, 1, 2)
        f.setRowStretch(len(rows) + 2, 1)
        c_form.add(form, 1)
        return page

    # ------------------------------------------------------------------ navegación
    def _thin_nav(self) -> None:
        """Mientras se prueba en 3D la barra se queda en iconos, para dejar sitio; «»» la abre (lámina D-314)."""
        self._nav_texts = [self.nav.item(i).text() for i in range(self.nav.count())]
        self._nav_wide, self._nav_open = self.nav.maximumWidth(), False
        self.b_nav = VK.button("»", "flat")
        self.b_nav.setParent(self.nav)
        self.b_nav.clicked.connect(self._toggle_nav)
        self.nav.installEventFilter(self)
        self.try3d.currentChanged.connect(self._nav_width)
        self._nav_width()

    def _toggle_nav(self) -> None:
        self._nav_open = not self._nav_open
        self._nav_width()

    def _nav_width(self, *_a) -> None:
        here = self.frame.current() == "body_mapping" and self.try3d.currentIndex() == 1
        thin = here and not self._nav_open
        for i, t in enumerate(self._nav_texts):
            it = self.nav.item(i)
            if not it.flags() & Qt.ItemIsEnabled and "\n" in t:
                it.setHidden(thin)                                                           # lo que aún no existe no ocupa sitio en la barra fina
                continue
            it.setText("" if thin else t)
            it.setToolTip(t if thin else "")
            it.setData(Qt.AccessibleTextRole, t)
        self.nav.setFixedWidth(NAV_THIN if thin else self._nav_wide)
        self.b_nav.setVisible(here)
        self.b_nav.setText("»" if thin else "«")
        tip = "Abrir la barra de TATTOO" if thin else "Dejar la barra en iconos"
        self.b_nav.setToolTip(tip)
        self.b_nav.setAccessibleName(tip)
        self._place_nav()

    def _place_nav(self) -> None:
        self.b_nav.adjustSize()
        self.b_nav.move((self.nav.width() - self.b_nav.width()) // 2 if self.nav.width() < 100 else self.nav.width() - self.b_nav.width() - 8,
                        self.nav.height() - self.b_nav.height() - 10)

    def eventFilter(self, o, e) -> bool:
        if e.type() == QEvent.Resize and o is self.nav:
            self._place_nav()
        return False

    def _go(self, key: str) -> None:
        if key == "designer":
            self.set_undo_here(False)          # Ctrl+Z y Ctrl+S son del dibujo: con los dos a la vez no iba ninguno
            return
        if self._designing:
            self.close_designer(go=False)
        self._nav_width()
        if key == "panel":
            self._fill_projects()
        if key == "client":
            self.save_now()                    # lo recién colocado sale ya como propuesto
            self.client.refresh()
        if key == "body_mapping":
            self.try3d.refresh()
            self.try3d.set_mode(self.try3d.mode)
        else:
            self.try3d.cancel()
            self.try3d._detach()
            self.set_undo_here(True)

    def show_section(self, key: str) -> None:
        self.frame.go({"project": "panel", "design": "designs"}.get(key, key))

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

    def _settle(self) -> None:
        """Antes de cambiar de proyecto o de cerrar: lo que se está escribiendo es del de ahora, y el dibujo abierto se guarda y se suelta."""
        w = QApplication.focusWidget()
        if w is not None and self.isAncestorOf(w):
            w.clearFocus()
        self._set_client("alias", self.alias.text().strip())
        self._rename()
        if self.designer.view is not None:
            self.close_designer()
        self.try3d.cancel()
        self.try3d._detach()
        self.save_now()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.alias.setText(doc["client"]["alias"] if doc is not None else "")    # aunque tenga el cursor dentro: lo de antes es de otro cliente
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("tattoo/last", doc["id"])
        self._refresh_all()
        if doc is not None and self.frame.current() in ("body_mapping", "client"):
            self._go(self.frame.current())

    def new_project(self) -> None:
        self.save_now()
        name, ok = QInputDialog.getText(self, "Nuevo proyecto", "Nombre del proyecto:", text="Proyecto sin título")
        if not ok:
            return
        self._settle()
        doc = TM.new_project(name.strip() or "Proyecto sin título", self.p_style.currentData() or ST.DEFAULT)
        TS.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("design")

    def open_project(self, pid: str) -> None:
        if not pid:
            return
        self._settle()
        try:
            doc = TS.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            bad = next((x for x in TS.damaged(self.cfg) if x["id"] == pid), None)
            if bad and bad["when"]:
                when = time.strftime("%d/%m/%Y a las %H:%M", time.localtime(bad["when"]))
                if QMessageBox.question(self, "TATTOO STUDIO", f"El archivo de «{bad['name']}» está dañado. Hay una versión guardada del "
                                        f"{when}. ¿Abrirla? El archivo dañado se guarda al lado.") == QMessageBox.Yes:
                    try:
                        self._set_doc(TS.repair(self.cfg, pid))
                    except (OSError, ValueError) as err:
                        QMessageBox.warning(self, "TATTOO STUDIO", "No se pudo recuperar.\n" + _why(err))
                return
            QMessageBox.warning(self, "TATTOO STUDIO", "No se pudo abrir el proyecto.\n" + _why(e))
            return
        doc = PST.recover(TS, self.cfg, pid, doc, lambda: QMessageBox.question(
            self, "TATTOO STUDIO", "Este proyecto tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?") == QMessageBox.Yes)
        self._set_doc(doc)

    def open_path(self, path: str) -> bool:
        """Abrir un .pftattoo (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc = TS.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", f"No se pudo abrir «{os.path.basename(path)}».\n" + _why(e))
            return False
        self.open_project(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir proyecto", "", f"Proyectos de tatuaje (*{TM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_project(self) -> None:
        if not self.doc:
            return
        self._settle()
        try:
            new = TS.duplicate(self.cfg, self.doc)
        except OSError as e:
            QMessageBox.warning(self, "TATTOO STUDIO", f"No se pudo duplicar el proyecto: {claro(e)}")
            return
        self._set_doc(new)

    def delete_project(self) -> None:
        if not self.doc:
            return
        r = QMessageBox.question(self, "TATTOO STUDIO", f"¿Mover «{self.doc['name']}» a la papelera de TATTOO "
                                 "STUDIO? Se puede recuperar desde el menú de proyectos. Los archivos enlazados "
                                 "desde fuera del proyecto no se tocan.")
        if r != QMessageBox.Yes:
            return
        self._settle()
        self.save_timer.stop()
        try:
            TS.save(self.cfg, self.doc, version=False)
            TS.delete(self.cfg, self.doc["id"])
        except OSError as e:
            QMessageBox.warning(self, "TATTOO STUDIO", f"No se pudo mover a la papelera: {claro(e)}")
            return
        self.qs.remove("tattoo/last")
        self._set_doc(None)
        self.show_section("project")

    def restore_deleted(self) -> None:
        items = TS.deleted_projects(self.cfg)
        if not items:
            QMessageBox.information(self, "TATTOO STUDIO", "La papelera de TATTOO STUDIO está vacía.")
            return
        names = _apart([f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items])
        choice, ok = QInputDialog.getItem(self, "Recuperar proyecto", "Proyecto eliminado:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            TS.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
            return
        self.open_project(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            try:
                TS.snapshot(self.cfg, self.doc, label.strip())
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
                return
            if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
                self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = TS.versions(self.cfg, self.doc["id"])
        if not vs:
            QMessageBox.information(self, "TATTOO STUDIO", "Este proyecto todavía no tiene versiones guardadas.")
            return
        names = _apart([time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) + (f"  ·  {x['label']}" if x["label"]
                                                                                        else "") for x in vs])
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Vuelven los diseños que había, sus medidas, estados y notas. "
                                          "Los dibujos se quedan como están ahora.\n\nVersión:", names, 0, False)
        if not ok:
            return
        self._settle()
        try:
            doc = TS.restore_version(vs[names.index(choice)]["path"], self.cfg)
            TS.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", "No se pudo volver a esa versión.\n" + _why(e))
            return
        doc["id"] = self.doc["id"]
        TM.keep_links(doc, self.doc["assets"])
        self.doc.clear()
        self.doc.update(doc)
        self._changed("Volver a una versión")
        self._refresh_all()

    # ------------------------------------------------------------------ cambios, deshacer, guardar
    def bring_scan(self, kind: str, path: str, name: str) -> bool:
        """Un escaneo hecho en PhootFlow, al proyecto abierto: un objeto por su archivo; un antebrazo, como copia cifrada."""
        if self.doc is None:
            return False
        from tattoo import placement as PL
        m = PL.add_map(self.doc, path, "object", False, name) if kind == "object" else TS.add_scan(self.cfg, self.doc, path, True, None, name, False)
        self._changed("Añadir dónde probarlo")
        self.frame.go("body_mapping")
        self.try3d.open_map(m["id"])
        return True

    def _changed(self, label: str, key: str | None = None) -> None:
        if self.doc is None or self.hist is None:
            return
        if self.hist.commit(self.doc, label, key):
            self.saved_lbl.setText("Cambios sin guardar…")
            self.save_timer.start()
        self._refresh_actions()

    def quiet_change(self) -> None:
        """Un cambio que no es de quien tatúa (el dibujo se ha puesto al día): se guarda, pero no gasta un Ctrl+Z."""
        if self.hist is not None:
            self.hist.cur = FH._dump(self.doc)
            if self.hist.dirty():
                self.save_timer.start()

    def forget_history(self) -> None:
        """Tras borrar algo privado: lo que había en memoria para deshacer tampoco puede conservarlo."""
        self.hist = FH.History(self.doc)
        self.hist.saved = ""
        self.save_now()
        self._refresh_actions()

    def set_undo_here(self, on: bool) -> None:
        """Con el dibujo al lado, Ctrl+Z es del último lado pulsado (D-314)."""
        for q in self._undo_keys:
            q.setEnabled(on)

    def undo(self) -> None:
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        now = self.doc["assets"]
        self.doc.clear()
        self.doc.update(TM.normalize(doc))
        TM.keep_links(self.doc, now)
        self.save_timer.start()
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        try:
            CL.keep(self.cfg, self.doc)
            TS.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except CL.ClientError as e:                                                          # el proyecto sí; el cuerpo de su cliente, no: se dice
            TS.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText(f"El cuerpo del cliente no se ha guardado. {e}")
        except OSError as e:
            TS.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        self._settle()
        self.try3d.shutdown()
        self.client.shutdown()
        self.save_now()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.frame.current() == "body_mapping":                                           # de vuelta de otro módulo: el dibujo puede haber cambiado
            QTimer.singleShot(0, self, lambda: self._go("body_mapping"))
        elif self.doc is not None and self.frame.current() in ("panel", "designs"):
            self._refresh_designs()

    def try_in_3d(self) -> None:
        """Del diseño elegido al 3D: se lleva con el ratón, o se abre donde ya está puesto."""
        d = self._cur_design()
        if d is None:
            return
        m = next((m for m in reversed(self.doc["bodymaps"]) if any(p.get("design") == d["id"] for p in m["placements"])), None)
        if m is None and not self.doc["bodymaps"]:
            self.show_section("body_mapping")
            self.try3d.new_model()
            return
        if m is not None:
            self.try3d.open_map(m["id"])
            self.try3d.pick = next(p["id"] for p in reversed(m["placements"]) if p.get("design") == d["id"])
        self.show_section("body_mapping")
        if m is None:
            self.try3d.carry(d["id"])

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

    def _use_style(self) -> None:
        it = self.s_list.currentItem()
        if it is None or not self.doc:
            return
        sid, name = it.data(Qt.UserRole), self.s_name.text()
        if self.doc["style"] == sid:
            self.saved_lbl.setText(f"El proyecto ya usa «{name}»")
            return
        self._set_project_style(sid)
        self.saved_lbl.setText(f"El proyecto usa ahora «{name}»")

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
            QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
            return
        self._changed("Nuevo diseño")
        self.show_section("design")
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
                        raw = f.read()
                    try:
                        sanitize(raw)   # un SVG roto o peligroso no entra
                    except Exception as e:  # noqa: BLE001 — su mensaje habla de la IA, no de un archivo
                        raise ValueError("el SVG está dañado o no tiene ningún dibujo") from e
                last = TM.add_design(self.doc, p, module="file", style=self.doc["style"])
                if last["size_mm"] is None:
                    last["size_mm"] = TM.drawing_mm(self.doc, last)
            except Exception as e:  # noqa: BLE001
                bad.append(f"{os.path.basename(p)}: {claro(e)}")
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
        if env == "vector" and hasattr(self.host, "borrow_view"):
            path = self.own_drawing(d)
            if path and self.open_designer(d, path):
                return
            if not path:
                return
        if env is None or self.open_in is None:
            QMessageBox.information(self, "TATTOO STUDIO", rec["path"])
            return
        self.save_now()
        self.open_in(env, rec["path"])

    # ------------------------------------------------------------------ Designer (la VectorView del Shell)
    def own_drawing(self, d: dict) -> str:
        """El dibujo de VECTOR del diseño. Un SVG pasa antes a dibujo del proyecto: si no, lo retocado se quedaba en otro archivo y el
        diseño seguía igual. "" si no se puede leer (ya lo ha dicho)."""
        path = TM.design_asset(self.doc, d)["path"]
        if not path.lower().endswith(".svg"):
            return path
        try:
            path = TM.svg_to_vector(self.doc, d["id"], TS.designs_dir(self.cfg, self.doc["id"]))
        except (OSError, ValueError, SyntaxError) as e:
            QMessageBox.warning(self, "TATTOO STUDIO", "Ese SVG no se puede abrir para retocarlo.\n" +
                                (claro(e) if isinstance(e, OSError) else "Está dañado o no es un dibujo."))
            return ""
        self._changed("Pasar el SVG a dibujo")
        self.saved_lbl.setText("Se retoca una copia del SVG: el tuyo no cambia")
        return path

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
        self._board = TM.drawing_mm(self.doc, d)
        self.frame.go("designer")
        return True

    def release_view(self, env: str, view) -> None:
        """El Shell recoge la vista prestada (al cambiar de entorno o desde «Volver al proyecto»)."""
        if self.try3d.vector is view:
            self.try3d.release(view)
            return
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
            d, now = TM.design(self.doc, did), None
            TM.accept_change(self.doc, did)   # lo cambiado aquí no es un «archivo cambiado fuera» ni un paso de Ctrl+Z: el dibujo tiene los suyos
            if d["size_mm"] in (None, self._board):
                now = TM.drawing_mm(self.doc, d)
            if now and now != d["size_mm"]:
                TM.set_design(self.doc, did, size_mm=now)
                self._changed("Cambiar el tamaño del dibujo")
            else:
                self.quiet_change()
            self._refresh_designs(select=did)

    def remove_design(self) -> None:
        d = self._cur_design()
        if d and TM.remove_design(self.doc, d["id"]):
            self._changed("Quitar diseño")
            self._refresh_designs()

    def _set_design(self, **fields) -> None:
        d = self._cur_design()
        if d is not None and fields.get("name") == "":
            self.d_name.setText(d["name"])                     # sin nombre no se sabría cuál es
            return
        if self._loading or d is None or all(d.get(k) == v for k, v in fields.items()):
            return
        TM.set_design(self.doc, d["id"], **fields)
        self._changed("Cambiar diseño", key=f"design-{d['id']}-{','.join(fields)}")
        it = self.d_list.currentItem()
        if it and "name" in fields:
            it.setText(d["name"] + ("  ⚠" if it.text().endswith("⚠") else ""))
        if it:
            it.setData(TW.TAG, TM.STATUSES[d["status"]])
            it.setData(TW.NOTE, self._size_text(d))
            self._fill_panel()
        self._refresh_project()

    def _set_size(self) -> None:
        w, h = self.d_w.value(), self.d_h.value()
        d = self._cur_design()
        if d is None or (bool(w) != bool(h) and not d["size_mm"]):
            return                                              # falta el otro lado: se espera a que se escriba
        if bool(w) != bool(h):
            self._load_design_props()
            return
        self._set_design(size_mm=[w, h] if w and h else None)
        self._size_note(self._cur_design())

    def _size_note(self, d: dict) -> None:
        """El tamaño escrito y el del dibujo son dos cosas: si no coinciden, se dice y se puede igualar."""
        r = TM.drawing_mm(self.doc, d)
        off = bool(r) and (d["size_mm"] is None or max(abs(a - b) for a, b in zip(r, d["size_mm"])) > 0.5)
        self.d_size.setVisible(off)
        self.b_size.setVisible(off)
        if off:
            self.d_size.setText(f"El dibujo mide {coma(round(r[0], 1)):g} × {coma(round(r[1], 1)):g} mm.")

    def _drawing_size(self) -> None:
        d = self._cur_design()
        r = TM.drawing_mm(self.doc, d) if d else None
        if r:
            self._set_design(size_mm=r)
            self._load_design_props()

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
                n = TM.relink(self.doc, d["id"], p)
            except ValueError as e:
                QMessageBox.warning(self, "TATTOO STUDIO", claro(e))
                return
            self._changed("Volver a enlazar")
            self._refresh_designs(select=d["id"])
            if n:
                self.saved_lbl.setText("También se ha encontrado otro archivo en la carpeta nueva" if n == 1 else
                                       f"También se han encontrado otros {n} archivos en la carpeta nueva")

    # ------------------------------------------------------------------ estilos
    def _fill_styles(self, select: str | None = None) -> None:
        styles = ST.all_styles(self.cfg)
        cur = select or (self.s_list.currentItem().data(Qt.UserRole) if self.s_list.currentItem() else None)
        self.s_list.blockSignals(True)
        self.s_list.clear()
        for s in styles:
            tag = "predefinido, modificado" if s["builtin"] and s["custom"] else \
                ("predefinido" if s["builtin"] else "propio")
            it = QListWidgetItem(s["name"])
            t = s["tools"]
            it.setData(TW.NOTE, f"Trazo de {coma(t['stroke_mm']):g} mm · {tag}")
            it.setData(TW.PIC, (t["stroke_mm"], t["palette"]))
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

    def _style_picked(self, _it, before) -> None:
        """Al pasar a otro estilo, lo que se había cambiado en el de antes no se pierde sin preguntar."""
        form = self._style_from_form(before.data(Qt.UserRole)) if before is not None else None
        if form is not None and form != self._style_was and QMessageBox.question(
                self, "TATTOO STUDIO", f"Has cambiado «{form['name'] or 'este estilo'}» y no lo has guardado. ¿Guardarlo?") == QMessageBox.Yes:
            s = ST.save_style(self.cfg, form)
            self._fill_styles()
            self.saved_lbl.setText(f"Estilo «{s['name']}» guardado")
            return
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
        self._style_was = self._style_from_form(s["id"])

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
            form = self._style_from_form(it.data(Qt.UserRole))
            bad = [c for c in form["tools"]["palette"] if not ST._hex(c)]
            s = ST.save_style(self.cfg, form)
            self._fill_styles(select=s["id"])
            self.saved_lbl.setText(f"Estilo «{s['name']}» guardado" + (f", sin «{bad[0]}»: no es un color (se escriben así: #C8102E)" if bad else ""))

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
        self.name.setText(self.doc["name"] if has else "")
        if not has:
            self.saved_lbl.setText("")
        self.b_s_use.setEnabled(has)
        self.b_s_use.setToolTip("" if has else "Abre o crea un proyecto para darle este estilo")
        self.frame.set_enabled("designs", has)
        self.frame.set_enabled("body_mapping", has)
        if self.frame.current() == "body_mapping":
            self.try3d.refresh()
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
        self.p_steps.setVisible(has)
        self.p_wall.setVisible(has and bool(self.doc["designs"]))
        self.p_blank.setVisible(self.p_wall.isHidden())
        self.p_blank_t.setText("Aún sin dibujos" if has else "Tu primer tatuaje empieza aquí")
        self.p_empty.setText("Aquí verás los dibujos de este proyecto en grande. Crea el primero en Vector, o ve a Diseños para añadir archivos que ya tengas."
                             if has else "Todavía no hay ningún proyecto abierto. Crea uno, o abre uno de los tuyos.")
        self.b_blank.setText("  Crear el primer diseño" if has else "  Crear un proyecto")
        VK.clear_layout(self.steps_row)
        if not has:
            self.p_page.set_title("Tattoo Studio")
            self.p_summary.setText("")
            return
        self._loading = True
        self.p_page.set_title("Dibujos del proyecto")                                       # su nombre ya está arriba
        for i, step in enumerate(TM.pipeline(self.doc)):
            if i:
                self.steps_row.addWidget(_label("›", "stepLine"))
            b = QPushButton(("✓ " if step["state"] == "done" else "") + step["label"])
            b.setObjectName({"done": "stepDone", "next": "stepNext"}.get(step["state"], "step"))
            b.setEnabled(step["state"] != "unavailable")
            b.setToolTip(step["detail"] if step["state"] != "unavailable"
                         else "Todavía no está en esta versión de TATTOO STUDIO")
            to = {"design": "design", "body": "body_mapping", "stencil": "body_mapping"}.get(step["key"])
            if to:
                b.clicked.connect(lambda _=False, k=to: self.show_section(k))
            self.steps_row.addWidget(b)
        self.steps_row.addStretch(1)
        s = TM.summary(self.doc)
        parts = [TM.count(s["designs"], "diseño")] + [f"{TM.STATUSES[k].lower()}: {n}" for k, n in s["by_status"].items()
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
            it = QListWidgetItem(f"{p['name']}{extra}\n{TM.count(p['designs'], 'diseño')} · {when}")
            it.setData(Qt.UserRole, p["id"])
            if self.doc and p["id"] == self.doc["id"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.proj_list.addItem(it)
        for p in TS.damaged(self.cfg):
            it = QListWidgetItem(f"⚠ {p['name']}\nEl archivo está dañado" + (" · ábrelo para recuperar su última versión" if p["when"] else ""))
            it.setData(Qt.UserRole, p["id"])
            self.proj_list.addItem(it)

    def _refresh_designs(self, select: str | None = None) -> None:
        cur = select or (self.d_list.currentItem().data(Qt.UserRole) if self.d_list.currentItem() else None)
        self.d_list.blockSignals(True)
        self.d_list.clear()
        links = TM.links(self.doc) if self.doc else {}
        todo = self._thumbs = []                               # las que faltan se hacen de una en una, sin parar la ventana
        for d in (self.doc["designs"] if self.doc else []):
            rec = TM.design_asset(self.doc, d)
            thumb = TT.ready(self.cfg, rec, side=TW.SIDE)
            if not thumb and links.get(d["id"]) != "missing":
                todo.append((d["id"], rec))
            icon = I.icon({"vector": "vector", "design": "graphics"}.get(rec["kind"], "image"), 64)
            text = d["name"] + ("  ⚠" if links.get(d["id"]) != "ok" else "")
            it = QListWidgetItem(icon, text)
            it.setData(Qt.UserRole, d["id"])
            it.setToolTip(rec["path"])
            if thumb:
                it.setData(TW.PIC, QPixmap(thumb))
            it.setData(TW.TAG, TM.STATUSES[d["status"]])
            it.setData(TW.NOTE, self._size_text(d))
            self.d_list.addItem(it)
            if d["id"] == cur:
                self.d_list.setCurrentItem(it)
        if self.d_list.currentItem() is None and self.d_list.count():
            self.d_list.setCurrentRow(0)
        self.d_list.blockSignals(False)
        self.d_list.lay()                                      # con las señales calladas no se había enterado
        self._fill_panel()
        for b in (self.b_new_design, self.b_add):
            b.setEnabled(self.doc is not None)
        self._load_design_props()
        self._refresh_project()
        if todo:
            QTimer.singleShot(0, self, self._next_thumb)

    def _next_thumb(self) -> None:
        if not self._thumbs:
            return
        did, rec = self._thumbs.pop(0)
        path = TT.thumbnail(self.cfg, rec, side=TW.SIDE)
        it = next((self.d_list.item(i) for i in range(self.d_list.count()) if self.d_list.item(i).data(Qt.UserRole) == did), None)
        if path and it is not None:
            it.setData(TW.PIC, QPixmap(path))
            self._fill_panel()
        if self._thumbs:
            QTimer.singleShot(5, self, self._next_thumb)

    @staticmethod
    def _size_text(d: dict) -> str:
        w = f"{coma(d['size_mm'][0]):g} × {coma(d['size_mm'][1]):g} mm" if d["size_mm"] else "Sin medida"
        zone = TM.ZONES.get(d["zone"], "") if d["zone"] else ""
        return w + (f"  ·  {zone}" if zone else "")

    def _fill_panel(self) -> None:
        """Los mismos dibujos, en el Panel."""
        self.p_wall.clear()
        for i in range(self.d_list.count()):
            self.p_wall.addItem(self.d_list.item(i).clone())
        self.p_wall.clearSelection()

    def _load_design_props(self) -> None:
        d = self._cur_design()
        self.d_form.setVisible(d is not None)
        self.d_empty.setVisible(d is None)
        for b in (self.b_open, self.b_remove, self.b_try):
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
        self.b_try.setEnabled(rec["kind"] != "design")                                       # un diseño de Graphics aún no se puede poner en la piel
        self.d_file.setText(os.path.basename(rec["path"]))
        self.d_file.setToolTip(rec["path"])
        self.b_open.setText(f"Abrir en {OPEN_NAME.get(env, 'su editor')}")
        self._size_note(d)
        st = TM.links(self.doc)[d["id"]]
        self.d_link.setText(LINK_TEXT[st])
        self.b_accept.setVisible(st == "modified")
        self.b_relink.setVisible(st != "ok")
        self._loading = False
