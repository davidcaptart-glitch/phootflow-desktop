"""Pulsa de verdad todo VECTOR en la ventana de PhootFlow, con un dibujo inventado, y apunta qué ha hecho cada cosa.

    python tools/recorrido_vector.py <carpeta> vector [1366x768] [solo=<apartado>[,<apartado>]] [-v]

Apartados: cada tarea de Dibujo y de Técnico, cada página del panel, cada tipo de objeto elegido, «Más», cada herramienta usada con el ratón
en el lienzo («herramientas») y cada acción del registro («acciones»). Es `recorrido_graphics` con lo propio de Vector."""
import json
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.recorrido_graphics as RG  # noqa: E402
from tools.recorrido_botones import SIZE, H, W, aislar, pump  # noqa: E402
import faulthandler  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

ONLY = RG.ONLY
# lo que hace falta tener elegido para cada acción; lo demás, con dos formas
NEEDS = {"object.ungroup": "group", "object.release_compound": "compound", "object.symbol_detach": "symbol", "text.on_path": "textcurve",
         "text.on_path_options": "ontext", "text.release_path": "ontext", "warp.options": "warped", "warp.edit": "warped", "warp.expand": "warped",
         "warp.release": "warped", "weave.options": "woven", "weave.invert": "woven", "weave.alternate": "woven", "weave.expand": "woven",
         "weave.release": "woven", "pattern.edit": "patterned", "pattern.options": "patterned", "object.simplify": "curve",
         "object.expand_stroke": "curve", "file.vectorize": "image", "fx.clear": "fx", "layer.mask_invert": "masked", "layer.mask_toggle": "masked",
         "layer.mask_remove": "masked", "layer.mask_mode": "masked", "tech.make_normal": "tech", "tech.contours": "tech", "tech.to_forms": "tech",
         "tech.construction": "tech", "file.save_dxf": "tech"}
MADE = {"group": ("many", "object.group"), "compound": ("many", "object.compound"), "symbol": ("shape", "object.symbol_create"),
        "ontext": ("textcurve", "text.on_path"), "warped": ("shape", "warp.arc"), "woven": ("cross", "weave.create"),
        "patterned": ("shape", "pattern.create"), "fx": ("shape", "fx.shadow"), "masked": ("many", "layer.mask_from_shape"), "tech": ("", "tech.new_layer")}


