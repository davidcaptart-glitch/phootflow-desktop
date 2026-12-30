"""FORMS: la ventana (distribución aprobada «FORMS A · Taller», D-200). Aquí, lo que hace; los paneles, en `forms_panels` y
el lienzo, en `forms_canvas`.

    python -m forms_view [pieza.pfpart | pieza.step | pieza.iges]

En el carril del Shell (`app.py`) o suelta. Sin el motor de sólidos (`why`: la versión .exe, o un equipo donde no está) no se
enseña la mesa de trabajo sino una pantalla que lo dice; nada se instala ni se descarga solo. Un documento (`forms.kinds`, `forms.store`) con una pieza a la
vez. Todo cambio pasa por `change(nombre, fn)`: un paso que se deshace, el sólido rehecho en otro hilo y guardado
solo. Si algo falla se dice qué operación y por qué, y se sigue viendo el último sólido bueno.
"""
from __future__ import annotations

import copy
import os
import sys
import threading

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox, QWidget

import forms_colors_ui as CUI
import forms_send as SEND
import forms_combine_card as CC
import forms_files as FF
import forms_mass_ui as MSU
import forms_section_ui as SCU
import forms_bend_card as BE
import forms_thread_card as TD
import forms_sizes_ui as SU
import forms_fit_card as FI
import forms_gear_card as GA
import forms_limits_ui as LIM
import forms_gem_card as GC
import forms_jewel as JW
import forms_helper_card as AX
import forms_loft_card as LO
import forms_split_card as PT
import forms_sketch_card as SK
import forms_sketch_place as SPL
import forms_sketch_start as SKN
import forms_grip_card as GK
import forms_free_card as FR
import forms_sweep_card as SW
import forms_relief_card as RC
import forms_move_card as MC
import forms_pictures as FP3
import forms_prefs as FPR
import forms_sheet_view as FSV
import history.live as HL
import qt_gc as GCQ
import settings_link as SL
from forms import assembly as A
from forms import colors as CO
from forms import doc as D
from forms import draft as DR
from forms import engine as E
from forms import export as X
from forms import recognize as RZ
from forms import gestures as G
from forms import importer as IM
from forms import kinds as K
from forms import materials as FMT
from forms import params as PA
from forms import session as SS
from forms import source as SR
from forms import store as ST
from textos import claro

tr = SL.tr
MESH = {"deflection": 0.05, "angle": 10.0}
DRAW_EXT = (".pfvector", ".svg")
# lo que se pone en la barra de contexto antes de usar cada herramienta
START = {"draw.as": "part", "circle.by": "d", "polygon.sides": "6", "round.r": "5", "hole.d": "6", "hole.depth": "", "slot.w": "8", "slot.depth": "5", "revolve.angle": "360",
         "revolve.axis": "Y", "revolve.op": "add", "fillet.r": "2", "chamfer.d": "1", "shell.t": "2", "skim.d": "0,5", "linear.dir": "X",
         "linear.step": "20", "linear.count": "3", "linear.dir2": "", "linear.step2": "20", "linear.count2": "2",
         "circular.axis": "Z", "circular.count": "6", "circular.angle": "360", "mirror.plane": "YZ", "mirror.offset": "0",
         "what": "op", "push.op": "auto", **FSV.FLANGE}


WHOLE_MS = 400                                                 # una pieza que tarda más no se rehace entera mientras se tira


class _Bg(QObject):
    """Lo lento, en un hilo; `done(resultado, error)` llega en el principal."""
    _end = Signal(object)
    step = Signal(float, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        GCQ.install()
        self._end.connect(lambda job: job.finish())

    def run(self, work, done) -> None:
        GCQ.spawn(self, "_end", GCQ.Job(work, done), "forms-bg")

    def progress(self, v: float, text: str) -> None:
        try:
            self.step.emit(float(v), str(text))
        except RuntimeError:
            pass


class Desk(QWidget):
    """Lo común de las dos mesas de FORMS, la de una pieza y la de un ensamblaje: preguntar, avisar y trabajar en otro hilo."""
    changed = Signal()                       # la receta o lo que se ve
    busyChanged = Signal(bool)
    toolChanged = Signal(str)
    docChanged = Signal()

    # ------------------------------------------------------------------ diálogos (sustituibles en las pruebas)
    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, "FORMS", text)

    def _info(self, text: str) -> None:
        QMessageBox.information(self, "FORMS", text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, "FORMS", text) == QMessageBox.Yes

    # --- lo que no se ha podido guardar (disco lleno, un archivo abierto en otro programa…)
    _unsaved, _quiet = "", False                             # por qué no se ha guardado lo último, y si ya se está preguntando
    AGAIN = 20000                                            # ms hasta volver a intentarlo solo

    def _not_saved(self, text: str) -> None:
        """Se dice en grande una vez; después se sigue intentando sin molestar."""
        first, self._unsaved = not self._unsaved, text
        if first and not self._quiet:
            self._warn(text + "\n\n" + tr("Lo que has hecho sigue aquí. PhootFlow lo intentará otra vez solo; no cierres hasta que se guarde."))
        self._save.start(self.AGAIN)

    def _let_go(self) -> bool:
        """Antes de poner otra cosa en su lugar: lo de ahora, guardado. Si no se puede, se pregunta: seguir perdería lo último."""
        self._quiet = True                                   # el aviso es la pregunta
        try:
            ok = self.save_now()
        finally:
            self._quiet = False
        return ok or self._ask(self._unsaved + "\n\n" + tr("Si sigues, se pierde lo que has hecho desde la última vez que se guardó. ¿Seguir?"))

    def _last_save(self) -> None:
        """Al cerrar PhootFlow: si no se puede guardar, se puede hacer sitio y volver a intentarlo."""
        self._quiet = True
        while not self.save_now() and self._ask(self._unsaved + "\n\n" + tr("Si cierras ahora, se pierde lo último. ¿Lo intento otra vez?")):
            pass

    def _name(self, title: str, text: str) -> str:
        got, ok = QInputDialog.getText(self, "FORMS", title, text=text)
        return got.strip() if ok else ""

    def _pick(self, title: str, items: list[str]) -> int:
        got, ok = QInputDialog.getItem(self, "FORMS", title, items, 0, False)
        return items.index(got) if ok else -1

    def _open_path(self, title: str, flt: str) -> str:
        return QFileDialog.getOpenFileName(self, title, "", flt)[0]

    def _save_path(self, title: str, name: str, flt: str) -> str:
        return QFileDialog.getSaveFileName(self, title, name, flt)[0]

    def work(self, fn, done=None, text: str = "Calculando…") -> bool:
        """`fn` en otro hilo; no se empieza otro hasta que acaba."""
        if self.busy:
            self.ui.say(tr("Espera un momento: aún está calculando"))
            return False
        self.busy = True
        self.cancel.clear()
        self.busyChanged.emit(True)
        self.ui.working(tr(text))

        def end(got, err):
            self.busy = False
            self.busyChanged.emit(False)
            self.ui.working("")
            if done:
                done(got, err)
            elif err is not None:
                self.ui.say(claro(err))
        self.bg.run(fn, end)
        return True


