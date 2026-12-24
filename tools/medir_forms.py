"""Tiempos de FORMS (prueba de concepto, §9.1): python tools/medir_forms.py [ops]

`ops` = solo lo que tarda cada operación en una pieza de verdad, sin abrir ventana.
Arranque del motor, una pieza de 30 operaciones (rehacerla entera y soltar un empujón) y lo que tarda cada imagen en las
cuatro vistas: al arrastrar y con 500.000 triángulos. Todo sintético. Abre una ventana unos segundos; necesita el motor
(`PHOOTFLOW_OCCT`). El tiempo de cada imagen incluye rótulos y traerla de la tarjeta: es un máximo.
"""
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from forms import doc as D  # noqa: E402
from forms import engine as E  # noqa: E402
from forms import gestures as G  # noqa: E402
from forms import session as SS  # noqa: E402
from forms_canvas import FormsViewer  # noqa: E402
from forms_view import MESH  # noqa: E402
from render3d import scene as SC  # noqa: E402
from tests import forms_parts as P  # noqa: E402


def thirty(e) -> SS.Session:
    """Placa con 11 taladros, un cajeado y 4 esquinas redondeadas: 30 operaciones."""
    s = SS.Session(e, D.new_form("Placa", P.plate(ancho=160, alto=80, grueso=12)[0]), MESH)
    s.rebuild()
    d = s.part
    top = P.face(s.shown, "f2/end")
    corners = [P.edge(s.shown, (x, y, 6)) for x in (0, 160) for y in (0, 80)]
    for k in range(11):
        D.add(d, "hole", sketch=G.draw_circle(d, top, (12 + 13 * k, 15), 3), diameter=6, depth=None if k % 2 else 5)
    G.pull(d, G.draw_rect(d, top, (30, 35), (120, 65)), -4)
    for c in corners:
        G.round_edges(d, [c], 5)
    r = s.rebuild()
    assert len(d["features"]) == 30 and not r["failed"] and r["body"]["valid"], r["failed"]
    return s


def ms(fn, n: int) -> str:
    t = []
    for k in range(n):
        a = time.perf_counter()
        fn(k)
        t.append((time.perf_counter() - a) * 1000)
    return f"mediana {statistics.median(t):.1f} ms, peor {max(t):.1f} ms ({n})"


def piece(e) -> tuple[SS.Session, list]:
    """Un soporte con todo: caja con chaflán y redondeos, vaciada, rejilla de 24 taladros, ranuras repetidas, simetría."""
    s = SS.Session(e, D.new_form("Soporte", P.plate(ancho=120, alto=80, grueso=30)[0]), MESH)
    s.rebuild()
    t = []

    def step(name, fn):
        a = time.perf_counter()
        r = s.change(name, fn)
        t.append((name, (time.perf_counter() - a) * 1000))
        assert r and not r["failed"] and r["body"]["valid"], (name, s.error, r and r["failed"])

    step("4 redondeos", lambda d: G.round_edges(d, [P.edge(s.shown, (x, y, 15)) for x in (0, 120) for y in (0, 80)], 6))
    wall = lambda d: D.add(d, "shell", thickness=3, open=[P.face(s.shown, "f2/end")["ref"]])  # noqa: E731
    step("Vaciar", wall)
    s.undo()
    step("Chaflán de todo el borde", lambda d: D.add(d, "chamfer", distance=1, edges=[P.edge(s.shown, (60, 0, 0))["ref"]]))
    step("Vaciar con un chaflán menor que la pared", wall)
    floor = P.face(s.shown, "f5/in/(f2/start)")

    def hole(d):
        sk, _ = P.circle_sketch([((15, "15"), (15, "15"), None)])
        D.add(d, "hole", sketch=D.add(d, "sketch", plane={"face": floor["ref"]}, sketch=sk), diameter=5, depth=None)
    step("Taladro", hole)
    step("Rejilla de 6 × 4", lambda d: D.add(d, "linear", of=["f7"], dir="X", step=12, count=6, dir2="Y", step2=12, count2=4))

    def slot(d):
        from sketch2d import model as M
        sk = M.new_sketch()
        M.add_line(sk, M.add_point(sk, 92, 15), M.add_point(sk, 108, 15))
        D.add(d, "slot", sketch=D.add(d, "sketch", plane={"face": floor["ref"]}, sketch=sk), width=5, depth=None)
    step("Ranura", slot)
    step("Ranura × 5", lambda d: D.add(d, "linear", of=["f10"], dir="Y", step=10, count=5))
    step("Simetría de toda la pieza", lambda d: D.add(d, "mirror", of="body", plane="YZ"))
    step("Cambiar el ancho (rehace todo)", lambda d: D.set_param(d, "ancho", 124))
    return s, t