class Vector(RG.Graphics):
    base, at, sel = None, None, ""

    # ------------------------------------------------ el dibujo
    def design(self) -> dict:
        import vector_model as VM
        d = VM.new_document(1080, 1080, "Cartel de la travesía")
        st = VM.style
        lay = VM.layers(d)[0]["children"]
        img = VM.image(self.ph, 60, 60, 960, 420, "Cielo")
        a = VM.rect(80, 540, 260, 200, 24, st(fill="#F28C28", stroke="#1D2433", stroke_w=6), "Cartela")
        b = VM.ellipse(330, 640, 120, 110, st(fill="#2B7A78", stroke=None, stroke_w=0), "Sol")
        c = VM.polygon(640, 640, 100, 5, .5, 0, st(fill="#E2C044", stroke=None, stroke_w=0), "Estrella")
        def pts(*ps):                                              # punto, y su tirador de entrada y de salida
            return [{"closed": False, "nodes": [{"p": list(q), "i": list(a), "o": list(b)} for q, a, b in ps]}]
        ln = VM.path(pts(((80, 900), (80, 900), (200, 780)), ((420, 900), (300, 1020), (520, 800)), ((760, 880), (660, 960), (760, 880))),
                     st(fill=None, stroke="#1D2433", stroke_w=8), "Sendero")
        ln2 = VM.path(pts(*[(q, q, q) for q in ((80, 820), (420, 980), (760, 820))]), st(fill=None, stroke="#C2443C", stroke_w=8), "Cinta")
        tx = VM.text("Travesía de los lagos", 480, 1020, st(fill="#1D2433", stroke=None, stroke_w=0), size=56)
        lay += [img, a, b, c, ln, ln2, tx]
        self.els = {"image": [img["id"]], "shape": [a["id"]], "many": [a["id"], b["id"]], "curve": [ln["id"]], "cross": [ln["id"], ln2["id"]],
                    "text": [tx["id"]], "textcurve": [tx["id"], ln["id"]], "one": [c["id"]]}
        return VM.normalize(d) or d

    def fresh(self, pick: str = "") -> None:
        v = self.v
        v.set_document(self.design(), os.path.join(v.dir, "Cartel de la travesía.pfvector"))
        v.set_persona("vector")
        v.canvas.set_tool("select")
        pump(.12)
        self.pick(pick)
        self.base = self.doc()

    def pick(self, what: str) -> None:
        from actions import bind as AB
        self.sel = what
        c = self.v.canvas
        if what in MADE:
            first, act = MADE[what]
            c.set_selection(self.els.get(first, []))
            now, self.now = self.now, None
            AB.run("vector." + act)
            self.now = now
            pump(.1)
            self.els[what] = list(c.sel)
        else:
            c.set_selection(self.els.get(what, []))
        pump(.08)
        self.base = self.doc()

    def doc(self) -> str:
        d = {k: x for k, x in (self.v.doc or {}).items() if k not in ("modified", "updated", "view", "id", "created")}
        return json.dumps(d, sort_keys=True, default=str, ensure_ascii=False)

    def scope(self) -> list:
        d = self.v.mc
        roots = [self.v] + [x for x in (d.bar, d.row, getattr(d, "sel", None), d.panel, *d.extra) if x is not None]
        out, seen = [], set()
        for r in roots:
            for w in self.widgets(r):
                if id(w) not in seen:
                    seen.add(id(w))
                    out.append(w)
        return out

    def common(self, w) -> bool:
        d = self.v.mc
        return any(x is not None and x.isAncestorOf(w) for x in (d.bar, getattr(d, "sel", None))) or w.window() is not self.sh

    def state(self) -> None:
        v, (page, sel, part, task) = self.v, self.where
        if self.doc() != self.base or self.at != self.where:
            self.fresh(sel)
            self.at = self.where
        elif sorted(v.canvas.sel) != sorted(self.els.get(sel, [])):
            v.canvas.set_selection(self.els.get(sel, []))
        d = v.mc
        if part and d.part != part and sel != "tech":
            d.choose(part)
        if task and d.task != task:
            d.press(task)
        elif not task and v.canvas.tool != "select":
            v.canvas.set_tool("select")
        if page and d.at != page:
            d.open(page)
        pump(.05)

    def part(self, name: str, page: str = "", sel: str = "", part: str = "draw", task: str = "") -> None:
        if ONLY and name not in ONLY:
            return
        self.page, self.where = name, (page, sel, part, task)
        self._walk(name)

    def _walk(self, name: str) -> None:
        self.state()
        pump(.5)
        self.shot(self.sh, f"apartado_{name}")
        self.rows.append({"page": name, "control": "(el apartado)", "kind": "pantalla", "did": [], "layout": self.layout(self.sh)})
        done = set()
        for _ in range(400):
            new = next(((w, k) for w in self.scope() for k in [(self.name(w), type(w).__name__)]
                        if k not in done and not (k in self.done_all and self.common(w))), None)
            if new is None:
                break
            w, k = new
            done.add(k)
            self.done_all[k] = 1
            if not w.isEnabled():
                self.rows.append({"page": name, "control": k[0], "kind": "apagado", "did": [w.toolTip()[:120]]})
                continue
            self.choice = None
            self.one(k[0], type(w).__name__, lambda: self.act(w), w)
            menu = list(self.found)
            self.state()
            for i, (t, on) in enumerate(menu[:60]):
                if not on:
                    continue
                try:
                    self.choice = i
                    x = next((y for y in self.scope() if (self.name(y), type(y).__name__) == k), None)
                    if x is not None:
                        r = self.one(f"{k[0]} › {t}", "menú", lambda: self.act(x), x)
                        r["did"] = [y for y in r["did"] if not y.startswith("menú: ")]
                finally:
                    self.choice = None
                self.state()
        self.save()

    def tools(self) -> None:
        """Cada herramienta, usada: pulsar, arrastrar, varios clics e Intro."""
        import vector_canvas as VC
        if ONLY and "herramientas" not in ONLY:
            return
        c = self.v.canvas
        for k in VC.TOOLS:
            tech = k.startswith("tec_")
            self.page, self.where = "herramientas", ("layers", "tech" if tech else {"direct": "curve", "gradient": "shape", "width": "curve", "builder": "many"}.get(k, ""), "", "")
            self.at = None
            self.state()

            def use(k=k):
                if tech and k[4:] in ("trim", "extend", "fillet", "split"):          # algo que retocar: dos líneas en cruz
                    c.set_tool("tec_line")
                    for a, b in (((.2, .3), (.8, .3)), ((.5, .1), (.5, .7))):
                        self.at_(a), self.at_(b)
                        QTest.keyClick(c, Qt.Key_Escape)
                        pump(.05)
                c.set_tool(k)
                pump(.05)
                if c.tool != k:
                    self.note("ERROR", f"no se pone: sigue {c.tool}")
                if k in ("pen", "text") or tech:
                    for q in ((.3, .3), (.62, .3), (.62, .55)):
                        self.at_(q)
                    if k == "text":
                        from PySide6.QtWidgets import QApplication
                        QTest.keyClicks(QApplication.focusWidget() or c, "Hola")
                    QTest.keyClick(c, Qt.Key_Return if k != "text" else Qt.Key_Escape)
                elif k in ("fill", "eyedropper", "zoom"):
                    self.at_((.2, .6))
                else:
                    self.drag((.15, .58) if k not in ("erase", "width", "direct") else (.07, .83), (.7, .72))
                pump(.1)
            self.one(k, "herramienta", use)
        self.save()

    def spot(self, q) -> QPoint:
        c, a = self.v.canvas, self.v.doc["artboards"][0]
        return QPoint(*[int(z) for z in c.to_screen(a["x"] + q[0] * a["w"], a["y"] + q[1] * a["h"])])

    def at_(self, q) -> None:
        c = self.v.canvas
        QTest.mouseMove(c, self.spot(q))
        QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, self.spot(q))
        pump(.05)

    def drag(self, a, b) -> None:
        c = self.v.canvas
        QTest.mouseMove(c, self.spot(a))
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, self.spot(a))
        for i in range(1, 9):
            q = a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8 + (.04 if i % 2 else 0)
            QTest.mouseMove(c, self.spot(q))
            pump(.02)
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, self.spot(b))

    def actions(self) -> None:
        from actions import bind as AB
        from actions import registry as R
        if ONLY and "acciones" not in ONLY:
            return
        self.page = "acciones"
        for a in R.actions("vector"):
            if a.id.startswith("vector.gesture.") or a.params and any(p.get("required") for p in (a.params.values() if isinstance(a.params, dict) else a.params) if isinstance(p, dict)):
                self.rows.append({"page": self.page, "control": a.id, "kind": "apagado", "did": ["pide datos o es un gesto"]})
                continue
            k = a.id[7:]
            self.where = ("layers", NEEDS.get(k, "many"), "", "")
            self.at = None
            self.state()
            if k in ("edit.paste", "edit.paste_in_place"):
                self.v.canvas.copy_selection()
            if k == "edit.redo":
                self.v.canvas.do("Prueba", lambda tx: tx.set(self.v.doc, "name", "Otro"))
                self.v.undo()
            self.one(f"{a.id} ({a.name}) con {self.where[1]}", "acción", lambda: AB.run(a.id))
        self.save()

    def more(self) -> None:
        """Lo que lleva «Más», entrada a entrada, también dentro de sus submenús."""
        if ONLY and "más" not in ONLY:
            return
        from tools.recorrido_botones import Menu
        self.page, self.where, self.at = "más", ("layers", "many", "draw", ""), None
        self.state()

        def flat(m, up=""):
            m.aboutToShow.emit()
            for a in m.actions():
                if a.menu() is not None:
                    yield from flat(a.menu(), up + a.text() + " › ")
                elif not a.isSeparator() and a.text():
                    yield up + a.text(), a
        m = Menu(self.v)
        self.v.mc.fill_more(m)
        names = [(n, a.isEnabled()) for n, a in flat(m)]
        for n, on in names:
            if not on:
                self.rows.append({"page": self.page, "control": n, "kind": "apagado", "did": []})
                continue
            self.at = None
            self.state()
            m = Menu(self.v)
            self.v.mc.fill_more(m)
            a = next((x for t, x in flat(m) if t == n), None)
            if a is not None:
                self.one(n, "menú", a.trigger)
        self.save()

    def run(self) -> None:
        import tempfile

        import app as A
        import entitlements as EN
        import settings_link as SL
        import vector_frame as VF
        self.walked, self.done_all = set(), {}
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = tempfile.mkdtemp()
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        self.ph = RG.photo(os.path.join(tempfile.mkdtemp(), "cielo.jpg"))
        A.make_app()
        self.install()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh._rights_timer.stop()                          # a los 10 minutos volvería a mirar la licencia, que aquí no hay, y saltaría a otro módulo
        sh._rights_timer.stop()                                  # a los 10 minutos releería la licencia, que aquí es de mentira
        sh.apply_rights()
        sh.resize(W, H)
        sh.show()
        sh.frame_c.set_on(True)
        sh.frame_c.set_environment("PF-CRV")
        sh.switch("vector", quiet=True)
        pump(1)
        self.v = sh.made("vector")
        for t in ("draw", "shapes", "nodes", "text", "color", "combine"):
            self.part(f"tarea {t}", "layers", "many" if t == "combine" else "textcurve" if t == "text" else "curve" if t == "nodes" else "", "draw", t)
        for t in ("tdraw", "tretouch"):
            self.part(f"tarea {t}", "layers", "tech", "tech", t)
        for k in VF.PAGES:
            self.part(f"panel {k}", k, "tech" if k in ("contours", "dxf") else "shape")
        for s in ("image", "text", "curve", "one", "many"):
            self.part(f"elegido {s}", "layers", s)
        self.more()
        self.tools()
        self.actions()
        self.save()


