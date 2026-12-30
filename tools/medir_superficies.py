"""Lo que tarda cada imagen al estirar una superficie en FORMS, en la ventana de verdad: python tools/medir_superficies.py [ancho x alto]

Una botella desde un tubo, con tres tirones. Una imagen = desde que llega el movimiento del ratón hasta que está pintado. Exacta = desde que se suelta hasta que el
motor ha rehecho la forma. El ratón se mueve por dentro; el de verdad no se toca. Con PERFIL=1, además, en qué se va el tiempo."""
import cProfile
import os
import pstats
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.medir_arrastres import app, at, mouse, wait  # noqa: E402
from PySide6.QtCore import QEvent  # noqa: E402
from forms_view import FormsView  # noqa: E402

PROF = os.environ.get("PERFIL", "")


def pull(w, name, a, b, n=60):
    """De `a` a `b` (en la pieza), en `n` movimientos."""
    v = w.v
    p, q = at(w, a), at(w, b)
    mouse(w, QEvent.MouseMove, p, False)
    v.repaint()
    t0 = time.perf_counter()
    mouse(w, QEvent.MouseButtonPress, p)
    grab = time.perf_counter() - t0
    each, prof = [], cProfile.Profile() if PROF else None
    for i in range(1, n + 1):
        t = time.perf_counter()
        prof and prof.enable()
        mouse(w, QEvent.MouseMove, p + (q - p) * i / n)
        app.processEvents()
        prof and prof.disable()
        each.append((time.perf_counter() - t) * 1000)
    print(f"{name}: coger {grab * 1000:.0f} ms · cada imagen {statistics.median(each):.1f} ms (p95 {sorted(each)[int(n * .95)]:.1f}, la peor {max(each):.1f}, la primera {each[0]:.1f})"
          f" · tirado {v.grips.held['v']:g} mm", flush=True)
    t = time.perf_counter()
    mouse(w, QEvent.MouseButtonRelease, q, False)
    wait(w)
    print(f"   exacta en {(time.perf_counter() - t) * 1000:.0f} ms", w.s.failed or "", {k: round(x, 1) if isinstance(x, float) else x for k, x in (w.s.shown or {}).get("body", {}).items() if k != "center"}, flush=True)
    if prof:
        pstats.Stats(prof).sort_stats("tottime").print_stats(18)


def main():
    from actions import registry
    registry.load_builtin()
    size = next((tuple(map(int, a.split("x"))) for a in sys.argv[1:] if "x" in a), (1600, 900))
    with tempfile.TemporaryDirectory() as cfg:
        w = FormsView(cfg)
        w.resize(*size)
        w.show()
        wait(w, 400)
        w.free_new("tube")
        wait(w, 300)
        w.ui.look("front")
        wait(w, 500)
        print("motor", w.has_engine, "herramienta", w.tool, "capa", type(w.v.grips).__name__, "vista", w.v.width(), "×", w.v.height(), flush=True)
        pull(w, "borde hacia dentro", (34, 0, 160), (14, 0, 160))
        pull(w, "borde hacia arriba", (0, -13.6, 160), (0, -13.6, 205))
        pull(w, "cintura", (34, 0, 62), (28, 0, 62))
        w.shutdown() if hasattr(w, "shutdown") else None


if __name__ == "__main__":
    main()
