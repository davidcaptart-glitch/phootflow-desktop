"""MOTION con muchas fotos grandes (dibujadas aquí mismo): cuánto tarda en abrir, cuánto cuesta cada imagen y cuánta memoria llega a usar.

    python tools/medir_motion_fotos.py [fotos=60] [megapíxeles=26] [exportar]"""
import os
import statistics
import sys
import tempfile
import time
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]


def photos(folder: str, n: int, mp: float) -> list[str]:
    import cv2
    import numpy as np
    w = int((mp * 1e6 * 1.5) ** .5)
    h = int(w / 1.5)
    rng, out = np.random.default_rng(1), []
    noise = cv2.resize(rng.integers(0, 60, (h // 4, w // 4, 3), np.uint8), (w, h))
    for i in range(n):
        a = cv2.add(noise, np.array([i * 37 % 190, i * 71 % 190, i * 113 % 190, 0], np.float64))
        out.append(os.path.join(folder, f"{i:03}.jpg"))
        cv2.imwrite(out[-1], a, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return out


def scene(paths):
    """Cada foto 1,5 s, creciendo, y siempre dos o tres a la vez."""
    import motion.model as M
    import motion.ops as O
    doc = M.new_project("Muchas fotos")
    for i, p in enumerate(paths):
        c = O.add_image(doc, p, 1.5, F(i, 2), F(3, 2))
        O.set_move(doc, [c["id"]], "in", "slide", dur=.4)
        O.set_value(doc, c["id"], "size", F(0), 1.0)
        O.set_value(doc, c["id"], "size", F(3, 2), 1.3)
    return doc


def main():
    from PySide6.QtGui import QGuiApplication

    import motion.model as M
    import motion.paint as P
    from bench_sesion import memory as mem
    n, mp = int((sys.argv[1:] or [60])[0]), float((sys.argv[2:] or [26])[0])
    app = QGuiApplication([])  # noqa: F841
    with tempfile.TemporaryDirectory() as d:
        paths = photos(d, n, mp)
        print(f"{n} fotos de {mp:g} MP, {sum(map(os.path.getsize, paths)) / 1e6:.0f} MB en el disco")
        doc, p = scene(paths), P.Painter()
        start = mem()[0]
        a = time.perf_counter()
        for x in paths:                                 # lo que hace el hilo de la ventana al abrir
            p.photos._base_rgb(x, p.photos.BASE_MIN)
        print(f"leerlas            {time.perf_counter() - a:.1f} s · memoria +{mem()[0] - start:.0f} MB")
        for turn in ("primera pasada", "segunda"):
            ms = []
            for i in range(M.frames(doc)):
                a = time.perf_counter()
                p.frame(doc, F(i) / M.fps_of(doc), 1920, 1080)
                ms.append((time.perf_counter() - a) * 1000)
            ms.sort()
            print(f"{turn:18} mediana {statistics.median(ms):.1f} ms · p95 {ms[int(len(ms) * .95)]:.0f} · peor {ms[-1]:.0f} · más de 40 ms: {sum(m > 40 for m in ms)} de {len(ms)}")
        print(f"memoria            +{mem()[0] - start:.0f} MB ahora, pico {mem()[1]:.0f} MB en total")
        if "exportar" in sys.argv:
            import motion.export as X
            for how in ("mp4", "mov"):
                a = time.perf_counter()
                e = X.Export(doc, os.path.join(d, "sale" + X.HOW[how]), d, how)
                print(how, e.start().wait(900), e.error, f"{time.perf_counter() - a:.0f} s para {M.frames(doc) / 25:.0f} s de vídeo,",
                      f"{os.path.getsize(e.path) / 1e6:.0f} MB" if e.path else "")


if __name__ == "__main__":
    main()
