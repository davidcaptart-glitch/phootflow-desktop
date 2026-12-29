"""Lo que tarda cada imagen al arrastrar en FORMS con piezas grandes: python tools/medir_arrastres.py [caso…]

Casos: `pocos`, `cien`, `muchos` (una placa con 20, 100 y 300 agujeros en el mismo croquis; se tira de un lado y de un agujero), `contorno` (200 líneas y una
curva libre), `treinta` (30 operaciones: una línea del croquis y el fondo de un cajeado). Sin decir ninguno, todos. Todo sintético; abre una ventana y mueve el
ratón por dentro (el de verdad no se toca). Una imagen = lo que tarda la ventana desde que llega el movimiento hasta que está pintado y atiende al siguiente.
Coger = del primer movimiento a la primera imagen. Se ve la pieza = cuántas veces por segundo se rehace mientras se tira.
"""
import math
import os
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import numpy as np  # noqa: E402

from forms import doc as D  # noqa: E402
from forms import engine as E  # noqa: E402
from forms import gestures as G  # noqa: E402
from forms_view import FormsView  # noqa: E402
from render3d import gizmo as GZ  # noqa: E402
from sketch2d import model as M  # noqa: E402

MOVES = 60
PROF = os.environ.get("PERFIL", "")                            # con PERFIL=1, además, en qué se va el tiempo


def wait(w, ms=60):
    end = time.perf_counter() + 120
    quiet = time.perf_counter()
    while time.perf_counter() < end:
        app.processEvents()
        if w.busy or w._peeking:
            quiet = time.perf_counter()
        elif time.perf_counter() - quiet > ms / 1000:
            return
        time.sleep(0.002)


def at(w, p) -> QPointF:
    v = w.v
    x, y, a, b = v.layout3d.rects(v.width(), v.height())[v.layout3d.active]
    q, _ = GZ.project(v.layout3d.cams[v.layout3d.active], a, b, G.ZUP[:3, :3] @ np.array(p, float))
    return QPointF(x + q[0, 0], y + q[0, 1])


def mouse(w, kind, q, held=True) -> None:
    v = w.v
    e = QMouseEvent(kind, q, QPointF(v.mapToGlobal(q)), Qt.LeftButton if kind != QEvent.MouseMove else Qt.NoButton, Qt.LeftButton if held else Qt.NoButton, Qt.NoModifier)
    {QEvent.MouseMove: v.mouseMoveEvent, QEvent.MouseButtonPress: v.mousePressEvent, QEvent.MouseButtonRelease: v.mouseReleaseEvent}[kind](e)


def drag(w, name: str, a, b) -> None:
    p, q, v = at(w, a), at(w, b), w.v
    seen = [0]
    for fn in ("trial_body", "tool_ghost"):
        def count(*args, old=getattr(type(v), fn), **kw):
            seen[0] += args[0] is not None
            return old(v, *args, **kw)
        setattr(v, fn, count)
    mouse(w, QEvent.MouseMove, p, False)
    v.repaint()
    mouse(w, QEvent.MouseButtonPress, p)
    t, hand, paint, took = [], [], [], 0
    held = lambda: bool((v.open and v.open.held and v.open.held["drag"]) or (v.grips and v.grips.held and v.grips.held["moved"]))  # noqa: E731
    start = time.perf_counter()
    if PROF:
        import cProfile
        import pstats
        pr = cProfile.Profile()
        pr.enable()
    for k in range(1, MOVES + 1):
        f = 0.5 - 0.5 * math.cos(math.pi * 2 * k / MOVES)       # va y vuelve
        t0 = time.perf_counter()
        mouse(w, QEvent.MouseMove, p + (q - p) * f)
        t1 = time.perf_counter()
        app.processEvents()                                     # se pinta y se recoge lo que haya terminado el motor
        t3 = time.perf_counter()
        t.append((t3 - t0) * 1000)
        took = took or held() and k
        hand.append((t1 - t0) * 1000)
        paint.append((t3 - t1) * 1000)
        time.sleep(max(0.0, 0.008 - (t3 - t0)))
    total = time.perf_counter() - start
    if PROF:
        pr.disable()
        pstats.Stats(pr).sort_stats("cumulative").print_stats(45)
    ok, took = held(), took or 1
    first, rest = max(t[:took]), sorted(t[took:])
    med = statistics.median
    print(f"  {name:<34} coger {first:7.0f} ms | imagen {med(rest):6.1f} ms, p95 {rest[int(len(rest) * .95)]:6.1f}, peor {rest[-1]:6.1f} | cuenta {med(hand[took:]):6.1f}, pintar {med(paint[took:]):6.1f}"
          f" | se ve la pieza {seen[0] / total:4.1f}/s" + ("" if ok else "  ¡NO SE HA COGIDO!"), flush=True)
    if v.open:
        v.open.drop()
    elif v.grips:
        v.grips.drop()
    v._press = None if hasattr(v, "_press") else None
    mouse(w, QEvent.MouseButtonRelease, p, False)
    for fn in ("trial_body", "tool_ghost"):
        delattr(v, fn)
    wait(w)


def around(w) -> None:
    """Sin tirar de nada: pasar el ratón por encima del croquis y girar la vista."""
    v = w.v
    for name, fn in (("pasar el ratón por encima", lambda k: mouse(w, QEvent.MouseMove, QPointF(v.width() * (0.25 + k / 120), v.height() * (0.45 + 0.1 * math.sin(k / 5))), False)),
                     ("girar la vista", lambda k: (v.layout3d.cams[v.layout3d.active].orbit(1.0, 0.0), v.update()))):
        app.processEvents()
        t = []
        for k in range(MOVES):
            t0 = time.perf_counter()
            fn(k)
            app.processEvents()
            t.append((time.perf_counter() - t0) * 1000)
            time.sleep(0.004)
        t.sort()
        print(f"  {name:<34} imagen {statistics.median(t):6.1f} ms, p95 {t[int(len(t) * .95)]:6.1f}, peor {t[-1]:6.1f}", flush=True)


