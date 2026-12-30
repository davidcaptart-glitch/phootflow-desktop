"""Pulsa de verdad todo lo que hay en RENDER, con la ventana entera y una transmisión hecha en FORMS para esto, y apunta lo que hace cada cosa.

    python tools/recorrido_render.py <carpeta> [1366x768] [noche|dia] [mirar] [solo=<situación>]

Va como `recorrido_forms`: en cada situación, cada botón, casilla, lista, número y entrada de menú. Los diálogos se cancelan y no se abre nada fuera del
programa. Queda `render_<tamaño>.json`. `mirar`: sin pulsar, una captura por situación y lo que no cabe."""
import copy
import hashlib
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.recorrido_forms import Forms, FormsWalk  # noqa: E402
from tools.recorrido_sculpt import H, ONLY, SIZE, W, Stage  # noqa: E402
import numpy as np  # noqa: E402
import PySide6.QtGui as QG  # noqa: E402
import PySide6.QtWidgets as QW  # noqa: E402

from tests.shell_frame_case import FrameCase, pump  # noqa: E402


class Render(Stage):
    def __init__(self):
        import shell_frame
        FrameCase.setUpClass()
        self.sh, self.f, self.cfg = FrameCase.sh, FrameCase.f, FrameCase.cfg
        self.sh.move(6000, 40)
        self.sh.resize(W, H)
        shell_frame.set_on(self.sh, True)
        self.f.set_environment("PF-3D")
        self.sh.switch("render")
        self.v = self.sh.made("render")
        self.v.asm = None                                                # `Forms.grab` mira si hay un ensamblaje
        self._grab = self.sh.grab
        self.sh.grab = lambda: Forms.grab(self)
        self.opened = []
        self.v.open_file = self.opened.append
        self.wait(700)
        self.doc = self.sample()

    def busy(self) -> bool:
        j = self.v.job()
        return j is not None and not j.is_final

    def wait(self, ms: int = 300) -> None:
        t = time.time()
        while time.time() - t < ms / 1000 or self.busy() and time.time() - t < 60:
            QW.QApplication.processEvents()
            time.sleep(.003)
        pump(3)

    def sample(self) -> dict:
        """La transmisión, con sus colores, sus luces y dos cámaras. Lo que tarda se guarda en la carpeta temporal."""
        from render3d import scene_doc as SD
        from tools import renders_muestra as RM
        keep = os.path.join(tempfile.gettempdir(), "phootflow_muestras")
        os.makedirs(keep, exist_ok=True)
        s = RM.Studio.__new__(RM.Studio)
        s.dest, s.cfg, s.trial, s.keep, s.off = keep, self.cfg, True, keep, None
        s.lib = self.v.lib
        RM.drive(s, "Transmisión por correa")
        s.dress({"Tapa": ("pf.acrylic", {"color": "#5FD6D2", "opacity": .38, "transmission": 0.0, "roughness": .12})})
        s.light("studio")
        s.frame("De tres cuartos", 42, 18, size=(1600, 1200))
        s.frame("En corte", 30, 12, size=(1080, 1350), cut={"axis": "x", "at": 50, "skip": s.ids("Eje")})
        SD.STORE.save(self.cfg, s.doc)
        return s.doc

    def put(self, doc: dict | None) -> None:
        from render3d import scene_doc as SD
        v = self.v
        v._set_doc(copy.deepcopy(doc) if doc else SD.new_doc("Escena sin título"), not doc)
        v._shown()
        self.wait(300)


