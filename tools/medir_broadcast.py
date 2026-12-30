"""¿Caben tres cámaras y el programa a la vez, a tiempo real? Todo simulado: no abre ningún aparato. Un minuto por caso.

    python tools/medir_broadcast.py [--cams 3] [--fps 25] [--size 1080] [--seconds 40] [--sin-cada] [--facil] [--fps-cams 30,25,25]
    python tools/medir_broadcast.py --una                       «Una pantalla»: una cámara y un micrófono, sin guardar la cámara aparte
    python tools/medir_broadcast.py --minutos 10                ensayo largo: memoria, disco y desfase entre imagen y sonido al principio y al final

Las cámaras simuladas dan fotogramas JPEG con detalle, que hay que abrir como los de una webcam (algo más caro aquí que en la de verdad). `--facil`: ya abiertos.
Escribe en una carpeta temporal, que se quita al acabar."""
import argparse
import os
import shutil
import sys
import tempfile
import time

RATE = 48000
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PHOOTFLOW_BROADCAST_SIM"] = "3"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def cpu(pid: int) -> float:
    """Segundos de procesador que lleva ese proceso (solo Windows; en otro sitio, 0)."""
    try:
        import ctypes
        from ctypes import wintypes as W
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = W.HANDLE
        h = W.HANDLE(k.OpenProcess(0x1000, False, pid))
        t = [W.FILETIME() for _ in range(4)]
        k.GetProcessTimes(h, *(ctypes.byref(x) for x in t))
        k.CloseHandle(h)
        return sum((x.dwHighDateTime << 32 | x.dwLowDateTime) / 1e7 for x in t[2:])
    except (AttributeError, OSError, ImportError):
        return 0.0


def memory(pid: int) -> float:
    """MB que ocupa ese proceso (solo Windows)."""
    try:
        import ctypes
        from ctypes import wintypes as W

        class C(ctypes.Structure):
            _fields_ = [("cb", W.DWORD), ("faults", W.DWORD), *((n, ctypes.c_size_t) for n in ("peak", "work", "a", "b", "c", "d", "page", "peakpage"))]
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = W.HANDLE
        h, c = W.HANDLE(k.OpenProcess(0x1000, False, pid)), C(ctypes.sizeof(C))
        k.K32GetProcessMemoryInfo(h, ctypes.byref(c), c.cb)
        k.CloseHandle(h)
        return c.page / 1e6
    except (AttributeError, OSError, ImportError):
        return 0.0


