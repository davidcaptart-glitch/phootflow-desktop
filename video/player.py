"""Ver el montaje en marcha (Qt, sin ventana): la imagen se pinta en un hilo y el sonido lleva el reloj.

`Player.show(t)` pide la imagen de `t`; si llegan varias antes de acabar una, solo cuenta la última. Al reproducir, la hora sale
de lo que el altavoz ya ha tocado; sin altavoz, del reloj del equipo. El sonido de cada archivo lo prepara `Sounds` la primera vez."""
from __future__ import annotations

import os
import threading
from fractions import Fraction as F

import cv2
from PySide6.QtCore import QElapsedTimer, QObject, QThread, QTimer, Signal
from PySide6.QtGui import QImage

import qt_threads as QTH
import video.light as L
import video.model as M
import video.paint as P
import video.sound as S
from sound_core.speaker import Speaker


def to_qimage(a) -> QImage:
    a = cv2.cvtColor(a, cv2.COLOR_BGR2BGRA)
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format.Format_RGB32).copy()


class Renderer(QThread):
    """Pinta lo último que se le pide. `job` = (doc, t, ancho, alto, etiqueta); el doc no se cambia nunca en su sitio."""
    ready = Signal(object, QImage)

    def __init__(self, parent=None, cfg: str = ""):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.cfg = cfg
        self.cond, self.jobs, self.over = threading.Condition(), {}, False

    def ask(self, doc: dict, t: F, w: int, h: int, tag="view", light: bool = False) -> None:
        with self.cond:
            self.jobs[tag] = (doc, t, w, h, tag, light)
            self.cond.notify()

    def finish(self) -> None:
        with self.cond:
            self.over = True
            self.cond.notify()
        self.wait()

    def run(self) -> None:
        painter = P.Painter(cfg=self.cfg)
        try:
            while True:
                with self.cond:
                    while not self.jobs and not self.over:
                        self.cond.wait()
                    if self.over:
                        return
                    doc, t, w, h, tag, painter.light = self.jobs.pop("view" if "view" in self.jobs else next(iter(self.jobs)))
                try:
                    im = to_qimage(painter.frame(doc, t, w, h))
                except Exception:  # noqa: BLE001 - una imagen que falla no para la vista
                    import errores
                    import sys
                    errores.report(sys.exc_info()[1], accion="video.vista")
                    continue
                self.ready.emit((tag, t, doc), im)
        finally:
            painter.close()


