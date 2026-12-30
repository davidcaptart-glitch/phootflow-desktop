"""IMPRESIÓN 3D: la ventana del espacio (Qt), sobre el kit común (lámina aprobada Impresion3D, D-359).

Recorrido: Piezas › Revisar (avisos, tres posturas, girarla a mano) › Ahorrar › Bandeja › Resultado. «Mi impresora» y «Mis materiales», en el menú de la impresora.
- El trabajo es `print3d.job`; todo cambio pasa por `commit` (Ctrl+Z) y se guarda solo.
- Lo lento va en `Runner`, en un hilo: la ventana no espera. Lo ya calculado se recuerda (`job.Facts`).
- **PhootFlow no habla con la impresora**: guarda el archivo y lo abre con el programa que Windows tenga para él.
- El trabajo se guarda siempre. Con un aviso grave, o con piezas que se pisan, lo que no se puede es mandar esa bandeja a imprimir.
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from collections import OrderedDict

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QFileDialog, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QProgressBar, QHBoxLayout,
                               QToolButton, QVBoxLayout, QWidget)

import flow_history as FH
import icons as I
import ui as UI
import workspaces.view_kit as VK
from textos import claro

from . import air as AIR
from . import assist as AS
from . import bring as BR
from . import cards as K
from . import cards_ui as CU
from . import check as C
from . import estimate as E
from . import home as HM
from . import job as J
from . import pages as PG
from . import picture as PI
from . import result_ui as RU
from . import stage as S
from . import tray_ui as TU
from . import ui_kit as U
from .runner import Runner

TITLE = "Impresión 3D"
FILES = "Piezas 3D (*.stl *.3mf *.obj *.glb *.ply *.step *.stp *.iges *.igs);;Todos los archivos (*.*)"
GEOMETRY = ("fix", "turn", "spin", "posture", "hollow", "fine", "size", "mm3")      # lo que cambia un trabajo hecho en el otro hilo
THUMB = (176, 84)


class Print3DView(QWidget):
    def __init__(self, cfg_dir: str, host=None, ask: bool = True, settings: QSettings | None = None):
        super().__init__()
        self.cfg, self.host, self.ask = cfg_dir, host, ask
        self.qs = settings if settings is not None else QSettings("PhootFlow", "PhootFlow")
        self.doc: dict | None = None
        self.hist: FH.History | None = None
        self.facts: J.Facts | None = None
        self.cur = ""
        self.tray = 0
        self.run = Runner(self)
        self.thumbs: dict[str, object] = {}
        self._meshes: OrderedDict = OrderedDict()
        self._prims: OrderedDict = OrderedDict()
        self._solids: dict = {}                                # la forma de cada pieza, para saber si se pisan
        self._found: OrderedDict = OrderedDict()
        self._pairs: dict = {}
        self._lock = threading.Lock()
        self._asked: set[str] = set()
        self.printers, self.materials = K.Library(cfg_dir, "printer"), K.Library(cfg_dir, "material")
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.retry = QTimer(self, singleShot=True, interval=20_000, timeout=self.save_now)      # tras un guardado que no se pudo
        self._unsaved, self._quiet = "", False                 # por qué no se pudo guardar lo último; si ya se está preguntando
        self.lost: dict[str, str] = {}                         # piezas sin su malla: qué le pasa a cada una
        self.stale: set[str] = set()                           # piezas cuyo original es otro que cuando se trajo
        self.setAcceptDrops(True)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = fr = VK.WorkspaceFrame("print3d", layout="route")
        self.color = VK.space_color(fr.ws)
        v.addWidget(fr)
        self._topbar()
        self.stage = S.Stage(self.color, self)
        self.stage.hide()                                 # hasta que una página lo tome: suelto, tapaba la esquina de arriba
        self.stage.moved.connect(self._moved)
        self.stage.chosen.connect(lambda n: self.pick(n.split(":")[0], node=n))
        fr.add_page("panel", "Impresión 3D", "info", self._panel_page())
        self.pieces = PG.PiecesPage(self)
        self.review = PG.ReviewPage(self)
        self.saving = PG.SavePage(self)
        self.plate = TU.TrayPage(self)
        fr.add_page("pieces", "Piezas", "part3d", self.pieces)
        fr.add_page("review", "Revisar", "search", self.review)
        fr.add_page("save", "Ahorrar", "coin", self.saving)
        fr.add_page("tray", "Bandeja", "grid", self.plate)
        self.result = RU.ResultPage(self)
        fr.add_page("result", "Resultado", "check", self.result)
        self.cards = CU.CardsPage(self)
        fr.add_hidden("cards", self.cards)
        fr.sides_for("cards", False, False)
        self.opened, self._last_page = "", ""                  # la última bandeja abierta en su programa; la página en la que se estaba
        self.strip = fr.strip("Piezas", add=self.add_menu, add_tip="Añadir piezas", empty="Aún no hay piezas.\nPulsa + o suelta aquí un archivo STL o 3MF.")
        self.strip.picked.connect(self.pick)
        self.strip.menuAsked.connect(self._strip_menu)
        self.props = fr.props("Datos", 300)
        self.props.title.setText("")                           # cada página pone el suyo; «Datos» es para la pestaña plegada
        for key, page in (("pieces", self.pieces), ("review", self.review), ("save", self.saving), ("tray", self.plate), ("result", self.result)):
            self.props.page_card(key, page.side)
        self.works = (self.pieces, self.review, self.saving, self.plate, self.result)
        self.sides = fr._sides
        self.foot = QWidget()
        h = QHBoxLayout(self.foot)
        h.setContentsMargins(12, 4, 12, 4)
        self.doing = QLabel()
        self.doing.setObjectName("muted")
        self.bar = QProgressBar()
        self.bar.setFixedWidth(180)
        self.bar.setTextVisible(False)
        self.b_stop = VK.button("Cancelar", "flat")
        self.b_stop.clicked.connect(self.cancel)
        for w in (self.doing, self.bar, self.b_stop):
            h.addWidget(w)
        h.addStretch(1)
        self.foot.setVisible(False)
        v.addWidget(self.foot)
        self.air = AIR.Air(self)
        self.run.changed.connect(self._doing)
        self.run.failed.connect(lambda _k, e: self._warn(self.says(e)))
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo), (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version),
                        (QKeySequence(Qt.Key_Delete), self.remove)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        fr.pageChanged.connect(self._page_changed)
        fr.go("panel")
        self.refresh()
        AS.attach(self)
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ diálogos (sustituibles en las pruebas)
    @staticmethod
    def says(e) -> str:
        return str(e) if isinstance(e, ValueError) and not isinstance(e, (json.JSONDecodeError, UnicodeDecodeError)) else claro(e).strip("'")

    def _warn(self, text: str) -> None:
        if self.ask:
            QMessageBox.warning(self, TITLE, text)

    def _info(self, text: str) -> None:
        if self.ask:
            QMessageBox.information(self, TITLE, text)

    def _yes(self, text: str) -> bool:
        return not self.ask or QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    def _text(self, title: str, text: str = "") -> str:
        got, ok = QInputDialog.getText(self, TITLE, title, text=text)
        return got.strip() if ok else ""

    def _pick(self, title: str, items: list[str], now: int = 0) -> int:
        got, ok = QInputDialog.getItem(self, TITLE, title, items, now, False)
        return items.index(got) if ok else -1

    def _files(self) -> list[str]:
        return QFileDialog.getOpenFileNames(self, "Añadir piezas", self.qs.value("print3d/folder", "") or "", FILES)[0]

    def _save_path(self, name: str, flt: str) -> str:
        return QFileDialog.getSaveFileName(self, "Guardar la bandeja", os.path.join(self.qs.value("print3d/out", "") or "", name), flt)[0]

    def _start(self, path: str) -> None:
        U.open_file(path)

    # ------------------------------------------------------------------ cabecera y panel
    def _topbar(self) -> None:
        fr = self.frame
        b = UI.icon_button("folder", "Trabajos: nuevo, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nuevo trabajo", lambda: self.new_project())
        need = [m.addAction("Duplicar este trabajo", self.duplicate), m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version),
                m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.versions), m.addAction(I.icon("trash", 16), "Eliminar este trabajo (a la papelera)", self.delete)]
        m.addAction("Recuperar un trabajo eliminado…", self.restore_deleted)
        VK.menu_needs(m, lambda: self.doc, *need)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(240)
        self.name.setPlaceholderText("Sin trabajo abierto")
        self.name.setAccessibleName("Nombre del trabajo")
        self.name.editingFinished.connect(self._rename)
        fr.header_left(self.name)
        self.saved_lbl = QLabel()
        self.saved_lbl.setObjectName("faint")
        fr.header_left(self.saved_lbl)
        self.b_undo, self.b_redo = UI.icon_button("undo", "Deshacer (Ctrl+Z)"), UI.icon_button("redo", "Rehacer (Ctrl+Y)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo.clicked.connect(self.redo)
        fr.header_right(self.b_undo)
        fr.header_right(self.b_redo)
        self.b_machine = VK.button("")
        self.b_machine.setAccessibleName("Impresora y material")
        self.m_machine = QMenu(self.b_machine)
        self.m_machine.aboutToShow.connect(self._machine_menu)
        self.b_machine.setMenu(self.m_machine)
        fr.header_right(self.b_machine)

    def _panel_page(self) -> QWidget:
        self.home = HM.HomePage(self)
        self.list = self.home.list
        return self.home

    def _refresh_panel(self) -> None:
        rows, base = J.STORE.list_projects(self.cfg), J.STORE.projects_dir(self.cfg)
        self.list.clear()

        def add(text: str, pid: str, note: str = "") -> QListWidgetItem:
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, pid)
            it.setData(HM.NOTE, note)
            return it
        for r in rows:
            n = r.get("pieces", 0)
            it = add(f"{r['name']}  ·  {n} pieza{'' if n == 1 else 's'}", r["id"], HM.when(r["modified"]))
            it.setData(HM.PIC, self._cover(r) if n else "Todavía no tiene piezas")
            self.list.addItem(it)
            if self.doc and r["id"] == self.doc["id"]:
                self.list.setCurrentItem(it)
        if sum(os.path.isfile(os.path.join(base, n, J.STORE.project_file)) for n in os.listdir(base)) > len(rows):
            for r in J.STORE.damaged(self.cfg):
                it = add(f"{r['name'] or 'Trabajo'}  ·  dañado" + ("" if r["when"] else ", sin copia"), r["id"])
                it.setIcon(I.icon("warn", 48))
                it.setToolTip("Ábrelo para volver a lo último que se guardó bien." if r["when"] else "No hay ninguna versión guardada de este trabajo.")
                self.list.addItem(it)
        pr, mt = self.printer(), self.material()
        self.home.tell(self.list.count() > 0, [
            (bool(pr), "Tu impresora", pr["name"] if pr else "Sus medidas: así se sabe si las piezas caben.", "Ver su ficha" if pr else "Añadir mi impresora…", lambda: self.edit_card("printer", pr or None)),
            (bool(mt), "Tu material", mt["name"] if mt else "Su precio y su densidad, para calcular lo que gastas.", "Ver su ficha" if mt else "Añadir mi material…", lambda: self.edit_card("material", mt or None)),
            (bool(self.doc and self.doc["pieces"]), "Tus piezas", "De un archivo, de FORMS o de SCULPT.", "Añadir piezas…", self.add_files)])

    def repaint_covers(self) -> None:
        """Con otro aspecto, los dibujos de los trabajos van llegando; hasta entonces se quedan los que había."""
        if not self.list.isVisible():
            return                                               # al volver a esta página se piden
        rows = {r["id"]: r for r in J.STORE.list_projects(self.cfg)}
        for i in range(self.list.count()):
            it = self.list.item(i)
            r = rows.get(it.data(Qt.UserRole))
            if r and r.get("pieces", 0):
                pm = self._cover(r)
                if not isinstance(pm, str):
                    it.setData(HM.PIC, pm)

    def _cover(self, r: dict):
        """El dibujo de un trabajo: el guardado o, si ha cambiado, uno nuevo que llega luego."""
        pm, pid = HM.read_cover(r), r["id"]
        if pm is not None:
            return pm

        def work():
            return HM.cover(self.cfg, J.STORE.load(self.cfg, pid))

        def show(what):
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.UserRole) == pid:
                    self.list.item(i).setData(HM.PIC, what)

        def end(img):
            if img is not None:
                pm = U.pixmap(img)
                HM.keep_cover(r, pm)
                show(pm)
        self.run.go("cover:" + pid, work, end, "", lambda e: show("Le falta alguna pieza"))
        return "Dibujando…"

    # ------------------------------------------------------------------ trabajos
    def _open_last(self) -> None:
        pid = self.qs.value("print3d/last", "") or ""
        if self.doc is None and pid and os.path.isfile(J.STORE.path_of(self.cfg, pid)):
            self.open_project(pid, go=False)

    def _leave(self) -> bool:
        """Antes de poner otro trabajo en su lugar: el de ahora, guardado. Si no se puede, se pregunta: seguir perdería lo último."""
        self._quiet = True
        try:
            if self.save_now():
                return True
        finally:
            self._quiet = False
        if not self._yes(f"No se ha podido guardar el trabajo: {self._unsaved}\n\nSi sigues, se pierde lo que has hecho desde la última vez que se guardó. ¿Seguir?"):
            return False
        self.retry.stop()
        self.hist.saved, self._unsaved = self.hist.cur, ""
        return True

    def open_doc(self, doc: dict, go: bool = True) -> None:
        """Quien llama ya ha guardado el de antes (`_leave`)."""
        self.save_timer.stop()
        self.retry.stop()
        self._unsaved = ""
        self.lost, self.stale = {}, set()
        self._meshes.clear()                                   # las del disco: así se sabe si a este le falta alguna
        self.run.cancel()
        self.doc, self.hist, self.facts = doc, FH.History(doc), J.Facts(self.cfg, doc)
        self._asked.clear()
        self._solids, self._pairs = {}, {}
        self._found.clear()
        self.thumbs.clear()
        self.cur, self.tray = (doc["pieces"][0]["id"] if doc["pieces"] else ""), 0
        self.qs.setValue("print3d/last", doc["id"])
        self.saved_lbl.setText("Guardado")
        self.saving.reset()
        self.plate.asked, self.plate.per, self.plate.mode = {}, {}, "move"
        self.refresh()
        if go:
            self.frame.go("pieces")
        self._look_sources()

    def _look_sources(self) -> None:
        """¿Ha cambiado el original de alguna pieza? Se mira aparte, sin tocar nada."""
        if self.doc is None or not self.doc["pieces"]:
            return
        rows, pid = [(x["id"], dict(x.get("from") or {})) for x in self.doc["pieces"]], self.doc["id"]

        def end(got):
            if self.doc and self.doc["id"] == pid and got != self.stale:
                self.stale = got
                self._show_page()
        self.run.go("sources", lambda: {i for i, s in rows if BR.changed(self.cfg, s)}, end, "", lambda e: None)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._look_sources()

    def new_project(self, name: str = "", go: bool = True) -> None:
        if not self._leave():
            return
        d = J.new(name)
        if self.doc:                                           # con la misma máquina que se estaba usando
            d["printer"], d["material"] = self.doc["printer"], self.doc["material"]
        else:
            d["printer"], d["material"] = self.qs.value("print3d/printer", "") or "", self.qs.value("print3d/material", "") or ""
        try:
            J.STORE.save(self.cfg, d)
        except OSError as e:
            self._warn("No se ha podido crear: " + claro(e))
            return
        self.open_doc(d, go)

    def open_project(self, pid: str, go: bool = True, note: str = "") -> bool:
        if not self._leave():                                  # antes de leer: si es el mismo que está abierto, con lo último
            return False
        try:
            try:
                d = J.STORE.load(self.cfg, pid)
            except (json.JSONDecodeError, UnicodeDecodeError):
                d = J.STORE.repair(self.cfg, pid)              # el dañado se aparta, no se borra
                note = "El archivo de este trabajo estaba dañado. Se ha abierto lo último que se guardó bien; el dañado queda en su carpeta."
            d = J.STORE.recover(self.cfg, pid, d, lambda: self._yes("Hay cambios de un cierre inesperado. ¿Los recupero?"))
        except (OSError, ValueError) as e:
            self._warn("No se ha podido abrir: " + self.says(e))
            return False
        self.open_doc(d, go)
        if note:
            self._info(note)
        return True

    def open_path(self, path: str) -> bool:
        """Un trabajo `.pfprint`, o una pieza 3D, que se añade al trabajo abierto."""
        if path.lower().endswith(J.EXT):
            head = os.path.dirname(os.path.abspath(path))
            if os.path.normcase(os.path.dirname(head)) == os.path.normcase(os.path.abspath(J.STORE.projects_dir(self.cfg))):
                return self.open_project(os.path.basename(head))
            try:
                got, note = BR.job(self.cfg, path)
            except (OSError, ValueError) as e:
                self._warn("No se ha podido abrir: " + self.says(e))
                return False
            return self.open_project(got, note=note)
        self.add_files([path])
        return True

    def save_now(self) -> bool:
        """False si no se ha podido: se dice una vez, se ve arriba y se sigue intentando."""
        self.save_timer.stop()
        if self.doc is None or self.hist is None or self.hist.saved == self.hist.cur:
            return True
        try:
            if not os.path.isdir(J.folder(self.cfg, self.doc)):      # movida o borrada con el trabajo abierto: no se hace otra vacía, sin las piezas
                raise OSError("la carpeta de este trabajo ya no está en su sitio; si vuelve, se guarda sola")
            J.STORE.save(self.cfg, self.doc)
        except OSError as e:
            was, self._unsaved = self._unsaved, claro(e)
            self.saved_lbl.setText("Sin guardar: " + self._unsaved)
            self.retry.start()
            if not was and not self._quiet:
                self._warn(f"No se ha podido guardar el trabajo: {self._unsaved}.\n\nPuedes seguir: PhootFlow lo vuelve a intentar.")
            return False
        self.retry.stop()
        self.hist.saved, self._unsaved = self.hist.cur, ""
        self.saved_lbl.setText("Guardado · " + time.strftime("%H:%M"))
        return True

    def shutdown(self) -> None:
        self.run.stop()
        self.cards.keep()
        self._unsaved = ""                                     # la última ocasión: si no se puede, se dice bien claro
        self.save_now()
        self.retry.stop()
        self.stage.release_gl()

    def _rename(self) -> None:
        t = self.name.text().strip()
        if self.doc and t and t != self.doc["name"]:
            self.doc["name"] = t[:120]
            self.commit("Cambiar el nombre")

    def duplicate(self) -> None:
        if not self._leave():
            return
        try:
            self.open_doc(J.STORE.duplicate(self.cfg, self.doc))
        except OSError as e:
            self._warn("No se ha podido duplicar: " + claro(e))

    def save_version(self) -> None:
        if self.doc is None or not self._leave():
            return
        name = self._text("Nombre de la versión:", time.strftime("%d-%m-%Y %H:%M")) if self.ask else "Versión"
        if name:
            try:
                J.STORE.snapshot(self.cfg, self.doc, name)
            except OSError as e:
                self._warn("No se ha podido guardar la versión: " + claro(e))

    def versions(self) -> None:
        rows = J.STORE.versions(self.cfg, self.doc["id"])
        if not rows:
            self._info("Este trabajo aún no tiene versiones guardadas.")
            return
        k = self._pick("Volver a la versión:", [f"{i + 1}. {time.strftime('%d-%m-%Y %H:%M', time.localtime(r['when']))}  {r['label']}" for i, r in enumerate(rows)])
        if k >= 0:
            try:
                got = J.STORE.restore_version(rows[k]["path"])
            except (OSError, ValueError) as e:
                self._warn("No se ha podido volver a esa versión: " + self.says(e))
                return
            self.doc = got
            self._asked.clear()
            self.commit("Volver a una versión")

    def delete(self) -> None:
        if self._yes(f"¿Llevar «{self.doc['name']}» a la papelera? Se puede recuperar."):
            self.save_now()
            self.run.cancel()
            pid, self.doc, self.hist, self.facts, self.cur = self.doc["id"], None, None, None, ""
            try:
                J.STORE.delete(self.cfg, pid)
            except OSError as e:
                self._warn("No se ha podido eliminar: " + claro(e))
            self.refresh()
            self.frame.go("panel")

    def restore_deleted(self) -> None:
        rows = J.STORE.deleted_projects(self.cfg)
        if not rows:
            self._info("No hay ningún trabajo eliminado.")
            return
        k = self._pick("Recuperar:", [f"{i + 1}. {r['name']}" for i, r in enumerate(rows)])
        if k >= 0:
            try:
                J.STORE.restore_deleted(self.cfg, rows[k]["folder"])
                self.open_project(rows[k]["id"])
            except (OSError, ValueError) as e:
                self._warn(self.says(e))

    # ------------------------------------------------------------------ cambios
    def commit(self, label: str, key: str | None = None) -> None:
        if self.hist.commit(self.doc, label, key):
            self.save_timer.start()
        self.refresh()

    def _back(self, doc: dict | None) -> None:
        if doc is None:
            return
        self.doc = J.normalize(doc)
        self.save_timer.start()
        self.saving.reset()
        self.refresh()

    def undo(self) -> None:
        if self.hist:
            self._back(self.hist.undo())

    def redo(self) -> None:
        if self.hist:
            self._back(self.hist.redo())

    def piece(self) -> dict | None:
        return J.piece(self.doc, self.cur) if self.doc else None

    def edit(self, x: dict, label: str, fn, text: str, done=None) -> None:
        """`fn(copia de la pieza)` en el otro hilo; al acabar, su geometría pasa a la pieza en un paso que se deshace."""
        y, doc, pid = copy.deepcopy(x), self.doc, x["id"]

        def end(got):
            now = J.piece(self.doc, pid) if self.doc and self.doc["id"] == doc["id"] else None
            if now is None:
                return
            for k in GEOMETRY:
                if k in y:
                    now[k] = y[k]
            J.tidy(self.doc)
            self.commit(label)
            if done:
                done(got)
        self.run.go("edit:" + pid, lambda: fn(y), end, text, first=True)

    # ------------------------------------------------------------------ impresora y material
    def printer(self) -> dict:
        return (self.printers.get(self.doc["printer"]) if self.doc and self.doc["printer"] else None) or {}

    def material(self) -> dict:
        m = (self.materials.get(self.doc["material"]) if self.doc and self.doc["material"] else None) or {}
        pr = self.printer()
        return m if not pr or m.get("kind") == pr.get("kind") else {}

    def _machine_menu(self) -> None:
        m, pr, mt = self.m_machine, self.printer(), self.material()
        m.clear()
        for x in self.printers.all():
            a = m.addAction(f"{CU.KIND.get(x['kind'], '¿?')} · {x['name']}", lambda x=x: self.use_card("printer", x))
            a.setCheckable(True)
            a.setChecked(x["id"] == pr.get("id"))
        m.addAction(I.icon("plus", 16), "Añadir una impresora…", lambda: self.edit_card("printer"))
        if pr:
            m.addAction("Mi impresora…", lambda: self.edit_card("printer", pr))
            m.addSeparator()
            for x in self.materials.all():
                if x["kind"] == pr["kind"]:
                    a = m.addAction(x["name"], lambda x=x: self.use_card("material", x))
                    a.setCheckable(True)
                    a.setChecked(x["id"] == mt.get("id"))
            m.addAction(I.icon("plus", 16), "Añadir un material…", lambda: self.edit_card("material"))
            if mt:
                m.addAction("Mis materiales…", lambda: self.edit_card("material", mt))
        if pr.get("kind") == "resin":
            m.addSeparator()
            m.addAction(I.icon("warn", 16), "Antes de usar resina…", self.safety)

    def edit_card(self, what: str, card: dict | None = None) -> None:
        """La pantalla de las fichas, en esa o en una nueva."""
        if self.frame.current() != "cards":
            self.cards.back = self.frame.current()
        self.cards.open(what, card)
        self.frame.go("cards")

    def cards_back(self) -> None:
        self.frame.go(self.cards.back if self.doc else "panel")

    def drop_card(self, what: str, card: dict) -> bool:
        if not self._yes(f"¿Quitar «{card['name']}» de tus fichas? Los trabajos que la usan se quedan sin ella."):
            return False
        (self.printers if what == "printer" else self.materials).delete(card["id"])
        self.refresh()
        return True

    def this_tray(self, material: dict) -> list[tuple[str, str]]:
        """Lo que gasta la bandeja abierta con esa ficha de material."""
        d, pr = self.doc, self.printer()
        if not d or not d["trays"] or not pr or material["kind"] != pr["kind"]:
            return []
        got = J.totals(d, self.tray, pr, material, {x["id"]: self.plastic_of(x) for x in d["pieces"]})
        if got["waiting"]:
            return []
        line = next((x for x in got["lines"] if x["what"] == "Material"), None)
        return [("Resina" if pr["kind"] == "resin" else "Filamento", U.cm3(got["cm3"] * 1000)), ("Coste", U.money(line["value"]) if line else "falta un dato")]

    def mirror_test(self, card: dict) -> None:
        """Un trabajo nuevo con una letra F en relieve: si al imprimir las imágenes de PhootFlow se lee al revés, la ficha pide espejo."""
        from . import piece as P
        self.new_project("Prueba: ¿sale al revés?", go=False)
        self.use_card("printer", card)
        p, t = P.letter()
        J.put(self.doc, J.make(self.cfg, self.doc, "Letra F", p, t))
        self.cur = self.doc["pieces"][0]["id"]
        self.commit("Preparar la prueba")
        self.plate.arrive()
        self.frame.go("result")
        self._info("Es una F para apoyar plana. Guarda las capas como imágenes e imprímelas con el programa de tu impresora. Con la base hacia abajo, "
                   "la F tiene que leerse bien. Si se lee al revés, marca «Sí» en la ficha de tu impresora.")

    def use_card(self, what: str, card: dict) -> None:
        if self.doc is None:
            self.qs.setValue("print3d/" + what, card["id"])
            self.new_project(go=False)
        self.qs.setValue("print3d/" + what, card["id"])
        self.doc[what] = card["id"]
        if what == "printer" and not self.material():
            same = [m for m in self.materials.all() if m["kind"] == card["kind"]]
            self.doc["material"] = same[0]["id"] if len(same) == 1 else ""
        self.saving.reset()
        self.commit("Cambiar la impresora" if what == "printer" else "Cambiar el material")
        if what == "printer" and card["kind"] == "resin" and not self.qs.value("print3d/resin_seen", False, type=bool):
            self.safety()

    def safety(self) -> None:
        if not self.ask:
            return
        if CU.SafetyDialog(self.cfg, self.material() or None, self.color, self).exec() == QDialog.Accepted:
            self.qs.setValue("print3d/resin_seen", True)

    # ------------------------------------------------------------------ piezas
    def add_menu(self) -> None:
        m = QMenu(self)
        m.addAction(I.icon("open", 16), "De un archivo…", lambda: self.add_files())
        try:
            from render3d import link as LK
            for name, rows in (("De FORMS", LK.pieces(self.cfg)), ("De SCULPT", LK.figures(self.cfg))):
                sub = m.addMenu(name)
                sub.setEnabled(bool(rows))
                for r in rows[:40]:
                    sub.addAction(r["name"], lambda r=r: self.add_linked(r))
        except (ImportError, OSError):
            pass
        b = self.strip.b_add
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))
        m.deleteLater()

    def _ready(self) -> None:
        if self.doc is None:
            self.new_project(go=False)

    def add_files(self, paths: list[str] | None = None, no_hollow: str = "") -> None:
        """`no_hollow`: por qué estas piezas no se vacían (Joyería: la cera es para fundir)."""
        paths = paths or self._files()
        if not paths:
            return
        self._ready()
        self.qs.setValue("print3d/folder", os.path.dirname(paths[0]))
        for p in paths:
            self._read(p, no_hollow)

    def _read(self, path: str, no_hollow: str) -> None:
        from . import piece as P
        name = os.path.basename(path)

        def got(info):
            units, why, src = None, no_hollow, BR.stamp(path)
            if info.pop("wax", False):
                units, why = "mm", why or BR.WAX               # lo guardó Joyería: en mm y ya agrandada
            elif info["ask"]:
                from render3d import model_import as MI
                keys = list(MI.UNITS)
                k = self._pick(f"«{name}» no dice en qué unidades está. ¿Cuánto mide de verdad?",
                               [f"{U.size([v * MI.UNITS[u] for v in info['size']])}  ({MI.UNIT_NAMES[u]})" for u in keys], keys.index(info["suggest"]))
                if k < 0:
                    return
                units = keys[k]
            self._bring("file:" + path, lambda: P.from_file(info, units=units), src, name, why)
        self.run.go("read:" + path, lambda: {**P.read(path), "wax": BR.wax(self.cfg, path)}, got, f"Abriendo {name}", lambda e: self._warn(f"No se ha podido abrir «{name}»: {self.says(e)}"))

    def add_linked(self, row: dict) -> None:
        """Una pieza de FORMS o una figura de SCULPT, enlazada. Con `row["whole"]`, todo en una sola pieza y como está montado."""
        from render3d import link as LK

        from . import piece as P
        self._ready()
        src = {"path": row["path"], "module": row["project_name"]}

        def work():
            got = LK.read(self.cfg, row)
            src.update({k: got["source"][k] for k in ("kind", "project", "item", "sig") if got["source"].get(k)})
            pieces, notes = P.from_scene(got["scene"], row["name"])
            if row.get("whole") and len(pieces) > 1:
                pos, tri = P.join(pieces)
                pieces = [{"name": row["name"], "pos": pos, "tri": tri}]
            return pieces, notes
        self._bring("link:" + row["path"], work, src, row["name"], "")

    def _bring(self, key: str, fn, source: dict, name: str, no_hollow: str) -> None:
        doc = self.doc

        def work():
            pieces, notes = fn()
            return [J.make(self.cfg, doc, x["name"], x["pos"], x["tri"], source=source, no_hollow=no_hollow) for x in pieces], notes

        def end(got):
            pieces, notes = got
            if self.doc is None or self.doc["id"] != doc["id"] or not pieces:
                return
            for x in pieces:
                last = J.put(self.doc, x)
                sig = J.signature(x)
                if self.lost.pop(sig, None):                   # volver a añadirla la arregla: se mira otra vez
                    self._asked.clear()
            self.cur = last["id"]
            self.commit("Añadir " + last["name"])
            if self.frame.current() == "panel":
                self.frame.go("pieces")
            if notes:
                self._info("\n".join(notes[:6]))
        self.run.go(key, work, end, f"Añadiendo {name}", lambda e: self._warn(f"No se ha podido añadir «{name}»: {self.says(e)}"))

    def dragEnterEvent(self, e) -> None:
        if self._dropped(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        paths = self._dropped(e.mimeData())
        if paths:
            e.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.add_files(paths))

    @staticmethod
    def _dropped(md) -> list[str]:
        from sculpt.bring import EXTS
        ends = (*EXTS, ".step", ".stp", ".iges", ".igs")
        return [u.toLocalFile() for u in md.urls() if u.toLocalFile().lower().endswith(ends)] if md.hasUrls() else []

    def pick(self, pid: str, node: str = "") -> None:
        if not self.doc or J.piece(self.doc, pid) is None:
            return
        new = pid != self.cur
        self.cur = pid
        self.strip.set_current(pid)
        self.plate.node = node or self.plate.first_node(pid)
        if new or node:
            self._show_page()

    def _strip_menu(self, pid: str, at) -> None:
        self.pick(pid)
        m = QMenu(self)
        m.addAction("Cambiar el nombre…", self.rename_piece)
        m.addAction(I.icon("trash", 16), "Quitar del trabajo", self.remove)
        m.exec(at)
        m.deleteLater()

    def rename_piece(self) -> None:
        x = self.piece()
        t = self._text("Nombre de la pieza:", x["name"]) if x else ""
        if t:
            x["name"] = t[:80]
            self.commit("Cambiar el nombre de la pieza")

    def remove(self) -> None:
        """La quita del trabajo; su archivo no se toca y Ctrl+Z la devuelve."""
        x = self.piece()
        if x:
            k = self.doc["pieces"].index(x)
            J.remove(self.doc, x["id"])
            left = self.doc["pieces"]
            self.cur = left[min(k, len(left) - 1)]["id"] if left else ""
            self.commit("Quitar " + x["name"])

    def set_qty(self, n: int) -> None:
        x = self.piece()
        J.set_qty(self.doc, x, n)
        self.commit("Copias", key="qty:" + x["id"])

    # ------------------------------------------------------------------ lo que se calcula solo
    def mesh_of(self, x: dict):
        """La malla de una pieza (en cualquier hilo), con las últimas a mano."""
        key = J.signature(x)
        with self._lock:
            if key in self._meshes:
                self._meshes.move_to_end(key)
                return self._meshes[key]
        got = J.mesh(self.cfg, self.doc, x)
        with self._lock:
            self._meshes[key] = got
            while len(self._meshes) > 8:
                self._meshes.popitem(last=False)
        return got

    def solid_of(self, x: dict):
        """Su forma, para medir distancias (en cualquier hilo)."""
        from . import clash as CL
        from . import piece as P
        key = J.signature(x)
        got = self._solids.get(key)
        if got is None:
            p, t = self.mesh_of(x)
            got = self._solids[key] = CL.Solid(P.drop(p), t)
        return got

    def _look_tray(self, doc: dict, k: int) -> dict:
        """En el otro hilo. Lo ya mirado de cada pareja se recuerda: mover una pieza solo vuelve a mirar las suyas."""
        solids = {J.signature(x) for x in doc["pieces"]}
        for key in [s for s in self._solids if s not in solids]:
            self._solids.pop(key, None)
        if len(self._pairs) > 50_000:
            self._pairs.clear()
        return J.found(doc, k, self.solid_of, self._pairs)

    def found_of(self, k: int) -> dict | None:
        """Lo que se pisa, va junto o no saldría en esa bandeja; None mientras se mira."""
        if k >= len(self.doc["trays"]):
            return {"clash": [], "close": [], "stuck": []}
        key = J.tray_key(self.doc, k)
        if key in self._found:
            got = self._found[key]
            for s in got["stuck"]:
                s["meant"] = s["key"] in self.doc["meant"]
            return got
        doc, name = copy.deepcopy(self.doc), f"clash:{k}"

        def end(got):
            self._found[key] = got
            while len(self._found) > 40:
                self._found.popitem(last=False)
            self._show_page()

        def bad(e):
            self._asked.discard(key)
            self.saved_lbl.setText("No se ha podido mirar si se tocan: " + self.says(e))
        if key not in self._asked:
            self._asked.add(key)
            self.run.go(name, lambda: self._look_tray(doc, k), end, "Mirando si se tocan", bad, first=True)
        return None

    def review_of(self, x: dict) -> dict | None:
        return self.facts.get(J.review_key(x, self.printer(), self.material()))

    def plastic_of(self, x: dict) -> float | None:
        return self.facts.get(J.plastic_key(x, self.printer()))

    def warns(self, x: dict) -> list[dict]:
        """Los avisos que piden algo y que no se han dejado pasar."""
        return [i for i in (self.review_of(x) or {}).get("issues", ()) if i["level"] == "stop" or i["level"] == "risk" and i["key"] not in x["fine"]]

    def _ask_for(self, key: str, fn, done, text: str, sig: str = "") -> None:
        if key in self._asked:
            return
        self._asked.add(key)

        def bad(e):
            if isinstance(e, FileNotFoundError):
                self.lost[sig] = self.says(e)
                self._refresh_strip()
                self._show_page()
            else:
                self.run.failed.emit(key, e)
        self.run.go(key, fn, done, text, bad)

    def _compute(self) -> None:
        """Lo que falta por saber de cada pieza: su dibujo, sus avisos y, en filamento, su plástico."""
        pr, mt = self.printer(), self.material()
        for x in self.doc["pieces"]:
            y, sig, name = copy.deepcopy(x), J.signature(x), x["name"]
            if sig not in self.thumbs:
                def drawn(img, sig=sig):
                    self.thumbs[sig] = U.pixmap(img, 2.0)
                    self._refresh_strip()
                self._ask_for("draw:" + sig, lambda y=y: PI.draw(*self.mesh_of(y), THUMB[0] * 2, THUMB[1] * 2), drawn, f"Dibujando {name}", sig)
            key = J.review_key(x, pr, mt)
            if self.facts.get(key) is None:
                def seen(got, key=key):
                    self.facts.put(key, got)
                    self._refresh_strip()
                    self._show_page()
                self._ask_for(key, lambda y=y: C.look(*self.mesh_of(y), pr, mt), seen, f"Revisando {name}", sig)
            key = J.plastic_key(x, pr)
            if pr.get("kind") == "filament" and pr.get("nozzle_mm") and self.facts.get(key) is None:
                def weighed(got, key=key):
                    self.facts.put(key, got)
                    self._show_page()
                f = x["fill"]
                self._ask_for(key, lambda y=y, f=dict(f): E.plastic(*self.mesh_of(y), f["walls"] * pr["nozzle_mm"], f["infill"]), weighed, f"Calculando el plástico de {name}", sig)

    def prims_for(self, x: dict, colored: bool, done) -> list | None:
        """Lo que se sube a la tarjeta: ya hecho, o None y `done()` cuando esté."""
        key = x["id"] + J.signature(x) + (":" + J.review_key(x, self.printer(), self.material()) if colored else "")
        if key in self._prims:
            self._prims.move_to_end(key)
            return self._prims[key]
        y, r, deg = copy.deepcopy(x), self.review_of(x) if colored else None, self.printer().get("overhang_deg")

        def work():
            p, t = self.mesh_of(y)
            spots = [a for i in r["issues"] if i["level"] != "info" for a in i["at"]] if r else []
            return S.shown(p, t, S.kinds(p, t, 45.0 if deg is None else deg, spots, 0.035 * max(y["size"])) if colored else None)

        def end(got):
            self._prims[key] = got
            while len(self._prims) > 24:
                self._prims.popitem(last=False)
            done()
        self.run.go("show:" + key, work, end, "", first=True)
        return None

    def cancel(self) -> None:
        self.run.cancel()
        self._asked.clear()                                     # lo que haga falta se vuelve a pedir al cambiar algo
        self.saving.stopped()
        self.plate.stopped()
        self._doing("", 1.0)

    def _doing(self, text: str, v: float) -> None:
        if self.foot.isHidden() == bool(text):
            self.foot.setVisible(bool(text))
            self.air.soon.start()
        if text:
            self.doing.setText(text + "…")
            self.bar.setRange(0, 1000 if v > 0 else 0)
            self.bar.setValue(round(v * 1000))

    # ------------------------------------------------------------------ enseñar
    def refresh(self) -> None:
        d = self.doc
        self.name.setText(d["name"] if d else "")
        self.name.setEnabled(d is not None)
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        pr, mt = self.printer(), self.material()
        self.b_machine.setText(f"{CU.KIND.get(pr.get('kind'), '')} · {pr['name']}" if pr else "Elige tu impresora")
        self.b_machine.setToolTip("Material: " + mt["name"] if mt else "Impresora y material")
        has = bool(d and d["pieces"])
        self.frame.set_enabled("pieces", d is not None)
        if d is not None and not has and self.frame.current() in ("review", "save", "tray", "result"):
            self.frame.go("pieces")
        for k in ("review", "save", "tray", "result"):
            self.frame.set_enabled(k, has)
        if d and has and J.piece(d, self.cur) is None:
            self.cur = d["pieces"][0]["id"]
        if d:
            self.tray = max(0, min(self.tray, len(d["trays"]) - 1))
            self._compute()
            self.frame.set_done("pieces", has)
            looked = [self.review_of(x) for x in d["pieces"]]
            self.frame.set_done("review", has and all(looked) and not any(self.warns(x) for x in d["pieces"]))
            self.frame.set_done("save", any(x["hollow"] for x in d["pieces"]))
            self.frame.set_done("tray", has and bool(d["trays"]) and not J.unplaced(d))
        self._refresh_strip()
        self._show_page()

    def _refresh_strip(self) -> None:
        rows = []
        for x in self.doc["pieces"] if self.doc else ():
            rows.append((x["id"], x["name"], f"×{x['qty']}", self.thumbs.get(J.signature(x)), bool(self.warns(x)) or J.signature(x) in self.lost))
        n = sum(x["qty"] for x in self.doc["pieces"]) if self.doc else 0
        self.strip.title.setText(f"PIEZAS · {n}" if n else "PIEZAS")
        self.strip.set_items(rows, self.cur)

    def _page_changed(self, key: str) -> None:
        was, self._last_page = self._last_page, key
        if was == "tray" and key != "tray":
            self.plate.leave()
        if was == "cards" and key != "cards":
            self.cards.leave()
        if key == "tray" and self.doc:
            self.plate.arrive()
        elif key == "result" and self.doc and not self.doc["trays"]:
            self.plate.arrive()
        elif key == "review":
            self.review.mode("look", show=False)
        self._show_page()

    def _show_page(self) -> None:
        key = self.frame.current()
        if key == "panel":
            self._refresh_panel()
        if key == "cards":
            self.cards.refresh()
            self.air.soon.start()
            return
        page = {"pieces": self.pieces, "review": self.review, "save": self.saving, "tray": self.plate, "result": self.result}.get(key)
        if page is not None and page is not self.pieces and self.doc is not None and not self.doc["pieces"]:
            self.frame.go("pieces")                            # se ha quitado la última: nada de lo de antes a la vista
            return
        if page is not None and self.doc is not None:
            page.refresh()
        self.air.soon.start()

    def set_air(self, m) -> None:
        """Lo que ocupa el marco nuevo por cada lado (`space_frame`); None = apagado."""
        self.air.set(m)

    # ------------------------------------------------------------------ bandeja
    def _moved(self, node: str, dx: float, dy: float) -> None:
        self.plate.move(node, dx, dy)

    def export(self, path: str, then=None) -> None:
        """Escribe la bandeja que se ve. Antes se mira entera: con un aviso grave o con piezas que se pisan no se escribe nada."""
        from . import save as SV
        doc, k, pr, mt = copy.deepcopy(self.doc), self.tray, self.printer(), self.material()
        known = {x["id"]: self.review_of(x) for x in doc["pieces"]}

        def work():
            import export_visible  # noqa: F401 — la primera vez tarda: mejor aquí que en la ventana
            import library.exports  # noqa: F401
            self.gate(doc, k, lambda x: known[x["id"]] or C.look(*self.mesh_of(x), pr, mt), pr)
            return SV.save(path, J.output(self.cfg, doc, k), doc["name"], overwrite=True)

        def end(got):
            import export_visible as EV
            EV.note_exports([got["path"]], module="print3d")
            self.plate.said = self.result.said = f"Guardado: {os.path.basename(got['path'])}"
            self._show_page()
            if then:
                then(got["path"])
        self.run.go("export", work, end, "Guardando la bandeja", lambda e: self._warn("No se ha preparado para imprimir. " + self.says(e)), first=True)

    def save_layers(self) -> None:
        """«Guardar las capas como imágenes»: un .zip con una imagen por capa, a todos los puntos de la pantalla, y leído otra vez antes de darlo por bueno."""
        name = "".join(c for c in self.doc["name"] if c not in '<>:"/\\|?*') + (f" - cuba {self.tray + 1}" if len(self.doc["trays"]) > 1 else "") + " - capas.zip"
        path = self._save_path(name, "Imágenes por capas (*.zip)")
        if path:
            path = path if path.lower().endswith(".zip") else path + ".zip"
            self.qs.setValue("print3d/out", os.path.dirname(path))
            self.write_layers(path)

    def write_layers(self, path: str) -> None:
        from . import raster as RA
        from . import save as SV
        doc, k, pr, mt = copy.deepcopy(self.doc), self.tray, self.printer(), self.material()
        known = {x["id"]: self.review_of(x) for x in doc["pieces"]}

        def work():
            import export_visible  # noqa: F401
            import library.exports  # noqa: F401
            self.gate(doc, k, lambda x: known[x["id"]] or C.look(*self.mesh_of(x), pr, mt), pr)
            meshes, tmp = SV.meshes(J.output(self.cfg, doc, k)), path + ".nuevo"
            try:
                got = RA.write(tmp, RA.Stack(meshes, pr, aa=2), mt, overwrite=True)
                same = RA.compare(tmp, meshes)
                if same["off"] is not None and abs(same["off"]) > 0.02 or same["extra"]["share"] > 0.001:
                    raise ValueError("Al volver a leer las capas no coinciden con las piezas. No se ha guardado nada.")
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
            return {**got, "path": path, "same": same}

        def end(got):
            import export_visible as EV
            EV.note_exports([got["path"]], module="print3d")
            fine = "" if not got["same"]["missing"]["share"] else " Hay detalles más finos que un punto de la pantalla: esos no salen."
            self.result.said = f"Guardado: {os.path.basename(got['path'])}, {got['layers']} capas. Leído otra vez: coincide con las piezas.{fine} {'. '.join(got['notes'])}"
            self._show_page()
        self.run.go("export", work, end, "Guardando las capas", lambda e: self._warn("No se han guardado las capas. " + self.says(e)), first=True)

    def gate(self, doc: dict, k: int, review, printer: dict) -> None:
        """La puerta de todo lo que sale para imprimir (en el otro hilo): `ValueError` con lo que hay que arreglar."""
        why = J.stops(doc, k, printer, review, self._look_tray(doc, k))
        if why:
            raise ValueError(" ".join(why[:3]) + (f" Y {len(why) - 3} más." if len(why) > 3 else "") + " Tu trabajo sí está guardado.")

    def save_as(self, ext: str) -> None:
        name = "".join(c for c in self.doc["name"] if c not in '<>:"/\\|?*') + (f" - bandeja {self.tray + 1}" if len(self.doc["trays"]) > 1 else "") + ext
        path = self._save_path(name, "3MF (*.3mf)" if ext == ".3mf" else "STL (*.stl)")
        if path:
            path = path if path.lower().endswith(ext) else path + ext
            self.qs.setValue("print3d/out", os.path.dirname(path))
            self.export(path)

    def export_current(self) -> None:
        """«Exportar» del marco: todo lo que se puede sacar de la bandeja que se ve."""
        if self.doc is None or not self.doc["pieces"]:
            self._info("Añade antes una pieza: lo que se exporta es la bandeja con tus piezas.")
            return
        if self.tray >= len(self.doc["trays"]) or not self.doc["trays"][self.tray]:
            self.frame.go("tray")                              # las coloca, y ahí mismo están los botones de guardar
            return
        m = QMenu(self)
        m.addAction(I.icon("open", 16), "Abrir en mi programa…", self.open_in_program)
        m.addAction("Guardar la bandeja en 3MF…", lambda: self.save_as(".3mf"))
        m.addAction("Guardar la bandeja en STL…", lambda: self.save_as(".stl"))
        if self.printer().get("kind") == "resin":
            from . import raster as RA
            lack = RA.missing(self.printer())
            m.addAction("Guardar las capas como imágenes…" if not lack else "Capas como imágenes: falta un dato…", self.save_layers if not lack else lambda: self.frame.go("result"))
        m.exec(QCursor.pos())
        m.deleteLater()

    def open_in_program(self) -> None:
        """Guarda el 3MF en la carpeta del trabajo y lo abre con el programa que Windows tenga para esos archivos."""
        try:
            folder = os.path.join(J.folder(self.cfg, self.doc), "salidas")
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            self._warn("No se ha preparado para imprimir. " + claro(e))
            return
        base = ("".join(c for c in self.doc["name"] if c not in '<>:"/\\|?*').strip(" .") or "Bandeja") + (f" - bandeja {self.tray + 1}" if len(self.doc["trays"]) > 1 else "")
        path, n, key = os.path.join(folder, base + ".3mf"), 1, J.tray_key(self.doc, self.tray)
        while os.path.exists(path):
            n += 1
            path = os.path.join(folder, f"{base}-{n}.3mf")

        def then(p):
            try:
                self._start(p)
                self.opened = key
                self._show_page()
            except OSError:
                self._info(f"Este equipo no tiene ningún programa para abrir archivos 3MF. Ábrelo desde el de tu impresora; está en:\n{p}")
        self.export(path, then)
