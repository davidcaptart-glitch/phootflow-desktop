"""Encargo de la IA en Graphics (D-250/D-251) con un proveedor falso: el bucle diseña de verdad con las herramientas
del registro sobre un documento propio, sin ventana. Nunca sale nada a la red."""
import tests._qt_env  # noqa: E402,F401

import json
import os
import shutil
import tempfile
import unittest

import graphics_engine as G

from PySide6.QtWidgets import QApplication

from ai_system import battery as BT
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import providers as PV

APP = QApplication.instance() or QApplication([])
_SAVED = {}


def setUpModule():
    """Las herramientas de diseñar de Flow se abren a la IA con `actions.graphics.DESIGN_AI`; aquí se prueban
    abiertas aunque el interruptor siga apagado, y se dejan como estaban."""
    import dataclasses
    from actions import graphics as AGR
    from actions import registry as R
    R.load_builtin()
    for a in AGR.DESIGN:
        _SAVED[a.id] = R._REGISTRY[a.id]
        R._REGISTRY[a.id] = dataclasses.replace(R._REGISTRY[a.id], ai=True)


def tearDownModule():
    from actions import registry as R
    R._REGISTRY.update(_SAVED)


def call(tool, **args):
    call.n = getattr(call, "n", 0) + 1
    return PV.Call(f"c{call.n}", tool, args)


def concert_script():
    """Lo que haría un buen modelo con el post del concierto."""
    return [
        PV.Turn(text="Te propongo tres ideas.", stop=PV.TOOLS, calls=[call("propose_ideas", ideas=[
            {"title": "Cartel oscuro", "description": "Fondo negro y título grande."},
            {"title": "Luz de luna", "description": "Azul noche con un círculo claro."}])]),
        PV.Turn(stop=PV.TOOLS, calls=[
            call("graphics__doc__new", size="Instagram cuadrado", name="Concierto Sala Luna", background="#101020"),
            call("graphics__el__add_text", text="Concierto en la Sala Luna", role="title"),
            call("graphics__el__add_text", text="Viernes 20 · 21:00 · Entradas 12 €", role="body"),
            call("look")]),
        PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="Post cuadrado con título y datos del concierto.")],
                usage=PV.Usage(3000, 200, 0, 2500)),
    ]


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def runner(self, script, text="Post de Instagram del concierto del viernes 20 a las 21:00 en la Sala Luna"):
        prov = PV.FakeProvider(script)
        e = ER.new_errand(text, [], "graphics", "fake", "fake-1")
        events = []
        r = EN.make_runner(self.cfg, e, prov, on_event=events.append)
        return r, prov, events


