"""REAL ESTATE STUDIO: la ventana del espacio (Qt). Lógica en realestate/model, store y process.

Secciones de esta versión (las que existen de verdad; el resto de pasos del flujo se ven, pero no se pulsan):
- Panel: propiedades guardadas, pasos del flujo con su estado real y resumen.
- Propiedad: tipo, estado comercial, dirección, datos **verificados** con su fuente (nada se deduce de las fotos),
  características, cliente y agencia (nombre y notas: no es un CRM).
- Fotografías: archivos por referencia (o una sesión de Events enlazada), estancia, tipo de cambio con su aviso,
  de qué originales sale cada resultado; abrir en Studio o Edits.
- HDR: series de horquillado detectadas por los EXIF (o las elegidas), ajustes, vista previa y fusión a 16 bits.
- Perspectiva: automática (enderezar, verticales, también horizontales) o guiada con líneas, lente, aspecto,
  recorte sin bordes y aviso cuando las proporciones dejan de ser fiables.
"""
from __future__ import annotations

import copy
import os
import time

from PySide6.QtCore import QPointF, QSettings, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QInputDialog, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSlider, QToolButton, QVBoxLayout,
                               QWidget)

import celebration.thumbs as CT
import flow_history as FH
import icons as I
import perspective as PV
import realestate.model as RM
import realestate.process as RP
import realestate.qc as QC
import realestate.store as RS
import scene_light as SL
import stack as ST
import shell_inside_old as OLD
import theme as T
import ui as UI
import workspaces.photowall as PW
import workspaces.space_help as SHELP
from workspaces import view_kit as VK
from textos import claro, coma
import sistema

APP = "PhootFlow"
TITLE = "REAL ESTATE STUDIO"
THUMB = 420                         # px de las miniaturas de Fotografías y Selección
LINK_TEXT = {"ok": "", "modified": "El archivo ha cambiado desde que se añadió.",
             "missing": "No se encuentra el archivo (se movió o se borró)."}
STATE_MARK = {"done": "✓", "next": "", "todo": "", "unavailable": ""}
STEP_NAME = {"done": "stepDone", "next": "stepNext", "todo": "step", "unavailable": "step"}
STEP_PAGE = {"property": "property", "photos": "photos", "selection": "selection", "process": "hdr", "gallery": "handover",
             "marketing": "marketing", "delivery": "handover"}
PICK_MARK = {"yes": "✓ ", "no": "✕ ", "": ""}
SEL_FILTERS = (("Todas", "all"), ("Sin decidir", "todo"), ("Elegidas", "yes"), ("Descartadas", "no"),
               ("Con avisos", "issues"))





def _light_text(rep: dict) -> str:
    out = []
    w = rep.get("windows")
    if w:
        if not w.get("count"):
            out.append("Sin ventanas quemadas.")
        elif w.get("source") == "dark":
            out.append(f"{RM.count(w['count'], 'ventana', 'ventanas')} con la vista de la toma oscura"
                       + ("" if w.get("aligned") else " (sin alinear: revisa los bordes)") + ".")
        else:
            out.append(f"{RM.count(w['count'], 'ventana', 'ventanas')}, solo suavizadas.")
    p = rep.get("walls")
    if p and p.get("cast"):
        out.append(f"Tinte de la luz corregido (paredes medidas en el {p['measured'] * 100:.0f} % de la foto).")
    s = rep.get("sky")
    if s and s.get("sky"):
        out.append(f"Cielo sustituido ({s['sky'] * 100:.0f} % de la foto).")
    return " ".join(out)


def _qimage(rgb8) -> QImage:
    h, w = rgb8.shape[:2]
    return QImage(rgb8.data, w, h, 3 * w, QImage.Format_RGB888).copy()


class _Job(QThread):
    """Un proceso largo fuera del hilo de la ventana. `done(resultado)` o `failed(mensaje)`."""
    done = Signal(object)
    failed = Signal(str)
    step = Signal(int, int)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(lambda i, n: self.step.emit(i, n)))
        except (ValueError, OSError) as e:  # ya vienen escritos para leerse
            self.failed.emit(str(e))
        except Exception as e:  # el mensaje llega a la ventana, que lo enseña
            self.failed.emit(f"No se ha podido terminar ({claro(e)}). No se ha cambiado nada.")


class _Controls(QWidget):
    """Lo que una página lleva a la derecha, en el panel del espacio (la tarjeta la pone el panel)."""

    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)

    add = VK.Card.add

    def form(self, over: bool = True) -> QFormLayout:
        """`over`: el nombre, encima de su campo. Con unos encima y otros al lado, Qt mide mal el alto en un panel lleno y las filas se montan."""
        f = QFormLayout()
        f.setRowWrapPolicy(QFormLayout.WrapAllRows if over else QFormLayout.WrapLongRows)
        return self.add(f)


