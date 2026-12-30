"""Un trabajo largo inventado, medido: abrir, moverse, editar, deshacer, guardar, reabrir, exportar y cuánta memoria gasta.

    python tools/medir_montaje.py montaje [carpeta]      # 30 minutos: 180 trozos, 40 textos, dos pistas de sonido
    python tools/medir_montaje.py charla [carpeta]       # 1 hora: tres cámaras y dos micrófonos
    … --corta                                            # la charla, de 3 minutos
    … --exportar                                         # además, saca el vídeo entero (tarda)

Todo dibujado y sonado aquí; nada de nadie. Con una carpeta se aprovecha el material ya hecho."""
from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import time
import wave
from fractions import Fraction as F

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PHOOTFLOW_VIDEO"] = "1"
RATE = 48000
SECONDS = 180 if "--corta" in sys.argv else 3600      # lo que dura la charla


def memory() -> tuple[int, int]:
    """(ahora, lo más que ha llegado a gastar), en MB. En Mac solo se sabe lo más."""
    if os.name != "nt":
        import resource
        k = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return (k >> 20,) * 2 if sys.platform == "darwin" else (k >> 10,) * 2

    class C(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [(n, ctypes.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "e", "f")]
    c = C()
    c.cb = ctypes.sizeof(c)
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.K32GetProcessMemoryInfo(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.byref(c), c.cb)
    return c.now >> 20, c.peak >> 20


def say(what: str, value) -> None:
    now, peak = memory()
    print(f"{what:<46} {value:<34} {now} MB (máx. {peak})", flush=True)


def mid(v: list[float]) -> str:
    v = sorted(v)
    return f"{v[len(v) // 2]:.0f} ms, peor {v[-1]:.0f} ms ({len(v)} veces)"


def clip(path: str, seconds: int, seed: int, size=(1920, 1080), fps: int = 25) -> str:
    import cv2
    import numpy as np
    if os.path.isfile(path):
        return path
    w, h = size
    r = np.random.default_rng(seed)
    top, low = r.integers(30, 200, 3), r.integers(30, 200, 3)
    back = np.linspace(top, low, h)[:, None].repeat(w, 1).astype(np.uint8)
    wr = cv2.VideoWriter(path + ".x.mp4", cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    for i in range(seconds * fps):
        a = back.copy()
        cv2.circle(a, (int(w * (.1 + .8 * i / (seconds * fps))), h // 2 + int(h * .2 * np.sin(i / 20))), h // 9, (90, 200, 250), -1, cv2.LINE_AA)
        cv2.putText(a, f"{i // fps // 60}:{i // fps % 60:02}.{i % fps:02}", (w // 20, h // 6), cv2.FONT_HERSHEY_SIMPLEX, h / 400, (255, 255, 255), h // 200, cv2.LINE_AA)
        wr.write(a)
    wr.release()
    os.replace(path + ".x.mp4", path)
    return path


def song(path: str, seconds: int, hz: float, voice: bool = False) -> str:
    import numpy as np
    if os.path.isfile(path):
        return path
    with wave.open(path + ".x", "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        for s in range(seconds):
            t = s + np.arange(RATE) / RATE
            x = .25 * np.sin(2 * np.pi * hz * (1 + (s // 4 % 4) / 6) * t) * np.exp(-2 * (t % 1))
            if voice:
                x = np.random.default_rng(s).normal(0, .12, RATE) * (s % 10 < 7) * (.4 + .6 * np.abs(np.sin(9 * t)))
            f.writeframes((x * 32767).clip(-32768, 32767).astype("<i2").tobytes())
    os.replace(path + ".x", path)
    return path


def pump(seconds: float, until=None) -> float:
    from PySide6.QtWidgets import QApplication
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < seconds and not (until and until()):
        QApplication.processEvents()
        time.sleep(.002)
    return time.perf_counter() - t0


def view(cfg: str):
    from PySide6.QtWidgets import QApplication
    import video.view as VV
    app = QApplication.instance() or QApplication([])
    v = VV.VideoView(cfg)
    v._app = app
    v.resize(1600, 850)
    v.show()
    pump(.5)
    return v


def seeks(v, times: int = 24) -> list[float]:
    """Saltar a un sitio cualquiera hasta que se ve esa imagen."""
    import random

    import video.model as M
    r, out, got = random.Random(3), [], []
    v.render.ready.connect(lambda *a: got.append(1))
    for _ in range(times):
        got.clear()
        t0 = time.perf_counter()
        v.player.seek(F(r.random()).limit_denominator(9999) * M.duration(v.doc))
        pump(5, lambda: got)
        out.append((time.perf_counter() - t0) * 1000)
        pump(.02)
    return out


def paints(v, w, times: int = 20) -> list[float]:
    out = []
    for _ in range(times):
        t0 = time.perf_counter()
        w.repaint()
        out.append((time.perf_counter() - t0) * 1000)
    return out


def play(v, seconds: float = 8) -> str:
    """Cuántas imágenes distintas se llegan a ver por segundo."""
    got = []
    v.render.ready.connect(lambda *a: got.append(time.perf_counter()))
    v.player.seek(F(60))
    pump(.5)
    got.clear()
    v.player.play()
    pump(seconds)
    v.player.stop()
    gaps = [b - a for a, b in zip(got, got[1:])] or [seconds]
    return f"{len(got) / seconds:.0f} por segundo, parón mayor {max(gaps) * 1000:.0f} ms"


def timed(fn) -> float:
    t0 = time.perf_counter()
    fn()
    return (time.perf_counter() - t0) * 1000


def unlike(a, b, where: str = "") -> str:
    """El primer sitio en que no son iguales; "" = iguales."""
    if isinstance(a, dict) and isinstance(b, dict):
        return next((x for k in {**a, **b} if (x := unlike(a.get(k), b.get(k), f"{where}/{k}"))), "")
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return next((x for i, (p, q) in enumerate(zip(a, b)) if (x := unlike(p, q, f"{where}/{i}"))), "")
    return "" if a == b else f"NO: {where} {a!r} → {b!r}"


def common(v, cfg: str, where: str, out: bool) -> None:
    import video.export as X
    import video.model as M
    from video.store import STORE
    say("Pintar la línea de tiempo", mid(paints(v, v.tl)))
    say("Saltar a otro sitio y verlo", mid(seeks(v)))
    say("Reproducir", play(v))
    path = STORE.path_of(cfg, v.doc["id"])
    was = M.to_json(v.doc)
    say("Guardar", f"{timed(v.save):.0f} ms, {os.path.getsize(path) / 1024:.0f} KB")
    v.shutdown()
    v.deleteLater()
    pump(.3)
    v = view(cfg)
    say("Reabrir", f"{timed(lambda: v.open_path(path)):.0f} ms")
    same = M.to_json(v.doc)
    say("Al reabrir está igual", unlike({k: was[k] for k in ("tracks", "media")}, {k: same[k] for k in ("tracks", "media")}) or "sí")
    if out:
        e = X.Export(v.doc, os.path.join(where, "salida.mp4"), cfg)
        t0, last = time.perf_counter(), 0
        e.start()
        while e.wait(.5) == X.RUNNING:
            pump(.01)
            if int(e.progress * 10) > last:
                last = int(e.progress * 10)
                say(f"  exportando, {last * 10} %", f"{time.perf_counter() - t0:.0f} s · {e.stage}")
        took = time.perf_counter() - t0
        say("Exportar entero", f"{e.state} {e.error} {took:.0f} s para {float(M.duration(v.doc)):.0f} s, {os.path.getsize(e.path) >> 20 if e.path else 0} MB")
        if e.path:
            os.remove(e.path)
    v.shutdown()


def montage(where: str, out: bool) -> None:
    import video.model as M
    import video.ops as O
    clips = [clip(os.path.join(where, f"Toma {k}.mp4"), 20, k) for k in range(4)]
    tune, talk = song(os.path.join(where, "Canción.wav"), 180, 220), song(os.path.join(where, "Voz.wav"), 120, 0, True)
    say("Material", "4 tomas de 1080p, una canción y una voz")
    cfg = tempfile.mkdtemp()
    v = view(cfg)
    say("Añadir los 6 archivos", f"{timed(lambda: v.add_files(clips + [tune, talk])):.0f} ms")
    doc = v.doc
    ids = {os.path.basename(m["path"]): k for k, m in doc["media"].items()}

    def build(d):
        for t in d["tracks"]:
            t["clips"].clear()
        for k in range(180):
            c = O.add_clip(d, ids[f"Toma {k % 4}.mp4"], dur=F(10), pos=F(k % 9))
            if k % 6 == 5:
                O.set_transition(d, c["id"])
            if k % 5 == 0:
                O.set_color(d, [c["id"]], contrast=8)
        for k in range(40):
            O.add_title(d, f"Capítulo {k + 1}", F(k * 44), F(5))
        for k in range(10):
            O.add_sound(d, ids["Canción.wav"], F(k * 178), "music")
        for k in range(14):
            O.add_sound(d, ids["Voz.wav"], F(k * 125 + 3), "voice")
    say("Montarlo", f"{timed(lambda: v.ed.do('Montar', build)):.0f} ms, dura {float(M.duration(v.doc)) / 60:.1f} min, {sum(len(t['clips']) for t in v.doc['tracks'])} trozos")
    say("Leer el sonido", f"{pump(120, lambda: not v.sounds.busy()):.1f} s")
    main = [c["id"] for c in M.main_track(v.doc)["clips"]]
    say("Cambiar el color de uno", mid([timed(lambda k=k: v.ed.do("Luz", O.set_color, [main[k]], contrast=k)) for k in range(10, 30)]))
    say("Acortar el primero (mueve todo)", mid([timed(lambda: v.ed.do("Acortar", O.trim, main[0], "out", F(-1, 5))) for _ in range(10)]))
    say("Deshacer", mid([timed(v.undo) for _ in range(20)]))
    say("Rehacer", mid([timed(v.redo) for _ in range(20)]))
    common(v, cfg, where, out)


def chat(where: str, cfg: str, seconds: int = 3600) -> list[tuple[str, str, str]]:
    """Dos personas que se turnan: tres cámaras (sin sonido dentro: `cv2` no sabe) y dos micrófonos, cada uno empezado a su hora."""
    import cv2
    import numpy as np

    import sound_core.files as SF
    size, fps = (640, 360), 25
    starts = {"Cam A.mp4": 2.0, "Cam B.mp4": .6, "General.mp4": 0.0, "Mic Ana.wav": 1.2, "Mic Leo.wav": .4}
    near = {"Cam A.mp4": (.5, .25), "Cam B.mp4": (.25, .5), "General.mp4": (.4, .4), "Mic Ana.wav": (1, .07), "Mic Leo.wav": (.07, 1)}
    for i, n in enumerate(list(starts)[:3]):
        p = os.path.join(where, n)
        if os.path.isfile(p):
            continue
        pics = []
        for k in range(50):
            a = np.full((size[1], size[0], 3), (60 + 30 * i, 50, 40), np.uint8)
            cv2.circle(a, (320, 170), 70 + k % 10, (150, 185, 232), -1, cv2.LINE_AA)
            cv2.putText(a, n[:-4], (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2, cv2.LINE_AA)
            pics.append(a)
        wr = cv2.VideoWriter(p + ".x.mp4", cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
        for k in range(int((seconds - starts[n]) * fps)):
            wr.write(pics[k % 50])
        wr.release()
        os.replace(p + ".x.mp4", p)

    def second(t: int):
        """Un segundo de lo que dice cada uno: turnos de 5 a 20 s y algún silencio largo."""
        turn, r = np.random.default_rng(9 + t // 12).random(2), np.random.default_rng(t)
        who = 2 if turn[1] < .08 else int(turn[0] < .5)
        x = np.convolve(r.normal(0, .15, RATE + 24), np.hanning(25) / 12, "valid") * np.interp(np.arange(RATE), np.linspace(0, RATE, 9), .25 + .75 * r.random(9))
        return x, who
    files = {}
    for n in starts:
        p = os.path.join(where, n)
        if n.endswith("wav"):
            w = wave.open(p, "wb")
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            files[n] = w
        else:
            files[n] = open(SF.cache_path(cfg, p), "wb")
    skip = {n: int(a * RATE) for n, a in starts.items()}
    for t in range(seconds):
        x, who = second(t)
        for i, n in enumerate(starts):
            y = x * (near[n][who] if who < 2 else 0) + np.random.default_rng((t, i)).normal(0, .0015, RATE)
            y = np.rint(y * 32768).clip(-32768, 32767).astype("<i2")[min(skip[n], RATE):]
            skip[n] = max(0, skip[n] - RATE)
            if n.endswith("wav"):
                files[n].writeframesraw(y.tobytes())
            else:
                files[n].write(np.repeat(y[:, None], 2, 1).tobytes())
    for f in files.values():
        f.close()
    return [("cam" if n.endswith("mp4") else "mic", who, os.path.join(where, n)) for n, who in zip(starts, ("Ana", "Leo", "", "Ana", "Leo"))]


def talk(where: str, out: bool) -> None:
    import video.model as M
    import video.podcast as P
    cfg = os.path.join(where, "datos")
    os.makedirs(cfg, exist_ok=True)
    say("Material", f"3 cámaras y 2 micrófonos, {SECONDS // 60} minutos ({timed(lambda: globals().__setitem__('rows', chat(where, cfg, SECONDS))) / 1000:.0f} s en hacerlo)")
    v = view(cfg)
    v.set_part("pod")
    pump(.3)
    t0, stage = time.perf_counter(), ""
    v.pod.start(rows)                                   # noqa: F821
    slow = last = time.perf_counter()
    worst = 0.0
    while v.pod.work is not None and time.perf_counter() - t0 < 1500:
        if v.pod.work.stage != stage:
            stage = v.pod.work.stage
            say(f"  {stage}", f"{time.perf_counter() - t0:.0f} s")
        pump(.01)
        slow = time.perf_counter()
        worst, last = max(worst, slow - last), slow
    d = v.doc["podcast"] if v.pod.has() else None
    if d is None:
        say("NO se ha preparado", str(getattr(v, "_said", "")))
        return
    say("Preparar la charla", f"{time.perf_counter() - t0:.0f} s; la ventana, parada como mucho {worst * 1000:.0f} ms")
    say("Puesto a la vez", " · ".join(f"{s['offset']:+.3f}" for s in d["cams"] + d["mics"]))
    say("Planos y silencios", f"{len(d['shots'])} y {len(d['quiet'])}")
    say("Lo que ocupa el sonido en el disco", f"{sum(os.path.getsize(os.path.join(a, f)) for a, _d, fs in os.walk(cfg) for f in fs) >> 20} MB")
    say("Pintar la línea de la charla", mid(paints(v, v.pod.line if hasattr(v.pod, 'line') else v.line_now())))
    say("Aceptar un plano", mid([timed(lambda k=k: v.pod.accept(k)) for k in range(10)]))
    say("Aceptarlos todos", f"{timed(lambda: v.pod.accept_all()):.0f} ms")
    say("Quitar los silencios", f"{timed(lambda: v.pod.strike(None)):.0f} ms")
    say("Deshacer", mid([timed(v.undo) for _ in range(8)]))
    say("Rehacer", mid([timed(v.redo) for _ in range(8)]))
    say("Llevarla al Editor", f"{timed(lambda: v.pod.to_editor()):.0f} ms, {sum(len(t['clips']) for t in v.doc['tracks'])} trozos, {float(M.duration(v.doc)) / 60:.1f} min")
    say("Llevar al Editor otra vez, igual", P.built(v.doc) or "al día")
    common(v, cfg, where, out)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    kind, folder = a[0] if a else "montaje", a[1] if len(a) > 1 else tempfile.mkdtemp()
    folder = os.path.abspath(folder)
    os.makedirs(folder, exist_ok=True)
    import video.model  # noqa: F401
    if kind == "montaje":
        montage(folder, "--exportar" in sys.argv)
    else:
        talk(folder, "--exportar" in sys.argv)
    import aislar
    aislar._finish()
    os._exit(0)
