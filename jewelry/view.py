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
import time
from collections import OrderedDict

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QToolButton, QVBoxLayout, QWidget

import flow_history as FH
import icons as I
import theme as T
import ui as UI
import workspaces.view_kit as VK
from forms import engine as FE
from textos import claro

from . import checks as C
from . import look as L
from . import make as MK
from . import metals as ME
from . import pages as PG
from . import project as PJ
from . import quick as Q
from . import rings as R
from . import shop as SH
from . import sizes as SZ
from . import stage as S
from . import versions as V
from .worker import Worker

TITLE = "Joyería"
KEEP = 12                                        # anillos ya calculados que se recuerdan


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
        self.version = "finished"
        self.trouble = ""                                      # por qué no hay sólido
        self.engine, self._own = engine, engine is None
        self.done: OrderedDict[str, dict] = OrderedDict()      # {clave: {"state", "vol", "cast"}}
        self._part: dict = {}                                  # lo que ya se sabe del que se está calculando
        self._found: tuple = ("", [])
        self.work = Worker(self)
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
        self.stage.glFailed.connect(lambda _t: self.toast("Esta tarjeta gráfica no puede enseñar el anillo en 3D. Lo demás funciona igual."))
        self.gallery = PG.GalleryPage(self)
        fr.add_page("panel", "Joyería", "info", self.gallery)
        self.design = PG.DesignPage(self)
        self.design.take()                                     # ya en la ventana: meterlo después la para un momento
        self.check = PG.CheckPage(self)
        fr.add_page("design", "Diseño", "pen", self.design)
        fr.add_locked("stones", "Piedras")
        fr.add_page("check", "Revisar", "search", self.check)
        for k, t in (("cost", "Peso y coste"), ("photos", "Fotos"), ("deliver", "Entregar")):
            fr.add_locked(k, t)
        self.props = fr.props("", 306)
        self.props.page_card("design", self.design.side)
        self.props.page_card("check", self.check.side)
        fr.sides_for("panel", False, False)
        self.foot = QLabel()
        self.foot.setObjectName("muted")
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
        return str(e) if isinstance(e, ValueError) else claro(e).strip("'")

    def _warn(self, text: str) -> None:
        if self.ask:
            QMessageBox.warning(self, TITLE, text)

    def _yes(self, text: str) -> bool:
        return not self.ask or QMessageBox.question(self, TITLE, text) == QMessageBox.Yes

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
        self.b_shop = VK.button("")
        self.b_shop.setAccessibleName("Taller")
        self.m_shop = QMenu(self.b_shop)
        self.m_shop.aboutToShow.connect(self._shop_menu)
        self.b_shop.setMenu(self.m_shop)
        fr.header_right(self.b_shop)

    # ------------------------------------------------------------------ joyas
    def projects(self) -> list[dict]:
        return PJ.STORE.list_projects(self.cfg)

    def thumb_path(self, pid: str) -> str:
        p = os.path.join(PJ.STORE.project_dir(self.cfg, pid), "vista.png")
        return p if os.path.isfile(p) else ""

    def _open_last(self) -> None:
        pid = self.qs.value("jewelry/last", "") or ""
        if self.doc is None and pid and os.path.isfile(PJ.STORE.path_of(self.cfg, pid)):
            self.open_project(pid)

    def open_doc(self, doc: dict, go: bool = True) -> None:
        self.save_now()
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

    def new_project(self, ring: dict | None = None, size: float = 54.0) -> None:
        metal = self.qs.value("jewelry/metal", "") or "gold750y"
        d = PJ.new(ring={"metal": metal, **(ring or PJ.START), "size": size})
        d["shop"] = self.doc["shop"] if self.doc else self.qs.value("jewelry/shop", "") or ""
        try:
            PJ.STORE.save(self.cfg, d)
        except OSError as e:
            self._warn("No se ha podido crear: " + claro(e))
            return
        self.open_doc(d)

    def open_project(self, pid: str) -> bool:
        try:
            d = PJ.STORE.load(self.cfg, pid)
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
        """Lo que hay abierto, para llevarlo a otro módulo."""
        self.save_now()
        return PJ.STORE.path_of(self.cfg, self.doc["id"]) if self.doc else None

    def dragEnterEvent(self, e) -> None:
        if any(u.toLocalFile().lower().endswith(PJ.EXT) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        p = next((u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith(PJ.EXT)), "")
        if p:
            self.open_path(p)

    def save_now(self) -> None:
        self.save_timer.stop()
        if self.doc is None or self.hist is None or self.hist.saved == self.hist.cur:
            return
        try:
            PJ.STORE.save(self.cfg, self.doc)
            self.hist.saved = self.hist.cur
            self.saved_lbl.setText("Guardada · " + time.strftime("%H:%M"))
        except OSError as e:
            self.saved_lbl.setText("Sin guardar: " + claro(e))
            return
        im = self.stage.picture(L.scene(Q.mesh(self.ring), self.ring), 400, 420)
        if not im.isNull():
            try:
                im.save(os.path.join(PJ.STORE.project_dir(self.cfg, self.doc["id"]), "vista.png"))
                PG.U.art.cache_clear()
            except OSError:
                pass

    def shutdown(self) -> None:
        self.calc_timer.stop()
        self.stage.spin(False)
        self.save_now()
        self.work.stop()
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
        self.save_now()
        try:
            self.open_doc(PJ.STORE.duplicate(self.cfg, self.doc))
        except OSError as e:
            self._warn("No se ha podido duplicar: " + claro(e))

    def save_version(self) -> None:
        if self.doc is None:
            return
        self.save_now()
        name = self._text("Nombre de la versión:", time.strftime("%d-%m-%Y %H:%M")) if self.ask else "Versión"
        if name:
            PJ.STORE.snapshot(self.cfg, self.doc, name)
            self.toast(f"Versión guardada: {name}")

    def versions(self) -> None:
        rows = PJ.STORE.versions(self.cfg, self.doc["id"])
        if not rows:
            self.toast("Esta joya aún no tiene versiones guardadas.")
            return
        k = self._pick("Volver a la versión:", [f"{i + 1}. {time.strftime('%d-%m-%Y %H:%M', time.localtime(r['when']))}  {r['label']}" for i, r in enumerate(rows)])
        if k >= 0:
            self.doc = PJ.STORE.restore_version(rows[k]["path"])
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
            self.open_project(PJ.STORE.restore_deleted(self.cfg, rows[k]["folder"]))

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
        auto = self.doc["name"] == R.title(self.ring)
        self.doc["ring"] = R.clean(ring)
        if auto:                                               # el nombre que puso PhootFlow sigue diciendo la verdad
            self.doc["name"] = R.title(self.ring)
        self.commit(label, key)

    def set_setting(self, k: str) -> None:
        kind = "prongs" if k.startswith("prongs") else k
        if k == "none":
            self.edit(lambda r: r.update(stone=None, setting={"type": "none"}), "Quitar la piedra")
            return

        def put(r):
            air = r["setting"].get("air")
            if kind != r["setting"]["type"]:
                r["setting"] = {"type": kind, **({} if air is None else {"air": air})}
            r["stone"] = r["stone"] or dict(PJ.START["stone"])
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
        s = self.system
        now = SZ.exact(self.ring["size"], s)
        step = {"mm": 1.0, "es": 1.0, "us": 0.5, "uk": 0.5, "d": 0.2}[s]
        n = round(now / step) + d
        mm = {"mm": lambda x: x, "es": lambda x: x + 40, "us": lambda x: (SZ._US0 + SZ._US * x) * 3.141592653589793, "uk": lambda x: (x - 2) * SZ._UK + SZ._UK0,
              "d": lambda x: x * 3.141592653589793}[s](n * step)
        self.edit(lambda r: r.update(size=mm), "Cambiar la talla", "size")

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
        mm = self.ask_size(self.ring["size"])
        if mm:
            self.edit(lambda r: r.update(size=mm), "Cambiar la talla")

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
            PJ.save_shop(self.cfg, s)
            self.use_shop(s)
            self.open_shop()

    def open_shop(self) -> None:
        self.frame.go("check")
        self.check.show_shop(True)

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
        key = json.dumps([self.ring, self.limits(), self.trouble], sort_keys=True)
        if self._found[0] != key:
            out = C.ring(self.ring, self.limits())
            st = self.result().get("state")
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
        return Q.spots(self.ring)

    # ------------------------------------------------------------------ el sólido
    def _key(self) -> str:
        r = self.ring
        try:
            cast = V.cast(r, self.shop)
        except ValueError:
            cast = None
        return json.dumps([r["size"], r["band"], r["setting"], r["stone"] and {k: v for k, v in r["stone"].items() if k != "gem"}, cast], sort_keys=True)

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

    def weight(self, which: str):
        """`metals.Weight` de esa versión, o None si aún no se sabe."""
        vol = self.result().get("vol", {}).get(which)
        return None if vol is None else ME.weight(vol, self.ring["metal"], SH.get(self.shop, "density", self.ring["metal"]))

    def _compute(self) -> None:
        if self.doc is None or self._key() in self.done:
            return
        if self.engine is None:
            if not FE.find():
                self.trouble = "Falta el motor de FORMS: ábrelo una vez para instalarlo"
                self.refresh()
                return
            self.engine = FE.Engine()
        key, doc, shop = self._key(), copy.deepcopy(self.doc), copy.deepcopy(self.shop)
        self._part = {"key": key, "vol": {}}

        def run(stop):
            job = MK.Job(self.engine, doc, shop, soft=stop, got=lambda k, s: self.work.tell(stop, self._step, key, k, s.volume))
            made, error, why, _sink = state = job.state()
            got = {"state": state, "vol": {k: s.volume for k, s in made.items()}, "cast": None}
            if "cast" in made:
                c, s = V.cast(job.ring, shop), made["cast"]
                head = Q.shade(s.pos, s.tri, Q.kinds(job.ring, c, s.pos, s.tri))
                got["cast"] = {**head, "band": Q.mesh(job.ring, c)["band"]}      # el aro es el mismo y sale más liso
            return got

        def end(got):
            self.done[key] = got
            while len(self.done) > KEEP:
                self.done.popitem(last=False)
            self.trouble = got["state"][1]
            if key == self._key():
                if self.version != "finished":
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

    # ------------------------------------------------------------------ dibujar
    def parts(self, which: str, ring: dict | None = None) -> tuple[dict, dict | None]:
        """(trozos, lo que se suma al fundir) de esa versión: del motor si ya está; si no, el dibujo rápido."""
        r = ring or self.ring
        if which == "finished":
            return Q.mesh(r), None
        cast = V.cast(r, self.shop)
        ready = self.result().get("cast") if ring is None else None
        return ready or Q.mesh(r, cast), cast

    def scene(self, which: str, ring: dict | None = None) -> dict:
        r = ring or self.ring
        parts, _cast = self.parts(which, ring)
        if which == "print":
            return L.scene(parts, r, stone=False, plain=T.VIOLET_LIGHT, grow=V.scale(r, self.shop))
        return L.scene(parts, r, stone=which == "finished")

    def picture(self, which: str, w: int, h: int) -> QPixmap | None:
        k = self.devicePixelRatioF()
        im = self.stage.picture(self.scene(which), round(w * k), round(h * k))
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
                tone = {k: T.TEXT_SOFT for k in Q.PARTS}
                part = {"band": "band", "wall": "bezel", "prong": "prongs", "seat": "prongs", "cover": "prongs", "gap": "rails", "solid": "band"}
                for i in reversed(C.ring(r, self.limits()) if ring else self.issues()):
                    if i.level != C.MISSING and i.code in part:
                        tone[part[i.code]] = T.DANGER if i.level == C.STOP else T.CROSS_WARN
                sc = L.scene(Q.mesh(r), r, tint=tone)
                self.stage.set_option("exposure", S.EXPOSURE - 0.75)
            else:
                sc = self.scene(self.version, ring)
                self.stage.set_option("exposure", S.EXPOSURE)
        except ValueError as e:                                # la versión ya no se puede: se vuelve a la terminada
            self.toast(str(e))
            self.version = "finished"
            sc = self.scene("finished", ring)
        self.stage.caption = PG.CAPTION[self.version] if self.page() != "check" else ""
        self.stage.show_ring(sc, refit)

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

    def _page_changed(self, key: str) -> None:
        if key != "panel" and self.doc is None:
            self.frame.go("panel")
            return
        if key != "check":
            self.stage.marks = []
            self.check.at = ""
            self.check.pages.setCurrentIndex(0)
        if key in ("design", "check"):
            {"design": self.design, "check": self.check}[key].take()
            self.sides()
            self.draw(refit=True)
        self.refresh()

    def refresh(self) -> None:
        d, on = self.doc, self.doc is not None
        for k in ("design", "check"):
            self.frame.set_enabled(k, on)
        if not self.name.hasFocus():
            self.name.setText(d["name"] if on else "")
        self.name.setEnabled(on)
        self.b_undo.setEnabled(bool(self.hist and self.hist.can_undo()))
        self.b_redo.setEnabled(bool(self.hist and self.hist.can_redo()))
        self.b_shop.setText(f"Taller: {self.shop['name']}" if self.has_shop() else "Taller: sin poner")
        page = self.page()
        if page == "panel":
            self.gallery.refresh()
        elif on:
            self.frame.set_done("check", not any(i.level != C.MISSING for i in self.live_issues()) and self.solid_ok())
            {"design": self.design, "check": self.check}[page].refresh()
        if on:
            self.props.set_next(*(("Revisar", lambda: self.frame.go("check")) if page == "design" else self.check.next() if page == "check" else ("", None)))

    # ------------------------------------------------------------------ a otros módulos
    def to_forms(self) -> None:
        """Una copia de la joya terminada como pieza de FORMS, con sus medidas con nombre."""
        from forms import store as FST
        st = self.result().get("state")
        if not st or not st[0]:
            self.toast("Espera un momento: aún se está calculando la pieza." if self.busy() else self.trouble or "La pieza no sale entera: mira los avisos.")
            return
        d = R.document(self.ring, self.doc["name"], st[3])
        try:
            FST.STORE.save(self.cfg, d)
        except OSError as e:
            self._warn("No se ha podido crear la copia: " + claro(e))
            return
        path = FST.STORE.path_of(self.cfg, d["id"])
        if self.host is None or not hasattr(self.host, "open_in"):
            self.toast("Copia guardada para FORMS.")
            return
        self.host.open_in("forms", path, "ws:jewelry", True)
