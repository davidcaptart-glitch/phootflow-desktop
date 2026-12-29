"""SCULPT: la ventana (distribución aprobada «SCULPT A · Estudio de escultura»). Aquí, lo que hace; los paneles, en
`sculpt_panels`; el lienzo y los pinceles, en `sculpt_canvas`; el motor, en `sculpt/`.

    python -m sculpt_view [figura.pfsculpt | dibujo.pfvector | dibujo.svg]

Lo primero con un dibujo es dar profundidad a cada parte (`step`), partiendo de una propuesta (`sculpt.propose`). Lo que hace
mallas va en otro hilo, con avance y cancelar; un trazo va en el principal y solo manda a la tarjeta lo que cambia. Todo se
deshace: un trazo guarda sus puntos y un cambio de la parte, la receta de antes.
"""
from __future__ import annotations

import hashlib
import os
import sys
import threading
import time

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QColorDialog, QFileDialog, QInputDialog, QMessageBox, QWidget

import history.live as HL
import settings_link as SL
from forms_view import _Bg
from sculpt import bring as BR
from sculpt import brush as B
from sculpt import doc as D
from sculpt import export as X
from sculpt import mesh as M
from sculpt import place as PL
from sculpt import progress as PG
from sculpt import propose as PR
from sculpt import remesh as RM
from sculpt import shapes as SH
from sculpt import skin as SK
from sculpt import source as SR
from sculpt import store as ST
from sculpt import cut as CT
from sculpt import exact as EX
from sculpt import tube as TB
from sculpt import warp as WP
import sculpt_jewel as JW
from sculpt_ai_ui import IMAGE_EXT, Create
from sculpt_canvas import COLOR_TOOLS, LINES, WARPS, fixed
from textos import claro, coma

tr = SL.tr
DRAW_EXT = (".pfvector", ".svg")
MOST = 2_000_000              # triángulos que como mucho puede tener la figura
BIG = 150_000                 # triángulos desde los que se guarda con más calma: cada malla pesa
REMAKE = {"subdivide": "Subdividir", "reduce": "Reducir", "remesh": "Remallar"}
WIND = {"width": "Grosor de la línea", "root": "Arranque", "tip": "Punta", "flat": "Aplanado", "turns": "Vueltas", "lift": "Separación"}       # `tube.LIMITS`
KEYS = {**WIND, "thickness": "Grosor", "inflate": "Relieve", "depth": "Adelanto", "back": "Por detrás"}


def ready(model: D.Model) -> None:
    """Deja hechas las mallas y lo que necesitan los pinceles (en el hilo de trabajo)."""
    for p in list(model.doc["parts"]):
        model.mesh(p["id"])
        B.Sculptor(model, p["id"])


