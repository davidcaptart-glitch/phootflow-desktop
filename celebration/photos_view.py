"""CELEBRATION STUDIO: sección «Fotos» (Qt). Lógica en celebration/photos y celebration/model.

- Fuentes: cada carpeta es una sesión de Events (enlazada o importada de una tarjeta, copiando y sin tocar el
  origen), con quién del equipo hizo las fotos, sus cámaras y el desfase de hora de cada una.
- Relojes: desfase a mano o «Sincronizar dos cámaras» eligiendo una foto de cada una del mismo instante; avisos de
  cámaras cuyas fotos caen lejos de la cronología.
- Vista unificada: todas las fotos analizadas de todas las fuentes, por la hora corregida, filtradas por momento,
  fuente o cámara, persona (por los momentos en que sale: sin caras), conservadas y favoritas. Las fotos se pueden
  pasar a mano a otro momento o devolver al reparto por la hora.
Solo se lee la caché de Events (`.phootflow`): nada se abre, se mueve ni se borra.
"""
from __future__ import annotations

import os
import re

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QSizePolicy, QDialogButtonBox, QFileDialog,
                               QHBoxLayout, QHeaderView, QInputDialog, QListView, QListWidget, QListWidgetItem,
                               QMenu, QProgressDialog, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import celebration.model as CM
import celebration.photos as CPH
import portrait.thumbs as TH
import ui as UI
import workspaces.photo_sessions as PS
import workspaces.view_kit as VK
from textos import claro

MAX_SHOWN = 6000         # fotos a la vez en la rejilla (el resto, filtrando); cada miniatura se abre al verse
THUMB = 132
_THUMBS = TH.Thumbs()


# ------------------------------------------------------------------ desfases
def format_offset(secs: int) -> str:
    """+1:00:02 / −0:00:30 / 0 (lo que se suma al reloj de la cámara)."""
    if not secs:
        return "0"
    s = abs(int(secs))
    days, rest = divmod(s, 86400)
    h, rest = divmod(rest, 3600)
    m, sec = divmod(rest, 60)
    txt = (f"{days} d " if days else "") + f"{h}:{m:02d}:{sec:02d}"
    return ("+" if secs > 0 else "−") + txt


