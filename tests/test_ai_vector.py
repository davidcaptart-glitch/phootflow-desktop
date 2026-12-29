"""La IA en VECTOR (E1 de D-380/D-381), sin ventana y sin red: las herramientas (`vector_ai_core`), el dibujo del
encargo (`ai_system/vector_host.py`), un encargo entero con proveedor falso, los pasos del modelo pequeño, la batería y
el examen. Y que lo de VECTOR que ya existía (TATTOO, ILUSTRACIÓN) no cambia."""
import tests._qt_env  # noqa: E402,F401

import json
import os
import shutil
import tempfile
import unittest

from PySide6.QtWidgets import QApplication

import vector_ai_core as VC
import vector_model as VM
from actions import registry as R
from ai_system import battery as BT
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import exam as X
from ai_system import providers as PV
from ai_system import small as SM
from ai_system import vector_host as VXH
from tests import test_ai_errand as TE

APP = QApplication.instance() or QApplication([])
R.load_builtin()


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


def host(cfg):
    h = VXH.Host(cfg, journal=os.path.join(cfg, "encargo", "pasos.jsonl"))
    return h


def ok(hst, tool, **p):
    r = hst.call(tool, p)
    assert r.ok, (tool, r.code, getattr(r, "problems", ""))
    return r.value


