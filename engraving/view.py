"""ENGRAVING STUDIO: la ventana del espacio (Qt). Lógica en engraving/model, products, imageprep y store.

Hecha con el kit común de los workspaces (`workspaces.view_kit`: cabecera, navegación con «Panel» primero, páginas
en tarjetas, una acción principal por página; las secciones `planned` del catálogo se ven con «Próximamente»):
- Panel: pasos del trabajo con su estado real, notas y la lista de trabajos.
- Pieza: plantilla de producto (incluidas y propias), forma, medidas reales en mm, esquinas, margen de la zona de
  grabado y agujeros; se ajustan la mesa y la guía del diseño.
- Diseño: crear el diseño en Vector a tamaño real, abrirlo en el Designer (la VectorView del Shell), importar SVG
  o imágenes (copiadas: el original no se toca) o usar un .pfvector existente.
- Imagen: foto → grabado (tramado a la resolución de la máquina y al tamaño real; engraving/image_page).
- Material y Operaciones: biblioteca de materiales sin valores inventados, rejilla de prueba y el diseño repartido
  por colores con potencia, velocidad y pasadas (engraving/material_page).
- Vista previa y Láser: cómo queda, por dónde pasa, la revisión y el archivo para láseres GRBL (engraving/laser_page).
- Exportar: SVG con medidas en mm para LightBurn y otros programas de láser (con las fotos ya tramadas) y la tabla
  de operaciones en CSV.
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QToolButton,
                               QVBoxLayout, QWidget)

import flow_history as FH
import icons as I
import theme
import ui as UI
import workspaces.view_kit as VK
import workspaces.wall as WL
from engraving import design_stage as EDS
from engraving import designer as ED
from engraving import image_page as EIP
from engraving import material_page as EMP
from engraving import model as EM
from engraving import laser_page as ELP
from engraving import operations as OP
from engraving import products as PR
from workspaces.strip_icons import LazyIcons, blank
from engraving import store as ES
from textos import claro, coma, cuantos

APP = "PhootFlow"
TITLE = "ENGRAVING STUDIO"
LINK_TEXT = {"none": "Este trabajo todavía no tiene diseño.", "ok": "",
             "modified": "El diseño se ha cambiado fuera de este trabajo (en Vector).",
             "missing": "No se encuentra el archivo del diseño (se movió o se borró)."}
SOURCE_TEXT = {"modified": "Has cambiado el dibujo original «{name}» después de traerlo. Este trabajo sigue con su copia.",
               "missing": "El dibujo original «{name}» ya no está en su sitio. Este trabajo sigue igual con su copia."}
NEXT_TEXT = {"design": "Crear el diseño", "image": "Preparar las fotos", "material": "Elegir el material",
             "operations": "Repartir las operaciones", "laser": "Preparar el archivo", "export": "Exportar el SVG"}
SECTIONS = ("panel", "piece", "design", "image", "material", "operations", "preview", "laser", "export")


def _btn(text: str, kind: str = "ghost", icon: str | None = None, tip: str = "") -> QPushButton:
    return VK.button(text, kind, icon, tip)


def _label(text: str, kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


class PiecePreview(QWidget):
    """Dibujo a escala de la pieza: contorno, zona de grabado (discontinua) y agujeros, con sus medidas."""

    def __init__(self):
        super().__init__()
        self.p: dict | None = None
        self.setMinimumSize(QSize(260, 200))

    def set_piece(self, p: dict | None) -> None:
        self.p = p
        self.update()

    def paintEvent(self, _e) -> None:
        if not self.p:
            return
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        w, h = PR.flat_size_mm(self.p)
        pad = 28
        s = min((self.width() - 2 * pad) / w, (self.height() - 2 * pad) / h)
        ox, oy = (self.width() - w * s) / 2, (self.height() - h * s) / 2
        r = QRectF(ox, oy, w * s, h * s)
        g.setPen(QPen(QColor(PR.GUIDE_COLORS["piece"]), 1.4))
        plate = QColor(theme.TEXT_STRONG)
        plate.setAlpha(18)
        g.setBrush(plate)
        if self.p["shape"] == "circle":
            g.drawEllipse(r)
        else:
            rr = self.p["radius_mm"] * s
            g.drawRoundedRect(r, rr, rr)
        zx, zy, zw, zh = PR.zone_rect_mm(self.p)
        if self.p["margin_mm"] > 0 and zw > 0 and zh > 0:
            pen = QPen(QColor(PR.GUIDE_COLORS["zone"]), 1.0, Qt.DashLine)
            g.setPen(pen)
            g.setBrush(Qt.NoBrush)
            z = QRectF(ox + zx * s, oy + zy * s, zw * s, zh * s)
            if self.p["shape"] == "circle":
                g.drawEllipse(z)
            else:
                zr = max(0.0, self.p["radius_mm"] - self.p["margin_mm"]) * s
                g.drawRoundedRect(z, zr, zr)
        g.setPen(QPen(QColor(PR.GUIDE_COLORS["hole"]), 1.2))
        for hx, hy, hd in self.p["holes"]:
            g.drawEllipse(QPointF(ox + hx * s, oy + hy * s), hd * s / 2, hd * s / 2)
        g.setPen(QColor(theme.MUTED))
        g.drawText(QRectF(ox, oy + h * s + 4, w * s, 18), Qt.AlignHCenter, f"{coma(w):g} mm" if not PR.rotary(self.p)
                   else f"{coma(w):.1f} mm (perímetro de Ø {coma(self.p['w_mm']):g})")
        g.save()
        g.translate(ox - 6, oy + h * s / 2)
        g.rotate(-90)
        g.drawText(QRectF(-60, -16, 120, 16), Qt.AlignHCenter, f"{coma(h):g} mm")
        g.restore()
        g.end()


class EngravingView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("engraving")
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.frame.add_page("panel", "Panel", "info", self._project_page())
        self.frame.add_page("piece", "Pieza", "layers", self._piece_page())
        self.frame.add_page("design", "Diseño", "pen", self._design_page())
        self.image_page = EIP.ImagePage(self)
        self.frame.add_page("image", "Imagen", "image", self.image_page)
        self.material_page = EMP.MaterialPage(self)
        self.frame.add_page("material", "Material", "palette", self.material_page)
        self.ops_page = EMP.OperationsPage(self)
        self.frame.add_page("operations", "Operaciones", "sliders", self.ops_page)
        self.bench = ELP.Bench(self)
        self.preview_page = ELP.PreviewPage(self, self.bench)
        self.frame.add_page("preview", "Vista previa", "eye", self.preview_page)
        self.laser_page = ELP.LaserPage(self, self.bench)
        self.frame.add_page("laser", "Láser", "zap", self.laser_page)
        self.frame.add_page("export", "Exportar", "save", self._export_page())
        self.frame.add_planned()                           # USB, 3D, varias piezas: «Próximamente»
        self.designer = ED.DesignerPage()
        self.designer.back.connect(self.close_designer)
        self.designer.export_svg.connect(self.export_svg)
        self._sides()
        self.frame.add_hidden("designer", self.designer)   # fuera de la navegación: se entra al abrir el diseño
        self.frame.pageChanged.connect(self._go)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self._fill_templates()
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ la tira y las propiedades
    def _sides(self) -> None:
        """Barra izquierda, las capas del diseño en la tira y las propiedades a la derecha (docs/estilo_comun.md §6)."""
        fr = self.frame
        self._steps: list[dict] = []
        self._vd: dict | None = None            # el diseño que se ve, leído una vez por versión del archivo
        self._vd_key = None
        self._pic_key, self._pic = None, None
        self.side_timer = QTimer(self, singleShot=True, interval=0, timeout=self._refresh_side)
        self.strip = fr.strip("Capas", add=lambda: self.import_file(), add_tip="Importar SVG o imagen…",
                              empty="El diseño está vacío. Ábrelo en el Designer o importa un SVG o una imagen con «+».")
        self.icons = LazyIcons(self.strip, self._part_thumb, blank("layers"))
        self.strip.picked.connect(lambda _i: self._show_design())
        self.strip.opened.connect(lambda _i: self.open_design())
        pr = self.props = fr.props(width=280)
        pr.page_card("piece", self.k_side, "Medidas")
        pr.page_card("design", self.d_side, "Archivo del diseño")
        pr.page_card("image", self.image_page.side, "Ajustes")
        for key, title in (("operation", "Operación"), ("dither", "Tramado"), ("guide", "Guía")):
            pr.fact(key, title)
        pr.table("Proyecto", [("piece", "Pieza"), ("material", "Material"), ("ops", "Operaciones"), ("out", "Salida")])
        for key in SECTIONS[1:]:
            fr.sides_for(key, strip=key == "design", props=key not in ("material", "preview", "laser"))   # ya traen lo suyo a la derecha
        self.ops_page.table.itemSelectionChanged.connect(self.side_timer.start)

    def _design_doc(self) -> dict | None:
        """El diseño guardado, para mirarlo. None si no hay o no se puede leer."""
        path = EM.design_path(self.doc) if self.doc else None
        try:
            st = os.stat(path) if path else None
        except OSError:
            st = None
        key = (path, st.st_mtime_ns, st.st_size) if st else None
        if key != self._vd_key:
            self._vd_key, self._vd = key, None
            if key:
                try:
                    self._vd = EM.load_design(self.doc)
                except (OSError, ValueError, KeyError):
                    self._vd = None
        return self._vd

    def _part_thumb(self, key: str):
        return EDS.thumb(self._vd, key.rsplit("|", 1)[1]) if self._vd is not None else None

    def _show_design(self) -> None:
        vd = self._design_doc()
        found = EDS.parts(vd)
        self.d_stage.show_design(vd, self.doc["product"] if self.doc else None,
                                 self.strip.current() if len(found) > 1 else "",
                                 "" if found else "El diseño está vacío" if vd is not None else
                                 "Aún sin diseño" if not self.doc or not self.doc.get("design") else "No se puede leer el diseño")

    def _refresh_side(self) -> None:
        """Las capas, lo de la derecha y qué toca ahora. No cambia nada."""
        pr, d, here = self.props, self.doc, self.frame.current()
        if here == "design":
            ids = EDS.parts(self._design_doc())
            keep = self.strip.current()
            self.icons.fill([(n["id"], *EDS.part_name(n), f"{self._vd_key[1]}|{n['id']}") for n in ids],
                            keep if keep in {n["id"] for n in ids} else "")
            self._show_design()
        pr.pages["image"].setVisible(here == "image" and bool(self.image_page.nodes))
        op = self._cur_operation() if here == "operations" else None
        pr.set_fact("operation", "" if op is None else " · ".join(
            [OP.KINDS[op["kind"]]] + [f"{coma(op[k]):g} {u}" for k, u in (("power", "%"), ("speed", "mm/min")) if op.get(k)] +
            ([] if OP.ready(op) else ["faltan valores"])),
            op is not None and not OP.ready(op))
        pr.set_fact("dither", self.image_page.describe() if here == "image" else "")
        pr.set_fact("guide", "La pieza no se exporta" if d is not None and here in ("design", "export") else "")
        if d is None:
            pr.set_next("", None)
            return
        s = EM.summary(d)
        live = [o for o in d["operations"] if o.get("enabled") and not o.get("missing")]
        kinds = list(dict.fromkeys(OP.KINDS[o["kind"]].lower() for o in live))
        pr.set_row("piece", f"{s['product']} · {s['size']}")
        pr.set_row("material", d["material"]["name"] if d["material"] else "")
        pr.set_row("ops", f"{len(live)} · {', '.join(kinds)}" if live else "")
        pr.set_row("out", "SVG en mm" + (f" · {s['exports']} hecha{'s' if s['exports'] != 1 else ''}"
                                         if s["exports"] else ""))
        key = next((x["key"] for x in self._steps if x["state"] == "next"), "export")
        text = "Buscar el archivo del diseño" if key == "design" and s["design"] == "missing" else NEXT_TEXT[key]
        pr.set_next("" if key == here else text, None if key == here else (lambda: self.show_section("preview" if key == "laser" else key)))
        pr.set_quiet(here != "piece")               # las demás páginas ya tienen su acción principal arriba

    def _cur_operation(self) -> dict | None:
        oid = self.ops_page._selected()
        return next((o for o in self.doc["operations"] if o["id"] == oid), None) if self.doc and oid else None

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: trabajos, nombre editable, estado de guardado, deshacer y rehacer."""
        fr = self.frame
        b = UI.icon_button("folder", "Trabajos: nuevo, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nuevo trabajo", self.new_project)
        m.addAction(I.icon("open", 16), "Abrir un archivo de trabajo…", self.open_file)
        m.addAction("Duplicar este trabajo", self.duplicate_project)
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Eliminar este trabajo (a la papelera)", self.delete_project)
        m.addAction("Recuperar un trabajo eliminado…", self.restore_deleted)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(260)
        self.name.setToolTip("Nombre del trabajo")
        self.name.setPlaceholderText("Sin trabajo abierto")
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

    def _project_page(self) -> QWidget:
        page = VK.Page("Engraving Studio", "El trabajo abierto: la pieza, en qué paso está y lo siguiente.")
        self.p_page = page
        self.p_title = page.h1
        b_new = page.primary("  Nuevo trabajo", "plus")
        b_new.clicked.connect(self.new_project)
        main, side = page.row("Estado", "Trabajos", stretches=(3, 2))
        self.steps_row = QHBoxLayout()
        self.steps_row.setSpacing(6)
        main.add(self.steps_row)
        self.p_summary = _label("", "muted")
        main.add(self.p_summary)
        self.p_form = QWidget()
        f = QFormLayout(self.p_form)
        f.setContentsMargins(0, 12, 0, 0)
        self.p_notes = QPlainTextEdit()
        self.p_notes.setPlaceholderText("Cliente o pedido, cantidad, material previsto, observaciones de producción…")
        self.p_notes.setMaximumHeight(96)
        self.p_notes.textChanged.connect(self._set_notes)
        f.addRow("Notas", self.p_notes)
        main.add(self.p_form)
        self.p_empty = main.add(VK.Blank("engraving", "¿Qué vas a grabar?", "No hay ningún trabajo abierto. Un trabajo es una pieza (placa, llavero, vaso…) "
                                                 "con sus medidas reales y su diseño.", "Crear un trabajo", self.new_project), 1)
        self.p_pic = WL.Wall(VK.space_color(VK._ws("engraving")))
        self.p_pic.setToolTip("Clic: verlo en Diseño")
        self.p_pic.itemClicked.connect(lambda _it: self.show_section("design"))
        main.add(self.p_pic, 1)
        self.proj_list = QListWidget()
        self.proj_list.setObjectName("list")
        self.proj_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.proj_list.itemDoubleClicked.connect(lambda it: self.open_project(it.data(Qt.UserRole)))
        side.add(self.proj_list, 1)
        row = QHBoxLayout()
        b_open = _btn("Abrir", "ghost", "open")
        b_open.setEnabled(False)
        self.proj_list.itemSelectionChanged.connect(lambda: b_open.setEnabled(bool(self.proj_list.selectedItems())))
        b_open.clicked.connect(lambda: self.proj_list.currentItem() and
                               self.open_project(self.proj_list.currentItem().data(Qt.UserRole)))
        b_new2 = _btn("Nuevo", "ghost", "plus")
        b_new2.clicked.connect(self.new_project)
        row.addWidget(b_open)
        row.addWidget(b_new2)
        row.addStretch(1)
        side.add(row)
        page.fill()
        return page

    def _piece_page(self) -> QWidget:
        page = VK.Page("Pieza", "Medidas habituales como punto de partida: mide tu pieza y corrígelas. La mesa del "
                                "diseño y su guía se ajustan solas; el dibujo no se mueve.")
        view_card = page.card("Vista a escala", 1)
        page.fill()
        self.k_side = QWidget()                             # las medidas van a Propiedades
        left = QVBoxLayout(self.k_side)
        left.setContentsMargins(0, 0, 0, 0)
        f = QFormLayout()
        f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.t_combo = QComboBox()
        self.t_combo.activated.connect(lambda _: self._pick_template())
        f.addRow("Plantilla", self.t_combo)
        self.k_shape = QComboBox()
        for k, n in PR.SHAPES.items():
            self.k_shape.addItem(n, k)
        self.k_shape.activated.connect(lambda _: self._piece_changed())
        f.addRow("Forma", self.k_shape)

        def spin(maxi=PR.MAX_MM, dec=2):
            s = QDoubleSpinBox(decimals=dec, minimum=0.0, maximum=maxi, suffix=" mm")
            s.setKeyboardTracking(False)
            s.setMinimumHeight(30)
            s.valueChanged.connect(lambda _: self._piece_changed())
            return s

        self.k_w, self.k_h, self.k_r, self.k_m = spin(), spin(), spin(500), spin(500)
        self.lbl_w, self.lbl_h = QLabel("Ancho"), QLabel("Alto")
        f.addRow(self.lbl_w, self.k_w)
        f.addRow(self.lbl_h, self.k_h)
        self.lbl_r = QLabel("Radio de las esquinas")
        f.addRow(self.lbl_r, self.k_r)
        f.addRow("Margen de la zona de grabado", self.k_m)
        left.addLayout(f)
        left.addWidget(_label("Agujeros (x e y desde la esquina superior izquierda, Ø)", "muted"))
        self.holes = QTableWidget(0, 3)
        self.holes.setHorizontalHeaderLabels(["x (mm)", "y (mm)", "Ø (mm)"])
        self.holes.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.holes.verticalHeader().hide()
        self.holes.setMaximumHeight(130)
        self.holes.itemChanged.connect(lambda _: self._piece_changed())
        left.addWidget(self.holes)
        row = UI.FlowLayout()
        b_add = _btn("Añadir agujero", "ghost", "plus")
        b_add.clicked.connect(self._add_hole)
        b_del = _btn("Quitar", "ghost", "trash")
        b_del.clicked.connect(self._del_hole)
        b_del.setEnabled(False)
        self.holes.itemSelectionChanged.connect(lambda: b_del.setEnabled(self.holes.currentRow() >= 0))
        self.b_save_tpl = _btn("Guardar como plantilla propia…", "ghost", "save")
        self.b_save_tpl.clicked.connect(self._save_template)
        self.b_del_tpl = _btn("Borrar plantilla propia", "ghost", "trash")
        self.b_del_tpl.clicked.connect(self._delete_template)
        for b in (b_add, b_del, self.b_save_tpl, self.b_del_tpl):
            row.addWidget(b)
        left.addLayout(row)
        self.k_note = _label("", "muted")
        left.addWidget(self.k_note)
        self.preview = PiecePreview()
        view_card.add(self.preview, 1)
        return page

    def _design_page(self) -> QWidget:
        page = VK.Page("Diseño", "El diseño es un documento de Vector a tamaño real, con todas sus herramientas. Importa SVG "
                                 "o imágenes: se copian al trabajo.")
        self.b_main = page.primary("  Crear el diseño", "plus")
        self.b_main.clicked.connect(self._design_main)
        self.b_import = page.ghost("  Importar SVG o imagen…", "open")
        self.b_import.clicked.connect(self.import_file)
        self.d_stage = EDS.DesignStage()
        page.card("", 1).add(self.d_stage, 1)
        page.fill()
        self.d_side = QWidget()                             # el archivo va a Propiedades
        card = QVBoxLayout(self.d_side)
        card.setContentsMargins(0, 0, 0, 0)
        self.d_state = _label("", "")
        self.d_link = VK.note("", "warn")
        self.d_file = VK.note("", "faint")
        self.d_source = VK.note("", "faint")
        for w in (self.d_state, self.d_link, self.d_source, self.d_file):
            card.addWidget(w)
        row = UI.FlowLayout()
        self.b_use = _btn("Usar un dibujo de Vector…", "ghost", None,
                          "Trae una copia: tu dibujo no se cambia nunca")
        self.b_use.clicked.connect(self.use_existing)
        self.b_accept = _btn("Aceptar el cambio", "ghost")
        self.b_accept.clicked.connect(self._accept_change)
        self.b_relink = _btn("Buscar el archivo…", "ghost")
        self.b_relink.clicked.connect(self._relink)
        self.b_bring = _btn("Traer los cambios…", "ghost", None, "El dibujo del trabajo pasa a ser el original de ahora")
        self.b_bring.clicked.connect(self._bring_source)
        self.b_keep = _btn("Seguir con la copia", "ghost", None, "No se vuelve a avisar hasta que lo cambies otra vez")
        self.b_keep.clicked.connect(self._keep_copy)
        for b in (self.b_use, self.b_accept, self.b_relink, self.b_bring, self.b_keep):
            row.addWidget(b)
        card.addLayout(row)
        return page

    def _design_main(self) -> None:
        """La acción principal de «Diseño»: crearlo si no hay; si lo hay, abrirlo en el Designer."""
        if self.doc and EM.design_status(self.doc) == "none":
            self.create_design()
        else:
            self.open_design()

    def _export_page(self) -> QWidget:
        page = VK.Page("Exportar", "SVG a tamaño real (ancho y alto en mm), sin la guía de la pieza: lo abren "
                                   "LightBurn, Inkscape e Illustrator a su medida exacta. Las fotos preparadas en "
                                   "«Imagen» van ya tramadas a su resolución, y la tabla de operaciones lleva la "
                                   "potencia, velocidad y pasadas de cada color. Si tu láser es de los que "
                                   "usan GRBL, su archivo se prepara en «Láser».")
        self.b_export = page.primary("  Exportar SVG a tamaño real…", "save")
        self.b_export.clicked.connect(self.export_svg)
        opts = page.card("Opciones")
        self.x_outline = QCheckBox("Convertir el texto en contornos (recomendado: la máquina no tiene tus fuentes)")
        self.x_outline.setChecked(True)
        opts.add(self.x_outline)
        self.x_csv = QCheckBox("Guardar también la tabla de operaciones (CSV) junto al SVG, para pasar los valores "
                               "a tu programa de láser")
        self.x_csv.setChecked(True)
        opts.add(self.x_csv)
        done = page.card("Exportaciones de este trabajo", stretch=1)
        self.x_list = QListWidget()
        self.x_list.setObjectName("list")
        self.x_list.setMinimumHeight(180)
        done.add(self.x_list, 1)
        page.fill()
        return page

    # ------------------------------------------------------------------ navegación
    def _go(self, key: str) -> None:
        self.side_timer.start()
        if key == "designer":
            return
        if self.designer.view is not None:
            self.close_designer(go=False)
        if key == "panel":
            self._fill_projects()
        elif key == "image":
            self.image_page.refresh()
        elif key == "material":
            self.material_page.refresh()
        elif key == "operations":
            self.ops_page.refresh()
        elif key == "preview":
            self.bench.need()
        elif key == "laser":
            self.laser_page.enter()

    def sync_operations(self) -> dict | None:
        """Pone las operaciones al día con el diseño (colores nuevos o que ya no están). → el diseño, o None."""
        if self.doc is None or EM.design_status(self.doc) not in ("ok", "modified"):
            return None
        try:
            vd = EM.load_design(self.doc)
        except (OSError, ValueError):
            return None
        before = [(o.get("key"), o.get("missing")) for o in self.doc["operations"]]
        OP.sync(self.doc, vd)
        if [(o["key"], o["missing"]) for o in self.doc["operations"]] != before:
            self._changed("Operaciones al día con el diseño", key="ops:sync")
        return vd

    def show_section(self, key: str) -> None:
        self.frame.go({"project": "panel"}.get(key, key))

    # ------------------------------------------------------------------ trabajos
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("engraving/last", "")
        if last in {p["id"] for p in ES.list_projects(self.cfg)}:
            self.open_project(last)
        else:
            self._fill_projects()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        if doc is not None:
            revs = [doc.get("design_rev")]                         # las copias del dibujo, la de lo guardado y las de sus versiones
            for x in ES.versions(self.cfg, doc["id"]):
                try:
                    revs.append(ES.restore_version(x["path"]).get("design_rev"))
                except (OSError, ValueError):
                    pass
            if self._rehome() | self._adopt():
                try:
                    ES.save(self.cfg, doc, version=False)
                except OSError:
                    pass                                           # se intenta otra vez al guardar
            if doc.get("design") and not EM.readable(doc):
                self._rescue(revs)
            EM.prune_kept(self._pdir(), set(revs))
            self._keep_design()
            m = self.bench.lib.get(doc["machine"].get("id")) if doc["machine"] else None
            if m:
                doc["machine"] = m                                 # los datos del láser son los de ahora
        self.preview_page.point = None
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("engraving/last", doc["id"])
        self._refresh_all()

    def _rehome(self) -> bool:
        try:
            return ES.rehome(self.cfg, self.doc)
        except (OSError, ValueError) as e:
            self.saved_lbl.setText(f"No se pudo poner al día la carpeta del trabajo: {claro(e)}")
            return False

    def _adopt(self) -> bool:
        """Un trabajo que apunta al dibujo del usuario pasa a una copia suya."""
        try:
            return EM.adopt_design(self.doc, self._pdir())
        except (OSError, ValueError) as e:
            self.saved_lbl.setText(f"No se pudo copiar el dibujo al trabajo: {claro(e)}")
            return False

    def _rescue(self, revs: list) -> None:
        """El dibujo está dañado o no está: se ofrece la última copia buena que guardó el trabajo."""
        if not EM.rescue(self.doc, self._pdir(), revs, dry=True):
            return
        what = ("no se encuentra" if EM.design_status(self.doc) == "missing" else
                "está dañado (el archivo dañado se guarda aparte)")
        if QMessageBox.question(self, TITLE, f"El dibujo de «{self.doc['name']}» {what}. El trabajo guardó una copia. "
                                "¿Volver a ella?") != QMessageBox.Yes:
            return
        try:
            if EM.rescue(self.doc, self._pdir(), revs):
                ES.save(self.cfg, self.doc, version=False)
        except OSError as e:
            QMessageBox.warning(self, TITLE, f"No se pudo recuperar el dibujo:\n{claro(e)}")

    def _repair(self, bad: dict) -> bool:
        """El archivo del trabajo no se puede leer: volver a su última versión buena."""
        if not bad["when"]:
            QMessageBox.warning(self, TITLE, "El archivo de este trabajo está dañado y no hay ninguna versión guardada. Su dibujo "
                                "y sus fotos siguen en su carpeta.")
            return False
        when = time.strftime("%d/%m/%Y a las %H:%M", time.localtime(bad["when"]))
        if QMessageBox.question(self, TITLE, f"El archivo de «{bad['name']}» está dañado. ¿Volver a su última versión buena, del "
                                f"{when}? El dibujo se queda como está y el archivo dañado se guarda aparte.") != QMessageBox.Yes:
            return False
        try:
            ES.repair(self.cfg, bad["id"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo recuperar:\n{claro(e)}")
            return False
        return True

    def _keep_design(self) -> None:
        if self.doc.get("design") and EM.design_status(self.doc) != "missing" and self._design_doc() is None:
            return                                                 # dañado: la copia buena no se cambia por él
        try:
            EM.keep_design(self.doc, self._pdir())
        except OSError:                                            # disco lleno o archivo ocupado: sin copia no se deshace el dibujo
            self.doc.pop("design_rev", None)

    def _pdir(self) -> str:
        return ES.project_dir(self.cfg, self.doc["id"])

    def new_project(self) -> None:
        self.save_now()
        name, ok = QInputDialog.getText(self, "Nuevo trabajo", "Nombre del trabajo:", text="Trabajo sin título")
        if not ok:
            return
        doc = EM.new_project(name.strip() or "Trabajo sin título", self.t_combo.currentData() or PR.DEFAULT,
                             self.cfg)
        ES.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("piece")

    def open_project(self, pid: str) -> None:
        if not pid:
            return
        self.save_now()
        bad = next((x for x in ES.STORE.damaged(self.cfg) if x["id"] == pid), None)
        if bad is not None and not self._repair(bad):
            return
        try:
            doc = ES.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo abrir el trabajo:\n{claro(e)}")
            return
        doc = ES.STORE.recover(self.cfg, pid, doc, lambda: QMessageBox.question(
            self, TITLE, "Este trabajo tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?") == QMessageBox.Yes)
        self._set_doc(doc)

    def open_path(self, path: str) -> bool:
        """Abrir un .pfengrave de fuera: entra en la biblioteca (con otro id si ya hay uno igual)."""
        try:
            doc = ES.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        self.open_project(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir trabajo", "", f"Trabajos de grabado (*{EM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_project(self) -> None:
        if not self.doc:
            return
        self.save_now()
        self._set_doc(ES.duplicate(self.cfg, self.doc))

    def delete_project(self) -> None:
        if not self.doc:
            return
        r = QMessageBox.question(self, TITLE, f"¿Mover «{self.doc['name']}» a la papelera de ENGRAVING STUDIO? Se "
                                 "puede recuperar desde el menú de trabajos (con su diseño). Los archivos enlazados "
                                 "desde fuera del trabajo no se tocan.")
        if r != QMessageBox.Yes:
            return
        self.save_timer.stop()
        ES.save(self.cfg, self.doc, version=False)
        ES.delete(self.cfg, self.doc["id"])
        self.qs.remove("engraving/last")
        self._set_doc(None)
        self.show_section("project")

    def restore_deleted(self) -> None:
        items = ES.deleted_projects(self.cfg)
        if not items:
            QMessageBox.information(self, TITLE, "La papelera de ENGRAVING STUDIO está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar trabajo", "Trabajo eliminado:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            ES.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, claro(e))
            return
        self.open_project(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            if self.designer.view is not None:
                self.designer.view.save_now()
                self._after_design()
            self.save_now()
            try:
                ES.snapshot(self.cfg, self.doc, label.strip())
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
                return
            if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
                self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = ES.versions(self.cfg, self.doc["id"])
        if not vs:
            QMessageBox.information(self, TITLE, "Este trabajo todavía no tiene versiones guardadas.")
            return
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) + (f"  ·  {x['label']}" if x["label"]
                                                                                 else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        if self.designer.view is not None:
            self.close_designer(go=True)
        self.save_now()
        ES.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        doc = ES.restore_version(vs[names.index(choice)]["path"])
        doc["id"] = self.doc["id"]
        now = {k: self.doc.get(k) for k in ("assets", "design", "design_source")}
        self.doc.clear()
        self.doc.update(doc)
        src = (now["design_source"] or {}).get("path")
        if src and EM.design_path(self.doc) == src:                # versión de cuando se dibujaba en el original
            self.doc.update(now)
        else:
            self._rehome()
            self._adopt()
        if self.doc.get("design") and not EM.bring_design(self.doc, self._pdir()):
            QMessageBox.information(self, TITLE, "Han vuelto la pieza y los ajustes de esa versión. El dibujo se queda como está: "
                                    "de esa versión no se guardó copia.")
        self._rehome()                                             # el dibujo de esa versión, con las fotos de donde está ahora
        self._changed("Volver a una versión")
        self._refresh_all()

    # ------------------------------------------------------------------ cambios, deshacer, guardar
    def _changed(self, label: str, key: str | None = None) -> None:
        if self.doc is None or self.hist is None:
            return
        self._keep_design()
        if self.hist.commit(self.doc, label, key):
            self.saved_lbl.setText("Cambios sin guardar…")
            self.save_timer.start()
            self.side_timer.start()
        self._refresh_actions()

    def undo(self) -> None:
        if self.designer.view is not None:                         # dibujando: lo último que se ha dibujado
            return self.designer.view.undo()
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        if self.designer.view is not None:
            return self.designer.view.redo()
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        piece_before = dict(self.doc["product"])
        self.doc.clear()
        self.doc.update(EM.normalize(doc))
        self.laser_page.follow_undo()
        if not EM.bring_design(self.doc, self._pdir()) and self.doc["product"] != piece_before and EM.design_status(self.doc) in ("ok", "modified"):
            EM.set_product(self.doc, self.doc["product"])   # la mesa del diseño sigue a la pieza
        self.saved_lbl.setText("Cambios sin guardar…")
        self.save_timer.start()
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        try:
            ES.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            ES.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        if self.designer.view is not None:
            self.close_designer(go=False)
        self.save_now()
        self.bench.stop()
        self.laser_page.stop()

    def _rename(self) -> None:
        if self.doc and self.name.text().strip() and self.name.text().strip() != self.doc["name"]:
            self.doc["name"] = self.name.text().strip()[:120]
            self._changed("Renombrar")
            self._refresh_project()

    def _set_notes(self) -> None:
        if self._loading or not self.doc or self.doc["notes"] == self.p_notes.toPlainText():
            return
        self.doc["notes"] = self.p_notes.toPlainText()
        self._changed("Notas", key="notes")

    # ------------------------------------------------------------------ pieza
    def _fill_templates(self, select: str | None = None) -> None:
        self.t_combo.blockSignals(True)
        self.t_combo.clear()
        group = None
        for t in PR.all_templates(self.cfg):
            if t["group"] != group:
                group = t["group"]
                self.t_combo.addItem(f"— {group} —")
                self.t_combo.model().item(self.t_combo.count() - 1).setEnabled(False)
            self.t_combo.addItem(t["name"] + ("  (propia)" if t.get("user") else ""), t["id"])
        i = self.t_combo.findData(select or (self.doc["product"]["id"] if self.doc else PR.DEFAULT))
        self.t_combo.setCurrentIndex(max(0, i))
        self.t_combo.blockSignals(False)

    def _template(self, tid: str) -> dict | None:
        return next((t for t in PR.all_templates(self.cfg) if t["id"] == tid), None)

    def _pick_template(self) -> None:
        t = self._template(self.t_combo.currentData())
        if not self.doc or t is None:
            return
        self._apply_piece(t, "Cambiar de pieza")

    def _piece_from_form(self) -> dict:
        holes = []
        for r in range(self.holes.rowCount()):
            try:
                holes.append([float(self.holes.item(r, c).text().replace(",", ".")) for c in range(3)])
            except (AttributeError, ValueError):
                continue
        return dict(self.doc["product"], shape=self.k_shape.currentData(), w_mm=self.k_w.value(),
                    h_mm=self.k_h.value(), radius_mm=self.k_r.value(), margin_mm=self.k_m.value(), holes=holes)

    def _piece_changed(self) -> None:
        if self._loading or not self.doc:
            return
        self._apply_piece(self._piece_from_form(), "Medidas de la pieza", key="piece")

    def _apply_piece(self, p: dict, label: str, key: str | None = None) -> None:
        new = PR.normalize(p)
        if new == self.doc["product"]:
            return
        try:
            EM.set_product(self.doc, new)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo ajustar el diseño a la pieza:\n{claro(e)}")
            self.doc["product"] = new
        self._changed(label, key)
        self._load_piece()
        self._refresh_project()

    def _add_hole(self) -> None:
        if not self.doc:
            return
        w, h = PR.flat_size_mm(self.doc["product"])
        p = self.doc["product"]
        self._apply_piece(dict(p, holes=p["holes"] + [[round(min(6.0, w / 2), 2), round(h / 2, 2), 4.0]]),
                          "Añadir agujero")

    def _del_hole(self) -> None:
        r = self.holes.currentRow()
        if not self.doc or r < 0 or r >= len(self.doc["product"]["holes"]):
            return
        p = self.doc["product"]
        self._apply_piece(dict(p, holes=[x for i, x in enumerate(p["holes"]) if i != r]), "Quitar agujero")

    def _save_template(self) -> None:
        if not self.doc:
            return
        name, ok = QInputDialog.getText(self, "Plantilla propia", "Nombre de la plantilla:",
                                        text=self.doc["product"]["name"])
        if not ok or not name.strip():
            return
        t = PR.save_user_template(self.cfg, self.doc["product"], name.strip())
        self.doc["product"]["id"], self.doc["product"]["name"] = t["id"], t["name"]
        self._changed("Guardar plantilla")
        self._fill_templates(t["id"])
        self._load_piece()

    def _delete_template(self) -> None:
        tid = self.t_combo.currentData()
        t = self._template(tid) if tid else None
        if not t or not t.get("user"):
            return
        if QMessageBox.question(self, TITLE, f"¿Borrar la plantilla propia «{t['name']}»? Los trabajos que la usan "
                                "conservan sus medidas.") != QMessageBox.Yes:
            return
        PR.delete_user_template(self.cfg, tid)
        self._fill_templates()
        self._load_piece()

    def _load_piece(self) -> None:
        has = self.doc is not None
        for w in (self.t_combo, self.k_shape, self.k_w, self.k_h, self.k_r, self.k_m, self.holes):
            w.setEnabled(has)
        self.b_save_tpl.setEnabled(has)
        if not has:
            self.preview.set_piece(None)
            return
        self._loading = True
        p = self.doc["product"]
        i = self.t_combo.findData(p["id"])
        if i >= 0:
            self.t_combo.setCurrentIndex(i)
        t = self._template(p["id"])
        self.b_del_tpl.setVisible(bool(t and t.get("user")))
        self.k_shape.setCurrentIndex(max(0, self.k_shape.findData(p["shape"])))
        cyl, circ = p["shape"] == "cylinder", p["shape"] == "circle"
        self.lbl_w.setText("Diámetro" if (cyl or circ) else "Ancho")
        self.lbl_h.setText("Alto de la zona de grabado" if cyl else "Alto")
        self.k_h.setVisible(not circ)
        self.lbl_h.setVisible(not circ)
        self.k_r.setVisible(p["shape"] == "rect")
        self.lbl_r.setVisible(p["shape"] == "rect")
        self.k_w.setValue(p["w_mm"])
        self.k_h.setValue(p["h_mm"])
        self.k_r.setValue(p["radius_mm"])
        self.k_m.setValue(p["margin_mm"])
        self.holes.blockSignals(True)
        self.holes.setRowCount(len(p["holes"]))
        for r, hole in enumerate(p["holes"]):
            for c, val in enumerate(hole):
                self.holes.setItem(r, c, QTableWidgetItem(f"{val:g}"))
        self.holes.blockSignals(False)
        note = p["note"]
        if cyl:
            note = (note + " " if note else "") + (f"Se diseña desarrollado: {coma(PR.flat_size_mm(p)[0]):.1f} mm de "
                                                  "perímetro. Hace falta rotativo en la máquina.")
        self.k_note.setText(note)
        self.preview.set_piece(p)
        self._loading = False

    # ------------------------------------------------------------------ diseño
    def create_design(self) -> None:
        if not self.doc:
            return
        try:
            EM.create_design(self.doc, self._pdir())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo crear el diseño:\n{claro(e)}")
            return
        self._changed("Crear diseño")
        self.save_now()
        self._refresh_design()
        self.open_design()

    def import_file(self) -> None:
        if not self.doc:
            return
        exts = " ".join("*" + e for e in EM.IMPORT_EXT)
        p, _ = QFileDialog.getOpenFileName(self, "Importar al diseño", "", f"SVG e imágenes ({exts})")
        if not p:
            return
        if self.designer.view is not None:
            self.close_designer(go=False)
        try:
            r = EM.import_into_design(self.doc, self._pdir(), p)
        except (OSError, ValueError, SyntaxError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo importar:\n{claro(e)}")
            return
        self._changed("Importar al diseño")
        self.save_now()
        msg = f"Importado en la capa «{', '.join(r['layers'])}»"
        if r["size_mm"]:
            msg += f" · {coma(r['size_mm'][0]):.1f} × {coma(r['size_mm'][1]):.1f} mm"
        if r["fitted"]:
            msg += " (ajustado a la zona de grabado: la imagen no traía su tamaño real o no cabía)"
        self.saved_lbl.setText(msg)
        self._refresh_design()

    def use_existing(self) -> None:
        if not self.doc:
            return
        p, _ = QFileDialog.getOpenFileName(self, "Usar un diseño de Vector", "", "PhootFlow Vector (*.pfvector)")
        if not p:
            return
        try:
            EM.use_design(self.doc, self._pdir(), p)
            EM.set_product(self.doc, self.doc["product"])   # mesa y guía de la pieza en ese documento
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, claro(e))
            return
        self._changed("Usar un dibujo de Vector")
        self.saved_lbl.setText("Copiado al trabajo. Tu dibujo original no se cambia.")
        self._refresh_design()

    def open_design(self) -> bool:
        if not self.doc or EM.design_status(self.doc) not in ("ok", "modified"):
            return False
        borrow = getattr(self.host, "borrow_view", None)
        view = borrow("vector", self) if borrow else None
        if view is None:
            return False   # sin Shell (pruebas) o sin Vector
        if self.doc.get("design_outside") and not self._adopt():
            self.host.return_views()
            return False
        self.save_now()
        if not view.open_path(EM.design_path(self.doc)):
            self.host.return_views()
            return False
        self.designer.attach(view, self.doc)
        self.frame.go("designer")
        return True

    def release_view(self, env: str, view) -> None:
        """El Shell recoge la vista prestada (al cambiar de entorno o con «Volver al trabajo»)."""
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
        if self.doc and self.doc.get("design"):
            EM.accept_change(self.doc)   # lo cambiado en el Designer no es «archivo cambiado fuera»
            self._changed("Editar diseño", key="edit-design")
            self._refresh_design()

    def _accept_change(self) -> None:
        if self.doc:
            EM.accept_change(self.doc)
            self._changed("Aceptar cambio del diseño")
            self._refresh_design()

    def _bring_source(self) -> None:
        if not self.doc or QMessageBox.question(
                self, TITLE, "El dibujo de este trabajo se sustituye por el original tal como está ahora. Lo que hayas cambiado "
                "aquí vuelve con Ctrl+Z. ¿Traerlo?") != QMessageBox.Yes:
            return
        try:
            EM.bring_source(self.doc, self._pdir())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo traer el original:\n{claro(e)}")
            return
        self._changed("Traer los cambios del original")
        self._refresh_design()

    def _keep_copy(self) -> None:
        if self.doc and EM.source_status(self.doc) == "modified":
            EM.keep_copy(self.doc)
            self._changed("Seguir con la copia")
            self._refresh_design()

    def _relink(self) -> None:
        if not self.doc or not self.doc.get("design"):
            return
        p, _ = QFileDialog.getOpenFileName(self, "Buscar el diseño", "", "PhootFlow Vector (*.pfvector)")
        if p:
            try:
                EM.relink(self.doc, p)
            except ValueError as e:
                QMessageBox.warning(self, TITLE, claro(e))
                return
            self._adopt()
            self._changed("Volver a enlazar")
            self._refresh_design()

    # ------------------------------------------------------------------ exportar
    def export_svg(self) -> None:
        if not self.doc or EM.design_status(self.doc) == "none":
            QMessageBox.information(self, TITLE, "Primero crea el diseño del trabajo.")
            return
        if self.designer.view is not None:
            self.designer.view.save_now()
            EM.accept_change(self.doc)
        last = self.qs.value("engraving/export_dir", os.path.expanduser("~"))
        base = EM._safe_name(self.doc["name"]) + ".svg"
        p, _ = QFileDialog.getSaveFileName(self, "Exportar SVG a tamaño real", os.path.join(last, base), "SVG (*.svg)")
        if not p:
            return
        try:
            rec = EM.export_svg(self.doc, p, outline_text=self.x_outline.isChecked())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo exportar:\n{claro(e)}")
            return
        self.qs.setValue("engraving/export_dir", os.path.dirname(p))
        csv_note = ""
        if self.x_csv.isChecked() and self.sync_operations() is not None and OP.table(self.doc):
            try:
                OP.export_csv(self.doc, os.path.splitext(p)[0] + "_operaciones.csv")
                csv_note = " + tabla de operaciones"
            except OSError as e:
                QMessageBox.warning(self, TITLE, f"El SVG está guardado, pero no la tabla de operaciones:\n{claro(e)}")
        self._changed("Exportar SVG")
        self.save_now()
        self.saved_lbl.setText(f"SVG exportado · {coma(rec['size_mm'][0]):g} × {coma(rec['size_mm'][1]):g} mm{csv_note}")
        self._refresh_exports()
        self._refresh_project()

    def note_exports(self, pid: str, recs: list, machine: dict) -> None:
        """Apunta los archivos del láser en su trabajo, aunque mientras se guardaban se haya abierto otro."""
        if self.doc is not None and self.doc["id"] == pid:
            self.doc["exports"] += recs
            self.doc["machine"] = self.doc["machine"] or machine
            self._changed("Guardar el archivo para el láser")
            self.save_now()
            self.saved_lbl.setText("Archivo guardado" if len(recs) == 1 else f"{len(recs)} archivos guardados")
            self._refresh_exports()
            self._refresh_project()
            return
        try:
            d = ES.load(self.cfg, pid)
            d["exports"] += recs
            ES.save(self.cfg, d)
        except (OSError, ValueError) as e:
            self.saved_lbl.setText(f"El archivo está guardado, pero no se ha podido apuntar en su trabajo: {claro(e)}")

    # ------------------------------------------------------------------ refrescar
    def _refresh_all(self) -> None:
        has = self.doc is not None
        self.name.setEnabled(has)
        self.name.setText(self.doc["name"] if has else "")
        if not has:
            self.saved_lbl.setText("")
        for key in SECTIONS[1:]:
            self.frame.set_enabled(key, has)
        self._loading = True
        if has and self.p_notes.toPlainText() != self.doc["notes"]:
            self.p_notes.setPlainText(self.doc["notes"])
        self._loading = False
        self._refresh_project()
        self._load_piece()
        self._refresh_design()
        self._refresh_exports()
        self._fill_projects()
        cur = self.frame.current()
        if cur == "image":
            self.image_page.refresh()
        elif cur == "material":
            self.material_page.refresh()
        elif cur == "operations":
            self.ops_page.refresh()
        elif cur in ("preview", "laser"):
            self.bench.need()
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
        self.p_pic.setVisible(has)
        VK.clear_layout(self.steps_row)
        if not has:
            self._steps = []
            self.side_timer.start()
            self.p_title.setText("Empieza un trabajo")
            self.p_summary.setText("")
            return
        self.p_title.setText("El trabajo")
        self._piece_picture()
        go = {k: k for k in ("design", "image", "material", "operations", "laser", "export")}
        go["laser"] = "preview"                                # antes de prepararlo, se mira
        self._steps = EM.pipeline(self.doc)
        self.side_timer.start()
        for i, step in enumerate(self._steps):
            if i:
                self.steps_row.addWidget(_label("›", "stepLine"))
            b = QPushButton(("✓ " if step["state"] == "done" else "") + step["label"])
            b.setObjectName({"done": "stepDone", "next": "stepNext"}.get(step["state"], "step"))
            b.setEnabled(step["state"] != "unavailable")
            b.setToolTip(step["detail"] if step["state"] != "unavailable"
                         else "Todavía no está en esta versión de ENGRAVING STUDIO")
            if step["key"] in go:
                b.clicked.connect(lambda _=False, k=go[step["key"]]: self.show_section(k))
            self.steps_row.addWidget(b)
        self.steps_row.addStretch(1)
        s = EM.summary(self.doc)
        parts = [f"{s['product']}: {s['size']}"]
        if s["design"] in ("modified", "missing"):
            parts.append("⚠ " + LINK_TEXT[s["design"]])
        if s["exports"]:
            parts.append(cuantos(s["exports"], "exportación", "exportaciones"))
        self.p_summary.setText("  ·  ".join(parts))

    def _piece_picture(self) -> None:
        """El diseño del trabajo en grande, en el Panel."""
        vd = self._design_doc()
        key = (self.doc["id"], self._vd_key)
        s = EM.summary(self.doc)
        if key != self._pic_key:
            self._pic_key, self._pic = key, QPixmap.fromImage(EDS.render(vd, WL.SIDE * 2)) if vd is not None and EDS.parts(vd) else None
        self.p_pic.clear()
        it = QListWidgetItem(I.icon("vector", 64), s["product"])
        it.setData(WL.NOTE, s["size"])
        it.setData(WL.TAG, "" if self._pic is not None else "Aún sin diseño")
        it.setData(WL.PIC, self._pic)
        self.p_pic.addItem(it)

    def _fill_projects(self) -> None:
        self.proj_list.clear()
        for p in ES.list_projects(self.cfg):
            when = time.strftime("%d/%m/%Y", time.localtime(p["modified"]))
            it = QListWidgetItem(f"{p['name']}\n{p['product']} · {when}")
            it.setData(Qt.UserRole, p["id"])
            if self.doc and p["id"] == self.doc["id"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.proj_list.addItem(it)
        for x in ES.STORE.damaged(self.cfg):                       # no desaparece de la lista: se ve y se puede recuperar
            it = QListWidgetItem(f"⚠ {x['name'] or 'Trabajo sin nombre'}\n" + (
                "Archivo dañado · ábrelo para recuperarlo" if x["when"] else "Archivo dañado"))
            it.setData(Qt.UserRole, x["id"])
            self.proj_list.addItem(it)

    def _refresh_design(self) -> None:
        has = self.doc is not None
        st = EM.design_status(self.doc) if has else "none"
        self.b_main.setText("  Crear el diseño" if st == "none" else "  Abrir en el Designer")
        self.b_main.setIcon(I.icon("plus" if st == "none" else "pen", 16))
        self.b_main.setEnabled(has and st != "missing")
        self.b_import.setEnabled(has and st != "missing")
        self.b_use.setEnabled(has)
        self.b_accept.setVisible(st == "modified")
        self.b_relink.setVisible(st == "missing")
        src = EM.source_status(self.doc) if has else "none"
        path = self.doc["design_source"]["path"] if src != "none" else ""
        name = os.path.splitext(os.path.basename(path))[0]
        self.d_source.setText("" if src == "none" else SOURCE_TEXT[src].format(name=name) if src != "ok" else
                              f"Copia de tu dibujo «{name}»: el original no se cambia.")
        self.d_source.setToolTip(path)
        self.b_bring.setVisible(src == "modified")
        self.b_keep.setVisible(src == "modified")
        self.d_state.setText("" if not has else (f"Pieza: {self.doc['product']['name']} · "
                                                 f"{PR.describe(self.doc['product'])}"))
        bad = st in ("ok", "modified") and self._design_doc() is None
        self.d_link.setText("" if not has else "El archivo del diseño está dañado y no se puede leer." if bad else LINK_TEXT[st])
        if bad:
            self.b_accept.setVisible(False)
            self.b_relink.setVisible(True)
        path = (EM.design_path(self.doc) or "") if has else ""
        self.d_file.setText(os.path.basename(path))
        self.d_file.setToolTip(path)
        for lab in (self.d_link, self.d_source, self.d_file):          # sin aviso, sin hueco
            lab.setVisible(bool(lab.text()))
        self.b_export.setEnabled(st in ("ok", "modified") and not bad)
        self._refresh_project()

    def _refresh_exports(self) -> None:
        self.x_list.clear()
        if not (self.doc and self.doc["exports"]):
            it = QListWidgetItem("Todavía no se ha exportado nada de este trabajo.")
            it.setFlags(Qt.NoItemFlags)
            self.x_list.addItem(it)
        for e in reversed(self.doc["exports"] if self.doc else []):
            when = time.strftime("%d/%m/%Y %H:%M", time.localtime(e.get("when", 0)))
            size = e.get("size_mm") or ["?", "?"]
            it = QListWidgetItem(f"{os.path.basename(e.get('path', ''))}  ·  {e.get('format', '').upper()}  ·  "
                                 f"{coma(size[0]):g} × {coma(size[1]):g} mm  ·  {when}")
            it.setToolTip(e.get("path", ""))
            self.x_list.addItem(it)

