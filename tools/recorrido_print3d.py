"""Pulsa de verdad todo lo que hay en IMPRESIÓN 3D, con la ventana entera y piezas hechas aquí, y apunta lo que hace cada cosa.

    python tools/recorrido_print3d.py <carpeta> [1366x768] [noche|dia] [solo=<situación>+<otra>]

Va como `recorrido_sculpt.py`, de donde salen los menús y diálogos que se cancelan solos. Las impresoras son inventadas, no de ningún fabricante; ningún
archivo se abre en otro programa. Queda `print3d_<tamaño>.json`."""
import copy
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.recorrido_sculpt as RS  # noqa: E402
from tools.recorrido_sculpt import H, SIZE, W, Menu, Walk, pump  # noqa: E402,F401
import numpy as np  # noqa: E402
import PySide6.QtWidgets as QW  # noqa: E402

ENV = "ws:print3d"
RESIN = {"name": "Cuba del estudio", "kind": "resin", "x_mm": 150, "y_mm": 90, "z_mm": 170, "margin_mm": 2, "layer_mm": 0.05, "lift_s": 6, "px_x": 3000, "px_y": 1800, "mirror": False}
GREY = {"name": "Resina gris", "kind": "resin", "density": 1.1, "price": 40, "per": "l", "min_wall_mm": 1.5, "exposure_s": 2.5, "bottom_exposure_s": 30, "bottom_layers": 5}
WIRE = {"name": "La de hilo", "kind": "filament", "x_mm": 220, "y_mm": 220, "z_mm": 220, "layer_mm": 0.2, "overhang_deg": 45, "nozzle_mm": 0.4, "margin_mm": 3}
PLA = {"name": "Hilo blanco", "kind": "filament", "density": 1.24, "price": 22, "per": "kg"}


# ---------------------------------------------------------------- piezas inventadas, cerradas y en mm
def loop(rings: list) -> tuple:
    """Une anillos de los mismos puntos; el último vuelve al primero (una pieza con hueco) o, si son puntos sueltos, se tapa."""
    n, p, t = len(rings[0]), np.concatenate(rings), []
    i, j = np.arange(n), (np.arange(n) + 1) % n
    for k in range(len(rings)):
        a, b = k * n, (k + 1) % len(rings) * n
        t += [np.column_stack([a + i, a + j, b + j]), np.column_stack([a + i, b + j, b + i])]
    return p.astype(float), np.concatenate(t)


def solid(rings: list) -> tuple:
    n, p, t = len(rings[0]), np.concatenate([*rings, [rings[0].mean(0)], [rings[-1].mean(0)]]), []
    i, j, last = np.arange(n), (np.arange(n) + 1) % n, (len(rings) - 1) * len(rings[0])
    for k in range(len(rings) - 1):
        a, b = k * n, (k + 1) * n
        t += [np.column_stack([a + i, a + j, b + j]), np.column_stack([a + i, b + j, b + i])]
    t += [np.column_stack([j, i, np.full(n, len(p) - 2)]), np.column_stack([last + i, last + j, np.full(n, len(p) - 1)])]
    return p.astype(float), np.concatenate(t)


def ring(r, z, n=96, turn=0.0):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    r = r(a) if callable(r) else np.full(n, float(r))
    return np.column_stack([r * np.cos(a + turn), r * np.sin(a + turn), np.full(n, float(z))])


def vase(h=70.0):
    """Un jarrón de gajos retorcidos, con su hueco."""
    def body(z, wall):
        k = z / h
        base = 19 + 9 * np.sin(np.pi * (0.12 + 0.75 * k)) - 5 * k
        return lambda a: base + 1.8 * np.abs(np.cos(4 * a)) - wall
    zs = np.linspace(0, h, 40)
    out = [ring(body(z, 0), z, turn=0.9 * z / h) for z in zs]
    inn = [ring(body(z, 2.6), z, turn=0.9 * z / h) for z in np.linspace(h, 3, 38)]
    return solid(out + inn)


def gear(r=17.0, h=9.0, teeth=16):
    out = lambda a: r + 2.2 * np.clip(3 * np.cos(teeth * a), -1, 1)  # noqa: E731
    return loop([ring(out, 0, 384), ring(out, h, 384), ring(5, h, 384), ring(5, 0, 384)])


def rook():
    """Un peón de ajedrez torneado."""
    prof = [(15, 0), (15, 3), (13, 5), (13, 7), (9, 11), (6.5, 20), (5.6, 28), (9.5, 31), (9.5, 33), (5, 35)]
    a = np.linspace(-1.1, 1.45, 18)
    prof += [(9.2 * np.cos(x), 42.5 + 9.2 * np.sin(x)) for x in a]
    return solid([ring(r, z, 72) for r, z in prof])


