"""NIGHTLIFE STUDIO: la ventana del espacio (Qt). Lógica en nightlife/model, nightlife/store y
workspaces/photo_sessions. Hecha con el kit común de los workspaces (`workspaces/view_kit.py`,
docs/estilo_comun.md §2): sin QSS ni colores propios; el color del espacio solo está en el logo de la cabecera.

Secciones (docs/nightlife_studio_arquitectura.md). Las que aún no existen salen del catálogo (`add_planned`) con
candado y «Próximamente»:
- Panel: los pasos del flujo con su estado real, el resumen de fotos y la lista de eventos (buscar, abrir, nuevo).
- Evento: tipo, fechas, recinto, promotor, organizador, fotógrafos, artistas y DJs con su franja, horario de la
  noche, privacidad (evento privado, hay menores) y notas.
- Fotos: las sesiones de Events del evento. «Importar fotos» copia desde una tarjeta o carpeta (nunca mueve ni
  borra); «Enlazar» añade una carpeta que ya existe; «Abrir en EVENTS» la analiza, revisa y exporta como siempre.
- Descarte (`cull_view`), Galería y Entrega (`share_view`) y Privacidad (`privacy_view`): sobre las mismas fotos (`hub`).
- Presets: «Presets de noche…» abre la biblioteca de Events (`event_presets_ui.open_for`); aquí no hay otra.
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPlainTextEdit, QProgressDialog, QPushButton, QTableWidget,
                               QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

import celebration.thumbs as CT
import flow_history as FH
import icons as I
import nightlife.cull_view as NCV
import nightlife.delivery as ND
import nightlife.hub as NH
import nightlife.model as NM
import nightlife.photos as NP
import nightlife.privacy_view as NPV
import nightlife.share_view as NSV
import ui as UI
from nightlife.store import STORE
from workspaces import photo_sessions as PS
import workspaces.photowall as PW
import workspaces.space_help as SHELP
from workspaces import view_kit as VK
from workspaces.strip_icons import LazyIcons, blank, fit_to_current
from textos import claro

APP = "PhootFlow"
TITLE = "NIGHTLIFE STUDIO"
PANEL_TITLE = "Nightlife Studio"    # h1 del Panel sin evento: el nombre del espacio, como los demás
PHOTO_PAGES = ("cull", "gallery", "delivery", "privacy")
SESSION_COLS = ("Sesión", "Fotógrafo/a", "Fotos", "Analizadas", "Conservadas", "Exportadas", "Carpeta")


def _label(text: str, kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


def _split(text: str) -> list[str]:
    return [x.strip() for x in text.replace(";", ",").split(",") if x.strip()]


def _buttons(*specs) -> UI.FlowLayout:
    """Botones secundarios (texto, icono, función, ayuda); los que no caben siguen debajo."""
    row = UI.FlowLayout()
    for text, icon, fn, tip in specs:
        b = VK.button(text, "ghost", icon, tip)
        b.clicked.connect(fn)
        row.addWidget(b)
    return row


class _ImportThread(QThread):
    """Copia en segundo plano (miles de RAW tardan minutos): `photo_sessions.import_photos`."""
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


class NightlifeView(QWidget):
    def __init__(self, cfg_dir: str, host=None):
        super().__init__()
        self.cfg = cfg_dir
        self.host = host
        self.qs = QSettings(APP, APP)
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self._loading = False
        self._read_of = None
        self._stats: list[dict] = []
        self._cur_slot = ""
        self._slot_photos: dict[str, int] = {}
        self._thread: _ImportThread | None = None
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = VK.WorkspaceFrame("nightlife")
        v.addWidget(self.frame)
        self._topbar()
        self.nav, self.pages = self.frame.nav, self.frame.pages
        self.hub = NH.Hub(self)
        self.frame.add_page("panel", "Panel", "party", self._panel_page())
        self.frame.add_page("event", "Evento", "info", self._event_page())
        self.frame.add_page("photos", "Fotos", "image", self._photos_page())
        self.cull, self.share, self.priv = (NCV.CullSection(self, self.hub), NSV.ShareSection(self, self.hub),
                                            NPV.PrivacySection(self, self.hub))
        self.frame.add_page("cull", "Descarte", "check", self.cull.page)
        self.frame.add_page("gallery", "Galería", "send", self.share.gallery)
        self.frame.add_page("delivery", "Entrega", "folder", self.share.delivery)
        self.frame.add_page("privacy", "Privacidad", "lock", self.priv.page)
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
        """Cabecera del kit: eventos, nombre editable, estado de guardado, deshacer y rehacer."""
        fr = self.frame
        b = UI.icon_button("folder", "Eventos: nuevo, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nuevo evento", self.new_event)
        m.addAction(I.icon("open", 16), "Abrir un archivo de evento…", self.open_file)
        a1 = m.addAction("Duplicar este evento (sin sus sesiones)", self.duplicate_event)
        m.addSeparator()
        a2 = m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version)
        a3 = m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.open_versions)
        m.addSeparator()
        a4 = m.addAction(I.icon("trash", 16), "Eliminar este evento (a la papelera)", self.delete_event)
        VK.menu_needs(m, lambda: self.doc is not None, a1, a2, a3, a4)
        m.addAction("Recuperar un evento eliminado…", self.restore_deleted)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(280)
        self.name.setToolTip("Nombre del evento")
        self.name.setPlaceholderText("Sin evento abierto")
        self.name.editingFinished.connect(lambda: self.doc and self._set(
            "name", self.name.text().strip() or self.doc["name"], "Cambiar el nombre"))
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
        """El horario de la noche en la tira y las propiedades con el siguiente paso (estilo_comun §6)."""
        fr = self.frame
        self.strip = fr.strip("Horario", add=self._add_menu, add_tip="Añadir un artista o una franja",
                              empty="Aún no hay horario. Añade con ＋ los artistas y las franjas de la noche.")
        self.strip_icons = LazyIcons(self.strip, QPixmap, blank("events"))
        self.strip.picked.connect(self.pick_slot)
        self.strip.opened.connect(self._open_slot)
        self.strip.menuAsked.connect(self._slot_menu)
        for t in (self.t_art, self.t_sched):
            t.itemSelectionChanged.connect(lambda t=t: self._slot_changed(t))
        self.hub.loaded.connect(self._refresh_sides)
        self.hub.loaded.connect(self._show_photos)
        self.props = fr.props()
        for key, title in (("slot", "Franja"), ("stage", "Escenario"), ("photos", "Fotos"), ("session", "Sesión")):
            self.props.fact(key, title)
        self.props.table("Evento", [("type", "Tipo"), ("artists", "Artistas"), ("sessions", "Sesiones"),
                                    ("privacy", "Privacidad")])
        for key in PHOTO_PAGES:             # sus láminas ya traen su propia lista y su derecha
            fr.sides_for(key, strip=False, props=False)
        fit_to_current(fr)

    def _slots(self) -> list[tuple[str, dict, str]]:
        """(colección, ficha, nombre) de artistas y franjas, en el orden de la noche; sin hora, al final."""
        if not self.doc:
            return []
        rows = [("artists", a, a["name"]) for a in self.doc["artists"]] + \
               [("schedule", s, s["label"] or "Franja") for s in self.doc["schedule"]]
        return sorted(rows, key=lambda r: (2, "") if not r[1]["start"] else (int(r[1]["start"] < "12:00"), r[1]["start"]))

    def _slot(self, iid: str) -> tuple[str, dict, str] | None:
        return next((r for r in self._slots() if r[1]["id"] == iid), None)

    def pick_slot(self, iid: str) -> None:
        """Elegir en la tira: la misma fila de «Artistas y DJs» o de «Horario de la noche»."""
        got = self._slot(iid)
        self._cur_slot = iid if got else ""
        for coll, t in (("artists", self.t_art), ("schedule", self.t_sched)):
            row = next((r for r in range(t.rowCount()) if t.item(r, 0) and t.item(r, 0).data(Qt.UserRole) == iid), -1)
            t.blockSignals(True)
            t.selectRow(row) if row >= 0 else t.setCurrentItem(None)
            t.blockSignals(False)
            t.needs_sync()
        self._refresh_props()

    def _slot_changed(self, t: QTableWidget) -> None:
        it = t.item(t.currentRow(), 0) if t.currentRow() >= 0 else None
        if self._loading or it is None or it.data(Qt.UserRole) == self._cur_slot:
            return
        self.pick_slot(it.data(Qt.UserRole))
        self.strip.set_current(self._cur_slot)

    def _open_slot(self, iid: str) -> None:
        self.show_section("event")
        self.pick_slot(iid)
        got = self._slot(iid)
        if got:
            t = self.t_art if got[0] == "artists" else self.t_sched
            self.frame.pages.currentWidget().ensureWidgetVisible(t)
            t.setFocus()

    def _add_menu(self) -> None:
        if not self.doc:
            return
        m = QMenu(self)
        m.addAction("Artista o DJ…", self.add_artist)
        m.addAction("Franja del horario…", self.add_slot)
        m.exec(self.strip.b_add.mapToGlobal(self.strip.b_add.rect().bottomLeft()))

    def _slot_menu(self, iid: str, pos) -> None:
        self.strip.set_current(iid)
        self.pick_slot(iid)
        got = self._slot(iid)
        if not got:
            return
        t, label = (self.t_art, "Quitar el artista") if got[0] == "artists" else (self.t_sched, "Quitar la franja")
        m = QMenu(self)
        m.addAction(I.icon("pencil", 16), "Cambiar en «Evento»", lambda: self._open_slot(iid))
        m.addSeparator()
        m.addAction(I.icon("trash", 16), label, lambda: self._remove_row(got[0], t, label))
        m.exec(pos)

    def _refresh_sides(self) -> None:
        """El horario con la primera foto de cada actuación (cuando Events ya ha leído las horas)."""
        photos = self.hub.photos if self.doc and self.hub.doc_id == self.doc["id"] else []
        self._slot_photos, items, rows = {}, [], self._slots()
        for coll, x, name in rows:
            win = NP.window(self.doc, x)
            ps = [p for p in photos if NP.in_window(p, self.hub.day, win)] if photos and win else []
            self._slot_photos[x["id"]] = len(ps)
            kept = [p for p in ps if p["keep"]] or ps
            first = next((p for p in kept if p["fav"]), kept[0] if kept else None)
            hours = "–".join(h for h in (x["start"], x["end"]) if h) or "Sin hora"
            items.append((x["id"], name, hours + (f" · {len(ps)} fotos" if len(ps) > 1 else " · 1 foto" if ps else ""),
                          first["thumb"] if first else "", not x["start"]))
        if self._slot(self._cur_slot) is None:
            self._cur_slot = ""
        self.strip_icons.fill(items, self._cur_slot)
        self._refresh_props()

    def _refresh_props(self) -> None:
        d, pr, got = self.doc, self.props, self._slot(self._cur_slot)
        x = got[1] if got else None
        pr.set_fact("slot", " · ".join(b for b in (got[2], "–".join(h for h in (x["start"], x["end"]) if h)) if b)
                    if got else "")
        pr.set_fact("stage", x["stage"] if x else "")
        n = self._slot_photos.get(self._cur_slot, 0)
        pr.set_fact("photos", str(n) if n else "")
        s = self._cur_session() if d and self.frame.current() == "photos" else None
        st = next((b for a, b in zip(d["sessions"], self._stats) if a is s), None) if s else None
        pr.set_fact("session", f"{s['label']} · {st['photos']} fotos" if st else "")
        t = NM.totals(self._stats) if d else None
        pr.set_row("type", " · ".join(b for b in (NM.EVENT_TYPES[d["type"]], d["venue"]["name"]) if b) if d else "")
        pr.set_row("artists", str(len(d["artists"])) if d and d["artists"] else "")
        pr.set_row("sessions", f"{t['sessions']} · {t['photos']} fotos" if t and t["sessions"] else "")
        pr.set_row("privacy", " · ".join(b for b, on in (("Privado", d["privacy"]["private"]),
                                                         ("Hay menores", d["privacy"]["minors"])) if on) if d else "")
        go = self.show_section
        todo = {"event": ("Completar el evento", lambda: go("event"), "event"),
                "photos": ("Traer las fotos", lambda: go("photos"), "photos"),
                "analysis": ("Analizar en Events", self._next_analysis, ""),
                "export": ("Revisar el descarte", lambda: go("cull"), "cull"),
                "delivery": ("Enviar la galería", lambda: go("gallery"), "gallery")}
        nxt = next((todo[p["key"]] for p in (NM.pipeline(d, self._stats) if d else [])
                    if p["state"] in ("next", "todo") and p["key"] in todo and todo[p["key"]][2] != self.frame.current()),
                   None)
        pr.set_next(*(nxt[:2] if nxt else ("", None)))

    def _next_analysis(self) -> None:
        """Abre en Events la primera sesión que tiene fotos sin analizar."""
        self.show_section("photos")
        row = next((i for i, st in enumerate(self._stats) if st["photos"] > st["analyzed"]), -1)
        if row >= 0:
            self.t_sess.selectRow(row)
        self.open_in_events()

    def _panel_page(self) -> QWidget:
        page = VK.Page(PANEL_TITLE, "La noche entera: recinto, artistas, horario y las sesiones de cada fotógrafo.")
        self.p_page = page
        self.p_title, self.p_meta = page.h1, page.sub
        b_new = page.primary("  Nuevo evento", "plus")
        b_new.clicked.connect(self.new_event)
        main, side = VK.Card("La noche"), VK.Card("Tus eventos")
        self.p_main = main
        self.p_steps = page.add(QWidget())
        self.steps_row = UI.FlowLayout(self.p_steps)        # si no caben en una línea, siguen debajo
        self.p_summary = _label("", "muted")
        main.add(self.p_summary)
        self.p_warn = VK.note("", "warn")
        main.add(self.p_warn)
        self.p_actions = QWidget()
        acts = _buttons(
            ("  Importar fotos…", "down", self.import_photos,
             "Copia las fotos de una tarjeta o carpeta a una carpeta nueva del evento (no borra nada)"),
            ("  Enlazar una sesión…", "folder", self.link_session,
             "Añade una carpeta de sesión que ya tienes (no se copia ni se toca)"),
            ("  Ficha del evento", "info", lambda: self.show_section("event"), ""))
        acts.setContentsMargins(0, 10, 0, 0)
        self.p_actions.setLayout(acts)
        main.add(self.p_actions)
        self.p_empty = VK.Card()
        blank_ = self.p_empty.add(VK.Blank("nightlife", "", "", "", lambda: self.link_session() if self.doc else self.new_event()), 1)
        self.p_blank_t, self.p_blank, self.b_blank = blank_.title, blank_.text, blank_.button
        self.p_wall = PW.PhotoWall(self.hub.big, NH.color(), name="Las fotos de la noche")
        self.p_wall.grid.opened.connect(self._from_panel)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por nombre, recinto, tipo o fecha")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self._fill_events())
        side.add(self.search)
        self.ev_list = QListWidget()
        self.ev_list.setObjectName("list")
        self.ev_list.setMinimumHeight(130)
        self.ev_list.itemDoubleClicked.connect(lambda it: self.open_event(it.data(Qt.UserRole)))
        side.add(self.ev_list, 1)
        row = side.add(_buttons(("Abrir", "open", lambda: self.ev_list.currentItem() and
                           self.open_event(self.ev_list.currentItem().data(Qt.UserRole)), ""),
                          ("Nuevo", "plus", self.new_event, "")))
        VK.needs(self.ev_list, row.itemAt(0).widget())
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.p_wall, 1)
        lv.addWidget(self.p_empty, 1)
        PW.beside(page, (left, 5), (PW.column((main, 0), (side, 1)), 2))
        return page

    def _from_panel(self, key: str) -> None:
        """Una foto del Panel, en grande, en «Descarte» (con lo que se propone para ella)."""
        self.show_section("cull")
        self.cull.open_list("La noche", [t.key for t in self.p_wall.grid.tiles], key)

    def _tiles(self, sid: str = "") -> list:
        """Las fotos leídas de este evento (o de una de sus sesiones), sin las que ya descartaste."""
        if self.doc is None or self.hub.doc_id != self.doc["id"]:
            return []
        have = {s["id"] for s in self.doc["sessions"]}
        return [CT.Tile(p["key"], p["thumb"] or p["path"], "plain" if p["keep"] else "out", p["stem"], f"{p['time']:%H:%M}" if p["time"] else "", fav=p["fav"],
                        tip="Verla en grande", actions=False) for p in self.hub.photos if p["session"]["id"] in have and (p["session"]["id"] == sid if sid else p["keep"])]

    def _show_photos(self) -> None:
        """Lo grande del Panel y de «Fotos», con lo que se sabe ahora."""
        tiles = self._tiles()
        self.p_wall.set_tiles(tiles)
        self.p_wall.setVisible(bool(tiles))
        self.p_empty.setVisible(not tiles)
        has, some = self.doc is not None, bool(self.doc and self.doc["sessions"])
        wait = some and self.hub.reader is not None
        self.p_blank_t.setText("Leyendo las fotos…" if wait else "Aún no hay fotos analizadas" if some else "¿Dónde están las fotos?" if has else "Tu primera noche")
        self.p_blank.setText("" if wait else "Analiza la sesión en EVENTS y aquí se verán." if some else "Enlaza la sesión de cada fotógrafo: no se copia ni se mueve nada." if has else
                             "Un evento reúne la noche entera: recinto, artistas y DJs, horario y las sesiones de cada fotógrafo. Las fotos se analizan, "
                             "revisan y exportan en EVENTS; aquí se organizan.")
        self.b_blank.setText("  Enlazar una sesión…" if has else "  Nuevo evento")
        self.b_blank.setVisible(not some)
        s = self._cur_session()
        self.s_wall.set_tiles(self._tiles(s["id"]) if s else tiles)
        self.s_wall.setVisible(bool(self.s_wall.grid.tiles))

    def _read_photos(self) -> None:
        """Las fotos, en su hilo, si aún no se han leído las de estas sesiones."""
        d = self.doc
        if d is not None and d["sessions"] and self._read_of != (now := (d["id"], [s["folder"] for s in d["sessions"]])):
            self._read_of = now
            self.hub.reload()

    def _event_page(self) -> QWidget:
        page = VK.Page("Evento", "La ficha de la noche: lo que sirve para nombrar sesiones, galerías y entregas.")
        card = page.card("Ficha del evento")
        f = QFormLayout()
        self.e_type = QComboBox()
        for k, name in NM.EVENT_TYPES.items():
            self.e_type.addItem(name, k)
        self.e_type.activated.connect(lambda _: self._set("type", self.e_type.currentData(), "Cambiar el tipo"))
        f.addRow("Tipo", self.e_type)
        self.fields: dict[str, QLineEdit] = {}
        for key, label, hint in (("date", "Fecha", "AAAA-MM-DD"), ("end_date", "Termina", "AAAA-MM-DD (si dura más de un día)"),
                                 ("venue.name", "Recinto", "Sala, club o recinto"), ("venue.room", "Sala o escenario", ""),
                                 ("venue.location", "Ubicación", "Ciudad o dirección"),
                                 ("promoter", "Promotor", ""), ("organizer", "Organizador", ""),
                                 ("photographers", "Fotógrafos", "Separados por comas"),
                                 ("tags", "Etiquetas", "Separadas por comas")):
            e = QLineEdit()
            e.setPlaceholderText(hint)
            e.editingFinished.connect(lambda key=key, e=e: self._set_field(key, e.text()))
            self.fields[key] = e
            f.addRow(label, e)
        card.add(f)
        self.e_warn = VK.note("", "warn")
        card.add(self.e_warn)

        card = page.card("Artistas y DJs")
        self.t_art = self._table(("Nombre", "Papel", "Empieza", "Termina", "Escenario"))
        self.t_art.verticalHeader().setDefaultSectionSize(42)  # el papel es una lista: su fila, más alta que ella
        self.t_art.itemChanged.connect(lambda it: self._table_edit("artists", self.t_art, it))
        card.add(self.t_art)
        row = card.add(_buttons(("  Añadir artista o DJ", "plus", self.add_artist, ""),
                                ("  Quitar", "trash", lambda: self._remove_row("artists", self.t_art, "Quitar el artista"),
                                 "")))
        VK.needs(self.t_art, row.itemAt(1).widget(), tip="Elige antes un artista de la tabla")

        card = page.card("Horario de la noche")
        self.t_sched = self._table(("Franja", "Empieza", "Termina", "Escenario"))
        self.t_sched.itemChanged.connect(lambda it: self._table_edit("schedule", self.t_sched, it))
        card.add(self.t_sched)
        row = card.add(_buttons(("  Añadir franja", "plus", self.add_slot, ""),
                                ("  Quitar", "trash", lambda: self._remove_row("schedule", self.t_sched, "Quitar la franja"),
                                 "")))
        VK.needs(self.t_sched, row.itemAt(1).widget(), tip="Elige antes una franja de la tabla")

        card = page.card("Privacidad")
        self.c_private = QCheckBox("Evento privado (las fotos no se publican sin permiso)")
        self.c_private.toggled.connect(lambda on: self._loading or self.priv.set_private(on))
        self.c_minors = QCheckBox("Hay menores en el evento (se marca a mano; PhootFlow no estima edades)")
        self.c_minors.toggled.connect(lambda on: self._set("privacy.minors", on, "Hay menores"))
        card.add(self.c_private)
        card.add(self.c_minors)
        card = page.card("Notas")
        self.e_notes = QPlainTextEdit()
        self.e_notes.setPlaceholderText("Acreditación, accesos, restricciones del recinto o del artista, contactos…")
        self.e_notes.setMaximumHeight(140)
        self.e_notes.textChanged.connect(lambda: self._set("notes", self.e_notes.toPlainText(), "Notas", "notes"))
        card.add(self.e_notes)
        return page

    def _table(self, cols) -> QTableWidget:
        t = QTableWidget(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.verticalHeader().setVisible(False)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        t.setMinimumHeight(150)
        return t

    def _photos_page(self) -> QWidget:
        page = VK.Page("Fotos", "Cada sesión es una carpeta de EVENTS (una por fotógrafo o por parte de la noche). "
                                "Enlazarla no copia ni mueve nada; importar copia desde la tarjeta y nunca borra el "
                                "origen. El análisis, la revisión y la exportación se hacen en EVENTS.")
        b = page.primary("  Importar fotos…", "down", "Copiar desde una tarjeta o carpeta")
        b.clicked.connect(self.import_photos)
        card = page.card("Sesiones de fotos")
        self.t_sess = QTableWidget(0, len(SESSION_COLS))
        self.t_sess.setHorizontalHeaderLabels(SESSION_COLS)
        self.t_sess.verticalHeader().setVisible(False)
        self.t_sess.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_sess.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t_sess.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_sess.setTextElideMode(Qt.ElideLeft)            # de la carpeta importa el final
        self.t_sess.horizontalHeader().setMinimumSectionSize(84)
        self.t_sess.horizontalHeader().setSectionResizeMode(len(SESSION_COLS) - 1, QHeaderView.Stretch)
        self.t_sess.setMinimumHeight(110)
        self.t_sess.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.t_sess.doubleClicked.connect(lambda _: self.open_in_events())
        card.add(self.t_sess)
        self.s_total = _label("", "muted")
        card.add(self.s_total)
        row = card.add(_buttons(
            ("  Enlazar una carpeta…", "folder", self.link_session, "Una sesión que ya está en el disco"),
            ("  Abrir en EVENTS", "open", self.open_in_events, "Analizar, revisar y exportar"),
            ("  Ver carpeta", "folder", self.reveal_session, ""),
            ("  Quitar enlace", "trash", self.unlink_session, "Las fotos siguen en su carpeta"),
            ("  Actualizar", "refresh", self._refresh_photos, "Vuelve a contar las fotos analizadas, conservadas y exportadas")))
        VK.needs(self.t_sess, *[row.itemAt(i).widget() for i in (1, 2, 3)],
                 when=lambda: self._cur_session() is not None, tip="Elige antes una sesión de la tabla")
        self.b_looks = VK.button("Presets de noche…", "ghost", "", "Abre la biblioteca de presets de EVENTS con las fotos de esta "
                                 "sesión: antes y después, intensidad, y en todas o solo en unas")
        self.b_looks.clicked.connect(self.open_presets)
        row.addWidget(self.b_looks)
        self.b_find = VK.button("Decir dónde está…", "ghost", "folder",
                                "La carpeta se ha movido o ha cambiado de nombre: elige dónde está y sigue todo como estaba")
        self.b_find.clicked.connect(lambda: self.find_session())
        self.b_find.setVisible(False)
        row.addWidget(self.b_find)
        self.t_sess.itemSelectionChanged.connect(self._find_button)
        self.s_lost = card.add(VK.note("", "warn"))
        self.s_wall = page.add(PW.PhotoWall(self.hub.big, NH.color(), name="Las fotos de la sesión elegida, o todas"), 1)
        self.s_wall.grid.opened.connect(self._from_photos)
        self.t_sess.itemSelectionChanged.connect(self._show_photos)
        page.fill()
        return page

    def _from_photos(self, key: str) -> None:
        keys = [t.key for t in self.s_wall.grid.tiles]
        s = self._cur_session()
        self.show_section("cull")
        self.cull.open_list(s["label"] if s else "La noche", keys, key)

    # ------------------------------------------------------------------ navegación
    def _go(self, key: str) -> None:
        if key == "panel" and self.doc is not None:
            self._refresh_panel()
        if key in ("panel", "photos"):
            self._refresh_stats()
        elif key in PHOTO_PAGES and self.doc is not None:
            self.hub.reload()
        if key in ("panel", "photos"):
            self._read_photos()                          # en su hilo: las horas y las miniaturas de cada actuación
            self._show_photos()
        if key in ("event", "photos"):
            self._refresh_sides()

    def show_section(self, key: str) -> None:
        self.frame.go(key if key in self.frame.keys() else "panel")

    # ------------------------------------------------------------------ eventos
    def _open_last(self) -> None:
        if self.doc is not None:
            return
        last = self.qs.value("nightlife/last", "")
        if last in {p["id"] for p in STORE.list_projects(self.cfg)}:
            self.open_event(last)
        else:
            self._fill_events()

    def _set_doc(self, doc: dict | None) -> None:
        self.doc = doc
        self.hist = FH.History(doc) if doc is not None else None
        if doc is not None:
            self.qs.setValue("nightlife/last", doc["id"])
        self._stats = []
        self.hub.clear()
        self._refresh_stats(redraw=False)
        self._refresh_all()

    def new_event(self) -> None:
        self.save_now()
        name, ok = QInputDialog.getText(self, "Nuevo evento", "Nombre del evento:", text="Evento sin título")
        if not ok:
            return
        types = list(NM.EVENT_TYPES.values())
        kind, ok = QInputDialog.getItem(self, "Nuevo evento", "Tipo de evento:", types, 0, False)
        if not ok:
            return
        doc = NM.new_event(name.strip() or "Evento sin título", list(NM.EVENT_TYPES)[types.index(kind)])
        STORE.save(self.cfg, doc)
        self._set_doc(doc)
        self.show_section("event")

    def open_event(self, pid: str) -> None:
        if not pid:
            return
        self.save_now()
        try:
            doc = STORE.load(self.cfg, pid)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo abrir el evento:\n{claro(e)}")
            return
        doc = STORE.recover(self.cfg, pid, doc, lambda: QMessageBox.question(
            self, TITLE, "Este evento tiene cambios que no se llegaron a guardar (PhootFlow se cerró antes). "
            "¿Recuperarlos?") == QMessageBox.Yes)
        self._set_doc(doc)

    def open_path(self, path: str) -> bool:
        """Abrir un .pfnight (doble clic o «Abrir un archivo»). Si no está en la biblioteca se importa."""
        try:
            doc = STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo abrir el archivo:\n{claro(e)}")
            return False
        self.open_event(doc["id"])
        return True

    def open_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir evento", "", f"Eventos nocturnos (*{NM.EXT})")
        if p:
            self.open_path(p)

    def duplicate_event(self) -> None:
        """Para la misma sala otra noche: se copian ficha, artistas y horario; las sesiones no (son otras fotos)."""
        if not self.doc:
            return
        self.save_now()


        def clean(d):
            d.update({k: t() for k, t in NM.PER_NIGHT.items()})
            d.update(NM.normalize(d))
        self._set_doc(STORE.duplicate(self.cfg, self.doc, clean=clean))

    def delete_event(self) -> None:
        if not self.doc:
            return
        r = QMessageBox.question(self, TITLE, f"¿Mover «{self.doc['name']}» a la papelera de NIGHTLIFE STUDIO? "
                                 "Se puede recuperar desde el menú de eventos. Las fotos de sus sesiones no se tocan.")
        if r != QMessageBox.Yes:
            return
        self.save_timer.stop()
        STORE.save(self.cfg, self.doc, version=False)
        STORE.delete(self.cfg, self.doc["id"])
        self.qs.remove("nightlife/last")
        self._set_doc(None)
        self.show_section("panel")

    def restore_deleted(self) -> None:
        items = STORE.deleted_projects(self.cfg)
        if not items:
            QMessageBox.information(self, TITLE, "La papelera de NIGHTLIFE STUDIO está vacía.")
            return
        names = [f"{r['name']}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(r['deleted']))}" for r in items]
        choice, ok = QInputDialog.getItem(self, "Recuperar evento", "Evento eliminado:", names, 0, False)
        if not ok:
            return
        r = items[names.index(choice)]
        try:
            STORE.restore_deleted(self.cfg, r["folder"])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, claro(e))
            return
        self.open_event(r["id"])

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
            QMessageBox.information(self, TITLE, "Este evento todavía no tiene versiones guardadas.")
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
        NH.Hub.take(doc, self.doc)                       # lo ya enviado y lo retirado no vuelve atrás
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
        doc = NM.normalize(doc)
        NH.Hub.take(doc, self.doc)                       # deshacer no «desenvía» ni devuelve lo retirado
        self.doc.clear()
        self.doc.update(doc)
        self.save_timer.start()
        self._refresh_stats(redraw=False)
        self._refresh_all()

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or not self.hist.dirty():
            if self.saved_lbl.text().startswith("Cambios"):     # deshecho hasta lo guardado: ya no falta nada
                self.saved_lbl.setText("Guardado")
            return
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
        self.hub.stop()
        self.save_now()

    # ------------------------------------------------------------------ avisos (se sustituyen en las pruebas)
    def _info(self, text: str) -> None:
        QMessageBox.information(self, TITLE, text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    def _ask_text(self, title: str, text: str) -> str:
        t, ok = QInputDialog.getText(self, title, text)
        return t.strip() if ok else ""

    # ------------------------------------------------------------------ ficha
    def _set(self, path: str, value, label: str, key: str | None = None) -> None:
        """Cambia `path` («venue.name», «privacy.minors»…) y pasa el evento por `normalize` (lo inválido se limpia)."""
        if self._loading or self.doc is None:
            return
        *parents, last = path.split(".")
        target = self.doc
        for p in parents:
            target = target[p]
        if target.get(last) == value:
            return
        target[last] = value
        clean = NM.normalize(self.doc)
        self.doc.clear()
        self.doc.update(clean)
        self._changed(label, key or path)
        if path != "notes":
            self._refresh_all()

    def _set_field(self, key: str, text: str) -> None:
        if key in ("photographers", "tags"):
            value = _split(text)
        else:
            value = text.strip()
        if key in ("date", "end_date") and value:
            start = value if key == "date" else self.doc["date"]
            end = value if key == "end_date" else self.doc["end_date"]
            if not NM.valid_date(value) or (start and end and end < start):
                self.e_warn.setText("La fecha tiene que ser AAAA-MM-DD (y la de fin, igual o posterior). "
                                    "Se queda la que había.")
                self.fields[key].setText(self.doc[key])
                return
        self.e_warn.setText("")
        label = {"date": "Cambiar la fecha", "end_date": "Cambiar la fecha de fin"}.get(key, "Cambiar la ficha")
        self._set(key, value, label)

    def add_artist(self) -> None:
        if not self.doc:
            return
        name, ok = QInputDialog.getText(self, "Artista o DJ", "Nombre:")
        if not ok or not name.strip():
            return
        roles = list(NM.ROLES.values())
        role, ok = QInputDialog.getItem(self, "Artista o DJ", "Papel:", roles, 1, False)
        if not ok:
            return
        NM.add_artist(self.doc, name.strip(), list(NM.ROLES)[roles.index(role)])
        self._changed("Añadir artista")
        self._refresh_event()
        self._refresh_panel()

    def add_slot(self) -> None:
        if not self.doc:
            return
        label, ok = QInputDialog.getText(self, "Franja del horario", "Nombre (apertura, warm-up, cabeza de cartel…):")
        if not ok or not label.strip():
            return
        NM.add_slot(self.doc, label.strip())
        self._changed("Añadir franja")
        self._refresh_event()

    def _remove_row(self, coll: str, table: QTableWidget, label: str) -> None:
        r = table.currentRow()
        if self.doc is None or r < 0:
            return
        iid = table.item(r, 0).data(Qt.UserRole)
        if NM.remove_item(self.doc, coll, iid):
            self._changed(label)
            self._refresh_event()

    def _table_edit(self, coll: str, table: QTableWidget, it: QTableWidgetItem) -> None:
        if self._loading or self.doc is None:
            return
        iid = table.item(it.row(), 0).data(Qt.UserRole)
        keys = ("name", None, "start", "end", "stage") if coll == "artists" else ("label", "start", "end", "stage")
        k = keys[it.column()]
        if k is None:
            return
        try:
            NM.set_item(self.doc, coll, iid, **{k: it.text().strip()})
        except (KeyError, ValueError):
            pass
        self._changed("Cambiar " + ("el artista" if coll == "artists" else "el horario"), f"{coll}.{iid}.{k}")
        QTimer.singleShot(0, self._refresh_event)   # vuelve a pintar con lo saneado (horas no válidas = vacías)

    def _set_role(self, iid: str, role: str) -> None:
        if self._loading or self.doc is None:
            return
        NM.set_item(self.doc, "artists", iid, role=role)
        self._changed("Cambiar el papel")

    # ------------------------------------------------------------------ fotos
    def _cur_session(self) -> dict | None:
        r = self.t_sess.currentRow()
        if r < 0 and self.doc and len(self.doc["sessions"]) == 1:      # solo hay una: no hace falta elegirla
            r = 0
        if self.doc is None or r < 0 or r >= len(self.doc["sessions"]):
            return None
        return self.doc["sessions"][r]

    def _ask_photographer(self) -> tuple[str, bool]:
        names = self.doc["photographers"] or [""]
        p, ok = QInputDialog.getItem(self, "Fotógrafo/a", "¿Quién hizo estas fotos? (puede quedar vacío)",
                                     names, 0, True)
        return p.strip(), ok

    def link_session(self) -> None:
        if not self.doc:
            return
        d = QFileDialog.getExistingDirectory(self, "Carpeta de la sesión", self.qs.value("nightlife/dir", ""))
        if not d:
            return
        old = NM.missing_like(self.doc, d)
        if old is not None and self._ask(f"En esa carpeta están las fotos de «{old['label']}», que no se encontraba. ¿Es la "
                                         "misma, en otro sitio? Así no se pierde lo que ya has decidido."):
            self.find_session(d, old)
            return
        who, ok = self._ask_photographer()
        if not ok:
            return
        try:
            NM.link_session(self.doc, d, photographer=who)
        except ValueError as e:
            QMessageBox.warning(self, TITLE, claro(e))
            return
        self.qs.setValue("nightlife/dir", os.path.dirname(d))
        self._changed("Enlazar una sesión")
        self._refresh_stats()
        self.show_section("photos")

    def import_photos(self) -> None:
        if not self.doc or self._thread is not None:
            return
        src = QFileDialog.getExistingDirectory(self, "¿De dónde se importan? (tarjeta o carpeta)", "")
        if not src:
            return
        base = QFileDialog.getExistingDirectory(self, "¿Dónde se guarda la carpeta del evento?",
                                                self.qs.value("nightlife/dir", ""))
        if not base:
            return
        who, ok = self._ask_photographer()
        if not ok:
            return
        n = len(PS.import_candidates(src))
        if not n:
            QMessageBox.information(self, TITLE, "No hay fotos en esa carpeta.")
            return
        dest = os.path.join(base, NM.import_folder_name(self.doc, who))
        if os.path.normcase(os.path.abspath(dest)).startswith(os.path.normcase(os.path.abspath(src)) + os.sep):
            QMessageBox.warning(self, TITLE, "La carpeta de destino no puede estar dentro de la de origen.")
            return
        self.qs.setValue("nightlife/dir", base)
        dlg = QProgressDialog(f"Copiando {NM.count(n, 'archivo')} a\n{dest}", "Cancelar", 0, n, self)
        dlg.setWindowTitle("Importar fotos")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        th = _ImportThread(src, dest)
        self._thread = th
        th.progress.connect(lambda a, b: dlg.setValue(a))
        dlg.canceled.connect(th.cancel)
        th.finished.connect(lambda: self._import_done(th, dlg, dest, who))
        th.start()

    def _import_done(self, th: _ImportThread, dlg: QProgressDialog, dest: str, who: str) -> None:
        self._thread = None
        dlg.close()
        rep = th.report
        if th.error or rep is None:
            QMessageBox.warning(self, TITLE, f"No se pudo importar:\n{th.error}")
            return
        if self.doc is not None and (rep["copied"] or rep["skipped"]) and os.path.isdir(dest):
            NM.link_session(self.doc, dest, photographer=who, origin="import")
            self._changed("Importar fotos")
        msg = f"Copiadas: {rep['copied']}  ·  ya estaban: {rep['skipped']}"
        if rep["renamed"]:
            msg += f"  ·  con otro nombre (ya había otra con el mismo): {rep['renamed']}"
        if rep["errors"]:
            msg += f"\n\n{len(rep['errors'])} con error:\n" + "\n".join(rep["errors"][:8])
        if rep["copied"] + rep["skipped"] < rep["total"] and not rep["errors"]:
            msg += "\n\nImportación cancelada: lo copiado se queda y se puede seguir importando más tarde."
        msg += "\n\nLos originales no se han tocado. ¿Abrir ahora la sesión en EVENTS para analizarla?"
        self._refresh_stats()
        self.show_section("photos")
        if QMessageBox.question(self, "Importar fotos", msg) == QMessageBox.Yes:
            row = next((i for i, s in enumerate(self.doc["sessions"])
                        if os.path.normcase(s["folder"]) == os.path.normcase(os.path.abspath(dest))), -1)
            if row >= 0:
                self.t_sess.selectRow(row)
                self.open_in_events()

    def open_in_events(self) -> None:
        s = self._cur_session()
        if s is None:
            return
        if not os.path.isdir(s["folder"]):
            QMessageBox.warning(self, TITLE, f"No se encuentra la carpeta:\n{s['folder']}")
            return
        if self.host is None or not hasattr(self.host, "open_session_file"):
            return
        self.save_now()
        self.host.open_session_file(PS.open_target(s))

    def open_presets(self) -> None:
        """La biblioteca de presets de Events (la única) en su apartado de noche, con las elegidas de la sesión ya marcadas."""
        s, ev = self._cur_session(), getattr(self.host, "events", None)
        if s is None or ev is None:
            return
        import event_presets_ui as EPU
        picked = [p["path"] for p in NP.read_session(s) if p["fav"]]
        self.open_in_events()
        if getattr(self.host, "env", "events") == "events":            # la licencia o cambios sin guardar pueden impedirlo
            EPU.open_for(ev, s["folder"], "discoteca", picked)

    def reveal_session(self) -> None:
        s = self._cur_session()
        if s and os.path.isdir(s["folder"]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(s["folder"]))

    def _find_button(self) -> None:
        s = self._cur_session()
        self.b_find.setVisible(s is not None and not os.path.isdir(s["folder"]))
        self.b_looks.setEnabled(s is not None and any(st["exists"] and st["analyzed"] for x, st in zip(
            self.doc["sessions"], self._stats) if x["id"] == s["id"]))

    def find_session(self, folder: str = "", s: dict | None = None) -> bool:
        """La carpeta de una sesión está en otro sitio: cambia solo dónde está (retiradas, menores y lo enviado siguen)."""
        s = s or self._cur_session()
        if s is None:
            return False
        folder = folder or QFileDialog.getExistingDirectory(self, f"¿Dónde está ahora «{s['label']}»?",
                                                            os.path.dirname(os.path.dirname(s["folder"])))
        if not folder:
            return False
        try:
            old = NM.moved_session(self.doc, s["id"], folder)
        except (OSError, ValueError) as e:
            self._info(claro(e))
            return False
        from workspaces import photo_delivery as FD
        FD.moved(self.cfg, old, s["folder"])                 # lo compartido y las respuestas, también
        self._changed("Carpeta en otro sitio")
        self.save_now()
        self._refresh_stats()
        return True

    def unlink_session(self) -> None:
        s = self._cur_session()
        if s is None:
            return
        if self._ask(f"¿Quitar «{s['label']}» del evento? Las fotos y lo editado siguen en su carpeta:\n{PS.short(s['folder'])}" + (
                "" if os.path.isdir(s["folder"]) else "\n\nSi solo la has movido de sitio, di que no y usa «Decir dónde está…».")) \
                and NM.unlink_session(self.doc, s["id"]):
            self._changed("Quitar una sesión")
            self._refresh_stats()

    # ------------------------------------------------------------------ pintar
    def _refresh_stats(self, redraw: bool = True) -> None:
        self._stats = [NM.session_stats(s) for s in self.doc["sessions"]] if self.doc else []
        if redraw:
            self._refresh_panel()
            self._refresh_photos(recount=False)

    def _refresh_all(self) -> None:
        has = self.doc is not None
        self.name.setEnabled(has)
        self.name.setText(self.doc["name"] if has else "")
        if not has:
            self.saved_lbl.setText("")
        for key in ("event", "photos", *PHOTO_PAGES):
            self.frame.set_enabled(key, has)
        self._refresh_panel()
        self._refresh_event()
        self._refresh_photos(recount=False)
        self._fill_events()
        self._refresh_actions()
        if has and self.frame.current() in PHOTO_PAGES:
            self.hub.reload()
        elif has and self.frame.current() in ("panel", "photos"):
            self._read_photos()
        self._show_photos()

    def _refresh_actions(self) -> None:
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        if self.hist:
            self.b_undo.setToolTip("Deshacer " + self.hist.next_undo().lower() + " (Ctrl+Z)")
            self.b_redo.setToolTip("Rehacer " + self.hist.next_redo().lower() + " (Ctrl+Y)")

    def _refresh_panel(self) -> None:
        has = self.doc is not None
        self.p_main.setVisible(has)
        self.p_steps.setVisible(has)
        VK.clear_layout(self.steps_row)
        if not has:
            self.p_page.set_title(PANEL_TITLE, "La noche entera: recinto, artistas, horario y las sesiones de cada fotógrafo.")
            for lab in (self.p_summary, self.p_warn):
                lab.setText("")
            self.p_warn.setVisible(False)
            return
        d = self.doc
        when = d["date"] + (f" → {d['end_date']}" if d["end_date"] else "")
        place = ", ".join(x for x in (d["venue"]["name"], d["venue"]["room"], d["venue"]["location"]) if x)
        self.p_page.set_title(NM.EVENT_TYPES[d["type"]], "  ·  ".join(x for x in (when, place) if x))        # el nombre ya está arriba
        for i, step in enumerate(NM.pipeline(d, self._stats)):
            if i:
                self.steps_row.addWidget(_label("›", "stepLine"))
            b = QPushButton(("✓ " if step["state"] == "done" else "") + step["label"])
            b.setObjectName({"done": "stepDone", "next": "stepNext"}.get(step["state"], "step"))
            b.setEnabled(step["state"] != "unavailable")
            b.setToolTip(step["detail"])
            target = {"event": "event", "photos": "photos", "analysis": "photos", "export": "photos",
                      "look": "photos", "delivery": "gallery"}.get(step["key"])
            if target:
                b.clicked.connect(lambda _=False, t=target: self.show_section(t))
            self.steps_row.addWidget(b)
        t = NM.totals(self._stats)
        parts = [NM.count(t["sessions"], "sesión", "sesiones"), NM.count(t["photos"], "foto")]
        if t["analyzed"]:
            parts.append(NM.count(t["analyzed"], "analizada"))
        if t["reviewed"]:
            parts.append(NM.count(t["kept"], "conservada"))
        if t["exported"]:
            parts.append(NM.count(t["exported"], "exportada"))
        if d["artists"]:
            parts.append(NM.count(len(d["artists"]), "artista"))
        self.p_summary.setText("  ·  ".join(parts))
        warn = []
        if t["missing"]:
            warn.append(NP.lost_text(d) or "No se encuentra la carpeta de " + NM.count(t["missing"], "sesión", "sesiones") +
                        ". Míralo en «Fotos».")
        out = self.exposed()
        if out:
            warn.append(ND.exposed_text(out) + " Ponla al día o quita el acceso.")
        if d["privacy"]["minors"] and not d["minor_photos"]:
            warn.append("Hay menores en el evento y no has marcado en qué fotos salen: hazlo en «Privacidad».")
        self.p_warn.setText("\n".join(warn))
        self.p_warn.setVisible(bool(warn))

    def exposed(self) -> list[dict]:
        """Lo ya compartido que hoy no podría salir. Con el panel a la vista y algo enviado; si no, no se lee nada."""
        d = self.doc
        if d is None or self.frame.current() != "panel" or not any(x.get("ref") for x in d["galleries"] + d["deliveries"]):
            return []
        try:
            return ND.exposed(self.cfg, d, NP.collect(d))
        except (OSError, ValueError):
            return []

    def _refresh_event(self) -> None:
        if self.doc is None:
            return
        self._loading = True
        d = self.doc
        self.e_type.setCurrentIndex(max(0, self.e_type.findData(d["type"])))
        vals = {"date": d["date"], "end_date": d["end_date"], "venue.name": d["venue"]["name"],
                "venue.room": d["venue"]["room"], "venue.location": d["venue"]["location"],
                "promoter": d["promoter"], "organizer": d["organizer"],
                "photographers": ", ".join(d["photographers"]), "tags": ", ".join(d["tags"])}
        for k, e in self.fields.items():
            if not e.hasFocus():
                e.setText(vals[k])
        self.c_private.setChecked(d["privacy"]["private"])
        self.c_minors.setChecked(d["privacy"]["minors"])
        if self.e_notes.toPlainText() != d["notes"]:
            self.e_notes.setPlainText(d["notes"])
        self.t_art.setRowCount(0)
        for a in d["artists"]:
            r = self.t_art.rowCount()
            self.t_art.insertRow(r)
            for c, val in enumerate((a["name"], "", a["start"], a["end"], a["stage"])):
                it = QTableWidgetItem(val)
                if c == 0:
                    it.setData(Qt.UserRole, a["id"])
                if c == 1:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                self.t_art.setItem(r, c, it)
            cb = QComboBox()
            for k, name in NM.ROLES.items():
                cb.addItem(name, k)
            cb.setCurrentIndex(max(0, cb.findData(a["role"])))
            cb.activated.connect(lambda _, cb=cb, iid=a["id"]: self._set_role(iid, cb.currentData()))
            self.t_art.setCellWidget(r, 1, cb)
        self.t_sched.setRowCount(0)
        for s in NM.sorted_schedule(d):
            r = self.t_sched.rowCount()
            self.t_sched.insertRow(r)
            for c, val in enumerate((s["label"], s["start"], s["end"], s["stage"])):
                it = QTableWidgetItem(val)
                if c == 0:
                    it.setData(Qt.UserRole, s["id"])
                self.t_sched.setItem(r, c, it)
        self._loading = False
        self._refresh_sides()
        self.pick_slot(self._cur_slot)            # la fila elegida sigue elegida

    def _refresh_photos(self, recount: bool = True) -> None:
        if recount:
            self._refresh_stats(redraw=False)
            self._refresh_panel()
        sessions = self.doc["sessions"] if self.doc else []
        stats = self._stats if len(self._stats) == len(sessions) else [NM.session_stats(s) for s in sessions]
        self._stats = stats
        self.t_sess.setRowCount(0)
        for s, st in zip(sessions, stats):
            r = self.t_sess.rowCount()
            self.t_sess.insertRow(r)
            kept = str(st["kept"]) if st["reviewed"] else "—"
            vals = (s["label"], s["photographer"], str(st["photos"]), str(st["analyzed"]), kept,
                    str(st["exported"]), ("" if st["exists"] else "⚠ no se encuentra: ") + PS.short(s["folder"]))
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c == 4 and not st["reviewed"]:
                    it.setToolTip("Se sabe al revisar la sesión en EVENTS")
                if c == 6:
                    it.setToolTip(f"Fotos: {s['folder']}\nEditadas: {st['out']}")
                self.t_sess.setItem(r, c, it)
        head = self.t_sess.horizontalHeader().sizeHint().height()
        self.t_sess.setFixedHeight(head + 26 + max(1, min(5, len(sessions))) * self.t_sess.verticalHeader().defaultSectionSize())
        t = NM.totals(stats)
        self._find_button()
        lost = [s["label"] for s, st in zip(sessions, stats) if not st["exists"]]
        self.s_lost.setText("No se encuentra " + ", ".join(f"«{x}»" for x in lost) + ". Si se ha movido, elígela en la tabla y pulsa "
                            "«Decir dónde está…»: no se pierde nada. Si está en otro disco, conéctalo." if lost else "")
        self.s_lost.setVisible(bool(lost))
        self.s_total.setText(" · ".join((NM.count(t["sessions"], "sesión", "sesiones"), NM.count(t["photos"], "foto"),
                                         NM.count(t["analyzed"], "analizada"), NM.count(t["exported"], "exportada"))) if sessions else
                             "Sin sesiones todavía: importa las fotos de la tarjeta o enlaza una carpeta.")

    def _fill_events(self) -> None:
        self.ev_list.clear()
        rows = NM.search(STORE.list_projects(self.cfg), self.search.text())
        for p in rows:
            bits = [x for x in (p.get("date"), NM.EVENT_TYPES.get(p.get("type"), ""), p.get("venue")) if x]
            it = QListWidgetItem(f"{p['name']}\n{' · '.join(bits)}  ·  " + NM.count(p.get("sessions", 0), "sesión", "sesiones"))
            it.setData(Qt.UserRole, p["id"])
            if self.doc and p["id"] == self.doc["id"]:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.ev_list.addItem(it)
