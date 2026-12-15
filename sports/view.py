"""SPORTS STUDIO: la ventana del espacio (Qt). Lógica en sports/model, roster, catalog y store.

Un club abierto cada vez (un archivo por club). Secciones de esta versión (fase 2 de docs/sports_studio_auditoria.md;
las demás del flujo se ven en la navegación, pero no se pulsan):
- Panel: los pasos del flujo con su estado real, próximos eventos, avisos (consentimientos pendientes, menores sin
  firma, dorsales repetidos) y la lista de clubes.
- Club: ficha, contacto, deportes y temporadas (la de arriba = la que se ve en Equipos, Deportistas y Eventos).
- Equipos y Deportistas: con la misma ficha y la misma tabla de CELEBRATION (`RecordDialog`, `RecordTable`);
  «Importar plantilla…» desde CSV/XLSX con vista previa (`roster.plan`) antes de aplicar.
- Eventos: partidos, pruebas o carreras y sus sesiones de Events («Importar fotos» copia y nunca borra; «Enlazar»;
  «Abrir en EVENTS» para analizar, revisar y exportar como siempre).
- Privacidad: consentimiento de cada deportista, reconocimiento de caras del club (apagado; solo con el sí de
  todos) y el registro.
"""
from __future__ import annotations

import datetime as dt
import os
import time

from PySide6.QtCore import QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressDialog,
                               QPushButton, QScrollArea, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QToolButton, QVBoxLayout, QWidget)

import flow_history as FH
import icons as I
import sports.catalog as SC
import sports.model as SM
import sports.roster as RO
import ui as UI
from celebration.view import SPEC as CEL_SPEC, RecordDialog, RecordTable, _btn, _label
from sports.store import STORE, duplicate, export_copy
from workspaces import photo_sessions as PS

APP = "PhootFlow"
TITLE = "SPORTS STUDIO"

QSS = """
QFrame#spBar { background: #06100C; border-bottom: 1px solid #14281F; }
QLineEdit#spName { background: transparent; border: none; font-size: 12pt; font-weight: 600; }
QLineEdit#spName:focus { background: #0D1C16; border-radius: 4px; }
QListWidget#spNav { background: #06100C; border: none; border-right: 1px solid #14281F; padding-top: 8px; }
QListWidget#spNav::item { padding: 9px 14px; color: #93A89E; }
QListWidget#spNav::item:selected { background: rgba(40, 200, 120, 0.14); color: #FFFFFF; border-left: 2px solid #2BD47F; }
QListWidget#spNav::item:disabled { color: #3F5249; }
QLabel#spTitle { font-size: 14pt; font-weight: 600; }
QLabel#spWarn { color: #F2C14E; }
QLabel#spEmpty { color: #7A8D84; font-size: 11pt; }
QLabel#spStep { border: 1px solid #14281F; border-radius: 10px; padding: 3px 10px; color: #93A89E; }
QLabel#spStep[state="done"] { color: #7FD6A4; border-color: #2B5A41; }
QLabel#spStep[state="next"] { color: #FFFFFF; border-color: #2BD47F; }
QLabel#spStep[state="unavailable"] { color: #3F5249; border-style: dashed; }
"""

# (clave, icono, texto, aviso si aún no existe)
NAV = (("panel", "sport", "Panel", ""), ("club", "info", "Club", ""), ("teams", "group", "Equipos", ""),
       ("athletes", "group", "Deportistas", ""), ("events", "events", "Eventos", ""),
       ("privacy", "lock", "Privacidad", ""),
       ("classify", "zap", "Clasificar", "Disciplina, dorsales y equipación de cada foto: llega en la fase 3"),
       ("finder", "search", "Buscar fotos", "Las fotos de un deportista: llega en la fase 4"),
       ("galleries", "cloud", "Galerías", "Galerías por partido, equipo y deportista: llegan en la fase 5"))
PAGES = [k for k, _i, _t, later in NAV if not later]
SESSION_COLS = ("Sesión", "Fotógrafo/a", "Fotos", "Analizadas", "Conservadas", "Exportadas", "Carpeta")


class ImportThread(QThread):
    """Copia en segundo plano (miles de RAW tardan minutos) con `photo_sessions.import_photos`: nunca mueve ni borra."""
    progress = Signal(int, int)

    def __init__(self, sources, dest):
        super().__init__()
        self.sources, self.dest = sources, dest
        self.report: dict | None = None
        self.error = ""
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            self.report = PS.import_photos(self.sources, self.dest, progress=lambda a, b: self.progress.emit(a, b),
                                           cancel=lambda: self._cancel)
        except OSError as e:
            self.error = str(e)


def _yes(v: bool) -> str:
    return "Sí" if v else ""