class LoopTests(Base):
    def test_full_errand_designs_editable_and_waits(self):
        r, prov, events = self.runner(concert_script())
        r.run_here()
        self.assertEqual(r.e.state, ER.CHOOSING)                 # propuso ideas y espera
        self.assertEqual(len(r.e.question["ideas"]), 2)
        r.run_here("La 2")
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)    # nada se da por bueno solo
        d = r.host.d
        texts = [e["text"] for e in d["elements"] if e["type"] == "text"]
        self.assertIn("Concierto en la Sala Luna", texts)       # editables, nunca una imagen plana
        self.assertEqual(d["bg"], "#101020")
        steps = [ev for ev in events if ev["kind"] == "step"]
        self.assertGreaterEqual(len(steps), 3)
        self.assertTrue(any(ev["changed"] for ev in steps))
        # lo que salió: el encargo tal cual y una miniatura con las fotos en gris; ninguna ruta
        sent = json.dumps([[getattr(p, "text", "") for m in q.messages for p in m.parts] for q in prov.requests],
                          ensure_ascii=False)
        self.assertIn("Sala Luna", sent)
        self.assertNotIn(self.cfg, sent)
        imgs = [p.image for q in prov.requests for m in q.messages for p in m.parts
                if isinstance(p, PV.Result) and p.image]
        self.assertTrue(imgs and imgs[0].png.startswith(b"\x89PNG"))
        self.assertGreater(r.e.spent, 0)                         # se cuenta lo gastado
        # sobrevive a cerrar PhootFlow: se recupera tal cual, esperando validación
        r2 = EN.resume(self.cfg, r.e.id, PV.FakeProvider([]))
        self.assertEqual(r2.e.state, ER.AWAITING)
        self.assertIn("Concierto en la Sala Luna", json.dumps(r2.host.d, ensure_ascii=False))
        self.assertIn(r.e.id, ER.Errand.pending(self.cfg))
        # «Me lo quedo»: un diseño nuevo de Graphics, sin pisar
        ddir = os.path.join(self.cfg, "diseños")
        p1 = r2.keep(ddir)
        self.assertTrue(os.path.exists(p1))
        self.assertEqual(r2.e.state, ER.KEPT)
        self.assertNotIn(r.e.id, ER.Errand.pending(self.cfg))
        pdf = r2.e.results[0].get("pdf", "")
        self.assertTrue(pdf.endswith(".pdf") and os.path.getsize(pdf) > 0)      # y su PDF, archivo nuevo
        # su historial se ve en la tira «Historial» de Graphics al abrirlo
        from history import store as HS
        st = HS.HistoryStore.for_cfg(self.cfg)
        fid = st.file_for(key=f"graphics:{r2.host.d['id']}", module="graphics")
        labels = [st.action(a)["label"] for a in st.chain(st.branch(st.file(fid)["active"])["head"])]
        self.assertGreaterEqual(len(labels), 3)
        self.assertIn("Hecho con la IA", [m["name"] for m in st.milestones(fid)])

    def test_saved_after_every_step(self):
        """Un corte de luz no pierde el encargo: tras cada paso el diseño ya está en el disco."""
        r, _prov, events = self.runner(concert_script())
        seen = []

        def spy(ev):
            if ev["kind"] == "step":
                with open(os.path.join(ER.Errand.folder(self.cfg, r.e.id), "diseño.json"), encoding="utf-8") as f:
                    seen.append(json.load(f))
        r.on_event = spy
        r.run_here()
        r.run_here("La 1")
        self.assertGreaterEqual(len(seen), 3)
        self.assertIn("Entradas 12 €", json.dumps(seen[-1], ensure_ascii=False))     # el último paso, ya escrito

    def test_hand_over_one_owner(self):
        """Si la persona abre el diseño, el encargo se para; al volver, parte de lo que ella dejó, sin pisarlo."""
        r, prov, _ev = self.runner(concert_script())
        r.run_here()
        r.run_here("La 1")
        ddir = os.path.join(self.cfg, "diseños")
        path = r.hand_over(ddir)
        self.assertTrue(r.e.handed)
        r.run_here("sigue")                                       # mientras la tiene ella, no hace nada
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        d["elements"][0]["text"] = d["pages"][0]["elements"][0]["text"] = "Retocado a mano"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertTrue(r.take_back())
        self.assertIn("Retocado a mano", json.dumps(r.host.d, ensure_ascii=False))
        self.assertFalse(r.e.handed)
        p2 = r.keep(ddir)                                          # su archivo, con lo suyo dentro
        self.assertEqual(p2, path)
        with open(path, "w", encoding="utf-8") as f:              # lo cambia otra vez después: no se pisa
            f.write(json.dumps(d) + " ")
        r.e.state = ER.AWAITING
        self.assertNotEqual(r.keep(ddir), path)

    def test_undo_all_and_change(self):
        r, prov, _ev = self.runner(concert_script())
        r.run_here()
        r.run_here("La 1")
        prov.script = [PV.Turn(stop=PV.TOOLS, calls=[call("graphics__page__background", color="#000000")]),
                       PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="Fondo negro.")])]
        r.change("Ponle el fondo negro")
        r.thread.join(30)
        self.assertEqual(r.e.state, ER.AWAITING)
        self.assertEqual(r.host.d["bg"], "#000000")
        trashed = []
        self.assertEqual(r.undo_all(trash=trashed.extend), [])
        self.assertIsNone(r.host.d)
        self.assertEqual(r.e.state, ER.UNDONE)
        gone = os.path.join(self.cfg, "ia", "encargos", "eliminados")
        self.assertEqual(len(os.listdir(gone)), 1)                # apartado, no borrado
        self.assertFalse(os.path.exists(os.path.join(ER.Errand.folder(self.cfg, r.e.id), "diseño.json")))

    def test_invented_and_forbidden_tools_are_refused(self):
        script = [PV.Turn(stop=PV.TOOLS, calls=[call("graphics__file__delete_old"), call("graphics__file__export"),
                                                 call("graphics__file__save")]),
                  PV.Turn(text="No puedo borrar diseños.", stop=PV.END)]
        r, prov, _ev = self.runner(script)
        r.run_here()
        res = [p for m in prov.requests[1].messages for p in m.parts if isinstance(p, PV.Result)]
        self.assertEqual(len(res), 3)
        self.assertTrue(all(x.is_error for x in res))
        self.assertIn("phootflow_guide", res[0].text)
        names = {s.name for s in r.tool_specs()}
        self.assertNotIn("graphics__file__export", names)        # ni exportar, ni guardar, ni borrar
        self.assertIn("graphics__el__add_text", names)
        self.assertEqual(r.e.state, ER.ASKING)                   # habló sin herramientas: espera a la persona

    def test_budget_stops_before_calling(self):
        BU.Budget(self.cfg).set_limits(0.001, 10.0)
        r, prov, _ev = self.runner(concert_script())
        r.run_here()
        self.assertEqual(r.e.state, ER.STOPPED)
        self.assertIn("tope", r.e.reason)
        self.assertEqual(prov.requests, [])                     # no salió nada

    def test_cancel(self):
        r, prov, _ev = self.runner(concert_script())
        r.cancel()
        r.run_here()
        self.assertEqual(r.e.state, ER.CANCELLED)
        self.assertEqual(prov.requests, [])

    def test_finish_with_check_errors_goes_back(self):
        script = [PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="hecho")]),
                  PV.Turn(text="Primero creo el diseño.", stop=PV.END)]
        r, prov, _ev = self.runner(script)
        r.run_here()
        last = [p for m in prov.requests[-1].messages for p in m.parts if isinstance(p, PV.Result)]
        self.assertTrue(last and last[0].is_error)               # «aún no hay diseño»: no se da por terminado
        self.assertNotEqual(r.e.state, ER.AWAITING)

    def test_finish_refused_again_and_again_stops(self):
        """Un modelo que insiste en terminar con errores se para con su motivo (antes se repetía hasta tumbar el
        programa por recursión: lo encontró el generador de ejemplos, D-362)."""
        prov = PV.FakeProvider(fn=lambda req: PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="hecho")]))
        e = ER.new_errand("Un post", [], "graphics", "fake", "fake-1")
        r = EN.make_runner(self.cfg, e, prov)
        r.run_here()
        self.assertEqual(r.e.state, ER.STOPPED)
        self.assertIn("sin errores", r.e.reason)
        self.assertLessEqual(len(prov.requests), ER.FINISH_TRIES + 2)

    def test_photos_never_leave(self):
        r, prov, _ev = self.runner([])
        r.host.load_design(__import__("graphics_engine").new_design(1080, 1080))
        import graphics_engine as G
        from PySide6.QtGui import QColor, QImage
        img = QImage(64, 64, QImage.Format_RGB32)
        img.fill(QColor("#FF0000"))
        path = os.path.join(self.cfg, "roja.png")
        img.save(path)
        r.host.d["elements"].append(G.image_el(r.host.d, path, aspect=1.0, w=1080, h=1080, x=0, y=0))
        out = QImage.fromData(r.host.layout_png(0, 128))
        c = out.pixelColor(64, 64)
        self.assertLess(abs(c.red() - c.blue()), 20)             # gris: ni rastro del rojo
        local = QImage.fromData(r.host.preview_png(0, 128)).pixelColor(64, 64)
        self.assertGreater(local.red(), 200)                     # la vista previa de la persona sí la ve


