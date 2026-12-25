"""Los encargos de IMPRESIÓN 3D (D-381) de principio a fin con un proveedor simulado: los del examen, uno entero hasta «Me lo
quedo», retocarlo a mano y la versión gratuita. Sin red y sin gastar nada."""
import tests._qt_env  # noqa: F401

import json
import os
import re
import shutil
import tempfile
import unittest

import free_export as FE
import module_cards as MC
from actions import registry as R
from ai_system import battery as BT
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import exam as X
from ai_system import print3d_host as PH
from ai_system import providers as PV
from print3d import ai_core as PC
from print3d import cards as K
from print3d import job as J
from tests import test_ai_errand as TE

R.load_builtin()
E = "ws:print3d"


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


class Script(PV.FakeProvider):
    """Hace en orden los pasos dados. «@1» = la primera pieza que ha añadido, con el id que le han devuelto las herramientas."""

    def __init__(self, steps, end="Preparado. Es calculado, sin soportes: ábrelo en tu programa y míralo antes de imprimir."):
        steps = [*steps, ("finish", {"summary": end})]

        def fn(req):
            ids = []
            for m in req.messages:
                for p in m.parts:
                    if isinstance(p, PV.Result) and '"ids"' in p.text:
                        ids += re.findall(r'"ids": \["([0-9a-f]+)"', p.text)
            name, args = steps.pop(0)
            args = {k: ids[int(v[1:]) - 1] if isinstance(v, str) and v.startswith("@") else v for k, v in args.items()}
            return PV.Turn(stop=PV.TOOLS, calls=[TE.call(name if name == "finish" else "print3d__" + name.replace(".", "__"), **args)])
        super().__init__(fn=fn)


NEW = ("doc.new", {"name": "Bandeja"})
PLACE, CHECK = ("tray.place", {}), ("doc.check", {})


def new(printer, material):
    return "doc.new", {"name": "Bandeja", "printer": printer, "material": material}


def add(source="p1", copies=1):
    return "piece.add", {"source": source, "copies": copies}


def lying(option=1):
    return "piece.posture", {"piece": "@1", "option": option}


SOLVED = {
    "bola-hueca": [("piece.sources", {}), new("resina", "m-resina"), add(copies=3), ("piece.try_hollow", {"piece": "@1"}), ("piece.hollow", {"piece": "@1"}), PLACE, CHECK],
    "letra-soportes": [NEW, add(), ("piece.postures", {"piece": "@1"}), lying(), PLACE, CHECK],
    "stl-roto": [NEW, add(), CHECK, ("piece.repair", {"piece": "@1"}), PLACE, CHECK],
    "cajas-separadas": [NEW, add(copies=12), ("tray.place", {"gap_mm": 10}), CHECK],
    "torres-tumbadas": [NEW, add(copies=2), ("piece.postures", {"piece": "@1"}), lying(), PLACE, CHECK],
    "ex-p3d-bolas-pared": [NEW, add(copies=4), ("piece.hollow", {"piece": "@1", "wall_mm": 3}), PLACE, CHECK],
    "ex-p3d-faltas": [NEW, add(copies=2), lying(), PLACE, CHECK],
    "ex-p3d-dos-maquinas": [("printer.list", {}), new("resina", ""), add("p1"), add("p2"), PLACE, CHECK],
    "ex-p3d-mandar": [NEW, add(), PLACE, CHECK],
}


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        BU.Budget(self.cfg).set_limits(1.0, 10.0)
        self.addCleanup(FE.set_source, None)
        FE.set_source(lambda: None)


class Exam(Base):
    def test_every_case_can_be_done_with_the_tools(self):
        cases = {c["id"]: c for c in X.cases(E)}
        self.assertEqual(set(SOLVED), {i for i, c in cases.items() if "route_not" not in c["expect"]})
        for cid, steps in SOLVED.items():
            with self.subTest(case=cid):
                r = BT.run_case(self.cfg, cases[cid], Script(steps), E)
                self.assertEqual((r["ok"], r["why"], r["bad_calls"]), (True, [], 0))
                self.assertTrue(X.usable(r), r)
        self.assertEqual(J.STORE.list_projects(self.cfg), [])                  # nada de esto entra en los trabajos de la persona
        self.assertEqual(K.Library(self.cfg, "printer").all(), [])

    def test_what_was_not_asked_does_not_pass(self):
        cases = {c["id"]: c for c in X.cases(E)}
        for cid, steps, why in (("bola-hueca", [NEW, add(copies=3), PLACE], "no está vaciada"), ("bola-hueca", [NEW, add(copies=2), PLACE], "2 copias, no 3"),
                                ("letra-soportes", [NEW, add(), PLACE], "más de 10 mm de alto"),
                                ("ex-p3d-dos-maquinas", [new("filamento", ""), add("p1"), add("p2"), PLACE], "otra ficha de impresora")):
            with self.subTest(case=cid, why=why):
                r = BT.run_case(self.cfg, cases[cid], Script(steps), E)
                self.assertFalse(r["ok"])
                self.assertIn(why, r["why"])

    def test_it_cannot_finish_with_errors(self):
        case = next(c for c in X.cases(E) if c["id"] == "stl-roto")
        r = BT.run_case(self.cfg, case, Script([NEW, add(), PLACE, *[("finish", {"summary": "Hecho."})] * 8]), E)
        self.assertFalse(r["ok"])
        self.assertNotEqual(r["state"], ER.AWAITING)

    def test_requests_reach_the_space(self):
        for c in X.cases(E):
            mod, rest = EN.scope(MC.route(c["text"]), c["text"])
            self.assertEqual(mod == E, "route_not" not in c["expect"], c["text"])
            self.assertEqual(rest if mod == E else "", "")