def report(name: str, w, secs: float) -> None:
    n = [r for r in w.rows if r["kind"] not in ("pantalla", "apagado")]
    dead = [r for r in n if not r["did"]]
    print(f"{name} {SIZE}: pulsados {len(n)} · sin efecto {len(dead)} · errores {sum(any('ERROR' in d for d in r['did']) for r in n)} · {secs:.0f} s")
    for r in w.rows:
        flags = [d for d in r["did"] if d.startswith(("ERROR", "OJO", "TAPADO"))] + (["NO SE DESHACE", *r.get("diff", [])] if r.get("undo") is False else []) + (["SIN EFECTO"] if r in dead else [])
        if flags or r.get("layout"):
            print("-", r["page"], "·", r["control"], "·", flags, *(["\n     " + x for x in r.get("layout", [])]))


def main() -> None:
    dest = os.path.abspath(sys.argv[1]) if os.path.isabs(sys.argv[1]) else os.path.join(aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1])
    os.makedirs(dest, exist_ok=True)
    faulthandler.enable()
    faulthandler.dump_traceback_later(int(os.environ.get("TOPE", 3300)), exit=True)
    w, t0 = Vector(dest, "vector"), time.time()
    try:
        w.run()
    except BaseException:
        traceback.print_exc()
        w.save()
    report("VECTOR", w, time.time() - t0)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
