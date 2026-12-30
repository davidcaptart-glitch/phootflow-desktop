"""PRODUCT STUDIO: la ventana del espacio (Qt). Lógica en product/model, store y profiles.

Se monta con el kit común de los workspaces (`workspaces.view_kit`, docs/estilo_comun.md §2): sin QSS ni colores
propios. Secciones de esta versión (las de las fases siguientes salen del catálogo con `add_planned`: se ven con el
candado y «Próximamente», no se pulsan):
- Panel: los pasos del flujo con su estado real, marca, cliente, colección, categoría, carpeta de fotos, notas y la
  lista de proyectos.
- Productos: productos con SKU, categoría, atributos, variantes y etiquetas; sus fotos (importar copia a la carpeta
  de fotos del proyecto) con papel, origen, variante y ángulo; abrir una foto en Studio (revelado) o en Edits
  (retoque) con el `open_from_flow` del Shell.
- Categorías: el perfil de cada categoría (proporciones, tomas, requisitos, flujos) y usarlo en el proyecto.
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressDialog, QPushButton,
                               QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

import flow_assets as FA
import flow_history as FH
import icons as I
import product.cutout_ui as CUI
import product.model as PM
import product.profiles as PP
import product.scene_ui as SUI
import product.store as PS
import product.thumbs as PT
import product.workflows as W
import theme
import ui as UI
import workspaces.space_help as SHELP
import workspaces.photowall as PW
import workspaces.view_kit as VK
import workspaces.wall as WL
from product.work import TITLE, WorkMixin
from workspaces import photo_sessions as PSS
from workspaces.strip_icons import LazyIcons, blank
from textos import claro, coma

APP = "PhootFlow"
LINK_TEXT = {"ok": "", "modified": "La foto ha cambiado desde que se importó.",
             "missing": "No se encuentra la foto (se movió o se borró)."}
PHOTO_FILTER = "Fotos (" + " ".join("*" + e for e in sorted(FA.PHOTO_EXT | FA.IMAGE_EXT)) + ");;Todos los archivos (*)"
# claves antiguas de sección → páginas del kit
SECTION_KEYS = {"dashboard": "panel", "project": "panel"}
PATH = WL.PAPER + 1                 # la foto de cada hoja del Panel


def _btn(text: str, kind: str = "ghost", icon: str | None = None, tip: str = "") -> QPushButton:
    return VK.button(text, kind, icon, tip)


def _label(text: str, kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


class NewProjectDialog(QDialog):
    def __init__(self, parent, profiles: dict, folder: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Nuevo proyecto de producto")
        self.setMinimumWidth(520)
        f = QFormLayout(self)
        self.name = QLineEdit("Proyecto sin título")
        self.brand = QLineEdit()
        self.client = QLineEdit()
        self.collection = QLineEdit()
        self.category = QComboBox()
        for p in profiles.values():
            self.category.addItem(p["name"], p["id"])
        self.category.setCurrentIndex(max(0, self.category.findData(PP.DEFAULT)))
        row = QHBoxLayout()
        self.folder = QLineEdit(folder)
        self.folder.setPlaceholderText("Carpeta donde se guardan las fotos del proyecto")
        b = _btn("Elegir…", "ghost", "folder")
        b.clicked.connect(self._pick)
        row.addWidget(self.folder, 1)
        row.addWidget(b)
        f.addRow("Nombre", self.name)
        f.addRow("Marca", self.brand)
        f.addRow("Cliente", self.client)
        f.addRow("Colección", self.collection)
        f.addRow("Categoría", self.category)
        f.addRow("Carpeta de fotos", row)
        f.addRow(_label("Las fotos que importes se copian a «Originales» dentro de esa carpeta (el archivo de "
                        "partida no se toca) y Studio y Edits guardan allí sus ajustes.", "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _pick(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Carpeta de fotos del proyecto", self.folder.text())
        if d:
            self.folder.setText(os.path.normpath(d))

    def _ok(self) -> None:
        if not self.folder.text().strip():
            QMessageBox.information(self, TITLE, "Elige la carpeta donde se guardarán las fotos del proyecto.")
            return
        self.accept()


class ProductView(QWidget, WorkMixin):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.open_in = getattr(host, "open_from_flow", None)
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self._steps: list[dict] = []
        self._wf_undo: dict = {}        # imagen → ajustes de Studio de antes del flujo (esta sesión)
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self._save)
        self.profiles = PP.all_profiles(cfg_dir)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("product", layout="route")     # propuesta C (docs/estilo_comun.md §6)
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.frame.add_page("panel", "Panel", "info", self._dashboard_page())
        self.frame.add_page("products", "Productos", "image", self._products_page())
        self.cutout = CUI.CutoutPage(self)
        self.frame.add_page("cutout", "Recorte", "crop", self.cutout)
        self.scene = SUI.ScenePage(self)
        self.frame.add_page("scene", "Escena", "studio_photo", self.scene)
        from product import shop_ui as SHU
        self.shop = SHU.ShopPage(self)
        self.frame.add_page("shop", "Tienda", "export", self.shop)
        self.frame.add_page("categories", "Categorías", "sliders", self._categories_page())
        self.frame.add_planned()
        self._sides()
        self.frame.pageChanged.connect(self._go)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self._fill_categories()
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: proyectos, nombre editable, estado de guardado, deshacer y rehacer."""
        fr = self.frame
        b = UI.icon_button("folder", "Proyectos: nuevo, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nuevo proyecto…", self.new_project)
        m.addAction(I.icon("open", 16), "Abrir un archivo de proyecto…", self.open_file)
        a1 = m.addAction("Duplicar este proyecto", self.duplicate_project)
        m.addSeparator()
        a2 = m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        a3 = m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        a4 = m.addAction(I.icon("trash", 16), "Eliminar este proyecto (a la papelera)", self.delete_project)
        VK.menu_needs(m, lambda: self.doc is not None, a1, a2, a3, a4)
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
        self.b_help = SHELP.install(fr)              # «?» y F1: la ficha del espacio

    def _sides(self) -> None:
        """La tira de productos (manda en todas las páginas) y las propiedades con el siguiente paso."""
        fr = self.frame
        self.strip = fr.strip("Productos", add=self.new_product, add_tip="Añadir un producto",
                              empty="Aún no hay productos. Añade el primero con ＋.")
        self.strip_icons = LazyIcons(self.strip, self._strip_pixmap, blank("image"))
        self.strip.picked.connect(self.pick_product)
        self.strip.opened.connect(lambda _id: self.show_section("products"))
        self.strip.menuAsked.connect(self._strip_menu)
        self.props = fr.props()
        for key, title in (("sku", "SKU"), ("role", "Papel de la foto"), ("cut", "Recorte")):
            self.props.fact(key, title)
        self.props.table("Proyecto", [("brand", "Marca"), ("products", "Productos"), ("photos", "Fotos"),
                                      ("category", "Categoría")])
        fr.sides_for("categories", strip=False)

    def _strip_pixmap(self, aid: str) -> QPixmap | None:
        rec = self.doc["assets"].get(aid) if self.doc else None
        t = PT.thumbnail(self.cfg, rec) if rec else None
        return QPixmap(t) if t else None

    def _strip_menu(self, pid: str, pos) -> None:
        self.strip.set_current(pid)
        self.pick_product(pid)
        m = QMenu(self)
        m.addAction(I.icon("image", 16), "Ver su ficha", lambda: self.show_section("products"))
        m.addAction(I.icon("crop", 16), "Recortar el fondo", lambda: self.cutout_for(pid))
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Quitar del proyecto…", self.remove_product)
        m.exec(pos)

    def current_pid(self) -> str:
        """El producto elegido: el mismo en la ficha, Recorte, Escena y Tienda."""
        it = self.pr_list.currentItem()
        return it.data(Qt.UserRole) if it else ""

    def pick_product(self, pid: str) -> None:
        row = next((i for i in range(self.pr_list.count()) if self.pr_list.item(i).data(Qt.UserRole) == pid), -1)
        if row < 0 or row == self.pr_list.currentRow():
            return
        self._commit_field()
        self.pr_list.setCurrentRow(row)                 # rellena la ficha
        page = {"cutout": self.cutout, "scene": self.scene, "shop": self.shop}.get(self.frame.current())
        if page is not None:
            page.refresh()

    def _commit_field(self) -> None:
        """Lo que se está escribiendo se apunta donde toca antes de pasar a otro producto, foto o proyecto: si no, la
        referencia de uno acababa en el siguiente."""
        w = QApplication.focusWidget()
        if isinstance(w, QLineEdit) and self.isAncestorOf(w):
            w.clearFocus()

    def _refresh_strip(self) -> None:
        items = []
        for p in (self.doc["products"] if self.doc else []):
            im = next((x for x in p["images"] if x["role"] == "principal"), p["images"][0] if p["images"] else None)
            n = sum(not x["process"] for x in p["images"])
            items.append((p["id"], p["name"], "Sin fotos" if not n else "1 foto" if n == 1 else f"{n} fotos",
                          im["asset"] if im else "", not n))
        self.strip_icons.fill(items, self.current_pid())

    def _next_steps(self) -> dict:
        """Paso → (texto, lo que hace, página donde se hace)."""
        go = self.show_section
        return {"products": ("Añadir un producto", self.new_product, ""),
                "photos": ("Añadir las fotos", self._next_photos, ""),
                "edit": ("Revelar en Studio", self._next_edit, ""),
                "cutout": ("Recortar el fondo", lambda: go("cutout"), "cutout"),
                "scene": ("Poner en escena", lambda: go("scene"), "scene"),
                "shop": ("Preparar la tienda", lambda: go("shop"), "shop")}

    def _next_photos(self) -> None:
        """Al primer producto que no tiene fotos, a importarlas."""
        p = next((x for x in self.doc["products"] if not any(not im["process"] for im in x["images"])), None)
        if p:
            self.pick_product(p["id"])
        self.show_section("products")
        self._refresh_strip()
        self.import_photos()

    def _next_edit(self) -> None:
        if self._cur_image() is None:
            p = next((x for x in self.doc["products"] if x["images"]), None)
            if p:
                self.pick_product(p["id"])
        self.show_section("products")
        im = self._cur_image()
        if im is not None and im["process"]:            # estaba elegido un recorte: se revela su foto
            im = next((x for x in self._cur_product()["images"] if not x["process"]), None)
            if im:
                self._refresh_images(select=im["id"])
        self.open_image("studio")

    def _refresh_props(self) -> None:
        """Lo del producto y la foto elegidos, el resumen del proyecto y el siguiente paso."""
        d, pr = self.doc, self.props
        p, im = self._cur_product(), self._cur_image()
        pr.set_fact("sku", (p["sku"] or "Sin referencia") if p else "", warn=bool(p and not p["sku"]))
        pr.set_fact("role", " · ".join(x for x in (PM.ROLES[im["role"]], im["angle"]) if x) if im else "")
        cuts = [x for x in p["images"] if x["process"] == "cutout"] if p else []
        pr.set_fact("cut", "" if not p or not p["images"] else "Hecho" if len(cuts) == 1 else
                    f"{len(cuts)} hechos" if cuts else "Sin recortar", warn=not cuts)
        prof = self.profiles.get(d["category"]) if d else None
        ims = [i for x in d["products"] for i in x["images"]] if d else []       # sin mirar el disco
        nv = sum(len(x["variants"]) for x in d["products"]) if d else 0
        nc = sum(1 for i in ims if i["process"] == "cutout")
        pr.set_row("brand", d["brand"] if d else "")
        pr.set_row("products", "" if not d else f"{len(d['products'])}" + (f" · {nv} variantes" if nv > 1 else
                                                                            " · 1 variante" if nv else ""))
        pr.set_row("photos", "" if not d else f"{sum(not i['process'] for i in ims)}" + (("" if not nc else " · 1 recorte" if nc == 1 else f" · {nc} recortes")))
        pr.set_row("category", prof["name"] if prof else "")
        steps = {x["key"]: x["state"] for x in self._steps}
        for page, keys in (("products", ("products", "photos")), ("cutout", ("cutout",)), ("scene", ("scene",)),
                           ("shop", ("shop",))):
            self.frame.set_done(page, all(steps.get(k) == "done" for k in keys))
        todo, cur = self._next_steps(), self.frame.current()
        keys = [k for k in steps if k in todo]
        last = max((i for i, k in enumerate(keys) if steps[k] == "done"), default=-1)
        # lo que sigue a lo último hecho; lo saltado antes (revelar, por ejemplo) solo si ya no queda nada delante
        nxt = next((todo[k] for k in keys[last + 1:] + keys[:last + 1] if steps[k] != "done" and todo[k][2] != cur), None)
        pr.set_next(*(nxt[:2] if nxt else ("", None)))

    def _dashboard_page(self) -> QWidget:
        page = VK.Page("Product Studio", "El proyecto abierto: en qué paso está, de qué marca es y dónde viven sus "
                                         "fotos.")
        self.p_page = page
        self.p_title = page.h1
        b_new = page.primary("  Nuevo proyecto", "plus")
        b_new.clicked.connect(self.new_project)
        main, side = VK.Card("De quién es"), VK.Card("Tus proyectos")
        self.p_main = main
        self.p_lost = VK.Notice("warn", "Decir dónde está…", self._change_folder)
        page.add(self.p_lost)
        self.p_steps = page.add(QWidget())
        self.steps_row = UI.FlowLayout(self.p_steps)        # a 1366 px los pasos siguen en otra línea
        self.p_summary = _label("", "muted")
        main.add(self.p_summary)
        self.p_form = QWidget()
        f = QFormLayout(self.p_form)
        f.setContentsMargins(0, 6, 0, 0)
        f.setRowWrapPolicy(QFormLayout.WrapAllRows)
        self.p_fields = {}
        for key, label, hint in (("brand", "Marca", "Marca del producto"), ("client", "Cliente", "Quién encarga"),
                                 ("collection", "Colección", "Temporada, campaña o línea")):
            e = QLineEdit()
            e.setPlaceholderText(hint)
            e.editingFinished.connect(lambda k=key, w=e: self._set_field(k, w.text().strip()))
            self.p_fields[key] = e
            f.addRow(label, e)
        self.p_category = QComboBox()
        self.p_category.activated.connect(lambda _: self._set_field("category", self.p_category.currentData()))
        f.addRow("Categoría", self.p_category)
        frow = QHBoxLayout()
        self.p_folder = _label("", "meta")
        b_fold = _btn("Cambiar…", "ghost", "folder", "La carpeta se movió: elige su sitio nuevo y las fotos de "
                                                     "dentro se vuelven a encontrar")
        b_fold.clicked.connect(self._change_folder)
        frow.addWidget(self.p_folder, 1)
        frow.addWidget(b_fold)
        f.addRow("Carpeta de fotos", frow)
        self.p_notes = QPlainTextEdit()
        self.p_notes.setPlaceholderText("Encargo, entregas, referencias del cliente…")
        self.p_notes.setFixedHeight(90)
        self.p_notes.textChanged.connect(lambda: self._set_field("notes", self.p_notes.toPlainText(), merge=True))
        f.addRow("Notas", self.p_notes)
        main.add(self.p_form)
        self.p_empty = VK.Card()
        blank_ = self.p_empty.add(VK.Blank("product", "", "", "", lambda: self.new_product() if self.doc else self.new_project()), 1)
        self.p_blank_t, self.p_blank, self.b_blank = blank_.title, blank_.text, blank_.button
        self.big = PW.BigThumbs(self)
        self.big.ready.connect(self._big_ready)
        self.p_wall = WL.Wall(VK.space_color(VK._ws("product")))
        self.p_wall.setToolTip("Clic: verlo en Productos")
        self.p_wall.itemClicked.connect(lambda it: self._from_panel(it.data(Qt.UserRole)))
        self.p_wall.itemActivated.connect(lambda it: self._from_panel(it.data(Qt.UserRole)))
        self.proj_list = QListWidget()
        self.proj_list.setMinimumHeight(130)
        self.proj_list.setObjectName("list")
        self.proj_list.itemDoubleClicked.connect(lambda it: self.open_project(it.data(Qt.UserRole)))
        side.add(self.proj_list, 1)
        row = QHBoxLayout()
        b_open = _btn("Abrir", "ghost", "open")
        b_open.clicked.connect(lambda: self.proj_list.currentItem() and
                               self.open_project(self.proj_list.currentItem().data(Qt.UserRole)))
        VK.needs(self.proj_list, b_open, tip="Elige antes un proyecto de la lista")
        b_new2 = _btn("Nuevo", "ghost", "plus")
        b_new2.clicked.connect(self.new_project)
        row.addWidget(b_open)
        row.addWidget(b_new2)
        row.addStretch(1)
        side.add(row)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.p_wall, 1)
        lv.addWidget(self.p_empty, 1)
        PW.beside(page, (left, 5), (PW.column((main, 0), (side, 1)), 2))
        return page

    def _from_panel(self, pid: str) -> None:
        self.pick_product(pid)
        self.show_section("products")

    def _show_products(self) -> None:
        """Los productos, en grande, cada uno con su foto principal."""
        has, ps = self.doc is not None, self.doc["products"] if self.doc else []
        self.p_wall.clear()
        for p in ps:
            im = next((x for x in p["images"] if x["role"] == "principal"), p["images"][0] if p["images"] else None)
            path = self.doc["assets"][im["asset"]]["path"] if im else ""
            n = sum(not x["process"] for x in p["images"])
            it = QListWidgetItem(I.icon("image", 64), p["name"])
            it.setData(Qt.UserRole, p["id"])
            it.setData(WL.NOTE, p["sku"] or "Sin referencia")
            it.setData(WL.TAG, "Sin fotos" if not n else "1 foto" if n == 1 else f"{n} fotos")
            it.setData(PATH, path)
            it.setData(WL.PAPER, theme.SURFACE)
            pm = self.big.get(path) if path else None
            if pm is not None:
                it.setData(WL.PIC, pm)
            self.p_wall.addItem(it)
        self.p_wall.setVisible(bool(ps))
        self.p_empty.setVisible(not ps)
        self.p_blank_t.setText("El primer producto" if has else "Tu primer proyecto de producto")
        self.p_blank.setText("Regístralo con su nombre y su referencia, y añade sus fotos." if has else
                             "Un proyecto reúne los productos de una marca, un cliente o una colección con sus fotos.")
        self.b_blank.setText("  Añadir un producto" if has else "  Nuevo proyecto")

    def _big_ready(self, path: str) -> None:
        for n in range(self.p_wall.count()):
            if (it := self.p_wall.item(n)).data(PATH) == path:
                it.setData(WL.PIC, self.big.get(path))

    def _products_page(self) -> QWidget:
        page = VK.Page("Productos", "Cada producto con su SKU, atributos y variantes, y sus fotos. Las fotos se copian a "
                                    "«Originales» de la carpeta del proyecto y se revelan o retocan en Studio y Edits.")
        self.b_new_prod = page.ghost("Nuevo producto", "plus")
        self.b_new_prod.clicked.connect(self.new_product)
        fw, iw = page.row("Ficha", "Fotos", stretches=(3, 4))

        # --- el producto elegido (se ve y se elige en la tira)
        self.pr_list = QListWidget(page)
        self.pr_list.hide()
        self.pr_list.currentItemChanged.connect(lambda *_: self._load_product())
        self.b_del_prod = _btn("Quitar el producto", "ghost", "trash", "Quitarlo del proyecto (sus fotos no se borran)")
        self.b_del_prod.clicked.connect(self.remove_product)

        # --- ficha del producto
        self.pr_empty = VK.note("Registra un producto para empezar: nombre, SKU, categoría y sus fotos.", "empty")
        fw.add(self.pr_empty)
        self.pr_form = QWidget()
        f = QFormLayout(self.pr_form)
        f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        f.setContentsMargins(0, 0, 0, 0)
        self.pr_name = QLineEdit()
        self.pr_name.editingFinished.connect(lambda: self._set_product(name=self.pr_name.text().strip()))
        self.pr_sku = QLineEdit()
        self.pr_sku.setPlaceholderText("Referencia o código")
        self.pr_sku.editingFinished.connect(lambda: self._set_product(sku=self.pr_sku.text().strip()))
        self.pr_cat = QComboBox()
        self.pr_cat.activated.connect(lambda _: self._set_product(category=self.pr_cat.currentData()))
        self.pr_tags = QLineEdit()
        self.pr_tags.setPlaceholderText("Separadas por comas")
        self.pr_tags.editingFinished.connect(
            lambda: self._set_product(tags=[t.strip() for t in self.pr_tags.text().split(",") if t.strip()]))
        f.addRow("Nombre", self.pr_name)
        f.addRow("SKU", self.pr_sku)
        f.addRow("Categoría", self.pr_cat)
        f.addRow("Etiquetas", self.pr_tags)
        self.attr = QTableWidget(0, 2)
        self.attr.setHorizontalHeaderLabels(["Atributo", "Valor"])
        self.attr.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.attr.verticalHeader().hide()
        self.attr.setMinimumHeight(120)
        self.attr.itemChanged.connect(lambda *_: self._attrs_from_table())
        arow = QHBoxLayout()
        b_add_attr = _btn("Añadir atributo", "ghost", "plus", "Material, medidas, capacidad, color…")
        b_add_attr.clicked.connect(self._add_attr)
        b_del_attr = _btn("Quitar", "ghost", "minus")
        b_del_attr.clicked.connect(self._del_attr)
        VK.needs(self.attr, b_del_attr, tip="Elige antes un atributo de la tabla")
        arow.addWidget(b_add_attr)
        arow.addWidget(b_del_attr)
        arow.addStretch(1)
        aw = QWidget()
        al = QVBoxLayout(aw)
        al.setContentsMargins(0, 0, 0, 0)
        al.addWidget(self.attr)
        al.addLayout(arow)
        f.addRow("Atributos", aw)
        self.var_list = QListWidget()
        self.var_list.setObjectName("list")
        self.var_list.setMaximumHeight(110)
        vrow = QHBoxLayout()
        b_add_var = _btn("Añadir variante", "ghost", "plus", "Color, talla, acabado, pack…")
        b_add_var.clicked.connect(self._add_variant)
        b_del_var = _btn("Quitar", "ghost", "minus")
        b_del_var.clicked.connect(self._del_variant)
        VK.needs(self.var_list, b_del_var, tip="Elige antes una variante de la lista")
        vrow.addWidget(b_add_var)
        vrow.addWidget(b_del_var)
        vrow.addStretch(1)
        vw = QWidget()
        vl = QVBoxLayout(vw)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.addWidget(self.var_list)
        vl.addLayout(vrow)
        f.addRow("Variantes", vw)
        self.pr_notes = QPlainTextEdit()
        self.pr_notes.setMaximumHeight(90)
        self.pr_notes.textChanged.connect(
            lambda: self._set_product(notes=self.pr_notes.toPlainText(), _merge=True))
        f.addRow("Notas", self.pr_notes)
        self.pr_profile = _label("", "muted")
        f.addRow("", self.pr_profile)
        fw.add(self.pr_form)
        dr = QHBoxLayout()
        dr.addWidget(self.b_del_prod)
        dr.addStretch(1)
        fw.add(dr)
        fw.lay.addStretch(1)

        # --- fotos
        iv = iw.lay
        ir = QHBoxLayout()
        ir.addStretch(1)
        self.b_import = _btn("  Importar fotos…", "ghost", "image",
                             "RAW, JPG, TIFF, PNG… Se copian a «Originales» de la carpeta del proyecto")
        self.b_import.clicked.connect(self.import_photos)
        self.b_scan = _btn("  Escanear en 3D…", "ghost", "part3d", "Con fotos del móvil: sale un modelo a tamaño real y con color")
        self.b_scan.clicked.connect(self.scan)
        ir.addWidget(self.b_scan)
        ir.addWidget(self.b_import)
        iv.addLayout(ir)
        self.im_list = QListWidget()
        self.im_list.setObjectName("grid")
        self.im_list.setViewMode(QListWidget.IconMode)
        PW.fit_icons(self.im_list, low=146, ratio=1.0, foot=22, high=PT.SIDE + 18)
        self.im_list.setResizeMode(QListWidget.Adjust)
        self.im_list.setMovement(QListWidget.Static)
        self.im_list.setWordWrap(True)
        self.im_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.im_list.currentItemChanged.connect(lambda *_: self._load_image())
        self.im_list.itemDoubleClicked.connect(lambda *_: self.open_image("studio"))
        iv.addWidget(self.im_list, 1)
        self.im_form = QWidget()
        g = QFormLayout(self.im_form)
        g.setContentsMargins(0, 6, 0, 0)
        self.im_role = QComboBox()
        for k, n in PM.ROLES.items():
            self.im_role.addItem(n, k)
        self.im_role.activated.connect(lambda _: self._set_image(role=self.im_role.currentData()))
        self.im_origin = QComboBox()
        for k, n in PM.ORIGINS.items():
            self.im_origin.addItem(n, k)
        self.im_origin.setToolTip("Solo «Fotografía» y «Fotografía editada» son documentales: lo generado o "
                                  "reconstruido nunca pasa por foto del producto real")
        self.im_origin.activated.connect(lambda _: self._set_image(origin=self.im_origin.currentData()))
        self.im_variant = QComboBox()
        self.im_variant.activated.connect(lambda _: self._set_image(variant=self.im_variant.currentData()))
        self.im_angle = QLineEdit()
        self.im_angle.setPlaceholderText("Frontal, 3/4, perfil, cenital, detalle de la tapa…")
        self.im_angle.editingFinished.connect(lambda: self._set_image(angle=self.im_angle.text().strip()))
        self.im_state = _label("", "meta")
        self.im_file = _label("", "meta")
        g.addRow("Papel", self.im_role)
        g.addRow("Origen", self.im_origin)
        g.addRow("Variante", self.im_variant)
        g.addRow("Ángulo", self.im_angle)
        g.addRow("Edición", self.im_state)
        wrow = QHBoxLayout()
        self.im_flow = QComboBox()
        for wid, w in W.all_workflows().items():
            self.im_flow.addItem(w["name"], wid)
            self.im_flow.setItemData(self.im_flow.count() - 1, w["description"], Qt.ToolTipRole)
        self.b_flow = _btn("Aplicar en Studio", "ghost", "studio",
                           "Escribe los ajustes de revelado del flujo en la foto (solo esos; lo demás de Studio "
                           "se conserva)")
        self.b_flow.clicked.connect(self.apply_workflow)
        self.b_flow_undo = _btn("", "ghost", "undo", "Dejar los ajustes de Studio como estaban antes del flujo")
        self.b_flow_undo.clicked.connect(self.undo_workflow)
        wrow.addWidget(self.im_flow, 1)
        wrow.addWidget(self.b_flow)
        wrow.addWidget(self.b_flow_undo)
        g.addRow("Flujo", wrow)
        g.addRow("Archivo", self.im_file)
        iv.addWidget(self.im_form)
        self.im_link = VK.note("", "warn")
        iv.addWidget(self.im_link)
        lrow = QHBoxLayout()
        self.b_accept = _btn("Aceptar el cambio", "ghost", "check")
        self.b_accept.clicked.connect(self._accept_change)
        self.b_relink = _btn("Buscar la foto…", "ghost", "search")
        self.b_relink.clicked.connect(self._relink)
        lrow.addWidget(self.b_accept)
        lrow.addWidget(self.b_relink)
        lrow.addStretch(1)
        iv.addLayout(lrow)
        brow = UI.FlowLayout()              # con la tira y las propiedades, los que no caben siguen debajo
        self.b_studio = _btn("Revelar en Studio", "ghost", "studio", "Exposición, color, nitidez, ruido, "
                                                                     "perspectiva y lente (doble clic)")
        self.b_studio.clicked.connect(lambda: self.open_image("studio"))
        self.b_edits = _btn("Retocar en Edits", "ghost", "edits", "Capas, máscaras, retoque y quitar fondo")
        self.b_edits.clicked.connect(lambda: self.open_image("edits"))
        self.b_cut = _btn("Recortar el fondo", "ghost", "crop", "Separar el producto del fondo (página Recorte)")
        self.b_cut.clicked.connect(self.open_cutout)
        self.b_rm_img = _btn("", "ghost", "x", "Quitar la foto de la ficha (el archivo no se borra)")
        self.b_rm_img.clicked.connect(self.remove_image)
        brow.addWidget(self.b_studio)
        brow.addWidget(self.b_edits)
        brow.addWidget(self.b_cut)
        self.b_scene = _btn("Poner en escena", "ghost", "studio_photo", "Fondo, suelo, sombras y reflejo "
                                                                         "(página Escena)")
        self.b_scene.clicked.connect(self.open_scene)
        brow.addWidget(self.b_scene)
        brow.addWidget(self.b_rm_img)
        iv.addLayout(brow)
        return page

    def _categories_page(self) -> QWidget:
        page = VK.Page("Categorías", "Perfiles por tipo de producto: proporciones, tomas recomendadas, requisitos de "
                                     "imagen y flujos de fotografía. Son datos, no reglas fijas: los incluidos son un "
                                     "punto de partida.")
        self.b_use_cat = page.ghost("Usar en este proyecto", "check")
        self.b_use_cat.setToolTip("La categoría elegida pasa a ser la del proyecto")
        self.b_use_cat.clicked.connect(lambda: self.c_list.currentItem() and
                                       self._set_field("category", self.c_list.currentItem().data(Qt.UserRole)))
        lv, rv = page.row("Categorías", "Perfil", stretches=(2, 3))
        self.c_list = QListWidget()
        self.c_list.setObjectName("list")
        self.c_list.currentItemChanged.connect(lambda *_: self._load_category())
        page.fill()
        lv.add(self.c_list, 1)
        self.c_detail = _label("", "")
        self.c_detail.setTextFormat(Qt.RichText)
        self.c_detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        rv.add(self.c_detail, 1)
        return page

    # ------------------------------------------------------------------ navegación
    def _go(self, key: str) -> None:
        if key == "cutout":
            self.cutout.refresh()
        elif key == "scene":
            self.scene.refresh()
        elif key == "shop":
            self.shop.refresh()
            self.props.set_quiet(True)      # la página ya tiene su acción principal
        if key not in ("panel", ""):
            self._steps = PM.pipeline(self.doc) if self.doc else []
            self._refresh_strip()
            self._refresh_props()
        if key == "panel":
            self._fill_projects()
            self._refresh_dashboard()       # lo guardado en Recorte, Escena o Tienda

    def show_section(self, key: str) -> None:
        key = SECTION_KEYS.get(key, key)
        if key in self.frame.keys() and not self.frame.is_locked(key):
            self.frame.go(key)
        else:
            self.frame.go("panel")

    # ------------------------------------------------------------------ proyectos
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("product/last", "")
        if last and os.path.isfile(PS.STORE.path_of(self.cfg, last)):
            self.open_project(last)
        else:
            self._fill_projects()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("product/last", doc["id"])
        self._refresh_all()

    def new_project(self) -> None:
        if not self.free():
            return
        self.save_now()
        dlg = NewProjectDialog(self, self.profiles)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            doc = PS.create(self.cfg, dlg.name.text().strip() or "Proyecto sin título", dlg.folder.text().strip(),
                            dlg.category.currentData() or PP.DEFAULT, dlg.brand.text(), dlg.client.text(),
                            dlg.collection.text())
        except OSError as e:
            QMessageBox.warning(self, TITLE, f"No se pudo crear el proyecto:\n{claro(e)}")
            return
        self._set_doc(doc)
        self.show_section("products")

    def open_project(self, pid: str) -> None:
        if not pid or not self.free():
            return
        self.save_now()
        try:
            doc = PS.STORE.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo abrir el proyecto:\n{claro(e)}")
            return
        doc = PS.STORE.recover(self.cfg, pid, doc, lambda: QMessageBox.question(
            self, TITLE, "Este proyecto tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?") == QMessageBox.Yes)
        self._set_doc(doc)

    def open_path(self, path: str) -> bool:
        """Abrir un .pfproduct (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc = PS.STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        self.open_project(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir proyecto", "", f"Proyectos de producto (*{PM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_project(self) -> None:
        if not self.doc or not self.free():
            return
        self.save_now()
        self._set_doc(PS.duplicate(self.cfg, self.doc))

    def delete_project(self) -> None:
        if not self.doc or not self.free():
            return
        r = QMessageBox.question(self, TITLE, f"¿Mover «{self.doc['name']}» a la papelera de PRODUCT STUDIO? Se "
                                 "puede recuperar desde el menú de proyectos. La carpeta de fotos no se toca.")
        if r != QMessageBox.Yes:
            return
        self.save_timer.stop()
        PS.STORE.save(self.cfg, self.doc, version=False)
        PS.STORE.delete(self.cfg, self.doc["id"])
        self.qs.remove("product/last")
        self._set_doc(None)
        self.show_section("dashboard")

    def restore_deleted(self) -> None:
        items = PS.STORE.deleted_projects(self.cfg)
        if not items:
            QMessageBox.information(self, TITLE, "La papelera de PRODUCT STUDIO está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar proyecto", "Proyecto eliminado:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            PS.STORE.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, claro(e))
            return
        self.open_project(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            try:
                PS.STORE.snapshot(self.cfg, self.doc, label.strip())
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
                return
            if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
                self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc or not self.free():
            return
        vs = PS.STORE.versions(self.cfg, self.doc["id"])
        if not vs:
            QMessageBox.information(self, TITLE, "Este proyecto todavía no tiene versiones guardadas.")
            return
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) +
                 (f"  ·  {x['label']}" if x["label"] else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        self.save_now()
        folder = self.doc["folder"]
        try:
            PS.STORE.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
            doc = PS.STORE.restore_version(vs[names.index(choice)]["path"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo volver a esa versión:\n{claro(e)}")
            return
        doc["id"] = self.doc["id"]
        if folder:
            PM.rebase(doc, folder)              # si la carpeta se movió después de guardar la versión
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
        self._commit_field()
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        self.doc.clear()
        self.doc.update(PM.normalize(doc))
        self.save_timer.start()
        self._refresh_all()

    def save_now(self) -> None:
        self._commit_field()
        self._save()

    def _save(self) -> None:
        """El guardado solo: no toca lo que se está escribiendo."""
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            if self.saved_lbl.text().startswith("Cambios"):     # deshecho hasta lo guardado: ya no falta nada
                self.saved_lbl.setText("Guardado")
            return
        try:
            PS.STORE.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            PS.STORE.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def showEvent(self, e) -> None:
        """Al volver de Studio o Edits, Recorte, Escena y Tienda enseñan la foto como la has dejado."""
        super().showEvent(e)
        if self.doc is not None and self.frame.current() not in ("panel", "categories", ""):
            QTimer.singleShot(0, self._came_back)

    def _came_back(self) -> None:
        if self.doc is None or self._busy:
            return
        cur = self.frame.current()
        if cur in ("cutout", "scene"):
            getattr(self, cur).refresh()
        elif cur == "shop" and self.shop.currentIndex() == 0:
            self.shop.refresh()
        elif cur == "products":
            self._load_image()

    def shutdown(self) -> None:
        self.shop.shutdown()
        self.big.stop()
        if self.running():
            self.stop_background()
            self._changed("Trabajo en marcha")
        self.save_now()

    # ------------------------------------------------------------------ proyecto
    def _rename(self) -> None:
        t = self.name.text().strip()
        if self.doc and t and t != self.doc["name"]:
            self.doc["name"] = t[:120]
            self._changed("Renombrar")
            self._refresh_dashboard()

    def _set_field(self, key: str, value, merge: bool = False) -> None:
        if self._loading or not self.doc or value is None or self.doc.get(key) == value:
            return
        self.doc[key] = value
        self._changed("Datos del proyecto", key=f"project-{key}" if merge else None)
        if key == "category":
            self._refresh_dashboard()
            self._load_product()

    def _change_folder(self) -> None:
        if not self.doc or not self.free():
            return
        d = QFileDialog.getExistingDirectory(self, "Carpeta de fotos del proyecto", self.doc["folder"])
        if not d:
            return
        lost, was = PM.lost_folder(self.doc), self.doc["folder"]
        n = PM.rebase(self.doc, os.path.normpath(d))
        self._changed("Cambiar la carpeta de fotos")
        self._refresh_all()
        if n:
            self.saved_lbl.setText(PM.n_of(n, "foto encontrada", "fotos encontradas") + " en la carpeta nueva")
        elif lost:
            QMessageBox.information(self, TITLE, "En esa carpeta no están las fotos de este proyecto. Elige la que tiene "
                                    "dentro «Originales», «Recortes» o «Tienda».")
            PM.rebase(self.doc, was)
            self._changed("Cambiar la carpeta de fotos")
            self._refresh_all()

    # ------------------------------------------------------------------ productos
    def _cur_product(self) -> dict | None:
        it = self.pr_list.currentItem()
        return PM.product(self.doc, it.data(Qt.UserRole)) if (it and self.doc) else None

    def new_product(self) -> None:
        if not self.doc:
            return
        name, ok = QInputDialog.getText(self, "Nuevo producto", "Nombre del producto:")
        if not ok or not name.strip():
            return
        self._commit_field()
        p = PM.add_product(self.doc, name.strip())
        self._changed("Nuevo producto")
        self._refresh_products(select=p["id"])
        self.pr_sku.setFocus()

    def remove_product(self) -> None:
        p = self._cur_product()
        if not p:
            return
        r = QMessageBox.question(self, TITLE, f"¿Quitar «{p['name']}» del proyecto? Sus fotos siguen en la carpeta "
                                 "del proyecto; se puede deshacer con Ctrl+Z.")
        if r == QMessageBox.Yes and PM.remove_product(self.doc, p["id"]):
            self._changed("Quitar producto")
            self._refresh_products()

    def _set_product(self, _merge: bool = False, **fields) -> None:
        p = self._cur_product()
        if self._loading or p is None or all(p.get(k) == v for k, v in fields.items()):
            return
        if "name" in fields and not fields["name"]:
            return
        PM.set_product(self.doc, p["id"], **fields)
        self._changed("Cambiar producto", key=f"product-{p['id']}-{','.join(fields)}" if _merge else None)
        it = self.pr_list.currentItem()
        if it and ("name" in fields or "sku" in fields):
            it.setText(self._product_text(p))
            self._refresh_strip()
        if "category" in fields:
            self._load_product()
        self._refresh_dashboard()

    def _attrs_from_table(self) -> None:
        if self._loading:
            return
        rows = []
        for r in range(self.attr.rowCount()):
            k, v = self.attr.item(r, 0), self.attr.item(r, 1)
            rows.append([k.text() if k else "", v.text() if v else ""])
        self._set_product(attributes=[x for x in rows if x[0].strip()], _merge=True)

    def _add_attr(self) -> None:
        if self._cur_product() is None:
            return
        self._loading = True
        r = self.attr.rowCount()
        self.attr.insertRow(r)
        self.attr.setItem(r, 0, QTableWidgetItem(""))
        self.attr.setItem(r, 1, QTableWidgetItem(""))
        self._loading = False
        self.attr.editItem(self.attr.item(r, 0))

    def _del_attr(self) -> None:
        r = self.attr.currentRow()
        if r >= 0:
            self.attr.removeRow(r)
            self._attrs_from_table()

    def _add_variant(self) -> None:
        p = self._cur_product()
        if not p:
            return
        name, ok = QInputDialog.getText(self, "Nueva variante", "Nombre de la variante (color, talla, acabado…):")
        if ok and name.strip():
            PM.add_variant(self.doc, p["id"], name.strip())
            self._changed("Añadir variante")
            self._load_product()

    def _del_variant(self) -> None:
        p, it = self._cur_product(), self.var_list.currentItem()
        if p and it:
            PM.remove_variant(self.doc, p["id"], it.data(Qt.UserRole))
            self._changed("Quitar variante")
            self._load_product()

    # ------------------------------------------------------------------ fotos
    def _cur_image(self) -> dict | None:
        p, it = self._cur_product(), self.im_list.currentItem()
        return PM.image(self.doc, p["id"], it.data(Qt.UserRole)) if (p and it) else None

    def scan(self) -> None:
        import scan_ui
        scan_ui.open_scan(self.host or self.window())

    def import_photos(self) -> None:
        p = self._cur_product()
        if not p:
            return
        if not self.folder_ok():
            return
        start = self.qs.value("product/import_dir", "") or self.doc["folder"]
        paths, _ = QFileDialog.getOpenFileNames(self, f"Importar fotos de «{p['name']}»", start, PHOTO_FILTER)
        if not paths:
            return
        self.qs.setValue("product/import_dir", os.path.dirname(paths[0]))
        dlg = QProgressDialog("Copiando las fotos…", "Parar", 0, len(paths), self)     # con 2.000 son minutos
        dlg.setWindowTitle(TITLE)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(400)
        new, tried, error = [], 0, ""
        for i, path in enumerate(paths):
            dlg.setValue(i)
            if dlg.wasCanceled():
                break
            try:
                new += PM.import_photos(self.doc, p["id"], [path])
            except OSError as e:
                error = str(e)
                break
            tried += 1
        dlg.reset()
        dlg.deleteLater()
        if error:           # lo copiado hasta aquí se queda en la ficha
            QMessageBox.warning(self, TITLE, f"Se han copiado {len(new)} de {len(paths)} fotos y ha habido que parar:\n"
                                             f"{error}")
        if new:
            self._changed("Importar fotos")
            self._refresh_images(select=new[0]["id"])
            self._refresh_dashboard()
        skipped = tried - len(new)
        if skipped:
            self.saved_lbl.setText(PM.n_of(skipped, "foto no añadida: ya estaba o no es una foto", "fotos no añadidas: ya estaban o no son fotos"))

    def open_image(self, env: str) -> None:
        im = self._cur_image()
        if im is None:
            return
        path = PM.image_path(self.doc, im)
        if not os.path.isfile(path):
            QMessageBox.warning(self, TITLE, "No se encuentra la foto. Usa «Buscar la foto…».")
            return
        if self.open_in is None:
            QMessageBox.information(self, TITLE, path)
            return
        self.save_now()
        self.open_in(env, path)

    def remove_image(self) -> None:
        p, im = self._cur_product(), self._cur_image()
        if p and im and PM.remove_image(self.doc, p["id"], im["id"]):
            self._changed("Quitar foto")
            self._refresh_images()
            self._refresh_dashboard()

    def _set_image(self, **fields) -> None:
        p, im = self._cur_product(), self._cur_image()
        if self._loading or im is None or all(im.get(k) == v for k, v in fields.items()):
            return
        PM.set_image(self.doc, p["id"], im["id"], **fields)
        self._changed("Cambiar foto", key=f"image-{im['id']}-{','.join(fields)}")
        self._refresh_images(select=im["id"])
        self._refresh_dashboard()

    def _accept_change(self) -> None:
        p, im = self._cur_product(), self._cur_image()
        if im:
            PM.accept_change(self.doc, p["id"], im["id"])
            self._changed("Aceptar cambio de la foto")
            self._refresh_images(select=im["id"])

    def _relink(self) -> None:
        p, im = self._cur_product(), self._cur_image()
        if not im:
            return
        f, _ = QFileDialog.getOpenFileName(self, "Buscar la foto", self.doc["folder"], PHOTO_FILTER)
        if f:
            try:
                PM.relink(self.doc, p["id"], im["id"], f)
            except ValueError as e:
                QMessageBox.warning(self, TITLE, claro(e))
                return
            self._changed("Volver a enlazar")
            self._refresh_images(select=im["id"])

    def open_cutout(self) -> None:
        p, im = self._cur_product(), self._cur_image()
        if p and im and not im["process"]:
            self.frame.go("cutout")
            self.cutout.select(p["id"], im["id"])

    def cutout_for(self, pid: str) -> None:
        """A «Recorte» con ese producto y su primera foto (desde «Tienda», cuando le falta el recorte)."""
        p = PM.product(self.doc, pid)
        photos = [im for im in (p["images"] if p else []) if not im["process"]]
        self.pick_product(pid)
        self.frame.go("cutout")
        if photos:
            im = next((x for x in photos if x["role"] == "principal"), photos[0])
            self.cutout.select(pid, im["id"])

    def open_scene(self) -> None:
        p, im = self._cur_product(), self._cur_image()
        if p and im and im["process"] == "cutout":
            self.frame.go("scene")
            self.scene.select(p["id"], im["id"])

    def _default_workflow(self, p: dict) -> str:
        flows = (self.profiles.get(p["category"]) or {}).get("workflows", [])
        ids = [f for f in flows if f in W.all_workflows()]
        return ids[0] if ids else "catalogo"

    def apply_workflow(self) -> None:
        p, im = self._cur_product(), self._cur_image()
        wid = self.im_flow.currentData()
        if not (p and im and wid) or im["process"]:
            return
        path = PM.image_path(self.doc, im)
        ch = W.changes(path, wid)
        if PM.edit_state(path)["studio"] and ch:
            ask = QMessageBox.question(
                self, TITLE, f"La foto ya tiene revelado en Studio. El flujo «{W.get(wid)['name']}» cambia "
                             f"{PM.n_of(len(ch), 'ajuste')} de luz y color; el resto se conserva.\n\n¿Aplicarlo?")
            if ask != QMessageBox.Yes:
                return
        try:
            prev = W.apply(path, wid)
        except OSError as e:
            QMessageBox.warning(self, TITLE, f"No se pudieron guardar los ajustes de Studio:\n{claro(e)}")
            return
        self._wf_undo.setdefault(im["id"], prev)
        PM.set_image(self.doc, p["id"], im["id"], workflow=wid)
        self._changed("Aplicar flujo")
        self._load_image()
        self._refresh_dashboard()
        self.saved_lbl.setText(f"Flujo «{W.get(wid)['name']}» aplicado: ábrela en Studio para afinarlo")

    def undo_workflow(self) -> None:
        p, im = self._cur_product(), self._cur_image()
        if not (p and im) or im["id"] not in self._wf_undo:
            return
        W.restore(PM.image_path(self.doc, im), self._wf_undo.pop(im["id"]))
        PM.set_image(self.doc, p["id"], im["id"], workflow="")
        self._changed("Quitar flujo")
        self._load_image()
        self._refresh_dashboard()

    # ------------------------------------------------------------------ categorías
    def _fill_categories(self) -> None:
        self.profiles = PP.all_profiles(self.cfg)
        for combo in (self.p_category, self.pr_cat):
            combo.blockSignals(True)
            combo.clear()
        self.pr_cat.addItem("La del proyecto", "")
        self.c_list.clear()
        for p in self.profiles.values():
            self.p_category.addItem(p["name"], p["id"])
            self.pr_cat.addItem(p["name"], p["id"])
            it = QListWidgetItem(p["name"] + ("" if p.get("origin") == "incluida" else "  ·  " + p.get("origin", "")))
            it.setData(Qt.UserRole, p["id"])
            self.c_list.addItem(it)
        for combo in (self.p_category, self.pr_cat):
            combo.blockSignals(False)
        self.c_list.setCurrentRow(0)

    def _profile_html(self, p: dict) -> str:
        pf, wf = p["preflight"], PP.workflows()
        rows = [("Proporciones", ", ".join(PP.ratio_label(r) for r in p["ratios"])),
                ("Tomas recomendadas", ", ".join(PM.ROLES[s] for s in p["shots"])),
                ("Flujos de fotografía", ", ".join(wf[w] for w in p["workflows"]) or "—"),
                ("Lado largo mínimo", f"{pf['min_long_px']} px"),
                ("Ocupación del producto", f"{coma(pf['fill_min']):g}–{coma(pf['fill_max']):g} % del encuadre"),
                ("Fondo", PP.BACKGROUNDS[pf["background"]]),
                ("Escenas", ", ".join(PP.plain(x) for x in p["scenes"]) or "—"),
                ("Iluminación", ", ".join(PP.plain(x) for x in p["lighting"]) or "—")]
        body = "".join(f"<tr><td style='color:{theme.MUTED};padding:3px 14px 3px 0'>{k}</td><td>{v}</td></tr>"
                       for k, v in rows)
        return (f"<h3>{p['name']}</h3><table>{body}</table><p style='color:{theme.MUTED}'>{p['notes']}</p>"
                f"<p style='color:{theme.FAINT}'>Se comprueban en «Tienda», al revisar cada foto; la medida "
                f"la pone cada tienda online: no hay requisitos universales.</p>")

    def _load_category(self) -> None:
        it = self.c_list.currentItem()
        p = self.profiles.get(it.data(Qt.UserRole)) if it else None
        self.c_detail.setText(self._profile_html(p) if p else "")
        self.b_use_cat.setEnabled(bool(p and self.doc and self.doc["category"] != p["id"]))

    # ------------------------------------------------------------------ refrescos
    def _refresh_all(self) -> None:
        has = self.doc is not None
        self.name.setEnabled(has)
        self.name.setText(self.doc["name"] if has else "")
        if not has:
            self.saved_lbl.setText("")
        self.frame.set_enabled("products", has)
        self.frame.set_enabled("cutout", has)
        self.frame.set_enabled("scene", has)
        self.frame.set_enabled("shop", has)
        self._refresh_dashboard()
        self._refresh_products()
        self.cutout.refresh()
        self.scene.refresh()
        self._fill_projects()
        self._load_category()
        self._refresh_actions()

    def _refresh_actions(self) -> None:
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        if self.hist:
            self.b_undo.setToolTip("Deshacer " + self.hist.next_undo().lower() + " (Ctrl+Z)")
            self.b_redo.setToolTip("Rehacer " + self.hist.next_redo().lower() + " (Ctrl+Y)")

    def _refresh_dashboard(self) -> None:
        has = self.doc is not None
        self._steps = PM.pipeline(self.doc) if has else []
        self._refresh_strip()
        self._refresh_props()
        self._show_products()
        self.p_main.setVisible(has)
        self.p_steps.setVisible(has)
        self.p_lost.setVisible(False)
        VK.clear_layout(self.steps_row)
        if not has:
            self.p_page.set_title("Product Studio", "Los productos de una marca, con sus fotos.")
            self.p_summary.setText("")
            return
        self._loading = True
        self.p_page.set_title("Los productos", "En qué paso está el proyecto y de quién es.")        # el nombre ya está arriba
        for i, step in enumerate(self._steps):
            if i:
                self.steps_row.addWidget(_label("›", "stepLine"))
            b = QPushButton(("✓ " if step["state"] == "done" else "") + step["label"])
            b.setObjectName({"done": "stepDone", "next": "stepNext"}.get(step["state"], "step"))
            b.setEnabled(step["state"] != "unavailable")
            b.setToolTip(step["detail"] if step["state"] != "unavailable"
                         else "Todavía no está en esta versión de PRODUCT STUDIO")
            target = {"photos": "products", "edit": "products"}.get(step["key"], step["key"])
            b.clicked.connect(lambda _=False, t=target: self.show_section(t))
            self.steps_row.addWidget(b)
        s = PM.summary(self.doc)
        parts = [PM.n_of(s["products"], "producto"), PM.n_of(s["images"], "imagen", "imágenes")]
        if s["variants"]:
            parts.append(PM.n_of(s["variants"], "variante"))
        if s["generated"]:
            parts.append(f"{s['generated']} hechas con IA o 3D" if s["generated"] > 1 else "1 hecha con IA o 3D")
        if s["broken_links"]:
            parts.append("⚠ " + PM.n_of(s["broken_links"], "ha cambiado o no se encuentra", "han cambiado o no se encuentran"))
        self.p_summary.setText("  ·  ".join(parts))
        for k, e in self.p_fields.items():
            if not e.hasFocus():
                e.setText(self.doc[k])
        self.p_category.setCurrentIndex(max(0, self.p_category.findData(self.doc["category"])))
        self.p_lost.say("No encuentro la carpeta de las fotos" if PM.lost_folder(self.doc) else "",
                        "Si la has movido, dime dónde está: los recortes, las escenas y la tienda siguen igual.")
        folder = self.doc["folder"]
        self.p_folder.setToolTip(folder)                          # entera, al pasar el ratón: en la ficha, las dos últimas
        self.p_folder.setText(PSS.short(folder) + ("" if not folder or os.path.isdir(folder) else "  (no se encuentra)")
                              if folder else "Sin carpeta: las fotos se enlazan donde están")
        if self.p_notes.toPlainText() != self.doc["notes"]:
            self.p_notes.setPlainText(self.doc["notes"])
        self._loading = False

    def _fill_projects(self) -> None:
        self.proj_list.clear()
        for p in PS.STORE.list_projects(self.cfg):
            when = time.strftime("%d/%m/%Y", time.localtime(p["modified"]))
            extra = " · ".join(x for x in (p.get("brand"), p.get("client")) if x)
            it = QListWidgetItem(f"{p['name']}" + (f" · {extra}" if extra else "") +
                                 f"\n{PM.n_of(p['products'], 'producto')} · {PM.n_of(p['images'], 'imagen', 'imágenes')} · {when}")
            it.setData(Qt.UserRole, p["id"])
            if self.doc and p["id"] == self.doc["id"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.proj_list.addItem(it)

    def _product_text(self, p: dict) -> str:
        return p["name"] + (f"  ·  {p['sku']}" if p["sku"] else "") + "\n" + PM.n_of(sum(not x["process"] for x in p["images"]), "foto")

    def _refresh_products(self, select: str | None = None) -> None:
        cur = select or (self.pr_list.currentItem().data(Qt.UserRole) if self.pr_list.currentItem() else None)
        self.pr_list.blockSignals(True)
        self.pr_list.clear()
        for p in (self.doc["products"] if self.doc else []):
            it = QListWidgetItem(self._product_text(p))
            it.setData(Qt.UserRole, p["id"])
            self.pr_list.addItem(it)
            if p["id"] == cur:
                self.pr_list.setCurrentItem(it)
        if self.pr_list.currentItem() is None and self.pr_list.count():
            self.pr_list.setCurrentRow(0)
        self.pr_list.blockSignals(False)
        self._refresh_strip()
        self.b_new_prod.setEnabled(self.doc is not None)
        self._load_product()

    def _load_product(self) -> None:
        p = self._cur_product()
        self.pr_form.setVisible(p is not None)
        self.pr_empty.setVisible(p is None)
        self.b_del_prod.setVisible(p is not None)
        self.b_import.setEnabled(p is not None)
        if p is None:
            self._refresh_images()
            return
        self._loading = True
        if not self.pr_name.hasFocus():
            self.pr_name.setText(p["name"])
        if not self.pr_sku.hasFocus():
            self.pr_sku.setText(p["sku"])
        self.pr_cat.setCurrentIndex(max(0, self.pr_cat.findData(p["category"])))
        if not self.pr_tags.hasFocus():
            self.pr_tags.setText(", ".join(p["tags"]))
        self.attr.setRowCount(0)
        for k, v in p["attributes"]:
            r = self.attr.rowCount()
            self.attr.insertRow(r)
            self.attr.setItem(r, 0, QTableWidgetItem(k))
            self.attr.setItem(r, 1, QTableWidgetItem(v))
        self.var_list.clear()
        for v in p["variants"]:
            it = QListWidgetItem(v["name"])
            it.setData(Qt.UserRole, v["id"])
            self.var_list.addItem(it)
        if self.pr_notes.toPlainText() != p["notes"]:
            self.pr_notes.setPlainText(p["notes"])
        prof = PP.get(self.cfg, PM.effective_category(self.doc, p))
        have = {im["role"] for im in p["images"]}
        missing = [PM.ROLES[s] for s in prof["shots"] if s not in have]
        self.pr_profile.setText(f"Perfil «{prof['name']}»: proporciones "
                                f"{', '.join(PP.ratio_label(r) for r in prof['ratios'])}" +
                                (f". Tomas que faltan: {', '.join(missing)}." if missing else
                                 ". Tiene todas las tomas recomendadas."))
        self._loading = False
        self._refresh_images()

    def _refresh_images(self, select: str | None = None) -> None:
        p = self._cur_product()
        cur = select or (self.im_list.currentItem().data(Qt.UserRole) if self.im_list.currentItem() else None)
        self.im_list.blockSignals(True)
        self.im_list.clear()
        links = PM.links(self.doc, p["images"]) if p else {}
        for im in (p["images"] if p else []):
            rec = self.doc["assets"][im["asset"]]
            thumb = PT.thumbnail(self.cfg, rec)
            icon = QIcon(QPixmap(thumb)) if thumb else I.icon("image", 64)
            mark = "★ " if im["role"] == "principal" else ""
            warn = "  ⚠" if links.get(im["id"]) != "ok" else ""
            gen = "  ◇" if not PM.is_documentary(im) else ""
            it = QListWidgetItem(icon, f"{mark}{PM.ROLES[im['role']]}{gen}{warn}")
            it.setData(Qt.UserRole, im["id"])
            it.setToolTip(f"{PM.ORIGINS[im['origin']]}\n{rec['path']}")
            self.im_list.addItem(it)
            if im["id"] == cur:
                self.im_list.setCurrentItem(it)
        if self.im_list.currentItem() is None and self.im_list.count():
            self.im_list.setCurrentRow(0)
        self.im_list.blockSignals(False)
        self._load_image()

    def _load_image(self) -> None:
        im = self._cur_image()
        for w in (self.im_form, self.b_studio, self.b_edits, self.b_cut, self.b_scene, self.b_rm_img):
            w.setVisible(im is not None)
        if im is None:
            self.im_link.setText("")
            self.b_accept.hide()
            self.b_relink.hide()
            self._refresh_props()
            return
        self._loading = True
        p = self._cur_product()
        path = PM.image_path(self.doc, im)
        self.im_role.setCurrentIndex(max(0, self.im_role.findData(im["role"])))
        self.im_origin.setCurrentIndex(max(0, self.im_origin.findData(im["origin"])))
        self.im_variant.clear()
        self.im_variant.addItem("Todas / sin variante", "")
        for v in p["variants"]:
            self.im_variant.addItem(v["name"], v["id"])
        self.im_variant.setCurrentIndex(max(0, self.im_variant.findData(im["variant"])))
        if not self.im_angle.hasFocus():
            self.im_angle.setText(im["angle"])
        st = PM.edit_state(path)
        self.im_state.setText(" · ".join(x for x, on in (("Revelado en Studio", st["studio"]),
                                                          ("Capas en Edits", st["edits"])) if on) or "Sin editar")
        self.im_file.setText(PSS.short(path, 3))
        self.im_file.setToolTip(path)
        self.im_flow.setCurrentIndex(max(0, self.im_flow.findData(im["workflow"] or self._default_workflow(p))))
        self.b_flow_undo.setEnabled(im["id"] in self._wf_undo)
        for w in (self.im_flow, self.b_flow, self.b_cut):
            w.setEnabled(not im["process"])
        self.b_cut.setVisible(not im["process"])
        self.b_scene.setVisible(im["process"] == "cutout")
        for b in (self.b_studio, self.b_edits):
            b.setVisible(im["process"] != "cutout")     # un recorte se rehace desde su foto: retocarlo no valdría
        link = PM.links(self.doc, [im])[im["id"]]
        self.im_link.setText(LINK_TEXT[link])
        self.b_accept.setVisible(link == "modified")
        self.b_relink.setVisible(link != "ok")
        self._loading = False
        self._refresh_props()
