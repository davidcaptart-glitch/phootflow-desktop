"""SIGNAGE STUDIO: la ventana del espacio (Qt), sobre el kit común `workspaces.view_kit` (sin estilos propios).

Lógica en signage/model, catalog, parametric, drawing y store.

Secciones (lámina aprobada SignageProduccion, D-340; «Sobre una foto real» aún no existe: se ve, pero no se pulsa):
- Panel: pasos del flujo con su estado real y la lista de proyectos.
- Proyecto: estado del trabajo, cliente, notas, propuestas (la aprobada queda bloqueada) y fotos de referencia del vehículo.
- Vehículo: el catálogo por categorías con su ficha (dimensiones conocidas, origen, precisión, licencia), cada cara
  dibujada con paneles, juntas, cristales y zonas no imprimibles, la superficie rotulable, exportar la plantilla SVG
  de una cara a 1:1 (orientativa si el modelo lo es) y elegir el del proyecto. «Medir» (`measure_page`): sus medidas de verdad.
- Diseño: la lámina de la propuesta activa, una cara por diseño de Graphics a tamaño real (`signage.sheet`): crearla,
  ver cada cara con su plantilla y los avisos (arte sobre cristales o zonas no imprimibles), editarla con la vista
  de Graphics que presta el Shell bajo una banda de SIGNAGE (`gband`), rehacer la plantilla y exportar pruebas
  (PDF a escala, PNG).
- Vista 3D: ver (`look_page`), mover en el 3D y en la lámina a la vez (`move_page`) y enseñárselo al cliente (`client_page`).
- Producción: los paños (`panels_page`, sin medidas de fábrica) y la revisión con los archivos del taller (`review_page`).
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

import flow_history as FH
import graphics_engine as G
import icons as I
import production as PR
import ui as UI
import workspaces.view_kit as VK
import workspaces.wall as WL
from signage import catalog as C
from signage import drawing as SD
from signage import look_page as LP
from signage import client as CL
from signage import client_page as CP
from signage import model as SM
from signage import measure_page as MS
from signage import move_page as MP
from signage import page_kit as PK
from signage import panels_page as PG
from signage import placing as PL
from signage import review_page as RP
from signage import sheet as SH
from signage import store as SS
from textos import claro, coma

APP = "PhootFlow"
TITLE = "SIGNAGE STUDIO"
LINK_TEXT = {"ok": "", "modified": "El archivo ha cambiado desde que se añadió.",
             "missing": "No se encuentra el archivo (se movió o se borró)."}
PHOTO_FILTER = "Fotos (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.heic *.heif *.arw *.nef *.cr2 *.cr3 *.dng *.raf)"

def _label(text: str, kind: str = "") -> QLabel:
    """Texto con un objectName de theme.QSS (muted, faint, stepLine…); sin estilos propios."""
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


def _n(k: int, one: str, many: str) -> str:
    return f"{k} {one if k == 1 else many}"


def _things(k: int) -> str:
    return _n(k, "elemento", "elementos")


def _mm(v) -> str:
    return f"{v:,.0f} mm".replace(",", ".") if v else "—"


class SignageView(QWidget):
    def __init__(self, cfg_dir: str, host=None, ask: bool = True, settings: QSettings | None = None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.ask = ask                 # False en las pruebas: sin diálogos
        # las pruebas pasan su propio .ini: nunca tocan los ajustes de PhootFlow del equipo
        self.qs = settings if settings is not None else QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self.catalog = C.Catalog(cfg_dir)
        self.profiles = PR.Profiles(cfg_dir)
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.cars = PK.Cars(self)
        self._off = None

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("signage")
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.frame.add_page("panel", "Panel", "info", self._panel_page())
        self.frame.add_page("project", "Proyecto", "folder", self._project_page())
        self.veh = PK.Group([("vehicle", "Catálogo"), ("measure", "Medir")], self.show_section)
        self.veh.add("vehicle", self._vehicle_page())
        self.measure = self.veh.add("measure", MS.MeasurePage(self))
        self.frame.add_page("vehicle", "Vehículo", "vehicle", self.veh)
        self.frame.add_page("design", "Diseño", "pen", self._design_page())
        self.stage = PK.Group([("look3d", "Ver"), ("move3d", "Mover"), ("client", "Enseñar")], self.show_section)
        self.look3d = self.stage.add("look3d", LP.LookPage(self))
        self.move3d = self.stage.add("move3d", MP.MovePage(self))
        self.offer = self.stage.add("client", CP.ClientPage(self))
        self.frame.add_page("look3d", "Vista 3D", "part3d", self.stage)
        self.out = PK.Group([("production", "Paños"), ("review", "Revisión y archivos")], self.show_section)
        self.panels = self.out.add("production", PG.PanelsPage(self))
        self.review = self.out.add("review", RP.ReviewPage(self))
        self.frame.add_page("production", "Producción", "export", self.out)
        self.frame.add_planned()
        self.gband = VK.BorrowBand("signage", "Volver a la lámina")
        self.gband.back.connect(self.close_face)
        self.g_face = QComboBox()
        self.g_face.setToolTip("Cambiar de cara (se guarda la que dejas)")
        self.g_face.activated.connect(lambda _: self.open_face(self.g_face.currentData()))
        self.gband.option(self.g_face)
        self.frame.add_hidden("graphics", self.gband)   # se entra al editar una cara
        self._editing: str | None = None
        self._g_prev: tuple | None = None
        self._icons: dict = {}
        self.gcache = G.ImageCache()
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self.frame.pageChanged.connect(lambda _k: self._refresh_page())
        self._fill_catalog()
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: proyectos, nombre editable, estado de guardado, deshacer y rehacer."""
        fr = self.frame
        b = UI.icon_button("folder", "Proyectos: nuevo, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nuevo proyecto", lambda: self.new_project())
        m.addAction(I.icon("open", 16), "Abrir un archivo de proyecto…", self.open_file)
        m.addAction("Duplicar este proyecto", self.duplicate_project)
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", lambda: self.save_version())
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

    def _panel_page(self) -> QWidget:
        page = VK.Page(TITLE, "El encargo abierto y en qué paso está.")
        self.p_page = page
        self.p_title = page.h1
        b_new = page.primary("  Nuevo proyecto", "plus")
        b_new.clicked.connect(lambda: self.new_project())
        main, side = page.row("Estado", "Proyectos", stretches=(3, 2))
        self.steps_row = QHBoxLayout()
        self.steps_row.setSpacing(6)
        main.add(self.steps_row)
        self.p_summary = _label("", "muted")
        main.add(self.p_summary)
        self.p_warn = VK.note("", "warn")
        main.add(self.p_warn)
        self.p_empty = main.add(VK.Blank("signage", "¿Qué vehículo toca rotular?", "Todavía no hay ningún proyecto abierto. Un proyecto reúne el encargo: cliente, "
                                                 "vehículo, propuestas y archivos para el taller.", "Crear un proyecto", self.new_project), 1)
        self.p_faces = WL.Wall(VK.space_color(VK._ws("signage")))
        self.p_faces.setToolTip("Clic: verla en Diseño")
        self.p_faces.itemClicked.connect(lambda it: self._from_panel(it.data(Qt.UserRole)))
        main.add(self.p_faces, 1)

        self.proj_list = QListWidget()
        self.proj_list.setObjectName("list")
        self.proj_list.itemDoubleClicked.connect(lambda it: self.open_project(it.data(Qt.UserRole)))
        self.proj_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side.add(self.proj_list, 1)
        row = QHBoxLayout()
        b_open = VK.button("Abrir", "ghost", "open")
        b_open.clicked.connect(lambda: self.proj_list.currentItem() and
                               self.open_project(self.proj_list.currentItem().data(Qt.UserRole)))
        b_new2 = VK.button("Nuevo", "ghost", "plus")
        b_new2.clicked.connect(lambda: self.new_project())
        VK.needs(self.proj_list, b_open, tip="Elige antes un proyecto de la lista")
        row.addWidget(b_open)
        row.addWidget(b_new2)
        row.addStretch(1)
        side.add(row)
        page.add(VK.note("Empieza por el vehículo, crea la lámina en Diseño y edita cada cara en Graphics. En «Vista 3D» se ve "
                         "puesto; lo que se imprime y se corta sale siempre de la lámina.", "faint"))
        page.fill()
        return page

    def _project_page(self) -> QWidget:
        page = VK.Page("Proyecto", "Para quién es, sus propuestas y las fotos del vehículo.")
        main = page.card("Encargo", stretch=1)
        page.fill()
        self.p_form = QWidget()
        f = QFormLayout(self.p_form)
        f.setContentsMargins(0, 12, 0, 0)
        self.status = QComboBox()
        for k, lab in SM.STATUSES.items():
            self.status.addItem(lab, k)
        self.status.activated.connect(lambda _: self.set_status(self.status.currentData()))
        self.client = QLineEdit()
        self.client.setPlaceholderText("Empresa o persona del encargo")
        self.client.editingFinished.connect(lambda: self._set_client("name", self.client.text().strip()))
        self.client_ref = QLineEdit()
        self.client_ref.setPlaceholderText("Pedido, presupuesto o matrícula (opcional)")
        self.client_ref.editingFinished.connect(lambda: self._set_client("ref", self.client_ref.text().strip()))
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Encargo, plazos, colores corporativos, lo que pidió el cliente…")
        self.notes.setMaximumHeight(110)
        self.notes.textChanged.connect(self._set_notes)
        f.addRow("Estado", self.status)
        self.brand = QComboBox()
        self.brand.setToolTip("Las láminas nuevas toman esta marca: en Graphics, el panel «Marca» la abre y avisa "
                              "si cambia")
        self.brand.activated.connect(lambda _i: self._set_brand(self.brand.currentData()))
        f.addRow("Cliente", self.client)
        f.addRow("Marca", self.brand)
        f.addRow("Referencia", self.client_ref)
        f.addRow("Notas", self.notes)

        vrow = QHBoxLayout()
        self.variants = QListWidget()
        self.variants.setObjectName("list")
        self.variants.setMinimumHeight(90)
        self.variants.currentItemChanged.connect(self._pick_variant)
        self.variants.itemDoubleClicked.connect(lambda _: self.rename_variant())
        vrow.addWidget(self.variants, 1)
        vb = QVBoxLayout()
        for text, icon, fn, tip in (("Nueva", "plus", lambda: self.add_variant(), "Otra propuesta para el mismo vehículo"),
                                    ("Duplicar", None, self.duplicate_variant, "Copia editable (también de la aprobada)"),
                                    ("Renombrar", None, lambda: self.rename_variant(), ""),
                                    ("Eliminar", "trash", self.remove_variant, "")):
            b = VK.button(text, "ghost", icon, tip)
            b.clicked.connect(fn)
            vb.addWidget(b)
        self.b_approve = VK.button("", "ghost")
        self.b_approve.clicked.connect(self._approve)
        vb.addWidget(self.b_approve)
        self.b_unlock = VK.button("Desbloquear", "ghost", "unlock",
                                  "Quitar la aprobación de esta propuesta para cambiarla")
        self.b_unlock.clicked.connect(self.unlock_variant)
        vb.addWidget(self.b_unlock)
        vb.addStretch(1)
        vrow.addLayout(vb)
        f.addRow("Propuestas", vrow)
        self.v_lock = VK.note("", "warn")
        f.addRow("", self.v_lock)

        rrow = QHBoxLayout()
        self.refs = QListWidget()
        self.refs.setObjectName("list")
        self.refs.setMinimumHeight(70)
        self.refs.itemDoubleClicked.connect(self._open_ref)
        rrow.addWidget(self.refs, 1)
        rb = QVBoxLayout()
        b = VK.button("Añadir…", "ghost", "image", "Fotos del vehículo real. Son para presentar y simular, no para medir")
        b.clicked.connect(lambda: self.add_references())
        rb.addWidget(b)
        b = VK.button("Quitar", "ghost", "minus", "Quita la foto del proyecto (el archivo no se toca)")
        b.clicked.connect(self.remove_reference)
        VK.needs(self.refs, b, tip="Elige antes una foto de la lista")
        rb.addWidget(b)
        rb.addStretch(1)
        rrow.addLayout(rb)
        f.addRow("Fotos del vehículo", rrow)
        self.refs_lost = VK.Notice("warn", "Decir dónde están…", lambda: self.find_references())
        self.refs_lost.say("")
        f.addRow("", self.refs_lost)
        main.add(self.p_form, 1)
        self.p_none = VK.note("Abre o crea antes un proyecto, en el Panel.", "empty")
        main.add(self.p_none)
        return page

    def _vehicle_page(self) -> QWidget:
        page = VK.Page("Vehículo", "El catálogo por categorías: cada cara dibujada con sus paneles, juntas, cristales "
                                   "y zonas que no se imprimen. Los genéricos son orientativos.")
        self.b_use = page.primary("  Usar en este proyecto", "check")
        self.b_use.clicked.connect(self.use_vehicle)
        b = page.ghost("Carpeta de vehículos propios", "folder",
                       "Cada vehículo es una carpeta con su ficha (y su modelo 3D, cuando lo tenga)")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(C.user_dir(self.cfg))))
        b = page.ghost("", "refresh", "Volver a leer el catálogo")
        b.clicked.connect(self.reload_catalog)
        cat, ficha = page.row("Catálogo", "Ficha", stretches=(2, 3))
        self.cat_tree = QTreeWidget()
        self.cat_tree.setHeaderHidden(True)
        self.cat_tree.setMinimumHeight(320)
        self.cat_tree.currentItemChanged.connect(lambda *_: self._show_vehicle())
        self.cat_tree.itemDoubleClicked.connect(lambda it, _: it.data(0, Qt.UserRole) and self.use_vehicle())
        cat.add(self.cat_tree, 1)
        self.cat_empty = VK.note("", "empty")
        cat.add(self.cat_empty)

        self.v_name = _label("", "cardTitle")
        ficha.add(self.v_name)
        self.v_info = _label("", "muted")
        self.v_info.setTextFormat(Qt.RichText)
        ficha.add(self.v_info)
        self.v_warn = VK.note("", "warn")
        ficha.add(self.v_warn)
        row = QHBoxLayout()
        self.v_face = QComboBox()
        self.v_face.setToolTip("Cara del vehículo que se dibuja y se exporta")
        self.v_face.currentIndexChanged.connect(lambda *_: self._draw_face())
        row.addWidget(self.v_face)
        self.b_svg = VK.button("  Exportar plantilla SVG…", "ghost", "export",
                               "La cara elegida en milímetros reales (1:1), con paneles, juntas y zonas en capas")
        self.b_svg.clicked.connect(lambda: self.export_template())
        row.addWidget(self.b_svg)
        self.b_render = VK.button("  Enviar a RENDER", "ghost", "export",
                                  "La propuesta abierta, con su diseño puesto, en una escena para sacar imágenes realistas")
        self.b_render.clicked.connect(lambda: self.to_render())
        self.b_render.setVisible(hasattr(self.host, "open_in"))
        row.addWidget(self.b_render)
        row.addStretch(1)
        ficha.add(row)
        self.v_img = WL.Picture()
        ficha.add(self.v_img, 1)
        self.v_panels = _label("", "muted")
        ficha.add(self.v_panels)
        cur = page.card("Vehículo del proyecto")
        self.v_current = _label("", "muted")
        cur.add(self.v_current)
        page.fill()
        return page

    def _design_page(self) -> QWidget:
        page = VK.Page("Diseño", "La lámina de la propuesta activa: un diseño de Graphics por cara del vehículo, a tamaño "
                                 "real (1 px = 1 mm). La plantilla se ve al diseñar, no se toca y no se imprime.")
        self.b_sheet = page.primary("  Crear la lámina", "plus")
        self.b_sheet.clicked.connect(self.create_sheet)
        self.b_proof = page.ghost("Exportar prueba PDF…", "export",
                                  "Todas las caras a escala 1:10 con la plantilla encima. Es una prueba, no producción")
        self.b_proof.clicked.connect(lambda: self.export_proof())
        faces, face = page.row("Caras", "Cara", stretches=(2, 3))
        self.d_faces = QListWidget()
        self.d_faces.setObjectName("list")
        self.d_faces.setIconSize(QSize(120, 60))
        self.d_faces.setMinimumHeight(300)
        self.d_faces.currentItemChanged.connect(lambda *_: self._show_face())
        self.d_faces.itemDoubleClicked.connect(lambda it: self.open_face(it.data(Qt.UserRole)))
        faces.add(self.d_faces, 1)
        self.d_empty = VK.note("", "empty")
        faces.add(self.d_empty)
        self.d_name = _label("", "cardTitle")
        face.add(self.d_name)
        self.d_info = _label("", "muted")
        face.add(self.d_info)
        self.d_warn = VK.note("", "warn")
        face.add(self.d_warn)
        self.d_lost = VK.Notice("warn", "Decir dónde están…", lambda: self.find_photos())
        self.d_lost.say("")
        face.add(self.d_lost)
        self.d_img = WL.Picture()
        face.add(self.d_img, 1)
        row = QHBoxLayout()
        self.b_edit = VK.button("  Editar en Graphics", "ghost", "pen",
                                "Abre la cara en Graphics, aquí mismo, con la plantilla del vehículo")
        self.b_edit.clicked.connect(lambda: self.open_face())
        row.addWidget(self.b_edit)
        self.b_sync = VK.button("Rehacer la plantilla", "ghost", "refresh",
                                "Pone la plantilla del vehículo actual. El arte se queda en su sitio")
        self.b_sync.clicked.connect(lambda: self.sync_face())
        row.addWidget(self.b_sync)
        self.b_png = VK.button("Exportar PNG…", "ghost", "image", "La cara con la plantilla, a 2 px por mm")
        self.b_png.clicked.connect(lambda: self.export_face_png())
        row.addWidget(self.b_png)
        row.addStretch(1)
        face.add(row)
        page.add(VK.note("Lo que se cambia en Graphics se guarda en la lámina; su deshacer vale mientras editas la "
                         "cara. La prueba es para enseñar el diseño: los archivos para el taller salen de «Producción».", "faint"))
        page.fill()
        return page

    # ------------------------------------------------------------------ navegación
    def show_section(self, key: str) -> None:
        if key == "project" and self.doc:
            self._refresh_variant_state()                               # el diseño puede haber cambiado en otra sección
        for k in self.frame.keys():
            group = self.frame.page(k) if not self.frame.is_locked(k) else None
            if isinstance(group, PK.Group) and key in group.of:
                group.setCurrentWidget(group.of[key])
                if self.frame.current() == k:
                    self._refresh_page()
                    return
                key = k
        if key in self.frame.keys() and not self.frame.is_locked(key):
            self.frame.go(key)
        else:
            self.frame.go("panel")

    def _confirm(self, text: str) -> bool:
        return not self.ask or QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    def _warn(self, text: str) -> None:
        if self.ask:
            QMessageBox.warning(self, TITLE, text)
        else:
            self.saved_lbl.setText(text)

    # ------------------------------------------------------------------ proyectos
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("signage/last", "")
        if last in {p["id"] for p in SS.STORE.list_projects(self.cfg)}:
            self.open_project(last)
        else:
            self._fill_projects()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("signage/last", doc["id"])
        self._refresh_all()

    def new_project(self, name: str | None = None) -> dict | None:
        self.save_now()
        if name is None:
            name, ok = QInputDialog.getText(self, "Nuevo proyecto", "Nombre del proyecto:",
                                            text="Proyecto sin título")
            if not ok:
                return None
        doc = SM.new_project(name.strip() or "Proyecto sin título")
        SS.STORE.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("project")
        return doc

    def open_project(self, pid: str) -> None:
        if not pid:
            return
        self.save_now()
        bad = next((x for x in SS.STORE.damaged(self.cfg) if x["id"] == pid), None)
        if bad is not None and not self._repair(bad):
            return
        try:
            doc = SS.STORE.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo abrir el proyecto:\n{claro(e)}")
            return
        doc = SS.STORE.recover(self.cfg, pid, doc, lambda: self._confirm(
            "Este proyecto tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?"))
        self._set_doc(doc)
        self._check_approved()

    def _repair(self, bad: dict) -> bool:
        """El archivo del proyecto no se puede leer: volver a su última versión buena."""
        if not bad["when"]:
            self._warn("El archivo de este proyecto está dañado y no hay ninguna versión guardada. Sus láminas siguen en su carpeta.")
            return False
        when = time.strftime("%d/%m/%Y a las %H:%M", time.localtime(bad["when"]))
        if not self._confirm(f"El archivo de «{bad['name']}» está dañado. ¿Volver a su última versión buena, del {when}? Las láminas "
                             "se quedan como están y el archivo dañado se guarda aparte."):
            return False
        try:
            SS.STORE.repair(self.cfg, bad["id"])
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo recuperar: {claro(e)}")
            return False
        return True

    def _check_approved(self) -> None:
        """Una aprobación solo vale para el dibujo que se aprobó."""
        if not self.doc:
            return
        names = CL.unseal_changed(self.cfg, self.doc)
        if names:
            self._changed("Quitar la aprobación")
            self._refresh_all()
            self._warn(("«" + "», «".join(names) + "» ha" + ("n" if len(names) > 1 else "")) + " cambiado después de aprobarse, así que ya no "
                       + ("están aprobadas" if len(names) > 1 else "está aprobada") + ". Revísala" + ("s" if len(names) > 1 else "")
                       + " y vuelve a aprobarla" + ("s." if len(names) > 1 else "."))

    def open_path(self, path: str) -> bool:
        """Abrir un .pfsignage (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc, whole = SS.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        self.open_project(doc["id"])
        if not whole:
            self._warn("Este archivo ha venido sin sus láminas: el dibujo de cada cara va en la carpeta «laminas», a su lado. Cópialo con toda "
                       "su carpeta y vuelve a abrirlo.")
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir proyecto", "", f"Proyectos de rotulación (*{SM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_project(self) -> None:
        if not self.doc:
            return
        self.save_now()
        self._set_doc(SS.STORE.duplicate(self.cfg, self.doc, clean=SM.clean_copy))

    def delete_project(self) -> None:
        if not self.doc:
            return
        if not self._confirm(f"¿Mover «{self.doc['name']}» a la papelera de SIGNAGE STUDIO? Se puede recuperar "
                             "desde el menú de proyectos. Las fotos enlazadas no se tocan."):
            return
        self.save_timer.stop()
        SS.STORE.save(self.cfg, self.doc, version=False)
        SS.STORE.delete(self.cfg, self.doc["id"])
        self.qs.remove("signage/last")
        self._set_doc(None)
        self.show_section("panel")

    def restore_deleted(self) -> None:
        items = SS.STORE.deleted_projects(self.cfg)
        if not items:
            self._warn("La papelera de SIGNAGE STUDIO está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar proyecto", "Proyecto eliminado:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            SS.STORE.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return
        self.open_project(r["id"])

    def save_version(self, label: str | None = None) -> None:
        if not self.doc:
            return
        if label is None:
            label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
            if not ok:
                return
        self.save_now()
        try:
            SS.snapshot(self.cfg, self.doc, label.strip())
        except OSError as e:
            self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
            return
        if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
            self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = SS.STORE.versions(self.cfg, self.doc["id"])
        if not vs:
            self._warn("Este proyecto todavía no tiene versiones guardadas.")
            return
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) + (f"  ·  {x['label']}" if x["label"]
                                                                                 else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        self.restore_version(vs[names.index(choice)]["path"])

    def restore_version(self, path: str) -> bool:
        """El proyecto y, si es una versión con nombre, sus láminas. Lo de ahora queda guardado como otra versión."""
        if self.gband.view is not None:
            self.close_face(go=False)
        self.save_now()
        try:
            SS.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
            doc, art = SS.restore_version(self.cfg, self.doc["id"], path)
            SS.STORE.save(self.cfg, doc)
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo volver a esa versión: {claro(e)}")
            return False
        self._icons.clear()
        self._set_doc(doc)
        self._check_approved()
        self.saved_lbl.setText("Has vuelto a esa versión, con sus láminas" if art else
                               "Has vuelto a esa versión. Las láminas son las de ahora: solo se guardan con las versiones que tienen nombre")
        return True

    # ------------------------------------------------------------------ cambios, deshacer, guardar
    def _changed(self, label: str, key: str | None = None) -> None:
        if self.doc is None or self.hist is None:
            return
        if self.hist.commit(self.doc, label, key):
            self.saved_lbl.setText("Cambios sin guardar…")
            self.save_timer.start()
        self._refresh_actions()

    def undo(self) -> None:
        if self.move3d.isVisible() and self.move3d.undo():
            return                                   # lo movido en la lámina va antes que lo del proyecto
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        if self.move3d.isVisible() and self.move3d.redo():
            return
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        keep = {"exports": self.doc["exports"], "renders": self.doc["renders"], "fid": self.doc["proposal"]["fid"]}       # lo que ya se guardó o se envió no se olvida
        self.doc.clear()
        self.doc.update(SM.normalize(doc))
        self.doc["exports"], self.doc["renders"], self.doc["proposal"]["fid"] = keep["exports"], keep["renders"], keep["fid"]
        self.save_timer.start()
        self._refresh_all()
        self._check_approved()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        try:
            SS.STORE.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            SS.STORE.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        if self.gband.view is not None:
            self.close_face(go=False)
        self.cars.stop()
        self.offer.release()
        self.review.release()
        self.save_now()
        self.look3d.release()
        self.move3d.release()
        if self._off is not None:
            self._off.close()
            self._off = None

    def release_view(self, env: str, view) -> None:
        """El Shell recoge la vista de Graphics prestada (al cambiar de entorno o desde «Volver a la lámina»)."""
        if self.gband.view is view:
            self._finish_face(view)
            self.gband.detach()
            self._refresh_design()

    # ------------------------------------------------------------------ proyecto
    def _rename(self) -> None:
        if self.doc and self.name.text().strip() and self.name.text().strip() != self.doc["name"]:
            self.doc["name"] = self.name.text().strip()[:120]
            self._changed("Renombrar")
            self._refresh_project()

    def _fill_brands(self) -> None:
        from brand_core import store as BS
        self.brand.blockSignals(True)
        self.brand.clear()
        self.brand.addItem("Sin marca", "")
        try:
            for s in BS.list_brands(self.cfg):
                self.brand.addItem(s.get("name") or "Marca sin nombre", s["id"])
        except OSError:
            pass
        i = self.brand.findData((self.doc or {}).get("brand", ""))
        self.brand.setCurrentIndex(max(0, i))
        self.brand.blockSignals(False)

    def _set_brand(self, bid: str) -> None:
        if self._loading or not self.doc or self.doc.get("brand", "") == (bid or ""):
            return
        self.doc["brand"] = bid or ""
        self._changed("Marca", "brand")

    def _set_client(self, key: str, value: str) -> None:
        if self._loading or not self.doc or self.doc["client"][key] == value:
            return
        self.doc["client"][key] = value
        self._changed("Cliente", "client")

    def _set_notes(self) -> None:
        if self._loading or not self.doc:
            return
        self.doc["notes"] = self.notes.toPlainText()
        self._changed("Notas", "notes")

    def set_status(self, status: str) -> None:
        if not self.doc or status == self.doc["status"]:
            return
        v = SM.active_variant(self.doc)
        if status == "approved" and (why := CL.why_not_approve(self.cfg, self.doc, v)):
            self._warn(why)                          # D-344
            self._refresh_project()
            return
        if status == "approved" and not self._confirm(
                f"Se aprobará la propuesta «{v['name']}» y quedará bloqueada: nada la cambiará sin desbloquearla. "
                "Se guarda además una versión del proyecto. ¿Seguir?"):
            self._refresh_project()
            return
        if status in ("production", "completed") and not any(x.get("approved") for x in self.doc["variants"]) and not self._confirm(
                f"Ninguna propuesta está aprobada. ¿Pasar el proyecto a «{SM.STATUSES[status]}» igualmente?"):
            self._refresh_project()
            return
        SM.set_status(self.doc, status)
        CL.seal(self.cfg, self.doc, v) if status == "approved" else None
        self._changed("Estado: " + SM.STATUSES[status])
        if status == "approved":
            self.save_now()
            SS.snapshot(self.cfg, self.doc, f"Aprobada: {v['name']}")
        self._refresh_all()

    def client_chose(self, vid: str) -> None:
        """El cliente ha elegido y tú lo has confirmado: esa propuesta queda aprobada y bloqueada."""
        name = SM.variant(self.doc, vid)["name"]
        SM.approve_variant(self.doc, vid, "Elegida por el cliente")
        CL.seal(self.cfg, self.doc, SM.variant(self.doc, vid))
        self._changed("Elegida por el cliente")
        self.save_now()
        SS.snapshot(self.cfg, self.doc, f"Aprobada: {name}")
        self._refresh_all()

    # ------------------------------------------------------------------ propuestas
    def _cur_variant(self) -> dict | None:
        it = self.variants.currentItem()
        return SM.variant(self.doc, it.data(Qt.UserRole)) if (self.doc and it) else None

    def _pick_variant(self, *_):
        v = self._cur_variant()
        if self._loading or v is None or v["id"] == self.doc["active_variant"]:
            return
        self.activate_variant(v["id"])

    def activate_variant(self, vid: str) -> None:
        """La propuesta con la que se trabaja: la misma en todas las páginas."""
        if not self.doc or SM.variant(self.doc, vid) is None or vid == self.doc["active_variant"]:
            return
        self.doc["active_variant"] = vid
        self._changed("Propuesta activa", "active_variant")
        self._refresh_project()
        self._refresh_design()
        self._refresh_page()

    def _variant_op(self, label: str, fn, *a) -> None:
        if not self.doc:
            return
        try:
            fn(self.doc, *a)
        except (ValueError, KeyError) as e:
            self._warn(claro(e).strip("'"))
            return
        self._changed(label)
        self._refresh_project()

    def add_variant(self, name: str = "") -> None:
        self._variant_op("Nueva propuesta", SM.add_variant, name)

    def duplicate_variant(self) -> None:
        v = self._cur_variant() or (SM.active_variant(self.doc) if self.doc else None)
        if not v or not self.doc:
            return
        try:
            new = SM.duplicate_variant(self.doc, v["id"])
            SH.duplicate(self.cfg, self.doc["id"], v, new)      # la lámina también (nunca pisa nada)
        except (ValueError, KeyError, OSError) as e:
            self._warn(claro(e).strip("'"))
            return
        self._changed("Duplicar propuesta")
        self._refresh_project()
        self._refresh_design()

    def rename_variant(self, name: str | None = None) -> None:
        v = self._cur_variant()
        if not v:
            return
        if name is None:
            name, ok = QInputDialog.getText(self, "Renombrar propuesta", "Nombre:", text=v["name"])
            if not ok:
                return
        self._variant_op("Renombrar propuesta", SM.rename_variant, v["id"], name)

    def remove_variant(self) -> None:
        v = self._cur_variant()
        if v and self._confirm(f"¿Eliminar la propuesta «{v['name']}»? Se puede deshacer con Ctrl+Z."):
            self._variant_op("Eliminar propuesta", SM.remove_variant, v["id"])

    def unlock_variant(self) -> None:
        v = self._cur_variant()
        if v and SM.is_locked(v) and self._confirm(
                f"¿Quitar la aprobación de «{v['name']}»? Queda anotado en el registro del proyecto."):
            self._variant_op("Desbloquear propuesta", SM.unlock_variant, v["id"])

    # ------------------------------------------------------------------ fotos de referencia
    def add_references(self, paths: list | None = None) -> None:
        if not self.doc:
            return
        if paths is None:
            paths, _ = QFileDialog.getOpenFileNames(self, "Fotos del vehículo", "", PHOTO_FILTER)
        bad = []
        for p in paths:
            try:
                SM.add_reference(self.doc, p)
            except ValueError as e:
                bad.append(f"{os.path.basename(p)}: {claro(e)}")
        if paths:
            self._changed("Añadir fotos")
            self._refresh_project()
        if bad:
            self._warn("No se añadieron:\n" + "\n".join(bad))

    def remove_reference(self) -> None:
        it = self.refs.currentItem()
        if self.doc and it:
            SM.remove_reference(self.doc, it.data(Qt.UserRole))
            self._changed("Quitar foto")
            self._refresh_project()

    def find_references(self, folder: str | None = None) -> int:
        """«Decir dónde están…»: la carpeta a la que se han movido las fotos del vehículo."""
        if not self.doc:
            return 0
        folder = folder or QFileDialog.getExistingDirectory(self, "¿Dónde están ahora?")
        if not folder:
            return 0
        n = SM.relink_references(self.doc, folder)
        if n:
            self._changed("Fotos encontradas")
        self._refresh_project()
        left = SM.lost_references(self.doc)
        if left:
            self._warn((f"He encontrado {n}. " if n else "") + "Ahí no están (o hay dos con el mismo nombre): " + ", ".join(left[:5])
                       + (f" y {len(left) - 5} más." if len(left) > 5 else "."))
        return n

    def _open_ref(self, it) -> None:
        rec = self.doc["assets"].get(it.data(Qt.UserRole)) if self.doc else None
        if rec and os.path.exists(rec["path"]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(rec["path"]))
        elif rec:
            self._warn(f"No se encuentra «{os.path.basename(rec['path'])}» en su sitio.")

    # ------------------------------------------------------------------ vehículo
    def reload_catalog(self) -> None:
        had = self._selected_vehicle()
        self.catalog.reload()
        self._fill_catalog()
        if had is not None:                                       # releer no pierde el que se estaba mirando
            for i in range(self.cat_tree.topLevelItemCount()):
                top = self.cat_tree.topLevelItem(i)
                for j in range(top.childCount()):
                    if top.child(j).data(0, Qt.UserRole) == had["id"]:
                        self.cat_tree.setCurrentItem(top.child(j))
        self._refresh_vehicle()
        self.saved_lbl.setText(f"Catálogo leído: {len(self.catalog.vehicles)} vehículos")

    def _fill_catalog(self) -> None:
        self.cat_tree.clear()
        groups = self.catalog.by_category()
        for cat, (cname, _) in C.CATEGORIES.items():
            vs = groups.get(cat, [])
            if not vs:
                continue
            top = QTreeWidgetItem([f"{cname}  ({len(vs)})"])
            top.setFlags(top.flags() & ~Qt.ItemIsSelectable)
            for v in vs:
                ch = QTreeWidgetItem([v["name"] + ("  · propio" if self.catalog.is_user(v["id"]) else "")])
                ch.setData(0, Qt.UserRole, v["id"])
                ch.setToolTip(0, C.category_label(v["category"], v["subcategory"]))
                top.addChild(ch)
            self.cat_tree.addTopLevelItem(top)
            top.setExpanded(True)
        n = len(self.catalog.vehicles)
        msg = []
        if not n:
            msg.append("El catálogo está vacío. Puedes añadir tus vehículos en «Carpeta de vehículos propios».")
        if self.catalog.errors:
            msg.append(f"⚠ {_n(len(self.catalog.errors), 'ficha no se pudo', 'fichas no se pudieron')} leer: " +
                       "; ".join(f"{os.path.basename(d)} ({e})" for d, e in self.catalog.errors[:3]))
        self.cat_empty.setText("\n".join(msg))
        self.cat_empty.setVisible(bool(msg))

    def _selected_vehicle(self) -> dict | None:
        it = self.cat_tree.currentItem()
        vid = it.data(0, Qt.UserRole) if it else None
        return self.catalog.get(vid) if vid else None

    def _show_vehicle(self) -> None:
        v = self._selected_vehicle()
        self.b_use.setEnabled(v is not None and self.doc is not None)
        if v is None:
            self.v_name.setText("")
            self.v_info.setText("Elige un vehículo del catálogo para ver su ficha.")
            self.v_warn.setText("")
            self.v_face.blockSignals(True)
            self.v_face.clear()
            self.v_face.blockSignals(False)
            self._draw_face()
            return
        self.v_name.setText(v["name"])
        dims = "<br>".join(f"{lab}: {_mm(v['dims_mm'][k])}" for k, lab in C.DIMS.items())
        faces = ", ".join(f"{C.FACES[f]}: {C.precision_label(C.face_precision(v, f))}" for f in C.FACES
                          if f in v["precision"]["faces"])
        rows = [C.category_label(v["category"], v["subcategory"]),
                f"Origen: {C.ORIGINS[v['origin']]}" + (f" · {v['maker']}" if v["maker"] else "")
                + (f" · {v['generation']}" if v["generation"] else ""),
                f"Precisión: <b>{C.precision_label(v['precision']['vehicle'])}</b>" + (f" ({faces})" if faces else ""),
                dims + (f"<br><i>Fuente de las medidas: {v['dims_source']}</i>" if v["dims_source"] else ""),
                f"Versión del modelo: {v['model_version']}"]
        lic = v["license"]
        if any(lic.values()) and v["origin"] != "parametric":       # los nuestros no tienen licencia que mirar
            rows.append("Licencia: " + " · ".join(x for x in (lic["name"], lic["author"], lic["source"]) if x))
        self.v_info.setText("<br><br>".join(rows))
        warn = C.problems(v)
        if not C.production_ready(v["precision"]["vehicle"]):
            warn.insert(0, "Modelo orientativo: sirve para diseñar y presentar; los archivos de producción saldrán "
                           "como prueba hasta medir el vehículo.")
        self.v_warn.setText("\n".join("⚠ " + w for w in warn))
        keep = self.v_face.currentData()
        self.v_face.blockSignals(True)
        self.v_face.clear()
        for f in C.FACES:
            if f in v["faces"]:
                self.v_face.addItem(C.FACES[f], f)
        i = self.v_face.findData(keep)
        self.v_face.setCurrentIndex(max(0, i))
        self.v_face.blockSignals(False)
        self._draw_face()

    def _draw_face(self) -> None:
        v, face = self._selected_vehicle(), self.v_face.currentData()
        ok = v is not None and face in (v or {}).get("faces", {})
        self.v_face.setVisible(ok)
        self.b_svg.setEnabled(ok)
        self.b_svg.setVisible(ok)
        if not ok:
            self.v_img.clear()
            self.v_panels.setText("" if v is None else "Este vehículo todavía no tiene geometría por caras.")
            return
        w = 1200 if face in ("left", "right") else 600
        im = SD.face_image(v, face, w)
        qi = QImage(im.data, im.shape[1], im.shape[0], im.strides[0], QImage.Format_ARGB32).copy()
        self.v_img.setPixmap(QPixmap.fromImage(qi))
        ps = [p for p in v["panels"].values() if p.get("face") == face]
        zones = [z for z in v["zones"] if z.get("face") == face]
        nz = {k: sum(1 for z in zones if z.get("kind") == k) for k in ("glass", "no_print", "obstacle")}
        self.v_panels.setText(
            f"{len(ps)} paneles · {coma(C.printable_area(v, face)):.2f} m² rotulables en esta cara "
            f"({coma(C.printable_area(v)):.2f} m² en todo el vehículo, sin descontar cristales ni zonas) · "
            f"{nz['glass']} cristales · {nz['no_print']} zonas no imprimibles · {nz['obstacle']} obstáculos\n"
            + ", ".join(p["name"] for p in ps))

    def to_render(self) -> bool:
        """La propuesta abierta, a RENDER (enlazada: si cambia aquí, allí avisa), con vuelta aquí."""
        var = SM.active_variant(self.doc) if self.doc else None
        if var is None or not self.doc["vehicle"]:
            self._warn("Elige antes un vehículo.")
            return False
        self.save_now()
        path = SS.STORE.path_of(self.cfg, self.doc["id"])
        return self.host.open_in("render", None, "ws:signage", True) and self.host.render.bring_item("vehicle", path, var["id"])

    def export_template(self, path: str | None = None) -> str | None:
        """Guarda la plantilla SVG a 1:1 de la cara elegida. Devuelve la ruta o None."""
        v, face = self._selected_vehicle(), self.v_face.currentData()
        if v is None or face not in v["faces"]:
            return None
        if path is None:
            if not self.ask:
                return None
            path, _ = QFileDialog.getSaveFileName(self, "Exportar plantilla", f"{v['id']}_{face}.svg", "SVG (*.svg)")
            if not path:
                return None
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(SD.face_svg(v, face))
        except OSError as e:
            self._warn(f"No se pudo guardar la plantilla: {e.strerror or e}")
            return None
        self.saved_lbl.setText(f"Exportado: {os.path.basename(path)}")
        if self.ask and not C.production_ready(C.face_precision(v, face)):
            QMessageBox.information(self, TITLE, "Plantilla orientativa guardada. Sirve para diseñar y presentar; "
                                                 "para imprimir o cortar hay que medir el vehículo real.")
        return path

    def use_vehicle(self) -> None:
        v = self._selected_vehicle()
        if not self.doc or v is None:
            return
        if self.doc["vehicle"] and self.doc["vehicle"]["id"] != v["id"] and not self._confirm(
                f"¿Cambiar el vehículo del proyecto por «{v['name']}»?"):
            return
        try:
            SM.set_vehicle(self.doc, v)
        except ValueError as e:
            self._warn(claro(e))
            return
        self._changed("Vehículo")
        self._refresh_all()

    # ------------------------------------------------------------------ diseño (lámina por cara)
    def _project_vehicle(self) -> dict | None:
        ref = self.doc["vehicle"] if self.doc else None
        return self.catalog.get(ref["id"]) if ref else None

    def _cur_face(self) -> str | None:
        it = self.d_faces.currentItem()
        return it.data(Qt.UserRole) if it else None

    def pick_face(self, face: str) -> None:
        for i in range(self.d_faces.count()):
            if self.d_faces.item(i).data(Qt.UserRole) == face:
                self.d_faces.setCurrentRow(i)

    def create_sheet(self) -> list[str]:
        v = self._project_vehicle()
        if not self.doc or v is None:
            self._warn("Elige antes el vehículo del proyecto.")
            return []
        var = SM.active_variant(self.doc)
        bad = SH.damaged(self.cfg, self.doc, var)
        if bad:
            return self._recover(var, v, bad)
        try:
            made = SH.create(self.cfg, self.doc, var, v)
        except (ValueError, OSError) as e:
            self._warn(claro(e))
            return []
        self._changed("Crear la lámina")
        self.save_now()
        self._refresh_project()
        self._refresh_design()
        return made

    def _recover(self, var: dict, v: dict, bad: list[str]) -> list[str]:
        said = []
        try:
            for f in bad:
                when = SH.recover_face(self.cfg, self.doc, var, v, f)
                said.append(f"«{C.FACES[f]}» vuelve a estar como el " + time.strftime("%d/%m/%Y a las %H:%M", time.localtime(when)) + ": mira si le falta algo."
                            if when else f"De «{C.FACES[f]}» no había ninguna copia: empieza vacía.")
        except (ValueError, OSError) as e:
            self._warn(claro(e))
        self._refresh_project()
        self._refresh_design()
        self._check_approved()
        if said:
            self._warn("\n".join(said) + "\nEl archivo dañado se ha guardado aparte.")
        return bad

    def find_photos(self, folder: str | None = None) -> int:
        """«Decir dónde están…»: la carpeta nueva de las fotos y los logos que no se encuentran."""
        if not self.doc:
            return 0
        lost = SH.lost(self.cfg, self.doc)
        folder = folder or QFileDialog.getExistingDirectory(self, "¿Dónde están ahora?")
        if not folder:
            return 0
        try:
            n = SH.relink(self.cfg, self.doc, folder)
        except OSError as e:
            self._warn(claro(e))
            return 0
        self._refresh_design()
        left = SH.lost(self.cfg, self.doc)
        if left:
            self._warn((f"He encontrado {n}. " if n else "") + "Ahí no están (o hay dos con el mismo nombre): "
                       + ", ".join(os.path.basename(p) for p in left[:5]) + (f" y {len(left) - 5} más." if len(left) > 5 else "."))
        else:
            self.saved_lbl.setText("Encontrada" if len(lost) == 1 else f"Encontradas las {len(lost)}")
        return n

    def _face_icon(self, face: str, v: dict, side: int = 120) -> QIcon:
        path = SH.face_path(self.cfg, self.doc["id"], SM.active_variant(self.doc)["id"], face)
        try:
            key = (path, os.path.getmtime(path), v.get("sha256"), side)
        except OSError:
            return QIcon()
        if key not in self._icons:
            try:
                d = SH.load_face(self.cfg, self.doc["id"], SM.active_variant(self.doc)["id"], face)
                self._icons[key] = QIcon(QPixmap.fromImage(SH.render_face(d, v, face, side / max(d["w"], d["h"]),
                                                                          cache=self.gcache)))
            except (OSError, ValueError, KeyError):
                return QIcon()
        return self._icons[key]

    def _from_panel(self, face: str) -> None:
        self.show_section("design")
        for i in range(self.d_faces.count()):
            if self.d_faces.item(i).data(Qt.UserRole) == face:
                self.d_faces.setCurrentRow(i)

    def _panel_faces(self, v: dict | None) -> None:
        """Las caras del vehículo en grande, en el Panel; las que tardan entran según están."""
        self.p_faces.clear()
        self._big = []
        for r in self._rows:
            it = QListWidgetItem(I.icon("vehicle", 64), r["name"])
            it.setData(WL.NOTE, f"{r['size_mm'][0]} × {r['size_mm'][1]} mm")
            it.setData(WL.TAG, "" if r["exists"] else "Sin crear")
            it.setData(Qt.UserRole, r["face"])
            self.p_faces.addItem(it)
            if r["exists"]:
                self._big.append((it, r["face"], v))
        QTimer.singleShot(0, self, self._next_face)

    def _next_face(self) -> None:
        if not self._big or self.doc is None:
            return
        it, face, v = self._big.pop(0)
        ic = self._face_icon(face, v, WL.SIDE)
        if not ic.isNull():
            it.setData(WL.PIC, ic.pixmap(ic.availableSizes()[0]))
        if self._big:
            QTimer.singleShot(5, self, self._next_face)

    def _refresh_design(self) -> None:
        v = self._project_vehicle() if self.doc else None
        var = SM.active_variant(self.doc) if self.doc else None
        cur = self._cur_face()
        self.d_faces.blockSignals(True)
        self.d_faces.clear()
        msg = ""
        if not self.doc:
            msg = "Abre o crea un proyecto."
        elif not self.doc["vehicle"]:
            msg = "Elige antes el vehículo del proyecto (sección Vehículo)."
        elif v is None:
            msg = "El vehículo del proyecto ya no está en el catálogo: vuelve a elegirlo."
        self._rows = SH.state(self.cfg, self.doc["id"], var, v) if not msg else []
        for r in self._rows:                                   # como en la revisión: un fondo o una franja pasa por donde pasa
            d = self._load(var, r["face"]) if r["hits"] else None
            keep = {e["id"] for e in SH.art_elements(d) if PL.matters(e, d) or SH._el_box(e)[2] - SH._el_box(e)[0] < 0.6 * d["w"]} if d else set()
            r["hits"], r["behind"] = [h for h in r["hits"] if h["element"] in keep], any(h["element"] not in keep for h in r["hits"])
        for r in self._rows:
            tag = "  · ⚠ dañada" if r["error"] else "" if r["exists"] else "  · sin crear"
            if r["stale"]:
                tag += "  · ⚠ plantilla antigua"
            if r["lost"]:
                tag += "  · ⚠ faltan fotos"
            if r["hits"]:
                tag += "  · ⚠ avisos"
            it = QListWidgetItem(f"{r['name']}{tag}\n{r['size_mm'][0]} × {r['size_mm'][1]} mm" + ("" if r["error"] else f" · {_things(r['art'])}"))
            it.setData(Qt.UserRole, r["face"])
            if r["exists"]:
                it.setIcon(self._face_icon(r["face"], v))
            self.d_faces.addItem(it)
            if r["face"] == cur:
                self.d_faces.setCurrentItem(it)
        if self.d_faces.count() and self.d_faces.currentRow() < 0:
            self.d_faces.setCurrentRow(0)
        self.d_faces.blockSignals(False)
        self._panel_faces(v)
        exists = any(r["exists"] for r in self._rows)
        missing = any(not r["exists"] for r in self._rows)
        locked = bool(var and SM.is_locked(var))
        if not msg and not exists:
            msg = (f"La propuesta «{var['name']}» se aprobó sin lámina. Para diseñarla, desbloquéala o duplícala en "
                   "«Proyecto».") if locked else (
                   f"La propuesta «{var['name']}» aún no tiene lámina. «Crear la lámina» prepara una cara por diseño, "
                   "con la plantilla del vehículo encima.")
        self.d_empty.setText(msg)
        self.d_empty.setVisible(bool(msg))
        bad = sum(bool(r["error"]) for r in self._rows)
        self.b_sheet.setText(("  Recuperar la cara dañada" if bad == 1 else "  Recuperar las caras dañadas") if bad else
                             "  Crear las caras que faltan" if exists else "  Crear la lámina")
        self.b_sheet.setEnabled(bool(self._rows) and (bool(bad) or missing and not locked))
        self.b_sheet.setToolTip("La propuesta está aprobada: duplícala para diseñar otra" if locked else "")
        self.b_proof.setEnabled(exists)
        self._show_face()

    def _row(self, face: str | None) -> dict | None:
        return next((r for r in getattr(self, "_rows", []) if r["face"] == face), None)

    def _show_face(self) -> None:
        r = self._row(self._cur_face())
        v = self._project_vehicle() if self.doc else None
        var = SM.active_variant(self.doc) if self.doc else None
        locked = bool(var and SM.is_locked(var))
        for b in (self.b_edit, self.b_sync, self.b_png):
            b.setEnabled(bool(r and r["exists"]))
        if r and locked:
            self.b_edit.setEnabled(False)
            self.b_sync.setEnabled(False)
        self.b_edit.setToolTip("La propuesta está aprobada: duplícala para cambiarla" if locked else
                               "Abre la cara en Graphics, aquí mismo, con la plantilla del vehículo")
        if r is None:
            self.d_name.setText("")
            self.d_info.setText("")
            self.d_warn.setText("")
            self.d_lost.say("")
            self.d_img.clear()
            return
        n = len(r["lost"])
        self.d_lost.say("" if not n else f"No se encuentra «{os.path.basename(r['lost'][0])}»" if n == 1 else f"No se encuentran {n} fotos de esta cara",
                        "Se ha movido o borrado. Mientras falte, esta cara no sale entera.")
        self.d_name.setText(r["name"])
        self.d_info.setText(f"{r['size_mm'][0]} × {r['size_mm'][1]} mm · {C.precision_label(r['precision'])} · "
                            f"{_things(r['art'])} de arte")
        warn = []
        if r["error"]:
            warn.append(r["error"])
        elif not r["exists"]:
            warn.append("Esta cara aún no tiene diseño.")
        if r["stale"]:
            warn.append("La plantilla es de otra versión del vehículo: «Rehacer la plantilla» la pone al día sin mover "
                        "el arte.")
        if r["hits"]:
            warn.append(SH.hits_text(r["hits"]))
        if r["behind"]:
            self.d_info.setText(self.d_info.text() + " · El fondo o las franjas pasan por cristales o ruedas: es lo normal")
        self.d_warn.setText("\n".join(warn))
        self.d_img.clear()
        if r["exists"] and v is not None:
            try:
                d = SH.load_face(self.cfg, self.doc["id"], var["id"], r["face"])
                k = 1200 / max(1.0, d["w"], d["h"])
                self.d_img.setPixmap(QPixmap.fromImage(SH.render_face(d, v, r["face"], k, cache=self.gcache)))
            except (OSError, ValueError, KeyError) as e:
                self.d_warn.setText(f"No se pudo leer la cara: {claro(e)}")

    def sync_face(self, face: str | None = None) -> bool:
        face = face or self._cur_face()
        v = self._project_vehicle()
        if not self.doc or not face or v is None:
            return False
        var = SM.active_variant(self.doc)
        if SM.is_locked(var):
            self._warn("La propuesta está aprobada: duplícala para cambiarla.")
            return False
        d = self._load(var, face)
        if d is None:
            return False
        changed = SH.sync(d, v, face)
        SH.save_face(self.cfg, self.doc["id"], var["id"], d)
        self._refresh_design()
        return changed

    def _load(self, var: dict, face: str) -> dict | None:
        """La cara, o None (y se dice) si no se puede leer."""
        try:
            return SH.load_face(self.cfg, self.doc["id"], var["id"], face)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return None

    # Graphics prestado: guarda en la carpeta de la lámina mientras dura el préstamo y luego vuelve a lo suyo
    def open_face(self, face: str | None = None) -> bool:
        face = face or self._cur_face()
        v = self._project_vehicle()
        if not self.doc or not face or v is None:
            return False
        var = SM.active_variant(self.doc)
        if SM.is_locked(var):
            self._warn("La propuesta está aprobada: duplícala para cambiarla.")
            return False
        if face in SH.damaged(self.cfg, self.doc, var):
            self._warn(f"La lámina «{C.FACES[face]}» está dañada: recupérala antes en Diseño.")
            return False
        SH.keep_copy(self.cfg, self.doc["id"], var["id"], face)
        if self.gband.view is not None:                       # cambiar de cara sin devolver la vista
            view = self.gband.view
            view.save_now()
        else:
            borrow = getattr(self.host, "borrow_view", None)
            view = borrow("graphics", self) if borrow else None
            if view is None:
                return False   # sin Shell (pruebas) o sin Graphics
            self.save_now()
            view.save_timer.stop()
            view.save_now()                                    # lo que Graphics tenía, en su sitio
            stack = getattr(view, "root_stack", None)
            self._g_prev = (view.ddir, view.d, stack.currentWidget() if stack is not None else None)
            self.gband.attach(view)
        d = SH.load_face(self.cfg, self.doc["id"], var["id"], face)
        if d is None:
            d = SH.new_face_design(v, face, var)
        SH.sync(d, v, face)
        view.ddir = SH.sheet_dir(self.cfg, self.doc["id"], var["id"])
        os.makedirs(view.ddir, exist_ok=True)
        view._last = ""                                        # no volver a guardar lo anterior en esta carpeta
        view.load_design(d)
        if hasattr(view, "open_editor"):
            view.open_editor()                                 # el lienzo, no el inicio de Graphics
        SH.save_face(self.cfg, self.doc["id"], var["id"], view.d)
        if hasattr(view, "refresh_mine"):
            view.refresh_mine()
        self._editing = face
        name = v["faces"][face].get("name") or C.FACES[face]
        self.gband.set_text(name, "  ·  ".join(x for x in (self.doc["name"], var["name"],
                                                           f"{d['w']:.0f} × {d['h']:.0f} mm a tamaño real",
                                                           C.precision_label(C.face_precision(v, face))) if x))
        self.g_face.blockSignals(True)
        self.g_face.clear()
        for f in SH.faces_of(v):
            self.g_face.addItem(v["faces"][f].get("name") or C.FACES[f], f)
        self.g_face.setCurrentIndex(max(0, self.g_face.findData(face)))
        self.g_face.blockSignals(False)
        if not var.get("sheet"):
            var["sheet"] = var["id"]
            self._changed("Crear la lámina")
        self.frame.go("graphics")
        return True

    def _finish_face(self, view) -> None:
        """Guarda la cara en la lámina y devuelve a Graphics su carpeta y el diseño que tenía."""
        view.save_now()
        view.save_timer.stop()
        if self._g_prev is not None:
            ddir, prev, screen = self._g_prev
            view.ddir = ddir
            view._last = ""
            view.load_design(prev)
            if screen is not None:
                view.root_stack.setCurrentWidget(screen)
            if hasattr(view, "refresh_mine"):
                view.refresh_mine()
        self._g_prev = None
        self._editing = None

    def close_face(self, go: bool = True) -> None:
        if self.gband.view is not None and hasattr(self.host, "return_views"):
            self.host.return_views()
        elif self.gband.view is not None:
            view = self.gband.view
            self._finish_face(view)
            self.gband.detach()
            self._refresh_design()
        if go:
            self.show_section("design")

    def _pages(self) -> list:
        v = self._project_vehicle()
        var = SM.active_variant(self.doc)
        out = []
        for f in SH.faces_of(v):
            d = SH.load_face(self.cfg, self.doc["id"], var["id"], f)
            if d is not None:
                out.append((d, f))
        return out

    def export_proof(self, path: str | None = None, scale: int = 10) -> str | None:
        if self.gband.view is not None:
            self.gband.view.save_now()
        if self.doc and self._project_vehicle() is not None and (bad := SH.damaged(self.cfg, self.doc, SM.active_variant(self.doc))):
            self._warn(f"La lámina «{C.FACES[bad[0]]}» está dañada: recupérala antes en Diseño.")
            return None
        if not self.doc or self._project_vehicle() is None or not self._pages():
            self._warn("Todavía no hay nada que exportar: elige el vehículo del proyecto y crea la lámina en Diseño."
                       if self.doc else "Abre o crea antes un proyecto.")
            return None
        lost = sorted({os.path.basename(p) for d, _f in self._pages() for p in SH.lost_images(d)})
        if lost and not self._confirm("No se encuentra" + ("n " if len(lost) > 1 else " ") + ", ".join(f"«{n}»" for n in lost[:5])
                                      + ": la prueba saldrá sin " + ("ellas" if len(lost) > 1 else "ella") + ". ¿Guardarla igualmente?"):
            return None
        var = SM.active_variant(self.doc)
        if path is None:
            if not self.ask:
                return None
            path, _ = QFileDialog.getSaveFileName(self, "Exportar prueba", f"{self.doc['name']} - {var['name']}.pdf",
                                                  "PDF (*.pdf)")
            if not path:
                return None
        try:
            SH.export_proof_pdf(self._pages(), self._project_vehicle(), path, scale,
                                f"{self.doc['name']} · {var['name']}")
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo exportar: {claro(e)}")
            return None
        self.saved_lbl.setText(f"Exportado: {os.path.basename(path)}" + (f" · sin {len(lost)} que no se encuentra" + ("n" if len(lost) > 1 else "") if lost else ""))
        return path

    def export_face_png(self, path: str | None = None, face: str | None = None) -> str | None:
        face = face or self._cur_face()
        v = self._project_vehicle()
        if not self.doc or not face or v is None:
            return None
        var = SM.active_variant(self.doc)
        d = self._load(var, face)
        if d is None:
            return None
        if path is None:
            if not self.ask:
                return None
            path, _ = QFileDialog.getSaveFileName(self, "Exportar PNG", f"{var['name']} - {face}.png", "PNG (*.png)")
            if not path:
                return None
        try:
            out = SH.export_face_png(d, v, face, path)
            self.saved_lbl.setText(f"Exportado: {os.path.basename(path)}")
            return out
        except OSError as e:
            self._warn(claro(e))
            return None

    def export(self) -> None:
        """«Exportar» del carril: la prueba en PDF de la lámina de la propuesta activa."""
        if self.gband.view is not None and callable(getattr(self.gband.view, "export", None)):
            self.gband.view.export()
        else:
            self.export_proof()

    # ------------------------------------------------------------------ producción
    def _set_profile(self, pid: str) -> None:
        if self._loading or not self.doc or self.doc["production"]["profile"] == pid:
            return
        self.doc["production"]["profile"] = pid
        has = self.profiles.get(pid).get("panels") or {}                     # lo que ese taller ya dice manda sobre lo que hubiera escrito a mano
        SM.set_tiling(self.doc, **{k: None for k in ("roll_mm", "overlap_mm", "excess_mm") if has.get(k)})
        self._changed("Perfil del taller")

    # ------------------------------------------------------------------ refresco
    def _refresh_all(self) -> None:
        has = self.doc is not None
        self.name.setEnabled(has)
        self.name.setText(self.doc["name"] if has else "")
        self.saved_lbl.setText("")
        self._refresh_project()
        self._fill_projects()
        self._refresh_vehicle()
        self._refresh_design()
        self._refresh_actions()
        self._refresh_page()

    def _refresh_page(self) -> None:
        """Las páginas del 3D y del taller se ponen al día al verlas."""
        page = self.current_page()
        if isinstance(page, PK.WorkPage):
            page.refresh()

    def current_page(self) -> QWidget:
        page = self.frame.pages.currentWidget()
        return page.currentWidget() if isinstance(page, PK.Group) else page

    def offscreen(self):
        """El pintor sin ventana de las imágenes que se guardan o se envían; uno para todo el espacio."""
        if self._off is None:
            from render3d import pbr
            self._off = pbr.SceneOffscreen()
        if not self._off.ok:
            raise RuntimeError("este equipo no puede pintar en 3D (hace falta OpenGL 3.3)")
        return self._off

    def _refresh_actions(self) -> None:
        mv = self.move3d if self.move3d.isVisible() else None
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo() or mv and mv.past))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo() or mv and mv.future))

    def _refresh_project(self) -> None:
        has = self.doc is not None
        self.p_form.setVisible(has)
        self.p_empty.setVisible(not has)
        self.p_faces.setVisible(has)
        self.p_none.setVisible(not has)
        VK.clear_layout(self.steps_row)
        if not has:
            self.p_title.setText(TITLE)
            self.p_summary.setText("")
            self.p_warn.setText("")
            return
        self._loading = True
        self.p_title.setText("El encargo")
        for i, step in enumerate(SM.pipeline(self.doc)):
            if i:
                self.steps_row.addWidget(_label("›", "stepLine"))
            b = QPushButton(("✓ " if step["state"] == "done" else "") + step["label"])
            b.setObjectName({"done": "stepDone", "next": "stepNext"}.get(step["state"], "step"))
            b.setEnabled(step["state"] != "unavailable")
            b.setToolTip(step["detail"] if step["state"] != "unavailable"
                         else "Todavía no está en esta versión de SIGNAGE STUDIO")
            if key := {"preview": "look3d", "layout": "production", "production": "review"}.get(step["key"], step["key"]):
                b.clicked.connect(lambda _=False, k=key: self.show_section(k))
            self.steps_row.addWidget(b)
        self.steps_row.addStretch(1)
        s = SM.summary(self.doc)
        parts = [SM.STATUSES[s["status"]], s["vehicle"] or "sin vehículo", _n(s["variants"], "propuesta", "propuestas"),
                 _n(s["references"], "foto", "fotos")]
        if s["broken_links"]:
            parts.append(f"⚠ {_n(s['broken_links'], 'foto cambiada o perdida', 'fotos cambiadas o perdidas')}")
        self.p_summary.setText("  ·  ".join(parts))
        self.p_warn.setText(C.check_ref(self.doc["vehicle"], self.catalog))
        self.status.setCurrentIndex(max(0, self.status.findData(self.doc["status"])))
        if not self.client.hasFocus():
            self.client.setText(self.doc["client"]["name"])
        if not self.client_ref.hasFocus():
            self.client_ref.setText(self.doc["client"]["ref"])
        self._fill_brands()
        if self.notes.toPlainText() != self.doc["notes"]:
            self.notes.setPlainText(self.doc["notes"])
        self.variants.clear()
        for v in self.doc["variants"]:
            it = QListWidgetItem(("🔒 " if SM.is_locked(v) else "") + v["name"])
            it.setData(Qt.UserRole, v["id"])
            self.variants.addItem(it)
            if v["id"] == self.doc["active_variant"]:
                self.variants.setCurrentItem(it)
        lost = SM.lost_references(self.doc)
        self.refs_lost.say("" if not lost else "No se encuentra " + (f"«{lost[0]}»." if len(lost) == 1 else f"{len(lost)} fotos."))
        self.refs.clear()
        links = SM.links(self.doc)
        for aid in self.doc["references"]:
            rec = self.doc["assets"][aid]
            st = links.get(aid, "ok")
            it = QListWidgetItem(("⚠ " if st != "ok" else "") + rec["name"])
            it.setData(Qt.UserRole, aid)
            it.setToolTip(rec["path"] + ("\n" + LINK_TEXT[st] if st != "ok" else ""))
            self.refs.addItem(it)
        self._refresh_variant_state()
        self._loading = False

    def _refresh_variant_state(self) -> None:
        v = SM.active_variant(self.doc) if self.doc else None
        locked = bool(v and SM.is_locked(v))
        self.b_unlock.setVisible(locked)
        design = bool(v) and CL.has_design(self.cfg, self.doc, v)              # la plantilla del vehículo no cuenta (D-344)
        self.v_lock.setText(
            f"🔒 «{v['name']}» está aprobada ({time.strftime('%d/%m/%Y', time.localtime(v['approved']['when']))}): "
            "duplícala para seguir probando sin tocarla." + ("" if design else " Se aprobó sin ningún diseño puesto: no hay nada que enseñar ni que fabricar.")
            if locked else "")
        self.b_approve.setVisible(bool(v) and not locked)
        self.b_approve.setText("Aprobar" if design else "Falta el diseño ›")
        self.b_approve.setToolTip("Queda bloqueada, para que se fabrique lo aprobado" if design else "Sin ningún diseño no se puede aprobar. Te lleva a Diseño.")

    def _approve(self) -> None:
        if self.doc and CL.has_design(self.cfg, self.doc, SM.active_variant(self.doc)):
            if self.doc["status"] == "approved":                        # el proyecto ya estaba aprobado con otra propuesta
                SM.set_status(self.doc, "client_review")
            self.set_status("approved")
        elif self.doc:
            self.show_section("design")

    def _fill_projects(self) -> None:
        self.proj_list.clear()
        for x in SS.STORE.damaged(self.cfg):
            it = QListWidgetItem(f"⚠ {x['name'] or 'Proyecto sin nombre'} · dañado\n" + ("Ábrelo para recuperar su última versión" if x["when"] else
                                                                                       "Sin versiones guardadas"))
            it.setData(Qt.UserRole, x["id"])
            self.proj_list.addItem(it)
        for p in SS.STORE.list_projects(self.cfg):
            when = time.strftime("%d/%m/%Y", time.localtime(p["modified"]))
            extra = " · ".join(x for x in (p.get("client"), p.get("vehicle")) if x)
            it = QListWidgetItem(f"{p['name']}" + (f" · {extra}" if extra else "") +
                                 f"\n{SM.STATUSES.get(p.get('status'), '')} · {when}")
            it.setData(Qt.UserRole, p["id"])
            if self.doc and p["id"] == self.doc["id"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.proj_list.addItem(it)

    def _pick_own_vehicle(self) -> None:
        """Sin nada elegido en el catálogo, la ficha enseña el vehículo del proyecto."""
        vid = self.doc["vehicle"]["id"] if self.doc and self.doc["vehicle"] else None
        if vid is None or self._selected_vehicle() is not None:
            return
        for i in range(self.cat_tree.topLevelItemCount()):
            top = self.cat_tree.topLevelItem(i)
            for j in range(top.childCount()):
                if top.child(j).data(0, Qt.UserRole) == vid:
                    self.cat_tree.setCurrentItem(top.child(j))

    def _refresh_vehicle(self) -> None:
        self._pick_own_vehicle()
        if not self.doc:
            self.v_current.setText("Abre o crea un proyecto para elegir su vehículo.")
        elif not self.doc["vehicle"]:
            self.v_current.setText("Sin vehículo todavía.")
        else:
            ref = self.doc["vehicle"]
            warn = C.check_ref(ref, self.catalog)
            self.v_current.setText(f"{ref['name']} · versión {ref['model_version']} · "
                                   f"{C.precision_label(ref['precision'])}" + (f"\n⚠ {warn}" if warn else ""))
        self._show_vehicle()