def apart(folder: str) -> list[float]:
    """Milisegundos que va el sonido por detrás de la imagen en cada destello (negativo: por delante)."""
    import wave

    import cv2
    import numpy as np
    with wave.open(os.path.join(folder, "Mezcla.wav")) as w:
        x = np.abs(np.frombuffer(w.readframes(w.getnframes()), "<i2")[::2].astype(np.int32)) > 2000
    beep, last = [], -RATE
    for i in np.flatnonzero(x):
        if i - last > RATE:
            beep.append(i / RATE)
        last = i
    c, flash, k, was = cv2.VideoCapture(os.path.join(folder, "Programa.mp4")), [], 0, False
    fps = c.get(cv2.CAP_PROP_FPS)
    while True:
        ok, a = c.read()
        if not ok:
            break
        on = a[::40, ::40].mean() > 215
        if on and not was:
            flash.append(k / fps)
        was, k = on, k + 1
    c.release()
    return [round(1000 * (b - f)) for f in flash for b in beep if abs(b - f) < 1]


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--cams", type=int, default=3)
    a.add_argument("--fps", type=int, default=25)
    a.add_argument("--size", default="1080")
    a.add_argument("--seconds", type=float, default=40)
    a.add_argument("--sin-cada", action="store_true")
    a.add_argument("--facil", action="store_true")
    a.add_argument("--fps-cams", default="")
    a.add_argument("--una", action="store_true")
    a.add_argument("--minutos", type=float, default=0)
    o = a.parse_args()
    if o.una:
        o.cams, o.sin_cada = 1, True
    if o.minutos:
        o.seconds = o.minutos * 60
    from PySide6.QtCore import QCoreApplication

    import broadcast.finish as FI
    import broadcast.plato as P
    from broadcast.link import Desk
    app = QCoreApplication([])
    rate = [r for r in o.fps_cams.split(",") if r]
    q = "?" + "&".join(x for x in ("" if o.facil else "jpeg=1", "sync=1" if o.minutos else "") if x)
    mics = 1 if o.una else max(2, o.cams - 1)
    p = P.new("Medida", [(f"sim:cam:{i + 1}{q}" + (f"&fps={rate[i]}" if i < len(rate) else ""), f"Cámara {i + 1}") for i in range(o.cams)],
              [(f"sim:mic:{i + 1}:{mics}" + ("?sync=1" if o.minutos else ""), "m") for i in range(mics)])
    if o.minutos:
        p["mode"] = "hand"
    p.update(fps=o.fps, size=o.size, each=not o.sin_cada)
    p["titles"] = [{"id": "t1", "a": "Persona 1", "b": "Rótulo"}]
    tmp = tempfile.mkdtemp(prefix="pf_medir_")
    d = Desk(tmp)
    end = []
    d.stopped.connect(end.append)

    def wait(f, s):
        t = time.monotonic()
        while not f() and time.monotonic() - t < s:
            app.processEvents()
            time.sleep(.01)
        return f()
    try:
        d.start(p)
        if not wait(lambda: d.state.get("cams") and all(c["ok"] for c in d.state["cams"].values()), 40):
            print("La mesa no ha arrancado:", d.state)
            return 1
        wait(lambda: False, 2)
        out = os.path.join(tmp, "g")
        c0, t0, n0 = cpu(d.proc.pid), time.monotonic(), {i: c["count"] for i, c in d.state["cams"].items()}
        d.record(out, "Medida")
        d.send(title="t1")
        mem = []
        for _ in range(max(1, round(o.seconds / 10))):
            wait(lambda: False, min(10, o.seconds))
            mem.append(memory(d.proc.pid))
        s, dt = d.state, time.monotonic() - t0
        used = (cpu(d.proc.pid) - c0) / dt
        d.stop()
        wait(lambda: end, 30)
        t = time.monotonic()
        r = FI.finish(out)
        conv = time.monotonic() - t
        n = r["frames"]
        print(f"{o.cams} cámaras + programa · {o.size} a {o.fps} · {dt:.0f} s" + (" · solo el programa" if o.sin_cada else ""))
        print(f"  imágenes de la mesa: {n} de {round(dt * o.fps)} · empezadas tarde {s['late']} ({s['late'] / max(1, n):.0%}) · perdidas al grabar {r['missed']}")
        print(f"  las cámaras dieron: {', '.join(str(round((c['count'] - n0[i]) / dt, 1)) for i, c in s['cams'].items())} por segundo (pedidas {o.fps_cams or o.fps})")
        print(f"  memoria: {mem[0]:.0f} MB al empezar, {mem[-1]:.0f} al acabar, {max(mem):.0f} como mucho")
        print(f"  cada imagen: {s['ms']} ms de {1000 / o.fps:.0f} · procesador: {used:.1f} núcleos de {os.cpu_count()}")
        size = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out))
        print(f"  disco: {size / dt * 3600 / 1e9:.1f} GB por hora · pasar a MP4: {conv:.1f} s · se quedó en AVI: {r['kept'] or 'nada'}")
        if o.minutos:
            gap = apart(out)
            print(f"  el sonido va por detrás de la imagen: {gap[:3]} ms al principio, {gap[-3:]} al final ({len(gap)} destellos)")
        given = [(c["count"] - n0[i]) / dt for i, c in s["cams"].items()]
        full = all(g >= .95 * min(o.fps, float(rate[k]) if k < len(rate) else o.fps) for k, g in enumerate(given))
        ok = full and s["late"] <= n * .02 and r["missed"] <= n * .005 and n >= dt * o.fps * .98
        print("  " + ("SÍ, a tiempo real" if ok else "NO llega: las cámaras simuladas no dieron todas sus imágenes" if not full else "NO llega a tiempo real"))
        return 0 if ok else 2
    finally:
        d.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
