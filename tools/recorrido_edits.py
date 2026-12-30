"""Pulsa cada botón, lista, regulador y menú de EDITS con la ventana real y el marco nuevo, y apunta qué pasó.

    python tools/recorrido_edits.py <carpeta> edits [1366x768] [solo=<apartado>[,<apartado>]] [-v]

Apartados: vacío, cada herramienta de los seis grupos, cada clase de capa y cada ajuste con sus propiedades, con una selección, Referencias, Exportar,
la tira de fotos, las ventanas y cada acción del registro. Retratos dibujados (`tools/escenas_dibujadas.py`) y carpeta de datos de usar y tirar. Antes de
cada cosa vuelve al documento de partida y comprueba que Ctrl+Z lo deja como estaba."""
import copy
import faulthandler
import json
import os
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.recorrido_graphics as RG  # noqa: E402
from tools.recorrido_botones import SIZE, aislar, pump  # noqa: E402
from tools.recorrido_events import Events  # noqa: E402

ONLY = RG.ONLY


class Edits(Events):
    def doc(self) -> str:
        v = self.v
        if v.cur is None or not v.doc:
            return ""

        def clean(x):                                                  # el origen de un trazo lo busca el programa después: no es un cambio
            if isinstance(x, dict):
                return {k: clean(y) for k, y in x.items() if k not in ("src", "base")}
            return [clean(y) for y in x] if isinstance(x, (list, tuple)) else x
        return json.dumps([len(v.items), clean(v.doc)], sort_keys=True, default=str)

    def ready(self, secs: float = 25) -> None:
        v, end = self.v, time.time() + secs
        while time.time() < end and v.cur is not None and (v.base is None or v._shown < v._req):
            pump(.03)

    def settle(self) -> None:
        """Los reguladores apuntan su paso en el historial al rato: se espera a que lo hagan."""
        v, end = self.v, time.time() + 2
        while time.time() < end and v._prop_timer.isActive():
            pump(.03)
        self.ready(10)

    def look(self):
        self.settle()
        d, v = self.v.mc, self.v
        out = [super().look(), repr((v.tool, v.ed_group, d.at, d.sec, v.canvas.cmp.mode, d.film_on, bool(v.sel))).encode()]
        return b"".join(out + [self.pixels(w) for w in (d.bar, d.panel, d.strip, *d.extra) if w is not None and w.isVisible()])

    def widgets(self, root) -> list:
        from studio_layout import BarSlider
        return super().widgets(root) + [w for w in root.findChildren(BarSlider) if w.isVisible()]

    def name(self, w) -> str:
        from studio_layout import BarSlider
        return w.lab.text() if isinstance(w, BarSlider) else super().name(w)

    def act(self, w) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from studio_layout import BarSlider
        if not isinstance(w, BarSlider):
            return super().act(w)
        self.v.mc.pages["layers"].ensureWidgetVisible(w)
        pump(.03)
        f, y = w._frac(), w.height() - 9
        at = [QPoint(int(8 + (w.width() - 16) * x), y) for x in (f, (f + (.3 if f > .5 else .8)) / 2, .3 if f > .5 else .8)]
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, at[0])
        for q in at[1:]:
            QTest.mouseMove(w, q)
            pump(.05)
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, at[-1])

    def keep_state(self) -> None:
        self.held, self.lid = copy.deepcopy(self.v.doc), self.v.layer_id
        self.base = self.doc()

    def fresh_doc(self) -> None:
        v = self.v
        v.doc, v.layer_id, v._adj_force = copy.deepcopy(self.held), self.lid, True
        v.hist, v.hpos = [("Abrir", copy.deepcopy(self.held))], 0
        v._after_change()

    def state(self) -> None:
        import edits_layout as EDL
        v, (task, how, tool) = self.v, self.where
        if self.sh.stack.currentWidget() is not v:
            self.sh.switch("edits", quiet=True)
        if task == "vacio":
            return
        if v.folder != self.folder:
            v.open_folder(self.folder)
        if v.film.currentRow() != 0:
            v.film.setCurrentRow(0)
            self.ready()
        if self.doc() != self.base:
            self.fresh_doc()
        elif v.hpos or len(v.hist) > 1:
            v.hist, v.hpos = [("Abrir", copy.deepcopy(self.held))], 0
        if v.layer_id != self.lid:
            v._select_layer(self.lid)
        if v.canvas.cmp.mode != "off":
            v.set_compare("off")
        if how and v.ed_group != how:
            EDL.select_group(v, how)
        if tool and v.tool != tool:
            v.set_tool(tool)
        if task == "selection" and not v.sel:
            v.select_all()
        elif task != "selection" and v.sel:
            v.deselect()
        d = v.mc
        if task == "photos" and not d.film_on:
            d.press("photos")
        page = task if task in ("refs", "export") else "layers"
        if d.at != page:
            d.open(page)
        if page == "layers" and task != "photos":
            d.sec = "tool" if tool else "props"
            d._sections()
        pump(.08)

    def scope(self) -> list:
        d = self.v.mc
        out, seen = [], set()
        for r in [self.v] + [x for x in (d.bar, d.sel, d.panel, d.strip, d.note, *d.extra) if x is not None]:
            for w in self.widgets(r):
                if id(w) not in seen:
                    seen.add(id(w))
                    out.append(w)
        return out

    def common(self, w) -> bool:
        """Con cada herramienta, solo sus opciones; con cada capa, solo sus propiedades. Lo demás se pulsa una vez."""
        d = self.v.mc
        own = d.tool_box if self.where[2] else d.props_box
        return not own.isAncestorOf(w)

    def windows(self) -> None:
        v = self.v
        menus = [(f"menú {t}", lambda m=m: m.exec()) for t, m in v.ed_menus.items() if m is not None]
        for name, make in (*menus, ("menú más", lambda: v.mc.press("more")), ("lienzo nuevo", v.new_canvas), ("doble exposición", v.double_exposure),
                           ("vectorizar", v.convert_to_vector), ("vectorizar para imprenta", v.export_vectorized), ("atajos", v._show_shortcuts)):
            if ONLY and "ventanas" not in ONLY and name not in ONLY:
                continue
            self.page, self.where = name, ("layers", "retouch", "")
            self.state()
            self.one(name, "ventana", make)
            for i, (t, on) in enumerate(list(self.found)[:60]):        # cada orden del menú, de verdad
                if on:
                    self.state()
                    self.choice = i
                    try:
                        self.one(f"{name} › {t}", "menú", make)
                    finally:
                        self.choice = None
            self.save()

    def actions(self) -> None:
        from actions import bind as AB
        from actions import registry as R
        if ONLY and "acciones" not in ONLY:
            return
        self.page, self.where = "acciones", ("layers", "retouch", "")
        for a in R.actions("edits"):
            ps = a.params.values() if isinstance(a.params, dict) else a.params or []
            if a.kind == "gesture" or any(isinstance(p, dict) and p.get("required") for p in ps):
                continue
            self.state()
            self.one(f"{a.id} ({a.name})", "acción", lambda a=a: AB.run(a.id))
        self.save()

    def run(self) -> None:
        import app as A
        import edits_adjust as EA
        import edits_engine as EE
        import edits_layout as EDL
        import entitlements as EN
        import graphics_fonts
        import settings_link as SL
        from tools import escenas_dibujadas as D
        self.walked, self.done_all = set(), {}
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = tempfile.mkdtemp()
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: self.note("busca", "actualizaciones")
        A.make_app()
        graphics_fonts.load()
        self.install()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh._rights_timer.stop()                          # a los 10 minutos volvería a mirar la licencia, que aquí no hay, y saltaría a otro módulo
        sh.apply_rights()
        sh.resize(RG.W, RG.H)
        sh.show()
        sh.frame_c.set_on(True)
        self.space = "edits"
        sh.switch("edits", quiet=True)
        pump(1)
        v = self.v = sh.made("edits")
        self.base = ""
        self.part("vacío", "vacio")
        self.folder = os.path.join(tempfile.mkdtemp(), "Retratos de estudio")
        self.pics = D.camera(self.folder, "portrait", 4)
        v.open_folder(self.folder)
        v.film.setCurrentRow(0)
        self.ready()
        pump(1)
        self.keep_state()
        for group, _name, tools in EDL.GROUPS:
            for t in tools:
                self.part(f"{group} {t}", "layers", group, t)
        self.part("con selección", "selection", "select", "marquee")
        empty = copy.deepcopy(self.held)
        for kind in [k for k in EE.KINDS if k != "adjust"] + ["adjust " + k for k in EA.ORDER]:
            if ONLY and "capas" not in ONLY and f"capa {kind}" not in ONLY:
                continue
            v.doc = copy.deepcopy(empty)
            try:
                if kind == "image":
                    v.add_image(os.path.join(self.folder, sorted(x for x in os.listdir(self.folder) if x.lower().endswith(".jpg"))[1]))
                elif kind.startswith("adjust "):
                    v.add_adjust(kind.split()[1])
                else:
                    v.layer_id = EE.add_layer(v.doc, kind)["id"]
                    v._commit("Capa")
            except Exception:
                traceback.print_exc()
                continue
            self.ready(40)
            pump(.6)
            self.keep_state()
            self.fresh_doc()
            keep, ONLY[:] = list(ONLY), []
            self.part(f"capa {kind}", "layers", "montage")
            ONLY[:] = keep
        self.held, self.lid = empty, None
        v.doc = copy.deepcopy(empty)
        v.layer_id = None
        v._commit("Vacía")
        self.keep_state()
        for t in ("photos", "refs", "export"):
            self.part(t, t, "retouch")
        self.windows()
        self.actions()
        self.save()


