"""Pulsa de verdad todo FLOW en la ventana de PhootFlow, con un álbum inventado, y apunta qué ha hecho cada cosa.

    python tools/recorrido_flow.py <carpeta> flow [1366x768] [solo=<apartado>[,<apartado>]] [-v]

Apartados: el inicio, cada tarea de la barra (Maquetar, Imprenta, Compartir), cada tipo de elemento elegido y cada acción del registro. Lo
que abre una ventana se recorre también por dentro y se cancela: el documento no puede cambiar. Lo que lo cambia se deshace. Queda
`flow_<tamaño>.json` y una captura por apartado y por ventana. Es `recorrido_graphics` con lo propio de Flow: álbum de 4 páginas con paisajes
y bodegones dibujados (`fotos_inventadas`), portada con título y una línea; nada sale a internet (Drive simulado)."""
import faulthandler
import json
import os
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.fotos_inventadas as FI  # noqa: E402
import tools.recorrido_graphics as RG  # noqa: E402
from tools.recorrido_botones import SIZE, aislar, pump  # noqa: E402

ONLY = RG.ONLY
SKIP = RG.SKIP + ("present", "fullscreen")
TASKS = ("pages", "photos", "text", "design", "check", "tech", "sizes", "gallery", "review", "notes")
PRESSED = ("maker", "price", "frame", "link")            # tareas sin panel: abren su ventana o cambian la herramienta


class Flow(RG.Graphics):
    # ------------------------------------------------ el documento
    def design(self) -> dict:
        """Álbum de 4 páginas: portada (foto grande, título debajo y una línea) y las demás con las fotos repartidas."""
        import flow_assets as FA
        import flow_model as FM
        import flow_story as ST
        import graphics_engine as G
        doc = FM.new_document("Verano en la sierra", FM.MULTIPAGE, "Álbum 30×30 cm", pages=4)
        recs = [FA.asset_record(p, "file") for p in self.phs[1:]]
        ST.build(doc, recs, at=0, density="fit", chapter_pages=False)
        W, H = doc["w"], doc["h"]
        cover = doc["pages"][0]
        ph = G.image_el({"w": W, "h": H}, self.phs[0], 1.5)
        ph.update(x=W * .08, y=H * .08, w=W * .84, h=H * .56)
        t = G.text_el({"w": W, "h": H}, "Verano en la sierra", "title", color="#20242E", size=round(H * .065, 1))
        t.update(x=W * .08, y=H * .7, w=W * .84, align="center")
        t["h"] = G.text_height(t)
        sub = G.text_el({"w": W, "h": H}, "Lagos, montañas y la mesa de la casa", "body", color="#5A6070",
                        size=round(H * .026, 1))
        sub.update(x=W * .08, y=t["y"] + t["h"] + H * .025, w=W * .84, align="center")
        sub["h"] = G.text_height(sub)
        s = G.shape_el({"w": W, "h": H}, "rect")
        s.update(x=W * .42, y=t["y"] + t["h"] + H * .01, w=W * .16, h=max(2.0, H * .004), fill="#C8A060", stroke_w=0)
        cover["elements"] += [ph, t, s, sub]
        img = [e["id"] for e in doc["pages"][1]["elements"] if e.get("type") == "image"]
        self.els = {"image": img[:1], "text": [t["id"]], "shape": [s["id"]], "many": [s["id"], t["id"], sub["id"]]}
        self.at = {"image": 1, "text": 0, "shape": 0, "many": 0, "": 1}
        return FM.normalize(doc) or doc                     # como sale al volver a abrirlo: lo de antes y lo de después, iguales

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
        if self.v.page != self.at.get(what, 1):              # la portada lleva el título; las fotos, la página 2
            self.v.set_page(self.at.get(what, 1))
            pump(.1)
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
        self.phs = [FI.scene(os.path.join(d, f"sierra_{i}.jpg"), i) for i in range(9)]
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
        self.walk_inside()
        self.save()

    def walk_inside(self) -> None:
        """Las ventanas que piden algo antes (un artículo, fotos elegidas, una revisión, una marca, un IDML): se prepara
        y se abren, y el recorrido pulsa lo que llevan dentro."""
        from actions import bind as AB
        if ONLY and "dentro" not in ONLY:
            return
        v = self.v
        self.page, self.where = "dentro", ("", "", False)

        def article():
            AB.run("flow.add.story_frame")
            pump(.3)
            AB.run("flow.text.edit_story")

        def story():
            v.lib.import_files(list(self.phs))
            v.refresh_library()
            v.lib_list.selectAll()
            v.auto_layout()

        def review_pdf():
            import flow_share as SH                        # la revisión, como la deja «Nueva revisión» al aceptar
            sh = SH.new_share(v.doc, "review", "Verano en la sierra · revisión 1")
            sh["items"] = SH.review_items(v.doc, list(range(len(v.doc["pages"]))))
            v._share_changed(sh, "Nueva compartición")
            pump(.3)
            v.share_report_pdf()

        def brand():
            from tests.test_brandcheck_modules import make_brand
            make_brand(v.cfg_dir)
            AB.run("flow.design.brand_check")

        def idml():
            from tests.test_interchange_idml import make_idml
            path = os.path.join(tempfile.mkdtemp(), "folleto.idml")
            make_idml(path)
            v.import_idml(path)

        for name, fn in (("Editar el artículo", article), ("Maquetar con fotos (STORY)", story),
                         ("Informe de la revisión en PDF", review_pdf), ("Comprobar la marca", brand),
                         ("Abrir un IDML", idml)):
            self.fresh()
            self.state()
            self.one(name, "ventana", fn)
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
    import aislar
    aislar._finish()                                   # sin esto queda la carpeta con los enlaces a los modelos
    os._exit(0)


if __name__ == "__main__":
    main()
