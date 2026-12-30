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
- Clasificar (fase 3): sugerencias de equipo por la equipación y de deportista por el dorsal en las fotos de un
  evento (`sports.classify`, sobre el análisis de Events), con su origen y su confianza; confirmar, rechazar o
  asignar a mano (`sports.assign`, guardado junto a la sesión). Nada se confirma solo.
- Privacidad: consentimiento de cada deportista, reconocimiento de caras del club (encendido de
  fábrica; «No reconocer» persona a persona; el permiso firmado es opcional) y el registro.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import time

from PySide6.QtCore import QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressDialog,
                               QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import ai_core.ocr as OCR
import flow_history as FH
import icons as I
import sports.assign as SA
import sports.catalog as SC
import sports.classify as SCL
import sports.faces as SF
import sports.kits as SK
import sports.model as SM
import sports.match as SMT
import sports.roster as RO
import ui as UI
import workspaces.space_help as SHELP
from workspaces import cards as WC, view_kit as VK
from workspaces.strip_icons import FitLabel
import celebration.thumbs as CT
from celebration.view import SPEC as CEL_SPEC, RecordDialog, RecordTable, _label
from sports import store as PSTORE
from sports.store import STORE, duplicate, expire_faces, export_copy
from workspaces import photo_sessions as PS
from textos import claro

APP = "PhootFlow"
TITLE = "SPORTS STUDIO"

PAGES = ("panel", "club", "teams", "athletes", "events", "classify", "finder", "privacy")
SIDE_PAGES = ("club", "teams", "athletes", "events", "classify")      # Buscar fotos y los grupos ya traen su columna
NEXT_TEXT = {"club": ("Completar la ficha del club", "club"), "teams": ("Añadir los equipos", "teams"),
             "athletes": ("Añadir la plantilla", "athletes"), "consent": ("Pedir los consentimientos", "privacy"),
             "events": ("Añadir los partidos", "events"), "photos": ("Traer las fotos", "events"),
             "analysis": ("Analizar las fotos", "events"), "classify": ("Clasificar las fotos", "classify")}
CLASS_COLS = ("Foto", "Qué", "Origen", "Confianza", "Estado", "Secuencia", "Sesión")
CONFIRM_FROM = 0.8
SESSION_COLS = ("Sesión", "Fotógrafo/a", "Fotos", "Analizadas", "Conservadas", "Exportadas", "Carpeta")


_PATH = re.compile(r"(?<=\s)(?:[A-Za-z]:[\\/]|\\\\|/(?=[^\s/]+/)).*?(?=, \d+ quitadas?$|$)")


