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
        self.sh.switch(ENV)
        self.v = self.sh._ws_views()[ENV]
        self.sh._rights_timer.stop()                                     # la licencia de la prueba dura menos que el recorrido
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


class Paces(Walk):
    """Cada control de cada pantalla, pulsado con el mismo trabajo de partida."""

    def state(self) -> dict:
        self.still()
        v = self.v
        c = v.stage.cam
        im = self.st.sh.grab().toImage()
        im = im.convertToFormat(im.Format.Format_RGB32).scaled(W // 2, H // 2)
        doc = json.dumps([v.doc, [x.all() for x in (v.printers, v.materials)], v.cards.card, v.cards.drafts], sort_keys=True, default=str)
        return {"figura": hashlib.md5(doc.encode()).hexdigest(), "herramienta": str((len(self.st.opened), v.frame.current(), v.review.at, v.saving.where, v.plate.mode, v.cur, v.tray)),
                "vista": str((c.yaw, c.pitch, c.dist, list(c.target))),
                "dibujo": np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(np.int16).copy()}

    def install(self) -> None:
        super().install()
        QW.QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: (self.note("archivos", str(a[1] if len(a) > 1 else "")), ([], ""))[1])

    def deck_has(self, w) -> bool:
        d = self.deck()
        return d is not None and d.bar.isAncestorOf(w)

    def hold(self) -> None:
        self.v.save_now()
        self.saved = copy.deepcopy(self.v.doc)

    def base(self) -> None:
        v = self.v
        self.st.f.close_pop() if self.st.f.pop is not None else None
        for e in self.st.sh.findChildren(QW.QLineEdit, "mcRename"):
            e.finish(False)
        if not v.isVisible():
            self.st.sh.switch(ENV)
            self.st.wait(400)
        v.cards.drafts.clear()
        v.cards.card = {}
        if self.saved is not None and (v.doc != self.saved or v.hist is None):
            v.open_doc(copy.deepcopy(self.saved), go=False)
        v.review.at = "look"
        v.plate.mode = "move"
        v.frame.go("panel")
        for s in (v.sides.left, v.sides.right):
            s.fold.set_open(True)

    def save(self) -> None:
        with open(os.path.join(self.dest, f"print3d_{SIZE}_{RS.THEME}.json"), "w", encoding="utf-8") as f:
            json.dump({"tamaño": SIZE, "pulsado": self.rows, "no cabe": self.bad}, f, ensure_ascii=False, indent=1)
        n = [r for r in self.rows if r["hace"] == ["NADA"]]
        e = [r for r in self.rows if any("ERROR" in x for x in r["hace"])]
        print(f"{len(self.rows)} cosas · {len(n)} sin efecto · {len(e)} con error · {len(self.bad)} sitios donde algo no cabe", flush=True)
        self.told = (n, e)


def situations(w: Paces) -> list:
    v = w.v

    def at(key, *fns):
        def go():
            v.frame.go(key)
            w.st.wait(250)
            for f in fns:
                f()
                w.st.wait(250)
        return go

    def tray(m):
        return at("tray", lambda: v.plate.set_mode(m))

    def card(what):
        return lambda: v.edit_card(what, (v.printer() if what == "printer" else v.material()) or None)
    out = [("inicio", at("panel")), ("piezas", at("pieces")), ("revisar", at("review")), ("posturas", at("review", lambda: v.review.mode("pose"))), ("a mano", at("review", lambda: v.review.mode("hand"))),
           ("señalar una cara", at("review", lambda: v.review.mode("show"))), ("ahorrar", at("save"))]
    if v.printer().get("kind") == "resin":
        out += [("un agujero", at("save", lambda: v.saving.ask_hole()))]
    out += [(f"bandeja {n}", tray(m)) for n, m in (("mover", "move"), ("girar", "turn"), ("subir", "up"), ("en un hueco", "nest"), ("apilar", "stack"), ("colocar", "place"))]
    return [*out, ("resultado", at("result")), ("ficha de la impresora", card("printer")), ("ficha del material", card("material"))]


def walk() -> None:
    dest = sys.argv[1]
    os.makedirs(dest, exist_ok=True)
    st = Stage()
    w = Paces(st, dest)
    w.saved = None
    import ai_mode_ui as AMU
    AMU.set_mode(st.sh, "manual")                                        # sin la mascota, que se mueve sola
    v = st.v
    try:
        import faulthandler
        faulthandler.dump_traceback_later(900, repeat=True)              # si algo se queda esperando, dónde
        for name, make in (("vacío: inicio", lambda: v.frame.go("panel")), ("vacío: impresora", lambda: v.edit_card("printer")), ("vacío: material", lambda: v.edit_card("material"))):
            w.situation(name, make)
        for kind, pr, mt in (("resina", RESIN, GREY), ("hilo", WIRE, PLA)):
            st.job(pr, mt, name="Regalos de la feria" if kind == "resina" else "Recambios del taller")
            v.frame.go("tray")
            st.wait(600)
            w.hold()
            w.seen = set()
            for name, make in situations(w):
                w.situation(f"{kind}: {name}", make)
                w.save()
            if kind == "resina":
                w.frame = True
                w.situation("marco", lambda: v.frame.go("pieces"))
                w.frame = False
        v.new_project("Vacío")
        w.hold()
        w.seen = set()
        for k in ("pieces", "review", "save", "tray", "result"):
            w.situation("sin piezas: " + k, lambda k=k: v.frame.go(k))
    finally:
        w.save()
    for r in (*w.told[0], *w.told[1]):
        print("  ", r["situación"], "·", r["qué"], "·", r["hace"])
    for k, b in w.bad.items():
        print("  [", k, "]", *b, sep="\n      ")
    sys.stdout.flush()
    import aislar
    aislar._finish()
    os._exit(0)


if __name__ == "__main__" and "mirar" not in sys.argv:
    walk()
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
