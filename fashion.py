"""FASHION: estudio de diseño de prendas (fase 1: catálogo, visor 3D, color y materiales, proyectos).

Distribución:
- Arriba: el proyecto (nombre, abrir, versiones), deshacer y rehacer, la vista y «Guardar imagen».
- A la izquierda: las prendas del proyecto y el catálogo, con miniaturas renderizadas de cada modelo.
- En el centro: el visor 3D y sus controles de cámara y luz.
- A la derecha: la prenda (talla y medidas), a qué se aplica (toda la prenda o una pieza), color, material,
  simulación visual y especificación orientativa del tejido.
- Abajo: piezas (con su superficie y margen de costura), costuras comprobadas e historial.

Los motores no dependen de Qt (`fashion_garments`, `fashion_pattern`, `fashion_mesh`, `fashion_materials` y
`fashion_doc`). El pintor 3D está en `fashion_gl`. Las mallas se generan en un hilo y se guardan en caché por
modelo y talla.
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QApplication, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFontComboBox, QPlainTextEdit,
                               QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QSizePolicy, QSlider, QSplitter, QStackedWidget, QTabWidget, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

import fashion_canvas as FC
import fashion_design as DZ
import fashion_doc as FD
import fashion_garments as FG
import fashion_kit_ui as KU
import fashion_gl as FGL
import fashion_materials as MA
import fashion_mesh as FM
import fashion_sim as FS
import icons as I
from save_timer import SaveTimer
import theme as T
import ui as UI
from flow_history import History
from textos import claro, coma

QSS = f"""
QFrame#fashBar {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QFrame#fashPanel {{ background: {T.SURFACE}; }}
QFrame#fashCam {{ background: {T.CHROME}; border-top: 1px solid {T.LINE}; }}
QLineEdit#fashName {{ background: transparent; border: 1px solid transparent; font-size: 10.5pt; font-weight: 600;
                      color: {T.TEXT_STRONG}; padding: 3px 6px; }}
QLineEdit#fashName:hover, QLineEdit#fashName:focus {{ border: 1px solid {T.LINE}; background: {T.SURFACE_2}; }}
QListWidget#fashList, QTreeWidget#fashTree {{ background: transparent; border: none; }}
QListWidget#fashList::item {{ padding: 4px; border-radius: 6px; }}
QListWidget#fashList::item:selected {{ background: rgba(245, 13, 138, 0.18); color: {T.TEXT_STRONG}; }}
QListWidget#fashCatalog {{ background: transparent; border: none; }}
QListWidget#fashCatalog::item {{ border-radius: 8px; padding: 4px; color: {T.TEXT}; }}
QListWidget#fashCatalog::item:selected {{ background: rgba(245, 13, 138, 0.18); }}
QWidget#fashCenter, QLabel#fashHint {{ background: {T.CHROME}; }}
QLabel#fashHint {{ color: {T.FAINT}; font-size: 8pt; padding: 2px 10px; }}
QTabWidget#fashTabs, QTabWidget#fashTabs QTabBar {{ background: {T.SURFACE}; }}
QTabWidget#fashTabs::pane {{ background: {T.SURFACE}; border: none; border-top: 1px solid {T.LINE}; }}
QTabWidget#fashTabs QTabBar::tab {{ background: transparent; color: {T.MUTED}; padding: 5px 12px; border: none; }}
QTabWidget#fashTabs QTabBar::tab:selected {{ color: {T.TEXT_STRONG}; border-bottom: 2px solid {T.ACCENT}; }}
QTreeWidget#fashTree {{ background: {T.SURFACE}; color: {T.TEXT}; alternate-background-color: {T.SURFACE_2}; }}
QTreeWidget#fashTree::item:selected {{ background: rgba(245, 13, 138, 0.18); color: {T.TEXT_STRONG}; }}
QTreeWidget#fashTree QHeaderView::section, QHeaderView::section {{ background: {T.SURFACE}; color: {T.MUTED};
    border: none; border-bottom: 1px solid {T.LINE}; padding: 4px 6px; }}