class ImportDialog(QDialog):
    """Importar una plantilla: qué columna es cada dato, a qué equipo van las filas sin equipo y qué va a pasar."""

    def __init__(self, parent, doc: dict, path: str, columns: list, rows: list, team: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Importar plantilla — " + os.path.basename(path))
        self.setMinimumWidth(560)
        self.doc, self.rows, self.plan = doc, rows, None
        v = QVBoxLayout(self)
        v.addWidget(_label(f"{len(rows)} fila(s). Revisa qué columna es cada dato; lo que no esté, «—». Nada cambia "
                           "hasta pulsar Aceptar. El consentimiento no se importa: se pide a cada familia y se anota "
                           "en la ficha.", "muted"))
        f = QFormLayout()
        guess = RO.guess_mapping(columns)
        self.cols: dict = {}
        for field, label in RO.FIELDS.items():
            c = QComboBox()
            c.addItem("—", "")
            for col in columns:
                c.addItem(col, col)
            c.setCurrentIndex(max(0, c.findData(guess.get(field, ""))))
            c.currentIndexChanged.connect(self._preview)
            self.cols[field] = c
            f.addRow(label, c)
        self.team = QComboBox()
        self.team.addItem("— (sin equipo)", "")
        for t in SM.teams_in(doc):
            self.team.addItem(t["name"], t["id"])
        self.team.setCurrentIndex(max(0, self.team.findData(team)))
        self.team.currentIndexChanged.connect(self._preview)
        f.addRow("Equipo de las filas sin equipo", self.team)
        v.addLayout(f)
        self.deact = QCheckBox("Marcar de baja a los que no vienen en la hoja (no se borra su ficha)")
        self.deact.toggled.connect(self._preview)
        v.addWidget(self.deact)
        self.out = _label("", "")
        v.addWidget(self.out)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        v.addWidget(self.bb)
        self._preview()

    def mapping(self) -> dict:
        return {f: c.currentData() for f, c in self.cols.items() if c.currentData()}

    def _preview(self) -> None:
        try:
            self.plan = RO.plan(self.doc, self.rows, self.mapping(), self.team.currentData() or "")
        except ValueError as e:
            self.plan = None
            self.out.setText(str(e))
            self.bb.button(QDialogButtonBox.Ok).setEnabled(False)
            return
        p, c = self.plan, self.plan["counts"]
        bits = [f"{c['new']} nuevo(s)", f"{c['update']} con cambios", f"{c['same']} igual(es)"]
        if p["new_teams"]:
            bits.append("equipos nuevos: " + ", ".join(p["new_teams"]))
        if p["skipped"]:
            bits.append(f"{p['skipped']} fila(s) sin nombre (se saltan)")
        if p["missing"]:
            bits.append(f"{len(p['missing'])} del equipo no vienen en la hoja" +
                        (" (se marcarán de baja)" if self.deact.isChecked() else ""))
        self.out.setText(" · ".join(bits))
        self.bb.button(QDialogButtonBox.Ok).setEnabled(bool(p["changes"]) or bool(p["missing"] and
                                                                                    self.deact.isChecked()))


class SportsView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.setStyleSheet(QSS)
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self._stats: dict = {}            # id de sesión -> estadísticas de Events
        self._thread: ImportThread | None = None
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.sports = SC.names(cfg_dir)
        self.spec = self._make_spec()

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._topbar())
        split = QSplitter(Qt.Horizontal)
        self.nav = QListWidget()
        self.nav.setObjectName("spNav")
        self.nav.setIconSize(QSize(18, 18))
        for _k, icon, text, later in NAV:
            it = QListWidgetItem(I.icon(icon, 18), text)
            if later:
                it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
                it.setToolTip(later)
            self.nav.addItem(it)
        self.nav.setFixedWidth(190)
        self.pages = QStackedWidget()
        self.tables: dict = {}
        for build in (self._panel_page, self._club_page, self._teams_page, self._athletes_page, self._events_page,
                      self._privacy_page):
            self.pages.addWidget(build())
        self.nav.currentRowChanged.connect(self._go)
        split.addWidget(self.nav)
        split.addWidget(self.pages)
        split.setStretchFactor(1, 1)
        v.addWidget(split, 1)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.nav.setCurrentRow(0)
        self._refresh_all()
        QTimer.singleShot(0, self._open_last)

    # avisos y preguntas: métodos aparte para que las pruebas los sustituyan sin ventanas modales
    def _info(self, text: str) -> None:
        QMessageBox.information(self, TITLE, text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    def _make_spec(self) -> dict:
        cats = {"": "—", **SC.categories()}
        sports = {"": "—", **self.sports}
        return {
            "seasons": [("name", "Temporada (p. ej. 2026/27)", "text"), ("start", "Empieza (AAAA-MM-DD)", "date"),
                        ("end", "Termina (AAAA-MM-DD)", "date"), ("notes", "Notas", "long")],
            "teams": [("name", "Nombre", "text"), ("sport", "Deporte", "choice", sports),
                      ("category", "Categoría", "choice", cats), ("gender", "Género", "choice", SM.GENDERS),
                      ("season", "Temporada", "ref", "seasons"), ("colors", "Colores de la equipación", "text"),
                      ("coach", "Entrenador/a", "text"), ("notes", "Notas", "long")],
            "athletes": [("name", "Nombre y apellidos", "text"), ("number", "Dorsal", "text"),
                         ("position", "Posición", "text"), ("teams", "Equipos", "refs", "teams"),
                         ("birth_year", "Año de nacimiento", "text"), ("minor", "Menor de edad", "bool"),
                         ("guardian", "Madre, padre o tutor", "text"), ("external_id", "Licencia o id", "text"),
                         ("active", "Sigue en el club", "bool"), ("notes", "Observaciones", "long")],
            "events": [("name", "Nombre (vacío = equipos y rival)", "text"), ("kind", "Tipo", "choice", SM.EVENT_KINDS),
                       ("date", "Fecha (AAAA-MM-DD)", "date"), ("time", "Hora (HH:MM)", "time"),
                       ("teams", "Equipos del club", "refs", "teams"), ("rival", "Rival", "text"),
                       ("home", "En casa", "bool"), ("place", "Lugar", "text"), ("competition", "Competición", "text"),
                       ("round", "Jornada o ronda", "text"), ("sport", "Deporte", "choice", sports),
                       ("status", "Estado", "choice", SM.EVENT_STATUS), ("score", "Resultado", "text"),
                       ("season", "Temporada", "ref", "seasons"), ("notes", "Notas", "long")],
            "consent": CEL_SPEC["consent"],
        }

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("spBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(6)
        b = UI.icon_button("folder", "Clubes: nuevo, abrir, copiar a otro PC, versiones, eliminar")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nuevo club", self.new_club)
        m.addAction(I.icon("open", 16), "Abrir un archivo de club…", self.open_file)
        m.addAction(I.icon("save", 16), "Guardar una copia para otro PC…", self.export_file)
        m.addAction("Nuevo club con la misma estructura (sin deportistas)", self.duplicate_club)
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        m.addAction(I.icon("trash", 16), "Eliminar este club (a la papelera)", self.delete_club)
        m.addAction("Recuperar un club eliminado…", self.restore_deleted)
        b.setMenu(m)
        b.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        h.addWidget(b)
        self.name = QLineEdit()
        self.name.setObjectName("spName")
        self.name.setMinimumWidth(260)
        self.name.setToolTip("Nombre del club")
        self.name.editingFinished.connect(self._rename)
        h.addWidget(self.name)
        h.addWidget(_label("Temporada", "faint"))
        self.season = QComboBox()
        self.season.setMinimumWidth(110)
        self.season.setToolTip("La temporada que se ve en Equipos, Deportistas y Eventos")
        self.season.currentIndexChanged.connect(self._season_changed)
        h.addWidget(self.season)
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

    @staticmethod
    def _scroll(inner: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(inner)
        return sc

    def _panel_page(self) -> QWidget:
        page = QWidget()
        g = QHBoxLayout(page)
        g.setContentsMargins(24, 20, 24, 20)
        g.setSpacing(28)
        left = QVBoxLayout()
        self.p_title = _label("", "spTitle")
        left.addWidget(self.p_title)
        self.p_meta = _label("", "muted")
        left.addWidget(self.p_meta)
        self.steps_row = QHBoxLayout()
        self.steps_row.setSpacing(6)
        left.addLayout(self.steps_row)
        self.p_next = _label("", "")
        left.addWidget(self.p_next)
        self.p_warn = _label("", "spWarn")
        left.addWidget(self.p_warn)
        self.p_actions = QWidget()
        row = QHBoxLayout(self.p_actions)
        row.setContentsMargins(0, 10, 0, 0)
        for text, kind, icon, fn in (("  Añadir un evento", "primary", "plus", lambda: self.add_record("events")),
                                     ("  Importar plantilla…", "ghost", "down", self.import_roster),
                                     ("  Equipos", "ghost", "group", lambda: self.show_section("teams"))):
            b = _btn(text, kind, icon)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        left.addWidget(self.p_actions)
        self.p_empty = QWidget()
        ev = QVBoxLayout(self.p_empty)
        ev.setContentsMargins(0, 12, 0, 0)
        ev.addWidget(_label("Todavía no hay ningún club abierto. Cada club es un archivo propio con sus temporadas, "
                            "equipos, deportistas (con su consentimiento) y eventos; los datos de clubes distintos no "
                            "se mezclan y el archivo se puede llevar a otro PC. Las fotos se analizan, revisan y "
                            "exportan en EVENTS, como siempre; aquí se organizan.", "spEmpty"))
        b_new = _btn("  Nuevo club", "primary", "plus")
        b_new.clicked.connect(self.new_club)
        ev.addWidget(b_new, 0, Qt.AlignLeft)
        left.addWidget(self.p_empty)
        left.addStretch(1)
        g.addLayout(left, 3)

        right = QVBoxLayout()
        right.addWidget(_label("CLUBES", "blockTitle"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por nombre, ciudad, tipo o temporada")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self._fill_clubs())
        right.addWidget(self.search)
        self.club_list = QListWidget()
        self.club_list.setObjectName("list")
        self.club_list.itemDoubleClicked.connect(lambda it: self.open_club(it.data(Qt.UserRole)))
        right.addWidget(self.club_list, 1)
        row = QHBoxLayout()
        b_open = _btn("Abrir", "ghost", "open")
        b_open.clicked.connect(lambda: self.club_list.currentItem() and
                               self.open_club(self.club_list.currentItem().data(Qt.UserRole)))
        b_new2 = _btn("Nuevo", "ghost", "plus")
        b_new2.clicked.connect(self.new_club)
        row.addWidget(b_open)
        row.addWidget(b_new2)
        row.addStretch(1)
        right.addLayout(row)
        g.addLayout(right, 2)
        return page

    def _club_page(self) -> QWidget:
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(24, 20, 24, 20)
        v.addWidget(_label("FICHA DEL CLUB", "blockTitle"))
        f = QFormLayout()
        self.kind = QComboBox()
        for k, text in SM.ORG_KINDS.items():
            self.kind.addItem(text, k)
        self.kind.currentIndexChanged.connect(lambda _: self._set("kind", self.kind.currentData(), "Cambiar el tipo"))
        f.addRow("Tipo", self.kind)
        self.fields: dict = {}
        for key, label in (("city", "Ciudad"), ("colors", "Colores"), ("contact.name", "Contacto"),
                           ("contact.phone", "Teléfono"), ("contact.email", "Correo")):
            w = QLineEdit()
            w.editingFinished.connect(lambda k=key, w=w: self._set(k, w.text().strip(), "Cambiar la ficha"))
            self.fields[key] = w
            f.addRow(label, w)
        self.sports_box = RecordDialog._checklist(list(self.sports.items()), [])
        self.sports_box.list.itemChanged.connect(self._sports_changed)
        f.addRow("Deportes", self.sports_box)
        self.notes = QPlainTextEdit()
        self.notes.setMaximumHeight(110)
        self.notes.textChanged.connect(lambda: self._set("notes", self.notes.toPlainText(), "Notas", "notes"))
        f.addRow("Notas", self.notes)
        v.addLayout(f)
        t = RecordTable(self, "seasons", "Temporadas", [
            ("Temporada", lambda s: s["name"]), ("Empieza", lambda s: s["start"]), ("Termina", lambda s: s["end"]),
            ("Equipos", lambda s: sum(1 for x in self.doc["teams"] if x["season"] == s["id"])),
            ("Eventos", lambda s: sum(1 for x in self.doc["events"] if x["season"] == s["id"]))], add_text="Nueva")
        t.setMinimumHeight(180)
        self.tables["seasons"] = t
        v.addWidget(t)
        v.addStretch(1)
        return self._scroll(inner)

    def _teams_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        t = RecordTable(self, "teams", "Equipos de la temporada", [
            ("Equipo", lambda x: x["name"]), ("Deporte", lambda x: self.sports.get(x["sport"], x["sport"])),
            ("Categoría", lambda x: SC.categories().get(x["category"], "")),
            ("Género", lambda x: SM.GENDERS[x["gender"]] if x["gender"] else ""),
            ("Deportistas", lambda x: len(SM.athletes_of(self.doc, x["id"], active_only=True))),
            ("Entrenador/a", lambda x: x["coach"]), ("Colores", lambda x: x["colors"])],
            rows=lambda: SM.teams_in(self.doc), add_text="Añadir equipo")
        self.tables["teams"] = t
        v.addWidget(t, 1)
        row = QHBoxLayout()
        b = _btn("  Ver sus deportistas", "ghost", "group")
        b.clicked.connect(self._team_athletes)
        row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        return page

    def _athletes_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        row = QHBoxLayout()
        self.f_team = QComboBox()
        self.f_team.currentIndexChanged.connect(lambda _: self.tables["athletes"].refresh())
        row.addWidget(self.f_team)
        self.f_text = QLineEdit()
        self.f_text.setPlaceholderText("Buscar por nombre, dorsal, posición o licencia")
        self.f_text.setClearButtonEnabled(True)
        self.f_text.textChanged.connect(lambda _: self.tables["athletes"].refresh())
        row.addWidget(self.f_text, 1)
        self.f_inactive = QCheckBox("Ver las bajas")
        self.f_inactive.toggled.connect(lambda _: self.tables["athletes"].refresh())
        row.addWidget(self.f_inactive)
        b_imp = _btn("  Importar plantilla…", "primary", "down", "CSV o Excel: vista previa antes de aplicar")
        b_imp.clicked.connect(self.import_roster)
        row.addWidget(b_imp)
        v.addLayout(row)
        t = RecordTable(self, "athletes", "Deportistas", [
            ("Nombre", lambda a: a["name"] + ("" if a["active"] else "  (baja)")), ("Dorsal", lambda a: a["number"]),
            ("Posición", lambda a: a["position"]),
            ("Equipos", lambda a: ", ".join(x["name"] for x in self.doc["teams"] if x["id"] in a["teams"])),
            ("Menor", lambda a: _yes(a["minor"])), ("Consentimiento", lambda a: SM.CONSENT_TEXT[SM.consent_state(a)])],
            rows=self._athlete_rows, add_text="Añadir deportista")
        self.tables["athletes"] = t
        v.addWidget(t, 1)
        row = QHBoxLayout()
        b = _btn("  Consentimiento…", "ghost", "lock")
        b.clicked.connect(lambda: self.edit_consent(t.current()))
        row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        return page

    def _events_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        t = RecordTable(self, "events", "Eventos de la temporada", [
            ("Evento", lambda e: SM.event_title(self.doc, e)), ("Tipo", lambda e: SM.EVENT_KINDS[e["kind"]]),
            ("Fecha", lambda e: (e["date"] + " " + e["time"]).strip()), ("Lugar", lambda e: e["place"]),
            ("Competición", lambda e: " · ".join(x for x in (e["competition"], e["round"]) if x)),
            ("Estado", lambda e: SM.EVENT_STATUS[e["status"]] + (f"  {e['score']}" if e["score"] else "")),
            ("Sesiones", lambda e: len(e["sessions"]))], rows=lambda: SM.events_in(self.doc),
            add_text="Añadir evento")
        self.tables["events"] = t
        v.addWidget(t, 2)
        self.s_title = _label("SESIONES DE FOTOS", "blockTitle")
        v.addWidget(self.s_title)
        self.t_sess = QTableWidget(0, len(SESSION_COLS))
        self.t_sess.setHorizontalHeaderLabels(SESSION_COLS)
        self.t_sess.verticalHeader().setVisible(False)
        self.t_sess.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_sess.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t_sess.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_sess.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.t_sess.cellDoubleClicked.connect(lambda *_: self.open_in_events())
        v.addWidget(self.t_sess, 1)
        row = QHBoxLayout()
        self.sess_btns = []
        for text, kind, icon, fn, tip in (
                ("  Importar fotos…", "primary", "down", self.import_photos,
                 "Copia las fotos de una tarjeta o carpeta a una carpeta nueva del evento (no borra nada)"),
                ("  Enlazar una sesión…", "ghost", "folder", self.link_session,
                 "Añade una carpeta de sesión que ya tienes (no se copia ni se toca)"),
                ("  Abrir en EVENTS", "ghost", "open", self.open_in_events, "Analizar, revisar y exportar"),
                ("  Mostrar la carpeta", "ghost", "folder", self.reveal_session, ""),
                ("  Quitar del evento", "ghost", "trash", self.unlink_session, "Las fotos no se tocan")):
            b = _btn(text, kind, icon, tip)
            b.clicked.connect(fn)
            row.addWidget(b)
            self.sess_btns.append(b)
        row.addStretch(1)
        v.addLayout(row)
        return page

    def _privacy_page(self) -> QWidget:
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(24, 20, 24, 20)
        v.addWidget(_label("RECONOCIMIENTO DE CARAS", "blockTitle"))
        v.addWidget(_label("Apagado por defecto. En este club solo se puede encender si todos los deportistas lo han "
                           "aceptado (en los menores, constando quién firma), y además hace falta el interruptor "
                           "general de PhootFlow (⚙ › Privacidad en EVENTS). Si alguien retira su sí, se apaga solo. "
                           "Las fotos de menores nunca se usan para entrenar IA.", "muted"))
        self.c_faces = QCheckBox("Usar el reconocimiento de caras con este club")
        self.c_faces.toggled.connect(self._faces_toggled)
        v.addWidget(self.c_faces)
        self.pr_state = _label("", "spWarn")
        v.addWidget(self.pr_state)
        t = RecordTable(self, "consent", "Consentimientos", [
            ("Deportista", lambda a: a["name"]), ("Menor", lambda a: _yes(a["minor"])),
            ("Imagen", lambda a: SM.CONSENT[a["consent"]["image"]]),
            ("Publicar", lambda a: SM.CONSENT[a["consent"]["publish"]]),
            ("Caras", lambda a: _yes(a["consent"]["faces"])), ("Firma", lambda a: a["consent"]["by"]),
            ("Estado", lambda a: SM.CONSENT_TEXT[SM.consent_state(a)])],
            rows=lambda: [a for a in SM.athletes_of(self.doc) if a["active"]], add_text="Añadir deportista")
        t.b_add.hide()
        t.b_del.hide()
        t.setMinimumHeight(260)
        self.tables["consent"] = t
        v.addWidget(t)
        v.addWidget(_label("REGISTRO", "blockTitle"))
        v.addWidget(_label("Lo que cambia los datos personales o las fotos del club (consentimientos, plantillas, "
                           "sesiones, caras). Solo se añade; viaja con el archivo del club.", "muted"))
        self.log_list = QListWidget()
        self.log_list.setMinimumHeight(160)
        v.addWidget(self.log_list)
        v.addStretch(1)
        return self._scroll(inner)

    # ------------------------------------------------------------------ navegación
    def _go(self, row: int) -> None:
        if row < 0 or row >= self.pages.count():
            return
        self.pages.setCurrentIndex(row)
        if PAGES[row] in ("panel", "events"):
            self._refresh_stats()

    def show_section(self, key: str) -> None:
        self.nav.setCurrentRow(PAGES.index(key) if key in PAGES else 0)

    def _athlete_rows(self) -> list:
        if not self.doc:
            return []
        rows = SM.find_athletes(self.doc, self.f_text.text(), self.f_team.currentData() or None)
        return rows if self.f_inactive.isChecked() else [a for a in rows if a["active"]]

    def _team_athletes(self) -> None:
        iid = self.tables["teams"].current()
        if iid:
            self.f_team.setCurrentIndex(max(0, self.f_team.findData(iid)))
            self.show_section("athletes")

    # ------------------------------------------------------------------ clubes
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("sports/last", "")
        if last in {p["id"] for p in STORE.list_projects(self.cfg)}:
            self.open_club(last)
        else:
            self._fill_clubs()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("sports/last", doc["id"])
        self._stats = {}
        self._refresh_stats(redraw=False)
        self._refresh_all()

    def new_club(self) -> None:
        self.save_now()
        name, ok = QInputDialog.getText(self, "Nuevo club", "Nombre del club u organización:", text="Club sin nombre")
        if not ok:
            return
        kinds = list(SM.ORG_KINDS.values())
        kind, ok = QInputDialog.getItem(self, "Nuevo club", "¿Qué es?", kinds, 0, False)
        if not ok:
            return
        self.create_club(name.strip() or "Club sin nombre", list(SM.ORG_KINDS)[kinds.index(kind)])

    def create_club(self, name: str, kind: str = "club", sports: list | None = None) -> dict:
        doc = SM.new_club(name, kind, sports)
        STORE.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("club")
        return doc

    def open_club(self, pid: str) -> None:
        if not pid:
            return
        self.save_now()
        try:
            doc = STORE.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir el club:\n{e}")
            return
        rec = STORE.recovery(self.cfg, pid)
        if rec is not None:
            if self._ask("Este club tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
                         "¿Recuperarlos?"):
                doc = rec
            STORE.discard_recovery(self.cfg, pid)
        self._set_doc(doc)
        if rec is not None and doc is rec:
            self._changed("Recuperar cambios")

    def open_path(self, path: str) -> bool:
        """Abrir un .pfsports (doble clic o «Abrir un archivo»). Si no está en la biblioteca se copia a ella."""
        try:
            doc = STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir el archivo:\n{e}")
            return False
        self.open_club(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir club", "", f"Clubes de SPORTS STUDIO (*{SM.EXT})")
        if p:
            self.open_path(p)

    def export_file(self) -> None:
        if not self.doc:
            return
        self.save_now()
        p, _ = QFileDialog.getSaveFileName(self, "Guardar una copia del club", self.doc["name"] + SM.EXT,
                                           f"Clubes de SPORTS STUDIO (*{SM.EXT})")
        if p:
            try:
                export_copy(self.doc, p)
            except OSError as e:
                self._info(f"No se pudo guardar la copia:\n{e}")
                return
            self._info("Copia guardada. Lleva datos personales y consentimientos: guárdala en un sitio seguro. En "
                       "el otro PC se abre con doble clic. Las fotos no van dentro: están en sus carpetas.")

    def duplicate_club(self) -> None:
        if not self.doc:
            return
        self.save_now()
        self._set_doc(duplicate(self.cfg, self.doc))

    def delete_club(self) -> None:
        if not self.doc:
            return
        if not self._ask(f"¿Mover «{self.doc['name']}» a la papelera de SPORTS STUDIO? Se puede recuperar desde el "
                         "menú de clubes. Las fotos de sus eventos no se tocan."):
            return
        self.save_timer.stop()
        STORE.save(self.cfg, self.doc, version=False)
        STORE.delete(self.cfg, self.doc["id"])
        self.qs.remove("sports/last")
        self._set_doc(None)
        self.show_section("panel")

    def restore_deleted(self) -> None:
        items = STORE.deleted_projects(self.cfg)
        if not items:
            self._info("La papelera de SPORTS STUDIO está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar club", "Club eliminado:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            STORE.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            self._info(str(e))
            return
        self.open_club(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            STORE.snapshot(self.cfg, self.doc, label.strip())
            self.saved_lbl.setText("Versión guardada")

    def open_versions(self) -> None:
        if not self.doc:
            return
        vs = STORE.versions(self.cfg, self.doc["id"])
        if not vs:
            self._info("Este club todavía no tiene versiones guardadas.")
            return
        names = [time.strftime("%d/%m/%Y %H:%M", time.localtime(x["when"])) + (f"  ·  {x['label']}" if x["label"]
                                                                                 else "") for x in vs]
        choice, ok = QInputDialog.getItem(self, "Volver a una versión", "Versión:", names, 0, False)
        if not ok:
            return
        self.save_now()
        STORE.snapshot(self.cfg, self.doc, "Antes de volver a una versión")
        doc = STORE.restore_version(vs[names.index(choice)]["path"])
        doc["id"] = self.doc["id"]
        doc["log"] = self.doc["log"]            # el registro no vuelve atrás
        SM.log(doc, "version", "Vuelta a una versión del " + names[names.index(choice)])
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
        self.doc.update(SM.normalize(doc))
        self.save_timer.start()
        self._refresh_stats(redraw=False)
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            return
        try:
            STORE.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            STORE.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {e}")

    def shutdown(self) -> None:
        if self._thread is not None:
            self._thread.cancel()
            self._thread.wait(5000)
        self.save_now()

    # ------------------------------------------------------------------ ficha del club
    def _rename(self) -> None:
        if self.doc and self.name.text().strip() and self.name.text().strip() != self.doc["name"]:
            self._set("name", self.name.text().strip(), "Cambiar el nombre")

    def _set(self, path: str, value, label: str, key: str | None = None) -> None:
        if self._loading or self.doc is None:
            return
        *parents, last = path.split(".")
        target = self.doc
        for p in parents:
            target = target[p]
        if target.get(last) == value:
            return
        target[last] = value
        clean = SM.normalize(self.doc)
        self.doc.clear()
        self.doc.update(clean)
        self._changed(label, key or path)
        if path != "notes":
            self._refresh_panel()
            self._fill_clubs()

    def _sports_changed(self, _it=None) -> None:
        lst = self.sports_box.list
        self._set("sports", [lst.item(i).data(Qt.UserRole) for i in range(lst.count())
                             if lst.item(i).checkState() == Qt.Checked], "Cambiar los deportes")

    def _season_changed(self, _i: int) -> None:
        sid = self.season.currentData()
        if self._loading or self.doc is None or not sid or sid == self.doc["current"]:
            return
        self.doc["current"] = sid
        self._changed("Cambiar de temporada")
        self._refresh_all()

    # ------------------------------------------------------------------ fichas (RecordTable las llama)
    def _note(self, coll: str) -> str:
        if coll == "athletes":
            return ("Si es menor de edad, su consentimiento solo cuenta cuando consta quién firma por él o ella. El "
                    "consentimiento se anota con «Consentimiento…».")
        if coll == "events":
            return "Las fotos se añaden luego: «Importar fotos» o «Enlazar una sesión» con el evento elegido."
        return ""

    def add_record(self, coll: str) -> None:
        if not self.doc or coll == "consent":
            return
        values = {}
        if coll == "athletes":
            values = {"active": True, "teams": [self.f_team.currentData()] if self.f_team.currentData() else []}
        elif coll in ("teams", "events"):
            values = {"season": self.doc["current"], "sport": self.doc["sports"][0] if self.doc["sports"] else "",
                      "home": True}
        dlg = RecordDialog(self, f"Añadir {SM.LABELS[coll]}", self.spec[coll], values, self.doc, note=self._note(coll))
        if dlg.exec() != QDialog.Accepted:
            return
        x = SM.add(self.doc, coll, **dlg.values())
        self._changed(f"Añadir {SM.LABELS[coll]}")
        self._refresh_all(select={coll: x["id"]})

    def edit_record(self, coll: str, iid: str | None) -> None:
        if coll == "consent":
            self.edit_consent(iid)
            return
        x = SM.item(self.doc, coll, iid) if self.doc and iid else None
        if x is None:
            return
        title = SM.event_title(self.doc, x) if coll == "events" else x["name"]
        dlg = RecordDialog(self, title, self.spec[coll], dict(x, birth_year=str(x.get("birth_year") or ""))
                           if coll == "athletes" else x, self.doc, note=self._note(coll))
        if dlg.exec() != QDialog.Accepted:
            return
        SM.update(self.doc, coll, iid, **dlg.values())
        self._changed(f"Editar {SM.LABELS[coll]}")
        self._refresh_all(select={coll: iid})

    def remove_record(self, coll: str, iid: str | None) -> None:
        x = SM.item(self.doc, coll, iid) if self.doc and iid and coll != "consent" else None
        if x is None:
            return
        extra = {"teams": " Sus deportistas siguen en el club.",
                 "seasons": " Sus equipos y eventos se quedan sin temporada (no se borran).",
                 "events": " Las fotos de sus sesiones no se tocan.",
                 "athletes": " Si solo deja el club, mejor desmarca «Sigue en el club»: se conserva su "
                             "consentimiento."}.get(coll, "")
        name = SM.event_title(self.doc, x) if coll == "events" else x["name"]
        if not self._ask(f"¿Quitar «{name}»?{extra} Se puede deshacer."):
            return
        SM.remove(self.doc, coll, iid)
        self._changed(f"Quitar {SM.LABELS[coll]}")
        self._refresh_all()

    def move_record(self, coll: str, iid: str, step: int) -> None:
        pass

    def selection_changed(self, coll: str) -> None:
        if coll == "events":
            self._refresh_sessions()

    def edit_consent(self, iid: str | None) -> None:
        a = SM.item(self.doc, "athletes", iid) if self.doc and iid else None
        if a is None:
            return
        note = "Es menor de edad: el consentimiento solo cuenta si consta quién firma por él o ella." if a["minor"] \
            else ""
        values = dict(a, consent=dict(a["consent"], by=a["consent"]["by"] or (a["guardian"] if a["minor"] else "")))
        dlg = RecordDialog(self, f"Consentimiento de {a['name']}", self.spec["consent"], values, self.doc, note=note)
        if dlg.exec() != QDialog.Accepted:
            return
        was = self.doc["privacy"]["face_recognition"]
        SM.update(self.doc, "athletes", iid, consent=dlg.values()["consent"])
        if was and not self.doc["privacy"]["face_recognition"]:
            self._info("El reconocimiento de caras se ha apagado: ya no lo han aceptado todos los deportistas.")
        self._changed("Consentimiento")
        self._refresh_all(select={"athletes": iid, "consent": iid})

    def _faces_toggled(self, on: bool) -> None:
        if self._loading or self.doc is None or on == self.doc["privacy"]["face_recognition"]:
            return
        try:
            SM.set_face_recognition(self.doc, on)
        except ValueError as e:
            self._info(str(e))
            self._refresh_privacy()
            return
        self._changed("Reconocimiento de caras")
        self._refresh_privacy()

    # ------------------------------------------------------------------ plantillas
    def import_roster(self, path: str = "") -> None:
        if not self.doc:
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Importar plantilla", self.qs.value("sports/roster", ""),
                                                  "Hojas (*.csv *.xlsx *.xlsm *.txt)")
        if not path:
            return
        try:
            cols, rows = RO.read(path)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo leer la hoja:\n{e}")
            return
        if not rows:
            self._info("La hoja no tiene filas.")
            return
        self.qs.setValue("sports/roster", os.path.dirname(path))
        dlg = ImportDialog(self, self.doc, path, cols, rows, self.f_team.currentData() or "")
        if self._run_import_dialog(dlg) and dlg.plan is not None:
            res = RO.apply(self.doc, dlg.plan, dlg.deact.isChecked(), os.path.basename(path))
            self._changed("Importar plantilla")
            self._refresh_all()
            self.show_section("athletes")
            self._info(f"Plantilla importada: {res['new']} nuevo(s), {res['update']} actualizado(s), "
                       f"{res['inactive']} de baja, {res['teams']} equipo(s) nuevo(s). Falta anotar el "
                       "consentimiento de los nuevos.")

    def _run_import_dialog(self, dlg: ImportDialog) -> bool:
        return dlg.exec() == QDialog.Accepted

    # ------------------------------------------------------------------ sesiones de fotos
    def _cur_event(self) -> dict | None:
        iid = self.tables["events"].current() if self.doc else None
        return SM.item(self.doc, "events", iid) if iid else None

    def _cur_session(self) -> dict | None:
        e = self._cur_event()
        r = self.t_sess.currentRow()
        return e["sessions"][r] if e and 0 <= r < len(e["sessions"]) else None

    def _ask_photographer(self) -> tuple[str, bool]:
        names = sorted({s["photographer"] for s in SM.all_sessions(self.doc) if s["photographer"]}) or [""]
        p, ok = QInputDialog.getItem(self, "Fotógrafo/a", "¿Quién hizo estas fotos? (puede quedar vacío)",
                                     names, 0, True)
        return p.strip(), ok

    def link_session(self, folder: str = "", who: str | None = None) -> None:
        e = self._cur_event()
        if e is None:
            self._info("Elige antes el evento.")
            return
        if not folder:
            folder = QFileDialog.getExistingDirectory(self, "Carpeta de la sesión", self.qs.value("sports/dir", ""))
        if not folder:
            return
        if who is None:
            who, ok = self._ask_photographer()
            if not ok:
                return
        try:
            SM.link_session(self.doc, e["id"], folder, photographer=who)
        except ValueError as x:
            self._info(str(x))
            return
        self.qs.setValue("sports/dir", os.path.dirname(folder))
        self._changed("Enlazar una sesión")
        self._refresh_stats()

    def import_photos(self) -> None:
        e = self._cur_event()
        if e is None:
            self._info("Elige antes el evento.")
            return
        if self._thread is not None:
            return
        src = QFileDialog.getExistingDirectory(self, "¿De dónde se importan? (tarjeta o carpeta)", "")
        if not src:
            return
        base = QFileDialog.getExistingDirectory(self, "¿Dónde se guarda la carpeta del evento?",
                                                self.qs.value("sports/dir", ""))
        if not base:
            return
        who, ok = self._ask_photographer()
        if not ok:
            return
        n = len(PS.import_candidates(src))
        if not n:
            self._info("No hay fotos en esa carpeta.")
            return
        dest = os.path.join(base, SM.import_folder_name(self.doc, e))
        if os.path.normcase(os.path.abspath(dest)).startswith(os.path.normcase(os.path.abspath(src)) + os.sep):
            self._info("La carpeta de destino no puede estar dentro de la de origen.")
            return
        self.qs.setValue("sports/dir", base)
        dlg = QProgressDialog(f"Copiando {n} archivo(s) a\n{dest}", "Cancelar", 0, n, self)
        dlg.setWindowTitle("Importar fotos")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        th = ImportThread(src, dest)
        self._thread = th
        th.progress.connect(lambda a, b: dlg.setValue(a))
        dlg.canceled.connect(th.cancel)
        th.finished.connect(lambda: self._import_done(th, dlg, e["id"], dest, who))
        th.start()

    def _import_done(self, th: ImportThread, dlg: QProgressDialog, eid: str, dest: str, who: str) -> None:
        self._thread = None
        dlg.close()
        rep = th.report
        if th.error or rep is None:
            self._info(f"No se pudo importar:\n{th.error}")
            return
        if self.doc is not None and SM.item(self.doc, "events", eid) and (rep["copied"] or rep["skipped"]) \
                and os.path.isdir(dest):
            try:
                SM.link_session(self.doc, eid, dest, photographer=who, origin="import")
                self._changed("Importar fotos")
            except ValueError as x:
                self._info(str(x))
        msg = f"Copiadas: {rep['copied']}  ·  ya estaban: {rep['skipped']}"
        if rep["renamed"]:
            msg += f"  ·  con otro nombre (ya había otra con el mismo): {rep['renamed']}"
        if rep["errors"]:
            msg += f"\n\n{len(rep['errors'])} con error:\n" + "\n".join(rep["errors"][:8])
        if rep["copied"] + rep["skipped"] < rep["total"] and not rep["errors"]:
            msg += "\n\nImportación cancelada: lo copiado se queda y se puede seguir importando más tarde."
        msg += "\n\nLos originales no se han tocado. ¿Abrir ahora la sesión en EVENTS para analizarla?"
        self._refresh_stats()
        if self._ask(msg):
            e = SM.item(self.doc, "events", eid)
            row = next((i for i, s in enumerate(e["sessions"]) if os.path.normcase(s["folder"]) ==
                        os.path.normcase(os.path.abspath(dest))), -1) if e else -1
            if row >= 0:
                self.t_sess.selectRow(row)
                self.open_in_events()

    def open_in_events(self) -> None:
        s = self._cur_session()
        if s is None:
            return
        if not os.path.isdir(s["folder"]):
            self._info(f"No se encuentra la carpeta:\n{s['folder']}")
            return
        if self.host is None or not hasattr(self.host, "open_session_file"):
            return
        self.save_now()
        self.host.open_session_file(PS.open_target(s))

    def reveal_session(self) -> None:
        s = self._cur_session()
        if s and os.path.isdir(s["folder"]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(s["folder"]))

    def unlink_session(self) -> None:
        e, s = self._cur_event(), self._cur_session()
        if s is None:
            return
        if self._ask(f"¿Quitar «{s['label']}» del evento? Las fotos y lo editado siguen en su carpeta:\n{s['folder']}") \
                and SM.unlink_session(self.doc, e["id"], s["id"]):
            self._changed("Quitar una sesión")
            self._refresh_stats()

    # ------------------------------------------------------------------ pintar
    def _refresh_stats(self, redraw: bool = True) -> None:
        self._stats = {s["id"]: SM.session_stats(s) for s in SM.all_sessions(self.doc)} if self.doc else {}
        if redraw:
            self._refresh_panel()
            self._refresh_sessions()

    def _refresh_all(self, select: dict | None = None) -> None:
        select = select or {}
        has = self.doc is not None
        self._loading = True
        try:
            self.name.setEnabled(has)
            self.name.setText(self.doc["name"] if has else TITLE)
            if not has:
                self.saved_lbl.setText("")
            self.season.clear()
            if has:
                for s in self.doc["seasons"]:
                    self.season.addItem(s["name"], s["id"])
                self.season.setCurrentIndex(max(0, self.season.findData(self.doc["current"])))
            self.season.setEnabled(has)
            for i in range(1, len(PAGES)):
                it = self.nav.item(i)
                it.setFlags(it.flags() | Qt.ItemIsEnabled if has else it.flags() & ~Qt.ItemIsEnabled)
            cur_team = self.f_team.currentData()
            self.f_team.clear()
            self.f_team.addItem("Todos los equipos", "")
            if has:
                for t in SM.teams_in(self.doc):
                    self.f_team.addItem(t["name"], t["id"])
            self.f_team.setCurrentIndex(max(0, self.f_team.findData(cur_team or "")))
            self._refresh_club()
            self._refresh_privacy()
        finally:
            self._loading = False
        if not has and self.nav.currentRow() > 0:
            self.nav.setCurrentRow(0)
        for coll, t in self.tables.items():
            t.refresh(select.get(coll))
        self._refresh_panel()
        self._refresh_sessions()
        self._fill_clubs()
        self._refresh_actions()

    def _refresh_actions(self) -> None:
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        if self.hist:
            self.b_undo.setToolTip("Deshacer " + self.hist.next_undo().lower() + " (Ctrl+Z)")
            self.b_redo.setToolTip("Rehacer " + self.hist.next_redo().lower() + " (Ctrl+Y)")

    def _refresh_club(self) -> None:
        d = self.doc
        self.kind.setCurrentIndex(max(0, self.kind.findData(d["kind"] if d else "club")))
        for key, w in self.fields.items():
            a, _, b = key.partition(".")
            w.setText((d[a][b] if b else d[a]) if d else "")
        lst = self.sports_box.list
        lst.blockSignals(True)
        for i in range(lst.count()):
            lst.item(i).setCheckState(Qt.Checked if d and lst.item(i).data(Qt.UserRole) in d["sports"]
                                      else Qt.Unchecked)
        lst.blockSignals(False)
        if self.notes.toPlainText() != (d["notes"] if d else ""):
            self.notes.setPlainText(d["notes"] if d else "")

    def _refresh_privacy(self) -> None:
        d = self.doc
        was = self._loading
        self._loading = True
        self.c_faces.setChecked(bool(d and d["privacy"]["face_recognition"]))
        self.c_faces.setEnabled(d is not None)
        self._loading = was
        if d is None:
            self.pr_state.setText("")
            self.log_list.clear()
            return
        ok, missing = SM.can_enable_faces(d)
        self.pr_state.setText("" if ok else f"Para encenderlo faltan {len(missing)} deportista(s) por aceptarlo."
                              if d["athletes"] else "Aún no hay deportistas.")
        self.log_list.clear()
        for x in reversed(d["log"][-300:]):
            self.log_list.addItem(time.strftime("%d/%m/%Y %H:%M", time.localtime(x["t"])) +
                                  f"  ·  {x['action']}  ·  {x['detail']}")

    def _refresh_panel(self) -> None:
        has = self.doc is not None
        self.p_actions.setVisible(has)
        self.p_empty.setVisible(not has)
        while self.steps_row.count():
            w = self.steps_row.takeAt(0).widget()
            if w:
                w.hide()               # deleteLater espera al bucle de eventos: mientras, se vería encima
                w.setParent(None)
                w.deleteLater()
        if not has:
            self.p_title.setText(TITLE)
            for lab in (self.p_meta, self.p_next, self.p_warn):
                lab.setText("")
            return
        d = self.doc
        self.p_title.setText(d["name"])
        season = SM.item(d, "seasons", d["current"])
        self.p_meta.setText("  ·  ".join(x for x in (SM.ORG_KINDS[d["kind"]], d["city"],
                                                     season["name"] if season else "",
                                                     ", ".join(self.sports.get(s, s) for s in d["sports"])) if x))
        for i, step in enumerate(SM.pipeline(d, list(self._stats.values()))):
            if i:
                self.steps_row.addWidget(_label("›", "stepLine"))
            lab = QLabel(("✓ " if step["state"] == "done" else "") + step["label"])
            lab.setObjectName("spStep")
            lab.setProperty("state", step["state"])
            lab.setToolTip(step["detail"])
            self.steps_row.addWidget(lab)
        self.steps_row.addStretch(1)
        nxt = SM.next_events(d)
        self.p_next.setText("Próximos: " + "  ·  ".join(
            f"{dt.date.fromisoformat(e['date']).strftime('%d/%m')} {e['time']} {SM.event_title(d, e)}".replace("  ", " ")
            for e in nxt) if nxt else "Sin eventos previstos.")
        warn = []
        pend = [a for a in d["athletes"] if a["active"] and SM.consent_state(a) == "pending"]
        if pend:
            warn.append(f"{len(pend)} deportista(s) con el consentimiento pendiente")
        tutor = [a for a in d["athletes"] if a["active"] and SM.consent_state(a) == "tutor"]
        if tutor:
            warn.append(f"{len(tutor)} menor(es) con «sí» pero sin quién firma")
        for t, n, xs in SM.number_clashes(d)[:3]:
            warn.append(f"dorsal {n} repetido en {t['name']} ({', '.join(a['name'] for a in xs)})")
        self.p_warn.setText("⚠ " + "; ".join(warn) + "." if warn else "")

    def _refresh_sessions(self) -> None:
        e = self._cur_event()
        sessions = e["sessions"] if e else []
        self.s_title.setText(f"SESIONES DE FOTOS · {SM.event_title(self.doc, e).upper()}" if e else
                             "SESIONES DE FOTOS · ELIGE UN EVENTO")
        self.t_sess.setRowCount(len(sessions))
        for r, s in enumerate(sessions):
            st = self._stats.get(s["id"]) or {"exists": os.path.isdir(s["folder"]), "photos": 0, "analyzed": 0,
                                               "kept": 0, "exported": 0}
            vals = (s["label"] + ("" if st["exists"] else "  (no se encuentra)"), s["photographer"], st["photos"],
                    st["analyzed"], st["kept"], st["exported"], s["folder"])
            for c, val in enumerate(vals):
                self.t_sess.setItem(r, c, QTableWidgetItem(str(val)))
        for i, b in enumerate(self.sess_btns):
            b.setEnabled(e is not None and (i < 2 or bool(sessions)))

    def _fill_clubs(self) -> None:
        self.club_list.clear()
        rows = [dict(p, **SM.summary(self.doc), name=self.doc["name"]) if self.doc and p["id"] == self.doc["id"]
                else p for p in STORE.list_projects(self.cfg)]     # el abierto, con lo que aún no se ha guardado
        for p in SM.search(rows, self.search.text()):
            bits = [x for x in (SM.ORG_KINDS.get(p.get("kind"), ""), p.get("city"), p.get("season")) if x]
            it = QListWidgetItem(f"{p['name']}\n{' · '.join(bits)}  ·  {p.get('teams', 0)} equipo(s), "
                                 f"{p.get('athletes', 0)} deportista(s)")
            it.setData(Qt.UserRole, p["id"])
            if self.doc and p["id"] == self.doc["id"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.club_list.addItem(it)