def holes(n: int):
    """Placa con `n` agujeros en su mismo croquis, todos con cota. → (pieza, croquis, un punto de cada cosa)."""
    side = math.ceil(math.sqrt(n * 1.5))
    rows = math.ceil(n / side)
    W, H = 12 * side + 12, 12 * rows + 12
    p = D.new_part()
    f = G.draw_rect(p, "XY", (0, 0), (W, H))
    sk = D.get(p, f)["sketch"]
    for k in range(n):
        o = M.add_point(sk, 12 + 12 * (k % side), 12 + 12 * (k // side))
        M.add_constraint(sk, "fixed", [o])
        M.add_dim(sk, "diameter", [M.add_circle(sk, o, 3)], value=6, driving=True)
    D.add(p, "extrude", sketch=f, op="new", distance=6)
    return p, f, W, H


def outline(n: int):
    p, sk = D.new_part(), M.new_sketch()
    pts = [M.add_point(sk, 100 * math.cos(math.pi * k / n) * (1 + .03 * (k % 2)), -60 * math.sin(math.pi * k / n) * (1 + .03 * (k % 2))) for k in range(n + 1)]
    for a, b in zip(pts, pts[1:]):
        M.add_line(sk, a, b)
    from sketch2d.spline import spline_through
    s = spline_through([M.xy(sk, pts[-1]), (-60, 40), (0, 55), (60, 40), M.xy(sk, pts[0])])
    M.add_bspline(sk, s["poles"], s["degree"], s["knots"])
    f = D.add(p, "sketch", plane="XY", sketch=sk)
    D.add(p, "extrude", sketch=f, op="new", distance=6)
    return p, f


def main() -> int:
    want = sys.argv[1:] or ["pocos", "cien", "muchos", "contorno", "treinta"]
    engine = E.Engine()
    w = FormsView(tempfile.mkdtemp(), engine)
    w._warn = w._info = lambda t: print("  AVISO", t)
    w._ask = lambda t: True
    w.v.said.connect(lambda t: print("  DICE", t))
    w.resize(1500, 900)
    w.show()
    wait(w, 200)

    def show(part, name):
        w.finish_sketch()
        w._set_doc(D.new_form("Medir", part), False)
        wait(w)
        w.ui.fit()
        wait(w)
        s = w.s.shown
        print(f"{name}: {len(w.v.shown.tri)} triángulos, {len(w.v.shown.lines)} aristas, "
              f"rehacerla entera {w.s.result.get('ms', 0):.0f} ms, fallos {len(w.s.failed)}", flush=True)
    for key, n in (("pocos", 20), ("cien", 100), ("muchos", 300)):
        if key in want:
            p, f, W, H = holes(n)
            show(p, f"Placa con {n} agujeros en un croquis")
            w.open_sketch(f)
            wait(w)
            hit = lambda q: w.v.open.ents.get(w.v.open.hit(at(w, q).x(), at(w, q).y()), {}).get("type")  # noqa: E731
            spots = [(a, b) for t in (k / 97 for k in range(3, 95)) for a, b in (((W, H * t, 0), (W + 25, H * t, 0)), ((W * t, 0, 0), (W * t, -25, 0)), ((0, H * t, 0), (-25, H * t, 0)), ((W * t, H, 0), (W * t, H + 25, 0)))]
            drag(w, "un lado de la placa", *next(q for q in spots if hit(q[0]) == "line"))      # donde no lo tape el rótulo de una cota
            spots = [((12 + 12 * i + 3 * c, 12 + 12 * j + 3 * s, 0), (12 + 12 * i + (4 + W / 60) * c, 12 + 12 * j + (4 + W / 60) * s, 0)) for j in range(6) for i in range(8) for c, s in ((0, -1), (1, 0), (-1, 0), (0, 1))]
            drag(w, "un agujero", *next(q for q in spots if hit(q[0]) == "circle"))
            around(w)
            if key == "pocos":
                drag(w, "la esquina", (W, H, 0), (W + 15, H + 10, 0))
    if "contorno" in want:
        p, f = outline(200)
        show(p, "Contorno de 200 líneas y una curva libre")
        w.open_sketch(f)
        wait(w)
        drag(w, "la curva libre", (0, 55, 0), (5, 70, 0))
        a, b = (np.array(M.xy(D.get(p, f)["sketch"], q)) for q in (lambda e: (e["a"], e["b"]))([e for e in D.get(p, f)["sketch"]["entities"] if e["type"] == "line"][100]))
        c = (a + b) / 2
        drag(w, "una línea del contorno", (*c, 0), (*(c * 1.15), 0))
    if "treinta" in want:
        from tools.medir_forms import thirty
        s = thirty(engine)
        show(s.part, "Pieza de 30 operaciones")
        f = next(x for x in w.part["features"] if x["type"] == "sketch")
        w.open_sketch(f["id"])
        wait(w)
        drag(w, "un lado del croquis", (160, 40, 0), (172, 40, 0))
        w.finish_sketch()
        wait(w)
        for x in [x for x in w.part["features"] if x["type"] in ("extrude", "hole")][:3]:
            w.select(x["id"])
            wait(w)
            g = w.v.grips and w.v.grips.items
            if g:
                a = np.array(g[0].at, float)
                drag(w, f"{w.op_name(x['id'])}, su asa", a, a + np.array(getattr(g[0], "dir", (0, 0, 1)), float) * 8)
    w.close()
    engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
