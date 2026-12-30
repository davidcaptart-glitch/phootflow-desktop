"""Pulsa de verdad todo lo que hay en «Directo», dentro de la ventana de PhootFlow, en cada momento de un evento, y lo apunta.

    python tools/recorrido_directo.py <carpeta> live [1366x768|1920x1080] [aceptar] [solo=<parte del nombre de un momento, o desde qué número>]

Es `recorrido_botones.py` (mismas reglas, mismas columnas) con lo que Directo tiene de distinto: no hay un trabajo que se abre, sino un evento que
pasa por momentos (sin evento, sin fotos, en marcha, en pausa, con cada aviso, revisando, en la sala, con invitados, cerrando, entregado, con tardías).
El evento lo hace `escena_directo.py`: una boda dibujada, sin red. La galería con servidor propio no se recorre: está apagada."""
import json
import os
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools import recorrido_botones as R  # noqa: E402  (prepara la pantalla de mentira: va antes que nada)
from tools.escena_directo import Directo, pump  # noqa: E402

R.pump = pump

KINDS = (("folder_lost", {}), ("folder_lost", {"source": "E:"}), ("disk", {"free": 1 << 30}), ("damaged", {"file": "DSC01041.jpg"}), ("failed", {"file": "DSC01041.jpg"}),
         ("aside", {"file": "DSC01041.jpg"}), ("missing", {"file": "DSC01041.jpg"}), ("scene", {"scene": "Boda"}), ("review", {}), ("recovered", {}), ("internal", {}), ("copy", {}))