class HostTests(Base):
    def setUp(self):
        super().setUp()
        from actions import bind as AB
        saved = {k: dict(v) for k, v in vars(AB).items() if k.isupper() and k.startswith("_") and isinstance(v, dict)}

        def restore():                       # la ventana de Graphics de la prueba no se queda enlazada al registro
            for k, v in saved.items():
                getattr(AB, k).clear()
                getattr(AB, k).update(v)
        self.addCleanup(restore)

    def test_same_document_as_the_window(self):
        """Una sola implementación: la misma secuencia en la ventana y en el encargo da el mismo diseño (sin ids ni
        fechas)."""
        import graphics
        import graphics_ai as GA
        from ai_system import graphics_host as GH
        seq = [("graphics.el.add_text", {"text": "Sala Luna", "x": 40, "y": 60, "size": 64}),
               ("graphics.el.add_shape", {"shape": "rect", "x": 0, "y": 900, "w": 1080, "h": 180, "fill": "#202840"}),
               ("graphics.page.background", {"color": "#101418"}),
               ("graphics.el.add_text", {"text": "21:00 · 12 €", "x": 40, "y": 940, "size": 40})]
        v = graphics.GraphicsView(self.cfg)
        GA.new(v, size="Instagram cuadrado", name="Prueba")
        h = GH.Host(self.cfg, brand={})
        h.call("graphics.doc.new", {"size": "Instagram cuadrado", "name": "Prueba"})
        for tool, p in seq:
            a, b = dict(p), dict(p)
            GA.run(v, tool, **a)
            self.assertTrue(h.call(tool, b).ok)

        def norm(d):
            d = json.loads(json.dumps(d, default=str))
            def walk(x):
                if isinstance(x, dict):
                    return {k: walk(y) for k, y in x.items()
                            if k not in ("id", "created", "modified", "updated", "date", "select", "sel")}
                if isinstance(x, list):
                    return [walk(y) for y in x]
                return x
            return walk(d)
        G.sync_page(v.d)
        G.sync_page(h.d)
        self.assertEqual(norm(v.d), norm(h.d))
        v.deleteLater()

    def test_paints_in_a_thread_while_graphics_paints(self):
        """La vista previa del encargo se pinta en un hilo de trabajo, sobre una copia del documento, mientras la
        ventana de Graphics pinta a la vez (texto, fotos y fuentes)."""
        import threading
        import graphics
        import graphics_ai as GA
        from PySide6.QtGui import QColor, QImage
        from ai_system import graphics_host as GH
        path = os.path.join(self.cfg, "foto.png")
        img = QImage(600, 400, QImage.Format_RGB32)
        img.fill(QColor("#C04020"))
        img.save(path)
        v = graphics.GraphicsView(self.cfg)
        GA.new(v, size="Instagram cuadrado", name="Ventana")
        GA.run(v, "graphics.el.add_text", text="La ventana pinta", role="title")
        v.d["elements"].append(G.image_el(v.d, path, aspect=1.5, w=600, h=400, x=0, y=0))
        v.rebuild()
        h = GH.Host(self.cfg, brand={})
        h.call("graphics.doc.new", {"size": "Póster A3", "name": "Encargo"})
        h.call("graphics.el.add_text", {"text": "El encargo pinta", "role": "title"})
        h.d["elements"].append(G.image_el(h.d, path, aspect=1.5, w=600, h=400, x=0, y=0))
        errors, out = [], []

        def work():
            try:
                for i in range(12):
                    d = h.snapshot()                                  # una copia, nunca el que cambia
                    out.append(h.preview_png(0, 384, d=d))
                    out.append(h.layout_png(0, 256))
            except Exception as e:  # noqa: BLE001
                errors.append(repr(e))
        t = threading.Thread(target=work)
        t.start()
        for i in range(12):
            v.canvas.viewport().grab()
            GA.run(v, "graphics.el.add_text", text=f"Más {i}", role="body")
            APP.processEvents()
        t.join(60)
        self.assertFalse(t.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(all(b.startswith(b"\x89PNG") for b in out))
        v.deleteLater()

    def test_preview_skips_to_latest(self):
        import threading
        import graphics_engine as G
        from ai_system import preview as PR
        got, gate = [], threading.Event()

        def on_image(png, page, n):
            gate.wait(5)
            got.append(n)
        p = PR.Painter(self.cfg, on_image, side=128)
        d = G.new_design(1080, 1080)
        p.request(d)
        for _ in range(20):                                     # pasos más rápidos que el pintado
            p.request(d)
        gate.set()
        self.assertTrue(p.idle())
        p.stop()
        self.assertLessEqual(len(got), 3)
        self.assertEqual(got[-1], 21)                           # siempre acaba en la última


class EntryTests(Base):
    def test_gates(self):
        class S(dict):
            def value(self, k, d=None):
                return self.get(k, d)
        s = S()
        text = "Hazme un post para Instagram del concierto"
        prov = PV.FakeProvider([])
        r = EN.begin(self.cfg, "Edítame el vídeo de la boda", (), s, provider=prov)
        self.assertFalse(r.ok)
        self.assertEqual(r.reason, "")                           # no es Graphics: todo como hoy, sin IA
        os.environ.pop(EN.TRIAL_ENV, None)
        self.assertIn("no está disponible", EN.begin(self.cfg, text, (), s, provider=prov).reason)
        os.environ[EN.TRIAL_ENV] = "1"
        try:
            s[EN.TRIAL_KEY] = True
            self.assertIn("Manual", EN.begin(self.cfg, text, (), s, mode="manual", provider=prov).reason)
            self.assertIn("batería", EN.begin(self.cfg, text, (), s, provider=prov).reason)
            r = EN.begin(self.cfg, text, ["C:/x/Lucía y Pablo.jpg"], s, provider=prov, battery_ok=lambda m: True)
            self.assertTrue(r.ok, r.reason)
            self.assertEqual(r.errand.state, ER.CONFIRM_SEND)    # escribir no envía nada
            self.assertEqual(prov.requests, [])
            self.assertEqual(r.errand.text, text)                # tal cual, sin reescribir
            self.assertNotIn("Lucía", json.dumps(r.errand.files, ensure_ascii=False))
            self.assertIn("gris", " ".join(r.notice["goes"]))
            self.assertEqual(r.notice["to"], prov.destination())
        finally:
            os.environ.pop(EN.TRIAL_ENV, None)


class BatteryTests(Base):
    def test_judge_and_signature(self):
        data = BT.load("graphics")
        self.assertGreaterEqual(len([c for c in data["cases"] if "route_not" not in c["expect"]]), 3)
        sig = BT.signature("graphics")
        self.assertEqual(sig, BT.signature("graphics"))
        self.assertFalse(BT.passed(self.cfg, "graphics"))
        case = data["cases"][0]
        r = BT.run_case(self.cfg, case, PV.FakeProvider(concert_script()))
        self.assertTrue(r["ok"], r["why"])
        bad = BT.run_case(self.cfg, case, PV.FakeProvider([PV.Turn(stop=PV.TOOLS, calls=[call("graphics__magic")]),
                                                           PV.Turn(text="Listo", stop=PV.END)]))
        self.assertFalse(bad["ok"])
        self.assertTrue(any("inventó" in w for w in bad["why"]))
        self.assertTrue(BT.run_case(self.cfg, data["cases"][-1], PV.FakeProvider([]))["ok"])   # el vídeo no es Graphics
        BT.record(self.cfg, "graphics", {"passed": True, "cases": [r]})
        self.assertTrue(BT.passed(self.cfg, "graphics"))

    def test_vague_errand_measures_size_and_questions(self):
        """D-252: «algo para anunciar la fiesta» llega a diseño, se pregunta lo que cambia el resultado (de una vez)
        y se mide si acierta la medida para su uso."""
        case = next(c for c in BT.load("graphics")["cases"] if c["id"] == "vago-fiesta")
        good = [PV.Turn(stop=PV.TOOLS, calls=[call("brief", facts=[
                    {"key": "what", "label": "Qué", "value": "Anuncio de la fiesta", "source": "said"},
                    {"key": "where", "label": "Dónde", "value": "", "source": "missing"}],
                    questions=[{"id": "where", "text": "¿Lo vas a imprimir o es para el móvil?", "options": [
                        {"value": "print", "label": "Imprimir"}, {"value": "phone", "label": "Para el móvil"}]}])]),
                PV.Turn(stop=PV.TOOLS, calls=[call("graphics_formats", use="Instagram en el móvil")]),
                PV.Turn(stop=PV.TOOLS, calls=[
                    call("graphics__doc__new", size="Instagram vertical 4:5", name="Fiesta en el Aurora"),
                    call("graphics__el__add_text", text="Fiesta en el bar Aurora", role="title"),
                    call("graphics__el__add_text", text="Este sábado", role="body")]),
                PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="Publicación 4:5 para Instagram.")])]
        r = BT.run_case(self.cfg, case, PV.FakeProvider(good))
        self.assertTrue(r["ok"], r["why"])
        self.assertEqual((r["route"], r["asked"]), ("graphics", 1))
        lazy = [PV.Turn(stop=PV.TOOLS, calls=[
                    call("graphics__doc__new", size="A4 vertical", name="Fiesta"),
                    call("graphics__el__add_text", text="Fiesta en el bar Aurora", role="title")]),
                PV.Turn(stop=PV.TOOLS, calls=[call("finish", summary="Hecho.")])]
        r = BT.run_case(self.cfg, case, PV.FakeProvider(lazy))
        self.assertFalse(r["ok"])
        self.assertTrue(any("medida" in w for w in r["why"]) and any("no preguntó" in w for w in r["why"]))


if __name__ == "__main__":
    unittest.main()
