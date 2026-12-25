"""La IA en IMPRESIÓN 3D (D-381), sin ventana, sin red y sin proveedor: las herramientas y el trabajo del encargo."""
import tests._qt_env  # noqa: F401

import os
import shutil
import tempfile
import unittest

import free_export as FE
from actions import registry as R
from ai_system import print3d_host as PH
from print3d import ai_core as PC
from print3d import cards as K
from print3d import job as J
from tests import forms_parts as FP

R.load_builtin()
RESIN = {"id": "resina1", "name": "Resina (inventada)", "kind": "resin", "x_mm": 150, "y_mm": 90, "z_mm": 160, "layer_mm": 0.05, "lift_s": 6}


class Host(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.addCleanup(FE.set_source, None)
        FE.set_source(lambda: None)
        self.h = PH.Host(self.cfg, journal=os.path.join(self.cfg, "encargo", "pasos.jsonl"))
        self.h.prepare({"pieces": ["bola", "caja abierta"], "printers": [RESIN]})

    def ok(self, tool, **p):
        r = self.h.call("print3d." + tool, p)
        self.assertTrue(r.ok, (tool, r.code, r.problems))
        return r.value

    def test_registered(self):
        ids = {a.id for a in R.actions("ws:print3d") if a.ai}
        self.assertLessEqual(set(self.h.handlers()), ids)

    def test_hollow_place_check_and_keep(self):
        self.ok("doc.new", name="Bolas")
        pid = self.ok("piece.add", source="p1", copies=2)["ids"][0]
        self.assertEqual(self.ok("doc.check")["counts"]["error"], 1)          # sin sitio en la bandeja
        self.assertGreater(self.ok("piece.hollow", piece=pid)["saved_cm3"], 5)
        self.ok("tray.place")
        self.assertEqual(self.ok("doc.check")["counts"]["error"], 0)
        self.assertEqual(self.ok("result.read")["trays"][0]["pieces"], 2)
        self.assertTrue(self.h.layout_png(0, 200).startswith(b"\x89PNG"))
        self.assertEqual(J.STORE.list_projects(self.cfg), [])                 # nada en lo de la persona hasta quedárselo
        out = os.path.join(self.cfg, "a.3mf")
        self.h.export_pdf(out)
        self.assertTrue(os.path.isfile(out))
        one, two = self.h.save_to(), self.h.save_to()
        self.assertNotEqual(one, two)
        doc = J.STORE.read(two)
        self.assertEqual(len(J.mesh(self.cfg, doc, doc["pieces"][0])[0].shape), 2)

    def test_open_mesh_is_an_error_until_repaired(self):
        self.ok("doc.new")
        pid = self.ok("piece.add", source="p2")["ids"][0]
        self.ok("tray.place")
        self.assertTrue(self.h.why_no_file())
        before = self.h.token()
        with self.assertRaises(PC.ToolError):
            self.h.call("print3d.piece.hollow", {"piece": pid})
        self.assertEqual(self.h.token(), before)
        self.ok("piece.repair", piece=pid)
        self.ok("tray.place")
        self.assertEqual(self.h.why_no_file(), "")

    def test_free_version_writes_no_file(self):
        from tests.test_free_export import ent_of
        self.ok("doc.new")
        self.ok("piece.add", source="p1")
        self.ok("tray.place")
        FE.set_source(lambda: ent_of("PF-PHO"))
        with self.assertRaises(PermissionError):
            self.h.export_pdf(os.path.join(self.cfg, "a.3mf"))
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "a.3mf")))


class Real(unittest.TestCase):
    """Piezas de verdad, guardadas en FORMS, en SCULPT y en otro trabajo de impresión."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.addCleanup(FE.set_source, None)
        FE.set_source(lambda: None)
        self.h = PH.Host(self.cfg, journal=os.path.join(self.tmp, "encargo", "pasos.jsonl"))
        self.h.ctx.printers = [K.printer(RESIN)]

    ok = Host.ok

    @unittest.skipUnless(FP.HAS, FP.WHY)
    def test_forms(self):
        from forms import doc as FO
        from forms import store as FST
        form = FO.new_form("Placa", FP.plate()[0])
        FST.STORE.save(self.cfg, form)
        with open(FST.STORE.path_of(self.cfg, form["id"]), "rb") as f:
            before = f.read()
        row = self.ok("piece.sources")["pieces"]
        self.assertEqual([(r["name"], r["from"]) for r in row], [("Placa", "FORMS")])
        self.assertNotIn(self.cfg, str(row))
        self.ok("doc.new")
        got = self.ok("piece.add", source=row[0]["id"])["pieces"]
        self.assertEqual(got[0]["size_mm"], [60.0, 40.0, 8.0])                # en mm y con la z de FORMS hacia arriba
        self.ok("tray.place")
        self.assertEqual(self.ok("doc.check")["counts"]["error"], 0)
        with open(FST.STORE.path_of(self.cfg, form["id"]), "rb") as f:
            self.assertEqual(f.read(), before)

    @unittest.skipUnless(FP.HAS, FP.WHY)
    def test_forms_without_its_engine_is_said(self):
        from unittest import mock

        from forms import doc as FO
        from forms import engine as EN
        from forms import store as FST
        FST.STORE.save(self.cfg, FO.new_form("Placa", FP.plate()[0]))
        self.ok("doc.new")
        with mock.patch.object(EN, "find", lambda: None), self.assertRaises(PC.ToolError) as e:
            self.h.call("print3d.piece.add", {"source": self.ok("piece.sources")["pieces"][0]["id"]})
        self.assertIn("Placa", str(e.exception))
        self.assertEqual(self.h.d["pieces"], [])

    def test_sculpt(self):
        from sculpt import store as SST

        from tests import sculpt_drawing as SD
        fig, _d = SD.model(self.tmp, 6.0)
        SST.save(self.cfg, fig)
        row = self.ok("piece.sources")["pieces"]
        self.assertEqual([r["from"] for r in row], ["SCULPT"])
        self.ok("doc.new")
        got = self.ok("piece.add", source=row[0]["id"])
        self.assertTrue(got["ids"])
        self.assertTrue(all(min(p["size_mm"]) > 0 for p in got["pieces"]))
        self.ok("tray.place")
        self.assertEqual(self.ok("doc.read")["document"]["without_place"], 0)

    def test_another_job_and_file_names_stay_home(self):
        ball = PC.samples(["bola"])[0]
        old = J.new("Lo de ayer")
        J.add(self.cfg, old, "Busto de Marta Ruiz", ball["pos"], ball["tri"], source={"path": "C:/x/Busto de Marta Ruiz.stl"})
        J.STORE.save(self.cfg, old)
        row = self.ok("piece.sources")["pieces"]
        self.assertNotIn("Marta", str(row))
        self.ok("doc.new")
        got = self.ok("piece.add", source=row[0]["id"], copies=2)
        self.assertNotIn("Marta", str(got) + str(self.ok("doc.check")) + str(self.h.outgoing()))
        self.assertEqual(self.h.d["pieces"][0]["name"], "Busto de Marta Ruiz")          # en tu equipo, con su nombre
        self.assertIn(("Busto de Marta Ruiz", row[0]["name"]), self.h.private_names())


if __name__ == "__main__":
    unittest.main()
