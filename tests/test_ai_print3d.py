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
from print3d import job as J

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


if __name__ == "__main__":
    unittest.main()
