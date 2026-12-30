"""Mide el sonido de MUSIC en este equipo: `python tools/medir_sonido_music.py` (≈1 min, sin sonar: todo va a volumen cero).
Con `cancion` (y `sala`), el reproductor de MUSIC con una canción grande; con `tocar`, el proceso de tocar en directo.

Escuchar: ¿se corta con el programa ocupado?   Tocar: ¿cuánto pasa desde la tecla hasta que Windows recibe el sonido?
El trozo final (tarjeta, altavoz o Bluetooth) no se puede medir sin un micrófono delante: aquí no se cuenta y se dice."""
from __future__ import annotations

import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding="utf-8")

import json
import subprocess
import threading
import time

import numpy as np

RATE, SECS = 48000, 3.0
VOICES = np.random.default_rng(1).normal(0, 0.05, (24, RATE, 2)).astype(np.float32)


def mixed(at: int, n: int) -> bytes:
    """Un trabajo parecido al de mezclar 24 notas a la vez."""
    out = np.zeros((n, 2), np.float32)
    k = at % (RATE - n)
    for v in VOICES:
        out += v[k:k + n]
    return np.clip(out * 32767, -32768, 32767).astype(np.int16).tobytes()


class Busy:
    """El programa ocupado: la ventana calculando en Python y, cada medio segundo, 80 ms seguidos sin soltar."""

    def __init__(self, on: bool):
        self.on, self.over = on, False
        self.t = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while not self.over:
            t = time.perf_counter()
            while time.perf_counter() - t < 0.08:
                sum(i * i for i in range(400))
            time.sleep(0.02)

    def __enter__(self):
        if self.on:
            self.t.start()

    def __exit__(self, *_a):
        self.over = True
        if self.on:
            self.t.join()


def pct(v, p):
    return round(float(np.percentile(v, p)), 1) if len(v) else None