class RenderWalk(FormsWalk):
    def front(self):
        return self.v

    def viewer(self):
        return self.v.viewer

    def state(self) -> dict:
        self.still()
        v, vw = self.v, self.v.viewer
        lay = vw.layout3d
        cams = lay.cams.values() if isinstance(lay.cams, dict) else lay.cams
        view = [(c.yaw, c.pitch, getattr(c, "dist", 0), str(getattr(c, "target", ""))) for c in cams]
        doc = json.dumps([v.doc, v.output], sort_keys=True, default=str)
        im = self.st.sh.grab().toImage()
        im = im.convertToFormat(im.Format.Format_RGB32).scaled(W // 2, H // 2)
        return {"figura": hashlib.md5(doc.encode()).hexdigest(), "herramienta": f"{v.tool()} {v.item} {v.mat_id} {v.through}", "vista": str((view, lay.mode, lay.active)),
                "dibujo": np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(np.int16).copy()}

    def base(self) -> None:
        for t in QW.QApplication.topLevelWidgets():
            if t is not self.st.sh and t.isVisible() and isinstance(t, QW.QDialog):
                t.close()
        if self.st.sh.made("render") is not self.v or not self.v.isVisible():
            self.st.sh.switch("render")
            self.st.wait(400)
        h = getattr(self.st.sh, "history_host", None)
        if h is not None:
            h.show_strip(False)
            h.show_collab(False)
        d = self.deck()
        d.close()
        self.v.set_tool("select")
        self.make_doc()
        d.sync()

    def save(self, last: bool = True) -> None:
        super().save(last)
        os.replace(os.path.join(self.dest, f"forms_{SIZE}.json"), os.path.join(self.dest, f"render_{SIZE}.json"))


def situations(w: RenderWalk) -> list:
    """(nombre, qué escena, cómo se llega): cada panel y cada fila, por donde la pulsa la gente."""
    import render_frame as RF
    v, st = w.v, w.st

    def page(key: str, item=None):
        def go():
            if item:
                kind, i = item()
                v.select(kind, i)
                st.wait(150)
            d = w.deck()
            if d.at != key:
                d.press(key)
            st.wait(250)
        return go

    def tool(t: str):
        def go():
            v.select("node", piece()[1])
            d = w.deck()
            d.press("place")
            v.set_tool(t)
            st.wait(250)
        return go

    def piece():
        return "node", next(n["id"] for n in v.doc["nodes"] if n.get("name") == "Polea grande")

    def metal():
        v.select(*piece())
        w.deck().press("materials")
        st.wait(250)

    def results():
        v.set_output(quality="draft")
        v.render()
        t = time.time()
        while not v.renders() and time.time() - t < 120:
            st.wait(100)
        st.wait(600)
        d = w.deck()
        if d.at != "results":
            d.press("results")
        st.wait(300)
    out = [("marco", "", lambda: None), ("inicio", "", lambda: None), ("escena: parada", "x", lambda: None), ("escena: pieza elegida", "x", page("pieces", piece)),
           ("escena: luz elegida", "x", page("pieces", lambda: ("light", v.doc["lights"][0]["id"]))), ("escena: entorno elegido", "x", page("pieces", lambda: ("env", ""))),
           ("escena: cámara elegida", "x", page("pieces", lambda: ("shot", v.doc["shots"][1]["id"])))]
    out += [(f"colocar: {t}", "x", tool(t)) for t, _n, _k in RF.PLACE]
    out += [("luces: ninguna elegida", "x", page("lights")), ("luces: una elegida", "x", page("lights", lambda: ("light", v.doc["lights"][0]["id"]))), ("materiales: de una pieza", "x", metal)]
    out += [(f"{k}: {RF.PAGES[k]}", "x", page(k)) for k in ("env", "camera", "size", "focus", "expo", "output")]
    out += [("quality: fila", "x", lambda: w.deck().press("quality")), ("results: hecho", "x", results)]
    return out


def main() -> None:
    dest = sys.argv[1]
    os.makedirs(dest, exist_ok=True)
    st = Render()
    w = RenderWalk(st, dest)
    v = st.v
    v._ask = lambda t: (w.note("pregunta", str(t)), False)[1]
    v._warn = v._info = lambda t, *_a: w.note("aviso", str(t))
    v._name = lambda t, _x: (w.note("pregunta", str(t)), "")[1]
    v._pick = lambda t, _x: (w.note("pregunta", str(t)), -1)[1]
    v._open_paths = lambda t, _f: (w.note("pide archivo", str(t)), [])[1]          # el selector de Windows espera a una persona
    v._save_path = lambda t, *_a: (w.note("pide dónde", str(t)), "")[1]
    QW.QFileDialog.getExistingDirectory = staticmethod(lambda _p, t="", *_a: (w.note("pide carpeta", str(t)), "")[1])
    QW.QColorDialog.getColor = staticmethod(lambda *a: (w.note("ventana", "Color"), QG.QColor())[1])
    v.open_file = lambda p: w.note("abre", os.path.basename(p))
    say = v.ui.say
    v.ui.say = lambda t, *a, **k: (w.note("dice", str(t)), say(t, *a, **k))[1]
    import ai_mode_ui as AMU
    AMU.set_mode(st.sh, "manual")
    try:
        for name, kind, make in situations(w):
            w.frame = name == "marco"
            w.make_doc = lambda kind=kind: st.put(st.doc if kind else None)
            if "mirar" in sys.argv:
                if not ONLY or any(o in name for o in ONLY.split("+")):
                    w.quiet = True
                    w.base()
                    make()
                    st.wait(400)
                    w.check(name)
                    st.sh.grab().save(os.path.join(dest, name.replace(" ", "_").replace(":", "") + ".png"))
                    print("==", name, w.bad.get(name, ""), flush=True)
                continue
            w.situation(name, make)
            w.save(False)
            if name in ("marco", "inicio"):
                w.seen.clear()
    finally:
        w.save()
    st.close()
    os._exit(0)


if __name__ == "__main__":
    main()
