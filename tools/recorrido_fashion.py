"""Pulsa de verdad todo FASHION en la ventana de PhootFlow, con un proyecto inventado, y apunta qué ha hecho cada cosa.

    python tools/recorrido_fashion.py <carpeta> fashion [1366x768] [solo=<apartado>[,<apartado>]] [-v]

Apartados: cada página del panel («panel <página>»), Colecciones, «más», «móvil», las formas, el ratón en el patrón («lienzo») y cada acción
del registro («acciones»). Es `recorrido_vector` con lo propio de Fashion. La primera vez espera a que caiga la prenda."""
import json
import os
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.recorrido_graphics as RG  # noqa: E402
import tools.recorrido_vector as RV  # noqa: E402
from tools.recorrido_botones import H, W, aislar, pump  # noqa: E402
import faulthandler  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

os.environ.update(QT_QPA_PLATFORM="windows" if sys.platform == "win32" else "cocoa", QT_ENABLE_HIGHDPI_SCALING="0", QT_SCALE_FACTOR="1")   # la prenda pide OpenGL
ONLY = RG.ONLY
PART = {"model": "garment", "fabric": "garment", "color": "garment", "size": "garment", "drape": "garment", "image": "print", "text": "print",
        "tech": "print", "layers": "print", "measures": "make", "view": "garment", "refs": "print"}
NEEDS = {"layer.update": "linked", "layer.trim": "linked", "layer.to_twin": "sleeve", "edit.redo": "redo"}