class SculptView(QWidget):
    changed = Signal()                       # las partes o lo que se ve
    busyChanged = Signal(bool)
    toolChanged = Signal(str)
    docChanged = Signal()

    _last_ext = ".glb"                           # el último formato al exportar

    def __init__(self, cfg: str, shell=None, parent=None):
        super().__init__(parent)
        import sculpt_panels as PN
        self.cfg, self.shell = cfg, shell
        self.setObjectName("sculptView")
        self.setAcceptDrops(True)
        self.bg = _Bg(self)
        self.busy, self.cancel = False, threading.Event()
        self._brief, self._next = False, []                  # ¿es algo corto lo que calcula?; Ctrl+Z y Ctrl+Y que esperan a que acabe
        self.model = D.Model(D.new_doc(tr("Figura sin título")))
        self.history = B.History(self.model)
        self.sel, self.step, self.kind = "", False, ""
        self.fresh = True                                    # nada que guardar todavía
        self.saved: dict | None = None                       # la figura como quedó guardada (para el historial por acciones)
        self._did: list[str] = []                            # lo hecho desde que se guardó
        self._since = 0.0
        self._want: dict | None = None                       # lo último pedido con los reguladores
        self._before = None                                  # cómo estaba al empezar a mover un regulador
        self._name_of = ""
        self._last_place: tuple | None = None                # el paso de la última vez que se usó el asa
        self._told = False                                   # ya se ha dicho que al girar deja de salir de su dibujo
        self._settle = QTimer(self, interval=450, singleShot=True, timeout=self._settled)
        self._seat = QTimer(self, interval=350, singleShot=True, timeout=self._reseat)
        self._save = QTimer(self, interval=3000, singleShot=True, timeout=self.save_now)
        self._look = QTimer(self, interval=3000, timeout=self.check_drawing)       # ¿ha cambiado el dibujo? Solo mira la fecha del archivo
        self._unsaved, self._why, self._quiet = False, "", False      # el último guardado no se pudo, por qué y si ya se está preguntando
        self._seen: list | None = None                       # los archivos como estaban la última vez que se leyeron
        self._reading = False
        self.news: dict = {}                                 # lo que ha cambiado en ellos y está sin contestar
        self.shortcuts: list = []
        self.joining: dict | None = None                    # unir o restar: {"with": la otra parte, "lines": el corte o None, "inside"}
        self.bend: dict | None = None                       # lo que se está doblando: {"ids", "at", "w", "pts", "step"}
        self.bend_all = False                               # doblar la figura entera, y no solo la parte tocada
        self._cutting = QTimer(self, interval=120, singleShot=True, timeout=self._join_seen)
        self._bending = QTimer(self, interval=70, singleShot=True, timeout=self._warp_go)
        self.wound: dict = {}                               # los reguladores con los que se quedó cada tipo de línea
        self._apart = False                                 # la próxima línea empieza otra parte
        self._sculpting = "inflate"                          # el último pincel de esculpir
        self._tones = QTimer(self, interval=600, singleShot=True, timeout=self._paint_seen)
        self._relief: tuple | None = None                   # (malla, ancho, versión, lo que sobresale): mover la fuerza no lo vuelve a medir
        self._edges = QTimer(self, interval=180, singleShot=True, timeout=self.edge_shade)
        self.ui = PN.Ui(self)
        self.viewer = self.ui.viewer
        self.create = Create(self)
        self.viewer.colorPicked.connect(self._color_picked)
        self.viewer.paintWanted.connect(self.prepare_paint)
        self.viewer.strokeDone.connect(self._stroked)
        self.viewer.said.connect(self.ui.say)
        self.viewer.touchedPart.connect(self._on_part)
        self.viewer.lineDrawn.connect(self.add_line)
        self.viewer.warpAt.connect(self.warp_start)
        self.viewer.warpTurned.connect(lambda v: self.warp_to(angle=v))
        self.viewer.selectionChanged.connect(self._picked)
        self.viewer.transformed.connect(self._placed)
        self.viewer.glFailed.connect(lambda e: self._warn(tr("Este equipo no puede enseñar la figura en 3D: ") + e))
        self.bg.step.connect(self.ui.progress)
        self.ui.set_tab("vector")
        self.show_model(True)
        try:
            from draw.input import DeviceStore
            self.viewer.devices = DeviceStore(cfg)
        except (ImportError, OSError):
            pass
        import sculpt_actions as SA
        SA.attach(self)

    # ------------------------------------------------------------------ diálogos (sustituibles en las pruebas)
    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, "SCULPT", text)

    def _info(self, text: str) -> None:
        QMessageBox.information(self, "SCULPT", text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, "SCULPT", text) == QMessageBox.Yes

    def _name(self, title: str, text: str) -> str:
        got, ok = QInputDialog.getText(self, "SCULPT", title, text=text)
        return got.strip() if ok else ""

    def _pick(self, title: str, items: list[str]) -> int:
        got, ok = QInputDialog.getItem(self, "SCULPT", title, items, 0, False)
        return items.index(got) if ok else -1

    def _number(self, title: str, now: int, lo: int, hi: int) -> int:
        got, ok = QInputDialog.getInt(self, "SCULPT", title, now, lo, hi)
        return got if ok else 0

    def _open_path(self, title: str, flt: str) -> str:
        return QFileDialog.getOpenFileName(self, title, "", flt)[0]

    def _save_path(self, title: str, name: str, flt: str) -> str:
        return QFileDialog.getSaveFileName(self, title, name, flt)[0]

    def _color(self, now: str) -> str:
        import sculpt_windows as SW
        if SW.fits(self):
            d = SW.Color(self, now)
            return d.color if d.exec() else ""
        return self._color_full(now)

    def _color_full(self, now: str) -> str:
        c = QColorDialog.getColor(QColor(now), self, tr("Color de la parte"))
        return c.name().upper() if c.isValid() else ""

    # ------------------------------------------------------------------ trabajar en otro hilo
    def work(self, fn, done=None, text: str = "Calculando…", quiet: bool = False, many: int = 0) -> bool:
        """`fn` en otro hilo, con avance y cancelar; mientras, no se esculpe. False si ya hay algo en marcha."""
        if self.busy:
            if not quiet:
                self.ui.say("Espera un momento: aún está calculando")
            return False
        self.viewer.finish(False)
        self.busy, self.viewer.free, self._brief = True, False, quiet
        self.cancel.clear()
        self.busyChanged.emit(True)
        self.ui.working(tr(text))
        many = many or max(1, len(self.model.doc["parts"]))
        seen: list[str] = []
        best = [0.0]

        def watch(v: float, name: str) -> None:
            if self.cancel.is_set():
                raise PG.Cancelled
            if name and name not in seen:
                seen.append(name)
            k = min(1.0, (max(len(seen) - 1, 0) + v) / max(many, len(seen)))
            k = best[0] = max(best[0], k)                    # nunca hacia atrás
            self.bg.progress(k, f"{tr(text)} {name}" if name else "")

        def go():
            with PG.watching(watch):
                return fn()

        def end(got, err):
            self.busy, self.viewer.free = False, True
            self.busyChanged.emit(False)
            self.ui.working("")
            if isinstance(err, PG.Cancelled):
                self.ui.say("Cancelado: todo queda como estaba")
            if done:
                done(got, err)
            elif err is not None and not isinstance(err, PG.Cancelled):
                self.ui.say(claro(err))
            if err is not None:
                self._next.clear()
            while self._next and not self.busy:
                self._step(*self._next.pop(0))
        self.bg.run(go, end)
        return True

    def run(self, name: str, fn, done=None, text: str = "Calculando…", refit: bool = False, many: int = 0) -> bool:
        """Un cambio de las partes: un paso que se deshace, con sus mallas hechas en otro hilo."""
        if self.bend is not None and name not in WP.KINDS.values():
            self.warp_end(False)
        self._flush()
        model, notes = self.model, []

        def go():
            def inside():
                got = fn()
                model.notes = []
                ready(model)
                notes.extend(model.notes)
                return got
            got = self.history.run(name, inside)
            self.viewer.live.ahead(model)                    # lo pesado de enseñarla, también aquí
            return got

        def end(got, err):
            self.show_model(refit)
            if err is None:
                self._touched(name)
                self.ui.say(" ".join(notes[:2]))
                if done:
                    done(got)
            elif not isinstance(err, PG.Cancelled):
                self.ui.say(claro(err))
        return self.work(go, end, text, many=many)

    def show_model(self, refit: bool = False) -> None:
        """Lo que hay ahora, en el lienzo y en los paneles."""
        parts = self.model.doc["parts"]
        if parts and not any(p["id"] == self.sel for p in parts):
            self.sel = parts[-1]["id"]
        self.viewer.show_model(self.model, refit)
        if self.joining is not None:
            self._cutting.start()
        self._mark()
        self.ui.sync()
        self.changed.emit()

    def _mark(self) -> None:
        self.viewer.set_tint(self.step or not self.kind)
        self.viewer.blockSignals(True)
        if self.sel not in {p["id"] for p in self.model.doc["parts"]}:      # se ha ido al deshacer
            self.sel = ""
        self.viewer.select([self.sel] if self.sel and D.get(self.model.doc, self.sel)["visible"] else [])
        self.viewer.blockSignals(False)

    def _touched(self, name: str = "", hint: str = "") -> None:
        """Hay algo que guardar: al parar un momento, y como mucho al minuto aunque no se pare."""
        self.fresh = False
        if name:
            self._did.append({"undo": "Deshacer", "redo": "Rehacer"}.get(hint, name))
        if not self._save.isActive():
            self._since = time.monotonic()
        if not self._save.isActive() or time.monotonic() - self._since < 60:
            big = sum(len(m["tri"]) for m in self.model._mesh.values()) > BIG
            self._save.start(20_000 if big else 3_000)

    # ------------------------------------------------------------------ un dibujo
    def bring_drawing(self) -> None:
        p = self._open_path(tr("Un dibujo de VECTOR o un SVG"), tr("Dibujos") + " (*.pfvector *.svg)")
        if p:
            self.import_drawing(p)

    @staticmethod
    def _read(path: str, scale: float = SR.PX_MM) -> dict:
        """Una parte por capa; si todo está en una sola capa, una por objeto."""
        d = SR.read(path, scale)
        if len(d["layers"]) == 1:
            one = SR.read(path, scale, by="object")
            d = one if len(one["layers"]) > 1 else d
        return d

    def import_drawing(self, path: str, height: float = 0.0) -> bool:
        """Una figura nueva desde el dibujo, con la profundidad propuesta. El dibujo no cambia."""
        if self.busy:
            self.ui.say("Espera un momento: aún está calculando")
            return False
        if not self._leave():
            return False
        name = os.path.splitext(os.path.basename(path))[0]

        def go():
            d = self._read(path)
            if height and d["layers"]:
                y = np.concatenate([r[:, 1] for L in d["layers"] for r in L["rings"]])
                d = SR.read(path, d["scale"] * height / max(float(np.ptp(y)), 1e-6), by=d["by"])
            m = D.Model(*D.from_drawing(d, name))
            PR.apply(m)
            ready(m)
            return m, PR.axis_of(m), d["skipped"]

        def end(got, err):
            if err is not None:
                if not isinstance(err, PG.Cancelled):
                    self._warn(tr("No se ha podido traer el dibujo: ") + claro(err))
                self.ui.place()
                return
            m, axis, skipped = got
            self._put(m, True)
            self.fresh = False
            self.viewer.symmetry = axis
            self.set_step(True)
            self.look_front()
            self._touched("Traer un dibujo")
            if skipped:
                self.ui.say("; ".join(skipped[:3]))
        return self.work(go, end, "Leyendo el dibujo…")

    def bring_shape(self, how: str) -> None:
        """Tornear un perfil o extruir un trazo: piden el dibujo."""
        p = self._open_path(tr({"lathe": "El perfil que quieres tornear", "ribbon": "El trazo que quieres extruir"}[how]), tr("Dibujos") + " (*.pfvector *.svg)")
        if p:
            self.add_shape(how, p)

    def add_shape(self, how: str, path: str) -> bool:
        """Partes nuevas en la figura abierta desde los perfiles o los trazos de un dibujo. El dibujo no cambia."""
        model, first = self.model, not self.model.doc["parts"]
        name = os.path.splitext(os.path.basename(path))[0]

        def go():
            d = SR.read(path, by={"lathe": "profile", "ribbon": "stroke"}[how])
            if not d["layers"]:
                raise ValueError(tr("Ese dibujo no tiene ninguna línea ni forma a la vista"))
            if len(d["layers"]) > 60:
                raise ValueError(tr("Ese dibujo tiene demasiados objetos: deja a la vista solo los que quieras"))
            if first:
                model.doc["name"] = name[:200] or model.doc["name"]
            return model.add_lathe(d) if how == "lathe" else model.add_ribbon(d)

        def end(ids):
            if self.step:
                self.step = False
            self.sel = ids[-1]
            if first:
                self.viewer.symmetry = PR.axis_of(model)
                self.look_front()
                self.docChanged.emit()
            self._mark()
            self.ui.sync()
            self.ui.say(tr("Torneado. Si gira por el lado que no es, cambia el eje a la derecha") if how == "lathe" else
                        tr("Hecho, con un grosor de partida: cámbialo a la derecha"))
        return self.run({"lathe": "Tornear un perfil", "ribbon": "Extruir un trazo"}[how], go, end,
                        {"lathe": "Torneando:", "ribbon": "Dando grosor:"}[how], refit=first)

    # ------------------------------------------------------------------ un modelo 3D
    def bring_model(self) -> None:
        p = self._open_path(tr("Un modelo 3D para esculpirlo"), tr("Modelos 3D") + " (*.stl *.obj *.glb *.3mf *.ply)")
        if p:
            self.add_model(p)

    def scan(self) -> None:
        import scan_ui
        scan_ui.open_scan(self.shell or self.window())

    def add_created(self, d: dict, name: str) -> bool:
        """La figura hecha con IA, como una parte más: un solo paso, que Ctrl+Z quita."""
        model, first = self.model, not self.model.doc["parts"]

        def go():
            if sum(len(L["mesh"]["tri"]) for L in d["layers"]) + self.tris() > MOST:
                raise ValueError(tr("Son demasiados triángulos para trabajar bien. Como mucho, en toda la figura:") + f" {MOST:,}".replace(",", "."))
            if first:
                model.doc["name"] = name
            return model.add_models(d)

        def end(ids):
            self.step, self.sel = False, ids[-1]
            if first:
                self.viewer.symmetry = PR.axis_of(model)
                self.look_front()
                self.docChanged.emit()
            self.set_brush("inflate")
            self.ui.sync()
            self.ui.well("Ya es tuya: se esculpe como cualquier otra. Ctrl+Z la quita")
        return self.run("Crear en 3D con IA", go, end, "Preparando:", refit=first)

    # ------------------------------------------------------------------ formas básicas y colocar partes
    def add_basic(self, kind: str) -> bool:
        """Una forma básica: la primera empieza la figura; las demás salen delante, con el asa puesta para llevarlas a su sitio."""
        model, first = self.model, not self.model.doc["parts"]
        names = {p["name"] for p in model.doc["parts"]}
        base, n = tr(SH.SHAPES[kind]), 1
        while (name := base + (f" {n}" if n > 1 else "")) in names:
            n += 1
        size = 60.0 if first else max(1.0, round(self.height_mm() * 0.35, 1))

        def go():
            if first:
                model.doc["detail"] = round(size / D.DETAIL, 3)
            return model.add_models({"layers": [{"name": name, "color": "#C8C8C8", "tex": None, "mesh": SH.shape(kind, size), "own": {"kind": "model", "shape": kind}}]})

        def end(ids):
            self.step, self.sel = False, ids[-1]
            if first:
                self.viewer.symmetry = PR.axis_of(model)
                self.look_front()
                self.docChanged.emit()
                self.set_brush("")
                self.ui.set_tab("vector")
                self.ui.sync()
                self.ui.say("Ya tienes con qué empezar: escúlpela, o añade más formas y colócalas", 5000)
            else:
                self.set_tool("move")
        return self.run("Añadir una forma: " + base.lower(), go, end, "Preparando:", refit=first)

    def add_line(self, q: dict) -> bool:
        """Una línea dibujada sobre la figura: un tubo, un mechón… Las del mismo tipo se van juntando en la parte elegida."""
        model, kind, p, axis = self.model, q["kind"], self.part, self.viewer.symmetry
        here = model.curves(p["id"]) if p is not None and not p["locked"] else []
        to = p["id"] if here and here[0]["type"] == kind and not self._apart else ""
        kw = {k: v for k, v in (here[0] if to else self.wound.get(kind, {})).items() if k in ("root", "tip", "flat", "lift")}
        names, base, n = {x["name"] for x in model.doc["parts"]}, tr(TB.KINDS[kind][0]), 1
        while (name := base + (f" {n}" if n > 1 else "")) in names:
            n += 1

        def go():
            if self.tris() > MOST:
                raise ValueError(tr("Son demasiados triángulos para trabajar bien. Como mucho, en toda la figura:") + f" {MOST:,}".replace(",", "."))
            c = TB.curve(kind, q["line"], q["up"], q["w"], q["width"], **kw)
            cs, x = [c], np.asarray(c["line"])[:, 0]
            if axis is not None and np.abs(x - axis).max() > 0.6 * q["width"]:           # por el centro no hay otro lado
                a = np.diag([-1.0, 1.0, 1.0, 1.0])
                a[0, 3] = 2 * axis
                cs.append(TB.moved(c, a))
            return model.add_curves(cs, name, to=to)

        def end(pid):
            self.sel, self._apart = pid, False
            self.show_model()
        return self.run(f"{base}: " + tr("otra línea" if to else "nueva parte"), go, end, "Haciendo la pieza:")

    # --- doblar y retorcer
    def warp_start(self, pid: str, at, axis: int | None = None) -> None:
        """Por dónde: la parte tocada con lo que lleva encima, o la figura entera."""
        model, kind = self.model, self.kind
        ids = [p["id"] for p in model.doc["parts"] if p["visible"]] if self.bend_all else [pid, *PL.riders(model.doc, pid)]
        ids = [i for i in ids if not D.get(model.doc, i)["locked"] and not fixed(model.doc, i)]
        self.warp_end()
        if not ids:
            self.ui.say("Esa parte está bloqueada: quítale el candado para doblarla")
            return
        self._flush()
        self.select(pid)
        pts = WP.points(model, ids)
        w = WP.start(pts, kind, at, axis)
        self.bend = {"ids": ids, "part": pid, "at": np.asarray(at, float), "w": w, "pts": pts[::max(1, len(pts) // 20_000)], "step": None}
        self.viewer.warp = self.bend
        self.ui.sync()

    def warp_end(self, last: bool = True) -> None:
        """Se acaba de doblar: lo hecho queda como está. `last`: con lo último pedido, si aún no había dado tiempo."""
        if self.bend is not None:
            go = self._bending.isActive()
            self._bending.stop()
            if go and last and not self.busy:
                self._warp_go()
            self.bend = self.viewer.warp = None
            self.viewer._turning = None
            self.viewer.update()

    def warp_to(self, **kw) -> None:
        """Otros grados, otra zona, otro lado…: se rehace desde como estaba, y todo es un solo paso."""
        if self.bend is None:
            return
        w = {**self.bend["w"], **kw}
        most = 270.0 if w["kind"] == "bend" else 1440.0
        w["angle"] = float(np.clip(w["angle"], -most, most))
        if w == self.bend["w"]:
            return
        if "axis" in kw:
            w = {**WP.start(self.bend["pts"], w["kind"], self.bend["at"], kw["axis"]), "angle": w["angle"]}
        self.bend["w"] = w
        self.viewer.update()
        self.ui.warp.sync()
        self._bending.start()

    def _warp_go(self) -> None:
        b = self.bend
        if b is None:
            return
        if self.busy:
            self._bending.start()
            return
        if b["step"] is not None and self.history.done and self.history.done[-1] is b["step"]:
            self.history.undo()
            self.history.undone.pop()
        b["step"], w, model = None, dict(b["w"]), self.model
        if abs(w["angle"]) < 0.05:
            self.show_model()
            return

        def end(baked):
            b["step"] = self.history.done[-1]
            if baked and not self._told:
                self._told = True
                self.ui.say("Al doblarla se queda con su propia malla: ya no cambia con el grosor ni el relieve. Lo esculpido y lo pintado van con ella", 7000)
        self.run(WP.KINDS[w["kind"]], lambda: WP.apply(model, b["ids"], w), end, {"bend": "Doblando:", "twist": "Retorciendo:"}[w["kind"]])

    def set_bend_all(self, on: bool) -> None:
        """Toda la figura, o solo la parte tocada: se empieza otra vez por el mismo sitio."""
        self.bend_all = on
        b = self.bend
        if b is not None:
            if b["step"] is not None and self.history.done and self.history.done[-1] is b["step"] and not self.busy:
                self.history.undo()
                self.history.undone.pop()
                self.show_model()
            angle, self.bend["w"]["angle"] = b["w"]["angle"], 0.0
            self._bending.stop()
            self.warp_start(b["part"], b["at"])
            self.warp_to(angle=angle)
        self.ui.sync()

    # --- una zona, y dos partes
    def split_zone(self, thick: float | None = None) -> None:
        """Lo tapado con la máscara, en otra parte: el trozo o, con `thick`, una pieza de ese grosor encima."""
        why = self._stuck()
        if why:
            self.ui.say(why)
            return
        model, pid = self.model, self.sel

        def end(new):
            self.set_brush("")
            self.select(new)
            self.ui.say("La zona ya es otra parte: muévela, píntala o expórtala aparte" if thick is None else "Ya es otra parte, encima de la de antes, que no ha cambiado", 5000)
        self.run("Separar la zona" if thick is None else "Sacar la zona con grosor", lambda: CT.apart(model, pid, thick), end, "Separando:")

    def peel_zone(self) -> None:
        m = self.model._mesh.get(self.sel)
        if m is None or not (m["mask"] > 0.5).any():
            self.ui.say("Pinta antes con la máscara la zona que quieres sacar")
            return
        tall = max(p["pos"][:, 1].max() for p in self.model._mesh.values()) - min(p["pos"][:, 1].min() for p in self.model._mesh.values())
        mm = self._decimal(tr("Grosor de la pieza (mm):"), max(0.4, round(0.02 * float(tall), 1)), 0.1, max(1.0, 0.25 * float(tall)))
        if mm:
            self.split_zone(mm)

    def _decimal(self, title: str, now: float, lo: float, hi: float) -> float:
        got, ok = QInputDialog.getDouble(self, "SCULPT", title, now, lo, hi, 1)
        return got if ok else 0.0

    def join_start(self) -> None:
        """Abre «Unir o restar», con la parte que más se mete en la elegida."""
        parts = [p["id"] for p in self.model.doc["parts"] if p["id"] != self.sel]
        if not parts or not self.sel:
            self.ui.say("Hacen falta dos partes: añade una forma o un modelo")
            return
        if self.kind:
            self.set_brush("")
        a = self.model.mesh(self.sel)["pos"]

        def shared(i):
            b = self.model.mesh(i)["pos"]
            return float(np.prod(np.clip(np.minimum(a.max(axis=0), b.max(axis=0)) - np.maximum(a.min(axis=0), b.min(axis=0)), 0, None)))
        self.join_with(max(reversed(parts), key=shared))

    def join_with(self, pid: str) -> None:
        self.joining = {"with": pid, "lines": None, "inside": False, "key": None, "bad": []}
        self._cutting.start()
        self.ui.sync()

    def join_end(self) -> None:
        if self.joining is not None:
            self.joining = self.viewer.seam = None
            self.viewer.update()
            self.ui.sync()

    def _join_seen(self) -> None:
        """Por dónde se cortan ahora, en otro hilo; se rehace solo cuando algo se mueve."""
        j = self.joining
        if j is None:
            return
        ids = {p["id"] for p in self.model.doc["parts"]}
        if self.sel not in ids or j["with"] not in ids or self.sel == j["with"]:
            self.join_end()
            return
        if self.busy:
            self._cutting.start()
            return
        a, b = self.model.mesh(self.sel), self.model.mesh(j["with"])
        key = tuple((x, id(m["pos"]), m.get("rev"), float(m["pos"].sum())) for x, m in ((self.sel, a), (j["with"], b)))
        if key == j["key"]:
            return
        j["key"] = key

        def end(got, err):
            if self.joining is not j or j["key"] != key:
                return
            (j["lines"], j["inside"]), j["bad"] = got if err is None else ((np.zeros((0, 2, 3)), False), [])
            self.viewer.seam = j["lines"]
            self.viewer.update()
            self.ui.sync()                                   # el panel se estira si el aviso ocupa más
        a, b = ({k: m[k].copy() for k in ("pos", "tri")} for m in (a, b))

        def look():
            bad = [i for i, m in ((self_id, a), (j["with"], b)) if EX.why(m)] if EX.available() else []
            return CT.touching(a, b), bad
        self_id = self.sel
        self.bg.run(look, end)

    def join(self, op: str) -> None:
        j, why = self.joining, self._stuck()
        if j is None or why:
            self.ui.say(why or "Elige antes con qué parte")
            return
        model, a, b, keep = self.model, self.sel, j["with"], self.ui.join.keep.isChecked()
        exact = EX.available() and self.ui.join.exact.isChecked()
        if D.get(model.doc, b)["locked"] and not keep:
            self.ui.say("La otra parte está bloqueada: quítale el candado o marca «Conservar también la otra parte»")
            return
        self.join_end()
        self.run(CT.OPS[op], lambda: CT.combine(model, a, b, op, keep, exact), None, {"add": "Uniendo:", "split": "Partiendo:", "cut": "Restando:", "common": "Buscando lo común:"}[op])

    def line_apart(self) -> None:
        """La próxima línea, en otra parte: para darle otro color u otro grosor."""
        self._apart = not self._apart
        self.ui.say("La próxima línea empieza otra parte" if self._apart else "La próxima línea sigue en la parte elegida")
        self.ui.sync()

    def set_tool(self, tool: str) -> None:
        """El asa común: mover, girar o escalar la parte elegida; «select» la suelta."""
        if tool != "select":
            why = "Aún no hay figura: trae un dibujo o empieza con una forma" if not self.model.doc["parts"] else self._stuck()
            if why:
                self.ui.say(why)
                self.ui.brush()
                return
            self._flush()
            self.step = False
        if self.kind:
            self.set_brush("")
        if tool != "select" and self.ui.tab in ("brush", "color"):
            self.pick_tab("vector")
        self._mark()
        self.viewer.set_tool(tool)
        self.ui.brush()
        self.ui.sync()
        self.toolChanged.emit("")

    def _stuck(self) -> str:
        """Por qué no se puede colocar la parte elegida; vacío si se puede."""
        p = self.part
        return ("Elige antes una parte" if p is None else "Esa parte está bloqueada: quítale el candado para moverla" if p["locked"] else
                "La joya de FORMS no se mueve: el relieve va encima de ella" if fixed(self.model.doc, p["id"]) else "")

    def _placed(self, r: dict) -> None:
        """Se ha soltado el asa, o se ha escrito la medida: un paso que se deshace."""
        d, pid, model = self.viewer._drag, self.sel, self.model
        name = {"move": "Mover la parte", "rotate": "Girar la parte", "scale": "Cambiar de tamaño la parte"}[r["tool"]]
        if self.busy or d is None or self._stuck():
            self.show_model()
            return
        a, last = d.delta(), self._last_place
        if r["again"] and last and self.history.done and self.history.done[-1] is last[0]:      # la medida escrita sustituye a lo que se arrastró
            self.history.undo()
            self.history.undone.pop()

        def end(baked):
            self._last_place = (self.history.done[-1],) if self.history.done else None
            self.viewer._drag = d                           # para poder escribir aún la medida exacta
            if baked and not self._told:
                self._told = True
                self.ui.say("Al girarla o cambiarla de tamaño se queda con su propia malla: ya no cambia con el grosor ni el relieve. Lo esculpido y lo pintado van con ella", 7000)
        self.run(name, lambda: PL.move(model, pid, a), end)

    def copy_part(self, other_side: bool = False) -> None:
        """Una copia al lado, con lo que lleva encima; o su reflejo al otro lado del eje."""
        why = self._stuck()
        if why:
            self.ui.say(why)
            return
        model, pid = self.model, self.sel
        pos = model.mesh(pid)["pos"]
        lo, hi, axis = pos.min(axis=0), pos.max(axis=0), PR.axis_of(model)
        if other_side and abs(lo[0] + hi[0] - 2 * axis) < 0.02 * (hi[0] - lo[0]):
            self.ui.say("Esa parte ya está en el centro: su reflejo caería encima de ella")
            return
        ids = [pid, *PL.riders(model.doc, pid)]

        def go():
            if self.tris() + sum(self.tris(i) for i in ids) > MOST:
                raise ValueError(tr("Son demasiados triángulos para trabajar bien. Como mucho, en toda la figura:") + f" {MOST:,}".replace(",", "."))
            return PL.twin(model, pid, axis if other_side else None, None if other_side else [float(hi[0] - lo[0]) * 1.1, 0, 0])

        def end(got):
            self.sel = got[0]
            self.set_tool(self.viewer.tool if self.viewer.tool in ("move", "rotate", "scale") else "move")
        self.run("Copiar al otro lado" if other_side else "Duplicar la parte", go, end, "Preparando:")

    def set_part_height(self, mm: float) -> None:
        """El alto de una parte con su propia malla (la que se ha hecho con IA)."""
        pid, model = self.sel, self.model
        now = float(np.ptp(model.mesh(pid)["pos"][:, 1]))
        if self.busy or abs(mm - now) < 0.05:
            return
        k, alone = mm / max(now, 1e-9), len(model.doc["parts"]) == 1
        self.run("Tamaño de la parte", lambda: model.grow(pid, k), refit=alone)

    def _ask_model(self, info: dict) -> tuple[str, str] | None:
        """(unidades, eje de arriba) de un archivo que no lo dice; None = no traerlo."""
        return self.ui.ask_model(info)

    def _ask_shut(self, opened: list[int]) -> int | None:
        """Con cuánto detalle se cierra lo que viene abierto; None = no traerlo."""
        return self.ui.ask_shut(opened, BR.choices(opened, sum(len(m["tri"]) for m in self.model._mesh.values())))

    def add_model(self, path: str, fresh: bool = False) -> bool:
        """Los objetos de un modelo, como partes de la figura abierta (o de una nueva). El archivo no cambia."""
        def read(info, err):
            self.ui.place()
            if err is not None:
                if not isinstance(err, PG.Cancelled):
                    self._warn(f"{os.path.basename(path)}: {claro(err)}")
                return
            how = self._ask_model(info) if info["ask"] else (None, info["up"])
            detail = BR.SHUT if not (how and info["open"]) else self._ask_shut(info["open"])
            if how and detail:
                if fresh and self.model.doc["parts"] and not self.new_doc():
                    return
                self._add_model(info, *how, detail)
        return self.work(lambda: BR.read(path), read, "Leyendo el modelo…")

    def _add_model(self, info: dict, units: str | None, up: str, detail: int = BR.SHUT) -> bool:
        model, first, notes = self.model, not self.model.doc["parts"], []

        def go():
            d = BR.objects(info, units, up, detail)
            notes.extend(n for n in d["notes"] if n)
            if sum(len(L["mesh"]["tri"]) for L in d["layers"]) + sum(len(m["tri"]) for m in model._mesh.values()) > MOST:
                raise ValueError(tr("Son demasiados triángulos para trabajar bien. Como mucho, en toda la figura:") + f" {MOST:,}".replace(",", "."))
            if first:
                model.doc["name"] = info["name"][:200] or model.doc["name"]
            return model.add_models(d)

        def end(ids):
            self.step, self.sel = False, ids[-1]
            if first:
                self.viewer.symmetry = PR.axis_of(model)
                self.look_front()
                self.docChanged.emit()
            self._mark()
            self.ui.sync()
            size = " × ".join(f"{coma(x):.4g}" for x in np.ptp(np.vstack([model.mesh(i)["pos"] for i in ids]), axis=0))
            self.ui.say(". ".join([f"{tr('Mide')} {size} mm", *notes[:3]]))
        return self.run("Traer un modelo 3D", go, end, "Preparando:", refit=first)

    def set_axis(self, axis: str) -> None:
        """Por dónde gira el perfil de la parte torneada."""
        p, model = self.part, self.model
        if p and p["own"] and p["own"]["kind"] == "lathe" and p["own"]["axis"] != axis:
            self.run("Eje del torneado", lambda: model.turn(p["id"], axis), text="Torneando:")

    def set_height(self, mm: float) -> None:
        """El alto de la figura recién traída: se vuelve a leer a ese tamaño."""
        src = self.model.doc.get("source")
        if self.busy or abs(mm - round(self.height_mm())) < 0.5:
            return
        if any(p["own"] or self.is_sculpted(p["id"]) for p in self.model.doc["parts"]) or not src or not os.path.exists(src["path"]):
            self.ui.say("El tamaño solo se cambia antes de esculpir, con el dibujo en su sitio")
            self.ui.tall.setValue(round(self.height_mm()))
            return
        k, model = mm / max(self.height_mm(), 1e-6), self.model

        def go():
            d = SR.read(src["path"], src["scale"] * k, by=src["by"], board=src["board"])
            by = {L["id"]: L for L in d["layers"]}
            for p in model.doc["parts"]:                       # los reguladores crecen con ella
                L = by.get((p.get("link") or {}).get("layer"))
                if L is None:
                    raise ValueError(tr("El dibujo ha cambiado: tráelo otra vez"))
                L = D._where(p, L, k)
                if p.get("moved"):
                    p["moved"] = [x * k for x in p["moved"]]
                p.update(rings=[np.asarray(r).tolist() for r in L["rings"]], box=L["box"], depth=p["depth"] * k,
                         mirror=None if p["mirror"] is None else p["mirror"] * k, detail=(p["detail"] or model.doc["detail"]) * k)
                p["recipe"] = {**p["recipe"], "thickness": p["recipe"]["thickness"] * k}
        self.run("Tamaño de la figura", go, lambda _g: self._scaled(k), refit=True)

    def _scaled(self, k: float) -> None:
        if self.viewer.symmetry is not None:
            self.viewer.symmetry *= k
        self.viewer.update()

    def check_drawing(self) -> None:
        """Si el dibujo de partida ha cambiado desde la última vez, lo lee en otro hilo y avisa. No cambia nada de la figura."""
        if self.busy or self._reading or self.viewer._stroke or not self.isVisible():
            return
        files, now = D.sources(self.model.doc), []
        for s in files:
            try:
                st = os.stat(s["path"])
                now.append((s["path"], s["scale"], s["by"], st.st_mtime_ns, st.st_size))
            except OSError:
                continue
        if now == self._seen:
            return
        self._reading, model = True, self.model

        def end(got, _err):                                  # a medio escribir, o ilegible: ya se verá cuando vuelva a cambiar
            self._reading = False
            if self.model is model:
                self._seen = now
                self._tell(got or [])
        self.bg.run(lambda: [SR.read(s["path"], s["scale"], by=s["by"], board=s["board"]) for s in files if os.path.exists(s["path"])], end)

    def _tell(self, drawings: list[dict]) -> None:
        """Lo que ha cambiado, si no se ha contestado ya que no."""
        self.news = {"color": [], "shape": [], "gone": [], "new": [], "mark": ""}
        marks = []
        for d in drawings:
            by = {L["id"]: L for L in d["layers"]}
            for k, ids in D.changes(self.model.doc, d).items():
                self.news[k] += [by[i]["name"] if k == "new" else D.get(self.model.doc, i)["name"] for i in ids]
                marks += [k + i + (by[i]["sig"] if k == "new" else by[D.get(self.model.doc, i)["link"]["layer"]]["sig"] if k != "gone" else "") for i in ids]
        self.news["mark"] = hashlib.sha256("|".join(sorted(marks)).encode()).hexdigest()[:16] if marks else ""
        if self.news["mark"] == self.model.doc.get("told", ""):
            self.news = {}
        self.ui.tell()

    def not_now(self) -> None:
        """Esos cambios del dibujo, no: no se vuelve a avisar de ellos."""
        if self.news:
            self.model.doc["told"] = self.news["mark"]
            self.news = {}
            self._touched()
        self.ui.tell()

    def refresh_drawing(self, add: bool = False) -> None:
        """Pone al día las partes con el dibujo de ahora; lo esculpido no se toca. `add`: también trae las capas nuevas."""
        model = self.model
        src = [s for s in D.sources(model.doc) if os.path.exists(s["path"])]
        if not src:
            if D.sources(model.doc):
                self.ui.say("El dibujo ya no está donde estaba")
            else:
                self.ui.say("Esta figura no viene de un dibujo")
            return
        out: list[str] = []
        left: list[dict] = []

        def go():
            for s in src:
                d = SR.read(s["path"], s["scale"], by=s["by"], board=s["board"])
                left.append(d)
                fresh = D.changes(model.doc, d)["new"] if add else []
                out.extend(t for t in model.refresh(d) if not (fresh and "se puede añadir" in t))
                for L in d["layers"]:
                    if L["id"] in fresh:
                        model.add_layer(L)
                        out.append(tr("Añadida: ") + f"«{L['name']}».")

        def end(_got):
            self._tell(left)
            self.not_now()                                   # lo que no se ha tocado, ya se ha dicho
            self.ui.say(" ".join(out[:3]) or "El dibujo no ha cambiado")
        self.run("Poner al día con el dibujo", go, end)

    # ------------------------------------------------------------------ profundidad
    def set_step(self, on: bool) -> None:
        """El paso de dar profundidad: los reguladores delante y la parte elegida, señalada."""
        self.step = bool(on) and bool(self.model.doc["parts"])
        if self.step:
            self.set_brush("")
            self.ui.folds[0].set_open(True, remember=False)
            self.ui.tall.blockSignals(True)
            self.ui.tall.setValue(round(self.height_mm()))
            self.ui.tall.blockSignals(False)
        elif not self.kind and self.model.doc["parts"]:
            self.set_brush("inflate")
        self._mark()
        self.ui.sync()

    def look_front(self) -> None:
        """La figura mirando a quien mira, un poco girada para que se vea el volumen."""
        lay = self.viewer.layout3d
        self.viewer.set_view("persp", lay.main)
        lay.cams[lay.main].yaw, lay.cams[lay.main].pitch = 20.0, 8.0
        self.viewer.set_active(lay.main)
        self.viewer.fit(lay.main)
        self.ui._views()

    def size(self) -> float:
        lo, hi = self.viewer.bbox()
        return float(max(hi - lo))

    def height_mm(self) -> float:
        y = [q[1] for p in self.model.doc["parts"] for r in p["rings"] for q in r]
        return max(y) - min(y) if y else 0.0

    def next_part(self, k: int) -> None:
        ids = [p["id"] for p in reversed(self.model.doc["parts"])]
        if ids:
            self.select(ids[(ids.index(self.sel) + k) % len(ids)] if self.sel in ids else ids[0])

    def nudge(self, key: str, value: float) -> None:
        """Mover un regulador: la parte se rehace al momento y todo el arrastre es un solo paso."""
        p = self.part
        if p is None or p["locked"]:
            return
        if self._before is not None and self._want is None and self._name_of != p["id"]:
            self._settled()
        if self._before is None:
            if self.busy:
                return
            self._before, self._name_of = self.history.begin(), p["id"]
            self._what = KEYS[key]
        self._want = {**(self._want or {}), key: value}
        self._settle.start()
        self._spin()

    def _spin(self) -> None:
        if self.busy or not self._want:
            return
        kw, self._want, pid, model = self._want, None, self._name_of, self.model

        def end(_got, err):
            if err is not None:
                self._want = None
                if self._before is not None:
                    self.history._put(self._before)
                    self._before = None
            self.show_model()
            if self._want:
                self._spin()
        wind = {k: kw.pop(k) for k in list(kw) if k in WIND}
        if wind:
            self.wound[model.curves(pid)[0]["type"]] = {**self.wound.get(model.curves(pid)[0]["type"], {}), **wind}

        def go():
            if wind:
                model.recurve(pid, **wind)
            if kw:
                model.change(pid, **kw)
            ready(model)
        self.work(go, end, "Rehaciendo…", quiet=True)

    def _settled(self) -> None:
        """Se ha soltado el regulador: lo hecho queda como un paso."""
        if self.busy or self._want:
            self._settle.start()
            return
        before, self._before = self._before, None
        if before is not None:
            self._settle.stop()
            self.history.commit(self._what, before)
            self._touched(self._what)

    def _flush(self) -> None:
        if self._before is not None and not self.busy and not self._want:
            self._settled()

    def propose_part(self) -> None:
        """Los reguladores de la parte elegida, como se propusieron."""
        pid, model = self.sel, self.model
        self.run("Volver a lo propuesto", lambda: model.change(pid, **PR.propose(model)[pid]["set"]))

    # ------------------------------------------------------------------ partes
    @property
    def part(self) -> dict | None:
        return next((p for p in self.model.doc["parts"] if p["id"] == self.sel), None)

    def place_of(self, pid: str) -> int:
        """Su sitio en la lista: 0 = la de delante."""
        ids = [p["id"] for p in reversed(self.model.doc["parts"])]
        return ids.index(pid)

    def select(self, pid: str) -> None:
        if pid and pid != self.sel:
            self.warp_end()
            self._flush()
            self.sel = pid
            if self.joining is not None:
                self.joining = self.viewer.seam = None
            self._mark()
            self.ui.sync()

    def _on_part(self, pid: str) -> None:
        if pid != self.sel:                                  # sin rehacer la lista a mitad de un trazo
            self.sel = pid
            QTimer.singleShot(0, self.ui.sync)

    def _picked(self, nodes, _faces) -> None:
        if nodes:
            self.select(nodes[-1])
        else:
            self._mark()

    def change(self, name: str, **kw) -> bool:
        pid, model = self.sel, self.model
        return bool(pid) and self.run(name, lambda: model.change(pid, **kw))

    def flip(self, pid: str, key: str) -> None:
        """Ver u ocultar, bloquear o soltar."""
        model, p = self.model, D.get(self.model.doc, pid)
        name = {"visible": ("Ocultar la parte", "Enseñar la parte"), "locked": ("Bloquear la parte", "Quitar el candado")}[key][p[key] != (key == "visible")]
        self.run(name, lambda: model.change(pid, **{key: not p[key]}))

    def alone(self, pid: str) -> None:
        on = not self.viewer.isolated
        self.viewer.isolate([pid] if on else None)
        self.viewer.update()
        self.ui.say(tr("Solo se ve") + f" «{D.get(self.model.doc, pid)['name']}». " + tr("Repítelo para verlo todo") if on else tr("Se ve la figura entera"))

    def order(self, pid: str, place: int) -> None:
        """Cambia el orden: `place` contado desde la de delante."""
        n, model = len(self.model.doc["parts"]), self.model
        if 0 <= place < n and place != self.place_of(pid):
            self.run("Ordenar las partes", lambda: model.move(pid, n - 1 - place))

    def rename_part(self, pid: str) -> None:
        """En su sitio, encima de su fila de Partes; si la lista no está a la vista, se abre."""
        model, was = self.model, D.get(self.model.doc, pid)["name"]

        def put(n: str) -> None:
            if self.model is model and any(p["id"] == pid for p in model.doc["parts"]):
                self.run("Cambiar el nombre de la parte", lambda: model.change(pid, name=n))
        if not self.ui.name_part(pid, was, put) and (n := self._name(tr("Nombre de la parte:"), was)):
            put(n)

    def remove(self, pid: str) -> None:
        model = self.model
        self.run("Borrar la parte", lambda: model.remove(pid))

    def set_seat(self, seat: str, on: str | None) -> None:
        p = self.part
        if p is None:
            return
        behind = [q["id"] for q in self.model.doc["parts"][:self.model.doc["parts"].index(p)]]
        if seat != "plane" and on not in behind:
            on = p["on"] if p["on"] in behind else behind[-1] if behind else None
        self.change("Dónde se apoya", seat=seat if on or seat == "plane" else "plane", on=on)

    def set_twin(self, on: bool) -> None:
        self.change("Igual al otro lado", mirror=PR.axis_of(self.model) if on else None)

    def pick_color(self) -> None:
        c = self._color(self.part["color"]) if self.part else ""
        if c:
            self.change("Color de la parte", color=c)

    def is_sculpted(self, pid: str) -> bool:
        own = D.get(self.model.doc, pid)["own"]
        return bool(own and (own["kind"] == "mesh" or (own["kind"] == "lathe" or own.get("curves")) and own.get("worked"))) or D.Model.sculpted(self.model._mesh.get(pid))

    def unsculpt(self, pid: str) -> None:
        model = self.model
        self.run("Quitar lo esculpido", lambda: (PG.tick(0.0, D.get(model.doc, pid)["name"]), model.from_rings(pid)), text="Quitando lo esculpido:", many=1)

    def set_detail(self, triangles: int) -> None:
        """Más o menos triángulos en toda la figura; lo esculpido se lleva a la malla nueva."""
        model, parts = self.model, [p for p in self.model.doc["parts"] if not p["own"]]
        if not parts:
            self.ui.say("Estas partes tienen su propia malla: usa Subdividir, Reducir o Remallar")
            return
        triangles = max(1000, triangles - sum(len(model.mesh(p["id"])["tri"]) for p in self.model.doc["parts"] if p["own"]))
        # lo pequeño ya va más fino de lo pedido: se calcula por superficie, con la parte grande de medida
        area = {p["id"]: PR.area(p) * (1 if p["mirror"] is None else 2) for p in parts}
        big = max(parts, key=lambda p: area[p["id"]])
        dens = len(model.mesh(big["id"])["tri"]) * (big["detail"] or model.doc["detail"]) ** 2 / max(area[big["id"]], 1e-9)
        lo, hi = 1e-3, self.size()
        for _ in range(40):
            h = (lo * hi) ** 0.5
            n = sum(max(300.0, dens * a / h ** 2) for a in area.values())
            lo, hi = (h, hi) if n > triangles else (lo, h)

        def go():
            for p in parts:
                p["detail"] = round(h, 4)
        self.run("Detalle de la malla", go, text="Haciendo la malla:")

    def tris(self, pid: str = "") -> int:
        """Los triángulos de una parte, o de la figura entera."""
        return sum(len(m["tri"]) for k, m in self.model._mesh.items() if not pid or k == pid)

    def remake(self, how: str, target: int = 0) -> bool:
        """Subdividir, reducir o remallar la parte elegida. Lo esculpido, la máscara y el color siguen en su sitio."""
        p, model, pid, lost = self.part, self.model, self.sel, [0.0]
        if p is None or p["locked"]:
            self.ui.say("Elige antes una parte" if p is None else "Esa parte tiene el candado puesto")
            return False
        was = self.tris(pid)
        want = was * 4 if how == "subdivide" else max(RM.MIN_TRIS, int(target))
        if self.tris() - was + want > MOST:
            self.ui.say(tr("Son demasiados triángulos para trabajar bien. Como mucho, en toda la figura:") + f" {MOST:,}".replace(",", "."))
            return False

        def go():
            m = model.mesh(pid)
            PG.tick(0.0, p["name"])
            if how == "remesh":
                m, lost[0] = RM.remesh(m, want)
            else:
                m = RM.subdivide(m) if how == "subdivide" else RM.reduce(m, want)
            model.set_mesh(pid, m)

        def end(_got):
            now = self.tris(pid)
            text = f"{p['name']}: {was:,} → {now:,} ".replace(",", ".") + tr("triángulos")
            size = float(np.ptp(model.mesh(pid)["rest"], axis=0).max())
            if lost[0] > 0.02 * size:
                text += ". " + tr("Algo muy fino se ha perdido: si te importa, deshaz y remalla con más triángulos")
            elif how == "reduce" and now > want * 1.05:
                text += ". " + tr("No se puede reducir más sin estropear la forma o lo tapado con la máscara")
            self.ui.say(text)
        return self.run(REMAKE[how], go, end, REMAKE[how] + ":")

    # ------------------------------------------------------------------ esculpir
    def press(self, k: str) -> None:
        """Un botón de la izquierda."""
        if self.create.look is not None or self.create.shade.isVisible():
            return
        if k == "symmetry":
            self.set_symmetry(self.viewer.symmetry is None)
        elif k == "puff":
            self.ui.brush()
            self.ui.sync()
            self.ui.tool_btn[k].setChecked(False)
            self.bring_drawing()
        elif k in ("lathe", "ribbon"):
            self.ui.brush()
            self.ui.tool_btn[k].setChecked(False)
            self.bring_shape(k)
        elif k in ("move", "rotate", "scale"):
            self.set_tool("select" if self.viewer.tool == k else k)
        elif k in ("copy", "flip"):
            self.ui.brush()
            self.copy_part(k == "flip")
        elif k in REMAKE:
            self.ui.brush()
            self.ui.tool_btn[k].setChecked(False)
            if k == "subdivide":
                self.remake(k)
            elif self.part:
                self.ui.ask_mesh(k)
        else:
            self.set_brush("" if k == self.kind and k not in COLOR_TOOLS else k)

    def pick_tab(self, k: str) -> None:
        """Una pestaña de arriba."""
        if k == "color":
            if self.model.doc["parts"]:
                self.set_brush("paint")
            else:
                self.ui.say("Aún no hay figura que pintar")
                self.ui.set_tab(self.ui.tab)
            return
        if k == "brush" and (self.ui.tab == "color" or self.kind in LINES + WARPS) or self.kind in COLOR_TOOLS:
            self.set_brush(self._sculpting)
        self.ui.set_tab(k)
        self.ui.sync()

    def set_brush(self, kind: str) -> None:
        self.warp_end()
        if kind and self.joining is not None:
            self.joining = self.viewer.seam = None
        self.kind = kind
        if kind:
            self._flush()
            if self.step:
                self.step = False
                self.ui.sync()
            if kind in COLOR_TOOLS:
                self.ui.set_tab("color")
            elif kind in LINES or kind in WARPS:
                self.ui.set_tab("vector")
            elif not (kind == "mask" and self.ui.tab == "color"):
                self.ui.set_tab("brush")
                if kind != "mask":
                    self._sculpting = kind
        self.viewer.set_brush(kind)
        self.viewer.set_option("shadows", self.ui.tab != "color")   # al pintar, el color se ve como es
        self._mark()
        self.ui.brush()
        self.ui.sync()
        if kind in COLOR_TOOLS:
            self.prepare_paint()
        self.toolChanged.emit(kind)

    # ------------------------------------------------------------------ pintar
    def prepare_paint(self) -> None:
        """Las partes a la vista, listas para pintar: la primera vez tarda un poco y va en otro hilo."""
        model = self.model
        ids = [p["id"] for p in model.doc["parts"] if p["visible"] and model.mesh(p["id"]).get("skin") is None] if not self.busy else []
        if ids:
            self.work(lambda: [(PG.tick(0.0, D.get(model.doc, i)["name"]), SK.ensure(model, i)) for i in ids],
                      lambda _g, err: (self.show_model(), err and not isinstance(err, PG.Cancelled) and self.ui.say(claro(err))), "Preparando para pintar:", quiet=True)

    def _color_picked(self, c: str) -> None:
        self.ui.color_side.choose(c)
        self.ui.say(tr("Color cogido: ") + c, 1800)

    def _paint_seen(self) -> None:
        if self.ui.tab == "color" and not self.viewer._stroke:
            self.ui.color_side.sync()

    def clear_paint(self) -> None:
        """Quita todo lo pintado en la parte elegida."""
        k = self.model._mesh.get(self.sel, {}).get("skin")
        if self.busy:
            return
        if k is None:
            self.ui.say("Esta parte no tiene nada pintado")
            return
        step = SK.clear(self.model, self.sel)
        if step:
            self._stroked(step)
            self.viewer.update()

    # --- aristas y huecos: mover el regulador rehace el mismo paso, no añade otro
    def edge_dials(self) -> tuple | None:
        """Lo que dicen los reguladores si lo último que se ha hecho en esta parte ha sido con ellos."""
        s = self.history.done[-1] if self.history.done else {}
        return s.get("dials") if s.get("part") == self.sel else None

    def edging(self) -> bool:
        return self._edges.isActive()

    def edges_soon(self) -> None:
        self._edges.start()

    def edges_start(self) -> None:
        """Desde la búsqueda: abre «Color» y, si los reguladores están a cero, los pone a medias."""
        if self.ui.tab != "color":
            self.pick_tab("color")
        side = self.ui.color_side.edges
        if not side[0].value() and not side[1].value():
            side[0].put(40)
            side[1].put(40)
        self.edges_soon()

    def edge_shade(self) -> None:
        """Aclara las aristas y oscurece los huecos de la parte elegida con lo que marcan los reguladores."""
        from sculpt import edges as ED
        p = self.part
        if p is None or p["locked"]:
            return
        if self.busy or self.viewer._stroke:
            self._edges.start()
            return
        m = self.model.mesh(p["id"])
        if m.get("skin") is None:
            self.work(lambda: SK.ensure(self.model, p["id"]), lambda _g, err: (self.show_model(), self.ui.say(claro(err)) if err else self._edges.start()), "Preparando para pintar:", quiet=True)
            return
        light, dark, wide = (a.value() for a in self.ui.color_side.edges)
        again = self.edge_dials()
        if again == (light, dark, wide):
            return
        if again:                                            # como si lo de antes no se hubiera hecho
            self.history.undo()
            self.history.undone.pop()
        if self._relief is None or self._relief[0] is not m or self._relief[1:3] != (wide, m["rev"]):
            self._relief = (m, wide, m["rev"], ED.relief(m, wide))
        step = ED.shade(B.Sculptor(self.model, p["id"]), light / 100, dark / 100, wide, self._relief[3])
        self.viewer.update()
        if step:
            step["dials"] = (light, dark, wide)
            self._stroked(step)
        elif again:
            self._touched("Quitar aristas y huecos")
            self.ui.color_side.sync()
        elif light or dark:
            self.ui.say("Esta parte es lisa: no tiene aristas ni huecos de ese ancho", 3000)

    def set_symmetry(self, on: bool) -> None:
        self.viewer.symmetry = PR.axis_of(self.model) if on else None
        self.viewer.update()
        self.ui.sync()

    def _stroked(self, step: dict) -> None:
        self.history.push(step)
        self._touched(step["name"])
        self.ui.well("")
        if step["kind"] == "color":
            if step["name"] in ("Pintar color", "Rellenar de color"):
                self.ui.color_side.painted()
            else:
                self.ui.color_side.sync()
            return
        self._seat.start()

    def _reseat(self) -> None:
        """Lo que se apoya en lo esculpido vuelve a su sitio (al parar un momento)."""
        if self.viewer._stroke or self.viewer._live or self.busy:
            self._seat.start()
            return
        model = self.model
        if all(model._mesh.get(p["id"], {}).get("stamp") == model._stamp(p["id"]) for p in model.doc["parts"]):
            return
        self.work(lambda: ready(model), lambda _g, _e: self.show_model(), "Colocando lo que va encima…", quiet=True)

    def set_mask(self, how: str) -> None:
        """Quitar o invertir la máscara de la parte elegida."""
        m = self.model._mesh.get(self.sel)
        if m is None or self.busy:
            return
        after = JW.locked(self.model, self.sel, np.zeros(len(m["mask"])) if how == "clear" else 1 - m["mask"])
        if np.array_equal(after, m["mask"]):
            self.ui.say("Lo bloqueado de la joya no se puede quitar" if self.model.doc.get("jewel") and m["mask"].any() else "Esta parte no tiene máscara")
            return
        ids = np.arange(len(after), dtype=np.uint32)
        step = {"kind": "mask", "name": "Quitar la máscara" if how == "clear" else "Invertir la máscara", "part": self.sel, "ids": ids,
                "before": m["mask"].copy(), "after": after, "bytes": ids.nbytes + 2 * after.nbytes}
        m["mask"][:] = after
        self.viewer.apply_step(step)
        self.history.push(step)
        self._touched(step["name"])

    # ------------------------------------------------------------------ deshacer
    def undo(self) -> None:
        self._step("undo", "Deshecho: ")

    def redo(self) -> None:
        self._step("redo", "Rehecho: ")

    def _step(self, way: str, text: str) -> None:
        if self.viewer.cancel():
            return
        self.warp_end(False)
        self._flush()
        if self.busy:
            if self._brief:                                  # deshacer deprisa, o con el equipo cargado: ninguna tecla se pierde
                self._next.append((way, text))
            else:
                self.ui.say("Espera un momento: aún está calculando")
            return
        stack = self.history.done if way == "undo" else self.history.undone
        if not stack:                                        # recién abierta: sigue el historial por acciones
            if (HL.module_undo if way == "undo" else HL.module_redo)("sculpt", False):
                return
            self.ui.say("No hay nada que deshacer" if way == "undo" else "No hay nada que rehacer")
            return
        step, fn = stack[-1], getattr(self.history, way)
        if step["kind"] != "doc":                            # un trazo: solo sus puntos
            name = fn()
            self.viewer.apply_step(step)
            if step["kind"] == "color":
                self._tones.start()
            else:
                self._seat.start()
            self._touched(name, way)
            self.ui.say(tr(text) + tr(name), 2500)
            return

        def end(name, err):
            self.show_model()
            if name:
                self._touched(name, way)
                self.ui.say(tr(text) + tr(name), 2500)
            elif err:
                self.ui.say(claro(err))

        def go():
            name = fn()
            ready(self.model)
            self.viewer.live.ahead(self.model)
            return name
        self.work(go, end, quiet=True)

    # ------------------------------------------------------------------ documento
    def _put(self, model: D.Model, refit: bool = True) -> None:
        self.viewer.cancel()
        self.viewer.set_tool("select")
        self.joining = self.viewer.seam = None
        self._last_place = None
        self._want = self._before = None
        self.model, self.history = model, B.History(model)
        self.sel, self.step = "", False
        self._seen, self.news = None, {}
        self.ui.tell()
        self.viewer.isolate(None)
        self.viewer.symmetry = PR.axis_of(model) if model.doc["parts"] else 0.0
        self.saved, self._did = model.written, []
        self.fresh = not model.doc["parts"]                  # antes de avisar: la pestaña coge de aquí el nombre
        self.show_model(refit)
        self.docChanged.emit()

    def ready_to_leave(self) -> bool:
        """Antes de volver de un viaje: acaba el trazo y todo queda guardado."""
        if self.busy:
            self.ui.say("Espera un momento: aún está calculando")
            return False
        self.viewer.finish()
        self._flush()
        self.save_now(wait=True)
        return True

    def path(self) -> str:
        return ST.STORE.path_of(self.cfg, self.model.doc["id"])

    def snapshot(self) -> D.Model:
        """Una copia para guardarla en otro hilo mientras se sigue esculpiendo."""
        import copy
        m = self.model
        doc = {**{k: copy.deepcopy(v) for k, v in m.doc.items() if k != "parts"},
               "parts": [{**{k: copy.deepcopy(v) for k, v in p.items() if k != "rings"}, "rings": p["rings"]} for p in m.doc["parts"]]}
        return D.Model(doc, m.textures, {k: {**x, "pos": x["pos"].copy(), "mask": x["mask"].copy(),
                                               **({"skin": x["skin"].copy()} if x.get("skin") is not None and x["skin"].painted else {})} for k, x in m._mesh.items()})

    def save_now(self, version: bool = False, wait: bool = False, then=None) -> None:
        """Guarda en otro hilo (o aquí, con `wait`). `then`: lo que va después, solo si se ha podido guardar."""
        self._save.stop()
        if self.fresh or self.busy and not wait:
            if self.busy and not self.fresh:
                self._save.start()
            return
        self._flush()
        lock, model, snap = _SAVING, self.model, self.snapshot()
        did, self._did = self._did, []

        def go():
            with lock:
                ST.save(self.cfg, snap, version)
                for k, x in snap._mesh.items():
                    if x.get("saved") and k in model._mesh:
                        model._mesh[k]["saved"] = x["saved"]

        def end(_got, err):
            if err is not None:
                self._why = claro(err)
                text = tr("No se ha podido guardar la figura: ") + self._why
                (self.ui.say if self._unsaved or self._quiet else self._warn)(text)       # el aviso grande, una vez; se sigue intentando
                self._unsaved = True
                if self.model is model:
                    self._did = did + self._did
                    self._save.start(20_000)
                return
            self._unsaved = False
            if version:
                self.ui.say("Versión guardada", 2500)
            if self.model is model:
                self.saved = snap.written
                if did:
                    HL.note("sculpt", said(did))
                if then:
                    then()
        if wait:
            try:
                go()
            except (OSError, ValueError) as e:
                end(None, e)
            else:
                end(None, None)
        else:
            self.bg.run(go, end)

    def put_saved(self, state: dict) -> bool:
        """Vuelve a la figura como estaba en un punto del historial. False si está calculando."""
        if self.busy:
            return False
        if self._did:                                        # lo que aún no se había guardado, a la lista de versiones
            try:
                with _SAVING:
                    ST.save(self.cfg, self.snapshot(), True)
            except (OSError, ValueError) as e:
                self._warn(tr("No se ha podido guardar la figura: ") + claro(e))
                return False
            self._did = []

        def go():
            m, note = ST.from_state(self.cfg, state)
            ready(m)
            return m, note

        def end(got, err):
            if err is not None:
                self.ui.say(claro(err))
                return
            self._put(got[0], False)
            self.saved = state
            self._touched()
            self.ui.say(got[1])
        self._save.stop()
        self._want = self._before = None
        return self.work(go, end, "Volviendo atrás…")

    def _leave(self, version: bool = False) -> bool:
        """Antes de poner otra figura en su lugar: la de ahora, guardada. Si no se puede, se pregunta: seguir perdería lo último."""
        self._flush()
        self._quiet = True                                   # el aviso es la pregunta
        try:
            self.save_now(version, wait=True)
        finally:
            self._quiet = False
        if self.fresh or not self._unsaved:
            return True
        ok = self._ask(tr("No se ha podido guardar la figura: ") + self._why + "\n\n" + tr("Si sigues, se pierde lo que has hecho desde la última vez que se guardó. ¿Seguir?"))
        if ok:
            self._save.stop()
            self._unsaved = False
        return ok

    def new_doc(self) -> bool:
        if self.busy or not self._leave():
            return False
        self._put(D.Model(D.new_doc(tr("Figura sin título"))))
        self.fresh = True
        self.set_brush("")
        self.ui.set_tab("vector")
        return True

    def open_id(self, pid: str, note: str = "") -> bool:
        """`note`: lo que ya se sabe que le falta; se dice eso, y no que esté dañada."""
        if self.busy or not self._leave():
            return False

        def go():
            m, note = ST.open(self.cfg, pid)
            ready(m)
            with _SAVING:
                ST.tidy(self.cfg, pid, KEEP)
            return m, note

        def end(got, err):
            if err is not None:
                if not isinstance(err, PG.Cancelled):
                    self._warn(claro(err))
                return
            self._put(got[0])
            self.fresh = False
            self.set_brush("")
            self._touched()
            if note or got[1]:
                self._info(note or got[1])
        return self.work(go, end, "Abriendo…")

    def open_dialog(self) -> None:
        rows = [r for r in ST.listing(self.cfg) if r["id"] != self.model.doc["id"]]
        if not rows:
            self._info(tr("No hay más figuras guardadas."))
            return
        import sculpt_windows as SW
        if SW.fits(self):
            d = SW.Open(self, rows)
            if d.exec() and d.chosen:
                self.open_id(d.chosen)
            return
        i = self._pick(tr("Figura que quieres abrir:"), [f"{k + 1}. {r['name']}" for k, r in enumerate(rows)])
        if i >= 0:
            self.open_id(rows[i]["id"])

    def open_path(self, path: str) -> bool:
        ext = os.path.splitext(path)[1].lower()
        if ext in DRAW_EXT:
            return self.import_drawing(path)
        if ext in BR.EXTS:
            return self.add_model(path, fresh=True)
        if ext in IMAGE_EXT:
            self.create.start(path)
            return True
        if ext == D.EXT:
            home = os.path.dirname(os.path.abspath(path))
            if os.path.normcase(os.path.dirname(home)) == os.path.normcase(os.path.abspath(ST.STORE.projects_dir(self.cfg))):
                return self.open_id(os.path.basename(home))  # una de aquí: aunque esté dañada, se abre lo último bueno
            try:
                return self.open_id(*ST.bring(self.cfg, path))
            except (OSError, ValueError) as e:
                self._warn(claro(e))
        return False

    def rename(self) -> None:
        import shell_rename as SRN
        if SRN.here(self, self.model.doc["name"], self.set_name):
            return
        n = self._name(tr("Nombre de la figura:"), self.model.doc["name"])
        if n:
            self.set_name(n)

    def set_name(self, n: str) -> None:
        self.model.doc["name"] = n[:200]
        self._touched("Cambiar el nombre")
        self.ui.sync()
        self.docChanged.emit()

    def duplicate(self) -> None:
        if self.busy or self.fresh:
            return
        self._flush()
        try:
            with _SAVING:
                m = ST.duplicate(self.cfg, self.model)       # guarda antes la de ahora
        except (OSError, ValueError) as e:
            self._warn(tr("No se ha podido hacer la copia: ") + claro(e))
            return
        self._save.stop()
        self._put(m)
        self.ui.say("Esta es la copia; la de antes queda guardada")

    def versions(self) -> list[dict]:
        return ST.STORE.versions(self.cfg, self.model.doc["id"])

    def restore(self, path: str) -> None:
        """Una versión de antes. La de ahora se guarda primero como otra versión."""
        if self.busy:
            self.ui.say("Espera un momento: aún está calculando")
            return
        if not self._leave(True):
            return

        def go():
            m, note = ST.restore_version(self.cfg, path)
            ready(m)
            return m, note

        def end(got, err):
            if err is not None:
                self._warn(claro(err))
                return
            self._put(got[0])
            self._touched("Volver a una versión")
            self.ui.say(got[1] or "Esta es la versión de antes; la última quedó guardada en la lista")
        self.work(go, end, "Abriendo…")

    # ------------------------------------------------------------------ sacar
    def export_dialog(self) -> None:
        if not self.model.doc["parts"]:
            self.ui.say("Aún no hay figura que exportar: trae un dibujo")
            return
        import free_export as FE
        import free_export_ui as FEU
        if FEU.deny(self, "sculpt", FE.PRINT, tr("Exportar la figura en 3D (GLB, OBJ, 3MF, STL)")):
            return                         # versión gratuita (D-281): el 3D es de producción; guardar sigue igual
        flt, ext = "GLB (*.glb);;OBJ (*.obj);;3MF (*.3mf);;STL (*.stl)", ".glb"
        import sculpt_windows as SW
        if SW.fits(self):
            d = SW.Export(self, self._last_ext)
            if not d.exec():
                return
            ext = self._last_ext = d.ext
            flt = f"{ext[1:].upper()} (*{ext})"
        p = self._save_path(tr("Exportar la figura"), self.model.doc["name"] + ext, flt)
        if p:
            self.export(p)

    def export(self, path: str) -> None:
        model = self.model

        def end(got, err):
            if err is not None:
                if not isinstance(err, PG.Cancelled):
                    self._warn(tr("No se ha podido exportar: ") + claro(err))
                return
            import export_visible as EV
            EV.note_exports([path], self.path(), "sculpt")
            self.ui.say(tr("Exportado y comprobado: ") + os.path.basename(path))
            if got.get("notes"):
                self._info(tr("Exportado y comprobado: ") + os.path.basename(path) + "\n\n" + "\n".join(got["notes"]))
        self.work(lambda: X.export(model, path), end, "Exportando…", many=1)

    def to_render(self) -> bool:
        """La figura abierta, a RENDER (enlazada: si cambia aquí, allí avisa), con vuelta aquí. Si la escena ya la tiene, se pone al día."""
        if not self.model.doc["parts"]:
            self.ui.say("Aún no hay figura que llevar: trae un dibujo")
            return False
        if self.shell is None or not hasattr(self.shell, "open_in"):
            self.ui.say("RENDER se abre desde la ventana de PhootFlow. Aquí, expórtala en GLB")
            return False
        if self.busy:
            self.ui.say("Espera un momento: aún está calculando")
            return False
        item, path = self.model.doc["id"], self.path()

        def go():
            if not self.shell.open_in("render", None, "sculpt", True):
                return
            rv = self.shell.render
            mid = next((m for m, x in rv.doc["models"].items() if (x.get("source") or {}).get("linked") and x["source"].get("kind") == "figure"
                        and x["source"].get("item") == item), None)
            if mid is None:
                rv.bring_item("figure", path, item)
            else:
                rv.compare_got.pop(mid, None)                # lo que hubiera leído es de antes
                rv.update_model(mid)
        self.fresh = False
        self.save_now(then=go)
        return True

    def to_print(self) -> bool:
        """La figura entera, como una sola pieza, a un trabajo nuevo de IMPRESIÓN 3D (enlazada: si cambia aquí, allí avisa), con vuelta aquí.
        Si el trabajo que hay abierto allí ya tiene esta figura tal como está, se enseña ese."""
        if not self.model.doc["parts"]:
            self.ui.say("Aún no hay figura que llevar: trae un dibujo")
            return False
        if self.shell is None or not hasattr(self.shell, "open_in"):
            self.ui.say("IMPRESIÓN 3D se abre desde la ventana de PhootFlow. Aquí, expórtala en 3MF o STL")
            return False
        if self.busy:
            self.ui.say("Espera un momento: aún está calculando")
            return False
        d, path = self.model.doc, self.path()

        def go():
            if not self.shell.open_in("ws:print3d", None, "sculpt", True):
                return
            from print3d import bring as BR
            pv = self.shell._ws_views()["ws:print3d"]
            for x in (pv.doc or {}).get("pieces", ()):
                if x["from"].get("kind") == "figure" and x["from"].get("item") == d["id"] and not BR.changed(self.cfg, x["from"]):
                    pv.cur = x["id"]
                    pv.frame.go("pieces")
                    return
            pv.new_project(d["name"])
            pv.add_linked({"kind": "figure", "path": path, "project": d["id"], "item": d["id"], "name": d["name"], "project_name": "SCULPT", "whole": True})
        self.fresh = False
        self.save_now(then=go)
        return True

    # ------------------------------------------------------------------ ventana
    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._look.start()
        QTimer.singleShot(200, self.check_drawing)
        QTimer.singleShot(0, self, self.ui.trip.look)          # el viaje se apunta justo después de abrir
        QTimer.singleShot(0, self, self.create.tell_shell)

    def hideEvent(self, e) -> None:
        self._look.stop()
        super().hideEvent(e)
        QTimer.singleShot(0, self, self.create.tell_shell)

    @staticmethod
    def _drops(u) -> str:
        p = u.toLocalFile()
        return p if os.path.splitext(p)[1].lower() in (*DRAW_EXT, *BR.EXTS, *IMAGE_EXT, D.EXT) else ""

    def dragEnterEvent(self, e) -> None:
        if any(self._drops(u) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        p = next(filter(None, map(self._drops, e.mimeData().urls())), "")
        if p:
            e.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.open_path(p))

    def _stop_all(self, most: float = 10.0) -> None:
        """Cancela lo que esté en marcha y espera a que pare: al salir no queda ningún hilo a medias y se puede guardar."""
        self._next.clear()
        end = time.monotonic() + most
        while (self.busy or self.create.job == "figure") and time.monotonic() < end:
            self.cancel.set()
            self.create.cancel.set()
            QCoreApplication.sendPostedEvents(None, QEvent.MetaCall)      # así llega el aviso de que ha parado
            time.sleep(0.005)

    def shutdown(self) -> None:
        self.create.shutdown()
        self.viewer.finish()
        self._stop_all()
        if not self.busy:
            self._unsaved = False                            # la última ocasión: si no se puede, se dice bien claro
            self.save_now(wait=True)
        with _SAVING:                                        # un guardado a medias acaba antes de salir
            pass
        self.viewer.release_gl()

    def closeEvent(self, e) -> None:
        self.shutdown()
        super().closeEvent(e)


_SAVING = threading.Lock()
KEEP = 7 * 86400.0            # las mallas que ya no usa la figura se quedan una semana: por ellas vuelve el historial


def said(did: list[str]) -> str:
    """Lo hecho entre dos guardados, en una línea."""
    names = list(dict.fromkeys(did))
    if len(names) == 1:
        return names[0] + (f" ×{len(did)}" if len(did) > 1 else "")
    return f"{names[-1]} y {len(did) - 1} más"


def main() -> int:
    import theme as T
    app = QApplication(sys.argv)
    app.setStyleSheet(T.QSS)
    from storage import home
    w = SculptView(home.data())
    w.setWindowTitle("SCULPT")
    w.resize(1440, 880)
    w.show()
    if len(sys.argv) > 1:
        QTimer.singleShot(0, lambda: w.open_path(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
