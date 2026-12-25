"""Mide la tablet (D-416) con una simulada en este PC: retraso del lápiz a verlo pintado y fotogramas por segundo.

    python tools/medir_tablet.py            # ventana de prueba de 1920×1200, sin enseñarla (offscreen)

El retraso cuenta: mandar el punto, dibujarlo en PhootFlow, leer la ventana, comprimir lo que cambia, recibirlo y descomprimirlo aquí. No
cuenta lo que tarde la tablet de verdad en leer su lápiz, descomprimir con su procesador ni refrescar su pantalla, ni la wifi."""
import math
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401


def main() -> None:
    import cv2
    import numpy as np
    from PySide6.QtGui import QImage, QPixmap

    from tests import test_tablet as TT
    b = TT.Base("setUp")
    b.setUp()
    try:
        b.w.resize(1920, 1200)
        n = np.random.default_rng(3).integers(0, 255, (300, 480, 3), np.uint8)      # algo con tanto detalle como una foto
        im = np.ascontiguousarray(cv2.GaussianBlur(cv2.resize(n, (1600, 1100), interpolation=cv2.INTER_CUBIC), (0, 0), 2))
        b.w.pad.pm = QPixmap.fromImage(QImage(im.data, 1600, 1100, 4800, QImage.Format_BGR888).copy())
        c = b.join()
        b.idle(1.5)
        t = time.perf_counter()
        for _ in range(20):
            b.t.screen.grab()
        print(f"Imagen {c.pic.shape[1]}×{c.pic.shape[0]} · leer la ventana {(time.perf_counter() - t) / 20 * 1000:.1f} ms")

        def stroke(rate, secs, whole=False):
            c.lat.clear()
            c.at.clear()
            c.sizes.clear()
            x, y = b.n(b.w.pad)
            c.pen("down", x, y)
            t0, i = time.perf_counter(), 0
            while (now := time.perf_counter() - t0) < secs:
                if now * rate >= i:
                    a = now * 5
                    c.pen("move", x + .2 * math.cos(a), y + .3 * math.sin(a * 1.3), .5 + .4 * math.sin(a * 2))
                    if whole:                               # como al mover o ampliar la foto: cambia todo el lienzo
                        b.w.pad.pm.scroll(3, 2, b.w.pad.pm.rect())
                    i += 1
                TT.app.processEvents()
                time.sleep(.0005)
            c.pen("up", x, y, 0)
            b.idle(.4)
            lat = sorted(c.lat)
            print(f"  {'todo el lienzo cambia' if whole else 'pintar'}, lápiz a {rate} puntos/s: retraso {statistics.median(lat):.0f} ms (peor 5 %: {lat[int(len(lat) * .95)]:.0f}) · "
                  f"{sum(1 for q in c.at if q - c.at[0] < secs) / secs:.0f} fotogramas/s · {sum(c.sizes) / 1024 / secs:.0f} KB/s · calidad {b.t.link.stream.level}")
        stroke(120, 4)
        stroke(240, 4)
        stroke(60, 4, True)
    finally:
        b.doCleanups()


if __name__ == "__main__":
    main()