class Fashion(RV.Vector):
    # ------------------------------------------------ el proyecto
    def design(self) -> dict:
        import fashion_design as DZ
        import fashion_doc as FD
        import fashion_garments as FG
        d = FD.new_project("Vela Norte · verano")
        cat = FG.catalog(self.v.cfg)
        tee = FD.add_garment(d, cat["tee-classic"], color="#1F3A5F")
        FD.add_garment(d, cat["hoodie"] if "hoodie" in cat else list(cat.values())[1], color="#D8D2C4")
        d["active"] = tee["id"]
        self.els = {}
        f = DZ.import_asset(self.v.cfg, self.ph)
        for k, L in (("linked", DZ.new_layer("image", "front", name="Marina", **f)), ("text", DZ.new_layer("text", "front", text="VELA NORTE", color="#FFFFFF")),
                     ("shape", DZ.new_layer("shape", "back")), ("sleeve", DZ.new_layer("stripes", next(p for p in ("sleeve_l", "sleeve_r", "sleeve-l", "sleeve") if p in self.pids))
                                                                if self.pids else DZ.new_layer("stripes", "front"))):
            DZ.add_layer(tee, L)
            self.els[k] = L["id"]
        self.els["one"] = self.els["text"]
        FD.add_colorway(tee, "Marino")
        d["collections"] = []
        if getattr(self, "with_coll", False):
            import fashion_collection as FC
            c = FC.new_collection(d, "Verano en el mar")
            for g in d["garments"]:
                FC.add_item(d, c["id"], g["id"])
        return d

    def fresh(self, pick: str = "") -> None:
        v = self.v
        v.set_doc(self.design(), new=True)
        self.settle()
        self.pick(pick)
        self.base = self.doc()

    def settle(self, secs: float = 90) -> None:
        """Hasta que la prenda haya caído y su arte esté puesto."""
        end = time.time() + secs
        pump(.15)
        while time.time() < end and self.v.stack.currentWidget() is self.v.busy:
            pump(.1)
        pump(.1)

    def pick(self, what: str) -> None:
        self.sel = what
        if what == "redo":
            self.v.add_vector("shape")
            self.v.undo()
        elif what in self.els:
            self.v._select_layer(self.els[what])
        pump(.08)

    def doc(self) -> str:
        d = {k: x for k, x in (self.v.doc or {}).items() if k not in ("modified", "updated", "view", "id", "created", "active")}
        return json.dumps(d, sort_keys=True, default=str, ensure_ascii=False)

    def state(self) -> None:
        import fashion_layout as FL
        v, (page, sel, part, task) = self.v, self.where
        if self.doc() != self.base or self.at != self.where:
            self.fresh(sel)
            self.at = self.where
        elif sel in self.els and v.sel_layer != self.els[sel]:
            v._select_layer(self.els[sel])
        d = v.mc
        if FL.collections_shown(v) != (page == "collections"):
            d.press("collections")
        if part and d.part != part:
            d.choose(part)
        if task and not d.shapes:
            d.press(task)
        if page in d.pages and d.at != page:
            d.open(page)
        pump(.05)

    # ------------------------------------------------ apartados propios
    def canvas_(self) -> None:
        """El patrón con el ratón y el teclado: elegir, mover, escalar por la esquina, girar, flechas y Supr; y arrastrar en 3D."""
        if ONLY and "lienzo" not in ONLY:
            return
        import fashion_design as DZ
        self.page, self.where, self.at = "lienzo", ("layers", "text", "print", ""), None
        self.state()
        c = self.v.canvas

        def move(a, b):
            QTest.mouseMove(c, a)
            QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, a)
            for i in range(1, 7):
                QTest.mouseMove(c, a + (b - a) * i / 6)
                pump(.03)
            QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, b)

        def spots():
            L, ps = self.v._cur_layer(), {p["id"]: p for p in self.v.pieces_of()}
            q = c.to_screen(L["piece"], DZ.corners(L, ps[L["piece"]]))
            return [QPoint(int(x), int(y)) for x, y in q]
        for name, corner in (("mover con el ratón", False), ("escalar por la esquina", True)):
            self.state()
            q = spots()
            mid = QPoint(sum(x.x() for x in q) // 4, sum(x.y() for x in q) // 4)
            a = q[2] if corner else mid
            self.one(name, "ratón", lambda: move(a, a + (QPoint(14, 14) if corner else QPoint(9, 22))))
        self.canvas_steps(DZ, c)
        self.save()

    def canvas_steps(self, DZ, c) -> None:
        for name, key in (("flecha derecha", Qt.Key_Right), ("flecha abajo", Qt.Key_Down), ("Supr", Qt.Key_Delete)):
            self.state()
            self.one(name, "tecla", lambda: (c.setFocus(), QTest.keyClick(c, key)))
        v3 = self.v.viewer
        mid = v3.rect().center()
        for name, btn in (("girar la prenda", Qt.LeftButton), ("mover la vista", Qt.MiddleButton)):
            self.state()

            def go(btn=btn):
                a = QPoint(mid.x() // 3, mid.y())
                QTest.mousePress(v3, btn, Qt.NoModifier, a)
                for i in range(1, 6):
                    QTest.mouseMove(v3, a + QPoint(12 * i, 4 * i))
                    pump(.03)
                QTest.mouseRelease(v3, btn, Qt.NoModifier, a + QPoint(60, 20))
            self.one(name, "ratón", go)

    def actions(self) -> None:
        from actions import bind as AB
        from actions import registry as R
        if ONLY and "acciones" not in ONLY:
            return
        self.page = "acciones"
        for a in R.actions("fashion"):
            self.where, self.at = ("layers", NEEDS.get(a.id[8:], "text"), "print", ""), None
            self.state()
            if a.id == "fashion.edit.undo":
                self.v.add_vector("shape")
            self.one(f"{a.id} ({a.name})", "acción", lambda: AB.run(a.id))
        self.save()

    def menu(self, name: str, fill) -> None:
        """Un menú del marco, entrada a entrada, también dentro de sus submenús."""
        if ONLY and name not in ONLY:
            return
        from tools.recorrido_botones import Menu
        self.page, self.where, self.at = name, ("layers", "text", "print", ""), None
        self.state()

        def flat(m, up=""):
            m.aboutToShow.emit()
            for a in m.actions():
                if a.menu() is not None:
                    yield from flat(a.menu(), up + a.text() + " › ")
                elif not a.isSeparator() and a.text():
                    yield up + a.text(), a
        m = Menu(self.v)
        fill(m)
        for n, on in [(n, a.isEnabled()) for n, a in flat(m)]:
            if not on:
                self.rows.append({"page": name, "control": n, "kind": "apagado", "did": []})
                continue
            self.state()
            m = Menu(self.v)
            fill(m)
            x = next((a for t, a in flat(m) if t == n), None)
            if x is not None:
                self.one(n, "menú", x.trigger)
        self.save()

    def run(self) -> None:
        import tempfile

        import app as A
        import entitlements as EN
        import fashion_frame as MF
        import settings_link as SL
        self.walked, self.done_all, self.pids = set(), {}, []
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = tempfile.mkdtemp()
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        self.ph = RG.photo(os.path.join(tempfile.mkdtemp(), "marina.jpg"))
        A.make_app()
        self.install()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh._rights_timer.stop()                          # a los 10 minutos volvería a mirar la licencia, que aquí no hay, y saltaría a otro módulo
        sh._rights_timer.stop()                                  # a los 10 minutos releería la licencia, que aquí es de mentira
        sh.apply_rights()
        sh.setAttribute(Qt.WA_DontShowOnScreen, True)
        sh.resize(W, H)
        sh.show()
        sh.frame_c.set_on(True)
        sh.frame_c.set_environment("PF-FSH")
        sh.switch("fashion", quiet=True)
        self.v = sh.made("fashion")
        keep = os.path.join(os.path.dirname(os.path.dirname(tempfile.gettempdir())), "phootflow_caidas")   # las caídas ya calculadas valen para la próxima vez
        self.v.drape_dir, self.v.thumbs_dir = os.path.join(keep, "caida"), os.path.join(keep, "miniaturas")
        end = time.time() + 30
        while self.v.doc is None and time.time() < end:
            pump(.1)
        if self.v.cur() is None:
            self.v.add_from_catalog("tee-classic")
        self.settle()
        self.pids = [p["id"] for p in self.v.pieces_of()]
        self.design()
        for k in MF.PAGES:
            self.part(f"panel {k}", k, "text" if k != "image" else "linked", PART.get(k, ""))
        self.part("formas", "layers", "shape", "print", "shapes")
        self.part("colecciones", "collections", "", "make")
        self.with_coll = True
        self.fresh()
        self.part("colecciones con prendas", "collections", "", "make")
        self.with_coll = False
        self.menu("más", self.v.mc.fill_more)
        self.canvas_()
        self.actions()
        self.save()


def main() -> None:
    dest = os.path.abspath(sys.argv[1]) if os.path.isabs(sys.argv[1]) else os.path.join(aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1])
    os.makedirs(dest, exist_ok=True)
    faulthandler.enable()
    faulthandler.dump_traceback_later(int(os.environ.get("TOPE", 3300)), exit=True)
    w, t0 = Fashion(dest, "fashion"), time.time()
    try:
        w.run()
    except BaseException:
        traceback.print_exc()
        w.save()
    RV.report("FASHION", w, time.time() - t0)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
