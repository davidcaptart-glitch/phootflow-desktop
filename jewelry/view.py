"""JOYERÍA: la ventana del espacio (Qt), sobre el kit común (láminas aprobadas D-358, D-366 y D-368).

Recorrido: galería › Diseño (con «Una joya, tres medidas») › Piedras › Revisar (con «Ir al sitio» y Mi taller) › Peso y coste › Fotos › Entregar.
- La joya es `jewelry.project`; todo cambio pasa por `commit` (Ctrl+Z) y se guarda solo. El taller se guarda aparte, en cuanto se toca.
- Lo que se ve al mover un mando es `quick` (milésimas); el sólido de verdad, el peso y si la pieza sale entera los da el motor de FORMS en `Worker`,
  en otro hilo y en su proceso: la ventana no espera nunca.
- Ningún dato de taller viene puesto: lo que falta se dice y se puede preguntar.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import time
from collections import OrderedDict

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QFileDialog, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QToolButton, QVBoxLayout, QWidget

import flow_history as FH
import icons as I
import theme as T
import ui as UI
import workspaces.view_kit as VK
from forms import engine as FE
from textos import claro

from . import checks as C
from . import gems as G
from . import hand as HD
from . import hand_page as HP
from . import look as L
from . import make as MK
from . import metals as ME
from . import pages as PG
from . import pieces as PC
from . import project as PJ
from . import quick as Q
from . import rings as R
from . import shop as SH
from . import sizes as SZ
from . import stage as S
from . import trips as TR
from . import ui_kit as U
from . import versions as V
from .cost_page import CostPage
from .deliver_page import DeliverPage
from .photos_page import PhotosPage
from .sizes_page import SizesPage
from .stones_page import StonesPage
from .worker import Worker

TITLE = "Joyería"
KEEP = 24                                        # anillos ya calculados que se recuerdan


class JewelryView(QWidget):
    def __init__(self, cfg_dir: str, host=None, ask: bool = True, settings: QSettings | None = None, engine=None):
        super().__init__()
        self.cfg, self.host, self.ask = cfg_dir, host, ask
        self.qs = settings if settings is not None else QSettings("PhootFlow", "PhootFlow")
        self.system = self.qs.value("jewelry/system", "es") or "es"
        if self.system not in SZ.SYSTEMS:
            self.system = "es"
        self.doc: dict | None = None
        self.shop = SH.new("Sin taller")
        self.hist: FH.History | None = None
        self.version, self.gid = "finished", ""               # y el grupo de gemas elegido: "" = la central
        self.trouble = ""                                      # por qué no hay sólido
        self.engine, self._own = engine, engine is None
        self.done: OrderedDict[str, dict] = OrderedDict()      # {clave: {"state", "vol", "cast"}}
        self._part: dict = {}                                  # lo que ya se sabe del que se está calculando
        self._found: tuple = ("", [])
        self.trips = TR.Trips(self)
        self.work, self.photo = Worker(self), Worker(self, self._release)     # lo de la pieza, y las fotos aparte: tardan más
        self._surface = self._off = None
        self._pictured = ""
        self._unsaved, self._quiet = "", False                 # por qué no se ha podido guardar, y si hay que callarlo
        self.save_timer = QTimer(self, singleShot=True, interval=1200, timeout=self.save_now)
        self.calc_timer = QTimer(self, singleShot=True, interval=450, timeout=self._compute)
        self.setAcceptDrops(True)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.frame = fr = VK.WorkspaceFrame("jewelry", layout="route")
        self.color = VK.space_color(fr.ws)
        v.addWidget(fr)
        self._topbar()
        self.stage = S.Stage()
        self.stage.glFailed.connect(lambda _t: self.toast("Esta tarjeta gráfica no puede enseñar la joya en 3D. Lo demás funciona igual."))
        self.gallery = PG.GalleryPage(self)
        fr.add_page("panel", "Joyería", "info", self.gallery)
        self.design = PG.DesignPage(self)
        self.design.take()                                     # ya en la ventana: meterlo después la para un momento
        self.check = PG.CheckPage(self)
        fr.add_page("design", "Diseño", "pen", self.design)
        self.stones, self.cost, self.photos, self.deliver = StonesPage(self), CostPage(self), PhotosPage(self), DeliverPage(self)
        fr.add_page("stones", "Piedras", "eye", self.stones)
        fr.add_page("check", "Revisar", "search", self.check)
        fr.add_page("cost", "Peso y coste", "layers", self.cost)
        fr.add_page("photos", "Fotos", "image", self.photos)
        fr.add_page("deliver", "Entregar", "export", self.deliver)
        self.of = {"design": self.design, "stones": self.stones, "check": self.check, "cost": self.cost, "photos": self.photos, "deliver": self.deliver}
        self.sizes = self.of["sizes"] = SizesPage(self)
        fr.add_hidden("sizes", self.sizes)
        self.shop_page = self.of["shop"] = self.check.shop
        fr.add_hidden("shop", self.shop_page)
        self._shop_back = "check"
        self.props = fr.props("", 306)
        self.props.page_card("design", self.design.side)
        self.props.page_card("check", self.check.side)
        self.props.page_card("stones", self.stones.side)
        self.props.page_card("cost", self.cost.side)
        self.props.page_card("photos", self.photos.side)
        self.props.page_card("deliver", self.deliver.side)
        self.props.page_card("sizes", self.sizes.side)
        self.props.page_card("shop", self.shop_page.side)
        for k in ("stones", "cost", "photos", "deliver", "sizes", "shop"):
            fr.sides_for(k, False, True)
        for p in self.of.values():
            fr._tint(p.side)
        fr.sides_for("panel", False, False)
        self.air: tuple | None = None                          # lo que ocupa el marco nuevo; None = apagado
        self.card = None                                       # con él, el panel de la derecha flota en este grupo
        self._tall = 0                                         # el alto que pidió la última vez
        self.fit_timer = QTimer(self, singleShot=True, interval=0, timeout=self._lay_card)
        self.props_side = fr._sides.right
        self.props.body.installEventFilter(self)               # lo que cambia dentro del panel cambia su alto
        self.props_side.fold.changed.connect(lambda _on: self.fit_timer.start(0))
        self.foot = QLabel()
        self.foot.setObjectName("jwFoot")
        self.foot.setStyleSheet(f"QLabel#jwFoot {{ background: {T.SURFACE}; color: {T.TEXT}; border-radius: 8px; }}")
        self.foot.setWordWrap(True)
        self.foot.setContentsMargins(14, 4, 14, 4)
        self.foot.hide()
        self.foot_timer = QTimer(self, singleShot=True, interval=7000, timeout=self.foot.hide)
        v.addWidget(self.foot)
        self.work.failed.connect(lambda e: self.toast(self.says(e)))
        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo), (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence.Save, self.save_version)):
            QShortcut(seq, self, fn, context=Qt.WidgetWithChildrenShortcut)
        fr.pageChanged.connect(self._page_changed)
        fr.go("panel")
        self.refresh()
        QTimer.singleShot(0, self._open_last)

    # ------------------------------------------------------------------ diálogos (sustituibles en las pruebas)
    @staticmethod
    def says(e) -> str:
        return claro(e).strip("'")

    def _warn(self, text: str) -> None:
        if self.ask:
            QMessageBox.warning(self, TITLE, text)

    def _yes(self, text: str) -> bool:
        return not self.ask or QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

    AGAIN = 20000                                              # ms hasta volver a intentar guardar solo

    def _not_saved(self, text: str) -> None:
        """Se dice en grande una vez; después se sigue intentando sin molestar."""
        first, self._unsaved = not self._unsaved, text
        self.saved_lbl.setText("Sin guardar")
        self.saved_lbl.setToolTip(text)
        if first and not self._quiet:
            self._warn(text + "\n\nLo que has hecho sigue aquí. PhootFlow lo intentará otra vez solo; no cierres hasta que se guarde.")
        self.save_timer.start(self.AGAIN)

    def _let_go(self) -> bool:
        """Antes de poner otra joya en su lugar: la de ahora, guardada. Si no se puede, se pregunta: seguir perdería lo último."""
        self._quiet = True                                     # el aviso es la pregunta
        try:
            ok = self.save_now()
        finally:
            self._quiet = False
        return ok or self._yes(self._unsaved + "\n\nSi sigues, se pierde lo que has hecho desde la última vez que se guardó. ¿Seguir?")

    def _last_save(self) -> None:
        """Al cerrar PhootFlow: si no se puede guardar, se puede hacer sitio y volver a intentarlo."""
        self._quiet = True
        while not self.save_now() and self.ask and self._yes(self._unsaved + "\n\nSi cierras ahora, se pierde lo último. ¿Lo intento otra vez?"):
            pass

    def _text(self, title: str, text: str = "") -> str:
        got, ok = QInputDialog.getText(self, TITLE, title, text=text)
        return got.strip() if ok else ""

    def _pick(self, title: str, items: list[str]) -> int:
        got, ok = QInputDialog.getItem(self, TITLE, title, items, 0, False)
        return items.index(got) if ok else -1

    def run_dialog(self, d) -> bool:
        return bool(d.exec())

    def open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def copy_text(self, text: str, said: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.toast(said)

    def toast(self, text: str) -> None:
        self.foot.setText(text)
        self.foot.show()
        self._lay_foot()
        self.foot_timer.start()

    # ------------------------------------------------------------------ cabecera
    def _topbar(self) -> None:
        fr = self.frame
        b = UI.icon_button("folder", "Joyas: nueva, abrir, duplicar, eliminar, versiones")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(I.icon("plus", 16), "Nueva joya", lambda: self.frame.go("panel"))
        need = [m.addAction("Duplicar esta joya", self.duplicate), m.addAction(I.icon("save", 16), "Guardar versión con nombre…  (Ctrl+S)", self.save_version),
                m.addAction(I.icon("refresh", 16), "Volver a una versión…", self.versions), m.addAction(I.icon("trash", 16), "Eliminar esta joya (a la papelera)", self.delete)]
        m.addAction("Recuperar una joya eliminada…", self.restore_deleted)
        VK.menu_needs(m, lambda: self.doc, *need)
        b.setMenu(m)
        fr.header_left(b)
        self.name = QLineEdit()
        self.name.setObjectName("wsTitle")
        self.name.setMinimumWidth(240)
        self.name.setPlaceholderText("Sin joya abierta")
        self.name.setAccessibleName("Nombre de la joya")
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
        self.pair_lbl = QLabel()                               # unos pendientes no llevan talla: son un par, o uno
        self.pair_lbl.setObjectName("muted")
        self.pair_lbl.setContentsMargins(0, 0, 10, 0)
        fr.header_right(self.pair_lbl)
        self.b_less, self.b_size, self.b_more = VK.button("−"), VK.button(""), VK.button("+")
        for b, d, tip in ((self.b_less, -1, "Una talla menos"), (self.b_more, 1, "Una talla más")):
            b.setFixedWidth(32)
            b.setStyleSheet("padding: 5px 0;")
            b.setAutoRepeat(True)
            b.setAccessibleName(tip)
            b.setToolTip(tip + ": cambia el aro; las piedras y sus garras se quedan como están")
            b.clicked.connect(lambda _=False, d=d: self.step_size(d))
        self.m_size = QMenu(self.b_size)
        self.a_size = self.m_size.addAction("Escribir la talla…", self.write_size)
        self.ring_acts = [self.m_size.addAction("Varias tallas a la vez…", self.show_sizes), self.m_size.addSeparator()]
        for k, t in SZ.SYSTEMS.items():
            self.ring_acts.append(self.m_size.addAction(t, lambda k=k: self.set_system(k)))
        self.b_size.setMenu(self.m_size)
        self.size_box = PG.U.row(self.b_less, self.b_size, self.b_more, spacing=3)
        fr.header_right(self.size_box)
        self.b_shop = VK.button("")
        self.b_shop.setAccessibleName("Taller")
        self.m_shop = QMenu(self.b_shop)
        self.m_shop.aboutToShow.connect(self._shop_menu)
        self.b_shop.setMenu(self.m_shop)
        fr.header_right(self.b_shop)

    # ------------------------------------------------------------------ joyas
    def projects(self) -> list[dict]:
        """Las guardadas; las dañadas van delante: no desaparecen de la lista, y al abrirlas se pueden recuperar."""
        bad = [{"id": x["id"], "name": x["name"] or "Joya sin nombre", "what": "Está dañada: ábrela para recuperarla"} for x in PJ.STORE.damaged(self.cfg)]
        return bad + PJ.STORE.list_projects(self.cfg)

    def thumb_path(self, pid: str) -> str:
        p = os.path.join(PJ.STORE.project_dir(self.cfg, pid), "vista.png")
        return p if os.path.isfile(p) else ""

    def _open_last(self) -> None:
        pid = self.qs.value("jewelry/last", "") or ""
        if self.doc is None and pid and os.path.isfile(PJ.STORE.path_of(self.cfg, pid)):
            self.open_project(pid)

    def open_doc(self, doc: dict, go: bool = True) -> None:
        """La pone en la ventana. Quien llama ya ha pasado por `_let_go`: aquí no se vuelve a preguntar."""
        self.save_timer.stop()
        self._unsaved = ""
        self.saved_lbl.setToolTip("")
        self.doc, self.hist = doc, FH.History(doc)
        self.shop = PJ.shop_of(self.cfg, doc)
        self.version, self.check.at = "finished", ""
        self.check.pages.setCurrentIndex(0)
        self.design.pages.setCurrentIndex(0)
        self.qs.setValue("jewelry/last", doc["id"])
        self.saved_lbl.setText("Guardada")
        self._changed(refit=True)
        if go:
            self.frame.go("design")
        if doc["shop"] and not self.has_shop():
            self.toast("El taller de esta joya no está en este equipo o no se puede leer. Sus datos salen como que faltan: elige otro en «Taller».")

    def new_project(self, ring: dict | None = None, size: float = 54.0) -> None:
        if not self._let_go():
            return
        metal = self.qs.value("jewelry/metal", "") or "gold750y"
        ring = ring or PJ.START
        d = PJ.new(ring={"metal": metal, **ring, **({} if PC.ours(ring) else {"size": size})})
        d["shop"] = self.doc["shop"] if self.doc else self.qs.value("jewelry/shop", "") or ""
        try:
            PJ.STORE.save(self.cfg, d)
        except OSError as e:
            self._warn("No se ha podido crear: " + claro(e))
            return
        self.open_doc(d)

    def open_project(self, pid: str) -> bool:
        if not self._let_go():
            return False
        try:
            try:
                d = PJ.STORE.load(self.cfg, pid)
            except (json.JSONDecodeError, UnicodeDecodeError):
                bad = next((x for x in PJ.STORE.damaged(self.cfg) if x["id"] == pid), None)
                if bad is None or bad["when"] is None:
                    raise ValueError("el archivo está dañado y no hay ninguna versión guardada de esta joya.") from None
                if not self._yes(f"El archivo de «{bad['name']}» está dañado. La última versión buena es del {time.strftime('%d-%m-%Y a las %H:%M', time.localtime(bad['when']))}. ¿La recupero? El dañado se aparta, no se borra."):
                    return False
                d = PJ.STORE.repair(self.cfg, pid)
            d = PJ.STORE.recover(self.cfg, pid, d, lambda: self._yes("Hay cambios de un cierre inesperado. ¿Los recupero?"))
        except (OSError, ValueError) as e:
            self._warn("No se ha podido abrir: " + self.says(e))
            return False
        self.open_doc(d)
        return True

    def open_path(self, path: str) -> bool:
        """Una joya `.pfjewel`; si viene de otra carpeta, entra como copia."""
        if not path.lower().endswith(PJ.EXT):
            self._warn("Joyería abre joyas guardadas con PhootFlow (.pfjewel).")
            return False
        head = os.path.dirname(os.path.abspath(path))
        if os.path.normcase(os.path.dirname(head)) == os.path.normcase(os.path.abspath(PJ.STORE.projects_dir(self.cfg))):
            return self.open_project(os.path.basename(head))
        try:
            got = PJ.STORE.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._warn("No se ha podido abrir: " + self.says(e))
            return False
        return self.open_project(got["id"])

    def current_path(self) -> str | None:
        """Lo que hay abierto, para llevarlo a otro módulo. Sin poder guardar no se lleva: sería lo de antes."""
        if not self.save_now():
            return None
        return PJ.STORE.path_of(self.cfg, self.doc["id"]) if self.doc else None

    def dragEnterEvent(self, e) -> None:
        if any(u.toLocalFile().lower().endswith(PJ.EXT) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        p = next((u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith(PJ.EXT)), "")
        if p:
            self.open_path(p)

    def save_now(self) -> bool:
        """Guarda lo que falte. False = no se ha podido, y sigue pendiente."""
        self.save_timer.stop()
        self.save_timer.setInterval(1200)
        if self.doc is None or self.hist is None or self.hist.saved == self.hist.cur:
            return True
        try:
            PJ.STORE.save(self.cfg, self.doc)
            self.hist.saved = self.hist.cur
            self._unsaved = ""
            self.saved_lbl.setText("Guardada · " + time.strftime("%H:%M"))
            self.saved_lbl.setToolTip("")
        except OSError as e:
            self._not_saved("No se ha podido guardar la joya: " + claro(e))
            return False
        look = json.dumps([self.doc["id"], self.ring], sort_keys=True)
        if look == self._pictured:                             # escribir el precio no cambia la foto del proyecto
            return True
        self._pictured = look
        im = TR.picture(self, self.ring, 400, 420)
        if not im.isNull():
            try:
                im.save(os.path.join(PJ.STORE.project_dir(self.cfg, self.doc["id"]), "vista.png"))
                PG.U.art.cache_clear()
            except OSError:
                pass
        return True

    def shutdown(self) -> None:
        self.calc_timer.stop()
        self.stage.spin(False)
        self._last_save()
        self.work.stop()
        self.photo.stop()
        if self._own and self.engine is not None:
            self.engine.close()
            self.engine = None
        self.stage.release_gl()

    def _rename(self) -> None:
        t = self.name.text().strip()
        if self.doc and t and t != self.doc["name"]:
            self.doc["name"] = t[:120]
            self.commit("Cambiar el nombre")

    def duplicate(self) -> None:
        if not self._let_go():
            return
        try:
            d = PJ.STORE.duplicate(self.cfg, self.doc)
        except (OSError, shutil.Error) as e:
            self._warn("No se ha podido duplicar: " + claro(e))
            return
        self.open_doc(d)

    def save_version(self) -> None:
        if self.doc is None:
            return
        if not self.save_now():
            return
        name = self._text("Nombre de la versión:", time.strftime("%d-%m-%Y %H:%M")) if self.ask else "Versión"
        if name:
            try:
                PJ.STORE.snapshot(self.cfg, self.doc, name)
            except OSError as e:
                self._warn("No se ha podido guardar la versión: " + claro(e))
                return
            self.toast(f"Versión guardada: {name}")

    def versions(self) -> None:
        rows = PJ.STORE.versions(self.cfg, self.doc["id"])
        if not rows:
            self.toast("Esta joya aún no tiene versiones guardadas.")
            return
        k = self._pick("Volver a la versión:", [f"{i + 1}. {time.strftime('%d-%m-%Y %H:%M', time.localtime(r['when']))}  {r['label']}" for i, r in enumerate(rows)])
        if k >= 0:
            try:
                old = PJ.STORE.restore_version(rows[k]["path"])
            except (OSError, ValueError) as e:
                self._warn("No se ha podido abrir esa versión: " + self.says(e))
                return
            old["log"], old["away"] = self.doc["log"], self.doc["away"]          # lo entregado, entregado está
            self.doc = old
            self.commit("Volver a una versión")

    def delete(self) -> None:
        if self.doc is None or not self._yes(f"¿Eliminar «{self.doc['name']}»? Queda en la papelera de Joyería y se puede recuperar."):
            return
        pid = self.doc["id"]
        self.save_timer.stop()
        self.work.cancel()
        try:
            PJ.STORE.delete(self.cfg, pid)
        except OSError as e:
            self._warn("No se ha podido eliminar: " + claro(e))
            return
        self.doc = self.hist = None
        self.qs.setValue("jewelry/last", "")
        self.frame.go("panel")
        self.refresh()

    def restore_deleted(self) -> None:
        rows = PJ.STORE.deleted_projects(self.cfg)
        if not rows:
            self.toast("No hay joyas eliminadas.")
            return
        k = self._pick("Recuperar:", [f"{i + 1}. {r['name']}" for i, r in enumerate(rows)])
        if k >= 0:
            try:
                PJ.STORE.restore_deleted(self.cfg, rows[k]["folder"])
            except (OSError, ValueError) as e:
                self._warn("No se ha podido recuperar: " + self.says(e))
                return
            self.open_project(rows[k]["id"])

    # ------------------------------------------------------------------ cambios
    @property
    def ring(self) -> dict | None:
        return self.doc["ring"] if self.doc else None

    def commit(self, label: str, key: str | None = None) -> None:
        if self.hist.commit(self.doc, label, key):
            self.saved_lbl.setText("")
            self.save_timer.start()
        self._changed()

    def _back(self, doc: dict | None) -> None:
        if doc is None:
            return
        other = doc["shop"] != self.doc["shop"]
        doc["log"], doc["away"] = self.doc["log"], self.doc["away"]      # lo que se entregó, se entregó; y lo de FORMS sigue siendo suyo
        self.doc = doc
        if other:
            self.shop = PJ.shop_of(self.cfg, doc)
        self.save_timer.start()
        self._changed()

    def undo(self) -> None:
        if self.hist:
            self._back(self.hist.undo())

    def redo(self) -> None:
        if self.hist:
            self._back(self.hist.redo())

    def _with(self, fn) -> dict | None:
        r = copy.deepcopy(self.ring)
        fn(r)
        try:
            return R.clean(r)
        except ValueError as e:
            self.toast(str(e))
            return None

    def try_edit(self, fn) -> None:
        """Mientras se arrastra un mando: se ve, pero aún no es un cambio."""
        r = self._with(fn)
        if r:
            self.draw(r)

    def edit(self, fn, label: str, key: str | None = None) -> None:
        r = self._with(fn)
        if r is None:                                          # no puede ser: los mandos vuelven a lo que hay
            self.refresh()
            return
        self.replace(r, label, key)

    def replace(self, ring: dict, label: str, key: str | None = None) -> None:
        """Otro anillo. Si encima hay trabajo a mano y el cambio lo reharía, se pregunta antes."""
        if not self.trips.ask_before(R.clean(ring), label):
            self.put_ring(ring, label, key)

    def put_ring(self, ring: dict, label: str, key: str | None = None) -> None:
        auto = self.doc["name"] == R.title(self.ring)
        self.doc["ring"] = R.clean(ring)
        if auto:                                               # el nombre que puso PhootFlow sigue diciendo la verdad
            self.doc["name"] = R.title(self.ring)
        self.commit(label, key)

    def pick_group(self, gid: str) -> None:
        self.gid = gid
        self.refresh()

    def group(self) -> dict | None:
        """El grupo de gemas elegido, o el anillo si es la central: los dos llevan su piedra en «stone»."""
        return G.group(self.ring, self.gid) if self.gid else self.ring

    def set_setting(self, k: str, gid: str = "") -> None:
        kind = "prongs" if k.startswith("prongs") else k
        if PC.ours(self.ring) and not gid:
            self._set_piece(k, kind)
            return
        if k == "none":
            self.edit(lambda r: r.update(stone=None, setting={"type": "none"}), "Quitar la piedra")
            return

        def put(r):
            r = G.group(r, gid) if gid else r
            air = r["setting"].get("air")
            if kind != r["setting"]["type"]:
                r["setting"] = {"type": kind, **({} if air is None else {"air": air})}
            r["stone"] = r["stone"] or dict(PJ.START["stone"])
            if kind == "prongs":
                r["setting"]["count"] = int(k[6:])
        self.edit(put, "Cambiar el engaste")

    def _set_piece(self, k: str, kind: str) -> None:
        """El engaste de un colgante o unos pendientes. En un colgante, chatón y garras son dos bases."""
        r = self.ring
        if k == "none":
            self.toast("Esta base lleva su piedra. Para una sin piedra, elige otra en «Base».")
            return
        if r["base"] in ("drop", "long") and kind == "prongs":
            self.toast("Esta base lleva la piedra en chatón.")
            return

        def put(r):
            air = r["setting"]["air"]
            if r["kind"] == "pendant":
                r["base"] = kind
            if kind != r["setting"]["type"]:
                r["setting"] = {"type": kind, "air": air}
            if kind == "prongs":
                r["setting"]["count"] = int(k[6:])
        self.edit(put, "Cambiar el engaste")

    def set_metal(self, k: str) -> None:
        karat = "585" if "585" in self.ring["metal"] else "750"
        m = f"gold{karat}{k}" if k in "yrw" else k
        self.qs.setValue("jewelry/metal", m)
        self.edit(lambda r: r.update(metal=m), "Cambiar el metal")

    def set_karat(self, karat: str) -> None:
        self.edit(lambda r: r.update(metal=f"gold{karat}{r['metal'][-1]}"), "Cambiar la ley del oro")

    def step_size(self, d: int) -> None:
        if PC.ours(self.ring):                                 # la cadena, de 5 en 5 cm; la muñeca, de medio en medio
            step = 50.0 if self.ring["kind"] == "pendant" else 5.0
            self.set_size((round(self.ring["size"] / step) + d) * step, "size")
            return
        s = self.system
        now = SZ.exact(self.ring["size"], s)
        step = {"mm": 1.0, "es": 1.0, "us": 0.5, "uk": 0.5, "d": 0.2}[s]
        n = round(now / step) + d
        mm = {"mm": lambda x: x, "es": lambda x: x + 40, "us": lambda x: (SZ._US0 + SZ._US * x) * 3.141592653589793, "uk": lambda x: (x - 2) * SZ._UK + SZ._UK0,
              "d": lambda x: x * 3.141592653589793}[s](n * step)
        self.set_size(mm, "size")

    def ask_size(self, now: float) -> float | None:
        t = self._text(f"Talla ({SZ.SYSTEMS[self.system]}):", SZ.label(now, self.system))
        if not t:
            return None
        try:
            return SZ.parse(t, self.system)
        except ValueError as e:
            self._warn(str(e))
            return None

    def write_size(self) -> None:
        if PC.ours(self.ring):
            what = "Largo de la cadena" if self.ring["kind"] == "pendant" else "Contorno de la muñeca, medido con una cinta"
            t = self._text(f"{what} (cm):", f"{PG.coma(self.ring['size'] / 10):g}")
            try:
                if t:
                    self.set_size(PG.U.read(t.lower().replace("cm", "")) * 10)
            except ValueError:
                self._warn("Escribe los centímetros con números, por ejemplo 15,5.")
            return
        mm = self.ask_size(self.ring["size"])
        if mm:
            self.set_size(mm)

    def set_size(self, mm: float, key: str | None = None, sure: bool = False) -> None:
        """Otra talla: solo cambia el aro, y cada gema guarda su distancia a la de al lado. Con algo hecho a mano, antes se enseña qué cambia."""
        try:
            r = R.resized(self.ring, mm)
        except ValueError as e:
            self.toast(str(e))
            return
        if PC.ours(r):
            self.replace(r, "Cambiar la cadena" if r["kind"] == "pendant" else "Cambiar la muñeca", key)
            return
        if HD.made(self.ring) and not sure and r["size"] != self.ring["size"]:
            self.show_sizes(mm)
            return
        was = {i.code for i in C.ring(self.ring) if i.level == C.STOP}
        self.replace(r, "Cambiar la talla", key)
        new = [i.text for i in C.ring(r) if i.level == C.STOP and i.code not in was]
        if new:
            self.toast(f"En la talla {SZ.label(mm, self.system)}: {new[0][0].lower() + new[0][1:]}. Míralo en Diseño › Gemas.")

    def show_sizes(self, mm: float = 0.0) -> None:
        """Varias tallas a la vez; con `mm`, qué cambia al pasar a esa."""
        if self.page() != "sizes":
            self.sizes.back = self.page()
        if mm and round(mm, 3) not in self.sizes.sizes():
            self.sizes.put(mm)
        self.sizes.target = round(mm, 3)
        self.frame.go("sizes")
        self.refresh()

    def set_system(self, k: str) -> None:
        self.system = k
        self.qs.setValue("jewelry/system", k)
        self.refresh()

    def set_version(self, k: str) -> None:
        if k != "finished":
            lost = V.missing(self.ring, self.shop, shape=k == "cast")
            if lost:
                self.version = "finished"
                self.refresh()
                self.toast("Falta de tu taller: " + "; ".join(t.split(" (")[0].lower() for t in lost) + ". Está en «Taller ▾ › Mi taller».")
                return
        self.version = k
        self.draw()
        self.refresh()

    # ------------------------------------------------------------------ el taller
    def has_shop(self) -> bool:
        return bool(self.doc and self.doc["shop"] == self.shop["id"])

    def limits(self) -> dict:
        return SH.limits(self.shop)

    def _shop_menu(self) -> None:
        m = self.m_shop
        m.clear()
        rows = PJ.shops(self.cfg)
        for s in rows:
            a = m.addAction(s["name"], lambda s=s: self.use_shop(s))
            a.setCheckable(True)
            a.setChecked(self.has_shop() and s["id"] == self.shop["id"])
            a.setEnabled(self.doc is not None)
        if rows:
            m.addSeparator()
        a = m.addAction("Mi taller…", self.open_shop)
        b = m.addAction("Otro taller nuevo…", self.new_shop)
        for x in (a, b):
            x.setEnabled(self.doc is not None)

    def use_shop(self, s: dict) -> None:
        self.shop = s
        self.doc["shop"] = s["id"]
        self.qs.setValue("jewelry/shop", s["id"])
        self.commit("Cambiar de taller")

    def new_shop(self) -> None:
        name = self._text("Cómo se llama el taller:")
        if name:
            s = SH.new(name)
            try:
                PJ.save_shop(self.cfg, s)
            except OSError as e:
                self._warn("No se ha podido guardar el taller: " + claro(e))
                return
            self.use_shop(s)
            self.open_shop()

    def open_shop(self) -> None:
        self.show_shop(True)

    def show_shop(self, on: bool) -> None:
        """«Mi taller», y de vuelta a donde se estaba."""
        if on and self.page() != "shop":
            self._shop_back = self.page() if self.page() in ("design", "stones", "check", "cost", "deliver", "sizes") else "check"
            self.shop_page.begin()
        self.frame.go("shop" if on else self._shop_back)

    def shop_changed(self) -> None:
        """Se ha tocado un dato del taller: se guarda ya. El primero crea el taller."""
        if not self.has_shop():
            if self.shop["name"] == "Sin taller":
                self.shop["name"] = "Mi taller"
                for box in (self.shop["data"], self.shop["tariffs"], *self.shop["metals"].values()):
                    for f in box.values():
                        if isinstance(f, dict) and f.get("source") == "Sin taller":
                            f["source"] = "Mi taller"
            self.doc["shop"] = self.shop["id"]
            self.qs.setValue("jewelry/shop", self.shop["id"])
            self.hist.commit(self.doc, "Poner un taller")
            self.save_timer.start()
        try:
            PJ.save_shop(self.cfg, self.shop)
        except OSError as e:
            self._warn("No se ha podido guardar el taller: " + claro(e))
        self._changed()

    # ------------------------------------------------------------------ avisos
    def issues(self) -> list:
        """Los de las medidas, al momento; y si la pieza no sale entera, el del sólido."""
        key = json.dumps([self.ring, self.limits(), self.trouble, SH.get(self.shop, "polish_out"), self.result().get("vol", {}).get("finished"), SH.get(self.shop, "density", self.ring["metal"])], sort_keys=True)
        if self._found[0] != key:
            out = C.ring(self.ring, self.limits(), self.result().get("vol", {}).get("finished"), SH.get(self.shop, "density", self.ring["metal"]))
            if HD.relief(self.ring):
                from . import relief as RL
                out += RL.issues(self.ring, self.shop, self.cfg)
                out.sort(key=lambda i: (C.STOP, C.ASK, C.MISSING).index(i.level))
            st = self.result().get("state")
            if st and "finished" in st[0]:
                out += C.engraved(self.ring, st[0]["finished"].cuts, self.limits())
                out.sort(key=lambda i: (C.STOP, C.ASK, C.MISSING).index(i.level))
            if st and st[1]:
                out.insert(0, C.Issue("solid", C.STOP, "Pieza", "La pieza no sale entera", st[1]))
            self._found = (key, out)
        return self._found[1]

    def live_issues(self) -> list:
        """Sin los que se han dejado a sabiendas (y siguen midiendo lo mismo)."""
        ok = self.doc["accepted"]
        return [i for i in self.issues() if i.level != C.ASK or i.value is None or abs(ok.get(i.code, -1e9) - i.value) > 1e-9]

    def accept(self, code: str, value: float | None) -> None:
        if value is None:
            self.doc["accepted"].pop(code, None)
        else:
            self.doc["accepted"][code] = float(value)
        self.commit("Anotar un aviso" if value is not None else "Quitar la nota")

    def accept_all(self, items: list) -> None:
        for i in items:
            self.doc["accepted"][i.code] = float(i.value)
        self.commit("Anotar los avisos")
        self.toast("Anotado. El taller lo verá en su ficha y podrá decir que no.")

    def spots(self) -> dict:
        out = Q.spots(self.ring)
        if HD.relief(self.ring):
            from . import relief as RL
            at = RL.place(self.cfg, self.ring)
            if at:
                out["relief"] = at
        return out

    # ------------------------------------------------------------------ el sólido
    def _key(self, ring: dict | None = None) -> str:
        r, bare = ring or self.ring, lambda s: s and {k: v for k, v in s.items() if k != "gem"}  # noqa: E731 — cuál es la piedra no cambia el metal
        try:
            cast = V.cast(r, self.shop)
        except ValueError:
            cast = None
        return json.dumps([*([PC.form(r)] if PC.ours(r) else [r["size"], r["band"]]), r["setting"], bare(r["stone"]), [{**g, "stone": bare(g["stone"])} for g in r["groups"]], HD.shape(r), cast], sort_keys=True)

    def solved(self, ring: dict) -> dict:
        """Lo que ya ha hecho el motor de ese anillo; vacío si nada."""
        return self.done.get(self._key(ring), {})

    def keep(self, ring: dict, got: dict) -> None:
        self.done[self._key(ring)] = got
        while len(self.done) > KEEP:
            self.done.popitem(last=False)

    def result(self) -> dict:
        if self.doc is None:
            return {}
        k = self._key()
        return self.done.get(k) or (self._part if self._part.get("key") == k else {})

    def busy(self) -> bool:
        return self.calc_timer.isActive() or self.work.busy("solid")

    def solid_ok(self) -> bool:
        st = self.result().get("state")
        return bool(st and st[0] and not st[1])

    def inside(self) -> float:
        """El perímetro por dentro, medido en la pieza ya hecha."""
        return MK.inner_size(self.result()["state"][0]["finished"].pos)

    def weight(self, which: str):
        """`metals.Weight` de esa versión, o None si aún no se sabe."""
        vol = self.result().get("vol", {}).get(which)
        return None if vol is None else ME.weight(vol, self.ring["metal"], SH.get(self.shop, "density", self.ring["metal"]))

    def need_engine(self) -> bool:
        if self.engine is None:
            if not FE.find():
                self.trouble = "Falta el motor de FORMS: ábrelo una vez para instalarlo"
                self.toast(self.trouble)
                return False
            self.engine = FE.Engine()
        return True

    def solve(self, doc: dict, stop, got=None, shop: dict | None = None) -> dict:
        """El sólido de esa joya y su fundida, en el hilo de trabajo: {"state", "vol", "cast"}."""
        shop = shop or copy.deepcopy(self.shop)
        job = MK.Job(self.engine, doc, shop, soft=stop, got=got, cfg=self.cfg)
        made, error, why, _sink = state = job.state()
        out = {"state": state, "vol": {k: s.volume for k, s in made.items() if k in ("finished", "cast")}, "cast": None}
        if PC.ours(job.ring):                                  # aquí el sólido sí se enseña: el dibujo rápido no lleva los agujeros pequeños
            out.update({k: Q.shade(s.pos, s.tri, s.kind, Q.names(job.ring)) for k, s in made.items() if k in ("finished", "cast")})
            return out
        if HD.made(job.ring):                                  # el dibujo rápido no sabe de lo hecho a mano: se enseña lo que ha salido
            c = {"finished": None, "cast": V.cast(job.ring, shop) if "cast" in made else None}
            out.update({k: Q.shade(s.pos, s.tri, HD.kinds(job.ring, c[k], s.pos, s.tri), Q.names(job.ring)) for k, s in made.items() if k in c})
            return out
        if "cast" in made:
            c, s = V.cast(job.ring, shop), made["cast"]
            head = Q.shade(s.pos, s.tri, Q.kinds(job.ring, c, s.pos, s.tri), Q.names(job.ring))
            out["cast"] = {**head, "band": Q.mesh(job.ring, c)["band"]}          # el aro es el mismo y sale más liso
        return out

    def _compute(self) -> None:
        if self.doc is None or self._key() in self.done:
            return
        if not self.need_engine():
            self.refresh()
            return
        key, doc, shop = self._key(), copy.deepcopy(self.doc), copy.deepcopy(self.shop)
        self._part = {"key": key, "vol": {}}

        def run(stop):
            return self.solve(doc, stop, lambda k, s: self.work.tell(stop, self._step, key, k, s.volume), shop)

        def end(got):
            self.done[key] = got
            while len(self.done) > (6 if HD.made(self.ring) else KEEP):      # con relieve, cada uno pesa decenas de MB
                self.done.popitem(last=False)
            self.trouble = got["state"][1]
            if key == self._key():
                if self.version != "finished" or HD.made(self.ring) or PC.ours(self.ring):
                    self.draw()
                self.refresh()

        def bad(e):
            self.trouble = "El motor de FORMS no ha respondido: " + self.says(e)
            self.refresh()
        self.work.go("solid", run, end, "Calculando", bad)

    def _step(self, key: str, which: str, volume: float) -> None:
        if self._part.get("key") == key:
            self._part["vol"][which] = volume
            if self.page() == "design":
                self.design.refresh_facts() if self.design.stage_showing() else self.design.refresh()
            elif self.page() in ("cost", "deliver", "sizes"):
                self.of[self.page()].refresh()

    def job(self) -> MK.Job:
        """La joya ya calculada, para escribirla sin repetir nada."""
        return MK.Job(self.engine, copy.deepcopy(self.doc), copy.deepcopy(self.shop), cfg=self.cfg).take(self.result()["state"])

    # ------------------------------------------------------------------ fotos
    def _ready(self) -> None:
        """Lo que el hilo de las fotos necesita de este para pintar."""
        if self._surface is None:
            from render3d import gl as RG
            self._surface = RG.offscreen_surface()

    def _painter(self):
        """El pintor de las fotos, uno para todas; se crea y se suelta en su hilo."""
        if self._off is None:
            from render3d.pbr import SceneOffscreen
            self._off = SceneOffscreen(self._surface)
        if not self._off.ok:
            raise ValueError("Esta tarjeta gráfica no puede hacer la foto")
        return self._off

    def _release(self) -> None:
        if self._off is not None:
            self._off.close()
            self._off = None

    def shoot(self, tasks: list, each, progress, done, bad) -> None:
        """Hace esas fotos (`photos.task`) en su hilo: `each(i, ruta)`, `progress(0..1)`, `done(None)`, `bad(error)`."""
        self._ready()
        cfg, pid = self.cfg, self.doc["id"]

        def run(stop):
            import export_visible  # noqa: F401 — la primera vez tarda: mejor aquí que en la ventana

            from . import photos as P
            off = self._painter()
            for i, t in enumerate(tasks):
                path = P.make(off, t, stop, progress and (lambda f: self.photo.tell(stop, progress, f)))
                if t["what"] in ("whole", "close"):
                    P.keep(cfg, pid, t["ring"], t["what"], path)
                self.photo.tell(stop, each, i, path)
        self.photo.go("shoot", run, done, "Haciendo fotos", bad)

    def still(self, key: str, sc: dict, shot: dict, done) -> None:
        """Una imagen acabada para enseñarla, sin guardarla."""
        self._ready()

        def run(stop):
            from . import photos as P
            return P.still(self._painter(), sc, shot, stop)
        self.photo.go(key, run, lambda im: im is not None and done(im), "", lambda _e: None)

    def worn(self, ring: dict, shirt: str, bg: str, sizes: dict, each, bad) -> None:
        """La joya en el maniquí: `each(cuál, imagen)` de cada una de `sizes` = {vista: (ancho, alto)}."""
        self._ready()
        parts = self.parts("finished", ring)[0]

        def run(stop):
            from . import photos as P
            from . import worn as WN
            off, sc = self._painter(), WN.scene(ring, parts, shirt, bg)
            for k, size in sizes.items():
                im = P.still(off, sc, WN.shot(sc, ring, k, size), stop, label=False)        # la que se guarda sí lo lleva
                if im is None:
                    return
                self.photo.tell(stop, each, k, im)
        self.photo.go("worn", run, None, "Poniéndola en el maniquí", bad)

    # ------------------------------------------------------------------ guardar fuera
    def ask_folder(self, title: str) -> str:
        import free_export_ui as FEU
        if not FEU.ask(self, "jewelry"):
            return ""
        d = QFileDialog.getExistingDirectory(self, title, self.qs.value("jewelry/out", "") or "")
        if d:
            self.qs.setValue("jewelry/out", d)
        return d

    def save_path(self, name: str, ext: str) -> str:
        import free_export_ui as FEU
        if not FEU.ask(self, "jewelry"):
            return ""
        path, _f = QFileDialog.getSaveFileName(self, "Guardar", os.path.join(self.qs.value("jewelry/out", "") or "", name), f"{ext[1:].upper()} (*{ext})")
        if path:
            path = path if path.lower().endswith(ext) else path + ext
            self.qs.setValue("jewelry/out", os.path.dirname(path))
        return path

    def given(self, paths: list, said: str) -> None:
        """Lo que ha salido: se cuenta a LIBRARY y se dice."""
        import export_visible as EV
        EV.note_exports(paths, PJ.STORE.path_of(self.cfg, self.doc["id"]) if self.doc else None, "jewelry")
        if said:
            self.toast(said)

    # ------------------------------------------------------------------ dibujar
    def parts(self, which: str, ring: dict | None = None) -> tuple[dict, dict | None]:
        """(trozos, lo que se suma al fundir) de esa versión: del motor si ya está; si no, el dibujo rápido."""
        r = ring or self.ring
        if which == "finished":
            return ((HD.made(r) or PC.ours(r)) and self.solved(r).get("finished")) or Q.mesh(r), None
        cast = V.cast(r, self.shop)
        ready = self.solved(r).get("cast")
        return ready or Q.mesh(r, cast), cast

    def scene(self, which: str, ring: dict | None = None) -> dict:
        r = ring or self.ring
        parts, _cast = self.parts(which, ring)
        if which == "print":
            return L.scene(parts, r, stone=False, plain=T.VIOLET_LIGHT, grow=V.scale(r, self.shop))
        return L.scene(parts, r, stone=which == "finished")

    def picture(self, which: str, w: int, h: int) -> QPixmap | None:
        k = self.devicePixelRatioF()
        im = self.stage.picture(S.ground(self.scene(which)), round(w * k), round(h * k))
        if im.isNull():
            return None
        pm = QPixmap.fromImage(im)
        pm.setDevicePixelRatio(k)
        return pm

    def ring_picture(self, ring: dict, w: int, h: int) -> QPixmap | None:
        """Una foto rápida de ese anillo, terminado."""
        k = self.devicePixelRatioF()
        im = TR.picture(self, ring, round(w * k), round(h * k))
        if im.isNull():
            return None
        pm = QPixmap.fromImage(im)
        pm.setDevicePixelRatio(k)
        return pm

    def draw(self, ring: dict | None = None, refit: bool = False) -> None:
        """Pone en el visor lo que toca en esta página."""
        r = ring or self.ring
        if r is None:
            return
        try:
            if self.page() == "check":
                sc = L.scene(self.parts("finished", r)[0] if HD.made(r) or not PC.ours(r) else Q.mesh(r), r, tint={**{k: U.PIECE for k in Q.names(r)}, **self._tones(C.ring(r, self.limits()) if ring else self.issues())})
                self.stage.set_option("exposure", S.EXPOSURE - 0.75)
            else:
                which = "finished" if self.page() == "stones" else self.version
                sc = self.scene(which, ring)
                stop = [i for i in C.ring(r) if i.level == C.STOP] if which == "finished" and r["groups"] else []
                if stop:                                       # lo que no cabe, en rojo también mientras se diseña
                    sc = L.scene(self.parts("finished", ring)[0], r, tint=self._tones(stop))
                self.stage.set_option("exposure", S.EXPOSURE)
        except ValueError as e:                                # la versión ya no se puede: se vuelve a la terminada
            self.toast(str(e))
            self.version = "finished"
            sc = self.scene("finished", ring)
        self.stage.caption = "" if self.page() in ("check", "stones") else "Cambiada a mano" if HD.made(r) and self.version == "finished" else PG.CAPTION[self.version]
        self.stage.show_ring(sc, refit)

    def theme_changed(self) -> None:
        """De noche a día o al revés: el visor lleva el fondo de la ventana y pinta los avisos con sus colores. La joya, la vista y lo escrito no se tocan."""
        if self.ring is None:
            return
        self.draw()
        self.check.points()
        self.design.three_pictures()
        self.deliver.print_picture()

    @staticmethod
    def _tones(issues: list) -> dict:
        """{trozo: color} de lo que tiene avisos; manda el peor."""
        part = {**dict.fromkeys(("weight", "wrist", "hand"), ("band",)), "thin": ("band", "loose"), "chain": ("loose",), "end": ("loose",), "band": ("band",), "solid": ("band",), "wall": ("bezel",), "prong": ("prongs",), "seat": ("prongs",), "cover": ("prongs",), "gap": ("rails",),
                "between": ("beads",), "under": ("beads",), "rim": ("beads",), "culet": ("beads",), "engrave": ("band",), "engrave_past": ("band",), "touch": Q.PARTS[1:]}
        out = {}
        for i in reversed(issues):
            code, who = C.base(i.code)
            for g in who.split("+") if i.level != C.MISSING else ():
                out.update({p + ("@" + g if g else ""): T.DANGER if i.level == C.STOP else T.CROSS_WARN for p in part.get(code, ())})
        return out

    def _changed(self, refit: bool = False) -> None:
        self.trouble = ""
        self.calc_timer.start()
        self.draw(refit=refit)
        self.refresh()

    # ------------------------------------------------------------------ páginas
    def page(self) -> str:
        return self.frame.current()

    def sides(self) -> None:
        self.frame.sides_for("design", False, self.design.stage_showing())
        self.fit_timer.start()

    TITLES = {"design": "Diseño", "stones": "La piedra", "check": "Revisar", "cost": "Peso y coste", "photos": "Fotos", "deliver": "Entregar", "sizes": "Tallas", "shop": "Mi taller"}
    EDGE = 16

    def set_air(self, m) -> None:
        """Lo que ocupa el marco nuevo por cada lado (`space_frame`): el visor llega a los bordes de la ventana y el panel flota. None = apagado."""
        air = None if m is None else tuple(m)
        if air == self.air:
            return
        self.air = air
        side, lay = self.props_side, self.layout()
        if air is None and self.card is not None:
            self.frame.body.addWidget(side.holder)
            self._bare(False)
            self.card.shade.deleteLater()
            self.card.deleteLater()
            self.card = None
            lay.addWidget(self.foot)
        elif air is not None and self.card is None:
            from shell_frame import Group
            self.card = g = Group(self, "Ajustes de la joya")
            g.cut = 18
            g.setProperty("assistantAvoid", True)
            h = QVBoxLayout(g)
            h.setContentsMargins(5, 5, 5, 6)
            h.addWidget(side.holder)
            self._bare(True)
            lay.removeWidget(self.foot)
        self._lay_card()

    def _bare(self, on: bool) -> None:
        """El panel, sin fondo ni recuadros propios: los pone el grupo que flota."""
        p = self.props
        p.setStyleSheet("QFrame#wsProps { background: transparent; border: 0; } QFrame#wsCard { background: transparent; }" if on else
                        f"QFrame#wsProps {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}")
        for c in p.pages.values():
            c.lay.setContentsMargins(*((2, 0, 2, 4) if on else (12, 10, 12, 10)))

    def eventFilter(self, o, e) -> bool:
        if e.type() == QEvent.LayoutRequest and o is self.props.body and self.card is not None:
            self.fit_timer.start(0)
        return super().eventFilter(o, e)

    def _lay_card(self) -> None:
        """Coloca el panel que flota y dice a cada página cuánto sitio le queda."""
        page = self.page()
        stage = self.of.get(page) if page in ("design", "check") and self.of[page].stage_showing() else None
        self.props.title.setText(self.TITLES.get(page, "") if self.card is not None else "")
        if self.card is None:
            self.frame.pages.setContentsMargins(0, 0, 0, 0)
            self.design.set_air(None)
            self.check.set_air(None)
            return
        (l, t, r, b), w, h, g = self.air, self.width(), self.height(), self.card
        on = not self.props_side.holder.isHidden()
        free = r + self.EDGE
        if on:
            wide = g.layout().sizeHint().width()
            tall = min(max(120, h - t - b), self._card_need() if self.props_side.fold.is_open() else 260)
            if self._tall != tall:
                self._tall = tall
                self.fit_timer.start(60)                       # los avisos de varias líneas toman su alto un paso después: se mide otra vez hasta que no cambie
            g.setGeometry(w - free - wide, t, wide, tall)
            free += wide + 14
        g.setVisible(on)
        g.raise_()
        self.frame.pages.setContentsMargins(*((0, 0, 0, 0) if stage else (l, t, free if on else r, b)))
        if stage:
            stage.set_air((l, t, free, b))
        self._lay_foot()

    def _card_need(self) -> int:
        """El alto que piden los ajustes de esta página: el panel no tapa más visor del que hace falta."""
        p = self.props
        lay = p.lay
        page = p.pages.get(self.page())
        words = page.findChildren(VK.Words) if page is not None else []
        was = [w.minimumHeight() for w in words]
        for w in words:
            w._fit()
        if was != [w.minimumHeight() for w in words]:          # el alto de un aviso largo llega a cada caja de una vez, sin que el panel crezca a la vista
            for x in reversed([page, *page.findChildren(QWidget)]):
                if x.layout() is not None:
                    x.layout().invalidate()
                    x.layout().activate()
            lay.invalidate()
        lay.activate()
        body = lay.totalHeightForWidth(p.width() - 20) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        rest = sum(x.sizeHint().height() + 8 for x in (p.next_lab, p.b_next) if not x.isHidden())
        return body + rest + p.head.sizeHint().height() + 8 + 16 + 11 + 34

    def _lay_foot(self) -> None:
        """La frase de abajo, sobre lo que flota y sin taparlo."""
        if self.card is None or self.foot.isHidden():
            return
        l, t, r, b = self.air
        right = self.card.x() - 14 if self.card.isVisible() else self.width() - r - self.EDGE
        f, room = self.foot, max(200, right - l)
        f.setWordWrap(False)
        w = min(room, f.sizeHint().width())
        f.setWordWrap(w == room)
        h = f.heightForWidth(w) if w == room else f.sizeHint().height()
        low = max((g.height() + 14 for g in self.of[self.page()].groups[1:]), default=8) if self.page() in ("design", "check") else 8
        f.setGeometry(l + (room - w) // 2, self.height() - b - low - h, w, h)
        f.raise_()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._lay_card()

    def _page_changed(self, key: str) -> None:
        if key != "panel" and self.doc is None:
            self.frame.go("panel")
            return
        if key != "cost":
            self.cost.setCurrentIndex(0)
        if key != "check":
            self.stage.marks = []
            self.check.at = ""
            self.check.pages.setCurrentIndex(0)
        if key in ("design", "check", "stones"):
            self.of[key].take()
            self.sides()
            self.draw(refit=True)
        self.refresh()
        self._lay_card()

    def refresh(self) -> None:
        d, on = self.doc, self.doc is not None
        for k in self.of:
            if k not in ("sizes", "shop"):
                self.frame.set_enabled(k, on)
        if not self.name.hasFocus():
            self.name.setText(d["name"] if on else "")
            self.name.setCursorPosition(0)
        self.name.setEnabled(on)
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        ours = on and PC.ours(self.ring)
        self.size_box.setVisible(on and self.ring.get("kind") != "earrings")
        self.pair_lbl.setVisible(on and self.ring.get("kind") == "earrings")
        for a in self.ring_acts:
            a.setVisible(not ours)
        if on:
            if self.gid not in [g["id"] for g in self.ring["groups"]]:
                self.gid = "" if self.ring["stone"] or not self.ring["groups"] else self.ring["groups"][0]["id"]
            self.pair_lbl.setText("Son un par" if ours and self.ring["fit"].get("pair") == "mirror" else "Uno solo")
            cm = f"{PG.coma(self.ring['size'] / 10):g} cm" if ours else ""
            self.b_size.setText(f"{'Cadena' if self.ring['kind'] == 'pendant' else 'Muñeca'} {cm}" if ours else f"Talla {SZ.label(self.ring['size'], self.system)}")
            self.a_size.setText("Escribir los centímetros…" if ours else "Escribir la talla…")
            for b, t in ((self.b_less, "Menos"), (self.b_more, "Más")) if ours else ():
                b.setToolTip(f"{t} {'cadena' if self.ring['kind'] == 'pendant' else 'muñeca'}")
            self.b_size.setToolTip(("El largo de la cadena. No va en el archivo" if self.ring["kind"] == "pendant" else "El contorno de la muñeca, medido con una cinta") if ours else f"{PG.coma(self.ring['size']):g} mm por dentro · {SZ.SYSTEMS[self.system]}")
        self.b_shop.setText(f"Taller: {self.shop['name']}" if self.has_shop() else "Taller: sin poner")
        page = self.page()
        if page == "panel":
            self.gallery.refresh()
        elif on:
            self.frame.set_done("check", not any(i.level != C.MISSING for i in self.live_issues()) and self.solid_ok())
            self.of[page].refresh()
        if on:
            self.next_step()

    def next_step(self) -> None:
        """El botón fijo de abajo a la derecha: ir al paso siguiente, o lo que se hace en ese paso."""
        page, own = self.page(), {"shop": self.shop_page, "sizes": self.sizes, "check": self.check, "photos": self.photos, "deliver": self.deliver}
        if page in own:
            text, fn = own[page].next()
        else:
            to = {"design": "stones" if G.total(self.ring) else "check", "stones": "check", "cost": "photos"}.get(page)
            text, fn = ({"stones": "Piedras", "check": "Revisar", "photos": "Fotos"}[to], lambda: self.frame.go(to)) if to else ("", None)
        self.props.set_quiet(text == "Cancelar")
        self.props.set_next(text, fn)
        if page in ("photos", "deliver"):                      # ahí no es un paso: es lo que se hace
            self.props.next_lab.hide()
            self.props.b_next.setText(text)
        self.fit_timer.start()

    # ------------------------------------------------------------------ a otros módulos
    def to_forms(self, tool: str = "") -> None:
        """Seguir en FORMS con vuelta a esta joya, o llevarse una copia suelta."""
        if self.trips.ready():
            d = HP.LeaveDialog(self)
            if self.run_dialog(d):
                self.trips.copy_to_forms(tool) if d.loose else self.trips.to_forms(tool)

    def free(self) -> None:
        """«Diseño libre»: añadir formas y piedras tocando la joya, en FORMS."""
        self.to_forms("jadd")

    def engrave(self) -> None:
        """Un nombre o un dibujo, con «Grabar y relieve» de FORMS ya en la mano."""
        self.to_forms("text3d")

    def to_sculpt(self) -> None:
        """Un relieve en SCULPT, con vuelta a esta joya."""
        self.trips.to_sculpt()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.doc is not None and self.page() == "design":   # se puede haber vuelto sin pasar por la banda
            self.design.refresh()