def qt(ms: int, busy: bool) -> dict:
    """QAudioSink llenado desde un hilo propio, como se haría en MUSIC."""
    from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
    f = QAudioFormat()
    f.setSampleRate(RATE)
    f.setChannelCount(2)
    f.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    got: dict = {}

    def run():
        sink = QAudioSink(QMediaDevices.defaultAudioOutput(), f)
        sink.setBufferSize(RATE * ms // 1000 * 4)
        sink.setVolume(0.0)
        out = sink.start()
        size, sent, empty, waits, was = sink.bufferSize(), 0, 0, [], False
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < SECS:
            free = sink.bytesFree()
            hollow = sent > 0 and free >= size
            empty += hollow and not was
            was = hollow
            n = min(free // 4, RATE // 100)
            if n >= 96:
                held = (size - free) / 4
                t = time.perf_counter()
                out.write(mixed(sent, n))
                sent += n
                waits.append((time.perf_counter() - t + held / RATE) * 1000)      # lo que tardaría en salir una nota pedida ahora
            else:
                time.sleep(0.001)
        got.update(sistema=f"Qt, reserva {ms} ms", ocupado=busy, real=round(size / 4 / RATE * 1000), cortes=int(empty),
                   espera=pct(waits, 50), espera_mala=pct(waits, 99),
                   perdido=round((time.perf_counter() - t0) * 1000 - sink.processedUSecs() / 1000))
        sink.stop()
    with Busy(busy):
        th = threading.Thread(target=run)
        th.start()
        th.join()
    return got


def pa(latency, busy: bool) -> dict | None:
    """PortAudio (sounddevice), solo si ya está en el equipo: para comparar."""
    try:
        import sounddevice as sd
        api = next(a for a in sd.query_hostapis() if "WASAPI" in a["name"])
        dev = api["default_output_device"]
        st = {"cut": 0, "n": 0, "lat": []}

        def cb(out, n, when, status):
            st["cut"] += bool(status.output_underflow)
            st["lat"].append((when.outputBufferDacTime - when.currentTime) * 1000)
            mixed(st["n"], n)
            st["n"] += n
            out[:] = bytes(len(out))
        with Busy(busy), sd.RawOutputStream(RATE, 0, dev, 2, "int16", latency, callback=cb) as s:
            time.sleep(SECS)
            told = s.latency * 1000
        return dict(sistema=f"PortAudio WASAPI, {latency}", ocupado=busy, real=round(told, 1), cortes=st["cut"],
                    espera=pct(st["lat"], 50), espera_mala=pct(st["lat"], 99), perdido=round(SECS * 1000 - st["n"] / RATE * 1000))
    except Exception as e:  # noqa: BLE001
        return dict(sistema=f"PortAudio, {latency}", ocupado=busy, fallo=str(e)[:120])


def apart(job: list) -> None:
    """Lo mismo en un proceso aparte, mientras este sigue ocupado: así el sonido no espera a la ventana."""
    with Busy(True):
        r = subprocess.run([sys.executable, os.path.abspath(__file__), json.dumps(job)], capture_output=True, text=True, encoding="utf-8")
    print("  en un proceso aparte:", r.stdout.strip() or r.stderr[-300:], flush=True)


def big():
    """Una canción cargada: 3 minutos, 12 pistas y miles de notas."""
    import music.model as M
    import music.ops as O
    d, r, B = M.new_project(bpm=124), np.random.default_rng(3), M.BEAT
    size = 92 * 4 * B
    for i, k in enumerate(("drums", "drums", "bass", "piano", "piano", "piano", "synth", "synth", "synth", "synth", "bass", "piano")):
        t, notes = O.add_track(d, instrument=k), []
        for q in range(0, size // B * 4, 1 if k == "drums" else 4):
            for _ in range(1 if k in ("drums", "bass") else 3):
                p = r.choice((36, 38, 42, 46)) if k == "drums" else r.integers(28, 45) if k == "bass" else r.integers(48, 84)
                notes.append(dict(at=q * B // 4, len=B // 4 if k == "drums" else 2 * B, pitch=int(p), vel=int(r.integers(60, 120))))
        O.add_part(d, t["id"], 0, size, notes)
    return d


def song(app, room: bool = False) -> None:
    """La canción cargada por el reproductor de verdad: 15 s tranquilo y 15 s con el programa ocupado y cambios mientras suena."""
    import music.mix as X
    import music.model as M
    import music.ops as O
    import music.player as P

    import sound_core.speaker as SS

    def quiet(ms):
        s = SS._Sink(ms)
        s.sink.setVolume(0.0)
        return s
    d = big()
    if room:
        for t in d["tracks"]:
            t["room"] = 0.2
    print("Notas:", sum(len(p["notes"]) for t in d["tracks"] for p in t["parts"]))
    pl, bad = P.Player(speaker=lambda: SS.Speaker(P.RESERVE_MS, quiet)), []
    pl.failed.connect(bad.append)
    for busy in (False, True):
        t0, was = time.perf_counter(), pl.cuts
        pl.play(d, 20 * RATE)
        while pl.job is not None:
            app.processEvents()
            time.sleep(0.002)
        ready, a = time.perf_counter() - t0, pl.position()
        with Busy(busy):
            t1, k = time.perf_counter(), 0
            while time.perf_counter() - t1 < 15:
                app.processEvents()
                time.sleep(0.01)
                if busy and time.perf_counter() - t1 > 2 * (k + 1):
                    k += 1
                    d = M.clone(d)
                    O.set_track(d, d["tracks"][k % 12]["id"], volume=0.5 + k / 20)
                    pl.set_doc(d)
            went, real = (pl.position() - a) / RATE, time.perf_counter() - t1
        print(json.dumps({"ocupado": busy, "tarda_en_empezar_ms": round(ready * 1000), "cortes": pl.cuts - was,
                          "desfase_ms": round((went - real) * 1000), "cambios": k, "fallos": bad}, ensure_ascii=False), flush=True)
        pl.stop()
    pl.finish()
    m = X.Mixer(d)
    m.prepare(0, 60 * RATE)
    t = time.perf_counter()
    for i in range(0, 20 * RATE, P.BLOCK):
        m.read(i, P.BLOCK)
    print("Mezclar 1 s de canción cuesta", round((time.perf_counter() - t) / 20 * 1000), "ms")
    t = time.perf_counter()
    X.Mixer(d)
    print("Preparar la canción tras un cambio:", round((time.perf_counter() - t) * 1000), "ms")


def play(app) -> None:
    """Tocar en directo de verdad, en su proceso y con este ocupado: 20 s de notas seguidas, sin sonar."""
    from music.live import Live
    v, ms, bad, ready = Live(extra=["--mudo"]), [], [], []
    v.heard.connect(lambda _p, t: ms.append(t))
    v.failed.connect(bad.append)
    v.ready.connect(ready.append)
    t0 = time.perf_counter()

    def go(secs, ok=lambda: False):
        t = time.perf_counter()
        while time.perf_counter() - t < secs and not ok():
            app.processEvents()
            time.sleep(0.002)
    for key in ("piano", "strings"):
        t0 = time.perf_counter()
        v.start(key)
        go(15, lambda: key in ready)
        print(key, "listo en", round((time.perf_counter() - t0) * 1000), "ms", bad)
        ms.clear()
        n = 0
        with Busy(True):
            for i in range(65):
                ps = [48 + (i * 5) % 36, 60 + (i * 7) % 24]
                n += 2
                for p in ps:
                    v.on(p, 90)
                go(0.12)
                for p in ps:
                    v.off(p)
                go(0.03)
            go(0.3)
        print(json.dumps({"notas": n, "oidas": len(ms), "espera_ms": pct(ms, 50), "la_peor_ms": pct(ms, 100), "cortes": v.cuts, "fallos": bad}, ensure_ascii=False), flush=True)
    v.stop()


if __name__ == "__main__":
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtMultimedia import QMediaDevices
    app = QCoreApplication([])
    if sys.argv[1:] == ["tocar"]:
        play(app)
        sys.exit()
    if sys.argv[1:2] == ["cancion"]:
        song(app, "sala" in sys.argv)
        sys.exit()
    if len(sys.argv) > 1:
        which, value = json.loads(sys.argv[1])
        print(json.dumps((qt if which == "qt" else pa)(value, False), ensure_ascii=False))
        sys.exit()
    d = QMediaDevices.defaultAudioOutput()
    print("Salida:", d.description() or "NINGUNA", "·", d.preferredFormat().sampleRate(), "Hz")
    for ms in (40, 200, 400):
        for b in (False, True):
            print(json.dumps(qt(ms, b), ensure_ascii=False), flush=True)
    for b in (False, True):
        print(json.dumps(pa("low", b), ensure_ascii=False), flush=True)
    for job in (["qt", 40], ["qt", 80], ["pa", "low"], ["pa", 0.03]):
        apart(job)
