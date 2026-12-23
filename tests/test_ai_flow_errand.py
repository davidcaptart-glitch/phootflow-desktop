"""Un encargo de la IA en FLOW, sin ventana: crea el documento, escribe, combina datos y saca otras medidas; lo nuevo
se aparta y solo se guarda al quedárselo; deshacer lo aparta todo. Con proveedor falso: nada sale a la red."""
import tests._qt_env  # noqa: E402,F401

import os
import shutil
import tempfile
import unittest

from PySide6.QtWidgets import QApplication

import flow_store as FS
from ai_system import budget as BU
from ai_system import entry as EN
from ai_system import errand as ER
from ai_system import flow_host as FH
from ai_system import providers as PV
from tests import test_ai_errand as TE

APP = QApplication.instance() or QApplication([])


def setUpModule():
    TE.setUpModule()


def tearDownModule():
    TE.tearDownModule()


def script():
    c = TE.call
    return [
        PV.Turn(stop=PV.TOOLS, calls=[c("flow__signage__products")]),                 # antes de crear: se puede
        PV.Turn(stop=PV.TOOLS, calls=[c("flow__doc__new", product="Póster A3", name="Cartel Fiesta")]),
        PV.Turn(stop=PV.TOOLS, calls=[c("flow__text__add", text="Fiesta de {{Barrio}}", style="titulo"),
                                      c("flow__text__add", text="Sábado 14 · 22:00", y=200)]),   # debajo del título
        PV.Turn(stop=PV.TOOLS, calls=[c("flow__data__merge", data="Barrio\nCentro\nPuerto", name="Carteles por barrio")]),
        PV.Turn(stop=PV.TOOLS, calls=[c("flow__signage__campaign", sizes="Póster A2 | Roll-up 85×200")]),
        PV.Turn(stop=PV.TOOLS, calls=[c("flow__doc__check")]),
        PV.Turn(stop=PV.TOOLS, calls=[c("finish", summary="Cartel A3, una copia por barrio y dos medidas más.")]),
    ]


class FlowErrand(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def run_errand(self):
        p = PV.FakeProvider(script())
        e = ER.new_errand("Un cartel de la fiesta para cada barrio", [], "flow", "fake", "fake-1")
        r = EN.make_runner(self.cfg, e, p)
        self.assertIsInstance(r.host, FH.Host)
        r.run_here()
        return p, r

    def test_tools_offered_are_flows(self):
        p, r = self.run_errand()
        names = {s.name for s in p.requests[0].tools}
        self.assertIn("flow__doc__new", names)
        self.assertIn("flow__data__merge", names)
        self.assertFalse(any(n.startswith("graphics__") for n in names))
        self.assertIn("flow.doc.check", p.requests[0].system)

    def test_new_documents_wait_until_kept(self):
        p, r = self.run_errand()
        self.assertEqual(r.e.state, ER.AWAITING, r.e.reason)
        self.assertEqual(len(r.host.d["pages"]), 1)                   # combinar no cambia el del encargo
        made = r.host.extra_outputs()
        self.assertEqual(len(made), 3)                                # el combinado + dos medidas
        self.assertEqual(len(made[0]["pages"]), 2)                    # una página por barrio
        self.assertEqual(FS.list_documents(self.cfg), [])              # aún nada en la biblioteca de Flow
        outs = [x.text for m in r.e.messages for x in m.parts if isinstance(x, PV.Result)]
        merged = [t for t in outs if "new_document" in t]
        self.assertEqual(len(merged), 1)                               # al modelo, solo el resumen
        self.assertNotIn('"elements"', merged[0])
        self.assertFalse(any('"made"' in t for t in outs))
        self.assertIn("A3", r.host.size_label())
        self.assertIn("297 × 420 mm", r.host.size_label())            # en mm, no los px de dentro
        self.assertTrue(r.host.preview_png(-1, 128).startswith(b"\x89PNG"))
        path = r.keep(os.path.join(self.cfg, "diseños"))
        self.assertTrue(path.startswith(FS.docs_dir(self.cfg)))
        res = r.e.results[0]
        self.assertEqual(len(res["more"]), 3)
        self.assertTrue(all(os.path.isfile(x) for x in res["more"]))
        self.assertEqual(len(FS.list_documents(self.cfg)), 4)
        self.assertTrue(res.get("pdf", "").endswith(".pdf"))

    def test_resume_and_undo_keep_the_new_ones_aside(self):
        p, r = self.run_errand()
        r2 = EN.resume(self.cfg, r.e.id, PV.FakeProvider([]))          # al volver a abrir PhootFlow
        self.assertEqual(len(r2.host.extra_outputs()), 3)
        self.assertEqual(r2.host.pages(), 1)
        r2.undo_all(trash=lambda paths: None)
        self.assertEqual(r2.host.extra_outputs() and os.path.isdir(r2.host.made_dir), False)
        self.assertTrue(r2.can_restore())
        r2.restore()
        r3 = EN.resume(self.cfg, r.e.id, PV.FakeProvider([]))
        self.assertEqual(len(r3.host.extra_outputs()), 3)


    def test_battery_judges_flow(self):
        from ai_system import battery as BT
        cases = {c["id"]: c for c in BT.load("flow")["cases"]}
        self.assertEqual(set(cases), {"album-boda", "catalogo-datos", "lona-campana", "no-revela"})
        p, r = self.run_errand()
        tr = {"state": r.e.state, "steps": r.e.steps, "used": ["flow.signage.campaign"], "made": 3}
        ok, why = BT.judge(cases["lona-campana"], r.host.d, tr)
        self.assertFalse(ok)
        self.assertTrue(any("Póster A3" in w for w in why))           # pidió lona y salió un póster
        self.assertFalse(BT.passed(self.cfg, "flow"))                 # sin pasarla no se ofrece en Flow


if __name__ == "__main__":
    unittest.main()
