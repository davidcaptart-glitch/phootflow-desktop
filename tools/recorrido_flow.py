"""Pulsa de verdad todo FLOW en la ventana de PhootFlow, con un álbum inventado, y apunta qué ha hecho cada cosa.

    python tools/recorrido_flow.py <carpeta> flow [1366x768] [solo=<apartado>[,<apartado>]] [-v]

Apartados: el inicio, cada tarea de la barra (Maquetar, Imprenta, Compartir), cada tipo de elemento elegido y cada acción del registro. Lo
que abre una ventana se recorre también por dentro y se cancela: el documento no puede cambiar. Lo que lo cambia se deshace. Queda
`flow_<tamaño>.json` y una captura por apartado y por ventana. Es `recorrido_graphics` con lo propio de Flow: álbum de 4 páginas con fotos
dibujadas, un título y una forma; nada sale a internet (Drive simulado)."""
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

ONLY = RG.ONLY
SKIP = RG.SKIP + ("present", "fullscreen")
TASKS = ("pages", "photos", "text", "design", "check", "tech", "sizes", "gallery", "review", "notes")
PRESSED = ("maker", "price", "frame", "link")            # tareas sin panel: abren su ventana o cambian la herramienta


class Flow(RG.Graphics):
    # ------------------------------------------------ el documento
    def design(self) -> dict:
        import flow_assets as FA
        import flow_model as FM
        import flow_story as ST
        import graphics_engine as G
        doc = FM.new_document("Álbum de verano", FM.MULTIPAGE, "Álbum 30×30 cm", pages=4)
        recs = [FA.asset_record(p, "file") for p in self.phs]
        ST.build(doc, recs, at=0, density="fit")
        pg = doc["pages"][1]                                        # la 1 queda en blanco, como en un álbum de verdad
        t = G.text_el({"w": doc["w"], "h": doc["h"]}, "TORNEO DE VERANO", "title")
        t.update(x=40, y=40, w=doc["w"] - 80)
        t["h"] = G.text_height(t)
        s = G.shape_el({"w": doc["w"], "h": doc["h"]}, "rect")
        s.update(x=40, y=doc["h"] - 140, w=300, h=90)
        pg["elements"] += [s, t]
        img = [e["id"] for e in pg["elements"] if e.get("type") == "image"]
        self.els = {"image": img[:1], "text": [t["id"]], "shape": [s["id"]], "many": [s["id"], t["id"]]}
        return doc

    def fresh(self, pick: str = "") -> None:
        import flow_store as FS
        doc = self.design()
        self.v.load_doc(doc, FS.doc_path(self.v.cfg_dir, doc["id"]))
        self.v.set_page(1)
        pump(.2)
        self.pick(pick)
        self.base = self.doc()

    def pick(self, what: str) -> None:
        self.sel = what
        c = self.v.canvas
        c.sel = list(self.els.get(what, []))
        c.selection_changed.emit()
        c.update()
        pump(.08)

    def doc(self) -> str:
        d = self.v.doc
        if not isinstance(d, dict):
            return ""
        d = {k: x for k, x in d.items() if k not in ("modified", "updated", "created", "shares", "ui", "view")}
        return json.dumps(d, sort_keys=True, default=str, ensure_ascii=False)

    # ------------------------------------------------ dónde se pulsa
    def scope(self) -> list:
        d = self.v.mc
        roots = [self.v] + [x for x in (d.bar, d.sel, d.panel, getattr(d, "fill", None)) if x is not None]
        out, seen = [], set()
        for r in roots:
            for w in self.widgets(r):
                if id(w) not in seen:
                    seen.add(id(w))
                    out.append(w)
        return out

    def common(self, w) -> bool:
        d = self.v.mc
        return any(x is not None and x.isAncestorOf(w) for x in (d.bar, d.sel)) or w.window() is not self.sh

    def state(self) -> None:
        v = self.v
        if self.where[0] == "home":
            if v.stack.currentWidget() is not v.home:
                v.go_home()
                pump(.1)
            return
        if v.stack.currentWidget() is not v.editor or self.doc() != self.base:
            self.fresh(self.where[1])
        elif [e["id"] for e in v.canvas.selected()] != self.els.get(self.where[1], []):
            self.pick(self.where[1])
        if self.where[0] and self.where[0] not in PRESSED and v.mc.at != self.where[0]:
            v.mc.open(self.where[0])
        pump(.05)

    def one(self, name, kind, fn, w=None):
        v, path = self.v, self.v.path

        def run():
            fn()
            if self.where[0] != "home" and v.doc is None and path:      # se fue al inicio: se apunta y se vuelve
                self.note("va al inicio", "Documentos de Flow")
                v.open_path(path)
                pump(.2)
        r = super().one(name, kind, run, w)
        if self.sh.stack.currentWidget() is not self.v:
            self.sh.switch("flow", quiet=True)
            pump(.3)
        return r

    def actions(self) -> None:
        from actions import bind as AB
        from actions import registry as R
        if ONLY and "acciones" not in ONLY:
            return
        for sel in ("image", "text", "many"):
            self.page, self.where = f"acciones con {sel}", ("", sel, False)
            for a in R.actions("flow"):
                if a.id.rsplit(".", 1)[-1] in SKIP or a.params and any(p.get("required") for p in (a.params.values() if isinstance(a.params, dict) else a.params) if isinstance(p, dict)):
                    continue
                if sel != "image" and not a.id.startswith(("flow.object", "flow.text", "flow.edit")):
                    continue
                self.state()
                self.one(f"{a.id} ({a.name})", "acción", lambda a=a: AB.run(a.id))
            self.save()

    def run(self) -> None:
        import app as A
        import entitlements as EN
        import graphics_fonts
        import settings_link as SL
        self.walked, self.done_all = set(), {}
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = tempfile.mkdtemp()
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        d = tempfile.mkdtemp()
        self.phs = [RG.photo(os.path.join(d, f"verano_{i}.jpg"), i * 35) for i in range(8)]
        A.make_app()
        graphics_fonts.load()
        self.install()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh.apply_rights()
        sh.resize(RG.W, RG.H)
        sh.show()
        sh.frame_c.set_on(True)
        sh.switch("flow", quiet=True)
        pump(1)
        self.v = sh.made("flow")
        try:
            from tests.test_flow_share import FakeDrive
            self.v.drive_factory = lambda: FakeDrive()
        except Exception:
            traceback.print_exc()
        self.v.go_home()
        pump(.3)
        self.part("inicio", "home")
        self.fresh()
        for t in TASKS:
            self.part(t, t)
        for t in PRESSED:
            self.part(t, "")
            self.one(f"tarea {t}", "tarea", lambda t=t: self.v.mc.press(t))
        for s in ("image", "text", "shape", "many"):
            self.part(f"elegido {s}", "pages", s)
        self.actions()
        self.save()


def main() -> None:
    dest = os.path.abspath(sys.argv[1]) if os.path.isabs(sys.argv[1]) else os.path.join(aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1])
    os.makedirs(dest, exist_ok=True)
    faulthandler.enable()
    faulthandler.dump_traceback_later(int(os.environ.get("TOPE", 3300)), exit=True)
    w, t0 = Flow(dest, "flow"), time.time()
    try:
        w.run()
    except BaseException:
        traceback.print_exc()
        w.save()
    n = [r for r in w.rows if r["kind"] not in ("pantalla", "apagado")]
    dead = [r for r in n if not r["did"]]
    print(f"FLOW {SIZE}: pulsados {len(n)} · sin efecto {len(dead)} · errores {sum(any('ERROR' in d for d in r['did']) for r in n)} · {time.time() - t0:.0f} s")
    for r in w.rows:
        flags = [d for d in r["did"] if d.startswith(("ERROR", "OJO", "TAPADO"))] + (["NO SE DESHACE", *r.get("diff", [])] if r.get("undo") is False else []) + (["SIN EFECTO"] if r in dead else [])
        if flags or r.get("layout"):
            print("-", r["page"], "·", r["control"], "·", flags, *(["\n     " + x for x in r.get("layout", [])]))
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
