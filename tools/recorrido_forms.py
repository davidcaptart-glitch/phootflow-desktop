"""Pulsa de verdad todo lo que hay en FORMS, con la ventana entera y piezas hechas aquí, y apunta lo que hace cada cosa.

    python tools/recorrido_forms.py <carpeta> [1366x768] [noche|dia] [solo=<situación>]

Va como `recorrido_sculpt` (la forma de pulsar y de apuntar es la suya): en cada situación, cada botón, casilla, lista, número y entrada de menú. Los
diálogos se cancelan. Queda `forms_<tamaño>.json` con lo que hizo cada uno, los errores, lo que no hizo nada y lo que no cabe."""
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.recorrido_sculpt import H, ONLY, SIZE, THEME, W, Menu, Stage, Walk  # noqa: E402,F401
import numpy as np  # noqa: E402
import PySide6.QtWidgets as QW  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import forms_sketch_start as SKN  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402


class Forms(Stage):
    def __init__(self):
        import shell_frame
        FrameCase.setUpClass()
        self.sh, self.f, self.cfg = FrameCase.sh, FrameCase.f, FrameCase.cfg
        self.sh.move(6000, 40)
        self.sh.resize(W, H)
        shell_frame.set_on(self.sh, True)
        self.f.set_environment("PF-3D")
        self.sh.switch("forms")
        self.v = self.sh.made("forms")
        self._grab = self.sh.grab
        self.sh.grab = self.grab
        self.wait(700)

    def grab(self) -> QPixmap:
        """La ventana entera. Qt no pinta, al copiarla, lo que el visor dibuja encima del 3D (asas, medidas, el cubo): se pone donde nada lo tapa."""
        pm = self._grab()
        a = self.v.asm
        vw = (a.ui if a is not None else self.v.ui).viewer
        if not vw.isVisible() or not vw.isValid():
            return pm

        def arr(im):
            im = im.convertToFormat(im.Format.Format_RGB32)
            return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.width(), 4)[..., :3].copy()
        at, full, plain, top = vw.mapTo(self.sh, QPoint(0, 0)), pm.toImage().convertToFormat(QImage.Format_RGB32), arr(vw.grab().toImage()), arr(vw.grabFramebuffer())
        k = pm.devicePixelRatio()
        x, y = round(at.x() * k), round(at.y() * k)
        out = arr(full)
        zone = out[max(y, 0):y + plain.shape[0], max(x, 0):x + plain.shape[1]]
        plain, top = (z[max(-y, 0):, max(-x, 0):][:zone.shape[0], :zone.shape[1]] for z in (plain, top))
        if plain.shape == zone.shape == top.shape:
            over = np.zeros(zone.shape[:2], bool)                                    # lo que flota encima (una tarjeta, un aviso) se deja como está
            for c in vw.children():
                if c.isWidgetType() and c.isVisible():
                    g = c.geometry()
                    x0, y0 = round(g.x() * k) + min(x, 0), round(g.y() * k) + min(y, 0)
                    over[max(y0, 0):max(y0 + round(g.height() * k), 0), max(x0, 0):max(x0 + round(g.width() * k), 0)] = True
            free = (abs(zone.astype(int) - plain) <= 6).all(axis=2) & ~over
            zone[free] = top[free]
            k2 = zone.sum(2) / np.maximum(plain.sum(2, dtype=int), 1)                    # la sombra de un panel sobre el dibujo: oscurece lo de debajo, no lo cambia
            shade = ~free & ~over & (k2 > .5) & (k2 < 1) & (abs(zone - plain * k2[..., None]) <= 4).all(axis=2)
            zone[shade] = np.uint8(top[shade] * k2[shade][:, None])
        out = np.ascontiguousarray(np.dstack([out, np.full(out.shape[:2], 255, np.uint8)]))
        got = QPixmap.fromImage(QImage(out.data, out.shape[1], out.shape[0], QImage.Format_RGB32).copy())
        got.setDevicePixelRatio(k)
        return got

    def busy(self) -> bool:
        a = self.v.asm
        return bool(self.v.busy or a is not None and a.busy)

    def wait(self, ms: int = 300) -> None:
        t = time.time()
        while time.time() - t < ms / 1000 or self.busy() and time.time() - t < 60:
            QW.QApplication.processEvents()
            time.sleep(.003)
        pump(3)

    # ------------------------------------------------ piezas inventadas
    def put(self, doc) -> None:
        if self.v.inside is not None:                                    # editando una pieza dentro de su ensamblaje: se cancela, como con su botón
            self.v.inside.cancel()
            self.wait(400)
        self.v.leave_assembly()
        self.v._set_doc(doc, False)
        self.v.started = True
        self.wait(200)
        self.v.ui.set_mode("single")
        self.v.ui.look("persp")
        self.v.ui.fit()
        self.v.changed.emit()
        self.wait(250)

    def docs(self) -> dict:
        from forms import doc as D
        from forms import sheet as S
        from tests.test_forms_sheet import add, disc, rect
        from tests.test_forms_weld import table
        plate = D.new_form("Soporte de eje")
        q = D.first(plate)
        add(q, rect(0, 0, 90, 60), "XY", 10)
        add(q, disc(45, 30, 20), "XY", 34, op="add")
        add(q, disc(45, 30, 11), "XY", 40, op="cut")
        for x in (12, 78):
            for y in (12, 48):
                add(q, disc(x, y, 4), "XY", 12, op="cut")
        sheet = D.new_form("Escuadra de chapa")
        p = D.first(sheet)
        add(p, S.profile([28, (90, 3), 44, (90, 3), 60], 2.0), "XZ", 90)          # tres tramos y dos pliegues
        for x in (-20, 12):
            for y in (-20, -70):
                add(p, disc(x, y, 4.5), "XY", 200, op="cut", both=True)
        weld = table()[0]
        for d in (plate, sheet, weld):
            D.first(d)["material"] = "Acero S235"
        return {"piece": plate, "sheet": sheet, "weld": weld}

    def assembly(self) -> None:
        """Dos soportes, uno boca abajo, y el eje que los une."""
        from forms import doc as D
        from forms import store as ST
        from tests.test_forms_sheet import add, disc
        v = self.v
        d = D.new_form("Eje")
        add(D.first(d), disc(0, 0, 10.8), "XY", 104)
        D.first(d)["material"] = "Acero S235"
        ST.STORE.save(v.cfg, d)
        plate = self.docs()["piece"]
        ST.STORE.save(v.cfg, plate)
        self.put(plate)
        v.new_assembly_with()
        self.until(lambda: v.asm is not None and len(v.asm.doc["copies"]) == 1)
        a = v.asm
        for n, fid in ((2, a.doc["parts"][0]["link"]["id"]), (3, d["id"])):
            a.add_form(fid)
            self.until(lambda n=n: len(a.doc["copies"]) == n)
        def lay(s):
            s.move(s.doc["copies"][1]["id"], [1, 0, 0, 0, 0, -1, 0, 60, 0, 0, -1, 104])
            s.move(s.doc["copies"][2]["id"], [1, 0, 0, 45, 0, 1, 0, 30, 0, 0, 1, 0])
        a.do("Colocar", lay)
        a.do("Cambiar el nombre", lambda s: s.change("Cambiar el nombre", lambda d: d.update(name="Columna con eje")))
        self.wait(500)
        a.ui.fit()
        self.wait(200)

    def until(self, ok) -> None:
        for _ in range(1200):
            self.wait(100)
            if ok():
                return
        raise RuntimeError("la ventana no ha terminado")


