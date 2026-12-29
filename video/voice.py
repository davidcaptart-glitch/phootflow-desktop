"""Grabar voz viendo el vídeo (Qt, sin pantalla propia): cuenta atrás, el vídeo en marcha y, al parar, la toma en su sitio de la línea de tiempo.

El micrófono se abre al pulsar (`test`, `record`) y se suelta al parar: mientras está abierto, `state` no es «closed» y la vista lo dice siempre. Cada toma
es un WAV nuevo en la carpeta del proyecto (`STORE.voice_dir`); ninguna se cambia ni sale del equipo."""
from __future__ import annotations

import os
import statistics
from fractions import Fraction as F

from PySide6.QtCore import QObject, QTimer, Signal

import sound_core.record as SR
import video.media as MD
import video.model as M
import video.ops as O
from video.store import STORE

CLOSED, TESTING, COUNTING, RECORDING = "closed", "testing", "counting", "recording"


def _mic(dev: str):
    from sound_core.mic_qt import Mic
    return Mic(dev)


def _devices() -> list:
    from sound_core.mic_qt import devices
    return devices()


def _ask(parent, then) -> None:
    from sound_core.mic_qt import ask
    ask(parent, then)


class Voice(QObject):
    changed = Signal()
    make_mic, devices, ask = staticmethod(_mic), staticmethod(_devices), staticmethod(_ask)       # en las pruebas, simulados

    def __init__(self, view):
        super().__init__(view)
        self.v, self.state, self.rec = view, CLOSED, None
        self.device, self.count, self.hear = "", 3, False
        self.left, self.level, self.over = 0, 0.0, False
        self.t0, self.clip, self.alone, self.leads = F(0), "", False, []
        self.ticking = QTimer(self)
        self.ticking.setInterval(1000)
        self.ticking.timeout.connect(self._down)
        self.watch = QTimer(self)
        self.watch.setInterval(40)
        self.watch.timeout.connect(self._look)
        view.player.state.connect(self._player)

    # ------------------------------------------------------------- mandos
    @property
    def seconds(self) -> float:
        return self.rec.seconds if self.rec else 0.0

    def _open(self, then) -> None:
        def go(ok):
            if self.v.gone:
                return
            if not ok:
                self.v.say("El sistema no deja a PhootFlow usar el micrófono. Dale permiso en los ajustes de privacidad del equipo.")
                return
            try:
                if self.rec is None:
                    self.rec = SR.Recorder(self.make_mic(self.device), self._cut)
                    self.rec.listen()
            except SR.MicError as e:
                self.rec = None
                self.v.say(str(e))
                return
            self.v.full_screen(False)                     # abierto, siempre se tiene que ver que lo está
            self.watch.start()
            then()
        self.ask(self, go)

    def test(self) -> None:
        """Abre el micrófono solo para ver el nivel, o lo cierra."""
        if self.state == CLOSED:
            self._open(lambda: self._set(TESTING))
        elif self.state == TESTING:
            self.close()

    def record(self, clip: str = "") -> None:
        """Cuenta atrás y a grabar; `clip` = otra toma de esa voz, desde donde empieza."""
        if self.state in (COUNTING, RECORDING):
            return
        self.v.player.stop()

        def go():
            self.clip = clip
            if clip:
                self.v.player.seek(M.find(self.v.doc, clip)[2]["start"])
            elif self.v.player.t >= M.duration(self.v.doc) - M.frame_dur(self.v.doc):
                self.v.player.seek(0)                                  # al final no queda vídeo: como al darle a ver
            self.left = self.count
            self._set(COUNTING)
            if self.left:
                self.ticking.start()
            else:
                self._go()
        self._open(go)

    def stop(self) -> None:
        """Para de grabar (la toma se queda) o deja la cuenta atrás."""
        if self.state == RECORDING:
            self._end()
        else:
            self.close()

    def close(self) -> None:
        """Suelta el micrófono. Si se estaba grabando, lo grabado se queda."""
        if self.state == RECORDING:
            return self._end()
        self.ticking.stop()
        self.watch.stop()
        r, self.rec = self.rec, None
        if r is not None:
            r.close()
        self.level = 0.0
        self._set(CLOSED)

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.changed.emit()

    # ------------------------------------------------------------- por dentro
    def _down(self) -> None:
        self.left -= 1
        if self.left <= 0:
            self.ticking.stop()
            self._go()
        self.changed.emit()

    def _go(self) -> None:
        p, doc = self.v.player, self.v.doc
        self.t0, self.leads = p.t, []
        self.alone = not any(t["clips"] for t in M.tracks(doc, "video"))        # sin vídeo debajo: se graba igual
        try:
            self.rec.start(SR.next_path(STORE.voice_dir(self.v.cfg, doc["id"])))
        except (SR.MicError, OSError) as e:
            self.close()
            self.v.say(str(e) if isinstance(e, SR.MicError) else "No se puede guardar la grabación: comprueba el espacio del disco.")
            return
        self._set(RECORDING)
        if not self.alone:
            p.quiet, p.mix.skip = not self.hear, (self.clip,) if self.clip else ()
            p.play()

    def _look(self) -> None:
        if self.rec is None:
            return
        self.level = max(self.rec.meter(), self.level * .8)
        self.over = self.rec.over
        if self.state == RECORDING and not self.alone and self.v.player.playing and len(self.leads) < 40 and self.rec.seconds:
            self.leads.append(self.rec.seconds - float(self.v.player.now() - self.t0))
        self.changed.emit()

    def _player(self, on: bool) -> None:
        if not on and self.state == RECORDING and not self.alone:     # ha llegado al final, o se ha parado con Espacio
            self._end()

    def _cut(self, why: str) -> None:
        QTimer.singleShot(0, lambda: (self.close(), self.v.say(why)))

    def _end(self) -> None:
        self.state = TESTING                                          # que parar el vídeo no vuelva a entrar aquí
        p = self.v.player
        p.stop()
        p.quiet, p.mix.skip = False, ()
        path = self.rec.close()
        self.close()
        if not path:
            self.v.say("No ha llegado nada del micrófono. Comprueba que está encendido y que el sistema deja usarlo.")
            return
        self._put(path, M.near(statistics.median(self.leads)) if self.leads else F(0))

    def _put(self, path: str, lead: F) -> None:
        import wave
        try:
            r = MD.probe(path)
            with wave.open(path) as w:                                # lo que dura lo dice el propio WAV: sin sacarlo entero
                r["duration"] = F(w.getnframes(), w.getframerate())
        except (M.VideoError, OSError, wave.Error, EOFError):
            self.v.say(f"La grabación está guardada en «{os.path.basename(path)}», pero no se puede leer.")
            return
        r["own"], clip = os.path.basename(path), self.clip
        try:
            taken = M.find(self.v.doc, clip)[2].get("takes") if clip else None
        except M.VideoError:                                          # la han quitado mientras se grababa
            taken, clip = None, ""
        r["name"] = f"Toma {len(taken) + 1 if taken else 1}"

        def put(doc):
            return O.add_take(doc, O.add_media(doc, r), self.t0, lead, clip)
        c = self.v.act("Otra toma" if clip else "Grabar voz", put)
        if c:
            self.v.tl.choose(c["id"])
            p = self.v.player
            p.seek(c["start"])
        if self.over:
            self.v.say("La voz ha llegado al tope y puede crujir. Aléjate un poco o baja el micrófono, y graba otra toma.")


def takes(doc: dict, c: dict | None) -> list[tuple[str, str, F]]:
    """(id, nombre, duración) de las tomas de ese trozo."""
    return [(x["media"], doc["media"][x["media"]]["name"], doc["media"][x["media"]]["duration"]) for x in (c or {}).get("takes") or []]