def parse_offset(text: str) -> int:
    """«+1:00:02», «-30», «-0:30», «2 d 1:00:00» → segundos. ValueError si no se entiende."""
    t = text.strip().replace("−", "-").replace(" ", "")
    if t in ("", "0"):
        return 0
    m = re.fullmatch(r"([+-]?)(?:(\d+)d)?(\d+(?::\d{1,2}){0,2})", t)
    if not m:
        raise ValueError(f"No se entiende el desfase «{text}». Escribe, por ejemplo, +1:00:02 o -0:30.")
    parts = [int(x) for x in m.group(3).split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, mi, s = parts
    if mi > 59 or s > 59:
        raise ValueError("Minutos y segundos van de 0 a 59.")
    v = int(m.group(2) or 0) * 86400 + h * 3600 + mi * 60 + s
    return -v if m.group(1) == "-" else v


class _ImportThread(QThread):
    """Copia en segundo plano con `photo_sessions.import_photos` (nunca mueve ni borra el origen)."""
    progress = Signal(int, int)

    def __init__(self, src: str, dest: str):
        super().__init__()
        self.src, self.dest = src, dest
        self.report: dict | None = None
        self.error = ""
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            self.report = PS.import_photos(self.src, self.dest, progress=lambda a, b: self.progress.emit(a, b),
                                           cancel=lambda: self._cancel)
        except OSError as e:
            self.error = str(e)


def _photo_item(p: dict, label: str) -> QListWidgetItem:
    it = TH.ThumbItem(_THUMBS, p, label)
    it.setData(Qt.UserRole, p["key"])
    return it


def _time_text(p: dict) -> str:
    return p["time"].strftime("%H:%M:%S") if p["time"] else "sin hora"


class SyncDialog(QDialog):
    """Elegir dos fotos del mismo instante, una de cada cámara: la de la izquierda manda."""

    def __init__(self, parent, doc: dict, photos: list[dict]):
        super().__init__(parent)
        self.setWindowTitle("Sincronizar dos cámaras")
        self.doc, self.photos = doc, photos
        self.cams = CPH.cameras(photos)
        names = {s["id"]: s["label"] for s in doc["sources"]}
        v = QVBoxLayout(self)
        v.addWidget(VK.note("Elige la misma escena en las dos cámaras (un beso, el corte de la tarta, un flash). La "
                            "hora de la cámara de la derecha se corrige para coincidir con la de la izquierda.",
                            "muted"))
        h = QHBoxLayout()
        self.combos, self.lists = [], []
        for side in range(2):
            col = QVBoxLayout()
            cb = QComboBox()
            for sid, cam, n in self.cams:
                cb.addItem(f"{cam} · {names.get(sid, sid)} ({n})", (sid, cam))
            cb.setCurrentIndex(min(side, cb.count() - 1))
            lst = QListWidget()
            lst.setViewMode(QListView.IconMode)
            lst.setIconSize(QSize(THUMB, THUMB))
            lst.setGridSize(QSize(THUMB + 16, THUMB + 32))
            lst.setUniformItemSizes(True)
            lst.setResizeMode(QListView.Adjust)
            lst.setMinimumSize(420, 420)
            cb.currentIndexChanged.connect(lambda _=0, c=cb, li=lst: self._fill(c, li))
            col.addWidget(cb)
            col.addWidget(lst, 1)
            h.addLayout(col, 1)
            self.combos.append(cb)
            self.lists.append(lst)
            self._fill(cb, lst)
        v.addLayout(h, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _fill(self, cb: QComboBox, lst: QListWidget) -> None:
        lst.clear()
        sid, cam = cb.currentData() or ("", "")
        for p in [p for p in self.photos if p["source"] == sid and p["camera"] == cam][:MAX_SHOWN]:
            lst.addItem(_photo_item(p, f"{p['when']:%H:%M:%S}" if p["when"] else "sin hora"))

    def chosen(self) -> tuple[str, str] | None:
        a, b = (li.currentItem() for li in self.lists)
        return (a.data(Qt.UserRole), b.data(Qt.UserRole)) if a and b else None


class _Fit(QObject):
    """La rejilla de todas las fotos: el ancho justo para que llenen la fila; con pocas, más grandes."""

    def __init__(self, sec):
        super().__init__()
        self.sec = sec

    def eventFilter(self, w, e) -> bool:  # noqa: N802
        if e.type() == QEvent.Resize:
            self.sec.fit_grid()
        return False


class PhotosSection:
    """La página «Fotos» de `CelebrationView`; usa sus `doc`, `_changed`, `save_now`, `_info`, `_ask` y `host`."""

    def __init__(self, view):
        self.v = view
        self.photos: list[dict] = []
        self.assigned: dict = {}
        self._thread: _ImportThread | None = None
        self._fit = _Fit(self)
        page = self.page = VK.Page("Fotos", "Las sesiones de Events de cada cámara y fotógrafo, juntas por la hora "
                                            "corregida y repartidas por los momentos de la cronología.")
        b = page.primary("  Enlazar sesión de Events…", "events")
        b.clicked.connect(lambda: self.link_session())
        g = page.ghost("Importar de una tarjeta…", "down",
                       "Copia las fotos a una carpeta nueva (la tarjeta no se toca) y la enlaza")
        g.clicked.connect(self.import_card)
        self.warn = page.add(VK.note("", "warn"))
        self.empty = page.add(VK.note(
            "Todavía no hay fotos. Enlaza la carpeta de cada cámara o fotógrafo: cada una es una sesión de Events, "
            "que es donde se analizan y se editan. Aquí solo se juntan.", "empty"))

        page.fill()
        card = page.card("Fuentes")
        row = UI.FlowLayout()                  # los que no caben siguen debajo
        for text, icon, fn, tip in (
                ("Abrir en Events", "events", self.open_in_events, "Analizar o editar esta sesión en Events"),
                ("Cambiar…", "pencil", self.edit_source, "Nombre y quién del equipo hizo las fotos"),
                ("Desfase de hora…", None, self.offset_dialog, "Lo que hay que sumar al reloj de una cámara"),
                ("Sincronizar dos cámaras…", "sync", self.sync_dialog,
                 "Elige la misma escena en dos cámaras y se corrige la hora"),
                ("Quitar", "trash", self.remove_source, "Deja de enlazarla; las fotos no se tocan")):
            btn = VK.button(text, "ghost", icon, tip)
            btn.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(btn)
        src_row = [row.itemAt(i).widget() for i in range(row.count())]
        self.b_find = VK.button("Decir dónde está…", "ghost", "folder",
                                "La carpeta se ha movido o ha cambiado de nombre: elige dónde está y sigue todo como estaba")
        self.b_find.clicked.connect(lambda: self.find_source())
        row.addWidget(self.b_find)
        card.add(row)
        self.t = QTableWidget(0, 7)
        self.t.setHorizontalHeaderLabels(["Fuente", "Fotógrafo", "Cámaras", "Fotos", "Analizadas", "Conservadas",
                                          "Desfase"])
        self.t.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t.verticalHeader().setVisible(False)
        self.t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.t.horizontalHeader().setStretchLastSection(True)
        self.t.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.t.cellDoubleClicked.connect(lambda *_: self.edit_source())
        VK.needs(self.t, src_row[0], src_row[1], src_row[2], src_row[4], when=lambda: self._cur_source() is not None,
                 tip="Elige antes una fuente de la tabla")
        self.t.itemSelectionChanged.connect(self._find_button)
        card.add(self.t)

        grid = page.card("Todas las fotos", 1)
        f = UI.FlowLayout()
        self.f_moment, self.f_cam, self.f_person = QComboBox(), QComboBox(), QComboBox()
        for cb, tip in ((self.f_moment, "Momento"), (self.f_cam, "Fuente y cámara"),
                        (self.f_person, "Persona: las fotos de los momentos en que sale (sin reconocer caras)")):
            cb.setToolTip(tip)
            cb.setMaximumWidth(230)
            cb.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            cb.activated.connect(lambda _=0: self.fill_grid())
            f.addWidget(cb)
        self.f_kept, self.f_fav = QCheckBox("Solo conservadas"), QCheckBox("Solo ★")
        for c in (self.f_kept, self.f_fav):
            c.toggled.connect(lambda _=False: self.fill_grid())
            f.addWidget(c)
        self.b_assign = VK.button("Pasar a un momento…", "ghost", None,
                                  "Pasa las fotos elegidas a otro momento, a ninguno o al reparto por la hora")
        self.b_assign.clicked.connect(self._assign_menu)
        f.addWidget(self.b_assign)
        grid.add(f)
        self.count = grid.add(VK.note("", "faint"))
        self.grid = QListWidget()
        self.grid.setObjectName("list")
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setGridSize(QSize(THUMB + 16, THUMB + 32))
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setUniformItemSizes(True)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setMinimumHeight(300)
        self.grid.installEventFilter(self._fit)
        grid.add(self.grid, 1)

    # ------------------------------------------------------------------ estado
    @property
    def doc(self) -> dict | None:
        return self.v.doc

    def reload(self) -> None:
        """Vuelve a leer la caché de Events (rápido si no ha cambiado) y repinta."""
        d = self.doc
        self.photos = CPH.collect(d) if d else []
        self.assigned = CPH.assign(d, self.photos) if d else {}
        self.refresh()

    def refresh(self) -> None:
        d = self.doc
        self.empty.setVisible(not d or not d["sources"])
        self._fill_sources()
        self._find_button()
        self._fill_filters()
        self.fill_grid()
        warns = []
        if d:
            for s in d["sources"]:
                st = PS.stats(s)
                if not st["exists"]:
                    warns.append(f"No se encuentra la carpeta de «{s['label']}»: {s['folder']}\nSi se ha movido, elígela en la "
                                 "tabla y pulsa «Decir dónde está…»: lo que has elegido no se pierde. Si está en otro disco, conéctalo.")
                elif st["photos"] and not st["analyzed"]:
                    warns.append(f"«{s['label']}» está sin analizar: ábrela en Events para ver sus fotos aquí.")
            warns += CPH.clock_warnings(d, self.photos)
        self.warn.setText("\n".join(warns[:8]))
        self.warn.setVisible(bool(warns))

    def _cur_source(self) -> dict | None:
        r = self.t.currentRow()
        it = self.t.item(r, 0) if r >= 0 else None
        return CM.source(self.doc, it.data(Qt.UserRole)) if it and self.doc else None

    def _find_button(self) -> None:
        s = self._cur_source()
        self.b_find.setVisible(s is not None and not os.path.isdir(s["folder"]))

    def find_source(self, folder: str | None = None, s: dict | None = None) -> bool:
        """La carpeta de una fuente está en otro sitio: se cambia el enlace y nada más (elegidas, momentos, desfase…)."""
        s = s or self._cur_source()
        if s is None:
            return False
        folder = folder or QFileDialog.getExistingDirectory(self.v, f"¿Dónde está ahora «{s['label']}»?",
                                                            os.path.dirname(os.path.dirname(s["folder"])))
        if not folder:
            return False
        import celebration.album as CA
        try:
            old = CM.moved_source(self.doc, s["id"], folder)
        except (OSError, ValueError) as e:
            self.v._info(claro(e))
            return False
        from workspaces import photo_delivery as FD
        FD.moved(self.v.cfg, old, s["folder"])               # lo compartido y las respuestas, también
        self.v._changed("Carpeta en otro sitio")
        self.v.save_now()
        e = CA.entry_of(self.doc)
        try:
            a = CA.Album.open(self.v.cfg, e) if e else None
            if a is not None and a.busy():
                self.v._info("El álbum tiene cambios sin guardar en FLOW. Guárdalos allí y, si alguna foto sale vacía, vuelve a "
                             "enlazarla en FLOW.")
            elif a is not None:
                a.moved(old, s["folder"])
        except (CA.AlbumError, OSError, ValueError) as x:
            self.v._info("El álbum no se ha podido poner al día: " + claro(x))
        self.reload()
        return True

    def _fill_sources(self, select: str | None = None) -> None:
        d = self.doc
        keep = select or (self._cur_source() or {}).get("id")
        rows = d["sources"] if d else []
        self.t.setRowCount(len(rows))
        cams = CPH.cameras(self.photos)
        for r, s in enumerate(rows):
            st = PS.stats(s)
            mine = [(c, n) for sid, c, n in cams if sid == s["id"]]
            offs = ", ".join(f"{c}: {format_offset(v)}" for c, v in s["offsets"].items()) or "—"
            vals = [s["label"], s.get("photographer") or "—", ", ".join(c for c, _ in mine) or "—",
                    st["photos"] if st["exists"] else "falta la carpeta", st["analyzed"], st["kept"], offs]
            for c, x in enumerate(vals):
                it = QTableWidgetItem(str(x))
                if c == 0:
                    it.setData(Qt.UserRole, s["id"])
                    it.setToolTip(s["folder"])
                self.t.setItem(r, c, it)
            if s["id"] == keep:
                self.t.selectRow(r)
        self.t.setFixedHeight(self.t.horizontalHeader().sizeHint().height() + sum(self.t.rowHeight(r) for r in range(min(len(rows), 5))) + 20)
        self.t.setVisible(bool(rows))
        if self.t.currentRow() < 0 and rows:
            self.t.selectRow(0)

    def _fill_filters(self) -> None:
        d = self.doc
        prev = (self.f_moment.currentData(), self.f_cam.currentData(), self.f_person.currentData())
        counts = CPH.moment_counts(d, self.photos, self.assigned) if d else {}
        self.f_moment.clear()
        self.f_moment.addItem(f"Todos los momentos ({len(self.photos)})", None)
        for m in (d["moments"] if d else []):
            self.f_moment.addItem(f"{m['start'] or 'sin hora'} {m['name']} ({counts.get(m['id'], (0,))[0]})",
                                  m["id"])
        self.f_moment.addItem(f"Sin momento ({counts.get(CPH.NO_MOMENT, (0,))[0]})", CPH.NO_MOMENT)
        names = {s["id"]: s["label"] for s in (d["sources"] if d else [])}
        self.f_cam.clear()
        self.f_cam.addItem("Todas las cámaras", None)
        for sid, cam, n in CPH.cameras(self.photos):
            self.f_cam.addItem(f"{cam} · {names.get(sid, sid)} ({n})", (sid, cam))
        self.f_person.clear()
        self.f_person.addItem("Todas las personas", None)
        for p in (sorted(d["participants"], key=lambda x: x["name"].lower()) if d else []):
            self.f_person.addItem(p["name"], p["id"])
        for cb, val in zip((self.f_moment, self.f_cam, self.f_person), prev):
            i = cb.findData(val)
            cb.setCurrentIndex(max(i, 0))

    def shown(self) -> list[dict]:
        d = self.doc
        if not d:
            return []
        sid, cam = self.f_cam.currentData() or ("", "")
        return CPH.select(d, self.photos, self.assigned, moment=self.f_moment.currentData(), source=sid, camera=cam,
                          person=self.f_person.currentData() or "", kept=self.f_kept.isChecked(),
                          fav=self.f_fav.isChecked())

    def fit_grid(self) -> None:
        W, H, n = self.grid.width() - 22, self.grid.height() - 8, max(1, self.grid.count())
        cols = most = max(1, W // (THUMB + 28))
        for k in range(max(1, W // 330), most + 1):
            if -(-n // k) * (W // k * .68 + 26) <= H:
                cols = k
                break
        w = W // cols
        z = QSize(w, round((w - 16) * .68) + 32)
        if self.grid.gridSize() != z:
            self.grid.setIconSize(QSize(w - 16, round((w - 16) * .68)))
            self.grid.setGridSize(z)

    def fill_grid(self) -> None:
        ps = self.shown()
        self.grid.clear()
        moments = {m["id"]: m["name"] for m in (self.doc["moments"] if self.doc else [])}
        manual = self.doc["photo_moments"] if self.doc else {}
        for p in ps[:MAX_SHOWN]:
            mid = self.assigned.get(p["key"], CPH.NO_MOMENT)
            label = ("★ " if p["fav"] else "") + _time_text(p)
            it = _photo_item(p, label)
            it.setToolTip(f"{p['name']} · {p['camera']}\n{moments.get(mid, 'Sin momento')}" +
                          (" (a mano)" if p["key"] in manual else "") + ("" if p["keep"] else "\nDescartada"))
            self.grid.addItem(it)
        self.fit_grid()
        extra = f" · se muestran las {MAX_SHOWN} primeras: filtra para ver el resto" if len(ps) > MAX_SHOWN else ""
        self.count.setText(CM.count(len(ps), "foto") + extra if self.photos else "")
        self.b_assign.setEnabled(bool(ps))

    # ------------------------------------------------------------------ fuentes
    def _pick_team(self, current: str = "") -> tuple[str, bool]:
        team = self.doc["team"]
        if not team:
            return "", True
        names = ["(nadie del equipo)"] + [t["name"] for t in team]
        cur = next((i + 1 for i, t in enumerate(team) if t["id"] == current), 0)
        name, ok = QInputDialog.getItem(self.v, "Fotógrafo", "¿Quién hizo estas fotos?", names, cur, False)
        if not ok:
            return "", False
        return next((t["id"] for t in team if t["name"] == name), ""), True

    def link_session(self, folder: str | None = None, team: str | None = None) -> dict | None:
        if not self.doc:
            return None
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self.v, "Carpeta de la sesión de Events",
                                                      self.v.qs.value("celebration/photos_dir", ""))
            if not folder:
                return None
            self.v.qs.setValue("celebration/photos_dir", os.path.dirname(folder))
        if team is None:
            team, ok = self._pick_team()
            if not ok:
                return None
        for old in [x for x in self.doc["sources"] if not os.path.isdir(x["folder"])]:
            names = [k.split("/", 1)[1] for k in self.doc["selection"] if k.startswith(old["id"] + "/")]
            if any(os.path.isfile(os.path.join(folder, n)) for n in names[:200]) and self.v._ask(
                    f"En esa carpeta están las fotos de «{old['label']}», que no se encontraba. ¿Es la misma, en otro sitio? "
                    "Así no se pierde lo que ya has elegido."):
                return old if self.find_source(folder, old) else None
        try:
            s = CM.link_source(self.doc, folder, team=team)
        except (OSError, ValueError) as e:
            self.v._info(claro(e))
            return None
        self.v._changed("Enlazar sesión de fotos")
        self._fill_sources(s["id"])
        self.reload()
        return s

    def import_card(self) -> None:
        if not self.doc or self._thread is not None:
            return
        src = QFileDialog.getExistingDirectory(self.v, "¿De dónde se importan? (tarjeta o carpeta)", "")
        if not src:
            return
        n = len(PS.import_candidates(src))
        if not n:
            self.v._info("No hay fotos en esa carpeta.")
            return
        base = QFileDialog.getExistingDirectory(self.v, "¿En qué carpeta se crea la de estas fotos?",
                                                self.v.qs.value("celebration/photos_dir", ""))
        if not base:
            return
        team, ok = self._pick_team()
        if not ok:
            return
        who = (CM.item(self.doc, "team", team) or {}).get("name", "") if team else ""
        name, ok = QInputDialog.getText(self.v, "Importar fotos", "Nombre de la carpeta nueva:",
                                        text=f"{self.doc['name']} - {who or 'fotos'}"[:80])
        if not ok or not name.strip():
            return
        dest = os.path.join(base, re.sub(r'[<>:"/\\|?*]', "_", name.strip()))
        if os.path.normcase(os.path.abspath(dest)).startswith(os.path.normcase(os.path.abspath(src)) + os.sep):
            self.v._info("La carpeta de destino no puede estar dentro de la de origen.")
            return
        self.v.qs.setValue("celebration/photos_dir", base)
        dlg = QProgressDialog(f"Copiando {CM.count(n, 'archivo')} a\n{dest}", "Cancelar", 0, n, self.v)
        dlg.setWindowTitle("Importar fotos")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        th = self._thread = _ImportThread(src, dest)
        th.progress.connect(lambda a, b: dlg.setValue(a))
        dlg.canceled.connect(th.cancel)
        th.finished.connect(lambda: self._import_done(th, dlg, dest, team))
        th.start()

    def _import_done(self, th: _ImportThread, dlg, dest: str, team: str) -> None:
        self._thread = None
        dlg.close()
        rep = th.report
        if th.error or rep is None:
            self.v._info(f"No se pudo importar:\n{th.error}")
            return
        s = None
        if self.doc is not None and (rep["copied"] or rep["skipped"]) and os.path.isdir(dest):
            s = CM.link_source(self.doc, dest, team=team, origin="import")
            self.v._changed("Importar fotos")
            self._fill_sources(s["id"])
            self.reload()
        msg = f"Copiadas: {rep['copied']}  ·  ya estaban: {rep['skipped']}"
        if rep["renamed"]:
            msg += f"  ·  con otro nombre: {rep['renamed']}"
        if rep["errors"]:
            msg += f"\n\n{len(rep['errors'])} con error:\n" + "\n".join(rep["errors"][:8])
        if rep["copied"] + rep["skipped"] < rep["total"] and not rep["errors"]:
            msg += "\n\nImportación cancelada: lo copiado se queda y se puede seguir más tarde."
        msg += "\n\nLa tarjeta no se ha tocado."
        if s is not None and self.v._ask(msg + " ¿Abrir ahora la sesión en Events para analizarla?"):
            self.open_in_events(s)
        elif s is None:
            self.v._info(msg)

    def open_in_events(self, s: dict | None = None) -> None:
        s = s or self._cur_source()
        if s is None:
            return
        if not os.path.isdir(s["folder"]):
            self.v._info(f"No se encuentra la carpeta:\n{s['folder']}")
            return
        host = self.v.host
        if host is None or not hasattr(host, "open_session_file"):
            return
        self.v.save_now()
        host.open_session_file(PS.open_target(s))

    def edit_source(self) -> None:
        s = self._cur_source()
        if s is None:
            return
        label, ok = QInputDialog.getText(self.v, "Fuente de fotos", "Nombre:", text=s["label"])
        if not ok:
            return
        team, ok = self._pick_team(s.get("team", ""))
        if not ok:
            return
        CM.update_source(self.doc, s["id"], label=label, team=team)
        self.v._changed("Cambiar fuente de fotos")
        self.refresh()

    def remove_source(self, ask: bool = True) -> None:
        s = self._cur_source()
        if s is None:
            return
        n = sum(k.startswith(s["id"] + "/") for k, x in self.doc["selection"].items() if x == "in")
        if ask and not self.v._ask(f"¿Dejar de enlazar «{s['label']}»? Las fotos y su trabajo en Events no se tocan, pero aquí se "
                                   "olvida lo que has decidido de ellas" + (f", también las {n} elegidas" if n > 1 else "") + "." +
                                   ("" if os.path.isdir(s["folder"]) else " Si solo la has movido de sitio, di que no y usa «Decir "
                                    "dónde está…».")):
            return
        CM.remove_source(self.doc, s["id"])
        self.v._changed("Quitar fuente de fotos")
        self.reload()

    # ------------------------------------------------------------------ relojes
    def set_offset(self, sid: str, camera: str, secs: int) -> None:
        CM.set_offset(self.doc, sid, camera, secs)
        self.v._changed("Desfase de hora", f"offset:{sid}:{camera}")
        self.reload()

    def offset_dialog(self) -> None:
        s = self._cur_source()
        if s is None:
            return
        cams = [c for sid, c, _ in CPH.cameras(self.photos) if sid == s["id"]] or list(s["offsets"])
        if not cams:
            self.v._info("Esta sesión aún no tiene fotos analizadas: ábrela en Events y analízala.")
            return
        cam = cams[0]
        if len(cams) > 1:
            cam, ok = QInputDialog.getItem(self.v, "Desfase de hora", "Cámara:", cams, 0, False)
            if not ok:
                return
        text, ok = QInputDialog.getText(
            self.v, "Desfase de hora", f"Lo que hay que sumar al reloj de {cam} (+H:MM:SS o −H:MM:SS):",
            text=format_offset(s["offsets"].get(cam, 0)))
        if not ok:
            return
        try:
            self.set_offset(s["id"], cam, parse_offset(text))
        except ValueError as e:
            self.v._info(claro(e))

    def sync(self, ref_key: str, other_key: str) -> int:
        by = {p["key"]: p for p in self.photos}
        secs = CPH.sync_offset(self.doc, by[ref_key], by[other_key])
        self.v._changed("Sincronizar cámaras")
        self.reload()
        return secs

    def sync_dialog(self) -> None:
        if not self.doc or len(CPH.cameras(self.photos)) < 2:
            self.v._info("Hacen falta fotos analizadas de dos cámaras como mínimo.")
            return
        dlg = SyncDialog(self.v, self.doc, self.photos)
        if dlg.exec() != QDialog.Accepted or not dlg.chosen():
            return
        try:
            secs = self.sync(*dlg.chosen())
            self.v._info(f"Desfase de la cámara: {format_offset(secs)}.")
        except ValueError as e:
            self.v._info(claro(e))

    # ------------------------------------------------------------------ momentos a mano
    def selected_keys(self) -> list[str]:
        return [it.data(Qt.UserRole) for it in self.grid.selectedItems()]

    def assign(self, keys: list[str], moment: str | None) -> None:
        if not keys:
            return
        CM.assign_photos(self.doc, keys, moment)
        self.v._changed("Pasar fotos a un momento")
        self.assigned = CPH.assign(self.doc, self.photos)
        self._fill_filters()
        self.fill_grid()

    def _assign_menu(self) -> None:
        keys = self.selected_keys()
        if not keys:
            self.v._info("Elige antes las fotos en la rejilla (Ctrl o Mayús para varias).")
            return
        m = QMenu(self.b_assign)
        for mo in self.doc["moments"]:
            m.addAction(f"{mo['start'] or 'sin hora'} {mo['name']}", lambda i=mo["id"]: self.assign(keys, i))
        m.addSeparator()
        m.addAction("Sin momento", lambda: self.assign(keys, CPH.NO_MOMENT))
        m.addAction("Por la hora (deshacer lo puesto a mano)", lambda: self.assign(keys, None))
        m.exec(self.b_assign.mapToGlobal(self.b_assign.rect().bottomLeft()))