class ImagePane(QWidget):
    """Imagen ajustada al espacio. En modo guías se dibujan líneas (arrastrar) en coordenadas 0..1 de la imagen;
    clic derecho borra la última."""
    guidesChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.img: QImage | None = None
        self.empty = "Sin vista previa"
        self.guides: list[dict] = []
        self.guide_mode = False
        self._drag: QPointF | None = None
        self._cur: QPointF | None = None
        self.setMinimumSize(320, 240)

    def set_image(self, img: QImage | None) -> None:
        self.img = img
        self.empty = "Sin vista previa"
        self.update()

    def wait_text(self, text: str) -> None:
        """Lo que se lee mientras no hay imagen (con una puesta no se ve)."""
        self.empty = text
        self.update()

    def _rect(self):
        if self.img is None or self.img.isNull():
            return None
        w, h = self.width(), self.height()
        s = min(w / self.img.width(), h / self.img.height())
        dw, dh = self.img.width() * s, self.img.height() * s
        return (w - dw) / 2, (h - dh) / 2, dw, dh

    def _norm(self, p: QPointF):
        r = self._rect()
        if r is None:
            return None
        x, y, w, h = r
        return min(1.0, max(0.0, (p.x() - x) / w)), min(1.0, max(0.0, (p.y() - y) / h))

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))
        r = self._rect()
        if r is None:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, self.empty)
            return
        x, y, w, h = r
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(int(x), int(y), self.img.scaled(int(w), int(h), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        if self.guide_mode:
            p.setRenderHint(QPainter.Antialiasing)
            for g in self.guides:
                col = QColor(OLD.tone(self)) if g["axis"] == "v" else QColor(T.WARN)
                p.setPen(QPen(col, 2))
                a, b = g["p"][:2], g["p"][2:]
                p.drawLine(QPointF(x + a[0] * w, y + a[1] * h), QPointF(x + b[0] * w, y + b[1] * h))
            if self._drag is not None and self._cur is not None:
                p.setPen(QPen(QColor(T.TEXT_STRONG), 1, Qt.DashLine))
                p.drawLine(self._drag, self._cur)

    def mousePressEvent(self, e):
        if not self.guide_mode:
            return
        if e.button() == Qt.RightButton and self.guides:
            self.guides.pop()
            self.guidesChanged.emit()
            self.update()
        elif e.button() == Qt.LeftButton:
            self._drag = self._cur = e.position()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self._cur = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag is None:
            return
        a, b = self._norm(self._drag), self._norm(e.position())
        self._drag = self._cur = None
        if a and b and self.img is not None:
            dx = (b[0] - a[0]) * self.img.width()
            dy = (b[1] - a[1]) * self.img.height()
            if dx * dx + dy * dy > 400:
                axis = "v" if abs(dy) > abs(dx) else "h"
                self.guides.append({"axis": axis, "p": [a[0], a[1], b[0], b[1]]})
                self.guidesChanged.emit()
        self.update()


class _Slider(QWidget):
    """Regulador con su valor; `changed` al soltar o al teclear (no en cada píxel del arrastre)."""
    changed = Signal()

    def __init__(self, lo: float, hi: float, step: float, value: float, suffix: str = ""):
        super().__init__()
        self.step = step
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(int(round(lo / step)), int(round(hi / step)))
        self.box = QDoubleSpinBox(decimals=1 if step < 1 else 0, minimum=lo, maximum=hi, singleStep=step,
                                  suffix=suffix)
        self.box.setFixedWidth(72)
        h.addWidget(self.s, 1)
        h.addWidget(self.box)
        self.setMinimumHeight(38)                    # el alto del campo con el marco: en una fila estrecha se cortaba la cifra
        self.set(value)
        self.s.valueChanged.connect(lambda v: self.box.blockSignals(True) or self.box.setValue(v * step) or
                                    self.box.blockSignals(False))
        self.s.sliderReleased.connect(self.changed.emit)
        self.box.editingFinished.connect(lambda: self._from_box())

    def _from_box(self):
        self.s.blockSignals(True)
        self.s.setValue(int(round(self.box.value() / self.step)))
        self.s.blockSignals(False)
        self.changed.emit()

    def value(self) -> float:
        return float(self.box.value())

    def set(self, v: float) -> None:
        for w, val in ((self.s, int(round(v / self.step))), (self.box, v)):
            w.blockSignals(True)
            w.setValue(val)
            w.blockSignals(False)


class RealEstateView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.open_in = getattr(host, "open_from_flow", None)
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self.jobs: list[_Job] = []
        self._loading = False
        self._thumbs: dict[str, QPixmap] = {}
        self._persp_lin = None          # vista previa lineal de la foto de Perspectiva
        self._persp_src = ""
        self._focal_cache: dict[str, float] = {}
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.persp_timer = QTimer(self, singleShot=True, interval=60, timeout=self._persp_render)
        self._light_lin = None          # vista previa lineal de la foto de Luz
        self._light_src = ""
        self._light_gen = 0
        self._hdr_gen = 0
        self.light_timer = QTimer(self, singleShot=True, interval=150, timeout=self._light_render)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("real-estate")
        self.sides: dict[str, _Controls] = {}
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.frame.add_page("panel", "Panel", "info", self._panel_page())
        self.frame.add_page("property", "Propiedad", "artboard", self._property_page())
        self.frame.add_page("photos", "Fotografías", "image", self._photos_page())
        self.frame.add_page("selection", "Selección", "check", self._selection_page())
        self.frame.add_page("hdr", "HDR", "sun", self._hdr_page())
        self.frame.add_page("perspective", "Perspectiva", "crop", self._persp_page())
        self.frame.add_page("lighting", "Luz", "sun", self._light_page())
        from realestate import handover_view as HOV, marketing_view as MKV, plans_view as PLV
        self.extra = {"plans": PLV.PlansPage(self), "marketing": MKV.MarketingPage(self),      # lámina D-339
                      "handover": HOV.HandoverPage(self)}
        self.frame.add_page("plans", "Planos", "grid", self.extra["plans"].page)
        self.frame.add_page("marketing", "Ficha y folleto", "layers", self.extra["marketing"].page)
        self.frame.add_page("handover", "Entrega", "send", self.extra["handover"].page)
        self.frame.add_planned()
        self._space_panel()
        for k in ("marketing", "handover"):
            self.frame.sides_for(k, strip=False, props=False)      # la hoja ocupa la página (la lámina)
        self.frame.pageChanged.connect(self._go)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ avisos (las pruebas los sustituyen)
    def _info(self, text: str) -> None:
        QMessageBox.information(self, TITLE, text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: propiedades, nombre editable, estado de guardado, deshacer y rehacer."""
        fr = self.frame
        b = UI.icon_button("folder", "Propiedades: nueva, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nueva propiedad", self.new_property)
        m.addAction(I.icon("open", 16), "Abrir un archivo de propiedad…", self.open_file)
        m.addAction("Duplicar esta propiedad", self.duplicate_property)
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Eliminar esta propiedad (a la papelera)", self.delete_property)
        m.addAction("Recuperar una propiedad eliminada…", self.restore_deleted)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(260)
        self.name.setToolTip("Nombre de la propiedad")
        self.name.setPlaceholderText("Sin propiedad abierta")
        self.name.editingFinished.connect(self._rename)
        fr.header_left(self.name)
        self.saved_lbl = VK.note("", "faint")
        self.saved_lbl.setWordWrap(False)
        fr.header_left(self.saved_lbl)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Y)")
        self.b_redo.clicked.connect(self.redo)
        fr.header_right(self.b_undo)
        fr.header_right(self.b_redo)
        self.b_help = SHELP.install(fr)              # «?» y F1: la ficha del espacio

    def _panel_page(self) -> QWidget:
        page = VK.Page("Real Estate Studio", "La propiedad abierta: en qué paso está, sus datos y sus archivos.")
        self.p_page = page
        page.primary("  Nueva propiedad", "plus").clicked.connect(self.new_property)
        state, props = VK.Card("El inmueble"), VK.Card("Tus propiedades")
        self.p_state = state
        self.p_steps = page.add(QWidget())
        self.steps_row = UI.FlowLayout(self.p_steps)              # ocho pasos: en dos filas si no caben
        self.p_summary = VK.note("", "muted")
        state.add(self.p_summary)
        b_sheet = VK.button("Ver su ficha", "ghost", "info", "Los datos del inmueble y del cliente")
        b_sheet.clicked.connect(lambda: self.show_section("property"))
        state.lay.addWidget(b_sheet, 0, Qt.AlignLeft)
        self.p_empty = VK.Card()
        blank = self.p_empty.add(VK.Blank("real-estate", "", "", "", lambda: self.add_files() if self.doc else self.new_property()), 1)
        self.p_blank_t, self.p_blank, self.b_blank = blank.title, blank.text, blank.button
        self.big = PW.BigThumbs(self, lambda p, side: QImage.fromData(RP.thumb_jpeg(p, side)))
        self.p_wall = PW.PhotoWall(self.big, VK.space_color(VK._ws("real-estate")), name="Las fotos de la casa")
        self.p_wall.grid.opened.connect(self._from_panel)
        self.prop_list = QListWidget()
        self.prop_list.setObjectName("list")
        self.prop_list.setMinimumHeight(130)
        self.prop_list.setWordWrap(True)
        self.prop_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.prop_list.itemDoubleClicked.connect(lambda it: self.open_property(it.data(Qt.UserRole)))
        props.add(self.prop_list, 1)
        b_open = VK.button("Abrir", "ghost", "open")
        b_open.clicked.connect(lambda: self.prop_list.currentItem() and
                               self.open_property(self.prop_list.currentItem().data(Qt.UserRole)))
        VK.needs(self.prop_list, b_open)
        props.add(b_open)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.p_wall, 1)
        lv.addWidget(self.p_empty, 1)
        PW.beside(page, (left, 5), (PW.column((state, 0), (props, 1)), 2))
        return page

    def _from_panel(self, iid: str) -> None:
        """Una foto del Panel, elegida en «Fotografías»."""
        self.ph_filter.setCurrentIndex(0)
        self.show_section("photos")
        for r in range(self.ph_list.count()):
            if self.ph_list.item(r).data(Qt.UserRole) == iid:
                self.ph_list.setCurrentRow(r)
                self.ph_list.scrollToItem(self.ph_list.item(r))

    def _show_house(self) -> None:
        """La casa, en grande: las elegidas (y lo corregido); sin ninguna elegida, todas menos las descartadas."""
        has = self.doc is not None
        photos = [x for x in RM.items(self.doc, "photo") if x["pick"] != "no"] if has else []
        photos = [x for x in photos if x["pick"] == "yes"] or photos
        self.p_wall.set_tiles([CT.Tile(x["id"], RM.item_path(self.doc, x), "plain", x["name"], RM.ROOMS[x["room"]] if x["room"] else "", tip="Verla en Fotografías",
                                       actions=False) for x in photos])
        self.p_wall.setVisible(bool(photos))
        self.p_empty.setVisible(not photos)
        self.p_blank_t.setText("¿Qué fotos tienes de la casa?" if has else "Tu primera propiedad")
        self.p_blank.setText("Añade las fotos: se enlazan donde están, sin moverlas ni copiarlas." if has else
                             "Una propiedad reúne sus datos verificados, sus fotos (sin moverlas ni copiarlas) y todo lo que se hace con ellas.")
        self.b_blank.setText("  Añadir fotos…" if has else "  Nueva propiedad")

    def _property_page(self) -> QWidget:
        page = VK.Page("Propiedad", "Ficha del inmueble. Solo datos que da el cliente o un documento: lo que falta "
                                    "se deja en blanco y nada se deduce de las fotos.")
        main, side = page.row("Inmueble", "Características y cliente")
        f1 = QFormLayout()
        main.add(f1)
        self.f_type = QComboBox()
        for k, n in RM.TYPES.items():
            self.f_type.addItem(n, k)
        self.f_type.activated.connect(lambda _: self._set_field("type", self.f_type.currentData()))
        self.f_status = QComboBox()
        for k, n in RM.STATUSES.items():
            self.f_status.addItem(n, k)
        self.f_status.activated.connect(lambda _: self._set_field("status", self.f_status.currentData()))
        self.f_address = QLineEdit()
        self.f_address.editingFinished.connect(lambda: self._set_field("address", self.f_address.text().strip()))
        f1.addRow("Tipo", self.f_type)
        f1.addRow("Estado", self.f_status)
        f1.addRow("Dirección", self.f_address)
        main.lay.addStretch(1)
        facts = page.card("Datos verificados")
        facts.add(VK.note("De la nota simple, el catastro, un plano o el cliente. Vacío = no se sabe; nunca se "
                          "inventa en fichas ni descripciones.", "muted"))
        ff = QFormLayout()
        facts.add(ff)
        self.f_facts: dict[str, QLineEdit] = {}
        for k, (label, unit, _) in RM.FACTS.items():
            e = QLineEdit()
            e.setPlaceholderText("—")
            e.editingFinished.connect(lambda k=k: self._set_fact(k))
            self.f_facts[k] = e
            ff.addRow(label + (f" ({unit})" if unit else ""), e)
        self.f_source = QLineEdit()
        self.f_source.setPlaceholderText("De dónde salen: ficha de la agencia, nota simple…")
        self.f_source.editingFinished.connect(lambda: self._set_field("facts_source", self.f_source.text().strip()))
        ff.addRow("Fuente de los datos", self.f_source)
        f2 = QFormLayout()
        side.add(f2)
        self.f_features = QPlainTextEdit()
        self.f_features.setPlaceholderText("Una por línea: ascensor, terraza de 12 m², calefacción central…")
        self.f_features.setMaximumHeight(130)
        self.f_features.textChanged.connect(self._set_features)
        f2.addRow("Características", self.f_features)
        self.f_client = QLineEdit()
        self.f_client.setPlaceholderText("Propietario o promotor (un nombre basta)")
        self.f_client.editingFinished.connect(lambda: self._set_client("name", self.f_client.text().strip()))
        self.f_agency = QLineEdit()
        self.f_agency.editingFinished.connect(lambda: self._set_client("agency", self.f_agency.text().strip()))
        self.f_cnotes = QPlainTextEdit()
        self.f_cnotes.setMaximumHeight(80)
        self.f_cnotes.textChanged.connect(lambda: self._set_client("notes", self.f_cnotes.toPlainText()))
        f2.addRow("Cliente", self.f_client)
        f2.addRow("Inmobiliaria", self.f_agency)
        f2.addRow("Notas", self.f_cnotes)
        hist = page.card("Historial")
        self.f_history = QListWidget()
        self.f_history.setObjectName("list")
        self.f_history.setMinimumHeight(140)
        hist.add(self.f_history)
        return page

    def _photos_page(self) -> QWidget:
        page = VK.Page("Fotografías", "Se enlazan donde están: los originales nunca se tocan. Lo que se genera "
                                      "(HDR, perspectiva) se añade aparte, como resultado.")
        page.ghost("  Enlazar sesión de Events…", "events",
                   "Enlaza la carpeta de una sesión y añade sus fotos").clicked.connect(self.link_session)
        page.primary("  Añadir archivos…", "plus", "Fotos, vídeos, planos o documentos: se enlazan, no se copian "
                     "ni se mueven").clicked.connect(self.add_files)
        grid, side = page.card("", 1), self._controls("photos")
        page.fill()
        self.ph_filter = QComboBox()
        self.ph_filter.addItem("Todas las estancias", None)
        for k, n in RM.ROOMS.items():
            self.ph_filter.addItem(n, k)
        self.ph_filter.activated.connect(lambda _: self._refresh_photos())
        top = QHBoxLayout()
        top.addWidget(self.ph_filter)
        top.addStretch(1)
        grid.add(top)
        self.ph_list = QListWidget()
        self.ph_list.setViewMode(QListWidget.IconMode)
        PW.fit_icons(self.ph_list, high=THUMB)
        self.ph_list.setResizeMode(QListWidget.Adjust)
        self.ph_list.setMovement(QListWidget.Static)
        self.ph_list.setMinimumHeight(260)
        self.ph_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.ph_list.itemSelectionChanged.connect(self._load_item_props)
        self.ph_list.itemDoubleClicked.connect(lambda _: self.open_item("studio"))
        grid.add(self.ph_list, 1)
        self.ph_empty = grid.add(VK.note("Aún no hay archivos en esta propiedad.", "empty"))
        f = side.form(False)
        self.i_name = QLineEdit()
        self.i_name.editingFinished.connect(lambda: self._set_item(name=self.i_name.text().strip()))
        self.i_room = QComboBox()
        for k, n in RM.ROOMS.items():
            self.i_room.addItem(n, k)
        self.i_room.activated.connect(lambda _: self._set_item(room=self.i_room.currentData(), room_auto=False))
        self.i_edit = VK.note("", "muted")
        self.i_disc = VK.note("", "warn")
        self.i_origin = VK.note("", "muted")
        self.i_link = VK.note("", "warn")
        self.i_notes = QPlainTextEdit()
        self.i_notes.setMaximumHeight(90)
        self.i_notes.textChanged.connect(lambda: self._set_item(notes=self.i_notes.toPlainText(), key="notes"))
        f.addRow("Nombre", self.i_name)
        f.addRow("Estancia", self.i_room)
        f.addRow("Cambio", self.i_edit)
        f.addRow(self.i_disc)
        f.addRow("Origen", self.i_origin)
        f.addRow(self.i_link)
        f.addRow("Notas", self.i_notes)
        btns = UI.FlowLayout()
        acts = []
        for txt, fn in (("Abrir en Studio", lambda: self.open_item("studio")),
                        ("Abrir en Edits", lambda: self.open_item("edits")),
                        ("HDR con las elegidas", self._hdr_from_selection),
                        ("Corregir perspectiva", self._persp_from_selection),
                        ("Volver a enlazar…", self.relink_item),
                        ("Quitar de la propiedad", self.remove_items)):
            b = VK.button(txt)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            btns.addWidget(b)
            acts.append(b)
        chosen = self.ph_list.selectedItems
        VK.needs(self.ph_list, *acts[:2], *acts[3:], when=lambda: bool(chosen()), tip="Elige antes una foto o archivo")
        VK.needs(self.ph_list, acts[2], when=lambda: len(chosen()) > 1,
                 tip="Elige dos o más fotos de la misma escena con distinta exposición (Ctrl+clic)")
        side.add(btns)
        return page

    def _selection_page(self) -> QWidget:
        page = VK.Page("Selección", "Qué fotos van a la entrega. Descartar solo la aparta de la entrega: el archivo no "
                                    "se mueve ni se borra. Los avisos dicen qué revisar; la decisión es tuya.")
        self.b_rooms = page.ghost("  Proponer estancias", "wand",
                                  "La IA local propone la estancia de las fotos sin clasificar (revisable)")
        self.b_rooms.clicked.connect(self.propose_rooms)
        page.ghost("  Aplicar la propuesta", "check", "Elige las mejores y descarta gemelas peores y fotos "
                   "blandas, solo entre las que están sin decidir").clicked.connect(self.apply_suggestion)
        self.b_qc = page.primary("  Analizar fotos", "scan", "Nitidez, nivel, verticales, exposición, resolución "
                                 "y gemelas de las fotos originales")
        self.b_qc.clicked.connect(self.run_qc)
        grid, side = page.card("", 1), self._controls("selection")
        page.fill()
        top = QHBoxLayout()
        self.sel_filter = QComboBox()
        for name, key in SEL_FILTERS:
            self.sel_filter.addItem(name, key)
        self.sel_filter.activated.connect(lambda _: self._refresh_selection())
        top.addWidget(self.sel_filter)
        top.addStretch(1)
        picks = []
        for txt, icon, pick, tip in (("Elegir", "check", "yes", "Va a la entrega (P)"),
                                     ("Descartar", "x", "no", "No va a la entrega (X)"),
                                     ("Sin decidir", "minus", "", "Quitar la decisión (U)")):
            b = VK.button(txt, "ghost", icon, tip)
            b.clicked.connect(lambda _=False, v=pick: self.set_pick(v))
            top.addWidget(b)
            picks.append(b)
        grid.add(top)
        self.sel_list = QListWidget()
        self.sel_list.setViewMode(QListWidget.IconMode)
        PW.fit_icons(self.sel_list, foot=54, high=THUMB)
        self.sel_list.setResizeMode(QListWidget.Adjust)
        self.sel_list.setMovement(QListWidget.Static)
        self.sel_list.setMinimumHeight(240)
        self.sel_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.sel_list.itemSelectionChanged.connect(self._sel_details)
        VK.needs(self.sel_list, *picks, when=lambda: bool(self.sel_list.selectedItems()),
                 tip="Elige antes una o más fotos")
        grid.add(self.sel_list, 1)
        for key, pick in (("P", "yes"), ("X", "no"), ("U", "")):
            QShortcut(QKeySequence(key), self.sel_list, lambda v=pick: self.set_pick(v),
                      context=Qt.WidgetShortcut)
        self.sel_info = grid.add(VK.note("", "muted"))
        self.sel_warn = grid.add(VK.note("", "warn"))
        self.b_fix = VK.button("Arreglar", "ghost", "wand")
        self.b_fix.clicked.connect(self._fix_current)
        self.b_fix.hide()
        grid.add(self.b_fix)
        self.sel_empty = grid.add(VK.note("Añade fotos en Fotografías y pulsa «Analizar fotos».", "empty"))
        self.cov_list = QListWidget()
        self.cov_list.setObjectName("list")
        self.cov_list.setMinimumHeight(240)
        self.cov_list.setWordWrap(True)
        self.cov_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side.add(self.cov_list)
        self.cov_note = side.add(VK.note("", "muted"))
        return page

    def _hdr_page(self) -> QWidget:
        page = VK.Page("HDR de horquillados", "Tomas seguidas con distinta exposición (por los EXIF): se alinean, se "
                                              "fusionan sin fantasmas y salen en un TIFF de 16 bits nuevo.")
        page.ghost("  Buscar series", "search").clicked.connect(self.find_series)
        self.b_hdr = page.primary("  Crear HDR a tamaño completo", "sun")
        self.b_hdr.clicked.connect(self.run_hdr)
        ctl, view = self._controls("hdr"), page.card("", 1)
        page.fill()
        self.hdr_list = QListWidget()
        self.hdr_list.setObjectName("list")
        self.hdr_list.setFixedHeight(120)
        self.hdr_list.currentRowChanged.connect(lambda _: self.hdr_preview())
        VK.needs(self.hdr_list, self.b_hdr, tip="Elige antes una serie de la lista")
        ctl.add(self.hdr_list)
        f = ctl.form()
        self.h_method = QComboBox()
        for k, n in ST.METHODS.items():
            self.h_method.addItem(n, k)
        self.h_method.activated.connect(lambda _: self.hdr_preview())
        f.addRow("Método", self.h_method)
        self.h_sl: dict[str, _Slider] = {}
        for k, label, lo, hi, step in (("highlights", "Recuperar luces", 0, 100, 1),
                                       ("shadows", "Abrir sombras", 0, 100, 1),
                                       ("contrast", "Contraste", -100, 100, 1),
                                       ("detail", "Detalle local", 0, 100, 1),
                                       ("saturation", "Saturación", -100, 100, 1),
                                       ("exposure", "Exposición", -3, 3, 0.1)):
            s = _Slider(lo, hi, step, ST.HDR_DEFAULTS[k])
            s.changed.connect(self.hdr_preview)
            self.h_sl[k] = s
            f.addRow(label, s)
        self.h_deghost = QCheckBox("Antifantasmas")
        self.h_deghost.setToolTip("Si algo se movió entre las tomas (una cortina, una persona), que no salga doble")
        self.h_deghost.setChecked(True)
        self.h_align = QCheckBox("Alinear las tomas")
        self.h_align.setToolTip("Si las hiciste con la cámara en la mano o el trípode se movió")
        self.h_align.setChecked(True)
        for c in (self.h_deghost, self.h_align):
            c.toggled.connect(lambda _: self.hdr_preview())
            f.addRow(c)
        self.h_report = ctl.add(VK.note("", "muted"))
        self.hdr_view = ImagePane()
        view.add(self.hdr_view, 1)
        return page

    def _persp_page(self) -> QWidget:
        page = VK.Page("Perspectiva y lente", "Verticales rectas, horizontales y lente. Automática o guiada con "
                                              "líneas; avisa si las proporciones dejan de ser fiables.")
        self.b_persp = page.primary("  Guardar la corrección", "save",
                                    "TIFF de 16 bits nuevo a resolución completa; la foto de partida no se toca")
        self.b_persp.clicked.connect(self.run_perspective)
        ctl, view = self._controls("perspective"), page.card("", 1)
        page.fill()
        self.pp_photo = QComboBox()
        self.pp_photo.activated.connect(lambda _: self._persp_load())
        ctl.add(self.pp_photo)
        row = UI.FlowLayout()                                     # los tres nombres no caben en una fila a 1366 px
        self.pp_acts = [self.b_persp]
        for mode, name in PV.MODES.items():
            b = VK.button(name, "ghost", "auto")
            b.clicked.connect(lambda _=False, m=mode: self.persp_auto(m))
            row.addWidget(b)
            self.pp_acts.append(b)
        ctl.add(row)
        self.pp_guides = QCheckBox("Guiada, con líneas")
        self.pp_guides.setToolTip("Dibuja sobre la foto las líneas que deben quedar rectas")
        self.pp_guides.toggled.connect(self._toggle_guides)
        ctl.add(self.pp_guides)
        b_g = VK.button("Corregir con las guías", "ghost", "check")
        b_g.clicked.connect(lambda: self.persp_auto("guided"))
        ctl.add(b_g)
        self.pp_acts.append(b_g)
        f = ctl.form()
        self.p_sl: dict[str, _Slider] = {}
        for k, label, lo, hi, step, suf in (("vertical", "Verticales", -40, 40, 0.1, "°"),
                                            ("horizontal", "Horizontales", -40, 40, 0.1, "°"),
                                            ("rotate", "Girar", -45, 45, 0.1, "°"),
                                            ("distortion", "Distorsión de lente", -30, 30, 0.5, ""),
                                            ("aspect", "Aspecto", -100, 100, 1, ""),
                                            ("scale", "Escala", 50, 200, 1, " %")):
            s = _Slider(lo, hi, step, PV.DEFAULTS[k], suf)
            s.changed.connect(self.persp_timer.start)
            s.s.valueChanged.connect(lambda _: self.persp_timer.start())
            self.p_sl[k] = s
            f.addRow(label, s)
        self.pp_crop = QComboBox()
        for k, n in PV.CROPS.items():
            self.pp_crop.addItem(n, k)
        self.pp_crop.activated.connect(lambda _: self.persp_timer.start())
        f.addRow("Recorte", self.pp_crop)
        self.pp_before = QCheckBox("Ver la original")
        self.pp_before.toggled.connect(lambda _: self._persp_render())
        ctl.add(self.pp_before)
        b_reset = VK.button("Restablecer", "ghost", "refresh")
        b_reset.clicked.connect(self._persp_reset)
        self.pp_acts.append(b_reset)
        ctl.add(b_reset)
        self.pp_why = ctl.add(VK.note("", "muted"))
        self.pp_warn = ctl.add(VK.note("", "warn"))
        self.pp_view = ImagePane()
        self.pp_view.guidesChanged.connect(lambda: self.pp_why.setText(
            f"{RM.count(sum(g['axis'] == 'v' for g in self.pp_view.guides), 'vertical', 'verticales')} y "
            f"{RM.count(sum(g['axis'] == 'h' for g in self.pp_view.guides), 'horizontal', 'horizontales')}. Clic derecho quita la última."))
        view.add(self.pp_view, 1)
        return page

    def _light_page(self) -> QWidget:
        page = VK.Page("Ventanas, color y cielo", "La vista por las ventanas quemadas (de una toma más oscura de "
                                                  "la serie), las paredes sin el tinte de las bombillas y, si "
                                                  "hace falta, otro cielo. El cielo nuevo es una composición: se "
                                                  "marca y lleva su aviso.")
        self.b_light = page.primary("  Guardar el resultado", "save",
                                    "TIFF de 16 bits nuevo a resolución completa; la foto de partida no se toca")
        self.b_light.clicked.connect(self.run_lighting)
        ctl, view = self._controls("lighting"), page.card("", 1)
        page.fill()
        self.lt_photo = QComboBox()
        self.lt_acts = [self.b_light]
        self.lt_photo.activated.connect(lambda _: self._light_load())
        ctl.add(self.lt_photo)
        f = ctl.form()
        self.lt_windows = QCheckBox("Recuperar las ventanas")
        self.lt_windows.setChecked(True)
        self.lt_windows.toggled.connect(lambda _: self.light_timer.start())
        f.addRow(self.lt_windows)
        self.lt_dark = QComboBox()
        self.lt_dark.setToolTip("La toma de la misma serie de la que se trae la vista por la ventana")
        self.lt_dark.activated.connect(lambda _: self.light_timer.start())
        f.addRow(QLabel("Vista por la ventana, de"))
        f.addRow(self.lt_dark)
        self.lt_sl: dict[str, _Slider] = {}
        for k, label in (("win_level", "Claridad de la ventana"), ("walls", "Paredes neutras")):
            sl = _Slider(0, 100, 1, SL.LIGHT_DEFAULTS[k], " %")
            sl.changed.connect(self.light_timer.start)
            sl.s.valueChanged.connect(lambda _: self.light_timer.start())
            self.lt_sl[k] = sl
            f.addRow(label, sl)
        self.lt_sky = QComboBox()
        self.lt_sky.addItem("Sin cambiar", "")
        for k, (name, _a, _b) in SL.SKIES.items():
            self.lt_sky.addItem(name, k)
        self.lt_sky.addItem("Imagen…", "image")
        self.lt_sky.activated.connect(self._light_sky_chosen)
        f.addRow("Cielo", self.lt_sky)
        sl = _Slider(0, 100, 1, SL.LIGHT_DEFAULTS["sky_amount"], " %")
        sl.changed.connect(self.light_timer.start)
        sl.s.valueChanged.connect(lambda _: self.light_timer.start())
        self.lt_sl["sky_amount"] = sl
        f.addRow("Cantidad de cielo", sl)
        self._sky_path = ""
        self.lt_before = QCheckBox("Ver la original")
        self.lt_before.toggled.connect(lambda _: self._light_render())
        ctl.add(self.lt_before)
        b_reset = VK.button("Restablecer", "ghost", "refresh")
        b_reset.clicked.connect(self._light_reset)
        self.lt_acts.append(b_reset)
        ctl.add(b_reset)
        self.lt_why = ctl.add(VK.note("", "muted"))
        self.lt_warn = ctl.add(VK.note("", "warn"))
        self.lt_view = ImagePane()
        view.add(self.lt_view, 1)
        return page

    # ------------------------------------------------------------------ panel del espacio (a la derecha)
    def _controls(self, page: str) -> _Controls:
        self.sides[page] = _Controls()
        return self.sides[page]

    def _space_panel(self) -> None:
        """Barra izquierda, la foto en el centro y a la derecha el panel del espacio (docs/estilo_comun.md §6)."""
        pr = self.props = self.frame.props("Panel del espacio", width=310)
        self.side_timer = QTimer(self, singleShot=True, interval=0, timeout=self._refresh_side)
        for key, title in (("photos", "Elegido"), ("selection", "Tomas del inmueble"), ("hdr", "Serie y ajustes"),
                           ("perspective", "Foto y ajustes"), ("lighting", "Foto y ajustes"), ("plans", "Plano")):
            pr.page_card(key, self.sides[key], title)
        for key, title in (("room", "Estancia"), ("verticals", "Verticales"), ("windows", "Ventanas")):
            pr.fact(key, title)
        self.rooms_card = pr.card("Estancias")
        self.rooms = QListWidget()
        self.rooms.setObjectName("list")
        self.rooms.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rooms.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rooms.setToolTip("Ver solo las fotos de esa estancia, en Fotografías; otra vez, todas")
        self.rooms.itemClicked.connect(self._room_clicked)
        self.rooms_card.add(self.rooms)
        pr.table("Propiedad", [("type", "Inmueble"), ("photos", "Fotos"), ("picked", "Elegidas"),
                               ("made", "Resultados")])
        self.ph_list.itemSelectionChanged.connect(self.side_timer.start)
        self.sel_list.itemSelectionChanged.connect(self.side_timer.start)

    def _photo_here(self) -> dict | None:
        """La foto con la que se está trabajando en la página que se ve."""
        key = self.frame.current()
        if self.doc is None:
            return None
        if key == "perspective":
            return RM.item(self.doc, self._persp_src)
        if key == "lighting":
            return RM.item(self.doc, self._light_src)
        ids = self._selected_ids() if key == "photos" else self._sel_ids() if key == "selection" else []
        return RM.item(self.doc, ids[0]) if len(ids) == 1 else None

    def _refresh_side(self) -> None:
        """Lo de la derecha: la foto elegida, las estancias y qué toca ahora. No cambia nada."""
        pr, d = self.props, self.doc
        photos = RM.items(d, "photo") if d is not None else []
        count: dict[str, int] = {}
        for x in photos:
            count[x["room"]] = count.get(x["room"], 0) + 1
        x = self._photo_here()
        x = x if x is not None and x["kind"] == "photo" else None
        pr.set_fact("room", "" if x is None else
                    f"{RM.ROOMS[x['room']]} · {count[x['room']]} foto{'s' if count[x['room']] != 1 else ''}")
        vert = win = ""
        warn = False
        if x is not None:
            op, p = x["process"].get("op"), x["process"].get("params") or {}
            q = x["qc"].get("vertical")
            if op == "perspective" and p.get("vertical"):
                vert = f"{abs(p['vertical']):.1f}° corregidos".replace(".", ",")
            elif q is not None and not x["derived_from"]:
                warn = abs(q) > QC.VERTICAL_WARN
                vert = f"Caen {abs(q):.1f}°".replace(".", ",") if warn else "Rectas"
            if op == "lighting" and p.get("windows"):
                dark = RM.item(d, p.get("dark") or "")
                win = f"Vista traída de {dark['name']}" if dark else "Suavizadas"
        pr.set_fact("verticals", vert, warn)
        pr.set_fact("windows", win)
        cur = self.ph_filter.currentData() if self.frame.current() == "photos" else None
        self.rooms.clear()
        for k, n in RM.ROOMS.items():
            if count.get(k):
                it = QListWidgetItem(f"{n}  ·  {count[k]}")
                it.setData(Qt.UserRole, k)
                self.rooms.addItem(it)
                it.setSelected(k == cur)
        self.rooms_card.setVisible(self.rooms.count() > 0)
        self.rooms.setFixedHeight(sum(self.rooms.sizeHintForRow(i) for i in range(self.rooms.count())) + 12)
        made = sum(bool(y["derived_from"]) for y in photos)
        pr.set_row("type", f"{RM.TYPES[d['type']]} · {RM.STATUSES[d['status']]}" if d is not None else "")
        pr.set_row("photos", str(len(photos) - made) if photos else "")
        pr.set_row("picked", str(sum(y["pick"] == "yes" for y in photos) or ""))
        pr.set_row("made", str(made or ""))
        self._next_step(photos)

    def _next_step(self, photos: list) -> None:
        d, here = self.doc, self.frame.current()
        if d is None:
            self.props.set_next("", None)
            return
        done = {s["key"]: s["state"] == "done" for s in RM.pipeline(d)}
        fixed = {i for x in photos for i in x["derived_from"]}
        crooked = [x["id"] for x in photos if x["pick"] != "no" and x["id"] not in fixed and not x["derived_from"] and
                   any(abs(x["qc"].get(k) or 0) > lim for k, lim in (("vertical", QC.VERTICAL_WARN),
                                                                     ("tilt", QC.TILT_WARN)))]
        steps = ((not done["property"] and not photos, "Rellenar la ficha", "property", None),
                 (not photos, "Añadir las fotos", "photos", None),
                 (photos and not any(x["qc"].get("sig") for x in photos), "Analizar las fotos", "selection", None),
                 (photos and not done["selection"], "Elegir las fotos", "selection", None),
                 (crooked, "Enderezar verticales", "perspective", crooked and crooked[0]),
                 (photos and not done["process"], "Revisar las ventanas", "lighting", None),
                 (not done["property"], "Rellenar la ficha", "property", None))
        text, key, iid = next(((t, k, i) for need, t, k, i in steps if need), ("", "", None))
        if not text or (key == here and (iid is None or iid == self._persp_src)):
            self.props.set_next("", None)
            return
        self.props.set_next(text, lambda: self._to_persp(iid) if iid else self.show_section(key))
        self.props.set_quiet(here != "property")        # las demás páginas ya tienen su acción principal arriba

    def _to_persp(self, iid: str) -> None:
        self.show_section("perspective")
        i = self.pp_photo.findData(iid)
        if i >= 0 and iid != self._persp_src:
            self.pp_photo.setCurrentIndex(i)
            self._persp_load()

    def _room_clicked(self, it) -> None:
        room = it.data(Qt.UserRole)
        if self.frame.current() == "photos" and self.ph_filter.currentData() == room:
            room = None
        self.ph_filter.setCurrentIndex(max(0, self.ph_filter.findData(room)))
        if self.frame.current() == "photos":
            self._refresh_photos()
        else:
            self.show_section("photos")

    # ------------------------------------------------------------------ navegación
    def _go(self, key: str) -> None:
        self.side_timer.start()
        if key == "panel":
            self.save_now()                                       # la lista cuenta lo guardado
            self._fill_properties()
        elif key == "photos":
            self._refresh_photos()
        elif key == "selection":
            self._refresh_selection()
        elif key == "hdr" and self.doc is not None and self.hdr_list.count() == 0:
            QTimer.singleShot(0, self.find_series)
        elif key == "perspective":
            self._fill_persp_photos()
        elif key == "lighting":
            self._fill_light_photos()
        elif key in getattr(self, "extra", {}):
            self.extra[key].refresh()

    def show_section(self, key: str) -> None:
        if key in self.frame.keys() and not self.frame.is_locked(key):
            self.frame.go(key)
        else:
            self.frame.go("panel")

    # ------------------------------------------------------------------ propiedades
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("realestate/last", "")
        if last in {p["id"] for p in RS.STORE.list_projects(self.cfg)}:
            self.open_property(last)
        else:
            self._fill_properties()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        self._thumbs.clear()
        self._persp_lin, self._persp_src = None, ""
        self._light_lin, self._light_src = None, ""
        self._light_gen += 1                                      # lo que siga calculándose es de la otra propiedad
        self._hdr_gen += 1
        self.hdr_list.clear()
        for pane, notes in ((self.hdr_view, (self.h_report,)), (self.pp_view, (self.pp_why, self.pp_warn)),
                            (self.lt_view, (self.lt_why, self.lt_warn))):
            pane.guides.clear()
            pane.set_image(None)
            for n in notes:
                n.setText("")
        if doc is not None:
            self.qs.setValue("realestate/last", doc["id"])
        self._refresh_all()

    def new_property(self) -> None:
        self.save_now()
        name, ok = QInputDialog.getText(self, "Nueva propiedad", "Nombre (o referencia) de la propiedad:",
                                        text="Propiedad sin título")
        if not ok:
            return
        types = list(RM.TYPES.values())
        t, ok = QInputDialog.getItem(self, "Nueva propiedad", "Tipo de inmueble:", types, 1, False)
        if not ok:
            return
        doc = RM.new_property(name.strip() or "Propiedad sin título", list(RM.TYPES)[types.index(t)])
        RS.STORE.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("property")

    def open_property(self, pid: str) -> None:
        if not pid:
            return
        self.save_now()
        try:
            doc = RS.STORE.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir la propiedad:\n{claro(e)}")
            return
        doc = RS.STORE.recover(self.cfg, pid, doc, lambda: self._ask(
            "Esta propiedad tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?"))
        self._set_doc(doc)

    def open_path(self, path: str) -> bool:
        """Abrir un .pfproperty (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc = RS.STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        self.open_property(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir propiedad", "", f"Propiedades (*{RM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_property(self) -> None:
        if self.doc:
            self.save_now()
            self._set_doc(RS.duplicate(self.cfg, self.doc))

    def delete_property(self) -> None:
        if not self.doc:
            return
        if not self._ask(f"¿Mover «{self.doc['name']}» a la papelera de {TITLE}? Se puede recuperar desde el menú "
                         "de propiedades. Las fotos enlazadas no se tocan."):
            return
        self.save_timer.stop()
        RS.STORE.save(self.cfg, self.doc, version=False)
        RS.STORE.delete(self.cfg, self.doc["id"])
        self.qs.remove("realestate/last")
        self._set_doc(None)
        self.show_section("panel")

    def restore_deleted(self) -> None:
        items = RS.STORE.deleted_projects(self.cfg)
        if not items:
            self._info(f"La papelera de {TITLE} está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar propiedad", "Propiedad eliminada:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            RS.STORE.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            self._info(claro(e))
            return
        self.open_property(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            try:
                RS.STORE.snapshot(self.cfg, self.doc, label.strip())
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
                return
            if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
                self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = RS.STORE.versions(self.cfg, self.doc["id"])
        if not vs:
            self._info("Esta propiedad todavía no tiene versiones guardadas.")
            return
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) +
                 (f"  ·  {x['label']}" if x["label"] else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        self.save_now()
        RS.STORE.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        doc = RS.STORE.restore_version(vs[names.index(choice)]["path"])
        doc["id"] = self.doc["id"]
        self.doc.clear()
        self.doc.update(doc)
        RM.log(self.doc, "Vuelta a una versión anterior")
        self._changed("Volver a una versión")
        self._refresh_all()

    # ------------------------------------------------------------------ cambios, deshacer, guardar
    def _changed(self, label: str, key: str | None = None) -> None:
        if self.doc is None or self.hist is None:
            return
        if self.hist.commit(self.doc, label, key):
            self.saved_lbl.setText("Cambios sin guardar…")
            self.save_timer.start()
            self.side_timer.start()
        self._refresh_actions()

    def undo(self) -> None:
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        self.doc.clear()
        self.doc.update(RM.normalize(doc))
        self.save_timer.start()
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        try:
            RS.STORE.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            RS.STORE.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        self.big.stop()
        self.save_now()
        for j in self.jobs:
            j.wait(5000)
        for pg in getattr(self, "extra", {}).values():
            getattr(pg, "wait", lambda: None)()

    # ------------------------------------------------------------------ ficha
    def _rename(self) -> None:
        if self.doc is not None and not self._loading:
            n = self.name.text().strip() or "Propiedad sin título"
            if n != self.doc["name"]:
                self.doc["name"] = n
                self._changed("Renombrar")
                self._refresh_panel()

    def _set_field(self, key: str, value) -> None:
        if self.doc is None or self._loading or self.doc.get(key) == value:
            return
        self.doc[key] = value
        if key == "status":
            RM.log(self.doc, f"Estado: {RM.STATUSES[value]}")
        self.doc.update(RM.normalize(self.doc))
        self._changed("Cambiar " + key, key)
        self._refresh_panel()

    def _set_fact(self, key: str) -> None:
        if self.doc is None or self._loading:
            return
        txt = self.f_facts[key].text().strip().replace(".", "").replace(",", ".") if key == "price" else \
            self.f_facts[key].text().strip().replace(",", ".")
        before = self.doc["facts"].get(key)
        try:
            RM.set_fact(self.doc, key, txt if txt else None)
        except KeyError:
            return
        if txt and key not in self.doc["facts"]:
            if before is not None:      # lo que no es un número no borra el dato que había
                self.doc["facts"][key] = before
            self.f_facts[key].setText("" if before is None else f"{coma(before):g}" if isinstance(before, float)
                                      else str(before))
            self._info(f"«{txt}» no es un número válido para {RM.FACTS[key][0].lower()}.")
            return
        if self.doc["facts"].get(key) != before:
            self._changed("Dato verificado", "fact:" + key)
            self._refresh_panel()

    def _set_features(self) -> None:
        if self.doc is None or self._loading:
            return
        self.doc["features"] = [x.strip()[:120] for x in self.f_features.toPlainText().splitlines() if x.strip()]
        self._changed("Características", "features")

    def _set_client(self, key: str, value: str) -> None:
        if self.doc is None or self._loading or self.doc["client"].get(key) == value:
            return
        self.doc["client"][key] = value
        self._changed("Cliente", "client:" + key)

    # ------------------------------------------------------------------ fotografías
    def add_files(self) -> None:
        if not self._need_doc():
            return
        exts = " ".join("*" + e for e in sorted(set(RS.RM.DOC_EXT) | set(RM.PLAN_EXT) | {
            ".jpg", ".jpeg", ".tif", ".tiff", ".png", ".webp", ".heic", ".arw", ".nef", ".cr2", ".cr3", ".dng",
            ".raf", ".orf", ".rw2", ".mp4", ".mov"}))
        paths, _ = QFileDialog.getOpenFileNames(self, "Añadir a la propiedad", "", f"Archivos ({exts});;Todos (*)")
        if not paths:
            return
        added, warns = RM.add_files(self.doc, paths)
        self._after_add(added, warns)

    def link_session(self) -> None:
        if not self._need_doc():
            return
        folder = QFileDialog.getExistingDirectory(self, "Carpeta de la sesión de Events")
        if not folder:
            return
        try:
            _, added = RP.link_session(self.doc, folder)
        except (OSError, ValueError) as e:
            self._info(claro(e))
            return
        if not added:
            self._changed("Enlazar sesión de Events")          # la carpeta queda enlazada aunque no traiga fotos nuevas
        self._after_add(added, [])

    def _after_add(self, added: list, warns: list) -> None:
        if added:
            self._changed(f"Añadir {RM.count(len(added), 'archivo', 'archivos')}")
        self._refresh_all()
        if warns:
            self._info("No se pudieron añadir:\n" + "\n".join(warns[:12]))

    def _need_doc(self) -> bool:
        if self.doc is None:
            self._info("Crea o abre antes una propiedad.")
            return False
        return True

    def _selected_ids(self) -> list[str]:
        return [it.data(Qt.UserRole) for it in self.ph_list.selectedItems()]

    def _cur_item(self) -> dict | None:
        ids = self._selected_ids()
        return RM.item(self.doc, ids[0]) if self.doc and ids else None

    def _set_item(self, key: str | None = None, **fields) -> None:
        x = self._cur_item()
        if x is None or self._loading:
            return
        if all(x.get(k) == v for k, v in fields.items()):
            return
        RM.set_item(self.doc, x["id"], **fields)
        self._changed("Cambiar foto", key and f"{x['id']}:{key}")
        if "room" in fields or "name" in fields:
            it = self.ph_list.currentItem()
            if it is not None:
                it.setText(self._item_caption(x))

    def open_item(self, env: str) -> None:
        x = self._cur_item()
        if x is None or self.open_in is None:
            return
        if not os.path.exists(RM.item_path(self.doc, x)):
            self._info(f"No se encuentra «{x['name']}» en su sitio. Si lo has movido, usa «Volver a enlazar…».")
            return
        if x["kind"] != "photo":
            sistema.open_path(RM.item_path(self.doc, x))
            return
        self.save_now()
        self.open_in(env, RM.item_path(self.doc, x))

    def relink_item(self) -> None:
        x = self._cur_item()
        if x is None:
            return
        p, _ = QFileDialog.getOpenFileName(self, "¿Dónde está ahora este archivo?")
        if p:
            self.relink_to(x["id"], p)

    def relink_to(self, iid: str, p: str) -> int:
        """Enlazar la ficha con `p`; si su carpeta se movió, también las demás que estén allí (y lo compartido)."""
        try:
            n, old, new = RM.relink_moved(self.doc, iid, p)
        except ValueError as e:
            self._info(claro(e))
            return 0
        if old:
            try:
                import workspaces.photo_delivery as FD
                FD.moved(self.cfg, old, new)            # lo compartido y las respuestas de la agencia la siguen
            except Exception:
                pass
        self._changed("Volver a enlazar")
        self._refresh_photos()
        if n:
            self._info(f"También estaban en «{os.path.basename(new) or new}» otros {n} archivos de esta propiedad: "
                       f"enlazados.")
        return n

    def remove_items(self) -> None:
        ids = self._selected_ids()
        if not ids or not self._ask(f"¿Quitar {RM.count(len(ids), 'archivo', 'archivos')} de la propiedad? Los archivos siguen en su "
                                    "sitio (tampoco se borran los resultados ya generados)."):
            return
        for i in ids:
            RM.remove_item(self.doc, i)
        self._changed("Quitar archivos")
        self._refresh_all()

    def _item_caption(self, x: dict) -> str:
        tag = {"photo": "", "composite": " · virtual", "generative": " · IA"}.get(x["edit"], "")
        if not os.path.exists(RM.item_path(self.doc, x)):
            tag += "⚠ no se encuentra" if not x["room"] and not x["derived_from"] else " · ⚠ no se encuentra"
        room = RM.ROOMS[x["room"]] if x["room"] else ""
        return f"{x['name']}\n{room}{' · ' if room and x['derived_from'] else ''}" \
               f"{'resultado' if x['derived_from'] else ''}{tag}"

    def _thumb(self, x: dict) -> QPixmap:
        key = x["asset"]
        if key not in self._thumbs:
            pm = QPixmap()
            data = RP.thumb_jpeg(RM.item_path(self.doc, x), THUMB) if x["kind"] == "photo" else b""
            if data:
                pm.loadFromData(data)
            self._thumbs[key] = pm
        return self._thumbs[key]

    def _refresh_photos(self) -> None:
        self.ph_list.clear()
        has = self.doc is not None and bool(self.doc["items"])
        self.ph_empty.setVisible(not has)
        if not has:
            return
        room = self.ph_filter.currentData()
        links = RM.links(self.doc)
        todo = []
        for x in self.doc["items"]:
            if room is not None and x["room"] != room:
                continue
            it = QListWidgetItem(I.icon({"photo": "image", "video": "zap", "plan": "artboard",
                                         "document": "text"}[x["kind"]], 48), self._item_caption(x))
            it.setData(Qt.UserRole, x["id"])
            if links[x["id"]] != "ok":
                it.setForeground(QColor(T.WARN))
            self.ph_list.addItem(it)
            if x["kind"] == "photo" and links[x["id"]] != "missing":
                todo.append((it, x))
        self._lazy_icons(todo)
        self._load_item_props()

    def _lazy_icons(self, todo: list) -> None:
        """Miniaturas poco a poco, sin congelar la ventana. `todo` = [(QListWidgetItem, ficha)]."""
        doc = self.doc

        def step(batch=todo):
            for _ in range(6):
                if not batch or self.doc is not doc:        # se ha abierto otra propiedad
                    return
                it, x = batch.pop(0)
                if x["asset"] not in self.doc["assets"]:        # se ha deshecho mientras se cargaban: hay otra lista
                    return
                try:
                    pm = self._thumb(x)
                    if not pm.isNull():
                        it.setIcon(pm)
                except RuntimeError:        # la lista se rehízo mientras tanto: esa tanda ya no vale
                    return
            if batch:
                QTimer.singleShot(0, step)
        QTimer.singleShot(0, step)

    def _load_item_props(self) -> None:
        x = self._cur_item()
        self._loading = True
        try:
            for w in (self.i_name, self.i_room, self.i_notes):
                w.setEnabled(x is not None)
            if x is None:
                self.i_name.setText("")
                for lab in (self.i_edit, self.i_disc, self.i_origin, self.i_link):
                    lab.setText("")
                self.i_notes.setPlainText("")
                self.i_disc.hide()
                self.i_link.hide()
                return
            self.i_name.setText(x["name"])
            self.i_room.setCurrentIndex(max(0, self.i_room.findData(x["room"])))
            self.i_edit.setText(RM.EDITS[x["edit"]] + (" (estancia propuesta por la IA)" if x["room_auto"] else ""))
            self.i_disc.setText(RM.disclosure(x))
            origins = [o["name"] for o in RM.originals(self.doc, x["id"])] if x["derived_from"] else []
            op = x["process"].get("op", "")
            self.i_origin.setText((f"{op.upper()} de: " + ", ".join(origins)) if origins else
                                  os.path.dirname(RM.item_path(self.doc, x)))
            self.i_link.setText(LINK_TEXT[RM.links(self.doc)[x["id"]]])
            for lab in (self.i_disc, self.i_link):                # sin aviso, sin hueco
                lab.setVisible(bool(lab.text()))
            self.i_notes.setPlainText(x["notes"])
        finally:
            self._loading = False

    # ------------------------------------------------------------------ selección
    def _sel_ids(self) -> list[str]:
        return [it.data(Qt.UserRole) for it in self.sel_list.selectedItems()]

    def _refresh_selection(self) -> None:
        self.sel_list.clear()
        photos = RM.items(self.doc, "photo") if self.doc is not None else []
        self.sel_empty.setVisible(not photos)
        self._refresh_coverage()
        if not photos:
            self._sel_details()
            return
        iss = QC.issues(self.doc)
        mode = self.sel_filter.currentData()
        links = RM.links(self.doc)
        todo = []
        for x in photos:
            found = iss.get(x["id"], [])
            if (mode == "todo" and x["pick"]) or (mode in ("yes", "no") and x["pick"] != mode) or \
                    (mode == "issues" and not found):
                continue
            room = RM.ROOMS[x["room"]] if x["room"] else "Sin estancia"
            cap = f"{PICK_MARK[x['pick']]}{x['name']}\n{room}{'?' if x['room_auto'] else ''}" + \
                  (f" · ⚠ {len(found)}" if found else "")
            it = QListWidgetItem(I.icon("image", 48), cap)
            it.setData(Qt.UserRole, x["id"])
            if found or links[x["id"]] != "ok":
                it.setForeground(QColor(T.WARN))
            elif x["pick"] == "no":
                it.setForeground(QColor(T.FAINT))
            self.sel_list.addItem(it)
            if links[x["id"]] != "missing":
                todo.append((it, x))
        self._lazy_icons(todo)
        n = {k: sum(1 for x in photos if x["pick"] == k) for k in RM.PICKS}
        measured = sum(1 for x in photos if x["qc"].get("sig"))
        self.sel_info.setText(f"{RM.count(n['yes'], 'elegida', 'elegidas')}, {RM.count(n['no'], 'descartada', 'descartadas')}, {n['']} sin decidir. "
                              f"Analizadas: {measured} de {sum(1 for x in photos if x['edit'] == 'original')} "
                              "originales.")
        self.b_rooms.setEnabled(QC.rooms_available())
        self.b_rooms.setToolTip("La IA local propone la estancia de las fotos sin clasificar (revisable)"
                                if QC.rooms_available() else
                                "Faltan los textos de estancias de la IA (tools/crear_embeddings_estancias.py)")
        self._sel_details()

    def _refresh_coverage(self) -> None:
        self.cov_list.clear()
        if self.doc is None:
            self.cov_note.setText("")
            return
        rows = QC.coverage(self.doc, QC.load_shots(self.cfg))
        for r in rows:
            mark = "✓" if r["ok"] else ("·" if r["optional"] else "✕")
            txt = f"{mark} {r['label']}  {r['have']}/{r['need']}" + (" (opcional)" if r["optional"] else "")
            it = QListWidgetItem(txt)
            it.setToolTip(r["note"] + (" · Número según los datos verificados." if r["from_fact"] else ""))
            if not r["ok"] and not r["optional"]:
                it.setForeground(QColor(T.WARN))
            elif r["optional"] and not r["ok"]:
                it.setForeground(QColor(T.FAINT))
            self.cov_list.addItem(it)
        miss = [r for r in rows if not r["ok"] and not r["optional"]]
        no_fact = [r for r in rows if r["note"] and not r["from_fact"] and "datos verificados" in r["note"]]
        txt = (f"{'Falta' if len(miss) == 1 else 'Faltan'} {RM.count(len(miss), 'toma', 'tomas')} de la lista de {RM.TYPES[self.doc['type']].lower()}."
               if miss else "Están todas las tomas que pide la lista.")
        if no_fact:
            txt += " Sin el número de dormitorios o baños en la ficha se cuenta el mínimo."
        self.cov_note.setText(txt + " Cuentan las elegidas y su estancia.")

    def _sel_details(self) -> None:
        ids = self._sel_ids()
        x = RM.item(self.doc, ids[0]) if self.doc is not None and len(ids) == 1 else None
        self.b_fix.hide()
        if x is None:
            self.sel_warn.setText(f"{RM.count(len(ids), 'foto', 'fotos')} elegidas en la lista." if len(ids) > 1 else "")
            return
        found = QC.issues(self.doc).get(x["id"], [])
        q = x["qc"]
        parts = []
        if q.get("tilt") is not None:
            parts.append(f"giro {coma(q['tilt']):+.1f}°")
        if q.get("vertical") is not None:
            parts.append(f"verticales {coma(q['vertical']):+.1f}°")
        if "burnt" in q:
            parts.append(f"quemado {coma(q['burnt'] * 100):.1f} %")
        if not q.get("sig"):
            parts.append("sin analizar")
        elif q.get("error"):
            parts.append("no se pudo leer")
        self.sel_warn.setText(" · ".join(QC.ISSUES[k] for k in found) +
                              (f"  ({', '.join(parts)})" if parts else ""))
        fix = next((QC.FIX[k] for k in found if k in QC.FIX), None)
        if fix:
            self.b_fix.setText("  Arreglar en " + ("Perspectiva" if fix == "perspective" else "HDR"))
            self.b_fix.setProperty("target", fix)
            self.b_fix.show()

    def _fix_current(self) -> None:
        ids = self._sel_ids()
        if len(ids) != 1:
            return
        if self.b_fix.property("target") == "perspective":
            self._to_persp(ids[0])
        else:
            self.ph_list.clearSelection()
            self.show_section("hdr")
            self.find_series()

    def set_pick(self, value: str) -> None:
        ids = self._sel_ids()
        if not ids or self.doc is None:
            return
        n = 0
        for i in ids:
            if RM.item(self.doc, i)["pick"] != value:
                RM.set_item(self.doc, i, pick=value)
                n += 1
        if n:
            self._changed(f"{RM.PICKS[value]}: {RM.count(n, 'foto', 'fotos')}")
            keep = set(ids)
            self._refresh_selection()
            for r in range(self.sel_list.count()):
                it = self.sel_list.item(r)
                it.setSelected(it.data(Qt.UserRole) in keep)
            self._refresh_panel()

    def run_qc(self) -> None:
        if not self._need_doc():
            return
        if not RM.items(self.doc, "photo"):
            self._info("Añade antes fotos en Fotografías.")
            return
        doc, work = self.doc, copy.deepcopy(self.doc)
        self.b_qc.setEnabled(False)
        self.sel_info.setText("Analizando las fotos…")

        def job(step):
            QC.measure_all(work, progress=step)
            return {x["id"]: x["qc"] for x in work["items"] if x["qc"]}
        self._start(job, lambda res: self._qc_done(res, doc), lambda: self.b_qc.setEnabled(True))

    def _qc_done(self, res: dict, doc: dict | None = None) -> None:
        self.b_qc.setEnabled(True)
        if self.doc is None or (doc is not None and self.doc is not doc):   # se ha abierto otra propiedad
            return
        for x in self.doc["items"]:
            if x["id"] in res:
                x["qc"] = res[x["id"]]
        self._changed("Analizar fotos")
        self._refresh_selection()

    def apply_suggestion(self) -> None:
        if not self._need_doc():
            return
        if not any(x["qc"].get("sig") for x in RM.items(self.doc, "photo")):
            self._info("Analiza antes las fotos: la propuesta sale de ese análisis.")
            return
        n = QC.apply_picks(self.doc, QC.suggest_picks(self.doc))
        if n:
            self._changed("Aplicar la propuesta")
        self._refresh_selection()
        self._refresh_panel()
        if not n:
            self._info("No hay fotos sin decidir a las que proponer nada.")

    def propose_rooms(self) -> None:
        if not self._need_doc():
            return
        ai = QC.room_ai()
        if ai is None:
            self._info("Para reconocer las estancias falta un modelo de IA. Se descarga en Ajustes › IA y modelos: "
                       "«Tipo de escena».")
            return
        work = copy.deepcopy(self.doc)
        self.b_rooms.setEnabled(False)

        def job(_step):
            QC.propose_rooms(work, ai)
            return {x["id"]: x["room"] for x in work["items"] if x["room_auto"]}
        self._start(job, self._rooms_done, lambda: self.b_rooms.setEnabled(True))

    def _rooms_done(self, res: dict) -> None:
        self.b_rooms.setEnabled(True)
        n = 0
        for iid, room in res.items():
            x = RM.item(self.doc, iid)
            if x is not None and not x["room"]:
                RM.set_item(self.doc, iid, room=room, room_auto=True)
                n += 1
        if n:
            RM.log(self.doc, f"Estancia propuesta por la IA en {RM.count(n, 'foto', 'fotos')} (revisable)")
            self._changed("Proponer estancias")
        self._refresh_selection()
        self._info(f"La IA propuso la estancia de {RM.count(n, 'foto', 'fotos')}. Aparecen con «?» hasta que la confirmes."
                   if n else "La IA no estaba segura de ninguna: clasifícalas a mano en Fotografías.")

    # ------------------------------------------------------------------ HDR
    def find_series(self) -> None:
        if not self._need_doc():
            return
        self.hdr_list.clear()
        try:
            groups = RP.find_brackets(self.doc)
        except Exception as e:  # EXIF ilegible: no rompe la ventana
            self._info(f"No se pudieron leer las tomas: {claro(e)}")
            groups = []
        for g in groups:
            names = [RM.item(self.doc, i)["name"] for i in g]
            it = QListWidgetItem(f"{len(g)} tomas: {names[0]} … {names[-1]}")
            it.setData(Qt.UserRole, g)
            self.hdr_list.addItem(it)
        self.h_report.setText("" if groups else "No hay series de horquillado (tomas seguidas, ≤ 3 s, con "
                                                "distinta exposición). Puedes elegirlas en Fotografías y "
                                                "pulsar «HDR con las elegidas».")
        if groups:
            self.hdr_list.setCurrentRow(0)

    def _hdr_from_selection(self) -> None:
        ids = [i for i in self._selected_ids() if RM.item(self.doc, i)["kind"] == "photo"]
        if len(ids) < 2:
            self._info("Elige al menos dos fotos de la misma escena con distinta exposición.")
            return
        it = QListWidgetItem(f"{len(ids)} tomas elegidas")
        it.setData(Qt.UserRole, ids)
        self.hdr_list.addItem(it)
        self.show_section("hdr")
        self.hdr_list.setCurrentItem(it)

    def _hdr_params(self) -> dict:
        p = {k: s.value() for k, s in self.h_sl.items()}
        p.update(method=self.h_method.currentData(), deghost=self.h_deghost.isChecked(),
                 align=self.h_align.isChecked())
        return p

    def _cur_series(self) -> list[str]:
        it = self.hdr_list.currentItem()
        return list(it.data(Qt.UserRole)) if it is not None else []

    def hdr_preview(self) -> None:
        ids = self._cur_series()
        if len(ids) < 2 or self.doc is None:
            return
        doc, p = self.doc, self._hdr_params()
        self._hdr_gen += 1
        self.h_report.setText("Calculando la vista previa…")
        self.hdr_view.wait_text("Calculando la vista previa…")
        self._start(lambda _s: RP.hdr_preview(doc, ids, p, 1200), lambda r, g=self._hdr_gen: self._hdr_shown(r, g))

    def _hdr_shown(self, res, gen: int | None = None) -> None:
        if gen is not None and gen != self._hdr_gen:              # ya se ha pedido otra: esta llega tarde
            return
        rgb, rep = res
        self.hdr_view.set_image(_qimage(rgb))
        bad = sum(1 for a in rep["aligned"] if not a)
        txt = f"Referencia: toma {rep['ref'] + 1}. "
        if rep.get("ghost", 0) > 0.002:
            txt += f"Movimiento corregido en un {coma(rep['ghost'] * 100):.1f} % de la imagen. "
        if bad:
            txt += f"{RM.count(bad, 'toma', 'tomas')} sin alinear: comprueba los bordes. "
        self.h_report.setText(txt + "Vista previa reducida.")

    def run_hdr(self) -> None:
        ids = self._cur_series()
        if len(ids) < 2 or self.doc is None:
            self._info("Elige una serie.")
            return
        doc, cfg, p = self.doc, self.cfg, self._hdr_params()
        self.b_hdr.setEnabled(False)
        self.h_report.setText("Fusionando a tamaño completo…")
        self._start(lambda s: RP.run_hdr(cfg, doc, ids, p, progress=s), lambda x: self._hdr_done(x, doc),
                    lambda: self.b_hdr.setEnabled(True))

    def _elsewhere(self, x: dict, doc: dict | None) -> bool:
        """El resultado es de una propiedad que ya no está abierta: se guarda en la suya y se dice dónde está."""
        if doc is None or self.doc is doc:
            return False
        if self.doc is not None and self.doc["id"] == doc["id"]:  # la misma, vuelta a abrir
            if RM.item(self.doc, x["id"]) is None:
                self.doc["items"].append(copy.deepcopy(x))
            return False
        if any(p["id"] == doc["id"] for p in RS.STORE.list_projects(self.cfg)):
            RS.STORE.save(self.cfg, doc)
        self._info(f"«{x['name']}» ya está hecha. La tienes en Fotografías de la propiedad «{doc['name']}».")
        return True

    def _hdr_done(self, x, doc: dict | None = None) -> None:
        self.b_hdr.setEnabled(True)
        if self._elsewhere(x, doc):
            return
        self.h_report.setText(f"Hecho: «{x['name']}» está en Fotografías (los originales siguen intactos).")
        self._changed("HDR")
        self._refresh_all()

    # ------------------------------------------------------------------ perspectiva
    def _persp_from_selection(self) -> None:
        x = self._cur_item()
        if x is None or x["kind"] != "photo":
            self._info("Elige una foto.")
            return
        self.show_section("perspective")
        i = self.pp_photo.findData(x["id"])
        if i >= 0:
            self.pp_photo.setCurrentIndex(i)
            self._persp_load()

    def _fill_persp_photos(self) -> None:
        cur = self.pp_photo.currentData()
        self.pp_photo.clear()
        if self.doc is None:
            return
        for x in RM.items(self.doc, "photo"):
            self.pp_photo.addItem(x["name"] + (" (resultado)" if x["derived_from"] else ""), x["id"])
        self._photo_acts(self.pp_photo, self.pp_acts, self.pp_why)
        i = self.pp_photo.findData(cur)
        self.pp_photo.setCurrentIndex(max(0, i))
        if self.pp_photo.count() and self.pp_photo.currentData() != self._persp_src:
            self._persp_load()

    @staticmethod
    def _photo_acts(combo, buttons, note) -> None:
        for b in buttons:
            b.setEnabled(combo.count() > 0)
        if not combo.count():
            note.setText("Añade antes fotos en Fotografías.")

    def _persp_load(self) -> None:
        iid = self.pp_photo.currentData()
        if not iid or self.doc is None:
            return
        self._persp_src, self._persp_lin = iid, None
        self.pp_view.guides.clear()
        self.pp_why.setText("Cargando…")
        path = RM.item_path(self.doc, RM.item(self.doc, iid))
        self._start(lambda _s: RP.load_linear(path, RP.PREVIEW_PX), lambda r, i=iid: self._persp_loaded(r, i))

    def _persp_loaded(self, lin, iid: str = "") -> None:
        if iid and iid != self._persp_src:                        # ya se ha elegido otra foto
            return
        self._persp_lin = lin
        self.side_timer.start()
        self.pp_why.setText("")
        self._persp_render()

    def _persp_params(self) -> dict:
        p = {k: s.value() for k, s in self.p_sl.items()}
        p["crop"] = self.pp_crop.currentData()
        if self.doc is not None and self._persp_src:
            p["focal35"] = self._focal_cache.get(self._persp_src, 0.0)
        return p

    def _persp_render(self) -> None:
        if self._persp_lin is None:
            return
        if self.pp_before.isChecked() or self.pp_guides.isChecked():
            self.pp_view.set_image(_qimage(RP.to_display(self._persp_lin)))
            self.pp_warn.setText("")
            return
        rgb, rep = RP.perspective_preview(self._persp_lin, self._persp_params())
        self.pp_view.set_image(_qimage(rgb))
        self.pp_warn.setText(rep["warning"])

    def _toggle_guides(self, on: bool) -> None:
        self.pp_view.guide_mode = on
        self._persp_render()

    def _persp_reset(self) -> None:
        for k, s in self.p_sl.items():
            s.set(PV.DEFAULTS[k])
        self.pp_crop.setCurrentIndex(0)
        self.pp_view.guides.clear()
        self.pp_why.setText("")
        self._persp_render()

    def persp_auto(self, mode: str) -> None:
        if self._persp_lin is None or self.doc is None:
            return
        iid = self._persp_src
        fc = self._focal_cache
        if iid not in fc:
            fc[iid] = RP.focal35(self.doc, iid)
        guides = list(self.pp_view.guides) if mode == "guided" else None
        if mode == "guided" and not guides:
            self._info("Marca «Guiada» y dibuja sobre la foto al menos una línea que deba quedar recta.")
            return
        r = PV.auto(self._persp_lin, "vertical" if mode == "guided" else mode, fc[iid], guides)
        self.pp_why.setText(r["why"])
        if r["ok"]:
            # «Enderezar» solo gira: lo demás que ya estuviera puesto se respeta
            for k in (("rotate",) if mode == "level" else ("vertical", "horizontal", "rotate")):
                self.p_sl[k].set(r[k])
            if mode == "guided":
                self.pp_guides.setChecked(False)
            self._persp_render()

    def run_perspective(self) -> None:
        iid = self._persp_src
        if not iid or self.doc is None:
            return
        p = self._persp_params()
        if PV.is_identity(p):
            self._info("No hay ninguna corrección que guardar.")
            return
        doc, cfg = self.doc, self.cfg
        self.b_persp.setEnabled(False)
        self.pp_why.setText("Corrigiendo a tamaño completo…")
        self._start(lambda _s: RP.run_perspective(cfg, doc, iid, p), lambda x: self._persp_done(x, doc),
                    lambda: self.b_persp.setEnabled(True))

    def _persp_done(self, x, doc: dict | None = None) -> None:
        self.b_persp.setEnabled(True)
        if self._elsewhere(x, doc):
            return
        warn = x["process"].get("report", {}).get("warning", "")
        self.pp_why.setText(f"Hecho: «{x['name']}» está en Fotografías." + (f" {warn}" if warn else ""))
        self._changed("Perspectiva")
        self._refresh_all()

    # ------------------------------------------------------------------ ventanas, color y cielo
    def _fill_light_photos(self) -> None:
        cur = self.lt_photo.currentData()
        self.lt_photo.clear()
        if self.doc is None:
            return
        for x in RM.items(self.doc, "photo"):
            if x["pick"] == "no":
                continue
            self.lt_photo.addItem(x["name"] + (" (resultado)" if x["derived_from"] else ""), x["id"])
        self._photo_acts(self.lt_photo, self.lt_acts, self.lt_why)
        i = self.lt_photo.findData(cur)
        self.lt_photo.setCurrentIndex(max(0, i))
        if self.lt_photo.count() and self.lt_photo.currentData() != self._light_src:
            self._light_load()

    def _light_load(self) -> None:
        iid = self.lt_photo.currentData()
        if not iid or self.doc is None:
            return
        self._light_src, self._light_lin = iid, None
        self.lt_why.setText("Cargando…")
        self.lt_dark.clear()
        doc = self.doc
        path = RM.item_path(doc, RM.item(doc, iid))
        self._start(lambda _s: (RP.load_linear(path, RP.PREVIEW_PX), RP.dark_candidates(doc, iid)),
                    lambda r, i=iid: self._light_loaded(i, *r))

    def _light_loaded(self, iid: str, lin, darks: list) -> None:
        if iid != self._light_src:
            return
        self._light_lin = lin
        self.side_timer.start()
        self.lt_dark.clear()
        self.lt_dark.addItem("Ninguna (solo suavizar)", "")
        for d in darks:
            self.lt_dark.addItem(RM.item(self.doc, d)["name"], d)
        self.lt_dark.setCurrentIndex(1 if darks else 0)
        self.lt_why.setText("")
        self._light_render()

    def _light_sky_chosen(self, _i: int) -> None:
        if self.lt_sky.currentData() == "image":
            p, _ = QFileDialog.getOpenFileName(self, "Imagen del cielo", "",
                                               "Imágenes (*.jpg *.jpeg *.png *.tif *.tiff *.webp)")
            if not p:
                self.lt_sky.setCurrentIndex(0)
            self._sky_path = p
        self.light_timer.start()

    def _light_params(self) -> dict:
        p = {k: s.value() for k, s in self.lt_sl.items()}
        p["windows"] = self.lt_windows.isChecked()
        p["dark"] = self.lt_dark.currentData() or ""
        p["sky"] = self.lt_sky.currentData() or ""
        p["sky_path"] = self._sky_path if p["sky"] == "image" else ""
        return p

    def _light_render(self) -> None:
        if self._light_lin is None or self.doc is None:
            return
        if self.lt_before.isChecked():
            self.lt_view.set_image(_qimage(RP.to_display(self._light_lin)))
            return
        self._light_gen += 1
        gen, lin, doc, p = self._light_gen, self._light_lin, self.doc, self._light_params()
        self.lt_why.setText("Calculando…")
        self._start(lambda _s: RP.lighting_preview(doc, lin, p), lambda r, g=gen: self._light_shown(g, p, *r))

    def _light_shown(self, gen: int, p: dict, rgb, rep: dict) -> None:
        if gen != self._light_gen:
            return
        self.lt_view.set_image(_qimage(rgb))
        self.lt_why.setText(_light_text(rep))
        notes = [r["note"] for r in rep.values() if isinstance(r, dict) and r.get("note")]
        if RP.lighting_edit(RP.light_params(p), rep) == "composite":
            notes.append(RM.DISCLOSURE["composite"])
        self.lt_warn.setText("\n".join(notes))

    def _light_reset(self) -> None:
        for k, s in self.lt_sl.items():
            s.set(SL.LIGHT_DEFAULTS[k])
        self.lt_windows.setChecked(True)
        self.lt_sky.setCurrentIndex(0)
        self._sky_path = ""
        self._light_render()

    def run_lighting(self) -> None:
        iid = self._light_src
        if not iid or self.doc is None:
            return
        p = self._light_params()
        doc, cfg = self.doc, self.cfg
        self.b_light.setEnabled(False)
        self.lt_why.setText("Procesando a tamaño completo…")
        self._start(lambda _s: RP.run_lighting(cfg, doc, iid, p), lambda x: self._light_done(x, doc),
                    lambda: self.b_light.setEnabled(True))

    def _light_done(self, x, doc: dict | None = None) -> None:
        self.b_light.setEnabled(True)
        if self._elsewhere(x, doc):
            return
        extra = " Marcada como composición virtual." if x["edit"] == "composite" else ""
        self.lt_why.setText(f"Hecho: «{x['name']}» está en Fotografías.{extra}")
        self._changed("Luz")
        self._refresh_all()

    # ------------------------------------------------------------------ hilos
    def _start(self, fn, on_done, on_fail=None) -> None:
        job = _Job(fn, self)
        self.jobs.append(job)

        def fin():
            if job in self.jobs:
                self.jobs.remove(job)

        job.done.connect(lambda r: (fin(), on_done(r)))
        job.failed.connect(lambda m: (fin(), on_fail and on_fail(), self._info(m)))
        job.start()

    # ------------------------------------------------------------------ refrescar
    def _refresh_all(self) -> None:
        has = self.doc is not None
        self._loading = True
        try:
            has = self.doc is not None
            self.name.setEnabled(has)
            self.name.setText(self.doc["name"] if has else "")
            if has:
                d = self.doc
                self.f_type.setCurrentIndex(max(0, self.f_type.findData(d["type"])))
                self.f_status.setCurrentIndex(max(0, self.f_status.findData(d["status"])))
                self.f_address.setText(d["address"])
                for k, e in self.f_facts.items():
                    v = d["facts"].get(k)
                    e.setText("" if v is None else f"{coma(v):g}" if isinstance(v, float) else str(v))
                self.f_source.setText(d["facts_source"])
                self.f_features.setPlainText("\n".join(d["features"]))
                self.f_client.setText(d["client"]["name"])
                self.f_agency.setText(d["client"]["agency"])
                self.f_cnotes.setPlainText(d["client"]["notes"])
                self.f_history.clear()
                for h in reversed(d["history"][-60:]):
                    self.f_history.addItem(time.strftime("%d/%m %H:%M", time.localtime(h["t"])) + "  " + h["text"])
        finally:
            self._loading = False
        for pg in getattr(self, "extra", {}).values():
            pg.refresh()
        self._refresh_panel()
        self._refresh_actions()
        for key in ("property", "photos", "selection", "hdr", "perspective", "lighting"):
            self.frame.set_enabled(key, has)
        self.side_timer.start()
        cur = self.frame.current()
        if cur == "photos":
            self._refresh_photos()
        elif cur == "selection":
            self._refresh_selection()
        elif cur == "perspective":
            self._fill_persp_photos()
        elif cur == "lighting":
            self._fill_light_photos()

    def _refresh_actions(self) -> None:
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        if "plans" in self.extra:
            self.extra["plans"].b_undo.setEnabled(self.b_undo.isEnabled())
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))

    def _refresh_panel(self) -> None:
        VK.clear_layout(self.steps_row)
        has = self.doc is not None
        self._show_house()
        self.p_state.setVisible(has)
        self.p_steps.setVisible(has)
        if not has:
            self.p_page.set_title("Real Estate Studio", "Una propiedad, sus datos y sus fotos.")
            self.p_summary.setText("")
            self._fill_properties()
            return
        d = self.doc
        self.p_page.set_title(RM.TYPES[d["type"]], "  ·  ".join(x for x in (RM.STATUSES[d["status"]], d["address"]) if x))        # el nombre ya está arriba
        for st in RM.pipeline(d):
            b = QPushButton((STATE_MARK[st["state"]] + " " + st["label"]).strip())
            b.setObjectName(STEP_NAME[st["state"]])
            b.setCursor(Qt.PointingHandCursor)
            b.setEnabled(st["state"] != "unavailable" and st["key"] in STEP_PAGE)
            b.setToolTip(st["detail"] or ("Próximamente" if st["state"] == "unavailable" else ""))
            b.clicked.connect(lambda _=False, k=st["key"]: self.show_section(STEP_PAGE.get(k, "panel")))
            self.steps_row.addWidget(b)
        s = RM.summary(d)
        lines = []
        facts = RM.fact_lines(d)
        lines.append(" · ".join(facts) if facts else "Sin datos verificados todavía.")
        lines.append(f"{RM.count(s['by_kind']['photo'], 'foto', 'fotos')}, {RM.count(s['by_kind']['video'], 'vídeo', 'vídeos')}, "
                     f"{RM.count(s['by_kind']['plan'], 'plano', 'planos')}, {RM.count(s['by_kind']['document'], 'documento', 'documentos')}. "
                     f"Corregidas: {s['by_edit']['photo']}.")
        if s["broken_links"]:
            lines.append(f"⚠ {RM.count(s['broken_links'], 'archivo', 'archivos')} cambiaron o no se encuentran.")
        self.p_summary.setText("\n".join(lines))
        self._fill_properties()

    def _fill_properties(self) -> None:
        self.prop_list.clear()
        for r in RS.STORE.list_projects(self.cfg):
            txt = f"{r['name']}\n{RM.TYPES.get(r['type'], '')} · {RM.STATUSES.get(r['status'], '')}" + \
                  (f" · {r['agency']}" if r.get("agency") else "") + f" · {RM.count(r['photos'], 'foto', 'fotos')}"
            it = QListWidgetItem(txt + ("  (cambios por recuperar)" if r["recovery"] else ""))
            it.setData(Qt.UserRole, r["id"])
            self.prop_list.addItem(it)
