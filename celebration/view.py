"""CELEBRATION STUDIO: la ventana del espacio (Qt). Lógica en celebration/model, profiles y store.

Secciones de esta versión (fases 1 y 2; las demás del flujo se ven en el panel, pero no se pulsan):
- Panel: los pasos del flujo con su estado real, lo siguiente de la cronología, avisos y la lista de proyectos.
- Evento: tipo, perfil (aplicar o guardar como perfil propio), fecha, estado, cliente, lugares, contactos, equipo y
  servicios.
- Cronología: los momentos con hora, lugar, responsable, personas, tipo de foto, prioridad y estado; avisa de los
  solapes del mismo responsable.
- Personas: participantes con su papel (búsqueda por nombre, papel y grupo) y en qué momentos y grupos están.
- Grupos: grupos familiares y de amigos y la lista de fotos de grupo (quién sale, sumando personas, grupos y papeles).
- Privacidad: consentimiento de cada persona (menores: quién firma), publicación y reconocimiento de caras
  (apagado; solo se enciende con el consentimiento de todos), conservación de los datos.
- Fotos (celebration/photos_view): sesiones de Events de cada cámara y fotógrafo, desfases de hora y vista unificada.
- Galería (celebration/gallery_view): lo elegido, a los novios, con la revisión de quién sale.
- Entrega (celebration/final_view): las fotos acabadas en una carpeta por momento y, si se quiere, por Google Drive.
- Selección (celebration/selection_view): lo que se propone de cada momento, lo elegido y la historia.
Todo se edita con el mismo diálogo de ficha (`RecordDialog`) y la misma tabla (`RecordTable`).
"""
from __future__ import annotations

import datetime as dt
import time

from PySide6.QtCore import QDate, QSettings, Qt, QTimer
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QSizePolicy, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

import celebration.album_view as CAV
import celebration.delivery as CD
import celebration.final_view as CFV
import celebration.gallery_view as CGV
import celebration.model as CM
import celebration.photos as CPH
import celebration.photos_view as CPV
import celebration.profiles as CP
import celebration.selection_view as CSV
import celebration.store as CS
import celebration.thumbs as CT
import flow_history as FH
import icons as I
import ui as UI
import workspaces.space_help as SHELP
import workspaces.cards as WC
import workspaces.view_kit as VK
from workspaces.strip_icons import LazyIcons, blank, fit_to_current
from textos import claro

APP = "PhootFlow"
TITLE = "CELEBRATION STUDIO"

# secciones de las fases 1 y 2 (las del flujo que aún no existen las pone el kit desde el catálogo, con candado)
NAV = (("panel", "info", "Panel"), ("event", "wedding", "Evento"), ("timeline", "events", "Cronología"),
       ("people", "group", "Personas"), ("groups", "studio_photo", "Grupos y fotos"), ("privacy", "lock", "Privacidad"),
       ("photos", "image", "Fotos"), ("selection", "check", "Selección"),
       ("gallery", "grid", "Galería"), ("album", "layers", "Álbum"), ("delivery", "send", "Entrega"))
# paso del flujo (CM.STEPS) → sección donde se trabaja
STEP_SECTION = {"event": "event", "timeline": "timeline", "people": "people", "consent": "privacy",
                "photos": "photos", "selection": "selection", "gallery": "gallery", "album": "album", "delivery": "delivery"}
STEP_NAME = {"done": "stepDone", "next": "stepNext", "todo": "step", "unavailable": "step"}

# Ficha de cada colección: (clave, etiqueta, tipo, opciones). Tipos: text, long, choice, bool, time, date,
# ref (una ficha de otra colección), refs (varias), roles (papeles). «consent.x» = campo del consentimiento.
SPEC = {
    "places": [("name", "Nombre", "text"), ("address", "Dirección", "text"), ("notes", "Notas", "long")],
    "contacts": [("name", "Nombre", "text"), ("relation", "Relación", "text"), ("phone", "Teléfono", "text"),
                 ("email", "Correo", "text"), ("notes", "Notas", "long")],
    "team": [("name", "Nombre", "text"), ("role", "Papel", "choice", CM.TEAM_ROLES), ("camera", "Cámara", "text"),
             ("notes", "Notas", "long")],
    "services": [("name", "Servicio", "text"), ("included", "Contratado", "bool"), ("notes", "Notas", "long")],
    "moments": [("name", "Momento", "text"), ("kind", "Tipo", "choice", CM.MOMENT_KINDS),
                ("start", "Hora (HH:MM)", "time"), ("end", "Hasta (HH:MM)", "time"),
                ("place", "Lugar", "ref", "places"), ("assignee", "Responsable", "ref", "team"),
                ("shot", "Tipo de foto", "choice", CM.SHOTS), ("priority", "Prioridad", "choice", CM.PRIORITIES),
                ("status", "Estado", "choice", CM.MOMENT_STATUS), ("people", "Personas", "refs", "participants"),
                ("groups", "Grupos", "refs", "groups"), ("notes", "Notas", "long")],
    "participants": [("name", "Nombre", "text"), ("role", "Papel", "choice", CM.ROLES),
                     ("minor", "Menor de edad", "bool"), ("notes", "Observaciones", "long")],
    "groups": [("name", "Nombre", "text"), ("kind", "Tipo", "choice", CM.GROUP_KINDS),
               ("members", "Miembros", "refs", "participants"), ("notes", "Notas", "long")],
    "group_shots": [("title", "Foto", "text"), ("roles", "Papeles que salen", "roles", None),
                    ("groups", "Grupos que salen", "refs", "groups"),
                    ("members", "Personas que salen", "refs", "participants"),
                    ("moment", "Momento", "ref", "moments"), ("status", "Estado", "choice", CM.SHOT_STATUS),
                    ("notes", "Notas", "long")],
    "consent": [("consent.image", "Fotografiar y entregar sus fotos", "choice", CM.CONSENT),
                ("consent.publish", "Publicar (redes, web, galería abierta)", "choice", CM.CONSENT),
                ("consent.by", "Firma (la persona o su madre, padre o tutor)", "text"),
                ("consent.date", "Fecha (AAAA-MM-DD)", "date"),
                ("consent.faces", "Acepta el reconocimiento de caras", "bool"),
                ("consent.ai", "Permite usar sus fotos para entrenar IA", "bool"),
                ("consent.notes", "Notas", "long")],
}
NAME_KEY = {"group_shots": "title"}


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


def _get(values: dict, key: str):
    a, _, b = key.partition(".")
    return values.get(a, {}).get(b) if b else values.get(a)


def _set(values: dict, key: str, v) -> None:
    a, _, b = key.partition(".")
    if b:
        values.setdefault(a, {})[b] = v
    else:
        values[a] = v


def _name(x: dict) -> str:
    return x.get("name") or x.get("title") or ""


def _time_span(m: dict) -> str:
    return m["start"] + ("–" + m["end"] if m["end"] else "") if m["start"] else "—"


def _date_text(iso: str) -> str:
    if not iso:
        return "sin fecha"
    d = dt.date.fromisoformat(iso)
    return d.strftime("%d/%m/%Y")


