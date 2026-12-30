"""Pulsa cada botón, lista, regulador y menú de STUDIO con la ventana real y el marco nuevo, y apunta qué pasó.

    python tools/recorrido_studio.py <carpeta> studio [1366x768] [solo=<apartado>[,<apartado>]] [-v]

Fotos dibujadas (`tools/escenas_dibujadas.py`) y carpeta de datos de usar y tirar. Vuelve a los ajustes de partida antes de cada cosa que los cambie y
comprueba que Ctrl+Z los deja como estaban."""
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
MARKS = ("rating", "flag", "label", "client")                          # las valoraciones no van en el deshacer del revelado


class Studio(Events):
    def doc(self) -> str:
        v = self.v
        if v.cur is None:
            return ""
        return json.dumps([len(v.items), {k: x for k, x in (v.cur.settings or {}).items() if k not in MARKS}], sort_keys=True, default=str)

    def ready(self, secs: float = 20) -> None:
        v, end = self.v, time.time() + secs
        while time.time() < end and v.film.count() and not (v.cur is not None and v.cur.path in v._proxy and getattr(v, "_shown_n", -1) >= v._req):
            pump(.03)

    def look(self):
        self.ready(8)
        return super().look()

    def keep_state(self) -> None:
        self.held = copy.deepcopy(self.v.cur.settings)
        self.base = self.doc()

    def state(self) -> None:
        v, (task, how) = self.v, self.where[:2]
        if self.sh.stack.currentWidget() is not v:
            self.sh.switch("studio", quiet=True)
        if task == "vacio":
            return
        if v.survey.isVisible() and task != "survey":
            v.set_survey(False)
        if v.folder != self.folder:
            v.open_folder(self.folder)
            self.ready()
        if v.film.currentRow() != 2:
            v.film.setCurrentRow(2)
            self.ready()
        if self.doc() != self.base:
            v.cur.settings = copy.deepcopy(self.held)
            v._load_controls()
            v.request(draft=False)
            self.ready()
        v.cur.history.clear()
        v.cur.redo.clear()
        if how in ("develop", "retouch"):
            v.mc.choose(how)
        if task == "survey" and not v.survey.isVisible():
            for i in (1, 2, 4):
                v.film.item(i).setSelected(True)
            v.set_survey(True)
            pump(1)
        elif task == "photos":
            v.mc.film_on or v.mc.press("photos")
        elif task == "masks":
            if v.mc.at != "masks":
                v.mc.open("masks")
        elif task and task != "survey" and v.mc.at != task:
            v.mc.open(task)
        pump(.08)

    def scope(self) -> list:
        d = self.v.mc
        out, seen = [], set()
        for r in [self.v] + [x for x in (d.bar, d.sel, d.panel, d.dock, *d.extra) if x is not None]:
            for w in self.widgets(r):
                if id(w) not in seen:
                    seen.add(id(w))
                    out.append(w)
        return out

    def actions(self) -> None:
        from actions import bind as AB
        from actions import registry as R
        if ONLY and "acciones" not in ONLY:
            return
        self.page, self.where = "acciones", ("light", "develop", False)
        for a in R.actions("studio"):
            self.state()
            self.one(f"{a.id} ({a.name})", "acción", lambda a=a: AB.run(a.id))
        self.save()

    def run(self) -> None:
        import app as A
        import entitlements as EN
        import graphics_fonts
        import settings_link as SL
        import studio_merge as SM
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
        self.space = "studio"
        sh.switch("studio", quiet=True)
        pump(1)
        v = self.v = sh.studio
        self.base = ""
        self.part("vacío", "vacio")
        self.folder = os.path.join(tempfile.mkdtemp(), "Boda en la finca")
        D.camera(self.folder, "wedding", 6)
        v.open_folder(self.folder)
        v.film.setCurrentRow(2)
        self.ready()
        self.keep_state()
        for part, tasks in (("develop", ("light", "color", "effects", "detail", "presets")), ("retouch", ("crop", "masks", "ai"))):
            for t in tasks:
                self.part(t, t, part)
        v._crop_key(False) if v.crop_mode else None
        v.add_mask("radial")                                            # Máscaras con una máscara puesta
        self.ready()
        self.keep_state()
        self.part("masks puesta", "masks", "retouch")
        for t in ("photos", "survey", "refs"):
            self.part(t, t, "develop")
        for name, make in (("exportar", v.export_dialog), ("versión ilustrada", v.convert_to_vector), ("hdr", lambda: SM.ask_options(v, "hdr", 3)),
                           ("panorama", lambda: SM.ask_options(v, "pano", 3)), ("menú de la tira", lambda: v._film_menu(v.film.visualItemRect(v.film.item(2)).center())),
                           ("prueba de color", v._proof_menu)):
            if ONLY and name not in ONLY:
                continue
            self.page, self.where = name, ("light", "develop", False)
            self.state()
            self.one(name, "ventana", make)
            self.save()
        self.actions()
        self.save()


def main() -> None:
    dest = os.path.abspath(sys.argv[1]) if os.path.isabs(sys.argv[1]) else os.path.join(aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1])
    os.makedirs(dest, exist_ok=True)
    faulthandler.enable()
    faulthandler.dump_traceback_later(int(os.environ.get("TOPE", 3300)), exit=True)
    w, t0 = Studio(dest, "studio"), time.time()
    try:
        w.run()
    except BaseException:
        traceback.print_exc()
        w.save()
    n = [r for r in w.rows if r["kind"] not in ("pantalla", "apagado")]
    dead = [r for r in n if not r["did"]]
    print(f"STUDIO {SIZE}: pulsados {len(n)} · sin efecto {len(dead)} · errores {sum(any('ERROR' in d for d in r['did']) for r in n)} · {time.time() - t0:.0f} s")
    for r in w.rows:
        flags = [d for d in r["did"] if d.startswith(("ERROR", "OJO", "TAPADO"))] + (["NO SE DESHACE"] if r.get("undo") is False else []) + (["SIN EFECTO"] if r in dead else [])
        if flags or r.get("layout"):
            print("-", r["page"], "·", r["control"], "·", flags, *(["\n     " + x for x in r.get("layout", [])]))
    sys.stdout.flush()
    import aislar as AI
    AI._finish()                                       # `_exit` no pasa por la limpieza: sin esto queda la carpeta de prueba
    os._exit(0)


if __name__ == "__main__":
    main()
