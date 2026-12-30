"""RENDER: la ventana (distribución aprobada «RENDER A · Estudio», D-213). Aquí, lo que hace; los paneles, en `render_panels`.

Una escena (`.pfscene`, `render3d.scene_doc`) abierta a la vez. Todo cambio pasa por `commit(nombre)`: deshacer, guardar
solo y volver a pintar. Los modelos se traen enlazados (archivos GLB u OBJ, prendas de FASHION, vehículos de SIGNAGE) y nada
se actualiza solo (D-199). Las imágenes y los vídeos salen por la cola (`render3d.queue`) sin parar la ventana, a
`<proyecto>/renders/`; cada uno recuerda su escena.
"""
from __future__ import annotations

import copy
import math
import os
import shutil
import time

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox, QWidget

import flow_history as FH
import qt_gc as GCQ
import settings_link as SL
from render3d import gobo as GO
from render3d import hdr as HDR
from render3d import lights as LT
from render3d import link as LNK
from render3d import materials as MT
from render3d import model_import as MI
from render3d import motion as MO
from render3d import photo_maps as PM
from render3d import exploded as EX
from render3d import finishes as FN
from render3d import plate as PL
from render3d import queue as Q
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d import shots as SH
from textos import claro, coma

tr = SL.tr
MODEL_EXT = tuple(MI.EXTS)
LINKED = {".pffashion": LNK.garments, ".pfsignage": LNK.vehicles, **dict.fromkeys((".pfpart", ".pfweld", ".pfasm", ".pfform"), LNK.pieces), ".pfsculpt": LNK.figures}
PHOTO_EXT = (".hdr", ".jpg", ".jpeg", ".png")
# escenas listas: luz, color o material del fondo, y objetivo
READY = (("sand", "Joyería sobre arena", "jewelry", {"color": "#D9C7A6", "roughness": 0.95}, 105),
         ("white", "Producto blanco", "product", {"color": "#FFFFFF", "roughness": 0.95}, 85),
         ("wood", "Mesa de madera", "window", "pf.wood", 85),
         ("black", "Fondo negro", "backlight", {"color": "#121316", "roughness": 0.5}, 85))
OUTPUT = {"kind": "image", "quality": "normal", "format": "png", "seconds": 6.0, "photos": 0, "label": True, "open": False}
PLACING = ("move", "rotate", "scale")


def linear(n: dict) -> np.ndarray:
    return np.asarray(n["matrix"], float)[:3, :3]


def parts(n: dict) -> tuple[list[float], float]:
    """(giros en grados X, Y, Z; escala) de un objeto respecto a como llegó."""
    d = linear(n) @ np.linalg.inv(np.asarray(n.get("base") or np.eye(3), float))
    s = max(abs(float(np.linalg.det(d))) ** (1 / 3), 1e-9)
    r = d / s
    y = math.asin(max(-1.0, min(1.0, -r[2, 0])))
    if abs(math.cos(y)) > 1e-6:
        x, z = math.atan2(r[2, 1], r[2, 2]), math.atan2(r[1, 0], r[0, 0])
    else:
        x, z = math.atan2(-r[1, 2], r[1, 1]), 0.0
    return [math.degrees(a) for a in (x, y, z)], s