class Sounds(QThread):
    """Prepara el sonido de los archivos, uno detrás de otro, sin parar la ventana: lo saca, lo limpia si se ha pedido y mide el nivel final.
    `ask(fn, then)` = algo suelto (medir los trozos): `fn(parar)` aquí y `then(resultado)` en la ventana."""
    changed = Signal()
    told = Signal()                                  # cuánto lleva lo que se limpia
    _made = Signal(object, object)
    woken = False

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.cfg, self.cond, self.todo, self.over = cfg, threading.Condition(), [], False
        self.done: set = set()
        self.failed: dict = {}
        self.peaks: dict = {}                        # ruta → onda, para la línea de tiempo
        self.clean: dict = {}                        # copia limpia que falta → (ruta, ajustes)
        self.share = 0.0                             # lo que lleva la que se está limpiando
        self.level = None                            # (firma, vídeo) que hay que medir
        self.levels: dict = {}                       # firma → `sound.check`
        self.asked: list = []
        self.used: list = []                         # los archivos del vídeo abierto: su sonido no se quita de la caché
        self._made.connect(lambda then, out: then(out))

    def ask(self, fn, then) -> None:
        with self.cond:
            self.asked.append((fn, then))
            self.cond.notify()

    def measure(self, doc: dict | None) -> None:
        """Mide el nivel de este vídeo (solo el último que se pida); None = deja de medir."""
        with self.cond:
            sig = doc and S.signature(doc)
            if sig and self.level and self.level[0] == sig:         # ya está en ello
                return
            self.level = (sig, doc) if doc and sig not in self.levels else None
            self.cond.notify()

    def want(self, doc: dict) -> None:
        if not self.woken and S.needed(doc):
            from video import sound_qt as SQ
            SQ.ready()
            self.woken = True
        with self.cond:
            self.used = [m["path"] for m in doc["media"].values()]
            for m in S.needed(doc):
                p = m["path"]
                if p not in self.done and p not in self.failed and p not in self.todo and os.path.isfile(p):
                    self.todo.append(p)
            now = {}
            for m, how in S.to_clean(doc):
                p = m["path"]
                if p not in self.failed and os.path.isfile(p):
                    q = S.clean_path(self.cfg, p, how)
                    if q not in self.done and q not in self.failed:
                        now[q] = (p, how)
            self.clean = now
            self.cond.notify()

    def busy(self) -> bool:
        return bool(self.todo or self.clean)

    def finish(self) -> None:
        with self.cond:
            self.over = True
            self.cond.notify()
        self.wait()

    def _next(self):
        """Lo siguiente: sacar, limpiar, lo pedido y, al final, medir."""
        if self.todo:
            return "take", self.todo[0]
        q = next((q for q, (p, _h) in self.clean.items() if p in self.done), None)
        if q:
            return "clean", (q, *self.clean[q])
        if self.asked:
            return "ask", self.asked.pop(0)
        return ("level", self.level) if self.level else None

    def run(self) -> None:
        while True:
            with self.cond:
                while not self.over and not (job := self._next()):
                    self.cond.wait()
                if self.over:
                    return
            getattr(self, "_do_" + job[0])(job[1])
            if not self.over:
                self.changed.emit()

    def _do_take(self, p: str) -> None:
        from video import sound_qt as SQ
        try:
            self.peaks[p] = S.peaks(SQ.decode(p, self.cfg, cancelled=lambda: self.over))
            self.done.add(p)
        except SQ.Cancelled:
            return
        except Exception as e:  # noqa: BLE001 - se dice en la ventana; el resto sigue
            self.failed[p] = str(e)
        with self.cond:
            self.todo.remove(p)
            last = not self.todo
        if last:
            self._tidy()

    def _tidy(self) -> None:
        """La caché del sonido no crece sin fin: sobra lo que hace más que no se usa, nunca lo de este vídeo. Cada archivo se vuelve a sacar si hace falta."""
        try:
            now = tuple(S.stem(p) for p in self.used if os.path.isfile(p))
            d = S.cache_dir(self.cfg)
            S.prune(self.cfg, [os.path.join(d, n) for n in os.listdir(d) if now and n.startswith(now)])
        except OSError:
            pass

    def _share(self, k: float) -> None:
        if k - self.share >= .05:
            self.share = k
            self.told.emit()

    def _do_clean(self, job) -> None:
        from sound_core.clean import Cancelled
        q, p, how = job
        self.share = 0.0
        try:
            S.make_clean(self.cfg, p, how, self._share, lambda: self.over or q not in self.clean)
            self.done.add(q)
        except Cancelled:                            # ya no hace falta, o se cierra
            return
        except Exception as e:  # noqa: BLE001 - se sigue oyendo como estaba
            self.failed[q] = str(e)
        with self.cond:
            self.clean.pop(q, None)

    def _do_ask(self, job) -> None:
        fn, then = job
        try:
            out = fn(lambda: self.over)
        except InterruptedError:
            return
        self._made.emit(then, out)

    def _do_level(self, job) -> None:
        sig, doc = job
        try:
            got = S.check(S.Mixer.cached(self.cfg), doc, lambda: self.over or self.level is not job)
        except InterruptedError:
            return
        self.levels[sig] = got
        with self.cond:
            if self.level is job:
                self.level = None


class Copies(QThread):
    """Hace las copias ligeras, de una en una. Mientras se reproduce o se saca un vídeo (`hold`) espera."""
    changed = Signal()

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        self.cfg, self.cond, self.todo, self.over, self.held = cfg, threading.Condition(), [], False, False
        self.failed: set = set()

    def want(self, doc: dict) -> None:
        with self.cond:
            self.todo = [m for m in doc["media"].values() if L.worth(m) and m["path"] not in self.failed and M.media_state(m) == "ok"
                         and not L.ready(self.cfg, m)]
            self.cond.notify()

    def hold(self, on: bool) -> None:
        with self.cond:
            self.held = on
            self.cond.notify()

    def _wait(self) -> bool:
        """Espera si toca; True = dejarlo."""
        with self.cond:
            while self.held and not self.over:
                self.cond.wait()
            return self.over

    def finish(self) -> None:
        with self.cond:
            self.over = True
            self.cond.notify()
        self.wait()

    def run(self) -> None:
        self.setPriority(QThread.Priority.LowPriority)
        while True:
            with self.cond:
                while not self.todo and not self.over:
                    self.cond.wait()
                if self.over:
                    return
                m = self.todo[0]
            try:
                if not L.make(self.cfg, m, self._wait):
                    return
            except Exception:  # noqa: BLE001 - sin copia se ve el original, más despacio
                self.failed.add(m["path"])
            with self.cond:
                self.todo = [x for x in self.todo if x["path"] != m["path"]]
            self.changed.emit()