def ops() -> None:
    with E.Engine() as e:
        e.start()
        runs = [piece(e)[1] for _ in range(3) if e.call("forget") is not None]
    for k, (name, _) in enumerate(runs[0]):
        v = [r[k][1] for r in runs]
        print(f"{name}: mediana {statistics.median(v):.0f} ms, peor {max(v):.0f} ms")


def main() -> None:
    if "ops" in sys.argv[1:]:
        return ops()
    app = QApplication(sys.argv)
    t = []
    for _ in range(3):
        a = time.perf_counter()
        with E.Engine() as e:
            e.start()
            t.append(time.perf_counter() - a)
    print("Arranque del motor:", " · ".join(f"{x:.2f} s" for x in t))
    with E.Engine() as e:
        s = thirty(e)
        print("30 operaciones, cambiar la primera cota y rehacer todo:",
              ms(lambda k: s.change("a", lambda d: D.set_param(d, "ancho", 161 + k)), 9))
        assert not s.failed
        face = lambda: P.face(s.shown, "f2/side/e6")  # noqa: E731
        print("30 operaciones, soltar un empujón:", ms(lambda k: s.change("p", lambda d: G.push(d, face(), 1)), 9))
        print("30 operaciones, soltar un empujón de la tapa (rehace todo):",
              ms(lambda k: s.change("p", lambda d: G.push(d, P.face(s.shown, "f2/end"), 0.5)), 9))
        assert not s.failed
        v = FormsViewer()
        v.resize(1600, 1000)
        v.set_mode("quad")
        v.show()
        v.show_result(s.shown, refit=True)
        for _ in range(10):
            app.processEvents()
            time.sleep(0.02)
        v.grabFramebuffer()
        i = next(k for k, f in enumerate(v.shown.faces) if "f2/side/e6" in f["names"])
        x0, y0, w, h = v.layout3d.rects(v.width(), v.height())[v.layout3d.main]
        q = next((x0 + x, y0 + y) for x in range(5, w, 15) for y in range(5, h, 15)
                 if (hit := v.pick(x0 + x, y0 + y)) and hit["face"] == i)
        a = time.perf_counter()
        assert v.begin_push(*q)
        print(f"Coger la cara: {(time.perf_counter() - a) * 1000:.1f} ms")
        v.grabFramebuffer()
        print("Arrastrar en cuatro vistas, 1600×1000:", ms(lambda k: (v.drag_push(q[0] + k, q[1]), v.grabFramebuffer()), 120))
        v.cancel_push()
        n = 501
        u, w2 = np.meshgrid(np.linspace(0, 2 * np.pi, n), np.linspace(0, np.pi, n))
        r = 50 + 3 * np.sin(9 * u) * np.sin(7 * w2)
        pos = np.stack([r * np.sin(w2) * np.cos(u), r * np.cos(w2), r * np.sin(w2) * np.sin(u)], -1).reshape(-1, 3)
        g = np.arange((n - 1) * n).reshape(n - 1, n)[:, :-1].reshape(-1)
        tri = np.vstack([np.c_[g, g + 1, g + n], np.c_[g + 1, g + n + 1, g + n]])
        sc = SC.new_scene()
        SC.add_object(sc, SC.prim(pos, tri, face=np.zeros(len(tri), int)), "Bola")
        v.shown = None
        v.set_scene(sc)
        v.grabFramebuffer()
        cam = v.layout3d.cams[v.layout3d.main]
        print(f"Cuatro vistas con {len(tri)} triángulos:", ms(lambda k: (cam.orbit(2, 0), v.grabFramebuffer()), 120))

        def only(_k):
            cam.orbit(2, 0)
            v.makeCurrent()
            v.r.draw(v._panes(v.width(), v.height()), v.width(), v.height(), v.defaultFramebufferObject())
            v.context().functions().glFinish()
        print("  solo dibujar, hasta que la tarjeta acaba:", ms(only, 120))
        print("  elegir con el ratón:", ms(lambda k: v.pick(x0 + 300 + k, y0 + 250), 5))
        v.release_gl()
        v.close()


if __name__ == "__main__":
    main()
