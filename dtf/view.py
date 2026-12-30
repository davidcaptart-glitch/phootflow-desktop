"""DTF PRODUCTION: la ventana del espacio (Qt). Lógica en dtf/model y dtf/store.

Fases 1 a 4 (docs/dtf_production_auditoria.md §13): lo que existe de verdad.
- Panel: trabajos por estado, pendientes, recientes, vínculos rotos y perfiles de producción.
- Trabajo: cliente, material, perfil de producción, estado (con su registro), entrega y notas.
- Diseños: archivos por referencia con su tamaño de impresión en mm, copias, espejo, giro y ppp efectivos; se abren
  en su editor de siempre (Vector, Graphics o Edits) con el `open_from_flow` del Shell.
- Preparar (fase 2, dtf/prep_ui.py): pasos no destructivos con vista previa, avisos y recetas.
- Tinta blanca (fase 3, dtf/white_ui.py): máscara del trabajo o del diseño, semitono, choke, retoques y vistas.
- Planchas (fase 4, dtf/sheet_ui.py): film en mm, colocación automática rectangular y edición a mano.
- Valores de DTF del taller (fase 5, dtf/profile_ui.py) y Corte (fase 5, dtf/cut_ui.py).
- Preflight (fase 6, dtf/preflight_ui.py): qué revisar, dónde, por qué y cómo se arregla.
- Exportar (fase 7, dtf/export_ui.py): la plancha a tamaño real, con progreso, Cancelar y comprobación.
Las secciones que el catálogo tenga aún por hacer se ven en la navegación,
pero no se pueden pulsar hasta que existan.
"""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QEventLoop, QSettings, Qt, QTimer
from PySide6.QtGui import QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QProgressDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPlainTextEdit, QSpinBox,
                               QToolButton, QVBoxLayout, QWidget)

import dtf.cut_ui as DCU
import dtf.export_ui as DEU
import dtf.model as DM
import dtf.preflight as DPR
import dtf.preflight_ui as DFP
import dtf.prep_ui as DPU
import dtf.profile as DPF
import dtf.profile_ui as DFU
import dtf.sheet as DSH
import dtf.sheet_ui as DSU
import dtf.white_ui as DWU
import dtf.store as DS
from save_timer import SaveTimer
import production_core as PC
import flow_history as FH
import theme
import icons as I
import ui as UI
import workspaces.view_kit as VK
import workspaces.wall as WL
from textos import claro, coma

APP = "PhootFlow"
TITLE = "DTF PRODUCTION"
OPEN_ENV = {"vector": "vector", "design": "graphics", "image": "edits", "photo": "edits"}
LINK_TEXT = {"ok": "", "modified": "El archivo ha cambiado desde que se añadió.",
             "missing": "No se encuentra el archivo (se movió o se borró)."}
# «Siguiente paso» de cada página: texto y a dónde lleva
NEXT = {"job": ("Ver los diseños", "designs"), "designs": ("Preparar los diseños", "prep"),
        "prep": ("Poner la tinta blanca", "white"), "white": ("Colocar en la plancha", "gang_sheet"),
        "gang_sheet": ("Ver el corte", "cut"), "cut": ("Revisar antes de imprimir", "preflight"),
        "preflight": ("Exportar", "export")}
# (icono, texto, existe ya): el orden de la especificación (§17)
SECTION_KEYS = {"dashboard": "panel", "panel": "panel", "job": "job", "designs": "designs", "prep": "prep",
                "white": "white", "sheets": "gang_sheet", "gang_sheet": "gang_sheet", "cut": "cut",
                "preflight": "preflight", "export": "export"}


def _label(text: str, kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


def _when(t: float) -> str:
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(t))


def _thumb(path: str, kind: str, size: int = 56) -> QPixmap | None:
    """La imagen en pequeño; None si Qt no puede leerla de una vez (un dibujo, o una imagen enorme)."""
    if kind in ("image", "photo") and os.path.isfile(path):
        r = QImageReader(path)
        r.setAutoTransform(True)
        s = r.size()
        if s.isValid() and s.width() > 0:
            r.setScaledSize(s.scaled(size, size, Qt.KeepAspectRatio))
        img = r.read()
        if not img.isNull():
            return QPixmap.fromImage(img)
    return None