SLOW = 700                   # ms


class Player(QObject):
    """La hora del vídeo y ponerlo en marcha."""
    moved = Signal(object)
    state = Signal(bool)
    silent = Signal(str)                              # no hay sonido, y por qué: una vez

    def __init__(self, cfg: str, get_doc, parent=None):
        super().__init__(parent)
        self.cfg, self.get_doc = cfg, get_doc
        self.t, self.playing = F(0), False
        self.sp = None                                # el altavoz (`sound_core.speaker`), o None = se ve sin oírse
        self.on_since = None                          # cuándo ha empezado a sonar; hasta entonces manda el reloj
        self.said = ""
        self.mix = S.Mixer.cached(cfg)
        self.clock, self.tick = QElapsedTimer(), QTimer(self)
        self.tick.setInterval(8)
        self.tick.timeout.connect(self._step)
        self.a0 = self.sent = 0
        self.quiet = False                            # se ve pero no se oye (grabando sin cascos)
        self.gain = None                              # dB del nivel final; None = tal como está

    def now(self) -> F:
        """El instante que se está oyendo, sin redondear a una imagen."""
        if not self.playing:
            return self.t
        if self.on_since is not None:
            return self.on_since + F(self.sp.played(), S.RATE)
        wait = 0 if self.sp is None else SLOW         # abrirlo es un momento: la imagen lo espera, pero no más
        return self.start + F(max(0, self.clock.elapsed() - wait), 1000)

    def seek(self, t) -> None:
        doc = self.get_doc()
        last = max(F(0), M.duration(doc) - M.frame_dur(doc))
        t = min(max(F(0), F(M.frame_at(doc, t)) * M.frame_dur(doc)), last)
        was = self.playing
        if was:
            self._halt()
        self.t = t
        self.moved.emit(t)
        if was:
            self._go()

    def toggle(self) -> None:
        self.stop() if self.playing else self.play()

    def play(self) -> None:
        doc = self.get_doc()
        if self.playing or not M.frames(doc):
            return
        if self.t >= M.duration(doc) - M.frame_dur(doc):
            self.t = F(0)
        self._go()
        self.state.emit(True)

    def stop(self) -> None:
        if self.playing:
            self._halt()
            self.state.emit(False)

    def refresh_sound(self) -> None:
        """Ha llegado el sonido de otro archivo, o ha cambiado el montaje."""
        old, self.mix = self.mix, S.Mixer.cached(self.cfg)
        self.mix.raw, self.mix.skip = old.raw, old.skip

    # ------------------------------------------------------------- por dentro
    def _go(self) -> None:
        self.playing, self.start, self.on_since, self.sp = True, self.t, None, None
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self.sp = Speaker(200)
        self.clock.start()
        self.tick.start()

    def _halt(self) -> None:
        self.playing = False
        self.tick.stop()
        if self.sp is not None:
            self.sp.stop()
        self.sp = self.on_since = None

    def _feed(self) -> None:
        sp = self.sp
        if sp is None:
            return
        n = sp.free()
        if n < 0:                                     # no se ha abierto o se ha desconectado: se sigue viendo, por el reloj
            self.start, why = self.now(), sp.why
            self.sp = self.on_since = None
            self.clock.restart()
            if why != self.said:
                self.said = why
                self.silent.emit(why)
            return
        if sp.state != "on":
            return
        if self.on_since is None:
            self.on_since, self.said = self.now(), ""
            self.a0, self.sent = S.at(self.on_since), 0
        if n >= 480:
            b = bytes(n * 4) if self.quiet else self.mix.render(self.get_doc(), self.a0 + self.sent, n, self.gain)
            self.sent += sp.write(b)

    def _step(self) -> None:
        self._feed()
        doc = self.get_doc()
        t = self.now()
        end = M.duration(doc)
        if t >= end:
            self.stop()
            self.t = max(F(0), end - M.frame_dur(doc))
            self.moved.emit(self.t)
            return
        t = F(M.frame_at(doc, t)) * M.frame_dur(doc)
        if t != self.t:
            self.t = t
            self.moved.emit(t)
