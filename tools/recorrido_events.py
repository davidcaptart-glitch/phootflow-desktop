"""Pulsa de verdad todo EVENTS en la ventana de PhootFlow, con un torneo dibujado, y apunta qué ha hecho cada cosa.

    python tools/recorrido_events.py <carpeta> events [1366x768] [solo=<apartado>[,<apartado>]] [-v]

Apartados: vacío, cada tarea y panel de la barra, los menús, la revisión, Presets, Entrégame, Adelanto, las ventanas de abrir, exportar, compartir y
personas, y cada acción del registro. Lo que abre una ventana se recorre también por dentro y se cancela. Analizar y exportar solo se apuntan: su
recorrido con archivos de verdad es `tests/test_events_recorrido.py`. Nada sale a internet. Queda `events_<tamaño>.json` y una captura por apartado."""
import copy
import dataclasses
import faulthandler
import json
import os
import re
import sys
import tempfile
import time
import traceback
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.recorrido_graphics as RG  # noqa: E402
from tools.recorrido_botones import SIZE, aislar, pump  # noqa: E402

ONLY = RG.ONLY
BIG = ("thumb", "preview", "sal")


class Events(RG.Graphics):
    # ------------------------------------------------ la sesión
    def doc(self) -> str:
        m = self.v
        if not m.photos:
            return ""
        ph = [{f.name: getattr(p, f.name) for f in dataclasses.fields(p) if f.name not in BIG} for p in m.photos]
        return json.dumps([ph, m.snapshot()], sort_keys=True, default=str)

    def keep_state(self) -> None:
        m = self.v
        self.held = [{f.name: copy.deepcopy(getattr(p, f.name)) for f in dataclasses.fields(p) if f.name not in BIG} for p in m.photos], copy.deepcopy(m.snapshot()), list(m.photos)
        self.base = self.doc()

    def back(self) -> None:
        """La sesión, como al empezar: no todo lo de Events se deshace con Ctrl+Z (los ajustes de la sesión, no)."""
        m = self.v
        m.photos = list(self.held[2])
        for p, d in zip(m.photos, self.held[0]):
            for k, x in d.items():
                setattr(p, k, copy.deepcopy(x))
        m.apply_snapshot(copy.deepcopy(self.held[1]))
        m._ev_undo.clear()
        m.fill_grid()
        m.grid.setCurrentRow(4)
        pump(.1)

    def state(self) -> None:
        import events_layout as EVL
        import events_pick_ui as EPK
        m, (task, how) = self.v, self.where[:2]
        m.worker = None                                          # el análisis de mentira no acaba nunca
        if self.sh.stack.currentWidget() is not m:
            self.sh.switch("events", quiet=True)
        if task == "vacio":
            return
        page = getattr(m, "pick_view", None)
        if page is not None and not page.isHidden() and how not in ("pick", "adelanto"):
            EPK.close_pick(m)
        pp = getattr(m, "presets_page", None)
        if pp is not None and pp.isVisible() and how != "presets":
            pp.close_page()
        if self.doc() != self.base:
            self.back()
        if how in ("review", "adjust", "deliver"):
            m.mc.choose(how)
        if m.ev_mode != "loupe" and task not in ("grid", "compare"):
            EVL.set_mode(m, "loupe")
        if task in ("grid", "compare") and m.ev_mode != task:
            EVL.set_mode(m, task)
        if task in ("photo", "crop", "level", "bw", "ai", "refs") and m.mc.at != task:
            m.mc.open(task)
        if how == "presets" and (pp is None or not pp.isVisible()):
            EVL.open_presets(m)
            m.presets_page.nav["boda"].click()
        if how in ("pick", "adelanto"):
            self.pick_page(task, how)
        pump(.08)

    def pick_page(self, task: str, how: str) -> None:
        import events_adelanto as AD
        import events_pick_ui as EPK
        m = self.v
        v = getattr(m, "pick_view", None)
        if v is None or v.isHidden():
            EPK.open_pick(m, adelanto=how == "adelanto")
            v = m.pick_view
            for _ in range(100):
                if v.page != "wait":
                    break
                pump(.1)
            if how == "adelanto":
                v.ck = AD.Check(blocked={}, asking={}, sure=set())
        if task == "ask":
            return v.go("ask") if v.page != "ask" else None
        if v.pick is None or len(v.pick.sel) < 10:                     # lo pulsado antes puede haberla dejado casi vacía
            v._set_n(60)
            v._ask(person=2)
            v.propose()
        if v.page != task:
            if task == "faces":
                p = v.pick
                v.show_faces(max((x for x in p.sel if p.by_key[x]["faces"] < 3), key=lambda x: len(p.burst(x))))
            elif task == "swap":
                v.show_swap(v.pick.sel[5])
            elif task == "conflict":
                v.after_proposal(v.pick.set_request(n=14, person=9))
            else:
                v.go(task)
            pump(.6)

    # ------------------------------------------------ dónde se pulsa
    def scope(self) -> list:
        d = self.v.mc
        out, seen = [], set()
        for r in [self.v] + [x for x in (d.bar, d.sel, d.panel, d.steps, *d.extra) if x is not None]:
            for w in self.widgets(r):
                if id(w) not in seen:
                    seen.add(id(w))
                    out.append(w)
        return out

    def name(self, w) -> str:
        return re.sub(r": \d+$", "", super().name(w))              # «Quitar sin cambiarla: 21» es el mismo botón con 20

    def common(self, w) -> bool:
        d = self.v.mc
        return any(x is not None and x.isAncestorOf(w) for x in (d.bar, d.sel)) or w.window() is not self.sh

    def one(self, name, kind, fn, w=None):
        row = super().one(name, kind, fn, w)
        z = self.sh.size()
        if (z.width(), z.height()) != (RG.W, RG.H):
            row["did"].append(f"OJO: la ventana pasa a {z.width()}x{z.height()}")
            row["wide"] = self.wide_ones(self.sh)
            print(row["wide"], flush=True)
            self.sh.resize(RG.W, RG.H)
        if row.get("undo") is False:                             # lo que no es de la foto elegida (ajustes de la sesión) no tiene Ctrl+Z: se apunta aparte
            row["undo_note"] = "no se deshace con Ctrl+Z"
        return row

    def wide_ones(self, w, d: int = 0) -> list:
        """Quién pide más sitio del que hay, de fuera a dentro."""
        out = []
        for c in w.children():
            if isinstance(c, RG.QWidget) and not c.isWindow():
                z = c.minimumSizeHint().expandedTo(c.minimumSize())
                if (z.width() > RG.W - 120 or z.height() > RG.H - 40) and d < 12:
                    out.append(f"{'.' * d}{type(c).__name__}#{c.objectName()} {z.width()}x{z.height()}{'' if c.isVisible() else ' oculto'}")
                    out += self.wide_ones(c, d + 1)
        return out

    def window(self, name: str, make) -> None:
        """Una ventana que se abre desde dentro de otra o al exportar: se recorre igual."""
        if ONLY and name not in ONLY:
            return
        self.page, self.where = name, ("", "review", False)
        self.state()
        self.one(name, "ventana", make)
        self.state()
        self.save()

    def actions(self) -> None:
        from actions import bind as AB
        from actions import registry as R
        if ONLY and "acciones" not in ONLY:
            return
        self.page, self.where = "acciones", ("photo", "review", False)
        for a in R.actions("events"):
            self.state()
            self.one(f"{a.id} ({a.name})", "acción", lambda a=a: AB.run(a.id))
        self.save()

    # ------------------------------------------------ todo
    def run(self) -> None:
        import app as A
        import engine as E
        import entitlements as EN
        import events_layout as EVL
        import events_pick as P
        import eyes
        import graphics_fonts
        import people_ui as PU
        import progress_panel as PP
        import settings_link as SL
        import share_core as SC
        import share_ui as SU
        import tests.pick_session as S
        from tools.capturas_recetas import torneo
        self.walked, self.done_all = set(), {}
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = tempfile.mkdtemp()
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: self.note("busca", "actualizaciones")
        A.Worker.start = lambda w: self.note("empieza", getattr(w, "mode", "") or "trabajo")
        E.EYES["ready"] = True
        teams = P.teams_of
        P.teams_of = lambda *a: (teams(*a)[0], {t: n for t, (n, _c) in S.TEAMS.items()})
        det, exp = torneo.install(S)
        for p in (mock.patch.object(E, "faces_raw_shared", det), mock.patch.object(eyes, "face_expressions", exp), mock.patch.object(E, "faces_enabled", lambda: True)):
            p.start()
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
        sh.switch("events", quiet=True)
        pump(1)
        m = self.v = sh.events
        m.undo = lambda: EVL.undo(m)
        self.base, self.held = "", ([], {}, [])
        self.part("vacío", "vacio")
        S.open_in(m, os.path.join(tempfile.mkdtemp(), "Torneo de primavera"), 60)
        m.worker = None
        m.grid.setCurrentRow(4)
        pump(1)
        self.keep_state()
        for part, tasks in (("review", ("", "grid", "compare")), ("adjust", ("photo", "crop", "level", "bw", "ai")), ("deliver", ("",)), ("adjust", ("refs",))):
            for t in tasks:
                self.part(f"{part} {t}".strip(), t, part)
        self.part("presets", "", "presets")
        for t in ("ask", "grid", "faces", "people", "swap", "conflict", "accept"):
            self.part(f"entregame {t}", t, "pick")
        for t in ("grid", "accept"):
            self.part(f"adelanto {t}", t, "adelanto")
        pb = m.people_bar
        prog = PP.ExportProgress(m, "Exportando la sesión")
        prog.set_plan([("edit", "Revelar y guardar", 60), ("zip", "Originales en un ZIP", None)])
        for name, make in (("abrir carpeta", lambda: A.ModeDialog(m, m.src.text(), None, None).exec()), ("como editar", lambda: m.open_setup(True)),
                           ("revision", m.open_review), ("ajustes de la sesión", m.sheet.exec), ("exportando", prog.exec),
                           ("compartir entrega", lambda: SU.ShareDialog(m, SC.DELIVERY, "Torneo", 60, SU.events_images(m), A.CFG_DIR).exec()),
                           ("compartir galería", lambda: SU.ShareDialog(m, "gallery", "Torneo", 60, SU.events_images(m), A.CFG_DIR).exec()),
                           ("conectar drive", lambda: A.DriveSetupDialog(m).exec()), ("aprender", lambda: A.LearnDialog(m).exec()),
                           ("caras", lambda: PU.FacesDialog(pb, pb.people.groups()[0]).exec()),
                           ("exportar personas", lambda: PU.ExportPeopleDialog(pb, pb.people.groups()[:1]).exec()),
                           ("menú de la foto", lambda: m.grid.customContextMenuRequested.emit(m.grid.visualItemRect(m.grid.item(4)).center())),
                           ("vaciar", lambda: EVL.escape(m))):
            self.window(name, make)
        self.actions()
        self.save()


def main() -> None:
    dest = os.path.abspath(sys.argv[1]) if os.path.isabs(sys.argv[1]) else os.path.join(aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1])
    os.makedirs(dest, exist_ok=True)
    faulthandler.enable()
    faulthandler.dump_traceback_later(int(os.environ.get("TOPE", 3300)), exit=True)
    w, t0 = Events(dest, "events"), time.time()
    try:
        w.run()
    except BaseException:
        traceback.print_exc()
        w.save()
    n = [r for r in w.rows if r["kind"] not in ("pantalla", "apagado")]
    dead = [r for r in n if not r["did"]]
    print(f"EVENTS {SIZE}: pulsados {len(n)} · sin efecto {len(dead)} · errores {sum(any('ERROR' in d for d in r['did']) for r in n)} · {time.time() - t0:.0f} s")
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