# ------------------------------------------------------------------ diálogos
class RecordDialog(QDialog):
    """Ficha de una colección: los campos salen de SPEC. `values()` devuelve solo los campos de la ficha."""

    def __init__(self, parent, title: str, spec: list, values: dict, doc: dict, note: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        self.spec, self.doc, self.w = spec, doc, {}
        f = QFormLayout(self)
        for key, label, kind, *opt in spec:
            opt = opt[0] if opt else None
            cur = _get(values, key)
            if kind == "long":
                w = QPlainTextEdit(cur or "")
                w.setMaximumHeight(90)
            elif kind == "choice":
                w = QComboBox()
                for k, v in opt.items():
                    w.addItem(v, k)
                w.setCurrentIndex(max(0, w.findData(cur)))
            elif kind == "bool":
                w = QCheckBox()
                w.setChecked(bool(cur))
            elif kind == "ref":
                w = QComboBox()
                w.addItem("—", "")
                for x in doc[opt]:
                    if not (opt == "moments" and x.get("id") == values.get("id")):
                        w.addItem((x["start"] + "  " if opt == "moments" and x["start"] else "") + _name(x), x["id"])
                w.setCurrentIndex(max(0, w.findData(cur or "")))
            elif kind in ("refs", "roles"):
                w = self._checklist([(k, v) for k, v in CM.ROLES.items()] if kind == "roles" else
                                    [(x["id"], _name(x) + (f"  ·  {CM.ROLES[x['role']]}" if opt == "participants"
                                                           else "")) for x in doc[opt]], cur or [])
            else:
                w = QLineEdit(cur or "")
                if kind == "time":
                    w.setPlaceholderText("HH:MM")
                    w.setMaximumWidth(90)
                elif kind == "date":
                    w.setPlaceholderText("AAAA-MM-DD")
                    w.setMaximumWidth(150)
            w.setAccessibleName(label)
            self.w[key] = (kind, w)
            f.addRow(label, w)
        if note:
            f.addRow(_label(note, "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        first = next(iter(self.w.values()))[1]
        first.setFocus()

    @staticmethod
    def _checklist(items: list, checked: list) -> QWidget:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        if not items:
            v.addWidget(_label("Todavía no hay ninguno.", "faint"))
        flt = QLineEdit()
        flt.setPlaceholderText("Buscar…")
        lst = QListWidget()
        lst.setMaximumHeight(150)
        for k, text in items:
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, k)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if k in checked else Qt.Unchecked)
            lst.addItem(it)
        flt.textChanged.connect(lambda t: [lst.item(i).setHidden(CM._key(t) not in CM._key(lst.item(i).text()))
                                           for i in range(lst.count())])
        if len(items) > 8:
            v.addWidget(flt)
        v.addWidget(lst)
        box.list = lst
        return box

    def values(self) -> dict:
        out: dict = {}
        for key, (kind, w) in self.w.items():
            if kind == "long":
                v = w.toPlainText()
            elif kind in ("choice", "ref"):
                v = w.currentData()
            elif kind == "bool":
                v = w.isChecked()
            elif kind in ("refs", "roles"):
                lst = w.list
                v = [lst.item(i).data(Qt.UserRole) for i in range(lst.count())
                     if lst.item(i).checkState() == Qt.Checked]
            else:
                v = w.text().strip()
            _set(out, key, v)
        return out


class NewProjectDialog(QDialog):
    def __init__(self, parent, profiles: dict):
        super().__init__(parent)
        self.setWindowTitle("Nueva celebración")
        self.profiles = profiles
        f = QFormLayout(self)
        self.name = QLineEdit("Celebración sin título")
        self.type = QComboBox()
        for k, (label, _) in CM.TYPES.items():
            self.type.addItem(label, k)
        self.date = QDateEdit(QDate.currentDate().addMonths(3))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd/MM/yyyy")
        self.no_date = QCheckBox("Aún sin fecha")
        self.no_date.toggled.connect(lambda on: self.date.setEnabled(not on))
        row = QHBoxLayout()
        row.addWidget(self.date)
        row.addWidget(self.no_date)
        self.profile = QComboBox()
        for p in sorted(profiles.values(), key=lambda p: p["name"]):
            self.profile.addItem(p["name"] + ("  (propio)" if p.get("origin") == "propio" else ""), p["id"])
        self.type.currentIndexChanged.connect(self._type_changed)
        f.addRow("Nombre", self.name)
        f.addRow("Tipo de celebración", self.type)
        f.addRow("Fecha", row)
        f.addRow("Perfil", self.profile)
        self.p_desc = _label("", "muted")
        f.addRow(self.p_desc)
        self.profile.currentIndexChanged.connect(self._profile_changed)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self._type_changed()

    def _type_changed(self) -> None:
        p = CP.for_type(self.profiles, self.type.currentData())
        self.profile.setCurrentIndex(max(0, self.profile.findData(p["id"])))
        self._profile_changed()

    def _profile_changed(self) -> None:
        p = self.profiles.get(self.profile.currentData())
        if p:
            self.p_desc.setText(f"{p['description']} Propone {len(p['moments'])} momentos, "
                                f"{len(p['services'])} servicios y {len(p['group_shots'])} fotos de grupo; todo se "
                                "puede cambiar.")

    def result_values(self) -> tuple[str, str, str, dict]:
        date = "" if self.no_date.isChecked() else self.date.date().toString("yyyy-MM-dd")
        return (self.name.text().strip() or "Celebración sin título", self.type.currentData(), date,
                self.profiles[self.profile.currentData()])


PICK_ROW = "Elige antes una fila de la tabla"


# ------------------------------------------------------------------ tabla de fichas
class RecordTable(QWidget):
    """Tabla de una colección con Añadir / Editar / Quitar (y subir y bajar si `movable`). Doble clic = editar."""

    def __init__(self, view: "CelebrationView", coll: str, title: str, columns: list, rows=None,
                 movable: bool = False, add_text: str = "Añadir", card=None, thumbs=None, empty: str = ""):
        """`card(x)` → `workspaces.cards.Item`: se ve en fichas (con su foto) y la tabla queda a un clic."""
        super().__init__()
        self.view, self.coll, self.columns, self.rows_fn = view, coll, columns, rows
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        head = self.head = QHBoxLayout()
        if title:
            head.addWidget(_label(title.upper(), "blockTitle"))
        head.addStretch(1)
        self.b_add = _btn(add_text, "ghost", "plus")
        self.b_add.clicked.connect(lambda: view.add_record(coll))
        head.addWidget(self.b_add)
        self.b_edit = UI.icon_button("pencil", "Editar")
        self.b_edit.clicked.connect(lambda: self.current() and view.edit_record(coll, self.current()))
        self.b_del = UI.icon_button("trash", "Quitar")
        self.b_del.clicked.connect(lambda: self.current() and view.remove_record(coll, self.current()))
        head.addWidget(self.b_edit)
        moves = []
        if movable:
            for icon, step, tip in (("up", -1, "Subir"), ("down", 1, "Bajar")):
                b = UI.icon_button(icon, tip)
                b.clicked.connect(lambda _=False, s=step: self.current() and view.move_record(coll, self.current(), s))
                head.addWidget(b)
                moves.append(b)
        head.addWidget(self.b_del)
        v.addLayout(head)
        self.t = QTableWidget(0, len(columns))
        self.t.setHorizontalHeaderLabels([c[0] for c in columns])
        self.t.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t.verticalHeader().setVisible(False)
        self.t.setAlternatingRowColors(True)
        hh = self.t.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        self.t.cellDoubleClicked.connect(lambda r, _c: view.edit_record(coll, self.t.item(r, 0).data(Qt.UserRole)))
        self.t.itemSelectionChanged.connect(lambda: view.selection_changed(coll))
        # sin una fila elegida, en gris y con el motivo; subir y bajar, también en la primera y en la última
        VK.needs(self.t, self.b_edit, self.b_del, when=lambda: bool(self.current()), tip=PICK_ROW)
        if moves:
            VK.needs(self.t, moves[0], when=lambda: bool(self.current()) and self.t.currentRow() > 0,
                     tip="Elige antes una fila que no sea la primera")
            VK.needs(self.t, moves[1], when=lambda: bool(self.current()) and self.t.currentRow() < self.t.rowCount() - 1,
                     tip="Elige antes una fila que no sea la última")
        v.addWidget(self.t, 1)
        self.card, self.cards = card, None
        if card is not None:
            c = self.cards = WC.Cards(VK.space_color(view.frame.ws), thumbs, title or f"Fichas de {self.b_add.text().lower()}", empty=empty)
            c.picked.connect(self._picked)
            c.opened.connect(lambda iid: (self._picked(iid), self.t.cellDoubleClicked.emit(self.t.currentRow(), 0)))
            self.t.itemSelectionChanged.connect(lambda: c.current() != (self.current() or "") and c.set_current(self.current() or ""))
            v.addWidget(c, 1)
            self.b_look = UI.icon_button("layers", "")
            self.b_look.clicked.connect(lambda: self.show_cards(self.cards.isHidden()))
            head.addWidget(self.b_look)
            self.show_cards(True)

    def show_cards(self, on: bool) -> None:
        """En fichas, con su foto, o en una tabla con todas las columnas."""
        self.cards.setVisible(on)
        self.t.setVisible(not on)
        tip = "Ver la tabla, con todas las columnas" if on else "Ver las fichas"
        self.b_look.setIcon(I.icon("menu" if on else "grid", 18))
        self.b_look.setToolTip(tip)
        self.b_look.setAccessibleName(tip)

    def _picked(self, iid: str) -> None:
        row = next((r for r in range(self.t.rowCount()) if self.t.item(r, 0).data(Qt.UserRole) == iid), -1)
        if row >= 0 and row != self.t.currentRow():
            self.t.selectRow(row)

    def fill_cards(self) -> None:
        if self.cards is not None:
            doc = self.view.doc
            rows = (self.rows_fn() if self.rows_fn else doc[self.coll]) if doc else []
            self.cards.fill([self.card(x) for x in rows], self.current() or "")

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit_last()

    def _fit_last(self) -> None:
        """La última columna llena lo que sobra; si no sobra, mide lo suyo y la tabla se desplaza (antes se cortaba el texto)."""
        hh = self.t.horizontalHeader()
        need = sum(max(hh.sectionSizeHint(i), self.t.sizeHintForColumn(i)) for i in range(hh.count()))
        hh.setStretchLastSection(need <= self.t.viewport().width())

    def current(self) -> str | None:
        r = self.t.currentRow()
        it = self.t.item(r, 0) if r >= 0 else None
        return it.data(Qt.UserRole) if it else None

    def refresh(self, select: str | None = None) -> None:
        doc = self.view.doc
        keep = select or self.current()
        rows = (self.rows_fn() if self.rows_fn else doc[self.coll]) if doc else []
        self.t.blockSignals(True)
        self.t.setRowCount(len(rows))
        for r, x in enumerate(rows):
            for c, (_, fn) in enumerate(self.columns):
                it = QTableWidgetItem(str(fn(x)))
                if c == 0:
                    it.setData(Qt.UserRole, x["id"])
                self.t.setItem(r, c, it)
            if x["id"] == keep:
                self.t.selectRow(r)
        self.t.blockSignals(False)
        self._fit_last()
        self.fill_cards()
        self.b_add.setEnabled(doc is not None)
        self.t.needs_sync()


# ------------------------------------------------------------------ vista
class CelebrationView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self.tables: dict[str, list[RecordTable]] = {}
        self._moment_photos: dict[str, int] = {}
        self._moment_pic: dict[str, str] = {}              # la foto de cada momento
        self.thumbs = CT.Thumbs(self, 640)
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.lists = []                                       # las listas propias de Selección y Álbum: flotan con los lados

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("celebration")
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.photos = CPV.PhotosSection(self)
        self.selection = CSV.SelectionSection(self)
        self.gallery = CGV.GallerySection(self)
        self.album = CAV.AlbumSection(self)
        self.final = CFV.DeliverySection(self)
        builders = {"panel": self._panel_page, "event": self._event_page, "timeline": self._timeline_page,
                    "people": self._people_page, "groups": self._groups_page, "privacy": self._privacy_page,
                    "photos": lambda: self.photos.page, "selection": lambda: self.selection.page,
                    "gallery": lambda: self.gallery.page, "album": lambda: self.album.page,
                    "delivery": lambda: self.final.page}
        for key, icon, text in NAV:
            self.frame.add_page(key, text, icon, builders[key]())
        self.frame.add_planned()
        self._sides()
        self.frame.pageChanged.connect(self._go)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: celebraciones, nombre editable, estado de guardado, deshacer y rehacer."""
        fr = self.frame
        b = VK.button("Celebraciones", "ghost", "folder", "Celebraciones: nueva, abrir otra, duplicar, eliminar, versiones")
        m = QMenu(b)
        self.m_open = m.addMenu(I.icon("wedding", 16), "Abrir otra celebración")
        m.aboutToShow.connect(self._fill_open)
        m.addAction(I.icon("plus", 16), "Nueva celebración", self.new_project)
        m.addAction(I.icon("open", 16), "Abrir un archivo de celebración…", self.open_file)
        a1 = m.addAction("Duplicar como plantilla (sin personas ni consentimientos)", self.duplicate_project)
        m.addSeparator()
        a2 = m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        a3 = m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        a4 = m.addAction(I.icon("trash", 16), "Eliminar esta celebración (a la papelera)", self.delete_project)
        VK.menu_needs(m, lambda: self.doc is not None, a1, a2, a3, a4)
        m.addAction("Recuperar una celebración eliminada…", self.restore_deleted)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(280)
        self.name.setToolTip("Nombre de la celebración")
        self.name.setPlaceholderText("Sin celebración abierta")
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

    def _fill_open(self) -> None:
        """Las celebraciones guardadas, con la abierta señalada."""
        self.m_open.clear()
        ps = CS.list_projects(self.cfg)
        for p in ps:
            a = self.m_open.addAction(p["name"], lambda i=p["id"]: self.open_project(i))
            a.setCheckable(True)
            a.setChecked(self.doc is not None and p["id"] == self.doc["id"])
        self.m_open.setEnabled(bool(ps))

    def _sides(self) -> None:
        """La tira de momentos y las propiedades con el siguiente paso (distribución aprobada, estilo_comun §6)."""
        fr = self.frame
        self.strip = fr.strip("Momentos", add=lambda: self.doc and self.add_record("moments"),
                              add_tip="Añadir un momento",
                              empty="Aún no hay momentos. Añade el primero con ＋ o aplica un perfil en «Evento».")
        self.strip_icons = LazyIcons(self.strip, QPixmap, blank("events"))
        self.strip.picked.connect(self.pick_moment)
        self.strip.opened.connect(self._open_moment)
        self.strip.menuAsked.connect(self._moment_menu)
        self.props = fr.props()
        for key, title in (("moment", "Momento"), ("team", "Responsable"), ("shots", "Fotos de grupo"),
                           ("photos", "Fotos")):
            self.props.fact(key, title)
        self.props.table("Celebración", [("event", "Evento"), ("moments", "Momentos"), ("people", "Personas"),
                                         ("consent", "Permisos")])
        for key in ("event", "timeline", "people", "groups", "privacy"):         # las fichas ya enseñan los momentos o no van con ellos
            fr.sides_for(key, strip=False)
        for key in ("selection", "gallery", "album", "delivery"):       # sus láminas ya traen su propia lista y su derecha
            fr.sides_for(key, strip=False, props=False)
        fit_to_current(fr)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._float_lists()

    def _float_lists(self) -> None:
        for h in self.lists:
            h.follow(self.frame)

    def float_list(self, side: QWidget, lst: QListWidget, title: str) -> QWidget:
        """La lista propia de Selección o de Álbum, que flota con el marco nuevo."""
        self.lists.append(WC.FloatList(side, lst, title))
        return self.lists[-1]

    def current_moment(self) -> str:
        return self.tables["moments"][0].current() or ""

    def pick_moment(self, mid: str) -> None:
        """Elegir en la tira: la misma fila de la cronología y, en «Fotos», las de ese momento."""
        t = self.tables["moments"][0].t
        row = next((r for r in range(t.rowCount()) if t.item(r, 0).data(Qt.UserRole) == mid), -1)
        if row >= 0 and row != t.currentRow():
            t.selectRow(row)
        if self.frame.current() == "photos":
            i = self.photos.f_moment.findData(mid)
            if i >= 0 and i != self.photos.f_moment.currentIndex():
                self.photos.f_moment.setCurrentIndex(i)
                self.photos.fill_grid()
        self._refresh_props()

    def _open_moment(self, mid: str) -> None:
        self.pick_moment(mid)
        if self.frame.current() == "timeline":
            self.edit_record("moments", mid)
        else:
            self.show_section("timeline")

    def _moment_menu(self, mid: str, pos) -> None:
        self.strip.set_current(mid)
        self.pick_moment(mid)
        m = QMenu(self)
        m.addAction(I.icon("pencil", 16), "Editar…", lambda: self.edit_record("moments", mid))
        m.addAction(I.icon("image", 16), "Ver sus fotos", lambda: (self.show_section("photos"), self.pick_moment(mid)))
        m.addSeparator()
        for status, text in (("hecho", "Marcar hecho"), ("pendiente", "Marcar pendiente"), ("omitido", "Omitir")):
            m.addAction(text, lambda s=status: self._set_moment_status(s))
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Quitar…", lambda: self.remove_record("moments", mid))
        m.exec(pos)

    def _refresh_strip(self) -> None:
        """Los momentos en orden, cada uno con su primera foto (la favorita si la hay) y cuántas tiene."""
        d, items, self._moment_photos, self._moment_pic = self.doc, [], {}, {}
        if d:
            photos = CPH.collect(d) if d["sources"] else []
            groups = {m["id"]: ps for m, ps in CPH.by_moment(d, photos) if m}
            for m in d["moments"]:
                ps = groups.get(m["id"], [])
                self._moment_photos[m["id"]] = len(ps)
                kept = [p for p in ps if p["keep"]] or ps
                first = next((p for p in kept if p["fav"]), kept[0] if kept else None)
                self._moment_pic[m["id"]] = (first["thumb"] or "") if first else ""
                done = {"hecho": "✓ ", "omitido": "Omitido · "}.get(m["status"], "")
                items.append((m["id"], m["name"], done + (m["start"] or "Sin hora") +
                              (f" · {len(ps)} fotos" if len(ps) > 1 else " · 1 foto" if ps else ""),
                              (first["thumb"] or "") if first else ""))
        self.strip_icons.fill(items, self.current_moment())
        for t in self.tables["moments"]:
            t.fill_cards()
        self._fill_panel_moments()

    def _refresh_props(self) -> None:
        d, pr = self.doc, self.props
        m = CM.item(d, "moments", self.current_moment()) if d and self.current_moment() else None
        pr.set_fact("moment", " · ".join(x for x in (m["name"], _time_span(m)) if x) if m else "")
        pr.set_fact("team", (self._ref_name("team", m["assignee"]) or "Sin asignar") if m else "",
                    warn=bool(m and not m["assignee"]))
        fs = [f for f in d["group_shots"] if f["moment"] == m["id"]] if m else []
        n = sum(f["status"] == "hecha" for f in fs)
        pr.set_fact("shots", f"{fs[0]['title']}" if len(fs) == 1 else f"{len(fs)} · {n} hechas" if fs else "")
        n = self._moment_photos.get(m["id"], 0) if m else 0
        pr.set_fact("photos", str(n) if n else "")
        s = CM.summary(d) if d else None
        nxt = CM.next_moments(d, n=1) if d else []
        pr.set_row("event", " · ".join(x for x in (s["type"], d["places"][0]["name"] if d["places"] else "") if x)
                   if s else "")
        pr.set_row("moments", (f"{s['moments']}" + (f" · sigue {nxt[0]['name']}" if nxt else "")) if s else "")
        pr.set_row("people", (f"{s['participants']}" + (f" · {s['groups']} grupos" if s["groups"] > 1 else " · 1 grupo"
                                                        if s["groups"] else "")) if s else "")
        pr.set_row("consent", f"{s['consent']['ok']} de {s['participants']}" if s and s["participants"] else "")
        go, cur = self.show_section, self.frame.current()
        todo = {"event": ("Completar el evento", "event"), "timeline": ("Hacer la cronología", "timeline"),
                "people": ("Añadir a las personas", "people"), "consent": ("Pedir los permisos", "privacy"),
                "photos": ("Enlazar las fotos", "photos"), "selection": ("Elegir las fotos", "selection"),
                "gallery": ("Enviar la galería", "gallery"), "album": ("Hacer el álbum", "album"),
                "delivery": ("Preparar la entrega", "delivery")}
        step = next((todo[x["key"]] for x in (CM.pipeline(d) if d else [])
                     if x["state"] in ("next", "todo") and x["key"] in todo and todo[x["key"]][1] != cur), None)
        pr.set_next(step[0], lambda k=step[1]: go(k)) if step else pr.set_next("", None)

    def _table(self, coll: str, title: str, columns: list, **kw) -> RecordTable:
        t = RecordTable(self, coll, title, columns, **kw)
        self.tables.setdefault(coll, []).append(t)
        return t

    PANEL_SUB = "La celebración abierta: en qué paso está, lo siguiente de la cronología y lo que hay que revisar."

    def _panel_page(self) -> QWidget:
        page = self.p_page = VK.Page("Celebration Studio", self.PANEL_SUB)
        self.p_title, self.p_sub = page.h1, page.sub
        b_new = page.primary("  Nueva celebración", "plus")
        b_new.clicked.connect(self.new_project)
        self.b_new = b_new
        color = VK.space_color(self.frame.ws)
        hero = self.p_hero = page.card()
        h = QHBoxLayout()
        h.setSpacing(22)
        self.p_cover = WC.Cover(self.thumbs, color, "Ver las fotos")
        self.p_cover.setFixedHeight(230)
        self.p_cover.setMaximumWidth(380)
        self.p_cover.clicked.connect(lambda: self.show_section("photos"))
        h.addWidget(self.p_cover, 2)
        state = self.p_state = VK.Card()
        state.setObjectName("")
        state.lay.setContentsMargins(0, 4, 0, 4)
        h.addWidget(state, 5)
        hero.add(h)
        self.steps_row = UI.FlowLayout()        # si no caben en una línea, siguen debajo
        state.add(self.steps_row)
        self.p_summary = state.add(_label("", ""))
        self.p_next = state.add(_label("", ""))
        self.p_warn = state.add(VK.note("", "warn"))
        state.lay.addStretch(1)
        self.p_moments, first, lst = page.row("Los momentos", "", "Celebraciones", stretches=(4, 4, 1))
        page.fill()
        page._cards.setStretch(page._cards.count() - 1, 1)
        self.p_wall = self.p_moments.add(WC.Cards(color, self.thumbs, "Los momentos", empty="La cronología está vacía: aplica un perfil en «Evento» o "
                                                                                          "añade el primer momento en «Cronología»."), 1)
        self.p_wall.setToolTip("Doble clic: verlo en Cronología")
        self.p_wall.opened.connect(lambda mid: (self.show_section("timeline"), self.pick_moment(mid)))
        self.p_wall.menuAsked.connect(self._moment_menu)
        self.p_first = first
        self.p_empty = first.add(VK.Blank("celebration", "Tu próxima celebración", "Reúne la ficha del evento, la cronología, las personas y sus "
                                          "permisos; las fotos siguen en Events.", "Nueva celebración", self.new_project), 1)
        self.p_list = lst
        lst.setMinimumWidth(250)
        self.proj_list = QListWidget()
        self.proj_list.setObjectName("list")
        self.proj_list.setMinimumHeight(120)
        self.proj_list.itemDoubleClicked.connect(lambda it: self.open_project(it.data(Qt.UserRole)))
        lst.add(self.proj_list, 1)
        row = QHBoxLayout()
        b_open = VK.button("Abrir", "ghost", "open")
        b_open.clicked.connect(lambda: self.proj_list.currentItem() and
                               self.open_project(self.proj_list.currentItem().data(Qt.UserRole)))
        VK.needs(self.proj_list, b_open)
        row.addWidget(b_open)
        row.addStretch(1)
        lst.add(row)
        return page

    def _event_page(self) -> QWidget:
        page = VK.Page("Evento", "Tipo, perfil, fecha y cliente, y los lugares, contactos, equipo y servicios del día.")
        f = QFormLayout()
        self.e_type = QComboBox()
        for k, (label, _) in CM.TYPES.items():
            self.e_type.addItem(label, k)
        self.e_type.activated.connect(lambda _: self._set_field("type", self.e_type.currentData(), "Tipo"))
        prof = QHBoxLayout()
        self.e_profile = QComboBox()
        prof.addWidget(self.e_profile, 1)
        b_apply = VK.button("Aplicar perfil…", "ghost",
                            tip="Añade los momentos, servicios y fotos de grupo del perfil")
        b_apply.clicked.connect(self.apply_profile)
        b_save = VK.button("Guardar como perfil…", "ghost",
                           tip="Guarda la cronología, los servicios y las fotos de grupo de esta celebración como "
                               "un perfil propio para las siguientes")
        b_save.clicked.connect(self.save_as_profile)
        prof.addWidget(b_apply)
        prof.addWidget(b_save)
        drow = QHBoxLayout()
        self.e_date = QDateEdit()
        self.e_date.setCalendarPopup(True)
        self.e_date.setDisplayFormat("dd/MM/yyyy")
        self.e_date.dateChanged.connect(lambda d: self._set_field("date", d.toString("yyyy-MM-dd"), "Fecha",
                                                                  key="date"))
        self.e_nodate = QCheckBox("Aún sin fecha")
        self.e_nodate.toggled.connect(self._toggle_date)
        drow.addWidget(self.e_date)
        drow.addWidget(self.e_nodate)
        drow.addStretch(1)
        self.e_status = QComboBox()
        for k, label in CM.STATUSES.items():
            self.e_status.addItem(label, k)
        self.e_status.activated.connect(lambda _: self._set_field("status", self.e_status.currentData(), "Estado"))
        self.e_client = QLineEdit()
        self.e_client.setPlaceholderText("Nombre de quien contrata")
        self.e_client.editingFinished.connect(lambda: self._set_client("name", self.e_client.text().strip()))
        self.e_client_notes = QPlainTextEdit()
        self.e_client_notes.setPlaceholderText("Presupuesto, forma de contacto preferida, condiciones…")
        self.e_client_notes.textChanged.connect(lambda: self._set_client("notes", self.e_client_notes.toPlainText()))
        self.e_notes = QPlainTextEdit()
        self.e_notes.setPlaceholderText("Lo que hay que saber del evento")
        self.e_notes.textChanged.connect(lambda: self._set_field("notes", self.e_notes.toPlainText(), "Notas",
                                                                 key="notes", refresh=False))
        f.addRow("Tipo de celebración", self.e_type)
        f.addRow("Perfil", prof)
        f.addRow("Fecha", drow)
        f.addRow("Estado", self.e_status)
        f.addRow("Cliente", self.e_client)
        left, right = page.row("Ficha", "Notas", stretches=(3, 2))
        left.add(f)
        left.lay.addStretch(1)
        for text, w in (("Del cliente", self.e_client_notes), ("Del evento", self.e_notes)):
            w.setMinimumHeight(64)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
            w.setAccessibleName("Notas " + text[0].lower() + text[1:])
            right.add(_label(text, "muted"))
            right.add(w, 1)
        cols = {
            "places": ("Lugares", [("Lugar", _name), ("Dirección", lambda x: x["address"])]),
            "contacts": ("Contactos", [("Nombre", _name), ("Relación", lambda x: x["relation"]),
                                       ("Teléfono", lambda x: x["phone"]), ("Correo", lambda x: x["email"])]),
            "team": ("Equipo", [("Nombre", _name), ("Papel", lambda x: CM.TEAM_ROLES[x["role"]]),
                                ("Cámara", lambda x: x["camera"])]),
            "services": ("Servicios", [("Servicio", _name), ("Contratado", lambda x: "Sí" if x["included"] else "No")]),
        }
        items = list(cols.items())
        for pair in (items[:2], items[2:]):
            cards = page.row(*(title for _, (title, _) in pair))
            page._cards.setStretch(page._cards.count() - 1, 1)
            for card, (coll, (_, columns)) in zip(cards, pair):
                t = self._table(coll, "", columns, movable=coll != "places")
                t.setMinimumHeight(170)
                card.add(t, 1)
        page.fill()
        return page

    def _timeline_page(self) -> QWidget:
        page = VK.Page("Cronología", "Los momentos que hay que cubrir, ordenados por hora. La cronología de partida "
                                     "sale del perfil; cámbiala a tu manera. Los momentos sin hora van al final.")
        self.t_warn = page.add(VK.note("", "warn"))
        page.fill()
        card = page.card("", 1)
        row = QHBoxLayout()
        for status, text in (("hecho", "Marcar hecho"), ("pendiente", "Marcar pendiente"), ("omitido", "Omitir")):
            b = VK.button(text, "ghost")
            b.clicked.connect(lambda _=False, s=status: self._set_moment_status(s))
            row.addWidget(b)
        t = self._table("moments", "", [
            ("Hora", _time_span), ("Momento", _name), ("Tipo", lambda m: CM.MOMENT_KINDS[m["kind"]]),
            ("Lugar", lambda m: self._ref_name("places", m["place"])),
            ("Responsable", lambda m: self._ref_name("team", m["assignee"])),
            ("Personas", self._people_text),
            ("Foto", lambda m: CM.SHOTS[m["shot"]]), ("Prioridad", lambda m: CM.PRIORITIES[m["priority"]]),
            ("Estado", lambda m: CM.MOMENT_STATUS[m["status"]])], movable=True, add_text="Añadir momento",
            card=self._moment_card, thumbs=self.thumbs,
            empty="Aún no hay momentos. Añade el primero o aplica un perfil en «Evento».")
        t.cards.menuAsked.connect(self._moment_menu)
        t.head.insertLayout(0, row)
        VK.needs(t.t, row, when=lambda: bool(t.current()), tip=PICK_ROW)
        card.add(t, 1)
        return page

    def _people_page(self) -> QWidget:
        page = VK.Page("Personas", "Protagonistas, familia e invitados con su papel. Se asocian a mano a momentos, "
                                   "grupos y fotos de grupo; nada de reconocimiento de caras salvo que lo actives en "
                                   "Privacidad con el consentimiento de todos.")
        row = QHBoxLayout()
        self.f_query = QLineEdit()
        self.f_query.setPlaceholderText("Buscar por nombre u observaciones…")
        self.f_role = QComboBox()
        self.f_role.addItem("Todos los papeles", "")
        for k, label in CM.ROLES.items():
            self.f_role.addItem(label, k)
        self.f_group = QComboBox()
        self.f_query.textChanged.connect(lambda _: self._refresh_tables("participants"))
        for w in (self.f_role, self.f_group):
            w.currentIndexChanged.connect(lambda _: self._refresh_tables("participants"))
        row.addWidget(self.f_query, 2)
        row.addWidget(self.f_role, 1)
        row.addWidget(self.f_group, 1)
        left, right = page.row("", "En la celebración", stretches=(5, 2))
        page.fill()
        page._cards.setStretch(page._cards.count() - 1, 1)
        left.add(row)
        t = self._table("participants", "", [
            ("Nombre", _name), ("Papel", lambda p: CM.ROLES[p["role"]]), ("Menor", lambda p: "Sí" if p["minor"] else ""),
            ("Grupos", lambda p: ", ".join(g["name"] for g in CM.groups_of(self.doc, p["id"]))),
            ("Consentimiento", lambda p: CM.CONSENT_TEXT[CM.consent_state(p)])],
            rows=lambda: CM.find_people(self.doc, self.f_query.text(), self.f_role.currentData() or "",
                                        self.f_group.currentData() or ""), add_text="Añadir persona",
            card=self._person_card, empty="Aún no hay nadie con lo que buscas. Añade a la pareja, la familia y los invitados que importan.")
        left.add(t, 1)
        self.person_info = _label("Elige una persona para ver en qué momentos, grupos y fotos de grupo está.", "muted")
        self.person_info.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.person_face = right.add(WC.Cover(self.thumbs, VK.space_color(self.frame.ws), "Editar su ficha"))
        self.person_face.setFixedHeight(150)
        self.person_face.clicked.connect(lambda: self.edit_record("participants", t.current()))
        self.person_face.hide()
        right.add(self.person_info, 1)
        return page

    def _groups_page(self) -> QWidget:
        page = VK.Page("Grupos y fotos de grupo", "Los grupos (familias, amigos…) y la lista de fotos de grupo del "
                                                  "día. En cada foto salen las personas nombradas, las de sus grupos "
                                                  "y las que tienen los papeles marcados.")
        t = self._table("groups", "", [
            ("Grupo", _name), ("Tipo", lambda g: CM.GROUP_KINDS[g["kind"]]),
            ("Miembros", lambda g: self._names(g["members"]))], add_text="Añadir grupo", card=self._group_card,
            empty="Aún no hay grupos. Junta a cada familia o a los amigos para pedir sus fotos de una vez.")
        left, right = page.row("Grupos", "Fotos de grupo", stretches=(2, 3))
        page.fill()
        page._cards.setStretch(page._cards.count() - 1, 1)
        left.add(t, 1)
        t = self._table("group_shots", "", [
            ("Foto", _name), ("Salen", lambda f: ", ".join(p["name"] for p in CM.shot_people(self.doc, f)) or
                                                 ", ".join(CM.ROLES[r] for r in f["roles"])),
            ("Momento", lambda f: self._ref_name("moments", f["moment"])),
            ("Estado", lambda f: CM.SHOT_STATUS[f["status"]])], movable=True, add_text="Añadir foto de grupo",
            card=self._shot_card, thumbs=self.thumbs, empty="Aún no hay fotos de grupo apuntadas.")
        right.add(t, 1)
        return page

    def _privacy_page(self) -> QWidget:
        page = VK.Page("Privacidad y consentimientos",
                       "Todo queda en este equipo. Un «sí» de un menor solo cuenta si consta quién firma. Nada se "
                       "publica sin permiso y las fotos de nadie se usan para entrenar IA salvo que lo autorice "
                       "expresamente (por defecto, no).")
        b = page.primary("Editar consentimiento…", "lock")
        b.clicked.connect(lambda: self._edit_consent(self.pv_table.current()))
        b_cons = b
        f = QFormLayout()
        self.pv_faces = QCheckBox("Reconocimiento de caras en esta celebración")
        self.pv_faces.setToolTip("Apagado por defecto. Solo se puede activar si todas las personas registradas lo "
                                 "han aceptado. Todavía no agrupa a nadie: solo deja anotado que se puede.")
        self.pv_faces.clicked.connect(self._toggle_faces)
        self.pv_retention = QLineEdit()
        self.pv_retention.setPlaceholderText("AAAA-MM-DD")
        self.pv_retention.setMaximumWidth(150)
        self.pv_retention.setToolTip("Hasta cuándo se conservan los datos de las personas de esta celebración")
        self.pv_retention.editingFinished.connect(self._set_retention)
        self.pv_notes = QPlainTextEdit()
        self.pv_notes.setMaximumHeight(70)
        self.pv_notes.setPlaceholderText("Dónde están los documentos firmados, condiciones especiales…")
        self.pv_notes.textChanged.connect(self._set_privacy_notes)
        f.addRow(self.pv_faces)
        f.addRow("Conservar los datos hasta", self.pv_retention)
        f.addRow("Notas", self.pv_notes)
        left, right = page.row("Consentimientos", "Privacidad de esta celebración", stretches=(5, 3))
        page.fill()
        page._cards.setStretch(page._cards.count() - 1, 1)
        right.add(f)
        self.pv_summary = right.add(VK.note("", "warn"))
        right.lay.addStretch(1)
        yn = lambda p, k: CM.CONSENT[p["consent"][k]]  # noqa: E731
        self.pv_table = RecordTable(self, "participants", "", [
            ("Nombre", _name), ("Menor", lambda p: "Sí" if p["minor"] else ""), ("Imagen", lambda p: yn(p, "image")),
            ("Publicar", lambda p: yn(p, "publish")), ("Caras", lambda p: "Sí" if p["consent"]["faces"] else "No"),
            ("Firma", lambda p: p["consent"]["by"]), ("Fecha", lambda p: p["consent"]["date"]),
            ("Estado", lambda p: CM.CONSENT_TEXT[CM.consent_state(p)])], card=self._consent_card,
            empty="Aún no hay personas. Añádelas aquí o en «Personas».")
        self.pv_table.t.cellDoubleClicked.disconnect()
        self.pv_table.t.cellDoubleClicked.connect(
            lambda r, _c: self._edit_consent(self.pv_table.t.item(r, 0).data(Qt.UserRole)))
        self.tables.setdefault("participants", []).append(self.pv_table)
        VK.needs(self.pv_table.t, b_cons, when=lambda: bool(self.pv_table.current()),
                 tip="Elige antes una persona de la tabla")
        left.add(self.pv_table, 1)
        return page

    # ------------------------------------------------------------------ navegación
    def _go(self, key: str) -> None:
        self._float_lists()
        if key == "people" and not self.tables["participants"][0].current() and self.tables["participants"][0].t.rowCount():
            self.tables["participants"][0].t.selectRow(0)
        if key == "panel":
            self._refresh_panel()
        elif key == "selection":
            self.selection.reload()
        elif key == "gallery":
            self.gallery.reload()
        elif key == "album":
            self.album.reload()
        elif key == "delivery":
            self.final.reload()
        elif key == "photos":
            self.photos.reload()      # lo que se haya analizado en Events mientras tanto
        if key in ("panel", "event", "timeline", "people", "groups", "photos", "privacy"):
            self._refresh_strip()
            self._refresh_props()

    def show_section(self, key: str) -> None:
        self.frame.go(key if key in self.frame.keys() and not self.frame.is_locked(key) else "panel")

    # ------------------------------------------------------------------ proyectos
    def _profiles(self) -> dict:
        return CP.all_profiles(self.cfg)

    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("celebration/last", "")
        if last in {p["id"] for p in CS.list_projects(self.cfg)}:
            self.open_project(last)
        else:
            self._fill_projects()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("celebration/last", doc["id"])
        self._refresh_all()

    def new_project(self) -> None:
        self.save_now()
        dlg = NewProjectDialog(self, self._profiles())
        if dlg.exec() != QDialog.Accepted:
            return
        name, type_, date, profile = dlg.result_values()
        doc = CM.new_project(name, type_, date, profile)
        CS.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("event")

    def open_project(self, pid: str) -> None:
        if not pid:
            return
        self.save_now()
        try:
            doc = CS.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo abrir la celebración:\n{claro(e)}")
            return
        doc = CS.STORE.recover(self.cfg, pid, doc, lambda: self._ask(
            "Esta celebración tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?"))
        self._set_doc(doc)

    def open_path(self, path: str) -> bool:
        """Abrir un .pfcelebration (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc = CS.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        self.open_project(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir celebración", "", f"Celebraciones (*{CM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_project(self) -> None:
        if not self.doc:
            return
        self.save_now()
        self._set_doc(CS.duplicate(self.cfg, self.doc))

    def delete_project(self) -> None:
        if not self.doc:
            return
        r = self._ask(f"¿Mover «{self.doc['name']}» a la papelera de CELEBRATION STUDIO? "
                                 "Se puede recuperar desde el menú de celebraciones. Las fotos no se tocan.")
        if not r:
            return
        self.save_timer.stop()
        CS.save(self.cfg, self.doc, version=False)
        CS.delete(self.cfg, self.doc["id"])
        self.qs.remove("celebration/last")
        self._set_doc(None)
        self.show_section("panel")

    def restore_deleted(self) -> None:
        items = CS.deleted_projects(self.cfg)
        if not items:
            self._info("La papelera de CELEBRATION STUDIO está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar celebración", "Celebración eliminada:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            CS.restore_deleted(self.cfg, r["folder"])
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
                CS.snapshot(self.cfg, self.doc, label.strip())
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
                return
            if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
                self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = CS.versions(self.cfg, self.doc["id"])
        if not vs:
            self._info("Esta celebración todavía no tiene versiones guardadas.")
            return
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) + (f"  ·  {x['label']}" if x["label"]
                                                                                 else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        self.save_now()
        CS.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        doc = CS.restore_version(vs[names.index(choice)]["path"])
        doc["id"] = self.doc["id"]
        doc.update({k: self.doc[k] for k in CM.HAPPENED})        # lo enviado y lo entregado ya ha pasado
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
        past = {k: self.doc[k] for k in CM.HAPPENED}            # lo enviado y lo entregado ya ha pasado
        self.doc.clear()
        self.doc.update(CM.normalize(doc), **past)
        self.save_timer.start()
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            if self.saved_lbl.text().startswith("Cambios"):     # deshecho hasta lo guardado: ya no falta nada
                self.saved_lbl.setText("Guardado")
            return
        try:
            CS.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            CS.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        self.gallery.stop()
        self.album.stop()
        self.final.stop()
        self.selection.stop()
        self.thumbs.stop()
        self.save_now()

    # avisos y preguntas: métodos aparte para que las pruebas y el selftest los sustituyan sin ventanas modales
    def _info(self, text: str) -> None:
        QMessageBox.information(self, TITLE, text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    # ------------------------------------------------------------------ ficha del evento
    def _rename(self) -> None:
        if self.doc and self.name.text().strip() and self.name.text().strip() != self.doc["name"]:
            self.doc["name"] = self.name.text().strip()[:120]
            self._changed("Renombrar")
            self._refresh_panel()

    def _set_field(self, field: str, value, label: str, key: str | None = None, refresh: bool = True) -> None:
        if self._loading or not self.doc or self.doc[field] == value:
            return
        self.doc[field] = value
        self.doc.update(CM.normalize(self.doc))
        self._changed(label, key=key)
        if refresh:
            self._refresh_panel()

    def _toggle_date(self, no_date: bool) -> None:
        self.e_date.setEnabled(not no_date)
        if self._loading:
            return
        self._set_field("date", "" if no_date else self.e_date.date().toString("yyyy-MM-dd"), "Fecha")

    def _set_client(self, key: str, value: str) -> None:
        if self._loading or not self.doc or self.doc["client"][key] == value:
            return
        self.doc["client"][key] = value
        self._changed("Cliente", key="client-" + key)

    def apply_profile(self) -> None:
        if not self.doc:
            return
        prof = self._profiles().get(self.e_profile.currentData())
        if not prof:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Aplicar perfil")
        box.setText(f"Perfil «{prof['name']}»: {len(prof['moments'])} momentos, {len(prof['services'])} servicios y "
                    f"{len(prof['group_shots'])} fotos de grupo.")
        box.setInformativeText("Las personas, lugares y el equipo no se tocan en ningún caso.")
        add = box.addButton("Añadir lo que falta", QMessageBox.AcceptRole)
        rep = box.addButton("Sustituir cronología, servicios y fotos de grupo", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() not in (add, rep):
            return
        CM.apply_profile(self.doc, prof, replace=box.clickedButton() is rep)
        self._changed("Aplicar perfil")
        self._refresh_all()

    def save_as_profile(self) -> None:
        if not self.doc:
            return
        name, ok = QInputDialog.getText(self, "Guardar como perfil", "Nombre del perfil:",
                                        text=f"{CM.TYPES[self.doc['type']][0]} (mío)")
        if not ok or not name.strip():
            return
        pid = CM._key(name).replace(" ", "_")[:40] or "perfil"
        pid = "".join(c for c in pid if c.isalnum() or c in "_-") or "perfil"
        existing = self._profiles()
        if pid in existing and not self._ask(f"Ya hay un perfil «{existing[pid]['name']}». ¿Sustituirlo? (si era "
                                             "uno incluido, al borrar el tuyo vuelve el original)"):
            return
        CP.save_user(self.cfg, CP.from_project(self.doc, pid, name.strip()))
        self.doc["profile"] = pid
        self._changed("Guardar como perfil")
        self._refresh_event()

    # ------------------------------------------------------------------ fichas
    def _spec(self, coll: str) -> list:
        return SPEC[coll]

    def add_record(self, coll: str) -> None:
        if not self.doc:
            return
        defaults = {"places": {}, "moments": {"kind": "otro"}, "participants": {"role": self._default_role()}}
        values = defaults.get(coll, {})
        dlg = RecordDialog(self, f"Añadir {CM.LABELS[coll]}", self._spec(coll), values, self.doc,
                           note=self._note(coll))
        if dlg.exec() != QDialog.Accepted:
            return
        x = CM.add(self.doc, coll, **dlg.values())
        if coll == "participants" and self.f_group.currentData():   # con un grupo en el filtro, entra en él
            g = CM.item(self.doc, "groups", self.f_group.currentData())
            if g:
                g["members"].append(x["id"])
        self._changed(f"Añadir {CM.LABELS[coll]}")
        self._refresh_all(select={coll: x["id"]})

    def edit_record(self, coll: str, iid: str | None) -> None:
        x = CM.item(self.doc, coll, iid) if self.doc and iid else None
        if x is None:
            return
        dlg = RecordDialog(self, _name(x) or CM.LABELS[coll].capitalize(), self._spec(coll), x, self.doc,
                           note=self._note(coll))
        if dlg.exec() != QDialog.Accepted:
            return
        CM.update(self.doc, coll, iid, **dlg.values())
        self._changed(f"Editar {CM.LABELS[coll]}")
        self._refresh_all(select={coll: iid})

    def remove_record(self, coll: str, iid: str | None) -> None:
        x = CM.item(self.doc, coll, iid) if self.doc and iid else None
        if x is None:
            return
        extra = " Se quitará también de momentos, grupos y fotos de grupo." if coll in ("participants", "groups") \
            else ""
        if self._ask(f"¿Quitar «{_name(x)}»?{extra} Se puede deshacer.") is not True:
            return
        CM.remove(self.doc, coll, iid)
        self._changed(f"Quitar {CM.LABELS[coll]}")
        self._refresh_all()

    def move_record(self, coll: str, iid: str, step: int) -> None:
        if not self.doc:
            return
        if CM.move(self.doc, coll, iid, step):
            self._changed("Ordenar")
            self._refresh_all(select={coll: iid})
        elif coll == "moments":
            self._info("La cronología va por la hora: para mover este momento, cambia su hora en «Editar».")

    def _set_moment_status(self, status: str) -> None:
        t = self.tables["moments"][0]
        iid = t.current()
        if self.doc and iid:
            CM.update(self.doc, "moments", iid, status=status)
            self._changed("Estado del momento")
            self._refresh_all(select={"moments": iid})

    def _edit_consent(self, iid: str | None) -> None:
        p = CM.item(self.doc, "participants", iid) if self.doc and iid else None
        if p is None:
            return
        note = "Es menor de edad: el consentimiento solo cuenta si consta quién firma por él o ella." if p["minor"] \
            else ""
        dlg = RecordDialog(self, f"Consentimiento de {p['name']}", SPEC["consent"], p, self.doc, note=note)
        if dlg.exec() != QDialog.Accepted:
            return
        CM.update(self.doc, "participants", iid, consent=dlg.values()["consent"])
        if self.doc["privacy"]["face_recognition"] and not CM.can_enable_faces(self.doc)[0]:
            CM.set_face_recognition(self.doc, False)   # se retiró un consentimiento: se apaga
            self._info("El reconocimiento de caras se ha apagado: ya no lo han aceptado "
                                                 "todas las personas registradas.")
        self._changed("Consentimiento")
        self._refresh_all(select={"participants": iid})
        out = self.exposed()
        if out:
            self._info(self._exposed_text(out) + "\n\nEstá en «Galería» y «Entrega»: ponlas al día o quita el acceso.")

    def exposed(self) -> list[dict]:
        """Fotos que ya se han compartido y hoy no podrían salir (un permiso retirado después)."""
        d = self.doc
        if not d or not (d["galleries"] or any(e.get("sent") for e in d["deliverables"])):
            return []
        photos = CPH.collect(d)
        try:
            return CD.exposed(self.cfg, d, photos, CPH.assign(d, photos))
        except (OSError, ValueError):
            return []

    @staticmethod
    def _exposed_text(out: list[dict]) -> str:
        return "\n".join(f"La {x['what']} compartida tiene {len(x['rows'])} " + (
            "foto" if len(x["rows"]) == 1 else "fotos") + (" en las que puede salir" if x["doubt"] else " en las que sale") +
            " alguien sin permiso." for x in out)

    def _toggle_faces(self, on: bool) -> None:
        if not self.doc:
            return
        try:
            CM.set_face_recognition(self.doc, on)
        except ValueError as e:
            self.pv_faces.setChecked(False)
            self._info(claro(e))
            return
        self._changed("Reconocimiento de caras")
        self._refresh_privacy()

    def _set_retention(self) -> None:
        if self._loading or not self.doc:
            return
        v = CM._date(self.pv_retention.text())
        if self.pv_retention.text().strip() and not v:
            self.pv_retention.setText(self.doc["privacy"]["retention_until"])
            self._info("Escribe la fecha como AAAA-MM-DD (por ejemplo 2029-06-30).")
            return
        if v != self.doc["privacy"]["retention_until"]:
            self.doc["privacy"]["retention_until"] = v
            self._changed("Conservación de datos")

    def _set_privacy_notes(self) -> None:
        if self._loading or not self.doc:
            return
        self.doc["privacy"]["notes"] = self.pv_notes.toPlainText()
        self._changed("Notas de privacidad", key="privacy-notes")

    def _default_role(self) -> str:
        prof = self._profiles().get(self.doc["profile"]) if self.doc else None
        return prof["roles"][0] if prof and prof["roles"] else "invitados"

    def _note(self, coll: str) -> str:
        return {"participants": "Los datos de las personas solo se guardan en este equipo. El consentimiento se "
                                "edita en Privacidad.",
                "moments": "El responsable sale de Equipo y el lugar de Lugares (en Evento)."}.get(coll, "")

    # ------------------------------------------------------------------ textos
    def _ref_name(self, coll: str, iid: str) -> str:
        x = CM.item(self.doc, coll, iid) if self.doc and iid else None
        return _name(x) if x else ""

    def _names(self, ids: list, n: int = 4) -> str:
        names = [self._ref_name("participants", i) for i in ids]
        return ", ".join(names[:n]) + (f" y {len(names) - n} más" if len(names) > n else "")

    def _people_text(self, m: dict) -> str:
        bits = [self._names(m["people"], 3)] if m["people"] else []
        bits += [self._ref_name("groups", g) for g in m["groups"]]
        return ", ".join(b for b in bits if b)

    def selection_changed(self, coll: str) -> None:
        if coll == "participants":
            self._refresh_person_info()
        elif coll == "moments" and not self._loading:
            if self.strip.current() != self.current_moment():
                self.strip.set_current(self.current_moment())
            self._refresh_props()

    def _refresh_person_info(self) -> None:
        t = self.tables["participants"][0]
        p = CM.item(self.doc, "participants", t.current()) if self.doc and t.current() else None
        self.person_face.setVisible(p is not None)
        if p is not None:
            self.person_face.show_photo("", (p["name"],))
        if p is None:
            self.person_info.setText("Elige una persona para ver en qué momentos, grupos y fotos de grupo está.")
            return
        ms = CM.moments_of(self.doc, p["id"])
        gs = CM.groups_of(self.doc, p["id"])
        fs = [f for f in self.doc["group_shots"] if p in CM.shot_people(self.doc, f)]
        lines = [f"<b>{p['name']}</b> · {CM.ROLES[p['role']]}" + (" · menor" if p["minor"] else ""),
                 CM.CONSENT_TEXT[CM.consent_state(p)], ""]
        lines.append("<b>Momentos</b>: " + (", ".join(f"{m['start']} {m['name']}".strip() for m in ms) or "ninguno"))
        lines.append("<b>Grupos</b>: " + (", ".join(g["name"] for g in gs) or "ninguno"))
        lines.append("<b>Fotos de grupo</b>: " + (", ".join(f["title"] for f in fs) or "ninguna"))
        if p["notes"]:
            lines += ["", p["notes"]]
        self.person_info.setText("<br>".join(lines))

    # ------------------------------------------------------------------ refrescar
    def _refresh_tables(self, coll: str | None = None, select: dict | None = None) -> None:
        for c, ts in self.tables.items():
            if coll is None or c == coll:
                for t in ts:
                    t.refresh((select or {}).get(c))
        if coll in (None, "participants"):
            self._refresh_person_info()

    def _refresh_all(self, select: dict | None = None) -> None:
        self._loading = True
        try:
            has = self.doc is not None
            self.name.setEnabled(has)
            self.name.setText(self.doc["name"] if has else "")
            for key, _, _ in NAV[1:]:
                self.frame.set_enabled(key, has)   # sin celebración, solo el Panel
            self._refresh_event()
            self._refresh_groups_filter()
            self._refresh_privacy()
            self._refresh_tables(select=select)
            if self.frame.current() == "photos" or self.doc is None:
                self.photos.reload()
            if self.frame.current() in ("selection", "gallery", "album", "delivery") or self.doc is None:
                self.selection.last_out = None
                self.selection.reload()
            self._refresh_strip()
            self._refresh_props()
            self._refresh_panel()
            self._refresh_actions()
        finally:
            self._loading = False

    def _refresh_actions(self) -> None:
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))

    def _refresh_event(self) -> None:
        was, self._loading = self._loading, True
        try:
            d = self.doc
            self.e_profile.clear()
            for p in sorted(self._profiles().values(), key=lambda p: p["name"]):
                self.e_profile.addItem(p["name"] + ("  (propio)" if p.get("origin") == "propio" else ""), p["id"])
            if d is None:
                return
            self.e_type.setCurrentIndex(max(0, self.e_type.findData(d["type"])))
            self.e_profile.setCurrentIndex(max(0, self.e_profile.findData(d["profile"])))
            self.e_status.setCurrentIndex(max(0, self.e_status.findData(d["status"])))
            self.e_nodate.setChecked(not d["date"])
            self.e_date.setEnabled(bool(d["date"]))
            if d["date"]:
                self.e_date.setDate(QDate.fromString(d["date"], "yyyy-MM-dd"))
            if self.e_client.text() != d["client"]["name"]:
                self.e_client.setText(d["client"]["name"])
            if self.e_client_notes.toPlainText() != d["client"]["notes"]:
                self.e_client_notes.setPlainText(d["client"]["notes"])
            if self.e_notes.toPlainText() != d["notes"]:
                self.e_notes.setPlainText(d["notes"])
        finally:
            self._loading = was

    def _refresh_groups_filter(self) -> None:
        cur = self.f_group.currentData()
        self.f_group.blockSignals(True)
        self.f_group.clear()
        self.f_group.addItem("Todos los grupos", "")
        for g in self.doc["groups"] if self.doc else []:
            self.f_group.addItem(g["name"], g["id"])
        self.f_group.setCurrentIndex(max(0, self.f_group.findData(cur or "")))
        self.f_group.blockSignals(False)

    def _refresh_privacy(self) -> None:
        was, self._loading = self._loading, True
        try:
            d = self.doc
            for w in (self.pv_faces, self.pv_retention, self.pv_notes):
                w.setEnabled(d is not None)
            if d is None:
                self.pv_summary.setText("")
                return
            self.pv_faces.setChecked(d["privacy"]["face_recognition"])
            self.pv_retention.setText(d["privacy"]["retention_until"])
            if self.pv_notes.toPlainText() != d["privacy"]["notes"]:
                self.pv_notes.setPlainText(d["privacy"]["notes"])
            s = CM.summary(d)["consent"]
            bits = [f"{n} {CM.CONSENT_TEXT[k].lower()}" for k, n in s.items() if n and k != "ok"]
            self.pv_summary.setText(("No se pueden publicar fotos de: " + "; ".join(bits) + ".") if bits else
                                    ("Todas las personas registradas permiten publicar." if d["participants"] else ""))
        finally:
            self._loading = was

    def _refresh_panel(self) -> None:
        d = self.doc
        self.p_first.setVisible(d is None)
        self.b_new.setVisible(d is not None)
        self.p_hero.setVisible(d is not None)
        self.p_moments.setVisible(d is not None)
        for w in (self.p_summary, self.p_next, self.p_warn):
            w.setVisible(d is not None)
        VK.clear_layout(self.steps_row)
        if d is None:
            self.p_page.set_title("Celebration Studio", self.PANEL_SUB)
            self._fill_projects()
            return
        s = CM.summary(d)
        steps = CM.pipeline(d)
        left = CM.days_left(d)
        when = _date_text(d["date"]) + ("" if left is None else " · hoy" if left == 0 else
                                        f" · dentro de {left} días" if left > 0 else f" · hace {-left} días")
        place = d["places"][0]["name"] if d["places"] else "sin lugar"
        self.p_page.set_title(d["name"], f"{s['type']} · {when} · {place} · {s['status']}" +
                              (f" · cliente: {d['client']['name']}" if d["client"]["name"] else ""))
        for st in steps:
            lab = QPushButton(st["label"])
            lab.setObjectName(STEP_NAME[st["state"]])
            lab.setEnabled(st["state"] != "unavailable")
            section = STEP_SECTION.get(st["key"])
            if section:
                lab.setCursor(Qt.PointingHandCursor)
                lab.clicked.connect(lambda _=False, k=section: self.show_section(k))
            tip = {"unavailable": "Todavía no está en esta versión", "done": "Hecho",
                   "next": "Lo siguiente", "todo": "Pendiente"}[st["state"]]
            lab.setToolTip(tip + (f": {st['detail']}" if st["detail"] else ""))
            self.steps_row.addWidget(lab)
        self.p_summary.setText(
            f"{s['moments']} momentos ({s['moments_done']} hechos) · {s['participants']} personas "
            f"({s['minors']} {'menor' if s['minors'] == 1 else 'menores'}) · {s['groups']} grupos · {s['group_shots']} "
            f"fotos de grupo ({s['group_shots_done']} hechas)")
        nxt = CM.next_moments(d)
        do = next((x for x in steps if x["state"] == "next"), None)
        text = ("<b>Lo siguiente</b>: " + do["label"] + (f" · {do['detail'][0].lower() + do['detail'][1:]}" if do["detail"] else "")
                if do else "<b>Todo hecho</b>.")
        if left is None or left >= 0:                         # pasado el día, la cronología ya no manda
            text += "<br><b>El día del evento</b>: " + ("; ".join(
                f"{m['start'] or 'sin hora'} {m['name']}" for m in nxt) if nxt else "nada pendiente en la cronología")
        self.p_next.setText(text)
        warns = [CPH.lost_text(d)] if CPH.lost(d) else []
        if self.frame.current() == "panel":
            warns += self._exposed_text(self.exposed()).splitlines()
        for a, b in CM.overlaps(d):
            warns.append(f"{self._ref_name('team', a['assignee'])} tiene a la vez «{a['name']}» y «{b['name']}».")
        pend = s["consent"]["pending"] + s["consent"]["tutor"]
        if pend:
            warns.append(CM.count(pend, "persona") + " con el consentimiento pendiente.")
        self.p_warn.setText("\n".join(warns[:6]))
        self.t_warn.setText("\n".join(w for w in warns if "a la vez" in w))
        self.t_warn.setVisible(bool(self.t_warn.text()))
        self._fill_projects()

    def _fill_projects(self) -> None:
        self.proj_list.clear()
        for p in CS.list_projects(self.cfg):
            label = CM.TYPES.get(p.get("type"), ("",))[0]
            it = QListWidgetItem(f"{p['name']}\n{label} · {_date_text(p.get('date', ''))}" +
                                 ("  ·  cambios sin guardar" if p["recovery"] else ""))
            it.setData(Qt.UserRole, p["id"])
            self.proj_list.addItem(it)
            if self.doc and p["id"] == self.doc["id"]:
                self.proj_list.setCurrentItem(it)
        self.p_list.setVisible(self.proj_list.count() > 0)

    # ------------------------------------------------------------------ fichas con foto
    def _moment_card(self, m: dict) -> WC.Item:
        who = [self._ref_name("participants", i) for i in m["people"]] or [self._ref_name("groups", g) for g in m["groups"]]
        n = self._moment_photos.get(m["id"], 0)
        bits = [self._ref_name("places", m["place"]) or CM.MOMENT_KINDS[m["kind"]], self._ref_name("team", m["assignee"])]
        state = {"hecho": "Hecho", "omitido": "Omitido"}.get(m["status"], "")
        mark = " · ".join(x for x in (state, CM.count(n, "foto") if n else "", self._people_text(m)) if x)
        return WC.Item(m["id"], _name(m), " · ".join(x for x in bits if x), _time_span(m) if m["start"] else "Sin hora", self._moment_pic.get(m["id"], ""),
                       tuple(who), mark=mark or CM.SHOTS[m["shot"]], kind="ok" if m["status"] == "hecho" else "", dim=m["status"] == "omitido")

    def _person_card(self, p: dict) -> WC.Item:
        s = CM.consent_state(p)
        return WC.Item(p["id"], _name(p), CM.ROLES[p["role"]], "Menor" if p["minor"] else "", who=(p["name"],),
                       mark=CM.CONSENT_TEXT[s], kind="ok" if s == "ok" else "warn")

    def _consent_card(self, p: dict) -> WC.Item:
        c = self._person_card(p)
        k = p["consent"]
        c.note = f"Imagen: {CM.CONSENT[k['image']].lower()} · Publicar: {CM.CONSENT[k['publish']].lower()}"
        return c

    def _group_card(self, g: dict) -> WC.Item:
        return WC.Item(g["id"], _name(g), CM.GROUP_KINDS[g["kind"]] + f" · {CM.count(len(g['members']), 'persona')}",
                       who=tuple(self._ref_name("participants", i) for i in g["members"]), mark=self._names(g["members"]))

    def _shot_card(self, f: dict) -> WC.Item:
        who = [p["name"] for p in CM.shot_people(self.doc, f)]
        return WC.Item(f["id"], _name(f), ", ".join(who[:3]) + (f" y {len(who) - 3} más" if len(who) > 3 else "") if who else
                       ", ".join(CM.ROLES[r] for r in f["roles"]), self._ref_name("moments", f["moment"]), who=tuple(who),
                       mark=CM.SHOT_STATUS[f["status"]], kind="ok" if f["status"] == "hecha" else "")

    def _fill_panel_moments(self) -> None:
        d = self.doc
        ms = d["moments"] if d else []
        self.p_wall.fill([self._moment_card(m) for m in ms], self.current_moment())
        pic = next((self._moment_pic[m["id"]] for m in ms if self._moment_pic.get(m["id"])), "")
        self.p_cover.show_photo(pic, [p["name"] for p in d["participants"][:2]] if d else ())

