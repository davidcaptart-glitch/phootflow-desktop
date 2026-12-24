"""Cuánto tarda SCULPT de punta a punta, del gesto a la imagen, en la ventana de verdad (necesita tarjeta gráfica).

    python tools/medir_sculpt_ventana.py [triángulos …]        # de partida, 100000 y 500000

Cada movimiento se mide desde que llega el ratón hasta que la tarjeta ha terminado de pintar (`glFinish`). Dibujo de prueba:
`tests/sculpt_drawing.py`.
"""
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "windows"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa
import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QSurfaceFormat  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import theme as T  # noqa: E402
import vector_model as VM  # noqa: E402
from sculpt_view import SculptView  # noqa: E402
from tests import sculpt_drawing as SD  # noqa: E402


def main() -> None:
    f = QSurfaceFormat.defaultFormat()
    f.setSwapInterval(0)                                      # sin esperar al refresco de la pantalla
    QSurfaceFormat.setDefaultFormat(f)
    app = QApplication(sys.argv[:1])
    app.setStyleSheet(T.QSS)
    tmp = temporales.carpeta("pf_medir_")
    w = SculptView(os.path.join(tmp, "cfg"))
    w._warn = w._info = print
    w.setAttribute(Qt.WA_ShowWithoutActivating)
    w.resize(1500, 900)
    w.show()
    v = w.viewer

    def wait(ms=100):
        t = time.time()
        while w.busy or time.time() - t < ms / 1000:
            app.processEvents()
            time.sleep(0.002)

    painted, paint = [0], v.paintGL

    def timed():
        paint()
        v.context().functions().glFinish()
        painted[0] += 1
    v.paintGL = timed

    def frame() -> float:
        t, n = time.perf_counter(), painted[0]
        v.update()
        while painted[0] == n:
            app.processEvents()
        return time.perf_counter() - t
    path = os.path.join(tmp, "Brote" + VM.EXT)
    VM.save(SD.character(), path)
    t = time.time()
    w.import_drawing(path)
    wait(0)
    print(f"traer el dibujo: {time.time() - t:.1f} s")
    w._save.stop()
    for want in [int(a) for a in sys.argv[1:]] or [100_000, 500_000]:
        t = time.time()
        w.set_detail(want)
        worst, last = 0.0, time.perf_counter()
        while w.busy:
            app.processEvents()
            now = time.perf_counter()
            worst, last = max(worst, now - last), now
            time.sleep(0.002)
        made = time.time() - t
        n = sum(len(m["tri"]) for m in w.model._mesh.values())
        first = frame()
        still = np.median([frame() for _ in range(10)])
        print(f"\n{n:,} triángulos: hacer la malla {made:.1f} s (la ventana, parada como mucho {worst * 1e3:.0f} ms); primera imagen "
              f"{first:.2f} s; una imagen quieta {still * 1e3:.0f} ms")
        w.look_front()
        for kind in ("inflate", "smooth", "grab", "pinch", "mask"):
            for px in (48, 160):
                w.set_brush(kind)
                v.px, v.strength = px, 0.35
                c = QPoint(v.width() // 2 + 40, round(v.height() * 0.66))
                QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, c)
                frame()
                calc, tot, pts, by = [], [], [], []
                for k in range(1, 41):
                    p = c + QPoint(round(60 * np.sin(k / 6)), round(k * 1.5))
                    t = time.perf_counter()
                    v.drag(p.x(), p.y())
                    calc.append(time.perf_counter() - t)
                    frame()
                    tot.append(time.perf_counter() - t)
                    pts.append(v.timing.get("points", 0))
                    by.append(v.timing.get("bytes", 0))
                t = time.perf_counter()
                QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, c)
                frame()
                end = time.perf_counter() - t
                q = np.percentile(tot, 95)
                t = time.perf_counter()
                w.undo()
                frame()
                back = time.perf_counter() - t
                w._seat.stop()
                w._save.stop()
                print(f"  {kind:8} {px:3} px  {int(np.median(pts)):6} puntos  cálculo {np.median(calc) * 1e3:5.1f} ms  gesto a imagen "
                      f"{np.median(tot) * 1e3:5.1f} ms (p95 {q * 1e3:5.1f})  envío {np.median(by) / 1e6:5.2f} MB  soltar {end * 1e3:4.0f}  "
                      f"deshacer {back * 1e3:4.0f} ms")
    w._save.stop()
    w.fresh = True
    w.close()


if __name__ == "__main__":
    main()