def short_paths(text: str) -> str:
    """El registro para leerlo: de cada carpeta, sus dos últimos nombres («… › Entrega › Lucía»), sea de Windows o de Mac."""
    def cut(m) -> str:
        ends = [x for x in re.split(r"[\\/]+", m.group(0)) if x]
        return "… › " + " › ".join(ends[-2:])
    return _PATH.sub(cut, text)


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
        v.addWidget(_label(f"{SM.count(len(rows), 'fila')}. Revisa qué columna es cada dato; lo que no esté, «—». Nada cambia "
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
            self.out.setText(claro(e))
            self.bb.button(QDialogButtonBox.Ok).setEnabled(False)
            return
        p, c = self.plan, self.plan["counts"]
        bits = [SM.count(c["new"], "nuevo"), f"{c['update']} con cambios", SM.count(c["same"], "igual", "iguales")]
        if p["new_teams"]:
            bits.append("equipos nuevos: " + ", ".join(p["new_teams"]))
        if p["skipped"]:
            bits.append(SM.count(p["skipped"], "fila") + " sin nombre (se saltan)")
        if p["missing"]:
            bits.append(f"{len(p['missing'])} del equipo no vienen en la hoja" +
                        (" (se marcarán de baja)" if self.deact.isChecked() else ""))
        self.out.setText(" · ".join(bits))
        self.bb.button(QDialogButtonBox.Ok).setEnabled(bool(p["changes"]) or bool(p["missing"] and
                                                                                    self.deact.isChecked()))


class ClassifyThread(QThread):
    """Clasifica las sesiones de un evento en segundo plano (`classify.classify_session`). Lee el análisis de Events
    y las vistas previas; no revela RAW ni toca nada de Events."""
    progress = Signal(int, int, str)

    def __init__(self, doc: dict, event: dict, sessions: list, force: bool = False, cfg: str = ""):
        super().__init__()
        # «match» y no «event»: ese nombre es de Qt y taparlo soltaba errores en la consola
        self.doc, self.match, self.sessions, self.force, self.cfg = doc, event, sessions, force, cfg
        self.reports: list = []
        self.error = self.note = ""
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            ai = SCL.discipline_ai()
            reader = OCR.reader()
            faces = None
            if self.cfg and SF.active(self.doc):     # el club y PhootFlow encendidos; si no, ni se mira
                team_ids = set(self.match["teams"])
                people = [a for a in self.doc["athletes"] if a["active"] and set(a["teams"]) & team_ids]
                faces = SF.matcher(self.cfg, self.doc, self.match, people)
                if faces is not None and not SF.ready():      # hay a quién buscar: la primera vez se baja el modelo
                    if not SF.ensure(self.cfg, lambda a, b: self.progress.emit(a, b, SF.GET_TEXT)):
                        faces, self.note = None, "Sin mirar caras: " + SF.NO_MODEL
            for s in self.sessions:
                if self._cancel:
                    break
                rep = SCL.classify_session(self.doc, self.match, s, ai=ai, reader=reader, force=self.force,
                                           faces=faces,
                                           progress=lambda a, b, lbl=s["label"]: self.progress.emit(a, b, lbl),
                                           cancelled=lambda: self._cancel)
                self.reports.append(rep)
        except Exception as e:          # una sesión dañada no tumba la ventana
            self.error = claro(e)


class SportsView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self._stats: dict = {}            # id de sesión -> estadísticas de Events
        self._thread: ImportThread | None = None
        self._cthread: ClassifyThread | None = None
        self._cls: dict = {}              # id de sesión -> asignaciones (sports.json) cargadas
        self._cls_view: list = []
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.sports = SC.names(cfg_dir)
        self.thumbs = CT.Thumbs(self, 640)
        self._pics: dict = {}             # deportista, equipo o evento -> una foto suya
        self.spec = self._make_spec()

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("sports")
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.tables: dict = {}
        for key, title, icon, build in (("panel", "Panel", "monitor", self._panel_page),
                                        ("club", "Club", "shield", self._club_page),
                                        ("teams", "Equipos", "grid", self._teams_page),
                                        ("athletes", "Deportistas", "person", self._athletes_page),
                                        ("events", "Eventos", "calendar", self._events_page),
                                        ("classify", "Clasificar", "wand", self._classify_page),
                                        ("finder", "Buscar fotos", "search", self._finder_page),
                                        ("privacy", "Privacidad", "lock", self._privacy_page)):
            self.frame.add_page(key, title, icon, build())
        self.frame.add_planned()      # galerías y venta: del catálogo, con candado
        self._space_panel()
        import sports.faces_ui as FUI
        import sports.groups as SG
        expire_faces(cfg_dir)    # temporadas acabadas de cualquier club: sus caras, fuera (D-345)
        SG.sweep(cfg_dir)    # si se cerró a medias, las caras de los grupos no sobreviven (D-324)
        self.groups = FUI.GroupsPage(self)
        self.group = FUI.GroupPage(self, self.groups)
        self.frame.add_hidden("groups", self.groups)
        self.frame.add_hidden("group", self.group)
        self.frame.pageChanged.connect(self._go)
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.frame.go("panel")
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
                       ("rival_colors", "Colores del rival", "text"),
                       ("home", "En casa", "bool"), ("place", "Lugar", "text"), ("competition", "Competición", "text"),
                       ("round", "Jornada o ronda", "text"), ("sport", "Deporte", "choice", sports),
                       ("status", "Estado", "choice", SM.EVENT_STATUS), ("score", "Resultado", "text"),
                       ("season", "Temporada", "ref", "seasons"), ("notes", "Notas", "long")],
            "consent": [f for f in CEL_SPEC["consent"] if f[0] != "consent.faces"],     # aquí se dice en «No reconocer»
        }

    # ------------------------------------------------------------------ construcción
    def _topbar(self) -> None:
        """Cabecera del kit: clubes, nombre editable, temporada, estado de guardado, deshacer y rehacer."""
        fr = self.frame
        b = VK.button("Clubes", "ghost", "folder", "Clubes: nuevo, abrir otro, copiar a otro PC, versiones, eliminar")
        m = QMenu(b)
        self.m_open = m.addMenu(I.icon("shield", 16), "Abrir otro club")
        m.aboutToShow.connect(self._fill_open)
        m.addAction(I.icon("plus", 16), "Nuevo club", self.new_club)
        m.addAction(I.icon("open", 16), "Abrir un archivo de club…", self.open_file)
        a1 = m.addAction(I.icon("save", 16), "Guardar una copia para otro PC…", self.export_file)
        a2 = m.addAction("Nuevo club con la misma estructura (sin deportistas)", self.duplicate_club)
        m.addSeparator()
        a3 = m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        a4 = m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        a5 = m.addAction(I.icon("trash", 16), "Eliminar este club (a la papelera)", self.delete_club)
        VK.menu_needs(m, lambda: self.doc is not None, a1, a2, a3, a4, a5)
        m.addAction("Recuperar un club eliminado…", self.restore_deleted)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(260)
        self.name.setToolTip("Nombre del club")
        self.name.setPlaceholderText("Sin club abierto")
        self.name.editingFinished.connect(self._rename)
        fr.header_left(self.name)
        fr.header_left(_label("Temporada", "faint"))
        self.season = QComboBox()
        self.season.setMinimumWidth(110)
        self.season.setToolTip("La temporada que se ve en Equipos, Deportistas y Eventos")
        self.season.currentIndexChanged.connect(self._season_changed)
        fr.header_left(self.season)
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

    def _panel_page(self) -> QWidget:
        page = VK.Page(TITLE, "El club abierto: en qué paso está, los próximos eventos y lo que hay que revisar.")
        self.p_title = page.h1
        self.p_meta = page.sub
        self.b_new = page.primary("  Nuevo club", "plus")
        self.b_new.clicked.connect(self.new_club)
        color = VK.space_color(self.frame.ws)
        hero = self.p_hero = page.card()
        h = QHBoxLayout()
        h.setSpacing(22)
        self.p_cover = WC.Cover(self.thumbs, color, "Ver los partidos")
        self.p_cover.setFixedHeight(230)
        self.p_cover.setMaximumWidth(380)
        self.p_cover.clicked.connect(lambda: self.show_section("events"))
        h.addWidget(self.p_cover, 2)
        main = VK.Card()
        main.setObjectName("")
        main.lay.setContentsMargins(0, 4, 0, 4)
        h.addWidget(main, 5)
        hero.add(h)
        self.steps_row = UI.FlowLayout()        # nueve pasos: a 1366 px siguen en otra línea
        main.add(self.steps_row)
        self.p_next = _label("", "")
        main.add(self.p_next)
        self.p_warn = VK.note("", "warn")
        main.add(self.p_warn)
        self.p_actions = QWidget()
        row = QHBoxLayout(self.p_actions)
        row.setContentsMargins(0, 10, 0, 0)
        for text, icon, fn in (("  Añadir un evento", "plus", lambda: self.add_record("events")),
                               ("  Importar plantilla…", "down", self.import_roster),
                               ("  Equipos", "group", lambda: self.show_section("teams"))):
            b = VK.button(text, "ghost", icon)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        main.add(self.p_actions)
        main.lay.addStretch(1)
        self.p_first, self.p_games, self.p_teams, side = page.row("", "Partidos", "Equipos", "Clubes", stretches=(4, 5, 3, 2))
        page.fill()
        page._cards.setStretch(page._cards.count() - 1, 1)
        self.p_empty = self.p_first.add(VK.Blank("sports", "Tu primer club", "Cada club es un archivo propio: temporadas, equipos, deportistas con "
                                                 "su permiso y partidos. No se mezcla con otros y se puede llevar a otro PC. Las fotos siguen en "
                                                 "Events.", "Nuevo club", self.new_club), 1)
        self.w_games = self.p_games.add(WC.Cards(color, self.thumbs, "Partidos", empty="Añade el primer partido con «Añadir un evento»."), 1)
        self.w_games.setToolTip("Doble clic: verlo en Eventos")
        self.w_games.opened.connect(self._open_event)
        self.w_teams = self.p_teams.add(WC.Cards(color, self.thumbs, "Equipos", empty="Aún no hay equipos en esta temporada."), 1)
        self.w_teams.setToolTip("Doble clic: ver sus deportistas")
        self.w_teams.opened.connect(self._team_athletes)
        self.p_side = side
        side.setMinimumWidth(230)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por nombre, ciudad, tipo o temporada")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self._fill_clubs())
        side.add(self.search)
        self.club_list = QListWidget()
        self.club_list.setObjectName("list")
        self.club_list.itemDoubleClicked.connect(lambda it: self.open_club(it.data(Qt.UserRole)))
        side.add(self.club_list, 1)
        row = QHBoxLayout()
        b_open = VK.button("Abrir", "ghost", "open")
        b_open.clicked.connect(lambda: self.club_list.currentItem() and
                               self.open_club(self.club_list.currentItem().data(Qt.UserRole)))
        VK.needs(self.club_list, b_open, tip="Elige antes un club de la lista")
        b_new2 = VK.button("Nuevo", "ghost", "plus")
        b_new2.clicked.connect(self.new_club)
        row.addWidget(b_open)
        row.addWidget(b_new2)
        row.addStretch(1)
        side.add(row)
        return page

    def _club_page(self) -> QWidget:
        page = VK.Page("Club", "La ficha del club y sus temporadas. Una temporada agrupa equipos y eventos.")
        card, seasons = page.row("Ficha del club", "Temporadas", stretches=(3, 2))
        page.fill()
        page._cards.setStretch(page._cards.count() - 1, 1)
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
        self.notes.setMinimumHeight(110)
        self.notes.textChanged.connect(lambda: self._set("notes", self.notes.toPlainText(), "Notas", "notes"))
        f.addRow("Notas", self.notes)
        card.add(f, 1)
        t = RecordTable(self, "seasons", "", [
            ("Temporada", lambda s: s["name"]), ("Empieza", lambda s: s["start"]), ("Termina", lambda s: s["end"]),
            ("Equipos", lambda s: sum(1 for x in self.doc["teams"] if x["season"] == s["id"])),
            ("Eventos", lambda s: sum(1 for x in self.doc["events"] if x["season"] == s["id"]))], add_text="Nueva")
        t.setMinimumHeight(180)
        self.tables["seasons"] = t
        seasons.add(t, 1)
        return page

    def _teams_page(self) -> QWidget:
        page = VK.Page("Equipos", "Los equipos de la temporada elegida arriba, con su deporte, categoría y plantilla.")
        card = page.card()
        t = RecordTable(self, "teams", "", [
            ("Equipo", lambda x: x["name"]), ("Deporte", lambda x: self.sports.get(x["sport"], x["sport"])),
            ("Categoría", lambda x: SC.categories().get(x["category"], "")),
            ("Género", lambda x: SM.GENDERS[x["gender"]] if x["gender"] else ""),
            ("Deportistas", lambda x: len(SM.athletes_of(self.doc, x["id"], active_only=True))),
            ("Entrenador/a", lambda x: x["coach"]), ("Colores", lambda x: x["colors"])],
            rows=lambda: SM.teams_in(self.doc), add_text="Añadir equipo", card=self._team_card, thumbs=self.thumbs,
            empty="Añade el primer equipo: su categoría y los colores de su equipación.")
        t.setMinimumHeight(320)
        self.tables["teams"] = t
        card.add(t, 1)
        page.fill()
        page._cards.setStretch(0, 1)
        b = page.ghost("  Ver sus deportistas", "group")
        b.clicked.connect(lambda: self._team_athletes())
        VK.needs(t.t, b, tip="Elige antes un equipo de la tabla")
        return page

    def _athletes_page(self) -> QWidget:
        page = VK.Page("Deportistas", "Plantilla del club: dorsal, equipos y consentimiento. Una baja no se borra.")
        b_imp = page.primary("  Importar plantilla…", "down", "CSV o Excel: vista previa antes de aplicar")
        b_imp.clicked.connect(self.import_roster)
        b = page.ghost("  Consentimiento…", "lock")
        card = page.card()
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
        card.add(row)
        t = RecordTable(self, "athletes", "", [
            ("Nombre", lambda a: a["name"] + ("" if a["active"] else "  (baja)")), ("Dorsal", lambda a: a["number"]),
            ("Posición", lambda a: a["position"]),
            ("Equipos", lambda a: ", ".join(x["name"] for x in self.doc["teams"] if x["id"] in a["teams"])),
            ("Menor", lambda a: _yes(a["minor"])), ("Consentimiento", lambda a: SM.CONSENT_TEXT[SM.consent_state(a)])],
            rows=self._athlete_rows, add_text="Añadir deportista", card=self._athlete_card, thumbs=self.thumbs,
            empty="Nadie con ese filtro. «Importar plantilla…» trae la lista entera de un CSV o Excel.")
        t.setMinimumHeight(320)
        self.tables["athletes"] = t
        card.add(t, 1)
        page.fill()
        page._cards.setStretch(0, 1)
        b.clicked.connect(lambda: self.edit_consent(t.current()))
        VK.needs(t.t, b, tip="Elige antes un deportista de la tabla")
        return page

    def _events_page(self) -> QWidget:
        page = VK.Page("Eventos", "Partidos, torneos y entrenamientos de la temporada, con sus sesiones de fotos. "
                                  "Las fotos se analizan y exportan en EVENTS.")
        t = RecordTable(self, "events", "", [
            ("Evento", lambda e: SM.event_title(self.doc, e)), ("Tipo", lambda e: SM.EVENT_KINDS[e["kind"]]),
            ("Fecha", lambda e: (e["date"] + " " + e["time"]).strip()), ("Lugar", lambda e: e["place"]),
            ("Competición", lambda e: " · ".join(x for x in (e["competition"], e["round"]) if x)),
            ("Estado", lambda e: SM.EVENT_STATUS[e["status"]] + (f"  {e['score']}" if e["score"] else "")),
            ("Sesiones", lambda e: len(e["sessions"]))], rows=lambda: SM.events_in(self.doc),
            add_text="Añadir evento", card=self._event_card, thumbs=self.thumbs, empty="Añade el primer partido, torneo o entrenamiento.")
        t.setMinimumHeight(260)
        self.tables["events"] = t
        page.card().add(t, 1)
        card, pk = page.row("Sesiones de fotos", "Jornada de partido", stretches=(3, 1))
        page.fill()
        page._cards.setStretch(0, 1)
        self.s_title = card.title
        self.t_sess = QTableWidget(0, len(SESSION_COLS))
        self.t_sess.setHorizontalHeaderLabels(SESSION_COLS)
        self.t_sess.verticalHeader().setVisible(False)
        self.t_sess.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_sess.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t_sess.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_sess.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.t_sess.horizontalHeader().setStretchLastSection(True)
        self.t_sess.setFixedHeight(130)
        self.t_sess.cellDoubleClicked.connect(lambda *_: self.open_in_events())
        card.add(self.t_sess, 1)
        row = UI.FlowLayout()                        # con el panel a la derecha no caben en una fila
        self.sess_btns = []
        for text, icon, fn, tip in (
                ("  Importar fotos…", "down", self.import_photos,
                 "Copia las fotos de una tarjeta o carpeta a una carpeta nueva del evento (no borra nada)"),
                ("  Enlazar una sesión…", "folder", self.link_session,
                 "Añade una carpeta de sesión que ya tienes (no se copia ni se toca)"),
                ("  Abrir en EVENTS", "open", self.open_in_events, "Analizar, revisar y exportar"),
                ("  Mostrar la carpeta", "folder", self.reveal_session, ""),
                ("  Decir dónde está…", "search", self.find_session, "La carpeta está en otro sitio: no se pierde nada de lo "
                 "hecho"),
                ("  Quitar del evento", "trash", self.unlink_session, "Las fotos no se tocan")):
            b = VK.button(text, "ghost", icon, tip)
            b.clicked.connect(fn)
            row.addWidget(b)
            self.sess_btns.append(b)
        card.add(row)
        self.b_find = self.sess_btns[4]
        self.t_sess.itemSelectionChanged.connect(self._find_button)
        VK.needs(self.t_sess, *self.sess_btns[2:], when=lambda: self._cur_session() is not None,
                 tip="Elige antes un evento y una de sus sesiones")
        pk.add(VK.note("Previa, alineación, resultado, mejor jugador y resumen, en post, historia y cartel, con los "
                       "datos del partido ya puestos. Quien no puede publicarse sale solo con su dorsal.", "muted"))
        self.b_packs = VK.button("  Preparar las piezas", "primary", "grid",
                                 "Abre los packs de diseños con este partido (fútbol y baloncesto)")
        self.b_packs.clicked.connect(self.open_packs)
        pk.add(self.b_packs)
        pk.lay.addStretch(1)
        VK.needs(self.tables["events"].t, self.b_packs, when=lambda: self._cur_event() is not None,
                 tip="Elige antes un partido")
        return page

    def open_packs(self):
        """«Preparar las piezas» (D-406): la ventana de packs con los datos de este partido."""
        e = self._cur_event()
        if e is None:
            return None
        if SMT.rules(e.get("sport", "")) is None:
            self._info("Los packs de partido llevan fútbol, fútbol sala y baloncesto. Elige el deporte del evento.")
            return None
        from packs import view as PV
        self.packs_win = PV.open_window(self.cfg, self, doc=self.doc, event_id=e["id"], host=self.host,
                                        on_club_changed=lambda _d: self._changed("Datos del partido"))
        return self.packs_win

    def _classify_page(self) -> QWidget:
        page = VK.Page("Clasificar", "Sugiere de qué equipo y de qué deportista es cada foto de un evento, a partir "
                                     "del análisis de EVENTS. Nada se da por bueno sin que lo confirmes.")
        card = page.card("Qué clasificar")
        row = QHBoxLayout()
        self.c_event = QComboBox()
        self.c_event.setMinimumWidth(280)
        self.c_event.currentIndexChanged.connect(lambda _i: self._load_classes())
        row.addWidget(self.c_event, 1)
        self.b_classify = page.primary("Clasificar fotos")
        self.b_classify.setToolTip("Equipo por el color de la equipación, deportista por el dorsal y secuencias "
                                   "de disparos.")
        self.b_classify.clicked.connect(lambda: self.classify_event())
        row.addWidget(self.b_classify)
        card.add(row)
        self.cl_how = VK.note("", "muted")
        card.add(VK.note("Equipación: se compara el color del torso con los «Colores de la equipación» de cada "
                         "equipo y los «Colores del rival» del evento (p. ej. «rojo y blanco», «azulgrana», "
                         "«#0A2A6C»). Dorsal: el número leído se cruza con la plantilla.",
                         "muted"))
        card.add(self.cl_how)
        self.cl_tools = VK.note("", "muted")
        card.add(self.cl_tools)
        self.b_ocr = VK.button("Descargar el lector de dorsales…", "ghost", "cloud",
                              "Opcional, unos 12 MB, una sola vez. Lee los números en tu equipo: nada sale de él.")
        self.b_ocr.clicked.connect(lambda: self.install_reader())
        tools = UI.FlowLayout()
        tools.addWidget(self.b_ocr)
        b = VK.button("Agrupar por caras…", "ghost", "group",
                      "Sin fotos de referencia: se agrupan las caras de un partido y tú dices quién es cada grupo.")
        b.clicked.connect(self.open_groups)
        tools.addWidget(b)
        card.add(tools)
        self.cl_warn = VK.note("", "warn")
        card.add(self.cl_warn)
        self.cl_sum = VK.note("", "muted")
        card.add(self.cl_sum)
        card = page.card("Sugerencias")
        row = QHBoxLayout()
        self.f_state = QComboBox()
        for k, v in (("suggested", "Sugeridas"), ("confirmed", "Confirmadas"), ("rejected", "Rechazadas"),
                     ("", "Todas")):
            self.f_state.addItem(v, k)
        self.f_kind = QComboBox()
        for k, v in (("", "Equipos y deportistas"), ("team", "Equipos"), ("athlete", "Deportistas")):
            self.f_kind.addItem(v, k)
        for c in (self.f_state, self.f_kind):
            c.currentIndexChanged.connect(lambda _i: self._refresh_classes())
            row.addWidget(c)
        row.addStretch(1)
        card.add(row)
        self.t_cls = QTableWidget(0, len(CLASS_COLS))
        self.t_cls.setHorizontalHeaderLabels(CLASS_COLS)
        self.t_cls.verticalHeader().setVisible(False)
        self.t_cls.verticalHeader().setDefaultSectionSize(108)
        self.t_cls.setIconSize(QSize(150, 100))
        self.t_cls.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_cls.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.t_cls.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_cls.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.t_cls.setMinimumHeight(320)
        self.t_cls.itemSelectionChanged.connect(self._cls_buttons)
        card.add(self.t_cls, 1)
        row = UI.FlowLayout()
        self.cls_btns = {}
        for key, text, icon, fn, tip in (
                ("confirm", "  Confirmar", "check", lambda: self.decide_selected("confirmed"), "Es correcta"),
                ("reject", "  Rechazar", "x", lambda: self.decide_selected("rejected"),
                 "No es: no se volverá a sugerir"),
                ("reopen", "  Deshacer", "undo", lambda: self.decide_selected("suggested"),
                 "Vuelve a sugerida (la asignada a mano se quita)"),
                ("manual", "  Asignar a mano…", "group", lambda: self.assign_manual(), "Esta foto es de…"),
                ("high", f"  Confirmar las de ≥ {int(CONFIRM_FROM * 100)} %", "check", self.confirm_high,
                 "Las sugeridas que se ven en la tabla con esa confianza o más")):
            b = VK.button(text, "ghost", icon, tip)
            b.clicked.connect(fn)
            row.addWidget(b)
            self.cls_btns[key] = b
        card.add(row)
        page.fill()
        page._cards.setStretch(1, 1)
        return page

    def _finder_page(self) -> QWidget:
        from sports.finder_ui import FinderPage
        self.finder = FinderPage(self)
        return self.finder

    def _privacy_page(self) -> QWidget:
        page = VK.Page("Privacidad", "Consentimiento de cada deportista, reconocimiento de caras y registro de cambios.")
        import sports.faces_ui as FUI
        card, log = page.row("Reconocimiento de caras", "Registro", stretches=(3, 2))
        import people
        card.add(VK.note(people.NOTICE, "muted"))
        self.c_faces = QCheckBox("Usar el reconocimiento de caras con este club")
        self.c_faces.toggled.connect(self._faces_toggled)
        card.add(self.c_faces)
        self.pr_state = VK.note("", "warn")
        card.add(self.pr_state)
        card.lay.addStretch(1)
        t = RecordTable(self, "consent", "", [
            ("Deportista", lambda a: a["name"]), ("Menor", lambda a: _yes(a["minor"])),
            ("Imagen", lambda a: SM.CONSENT[a["consent"]["image"]]),
            ("Publicar", lambda a: SM.CONSENT[a["consent"]["publish"]]),
            ("Firma", lambda a: a["consent"]["by"]),
            ("Estado", lambda a: SM.CONSENT_TEXT[SM.consent_state(a)])],
            rows=lambda: [a for a in SM.athletes_of(self.doc) if a["active"]], add_text="Añadir deportista", card=self._consent_card,
            thumbs=self.thumbs, empty="Aún no hay deportistas.")
        t.b_add.hide()
        t.b_del.hide()
        t.setMinimumHeight(260)
        self.tables["consent"] = t
        self.permits = FUI.PermitsCard(self)
        left, right = page.row("", "Consentimientos", stretches=(4, 3))
        left.add(self.permits, 1)
        self.permits.setMinimumWidth(740)          # a 1366 px, una debajo de otra y con todas las columnas
        right.add(t, 1)
        t.setMinimumWidth(340)
        page.fill()
        page._cards.setStretch(1, 1)
        log.add(VK.note("Lo que cambia los datos personales o las fotos del club (consentimientos, plantillas, "
                         "sesiones, caras). Solo se añade; viaja con el archivo del club.", "muted"))
        self.log_list = QListWidget()
        self.log_list.setMinimumHeight(120)
        log.add(self.log_list, 1)
        return page

    # ------------------------------------------------------------------ panel del espacio (a la derecha)
    def _space_panel(self) -> None:
        """Barra izquierda, la tabla en el centro y a la derecha el panel del espacio (docs/estilo_comun.md §6)."""
        pr = self.props = self.frame.props("Panel del espacio", width=280)
        for key in self.frame.keys():
            self.frame.sides_for(key, props=key in SIDE_PAGES)
        for key in ("groups", "group"):
            self.frame.sides_for(key, props=False)
        self.side_timer = QTimer(self, singleShot=True, interval=0, timeout=self._refresh_side)
        self.side_photo = FitLabel(200, 150)
        self.side_photo_card = pr.page_card("classify", self.side_photo, "Foto elegida")
        for key, title in (("event", "Partido"), ("hint", "Sugerencia"), ("state", "Estado")):
            pr.fact(key, title)
        self.side_teams_card = pr.card("Equipos")
        self.side_teams = QListWidget()
        self.side_teams.setObjectName("list")
        self.side_teams.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.side_teams.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.side_teams.setToolTip("Ver sus deportistas")
        self.side_teams.itemClicked.connect(lambda it: self._team_athletes(it.data(Qt.UserRole)))
        self.side_teams_card.add(self.side_teams)
        pr.table("Club", [("season", "Temporada"), ("athletes", "Deportistas"), ("consent", "Consentimientos"),
                          ("events", "Eventos"), ("photos", "Fotos")])
        for t in (self.tables["events"].t, self.tables["teams"].t, self.t_cls):
            t.itemSelectionChanged.connect(self.side_timer.start)
        self.f_team.currentIndexChanged.connect(lambda _i: self.side_timer.start())

    def _refresh_side(self) -> None:
        """Lo de la derecha: el partido, la foto elegida, los equipos y qué toca ahora. No cambia nada."""
        pr, d, here = self.props, self.doc, self.frame.current()
        e = None if d is None else self._cls_event() if here == "classify" else \
            self._cur_event() if here == "events" else None
        pr.set_fact("event", SM.event_title(d, e) if e else "")
        sel = self._cls_selected() if here == "classify" and d is not None else []
        hint = state = ""
        pm = QPixmap()
        if len(sel) == 1:
            s, _doc, a = sel[0]
            row = self.t_cls.selectedIndexes()[0].row()
            hint = f"{self.t_cls.item(row, 1).text()} · {round(a['score'] * 100)} %"
            state = "Por confirmar" if a["state"] == "suggested" else SA.STATES[a["state"]]
            pm = QPixmap(os.path.join(PS.out_dir(s), ".phootflow", a["photo"] + ".thumb.jpg"))
        elif here == "classify" and self._cls:
            left = sum(SA.counts(x)["suggested"] for x in self._cls.values())
            state = f"{left} por confirmar" if left else ""
        pr.set_fact("hint", hint)
        pr.set_fact("state", state, "onfirmar" in state)
        self.side_photo.setPixmap(pm)
        self.side_photo_card.setVisible(here == "classify" and not pm.isNull())
        team = self.f_team.currentData() if here == "athletes" else \
            self.tables["teams"].current() if here == "teams" else ""
        self.side_teams.clear()
        for t in SM.teams_in(d) if d is not None else []:
            it = QListWidgetItem(f"{t['name']}  ·  {len(SM.athletes_of(d, t['id'], active_only=True))}")
            it.setData(Qt.UserRole, t["id"])
            self.side_teams.addItem(it)
            it.setSelected(t["id"] == team)
        n = self.side_teams.count()
        self.side_teams_card.setVisible(n > 0)
        self.side_teams.setFixedHeight(sum(self.side_teams.sizeHintForRow(i) for i in range(n)) + 12)
        if d is None:
            pr.set_next("", None)
            return
        active = [a for a in d["athletes"] if a["active"]]
        wait = sum(SM.consent_state(a) in ("pending", "tutor") for a in active)
        season = SM.item(d, "seasons", d["current"])
        photos = SM.totals(list(self._stats.values()))["photos"]
        pr.set_row("season", season["name"] if season else "")
        pr.set_row("athletes", str(len(active) or ""))
        pr.set_row("consent", (f"{wait} pendiente{'s' if wait != 1 else ''}" if wait else "al día") if active else "")
        pr.set_row("events", str(len(SM.events_in(d)) or ""))
        pr.set_row("photos", str(photos or ""))
        step = next((s["key"] for s in SM.pipeline(d, list(self._stats.values())) if s["state"] == "next"), "")
        text, key = NEXT_TEXT.get(step, ("Buscar las fotos de un deportista", "finder"))
        pr.set_next("" if key == here else text, None if key == here else (lambda: self.show_section(key)))
        pr.set_quiet(here in ("athletes", "classify"))        # allí ya hay una acción principal

    # ------------------------------------------------------------------ navegación
    def _go(self, key: str) -> None:
        self.side_timer.start()
        self.finder.side.follow(self.frame)
        if key in ("panel", "events"):
            self._refresh_stats()
        if key in ("panel", "teams", "athletes", "events", "privacy"):
            self._find_pics()
            for coll in ("teams", "athletes", "events", "consent"):
                self.tables[coll].fill_cards()
            self._fill_walls()
        if key == "classify":
            self._fill_cls_events()
            self.cl_how.setText("Caras: también se propone a quien ya tiene nombre en otro partido o fotos de referencia."
                                if self.doc and SF.active(self.doc) else "No se miran caras.")
        if key == "finder":
            self.finder.refresh()
        if key == "groups":
            self.groups.refresh()

    # ------------------------------------------------------------------ caras (D-324)
    def install_reader(self, ask: bool = True) -> bool:
        """Descarga (solo al pedirlo) el lector de dorsales de `ai_core.ocr.ppocr` en un hilo, con su huella."""
        from ai_core.ocr import ppocr as PO
        if ask and not self._ask(f"Se descargan los modelos de lectura de números (unos {PO.SIZE_MB} MB) de la página "
                                 "oficial de RapidOCR, una sola vez. Leen los dorsales en tu equipo: ninguna foto sale "
                                 "de él. ¿Descargar?"):
            return False
        self.b_ocr.setEnabled(False)
        self.b_ocr.setText("Descargando el lector de dorsales…")
        box = {"err": ""}

        def work():
            try:
                PO.install()
            except Exception as e:  # noqa: BLE001 — sin red o huella que no cuadra
                box["err"] = str(e)

        def done():
            self.b_ocr.setEnabled(True)
            self.b_ocr.setText("Descargar el lector de dorsales…")
            if box["err"]:
                self._info("No se ha podido descargar el lector de dorsales. Mira si hay conexión a internet y vuelve a "
                           "intentarlo; mientras tanto, puedes asignar las fotos a mano.\n\nDetalle: " + box["err"])
            self._load_classes() if self.doc else None

        import threading
        t = threading.Thread(target=work, daemon=True)
        t.start()
        self._ocr_wait = QTimer(self, interval=200)
        self._ocr_wait.timeout.connect(lambda: (not t.is_alive()) and (self._ocr_wait.stop(), done()))
        self._ocr_wait.start()
        return True

    def open_groups(self) -> None:
        if self.doc is not None:
            self.frame.go("groups")

    def open_group(self, pid: str) -> None:
        self.group.show_group(pid)
        self.frame.go("group")

    def permit(self, a: dict, ask: bool = True) -> bool:
        """«Apuntar permiso…» (el diálogo) o «Retirar permiso…» (pregunta antes; además no se le vuelve a reconocer)."""
        import sports.faces_ui as FUI
        if self.doc is None:
            return False
        if SM.face_auth_ok(self.doc, a)[0]:
            if ask and not self._ask(f"¿Retirar el permiso de {a['name']}? " + self._wipe_text(a)):
                return False
            SM.revoke_faces(self.doc, a["id"])
            self._wipe_person(a, "Retirar el permiso de caras")
        else:
            dlg = FUI.PermitDialog(self, self.doc, a)
            if dlg.exec() != dlg.Accepted:
                return False
            self._changed("Permiso de caras")
        self._refresh_privacy()
        return True

    def toggle_no_faces(self, a: dict, ask: bool = True) -> bool:
        """«No reconocer» (pregunta antes y borra al momento) o «Volver a reconocer»."""
        if self.doc is None:
            return False
        if a["id"] in self.doc["privacy"]["no_faces"]:
            SM.set_no_faces(self.doc, a["id"], False)
            self._changed("Volver a reconocer")
            self.save_now()
        else:
            if ask and not self._ask(f"¿No reconocer a {a['name']} por la cara? " + self._wipe_text(a)):
                return False
            SM.set_no_faces(self.doc, a["id"], True)
            self._wipe_person(a, "No reconocer")
        self._refresh_privacy()
        return True

    def _wipe_text(self, a: dict) -> str:
        n = SF.ref_count(self.cfg, self.doc, a["id"])
        refs = "su referencia" if n == 1 else f"sus {n} referencias"
        return ("Se borran ahora " + (refs + " y " if n else "") + "las propuestas por su cara sin confirmar, y no se le "
                "vuelve a proponer. Las fotos que ya confirmaste siguen siendo suyas."
                + (" Los grupos de caras que tienes a medias se cierran." if self.groups.g is not None else ""))

    def _wipe_person(self, a: dict, label: str) -> None:
        err = self._faces_wipe()
        self._changed(label)
        self.save_now()                          # que un cierre inesperado no lo deshaga
        left = SF.leftovers(self.cfg, self.doc, a["id"])
        if err or left:
            self._info(f"Ya no se reconoce a {a['name']}, pero queda por borrar: "
                       + ("; ".join(left) or err) + ". Se vuelve a intentar cada vez que abras el club.")

    def edit_face_text(self) -> None:
        import sports.faces_ui as FUI
        if self.doc is None:
            return
        dlg = FUI.TextDialog(self, self.doc)
        if dlg.exec() == QDialog.Accepted:
            self.set_face_text(dlg.value())

    def set_face_text(self, text: str | None) -> None:
        """Cambia el texto del permiso (el registro dice quién firmó otro)."""
        try:
            SM.set_face_text(self.doc, text)
        except ValueError as e:
            self._info(str(e))
            return
        self._changed("Texto del permiso")
        self.save_now()
        self._refresh_privacy()

    def _faces_wipe(self) -> str:
        """Todo lo de caras que ya no vale, fuera ahora: referencias, propuestas y grupos a medias. Devuelve el error."""
        err = self._faces_sync()
        try:
            self.groups.drop()
        except OSError as e:
            err = err or claro(e)
        return err

    def open_refs(self, a: dict) -> None:
        import sports.faces_ui as FUI
        FUI.RefsDialog(self, a).exec()
        self._refresh_privacy()

    def show_section(self, key: str) -> None:
        self.frame.go(key if key in PAGES and self.doc is not None else "panel")

    def _athlete_rows(self) -> list:
        if not self.doc:
            return []
        rows = SM.find_athletes(self.doc, self.f_text.text(), self.f_team.currentData() or None)
        return rows if self.f_inactive.isChecked() else [a for a in rows if a["active"]]

    def _team_athletes(self, iid: str = "") -> None:
        iid = iid or self.tables["teams"].current()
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
        if self.groups.g is not None and self.doc is not None:      # otro club: los grupos del de antes se terminan
            self.groups.drop()
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("sports/last", doc["id"])
        self._stats = {}
        if doc is not None:
            self._faces_sync()
        self._refresh_stats(redraw=False)
        self._refresh_all()

    def _faces_sync(self) -> str:
        """Borra referencias y sugerencias por cara de quien ya no puede tenerlas (al abrir y al guardar el club).
        Devuelve el error, si lo hay: quien retira un permiso tiene que saberlo."""
        try:
            SF.sync(self.cfg, self.doc)
        except Exception as e:        # sin DPAPI o archivo en uso: no se usa nada, pero la ventana sigue
            return claro(e)
        return ""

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
            self._info(f"No se pudo abrir el club:\n{claro(e)}")
            return
        doc = STORE.recover(self.cfg, pid, doc, lambda: self._ask(
            "Este club tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?"))
        self._set_doc(doc)

    def open_path(self, path: str) -> bool:
        """Abrir un .pfsports (doble clic o «Abrir un archivo»). Si no está en la biblioteca se copia a ella."""
        try:
            doc = STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo abrir el archivo:\n{claro(e)}")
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
                self._info(f"No se pudo guardar la copia:\n{claro(e)}")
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
        self.groups.drop()
        STORE.save(self.cfg, self.doc, version=False)
        PSTORE.delete(self.cfg, self.doc["id"])          # también sus referencias de caras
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
            self._info(claro(e))
            return
        self.open_club(r["id"])

    def save_version(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Guardar versión", "Nombre de la versión:")
        if ok:
            self.save_now()
            try:
                STORE.snapshot(self.cfg, self.doc, label.strip())
            except OSError as e:
                self.saved_lbl.setText(f"No se pudo guardar la versión: {claro(e)}")
                return
            if not self.hist.dirty():             # si guardar ha fallado, ya lo dice y no se tapa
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
        SM.keep_on_restore(doc, self.doc)
        SM.keep_faces_privacy(doc, self.doc)    # ni el registro ni un permiso retirado vuelven atrás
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
            self.side_timer.start()
        self._refresh_actions()

    def undo(self) -> None:
        self._swap(self.hist.undo() if self.hist else None)

    def redo(self) -> None:
        self._swap(self.hist.redo() if self.hist else None)

    def _swap(self, doc: dict | None) -> None:
        if doc is None:
            return
        doc = SM.keep_faces_privacy(SM.normalize(doc), self.doc)
        self.doc.clear()
        self.doc.update(doc)
        self.hist.cur = FH._dump(self.doc)
        self.save_timer.start()
        self._refresh_stats(redraw=False)
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            if self.saved_lbl.text().startswith("Cambios"):     # deshecho hasta lo guardado: ya no falta nada
                self.saved_lbl.setText("Guardado")
            return
        self._faces_sync()
        try:
            STORE.save(self.cfg, self.doc)
            self.hist.mark_saved()
            self.saved_lbl.setText("Guardado " + time.strftime("%H:%M"))
        except OSError as e:
            STORE.autosave(self.cfg, self.doc)
            self.saved_lbl.setText(f"No se pudo guardar: {claro(e)}")

    def shutdown(self) -> None:
        if self._thread is not None:
            self._thread.cancel()
            self._thread.wait(5000)
        self.thumbs.stop()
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
        if coll == "athletes" and SM.consent_state(x) == "no":
            extra += " Además ha dicho que no a su imagen: sin su ficha, SPORTS ya no podrá apartar las fotos donde sale."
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
        SM.update(self.doc, "athletes", iid, consent=dlg.values()["consent"])
        self._changed("Consentimiento")
        self.save_now()
        self._refresh_all(select={"athletes": iid, "consent": iid})
        out = self.copies_text()
        if out and self._ask(out + ".\n\n¿Quitar ahora esas copias? Van a la Papelera. Si ya se las has dado a alguien, tendrás "
                             "que pedirle que las borre."):
            self.drop_copies()
            self._refresh_panel()

    def _faces_toggled(self, on: bool) -> None:
        if self._loading or self.doc is None or on == self.doc["privacy"]["face_recognition"]:
            return
        SM.set_face_recognition(self.doc, on)
        if not on and (err := self._faces_wipe()):
            self._info(f"Está apagado y no se mira ninguna cara, pero no se han podido borrar todos los datos: {err}. "
                       "Se vuelve a intentar cada vez que abras el club.")
        self._changed("Reconocimiento de caras")
        self.save_now()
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
            self._info(f"No se pudo leer la hoja:\n{claro(e)}")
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
            self._info(f"Plantilla importada: {RO.summary(res)}."
                       + (" Falta anotar el consentimiento de los nuevos." if res["new"] else ""))

    def _run_import_dialog(self, dlg: ImportDialog) -> bool:
        return dlg.exec() == QDialog.Accepted

    # ------------------------------------------------------------------ sesiones de fotos
    def _cur_event(self) -> dict | None:
        iid = self.tables["events"].current() if self.doc else None
        return SM.item(self.doc, "events", iid) if iid else None

    def _cur_session(self) -> dict | None:
        e = self._cur_event()
        r = self.t_sess.currentRow()
        if r < 0 and e and len(e["sessions"]) == 1:        # solo hay una: no hace falta elegirla
            r = 0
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
        gone = SM.missing_like(self.doc, folder)
        if gone is not None and self._ask(f"En esa carpeta están las fotos de «{SM.event_title(self.doc, gone[0])}» que no se "
                                          "encontraban. ¿Es la misma, en otro sitio? Así no se pierde lo que ya has hecho."):
            self.find_session(folder, *gone)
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
        dlg = QProgressDialog(f"Copiando {SM.count(n, 'archivo')} a\n{dest}", "Cancelar", 0, n, self)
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
        self.open_session(self._cur_session())

    def open_session(self, s: dict | None) -> None:
        if s is None:
            return
        if not os.path.isdir(s["folder"]):
            self._info(f"No se encuentra la carpeta:\n{s['folder']}\n\nSi la has movido, usa «Decir dónde está…» en «Eventos».")
            return
        if self.host is None or not hasattr(self.host, "open_session_file"):
            return
        self.save_now()
        self.host.open_session_file(PS.open_target(s))

    def _find_button(self) -> None:
        s = self._cur_session()
        self.b_find.setVisible(s is not None and not os.path.isdir(s["folder"]))

    def find_session(self, folder: str = "", e: dict | None = None, s: dict | None = None) -> bool:
        """La carpeta de una sesión está en otro sitio: cambia solo dónde está; lo clasificado y lo copiado siguen."""
        e, s = e or self._cur_event(), s or self._cur_session()
        if e is None or s is None:
            return False
        folder = folder or QFileDialog.getExistingDirectory(self, f"¿Dónde está ahora «{s['label']}»?",
                                                            os.path.dirname(os.path.dirname(s["folder"])))
        if not folder:
            return False
        if os.path.isdir(folder) and SA.owner(PS.default_out(folder)) == ("", "") and any(
                x["action"] == "clasificar" and x["detail"].startswith(SM.event_title(self.doc, e)) for x in self.doc["log"]) and \
                not self._ask(f"En esa carpeta no hay nada clasificado. ¿Seguro que son las fotos de «{s['label']}»?"):
            return False
        try:
            old = SM.moved_session(self.doc, e, s, folder)
        except (OSError, ValueError) as x:
            self._info(claro(x))
            return False
        from workspaces import photo_delivery as FD
        FD.moved(self.cfg, old, s["folder"])                 # lo compartido desde EVENTS, también
        self._changed("Carpeta en otro sitio")
        self.save_now()
        self._refresh_stats()
        return True

    # ------------------------------------------------------------------ copias que hoy no irían
    def copies_text(self, athlete: str = "") -> str:
        """Lo copiado para los deportistas que hoy no se copiaría (permiso retirado, foto que ya no es suya…)."""
        import sports.copies as CP
        found = [x for x in CP.exposed(self.cfg, self.doc) if not athlete or x[0]["athlete"] == athlete] if self.doc else []
        return CP.text(self.doc, found)

    def drop_copies(self, athlete: str = "") -> int:
        """Esas copias, a la Papelera (solo las que nadie ha cambiado)."""
        import sports.copies as CP
        rows = [r for r, _w in CP.exposed(self.cfg, self.doc) if not athlete or r["athlete"] == athlete]
        n, left = CP.drop(self.cfg, self.doc["id"], rows)
        SM.log(self.doc, "entrega", SM.count(n, "copia quitada", "copias quitadas"))
        self._changed("Quitar copias")
        if left:
            self._info("No se han quitado, porque alguien las ha cambiado o están en uso:\n" + "\n".join(left[:8]))
        return n

    def reveal_session(self) -> None:
        s = self._cur_session()
        if s and os.path.isdir(s["folder"]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(s["folder"]))

    def unlink_session(self) -> None:
        e, s = self._cur_event(), self._cur_session()
        if s is None:
            return
        if self._ask(f"¿Quitar «{s['label']}» del evento? Las fotos y lo editado siguen en su carpeta:\n{PS.short(s['folder'])}" + (
                "" if os.path.isdir(s["folder"]) else "\n\nSi solo la has movido de sitio, di que no y usa «Decir dónde está…».")) \
                and SM.unlink_session(self.doc, e["id"], s["id"]):
            self._changed("Quitar una sesión")
            self._refresh_stats()

    # ------------------------------------------------------------------ clasificar
    def _cls_event(self) -> dict | None:
        eid = self.c_event.currentData() if self.doc else None
        return SM.item(self.doc, "events", eid) if eid else None

    def _fill_cls_events(self) -> None:
        cur = self.c_event.currentData() or (self._cur_event() or {}).get("id")
        self.c_event.blockSignals(True)
        self.c_event.clear()
        for e in (SM.events_in(self.doc) if self.doc else []):
            if e["sessions"]:
                self.c_event.addItem(f"{SM.event_title(self.doc, e)}  ·  {e['date'] or 'sin fecha'}  ·  "
                                     + SM.count(len(e["sessions"]), "sesión", "sesiones"), e["id"])
        if not self.c_event.count():
            self.c_event.addItem("Ningún evento con fotos: añade una sesión en Eventos", "")
        self.c_event.setCurrentIndex(max(0, self.c_event.findData(cur)))
        self.c_event.blockSignals(False)
        self._load_classes()

    def _load_classes(self) -> None:
        e = self._cls_event()
        self._cls = {s["id"]: SA.load(PS.out_dir(s), self.doc["id"], e["id"]) for s in e["sessions"]} if e else {}
        ai_ok = SCL.disciplines_available() and SCL.discipline_ai() is not None
        has_ocr = OCR.reader() is not None
        self.cl_tools.setText("Disciplina por foto: " + ("con la IA de escena" if ai_ok else
                                                         "no (falta el modelo de escena de EVENTS)") +
                              "  ·  Dorsales: " + ("sí" if has_ocr else
                                                   "todavía no hay lector de dorsales instalado") + ".")
        self.b_ocr.setVisible(not has_ocr)
        miss = SCL.missing_colors(self.doc, e) if e else []
        gone = [s["label"] for s in e["sessions"] if not os.path.isdir(s["folder"])] if e else []
        self.cl_warn.setText("\n".join(x for x in (
            "⚠ No encuentro la carpeta de " + ", ".join(f"«{x}»" for x in gone) + ": di dónde está en «Eventos»." if gone else "",
            "⚠ Sin colores reconocibles: " + ", ".join(miss) + ". Ponlos en la ficha del equipo o del evento para sugerir por "
            "la equipación." if miss else "") if x))
        self.cl_warn.setVisible(bool(miss or gone))
        self.b_classify.setEnabled(e is not None and self._cthread is None)
        self._refresh_classes()

    def _team_label(self, e: dict, ref: str) -> str:
        return SCL.team_name(self.doc, e, ref)

    def _cls_rows(self) -> list:
        e = self._cls_event()
        if e is None:
            return []
        st, kind = self.f_state.currentData(), self.f_kind.currentData()
        rows = []
        for s in e["sessions"]:
            d = self._cls.get(s["id"])
            if not d:
                continue
            for a in d["assign"]:
                if (not st or a["state"] == st) and (not kind or a["kind"] == kind):
                    rows.append((s, d, a))
        rows.sort(key=lambda r: (r[2]["photo"], r[2]["kind"], -r[2]["score"]))
        return rows

    def _refresh_classes(self) -> None:
        e = self._cls_event()
        rows = self._cls_rows()
        self._cls_view = rows
        self.t_cls.setRowCount(len(rows))
        thumbs: dict = {}
        for r, (s, d, a) in enumerate(rows):
            if a["kind"] == "team":
                what = "Equipo · " + self._team_label(e, a["ref"])
            else:
                ath = SM.item(self.doc, "athletes", a["ref"])
                what = (ath["name"] + (f" ({ath['number']})" if ath["number"] else "")) if ath else "Alguien que ya no está en el club"
            seq = (d["photos"].get(a["photo"]) or {}).get("seq") or ""
            vals = (a["photo"], what + (f"  ·  {a['note']}" if a["note"] else ""), SA.SOURCES[a["source"]],
                    f"{round(a['score'] * 100)} %", SA.STATES[a["state"]], seq, s["label"])
            for c, val in enumerate(vals):
                it = QTableWidgetItem(str(val))
                if c == 0:
                    tp = os.path.join(PS.out_dir(s), ".phootflow", a["photo"] + ".thumb.jpg")
                    if tp not in thumbs:
                        pm = QPixmap(tp)
                        thumbs[tp] = QIcon(pm.scaled(150, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation)) \
                            if not pm.isNull() else QIcon()
                    it.setIcon(thumbs[tp])
                self.t_cls.setItem(r, c, it)
        tot = {k: 0 for k in SA.STATES}
        for d in self._cls.values():
            for k, v in SA.counts(d).items():
                tot[k] += v
        done = sum(1 for d in self._cls.values() if d["classified"])
        self.cl_sum.setText(f"Clasificadas {done} de {SM.count(len(self._cls), 'sesión', 'sesiones')}  ·  "
                            f"{SM.count(tot['suggested'], 'sugerida')}, {SM.count(tot['confirmed'], 'confirmada')}, "
                            f"{SM.count(tot['rejected'], 'rechazada')}." if self._cls else "")
        self._cls_buttons()
        self.side_timer.start()

    def _cls_selected(self) -> list:
        rows = sorted({i.row() for i in self.t_cls.selectedIndexes()})
        return [self._cls_view[r] for r in rows if r < len(self._cls_view)]

    def _cls_buttons(self) -> None:
        sel = self._cls_selected()
        for k, todo in (("confirm", lambda a: a["state"] != "confirmed"), ("reject", lambda a: a["state"] != "rejected"),
                        ("reopen", lambda a: a["state"] != "suggested" or a["source"] == "manual")):
            self.cls_btns[k].setEnabled(any(todo(a) for _, _, a in sel))      # solo si hay algo que hacer con lo elegido
        self.cls_btns["manual"].setEnabled(len({(s["id"], a["photo"]) for s, _, a in sel}) == 1)
        self.cls_btns["high"].setEnabled(any(a["state"] == "suggested" and a["score"] >= CONFIRM_FROM
                                             for _, _, a in self._cls_view))

    def _save_cls(self, sessions: set, label: str) -> None:
        e = self._cls_event()
        for s in e["sessions"] if e else []:
            if s["id"] in sessions:
                try:
                    SA.save(PS.out_dir(s), self._cls[s["id"]])
                except OSError as x:                 # la carpeta se ha movido o el disco no está
                    self._info(f"No se ha guardado: {claro(x)}")
                    self._load_classes()
                    return
        SM.log(self.doc, "clasificar", f"{SM.event_title(self.doc, e)}: {label}")
        self._changed(label)
        self._refresh_classes()

    def decide_selected(self, state: str) -> int:
        touched, n = set(), 0
        for s, d, a in self._cls_selected():
            if state == "confirmed" and a["state"] != "confirmed":
                SA.confirm(d, a["id"])
            elif state == "rejected" and a["state"] != "rejected":
                SA.reject(d, a["id"])
            elif state == "suggested" and (a["state"] != "suggested" or a["source"] == "manual"):
                SA.reopen(d, a["id"])
            else:
                continue
            touched.add(s["id"])
            n += 1
        if n:
            word = {"confirmed": "confirmada", "rejected": "rechazada", "suggested": "vuelta a sugerir"}[state]
            self._save_cls(touched, SM.count(n, word, "vueltas a sugerir" if state == "suggested" else ""))
        return n

    def confirm_high(self) -> int:
        n, touched = 0, set()
        for s, d, a in list(self._cls_view):
            if a["state"] == "suggested" and a["score"] >= CONFIRM_FROM:
                SA.confirm(d, a["id"])
                touched.add(s["id"])
                n += 1
        if n:
            self._save_cls(touched, f"{SM.count(n, 'confirmada')} con ≥ {int(CONFIRM_FROM * 100)} %")
        return n

    def _choose_target(self, e: dict) -> tuple[str, str] | None:
        opts = [(f"Equipo · {self._team_label(e, r)}", "team", r) for r in SCL.palettes(self.doc, e)]
        ath = SCL.event_athletes(self.doc, e)
        opts += [(t, "athlete", a["id"]) for t, a in zip(SM.athlete_labels(self.doc, ath), ath)]
        if not opts:
            self._info("Este evento no tiene equipos ni deportistas.")
            return None
        text, ok = QInputDialog.getItem(self, "Asignar a mano", "Esta foto es de:", [o[0] for o in opts], 0, False)
        if not ok:
            return None
        o = next(o for o in opts if o[0] == text)
        return o[1], o[2]

    def assign_manual(self, target: tuple[str, str] | None = None) -> bool:
        sel = self._cls_selected()
        e = self._cls_event()
        if not sel or e is None:
            return False
        s, d, a = sel[0]
        target = target or self._choose_target(e)
        if not target:
            return False
        SA.set_manual(d, a["photo"], target[0], target[1])
        self._save_cls({s["id"]}, f"{a['photo']} asignada a mano")
        return True

    def classify_event(self, force: bool = False, wait: bool = False) -> None:
        """`wait` (pruebas): espera al hilo y termina aquí mismo."""
        e = self._cls_event()
        if e is None or self._cthread is not None:
            return
        sessions = [s for s in e["sessions"] if os.path.isdir(s["folder"])]
        if not any(SCL.analysis_rows(s) for s in sessions):
            self._info("Ninguna sesión de este evento está analizada todavía. Ábrela en EVENTS y analízala primero.")
            return
        self.save_now()
        dlg = QProgressDialog("Clasificando…", "Cancelar", 0, 0, self)
        dlg.setWindowTitle("Clasificar fotos")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(400)
        th = ClassifyThread(self.doc, e, sessions, force, cfg=self.cfg)
        self._cthread = th
        self.b_classify.setEnabled(False)

        def prog(a, b, label):
            dlg.setMaximum(b)
            dlg.setValue(a)
            dlg.setLabelText(label if label == SF.GET_TEXT else f"Clasificando {label}: {a} de {b}")
        th.progress.connect(prog)
        dlg.canceled.connect(th.cancel)
        th.finished.connect(lambda: self._classify_done(th, dlg, e["id"]))
        th.start()
        if wait:
            th.wait()
            self._classify_done(th, dlg, e["id"])

    def _classify_done(self, th: ClassifyThread, dlg: QProgressDialog, eid: str) -> None:
        if self._cthread is not th:
            return
        self._cthread = None
        dlg.close()
        if th.error:
            self._info(f"No se pudo clasificar:\n{th.error}")
        elif th.note:
            self._info(th.note)
        e = SM.item(self.doc, "events", eid) if self.doc is not None else None
        if e is None:
            return
        reps = th.reports
        if reps:
            teams: dict = {}
            for r in reps:
                for k, v in r["teams"].items():
                    teams[k] = teams.get(k, 0) + v
            bits = [SM.count(sum(r["photos"] for r in reps), "foto"),
                    ", ".join(f"{self._team_label(e, k)}: {v}" for k, v in teams.items()) or "sin equipo sugerido",
                    f"{sum(r['athletes'] for r in reps)} con deportista sugerido",
                    SM.count(sum(r["sequences"] for r in reps), "secuencia")]
            other = sum(len(r["other_sport"]) for r in reps)
            if other:
                bits.append(f"{other} parecen de otro deporte")
            SM.log(self.doc, "clasificar", f"{SM.event_title(self.doc, e)}: " + " · ".join(bits))
            self._changed("Clasificar fotos")
        self._load_classes()

    # ------------------------------------------------------------------ pintar
    def _refresh_stats(self, redraw: bool = True) -> None:
        self._stats = {s["id"]: SM.session_stats(s) for s in SM.all_sessions(self.doc)} if self.doc else {}
        if redraw:
            self._refresh_panel()
            self._refresh_sessions()

    # ------------------------------------------------------------------ fichas con su foto
    def _find_pics(self) -> None:
        """Una foto para cada partido, equipo y deportista: de lo ya confirmado en Clasificar, y sin abrir ningún original.
        De un deportista, solo con el permiso en regla y mejor si sale solo."""
        pics: dict = {}
        alone: set = set()
        d = self.doc
        allowed = {a["id"] for a in d["athletes"] if SM.consent_state(a) == "ok"} if d else set()
        for e in reversed(SM.events_in(d, "")) if d else []:
            for s in e["sessions"]:
                base = os.path.join(PS.out_dir(s), ".phootflow")
                try:
                    names = sorted(x for x in os.listdir(base) if x.endswith(".thumb.jpg"))
                except OSError:                                   # sin analizar, o el disco no está
                    continue
                got = SA.load(PS.out_dir(s), d["id"], e["id"])
                people: dict = {}
                for a in got["assign"]:
                    if a["state"] == "confirmed" and a["photo"] + ".thumb.jpg" in names:
                        path = os.path.join(base, a["photo"] + ".thumb.jpg")
                        if a["kind"] == "team":
                            pics.setdefault(a["ref"], path)
                        else:
                            people.setdefault(path, set()).add(a["ref"])
                for path, who in people.items():
                    for ref in who & allowed:
                        if ref not in pics or len(who) == 1 and ref not in alone:
                            pics[ref] = path
                            if len(who) == 1:
                                alone.add(ref)
                if names:
                    pics.setdefault(e["id"], next(iter(people), os.path.join(base, names[len(names) // 2])))
            for ref in e["teams"] if e["id"] in pics else ():     # sin una suya confirmada, la de su partido
                pics.setdefault(ref, pics[e["id"]])
        self._pics = pics

    def _kit(self, t: dict | None) -> str:
        """El color principal de la equipación de un equipo, o el del club."""
        return next(iter(SK.hex_colors((t or {}).get("colors") or self.doc["colors"])), "")

    def _team_card(self, t: dict) -> WC.Item:
        n = len(SM.athletes_of(self.doc, t["id"], active_only=True))
        return WC.Item(t["id"], t["name"], " · ".join(x for x in (self.sports.get(t["sport"], t["sport"]), SC.categories().get(t["category"], "")) if x),
                       pic=self._pics.get(t["id"], ""), who=(t["name"],), color=self._kit(t),
                       mark=" · ".join(x for x in (SM.count(n, "deportista"), t["coach"]) if x))

    def _athlete_card(self, a: dict) -> WC.Item:
        teams = [t for t in self.doc["teams"] if t["id"] in a["teams"]]
        here = next((t for t in teams if t["season"] == self.doc["current"]), teams[0] if teams else None)
        pic, state = self._pics.get(a["id"], ""), SM.consent_state(a)
        tag = " · ".join(x for x in (a["number"] if pic else "", "" if a["active"] else "Baja", "Menor" if a["minor"] else "") if x)
        return WC.Item(a["id"], a["name"], " · ".join(x for x in (a["position"], ", ".join(t["name"] for t in teams)) if x), tag, pic, (a["name"],),
                       a["number"], self._kit(here), SM.CONSENT_TEXT[state], "ok" if state == "ok" else "warn", not a["active"])

    def _consent_card(self, a: dict) -> WC.Item:
        c, k = self._athlete_card(a), a["consent"]
        c.note = f"Imagen: {SM.CONSENT[k['image']].lower()} · Publicar: {SM.CONSENT[k['publish']].lower()}"
        return c

    def _event_card(self, e: dict) -> WC.Item:
        t = next((t for t in self.doc["teams"] if t["id"] in e["teams"]), None)
        day = dt.date.fromisoformat(e["date"]).strftime("%d/%m/%Y") if e["date"] else "Sin fecha"
        n = sum((self._stats.get(s["id"]) or {}).get("photos", 0) for s in e["sessions"])
        sides = [t["name"] if t else self.doc["name"], e["rival"]]
        return WC.Item(e["id"], SM.event_title(self.doc, e), " · ".join(x for x in (e["competition"] or SM.EVENT_KINDS[e["kind"]], e["round"], e["place"]) if x),
                       f"{day} {e['time']}".strip(), self._pics.get(e["id"], ""), tuple(x for x in (sides if e["home"] else sides[::-1]) if x),
                       e["score"], self._kit(t) if e["score"] else "",
                       " · ".join(x for x in (SM.EVENT_STATUS[e["status"]], e["score"], SM.count(n, "foto") if n else "") if x),
                       "ok" if n else "", e["status"] == "cancelado")

    def _fill_walls(self) -> None:
        """El panel: la foto grande, los partidos (primero los que vienen) y los equipos."""
        d = self.doc
        today = dt.date.today().isoformat()
        es = SM.events_in(d) if d else []
        coming = [e for e in es if e["date"] >= today]
        es = coming + [e for e in reversed(es) if e not in coming]
        self.w_games.fill([self._event_card(e) for e in es])
        self.w_teams.fill([self._team_card(t) for t in SM.teams_in(d)] if d else [])
        pic = next((self._pics[e["id"]] for e in es if self._pics.get(e["id"])), "")
        self.p_cover.show_photo(pic, (d["name"],) if d else ())

    def _open_event(self, iid: str) -> None:
        self.show_section("events")
        self.tables["events"]._picked(iid)

    def _fill_open(self) -> None:
        """Los clubes guardados, con el abierto señalado."""
        self.m_open.clear()
        ps = STORE.list_projects(self.cfg)
        for p in ps:
            a = self.m_open.addAction(p["name"], lambda i=p["id"]: self.open_club(i))
            a.setCheckable(True)
            a.setChecked(self.doc is not None and p["id"] == self.doc["id"])
        self.m_open.setEnabled(bool(ps))

    def _refresh_all(self, select: dict | None = None) -> None:
        select = select or {}
        has = self.doc is not None
        self._loading = True
        try:
            self.name.setEnabled(has)
            self.name.setText(self.doc["name"] if has else "")        # sin club, «Sin club abierto»
            if not has:
                self.saved_lbl.setText("")
            self.season.clear()
            if has:
                for s in self.doc["seasons"]:
                    self.season.addItem(s["name"], s["id"])
                self.season.setCurrentIndex(max(0, self.season.findData(self.doc["current"])))
            self.season.setEnabled(has)
            for key in PAGES[1:]:
                self.frame.set_enabled(key, has)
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
        self._find_pics()
        for coll, t in self.tables.items():
            t.refresh(select.get(coll))
        self._fill_walls()
        self._refresh_panel()
        self._refresh_sessions()
        if self.frame.current() == "classify":
            self._fill_cls_events()
        self._fill_clubs()
        self._refresh_actions()
        self.side_timer.start()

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
        if hasattr(self, "permits"):
            self.permits.refresh()
        if d is None:
            self.pr_state.setText("")
            self.log_list.clear()
            return
        self.pr_state.setText("" if SF.global_on() else "Está apagado en Ajustes › Privacidad: no se mira ninguna cara.")
        self.pr_state.setVisible(not SF.global_on())
        self.log_list.clear()
        for x in reversed(d["log"][-300:]):
            it = QListWidgetItem(time.strftime("%d/%m/%Y %H:%M", time.localtime(x["t"])) + f"  ·  {x['action']}  ·  {short_paths(x['detail'])}")
            it.setToolTip(x["detail"])                       # la carpeta entera, al pasar por encima
            self.log_list.addItem(it)

    def _refresh_panel(self) -> None:
        has = self.doc is not None
        self.p_actions.setVisible(has)
        self.b_new.setVisible(has)
        self.p_first.setVisible(not has)
        for w in (self.p_hero, self.p_games, self.p_teams):
            w.setVisible(has)
        VK.clear_layout(self.steps_row)
        if not has:
            self.p_title.setText(TITLE)
            self.p_meta.setText("El club abierto: en qué paso está, los próximos eventos y lo que hay que revisar.")
            for lab in (self.p_next, self.p_warn):
                lab.setText("")
            self.p_warn.hide()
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
            b = QPushButton(("✓ " if step["state"] == "done" else "") + step["label"])
            b.setObjectName({"done": "stepDone", "next": "stepNext"}.get(step["state"], "step"))
            b.setEnabled(step["state"] != "unavailable")
            b.setToolTip(step["detail"] if step["state"] != "unavailable"
                         else f"Todavía no está en esta versión de {TITLE}")
            if step["key"] in PAGES:
                b.clicked.connect(lambda _=False, k=step["key"]: self.show_section(k))
            self.steps_row.addWidget(b)
        nxt = SM.next_events(d)
        self.p_next.setText("Próximos: " + "  ·  ".join(
            f"{dt.date.fromisoformat(e['date']).strftime('%d/%m')} {e['time']} {SM.event_title(d, e)}".replace("  ", " ")
            for e in nxt) if nxt else "Sin eventos previstos.")
        warn = [x for x in (SM.lost_text(d), self.copies_text()) if x]
        pend = [a for a in d["athletes"] if a["active"] and SM.consent_state(a) == "pending"]
        if pend:
            warn.append(f"{SM.count(len(pend), 'deportista')} con el consentimiento pendiente")
        tutor = [a for a in d["athletes"] if a["active"] and SM.consent_state(a) == "tutor"]
        if tutor:
            warn.append(f"{SM.count(len(tutor), 'menor', 'menores')} con «sí» pero sin quién firma")
        for t, n, xs in SM.number_clashes(d)[:3]:
            warn.append(f"dorsal {n} repetido en {t['name']} ({', '.join(a['name'] for a in xs)})")
        self.p_warn.setText("⚠ " + "; ".join(warn) + "." if warn else "")
        self.p_warn.setVisible(bool(warn))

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
                    st["analyzed"], st["kept"], st["exported"], PS.short(s["folder"]))
            for c, val in enumerate(vals):
                it = QTableWidgetItem(str(val))
                if c == len(vals) - 1:
                    it.setToolTip(s["folder"])
                self.t_sess.setItem(r, c, it)
        for b in self.sess_btns[:2]:
            b.setEnabled(e is not None)
        self._find_button()
        self.t_sess.needs_sync()

    def _fill_clubs(self) -> None:
        self.club_list.clear()
        rows = [dict(p, **SM.summary(self.doc), name=self.doc["name"]) if self.doc and p["id"] == self.doc["id"]
                else p for p in STORE.list_projects(self.cfg)]     # el abierto, con lo que aún no se ha guardado
        for p in SM.search(rows, self.search.text()):
            bits = [x for x in (SM.ORG_KINDS.get(p.get("kind"), ""), p.get("city"), p.get("season")) if x]
            it = QListWidgetItem(f"{p['name']}\n{' · '.join(bits)}  ·  "
                                 f"{SM.count(p.get('teams', 0), 'equipo')}, {SM.count(p.get('athletes', 0), 'deportista')}")
            it.setData(Qt.UserRole, p["id"])
            if self.doc and p["id"] == self.doc["id"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.club_list.addItem(it)
        self.p_side.setVisible(len(rows) > (1 if self.doc else 0))