def main() -> None:
    dest = os.path.abspath(sys.argv[1]) if os.path.isabs(sys.argv[1]) else os.path.join(aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1])
    os.makedirs(dest, exist_ok=True)
    faulthandler.enable()
    faulthandler.dump_traceback_later(int(os.environ.get("TOPE", 3300)), exit=True)
    w, t0 = Edits(dest, "edits"), time.time()
    try:
        w.run()
    except BaseException:
        traceback.print_exc()
        w.save()
    n = [r for r in w.rows if r["kind"] not in ("pantalla", "apagado")]
    dead = [r for r in n if not r["did"]]
    print(f"EDITS {SIZE}: pulsados {len(n)} · sin efecto {len(dead)} · errores {sum(any('ERROR' in d for d in r['did']) for r in n)} · {time.time() - t0:.0f} s")
    for r in w.rows:
        flags = [d for d in r["did"] if d.startswith(("ERROR", "OJO", "TAPADO"))] + (["NO SE DESHACE", *r.get("diff", [])] if r.get("undo") is False else []) + (["SIN EFECTO"] if r in dead else [])
        if flags or r.get("layout"):
            print("-", r["page"], "·", r["control"], "·", flags, *(["\n     " + x for x in r.get("layout", [])]))
    sys.stdout.flush()
    aislar._finish()                                      # `os._exit` no pasa por atexit: si no, la carpeta temporal se queda
    os._exit(0)


if __name__ == "__main__":
    main()
