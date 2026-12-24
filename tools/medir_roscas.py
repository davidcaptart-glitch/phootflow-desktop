"""Lo que tardan 1, 10 y 50 roscas M6 × 10 en FORMS, simplificadas y detalladas: python tools/medir_roscas.py [n…]

Calcular la pieza entera (motor y malla, en un proceso limpio cada vez), pintar cada imagen al girar la vista y exportar a STEP. Necesita el
motor y abre una ventana unos segundos. No toca las preferencias.
"""
import os
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa

from PySide6.QtWidgets import QApplication  # noqa: E402

from forms import doc as D  # noqa: E402
from forms import engine as E  # noqa: E402
from forms import export as X  # noqa: E402
from forms import holes as H  # noqa: E402
from forms import session as SS  # noqa: E402
from forms_canvas import FormsViewer  # noqa: E402
from forms_view import MESH  # noqa: E402
from sketch2d import model as M  # noqa: E402
from tests import forms_parts as P  # noqa: E402

GRID = {1: (1, 1), 10: (5, 2), 50: (10, 5)}


def plate(n: int) -> dict:
    """Una placa de 10 mm con `n` agujeros M6 modelados, sueltos (sin patrón): el caso más pesado."""
    nx, ny = GRID[n]
    d = D.new_part("Roscas")
    sk, _, _ = P.rect_sketch(w=12 * nx + 6, h=12 * ny + 6, dw=str(12 * nx + 6), dh=str(12 * ny + 6))
    D.add(d, "extrude", sketch=D.add(d, "sketch", plane="XY", sketch=sk), op="new", distance=10)
    with E.Engine() as e:
        top = {"face": P.face(P.call(e, d), "f2/end")["ref"]}
    sk = M.new_sketch()
    for k in range(n):
        M.add_constraint(sk, "fixed", [M.add_point(sk, 9 + 12 * (k % nx), 9 + 12 * (k // nx))])
    D.add(d, "hole", sketch=D.add(d, "sketch", plane=top, sketch=sk), **H.with_thread(H.plain(), "M", "M6", make="model"))
    return d


def main() -> None:
    app = QApplication.instance() or QApplication([])
    print("roscas  vista          calcular   por imagen   triángulos")
    for n in [int(x) for x in sys.argv[1:]] or GRID:
        part = plate(n)
        for simple in (True, False):
            with E.Engine() as e:
                e.call("rebuild", {"steps": []})               # que el arranque no cuente
                s = SS.Session(e, D.new_form("Roscas", part), MESH)
                s.simple = simple
                t = time.perf_counter()
                r = s.rebuild()
                calc = time.perf_counter() - t
                assert r and not r["failed"], (s.error, r and r["failed"])
                v = FormsViewer()
                v.resize(1200, 800)
                v.show()
                v.show_result(r, {}, True)
                app.processEvents()
                v.grabFramebuffer()
                ms = []
                for _ in range(15):
                    v.layout3d.cams[v.layout3d.active].orbit(4, 1)
                    t = time.perf_counter()
                    v.grabFramebuffer()
                    ms.append((time.perf_counter() - t) * 1000)
                print(f"{n:>6}  {'simplificada' if simple else 'detallada   '} {calc:>8.2f} s  {statistics.median(ms):>8.1f} ms  {r['mesh']['tris']:>9}", flush=True)
                v.release_gl()
                v.close()
        with E.Engine() as e, tempfile.TemporaryDirectory() as d:
            e.call("rebuild", {"steps": []})
            t = time.perf_counter()
            rep = X.export(e, part, os.path.join(d, "a.step"))
            print(f"{n:>6}  exportar a STEP (igual en las dos vistas): {time.perf_counter() - t:.2f} s, {rep['bytes'] / 1e6:.1f} MB", flush=True)


if __name__ == "__main__":
    main()