class FormsView(FR.FreeMixin, SCU.LookMixin, AX.HelperMixin, SW.SweepMixin, LO.LoftMixin, PT.SplitMixin, GA.GearMixin, FI.FitMixin, BE.BendMixin, TD.ThreadMixin, JW.JewelMixin, SU.SizesMixin, RC.ReliefMixin, SK.SketchMixin, SKN.StartMixin, SPL.PlaceMixin, GK.GripMixin, FF.Files, Desk):
    def __init__(self, cfg: str, engine=None, shell=None, parent=None):
        super().__init__(parent)
        import forms_panels as FPN
        self.cfg, self.shell = cfg, shell
        from cad_read import registry
        registry.load(cfg)                                   # qué programas se abren, con lo apagado en este equipo
        self.engine = engine or E.Engine()
        self.own = engine is None
        self.setObjectName("formsView")
        self.setAcceptDrops(True)
        self.bg, self.inst = _Bg(self), _Bg(self)
        self.installing, self.stop_install = False, threading.Event()
        self.busy = False
        self.cancel = threading.Event()
        self.closed = False
        self.opts = {**START, "circle.by": "r" if FPR.by_radius() else "d"}
        self.hole = {"thread": None, "head": None}               # rosca y cabeza del próximo agujero
        self.mix = CC.fresh()                                # lo que se va a combinar
        self.rel = RC.fresh()                                # lo que se va a grabar, y dónde
        self.gem = GC.fresh()                                # lo que se va a engastar, y dónde
        self.trial: dict | None = None                       # lo que saldría, sin haber cambiado nada
        self.mv = MC.fresh()                                 # el cuerpo que se mueve o se gira, y cuánto
        self._mv_was = self.mv                               # antes del último arrastre: escribir su medida lo corrige
        self.sel = ""                                        # la operación elegida en el árbol
        self.tool = "select"
        self.fresh, self._last = True, None
        self.started = False                                 # el inicio ya se ha quitado
        self.pictures = FP3.Pictures(self.engine, cfg, self)
        self.group, self.picked, self.shut = "", [], set()    # grupo elegido, operaciones elegidas a la vez y grupos plegados
        self.color_clip = ""                                  # el color copiado
        self.mass = MSU.fresh()                               # «Peso y centro»
        self.mat_all, self.materials_on = False, False       # a qué se le pone el material, y si se ve
        self.asm = None                                      # el ensamblaje abierto, encima de la mesa de la pieza
        self.inside = None                                   # la pieza que se edita dentro de su ensamblaje (`forms_inplace_view.Inside`)
        self._save = QTimer(self, interval=1500, singleShot=True, timeout=self.save_now)
        # escribir una medida: se ve la herramienta sin esperar a la pieza, y lo que se estaba calculando con la medida de antes se deja
        self.soft, self._typed, self._next, self._owed = threading.Event(), False, None, ""
        self._ask_peek, self._peeking, self._peek_stop = None, False, threading.Event()
        self._look = QTimer(self, interval=220, singleShot=True, timeout=self._peek)
        self._rest = QTimer(self, interval=1500, singleShot=True, timeout=self._catch_up)
        self.s = SS.Session(self.engine, D.new_form(tr("Pieza sin título")), MESH)
        self.s.files = ST.STORE.project_dir(cfg, self.s.doc["id"])
        self.s.simple = FPR.threads() == "simple"
        self.ui = FPN.build(self)
        self.v = self.ui.viewer
        self.v.by_radius = self.opts["circle.by"] == "r"
        self.ui.weld.attach(self.v)
        self.v.did.connect(self._did)
        self.v.said.connect(self.ui.say)
        self.v.toolWanted.connect(lambda _t: self.drop_jewel())
        self.v.toolWanted.connect(self.set_tool)
        self.v.touched.connect(lambda k: self.inside and self.inside.touched(k))
        self.v.glFailed.connect(lambda e: self._warn(tr("Este equipo no puede enseñar la pieza en 3D: ") + e))
        self.v.opens = self.sketch_open_at
        self.v.chosen.connect(self.show_grips)
        self.changed.connect(self.show_grips)
        self.v.ready = self.has_engine
        self.set_tool("select")
        self._show(True)
        import forms_actions as FA
        FA.attach(self)
        self.look_engine()
        self.inst.step.connect(self.ui.cover_step)
        self.busyChanged.connect(self._engine_broke)
        FPR.told.changed.connect(self.look_threads)

    @property
    def why(self) -> str:
        """«» si se puede trabajar; «missing» si el motor no está en este equipo; «broken» si está y no arranca."""
        return "missing" if not self.engine.python else "broken" if self.engine.broken else ""

    @property
    def has_engine(self) -> bool:
        return not self.why

    def look_engine(self) -> None:
        """¿Ya está el motor? Solo mira si existe: ni lo arranca ni lo instala."""
        had = self.v.ready
        if self.own and not self.engine.python:
            self.engine.packages = E.find()
        self.v.ready = self.has_engine
        for s in self.shortcuts:
            s.setEnabled(self.has_engine)
        self.ui.cover_show()
        if self.has_engine and not had:
            if self.asm is not None:
                self.asm.reload(True)
            else:
                self.rebuild(True)

    def install_engine(self) -> None:
        """Lo pide el usuario: lo descarga, lo comprueba y lo pone. Mientras, el resto de PhootFlow sigue."""
        if self.installing:
            return
        from forms import installer as IN
        self.installing = True
        self.stop_install.clear()
        self.ui.cover_show()

        def end(dest, err):
            self.installing = False
            if err is None:
                self.engine.kill()
                self.engine.packages, self.engine.broken = dest, ""
                self.look_engine()
                self.ui.say(tr("El motor de FORMS está instalado"))
            else:
                self.ui.cover_show()
                self.ui.cover_error(err)
        self.inst.run(lambda: IN.install(None, self.inst.progress, self.stop_install), end)

    def _engine_broke(self, busy: bool) -> None:
        if not busy and self.engine.broken:
            QTimer.singleShot(0, self, self.look_engine)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.look_engine()
        self.look_threads()
        self.ui.empty_show(True)
        QTimer.singleShot(0, self, self.ui.trip.look)          # el viaje se apunta justo después de abrir

    # ------------------------------------------------------------------ ensamblajes (`forms_assembly_view`)
    @property
    def front(self):
        """Lo que se está viendo: el ensamblaje abierto, o esta pieza."""
        return self.asm or self

    def show_assembly(self, doc: dict, fresh: bool = False, then=None) -> None:
        """Pone un ensamblaje delante. La pieza abierta queda guardada y como estaba."""
        import forms_assembly_view as FAV
        self.save_now()
        self._drop_assembly()
        self.asm = a = FAV.AssemblyView(self, doc, fresh)
        a.docChanged.connect(self.docChanged)
        a.busyChanged.connect(self._engine_broke)
        self.ui.pages.addWidget(a)
        self.fold_tab.setEnabled(False)                      # Tab pliega los paneles de lo que se ve
        self.ui.cover_show()
        self.docChanged.emit()
        a.reload(True, then)

    def _drop_assembly(self, saved: bool = False) -> None:
        a, self.asm = self.asm, None
        if a is not None:
            a.shutdown(saved)
            self.fold_tab.setEnabled(True)
            self.ui.pages.removeWidget(a)
            a.hide()
            a.deleteLater()

    def leave_assembly(self) -> bool:
        """Vuelve a la pieza. False si aún está calculando, o si se está editando una dentro de su ensamblaje."""
        if self.inside is not None:
            self.inside.tell()
            return False
        if self.asm is None:
            return True
        if self.asm.busy:
            self.asm.ui.say("Espera un momento: aún está calculando")
            return False
        if not self.asm._let_go():
            return False
        self._drop_assembly(True)
        self.ui.cover_show()
        self.docChanged.emit()
        self.ui.empty_show(True)
        self.v.setFocus()
        return True

    def new_assembly(self) -> None:
        if self.has_engine and self.leave_assembly():
            self.show_assembly(A.new(tr("Ensamblaje sin título")), True)

    def new_assembly_with(self) -> None:
        """Uno nuevo con esta pieza ya puesta y quieta. La pieza se guarda antes y sigue siendo la misma."""
        if self.busy or not self.has_engine or self.asm or self.inside:
            return
        if not D.has_body(self.part):
            self.ui.say("Esta pieza aún no tiene volumen")
            return
        fid = self.s.doc["id"]
        if not self.save_now():
            return
        self.show_assembly(A.new(tr("Ensamblaje sin título")), True, lambda _o: self.asm.add_form(fid))

    def open_assembly(self, aid: str) -> bool:
        if not self.has_engine or not self.leave_assembly():
            return False
        try:
            doc, note = A.open_doc(self.cfg, aid)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return False
        def then(_o):
            from forms_inplace_view import resume
            if self.asm is not None:
                resume(self.asm)
        self.show_assembly(doc, then=then)
        if note:
            self._info(note)
        return True

    def _three(self, text: str, options) -> str:
        """Una pregunta con varias salidas: la clave de la elegida, «» si ninguna."""
        from forms_inplace_view import choose
        return choose(self, text, options)

    def _copies(self, name: str, n: int, taken) -> tuple[bool, str] | None:
        """¿Todas las copias, o solo esa? (solo esa, su nombre) o None."""
        from forms_inplace_view import CopiesDialog
        return CopiesDialog(self, name, n, taken).ask()

    @property
    def part(self) -> dict:
        return self.s.part

    def _choose_body(self, r: dict) -> tuple[int, str, bool] | None:
        """(cuerpo, sumar|cortar|new, solo referencia) o None."""
        import forms_panels as FPN
        return FPN.BodyDialog(self, r, D.has_body(self.part)).ask()

    # ------------------------------------------------------------------ cambiar
    def change(self, name: str, fn, refit: bool = False, then=None, text: str = "", typed: bool = False) -> bool:
        """Cambia la receta con `fn(pieza)` y enseña lo que salga. Con `text` (lo que puede tardar) se ve el avance y se puede cancelar.
        `typed` = una medida escrita: si llega otra mientras se calcula, se deja la de antes y se va a por la nueva."""
        if not self.has_engine:
            self.ui.say(tr("Falta el motor de FORMS: no se puede cambiar la pieza"))
            return False
        if typed and self.busy and self._typed:
            self._next = (name, fn)
            self.soft.set()
            return True
        out = []

        def end(_got, err):
            was, self._typed = self._typed, False
            more, self._next = self._next, None
            if was and more and (err is None or self.soft.is_set()):
                self._touched(name)
                self.change(*more, typed=True)
                return
            if was and err is not None and self.soft.is_set():         # sigue escribiendo: lo de antes ya está en la receta
                self._touched(name)
                self._owe("solid")
                return
            if err is not None:
                self._show()
                self.ui.say(claro(err))
                return
            if out and isinstance(out[0], str):
                self.sel = out[0]
            self._touched(name)
            if was and (self.ui.typing() or self.free_held()):                               # rehacer el panel le quitaría lo que está escribiendo
                self._owe("look")
                return
            self._show(refit)
            self._tell_fail()
            if then:
                then()
        if text:
            return self.work(lambda: self.s.change(name, lambda p: out.append(fn(p)), lambda v, _s: self.bg.progress(v, text), self.cancel), end, text)
        if typed and not self.busy:
            self._ask_peek = None
            self._peek_stop.set()
            self.soft.clear()
            self._typed = True
            return self.work(lambda: self.s.change(name, lambda p: out.append(fn(p)), soft=self.soft), end)
        return self.work(lambda: self.s.change(name, lambda p: out.append(fn(p))), end)

    # ------------------------------------------------------------------ mientras se escribe una medida
    def typing(self, fid: str, fn) -> None:
        """Se está escribiendo una medida de la operación `fid`: `fn(pieza)` la pondría; None = lo escrito aún no vale o ya se ha dejado."""
        if self.busy and self._typed:
            self.soft.set()
        self._peek_stop.set()
        self._ask_peek = (fid, fn) if fn else None
        if fn:
            self._look.start()
        else:
            self.v.tool_ghost(None)

    def pull(self, fid: str, fn, keep: bool = False) -> None:
        """Se está tirando de una medida con el ratón: como `typing`, pero sin esperar a que se pare. Manda lo último; lo de en medio se salta.
        Se ve la pieza entera, en su color; si rehacerla tarda, solo lo que añade o quita. `keep` = al soltar, lo que se ve se queda."""
        self._ask_peek = (fid, fn) if fn else None
        self._chase = bool(fn)
        if fn is None:
            self._peek_stop.set()
            if not keep:
                self.v.tool_ghost(None)
                self.v.trial_body(None)
        elif not self._peeking:
            self._peek()

    _chase = False

    def _peek(self) -> None:
        """Enseña la herramienta con lo escrito, encima de la pieza de ahora. La pieza se rehace al terminar de escribir."""
        if self._ask_peek is None or self.closed or not self.has_engine:
            return
        if self.busy or self._peeking:
            self._look.start()
            return
        ask = self._ask_peek
        self._peeking = True
        self._peek_stop.clear()
        whole = self._chase and (self.s.result or {}).get("ms", 0) <= WHOLE_MS

        def go():
            if whole:
                r = self.s.trial(lambda p: ask[1](p) and None, self._peek_stop)
                return r if r.get("mesh") and not r["failed"] else None
            r = self.s.peek(ask[1], ask[0], self._peek_stop)
            got = G.refs({"dir": r["dir"], "tool": {"t": r["tool"]}}, "tool").get("t") if r and r["tool"] else None
            return (*got, r["tool"]["edges"]) if got else None

        def look(got):
            if whole:
                if got is not None:                            # si no sale, se queda lo último que salía
                    self.v.trial_body(got)
            else:
                self.v.tool_ghost(got, own=chase)
        chase = self._chase

        def end(got, _err):                                            # lo que no se pueda enseñar se dirá al terminar de escribir
            self._peeking = False
            if ask is self._ask_peek and not self.closed:
                self._ask_peek = None
                look(got)
            elif self._chase and self._ask_peek and not self.closed:  # mientras tanto se ha seguido tirando
                if got is not None:
                    look(got)
                self._peek()
        self.bg.run(go, end)

    def _owe(self, what: str) -> None:
        """Queda pendiente el sólido, o solo enseñarlo, hasta que deje de escribir."""
        self._owed = "solid" if "solid" in (what, self._owed) else what
        self._rest.start()

    def _catch_up(self) -> None:
        if self.closed or not self._owed:
            return
        if self.busy or self.ui.typing() or self.free_held():
            self._rest.start()
            return
        owed, self._owed = self._owed, ""
        self.rebuild() if owed == "solid" or self.s.stale and not self.s.failed else self._show()

    def keep(self, name: str, fn) -> bool:
        """Cambia algo de la pieza que no es su forma: un paso que se deshace, sin rehacer el sólido."""
        doc = copy.deepcopy(self.s.doc)
        fn(D.first(doc))
        if doc == self.s.doc:
            return False
        self.s._undo.append((name, self.s.doc))
        self.s._redo.clear()
        self.s.doc = doc
        self._touched(name)
        self.changed.emit()
        return True

    def _tell_fail(self) -> None:
        bad = next((f for f in self.s.failed if f["feature"] == self.sel), None)
        if self.s.error:
            self.ui.say(self.s.error)
        elif bad:
            self.ui.say(bad["message"])

    def _touched(self, name: str = "", hint: str = "") -> None:
        self.fresh = False
        self._save.start(1500)
        if name and self.inside is None:                     # lo de dentro de un ensamblaje queda en él, al terminar
            HL.note("forms", tr(name), hint=hint)

    def put_doc(self, doc: dict, name: str) -> bool:
        """Otro estado de esta misma pieza, al momento; el sólido se rehace después. Con `name`, un paso más que se deshace; sin
        él (volver por el historial), la pila de deshacer empieza de nuevo. False si está calculando."""
        if self.busy or self.why:
            return False
        self.v.cancel()
        try:
            doc = D.clean(doc)
        except (ValueError, TypeError, KeyError):
            return False
        if name:
            self.s._undo.append((name, self.s.doc))
        else:
            self.s._undo.clear()
        self.s._redo.clear()
        self.s.doc = doc
        self._touched(name)
        self.docChanged.emit()
        self.rebuild()
        return True

    def _show(self, refit: bool = False) -> None:
        """La receta de ahora y el último sólido bueno, en el lienzo y en los paneles."""
        if self.closed:                                       # un cálculo que acaba cuando ya se ha cerrado
            return
        self._owed = ""
        ids = {f["id"] for f in self.part["features"]}
        if self.sel not in ids:
            self.sel = ""
        self._tidy_pick()
        first = self.v.shown is None and not self.v.sketches
        self.v.color = self.part.get("color") or D.COLOR
        if self.trial and self.trial["doc"] is not self.s.doc:      # la receta ha cambiado por debajo: se vuelve a probar
            have = D.alive(self.part)
            self.mix = {**self.mix, "target": self.mix["target"] if self.mix["target"] in have else "", "tools": [k for k in self.mix["tools"] if k in have]}
            self.trial = None
            QTimer.singleShot(0, self, self.preview)
        now = self.trial if self.trial and not self.trial_bad() else self.s.shown
        self.v.roles = {self.mix["target"]: "piece", **{k: "tool" for k in self.mix["tools"]}} if self.tool in CC.TOOLS else {}
        if now and now is self.trial and self.tool == "union":       # la herramienta ya se ve: es parte del resultado
            now = {**now, "ghosts": {}}
        self.v.role_at = {b["id"]: (np.array(b["bbox"][0]) + b["bbox"][1]) / 2 for b in (self.s.shown or {}).get("bodies") or []}
        self.v.apart = self.tool in MC.TOOLS or self.tool == PT.TOOL and bool(self.spl["done"])
        self.v.dimmed = SK.DIM if self.skt else ""
        self.v.skins, self.v.part = self._skins(), self.sweep_part(now)
        self.v.gems = GC.shown(self.part, self.s.doc["params"], now)
        self.v.wear_jewel(JW.look(self.s.doc))
        self.v.show_result(now, self._sketches(), refit or first)
        self.show_look()
        if self.v.apart:
            if self.mv["body"] not in D.alive(self.part):
                self.mv = MC.fresh()
            self._place()
        self.v.where_bad = [f["where"] for f in self.s.failed if f.get("where")]
        self.v.mark([] if self.skt else self.chosen_ops())
        self.relief_grip()
        self.show_helpers(now)
        self.show_sweep()
        self.show_loft()
        self.show_split()
        self.show_gear()
        self.show_put()
        self.show_fit()
        self.show_bend()
        self.show_thread()
        self.show_jewel()
        self.show_sketch()
        self.changed.emit()

    def _tidy_pick(self) -> None:
        ids = {f["id"] for f in self.part["features"]}
        self.picked = [k for k in self.picked if k in ids]
        if self.group and not CO.get_group(self.part, self.group):
            self.group = ""

    def repaint(self) -> None:
        """Otros colores: el mismo sólido y lo mismo elegido."""
        faces, edges = list(self.v.faces), list(self.v.edges)
        self._show()
        if faces != self.v.faces or edges:
            self.v.edges = edges
            self.v.select([], faces)
            self.ui._fill_props()
        self.v.hush()

    def _sketches(self) -> dict:
        """Los croquis que tienen sitio, y si aún no los usa nadie."""
        frames = (self.s.result or {}).get("frames") or {}
        try:
            vals = D.values(self.part, self.s.doc["params"])
        except PA.ParamError:
            vals = {}
        out = {}
        for f in self.part["features"]:
            if f["type"] == "sketch" and f["id"] in frames and not f.get("off"):
                used = any(f["id"] in D.sketches_of(g) and not g.get("off") for g in self.part["features"])
                out[f["id"]] = {**DR.outlines(f, vals), "frame": frames[f["id"]], "free": not used, "taken": f.get("taken", ""), "aux": AX.only_lines(f)}
        return out

    def _outside(self) -> str:
        """El archivo guardado fuera, si lo hay: lleva dentro los cuerpos importados."""
        return (ST.STORE.outside(self.cfg, self.s.doc["id"]) or {}).get("path", "")

    def rebuild(self, refit: bool = False) -> None:
        if not self.has_engine or not (self.part["features"] or (self.part.get("weld") or {}).get("members")):      # una pieza vacía no necesita motor: no se arranca
            self.s.result = self.s.shown = None
            self.s.error, self.s.stale = "", False
            self._show(refit)
            return
        def go():
            """Un cuerpo importado que se ha perdido o dañado se vuelve a poner solo, si está en el archivo de fuera o en el original."""
            self.s.rebuild()
            if not any(f["code"] == "lost" for f in self.s.failed) or not (self.s.files and IM.lost(self.part, self.s.files)):
                return 0
            n = IM.mend(self.engine, self.part, self.s.files, self._outside(), cancel=self.cancel)
            if n:
                self._last = None                            # su archivo se llama de otra forma: hay que guardarlo
                self.s.rebuild()
            return n

        def end(n, err):
            self._show(refit)
            if err:
                self.ui.say(claro(err))
            elif n:
                self._save.start(1500)
                self.ui.say(tr("Faltaba un cuerpo importado: se ha vuelto a poner desde su original") if n == 1 else
                            tr("Faltaban {} cuerpos importados: se han vuelto a poner desde su original").format(n))
            else:
                self._tell_fail()
        self.work(go, end)

    def look_threads(self) -> None:
        """¿Ha cambiado cómo se ven las roscas (aquí o en Ajustes)? Solo se recalcula si hay alguna modelada."""
        simple = FPR.threads() == "simple"
        self.ui.threads()
        if simple == self.s.simple or not self.isVisible():
            return
        if self.busy:                                        # cuando acabe lo que está haciendo
            QTimer.singleShot(200, self, self.look_threads)
            return
        self.s.simple = simple
        if self.has_engine and X.helices(self.part):
            self.work(self.s.rebuild, lambda _g, err: (self._show(), self.ui.say(claro(err)) if err else self._tell_fail()),
                      "Calculando…" if simple else "Calculando la hélice de las roscas…")
        else:
            self.changed.emit()

    def undo(self) -> None:
        self._step(self.s.undo, "Deshecho: ", "undo")

    def redo(self) -> None:
        self._step(self.s.redo, "Rehecho: ", "redo")

    def _step(self, fn, text: str, way: str) -> None:
        if self.v.cancel():                                  # antes, lo que está a medias
            return
        if self.tool in MC.TOOLS and not MC.still(self.mv):
            self.use_move(MC.fresh(self.mv["body"]))
            return
        if not (self.s._undo if way == "undo" else self.s._redo):    # recién abierta: sigue el historial por acciones
            if (self.inside or not (HL.module_undo if way == "undo" else HL.module_redo)("forms", False)) and not self.busy:
                self.ui.say("No hay nada que deshacer" if way == "undo" else "No hay nada que rehacer")
            return

        def end(name, err):
            if name:
                self._show()
                self._touched(name, way)
                self.ui.say(tr(text) + tr(name))
            elif err:
                self.ui.say(claro(err))
        self.work(fn, end)

    # ------------------------------------------------------------------ herramientas
    def set_tool(self, tool: str) -> None:
        if tool in JW.TOOLS and not self.is_jewel():
            self.ui.say("Eso es para una joya: ábrela en Joyería y elige «Diseño libre»")
            self.ui._tool(self.tool)
            return
        if self.jw and tool != self.tool and self.leave_jewel(tool):
            self.ui._tool(self.tool)
            return
        if not self.skt and (tool in SK.DRAWS or tool == SKN.TOOL) and not self._asking:      # se dibuja dentro de un croquis: antes, dónde
            return self.begin_sketch("" if tool == SKN.TOOL else tool)
        if tool == SKN.TOOL and self.skt:
            return self.ui.say("Ya estás en un croquis: sal de él para empezar otro")
        if tool != SKN.TOOL:
            was_asking, self.skn = self.skn, None
            if was_asking and not self.skt:
                QTimer.singleShot(0, self, lambda: self.tool != SKN.TOOL and self._show())      # los planos de la pieza vacía se quitan
        if self.skt:
            if tool == "dim":                                # con un croquis abierto, «D» es su cota
                return self.sketch_dim()
            if tool not in SK.KEEP and tool != "erase":
                self.finish_sketch(False)
        elif tool in SK.TOUCH:
            self.ui.say("Es para un croquis: ábrelo antes con doble clic en él, en el árbol o en la pieza")
            tool = "select"
        if tool == "vector":
            return self.bring_vector()
        if tool == "material":
            self.pick_material()
            tool = "select"
        if tool == "erase":
            if self.skt:
                return self.sketch_delete()
            return self.delete(self.sel or self.chosen_ops())
        if tool == "to_render":
            return self.to_render()
        if tool == "to_sculpt":
            return self.to_sculpt()
        if not self.has_engine and tool not in ("select", "dim", SCU.TOOL):
            self.ui.say(tr("Falta el motor de FORMS: aquí solo se puede mirar"))
            tool = "select"
        if tool == "project" and not (self.inside and self.v.around):
            self.ui.say("Es para copiar una arista de otra pieza: se usa al editar una dentro de un ensamblaje, con las demás a la vista")
            tool = "select"
        if tool in ("unfold", "flange", "bend", "thread", "laser") and not D.has_body(self.part):
            self.ui.say("Aún no hay nada que cortar: pon antes una cartela, una tapa o una placa" if tool == "laser" and self.part.get("weld") is not None else
                        "Haz antes la base: un dibujo y «Empujar» con el espesor de la chapa. O trae un STEP plegado")
            tool = "select"
        if tool == "hole" and (self.feature() or {}).get("type") == "hole":
            self.sel = ""                                      # la tarjeta es la del próximo, no la del que estaba elegido
            self.v.mark("")
        if tool.startswith("wl_") and self.part.get("weld") is None:
            tool = "select"
        self.started = self.started or tool != "select"      # al dibujar, el inicio se quita
        was, self.tool = self.tool, tool
        picked = [] if self.sel else list(dict.fromkeys(f["body"] for f in self.v.chosen_faces()))      # tocados a mano, no los del árbol
        if tool in MC.TOOLS:
            have = D.alive(self.part)
            home = self.mv["body"] if was in MC.TOOLS else self.sel if self.sel in have else (self.feature() or {}).get("body", "")
            on = [k for k in [*have[:len(have) == 1], home, *picked[:len(picked) == 1]] if k in have]
            left = was in MC.TOOLS and was != tool and not MC.still(self.mv)
            self.mv = self._mv_was = MC.fresh(on[0] if on else "")
            if left:
                self.ui.say("Sin aplicar: el cuerpo ha vuelto a su sitio")
        if tool in (*CC.TOOLS, *MC.TOOLS, "flange"):
            self.sel = ""
        if tool in CC.TOOLS and was not in CC.TOOLS:
            have = D.alive(self.part)
            self.mix = CC.fresh()
            for k in have if len(have) == 2 else picked:       # con dos está claro cuáles son; al revés, con ⇄
                self.mix = CC.pressed(self.mix, k)
        if tool in ("mass", "laser", SCU.TOOL):              # se mira la pieza entera, no una operación
            self.sel, self.group, self.picked, self.mass["write"] = "", "", [], False
            self.v.mark("")
        self.v.set_work("select" if tool in ("mass", "bucket", "laser", SCU.TOOL) else tool)
        if tool == SCU.TOOL:
            self.section_on()
        self.show_look()
        if tool == RC.TOOL:
            on = [f for f in self.v.chosen_faces() if f.get("ref")]
            self.sel, self.rel, self.trial, self.rel_at = "", RC.fresh(), None, 0
            if len(on) == 1:
                self.rel["spot"] = RC.spot(on[0], on[0]["center"])
        self.v.stamp = None
        if tool in GC.PUT:
            self.sel, self.gem, self.trial = "", GC.fresh(tool == "gem_one"), None
        elif tool == AX.TOOL:
            on = [f for f in self.v.chosen_faces() if f["kind"] == "plane" and f.get("ref")]
            self.sel, self.trial, self.aux = "", None, AX.fresh()
            if len(on) == 1:
                self.aux.update(on=[{"face": on[0]["ref"]}], say=["Cara"])
            self._show()
            self.preview()
        elif tool == SW.TOOL:
            self.begin_sweep()
        elif tool == LO.TOOL:
            self.begin_loft()
        elif tool == PT.TOOL:
            self.begin_split()
        elif tool == GA.TOOL:
            self.begin_gear()
        elif tool == FI.TOOL:
            self.begin_fit()
        elif tool in BE.TOOLS:
            self.begin_bend(tool)
        elif tool == TD.TOOL:
            self.begin_thread()
        elif tool in JW.TOOLS:
            self.begin_jewel(tool)
        elif tool in FR.TOOLS or was in FR.TOOLS:
            self.begin_free(tool) if tool in FR.TOOLS else self._show()
        elif was in (*GC.PUT, *JW.TOOLS, RC.TOOL, AX.TOOL, *SW.WAYS):
            self.trial = None
            self._show()
        if tool in CC.TOOLS:
            self.v.apart = False
            self.preview()
        elif was in CC.TOOLS or tool in MC.TOOLS or was in MC.TOOLS:
            if was in MC.TOOLS and tool not in MC.TOOLS and not MC.still(self.mv):
                self.ui.say("Sin aplicar: el cuerpo ha vuelto a su sitio")
            self.mix, self.trial = CC.fresh(), None
            self.mv = self.mv if tool in MC.TOOLS else MC.fresh()
            self._show()
        self.v.promise(None)
        self.v.setFocus()
        self.toolChanged.emit(tool)

    # --- cómo se mira (`forms.section`): no cambia la pieza
    @property
    def look_doc(self) -> dict:
        return self.s.doc

    def look(self, name: str, doc: dict) -> None:
        if self.busy:                                        # al acabar el cálculo se vería lo de antes
            self.show_look()
            return self.ui.say("Espera a que acabe el cálculo")
        if self.s.look(name, doc):
            self._touched(name)
        self.show_look()
        self.docChanged.emit() if hasattr(self, "docChanged") else None
        self.changed.emit()

    def solid_box(self):
        bs = [b["bbox"] for b in (self.s.shown or {}).get("bodies") or []]
        return np.array([np.min([b[0] for b in bs], axis=0), np.max([b[1] for b in bs], axis=0)], float) if bs else None

    def section_face(self):
        f = next((f for f in self.v.chosen_faces() if f["kind"] == "plane"), None)
        return (f["frame"]["o"], f["frame"]["n"]) if f else None

    # --- mover y girar un cuerpo
    def _vals(self) -> dict:
        try:
            return D.values(self.part, self.s.doc["params"])
        except PA.ParamError:
            return {}

    def body_box(self, k: str) -> np.ndarray | None:
        return next((np.array(b["bbox"], float) for b in (self.s.shown or {}).get("bodies") or [] if b["id"] == k), None)

    def _center(self):
        b = self.body_box(self.mv["body"])
        return np.zeros(3) if b is None or self.mv["center"] == "origin" else b.mean(axis=0)

    def use_move(self, m: dict) -> None:
        self.mv = self._mv_was = m
        self.v._drag = None                                  # lo que se escriba ahora ya no corrige el arrastre de antes
        self._place()

    def _place(self) -> None:
        """Enseña el cuerpo donde quedaría. No hace falta el motor: solo cambia de sitio."""
        self.v.hold(self.mv["body"], MC.matrix(self.tool, self.mv, self._center(), self._vals()) if self.mv["body"] else None, self._center())
        self.changed.emit()

    def move_bad(self) -> str:
        """Por qué no se puede aplicar, o «»."""
        return MC.why(self.tool, self.mv, self._center(), self._vals())

    def _dragged(self, d: dict) -> None:
        if not d["again"]:
            self._mv_was = self.mv
        if self.tool == "rotate":
            self.mv = MC.turned(self._mv_was, d["axes"][0], float(d["amount"]), self._vals())
        else:
            self.mv = MC.moved(self._mv_was, d["axes"], d["amount"] if d["exact"] else np.round(d["amount"], 4), self._vals())
            for i in d["snapped"]:                             # la malla redondea; pegado es pegado
                self.mv["by"][i] = self._stuck(i, self.mv["by"][i])
        self._place()

    def _stuck(self, i: int, v: float) -> float:
        """La distancia exacta que pega un lado o el centro con otro cuerpo o con el suelo, si `v` ya casi lo hace."""
        def three(b):
            return b[0][i], b[1][i], (b[0][i] + b[1][i]) / 2
        own = self.body_box(self.mv["body"])
        to = [t for k in D.alive(self.part) if k != self.mv["body"] for t in three(self.body_box(k))] + [0.0] * (i == 2)
        best = min((t - o for t in to for o in three(own)), key=lambda x: abs(x - v), default=v) if own is not None else v
        return round(float(best), 9) + 0.0 if abs(best - v) < 2e-3 else v

    def _move(self, t: str) -> None:
        bad = self.move_bad()
        if bad:
            raise ValueError(bad)
        f = MC.step(t, copy.deepcopy(self.mv), self._center())
        kind = f.pop("type")
        self.mv = MC.fresh(self.mv["body"])
        self.change(D.NAMES[t], lambda p: D.add(p, kind, **f), then=lambda: self.set_tool("select"))

    def use_mix(self, op: str, m: dict) -> None:
        self.mix = m
        self.preview()

    def preview(self) -> None:
        """Prueba la combinación elegida y la enseña; la receta no cambia hasta «Aplicar»."""
        if self.tool in GC.PUT:
            return self._try_gems()
        if self.tool in JW.TOOLS:
            return self._try_jewel()
        if self.tool == RC.TOOL:
            return self._try_relief()
        if self.tool == AX.TOOL:
            return self._try_aux()
        if self.tool == SW.TOOL:
            return self._try_sweep()
        if self.tool == LO.TOOL:
            return self._try_loft()
        if self.tool == PT.TOOL:
            return self._try_split()
        if self.tool == GA.TOOL:
            return self._try_gear()
        if self.tool == FI.TOOL:
            return self._try_fit()
        if self.tool in BE.TOOLS:
            return self._try_bend()
        if self.tool == TD.TOOL:
            return self._try_thread()
        op, m = self.tool, self.mix
        if op not in CC.TOOLS:
            return
        if self.busy:                                        # al acabar lo de ahora
            QTimer.singleShot(100, self, self.preview)
            return
        if self.trial and self.trial["asked"] == (op, m):
            return
        self.trial = None
        if not (m["target"] and m["tools"]):
            self._show()
            return

        def end(r, err):
            if (self.tool, self.mix) != (op, m):               # ha cambiado mientras tanto
                self.preview()
                return
            if r:
                self.trial = {**r, "asked": (op, m), "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(lambda p: D.add(p, "combine", op=op, **m)), end)

    # --- engastar gemas
    def _other_gems(self) -> list[dict]:
        return GC.shown(self.part, self.s.doc["params"], self.s.shown)

    def use_gems(self, m: dict) -> None:
        """Lo elegido en la tarjeta de engastar, o la cara tocada: se prueba, sin cambiar la receta."""
        self.gem, self.trial = m, None
        self.preview()

    def _try_gems(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m = self.gem
        if self.trial and self.trial["asked"] == m or not m["spot"]:
            return self.changed.emit()
        ask = GC.op(m, self._other_gems())

        def end(r, err):
            if self.tool not in GC.PUT:
                return
            if self.gem != m:                                  # ha cambiado mientras tanto
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(lambda p: D.add(p, "gems", **ask)), end)
        self.changed.emit()

    def trial_bad(self) -> str:
        """Por qué no sale lo que se está probando, o «»."""
        return next((f["message"] for f in self.trial["failed"] if f["feature"] == self.trial["trial"]), "") if self.trial else ""

    def _combine(self, op: str) -> None:
        m = copy.deepcopy(self.mix)
        if not (m["target"] and m["tools"]):
            raise ValueError("Elige antes la pieza y la herramienta")
        if self.trial_bad():
            raise ValueError(self.trial_bad())
        self.change(D.COMBINE[op], lambda p: D.add(p, "combine", op=op, **m), then=lambda: self.set_tool("select"))

    def value(self, key: str):
        """Lo escrito en la barra de contexto: un número, o una cuenta con los parámetros. `ValueError` si no vale."""
        return self.read(self.opts[key])

    def read(self, text: str):
        text = str(text).strip()
        for unit in ("mm", "°"):
            text = text.removesuffix(unit).strip()
        v = DR.number(text)
        if v is not None:
            return v
        expr = text.replace(",", ".")
        try:
            PA.number(expr, D.values(self.part, self.s.doc["params"]))
        except PA.ParamError as e:
            raise ValueError(f"«{text}» no vale: {claro(e)}" if str(text).strip() else "Falta una medida: escríbela antes") from None
        return expr

    def _did(self, kind: str, d) -> None:
        """Un gesto acabado en el lienzo."""
        try:
            if not self.ui.weld.did(kind, d):
                self._gesture(kind, d or {})
        except ValueError as e:
            self.ui.say(claro(e))

    def _gesture(self, kind: str, d) -> None:
        common = self.s.doc["params"]
        at = d.get("where") if isinstance(d, dict) else None
        if self.skt and isinstance(at, dict) and at.get("sketch"):      # su plano ya lo tiene el croquis abierto
            at = "XY"
        if kind == "sketch":
            self.put_on(at) if self.putting else self.enter_sketch(at)
        elif kind == "fold":
            self.ui.sheet.pick(d if isinstance(d, int) else 0)
        elif kind == "push":
            self.change("Empujar", lambda p: G.push(p, d["face"], d["d"], common) and None)
        elif kind == "pull":
            self.change("Empujar", lambda p: G.pull(p, d["sketch"], d["d"], d["pick"], self.opts["push.op"] == "new"))
        elif kind == "body" and self.tool in MC.TOOLS:
            if not MC.still(self.mv):
                raise ValueError("Aplica antes este movimiento (Intro), o déjalo (Esc)")
            self.use_move(MC.fresh(d["body"]))
        elif kind == "placed":
            self._dragged(d)
        elif kind == "place_back":
            if MC.still(self.mv):
                self.set_tool("select")
            else:
                self.use_move(MC.fresh(self.mv["body"]))
        elif kind == "body":
            self.use_mix(self.tool, CC.pressed(self.mix, d["body"]))
        elif kind == "aux":
            self.tap_aux(d["tap"])
        elif kind == "way":
            self.tap_thread(d or None) if self.tool == TD.TOOL else self.tap_bend(d or None) if self.tool in BE.TOOLS else self.tap_fit(d or None) if self.tool == FI.TOOL else self.tap_gear(d or None) if self.tool == GA.TOOL else self.tap_split(d or None) if self.tool == PT.TOOL else self.tap_loft(d or None) if self.tool == LO.TOOL else self.use_sweep(SW.tap(self.swp, d or None))
        elif kind == "aux_pick":
            self.select(d)
        elif kind == "rect":
            self._drawn("Rectángulo", lambda p: G.draw_rect(p, at, d["a"], d["b"]))
        elif kind == "circle":
            self._drawn("Círculo", lambda p: G.draw_circle(p, at, d["c"], d["r"]))
        elif kind == "polygon":
            self._drawn("Polígono", lambda p: G.draw_polygon(p, at, d["c"], d["corner"], d["sides"]))
        elif kind == "path":
            self._drawn("Líneas", lambda p: G.draw_path(p, at, d["points"], d["bends"], d["closed"]), d["closed"])
        elif kind == "project":
            flat = G.flat_edge(at["frame"], d["edge"], d["m"])
            ref = at.get("ref")
            self.change("Proyectar arista", lambda p: G.project_edge(p, at, flat, d["piece"]), then=lambda: self.v.keep_onto(ref))
        elif kind == "hole":
            dia, depth = self.value("hole.d"), self.value("hole.depth") if self.opts["hole.depth"] else None
            self.change("Agujero", lambda p: G.drill(p, at, d["c"], dia, depth, **self.hole))
        elif kind == "slot":
            w, depth = self.value("slot.w"), self.value("slot.depth") if self.opts["slot.depth"] else None
            self.change("Ranura", lambda p: G.groove(p, at, d["a"], d["b"], w, depth))
        elif kind == "relief":
            self.use_relief({**self.rel, "spot": RC.spot(d["face"], d["p"]), "center": self.rel["center"], "move": [0.0, 0.0]})
        elif kind == "jewel":
            self.tap_jewel(d)
        elif kind == "gem":
            self.use_gems({**self.gem, "spot": GC.spot(d["face"], d["p"])})
        elif kind in GC.TOOLS:
            if not d:
                raise ValueError(GC.OURS)
            if kind == "gem_off":
                self.delete(d)
            else:
                self.set_tool("select")
                self.select(d)
                self.ui.focus_value()
        elif kind == "revolve":
            ax, ang, op = self.opts["revolve.axis"], self.value("revolve.angle"), self.opts["revolve.op"]
            if ax == "line":
                sk = D.get(self.part, d["sketch"])["sketch"]
                free = [e["id"] for e in sk["entities"] if e["type"] == "line" and e["id"] not in d["region"]["ids"]]
                if len(free) != 1:
                    raise ValueError("El croquis no tiene una línea suelta que haga de eje" if not free
                                     else "El croquis tiene varias líneas sueltas: no se sabe cuál es el eje")
                ax = free[0]
            ax = {"helper": ax[4:]} if ax.startswith("aux:") else ax
            self.change("Revolución", lambda p: G.spin(p, d["sketch"], ax, ang, op, d["pick"]))
        elif kind == "enter":
            if self.skt:
                return self.finish_sketch() and None
            if self.putting:
                return self.make_put() and None
            key = {"fillet": "fillet.r", "chamfer": "chamfer.d", "shell": "shell.t", "skim": "skim.d"}.get(self.tool)
            if d and key:
                self.set_opt(key, d)
            if self.tool == "flange" and d:                    # escribir y pulsar Intro es el largo; otro Intro la hace
                self.ui.flange._type("flange.l", str(d))
                return
            self.apply()

    def _drawn(self, name: str, fn, closed: bool = True) -> None:
        """Lo que se acaba de dibujar: de la pieza, o auxiliar (`draw.as`). Con un croquis abierto, va dentro de él; si no, es uno nuevo y se queda abierto."""
        aux = self.opts["draw.as"] == "aux"
        if self.skt:
            return self.sketch_draw(name, fn, aux)

        def go(p):
            fid = fn(p)
            if aux:
                AX.flip(D.get(p, fid)["sketch"])
            return fid
        self.change(name + (" auxiliar" if aux else ""), go, then=lambda: (self.open_sketch(self.sel), self._now_push() if closed and not aux else None))

    def flip_lines(self) -> bool:
        """Tecla Q: lo que se dibuja, o el croquis elegido, pasa a auxiliar o vuelve. False = no hay nada que cambiar."""
        f = self.feature()
        if self.skt and self.tool == "select":
            return self.sketch_aux()
        if self.tool in ("line", "rect", "circle", "arc", "polygon"):
            self.set_opt("draw.as", "part" if self.opts["draw.as"] == "aux" else "aux")
        elif self.tool == "select" and f and f["type"] == "sketch":
            if any(g.get("sketch") == f["id"] for g in self.part["features"]) and not AX.only_lines(f):
                self.ui.say("Ese croquis ya hace volumen: sus líneas no pueden ser auxiliares")
            else:
                self.change("De la pieza o auxiliar", lambda p: AX.flip(D.get(p, f["id"])["sketch"]) and None)
        else:
            return False
        return True

    def _now_push(self) -> None:
        self.ui.say(tr("Empújalo (P) para darle volumen"))

    def set_opt(self, key: str, value) -> None:
        self.opts[key] = str(value)
        if key == "circle.by":
            self.v.by_radius = value == "r"
            FPR.set_by_radius(self.v.by_radius)
        if key == "polygon.sides":
            n = DR.number(self.opts[key])
            self.v.sides = int(n) if n and 3 <= n <= 100 else self.v.sides
        self.ui.options()
        if key.startswith("hole.") and self.tool == "hole":
            self.changed.emit()                                # la tarjeta del próximo agujero dice lo mismo

    def next_hole(self) -> dict:
        """El agujero que pondrá la herramienta, con lo escrito en su tarjeta o en la barra."""
        def read(key):
            try:
                return self.value(key) if self.opts[key].strip() else None
            except ValueError:
                return None
        return {"diameter": read("hole.d") or 6.0, "depth": read("hole.depth"), **self.hole}

    def use_hole(self, h: dict, fid: str = "") -> None:
        """Lo elegido en la tarjeta: para la operación `fid`, y con la herramienta en la mano, también para los siguientes."""
        from forms_panels import written
        if self.tool == "hole" or not fid:
            self.hole = {k: h.get(k) for k in ("thread", "head", "insert")}
            self.opts["hole.d"], self.opts["hole.depth"] = written(h["diameter"]), written(h["depth"])
        if fid:
            self.change("Agujero", lambda p: D.get(p, fid).update(copy.deepcopy(h)), typed=True)
        else:
            self.changed.emit()
        self.ui.options()

    def apply(self) -> None:
        """«Aplicar» de la barra de contexto, o Intro."""
        try:
            self._apply(self.tool)
        except ValueError as e:
            self.ui.say(claro(e))

    def _apply(self, t: str) -> None:
        faces, edges = self.v.chosen_faces(), self.v.chosen_edges()
        if t == AX.TOOL:
            self.make_aux()
        elif t == SW.TOOL:
            self.make_sweep()
        elif t == LO.TOOL:
            self.make_loft()
        elif t == PT.TOOL:
            self.make_split()
        elif t == GA.TOOL:
            self.make_gear()
        elif t == FI.TOOL:
            self.make_fit()
        elif t in BE.TOOLS:
            self.make_bend()
        elif t == TD.TOOL:
            self.make_thread()
        elif t in JW.TOOLS:
            self.jewel_done()
        elif t == RC.TOOL:
            self.put_relief()
        elif t in GC.PUT:
            if not self.gem["spot"]:
                raise ValueError(GC.HINT[t])
            if self.trial is None or self.trial_bad():
                raise ValueError(self.trial_bad() or "Espera un momento: aún está calculando")
            m = GC.op(self.gem, self._other_gems())
            self.change("Engastar gemas", lambda p: D.add(p, "gems", **m), then=lambda: self.set_tool("select"))
        elif t in CC.TOOLS:
            self._combine(t)
        elif t in MC.TOOLS:
            self._move(t)
        elif t == "flange":
            self.ui.flange.apply()
        elif t in ("fillet", "chamfer"):
            v = self.value("fillet.r" if t == "fillet" else "chamfer.d")
            if not edges:
                raise ValueError("Toca antes las aristas")
            self.change("Redondeo" if t == "fillet" else "Chaflán", lambda p: (G.round_edges if t == "fillet" else G.bevel)(p, edges, v))
        elif t == "shell":
            v = self.value("shell.t")
            if not D.has_body(self.part):
                raise ValueError("Aún no hay pieza que vaciar")
            self.change("Vaciar", lambda p: G.hollow(p, faces, v))
        elif t == "skim":
            v = self.value("skim.d")
            if len(faces) != 1:
                raise ValueError("Toca antes la cara que se deja lisa")
            self.change("Refrentar", lambda p: G.skim(p, faces[0], v), then=lambda: self.set_tool("select"))
        elif t in ("linear", "circular", "mirror"):
            self._repeat(t, faces, edges)

    def _repeat(self, t: str, faces: list, edges: list) -> None:
        if not D.has_body(self.part):
            raise ValueError("Aún no hay nada que repetir")
        of = "body"
        if self.opts["what"] == "op":
            f = next((f for f in self.part["features"] if f["id"] == self.sel), None)
            if f is None or f["type"] not in D.REPEATS:
                raise ValueError("Elige en el árbol la operación que se repite (un agujero, una ranura…), o «Toda la pieza»")
            of = [self.sel]
        have, which = D.alive(self.part), {}
        if of == "body" and len(have) > 1:                   # varios cuerpos: el elegido en el árbol o el tocado
            k = self.sel if self.sel in have else next((x["body"] for x in [*faces, *edges]), "")
            if not k:
                raise ValueError("Hay varios cuerpos: elige en el árbol el que se repite, o toca una cara suya")
            which = {"body": k}

        def way(v):
            if v.startswith("aux:"):
                h = self.aux_now(v[4:])
                if h is None:
                    raise ValueError("Ese auxiliar ya no está")
                return {"helper": v[4:], "d": list(h["n"])}
            if v != "edge":
                return v
            if t == "circular" and len(faces) == 1 and faces[0].get("axis"):
                return {"face": faces[0]["ref"], "d": faces[0]["axis"]}
            if len(edges) != 1:
                raise ValueError("Toca antes una arista recta" + (" o un cilindro" if t == "circular" else ""))
            return G.along(edges[0])
        if t == "linear":
            d = {"dir": way(self.opts["linear.dir"]), "step": self.value("linear.step"), "count": self.value("linear.count")}
            if self.opts["linear.dir2"]:
                d.update(dir2=way(self.opts["linear.dir2"]), step2=self.value("linear.step2"), count2=self.value("linear.count2"))
        elif t == "circular":
            d = {"axis": way(self.opts["circular.axis"]), "count": self.value("circular.count"), "angle": self.value("circular.angle")}
        else:
            pl = self.opts["mirror.plane"]
            if pl.startswith("aux:"):
                pl = {"helper": pl[4:]}
            if pl == "face":
                if len(faces) != 1 or faces[0]["kind"] != "plane" or not faces[0].get("ref"):
                    raise ValueError("Toca antes una cara plana")
                pl = {"face": faces[0]["ref"]}
            d = {"plane": pl, "offset": self.value("mirror.offset")}
        self.change(D.NAMES[t], lambda p: D.add(p, t, of=of, **which, **d))

    # ------------------------------------------------------------------ operaciones del árbol
    def select(self, fid: str) -> None:
        if self.skt:
            if fid == self.skt["fid"]:
                return
            self.finish_sketch()
        self.sel, self.group, self.picked = fid, "", []
        self.v.mark(fid)
        self.changed.emit()

    def select_many(self, fids: list) -> None:
        """Varias operaciones del árbol a la vez: para agruparlas o darles color."""
        self.finish_sketch()
        self.sel, self.group, self.picked = "", "", list(fids)
        self.v.mark(fids)
        self.changed.emit()

    def select_group(self, gid: str) -> None:
        self.finish_sketch()
        self.sel, self.group, self.picked = "", gid, []
        self.v.mark(self.chosen_ops())
        if CO.get_group(self.part, gid)["color"]:
            self.v.hush()                                    # se ve su color, con su rótulo
        self.changed.emit()

    def chosen_ops(self) -> list[str]:
        """Las operaciones elegidas en el árbol: una, varias o las de un grupo."""
        return CO.get_group(self.part, self.group)["ops"] if self.group else self.picked or [self.sel] * bool(self.sel)

    def feature(self) -> dict | None:
        return next((f for f in self.part["features"] if f["id"] == self.sel), None)

    @staticmethod
    def _put(fid: str, key: str, value):
        """`fn(pieza)` que pone una medida de una operación. `key` = su clave, «dim:<id>» (cota de un croquis) o «pt:<id>:<0|1>»."""
        def go(p):
            f = D.get(p, fid)
            if key.startswith("dim:"):
                next(d for d in f["sketch"]["dims"] if d["id"] == key[4:])["value"] = value
            elif key.startswith("place:"):
                f["place"][key[6:]] = value
            elif key.startswith(("by:", "about:")):
                name_, k = key.split(":")
                f[name_][int(k)] = value
            elif key.startswith("pt:"):
                _, i, k = key.split(":")
                x = PA.number(value, D.values(p))
                next(e for e in f["sketch"]["entities"] if e["id"] == i)["p"][int(k)] = x
                c = next((c for c in f["sketch"]["constraints"] if c["type"] == "fixed" and c["of"] == [i]), None)
                if c is not None:                              # una cuenta se guarda: el punto la sigue si cambian sus parámetros
                    at = {n: a for n, a in (c.get("at") or {}).items() if n != k} | ({k: [value, x]} if isinstance(value, str) else {})
                    c.update(at=at) if at else c.pop("at", None)
            elif value is None and key != "depth":
                f.pop(key, None)
            else:
                f[key] = value
        return go

    def set_value(self, fid: str, key: str, value, name: str = "") -> None:
        """Una medida de una operación."""
        if self.skt and fid == self.skt["fid"] and key.startswith("dim:"):
            return self.sketch_value(key[4:], value)
        self.change(name or "Cambiar una medida", self._put(fid, key, value), typed=True)

    def type_ahead(self, fid: str, key: str, text: str) -> None:
        """Lo que lleva escrito de una medida, tecla a tecla."""
        try:
            fn = self._put(fid, key, self.read(text))
        except ValueError:
            fn = None
        self.typing(fid, fn)

    def type_value(self, fid: str, key: str, text: str) -> bool:
        try:
            v = self.read(text)
        except ValueError as e:
            self.ui.say(claro(e))
            return False
        self.set_value(fid, key, v)
        return True

    def toggle_off(self, fid: str) -> None:
        if D.get(self.part, fid).get("off") and D.get(self.part, fid).get("original"):       # saldría dos veces, una encima de otra
            self.ui.say(tr("Es la pieza tal como se trajo. Para volver a ella: Quitar lo reconocido"))
            return
        def go(p):
            f = D.get(p, fid)
            if f.pop("off", None) is None:
                f["off"] = True
        self.change("Activar o desactivar", go)

    def rename_op(self, fid: str) -> None:
        f = D.get(self.part, fid)
        n = self._name(tr("Nombre de la operación:"), f.get("name") or tr(D.NAMES[f["type"]]))
        if n:
            self.change("Cambiar el nombre", lambda p: D.get(p, fid).update(name=n[:80]))

    def dependents(self, fid: str) -> list[str]:
        """Todo lo que se apoya en una operación, también lo de lo suyo."""
        out, todo = [], [fid]
        while todo:
            for k in D.uses(self.part, todo.pop()):
                if D.get(self.part, k)["type"] == "helper" and self.aux_now(k):
                    continue                                   # un auxiliar se queda donde estaba, con lo que cuelga de él
                if k not in out and k != fid:
                    out.append(k)
                    todo.append(k)
        return out

    def delete(self, fid) -> None:
        """Borra una operación, o varias (las elegidas, o las de un grupo), con lo que se apoya en ellas."""
        if self.skt and fid == self.skt["fid"]:
            return self.sketch_delete()
        if self.ui.weld.on and self.ui.weld.delete():
            return
        if not fid:
            self.ui.say(tr("Elige en el árbol la operación que quieres borrar"))
            return
        mine = [fid] if isinstance(fid, str) else list(fid)
        more = [k for k in dict.fromkeys(k for f in mine for k in self.dependents(f)) if k not in mine]
        if len(mine) > 1 and not more and not self._ask(tr("Se borran {} operaciones. ¿Seguir?").format(len(mine))):
            return
        if more and not self._ask(tr("Se apoyan en ella y se borrarán también: ") + ", ".join(self.op_name(k) for k in more) + ". " + tr("¿Seguir?")):
            return
        gone = {*mine, *more}

        def go(p):
            p["features"] = [f for f in p["features"] if f["id"] not in gone]
        had = dict((self.s.result or {}).get("helpers") or {})

        def told():
            for k in self.newly_lost(had)[:1]:
                self.select(k)
                self.ui.say(AX.lost_title(self, D.get(self.part, k)))
        self.change("Borrar", go, then=told)

    def op_name(self, fid: str) -> str:
        if self.ui.weld.on and not any(f["id"] == fid for f in self.part["features"]):
            return self.ui.weld.name_of(fid)
        f = D.get(self.part, fid)
        same = [g["id"] for g in self.part["features"] if g["type"] == f["type"] and g.get("what") == f.get("what")]
        if f["type"] == "helper" and not f.get("name"):
            return f"{tr(AX.HE.KINDS[f['what']])} {same.index(fid) + 1}"
        if f["type"] == "relief" and not f.get("name"):
            return f"{tr('Grabado' if f.get('deep', True) else 'Relieve')} {same.index(fid) + 1} · {RC.name_of(f)}"
        if f["type"] == "gear" and not f.get("name"):
            return f"{tr(GA.name_of(f))} {1 + sum(GA.name_of(D.get(self.part, k)) == GA.name_of(f) for k in same[:same.index(fid)])}"
        return f.get("name") or f"{tr(D.COMBINE.get(f.get('op'), '') or D.NAMES[f['type']])} {same.index(fid) + 1}"

    def set_param(self, name: str, text: str, old: str = "") -> bool:
        try:
            v = self.read(text) if text.strip() else None
            if v is None:
                raise ValueError("Falta el valor")
            D.set_param({"params": dict(self.part["params"])}, name, v)
        except ValueError as e:
            self.ui.say(claro(e))
            return False
        self.change("Parámetro", lambda p: D.set_param(p, name, v), typed=True)
        return True

    def set_limits(self, name: str, lo: str, hi: str) -> bool:
        return LIM.limits(self, name, lo, hi)

    def _color(self, now: str) -> str:
        return CUI.ask_color(self, now)

    def _choose(self, title: str, text: str, yes: str) -> bool:
        return CUI.choose(self, title, text, yes)

    # --- de qué está hecha
    def materials(self):
        """La biblioteca de materiales, la misma de RENDER."""
        from render3d import materials as MT
        return MT.Library(self.cfg)

    def chosen_bodies(self) -> list[str]:
        """Los cuerpos, trozos o placas de lo que está elegido."""
        have = [b["id"] for b in (self.s.shown or {}).get("bodies") or []]
        got = {x.get("body") for x in (*self.v.chosen_faces(), *self.v.chosen_edges())}
        if self.ui.weld.on and not got:
            got = self.ui.weld.chosen_ids()
        return [k for k in have if k in got]

    def material_names(self, bodies=None) -> list[str]:
        from forms import mass as MA
        return FMT.used(self.part) if bodies is None else list(dict.fromkeys(MA.body_material(self.part, k) for k in bodies))

    def say_bodies(self, bodies=None) -> str:
        w = self.part.get("weld")
        if w:
            ids = None if bodies is None else set(bodies)
            n = lambda xs: sum(ids is None or x["id"] in ids for x in xs)  # noqa: E731
            much = [(n(w["members"]), "trozo", "trozos")] + [(n([g for g in w["plates"] if g["type"] == k]), a, b) for k, a, b in
                                                              (("gusset", "cartela", "cartelas"), ("foot", "pie", "pies"), ("cap", "tapa", "tapas"), ("side", "placa", "placas"))]
            return tr(", ".join(f"{k} {a if k == 1 else b}" for k, a, b in much if k) + ".")
        k = len(self.s.shown["bodies"] if bodies is None else bodies)
        return tr("{} cuerpos.").format(k) if k != 1 else self.op_name(bodies[0]) + "." if bodies else ""

    def use_all(self, on: bool) -> None:
        self.mat_all = on
        self.ui._fill_props()

    def _materials_dialog(self, now: str, act: str = "", some: str = "", whole: bool = True):
        import forms_materials_ui as MU
        return MU.MaterialsDialog(self, self.cfg, now, act, some, whole)

    def pick_material(self, only=None) -> None:
        """Busca un material y lo pone a toda la pieza o a lo elegido (`only` = a esos cuerpos)."""
        if not (self.s.shown or {}).get("body"):
            self.ui.say(tr("Dibuja antes algo: la pieza está vacía"))
            return
        some = only or self.chosen_bodies()
        some = some if len(self.s.shown["bodies"]) > 1 else []
        bodies = None if not some or not only and self.mat_all else some
        names = self.material_names(bodies)
        d = self._materials_dialog(names[0] if len(names) == 1 else "", some=self.say_bodies(some) if some else "", whole=bodies is None)
        if d.exec() == QDialog.Accepted and d.chosen:
            self.set_material(d.chosen, None if d.whole else some)
        else:
            self.ui.sync()                                   # puede haber cambiado la densidad de uno tuyo

    def set_material(self, m: dict | None, bodies=None) -> None:
        self.keep("Material " + m["name"] if m else "Quitar el material", lambda p: FMT.put(p, m, bodies))
        self._show()

    def show_materials(self, on: bool) -> None:
        self.materials_on = on
        self.ui.show_skins(on)
        self._show()

    def _skins(self) -> dict:
        """Cómo se ve cada cuerpo con «Ver materiales»; lo que no lleva material, de su color."""
        if not self.materials_on or not self.s.shown:
            return {}
        lib = self.materials()
        by = {b["id"]: self.material_names([b["id"]])[0] for b in self.s.shown.get("bodies") or []}
        looks = {n: FMT.skin(lib, self.part, n) for n in dict.fromkeys(by.values()) if n}
        return {k: looks[n] for k, n in by.items() if looks.get(n)}

    def set_color(self, color: str) -> None:
        """El color de la pieza entera."""
        if self.keep("Color de la pieza", lambda p: p.update(color=color)):
            self.repaint()

    # ------------------------------------------------------------------ traer
    def import_dialog(self) -> None:
        p = self._open_path(tr("Importar una pieza"), f"{IM.programs()} ({IM.masks()})")
        if p:
            self.import_file(p)

    def import_file(self, path: str) -> bool:
        if not self.has_engine:
            self.ui.say(tr("Falta el motor de FORMS: no se puede importar"))
            return False

        def end(r, err):
            if err is not None:
                if getattr(err, "code", "") != "cancelled":
                    self._warn(tr("No se ha podido importar «{}».").format(os.path.basename(path)) + "\n" + cap(claro(err)))
                return
            if not r["bodies"]:
                self._warn(tr("El archivo no trae ningún sólido ni ninguna cara."))
                return
            got = self._choose_body(r)
            if got is None:
                return
            i, op, ref = got
            new = self.fresh and not self.part["features"]

            def named():                                     # cuando ya está dentro: si se cancela, el documento sigue como estaba
                if new:
                    self.s.doc["name"] = self.part["name"] = os.path.splitext(os.path.basename(path))[0][:80]
                    self.docChanged.emit()
                self._offer_recognize()
            self.change("Importar", lambda p: IM.bring(p, r, i, self.s.files, op, ref), refit=True, then=named, text="Poniendo el cuerpo en la pieza…")
        return self.work(lambda: IM.look(self.engine, path, self.bg.progress, self.cancel), end, "Leyendo el archivo…")

    # --- reconocer operaciones (D-530)
    def _offer_recognize(self) -> None:
        """Al traer una pieza con detalles: se pregunta una vez. Decir que no la deja como vino, y se puede pedir después."""
        fid = RZ.target(self.part)
        if not fid or self.s.failed:
            return
        box = []

        def end(_g, err):
            if err is None and box[0] and self._ask(tr("Esta pieza parece tener {}. ¿Lo pongo como operaciones, para poder cambiarlo?").format(box[0]) + "\n\n"
                                                    + tr(RZ.LEAD) + " " + tr("Se puede deshacer, y también pedirlo después.")):
                self.recognize()
        self.work(lambda: box.append(RZ.scan(self.engine, self.part, fid, self.s.files, self.cancel)), end, "Mirando la pieza…")

    def recognize(self) -> bool:
        """Los detalles de la pieza traída, como operaciones. Si no sale la misma pieza, no se cambia nada."""
        fid = RZ.target(self.part)
        if not fid:
            imp = next((f for f in reversed(self.part["features"]) if f["type"] == "import"), None)
            self.ui.say(tr(RZ.can(self.part, imp["id"]) if imp else "Trae antes una pieza de otro programa: Importar"))
            return False
        return self._recognized("Reconocer operaciones", lambda: RZ.propose(self.engine, self.part, fid, self.s.files, (), self.bg.progress, self.cancel, self.s.doc.get("params")), "Buscando las operaciones…")

    def _recognized(self, name: str, make, text: str, say: str = "") -> bool:
        box = {}

        def go():
            box.update(make())
            if box["part"] is not None:
                self.s.change(name, lambda p: (p.clear(), p.update(box["part"])), self.bg.progress, self.cancel)

        def end(_g, err):
            if err is not None:
                if getattr(err, "code", "") != "cancelled":
                    self._warn(claro(err))
                return
            if box["part"] is None:
                self.ui.say(" ".join(tr(t) for t in ("No hay operaciones que reconocer: la pieza se queda como forma.", RZ.left(box)) if t))
                return
            self.sel = ""
            self._show()
            self._touched(name)
            self.ui.say(say or tr("Reconocidos:") + " " + " ".join(t for t in (RZ.say(box["ops"]) + ".", RZ.left(box)) if t))
        return self.work(go, end, text)

    def _keep_edits(self) -> bool:
        return not RZ.touched(self.part) or self._ask(tr("Has cambiado alguna de las operaciones reconocidas y eso se perderá. ¿Seguir? (Ctrl+Z lo devuelve)"))

    def unrecognize(self, one: str = "") -> bool:
        """Quita lo reconocido: todo, y la pieza queda tal como se trajo, o solo `one`, que vuelve a ser forma."""
        fid = RZ.found(self.part)
        if not fid:
            self.ui.say(tr("Esta pieza no tiene operaciones reconocidas"))
            return False
        if RZ.later(self.part, fid):
            self._warn(tr("Has hecho operaciones encima de las reconocidas. Quítalas antes, o vuelve atrás con Ctrl+Z."))
            return False
        if not self._keep_edits():
            return False
        if one:
            return self._recognized("Devolver a la forma", lambda: RZ.undo_one(self.engine, self.part, one, self.s.files, self.bg.progress, self.cancel, self.s.doc.get("params"), self._outside()),
                                    "Dejando esa parte como venía…", tr("Cada una, en su sitio y sin repetir" if RZ.is_repeat(D.get(self.part, one)) else "Vuelve a ser parte de la forma"))
        self.sel = ""
        return self.change("Quitar lo reconocido", lambda p: RZ.undo(p, fid), text="Volviendo a la pieza como se trajo…",
                           then=lambda: IM.lost(self.part, self.s.files) and self.rebuild())      # su cuerpo guardado ya no está: se recupera

    def refresh_import(self, fid: str) -> None:
        """Lleva un cuerpo importado a como está ahora su original."""
        if D.get(self.part, fid).get("original"):
            self._warn(tr("Quita antes las operaciones reconocidas: están hechas sobre la pieza de antes. Después se pueden volver a reconocer."))
            return
        box = {}

        def go():
            new, rep = IM.refresh(self.engine, self.part, fid, self.s.files, progress=self.bg.progress, cancel=self.cancel)
            box.update(rep)
            self.s.change("Actualizar desde el original", lambda p: (p.clear(), p.update(new)), self.bg.progress, self.cancel)

        def end(_g, err):
            if err is not None:
                if getattr(err, "code", "") != "cancelled":
                    self._warn(claro(err))
                return
            self._show()
            self._touched("Actualizar desde el original")
            self.ui.say(tr("Actualizado: {same} caras siguen siendo las mismas, {new} nuevas y {gone} ya no están").format(**box))
        self.work(go, end, "Leyendo el original…")

    def bring_vector(self) -> None:
        p = self._open_path(tr("Un dibujo de VECTOR o un SVG"), "Dibujos (*.pfvector *.svg)")
        if p:
            self.import_drawing(p)

    def import_drawing(self, path: str) -> None:
        face = next(iter(self.v.chosen_faces()), None)
        where = {"face": face["ref"]} if face and face["kind"] == "plane" and face.get("ref") else "XY"
        self.change("Croquis de VECTOR", lambda p: SR.from_file(p, path, plane=where), refit=not D.has_body(self.part), then=self._now_push)

    def open_drawing(self, path: str, layer: str, name: str = "") -> bool:
        """Una capa técnica de VECTOR, en una pieza nueva y lista para empujar. Si la pieza abierta ya la tiene, se queda en ella y la pone al día."""
        if self.why:
            self.ui.cover_show(os.path.basename(path))
            return False
        if self.busy:
            self.ui.say(tr("Espera un momento: aún está calculando"))
            return False
        if not self.leave_assembly():
            return False
        src = next((s for s in self.part["sources"] if s.get("layer") == layer and os.path.normcase(s["path"]) == os.path.normcase(os.path.abspath(path))), None)
        f = next((f for f in self.part["features"] if src and f.get("source") == src["id"]), None)
        if f is not None:
            self.set_tool("select")
            self.select(f["id"])
            if SR.state(src) == "modified":
                if SR.signature(f["sketch"]) != src["sig"] and not self._ask(
                        tr("Has cambiado este croquis en FORMS. Si lo pones al día con el dibujo de VECTOR, se pierde lo que cambiaste aquí. ¿Ponerlo al día?")):
                    return True
                self.refresh_source(f)
                self.ui.say(tr("Esta pieza ya tenía ese dibujo: se ha puesto al día. Ctrl+Z lo deja como estaba"))
            else:
                self.ui.say(tr("Esta pieza ya tiene ese dibujo, y está al día"))
            return True
        if not self._let_go():
            return False
        self._set_doc(D.new_form(name or tr("Pieza sin título")), True)
        self.start_over()

        def ready():
            self.set_tool("push")
            self._now_push()
        return self.change("Croquis de VECTOR", lambda p: SR.from_file(p, path, layer), refit=True, then=ready)

    def source_of(self, f: dict) -> tuple[dict | None, str]:
        """(de dónde viene, ok|modified|missing) de un croquis o un cuerpo traído."""
        src = next((s for s in self.part["sources"] if s["id"] == f.get("source")), None)
        return src, "" if src is None else (IM if f["type"] == "import" else SR).state(src)

    def refresh_source(self, f: dict) -> None:
        if f["type"] == "import":
            self.refresh_import(f["id"])
            return

        def go(p):
            new = SR.refresh(p, f["source"])
            p.clear()
            p.update(new)
        self.change("Actualizar desde el dibujo", go)

    # ------------------------------------------------------------------ sacar
    # --- sus archivos (`forms_files`)
    STORE = ST.STORE

    def file_doc(self) -> dict:
        return self.s.doc

    def file_ready(self, solid: bool) -> str:
        if self.why:
            return "FORMS no puede exportar aquí: falta el motor que calcula las piezas"
        if solid and (self.s.shown is None or not self.s.shown.get("body")):
            return "Aún no hay pieza que exportar"
        if solid and D.skins(self.part):
            return D.OPEN
        return "Dibuja antes algo: la pieza está vacía" if self.fresh else ""

    def file_sheet(self) -> bool:
        return not self.ui.unfold_btn.isHidden()

    # ------------------------------------------------------------------ documento
    def to_render(self) -> bool:
        """La pieza abierta, a RENDER (enlazada: si cambia aquí, allí avisa), con vuelta aquí."""
        if not self.save_now():                              # RENDER lee lo guardado: llevaría lo de antes
            return False
        if self.fresh or not os.path.isfile(self.path()):
            self.ui.say(tr("Dibuja antes algo: la pieza está vacía"))
            return False
        return SEND.to_render(self, self.path())

    def to_print(self, fid: str = "", test: bool = False) -> bool:
        """La pieza a IMPRESIÓN 3D, cada cuerpo por su lado; con `test`, solo lo de al lado del corte `fid`."""
        if not self.save_now():
            return False
        why = "" if fid else self.file_ready(True)
        if why:
            self.ui.say(tr(why))
            return False
        return SEND.to_print(self, self.path(), fid, test)

    def to_sculpt(self) -> bool:
        """Una copia de la pieza, a una figura nueva de SCULPT."""
        self.save_now()
        why = self.file_ready(True)
        if why:
            self.ui.say(tr(why))
            return False
        return SEND.to_sculpt(self)

    def ready_to_leave(self) -> bool:
        """Antes de volver de un viaje: lo que se está calculando acaba y todo queda guardado."""
        if self.busy:
            self.ui.say("Espera un momento: aún está calculando")
            return False
        if self.inside is not None or self.asm is not None:
            self.ui.say("Cierra antes el ensamblaje: lo que vuelve es la pieza")
            return False
        return self._let_go()

    def path(self) -> str:
        return ST.STORE.path_of(self.cfg, self.s.doc["id"])

    def save_now(self, version: bool = False) -> bool:
        """False si algo no se ha podido guardar (`_unsaved` dice por qué)."""
        if self.inside is not None:
            ok = self.inside.save()
            if version and ok:
                self.ui.say("Lo que llevas ya está guardado. «Terminar» lo pone en el ensamblaje")
            return ok
        if self.asm is not None:
            self.asm.save_now(version)
            version = False                                  # la versión es de lo que se ve
        self._save.stop()
        if self.fresh:
            if version:
                self.ui.say("Todavía no hay nada que guardar")
            return True
        doc = self.s.doc
        if doc is self._last and not version:
            return True
        try:
            ST.STORE.save(self.cfg, doc)
            if version:
                ST.STORE.snapshot(self.cfg, doc, label=tr("Guardada a mano"))
                self._last = doc
                self._after_save()
            self._last = doc
        except OSError as e:
            self._not_saved(tr("No se ha podido guardar la pieza: ") + claro(e))
            return False
        self._unsaved = ""
        return True

    def _set_doc(self, doc: dict, fresh: bool) -> None:
        self.v.cancel()
        self.drop_jewel()
        if self.skt:                                          # un croquis abierto es de la pieza de antes: se cierra con ella todavía puesta
            self._shut_sketch()
        self.s = SS.Session(self.engine, doc, MESH, ST.STORE.project_dir(self.cfg, doc["id"]))
        self.s.simple = FPR.threads() == "simple"
        self.fresh, self._last, self.sel = fresh, None if fresh else doc, ""
        self.ui.sheet.clear()
        self.ui.weld.reset()
        self.set_tool("select")
        self.docChanged.emit()
        self.rebuild(True)

    def new_doc(self) -> None:
        if self.busy or not self.leave_assembly():
            return
        if not self._let_go():
            return
        self._set_doc(D.new_form(tr("Pieza sin título")), True)
        self.start_over()

    def new_weld(self) -> None:
        """Una pieza soldada: tubos, perfiles y placas unidos para siempre."""
        if self.busy or not self.has_engine or not self.leave_assembly():
            return
        from forms import weld as W
        if not self._let_go():
            return
        doc = W.new_doc(tr("Pieza soldada sin título"))
        D.first(doc)["weld"].update(bar=FPR.bar(), kerf=FPR.kerf())
        self._set_doc(doc, True)
        self.ui.fit()                                        # sitio para un bastidor, no para una pieza pequeña
        self.start_over()
        self.set_tool("wl_line")

    def open_id(self, pid: str) -> bool:
        if self.busy or not self.leave_assembly():
            return False
        if not self._let_go():
            return False
        try:
            doc, note = ST.open(self.cfg, pid)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return False
        self._set_doc(doc, False)
        if note:
            self._info(note)
        return True

    def open_dialog(self) -> None:
        """«Abrir»: piezas y ensamblajes en la misma lista."""
        import forms_open
        if self.inside is not None:
            return self.inside.tell()
        if self.has_engine and not self.front.busy:
            self.front.save_now()                             # que lo de ahora salga en la lista como está
            self.opener = forms_open.OpenDialog(self)
            self.opener.open()

    def open_row(self, r: dict) -> None:
        (self.open_assembly if r["kind"] == "assembly" else self.open_id)(r["id"])

    def start_over(self) -> None:
        """«Una pieza»: quita el inicio y deja la vacía que hay detrás."""
        self.started = True
        self.ui.empty_show()
        self.v.setFocus()

    def open_path(self, path: str) -> bool:
        ext = os.path.splitext(path)[1].lower()
        if self.why:                                         # la pantalla lo dice; el archivo no se toca
            self.ui.cover_show(self._called(path))
            return False
        if self.asm is not None and self.asm.open_path(path):
            return True
        if IM.takes(path):
            return self.import_file(path)
        if ext in DRAW_EXT and self.leave_assembly():
            self.import_drawing(path)
            return True
        if K.is_forms(path):
            if self.front.busy:
                self.front.ui.say(tr("Espera un momento: aún está calculando"))
                return False
            self.front.save_now()                             # que lo de ahora se compare con el archivo tal como está
            try:
                asm = A.is_assembly(path)
                doc, note = (A.bring if asm else ST.STORE.bring)(self.cfg, path)
                ok = (self.open_assembly if asm else self.open_id)(doc["id"])
            except (OSError, ValueError) as e:
                self._warn(tr("No se puede abrir «{}».").format(os.path.basename(path)) + " " + cap(claro(e)))
                return False
            if ok and note:
                self._info(note)
            return ok
        return False

    @staticmethod
    def _called(path: str) -> str:
        """Cómo se llama un archivo para el usuario: una pieza guardada, por su nombre y no «proyecto.pfpart»."""
        if os.path.basename(path) in ST.STORE.names:
            try:
                return ST.STORE.read(path)["name"]
            except (OSError, ValueError, TypeError, KeyError):
                pass
        return os.path.basename(path)

    def rename(self) -> None:
        import shell_rename as SRN
        if SRN.here(self, self.s.doc["name"], self.set_name):
            return
        n = self._name(tr("Nombre de la pieza:"), self.s.doc["name"])
        if n:
            self.set_name(n)

    def set_name(self, n: str) -> None:
        self.s.doc["name"] = self.part["name"] = n[:200]
        self._last = None
        self._touched("Cambiar el nombre")
        self.docChanged.emit()
        self.changed.emit()

    def versions(self) -> list[dict]:
        return ST.STORE.versions(self.cfg, self.s.doc["id"])

    def restore(self, path: str) -> None:
        """Una versión de antes, como un paso más: se puede deshacer."""
        try:
            old = D.first(ST.STORE.restore_version(path))
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return
        nxt = max(old["next"], self.part["next"])
        self.change("Volver a una versión", lambda p: (p.clear(), p.update(old, next=nxt), None)[2], refit=True)

    # ------------------------------------------------------------------ ventana
    def dragEnterEvent(self, e) -> None:
        if any(self._drops(u) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    @staticmethod
    def _drops(u) -> str:
        p = u.toLocalFile()
        return p if p and (os.path.splitext(p)[1].lower() in (*DRAW_EXT, *K.ALL) or IM.takes(p)) else ""

    def dropEvent(self, e) -> None:
        p = next(filter(None, map(self._drops, e.mimeData().urls())), "")
        if p:
            e.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.asm and self.asm.drop(p) or self.open_path(p))

    def shutdown(self) -> None:
        self.cancel.set()
        self._last_save()
        self.closed = True
        self.soft.set()
        self._peek_stop.set()
        if self.inside is not None:                          # el borrador queda para la próxima vez
            self.inside.asm.shutdown()
        self._drop_assembly()
        self.pictures.stop()
        self.v.release_gl()
        self.stop_install.set()
        if self.own:
            self.engine.close()

    def closeEvent(self, e) -> None:
        self.shutdown()
        super().closeEvent(e)


def cap(t: str) -> str:
    return t[:1].upper() + t[1:]


def num(v: float, dec: int = 2) -> str:
    return (f"{v:.{dec}f}".rstrip("0").rstrip(".") if dec else f"{v:.0f}").replace(".", ",") or "0"


def main() -> int:
    import theme as T
    app = QApplication(sys.argv)
    app.setStyleSheet(T.QSS)
    from storage import home
    w = FormsView(home.data())
    w.setWindowTitle("FORMS")
    w.resize(1440, 880)
    w.show()
    if len(sys.argv) > 1:
        QTimer.singleShot(0, lambda: w.open_path(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