class Walk(R.Walk):
    def doc(self) -> str:
        s, v = self.v.s, self.v
        if s is None or getattr(s, "store", None) is None:
            return ""
        d = [[r["key"], r["keep"], r["fav"], r["reviewed"]] for r in s.listing()]
        return json.dumps([d, v.info, v.wall.opts, s.wall_hidden(), s.closed(), s.paused], default=str, sort_keys=True)

    def idle(self, secs: float = 60) -> None:
        end = time.time() + secs
        while time.time() < end:
            pump(.03)
            if not (self.v._delivering() or self.v.close_page.job or self.v.share.linking):
                return
        self.note("ERROR", "sigue trabajando al minuto")

    def go(self, _key: str) -> None:
        self.page = self.where
        self.moment()
        self.v.now.swapped = self.v.review.swapped = 0.0

    def reopen_doc(self) -> None:
        pass

    def press(self, w, kind: str, choice=None) -> dict:
        self.v.now.swapped = self.v.review.swapped = 0.0
        real, self.page = self.page, self.v.frame.current()   # para decir «va al apartado…»
        self.label = real
        r = super().press(w, kind, choice)
        r["page"] = real
        self.page = real
        return r

    def shot(self, w, name: str) -> str:
        return super().shot(w, name.replace(self.v.frame.current(), getattr(self, "where", ""), 1) if hasattr(self, "where") else name)

    # ------------------------------------------------ los momentos
    def moments(self):
        from live import close_view as CV
        from live import review_view as RV
        from live import session as L
        d, v = self.d, self.v

        def none(page):
            def f():
                if v.s is not None:
                    d.stop()
                v.frame.go(page)
            return f

        def on(page, more=None):
            def f():
                if v.s is None or v.s.folder != d.folder:
                    if v.s is not None:
                        d.stop()
                    d.begin()
                if v.s.closed():
                    v.s.reopen()
                if v.s.paused:
                    v.s.resume()
                if v.frame.current() != page:
                    v.frame.go(page)
                    pump(.1)
                if more:
                    more()
                pump(.05)
            return f

        def alert(kind, data):
            def f():
                if v.s.alert() is None or v.s.alert()["kind"] != kind:
                    d.notice(kind, "Texto del aviso", data.get("file", "") or kind, **data)
            return f

        def way(which, state):
            def f():
                p = v.share
                if p.way != which:
                    p.choose_way(which)
                if state == "open" and not p.e.is_open():
                    p._go("setup")
                    p.studio.setText("Estudio Luz")
                    if which == "wifi":
                        p.ssid.setText("Finca Los Olivos")
                        p.password.setText("aceituna26")
                    pump(.2)
                    p.open_it()
                    d.until(lambda: p.e.state()["waiting"] == 0, 30)
                if state == "setup" and p.e.is_open():
                    p.e.close()
                    d.until(lambda: not p.e.is_open(), 20)
                p._go("open" if state == "open" else "setup")
                p.refresh()
                pump(.1)
            return f

        def linked(yes, then):
            def f():
                d.linked = yes
                then()
                v.share.refresh()
            return f

        def noreach(wall, public=False):
            def f():
                d.net.update(wall=wall, public=public)
                way("wifi", "open")()
                v.share.noreach = True
                v.share.net = dict(d.net)
                v.share.refresh()
            return f

        def tab(k, state):
            def f():
                v.receive.show_tab(k)
                if (v.receive.sw_cam if k == "camera" else v.receive.sw_tel).isChecked() != state:
                    (v.desk.camera if k == "camera" else v.desk.phone)(state)
                    v.receive.refresh()
            return f

        def wall(state):
            def f():
                if state and v.wall.state == "off":
                    v.wall.turn_on()
                elif not state and v.wall.state != "off":
                    v.wall.turn_off()
            return f

        def closing(each):
            def f():
                on("close")()
                c = v.close_page
                if c.plan is None or c.job is not None:
                    d.close_plan()
                if each:
                    c.open_each(CV.EVERY)
                else:
                    c.show_summary()
            return f

        def closed(late=False, pending=False):
            def f():
                if v.s is None:
                    d.begin()
                if not v.s.closed():
                    d.close_plan()
                    v.close_page.late[L.ASK].setChecked(True)
                    d.deliver()
                if late and not v.s.late():
                    d.photos(1)
                if pending:
                    from live import deliver as DL
                    DL.start(v.s)
                    v._said = ""
                v.frame.go("panel")
                v._refresh_panel()
            return f
        yield "01 sin evento · Panel", none("panel")
        yield "02 sin evento · Evento", none("event")
        for p, n in (("panel", "Panel"), ("event", "Evento"), ("now", "En directo"), ("review", "Revisar"), ("wall", "Pantalla"), ("guests", "Invitados")):
            yield f"03 sin fotos · {n}", on(p)
        d.begin()
        d.photos(9)
        d.decide()
        yield "10 en marcha · Panel", on("panel")
        yield "11 en marcha · Evento", on("event")
        yield "12 en marcha · En directo, la última", on("now", lambda: v.now.go_last())
        yield "13 en marcha · En directo, una anterior", on("now", lambda: v.now.show_key(d.keys()[2]))
        yield "14 en marcha · En directo, en pausa", on("now", lambda: v.s.pause() or v.now.refresh())
        for i, (k, data) in enumerate(KINDS):
            yield f"15 aviso {k}{' de la tarjeta' if data.get('source') else ''}", on("now", alert(k, data))
        for n in [n for n in v.s.notices if not n["seen"]]:
            v.s.ack(n["id"])
        yield "20 Recibir de la cámara, apagado", on("receive", tab("camera", False))
        yield "21 Recibir de la cámara, encendido", on("receive", tab("camera", True))
        yield "22 Recibir del móvil, encendido", on("receive", tab("phone", True))
        yield "30 Revisar", on("review", lambda: v.review.set_filter(RV.ALL) if v.review.filter != RV.ALL else None)
        yield "31 Revisar, un filtro sin ninguna", on("review", lambda: v.review.set_filter(RV.FRESH))
        yield "40 Pantalla del evento, apagada", on("wall", wall(False))
        yield "41 Pantalla del evento, encendida", on("wall", wall(True))
        yield "42 En directo, con la sala encendida", on("now", lambda: (wall(True)(), v.now.show_key(d.keys()[0])))
        yield "50 Invitados por la nube, sin conectar", on("guests", linked(False, way("cloud", "setup")))
        yield "51 Invitados por la nube, preparar", on("guests", linked(True, way("cloud", "setup")))
        yield "52 Invitados por la nube, abierta", on("guests", way("cloud", "open"))
        yield "53 Invitados por la wifi, preparar", on("guests", way("wifi", "setup"))
        yield "54 Invitados por la wifi, abierta", on("guests", way("wifi", "open"))
        yield "55 Invitados por la wifi, Windows lo bloquea", on("guests", noreach("no", True))
        yield "56 Invitados por la wifi, el router no deja", on("guests", noreach("ok"))
        yield "60 Cerrar, el resumen", closing(False)
        yield "61 Cerrar, foto a foto", closing(True)
        yield "70 entregado · Panel", closed()
        yield "71 entrega a medias · Panel", closed(pending=True)
        yield "72 entregado y llega una tarde · Panel", closed(late=True)
        yield "73 entregado · Revisar", lambda: (closed()(), v.frame.go("review"))

    def run(self) -> None:
        import app as A
        A.make_app()
        tmp = tempfile.mkdtemp(prefix="Fotos ")
        import entitlements as EN
        import settings_link as SL
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = os.path.join(tmp, "datos")
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        self.install()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh._rights_timer.stop()                          # a los 10 minutos volvería a mirar la licencia, que aquí no hay, y saltaría a otro módulo
        sh.apply_rights()
        sh.resize(R.W, R.H)
        sh.show()
        sh.frame_c.set_on(True)
        self.key = "ws:live"
        self.d = Directo(sh, tmp, 900)
        self.v = self.d.v
        was = type(self.v).doc                                 # el recorrido común mira el `id` del documento: aquí solo hay nombre
        type(self.v).doc = property(lambda v: {**(was.fget(v) or {}), "id": None})
        self.done_all, self.found, self.pid, self.base = {}, [], None, None
        self.space = "directo"                                  # cada momento deja el evento como toca: que el recorrido común no lo reabra
        try:
            for name, fn in self.moments():
                if R.ONLY and (name[:2] < R.ONLY if R.ONLY.isdigit() else R.ONLY.lower() not in name.lower()):
                    continue
                self.where, self.moment = name, fn
                t = time.time()
                fn()
                pump(.5)
                super(Walk, self).shot(sh, name)
                self.rows.append({"page": name, "control": "(el momento)", "kind": "pantalla", "did": [], "layout": self.layout(sh)})
                done, off = set(), {}
                self.page = name
                self.sweep(name, done, off, "")
                for (n, _c), tip in off.items():
                    self.rows.append({"page": name, "control": n, "kind": "apagado", "did": [tip]})
                self.save()
                print(f"{name}: {len(done)} en {time.time() - t:.0f} s", flush=True)
        except BaseException:
            traceback.print_exc()
            self.save()
        self.d.stop()

    def common(self, w) -> bool:
        return not self.v.frame.pages.isAncestorOf(w)


if __name__ == "__main__":
    R.Walk = Walk
    R.main()