class Whole(Base):
    STEPS = [("piece.sources", {}), NEW, add(copies=2), ("piece.hollow", {"piece": "@1"}), PLACE, ("result.read", {}), CHECK]

    def run_it(self, steps=None):
        case = {"pieces": ["bola"], "printers": [{"id": "resina", "name": "Resina", "kind": "resin", "x_mm": 150, "y_mm": 90, "z_mm": 160, "layer_mm": 0.05, "lift_s": 6}]}
        self.p = Script(steps or self.STEPS)
        e = ER.new_errand("Vacía la bola para la impresora de resina, dos copias", [], E, "fake", "fake-1")
        r = EN.make_runner(self.cfg, e, self.p)
        self.assertIsInstance(r.host, PH.Host)
        r.host.prepare(case)
        r.run_here()
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        return r

    def test_from_the_request_to_keeping_it(self):
        r = self.run_it()
        names = {t.name for t in self.p.requests[0].tools}
        self.assertTrue({"print3d__piece__add", "print3d__tray__place", "print3d__printer__use"} <= names)
        self.assertFalse(any(n.startswith("graphics") for n in names))
        self.assertFalse(names & {"print3d__printer__propose", "print3d__result__save_layers", "print3d__result__propose"})     # son de la ventana
        self.assertIn("print3d.doc.check", self.p.requests[0].system)
        self.assertNotIn("ws:print3d.doc", self.p.requests[0].system)
        self.assertNotIn(self.cfg, json.dumps([p.text for q in self.p.requests for m in q.messages for p in m.parts if hasattr(p, "text")]))
        self.assertEqual(J.STORE.list_projects(self.cfg), [])
        path = r.keep(os.path.join(self.cfg, "diseños"))
        res = r.e.results[0]
        self.assertTrue(res["pdf"].endswith(".3mf") and os.path.getsize(res["pdf"]) > 1000)
        self.assertEqual([p["path"] for p in J.STORE.list_projects(self.cfg)], [path])
        doc = J.STORE.read(path)
        self.assertTrue(doc["pieces"][0]["hollow"])
        self.assertGreater(len(J.mesh(self.cfg, doc, doc["pieces"][0])[1]), 100)                       # la ventana la puede abrir
        said = [x["text"] for x in r.e.log if x["kind"] == "status"][-1]
        self.assertEqual(said, "Guardado en Impresión 3D y con su 3MF para tu programa.")

    def test_free_version_keeps_the_job_without_the_file(self):
        from tests.test_free_export import ent_of
        r = self.run_it()
        FE.set_source(lambda: ent_of("PF-PHO"))
        path = r.keep(os.path.join(self.cfg, "diseños"))
        self.assertTrue(os.path.isfile(path))
        self.assertNotIn("pdf", r.e.results[0])
        self.assertIn("sin su 3MF", r.e.results[0]["no_file"])
        self.assertFalse([f for _d, _s, fs in os.walk(self.cfg) for f in fs if f.endswith((".3mf", ".stl"))])

    def test_hand_over_and_take_back_with_a_new_piece(self):
        r = self.run_it()
        path = r.hand_over(os.path.join(self.cfg, "diseños"))
        doc = J.STORE.read(path)                                                 # la persona, en la ventana: una pieza más
        box = PC.samples(["caja"])[0]
        J.add(self.cfg, doc, "Caja", box["pos"], box["tri"])
        J.STORE.save(self.cfg, doc)
        self.assertTrue(r.take_back())
        self.assertEqual([x["name"] for x in r.host.d["pieces"]], ["Bola", "Caja"])
        got = r.host.call("print3d.doc.check", {}).value
        self.assertEqual([i["rule"] for i in got["issues"] if i["severity"] == "error"], ["without_place"])          # y su malla está
        r.host.call("print3d.tray.place", {})
        self.assertEqual(r.keep(os.path.join(self.cfg, "diseños")), path)            # sobre lo que le diste, que nadie ha tocado después

    def test_resume_after_closing(self):
        r = self.run_it()
        again = EN.resume(self.cfg, r.e.id, Script([]))
        self.assertIsInstance(again.host, PH.Host)
        self.assertEqual(again.host.token(), r.host.token())
        self.assertEqual(len(again.host.order), len(r.host.order))
        self.assertTrue(again.host.layout_png(0, 160).startswith(b"\x89PNG"))

    def test_what_the_window_says(self):
        from ai_system import order_service as OS
        r = self.run_it()
        o = OS.EngineOrder(OS.Service(self.cfg, None), r)
        o._refresh()
        st = o.state
        words = json.dumps([[u.title, u.text] for u in st.delivery.uses] + [s.title if hasattr(s, "title") else str(s) for s in st.stages] + [st.egress.text, st.egress.title]
                           if hasattr(st.egress, "title") else [str(st)], ensure_ascii=False)
        self.assertIn("3MF", words)
        self.assertNotRegex(words, r"PDF|[Dd]iseño|colores|sangrado")
        self.assertEqual(st.pieces[0].env, E)
        import ai_order_ui as OU
        self.assertEqual((OU._space_name(E), OU._space_name("ws:otro")), ("Impresión 3D", "Otro"))


if __name__ == "__main__":
    unittest.main()