class Tools(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.h = host(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_registered_like_the_other_modules(self):
        ai = {a.id for a in R.actions("vector") if a.ai}
        self.assertEqual(ai, set(VC.TOOLS) | {"vector.doc.new"})
        for a in R.actions("vector"):
            if a.ai and a.effect == "document":
                self.assertEqual(a.undo, "history", a.id)
            if a.ai:
                self.assertNotIn(a.effect, ("disk", "external"), a.id)     # ni guardar, ni exportar, ni enviar
        self.assertFalse(any(("delete" in a.id or "export" in a.id) for a in R.actions("vector") if a.ai))
        self.assertEqual(len([a for a in R.actions("vector") if not a.ai]), 176)    # lo de la ventana: al añadir una, mira su efecto y su deshacer
        for a in R.actions("vector"):
            if a.id.startswith(("vector.warp.", "vector.weave.", "vector.pattern.", "vector.view.grid_")):
                self.assertEqual((a.effect, a.undo, a.ai), ("document", "history", False), a.id)
        for k in ("file.place_graphics", "file.place_flow", "file.save_dxf", "tech.to_forms"):      # escriben en otro sitio: solo la persona
            a = R.get("vector." + k)
            self.assertEqual((a.effect, a.ai), ("disk", False), a.id)

    def test_units_in_mm(self):
        d = ok(self.h, "vector.doc.new", width=250, height=300, unit="mm", background="none")["document"]
        self.assertEqual((d["width"], d["height"], d["unit"], d["background"]), (250.0, 300.0, "mm", "none"))
        self.assertAlmostEqual(self.h.d["artboards"][0]["w"], 250 * 96 / 25.4, 6)    # dentro, px como siempre
        v = ok(self.h, "vector.add.rect", x=10, y=20, w=50, h=30, fill="#ff0000")
        self.assertEqual(v["element"]["box"], [10.0, 20.0, 50.0, 30.0])
        self.assertEqual(v["element"]["fill"], "#FF0000")
        self.assertEqual(self.h.size_label(), "250 × 300 mm")

    def test_every_piece_is_editable_vector(self):
        ok(self.h, "vector.doc.new", width=1000, height=1000)
        for k in VC.PIECES:
            v = ok(self.h, "vector.add.piece", piece=k, cx=500, cy=500, size=200, fill="none", stroke="#111111")
            n = VM.find(self.h.d, v["id"])[0]
            kinds = {x.get("type") for x, _p, _d in VM.walk(n)} - {"group"}
            self.assertEqual(kinds, {"path"}, k)
            box = v["element"]["box"]
            self.assertTrue(150 <= max(box[2], box[3]) <= 230, (k, box))           # del alto pedido
            self.assertTrue(abs(box[0] + box[2] / 2 - 500) < 60, k)                 # centrado en cx

    def test_failed_tool_leaves_the_drawing_as_it_was(self):
        ok(self.h, "vector.doc.new")
        before = json.dumps(self.h.d, sort_keys=True)
        with self.assertRaises(VC.ToolError):
            self.h.call("vector.el.move", {"ids": "no-existe", "dx": 5})
        with self.assertRaises(VC.ToolError):
            self.h.call("vector.add.rect", {"x": 0, "y": 0, "w": 5, "h": 5, "fill": "rojo"})
        self.assertEqual(json.dumps(self.h.d, sort_keys=True), before)
        bad = self.h.call("vector.add.rect", {"x": 0})
        self.assertFalse(bad.ok)
        self.assertEqual(bad.code, "invalid_params")

    def test_symmetry_repeat_combine_text_on_circle(self):
        ok(self.h, "vector.doc.new", width=400, height=400)
        a = ok(self.h, "vector.add.ellipse", cx=100, cy=100, rx=30)["id"]
        b = ok(self.h, "vector.add.rect", x=100, y=80, w=60, h=40)["id"]
        u = ok(self.h, "vector.el.combine", ids=f"{a},{b}", op="unite")["id"]
        self.assertIsNone(VM.find(self.h.d, a)[0])                                 # en uno solo, como la ventana
        g = ok(self.h, "vector.el.group", ids=u)["id"]
        self.assertEqual(ok(self.h, "vector.el.symmetry", id=g, mode="v")["element"]["symmetry"], "v")
        rep = ok(self.h, "vector.el.radial_repeat", ids=u, count=8)
        self.assertEqual(len(rep["ids"]), 7)
        t = ok(self.h, "vector.add.text_circle", text="CAFÉ NORTE", cx=200, cy=200, r=120)
        n = VM.find(self.h.d, t["id"])[0]
        self.assertTrue(n.get("on_path"))
        self.assertFalse(any(x.get("name") == "Guía" for x, _p, _d in VM.walk(self.h.d["root"])))   # sin la guía

    def test_check_finds_what_matters(self):
        ok(self.h, "vector.doc.new", width=100, height=100, unit="mm")
        iss = ok(self.h, "vector.doc.check")["issues"]
        self.assertEqual(iss[0]["rule"], "empty")
        ok(self.h, "vector.add.ellipse", cx=500, cy=500, rx=5)                       # fuera de la mesa
        ok(self.h, "vector.add.line", x1=10, y1=10, x2=90, y2=10, stroke_w=0.1)     # demasiado fina
        rules = {i["rule"]: i for i in ok(self.h, "vector.doc.check")["issues"]}
        self.assertEqual(rules["outside"]["severity"], "error")
        self.assertEqual(rules["thin_line"]["fix"]["tool"], "vector.el.set_style")

    def test_undo_and_resume_from_the_journal(self):
        ok(self.h, "vector.doc.new")
        tok = self.h.token()
        ok(self.h, "vector.add.piece", piece="heart", cx=500, cy=500, size=300)
        self.assertTrue(self.h.restore(tok))
        self.assertEqual(VM.layers(self.h.d)[0]["children"], [])
        ok(self.h, "vector.add.piece", piece="star", cx=500, cy=500, size=300)
        d = self.h.snapshot()
        h2 = VXH.Host(self.cfg, d, journal=self.h.journal)
        self.assertEqual(len(h2.order), len(self.h.order))                          # retoma, no repite pasos

    def test_keep_writes_a_new_pfvector_never_over_another(self):
        ok(self.h, "vector.doc.new", name="Logo")
        ok(self.h, "vector.add.text", text="Logo", x=100, y=200)
        p1 = self.h.save_to()
        p2 = self.h.save_to()
        self.assertNotEqual(p1, p2)
        self.assertTrue(p1.startswith(VM.docs_dir(self.cfg)) and p1.endswith(".pfvector"))
        self.assertEqual(VM.load(p1)["root"]["children"][0]["children"][0]["text"], "Logo")  # VECTOR lo abre
        self.assertTrue(self.h.layout_png(-1, 128).startswith(b"\x89PNG"))
        pdf = os.path.join(self.cfg, "x.pdf")
        self.h.export_pdf(pdf)
        self.assertGreater(os.path.getsize(pdf), 500)


def script():
    c = TE.call
    return [
        PV.Turn(stop=PV.TOOLS, calls=[c("vector__pieces__list")]),                   # se puede mirar antes de crear
        PV.Turn(stop=PV.TOOLS, calls=[c("vector__doc__new", width=80, height=80, unit="mm", background="none",
                                        name="Rosa")]),
        PV.Turn(stop=PV.TOOLS, calls=[c("vector__add__piece", piece="rose", cx=40, cy=40, size=60, fill="none",
                                        stroke="#111111", stroke_w=0.5)]),
        PV.Turn(stop=PV.TOOLS, calls=[c("vector__doc__check")]),
        PV.Turn(stop=PV.TOOLS, calls=[c("finish", summary="Rosa de línea de 6 cm, lista para el stencil.")]),
    ]


class Errand(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_a_whole_errand_with_a_fake_provider(self):
        p = PV.FakeProvider(script())
        e = ER.new_errand("Un tatuaje de una rosa de línea", [], "vector", "fake", "fake-1")
        r = EN.make_runner(self.cfg, e, p)
        self.assertIsInstance(r.host, VXH.Host)
        r.run_here()
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        names = {s.name for s in p.requests[0].tools}
        self.assertIn("vector__add__piece", names)
        self.assertFalse(any(n.startswith(("graphics__", "flow__")) for n in names))
        self.assertNotIn("graphics_formats", names)
        self.assertIn("vector.doc.check", p.requests[0].system)
        fin = next(s for s in p.requests[0].tools if s.name == "finish")
        self.assertIn("vector.doc.check", fin.description)
        path = r.keep(os.path.join(self.cfg, "diseños"))
        self.assertTrue(path.endswith(".pfvector") and os.path.isfile(path))
        self.assertTrue(r.e.results[0].get("pdf", "").endswith(".pdf"))
        r2 = EN.resume(self.cfg, r.e.id, PV.FakeProvider([]))
        self.assertIsInstance(r2.host, VXH.Host)

    def test_in_the_free_version_it_keeps_the_drawing_without_the_pdf(self):
        """Versión gratuita de VECTOR (D-289): «Me lo quedo» guarda el dibujo, no escribe el PDF y dice por qué."""
        import free_export as FE
        from tests.test_free_export import ent_of
        self.addCleanup(FE.set_source, None)
        FE.set_source(lambda: ent_of("PF-PHO"))
        r = EN.make_runner(self.cfg, ER.new_errand("Un tatuaje de una rosa de línea", [], "vector", "fake",
                                                   "fake-1"), PV.FakeProvider(script()))
        r.run_here()
        path = r.keep(os.path.join(self.cfg, "diseños"))
        self.assertTrue(os.path.isfile(path))
        self.assertNotIn("pdf", r.e.results[0])
        self.assertFalse(any(f.endswith(".pdf") for _, _, fs in os.walk(self.cfg) for f in fs))
        said = [x["text"] for x in r.e.log if x["kind"] == "status"]
        self.assertIn("Sin PDF", said[-1])
        with self.assertRaises(PermissionError):                       # y el anfitrión tampoco lo escribe
            r.host.export_pdf(os.path.join(self.cfg, "a.pdf"))

    def test_the_battery_judges_drawings(self):
        cases = {c["id"]: c for c in BT.load("vector")["cases"]}
        p = PV.FakeProvider(script())
        e = ER.new_errand("x", [], "vector", "fake", "fake-1")
        r = EN.make_runner(self.cfg, e, p)
        r.run_here()
        view = r.host.judge_view()
        tr = {"state": r.e.state, "steps": r.e.steps}
        self.assertEqual(BT.judge(cases["tatuaje-rosa"], view, tr), (True, []))
        ok_, why = BT.judge(cases["icono-gato"], view, tr)                           # pedía un icono de 512 px
        self.assertFalse(ok_)
        self.assertIn("unidad mm, no px", why)
        filled = dict(cases["tatuaje-rosa"], expect=dict(cases["tatuaje-rosa"]["expect"], box=[100, 100]))
        self.assertIn("medida 80 × 80, no 100 × 100", BT.judge(filled, view, tr)[1])
        self.assertFalse(BT.passed(self.cfg, "vector"))                               # sin pasarla, no se ofrece

    def test_requests_reach_vector(self):
        import module_cards as MC
        for case in BT.load("vector")["cases"] + X.cases("vector"):
            if "route_not" in case.get("expect", {}):
                continue
            mod, _rest = EN.scope(MC.route(case["text"]), case["text"])
            self.assertEqual(mod, "vector", case["text"])
        t = "Diseña un tatuaje de una rosa con líneas finas para el antebrazo, de unos 8 cm."
        self.assertIn("TATTOO STUDIO", EN.scope(MC.route(t), t)[1])                  # dice lo que falta
        t = "Haz un dibujo para estampar en una camiseta: un sol con montañas."
        self.assertEqual(EN.scope(MC.route(t), t), ("vector", "ponerlo en una prenda"))


class Small(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_small_model_goes_step_by_step_with_vector_tools(self):
        sent = []
        c = TE.call
        turns = [PV.Turn(stop=PV.TOOLS, calls=[c("vector__doc__new", width=100, height=100, unit="mm")]),
                 PV.Turn(stop=PV.TOOLS, calls=[c("vector__add__piece", piece="moon", cx=50, cy=50, size=60,
                                                 fill="none", stroke="#000000", stroke_w=0.5)]),
                 PV.Turn(stop=PV.TOOLS, calls=[c("finish", summary="Hecho.")])]

        def fn(req):
            sent.append((req.system, [s.name for s in req.tools]))
            return turns.pop(0)
        p = PV.FakeProvider(fn=fn)
        p.small = True
        e = ER.new_errand("Un tatuaje pequeño de una luna", [], "vector", "fake", "fake-1")
        e.stage = SM.START
        r = EN.make_runner(self.cfg, e, p)
        self.assertEqual(r.system, SM.VECTOR_PROMPT)
        r.run_here()
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        self.assertEqual(set(sent[0][1]), {"vector__doc__new", "vector__pieces__list", "ask_person"})
        self.assertIn("vector__add__piece", sent[1][1])                              # tras crear, rellenar
        self.assertIn("Paso 4", sent[1][0])
        res = [x.text for m in r.e.messages for x in m.parts if isinstance(x, PV.Result)]
        self.assertIn('"check"', res[1])                                               # cada cambio, con la comprobación

    def test_graphics_steps_did_not_change(self):
        self.assertIs(SM.stage_tools(SM.FILL), SM.STAGES[SM.FILL])
        self.assertEqual(SM.prompt("graphics"), SM.PROMPT)
        self.assertEqual(SM.next_on("graphics"), SM.NEXT_ON)


class Exam(unittest.TestCase):
    def test_vector_in_the_exam_without_changing_the_old_fingerprint(self):
        self.assertTrue(X.frozen())
        with open(X.LOCK, encoding="utf-8") as f:
            self.assertEqual(X.fingerprint(), json.load(f)["sha256"])
        self.assertEqual(len(X.cases("vector")), 18)
        self.assertEqual((len(X.cases("graphics")), len(X.cases("flow"))), (46, 8))
        self.assertNotEqual(X.module_fingerprint("vector"), X.module_fingerprint("graphics"))


if __name__ == "__main__":
    unittest.main()
