"""Mide la carpeta en directo con fotos sintéticas: `python tools/medir_directo.py fotos|sesion|caras [n]`.

- `fotos`: tiempo y memoria de verdad por foto de 26 MP (RAW + JPG), n fotos, con 1 o 2 a la vez (`--hilos`).
- `sesion`: cuánto cuesta LLEVAR n fotos (cola, reglas, guardado, reabrir), con el análisis y el revelado simulados: no dice
  lo que tarda una foto, sino que la sesión no se vuelve lenta ni se come la memoria al crecer.
  También lo que tardan el resumen del cierre y aceptarlo.
- `caras`: sumar las caras de n fotos (5 por foto, 40 personas) a los grupos, con vectores al azar, y el tiempo del modelo por
  cara con cajas puestas a mano sobre una imagen sintética. Ninguna cara de verdad: no dice nada de aciertos.
Escribe en una carpeta temporal y la borra. No usa fotos reales.
"""
import argparse
import copy
import ctypes
import os
import shutil
import statistics
import sys
import time
from ctypes import wintypes
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa
import engine as E                                # noqa: E402
import people as P                                # noqa: E402
import styles as S                                # noqa: E402
from live import closing as K                     # noqa: E402
from live import develop as D                     # noqa: E402
from live import session as L                     # noqa: E402
from tests import live_camera as C                # noqa: E402


class _Mem(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (n, ctypes.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "page", "peak_page", "private")]


def memory() -> tuple[float, float]:
    """(ahora, pico) en MB del proceso."""
    m = _Mem(cb=ctypes.sizeof(_Mem))
    f = ctypes.WinDLL("kernel32").K32GetProcessMemoryInfo
    f.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    f(wintypes.HANDLE(-1), ctypes.byref(m), m.cb)
    return m.private / 2 ** 20, m.peak / 2 ** 20


def settings(workers):
    return E.Settings(style_name="Boda", style=dict(S.PRESETS["Boda"]), workers=workers)


def models() -> str:
    """Los modelos de IA de la ventana, solo si ya están en el equipo (nunca descarga)."""
    d = os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "modelos")
    ok = []
    for name, file, setup in (("ojos", "face_landmarker.task", E.setup_eyes),
                              ("tipo de evento", "clip-vit-b32-vision-quantized.onnx", E.setup_scene_ai),
                              ("personas y pelota", "yolox_tiny.onnx", E.setup_detector)):
        if os.path.exists(os.path.join(d, file)) and setup(d):
            ok.append(name)
    return ", ".join(ok) or "ninguno"


def photos(folder, n, workers):
    print("Modelos de IA:", models())
    cam = C.Camera(folder, size=(6240, 4168))
    s = L.LiveSession(folder, st=settings(workers), workers=workers, poll=0.2, settle=0.5).open()
    base = memory()[0]
    for _ in range(n):
        cam.take()
    size = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder) if f.startswith("DSC")) / n / 2 ** 20
    t0 = time.perf_counter()
    s.start()
    first = None
    while s.status()[L.DONE] < n and time.perf_counter() - t0 < 600:
        if first is None and s.status()[L.DONE]:
            first = time.perf_counter() - t0
        time.sleep(0.05)
    t = time.perf_counter() - t0
    done = s.status()[L.DONE]
    s.close()
    print(f"{n} fotos de 26 MP ({size:.0f} MB cada una), {workers} a la vez: {done} hechas en {t:.1f} s, {t / n:.2f} s por foto; "
          f"la primera, a los {first or t:.1f} s; memoria {base:.0f} MB al empezar, pico {memory()[1]:.0f} MB")