def with_parts(n: dict, turn, scale: float) -> list:
    """La matriz con esos giros y esa escala; el sitio no cambia."""
    x, y, z = np.radians(turn)
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    r = np.array([[cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx], [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
                  [-sy, cy * sx, cy * cx]])
    m = np.asarray(n["matrix"], float).copy()
    m[:3, :3] = r * max(scale, 1e-6) @ np.asarray(n.get("base") or np.eye(3), float)
    return m.tolist()


class _Bg(QObject):
    """Algo lento en un hilo; `done` llega en el principal."""
    _end = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        GCQ.install()
        self._end.connect(lambda job: job.finish())
        self.sync = False                    # pruebas

    def run(self, work, done) -> None:
        job = GCQ.Job(work, done)
        if self.sync:
            job.run()
            job.finish()
        else:
            GCQ.spawn(self, "_end", job, "render-bg")


class RenderView(QWidget):
    changed = Signal()                       # el documento: los paneles se ponen al día
    selected = Signal()
    jobChanged = Signal(str)
    busy = Signal(str)                       # lo que se está haciendo, o ""
    docChanged = Signal()                    # otra escena abierta, o su nombre

    def __init__(self, cfg: str, shell=None, parent=None):
        super().__init__(parent)
        import render_panels as RP
        self.cfg, self.shell = cfg, shell
        self.setObjectName("renderView")
        self.setAcceptDrops(True)
        self.lib = MT.Library(cfg)
        self.bg = _Bg(self)
        self._last_grad: dict | None = None           # el último fondo degradado, por si se vuelve a poner
        self._queue: Q.Queue | None = None
        self.item: tuple[str, str] = ("", "")       # lo elegido: («node»|«light»|«env»|«shot», id)
        self.mat_id = ""                            # material de la escena que se está viendo
        self.brush = ""                             # material de la biblioteca con el que se pinta
        self.through = False
        self.job_id = ""                            # el último render, en curso o acabado
        self.compare_got: dict = {}                 # lo leído de un modelo que cambió: {modelo: read()}
        self.states: dict[str, str] = {}
        self._solo: list | None = None
        self._opened = False
        self._resume = False                        # al enseñarse por primera vez, abrir la última escena
        self._unsaved, self._why = False, ""        # el último guardado no se pudo, y por qué
        self._save = QTimer(self, interval=1500, singleShot=True, timeout=self.save_now)
        self._set_doc(SD.new_doc(tr("Escena sin título")), fresh=True)
        self.ui = RP.build(self)
        v = self.viewer = self.ui.viewer
        v.set_option("grid", False)
        v.transformed.connect(self._moved)
        v.selectionChanged.connect(self._picked)
        v.cameraChanged.connect(self._camera)
        v.hitWith.connect(self._hit)
        v.shineAt.connect(self._shine)
        v.regionDrawn.connect(self.set_region)
        v.lightPicked.connect(lambda i: self.select("light", i))
        v.lightMoved.connect(self._light_moved)
        v.escaped.connect(lambda: self.set_tool("select"))
        v.toolChanged.connect(self._tooled)
        v.glFailed.connect(lambda e: self._warn(tr("Este equipo no puede enseñar la escena en 3D: ") + e))
        self.jobChanged.connect(self._job)
        self.refresh(fit=True)
        import render_actions
        render_actions.attach(self)

    # ------------------------------------------------------------------ diálogos (sustituibles en las pruebas)
    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, "RENDER", text)

    def _info(self, text: str) -> None:
        QMessageBox.information(self, "RENDER", text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, "RENDER", text) == QMessageBox.Yes

    def _name(self, title: str, text: str) -> str:
        got, ok = QInputDialog.getText(self, "RENDER", title, text=text)
        return got.strip() if ok else ""

    def _pick(self, title: str, items: list[str]) -> int:
        got, ok = QInputDialog.getItem(self, "RENDER", title, items, 0, False)
        return items.index(got) if ok else -1

    def _open_paths(self, title: str, flt: str) -> list[str]:
        return QFileDialog.getOpenFileNames(self, title, "", flt)[0]

    def _save_path(self, title: str, name: str, flt: str) -> str:
        return QFileDialog.getSaveFileName(self, title, name, flt)[0]

    # ------------------------------------------------------------------ documento
    def _set_doc(self, doc: dict, fresh: bool = False) -> None:
        self.doc = doc
        self.blobs = SD.STORE.blobs(self.cfg, doc["id"])
        self.hist = FH.History(doc)
        self.fresh = fresh                          # aún sin nada: no se guarda en el disco
        self.item, self.mat_id, self.through, self._solo = ("", ""), "", False, None
        self.compare_got, self.states = {}, {}
        self._was = {}                              # cómo estaban el despiece y el corte: al bajarlos a cero y volver, siguen igual
        self.output = {**OUTPUT, **(doc.get("output") if isinstance(doc.get("output"), dict) else {})}
        self.sc, self.notes = SD.resolve(doc, self.blobs)

    def path(self) -> str:
        return SD.STORE.path_of(self.cfg, self.doc["id"])

    @property
    def empty(self) -> bool:
        return SC.bbox(self.sc) is None

    def refresh(self, fit: bool = False) -> None:
        self.sc, self.notes = SD.resolve(self.doc, self.blobs)
        s = self.shot()
        self.viewer.shot_like = s
        self.viewer.set_scene(self.seen(), refit=fit)
        if self.through and s:
            self.viewer.set_shot(s)
        elif self.viewer.shot:
            self.through = False
            self.viewer.set_shot(None)
        self.changed.emit()

    def seen(self) -> dict:
        """La escena como la enseña la cámara: separada, con su corte. Para colocar piezas, montada y entera."""
        return self.sc if self.viewer.tool in PLACING else EX.dress(self.sc, self.shot())

    def _tooled(self, tool: str) -> None:
        s = self.shot()
        if s and (s.get("apart") or s.get("cut")):
            self.viewer.set_scene(self.seen(), refit=False)
            if tool in PLACING:
                self.ui.say(tr("Mientras colocas, la escena se ve montada y entera."))
        self.changed.emit()

    def edit_apart(self, **kw) -> None:
        """El despiece de esta cámara: `amount` y `way`."""
        s = self.shot()
        if s:
            self._was["apart"] = {"way": "y", "amount": 0, **(s.get("apart") or self._was.get("apart") or {}), **kw}
            self.edit_shot(apart=self._was["apart"])

    def edit_cut(self, **kw) -> None:
        """El corte de esta cámara: `at`, `axis`, `flip`, `skip` y `color` (vacío: el de cada material)."""
        s = self.shot()
        if s:
            self._was["cut"] = {"axis": "z", "at": 0, "flip": False, **(s.get("cut") or self._was.get("cut") or {}), **kw}
            self.edit_shot(cut=self._was["cut"])

    def cut_whole(self, on: bool) -> None:
        """Lo elegido se queda entero aunque el corte pase por él."""
        s = self.shot()
        if s and s.get("cut") and self.item[0] == "node":
            ids = SC.children(self.doc, [self.item[1]]) | {self.item[1]}
            old = set(s["cut"]["skip"])
            self.edit_cut(skip=sorted(old | ids if on else old - ids))

    def commit(self, label: str, key: str | None = None, fit: bool = False) -> None:
        if self.hist.commit(self.doc, label, key):
            self.fresh = False
            self._save.start()
        self.refresh(fit)

    def _restore(self, doc: dict) -> None:
        """Lo pone tal cual: deshacer, volver por el historial y las recetas. La pila no se toca."""
        self.doc = SD.normalize(doc)
        self.output = {**OUTPUT, **(self.doc.get("output") or {})}
        kind, i = self.item
        if kind == "shot" and SH.get(self.doc, i) is None or kind == "light" and self.light() is None \
                or kind == "node" and SC.node(self.doc, i) is None:
            self.item = ("", "")
        self._save.start()
        self.refresh()
        self.selected.emit()

    def undo(self) -> None:
        d = self.hist.undo()
        if d is not None:
            self._restore(d)
        else:
            self.ui.say(tr("No hay nada que deshacer"), 1800)

    def redo(self) -> None:
        d = self.hist.redo()
        if d is not None:
            self._restore(d)
        else:
            self.ui.say(tr("No hay nada que rehacer"), 1800)

    def save_now(self, version: bool = False) -> bool:
        """False si no se ha podido: el aviso grande sale una vez y se sigue intentando."""
        self._save.stop()
        if self.fresh or not (self.hist.dirty() or version):
            return True
        try:
            SD.STORE.save(self.cfg, self.doc, version=version)
            self.hist.mark_saved()
        except (OSError, ValueError) as e:
            self._why = tr("No se ha podido guardar la escena: ") + claro(e)
            (self.ui.say if self._unsaved else self._warn)(self._why)
            self._unsaved = True
            self._save.start(20_000)
            return False
        self._unsaved = False
        self._save.setInterval(1500)
        return True

    def _leave(self) -> bool:
        """Antes de poner otra escena en su lugar: la de ahora, guardada. Si no se puede, se pregunta."""
        self._unsaved = True                        # el aviso es la pregunta
        if self.save_now():
            self._unsaved = False
            return True
        ok = self._ask(self._why + "\n\n" + tr("Si sigues, se pierde lo que has hecho desde la última vez que se guardó. ¿Seguir?"))
        if ok:
            self._save.stop()
            self._unsaved = False
        return ok

    def new_scene(self) -> None:
        if not self._leave():
            return
        self._set_doc(SD.new_doc(tr("Escena sin título")), fresh=True)
        self._shown()

    def open_id(self, pid: str) -> bool:
        if not self._leave():
            return False
        try:
            doc, note = SD.STORE.open(self.cfg, pid)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return False
        self._set_doc(doc)
        self._shown()
        if note:
            self._info(note)
        return True

    def _shown(self) -> None:
        self._opened = True
        s = self.doc["shots"]
        if s:
            self.item, self.through = ("shot", s[0]["id"]), True
        self.refresh(fit=not s)
        self.check_links()
        self.selected.emit()
        self.docChanged.emit()

    def scenes(self) -> list[dict]:
        return SD.STORE.list_projects(self.cfg)

    def open_scene(self) -> None:
        rows = [r for r in self.scenes() if r["id"] != self.doc["id"]]
        if not rows:
            self._info(tr("No hay más escenas guardadas."))
            return
        i = self._pick(tr("Escena que quieres abrir:"), [f"{k + 1}. {r['name']}" for k, r in enumerate(rows)])
        if i >= 0:
            self.open_id(rows[i]["id"])

    def rename(self) -> None:
        import shell_rename as SRN
        if SRN.here(self, self.doc["name"], self.set_name):
            return
        n = self._name(tr("Nombre de la escena:"), self.doc["name"])
        if n:
            self.set_name(n)

    def set_name(self, n: str) -> None:
        self.doc["name"] = n[:200]
        self.commit(tr("Cambiar el nombre"))
        self.docChanged.emit()

    def duplicate(self) -> None:
        if self.fresh:
            self.ui.say("La escena aún está vacía: no hay nada que duplicar")
            return
        if not self.save_now():
            return
        try:
            new = SD.STORE.duplicate(self.cfg, self.doc)["id"]
        except (OSError, ValueError) as e:
            self._warn(tr("No se ha podido hacer la copia: ") + claro(e))
            return
        self.open_id(new)

    def open_path(self, path: str) -> bool:
        """Lo que llega de fuera: una escena, un modelo, una foto 360° o un proyecto de FASHION o SIGNAGE."""
        ext = os.path.splitext(path)[1].lower()
        if ext == SD.EXT:
            home = os.path.dirname(os.path.abspath(path))
            if os.path.normcase(os.path.dirname(home)) == os.path.normcase(os.path.abspath(SD.STORE.projects_dir(self.cfg))):
                return self.open_id(os.path.basename(home))     # una de aquí: aunque esté dañada, se abre su última versión
            try:
                return self.open_id(SD.STORE.import_file(self.cfg, path)["id"])
            except (OSError, ValueError) as e:
                self._warn(claro(e))
                return False
        if ext in MODEL_EXT:
            row = LNK.mockup_at(self.cfg, path) if ext == ".glb" else None      # «Llevar a RENDER» de BRAND STUDIO: enlazada a su marca
            return self.bring([row]) if row else self.import_file(path)
        if ext == ".hdr":
            return self.set_photo(path)
        if ext in LINKED:
            rows = LINKED[ext](self.cfg)
            if LINKED[ext] is LNK.pieces:              # uno guardado en una carpeta: entra en FORMS, y de ahí aquí
                from forms import store as FST
                try:
                    path = FST.STORE.path_of(self.cfg, FST.STORE.bring(self.cfg, path)[0]["id"])
                except (OSError, ValueError) as e:
                    self._warn(claro(e))
                    return False
                rows = LINKED[ext](self.cfg)
            same = os.path.normcase(os.path.abspath(path))
            return self.bring([r for r in rows if os.path.normcase(os.path.abspath(r["path"])) == same])
        return False

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if not self._opened:
            self._opened = True
            rows = self.scenes() if self.fresh else []
            if rows:                                  # por donde se dejó
                self._resume = True
                QTimer.singleShot(0, lambda: self._resume and self.fresh and self.open_id(rows[0]["id"]))
        else:
            QTimer.singleShot(0, self.check_links)    # puede haber cambiado en su módulo

    def shutdown(self) -> None:
        self._unsaved = False                         # la última ocasión: si no se puede, se dice bien claro
        self.save_now()
        self._save.stop()
        if self._queue is not None:
            self._queue.shutdown()
        self.ui.release()

    # ------------------------------------------------------------------ traer modelos
    def import_dialog(self) -> None:
        for p in self._open_paths(tr("Importar un modelo 3D"), "Modelos 3D (*.glb *.obj)"):
            self.import_file(p)

    def import_file(self, path: str, units: str | None = None, up: str = "Y") -> bool:
        try:
            info = MI.probe(path)
        except ValueError as e:
            self._warn(f"{os.path.basename(path)}: {claro(e)}")
            return False
        if info["ask_units"] and units is None:
            opts = []
            for u in MI.UNITS:
                s = " × ".join(f"{coma(x):.4g}" for x in MI.size_mm(info, u))
                opts.append((u != info["suggest"], u, f"{u}  →  {s} mm" + (tr("  (lo más probable)") if u == info["suggest"] else "")))
            opts.sort(key=lambda o: o[0])
            i = self._pick(tr("Este archivo no dice en qué unidades está. ¿Cuánto mide?"), [o[2] for o in opts])
            if i < 0:
                return False
            units = opts[i][1]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            mid, skipped = MI.add_model(self.doc, self.blobs, path, units, up)
        except ValueError as e:
            self._warn(f"{os.path.basename(path)}: {claro(e)}")
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self._arrived([mid], skipped, tr("Importar ") + info["name"])
        return True

    def bring(self, rows: list[dict]) -> bool:
        """Trae prendas o vehículos enlazados, en un hilo: la caída de una prenda tarda la primera vez."""
        if not rows:
            self._info(tr("No hay nada que traer."))
            return False
        self._opened, self._resume = True, False      # lo que se envía desde otro módulo no espera a la última escena
        pid = self.doc["id"]
        what = tr("Preparando ") + ", ".join(f"«{r['name']}»" for r in rows) + "…"
        slow = tr(" La primera vez de cada talla tarda un poco; después sale al momento.") if any(r.get("kind") == "garment" for r in rows) else ""
        self.busy.emit(what + slow)
        ended = []

        def progress(f):                              # llega desde el hilo; lo atrasado no tapa el final
            if not ended:
                self.busy.emit(f"{what} {int(f * 100)} %.{slow}")

        def done(got, err):
            ended.append(1)
            self.busy.emit("")
            if err:
                self._warn(claro(err))
            elif self.doc["id"] == pid:               # si ya hay otra escena abierta, no se mete en ella
                mids, notes = [], []
                for g in got:
                    mid, n = LNK.add(self.doc, self.blobs, g)
                    mids.append(mid)
                    notes += n
                self._arrived(mids, notes, tr("Traer ") + ", ".join(r["name"] for r in rows))
        self.bg.run(lambda: [LNK.read(self.cfg, r, progress) for r in rows], done)
        return True

    def bring_item(self, kind: str, path: str, item: str) -> bool:
        """«Enviar a RENDER» desde su módulo: solo la prenda, la variante, la pieza o la figura que se tiene abierta."""
        rows = {"garment": LNK.garments, "vehicle": LNK.vehicles, "part": LNK.pieces, "figure": LNK.figures}[kind](self.cfg)
        same = os.path.normcase(os.path.abspath(path))
        return self.bring([r for r in rows if r["item"] == item and os.path.normcase(os.path.abspath(r["path"])) == same])

    def bring_garment(self) -> None:
        self._bring_from(LNK.garments(self.cfg), tr("Prenda que quieres traer:"), tr("Aún no hay prendas en FASHION."))

    def bring_vehicle(self) -> None:
        self._bring_from(LNK.vehicles(self.cfg), tr("Vehículo que quieres traer:"), tr("Aún no hay vehículos en SIGNAGE."))

    def bring_piece(self) -> None:
        self._bring_from(LNK.pieces(self.cfg), tr("Pieza que quieres traer:"), tr("Aún no hay piezas en FORMS."))

    def bring_figure(self) -> None:
        self._bring_from(LNK.figures(self.cfg), tr("Figura que quieres traer:"), tr("Aún no hay figuras en SCULPT."))

    def _bring_from(self, rows: list[dict], title: str, none: str) -> None:
        flat = []
        for r in rows:
            flat.append((r, f"{r['name']}  ·  {r.get('project_name', '')}"))
            flat += [({**r, "colorway": c["id"]}, f"{r['name']} ({c['name']})  ·  {r.get('project_name', '')}") for c in r.get("colorways") or []]
        if not flat:
            self._info(none)
            return
        i = self._pick(title, [f"{k + 1}. {t}" for k, (_r, t) in enumerate(flat)])
        if i >= 0:
            self.bring([flat[i][0]])

    def _bases(self) -> None:
        """Cómo llegó cada objeto: desde ahí se cuentan sus giros y su escala."""
        for n in self.doc["nodes"]:
            if "base" not in n:
                n["base"] = linear(n).tolist()

    def _arrived(self, mids: list[str], notes: list[str], label: str) -> None:
        loose = [s for s in self.doc["shots"] if SH.untouched(self.sc, s)]      # antes de que entre lo nuevo
        self._bases()
        self.sc, _n = SD.resolve(self.doc, self.blobs)
        roots = [self.doc["models"][m]["root"] for m in mids]
        others = {n["id"] for n in self.doc["nodes"]} - SC.children(self.doc, roots)
        box = SC.bbox(self.sc, others - {n["id"] for n in self.doc["nodes"] if n.get("role") == "backdrop"})
        first = box is None
        edge = None if first else float(box[1][0])
        for r in roots:                               # al lado de lo que ya hay, sin pisarlo
            own = SC.bbox(self.sc, SC.children(self.doc, [r]))
            if edge is not None and own is not None:
                n, gap = SC.node(self.doc, r), float(own[1][0] - own[0][0]) * 0.15
                n["matrix"][0][3] += edge + gap - float(own[0][0])
                edge += gap + float(own[1][0] - own[0][0])
            elif own is not None:
                edge = float(own[1][0])
        self.item = ("node", roots[-1])
        if first:
            if self.doc["name"] == tr("Escena sin título"):
                self.doc["name"] = self.doc["models"][mids[0]]["name"]
                self.docChanged.emit()
            self.sc, _n = SD.resolve(self.doc, self.blobs)
            self._ready(self.doc.get("ready") or "white")
        elif LT.backdrop(self.doc):                   # con más cosas, el fondo se queda corto y se le vería el borde
            self.sc, _n = SD.resolve(self.doc, self.blobs)
            if LT.backdrop_short(self.sc):
                LT.set_backdrop(self.doc, self.sc, self.blobs)
                self._bases()
        if loose:                                     # la cámara que nadie ha movido abarca también lo nuevo
            self.sc, _n = SD.resolve(self.doc, self.blobs)
            for s in loose:
                s["view"] = SH.new(self.sc, "", s["size"], s["focal"], hidden=s.get("hidden") or ())["view"]
        self.states.update({m: LNK.state(self.cfg, self.doc, m) for m in mids})
        self.commit(label, fit=not self.through)
        if self.through and loose:
            self.viewer.set_shot(self.shot())
        if self.ui.tab == "result":                   # se quedaría a la vista la imagen de antes, sin lo que acaba de llegar
            self.ui.show_tab("scene")
        self.viewer.select([roots[-1]])
        self.selected.emit()
        if notes:
            self._info("\n".join(notes[:12]))

    def check_links(self) -> None:
        got = {m: LNK.state(self.cfg, self.doc, m) for m in self.doc["models"]}
        if got != self.states:
            new = [m for m in got if got[m] == "modified" and self.states.get(m) != "modified" and LNK.source(self.doc, m).get("kind") == "mockup"]
            self.states = got
            self.changed.emit()
            if new:
                self.ui.say(tr("Ha cambiado en BRAND STUDIO:") + f" «{self.doc['models'][new[0]]['name']}». " + tr("Elígela en Escena para traer los cambios"), 9000)

    def model_of(self, nid: str) -> str:
        n = SC.node(self.doc, nid)
        return n.get("model") or "" if n else ""

    def read_model(self, mid: str, then) -> None:
        """Lo de ahora en su módulo, para enseñarlo o ponerlo; se lee una vez."""
        if mid in self.compare_got:
            then(self.compare_got[mid])
            return
        src, pid = LNK.source(self.doc, mid), self.doc["id"]
        if src.get("kind") not in LNK.KINDS:
            then(None)
            return
        self.busy.emit(tr("Leyendo los cambios…"))

        def done(got, err):
            self.busy.emit("")
            if err:
                self._warn(claro(err))
            elif self.doc["id"] == pid:
                self.compare_got[mid] = got
                then(got)
        self.bg.run(lambda: LNK.read(self.cfg, src), done)

    def preview_update(self, mid: str, on: bool) -> None:
        """«Ver antes / después»: cómo quedaría, sin cambiar nada."""
        if not on:
            self.refresh()
            return

        def show(got):
            d = copy.deepcopy(self.doc)
            try:
                LNK.update(d, self.blobs, mid, got)
            except (ValueError, OSError) as e:
                self._warn(claro(e))
                return
            self.viewer.set_scene(SD.resolve(d, self.blobs)[0], refit=False)
        self.read_model(mid, show)

    def update_model(self, mid: str) -> None:
        def go(got):
            try:
                notes = LNK.update(self.doc, self.blobs, mid, got)
            except (ValueError, OSError) as e:
                self._warn(claro(e))
                return
            self.compare_got.pop(mid, None)
            self._bases()
            self.states[mid] = LNK.state(self.cfg, self.doc, mid)
            self.commit(tr("Actualizar ") + self.doc["models"][mid]["name"])
            if notes:
                self._info("\n".join(notes[:12]))
        self.read_model(mid, go)

    def unlink_model(self, mid: str) -> None:
        LNK.unlink(self.doc, mid)
        self.states[mid] = "copied"
        self.commit(tr("Dejar de enlazar"))

    def open_source(self, mid: str) -> None:
        s = LNK.source(self.doc, mid)
        where = {"garment": "fashion", "vehicle": "ws:signage", "part": "forms", "figure": "sculpt", "mockup": "ws:brand"}.get(s.get("kind"))
        if where and self.shell is not None:
            self.shell.open_in(where, s["path"], "render", True)

    # ------------------------------------------------------------------ elegir y mover
    def select(self, kind: str, i: str = "") -> None:
        if (kind, i) == self.item:
            return
        self.item = (kind, i)
        self.viewer.light = i if kind == "light" else ""
        if kind != "node":
            if self.viewer.nodes:
                self.viewer.select([])
        elif self.viewer.nodes != [i]:
            self.viewer.select([i])
        if kind == "shot":
            self.look_through(True)
        self.viewer.update()
        self.selected.emit()

    def _picked(self, nodes: list, _faces: list) -> None:
        if nodes:
            n = SC.node(self.doc, nodes[-1])
            if n and n.get("role") != "backdrop":
                mats = [p["mat"] for p in self.doc["meshes"][n["mesh"]]["prims"]] if n["mesh"] else []
                self.mat_id = next((m for m in mats if m), self.mat_id)
            self.item = ("node", nodes[-1])
        elif self.item[0] == "node":
            self.item = ("", "")
        self.selected.emit()

    def top_of(self, nid: str) -> str:
        """El modelo entero al que pertenece una pieza."""
        n = SC.node(self.doc, nid)
        while n and n.get("parent"):
            n = SC.node(self.doc, n["parent"])
        return n["id"] if n else nid

    def set_tool(self, tool: str) -> None:
        """select | move | rotate | scale | measure | paint | dropper | focus | region | shine."""
        if tool == "shine":
            if self.empty:
                return
            if self.light() is None:                   # la principal, o una nueva
                if not self.doc["lights"]:
                    self.add_light("area")
                self.select("light", self.doc["lights"][0]["id"])
            self.ui.say(tr("Toca la pieza donde quieres el brillo de «{}», o arrastra sobre ella. Esc, para acabar.").format(self.light()["name"]), 6000)
        if tool == "region":
            if self.shot() is None:
                self.ui.say(tr("Añade antes una cámara."))
                return
            if not self.through:                       # la zona es del encuadre: hay que verlo
                self.look_through(True)
            if self.viewer.layout3d.cams[self.viewer.layout3d.main].ortho:
                self.viewer.set_view("persp")
            self.ui.say(tr("Arrastra un recuadro sobre el encuadre: solo se renderiza esa zona. Un clic la quita."))
        if tool in ("paint", "dropper", "focus", "region", "shine"):
            if tool == "paint" and not self.brush and not self.mat_id:
                self.ui.show_tab("materials")
                self.ui.say(tr("Elige antes un material y luego toca la pieza."))
                return
            self.viewer.set_tool("select")
            self.viewer.set_mode_click(tool)
        else:
            self.viewer.set_mode_click("")
            self.viewer.set_nav("")
            self.viewer.set_tool(tool)
        self.changed.emit()

    def tool(self) -> str:
        return self.viewer.mode or self.viewer.tool

    def _moved(self, got: dict) -> None:
        for i in got["ids"]:
            n = SC.node(self.doc, i)
            if n is not None:
                n["moved"] = True
        self.commit(got["label"], key="move" if got.get("again") else None)

    def place_node(self, nid: str, pos=None, turn=None, scale=None) -> None:
        """Los campos del panel: `pos` = centro en planta y altura de la base, en mm de la escena."""
        n = SC.node(self.doc, nid)
        if turn is not None or scale is not None:
            t, s = parts(n)
            n["matrix"] = with_parts(n, turn or t, scale or s)
            self.sc, _n = SD.resolve(self.doc, self.blobs)
        if pos is not None:
            up = SC.world_matrices(self.doc).get(n.get("parent"), np.eye(4))
            d = np.linalg.inv(up[:3, :3]) @ (np.asarray(pos, float) - self.position(nid))
            for k in range(3):
                n["matrix"][k][3] += float(d[k])
        n["moved"] = True
        self.commit(tr("Colocar"), key=f"place{nid}")

    def position(self, nid: str) -> np.ndarray:
        box = SC.bbox(self.sc, SC.children(self.sc, [nid]))
        if box is None:
            return SC.world_matrices(self.sc)[nid][:3, 3]
        return np.array([(box[0][0] + box[1][0]) / 2, box[0][1], (box[0][2] + box[1][2]) / 2])

    def to_floor(self) -> None:
        if self.item[0] == "node":
            p = self.position(self.item[1])
            self.place_node(self.item[1], pos=(p[0], 0.0, p[2]))

    def set_visible(self, nid: str, on: bool) -> None:
        SC.node(self.doc, nid)["visible"] = bool(on)
        self.commit(tr("Enseñar") if on else tr("Ocultar"))

    def isolate(self) -> None:
        v = self.viewer
        v.isolate(None if v.isolated or self.item[0] != "node" else [self.item[1]])
        v.touch()
        self.changed.emit()

    def rename_item(self) -> None:
        kind, i = self.item
        o = SC.node(self.doc, i) if kind == "node" else self.light() if kind == "light" else self.shot() if kind == "shot" else None
        n = self._name(tr("Nombre:"), o["name"]) if o else ""
        if n:
            o["name"] = n[:200]
            self.commit(tr("Cambiar el nombre"))

    def duplicate_item(self) -> None:
        kind, i = self.item
        if kind == "light":
            li = {**copy.deepcopy(self.light()), "id": SC.new_id()}
            li["name"] += tr(" copia")
            self.doc["lights"].append(li)
        elif kind == "shot":
            s = {**copy.deepcopy(self.shot()), "id": SC.new_id()}
            SH.add(self.doc, s)
            li = s
        else:
            return
        self.item = (kind, li["id"])
        self.commit(tr("Duplicar"))
        self.selected.emit()

    def delete_item(self) -> None:
        kind, i = self.item
        if kind == "node":
            SD.remove_nodes(self.doc, [i])
        elif kind == "light":
            self.doc["lights"] = [li for li in self.doc["lights"] if li["id"] != i]
        elif kind == "shot":
            self.doc["shots"] = [s for s in self.doc["shots"] if s["id"] != i]
            self.through = False
        else:
            return
        self.item = ("", "")
        self.viewer.select([])
        self.commit(tr("Quitar"))
        self.selected.emit()

    # ------------------------------------------------------------------ luz
    def light(self) -> dict | None:
        return next((li for li in self.doc["lights"] if li["id"] == self.item[1]), None) if self.item[0] == "light" else None

    def add_light(self, kind: str) -> None:
        i = LT.add(self.doc, self.sc, kind)
        self.item = ("light", i)
        self.viewer.light = i
        self.commit(tr("Añadir ") + tr(LT.TYPE_NAMES[kind]).lower())
        self.ui.show_tab("light")
        self.selected.emit()

    def edit_light(self, key: str, **kw) -> None:
        """`ev`, `kelvin`, `soft`, `dist`, o cualquier clave de `scene.light`."""
        li = self.light()
        if li is None:
            return
        c = LT.subject(self.sc)[0]
        for k, v in kw.items():
            if k == "kelvin":
                LT.set_kelvin(li, v)
            elif k == "soft":
                LT.set_softness(li, v, c)
            elif k == "dist":                          # más cerca o más lejos con la misma luz sobre el objeto
                lux, d = LT.lux_at(li, c), np.asarray(li["pos"], float) - c
                li["pos"] = (c + d / max(float(np.linalg.norm(d)), 1e-6) * max(float(v), 1.0)).tolist()
                LT.set_lux(li, c, lux)
            else:
                li[k] = v
        li.update(SC.light(**li))
        names = {"on": "encendida", "ev": "potencia", "kelvin": "color", "soft": "suavidad", "dist": "distancia", "outer": "cono",
                 "gobo": "sombra de", "gobo_strength": "fuerza de la sombra", "gobo_size": "tamaño de la sombra", "gobo_turn": "giro de la sombra",
                 "gobo_invert": "sombra al revés", "shadow": "sombra"}
        self.commit(tr("Luz: ") + tr(names.get(key, key)), key=f"light{li['id']}{key}")

    def light_piece(self, nid: str, what: str) -> None:
        """Le da o le deja de dar a una pieza: la luz entera, su brillo o la sombra que saca de ella."""
        li, n = self.light(), SC.node(self.doc, nid)
        if li is None or n is None:
            return
        off = nid not in (li.get("skip") or {}).get(what, [])
        LT.keep_off(li, nid, what, off)
        self.commit(f"{li['name']}: " + (tr("sin ") if off else tr("con ")) + tr({"light": "luz", "shine": "brillo", "shadow": "sombra"}[what]) + tr(" en ") + n["name"])

    def pick_gobo(self, key: str) -> None:
        """«Sombra de»: una de las preparadas, o una imagen propia."""
        li = self.light()
        if li is None:
            return
        if key == GO.IMAGE and li.get("gobo_tex") not in self.doc["textures"]:
            if not self.gobo_dialog():
                self.ui.light_values()
            return
        self.edit_light("gobo", gobo=key)

    def gobo_dialog(self) -> bool:
        """La imagen que hace de sombra. Si la luz elegida no la puede proyectar, se añade un foco que sí."""
        got = self._open_paths(tr("Imagen que hace de sombra"), "Imágenes (" + " ".join(f"*.{e}" for e in GO.EXTS) + ")")[:1]
        return bool(got) and self.set_gobo(got[0])

    def set_gobo(self, path: str) -> bool:
        li = self.light()
        new = li is None or li["type"] not in ("sun", "spot")
        i = LT.add(self.doc, self.sc, "spot") if new else li["id"]
        li = next(x for x in self.doc["lights"] if x["id"] == i)
        try:
            GO.set_image(self.doc, self.blobs, li, path)
        except (OSError, ValueError) as e:
            if new:
                self.doc["lights"].remove(li)
            self._warn(claro(e))
            return False
        self.item = ("light", i)
        self.viewer.light = i
        self.commit(tr("Sombra de tu imagen"))
        self.selected.emit()
        return True

    def aim_light(self) -> None:
        li = self.light()
        if li:
            LT.aim(li, LT.subject(self.sc)[0])
            self.commit(tr("Apuntar la luz"))

    def _shine(self, hit: dict, look, done: bool) -> None:
        """La luz elegida, a donde su brillo cae en lo tocado."""
        li = self.light()
        if li is None:
            return
        li["on"] = True
        ok = LT.shine(li, self.sc, hit, look)
        if not done:
            self.viewer.sc["lights"] = self.doc["lights"]
            self.ui.light_values()
            return
        self.commit(tr("Brillo donde tocas"))
        if not ok:
            self.ui.say(tr("Ahí el brillo tendría que venir de debajo del suelo: la luz se queda lo más baja que puede."), 5000)

    def _light_moved(self, _i: str, done: bool) -> None:
        if done:
            self.commit(tr("Mover la luz"))
        else:
            self.ui.light_values()

    def solo_light(self, on: bool) -> None:
        """Solo esta luz, para ver qué hace; no cambia la escena."""
        li = self.light()
        if on and li:
            sc = {**self.sc, "lights": [li], "env": {**self.sc["env"], "strength": 0.0}}
            self.viewer.set_scene(EX.dress(sc, self.shot()), refit=False)
        else:
            self.viewer.set_scene(self.seen(), refit=False)

    def recipe(self, rid: str) -> None:
        LT.apply(self.doc, self.sc, self.blobs, rid)
        self._bases()
        self.item = ("light", self.doc["lights"][0]["id"]) if self.doc["lights"] else ("", "")
        self.commit(tr("Luz: ") + next(r["name"] for r in LT.recipes() if r["id"] == rid))
        self.selected.emit()

    def _ready(self, key: str) -> None:
        _k, _name, rec, floor, focal = next(r for r in READY if r[0] == key)
        LT.apply(self.doc, self.sc, self.blobs, rec)
        if isinstance(floor, dict):
            nid = LT.set_backdrop(self.doc, self.sc, self.blobs, floor["color"])
            mid = MT.of(self.doc, nid)
            MT.edit(self.doc, mid, roughness=floor["roughness"])
        else:
            nid = LT.set_backdrop(self.doc, self.sc, self.blobs)
            MT.assign(self.doc, [nid], MT.put(self.doc, self.blobs, self.lib, floor))
        self._bases()
        self.doc["ready"] = key
        if not self.doc["shots"]:
            self.doc["shots"].append(SH.new(self.sc, tr("Cámara 1"), focal=focal))
            self.through = True
        SD.prune(self.doc, SD.used_materials(self.doc))

    def ready(self, key: str) -> None:
        """Una escena lista: luz, fondo y, si no hay, una cámara. Sin modelo todavía, se queda elegida."""
        name = next(r[1] for r in READY if r[0] == key)
        if self.empty:
            self.doc["ready"] = key
            self.changed.emit()
            return
        self._ready(key)
        self.item = ("", "")
        self.commit(tr("Escena lista: ") + tr(name))
        self.selected.emit()

    def add_backdrop(self) -> None:
        nid = LT.set_backdrop(self.doc, self.sc, self.blobs, None if LT.backdrop(self.doc) else "#E9E6E1")
        if self.doc["env"]["kind"] == "photo":        # lo pide a propósito: la foto ilumina y se refleja, pero no se ve detrás
            self.doc["env"]["show"] = False
        self._bases()
        self.item = ("node", nid)
        self.commit(tr("Fondo infinito"))
        self.viewer.select([nid])
        self.selected.emit()

    def photo_dialog(self) -> None:
        for p in self._open_paths(tr("Foto de 360°"), "Foto 360° (*.hdr *.jpg *.jpeg *.png)")[:1]:
            self.set_photo(p)

    def set_photo(self, path: str) -> bool:
        try:
            HDR.set_photo(self.doc, self.blobs, path)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return False
        self._photo_behind()
        self.item = ("env", "")
        self.commit(tr("Entorno: foto de 360°"))
        self.selected.emit()
        return True

    def _photo_behind(self) -> None:
        """La foto de 360° que «se ve detrás» no puede quedar tapada por el fondo infinito: se esconde mientras tanto."""
        b, e = LT.backdrop(self.doc), self.doc["env"]
        if b is None:
            return
        if e["kind"] == "photo" and e.get("show", True):
            if b.get("visible", True):
                b["visible"], b["by_photo"] = False, True
        elif b.pop("by_photo", False):
            b["visible"] = True

    def edit_env(self, **kw) -> None:
        if "rotation" in kw and self.doc["env"]["kind"] == "photo":
            HDR.rotate(self.doc, kw.pop("rotation"))
        if "kind" in kw:
            HDR.clear(self.doc, kw.pop("kind"))
        self.doc["env"] = SC.environment({**self.doc["env"], **kw})
        if kw.keys() & {"show"} or self.doc["env"]["kind"] != "photo":
            self._photo_behind()
        self.commit(tr("Entorno"), key="env" + "".join(kw))

    def edit_gradient(self, **kw) -> None:
        """Cambia el fondo degradado, o lo pone."""
        e = self.doc["env"]
        g = {**(e.get("grad") or self._last_grad or {"kind": "center", **dict(zip("ab", LT.GRADIENTS[0][3:]))}), **kw}
        if e["kind"] == "photo" and e.get("show", True):      # lo pide a propósito: la foto sigue iluminando, pero no se ve detrás
            e["show"] = False
        self.doc["env"], self._last_grad = SC.environment({**e, "grad": g}), g
        self._photo_behind()
        self.commit(tr("Fondo degradado"), key="grad" + "".join(kw))

    def set_gradient(self, kind: str) -> None:
        if kind:
            self.edit_gradient(kind=kind)
        elif self.doc["env"].get("grad"):
            self._last_grad = self.doc["env"].pop("grad")
            self.commit(tr("Quitar el degradado"))

    def toggle_gradient(self) -> None:
        self.set_gradient("" if self.doc["env"].get("grad") else (self._last_grad or {}).get("kind", "center"))
        self.item = ("env", "")
        self.selected.emit()

    def ready_gradient(self, key: str) -> None:
        _k, _n, kind, a, b = next(x for x in LT.GRADIENTS if x[0] == key)
        self.edit_gradient(kind=kind, a=a, b=b)

    def swap_gradient(self) -> None:
        g = self.doc["env"].get("grad")
        if g:
            self.edit_gradient(a=g["b"], b=g["a"])

    # ------------------------------------------------------------------ materiales
    def use_material(self, lib_id: str) -> None:
        """Elegido en la biblioteca: a la pieza elegida, y queda listo para pintar con él."""
        self.brush = lib_id
        if self.item[0] == "node":
            self.mat_id = MT.put(self.doc, self.blobs, self.lib, lib_id)
            before = SD.used_materials(self.doc)
            MT.assign(self.doc, [self.item[1]], self.mat_id)
            SD.prune(self.doc, before)
            self.commit(tr("Material: ") + self.doc["materials"][self.mat_id]["name"])
        else:
            self.set_tool("paint")
        self.changed.emit()

    def _hit(self, mode: str, hit) -> None:
        if hit is None:
            return
        name = SC.node(self.doc, hit["node"])["name"]
        if mode == "dropper":
            self.mat_id, self.brush = MT.of(self.doc, hit["node"], hit["prim"]) or "", ""
            if self.mat_id:
                self.set_tool("paint")
                self.ui.say(tr("Copiado «{}». Toca otra pieza para ponerlo.").format(self.doc["materials"][self.mat_id]["name"]))
        elif mode == "paint":
            if self.brush:
                self.mat_id = MT.put(self.doc, self.blobs, self.lib, self.brush)
            if self.mat_id in self.doc["materials"]:
                before = SD.used_materials(self.doc) - {self.mat_id}
                MT.assign(self.doc, [hit["node"]], self.mat_id, hit["prim"])
                SD.prune(self.doc, before)
                self.commit(f"{self.doc['materials'][self.mat_id]['name']} → {name}")
        elif mode == "focus" and self.shot():
            self.shot()["focus"] = [float(v) for v in hit["point"]]
            if self.shot()["fstop"] <= 0:
                self.shot()["fstop"] = 4.0
            self.set_tool("select")
            self.commit(tr("Enfocar en ") + name)

    def edit_material(self, **kw) -> None:
        if self.mat_id in self.doc["materials"]:
            MT.edit(self.doc, self.mat_id, **kw)
            self.commit(tr("Cambiar el material"), key="mat" + self.mat_id + "".join(kw))

    def photo_material(self) -> None:
        """«Con tus fotos…»: un material nuevo para la pieza elegida."""
        if self.item[0] != "node":
            self.ui.say(tr("Elige antes la pieza que va a llevar ese material"))
            return
        got = self._open_paths(tr("Una foto, o las imágenes de una textura"), "Imágenes (" + " ".join(f"*.{e}" for e in PM.EXTS) + ")")
        if got:
            self.set_photo_material(got)

    def set_photo_material(self, paths: list[str]) -> bool:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            mid, files = PM.add(self.doc, self.blobs, paths)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return False
        finally:
            QApplication.restoreOverrideCursor()
        before = SD.used_materials(self.doc)
        MT.assign(self.doc, [self.item[1]], mid)
        SD.prune(self.doc, before)
        self.mat_id, self.brush = mid, ""
        self.commit(tr("Material con tus fotos: ") + self.doc["materials"][mid]["name"])
        self.ui.say(tr("De una foto suelta: se repite sin juntas, con el relieve sacado de ella") if set(files) == {"base"} else
                    tr("Trae: ") + ", ".join(tr(PM.NAMES[k]).lower() for k in PM.NAMES if k in files), 6000)
        self.changed.emit()
        return True

    def split_material(self) -> None:
        """«Duplicar y cambiar»: la pieza elegida pasa a tener el suyo; las demás siguen con el de antes."""
        if self.mat_id not in self.doc["materials"] or self.item[0] != "node":
            return
        m = copy.deepcopy(self.doc["materials"][self.mat_id])
        m["name"] += tr(" copia")
        m["edited"] = True
        new = SC.new_id()
        self.doc["materials"][new] = m
        ids = SC.children(self.doc, [self.item[1]])
        for n in self.doc["nodes"]:
            if n["id"] in ids and n["mesh"]:
                for k, p in enumerate(self.doc["meshes"][n["mesh"]]["prims"]):
                    if p["mat"] == self.mat_id:
                        MT.assign(self.doc, [n["id"]], new, k)
        self.mat_id = new
        self.commit(tr("Duplicar el material"))

    def save_material(self) -> None:
        if self.mat_id not in self.doc["materials"]:
            return
        n = self._name(tr("Nombre del material:"), self.doc["materials"][self.mat_id]["name"])
        if n:
            self.lib.save(self.doc, self.blobs, self.mat_id, n)
            self.ui.fill_library(MT.MINE)

    # ------------------------------------------------------------------ acabados
    def save_finish(self, fid: str = "") -> None:
        """Guarda cómo está ahora: uno nuevo, o en el que se dice."""
        old = FN.get(self.doc, fid)
        n = old["name"] if old else self._name(tr("Nombre del acabado:"), tr("Acabado ") + str(len(self.doc.get("finishes") or ()) + 1))
        if not n or self.empty:
            return
        try:
            FN.save(self.doc, n, fid)
        except ValueError as e:
            self._warn(tr(str(e)))
            return
        self.commit(tr("Guardar el acabado"))

    def put_finish(self, fid: str) -> None:
        f = FN.get(self.doc, fid)
        if f and FN.current(self.doc) != fid:
            FN.put(self.doc, fid)
            if self.mat_id not in self.doc["materials"]:
                self.mat_id = ""
            self.commit(tr("Acabado: ") + f["name"])

    def rename_finish(self, fid: str) -> None:
        f = FN.get(self.doc, fid)
        n = self._name(tr("Nombre del acabado:"), f["name"]) if f else ""
        if n:
            f["name"] = n[:120]
            self.commit(tr("Cambiar el nombre"))

    def drop_finish(self, fid: str) -> None:
        if FN.get(self.doc, fid):
            FN.drop(self.doc, fid)
            self.commit(tr("Quitar el acabado"))

    # ------------------------------------------------------------------ cámara
    def shot(self) -> dict | None:
        """La cámara elegida, o la primera."""
        s = SH.get(self.doc, self.item[1]) if self.item[0] == "shot" else None
        if s is None and self.viewer_ready() and self.viewer.shot:
            s = SH.get(self.doc, self.viewer.shot["id"])
        return s or (self.doc["shots"][0] if self.doc["shots"] else None)

    def viewer_ready(self) -> bool:
        return getattr(self, "viewer", None) is not None

    def look_through(self, on: bool) -> None:
        s = self.shot()
        if on and not s:
            self.ui.say("Aún no hay ninguna cámara: trae antes un modelo")
        self.through = bool(on and s)
        self.viewer.set_shot(s if self.through else None)
        self.changed.emit()

    def add_camera(self) -> None:
        """Una cámara donde se está mirando."""
        old = self.shot()
        v = self.viewer.layout3d.cams[self.viewer.layout3d.main]
        s = SH.new(self.sc, tr("Cámara ") + str(len(self.doc["shots"]) + 1), size=old["size"] if old else None,
                   focal=old["focal"] if old else 85, view=None if v.ortho else v.state())
        SH.add(self.doc, s)
        self.item, self.through = ("shot", s["id"]), True
        self.commit(tr("Añadir cámara"))
        self.viewer.set_shot(s)
        self.ui.show_tab("camera")
        self.selected.emit()

    def from_view(self) -> None:
        """La cámara de siempre se viene a donde se está mirando ahora."""
        s = self.shot()
        cam = self.viewer.layout3d.cams[self.viewer.layout3d.main]
        if s is None:
            self.add_camera()
        elif self.through:
            self.ui.say("Ya estás mirando por la cámara: sal de ella y gira la escena para traerla a otro sitio")
        elif cam.ortho:
            self.ui.say("Esta vista es plana y la cámara necesita perspectiva: pulsa 3D arriba y vuelve a probar")
        else:
            half, s["view"] = cam.half, cam.state()
            s["view"]["dist"] = half / math.tan(math.radians(SH.fov(s["focal"], s["size"])) / 2)
            self.through = True
            self.commit(tr("Cámara desde esta vista"))

    def fit_camera(self) -> None:
        self.viewer.fit()
        if self.through and self.shot():
            self.shot()["view"] = self.viewer.shot_view()
            self.commit(tr("Encuadrar"))

    def _camera(self, pane: int) -> None:
        s = self.viewer.shot
        if pane != self.viewer.layout3d.main or s is None:
            return
        if s.get("locked"):                            # girar no la mueve: se sale a mirar
            self.through = False
            self.viewer.set_shot(None)
            self.changed.emit()
            return
        s["view"] = self.viewer.shot_view()
        self.hist.commit(self.doc, tr("Mover la cámara"), key="cam" + s["id"])
        self.fresh = False
        self._save.start()
        self.ui.camera_values()

    def set_region(self, region) -> None:
        """Renderizar solo esa zona del encuadre de la cámara ([x0, y0, x1, y1] de 0 a 1), o None = todo."""
        s, region = self.shot(), SH.region(region)
        if self.tool() == "region":
            self.set_tool("select")
        if s is not None and s.get("region") != region:
            self.edit_shot(region=region)

    def edit_shot(self, **kw) -> None:
        s = self.shot()
        if s is None:
            return
        if "focal" in kw:
            SH.set_focal(s, kw.pop("focal"))
        if "size" in kw:
            SH.set_size(s, *kw.pop("size"))
        s.update(kw)
        clean = SH.clean(s)
        s.clear()                                      # lo que se apaga no se queda escrito
        s.update(clean)
        if self.through:
            self.viewer.set_shot(s)
        self.commit(tr("Cámara"), key="shot" + s["id"] + "".join(kw))

    def plate_dialog(self) -> None:
        import engine
        for p in self._open_paths(tr("Tu foto, detrás del producto"), "Fotos (" + " ".join(f"*{e}" for e in sorted(engine.IMG_EXT | engine.RAW_EXT)) + ")")[:1]:
            self.set_plate(p)

    def set_plate(self, path: str) -> bool:
        """Tu foto detrás del producto en esta toma, con su sombra encima. Se mira por la cámara: es donde está."""
        s = self.shot()
        try:
            if s is None:
                s = SH.new(self.sc, tr("Cámara 1"))
                PL.set_photo(self.doc, self.blobs, s, path)
                SH.add(self.doc, s)
            else:
                PL.set_photo(self.doc, self.blobs, s, path)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return False
        s["transparent"] = False
        self.commit(tr("Tu foto detrás"))
        self.look_through(True)
        self.ui.sync()
        return True

    def edit_plate(self, **kw) -> None:
        s = self.shot()
        if s and s.get("plate"):
            self.edit_shot(plate={**s["plate"], **kw})

    def drop_plate(self) -> None:
        s = self.shot()
        if s and s.get("plate"):
            self.edit_shot(plate=None, ground_shadow=s.get("ground_shadow", 0) if s["transparent"] else 0)

    # ------------------------------------------------------------------ salida
    @property
    def queue(self) -> Q.Queue:
        if self._queue is None:
            self._queue = Q.Queue(self.cfg, on_update=lambda j: self.jobChanged.emit(j.id))
        return self._queue

    def renders_dir(self) -> str:
        return os.path.join(SD.STORE.project_dir(self.cfg, self.doc["id"]), "renders")

    def set_output(self, **kw) -> None:
        self.output.update(kw)
        self.doc["output"] = dict(self.output)
        self.commit(tr("Salida"), key="output")

    def why_not(self) -> str:
        """Por qué no se puede renderizar; vacío = se puede."""
        if self.empty:
            return tr("Trae antes un modelo.")
        if not self.doc["shots"]:
            return tr("Añade antes una cámara.")
        if self.output["kind"] == "path" and len(self.doc["shots"]) < 2:
            return tr("El vídeo recorre las cámaras de la escena: hacen falta dos o más.")
        return ""

    def render(self, all_shots: bool = False, all_finishes: bool = False) -> bool:
        """`all_finishes`: lo que diga la salida, una vez por acabado guardado."""
        why = self.why_not() or (tr("Guarda antes algún acabado, en Materiales.") if all_finishes and not self.doc.get("finishes") else "")
        if why:
            self.ui.say(why)
            return False
        import free_export_ui as FEU
        if not FEU.ask(self, "render"):    # versión gratuita (D-281): 2048 px, se dice una vez
            return False
        o, d, s = self.output, self.renders_dir(), self.shot()
        n = len(self.queue.history(self.doc["id"])) + 1
        name = f"{self.doc['name']} · " + tr("Render ") + str(n)
        kw = {"quality": o["quality"], "name": name, "label": bool(o["label"]) and LNK.has_mockup(self.doc)}
        if o["kind"] == "turntable":
            tasks = [MO.turntable_task(s, d, o["seconds"], abs(o["photos"]), web=o["photos"] < 0, title=self.doc["name"], opens=bool(o.get("open") and (s.get("apart") or s.get("cut"))), **kw)]
        elif o["kind"] == "path":
            tasks = [MO.path_task(self.doc["shots"], d, max(1.0, o["seconds"] / 2), **kw)]
        else:
            many = self.doc["shots"] if all_shots else [s]
            tasks = [Q.task(x, d, o["quality"], o["format"], (f"{name} · {x['name']}" if len(many) > 1 else name)
                            + (tr(" · zona") if x.get("region") else ""), label=kw["label"]) for x in many]
        if all_finishes:
            tasks = [{**copy.deepcopy(t), "name": f"{t['name']} · {Q.plain(f['name'])}", "finish": f["id"], **({"title": f"{t['title']} · {f['name']}"} if t.get("title") else {})}
                     for f in self.doc["finishes"] for t in tasks]
        import free_export as FE
        most = FE.policy("render").max_px    # el PSD y las fotos del giro no pasan por `FE.finish`: salen ya a su tamaño
        for t in tasks:
            if most and max(t["shot"]["size"]) > most and (t["format"] == "psd" or t["kind"] == "turntable"):
                k = most / max(t["shot"]["size"])
                t["shot"]["size"] = [max(1, round(x * k)) for x in t["shot"]["size"]]
        self.save_now()
        try:
            self.job_id = self.queue.add(self.doc, tasks).id
        except OSError as e:
            self._warn(tr("No se ha podido empezar: ") + claro(e))
            return False
        self.ui.show_tab("result")
        self.changed.emit()
        return True

    def job(self):
        return self.queue.jobs.get(self.job_id) if self._queue is not None and self.job_id else None

    def cancel_render(self) -> None:
        if self.job():
            self.queue.cancel(self.job_id)

    def pause_render(self) -> None:
        j = self.job()
        if j:
            self.queue.pause(j.id, not j.data.get("paused"))

    def resume_pending(self, jid: str) -> None:
        j = self.queue.resume(jid)
        if j:
            self.job_id = j.id
            self.changed.emit()

    def _job(self, jid: str) -> None:
        j = self.queue.jobs.get(jid)
        if j is not None and jid == self.job_id:
            self.ui.job_values(j)
            if j.is_final:
                if j.status == "failed":
                    self._warn((j.warnings[-1] if j.warnings else j.message) or tr("No se ha podido hacer."))
                self.changed.emit()

    def renders(self) -> list[dict]:
        """Lo hecho con esta escena, lo último primero: {path, name, when, quality, kind, doc, secs}."""
        out = []
        for d in self.queue.history(self.doc["id"]):
            for t in d["tasks"]:
                if t["done"] and os.path.exists(t["path"]):
                    out.append({"path": t["path"], "name": t["name"], "when": d.get("created", 0), "quality": t["quality"], "kind": t["kind"],
                                "doc": d["doc"], "size": t["shot"]["size"]})
        return out

    def shared_video(self) -> str:
        """El último vídeo hecho con la escena tal como está ahora; vacío si no hay o la escena ha cambiado."""
        def sig(d):
            return {k: v for k, v in d.items() if k not in ("name", "created", "modified", "output")}
        now = sig(self.doc)
        return next((r["path"] for r in self.renders() if r["path"].lower().endswith(".mp4") and sig(r["doc"]) == now), "")

    def video_to_share(self, done, kind: str = "turntable") -> str:
        """El vídeo de la escena para «Compartir…»: llama a `done(ruta, motivo)` una vez, con la ruta vacía si no ha podido ser.
        El último si la escena no ha cambiado; si no, lo hace en la cola («turntable» = giro, «path» = entre cámaras) y se ve en
        Resultado. Devuelve el id del trabajo, o vacío si ya ha contestado. Sale sin marca: se la pone `protection.video`."""
        p = self.shared_video()
        if p:
            done(p, "")
            return ""
        old = dict(self.output)
        try:
            self.output = {**old, "kind": kind if kind == "path" else "turntable", "photos": 0, "seconds": old["seconds"] or 6.0}
            why = self.why_not()
            if why or not self.render():
                done("", why or tr("No se ha podido hacer el vídeo."))
                return ""
        finally:
            self.output = old
        self.changed.emit()
        jid, told = self.job_id, []

        def look(i):
            j = self.queue.jobs.get(jid)
            if told or i != jid or j is None or not j.is_final:
                return
            told.append(1)                                # con el equipo cargado llegan juntos varios avisos del mismo trabajo
            self.jobChanged.disconnect(look)
            ok = j.status == "done" and j.data["files"]
            done(j.data["files"][-1] if ok else "", "" if ok else tr("Se ha cancelado.") if j.status == "cancelled"
                 else j.message or (j.warnings[-1] if j.warnings else tr("No se ha podido hacer el vídeo.")))
        self.jobChanged.connect(look)
        return jid

    def save_render(self, r: dict) -> str:
        """«Guardar imagen…»: una copia donde se diga, también en otro formato."""
        ext = os.path.splitext(r["path"])[1]
        if os.path.isdir(r["path"]):
            d = QFileDialog.getExistingDirectory(self, tr("Carpeta donde copiar las fotos"))
            if not d:
                return ""
            dst = Q.free_path(d, os.path.basename(r["path"]), "").rstrip(".")
            shutil.copytree(r["path"], dst)
            return dst
        flt = "MP4 (*.mp4)" if ext == ".mp4" else "Photoshop (*.psd)" if ext == ".psd" else "Página web (*.html)" if ext == ".html" else ";;".join(f"{v} (*.{k})" for k, v in sorted(Q.FORMATS.items(), key=lambda t: t[0] != ext[1:]))
        dst = self._save_path(tr("Guardar"), os.path.basename(r["path"]), flt)
        if not dst:
            return ""
        new = os.path.splitext(dst)[1].lower().lstrip(".")
        try:
            if ext == ".mp4" or "." + new == ext:
                shutil.copyfile(r["path"], dst)
            elif new in Q.FORMATS:
                from PySide6.QtGui import QImage
                img = QImage(r["path"])
                tmp = Q.free_path(os.path.dirname(dst), os.path.splitext(os.path.basename(dst))[0] + "~", new)
                Q.save_image(img if new != "jpg" else img.convertToFormat(QImage.Format_RGB888), tmp, new)
                os.replace(tmp, dst)
            else:
                self._warn(tr("Ese formato no se puede guardar."))
                return ""
        except OSError as e:
            self._warn(claro(e))
            return ""
        import export_visible as XV
        XV.note_exports([dst], self.path(), "render")
        return dst

    def send_render(self, r: dict, dest: str) -> None:
        if self.shell is None or not os.path.isfile(r["path"]):
            return
        if dest == "edits":                                    # el PSD, como documento nuevo de capas en su carpeta
            if self.shell.switch("edits"):
                import edits_psd_ui
                self.shell.edits.open_folder(os.path.dirname(r["path"]))
                edits_psd_ui.open_psd(self.shell.edits, r["path"])
            return
        if dest == "studio":
            self.shell.open_in("studio", r["path"], "render", True)
            return
        import shell_open as SO
        ok, why = SO.place_in(self.shell, dest, r["path"], "render")
        if not ok and why:
            self._info(why)

    def back_to(self, r: dict) -> None:
        """«Volver a esta escena»: como estaba al hacer ese render; se puede deshacer."""
        d = copy.deepcopy(r["doc"])
        d["name"] = self.doc["name"]
        self.doc = SD.normalize(d)
        self.output = {**OUTPUT, **(self.doc.get("output") or {})}
        self.item, self.through = ("", ""), bool(self.doc["shots"])
        self.commit(tr("Volver a la escena de «{}»").format(r["name"]))
        self.selected.emit()

    def open_file(self, path: str) -> None:
        if os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))       # con su programa, en Windows y en Mac

    # Exportar del carril
    def export_current(self) -> None:
        rs = self.renders()
        if not rs:
            self.render()
            return
        self.ui.show_tab("result")
        self.save_render(self.ui.chosen_render() or rs[0])

    # ------------------------------------------------------------------ soltar archivos
    def _dropped(self, md) -> list[str]:
        out = [u.toLocalFile() for u in md.urls() if u.isLocalFile()] if md.hasUrls() else []
        try:
            from library import link as LK
            for p in (LK.read_payload(md.data(LK.MIME)) if md.hasFormat(LK.MIME) else []) or []:
                out += [p["path"]] if isinstance(p, dict) and p.get("path") else []
        except Exception:  # noqa: BLE001
            pass
        ok = MODEL_EXT + (SD.EXT, ".hdr", *LINKED)
        return [p for p in dict.fromkeys(os.path.normpath(p) for p in out) if p.lower().endswith(ok)]

    def dragEnterEvent(self, e) -> None:
        if self._dropped(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        paths = self._dropped(e.mimeData())
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda: [self.open_path(p) for p in paths])

    def when(self, t: float) -> str:
        now = time.localtime()
        d = time.localtime(t)
        return time.strftime("%H:%M" if d[:3] == now[:3] else "%d/%m · %H:%M", d)