def hook():
    """Un gancho de pared: un tubo doblado."""
    path = np.array([[0, 0, 0], [0, 0, 12], [0, 0, 26], [4, 0, 36], [13, 0, 41], [22, 0, 38], [27, 0, 29], [27, 0, 22]], float)
    s, q = np.linspace(0, 1, len(path)), np.linspace(0, 1, 60)
    c = np.stack([np.interp(q, s, path[:, i]) for i in range(3)], 1)
    for _ in range(12):
        c[1:-1] = (c[:-2] + 2 * c[1:-1] + c[2:]) / 4
    d = np.gradient(c, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    y, a = np.array([0, 1.0, 0]), np.linspace(0, 2 * np.pi, 40, endpoint=False)
    return solid([m + 5 * (np.cos(a)[:, None] * np.cross(y, k) + np.sin(a)[:, None] * y) for m, k in zip(c, d)])


PIECES = {"Jarrón de gajos": vase, "Engranaje": gear, "Peón": rook, "Gancho de pared": hook}


def hook() -> None:
    """Mientras `space_frame` no llame a `set_air` (es de otra sesión), aquí se hace igual que lo haría."""
    import space_frame as SF
    if "print3d" not in SF.SLIM:
        SF.SLIM.add("print3d")
        was = SF.SpaceDeck.lay_extra

        def lay(self, d, show, m):
            was(self, d, show, m)
            if self.sid == "print3d":
                self.view.set_air(m)
                m[:] = [0, 0, 0, 0]
        SF.SpaceDeck.lay_extra = lay


class Stage(RS.Stage):
    """PhootFlow de verdad, con el marco nuevo y en IMPRESIÓN 3D, fuera de la vista."""

    def __init__(self):
        import shell_frame
        FC = RS.FrameCase
        FC.setUpClass()
        self.sh, self.f, self.cfg = FC.sh, FC.f, FC.cfg
        self.sh.move(6000, 40)
        self.sh.resize(W, H)
        shell_frame.set_on(self.sh, True)
        self.f.set_environment("PF-3D")
        hook()
        self.sh.switch(ENV)
        self.v = self.sh._ws_views()[ENV]
        self.opened = []
        self.v._start = self.opened.append
        self.v.qs.setValue("print3d/resin_seen", True)
        self.wait(700)

    def wait(self, ms: int = 300, most: float = 90) -> None:
        t, calm = time.time(), 0
        while time.time() - t < ms / 1000 or calm < 6 and time.time() - t < most:
            QW.QApplication.processEvents()
            calm = 0 if self.v.run.busy() else calm + 1
            time.sleep(.003)
        pump(3)

    def files(self, *names) -> list:
        from print3d import save as SV
        out = []
        for n in names or PIECES:
            f = os.path.join(self.cfg, n + ".3mf")
            if not os.path.exists(f):
                p, t = PIECES[n]()
                SV.save(f, [{"name": n, "pos": p, "tri": t}])
            out.append(f)
        return out

    def machine(self, pr: dict, mt: dict) -> None:
        v = self.v
        for what, lib, m in (("printer", v.printers, pr), ("material", v.materials, mt)):
            v.use_card(what, next((x for x in lib.all() if x["name"] == m["name"]), None) or lib.save(m))

    def job(self, pr=RESIN, mt=GREY, names=(), name="Regalos de la feria") -> None:
        self.v.new_project(name)
        self.machine(pr, mt)
        self.v.add_files(self.files(*names))
        self.wait(400)


def deck(st):
    import shell_frame_tasks as FT
    return FT.here(st.f)


if __name__ == "__main__" and "mirar" in sys.argv:
    st = Stage()
    dest = sys.argv[1]
    os.makedirs(dest, exist_ok=True)

    def shot(n):
        st.wait(900)
        st.sh.grab().save(os.path.join(dest, f"{SIZE}_{RS.THEME}_{n}.png"))
        print(n, flush=True)
    shot("0vacio")
    st.job()
    v = st.v
    for k in ("panel", "pieces", "review"):
        v.frame.go(k)
        shot(k)
    v.review.mode("pose")
    shot("review_pose")
    for k in ("save", "tray", "result"):
        v.frame.go(k)
        shot(k)
    v.edit_card("printer", v.printer())
    shot("cards")
    st.close()
    import aislar
    aislar._finish()
    os._exit(0)