class DtfView(QWidget):
    def __init__(self, cfg_dir: str, host=None, qs: QSettings | None = None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.open_in = getattr(host, "open_from_flow", None)
        self.qs = qs if qs is not None else QSettings(APP, APP)   # las pruebas pasan uno propio
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._disk = None                    # fecha del archivo al leerlo o guardarlo
        self._loading = False
        self.save_timer = SaveTimer(self, 1200, self.save_now)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("dtf", layout="route")      # propuesta C, docs/estilo_comun.md §6
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.strip = self.frame.strip("Diseños", add=lambda: self.add_files(), add_tip="Añadir archivos…",
                                      empty="Aún no hay diseños. Añádelos con «+» o en el paso Diseños.")
        self.d_list = self.strip.list
        self.strip.picked.connect(self._design_picked)
        self.strip.opened.connect(lambda _d: self.open_design())
        self.strip.menuAsked.connect(self._design_menu)
        self.props = self.frame.props(width=300)
        self._pics: dict[tuple, QPixmap | None] = {}
        self._waiting: set[str] = set()      # diseños de la tira cuya miniatura se está preparando
        self.frame.add_page("panel", "Panel", "star", self._dashboard_page())
        self.frame.add_page("job", "Trabajo", "info", self._job_page())
        self.frame.add_page("designs", "Diseños", "image", self._designs_page())
        self.prep = self.frame.add_page("prep", "Preparar", "wand", DPU.PrepPage(self))
        self.white = self.frame.add_page("white", "Tinta blanca", "mask", DWU.WhitePage(self))
        self.sheets = self.frame.add_page("gang_sheet", "Planchas", "layers", DSU.SheetPage(self))
        self.cut = self.frame.add_page("cut", "Corte", "vector", DCU.CutPage(self))
        self.preflight = self.frame.add_page("preflight", "Preflight", "check", DFP.PreflightPage(self))
        self.export = self.frame.add_page("export", "Exportar", "export", DEU.ExportPage(self))
        self.frame.add_planned()          # lo que quede por hacer, del catálogo
        for key, page in (("prep", self.prep), ("white", self.white), ("gang_sheet", self.sheets), ("cut", self.cut)):
            self.props.page_card(key, page.side)
            page.fill()
        for key in ("designs", "preflight", "export"):
            self.frame.page(key).fill()
        self.props.fact("size", "Tamaño de impresión")
        self.props.fact("white", "Tinta blanca")
        self.props.fact("notes", "Avisos")
        self.props.table("Trabajo", [("film", "Film"), ("designs", "Diseños"), ("dpi", "Ppp efectivos"),
                                     ("status", "Estado")])
        self.side_timer = QTimer(self, singleShot=True, interval=0, timeout=self._refresh_side)
        self.sheets.bridge.thumb.connect(lambda *_: self._show_big())
        self.sheets.bridge.thumb.connect(lambda k, *_: self._thumb_done(k))
        self.frame.pageChanged.connect(self._go)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ avisos (sustituibles en las pruebas)
    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, TITLE, text)

    def _info(self, text: str) -> None:
        QMessageBox.information(self, TITLE, text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: trabajos, nombre editable, estado, guardado, deshacer y rehacer."""
        fr = self.frame
        b = UI.icon_button("folder", "Trabajos: nuevo, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nuevo trabajo", self.new_job)
        m.addAction(I.icon("open", 16), "Abrir un archivo de trabajo…", self.open_file)
        m.addAction("Duplicar este trabajo", self.duplicate_job)
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Eliminar este trabajo (a la papelera)", self.delete_job)
        m.addAction("Recuperar un trabajo eliminado…", self.restore_deleted)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(260)
        self.name.setPlaceholderText("Sin trabajo abierto")
        self.name.setToolTip("Nombre del trabajo")
        self.name.editingFinished.connect(self._rename)
        fr.header_left(self.name)
        self.status_lbl = _label("", "muted")
        self.status_lbl.setWordWrap(False)
        fr.header_left(self.status_lbl)
        self.saved_lbl = _label("", "faint")
        self.saved_lbl.setWordWrap(False)
        fr.header_left(self.saved_lbl)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Y)")
        self.b_redo.clicked.connect(self.redo)
        fr.header_right(self.b_undo)
        fr.header_right(self.b_redo)

    def _dashboard_page(self) -> QWidget:
        page = VK.Page("Panel de producción", "Un trabajo reúne los diseños de un cliente o de un pedido, con su "
                       "perfil de producción. Prepáralos, ponles su tinta blanca, colócalos en planchas y expórtalos a tamaño real.")
        page.primary("  Nuevo trabajo", "plus").clicked.connect(self.new_job)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards = {}
        keys = [("pending", "Pendientes"), ("total", "Trabajos")] + [(s, lab) for s, lab in DM.STATUSES.items()] + \
            [("designs", "Diseños guardados"), ("profiles", "Perfiles de producción")]
        for i, (k, lab) in enumerate(keys):
            c = VK.Card()
            n = c.add(_label("0", "h1"))
            c.add(_label(lab, "muted"))
            self.cards[k] = n
            grid.addWidget(c, i // 6, i % 6)
        page.add(grid)
        recent, filt = page.row("Trabajos recientes", "Filtrar por estado", stretches=(4, 1))
        self.recent = WL.Wall(VK.space_color(VK._ws("dtf")))
        self.recent.setMinimumHeight(220)
        self.recent.setToolTip("Doble clic: abrirlo")
        self.recent.itemDoubleClicked.connect(lambda it: self.open_job(it.data(Qt.UserRole)))
        recent.add(self.recent, 1)
        self.recent_none = recent.add(VK.note("No hay trabajos con este filtro.", "empty"))
        self.recent_blank = recent.add(VK.Blank("dtf", "Tu primer trabajo de DTF", "Un pedido, sus diseños y sus planchas, todo a tamaño real.", "Crear un trabajo", self.new_job), 1)
        page.fill()
        self.f_status = QComboBox()
        self.f_status.addItem("Pendientes", "_pending")
        self.f_status.addItem("Todos", "")
        for s, lab in DM.STATUSES.items():
            self.f_status.addItem(lab, s)
        self.f_status.currentIndexChanged.connect(lambda _: self._refresh_dashboard())
        filt.add(self.f_status)
        self.dash_warn = filt.add(VK.note("", "warn"))
        filt.lay.addStretch(1)
        return page

    def _job_page(self) -> QWidget:
        page = VK.Page("Trabajo")
        self.j_page = page
        self.j_title, self.j_summary = page.h1, page.sub
        data, hist = page.row("Datos del trabajo", "Historial", stretches=(3, 2))
        self.j_form = QWidget()
        f = QFormLayout(self.j_form)
        f.setContentsMargins(0, 0, 0, 0)
        self.client = QLineEdit()
        self.client.setPlaceholderText("Nombre del cliente o de la tienda")
        self.client.editingFinished.connect(lambda: self._set_field(("client", "name"), self.client.text().strip()))
        self.client_ref = QLineEdit()
        self.client_ref.setPlaceholderText("Número de pedido o referencia")
        self.client_ref.editingFinished.connect(lambda: self._set_field(("client", "ref"),
                                                                        self.client_ref.text().strip()))
        self.status = QComboBox()
        for s, lab in DM.STATUSES.items():
            self.status.addItem(lab, s)
        self.status.activated.connect(lambda _: self._set_status(self.status.currentData()))
        self.profile = QComboBox()
        self.profile.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)     # un nombre largo no ensancha la página
        self.profile.setMinimumContentsLength(14)
        self.profile.setToolTip("Perfil de producción (el mismo almacén que los perfiles de fabricante de FLOW). "
                                "El «Genérico» no es la especificación de nadie.")
        self.profile.activated.connect(lambda _: self._pick_profile(self.profile.currentData()))
        self.material = QLineEdit()
        self.material.setPlaceholderText("Film, polvo, prenda… (texto libre)")
        self.material.editingFinished.connect(lambda: self._set_field(("material",), self.material.text().strip()))
        self.due = QLineEdit()
        self.due.setPlaceholderText("Fecha de entrega (texto libre)")
        self.due.editingFinished.connect(lambda: self._set_field(("due",), self.due.text().strip()))
        self.j_notes = QPlainTextEdit()
        self.j_notes.setPlaceholderText("Observaciones del pedido: colores de prenda, posiciones, urgencias…")
        self.j_notes.setMinimumHeight(90)
        self.j_notes.textChanged.connect(lambda: self._set_field(("notes",), self.j_notes.toPlainText(), merge=True))
        f.addRow("Cliente", self.client)
        f.addRow("Referencia", self.client_ref)
        f.addRow("Estado", self.status)
        pr = QHBoxLayout()
        pr.addWidget(self.profile, 1)
        self.b_profile = VK.button("Valores de DTF…", "ghost", None, "Film, resolución, tinta blanca, corte y precio: lo "
                                   "que ha dicho el taller")
        self.b_profile.clicked.connect(lambda: self.edit_profile())
        pr.addWidget(self.b_profile)
        f.addRow("Perfil de producción", pr)
        self.j_profile = VK.note("", "faint")
        f.addRow("", self.j_profile)
        f.addRow("Material", self.material)
        f.addRow("Entrega", self.due)
        f.addRow("Observaciones", self.j_notes)
        data.add(self.j_form)
        self.j_empty = QWidget()
        ev = QVBoxLayout(self.j_empty)
        ev.setContentsMargins(0, 0, 0, 0)
        ev.addWidget(VK.note("No hay ningún trabajo abierto. Crea uno o ábrelo desde el panel.", "empty"))
        b = VK.button("  Nuevo trabajo", "ghost", "plus")
        b.clicked.connect(self.new_job)
        ev.addWidget(b, 0, Qt.AlignCenter)
        data.add(self.j_empty)
        self.j_log = QListWidget()
        self.j_log.setObjectName("list")
        self.j_log.setMinimumHeight(160)
        self.j_log.setMinimumWidth(250)          # la fecha y lo que pasó se leen; si no cabe al lado, va debajo
        hist.add(self.j_log, 1)
        hist.add(_label("ARCHIVOS EXPORTADOS", "blockTitle"))
        self.j_exports = QListWidget()
        self.j_exports.setObjectName("list")
        self.j_exports.setMaximumHeight(160)
        page.fill()
        hist.add(self.j_exports)
        return page

    def _designs_page(self) -> QWidget:
        page = VK.Page("Diseños", "Archivos del trabajo a su tamaño de impresión. Se enlazan por referencia: el "
                       "original no se copia ni se modifica.")
        self.b_add = page.primary("  Añadir archivos…", "plus",
                                  "PNG, TIFF, JPEG, WebP, SVG, documentos de Vector y diseños de Graphics.")
        self.b_add.clicked.connect(self.add_files)
        self.b_from = page.ghost("Añadir desde…", "folder",
                                 "Biblioteca de PhootFlow, diseños de Graphics y documentos de Vector")
        m = QMenu(self.b_from)
        m.aboutToShow.connect(lambda: self._fill_from_menu(m))
        self.b_from.setMenu(m)
        card = page.card(stretch=1)
        row = QHBoxLayout()
        self.b_prep = VK.button("Preparar", "ghost", "wand", "Quitar fondo, recortar, transparencias, bordes…")
        self.b_prep.clicked.connect(self.prepare_design)
        self.b_dup = VK.button("Duplicar", "ghost", None, "Otra ficha del mismo archivo (otro tamaño, otras copias)")
        self.b_dup.clicked.connect(self.duplicate_design)
        self.b_open = VK.button("Abrir en su editor", "ghost", "open")
        self.b_open.clicked.connect(self.open_design)
        self.b_remove = VK.button("Quitar", "ghost", "trash", "Quita el diseño del trabajo; el archivo no se borra")
        self.b_remove.clicked.connect(self.remove_design)
        for b in (self.b_prep, self.b_dup, self.b_open, self.b_remove):
            row.addWidget(b)
        row.addStretch(1)
        card.add(row)
        self.d_big = DPU.Preview()
        card.add(self.d_big, 1)
        props = QWidget()
        f = QFormLayout(props)
        f.setContentsMargins(0, 0, 0, 0)
        f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.d_name = QLineEdit()
        self.d_name.editingFinished.connect(lambda: self._set_design(name=self.d_name.text().strip()))
        self.d_w = QDoubleSpinBox(decimals=1, minimum=0, maximum=DM.MAX_SIZE_MM, suffix=" mm")
        self.d_h = QDoubleSpinBox(decimals=1, minimum=0, maximum=DM.MAX_SIZE_MM, suffix=" mm")
        self.d_lock = QCheckBox("Mantener la proporción")
        self.d_lock.setChecked(True)
        self.d_w.editingFinished.connect(lambda: self._set_size("w"))
        self.d_h.editingFinished.connect(lambda: self._set_size("h"))
        self.d_qty = QSpinBox(minimum=1, maximum=DM.MAX_QTY)
        self.d_qty.editingFinished.connect(lambda: self._set_design(qty=self.d_qty.value()))
        self.d_mirror = QCheckBox("Imprimir en espejo")
        self.d_mirror.setToolTip("Solo este diseño. El espejo de toda la plancha se elige al exportar, según el taller")
        self.d_mirror.toggled.connect(lambda on: self._set_design(mirror=on))
        self.d_rot = QComboBox()
        for r in (0, 90, 180, 270):
            self.d_rot.addItem(f"{r}°", r)
        self.d_rot.activated.connect(lambda _: self._set_design(rotation=self.d_rot.currentData()))
        self.d_notes = QPlainTextEdit()
        self.d_notes.setMaximumHeight(90)
        self.d_notes.textChanged.connect(lambda: self._set_design(notes=self.d_notes.toPlainText(), merge=True))
        self.d_info = _label("", "muted")
        self.d_dpi = _label("", "")
        self.d_dpi_level = ""
        self.d_link = VK.note("", "warn")
        lr = UI.FlowLayout()
        self.b_accept = VK.button("Aceptar el cambio", "ghost")
        self.b_accept.clicked.connect(self._accept_change)
        self.b_relink = VK.button("Buscar el archivo…", "ghost")
        self.b_relink.clicked.connect(self._relink)
        lr.addWidget(self.b_accept)
        lr.addWidget(self.b_relink)
        f.addRow("Nombre", self.d_name)
        f.addRow("Ancho", self.d_w)
        f.addRow("Alto", self.d_h)
        f.addRow("", self.d_lock)
        f.addRow("Copias", self.d_qty)
        f.addRow("Giro", self.d_rot)
        f.addRow("", self.d_mirror)
        f.addRow("Notas", self.d_notes)
        f.addRow(self.d_info)
        f.addRow(self.d_dpi)
        f.addRow(self.d_link)
        f.addRow(lr)
        self.d_props = props
        self.props.page_card("designs", props)
        self.d_empty = card.add(VK.note("", "empty"))
        return page

    # ------------------------------------------------------------------ navegación
    def _go(self, key: str) -> None:
        if key == "panel":
            self._refresh_dashboard()
        elif key == "job":
            self._refresh_job()                 # los diseños y las planchas pueden haber cambiado en su página
        elif key == "designs":
            self._show_big()
        elif key in ("prep", "white"):
            self._to_page(getattr(self, key))
        elif key == "gang_sheet":
            self.sheets.refresh()
        elif key == "cut":
            if self.cut.sheet() is None:        # con una plancha a la vista, sigue la plancha
                self._to_page(self.cut)
            else:
                self.cut.refresh()
        elif key == "preflight":
            self.preflight.refresh()
        elif key == "export":
            self.export.refresh()
        self.side_timer.start()

    def _to_page(self, page) -> None:
        """La página, con el diseño elegido en la tira."""
        did = self.strip.current()
        if did and page.did != did:
            page._pick(did)
        else:
            page.refresh()

    def _design_picked(self, did: str) -> None:
        self._load_design_props()
        page = {"prep": self.prep, "white": self.white, "cut": self.cut}.get(self.frame.current())
        if page is not None:
            page._pick(did)
        self._show_big()
        self.side_timer.start()

    def mark_design(self, did: str) -> None:
        """Una página ha elegido otro diseño: la tira y sus datos lo siguen."""
        if did != self.strip.current():
            self.strip.set_current(did)
            self._load_design_props()
            self.side_timer.start()

    def _design_menu(self, did: str, pos) -> None:
        m = QMenu(self)
        m.addAction(I.icon("wand", 16), "Preparar", self.prepare_design)
        m.addAction("Duplicar", self.duplicate_design)
        m.addAction(I.icon("open", 16), "Abrir en su editor", self.open_design)
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Quitar del trabajo", self.remove_design)
        m.exec(pos)

    def _show_big(self) -> None:
        """El diseño elegido, en grande, como quedará (con sus pasos, su espejo y su giro)."""
        if self.frame.current() != "designs":
            return
        d = self._cur_design()
        pm = None
        self.d_big.note = ""
        if d is None:
            self.d_big.note = "" if self.doc is None or not self.doc["designs"] else "Elige un diseño en la tira."
        else:
            self.sheets._request(d)
            pm = self.sheets._pixmap(d, 0)
            if pm is None:
                ready = self.sheets._thumb_key(d) in self.sheets.thumbs
                self.d_big.note = "Sin vista previa de este archivo." if ready else "Cargando…"
        self.d_big.img = pm.toImage() if pm is not None else None
        self.d_big.setVisible(d is not None or bool(self.d_big.note))
        self.d_big.update()

    # ------------------------------------------------------------------ propiedades y recorrido
    def _refresh_side(self) -> None:
        """Lo de la derecha y las ✓ del recorrido. No cambia nada del trabajo."""
        fr, pr, doc, d = self.frame, self.props, self.doc, self._cur_design()
        if doc is None:
            for k in ("size", "white", "notes"):
                pr.set_fact(k, "")
            for k in pr.rows:
                pr.set_row(k, "")
            for k in fr.keys():
                fr.set_done(k, False)
            pr.set_next("", None)
            return
        prof, links = self.cur_profile(), DM.links(doc)
        dpis = {x["id"]: DM.effective_dpi(doc, x) for x in doc["designs"]}
        notes = []
        if d is not None:
            size, dpi = d["size_mm"], dpis[d["id"]]
            pr.set_fact("size", "" if fr.current() == "designs" else
                        (f"{coma(size[0]):g} × {coma(size[1]):g} mm" + (f" · {dpi:.0f} ppp" if dpi else "")) if size else
                        "Sin tamaño todavía", not size)
            w = DM.white_settings(doc, d, prof)
            pr.set_fact("white", "" if fr.current() == "white" else
                        f"Umbral {coma(w['alpha_threshold']):g} · encogido {coma(w['choke_mm']):g} mm")
            if not size:
                notes.append("Falta su tamaño de impresión.")
            if dpi is not None and dpi < DPF.get(prof, "min_dpi"):
                notes.append(f"Resolución insuficiente: {dpi:.0f} ppp.")
            if links[d["id"]] != "ok":
                notes.append(LINK_TEXT[links[d["id"]]])
        else:
            pr.set_fact("size", "")
            pr.set_fact("white", "")
        pr.set_fact("notes", "\n".join(notes), True)
        sheets, s = doc["sheets"], DM.summary(doc)
        pr.set_row("film", f"{coma(sheets[0]['width_mm'] / 10):g} cm · {len(sheets)} plancha" + ("s" if len(sheets) != 1 else "")
                   if sheets else "sin plancha")
        pr.set_row("designs", f"{s['designs']} · {s['units']} copia" + ("s" if s["units"] != 1 else ""))
        known = [x for x in dpis.values() if x]
        pr.set_row("dpi", f"el más pobre, {min(known):.0f}" if known else "")
        pr.set_row("status", DM.STATUSES[doc["status"]])
        has, by = bool(doc["designs"]), DM.designs_by_id(doc)
        fr.set_done("job", has)
        fr.set_done("designs", has and not s["no_size"] and all(v == "ok" for v in links.values()))
        fr.set_done("prep", has and all(x["steps"] for x in doc["designs"]))
        bad = [DSH.conflicts(x, by) for x in sheets]
        fr.set_done("gang_sheet", bool(sheets) and not DSH.missing(doc) and not any(c["overlap"] or c["outside"] for c in bad))
        last = DPR.last(doc)
        fr.set_done("preflight", DPR.state(doc, prof) == "current" and
                    not any(i.get("level") == "error" for i in (last or {}).get("issues", [])))
        fr.set_done("export", bool(doc["exports"]))
        if not has:
            pr.set_next("Añadir diseños", self._next_add)
        else:
            text, key = NEXT.get(fr.current(), ("", ""))
            pr.set_next(text, (lambda: self.show_section(key)) if key else None)

    def _next_add(self) -> None:
        self.show_section("designs")
        self.add_files()

    def export_current(self) -> None:
        """El Exportar del carril: la página, para ver qué va a salir antes de pulsar."""
        self.show_section("export")

    def show_section(self, key: str) -> None:
        self.frame.go(SECTION_KEYS.get(key, "panel"))

    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("dtf/last", "")
        if last in {p["id"] for p in DS.STORE.list_projects(self.cfg)}:
            self.open_job(last, go=False)

    # ------------------------------------------------------------------ trabajos
    def _stamp(self):
        """Qué archivo hay ahora en el disco (para saber si alguien más —FASHION— ha escrito en él)."""
        try:
            return os.stat(DS.STORE.path_of(self.cfg, self.doc["id"])).st_mtime_ns if self.doc else None
        except OSError:
            return None

    def sync_disk(self) -> bool:
        """FASHION ha enviado algo a este mismo trabajo: entra como un paso que se puede deshacer."""
        if self.doc is None or self.hist is None or self._stamp() in (None, self._disk):
            return False
        self.save_now()                                          # lo que tuviera sin guardar, junto con lo recibido
        if self._stamp() == self._disk:
            return True
        try:
            new = DS.STORE.load(self.cfg, self.doc["id"])
        except (OSError, ValueError):
            return False
        self._disk = self._stamp()
        self.doc.clear()
        self.doc.update(new)
        self.hist.commit(self.doc, "Recibido de FASHION")
        self.hist.mark_saved()
        self._refresh_all()
        return True

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.sync_disk()

    def _set_doc(self, doc: dict | None) -> None:
        self.preflight.job_changed()
        self.export.job_changed()
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        self._disk = self._stamp()
        if doc is not None:
            self.qs.setValue("dtf/last", doc["id"])
        self._refresh_all()

    def new_job(self) -> None:
        self.save_now()
        name, ok = QInputDialog.getText(self, "Nuevo trabajo", "Nombre del trabajo:", text="Trabajo sin título")
        if not ok:
            return
        doc = DM.new_job(name.strip() or "Trabajo sin título")
        DS.STORE.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("job")

    def open_job(self, pid: str, go: bool = True) -> None:
        if not pid:
            return
        if self.doc is not None and self.doc["id"] == pid and self.sync_disk():
            if go:
                self.show_section("job")
            return
        self.save_now()
        try:
            doc = DS.STORE.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo abrir el trabajo:\n{claro(e)}")
            return
        doc = DS.STORE.recover(self.cfg, pid, doc, lambda: self._ask(
            "Este trabajo tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?"))
        self._set_doc(doc)
        if go:
            self.show_section("job")

    def open_path(self, path: str) -> bool:
        """Abrir un .pfdtf (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc = DS.STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        self.open_job(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir trabajo", "", f"Trabajos DTF (*{DM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_job(self) -> None:
        if not self.doc:
            return
        self.save_now()

        def clean(d):  # la copia empieza de cero: ni historial de estados ni exportaciones del original
            d["status"], d["log"], d["exports"], d["preflight"] = "draft", [], [], []
        self._set_doc(DS.STORE.duplicate(self.cfg, self.doc, clean=clean))

    def delete_job(self) -> None:
        if not self.doc:
            return
        if not self._ask(f"¿Mover «{self.doc['name']}» a la papelera de DTF PRODUCTION? Se puede recuperar "
                         "desde el menú de trabajos. Los diseños enlazados no se tocan."):
            return
        self.save_timer.stop()
        DS.STORE.save(self.cfg, self.doc, version=False)
        DS.STORE.delete(self.cfg, self.doc["id"])
        self.qs.remove("dtf/last")
        self._set_doc(None)
        self.show_section("dashboard")

    def restore_deleted(self) -> None:
        items = DS.STORE.deleted_projects(self.cfg)
        if not items:
            self._info("La papelera de DTF PRODUCTION está vacía.")
            return
        names = [f"{r['name']}  ·  {_when(r['deleted'])}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar trabajo", "Trabajo eliminado:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            DS.STORE.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return
        self.open_job(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            try:
                DS.STORE.snapshot(self.cfg, self.doc, label.strip())
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
                return
            if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
                self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = DS.STORE.versions(self.cfg, self.doc["id"])
        if not vs:
            self._info("Este trabajo todavía no tiene versiones guardadas.")
            return
        names = [_when(x["when"]) + (f"  ·  {x['label']}" if x["label"] else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        self.save_now()
        DS.STORE.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        doc = DS.STORE.restore_version(vs[names.index(choice)]["path"])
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

    def run_long(self, text: str, fn):
        """Hace `fn(cancelled)` en un hilo con una ventana de progreso y Cancelar, y devuelve lo que dé (None si se
        cancela). Lo que falle se lanza aquí."""
        if getattr(self, "sync_render", False):
            return fn(lambda: False)
        stop, out = threading.Event(), {}

        def work():
            try:
                out["value"] = fn(stop.is_set)
            except InterruptedError:
                pass
            except Exception as e:  # noqa: BLE001 — se vuelve a lanzar en la ventana
                out["error"] = e
        dlg = QProgressDialog(text, "Cancelar", 0, 0, self)
        dlg.setWindowTitle("DTF PRODUCTION")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(400)
        dlg.setAutoClose(False)
        t = threading.Thread(target=work, daemon=True)
        t.start()
        loop, tick = QEventLoop(), QTimer()
        tick.timeout.connect(lambda: None if t.is_alive() else loop.quit())
        tick.start(40)
        dlg.canceled.connect(stop.set)
        loop.exec()                                      # al cancelar espera a que el paso en curso acabe
        dlg.canceled.disconnect()
        dlg.close()
        dlg.deleteLater()
        if "error" in out:
            raise out["error"]
        return None if stop.is_set() else out.get("value")

    @staticmethod
    def when(t: float) -> str:
        return _when(t)

    def note_record(self) -> None:
        """Guarda con el trabajo algo que no es una decisión (el informe del preflight, lo exportado): sin paso que
        deshacer."""
        if self.doc is not None and self.hist is not None:
            self.hist.cur = FH._dump(self.doc)
            if self.hist.dirty():
                self.saved_lbl.setText("Cambios sin guardar…")
                self.save_timer.start()

    def go_to_issue(self, i: dict) -> None:
        """Lleva a la página donde se arregla una incidencia, con su diseño o su plancha a la vista."""
        key, did, sid = i.get("go") or "job", i.get("design"), i.get("sheet")
        if did and DM.design(self.doc, did):
            self.prep.did = self.white.did = self.cut.did = did
            self.strip.set_current(did)
            self._load_design_props()
        if sid and DM.sheet(self.doc, sid):
            self.sheets.sid = sid
            self.sheets._keep = list(i.get("items") or []) or None
            self.cut.did = sid if not did else did
        self.show_section(key)

    def undo(self) -> None:
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        kept = {k: self.doc[k] for k in ("preflight", "exports")}    # lo que ya pasó no se deshace
        self.doc.clear()
        self.doc.update(DM.normalize(doc), **kept)
        self.hist.cur = FH._dump(self.doc)
        self.save_timer.start()
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        if self._stamp() not in (None, self._disk):              # FASHION ha escrito en él mientras tanto: se juntan
            DM.take_sent(self.doc, DS.STORE.load(self.cfg, self.doc["id"]))
            self.hist.commit(self.doc, "Recibido de FASHION")
            self._refresh_all()
        try:
            DS.STORE.save(self.cfg, self.doc)
            self._disk = self._stamp()
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            DS.STORE.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        self.preflight.job_changed()
        self.export.shutdown()
        self.save_now()

    def release_view(self, env: str, view) -> None:  # DTF aún no pide vistas prestadas al Shell
        pass

    # ------------------------------------------------------------------ datos del trabajo
    def _rename(self) -> None:
        if self.doc and self.name.text().strip() and self.name.text().strip() != self.doc["name"]:
            self.doc["name"] = self.name.text().strip()[:120]
            self._changed("Renombrar")
            self._refresh_job()

    def _set_field(self, path: tuple, value, merge: bool = False) -> None:
        if self._loading or not self.doc:
            return
        d = self.doc
        for k in path[:-1]:
            d = d[k]
        if d.get(path[-1]) == value:
            return
        d[path[-1]] = value
        self._changed("Datos del trabajo", key=".".join(path) if merge else None)
        self._refresh_job(form=False)

    def cur_profile(self) -> dict:
        """El perfil del trabajo; el genérico si no se encuentra."""
        want = (self.doc or {}).get("profile")
        ps = self._profiles()
        return next((p for p in ps if p.get("id") == want), ps[0])

    def _pick_profile(self, pid: str) -> None:
        self._set_field(("profile",), pid)
        self._refresh_profile()
        self._load_design_props(form=False)

    def _refresh_profile(self) -> None:
        if self.doc is not None:
            self.j_profile.setText(DPF.describe(self.cur_profile()))

    def edit_profile(self, dialog=None) -> dict | None:
        """Edita los valores de DTF del perfil del trabajo. El genérico no se modifica: se crea uno para el taller."""
        if self.doc is None:
            return None
        import production as PR
        p = self.cur_profile()
        if p.get("builtin"):
            p = dict(PR.generic_profile(), id="", builtin=False, name="Mi taller DTF")
        dlg = (dialog or DFU.ProfileDialog)(p, self)
        if not dlg.exec():
            return None
        try:
            saved = PR.Profiles(self.cfg).save(dlg.result_profile())
        except (OSError, ValueError) as e:
            self._warn(f"No se pudo guardar el perfil:\n{claro(e)}")
            return None
        self._set_field(("profile",), saved["id"])
        self._refresh_job()
        self._load_design_props(form=False)
        return saved

    def _set_status(self, status: str) -> None:
        if self._loading or not self.doc or not DM.set_status(self.doc, status):
            return
        self._changed("Estado: " + DM.STATUSES[status])
        self._refresh_job(form=False)

    # ------------------------------------------------------------------ diseños
    def _cur_design(self) -> dict | None:
        it = self.d_list.currentItem()
        return DM.design(self.doc, it.data(Qt.UserRole)) if (it and self.doc) else None

    def add_files(self) -> None:
        if not self.doc:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Añadir diseños", "", "Diseños (*.png *.tif *.tiff *.jpg *.jpeg *.webp *.svg *.pfvector *.json);;"
                                        "Todos los archivos (*)")
        self.add_paths(paths)

    def add_paths(self, paths: list[str]) -> list[dict]:
        bad, added = [], []
        for p in paths:
            try:
                if p.lower().endswith(".svg"):
                    from ai_core.vectorize.sanitize import sanitize
                    with open(p, "rb") as f:
                        sanitize(f.read())   # un SVG roto o peligroso no entra
                added.append(DM.add_design(self.doc, p))
            except Exception as e:  # noqa: BLE001
                bad.append(f"{os.path.basename(p)}: {claro(e)}")
        if added:
            self._changed("Añadir diseños")
            self._refresh_designs(select=added[-1]["id"])
        if bad:
            self._warn("No se añadieron:\n" + "\n".join(bad))
        return added

    def sources(self) -> dict:
        """Lo que se puede añadir sin buscar en el disco: {grupo: [(nombre, ruta, módulo)]}."""
        out = {"library": [], "graphics": [], "vector": []}
        try:
            import flow_assets as FA
            lib = FA.Library(self.cfg)
            for k in DM.DESIGN_KINDS:
                for r in lib.query(kind=k)[:60]:
                    if os.path.isfile(r.get("path", "")):
                        out["library"].append((r.get("name") or os.path.basename(r["path"]), r["path"],
                                               r.get("module") or "library"))
        except Exception:  # noqa: BLE001 — sin biblioteca no hay nada que ofrecer
            pass
        try:
            import graphics_engine as G
            for path, d in G.list_designs(G.designs_dir(self.cfg))[:60]:
                out["graphics"].append((d.get("name") or os.path.basename(path), path, "graphics"))
        except Exception:  # noqa: BLE001
            pass
        try:
            import vector_model as VM
            folder = VM.docs_dir(self.cfg)
            cur = getattr(getattr(self.host, "vector", None), "path", None)
            names = sorted((n for n in os.listdir(folder) if n.endswith(VM.EXT)),
                           key=lambda n: -os.path.getmtime(os.path.join(folder, n)))
            paths = ([cur] if cur and os.path.isfile(cur) else []) + \
                [os.path.join(folder, n) for n in names if os.path.join(folder, n) != cur]
            for p in paths[:60]:
                label = os.path.splitext(os.path.basename(p))[0] + ("  (abierto en Vector)" if p == cur else "")
                out["vector"].append((label, p, "vector"))
        except Exception:  # noqa: BLE001
            pass
        return out

    def _fill_from_menu(self, m: QMenu) -> None:
        m.clear()
        titles = {"library": "Biblioteca", "graphics": "Diseños de Graphics", "vector": "Documentos de Vector"}
        for key, items in self.sources().items():
            sub = m.addMenu(titles[key])
            if not items:
                sub.addAction("(vacío)").setEnabled(False)
            for name, path, module in items:
                sub.addAction(name, lambda p=path, mod=module, k=key: self.add_from(p, mod, k))

    def add_from(self, path: str, module: str, origin: str) -> dict | None:
        if not self.doc:
            return None
        try:
            d = DM.add_design(self.doc, path, module=module, origin={"kind": origin if origin != "library"
                                                                     else "library"})
        except ValueError as e:
            self._warn(claro(e))
            return None
        self._changed("Añadir diseño")
        self._refresh_designs(select=d["id"])
        return d

    def prepare_design(self) -> None:
        d = self._cur_design()
        if d is not None:
            self.show_section("prep")

    def duplicate_design(self) -> None:
        d = self._cur_design()
        if d is None:
            return
        n = DM.duplicate_design(self.doc, d["id"])
        self._changed("Duplicar diseño")
        self._refresh_designs(select=n["id"])

    def open_design(self) -> None:
        d = self._cur_design()
        if d is None:
            return
        rec = DM.design_asset(self.doc, d)
        if not os.path.isfile(rec["path"]):
            self._warn("No se encuentra el archivo. Usa «Buscar el archivo…».")
            return
        env = OPEN_ENV.get(rec["kind"])
        if env is None or self.open_in is None:
            self._info(rec["path"])
            return
        self.save_now()
        self.open_in(env, rec["path"])

    def remove_design(self) -> None:
        d = self._cur_design()
        if d is not None and DM.remove_design(self.doc, d["id"]):
            self._changed("Quitar diseño")
            self._refresh_designs()

    def _set_design(self, merge: bool = False, **fields) -> None:
        d = self._cur_design()
        if self._loading or d is None or all(d.get(k) == v for k, v in fields.items()):
            return
        DM.set_design(self.doc, d["id"], **fields)
        self._changed("Cambiar diseño", key=("design-" + d["id"] + "-" + ",".join(fields)) if merge else None)
        self._refresh_designs(select=d["id"], props=False)
        self._load_design_props(form=False)

    def _set_size(self, edited: str) -> None:
        d = self._cur_design()
        if self._loading or d is None:
            return
        w, h = self.d_w.value(), self.d_h.value()
        old = d["size_mm"]
        if self.d_lock.isChecked() and old and old[0] and old[1]:
            if edited == "w":
                h = round(w * old[1] / old[0], 1)
            else:
                w = round(h * old[0] / old[1], 1)
        self._set_design(size_mm=[w, h] if w > 0 and h > 0 else None)

    def _accept_change(self) -> None:
        d = self._cur_design()
        if d is not None:
            DM.accept_change(self.doc, d["id"])
            self._changed("Aceptar cambio del archivo")
            self._refresh_designs(select=d["id"])

    def _relink(self) -> None:
        d = self._cur_design()
        if d is None:
            return
        p, _ = QFileDialog.getOpenFileName(self, "Buscar el archivo", "", "Todos los archivos (*)")
        if p:
            try:
                DM.relink(self.doc, d["id"], p)
            except ValueError as e:
                self._warn(claro(e))
                return
            self._changed("Volver a enlazar")
            self._refresh_designs(select=d["id"])

    # ------------------------------------------------------------------ refresco
    def _refresh_all(self) -> None:
        self._loading = True
        try:
            self.name.setText(self.doc["name"] if self.doc else "")
            self.name.setEnabled(self.doc is not None)
            self._refresh_job()
            self._refresh_designs()
            self._refresh_dashboard()
            self._refresh_actions()
            if self.pages.currentWidget() is self.prep:
                self.prep.refresh()
            elif self.pages.currentWidget() is self.white:
                self.white.refresh()
            elif self.pages.currentWidget() is self.sheets:
                self.sheets.refresh()
            elif self.pages.currentWidget() is self.cut:
                self.cut.refresh()
            elif self.pages.currentWidget() is self.preflight:
                self.preflight.refresh()
            elif self.pages.currentWidget() is self.export:
                self.export.refresh()
        finally:
            self._loading = False

    def _refresh_actions(self) -> None:
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        has = self.doc is not None
        for b in (self.b_add, self.b_from, self.strip.b_add):
            b.setEnabled(has)
        self.side_timer.start()

    def _profiles(self) -> list[dict]:
        try:
            import production as PR
            return PR.Profiles(self.cfg).all()
        except Exception:  # noqa: BLE001 — sin perfiles legibles queda el genérico
            return [{"id": "generico", "name": "Genérico (no es la especificación de ningún fabricante)"}]

    def _refresh_dashboard(self) -> None:
        jobs = DS.STORE.list_projects(self.cfg)
        dash = DM.dashboard(jobs)
        for k, n in self.cards.items():
            val = {"pending": dash["pending"], "total": dash["total"], "designs": dash["designs"],
                   "profiles": len(self._profiles())}.get(k, dash["by_status"].get(k, 0))
            n.setText(str(val))
        want = self.f_status.currentData()
        rows = [j for j in jobs if (want == "_pending" and j.get("status") in DM.OPEN_STATUSES) or not want
                or j.get("status") == want]
        self.recent.clear()
        for j in rows:
            extra = f" · {j['client']}" if j.get("client") else ""
            it = QListWidgetItem(I.icon("graphics", 64), f"{j['name']}{extra}")
            it.setData(WL.NOTE, f"{PC.n_of(j.get('designs', 0), 'diseño', 'diseños')}, {PC.n_of(j.get('units', 0), 'unidad', 'unidades')} · "
                                f"{_when(j['modified'])}" + ("  · ⚠ recuperable" if j.get("recovery") else ""))
            it.setData(WL.TAG, DM.STATUSES.get(j.get("status"), ""))
            it.setToolTip(f"{it.text()}\n{it.data(WL.NOTE)}")
            it.setData(WL.PIC, self._cover(j.get("cover")))
            it.setData(Qt.UserRole, j["id"])
            self.recent.addItem(it)
        self.recent.setVisible(bool(rows))
        self.recent_none.setVisible(not rows and bool(jobs))
        self.recent_blank.setVisible(not jobs)
        self.dash_warn.setText(PC.n_of(len(dash["broken"]), "trabajo", "trabajos") + " con archivos cambiados o que no se encuentran."
                               if dash["broken"] else "")

    def _cover(self, c: dict | None) -> QPixmap | None:
        """La imagen de un trabajo del Panel, leída una vez mientras no cambie."""
        try:
            key = (c["path"], os.stat(c["path"]).st_mtime_ns, "cover") if c else None
        except OSError:
            key = None
        if key is None:
            return None
        if key not in self._pics:
            self._pics[key] = _thumb(c["path"], c["kind"], WL.SIDE)
        return self._pics[key]

    def _refresh_job(self, form: bool = True) -> None:
        has = self.doc is not None
        self.j_form.setVisible(has)
        self.j_empty.setVisible(not has)
        self.status_lbl.setText(f"· {DM.STATUSES[self.doc['status']]}" if has else "")
        if not has:
            self.j_page.set_title("Trabajo", "")
            self.j_log.clear()
            self.j_exports.clear()
            return
        s = DM.summary(self.doc)
        self.j_page.set_title("Trabajo",
                              f"{PC.n_of(s['designs'], 'diseño', 'diseños')}, {PC.n_of(s['units'], 'unidad', 'unidades')}, {coma(s['area_cm2']):g} cm² de cajas "
                              "impresas" + (f" · {s['no_size']} sin tamaño" if s["no_size"] else "") +
                              f" · creado el {_when(self.doc['created'])}")
        if form:
            was = self._loading
            self._loading = True
            try:
                self.client.setText(self.doc["client"]["name"])
                self.client_ref.setText(self.doc["client"]["ref"])
                self.status.setCurrentIndex(max(0, self.status.findData(self.doc["status"])))
                self.profile.clear()
                for p in self._profiles():
                    self.profile.addItem(p.get("name") or p["id"], p["id"])
                i = self.profile.findData(self.doc["profile"])
                if i < 0:
                    self.profile.addItem(f"{self.doc['profile']} (no se encuentra)", self.doc["profile"])
                    i = self.profile.count() - 1
                self.profile.setCurrentIndex(i)
                self.material.setText(self.doc["material"])
                self.due.setText(self.doc["due"])
                if self.j_notes.toPlainText() != self.doc["notes"]:
                    self.j_notes.setPlainText(self.doc["notes"])
            finally:
                self._loading = was
        self.status.setCurrentIndex(max(0, self.status.findData(self.doc["status"])))
        self._refresh_profile()
        self.j_log.clear()
        for e in reversed(self.doc["log"]):
            self.j_log.addItem(f"{_when(e['when'])}  {DM.STATUSES.get(e.get('from'), '—')} → {DM.STATUSES[e['to']]}"
                               + (f" · {e['note']}" if e.get("note") else ""))
        self.j_log.addItem(f"{_when(self.doc['created'])}  Creado")
        self.j_exports.clear()
        for x in self.doc["exports"]:
            self.j_exports.addItem(f"{_when(x.get('when', 0))}  {os.path.basename(x.get('path', ''))}")
        if not self.doc["exports"]:
            self.j_exports.addItem("Todavía no se ha exportado nada.")

    def _refresh_designs(self, select: str | None = None, props: bool = True) -> None:
        cur = select or (self.d_list.currentItem().data(Qt.UserRole) if self.d_list.currentItem() else None)
        was = self._loading
        self._loading = True
        try:
            items = []
            if self.doc is None:
                self.d_empty.setText("Abre o crea un trabajo para añadir diseños.")
            else:
                lk = DM.links(self.doc)
                for d in self.doc["designs"]:
                    rec = DM.design_asset(self.doc, d)
                    size = f"{coma(d['size_mm'][0]):g} × {coma(d['size_mm'][1]):g} mm" if d["size_mm"] else "sin tamaño"
                    warn = {"modified": "  · cambiado", "missing": "  · no se encuentra"}.get(lk[d["id"]], "")
                    items.append((d["id"], d["name"], f"{size} · ×{d['qty']}" + (" · espejo" if d["mirror"] else "")
                                  + warn, self._pic(rec, d), bool(warn) or not d["size_mm"]))
                self.d_empty.setText("" if self.doc["designs"] else
                                     "Añade los archivos de este trabajo. Se enlazan por referencia: el original no "
                                     "se copia ni se modifica.")
            ids = [x[0] for x in items]
            self.strip.set_items(items, cur if cur in ids else (ids or [""])[0])
        finally:
            self._loading = was
        if props:
            self._load_design_props()
        self._show_big()
        self.side_timer.start()

    def _pic(self, rec: dict, d: dict) -> QPixmap:
        """La imagen de la tira; cada archivo se lee una vez mientras no cambie. Un dibujo o una imagen enorme usan la
        miniatura que se prepara aparte; hasta que está, su icono."""
        try:
            key = (rec["path"], os.stat(rec["path"]).st_mtime_ns)
        except OSError:
            key = (rec["path"], 0)
        if key not in self._pics:
            if len(self._pics) > 300:
                self._pics.clear()
            self._pics[key] = _thumb(rec["path"], rec["kind"], 160)
        if self._pics[key] is not None:
            return self._pics[key]
        if os.path.isfile(rec["path"]):
            self.sheets._request(d)
            pm = self.sheets._pixmap(d, 0)
            if pm is not None:
                return pm
            self._waiting.add(d["id"])
        return I.pixmap("vector" if rec["kind"] == "vector" else "graphics", 160, theme.ICON)

    def _thumb_done(self, key: str) -> None:
        if key.split(":", 1)[0] in self._waiting:
            self._waiting.discard(key.split(":", 1)[0])
            self._refresh_designs(props=False)

    def _load_design_props(self, form: bool = True) -> None:
        d = self._cur_design()
        self.d_props.setEnabled(d is not None)
        for b in (self.b_prep, self.b_dup, self.b_open, self.b_remove):
            b.setEnabled(d is not None)
        if d is None:
            self.d_info.setText("")
            self.d_dpi.setText("")
            self.d_link.setText("")
            self.b_accept.setVisible(False)
            self.b_relink.setVisible(False)
            return
        rec = DM.design_asset(self.doc, d)
        if form:
            was = self._loading
            self._loading = True
            try:
                self.d_name.setText(d["name"])
                self.d_w.setValue(d["size_mm"][0] if d["size_mm"] else 0)
                self.d_h.setValue(d["size_mm"][1] if d["size_mm"] else 0)
                self.d_qty.setValue(d["qty"])
                self.d_mirror.setChecked(d["mirror"])
                self.d_rot.setCurrentIndex(max(0, self.d_rot.findData(d["rotation"])))
                if self.d_notes.toPlainText() != d["notes"]:
                    self.d_notes.setPlainText(d["notes"])
            finally:
                self._loading = was
        px = DM.pixel_size(rec["path"]) if rec["kind"] in ("image", "photo") else None
        self.d_info.setText(VK.short_path(rec["path"]) + "\n" + (f"{px[0]} × {px[1]} px" if px else
                                                  "Vector: el tamaño de impresión lo das tú."))
        self.d_info.setToolTip(rec["path"])
        dpi = DM.effective_dpi(self.doc, d)
        if dpi is None:
            self.d_dpi.setText("" if rec["kind"] not in ("image", "photo") else "Indica el tamaño de impresión.")
            self.d_dpi.setObjectName("")
            self.d_dpi_level = ""
        else:
            prof = self.cur_profile()
            lvl = "bad" if dpi < DPF.get(prof, "min_dpi") else ("low" if dpi < DPF.dpi(prof) * 0.98 else "")
            why = {"bad": " — insuficiente a este tamaño: se verán los píxeles.",
                   "low": " — justa: puede verse blanda de cerca."}.get(lvl, "")
            self.d_dpi.setText(f"Resolución efectiva: {dpi:.0f} ppp a {coma(d['size_mm'][0]):g} × {coma(d['size_mm'][1]):g} mm"
                               + why)
            self.d_dpi_level = lvl
            self.d_dpi.setObjectName("warn" if lvl else "")
        self.d_dpi.style().unpolish(self.d_dpi)
        self.d_dpi.style().polish(self.d_dpi)
        st = DM.links(self.doc)[d["id"]]
        self.d_link.setText(LINK_TEXT[st])
        self.b_accept.setVisible(st == "modified")
        self.b_relink.setVisible(st != "ok")