def session(folder, n, workers):
    cam = C.Camera(folder, size=(96, 64))
    model = E.Photo(path=cam.take(jpg_file=False)[0], name="x")
    st = settings(workers)
    st.cache_dir = os.path.join(folder, "previas")
    E.analyze(model, st)
    prev = open(model.preview_path, "rb").read()
    thumb = model.thumb * max(1, 15000 // max(1, len(model.thumb)))         # como una miniatura de verdad
    img = C.scene(1, 96, 64)
    for _ in range(n - 1):
        cam.take(jpg_file=False)

    def analyze(ph, st, people=True):
        keep = ph.path, ph.extras, ph.name, ph.same_name
        ph.__dict__.update(copy.deepcopy(model.__dict__))
        ph.path, ph.extras, ph.name, ph.same_name = keep
        E.read_meta(ph)
        i = int(ph.name[-5:])
        ph.thumb, ph.dhash, ph.ev_auto = thumb, i * 0x9E3779B97F4A7C15 & (2 ** 64 - 1), (i % 7) / 10
        ph.preview_path = os.path.join(st.cache_dir, os.path.basename(ph.path) + ".prev.jpg")
        os.makedirs(st.cache_dir, exist_ok=True)
        with open(ph.preview_path, "wb") as f:
            f.write(prev)
        return ph

    base = memory()[0]
    with mock.patch.object(E, "analyze", analyze), mock.patch.object(D, "develop", lambda *a, **k: img):
        s = L.LiveSession(folder, st=settings(workers), workers=1, settle=0).open()
        t0, ticks, works = time.perf_counter(), [], []
        while len(s.photos) < n or s._queue:
            t = time.perf_counter()
            s.tick()
            ticks.append(time.perf_counter() - t)
            for _ in range(8):
                t = time.perf_counter()
                if not s.work_one():
                    break
                works.append(time.perf_counter() - t)
        total = time.perf_counter() - t0
        t = time.perf_counter()
        s.close()
        close = time.perf_counter() - t
        end = memory()[0]
        q = max(1, len(works) // 4)
        t = time.perf_counter()
        s = L.LiveSession(folder, st=settings(workers), workers=1, settle=0).open()
        s.tick()
        again = time.perf_counter() - t
        left = len(s._queue)
        t = time.perf_counter()
        p = K.plan(s, settings(workers))
        plan = time.perf_counter() - t
        t = time.perf_counter()
        K.accept(p)
        accept = time.perf_counter() - t
        s.close()
    ms = lambda v: 1000 * statistics.median(v)                                                     # noqa: E731
    print(f"{n} fotos: {total:.0f} s en total; llevar cada una {ms(works[:q]):.0f} ms al principio y {ms(works[-q:]):.0f} ms al "
          f"final (la peor {1000 * max(works):.0f}); mirar la carpeta {ms(ticks[:q]):.0f} → {ms(ticks[-q:]):.0f} ms; cerrar "
          f"{close:.1f} s; reabrir {again:.1f} s con {left} por rehacer; resumen del cierre {plan:.1f} s y aceptarlo {accept:.1f} s; memoria {base:.0f} → {end:.0f} MB")


def faces(folder, n, workers):
    r = np.random.default_rng(1)
    who = r.normal(size=(40, 128))
    who /= np.linalg.norm(who, axis=1, keepdims=True)
    phs = []
    for i in range(n):
        e = who[r.choice(40, 5, replace=False)] + 0.35 * r.normal(size=(5, 128)) / np.sqrt(128)
        ph = E.Photo(path=f"{i}.ARW")
        ph.people = {"v": 1, "b": [[0.15 * k, 0.1, 0.15 * k + 0.1, 0.3, 120, 0.95, 300.0] for k in range(5)], "e": P.encode(e)}
        phs.append(ph)
    pe, times = P.People().build([], {}), []
    for ph in phs:
        t = time.perf_counter()
        pe.add(ph)
        times.append(1000 * (time.perf_counter() - t))
    t = time.perf_counter()
    pe.save(folder)
    save = time.perf_counter() - t
    t = time.perf_counter()
    full = P.People().build(phs, pe.to_json(), regroup=True, keep_hand=True)
    q = max(1, n // 10)
    print(f"{n} fotos, {5 * n} caras: sumar cada foto {statistics.median(times[:q]):.1f} ms al principio y "
          f"{statistics.median(times[-q:]):.1f} ms al final (la peor {max(times):.0f}); guardar {save:.2f} s; agrupado completo "
          f"{time.perf_counter() - t:.1f} s; {len(pe.groups())} grupos al sumar y {len(full.groups())} en el completo (son 40)")
    path = os.path.join(os.environ.get("APPDATA", ""), "PhootFlow", "modelos", P.MODEL_FILE)
    rec = P.make_recognizer(path)
    if rec is False:
        return print("Sin el modelo de caras en este equipo: no se mide")
    img = r.integers(0, 255, (1067, 1600, 3), np.uint8)
    rows = []
    for k in range(5):
        x, y = 100 + 280 * k, 300
        rows.append(np.array([x, y, 120, 150, x + 35, y + 55, x + 85, y + 55, x + 60, y + 85, x + 40, y + 115, x + 80, y + 115,
                              0.95], np.float32))
    times = []
    for _ in range(20):
        t = time.perf_counter()
        P.describe(rec, img, rows)
        times.append(1000 * (time.perf_counter() - t))
    print(f"El modelo: {statistics.median(times) / 5:.0f} ms por cara")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("que", choices=("fotos", "sesion", "caras"))
    ap.add_argument("n", type=int, nargs="?", default=0)
    ap.add_argument("--hilos", type=int, default=2)
    a = ap.parse_args()
    d = temporales.carpeta("pf_directo_")
    try:
        {"fotos": photos, "sesion": session, "caras": faces}[a.que](d, a.n or {"fotos": 6, "sesion": 500, "caras": 2000}[a.que], a.hilos)
    finally:
        shutil.rmtree(d, ignore_errors=True)