QLabel#fashField {{ color: {T.MUTED}; font-size: 8pt; }}
QLabel#fashNote {{ color: {T.FAINT}; font-size: 8pt; }}
QToolButton#swatch {{ border: 1px solid {T.LINE}; border-radius: 11px; }}
QToolButton#swatch:checked {{ border: 2px solid {T.ACCENT}; }}
"""

THUMB = QSize(132, 160)
NEED_GARMENT = "Añade antes una prenda al proyecto: elige una del catálogo y pulsa «Añadir al proyecto»"
NEED_ART = "Elige antes un arte de la prenda (una imagen, un texto, una forma…) en el patrón o en la lista de capas"


def _btn(text: str, kind: str = "ghost", tip: str = "", icon: str | None = None) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if icon:
        b.setIcon(I.icon(icon, 16))
    return b


def _field(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("fashField")
    return lab


class _Closing(Exception):
    """La ventana se cierra: la caída en marcha se deja."""


class _Loader(QObject):
    done = Signal(object, object)       # (clave, malla o Exception)
    progress = Signal(object, float)    # (clave, 0..1) mientras la tela cae sobre el cuerpo


class ProjectsDialog(QDialog):
    """Abrir, duplicar, eliminar (a la papelera de FASHION) y recuperar proyectos."""

    def __init__(self, parent, cfg_dir: str, current: str | None):
        super().__init__(parent)
        self.setWindowTitle("Proyectos de FASHION")
        self.resize(560, 460)
        self.cfg = cfg_dir
        self.choice = None
        v = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.lst = QListWidget()
        self.trash = QListWidget()
        self.tabs.addTab(self.lst, "Proyectos")
        self.tabs.addTab(self.trash, "Eliminados")
        v.addWidget(self.tabs, 1)
        row = QHBoxLayout()
        self.b_open = _btn("Abrir", "primary")
        self.b_dup = _btn("Duplicar")
        self.b_del = _btn("Eliminar")
        self.b_rest = _btn("Recuperar")
        for b in (self.b_open, self.b_dup, self.b_del, self.b_rest):
            row.addWidget(b)
        row.addStretch(1)
        b_close = _btn("Cerrar")
        row.addWidget(b_close)
        v.addLayout(row)
        self.b_open.clicked.connect(self._open)
        self.lst.itemDoubleClicked.connect(lambda *_: self._open())
        self.b_dup.clicked.connect(self._dup)
        self.b_del.clicked.connect(self._del)
        self.b_rest.clicked.connect(self._restore)
        b_close.clicked.connect(self.reject)
        self.tabs.currentChanged.connect(self._tabs)
        self.lst.itemSelectionChanged.connect(self._on)
        self.trash.itemSelectionChanged.connect(self._on)
        self.current = current
        self.fill()
        self._tabs(0)

    def _on(self):
        """Sin ninguno elegido, los botones no pueden hacer nada: apagados."""
        for b in (self.b_open, self.b_dup, self.b_del):
            b.setEnabled(bool(self.lst.selectedItems()))
        self.b_rest.setEnabled(bool(self.trash.selectedItems()))

    def _tabs(self, i):
        for b in (self.b_open, self.b_dup, self.b_del):
            b.setVisible(i == 0)
        self.b_rest.setVisible(i == 1)

    def fill(self):
        self.lst.clear()
        for r in FD.list_projects(self.cfg):
            when = time.strftime("%d/%m/%Y %H:%M", time.localtime(r["modified"]))
            it = QListWidgetItem(f"{r['name']}\n{r['garments']} prendas · {when}" +
                                 ("  · abierto" if r["id"] == self.current else ""))
            it.setData(Qt.UserRole, r["id"])
            self.lst.addItem(it)
        self.trash.clear()
        for r in FD.deleted_projects(self.cfg):
            when = time.strftime("%d/%m/%Y %H:%M", time.localtime(r["deleted"]))
            it = QListWidgetItem(f"{r['name']}\neliminado el {when}")
            it.setData(Qt.UserRole, r["id"])
            self.trash.addItem(it)
        self._on()

    def _sel(self, lst):
        it = next(iter(lst.selectedItems()), None)
        return it.data(Qt.UserRole) if it else None

    def _open(self):
        pid = self._sel(self.lst)
        if pid:
            self.choice = pid
            self.accept()

    def _dup(self):
        pid = self._sel(self.lst)
        if pid:
            try:
                doc, _ = FD.load(self.cfg, pid)
                FD.duplicate_project(self.cfg, doc)
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "FASHION", claro(e))
            self.fill()

    def _del(self):
        pid = self._sel(self.lst)
        if not pid:
            return
        if pid == self.current:
            QMessageBox.information(self, "FASHION", "Ese proyecto está abierto. Abre otro antes de eliminarlo.")
            return
        FD.delete_project(self.cfg, pid)
        self.fill()

    def _restore(self):
        pid = self._sel(self.trash)
        if pid:
            try:
                FD.restore_deleted(self.cfg, pid)
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "FASHION", claro(e))
            self.fill()
            self.tabs.setCurrentIndex(0)


class VersionsDialog(QDialog):
    def __init__(self, parent, cfg_dir: str, doc: dict):
        super().__init__(parent)
        self.setWindowTitle("Versiones del proyecto")
        self.resize(460, 420)
        self.path = None
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Las versiones se guardan solas cada 5 minutos con cambios, y con nombre cuando tú lo pides.\n"
                           "Al restaurar, lo actual se puede recuperar con Deshacer."))
        self.lst = QListWidget()
        for r in FD.versions(cfg_dir, doc["id"]):
            when = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(r["time"]))
            it = QListWidgetItem(f"{r['label'] or 'Automática'} · {when} · {r['garments']} prendas")
            it.setData(Qt.UserRole, r["path"])
            self.lst.addItem(it)
        v.addWidget(self.lst, 1)
        bb = QDialogButtonBox()
        self.b_ok = bb.addButton("Restaurar", QDialogButtonBox.AcceptRole)
        bb.addButton("Cancelar", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        self.lst.itemDoubleClicked.connect(lambda *_: self._ok())
        self.b_ok.setEnabled(False)            # hasta elegir una
        self.lst.itemSelectionChanged.connect(lambda: self.b_ok.setEnabled(bool(self.lst.selectedItems())))
        v.addWidget(bb)

    def _ok(self):
        it = self.lst.currentItem()
        if it:
            self.path = it.data(Qt.UserRole)
            self.accept()


class GroupedHistory(History):
    """El historial de Flow, más «hold»: mientras se sigue escribiendo en el mismo campo (o moviendo con las flechas),
    los pasos con su `key` se funden en uno aunque pase más de `merge_s` entre tecla y tecla. `hold` lo pone la vista
    al cambiar un campo con el foco y lo quita cuando el foco se va a otro sitio."""

    def __init__(self, doc: dict, **kw):
        super().__init__(doc, **kw)
        self.hold: str | None = None

    @staticmethod
    def core(doc: dict) -> dict:
        """Lo que cuenta como cambio: ni la cámara, ni qué prenda se mira, ni la hora de guardado."""
        return dict({k: x for k, x in doc.items() if k not in ("active", "modified")},
                    garments=[{k: x for k, x in g.items() if k != "view"} for g in doc.get("garments", [])])

    def commit(self, doc: dict, label: str, key: str | None = None) -> bool:
        if self.core(doc) == self.core(json.loads(self.cur)):
            return False                         # nada que deshacer: tampoco se pierde lo que se podía rehacer
        if key and key == self.hold and key == self._last_key and self.undo_stack:
            self._last_t = time.monotonic()      # sigue dentro de la ventana de fundir
        return super().commit(doc, label, key)

    def undo(self):
        self.hold = None
        return super().undo()

    def redo(self):
        self.hold = None
        return super().redo()


class FashionView(QWidget):
    garmentNeeded = Signal()            # se ha pedido algo sin ninguna prenda (la ventana enseña el catálogo)

    def __init__(self, cfg_dir: str):
        super().__init__()
        self.cfg = cfg_dir
        self.setStyleSheet(QSS)
        self.cat = FG.catalog(cfg_dir)
        self.doc: dict | None = None
        self.hist: GroupedHistory | None = None
        self.meshes: dict = {}
        QApplication.instance().focusChanged.connect(self._focus_moved)
        self.manns: dict = {}
        self.loading: set = set()
        self.scope: str | None = None      # None = toda la prenda; si no, id de pieza
        self.sel_layer: str | None = None  # capa de arte elegida (la de las asas y las propiedades)
        self.sel_multi: list[str] = []     # otras capas elegidas con ella (Ctrl/Mayús)
        self.view_mode = "split"           # "3d", "split" (patrón + 3D) o "2d"
        self._pieces_cache: dict = {}
        self._dirty_art: set = set()
        self.art_timer = QTimer(self, singleShot=True, interval=40, timeout=self._art_tick)
        self._building_ui = False
        self.gl_ok = True
        self.loader = _Loader()
        self.loader.done.connect(self._mesh_ready)
        self.loader.progress.connect(self._mesh_progress)
        self.drape_dir = os.path.join(FD.root(cfg_dir), "cache", "caida")
        self.thumbs_dir = os.path.join(FD.root(cfg_dir), "miniaturas")
        self._thumb_queue: list[str] = []
        self.save_timer = SaveTimer(self, 1200, self.save_now)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._topbar())
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._left())
        mid = QSplitter(Qt.Vertical)
        mid.addWidget(self._center())
        mid.addWidget(self._bottom())
        mid.setStretchFactor(0, 5)
        mid.setStretchFactor(1, 1)
        mid.setSizes([700, 190])
        split.addWidget(mid)
        split.addWidget(self._right())
        split.setStretchFactor(1, 1)
        split.setSizes([240, 1000, 340])
        v.addWidget(split, 1)

        import actions.bind as AB      # las teclas, del perfil de atajos en vigor (Academy E1)
        for aid, fn in (("edit.undo", self.undo), ("edit.redo", self.redo), ("file.save_version", self.save_version)):
            for seq in AB.keys_for("fashion." + aid):
                QShortcut(QKeySequence(seq), self, fn, context=Qt.WidgetWithChildrenShortcut)
        self._fill_catalog()
        self.set_view_mode("split")
        QTimer.singleShot(0, self._open_last)
        import fashion_actions as FA      # Ctrl+K, recetas de Academy y «Hazlo por mí» (registro común)
        FA.attach(self)

    # ------------------------------------------------------------------ construcción de la interfaz
    def _topbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("fashBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(6)
        b_proj = UI.icon_button("folder", "Proyectos: nuevo, abrir, duplicar, eliminar y recuperar")
        b_proj.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b_proj)
        m.addAction(I.icon("plus", 16), "Nuevo proyecto", self.new_project)
        m.addAction(I.icon("folder", 16), "Abrir o recuperar…", self.open_projects)
        m.addAction("Duplicar este proyecto", self.duplicate_project)
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        m.addAction(I.icon("refresh", 16), "Versiones…", self.open_versions)
        b_proj.setMenu(m)
        b_proj.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        h.addWidget(b_proj)
        self.name = QLineEdit()
        self.name.setObjectName("fashName")
        self.name.setMinimumWidth(220)
        self.name.setToolTip("Nombre del proyecto")
        self.name.editingFinished.connect(self._rename_project)
        h.addWidget(self.name)
        self.saved_lbl = QLabel("")
        self.saved_lbl.setObjectName("fashNote")
        h.addWidget(self.saved_lbl)
        h.addStretch(1)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Y)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo.clicked.connect(self.redo)
        h.addWidget(self.b_undo)
        h.addWidget(self.b_redo)
        b_view = _btn("Vista", "ghost", "Vistas, maniquí, sombras y fondo", "eye")
        mv = QMenu(b_view)
        for key, label in FGL.VIEW_NAMES:
            mv.addAction(label, lambda k=key: self.viewer.set_view(k))
        mv.addSeparator()
        self.a_mann = mv.addAction("Sobre maniquí")
        self.a_mann.setCheckable(True)
        self.a_mann.toggled.connect(lambda on: self._view_opt("mannequin", on))
        self.a_shadow = mv.addAction("Sombras")
        self.a_shadow.setCheckable(True)
        self.a_shadow.toggled.connect(lambda on: self._view_opt("shadows", on))
        mb = mv.addMenu("Fondo")
        mb.addSection("Escenas de estudio")
        for name in FGL.SCENES:
            mb.addAction(name, lambda n=name: self._view_opt("bg", n))
        mb.addSection("Lisos")
        for name in FGL.BACKGROUNDS:
            mb.addAction(name, lambda n=name: self._view_opt("bg", n))
        mg = mv.addMenu("Sombras de ambiente")
        for name in FGL.GOBOS:
            mg.addAction(name, lambda n=name: self._view_opt("gobo", n))
        b_view.setMenu(mv)
        h.addWidget(b_view)
        b_img = _btn("Guardar imagen…", "ghost", "La vista actual al doble o en 4K, o fotos de producto sobre blanco (PNG)",
                     "image")
        b_img.clicked.connect(self.save_image)
        h.addWidget(b_img)
        b_dtf = _btn("Enviar a DTF…", "ghost", "Las zonas con arte, a tamaño real, a un trabajo de DTF PRODUCTION",
                     "export")
        b_dtf.clicked.connect(self.send_to_dtf)
        h.addWidget(b_dtf)
        b_tp = _btn("Ficha técnica…", "ghost", "PDF para el taller: tela, colores, medidas y cada zona acotada, según la "
                    "técnica (DTF, serigrafía, bordado, sublimación)", "review")
        b_tp.clicked.connect(self.export_techpack)
        h.addWidget(b_tp)
        b_mob = _btn("Móvil", "ghost", "Llevar la prenda a PhootFlow Pro en el móvil y traer lo que cambies allí", "sync")
        mm = QMenu(b_mob)
        mm.addAction("Exportar la prenda para el móvil…", self.export_mobile)
        mm.addAction("Traer los cambios del móvil…", self.import_mobile)
        b_mob.setMenu(mm)
        h.addWidget(b_mob)
        return bar

    def _left(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("fashPanel")
        panel.setMinimumWidth(240)
        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        sec, sv = UI.section("En este proyecto")
        self.glist = QListWidget()
        self.glist.setObjectName("fashList")
        self.glist.setMaximumHeight(190)
        self.glist.currentItemChanged.connect(self._garment_clicked)
        self.glist.itemDoubleClicked.connect(lambda *_: self.rename_garment())
        sv.addWidget(self.glist)
        row = QHBoxLayout()
        for ic, tip, fn in (("dupes", "Variante: duplica la prenda para cambiar color, material o talla", self.variant),
                            ("pen", "Renombrar", self.rename_garment),
                            ("up", "Subir en la lista", lambda: self._move(-1)),
                            ("trash", "Quitar del proyecto", self.remove_garment)):
            b = UI.icon_button(ic, tip, size=16)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        sv.addLayout(row)
        v.addWidget(sec)
        sec2, sv2 = UI.section("Catálogo de prendas")
        self.catalog = QListWidget()
        self.catalog.setObjectName("fashCatalog")
        self.catalog.setViewMode(QListWidget.IconMode)
        self.catalog.setIconSize(THUMB)
        self.catalog.setGridSize(QSize(THUMB.width() + 14, THUMB.height() + 34))
        self.catalog.setResizeMode(QListWidget.Adjust)
        self.catalog.setMovement(QListWidget.Static)
        self.catalog.setWordWrap(True)
        self.catalog.setSelectionMode(QAbstractItemView.SingleSelection)
        self.catalog.itemDoubleClicked.connect(lambda it: self.add_from_catalog(it.data(Qt.UserRole)))
        sv2.addWidget(self.catalog, 1)
        b_add = _btn("Añadir al proyecto", "primary", "También con doble clic en la prenda", "plus")
        b_add.clicked.connect(lambda: self.catalog.currentItem() and
                              self.add_from_catalog(self.catalog.currentItem().data(Qt.UserRole)))
        sv2.addWidget(b_add)
        note = QLabel("Chaquetas, pantalones, gorras, bolsas y uniformes llegarán como nuevas definiciones de prenda.")
        note.setObjectName("fashNote")
        note.setWordWrap(True)
        sv2.addWidget(note)
        v.addWidget(sec2, 1)
        return panel

    def _center(self) -> QWidget:
        box = QWidget()
        box.setObjectName("fashCenter")
        box.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.stack = QStackedWidget()
        self.viewer = FGL.GarmentViewer()
        self.viewer.pieceClicked.connect(self._piece_clicked)
        self.viewer.glFailed.connect(self._gl_failed)
        self.viewer.cameraChanged.connect(self._camera_moved)
        self.empty = QLabel("Elige una prenda del catálogo y pulsa «Añadir al proyecto»\n(o haz doble clic en ella).")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("muted")
        self.busy = QLabel("Generando la prenda desde su patrón…")
        self.busy.setAlignment(Qt.AlignCenter)
        self.busy.setObjectName("muted")
        self.nogl = QLabel("")
        self.nogl.setAlignment(Qt.AlignCenter)
        self.nogl.setWordWrap(True)
        for w in (self.viewer, self.empty, self.busy, self.nogl):
            self.stack.addWidget(w)
        self.viewer.art_hit = self._art_hit_3d
        self.viewer.artDragged.connect(self._art_dragged_3d)
        self.canvas = FC.PatternCanvas()
        self.canvas.layerSelected.connect(self._select_layer)
        self.canvas.selectionChanged.connect(self._canvas_selection)
        self.canvas.layerEdited.connect(self._layer_edited)
        self.canvas.pieceClicked.connect(lambda pid: self._set_scope(pid or None))
        self.canvas.filesDropped.connect(self._files_dropped)
        self.canvas.deleteRequested.connect(lambda lid: self._layer_op("delete", lid))
        self.vsplit = QSplitter(Qt.Horizontal)
        self.vsplit.addWidget(self.canvas)
        self.vsplit.addWidget(self.stack)
        self.vsplit.setSizes([520, 520])
        v.addWidget(self.vsplit, 1)
        cam = QFrame()
        cam.setObjectName("fashCam")
        h = QHBoxLayout(cam)
        h.setContentsMargins(10, 5, 10, 5)
        h.setSpacing(6)
        self.mode_chips = {}
        for key, label, tip in (("2d", "Patrón", "Solo las piezas en plano"),
                                ("split", "Dividida", "Patrón y prenda 3D a la vez"),
                                ("3d", "3D", "Solo la prenda 3D")):
            b = UI.chip(label, tip=tip)
            b.clicked.connect(lambda _, k=key: self.set_view_mode(k))
            h.addWidget(b)
            self.mode_chips[key] = b
        h.addSpacing(10)
        for key, label in FGL.VIEW_NAMES[:5]:
            b = UI.chip(label.replace("Lado ", ""), checkable=False)
            b.clicked.connect(lambda _, k=key: self.viewer.set_view(k))
            h.addWidget(b)
        h.addSpacing(10)
        h.addWidget(_field("Perspectiva"))
        self.fov = QSlider(Qt.Horizontal)
        self.fov.setRange(10, 60)
        self.fov.setFixedWidth(90)
        self.fov.setToolTip("Ángulo de visión: poco = teleobjetivo (sin deformar), mucho = gran angular")
        self.fov.valueChanged.connect(self._fov)
        h.addWidget(self.fov)
        h.addSpacing(10)
        h.addWidget(_field("Luz"))
        self.light = QComboBox()
        self.light.addItems(list(FGL.LIGHTS))
        self.light.currentTextChanged.connect(lambda t: self._view_opt("light", t))
        h.addWidget(self.light)
        self.light_ang = QSlider(Qt.Horizontal)
        self.light_ang.setRange(-180, 180)
        self.light_ang.setFixedWidth(90)
        self.light_ang.setToolTip("Girar la luz alrededor de la prenda")
        self.light_ang.valueChanged.connect(lambda a: self._view_opt("light_angle", float(a)))
        h.addWidget(self.light_ang)
        h.addStretch(1)
        self.c_mann = UI.chip("Maniquí", tip="Prenda sobre maniquí o suspendida (sin cuerpo)")
        self.c_mann.toggled.connect(lambda on: self._view_opt("mannequin", on))
        self.c_shadow = UI.chip("Sombras")
        self.c_shadow.toggled.connect(lambda on: self._view_opt("shadows", on))
        h.addWidget(self.c_mann)
        h.addWidget(self.c_shadow)
        hint = QLabel("3D: arrastrar gira (sobre el diseño elegido, lo mueve) · Mayús o botón derecho: desplazar · "
                      "Rueda: acercar · Clic: elegir pieza   |   Patrón: arrastra para mover, esquinas para escalar, "
                      "asa de arriba para girar; suelta imágenes del Explorador")
        hint.setObjectName("fashHint")
        v.addWidget(cam)
        v.addWidget(hint)
        return box

    def _bottom(self) -> QWidget:
        tabs = QTabWidget()
        tabs.setObjectName("fashTabs")
        tabs.setAttribute(Qt.WA_StyledBackground, True)
        tabs.tabBar().setAttribute(Qt.WA_StyledBackground, True)
        self.ptree = QTreeWidget()
        self.ptree.setObjectName("fashTree")
        self.ptree.setHeaderLabels(["Pieza", "Material", "Color", "Superficie", "Margen de costura"])
        self.ptree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.ptree.itemClicked.connect(lambda it, _c: self._set_scope(it.data(0, Qt.UserRole)))
        tabs.addTab(self.ptree, "Piezas")
        self.seams = QTreeWidget()
        self.seams.setObjectName("fashTree")
        self.seams.setHeaderLabels(["Costura", "Separación máxima 2D↔3D"])
        self.seams.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        tabs.addTab(self.seams, "Costuras")
        self.hlist = QListWidget()
        self.hlist.setObjectName("fashList")
        tabs.addTab(self.hlist, "Historial")
        return tabs

    def _right(self) -> QWidget:
        tabs = QTabWidget()
        tabs.setObjectName("fashTabs")
        tabs.setAttribute(Qt.WA_StyledBackground, True)
        tabs.tabBar().setAttribute(Qt.WA_StyledBackground, True)
        tabs.addTab(self._right_art(), "Arte")
        tabs.addTab(self._right_garment(), "Prenda")
        tabs.setMinimumWidth(300)
        self.rtabs = tabs
        return tabs

    def _right_art(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        panel = QFrame()
        panel.setObjectName("fashPanel")
        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        sec, sv = UI.section("Añadir")
        row = QHBoxLayout()
        b_img = _btn("Imagen…", "primary", "PNG, JPG, WebP, TIFF o SVG: se guarda una copia en el proyecto",
                     "image")
        b_img.clicked.connect(self.add_image)
        b_txt = _btn("Texto", "ghost", "Texto con la fuente que quieras", "text")
        b_txt.clicked.connect(self.add_text)
        b_vec = _btn("Vector…", "ghost", "Convertir una foto o un logo en vector para estamparlo (AI Core)", "vector")
        b_vec.clicked.connect(self.add_vectorized)
        row.addWidget(b_img, 1)
        row.addWidget(b_txt, 1)
        row.addWidget(b_vec, 1)
        sv.addLayout(row)
        from PySide6.QtWidgets import QMenu
        grid = QGridLayout()
        grid.setSpacing(6)
        btns = []
        for text, icon, items, fn in (("Forma", "rect", DZ.SHAPES, lambda k: self.add_vector("shape", shape=k)),
                                      ("Textura", "palette", DZ.PATTERNS, lambda k: self.add_vector("pattern", pattern=k)),
                                      ("Ribete", "line", DZ.TRIM_MOTIFS, lambda k: self.add_trim(k))):
            b = _btn(text, "ghost", "", icon)
            m = QMenu(b)
            for k, nm in items:
                m.addAction(nm, lambda kk=k, f=fn: f(kk))
            b.setMenu(m)
            btns.append(b)
        b = _btn("Rayas", "ghost", "Franjas de colores recortadas a la pieza (gíralas para hacerlas diagonales)", "layers")
        b.clicked.connect(lambda: self.add_vector("stripes"))
        btns.insert(2, b)
        b = _btn("Dorsal…", "ghost", "Nombre en arco y número en la espalda", "sport")
        b.clicked.connect(self.add_jersey)
        btns.append(b)
        for i, b in enumerate(btns):
            b.setMinimumWidth(0)
            grid.addWidget(b, i // 2, i % 2)
        sv.addLayout(grid)
        tip = QLabel("También puedes soltar imágenes del Explorador sobre una pieza del patrón.")
        tip.setObjectName("fashNote")
        tip.setWordWrap(True)
        sv.addWidget(tip)
        v.addWidget(sec)

        sec, sv = UI.section("Capas")
        self.llist = QListWidget()
        self.llist.setObjectName("fashList")
        self.llist.setMinimumHeight(120)
        self.llist.setMaximumHeight(200)
        self.llist.setSelectionMode(QAbstractItemView.ExtendedSelection)    # Ctrl/Mayús: varias capas
        self.llist.itemSelectionChanged.connect(self._list_selection)
        self.llist.itemChanged.connect(self._layer_check)
        sv.addWidget(self.llist)
        row = QHBoxLayout()
        row.setSpacing(4)
        for icon, tipx, op in (("up", "Subir", "up"), ("down", "Bajar", "down"), ("dupes", "Duplicar", "dup"),
                               ("lock", "Bloquear o desbloquear", "lock"), ("trash", "Quitar", "delete")):
            b = UI.icon_button(icon, tipx, size=16)
            b.clicked.connect(lambda _, o=op: self._layer_op(o))
            row.addWidget(b)
        row.addStretch(1)
        sv.addLayout(row)
        v.addWidget(sec)

        self.art_box = QWidget()
        av = QVBoxLayout(self.art_box)
        av.setContentsMargins(0, 0, 0, 0)
        av.setSpacing(0)
        sec, sv = UI.section("Colocar")
        sv.addWidget(_field("Posición de impresión"))
        self.place_cb = QComboBox()
        self.place_cb.activated.connect(lambda _: self._place(self.place_cb.currentData()))
        sv.addWidget(self.place_cb)
        sv.addWidget(_field("Pieza"))
        self.lpiece = QComboBox()
        self.lpiece.activated.connect(lambda _: self._layer_set("piece", self.lpiece.currentData(), "Cambiar de pieza"))
        sv.addWidget(self.lpiece)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        self.spins = {}
        self.spin_lbls = {}
        for i, (key, label, lo, hi, dec, suf) in enumerate((
                ("w", "Ancho", 0.5, 150.0, 1, " cm"), ("x", "Desde el centro", -150.0, 150.0, 1, " cm"),
                ("y", "Desde el bajo", -50.0, 200.0, 1, " cm"), ("rot", "Giro", -180.0, 180.0, 0, "°"),
                ("h", "Alto", 0.5, 200.0, 1, " cm"))):
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(dec)
            sp.setSuffix(suf)
            sp.setKeyboardTracking(False)
            sp.setMinimumWidth(60)
            sp.valueChanged.connect(lambda val, k=key: self._spin(k, val))
            lab = _field(label)
            grid.addWidget(lab, (i // 2) * 2, i % 2)
            grid.addWidget(sp, (i // 2) * 2 + 1, i % 2)
            self.spins[key] = sp
            self.spin_lbls[key] = lab
        sv.addLayout(grid)
        self.size_lbl = QLabel("")
        self.size_lbl.setObjectName("muted")
        self.size_lbl.setWordWrap(True)
        sv.addWidget(self.size_lbl)
        sv.addWidget(_field("Opacidad"))
        self.opac = QSlider(Qt.Horizontal)
        self.opac.setRange(5, 100)
        self.opac.sliderReleased.connect(lambda: self._layer_set("opacity", self.opac.value() / 100.0, "Opacidad"))
        sv.addWidget(self.opac)
        self.c_flip = UI.chip("Voltear en horizontal")
        self.c_flip.clicked.connect(lambda on: self._layer_set("flip_h", bool(on), "Voltear"))
        sv.addWidget(self.c_flip)
        self.c_wrap = UI.chip("Seguir por las costuras")
        self.c_wrap.setToolTip("Lo que sobresale por un costado, un hombro o el bajo de la manga sigue en la pieza de "
                               "al lado, como si la prenda estuviera cosida")
        self.c_wrap.clicked.connect(lambda on: self._layer_set("wrap", bool(on), "Seguir por las costuras"))
        sv.addWidget(self.c_wrap)
        av.addWidget(sec)

        sec, sv = UI.section("Ayudas")
        self.b_back = _btn("Copiar a la espalda", "ghost", "Misma distancia al escote y mismo lado del cuerpo")
        self.b_back.clicked.connect(lambda: self._layer_op("back"))
        self.b_twin = _btn("Duplicar en la pieza simétrica", "ghost", "La otra manga o el otro lado de la capucha")
        self.b_twin.clicked.connect(lambda: self._layer_op("twin"))
        self.b_trim = _btn("Recortar bordes vacíos", "ghost",
                           "Quita el borde transparente (no toca el archivo; el diseño se queda en su sitio)")
        self.b_trim.clicked.connect(lambda: self._layer_op("trim"))
        self.b_update = _btn("Actualizar desde el original", "ghost",
                             "El archivo original ha cambiado desde que se añadió: vuelve a copiarlo")
        self.b_update.clicked.connect(lambda: self._layer_op("update"))
        self.orig_lbl = QLabel("")
        self.orig_lbl.setObjectName("fashNote")
        self.orig_lbl.setWordWrap(True)
        for w in (self.b_back, self.b_twin, self.b_trim, self.b_update, self.orig_lbl):
            sv.addWidget(w)
        av.addWidget(sec)

        self.text_box, sv = UI.section("Texto")
        self.ltext = QPlainTextEdit()
        self.ltext.setMaximumHeight(64)
        sv.addWidget(self.ltext)
        b_apply = _btn("Aplicar texto", "ghost")
        b_apply.clicked.connect(self._apply_text)
        sv.addWidget(b_apply)
        self.lfont = QFontComboBox()
        self.lfont.currentFontChanged.connect(lambda f: self._layer_set("font", f.family(), "Fuente"))
        sv.addWidget(self.lfont)
        row = QHBoxLayout()
        self.c_bold = UI.chip("Negrita")
        self.c_bold.clicked.connect(lambda on: self._layer_set("bold", bool(on), "Negrita"))
        self.c_italic = UI.chip("Cursiva")
        self.c_italic.clicked.connect(lambda on: self._layer_set("italic", bool(on), "Cursiva"))
        b_col = _btn("Color…", "ghost", icon="dropper")
        b_col.clicked.connect(self._text_color)
        row.addWidget(self.c_bold)
        row.addWidget(self.c_italic)
        row.addWidget(b_col)
        sv.addLayout(row)
        av.addWidget(self.text_box)
        self.style_box, sv = UI.section("Estilo")
        self.style = KU.StylePanel()
        self.style.changed.connect(self._layer_update)
        sv.addWidget(self.style)
        av.addWidget(self.style_box)
        v.addWidget(self.art_box)
        self.no_layer = QLabel("Elige una capa para colocarla, cambiar su tamaño o girarla.")
        self.no_layer.setObjectName("fashNote")
        self.no_layer.setWordWrap(True)
        self.no_layer.setContentsMargins(14, 10, 14, 10)
        v.addWidget(self.no_layer)
        v.addStretch(1)
        sc.setWidget(panel)
        return sc

    def _right_garment(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        panel = QFrame()
        panel.setObjectName("fashPanel")
        v = QVBoxLayout(panel)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        sec, sv = UI.section("Prenda")
        self.model_lbl = QLabel("")
        self.model_lbl.setWordWrap(True)
        sv.addWidget(self.model_lbl)
        sv.addWidget(_field("Talla"))
        self.size = QComboBox()
        self.size.currentTextChanged.connect(self._size_changed)
        sv.addWidget(self.size)
        self.meas = QLabel("")
        self.meas.setObjectName("muted")
        self.meas.setTextFormat(Qt.RichText)
        sv.addWidget(self.meas)
        v.addWidget(sec)

        sec, sv = UI.section("Caída")
        sv.addWidget(_field("Postura"))
        self.pose_chips = {}
        tips = {"worn": "Sobre un cuerpo invisible", "relaxed": "Con los brazos más pegados al cuerpo",
                "hanging": "Colgada de una percha"}
        for key, label in FS.POSES:
            b = UI.chip(label, tip=tips.get(key, ""))
            b.clicked.connect(lambda _, k=key: self._view_opt("pose", k))
            self.pose_chips[key] = b
        sv.addWidget(UI.flow(list(self.pose_chips.values()), 4))
        sv.addWidget(_field("Arrugas"))
        row = QHBoxLayout()
        row.setSpacing(4)
        self.wr_chips = {}
        for key, label in (("none", "Ninguna"), ("soft", "Suaves"), ("strong", "Fuertes")):
            b = UI.chip(label, tip="Las arrugas salen de dónde la tela se comprime al caer")
            b.clicked.connect(lambda _, k=key: self._view_opt("wrinkles", k))
            row.addWidget(b)
            self.wr_chips[key] = b
        row.addStretch(1)
        sv.addLayout(row)
        note = QLabel("La primera vez de cada postura y talla se simula la tela (unos segundos); después sale al momento.")
        note.setObjectName("fashNote")
        note.setWordWrap(True)
        sv.addWidget(note)
        v.addWidget(sec)

        sec, sv = UI.section("Combinaciones de color")
        self.cw_box = KU.ColorwaysBox()
        self.cw_box.op.connect(self._colorway)
        sv.addWidget(self.cw_box)
        v.addWidget(sec)
        sec, sv = UI.section("Lavado")
        self.wash_box = KU.WashBox()
        self.wash_box.wash.connect(self._wash)
        sv.addWidget(self.wash_box)
        v.addWidget(sec)
        self.lining_sec, sv = UI.section("Forro de la capucha")
        self.lining_box = KU.LiningBox()
        self.lining_box.lining.connect(self._lining)
        sv.addWidget(self.lining_box)
        v.addWidget(self.lining_sec)
        self.label_sec, sv = UI.section("Etiqueta del cuello")
        self.label_box = KU.LabelBox()
        self.label_box.shape.connect(self._label_shape)
        sv.addWidget(self.label_box)
        v.addWidget(self.label_sec)

        sec, sv = UI.section("Aplicar a")
        self.scope_cb = QComboBox()
        self.scope_cb.currentIndexChanged.connect(lambda _: self._set_scope(self.scope_cb.currentData(), from_cb=True))
        sv.addWidget(self.scope_cb)
        self.b_clear_piece = _btn("La pieza sigue a la prenda", "ghost",
                                  "Quita el color, material y ajustes propios de esta pieza")
        self.b_clear_piece.clicked.connect(self._clear_piece)
        sv.addWidget(self.b_clear_piece)
        v.addWidget(sec)

        sec, sv = UI.section("Color del tejido")
        grid = QGridLayout()
        grid.setSpacing(5)
        self.swatches = []
        for i, (nm, c) in enumerate(FG.BLANK_COLORS):
            b = QToolButton()
            b.setObjectName("swatch")
            b.setFixedSize(24, 24)
            b.setCheckable(True)
            b.setToolTip(f"{nm} ({c})")
            b.setStyleSheet(f"QToolButton#swatch {{ background: {c}; }}")
            b.clicked.connect(lambda _, cc=c: self._color(cc))
            grid.addWidget(b, i // 8, i % 8)
            self.swatches.append((c, b))
        sv.addLayout(grid)
        row = QHBoxLayout()
        self.hex = QLineEdit()
        self.hex.setPlaceholderText("#RRGGBB")
        self.hex.setMaxLength(7)
        self.hex.editingFinished.connect(lambda: self._color(self.hex.text().strip()))
        row.addWidget(self.hex, 1)
        b_pick = _btn("Otro color…", "ghost", icon="dropper")
        b_pick.clicked.connect(self._pick_color)
        row.addWidget(b_pick)
        sv.addLayout(row)
        v.addWidget(sec)

        sec, sv = UI.section("Material")
        self.mat = QComboBox()
        self.mat.currentIndexChanged.connect(lambda _: self._material(self.mat.currentData()))
        sv.addWidget(self.mat)
        sv.addWidget(_field("SIMULACIÓN VISUAL (solo cómo se ve)"))
        self.sliders = {}
        for key, label, lo, hi in MA.VISUAL_KEYS:
            sv.addWidget(_field(label))
            s = QSlider(Qt.Horizontal)
            s.setRange(0, 100)
            s.valueChanged.connect(lambda val, k=key, a=lo, b=hi: self._visual(k, a + (b - a) * val / 100.0))
            sv.addWidget(s)
            self.sliders[key] = (s, lo, hi)
        b_reset = _btn("Restablecer los ajustes del material", "ghost")
        b_reset.clicked.connect(self._reset_visual)
        sv.addWidget(b_reset)
        v.addWidget(sec)

        sec, sv = UI.section("Especificación del tejido")
        self.tech = QLabel("")
        self.tech.setWordWrap(True)
        self.tech.setTextFormat(Qt.RichText)
        sv.addWidget(self.tech)
        note = QLabel("Valores orientativos de tejidos habituales, no la ficha de un proveedor: confírmalos con el "
                      "fabricante antes de producir.")
        note.setObjectName("fashNote")
        note.setWordWrap(True)
        sv.addWidget(note)
        v.addWidget(sec)
        v.addStretch(1)
        sc.setWidget(panel)
        return sc

    # ------------------------------------------------------------------ catálogo y miniaturas
    def _fill_catalog(self) -> None:
        self.catalog.clear()
        for cat_id, cat_name in FG.CATEGORIES.items():
            items = [d for d in self.cat.values() if d["category"] == cat_id]
            for d in items:
                it = QListWidgetItem(d["name"])
                it.setData(Qt.UserRole, d["id"])
                it.setToolTip(f"{cat_name} · {d['description']}")
                it.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
                pm = self._thumb_path(d)
                if os.path.exists(pm):
                    it.setIcon(QIcon(pm))
                else:
                    self._thumb_queue.append(d["id"])
                self.catalog.addItem(it)
        if self._thumb_queue:
            QTimer.singleShot(400, self._next_thumb)

    def _thumb_path(self, d: dict) -> str:
        return os.path.join(self.thumbs_dir, f"{d['id']}-v{d.get('version', 1)}-r5.png")

    def _next_thumb(self) -> None:
        if not self._thumb_queue or not self.gl_ok:
            return
        gid = self._thumb_queue[0]
        key = (gid, "thumb")
        if key in self.meshes:
            self._thumb_queue.pop(0)
            d = self.cat[gid]
            try:
                if not hasattr(self, "_off"):
                    self._off = FGL.OffscreenRenderer()
                if not self._off.ok:
                    self._thumb_queue.clear()
                    return
                mesh = self.meshes.pop(key)
                g = FD.new_garment(d, color="#E9E9E6")
                img = self._off.render(mesh, FD.looks(g, d, mesh), None, "three_quarter",
                                       QSize(THUMB.width() * 2, THUMB.height() * 2),
                                       {"bg": "#1B1E27", "shadows": True, "light": "Estudio"})
                os.makedirs(self.thumbs_dir, exist_ok=True)
                img.save(self._thumb_path(d))
                for i in range(self.catalog.count()):
                    it = self.catalog.item(i)
                    if it.data(Qt.UserRole) == gid:
                        it.setIcon(QIcon(QPixmap.fromImage(img)))
            except Exception:   # una miniatura que falla no debe tumbar el entorno
                pass
            QTimer.singleShot(50, self._next_thumb)
        elif key not in self.loading:
            self._build_async(key, self.cat[gid], None, 16.0)

    # ------------------------------------------------------------------ mallas (en un hilo)
    def _build_async(self, key, defn, size, spacing=FM.SPACING) -> None:
        self.loading.add(key)
        self._order = [k for k in getattr(self, "_order", []) if k != key] + [key]

        def work():
            try:
                self._emit_progress(key, 0.0)
                # la prenda cosida cae sobre el cuerpo (la primera vez unos segundos; luego sale de la caché)
                kw = {"pose": key[2], "wrinkles_level": key[3]} if len(key) == 4 else {}
                res = FS.drape(defn, size, spacing, cache_dir=self.drape_dir,
                               progress=lambda f: self._emit_progress(key, f), **kw)
            except _Closing:         # la ventana se cierra: nada que enseñar
                return
            except Exception as e:   # se informa en la interfaz
                res = e
            finally:                 # aquí y no en la ventana: si está ocupada, las demás no se quedan esperando
                self._order = [k for k in self._order if k != key]
            try:
                self.loader.done.emit(key, res)
            except RuntimeError:     # la ventana se cerró mientras se calculaba
                pass
        t = threading.Thread(target=work, daemon=True)
        self._drapes = [x for x in getattr(self, "_drapes", []) if x.is_alive()] + [t]
        t.start()

    def _emit_progress(self, key, f: float) -> None:
        if getattr(self, "_closing", False):  # al cerrar: la caída se para aquí (sin caché a medias)
            raise _Closing()
        while not self._my_turn(key):         # al pasar por varias prendas, la que se mira no espera a las demás
            time.sleep(0.03)
            if getattr(self, "_closing", False):
                raise _Closing()
        try:
            self.loader.progress.emit(key, f)
        except RuntimeError:
            pass

    def _my_turn(self, key) -> bool:
        """Las caídas van de una en una: primero la de la prenda que se ve; luego, por orden de llegada."""
        order, want = self._order, getattr(self, "_wanted", None)
        first = want if want in order else order[0] if order else key
        return key[:3] == first[:3]      # con otras arrugas es la misma caída: una espera a la otra (`FS.drape`)

    def _mesh_progress(self, key, f: float) -> None:
        g = self.cur()
        if g and key == self._key(g):
            what = "Colgando la prenda en la percha" if key[2:3] == ("hanging",) else "Poniendo la prenda en el cuerpo"
            self.busy.setText(f"{what}… {int(f * 100)} %\n"
                              "La primera vez de cada talla tarda unos segundos; después sale al momento.")

    def _mesh_ready(self, key, mesh) -> None:
        self.loading.discard(key)
        if isinstance(mesh, Exception):
            print("FASHION, la prenda no se pudo simular:", repr(mesh))
            if key[1] == "thumb":                # sin miniatura, pero las demás siguen
                self._thumb_queue = [x for x in self._thumb_queue if x != key[0]]
                self._next_thumb()
            elif self.cur() and key == self._key(self.cur()):
                self.busy.setText("No se pudo preparar la prenda en 3D con esta talla y postura.\nPrueba con otra. El patrón, el "
                                  "arte, la ficha técnica y «Enviar a DTF» siguen funcionando.")
            return
        self.meshes[key] = mesh
        if key[1] == "thumb":
            self._next_thumb()
            return
        g = self.cur()
        if g and key == self._key(g):
            self._show_mesh(refit=True)

    def _key(self, g) -> tuple:
        vw = g.get("view") or {}
        return (g["garment"], g["size"], vw.get("pose", FS.POSE_DEFAULT), vw.get("wrinkles", FS.WRINKLE_DEFAULT))

    # ------------------------------------------------------------------ proyecto
    def _open_last(self) -> None:
        if self.doc is not None or getattr(self, "_closing", False):
            return                               # ya se ha abierto algo (doble clic, LIBRARY): eso manda
        rows = FD.list_projects(self.cfg)
        if rows:
            self.load_project(rows[0]["id"])
        else:
            self.set_doc(FD.new_project("Mi primera colección"), new=True)

    def set_doc(self, doc: dict, new: bool = False, warn: str = "") -> None:
        self._drop_drag()
        self.doc = doc
        self.hist = GroupedHistory(doc)
        self.scope = None
        if new:
            self.save_now(version=False)
        msgs = FD.check_catalog(doc, self.cat)
        gone = DZ.repair_project(self.cfg, doc)
        if gone:
            msgs.append("Falta la imagen de " + ", ".join(gone[:6]) + (f" y {len(gone) - 6} más" if len(gone) > 6 else "")
                        + ". Su sitio y su tamaño se conservan, pero no sale ni en la prenda ni al exportar. Vuelve a "
                          "añadir la imagen, o pulsa «Actualizar» si el original sigue en su carpeta.")
        if warn:
            msgs.insert(0, warn)
        if msgs:
            QTimer.singleShot(100, lambda: QMessageBox.information(self, "FASHION", "\n".join(msgs)))
        self.refresh_all(refit=True)

    def load_project(self, pid: str) -> None:
        try:
            doc, warn = FD.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "FASHION", claro(e))
            return
        self.set_doc(doc, warn=warn)

    def open_path(self, path: str, quiet: bool = False) -> bool:
        """Abre un archivo .pffashion (punto de entrada para el Shell, Library o el doble clic): el de `proyectos/`
        tal cual, uno de fuera traído a tus proyectos sin pisar ninguno (`FD.resolve_path`). Un diseño de Graphics
        (.json, «Llevar a una prenda…») se añade como arte enlazado a la prenda abierta (`add_design`)."""
        if DZ.is_design_file(path):
            if self.doc is None:
                self._open_last()                # recién creada la ventana: primero, el proyecto de siempre
            return self.add_design(path, quiet=quiet)
        try:
            pid, note = FD.resolve_path(self.cfg, path)
        except (OSError, ValueError, KeyError, TypeError) as e:
            if not quiet:
                why = str(e) if isinstance(e, OSError) else "Está dañado o no es un proyecto de FASHION."
                QMessageBox.warning(self, "FASHION", f"No se pudo abrir «{os.path.basename(path)}».\n{why}")
            return False
        if self.doc is not None and self.doc.get("id") == pid:
            return True
        if not self._leave(quiet):
            return False
        self.load_project(pid)
        if note and not quiet:
            QTimer.singleShot(100, lambda: QMessageBox.information(self, "FASHION", note))
        return self.doc is not None and self.doc.get("id") == pid

    def new_project(self) -> None:
        name, ok = QInputDialog.getText(self, "Nuevo proyecto", "Nombre del proyecto:", text="Nueva colección")
        if ok and self._leave():
            self.set_doc(FD.new_project(name.strip() or "Nueva colección"), new=True)

    def open_projects(self) -> None:
        self.save_now()
        dlg = ProjectsDialog(self, self.cfg, self.doc["id"] if self.doc else None)
        if dlg.exec() and dlg.choice and (self.doc is None or dlg.choice != self.doc["id"]) and self._leave():
            self.load_project(dlg.choice)

    def duplicate_project(self) -> None:
        if self.doc and self._leave():
            try:
                self.set_doc(FD.duplicate_project(self.cfg, self.doc))
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo duplicar: {claro(e)}")

    def save_version(self) -> None:
        """Ctrl+S: guarda ya y ofrece ponerle nombre a esta versión. Si se cancela, queda guardado igual."""
        if not self.doc:
            self.saved_lbl.setText("No hay ningún proyecto abierto que guardar")
            return
        self.save_timer.stop()
        done = self.save_now()
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de esta versión:",
                                         text=time.strftime("Versión %d/%m %H:%M"))
        if ok:
            try:
                FD.save(self.cfg, self.doc, version=False)
                FD.snapshot(self.cfg, self.doc, label=label.strip() or "Versión")
            except OSError as e:
                return self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
            self.saved_lbl.setText(f"Versión «{label.strip() or 'Versión'}» guardada")
        elif done:
            self.saved_lbl.setText("Proyecto guardado, sin versión con nombre")

    def open_versions(self) -> None:
        if not self.doc:
            return
        self.save_now()
        dlg = VersionsDialog(self, self.cfg, self.doc)
        if dlg.exec() and dlg.path:
            try:
                restored = FD.restore_version(dlg.path)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                QMessageBox.warning(self, "FASHION", "Esa versión está dañada y no se puede abrir. Prueba con otra: el "
                                                     "proyecto sigue como estaba.")
                return
            restored["id"] = self.doc["id"]
            self.doc.clear()
            self.doc.update(restored)
            self.commit("Restaurar versión", what="all")

    def _rename_project(self) -> None:
        if self.doc and self.name.text().strip() and self.name.text().strip() != self.doc["name"]:
            self.doc["name"] = self.name.text().strip()
            self.commit("Renombrar proyecto", what="none")

    def _leave(self, quiet: bool = False) -> bool:
        """Guarda antes de cambiar de proyecto. Si no se puede (disco lleno…), no se cambia sin preguntar: lo que está sin
        guardar solo vive aquí."""
        if self.doc is None or self.save_now():
            return True
        if quiet:
            return False
        return QMessageBox.question(
            self, "FASHION", f"No se ha podido guardar «{self.doc['name']}».\n{self.saved_lbl.text()}\n\n"
            "Si abres otro proyecto, se pierden los últimos cambios. ¿Abrirlo de todas formas?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def save_now(self, version: bool = True) -> bool:
        if self.doc is None:
            return False
        try:
            FD.save(self.cfg, self.doc, version=version)
            if self.hist:
                self.hist.mark_saved()
            self.saved_lbl.setText("Guardado · " + time.strftime("%H:%M"))
            return True
        except OSError as e:
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")
            if not getattr(self, "_closing", False):
                self.save_timer.start(15000)      # se vuelve a intentar solo
            return False

    def showEvent(self, e) -> None:
        super().showEvent(e)
        QTimer.singleShot(0, self._back_here)

    def _back_here(self) -> None:
        """Al volver (de Graphics, de Vector…): si el arte de la prenda ha cambiado en su origen, se dice."""
        g = self.cur()
        if g is None or getattr(self, "_closing", False) or self.canvas._drag:
            return
        self._fill_layer_props()
        names = DZ.changed_art(g)
        if names:
            self.saved_lbl.setText("Ha cambiado en su origen: " + ", ".join(f"«{n}»" for n in names[:3])
                                   + ". Elige la capa y pulsa «Actualizar»")

    def shutdown(self) -> None:
        self._closing = True                  # las caídas en marcha se paran en su próximo aviso de progreso
        for t in getattr(self, "_drapes", []):
            t.join(3)                         # que no sigan con numpy mientras Python termina (se caía al salir)
        self.save_timer.stop()
        self.save_now()
        self.viewer.release_gl()
        if hasattr(self, "_off"):
            self._off.close()

    # ------------------------------------------------------------------ historial
    def commit(self, label: str, key: str | None = None, what: str = "look") -> None:
        if self.hist and key:
            fw = QApplication.focusWidget()
            typing = isinstance(fw, (QAbstractSpinBox, QLineEdit, QPlainTextEdit)) or fw is self.canvas
            self.hist.hold = key if typing else None
        if self.hist and self.hist.commit(self.doc, label, key):
            self.save_timer.start()
            self.saved_lbl.setText("Cambios sin guardar…")
        if what == "all":
            self.refresh_all(refit=False)
        elif what == "list":
            self._fill_garments()
            self._show_mesh(refit=True)
            self._fill_props()
        elif what == "mesh":
            self._show_mesh(refit=False)
            self._fill_props()
        elif what == "look":
            self._apply_looks()
            self._fill_props()
        elif what == "art":
            self._refresh_art()
            self._fill_layers()
            self._fill_layer_props()
        self._fill_history()

    def _commit_or_say(self, label: str, what: str, same: str) -> None:
        """Como `commit`, y si no había nada que cambiar lo dice en vez de quedarse callado."""
        last = self.hist.undo_stack[-1] if self.hist and self.hist.undo_stack else None
        self.commit(label, what=what)
        if self.hist and (self.hist.undo_stack[-1] if self.hist.undo_stack else None) is last:
            self.saved_lbl.setText(same)

    def _focus_moved(self, *_a) -> None:
        if self.hist:
            self.hist.hold = None        # se dejó de escribir en ese campo: el siguiente cambio es otro paso

    def _drop_drag(self) -> bool:
        a = self.canvas.drop_drag()
        return self.viewer.drop_drag() or a

    def _cancel_drag(self) -> bool:
        """Ctrl+Z con el diseño agarrado: vuelve a donde estaba y no se deshace nada más."""
        if self.doc is None or not self._drop_drag():
            return False
        self._live_piece = {}
        self._restore(json.loads(self.hist.cur))
        self.saved_lbl.setText("El arte ha vuelto a su sitio")
        return True

    def undo(self) -> None:
        if self.hist and self._cancel_drag():
            return
        if self.hist and self.hist.can_undo():
            self._restore(self.hist.undo())
        elif self.hist:
            was = json.dumps(self.doc, sort_keys=True, default=str)
            self.hist.undo()    # nada en la pila: el historial por acciones sigue (flow_history avisa; CO-32)
            if json.dumps(self.doc, sort_keys=True, default=str) == was:
                self.saved_lbl.setText("No hay nada que deshacer")

    def redo(self) -> None:
        if self.hist and self._cancel_drag():
            return
        if self.hist and self.hist.can_redo():
            self._restore(self.hist.redo())
        elif self.hist:
            was = json.dumps(self.doc, sort_keys=True, default=str)
            self.hist.redo()
            if json.dumps(self.doc, sort_keys=True, default=str) == was:
                self.saved_lbl.setText("No hay nada que rehacer")

    def _restore(self, d: dict) -> None:
        views = {g["id"]: g["view"] for g in self.doc["garments"]}    # la cámara, la postura y la luz no se deshacen
        self.doc.clear()
        self.doc.update(FD.normalize(d))
        for g in self.doc["garments"]:
            g["view"] = views.get(g["id"], g["view"])
        self.save_timer.start()
        self.refresh_all(refit=False)

    def _fill_history(self) -> None:
        self.hlist.clear()
        if not self.hist:
            return
        for lab in self.hist.labels():
            self.hlist.addItem(lab)
        self.hlist.scrollToBottom()
        self.b_undo.setEnabled(self.hist.can_undo())
        self.b_redo.setEnabled(self.hist.can_redo())
        self.b_undo.setToolTip("Deshacer " + self.hist.next_undo() + " (Ctrl+Z)" if self.hist.can_undo() else "Deshacer")
        self.b_redo.setToolTip("Rehacer " + self.hist.next_redo() + " (Ctrl+Y)" if self.hist.can_redo() else "Rehacer")

    # ------------------------------------------------------------------ prendas del proyecto
    def cur(self) -> dict | None:
        return FD.garment(self.doc) if self.doc else None

    def defn(self, g=None) -> dict | None:
        g = g or self.cur()
        return self.cat.get(g["garment"]) if g else None

    def add_from_catalog(self, gid: str) -> None:
        if not gid or not self.doc:
            return
        d = self.cat[gid]
        FD.add_garment(self.doc, d)
        self.scope = None
        self.commit(f"Añadir {d['name'].lower()}", what="list")

    def _needs_garment(self) -> dict | None:
        """La prenda abierta o None diciendo qué falta (una orden nunca se queda callada)."""
        g = self.cur()
        if g is None:
            self.saved_lbl.setText(NEED_GARMENT)
            self.garmentNeeded.emit()
        elif self.defn(g) is None:
            self.saved_lbl.setText("El modelo de esta prenda ya no está en el catálogo: elige otra")
            return None
        return g

    def variant(self) -> None:
        g = self._needs_garment()
        if g:
            FD.duplicate_garment(self.doc, g["id"])
            self.commit("Crear variante", what="list")

    def rename_garment(self) -> None:
        g = self._needs_garment()
        if not g:
            return
        name, ok = QInputDialog.getText(self, "Renombrar prenda", "Nombre:", text=g["name"])
        if ok and name.strip():
            FD.rename_garment(self.doc, g["id"], name)
            self.commit("Renombrar prenda", what="list")

    def remove_garment(self) -> None:
        g = self.cur() or self._needs_garment()     # una con el modelo perdido también se puede quitar
        if g:
            FD.remove_garment(self.doc, g["id"])
            self.commit(f"Quitar {g['name']}", what="list")

    def _move(self, delta: int) -> None:
        g = self.cur()
        if g:
            FD.move_garment(self.doc, g["id"], delta)
            self._commit_or_say("Reordenar prendas", "list", "Esta prenda ya es la primera" if delta < 0 else "Esta prenda ya es la última")

    def _garment_clicked(self, it, _prev=None) -> None:
        if self._building_ui or it is None or not self.doc:
            return
        gid = it.data(Qt.UserRole)
        if gid != self.doc.get("active"):
            self.doc["active"] = gid      # cambiar de prenda no es un paso del historial
            self.scope = None
            self.save_timer.start()
            self._show_mesh(refit=True)
            self._fill_props()

    # ------------------------------------------------------------------ refresco
    def refresh_all(self, refit: bool) -> None:
        cp = getattr(self, "collections_page", None)      # Colecciones (fashion_collection_ui), si se ve
        if cp is not None and cp.isVisible():
            QTimer.singleShot(0, cp.refresh)
        self._building_ui = True
        self.name.setText(self.doc["name"] if self.doc else "")
        self._building_ui = False
        self._fill_drape()
        self._fill_garments()
        self._show_mesh(refit=refit)
        self._fill_props()
        self._fill_history()

    def _fill_garments(self) -> None:
        self._building_ui = True
        self.glist.clear()
        for g in self.doc["garments"] if self.doc else []:
            d = self.cat.get(g["garment"])
            txt = g["name"] + f"   ·   {g['size']}" + ("" if d else "  (modelo no disponible)")
            if g.get("variant_of"):
                txt = "↳ " + txt
            it = QListWidgetItem(txt)
            it.setData(Qt.UserRole, g["id"])
            pm = QPixmap(14, 14)
            pm.fill(QColor(g["material"]["color"]))
            ic = QIcon(pm)
            ic.addPixmap(pm, QIcon.Selected)      # sin esto, Qt tiñe el color de la prenda elegida
            it.setIcon(ic)
            self.glist.addItem(it)
            if g["id"] == self.doc.get("active"):
                self.glist.setCurrentItem(it)
        self._building_ui = False

    def _show_mesh(self, refit: bool) -> None:
        g = self.cur()
        if not g:
            self.stack.setCurrentWidget(self.nogl if not self.gl_ok else self.empty)
            self.viewer.set_scene(None, {}, None)
            self.sel_layer = None
            self.sel_multi = []
            self._update_canvas(refit=True)
            self._fill_layers()
            self._fill_layer_props()
            self._refresh_art()
            return
        d = self.defn(g)
        if d is None:
            self.empty.setText(f"El modelo «{g['garment']}» ya no está en el catálogo.")
            self.stack.setCurrentWidget(self.empty)
            return
        key = self._wanted = self._key(g)
        self._update_canvas(refit=refit)
        self._fill_layers()
        self._fill_layer_props()
        if key not in self.meshes:
            self._refresh_art()
            self.stack.setCurrentWidget(self.busy if self.gl_ok else self.nogl)
            if key not in self.loading:
                self.busy.setText("Colgando la prenda en la percha…" if key[2] == "hanging"
                                  else "Poniendo la prenda en el cuerpo…")
                self._build_async(key, d, g["size"])
            return
        mesh = self.meshes[key]
        mann = None
        if g["view"].get("mannequin") or mesh.get("pose") == "hanging":   # colgada, la percha siempre se ve
            mann = self.manns.get(key)
            if mann is None:
                mann = self.manns[key] = (FS.mannequin(mesh) if "body" in mesh else FM.mannequin(mesh, d))
        if not self.gl_ok:
            self.stack.setCurrentWidget(self.nogl)
            return
        self.stack.setCurrentWidget(self.viewer)
        vw = g["view"]
        for k in ("light", "light_angle", "shadows"):
            self.viewer.r.opts[k] = vw[k]
        self._apply_bg(vw)
        self.viewer.set_selected(self.scope)
        self.viewer.set_scene(mesh, FD.looks(g, d, mesh), mann, refit=refit)
        self._refresh_art()
        if refit:
            self.viewer.cam.yaw, self.viewer.cam.pitch = vw["yaw"], vw["pitch"]
            self.viewer.cam.set_fov(vw["fov"])
            self.viewer.cam.fit(mesh["bbox"] if mann is None else
                                (mesh["bbox"][0] - [0, 120, 0], mesh["bbox"][1]))
        self._fill_pieces(mesh, g, d)
        self._fill_seams(mesh)

    def _apply_looks(self) -> None:
        g = self.cur()
        if g and self._key(g) in self.meshes:
            mesh = self.meshes[self._key(g)]
            self.viewer.set_looks(FD.looks(g, self.defn(g), mesh))
            self._update_canvas()
            self._fill_pieces(mesh, g, self.defn(g))
            self._fill_garments()

    def _fill_pieces(self, mesh, g, d) -> None:
        self.ptree.clear()
        lk = FD.looks(g, d, mesh)
        for pid, pc in mesh["pieces"].items():
            a = lk[pid]
            it = QTreeWidgetItem([pc["name"], MA.material(a["material"])["name"], a["color"],
                                  f"{pc['area_mm2'] / 100:.0f} cm²",
                                  f"{pc['seam_allowance']:.0f} mm" if not pc["inside"] else "—"])
            pm = QPixmap(12, 12)
            pm.fill(QColor(a["color"]))
            it.setIcon(2, QIcon(pm))
            it.setData(0, Qt.UserRole, pid)
            if g["pieces"].get(pid):
                it.setToolTip(0, "Esta pieza tiene ajustes propios")
                f = it.font(0)
                f.setBold(True)
                it.setFont(0, f)
            self.ptree.addTopLevelItem(it)
            if pid == self.scope:
                self.ptree.setCurrentItem(it)

    def _fill_seams(self, mesh) -> None:
        self.seams.clear()
        for name, gap in FM.seam_report(mesh):
            it = QTreeWidgetItem([name, f"{coma(gap):.2f} mm" + ("" if gap <= 1.0 else "  ⚠")])
            self.seams.addTopLevelItem(it)

    def _fill_props(self) -> None:
        self._fill_drape()
        g = self.cur()
        d = self.defn(g) if g else None
        self._building_ui = True
        try:
            enabled = bool(g and d)
            for w in (self.size, self.scope_cb, self.mat, self.hex):
                w.setEnabled(enabled)
            if not enabled:
                self.model_lbl.setText("Sin prenda abierta.")
                self.meas.setText("")
                self.tech.setText("")
                return
            self.cw_box.fill(g)
            self.wash_box.fill(g)
            self.lining_box.fill(g)
            self.lining_sec.setVisible(any(p["id"].startswith("hood") for p in self.pieces_of(g)))
            self.label_box.fill(g)
            self.label_sec.setVisible(any(p["id"] == FD.LABEL_PIECE for p in self.pieces_of(g)))
            self.model_lbl.setText(f"<b>{g['name']}</b><br><span style='color:{T.MUTED}'>"
                                   f"{d['name']} · {FG.CATEGORIES.get(d['category'], '')}<br>{d['description']}</span>")
            self.size.clear()
            self.size.addItems(d.get("sizes", FG.SIZES))
            self.size.setCurrentText(g["size"])
            m = FG.measures(d, g["size"])
            rows = []
            for k, label in FG.MEASURE_NAMES:
                if k in m:
                    val = m[k]
                    rows.append(f"<tr><td>{label}</td><td align='right'>&nbsp;&nbsp;{coma(val / 10):.1f} cm</td></tr>")
            rows.append(f"<tr><td>Largo total</td><td align='right'>&nbsp;&nbsp;{coma(FG.total_length(m) / 10):.1f} cm</td></tr>")
            self.meas.setText("<table>" + "".join(rows) + "</table>")
            # alcance
            self.scope_cb.clear()
            self.scope_cb.addItem("Toda la prenda", None)
            mesh = self.meshes.get(self._key(g))
            pieces = [(pid, pc["name"]) for pid, pc in mesh["pieces"].items()] if mesh else \
                [(p["id"], p["name"]) for p in d["parts"]]
            for pid, nm in pieces:
                self.scope_cb.addItem(nm + ("  ●" if g["pieces"].get(pid) else ""), pid)
            idx = self.scope_cb.findData(self.scope)
            self.scope_cb.setCurrentIndex(max(0, idx))
            if idx < 0:
                self.scope = None
            self.b_clear_piece.setVisible(bool(self.scope and g["pieces"].get(self.scope)))
            # aspecto actual del alcance
            dm = None
            if self.scope and mesh:
                dm = mesh["pieces"][self.scope].get("default_material")
            look = MA.resolve(g, d, self.scope or "front", dm if self.scope else None)
            color = look["color"]
            self.hex.setText(color)
            for c, b in self.swatches:
                b.setChecked(c.upper() == color.upper())
            self.mat.clear()
            mids = list(dict.fromkeys(d.get("materials", []) + [d.get("default_material", "cotton")])) \
                if not self.scope else list(MA.MATERIALS)
            for mid in mids:
                self.mat.addItem(MA.material(mid)["name"], mid)
            self.mat.setCurrentIndex(max(0, self.mat.findData(look["material"])))
            for key, (s, lo, hi) in self.sliders.items():
                s.setValue(int(round((float(look["visual"].get(key, lo)) - lo) / (hi - lo) * 100)))
            self.tech.setText("<table>" + "".join(f"<tr><td style='color:{T.MUTED}'>{a}&nbsp;&nbsp;</td><td>{b}</td></tr>"
                                                  for a, b in MA.tech_sheet(look["material"])) + "</table>")
            vw = g["view"]
            self.fov.setValue(int(vw["fov"]))
            self.light.setCurrentText(vw["light"])
            self.light_ang.setValue(int(vw["light_angle"]))
            self.c_mann.setChecked(bool(vw["mannequin"]))
            self.c_shadow.setChecked(bool(vw["shadows"]))
            self.a_mann.setChecked(bool(vw["mannequin"]))
            self.a_shadow.setChecked(bool(vw["shadows"]))
        finally:
            self._building_ui = False

    # ------------------------------------------------------------------ acciones del panel
    def _set_scope(self, pid, from_cb: bool = False) -> None:
        if self._building_ui:
            return
        self.scope = pid or None
        self.viewer.set_selected(self.scope)
        if not from_cb or True:
            self._fill_props()
        g = self.cur()
        if g and self._key(g) in self.meshes:
            self._fill_pieces(self.meshes[self._key(g)], g, self.defn(g))

    def _piece_clicked(self, pid: str) -> None:
        self._set_scope(pid or None)

    def _scope_name(self) -> str:
        if not self.scope:
            return ""
        g = self.cur()
        mesh = self.meshes.get(self._key(g)) if g else None
        nm = mesh["pieces"][self.scope]["name"] if mesh and self.scope in mesh["pieces"] else self.scope
        return " de " + nm.lower()

    def _size_changed(self, size: str) -> None:
        g = self.cur()
        if self._building_ui or not g or not size or size == g["size"]:
            return
        FD.set_size(g, self.defn(g), size)              # el arte conserva su distancia al cuello (D-353)
        self.commit(f"Talla {size}", what="mesh")
        self._fill_garments()
        self._fill_layer_props()

    def _color(self, color: str) -> None:
        g = self.cur()
        if self._building_ui or not g:
            return
        try:
            FD.set_color(g, color, self.scope)
        except ValueError:
            self.hex.setText(MA.resolve(g, self.defn(g), self.scope or "front")["color"])
            return
        self.commit("Color" + self._scope_name(), what="look")

    def _pick_color(self) -> None:
        c = QColorDialog.getColor(QColor(self.hex.text() or "#ffffff"), self, "Color del tejido")
        if c.isValid():
            self._color(c.name())

    def _material(self, mid) -> None:
        g = self.cur()
        if self._building_ui or not g or not mid:
            return
        FD.set_material(g, mid, self.scope)
        self.commit(f"Material: {MA.material(mid)['name']}" + self._scope_name(), what="look")

    def _visual(self, key: str, value: float) -> None:
        g = self.cur()
        if self._building_ui or not g:
            return
        FD.set_visual(g, key, value, self.scope)
        self.commit(dict((k, n) for k, n, *_ in MA.VISUAL_KEYS)[key] + self._scope_name(), key="vis-" + key,
                    what="look")

    def _reset_visual(self) -> None:
        g = self.cur()
        if g:
            FD.reset_visual(g, self.scope)
            self._commit_or_say("Restablecer material" + self._scope_name(), "look", "El material ya está como viene")

    def _clear_piece(self) -> None:
        g = self.cur()
        if g and self.scope:
            FD.clear_piece(g, self.scope)
            self.commit("Pieza como la prenda" + self._scope_name(), what="look")

    def _view_opt(self, key: str, value, key_merge: str | None = None, **_kw) -> None:
        g = self.cur()
        if self._building_ui or not g:
            return
        if g["view"].get(key) == value:
            return
        FD.set_view(g, **{key: value})
        # la vista se guarda con la prenda pero no llena el historial
        self.save_timer.start()
        if key in ("mannequin", "pose", "wrinkles"):
            self._show_mesh(refit=key == "pose")
            self._fill_drape()
        elif key in ("bg", "gobo"):
            self._apply_bg(g["view"])
            self.viewer.update()
        else:
            self.viewer.set_option(key, value)
        self._building_ui = True
        self.c_mann.setChecked(bool(g["view"]["mannequin"]))
        self.a_mann.setChecked(bool(g["view"]["mannequin"]))
        self.c_shadow.setChecked(bool(g["view"]["shadows"]))
        self.a_shadow.setChecked(bool(g["view"]["shadows"]))
        self._building_ui = False

    def _fill_drape(self) -> None:
        g = self.cur()
        vw = g["view"] if g else FD.VIEW_DEFAULT
        for k, b in self.pose_chips.items():
            b.setChecked(vw.get("pose", FS.POSE_DEFAULT) == k)
            b.setEnabled(g is not None)
        for k, b in self.wr_chips.items():
            b.setChecked(vw.get("wrinkles", FS.WRINKLE_DEFAULT) == k)
            b.setEnabled(g is not None)

    # ------------------------------------------------------------------ arte sobre las piezas (fase 2)
    def pieces_of(self, g=None) -> list:
        g = g or self.cur()
        d = self.defn(g) if g else None
        if d is None:
            return []
        key = (g["garment"], g["size"], d.get("version", 1), FD.label_shape(g))
        if key not in self._pieces_cache:
            self._pieces_cache[key] = FD.garment_pieces(g, d)
        return self._pieces_cache[key]

    def set_view_mode(self, mode: str) -> None:
        self.view_mode = mode
        for k, b in self.mode_chips.items():
            b.setChecked(k == mode)
        self.canvas.setVisible(mode != "3d")
        self.stack.setVisible(mode != "2d")
        if mode != "3d":
            QTimer.singleShot(0, self.canvas.fit)

    def _update_canvas(self, refit: bool = False) -> None:
        g = self.cur()
        d = self.defn(g) if g else None
        if d is None:
            self.canvas.set_garment([], {}, [], refit=True)
            return
        pcs = self.pieces_of(g)
        colors = {p["id"]: MA.resolve(g, d, p["id"], p.get("default_material"))["color"] for p in pcs}
        self.canvas.set_garment(pcs, colors, DZ.layers(g), refit=refit)
        self.canvas.set_scope(self.scope)
        self.canvas.set_selected(self.sel_layer, self.sel_multi)

    def _refresh_art(self, pids: set | None = None, fast: bool = False) -> None:
        g = self.cur()
        if not g or self.defn(g) is None:
            self.viewer.set_art({}, replace=True)
            self.canvas.set_textures({}, replace=True)
            return
        try:
            tex = DZ.art_textures(g, self.pieces_of(g), DZ.PPM_DRAG if fast else DZ.PPM_VIEW, only=pids)
        except Exception as e:   # un archivo dañado no debe tumbar el entorno
            self.saved_lbl.setText(f"No se pudo pintar el arte: {claro(e)}")
            return
        self.viewer.set_art(tex, replace=pids is None)
        self.canvas.set_textures(tex, replace=pids is None)
        self.canvas.set_layers(DZ.layers(g))

    def _art_tick(self) -> None:
        pids, self._dirty_art = self._dirty_art, set()
        if pids:
            self._refresh_art(pids, fast=True)

    def _cur_layer(self) -> dict | None:
        g = self.cur()
        return DZ.find(g, self.sel_layer) if g else None

    def _sel_ids(self) -> list[str]:
        """Capas elegidas (la principal primero) que siguen en la prenda."""
        g = self.cur()
        ids = {L["id"] for L in DZ.layers(g)} if g else set()
        out = [self.sel_layer] if self.sel_layer else []
        return [i for i in out + [m for m in self.sel_multi if m != self.sel_layer] if i in ids]

    def _list_selection(self) -> None:
        if self._building_ui:
            return
        ids = [it.data(Qt.UserRole) for it in self.llist.selectedItems()]
        cur = self.llist.currentItem()
        main = cur.data(Qt.UserRole) if cur is not None and cur.data(Qt.UserRole) in ids else (ids[0] if ids else "")
        self.sel_multi = [i for i in ids if i != main]
        self._select_layer(main, from_list=True)

    def _canvas_selection(self, ids: list) -> None:
        self.sel_multi = list(ids[1:])
        self.sel_layer = ids[0] if ids else None
        self._fill_layers()

    def _select_layer(self, lid: str, from_list: bool = False) -> None:
        if self._building_ui:
            return
        self.sel_layer = lid or None
        if not self.sel_layer:
            self.sel_multi = []
        self.canvas.set_selected(self.sel_layer, self.sel_multi)
        if not from_list:
            self._fill_layers()
        self._fill_layer_props()
        if self.sel_layer:
            self.rtabs.setCurrentIndex(0)

    def _fill_layers(self) -> None:
        g = self.cur()
        self._building_ui = True
        self.llist.clear()
        names = {p["id"]: p["name"] for p in self.pieces_of(g)} if g else {}
        for L in reversed(DZ.layers(g) if g else []):
            ico = {"text": "text", "image": "image", "shape": "rect", "stripes": "layers", "pattern": "palette",
                   "trim": "line"}.get(L["type"], "image")
            it = QListWidgetItem(I.icon(ico), f"{L['name']}  ·  {names.get(L['piece'], L['piece'])}"
                                 + ("  🔒" if L.get("locked") else ""))
            it.setData(Qt.UserRole, L["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if L.get("visible", True) else Qt.Unchecked)
            it.setToolTip("Marca o desmarca para mostrar u ocultar la capa")
            self.llist.addItem(it)
            if L["id"] == self.sel_layer:
                self.llist.setCurrentItem(it)
        sel = set(self._sel_ids())
        for i in range(self.llist.count()):
            it = self.llist.item(i)
            it.setSelected(it.data(Qt.UserRole) in sel)
        self._building_ui = False

    def _fill_layer_props(self) -> None:
        L = self._cur_layer()
        self.art_box.setVisible(L is not None)
        self.no_layer.setVisible(L is None)
        if L is None:
            return
        g = self.cur()
        pcs = self.pieces_of(g)
        self._building_ui = True
        self.place_cb.clear()
        self.place_cb.addItem("Elegir…", None)
        for pid, nm in DZ.placements(pcs):
            self.place_cb.addItem(nm, pid)
        self.lpiece.clear()
        for p in pcs:
            self.lpiece.addItem(p["name"], p["id"])
        self.lpiece.setCurrentIndex(max(0, self.lpiece.findData(L["piece"])))
        for k, sp in self.spins.items():
            sp.blockSignals(True)
            sp.setValue(float(L.get(k, 0.0)) / 10.0 if k != "rot" else L.get("rot", 0.0))
            sp.blockSignals(False)
            sp.setEnabled(DZ.movable(L))
            show = (k != "h" or L["type"] in DZ.VECTOR_KINDS) and L["type"] != "trim"
            sp.setVisible(show)
            self.spin_lbls[k].setVisible(show)
        self.place_cb.setEnabled(L["type"] != "trim")
        txt = DZ.size_text(L) if L["type"] != "image" else f"Alto {DZ.height_mm(L) / 10:.1f} cm".replace(".", ",")
        dpi = DZ.effective_dpi(L)
        if dpi is None:
            txt += " · vectorial: se imprime nítido a cualquier tamaño" if L["type"] == "image" else ""
        else:
            txt += f" · {dpi:.0f} ppp a este tamaño"
            if dpi < DZ.MIN_DPI:
                txt += f"<br><span style='color:{T.WARN}'>Poca resolución para imprimir a este tamaño (mejor ≥ " \
                       f"{DZ.MIN_DPI} ppp): redúcelo o usa un archivo mayor.</span>"
        self.size_lbl.setText(txt)
        self.opac.setValue(int(round(L.get("opacity", 1.0) * 100)))
        self.c_flip.setChecked(bool(L.get("flip_h")))
        self.c_wrap.setChecked(bool(L.get("wrap")))
        self.c_wrap.setEnabled(L["type"] != "trim")
        self.b_back.setVisible(L["piece"] == "front" and any(p["id"] == "back" for p in pcs))
        self.b_twin.setVisible(L["piece"] in DZ.MIRROR and any(p["id"] == DZ.MIRROR[L["piece"]] for p in pcs))
        self.b_trim.setVisible(L["type"] == "image")
        changed = L["type"] == "image" and DZ.original_changed(L)
        gone = DZ.art_missing(L)
        self.b_update.setVisible(changed or (gone and not DZ.original_missing(L)))
        note = ""
        if gone:
            note = "Falta la imagen que usaba el proyecto: no sale en la prenda ni al exportar. " + \
                   ("Vuelve a añadirla." if DZ.original_missing(L) else "Pulsa «Actualizar» para traerla del original.")
        elif changed:
            note = ("El diseño de Graphics ha cambiado" if L.get("design") else "El dibujo de VECTOR ha cambiado" if L.get("drawing")
                    else "El original ha cambiado") + \
                " desde que lo añadiste. El proyecto sigue usando su copia."
        elif DZ.original_missing(L):
            note = "El original ya no está en su carpeta; el proyecto usa su copia guardada."
        elif L["type"] == "image":
            note = ("Diseño de Graphics: " + DZ.design_name(L["orig"])) if L.get("design") and L.get("orig") \
                else ("Dibujo de VECTOR: " if L.get("drawing") else "Original: ") + os.path.basename(L.get("orig") or "")
        self.orig_lbl.setText(note)
        self.text_box.setVisible(L["type"] == "text")
        piece = next((p for p in pcs if p["id"] == L["piece"]), None)
        self.style_box.setVisible(self.style.show_layer(L, piece))
        if L["type"] == "text":
            if self.ltext.toPlainText() != L.get("text", ""):
                self.ltext.setPlainText(L.get("text", ""))
            self.lfont.setCurrentFont(QFont(L.get("font") or "Arial"))
            self.c_bold.setChecked(bool(L.get("bold")))
            self.c_italic.setChecked(bool(L.get("italic")))
        self._building_ui = False

    def _layer_edited(self, lid: str, final: bool) -> None:
        g = self.cur()
        L = DZ.find(g, lid) if g else None
        if L is None:
            return
        last = getattr(self, "_live_piece", {}).get(lid, L["piece"])
        self._dirty_art |= {L["piece"], last}
        pcs = self.pieces_of(g)
        for i in self._sel_ids() + [lid]:         # el resto del conjunto se movió con ella
            o = DZ.find(g, i)
            if o is not None:
                self._dirty_art |= DZ.affected_pieces(o, pcs)
        if L.get("wrap"):                         # venía de otra pieza: su vecina también cambia
            self._dirty_art |= DZ.affected_pieces(dict(L, piece=last), pcs)
        self._live_piece = {lid: L["piece"]}
        if final:
            self._live_piece = {}
            nudge = self.canvas.nudged          # flechas del teclado: seguidas, un solo paso
            self.canvas.nudged = False
            self.commit(f"Colocar «{L['name']}»", key=f"nudge-{lid}" if nudge else None, what="art")
        else:
            self.art_timer.start()
            self._fill_layer_props()

    def _spin(self, key: str, val: float) -> None:
        L = self._cur_layer()
        if self._building_ui or L is None:
            return
        v = float(val) * (10.0 if key != "rot" else 1.0)
        label = {"w": "Ancho", "x": "Posición", "y": "Posición", "rot": "Giro", "h": "Alto"}[key]
        if key == "w" and not self._building_ui and L.get("w") != v:
            DZ.set_width(L, v)
            self.commit(f"{label} de «{L['name']}»", key=f"w-{L['id']}", what="art")
            return
        self._layer_set(key, v, f"{label} de «{L['name']}»", mkey=f"{key}-{L['id']}")

    def _apply_text(self) -> None:
        L, new = self._cur_layer(), self.ltext.toPlainText() or " "
        if L is None or L.get("text") == new:
            self.saved_lbl.setText(NEED_ART if L is None else "El texto ya está puesto en la prenda")
        else:
            self._layer_set("text", new, "Texto")

    def _layer_set(self, key: str, value, label: str, mkey: str | None = None) -> None:
        L = self._cur_layer()
        if self._building_ui or L is None or L.get(key) == value:
            return
        L[key] = value
        self.commit(label, key=mkey, what="art")

    def _layer_update(self, d: dict, label: str, mkey: str) -> None:
        L = self._cur_layer()
        if L is None:
            return
        L.update(d)
        self.commit(label, key=mkey or None, what="art")

    # --- fase 4: formas, rayas, texturas, ribetes, dorsal, combinaciones, lavado y forro
    def _ink(self, piece: str) -> tuple[str, str]:
        g = self.cur()
        dark = QColor(MA.resolve(g, self.defn(g), piece, None)["color"]).lightness() < 110
        return ("#F5F5F0", "#C8102E") if dark else ("#1D3557", "#C8102E")

    def add_vector(self, kind: str, **kw) -> None:
        g = self._needs_garment()
        piece = self._default_piece()
        if not g or piece is None:
            return
        ink, accent = self._ink(piece)
        L = DZ.new_layer(kind, piece, **kw)
        if kind == "shape":
            L["color"] = ink
        elif kind == "stripes":
            L["colors"] = [ink, accent]
        else:
            L["color"] = ink
        self._auto_place(L)                      # rayas y texturas: la pieza entera, recortadas a su contorno
        DZ.add_layer(g, L)
        self.sel_layer = L["id"]
        self.sel_multi = []
        self.commit(f"Añadir {L['name'].lower()}", what="art")

    def add_trim(self, motif: str) -> None:
        g = self._needs_garment()
        piece = self._default_piece()
        if not g or piece is None:
            return
        p = next(p for p in self.pieces_of(g) if p["id"] == piece)
        edges = DZ.trim_edges(p)
        if not edges:
            self.saved_lbl.setText("Esta pieza no tiene bordes para un ribete")
            return
        ink, accent = self._ink(piece)
        L = DZ.new_layer("trim", piece, edge=edges[0][0], motif=motif, color=ink, color2=accent)
        DZ.add_layer(g, L)
        self.sel_layer = L["id"]
        self.sel_multi = []
        self.commit("Añadir ribete", what="art")

    def add_jersey(self) -> None:
        g = self._needs_garment()
        if not g:
            return
        if "back" not in {p["id"] for p in self.pieces_of(g)}:
            self.saved_lbl.setText("Esta prenda no tiene espalda donde poner el nombre y el número")
            return
        dlg = KU.JerseyDialog(self, dark=self._ink("back")[0] == "#F5F5F0")
        if dlg.exec() != QDialog.Accepted:
            return
        new = DZ.add_jersey(g, self.pieces_of(g), **dlg.values())
        if new:
            self.sel_layer = new[0]["id"]
            self.sel_multi = []
            self.commit("Añadir dorsal", what="art")

    def _colorway(self, op: str, cid: str) -> None:
        g = self.cur()
        if not g:
            return
        if op == "save":
            name, ok = QInputDialog.getText(self, "Combinación de color", "Nombre:",
                                            text=f"Combinación {len(g.get('colorways', [])) + 1}")
            if not ok:
                return
            FD.add_colorway(g, name)
            self.commit("Guardar combinación de color", what="look")
        elif op == "apply" and FD.apply_colorway(g, cid):
            self._commit_or_say("Aplicar combinación de color", "all", "La prenda ya lleva esos colores")
        elif op == "update" and FD.update_colorway(g, cid):
            self._commit_or_say("Actualizar combinación de color", "look", "La combinación ya tenía esos colores")
        elif op == "rename":
            cw = next((c for c in g.get("colorways", []) if c["id"] == cid), None)
            name = KU.ask_rename(self, cw["name"]) if cw else None
            if name:
                FD.rename_colorway(g, cid, name)
                self.commit("Renombrar combinación de color", what="look")
        elif op == "delete":
            FD.remove_colorway(g, cid)
            self.commit("Borrar combinación de color", what="look")
        elif op == "brand":                     # fase 7 de BRAND: una combinación por color de la marca activa
            from brand_core import ecosystem as BE
            from brand_core import kit as BK
            from brand_core import model as BM
            b = BK.active(self.cfg)
            if not b or not BM.palette(b):
                QMessageBox.information(self, "Combinaciones de la marca",
                                        "No hay ninguna marca con colores todavía. Se hace en el panel «Marca» de "
                                        "Graphics o en Brand Studio.")
                return
            n = BE.add_garment_colorways(g, b)
            if n:
                self.commit(f"Combinaciones de la marca {b['name']}", what="look")
            else:
                QMessageBox.information(self, "Combinaciones de la marca",
                                        f"La prenda ya tiene las combinaciones de {b['name']}.")

    def _wash(self, wid: str, amount: float, _final: bool) -> None:
        g = self.cur()
        if g:
            FD.set_wash(g, wid, amount)
            self.commit("Lavado", key=f"wash-{g['id']}", what="look")

    def _lining(self, color: str) -> None:
        g = self.cur()
        if g:
            FD.set_lining(g, color or None)
            self.commit("Forro de la capucha" if color else "Quitar el forro", what="look")

    def _label_shape(self, shape: str) -> None:
        g = self.cur()
        if g and FD.label_shape(g) != shape:
            FD.set_label_shape(g, shape)
            self._dirty_art.add(FD.LABEL_PIECE)
            self.commit("Forma de la etiqueta", what="all")
            self._refresh_art({FD.LABEL_PIECE})

    def _layer_check(self, it) -> None:
        if self._building_ui:
            return
        g = self.cur()
        L = DZ.find(g, it.data(Qt.UserRole)) if g else None
        if L is None:
            return
        vis = it.checkState() == Qt.Checked
        group = self._sel_ids() if L["id"] in self._sel_ids() else [L["id"]]
        Ls = [x for x in (DZ.find(g, i) for i in group) if x is not None and x.get("visible", True) != vis]
        if Ls:
            for x in Ls:
                x["visible"] = vis
            what = f"«{Ls[0]['name']}»" if len(Ls) == 1 else f"{len(Ls)} capas"
            self.commit(("Mostrar " if vis else "Ocultar ") + what, what="art")

    def _layer_op(self, op: str, lid: str | None = None) -> None:
        g = self.cur()
        L = DZ.find(g, lid or self.sel_layer) if g else None
        if L is None:
            self.saved_lbl.setText(NEED_ART if g else NEED_GARMENT)
            return
        pcs = self.pieces_of(g)
        new = None
        if op in ("up", "down"):
            order = [x["id"] for x in DZ.layers(g)]
            DZ.move_layer(g, L["id"], 1 if op == "up" else -1)
            if [x["id"] for x in DZ.layers(g)] == order:
                self.saved_lbl.setText("Ya está " + ("encima" if op == "up" else "debajo") + " de todo lo de su pieza")
                return
            label = "Ordenar capas"
        elif op == "dup":
            new = DZ.duplicate(g, L["id"])
            label = "Duplicar capa"
        elif op == "lock":
            group = self._sel_ids() if L["id"] in self._sel_ids() else [L["id"]]
            lock = not L.get("locked")
            for i in group:
                x = DZ.find(g, i)
                if x is not None:
                    x["locked"] = lock
            label = ("Bloquear" if lock else "Desbloquear") + (" capa" if len(group) == 1 else f" {len(group)} capas")
        elif op == "delete":
            group = self._sel_ids() if L["id"] in self._sel_ids() else [L["id"]]
            for i in group:
                DZ.remove_layer(g, i)
            self.sel_layer, self.sel_multi = None, []
            self.canvas.set_selected(None)
            label = f"Quitar «{L['name']}»" if len(group) == 1 else f"Quitar {len(group)} capas"
        elif op == "back":
            new = DZ.copy_to_back(g, L["id"], pcs)
            if new is None:
                self.saved_lbl.setText("Este arte no se puede copiar a la espalda")
                return
            label = "Copiar a la espalda"
        elif op == "twin":
            new = DZ.mirror_to_twin(g, L["id"])
            if new is None:
                self.saved_lbl.setText("Esta pieza no tiene otra simétrica: vale en mangas y en piezas por pares")
                return
            label = "Duplicar en la pieza simétrica"
        elif op == "trim":
            if not DZ.trim(L):
                self.saved_lbl.setText("No había bordes vacíos que recortar")
                return
            label = "Recortar bordes vacíos"
        elif op == "update":
            if not L.get("orig"):
                self.saved_lbl.setText("Este arte se hizo aquí: no viene de ningún archivo que actualizar")
                return
            try:
                DZ.update_from_original(self.cfg, L)
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "Actualizar desde el original", claro(e))
                return
            label = "Actualizar desde el original"
        else:
            return
        if new is not None:
            self.sel_layer = new["id"]
            self.sel_multi = []
        self.commit(label, what="art")

    def _place(self, where) -> None:
        L = self._cur_layer()
        if where is None or L is None:
            return
        if DZ.place(L, where, self.pieces_of()):
            self._commit_or_say(f"Colocar en {self.place_cb.currentText().lower()}", "art", "El arte ya está ahí")

    def _default_piece(self) -> str | None:
        ids = [p["id"] for p in self.pieces_of()]
        if self.scope in ids:
            return self.scope
        return "front" if "front" in ids else (ids[0] if ids else None)

    def _auto_place(self, L: dict) -> None:
        DZ.auto_place(L, self.pieces_of())

    def add_image(self) -> None:
        g = self._needs_garment()
        if not g:
            return
        fns, _ = QFileDialog.getOpenFileNames(self, "Añadir imagen o SVG", os.path.expanduser("~"),
                                              "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.svg)")
        if fns:
            self._add_files(fns, self._default_piece(), None)

    def add_vectorized(self) -> None:
        """Foto o logo del disco → diálogo común «Convertir en vector» → capa SVG en la pieza (para estampar: el
        perfil de partida quita el fondo). El SVG queda en la biblioteca de vectores de AI Core y en el proyecto."""
        g = self._needs_garment()
        if not g:
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Convertir en vector", os.path.expanduser("~"),
                                            "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if not fn:
            return
        import vectorize_ui as VU
        from ai_core.vectorize import get_engine, profiles as VP
        name = os.path.splitext(os.path.basename(fn))[0]
        action, job_id = VU.convert_to_vector(self, fn, "fashion", (("place", "Colocar en la prenda"),), name=name,
                                              origin={"path": fn, "garment": g.get("id")}, profile=VP.LOGO)
        if action != "place" or not job_id:
            return
        try:
            rec = get_engine().import_as(job_id, "library", name=name)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Convertir en vector", claro(e))
            return
        # de qué foto sale (como Vector, Graphics y Edits): Library lo enlaza como «sale de»
        prof = (get_engine().record(job_id) or {}).get("profile")
        self._add_files([rec["path"]], self._default_piece(), None,
                        extra={"vectorized": {"job": job_id, "source": os.path.abspath(fn), "profile": prof}})

    def add_design(self, path: str, page: int | None = None, quiet: bool = False) -> bool:
        """Una página de un diseño de Graphics como capa de arte enlazada (`DZ.import_design`): se coloca en la pieza
        de siempre y avisa «El diseño de Graphics ha cambiado» cuando se cambie allí."""
        g = self.cur()
        piece = self._default_piece() if g and self.defn(g) is not None else None
        if piece is None:
            if not quiet:
                QMessageBox.information(self, "FASHION", "Abre o crea un proyecto con una prenda para llevar el "
                                                         "diseño a ella.")
            return False
        n = len(g.get("layers", []))
        self._add_files([path], piece, None, page=page)
        return len(g.get("layers", [])) > n

    def _files_dropped(self, paths: list, pid: str, x: float, y: float) -> None:
        self._add_files(paths, pid or self._default_piece(), (x, y) if pid else None)

    def _add_files(self, paths: list, piece: str | None, at, extra: dict | None = None,
                   page: int | None = None) -> None:
        g = self._needs_garment()
        if not g or piece is None:
            return
        added, errors = None, []
        for k, fn in enumerate(paths):
            try:
                if DZ.is_design_file(fn):     # diseño de Graphics: pintado y enlazado
                    L = DZ.new_layer("image", piece, name=DZ.design_name(fn), **DZ.import_design(self.cfg, fn, page))
                elif DZ.is_drawing_file(fn):  # dibujo de VECTOR: igual, pintado y enlazado
                    L = DZ.new_layer("image", piece, name=os.path.splitext(os.path.basename(fn))[0],
                                     **DZ.import_drawing(self.cfg, fn))
                else:
                    L = DZ.new_layer("image", piece, name=os.path.splitext(os.path.basename(fn))[0],
                                     **DZ.import_asset(self.cfg, fn))
                if DZ.layer_image(L, 64).isNull():
                    raise ValueError("no se puede leer la imagen")
                if extra:
                    L.update(copy.deepcopy(extra))
            except (OSError, ValueError) as e:
                errors.append(f"{os.path.basename(fn)}: {claro(e)}")
                continue
            self._auto_place(L)
            if at is not None:
                L["x"], L["y"] = at[0] + 15.0 * k, at[1] - 15.0 * k
            DZ.add_layer(g, L)
            added = L
        if errors:
            QMessageBox.warning(self, "Añadir imagen", "No se pudieron añadir:\n" + "\n".join(errors))
        if added:
            self.sel_layer = added["id"]
            self.commit("Añadir imagen" if len(paths) == 1 else "Añadir imágenes", what="art")

    def add_text(self) -> None:
        g = self._needs_garment()
        piece = self._default_piece()
        if not g or piece is None:
            return
        txt, ok = QInputDialog.getMultiLineText(self, "Añadir texto", "Texto:", "")
        if not ok or not txt.strip():
            return
        L = DZ.new_layer("text", piece, text=txt.strip(), name=txt.strip().splitlines()[0][:24])
        dark = QColor(MA.resolve(g, self.defn(g), piece, None)["color"]).lightness() < 110
        L["color"] = "#F5F5F0" if dark else "#141414"
        self._auto_place(L)
        DZ.add_layer(g, L)
        self.sel_layer = L["id"]
        self.sel_multi = []
        self.commit("Añadir texto", what="art")

    def _text_color(self) -> None:
        L = self._cur_layer()
        if L is None:
            return
        c = QColorDialog.getColor(QColor(L.get("color", "#111111")), self, "Color del texto")
        if c.isValid():
            self._layer_set("color", c.name().upper(), "Color del texto")

    # --- mover el diseño sobre la prenda 3D
    def _art_hit_3d(self, pid: str, xy) -> bool:
        L = self._cur_layer()
        return bool(L and DZ.movable(L) and L["piece"] == pid and DZ.hit(L, xy))

    def _art_dragged_3d(self, pid: str, x: float, y: float, phase: int) -> None:
        L = self._cur_layer()
        if L is None or not DZ.movable(L):
            return
        if phase == 0:
            self._grab3d = (L["x"] - x, L["y"] - y)
            return
        if phase == 1 and pid:
            if pid != L["piece"]:
                L["piece"] = pid
                self._grab3d = (0.0, 0.0)
            L["x"], L["y"] = x + self._grab3d[0], y + self._grab3d[1]
            self.canvas.update()
        self._layer_edited(L["id"], phase == 2)

    def _apply_bg(self, vw: dict) -> None:
        """Fondo liso o escena de estudio, y la sombra de ambiente (gobo) de la luz principal."""
        bg = vw.get("bg", "Oscuro")
        self.viewer.r.opts["scene"] = bg if bg in FGL.SCENES else None
        self.viewer.r.opts["bg"] = FGL.BACKGROUNDS.get(bg, FGL.SCENES.get(bg, {}).get("top", "#16171A"))
        self.viewer.r.opts["gobo"] = vw.get("gobo", "Ninguna")

    def _fov(self, v: int) -> None:
        if self._building_ui:
            return
        self.viewer.set_fov(float(v))
        g = self.cur()
        if g:
            g["view"]["fov"] = float(v)
            self.save_timer.start()

    def _camera_moved(self) -> None:
        g = self.cur()
        if g:
            g["view"]["yaw"] = round(self.viewer.cam.yaw, 1)
            g["view"]["pitch"] = round(self.viewer.cam.pitch, 1)
            self.save_timer.start()

    def _gl_failed(self, msg: str) -> None:
        self.gl_ok = False
        self.nogl.setText("La tarjeta gráfica de este equipo no puede enseñar la prenda en 3D "
                          f"(hace falta OpenGL 3.3: suele ser un controlador antiguo o el escritorio remoto).\n\n{msg[:300]}\n\n"
                          "El proyecto, el color, el material y las medidas siguen funcionando.")
        self.stack.setCurrentWidget(self.nogl)

    def send_to_dtf(self) -> None:
        """Fase 5: las zonas de impresión de la prenda elegida a un trabajo de WS-DTF (fashion_dtf.py)."""
        import free_export as FE
        import free_export_ui as FEU
        if FEU.deny(self, "fashion", FE.PRINT, "Enviar a DTF"):     # versión gratuita (D-274): taller, no
            return
        g = self.cur()
        if self.doc is None or g is None:
            QMessageBox.information(self, "Enviar a DTF", "Elige primero una prenda.")
            return
        if self.defn(g) is None:
            QMessageBox.information(self, "Enviar a DTF", "El modelo de esta prenda ya no está en el catálogo.")
            return
        import fashion_dtf_ui as XU
        dlg = XU.SendDialog(self.cfg, self.doc, g, self.defn(g), self)
        if dlg.exec() != QDialog.Accepted or not dlg.result_job:
            return
        job = dlg.result_job
        shell = self.window()
        if dlg.open_after.isChecked() and hasattr(shell, "open_workspace_file"):
            from dtf.store import STORE
            if shell.open_workspace_file(STORE.path_of(self.cfg, job["id"])):
                return
        QMessageBox.information(self, "Enviar a DTF", ("1 zona" if len(dlg.result_zones) == 1 else
                                f"{len(dlg.result_zones)} zonas") + f" en el trabajo «{job['name']}» de DTF PRODUCTION.")

    def _note_export(self, fn: str) -> None:
        """Lo exportado fuera de `fashion/` se cuenta a LIBRARY, derivado del proyecto (P6)."""
        import export_visible as EXV
        src = FD.path_of(self.cfg, self.doc["id"]) if self.doc else None
        EXV.note_exports([fn], src, "fashion")

    def export_techpack(self) -> None:
        """Ficha técnica en PDF de la prenda para la técnica elegida (fashion_techpack.py)."""
        import free_export as FE
        import free_export_ui as FEU
        if FEU.deny(self, "fashion", FE.PRINT, "La ficha técnica"):
            return
        import fashion_shots as SH
        import fashion_techpack as TP
        g = self.cur()
        if self.doc is None or g is None or self.defn(g) is None:
            QMessageBox.information(self, "Ficha técnica", "Elige primero una prenda.")
            return
        if not self._art_ready("Ficha técnica"):
            return
        ids = list(TP.TECHNIQUES)
        names = [TP.TECHNIQUES[t]["name"] for t in ids]
        name, ok = QInputDialog.getItem(self, "Ficha técnica", "Técnica de estampado:", names, 0, False)
        if not ok:
            return
        tech = ids[names.index(name)]
        fn, _ = QFileDialog.getSaveFileName(
            self, "Guardar la ficha técnica",
            self._save_name(g, "Documents", f" - ficha {name.split(' ')[0].lower()}.pdf"),
            "PDF (*.pdf)")
        if not fn:
            return
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            renders = None
            mesh = self.meshes.get(self._key(g))
            if mesh is not None and self.gl_ok:        # frente y espalda para la portada, si hay OpenGL
                if not hasattr(self, "_off"):
                    self._off = FGL.OffscreenRenderer()
                if self._off.ok:
                    renders = SH.product_shots(self._off, g, self.defn(g), mesh, self.pieces_of(g),
                                               dict(self.viewer.r.opts), long_side=1400,
                                               views=[("front", "frente"), ("back", "espalda")])
            s = TP.export(fn, self.doc, g, self.defn(g), tech, self.pieces_of(g), renders)
        except Exception as e:  # noqa: BLE001 — se informa
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Ficha técnica", f"No se pudo guardar: {claro(e)}")
            return
        QGuiApplication.restoreOverrideCursor()
        self._note_export(fn)
        n = len(s["zones"])
        msg = f"Ficha de {name} con {n} zona{'s' if n != 1 else ''}."
        if s["warnings"]:
            msg += "\n\nAvisos:\n• " + "\n• ".join(s["warnings"][:8])
        QMessageBox.information(self, "Ficha técnica", msg)

    def export_mobile(self) -> None:
        """Fase 6: la prenda ya caída, con su arte, a un `.pfgarment` para PhootFlow Pro (fashion_mobile.py)."""
        g = self.cur()
        if self.doc is None or g is None or self.defn(g) is None:
            QMessageBox.information(self, "Exportar para el móvil", "Elige primero una prenda.")
            return
        if not self._art_ready("Exportar para el móvil"):
            return
        import fashion_mobile as MO
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in g["name"]).strip() or "prenda"
        fn, _ = QFileDialog.getSaveFileName(self, "Exportar la prenda para el móvil",
                                            os.path.join(os.path.expanduser("~"), "Documents", safe + MO.EXT),
                                            f"Prenda de PhootFlow (*{MO.EXT})")
        if not fn:
            return
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            MO.export_file(fn, self.doc, g, self.defn(g), self.meshes.get(self._key(g)), self.drape_dir)
        except Exception as e:      # se informa
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Exportar para el móvil", f"No se pudo exportar la prenda: {claro(e)}")
            return
        QGuiApplication.restoreOverrideCursor()
        self._note_export(fn)
        QMessageBox.information(self, "Exportar para el móvil",
                                f"«{os.path.basename(fn)}» está listo ({os.path.getsize(fn) // 1024} KB).\n\n"
                                "Ábrelo en PhootFlow Pro › Moda. Cuando lo cambies allí, guárdalo y tráelo aquí con "
                                "Móvil › «Traer los cambios del móvil…».")

    def art_to_garments(self) -> None:
        """Fase 5: el arte de esta prenda (las capas elegidas, o todas) en otras del proyecto, recolocado
        (`fashion_transfer`). Volver a hacerlo pone al día las copias en lugar de duplicarlas."""
        import fashion_transfer as FT
        g = self.cur()
        title = "Llevar el arte a otras prendas"
        if self.doc is None or g is None:
            QMessageBox.information(self, title, "Elige primero una prenda.")
            return
        others = [x for x in self.doc["garments"] if x["id"] != g["id"] and self.defn(x) is not None]
        if not DZ.layers(g) or not others:
            QMessageBox.information(self, title, "Hace falta una prenda con arte y otra a la que llevarlo.")
            return
        every = "Todas las demás prendas"
        names = [every] + [f"{x['name']} · {x['size']}" for x in others]
        pick, ok = QInputDialog.getItem(self, title, "¿A qué prenda?", names, 0, False)
        if not ok:
            return
        targets = None if pick == every else [others[names.index(pick) - 1]["id"]]
        lids = self._sel_ids() or None
        res = FT.apply_to_many(self.doc, g["id"], self.pieces_of, targets, lids)
        skipped = [f"{n}: {why}" for r in res.values() for n, why in r["skipped"]]
        if any(r["added"] or r["updated"] for r in res.values()):
            self.commit("Llevar el arte a otras prendas", what="all")
        self.saved_lbl.setText(FT.summary(res))
        if skipped:
            QMessageBox.information(self, title, "Sin sitio en la otra prenda:\n" + "\n".join(dict.fromkeys(skipped)))

    def _art_ready(self, title: str) -> bool:
        """Si falta la imagen de alguna capa, se dice antes de exportar: saldría sin ella."""
        g = self.cur()
        gone = DZ.missing_art(g) if g else []
        return not gone or QMessageBox.question(
            self, title, "Falta la imagen de " + ", ".join(f"«{n}»" for n in gone[:6]) + ": saldrá sin ella.\n¿Seguir?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def _ready_mesh(self, title: str):
        """(prenda, malla caída) o None con el aviso."""
        g = self.cur()
        if self.doc is None or g is None or self.defn(g) is None:
            QMessageBox.information(self, title, "Elige primero una prenda.")
            return None
        mesh = self.meshes.get(self._key(g))
        if mesh is None:
            QMessageBox.information(self, title, "Espera a que la prenda termine de caer.")
            return None
        if not self._art_ready(title):
            return None
        return g, mesh

    def _save_name(self, g: dict, folder: str, ext: str) -> str:
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in g["name"]).strip() or "prenda"
        return os.path.join(os.path.expanduser("~"), folder, safe + ext)

    def export_glb(self) -> None:
        """Fase 4: la prenda ya caída, con su arte, a GLB (glTF 2.0) para tiendas en línea y AR (fashion_export3d)."""
        import free_export_ui as FEU
        if FEU.deny_path(self, "fashion", "x.glb"):     # versión gratuita (D-274): el 3D editable es de producción
            return
        got = self._ready_mesh("Exportar en 3D (GLB)")
        if not got:
            return
        g, mesh = got
        import fashion_export3d as X3
        fn, _ = QFileDialog.getSaveFileName(self, "Exportar la prenda en 3D", self._save_name(g, "Documents", ".glb"),
                                            "glTF binario (*.glb)")
        if not fn:
            return
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            X3.export_glb(fn, g, self.defn(g), mesh, self.pieces_of(g))
        except Exception as e:      # se informa
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Exportar en 3D (GLB)", f"No se pudo exportar la prenda: {claro(e)}")
            return
        QGuiApplication.restoreOverrideCursor()
        self._note_export(fn)
        wash = (g.get("wash") or {}).get("id", "none") != "none"
        self.saved_lbl.setText(f"GLB guardado ({os.path.getsize(fn) // 1024} KB)"
                               + (". El lavado de la tela no va en este formato" if wash else ""))

    def export_turntable(self) -> None:
        """Fase 4: vídeo MP4 de la prenda dando una vuelta, con la luz y el fondo del visor (fashion_export3d)."""
        import free_export_ui as FEU
        if not FEU.ask(self, "fashion"):               # versión gratuita (D-274): 2048 px, se dice una vez
            return
        got = self._ready_mesh("Vídeo girando")
        if not got:
            return
        g, mesh = got
        import fashion_export3d as X3
        from PySide6.QtWidgets import QProgressDialog
        fn, _ = QFileDialog.getSaveFileName(self, "Vídeo de la prenda girando", self._save_name(g, "Videos", ".mp4"),
                                            "Vídeo MP4 (*.mp4)")
        if not fn:
            return
        if not hasattr(self, "_off"):
            self._off = FGL.OffscreenRenderer()
        if not self._off.ok:
            QMessageBox.warning(self, "Vídeo girando", "La tarjeta gráfica no ha podido preparar el vídeo. Cierra otros programas y prueba otra vez.")
            return
        mann = self.manns.get(self._key(g)) if (g["view"].get("mannequin") or mesh.get("pose") == "hanging") else None
        dlg = QProgressDialog("Pintando la vuelta…", "Cancelar", 0, 100, self)
        dlg.setWindowTitle("Vídeo girando")
        dlg.setMinimumDuration(300)
        dlg.setWindowModality(Qt.WindowModal)      # mientras se pinta no se cambia la prenda ni se empieza otro

        def progress(done, total):
            dlg.setMaximum(total)
            dlg.setValue(done)
            QApplication.processEvents()
        try:
            out = X3.export_turntable(fn, self._off, g, self.defn(g), mesh, self.pieces_of(g),
                                      opts=dict(self.viewer.r.opts), mannequin=mann, progress=progress,
                                      cancelled=dlg.wasCanceled)
        except Exception as e:      # se informa
            dlg.close()
            QMessageBox.warning(self, "Vídeo girando", f"No se pudo hacer el vídeo: {claro(e)}")
            return
        dlg.close()
        if out:
            self._note_export(out)
            self.saved_lbl.setText(f"Vídeo guardado ({coma(X3.TURN_SECONDS):g} s)")

    def import_mobile(self) -> None:
        if self.doc is None:
            return
        import fashion_mobile as MO
        fn, _ = QFileDialog.getOpenFileName(self, "Traer los cambios del móvil", os.path.expanduser("~"),
                                            f"Prenda de PhootFlow (*{MO.EXT})")
        if not fn:
            return
        try:
            with open(fn, "rb") as f:
                data = f.read()
            head, _ = MO.unpack(data)
            proj = head.get("project") or {}
            if proj.get("id") != self.doc.get("id"):
                raise ValueError(f"Esta prenda es del proyecto «{proj.get('name') or '?'}». Ábrelo primero y vuelve a "
                                 "traer los cambios.")
            g, done = MO.apply_changes(self.cfg, self.doc, data)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Traer los cambios del móvil", claro(e))
            return
        if not done:
            QMessageBox.information(self, "Traer los cambios del móvil", "La prenda no tiene cambios del móvil.")
            return
        self.doc["active"] = g["id"]
        self.commit("Cambios del móvil", what="all")
        QMessageBox.information(self, "Traer los cambios del móvil",
                                f"«{g['name']}»: " + ", ".join(done) + ".\n\n"
                                "Con Ctrl+Z vuelve a como estaba.")

    def save_image(self) -> None:
        g = self._needs_garment()
        if not g:
            return
        if not self.gl_ok or self.stack.currentWidget() is not self.viewer:
            self.saved_lbl.setText("Espera a que la prenda termine de caer" if self.gl_ok
                                   else "Este equipo no puede pintar la prenda en 3D")
            return
        if not self._art_ready("Guardar imagen"):
            return
        import fashion_shots as SH
        kinds = ["Como se ve, al doble de tamaño", f"Como se ve, en 4K ({SH.LONG_SIDE} px)",
                 "Fotos de producto en 4K: frente, perfil y espalda sobre blanco"]
        kind, ok = QInputDialog.getItem(self, "Guardar imagen", "¿Qué imagen?", kinds, 0, False)
        import free_export_ui as FEU
        if not ok or not FEU.ask(self, "fashion"):     # versión gratuita (D-274): qué sale limitado, una vez
            return
        pics = os.path.join(os.path.expanduser("~"), "Pictures")
        if kind == kinds[2]:
            self._save_product_shots(g, pics)
            return
        fn, _ = QFileDialog.getSaveFileName(self, "Guardar imagen de la prenda", self._save_name(g, "Pictures", ".png"),
                                            "PNG (*.png)")
        if not fn:
            return
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            mesh = self.meshes.get(self._key(g))
            if kind == kinds[1] and mesh is not None:
                if not hasattr(self, "_off"):
                    self._off = FGL.OffscreenRenderer()
                mann = self.manns.get(self._key(g)) if (g["view"].get("mannequin")
                                                        or mesh.get("pose") == "hanging") else None
                img = SH.view_shot(self._off, g, self.defn(g), mesh, self.pieces_of(g), self.viewer.cam,
                                   (self.viewer.width(), self.viewer.height()), self.viewer.r.opts, mann) \
                    if self._off.ok else self.viewer.grab_image(SH.scale_for(self.viewer.width(), self.viewer.height()))
            else:
                img = self.viewer.grab_image(2.0)
        finally:
            QGuiApplication.restoreOverrideCursor()
        tmp = fn + ".tmp.png"                      # si falla, la que hubiera con ese nombre sigue entera
        try:
            if not img.save(tmp):
                raise OSError("no hay sitio en el disco o no se puede escribir en esa carpeta")
            os.replace(tmp, fn)
        except OSError as e:
            if os.path.exists(tmp):
                os.remove(tmp)
            QMessageBox.warning(self, "Guardar imagen", f"No se pudo guardar: {claro(e)}")
            return
        import free_export as FE
        FE.finish("fashion", [fn])
        self.saved_lbl.setText(f"Imagen guardada ({img.width()}×{img.height()} px)")

    def _save_product_shots(self, g: dict, start: str) -> None:
        import fashion_shots as SH
        mesh = self.meshes.get(self._key(g))
        if mesh is None:
            QMessageBox.information(self, "Fotos de producto", "Espera a que la prenda termine de caer.")
            return
        folder = QFileDialog.getExistingDirectory(self, "Carpeta para las fotos de producto", start)
        if not folder:
            return
        if not hasattr(self, "_off"):
            self._off = FGL.OffscreenRenderer()
        if not self._off.ok:
            QMessageBox.warning(self, "Fotos de producto", "La tarjeta gráfica no ha podido preparar las fotos. Cierra otros programas y prueba otra vez.")
            return
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            shots = SH.product_shots(self._off, g, self.defn(g), mesh, self.pieces_of(g), dict(self.viewer.r.opts))
            paths = SH.save_all(shots, folder, g["name"])
            import free_export as FE
            FE.finish("fashion", paths)                # versión gratuita (D-274)
        except OSError as e:
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Fotos de producto", claro(e))
            return
        QGuiApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Fotos de producto", f"{len(paths)} fotos de "
                                f"{SH.product_size().width()}×{SH.product_size().height()} px en «{folder}».")