class FormsWalk(Walk):
    make_doc = None

    def front(self):
        return self.v.asm or self.v

    def viewer(self):
        a = self.v.asm
        return (a.ui if a is not None else self.v.ui).viewer

    def state(self) -> dict:
        self.still()
        v, a, vw = self.v, self.v.asm, self.viewer()
        lay = vw.layout3d
        cams = lay.cams.values() if isinstance(lay.cams, dict) else lay.cams
        view = [(c.yaw, c.pitch, getattr(c, "dist", 0), str(getattr(c, "target", ""))) for c in cams]
        doc = json.dumps([v.s.doc, a.doc if a is not None else None], sort_keys=True, default=str)
        im = self.st.sh.grab().toImage()
        im = im.convertToFormat(im.Format.Format_RGB32).scaled(W // 2, H // 2)
        return {"figura": hashlib.md5(doc.encode()).hexdigest(), "herramienta": f"{v.tool} {a and a.tool} {bool(v.skt)} {sorted(map(str, vw.nodes))} {len(vw.faces)}",
                "vista": str((view, lay.mode, lay.active, vw.mode if hasattr(vw, "mode") else "")),
                "dibujo": np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(np.int16).copy()}

    def controls(self) -> list:
        return [w for w in super().controls() if type(w).__name__ != "QTabBar"]

    def deck_has(self, w) -> bool:
        d = self.deck()
        return any(g.isAncestorOf(w) for g in (d.bar, d.panel, *getattr(d, "extra", ()), *getattr(d, "rows_w", ())) if isinstance(g, QW.QWidget))

    def base(self) -> None:
        for t in QW.QApplication.topLevelWidgets():
            if t is not self.st.sh and t.isVisible() and isinstance(t, QW.QDialog):
                t.close()
        if self.st.sh.made("forms") is not self.v or not self.v.isVisible():
            self.st.sh.switch("forms")
            self.st.wait(400)
        h = getattr(self.st.sh, "history_host", None)
        if h is not None:                             # los paneles que abrió la prueba anterior tapan la pieza
            h.show_strip(False)
            h.show_collab(False)
        self.make_doc()

    def save(self, last: bool = True) -> None:
        import contextlib
        import io
        with contextlib.nullcontext() if last else contextlib.redirect_stdout(io.StringIO()):
            super().save()
        was, now = (os.path.join(self.dest, f"{n}_{SIZE}.json") for n in ("sculpt", "forms"))
        os.replace(was, now)


def situations(w: FormsWalk) -> list:
    """(nombre, documento, cómo se llega): cada herramienta de cada fila, por donde la pulsa la gente."""
    import forms_frame as OF
    v, st = w.v, w.st

    def tool(kind, key, t):
        def go():
            d = w.deck()
            if kind in d.picks and d.bar_of() != kind:
                d.picks[kind].click()
                st.wait(200)
            if d.task != key:
                d.press(key)
                st.wait(200)
            if t and w.front().tool != t:
                d.pick(t)
                st.wait(300)
        return go

    def sketch(key="", t=""):
        def go():
            v.open_sketch(next(f["id"] for f in v.part["features"] if f["type"] == "sketch"))
            st.wait(400)
            if key:
                tool("sketch", key, "" if key == "rules" else t)()
        return go

    def chosen():
        vw = w.viewer()
        if w.front() is v.asm:                                           # la pieza elegida, con lo que se puede hacer con ella
            v.asm.select([v.asm.doc["copies"][1]["id"]])
            return
        x, y = vw.width() // 2, vw.height() // 2
        for dx, dy in ((0, 0), (0, 40), (60, 0), (-60, 20), (0, -40), (120, 40)):
            QTest.mouseClick(vw, Qt.LeftButton, Qt.NoModifier, QPoint(x + dx, y + dy))
            st.wait(200)
            if vw.faces or vw.nodes or getattr(vw, "chosen_faces", list)():
                return
        print("NO SE HA ELEGIDO NADA")
    out = [("marco", "piece", lambda: None), ("inicio", "", lambda: None)]
    for kind in ("piece", "sheet", "weld", "asm"):
        out += [(f"{kind}: parada", kind, tool(kind, "select", "") if kind == "sheet" else lambda: None), (f"{kind}: elegida", kind, chosen),
                (f"{kind}: árbol", kind, lambda: w.deck().open("tree"))]
        for key in OF.BARS[kind]:
            out += [(f"{kind}: {key} {t}", kind, tool(kind, key, t)) for t in OF.ROWS[kind][key] if t not in ("vector", *(k for k in OF.ROWS[kind][key] if k in SKN.PLANES))]
    out.append(("croquis: parado", "piece", sketch()))
    out += [(f"croquis: {key} {t}", "piece", sketch(key, t)) for key in ("line", "rect", "circle", "arc", "polygon", "touch", "rules") for t in OF.ROWS["sketch"][key][:2 if key == "touch" else 1]]
    return out


def main() -> None:
    dest = sys.argv[1]
    os.makedirs(dest, exist_ok=True)
    st = Forms()
    w = FormsWalk(st, dest)
    v = st.v
    v._ask = lambda t: (w.note("pregunta", str(t)), False)[1]
    v._warn = v._info = lambda t, *_a: w.note("aviso", str(t))
    say = v.ui.say
    v.ui.say = lambda t, *a, **k: (w.note("dice", str(t)), say(t, *a, **k))[1]
    import ai_mode_ui as AMU
    AMU.set_mode(st.sh, "manual")
    docs = st.docs()

    def doc_of(kind):
        import copy
        if kind == "asm":
            return st.assembly
        if not kind:
            return lambda: (v.leave_assembly(), v.new_doc(), st.wait(300))
        return lambda: st.put(copy.deepcopy(docs[kind]))
    try:
        for name, kind, make in situations(w):
            w.frame = name == "marco"
            w.make_doc = doc_of(kind)
            if "mirar" in sys.argv:                                      # sin pulsar: que todo quepa, con su captura
                if not ONLY or any(o in name for o in ONLY.split("+")):
                    w.quiet = True
                    w.base()
                    make()
                    st.wait(350)
                    w.check(name)
                    st.sh.grab().save(os.path.join(dest, name.replace(" ", "_").replace(":", "") + ".png"))
                    print("==", name, w.bad.get(name, ""), flush=True)
                continue
            w.situation(name, make)
            w.save(False)
            if name in ("marco", "inicio"):                              # con una pieza dentro, los mismos botones hacen otra cosa
                w.seen.clear()
    finally:
        w.save()
    st.close()
    os._exit(0)


if __name__ == "__main__":
    main()
