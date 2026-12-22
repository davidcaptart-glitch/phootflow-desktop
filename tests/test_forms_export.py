"""FORMS: STEP, STL y 3MF escritos, leídos otra vez y medidos (§9.1)."""
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from forms import doc as D
from forms import engine as E
from forms import export as X
from tests import forms_parts as P
from tests import test_forms_changes as C

# Manifold (otro motor, D-189) dice si la malla es cerrada y cuánto ocupa: no es nuestro código comprobándose a sí mismo
MANIFOLD = """
import sys, json; sys.path.insert(0, sys.argv[1])
import numpy as np, manifold3d as m
d = np.load(sys.argv[2]); s = m.Manifold(m.Mesh(d["v"].astype(np.float32), d["t"].astype(np.uint32)))
print(json.dumps([str(s.status()), s.volume(), s.genus()]))
"""


class Mallas(unittest.TestCase):
    def test_an_open_mesh_is_noticed(self):
        v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
        t = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]])
        self.assertTrue(X.check(v, t)["closed"])
        self.assertAlmostEqual(X.check(v, t)["volume"], 1 / 6)
        self.assertFalse(X.check(v, t[:3])["closed"])
        self.assertFalse(X.check(v, np.vstack([t[:3], t[3][::-1]]))["closed"])      # una cara del revés


@unittest.skipUnless(P.HAS, P.WHY)
class Salidas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()
        cls.parts = {k: f(cls.e)[0] for k, f in (("ranura", C.slotted), ("tetón", C.bossed), ("cadena", C.linked))}
        cls.t = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()
        cls.t.cleanup()

    def path(self, name):
        return os.path.join(self.t.name, name)

    def test_step_is_the_same_solid(self):
        for k, d in self.parts.items():
            p = self.path(k + ".step")
            r = X.export(self.e, d, p)
            self.assertLess(r["error"], 1e-9, k)
            self.assertEqual((r["solids"], r["back_solids"], r["warnings"]), (1, 1, []))
            now = P.call(self.e, d)
            n = {}
            for f in now["topology"]["faces"]:
                n[f["kind"]] = n.get(f["kind"], 0) + 1
            self.assertEqual(r["kinds"], n)                          # los cilindros siguen siendo cilindros
            back = self.e.call("measure", {"path": p, "format": "STEP"})
            self.assertEqual(back["free"], 0)
            for a, b in zip(back["bbox"], now["body"]["bbox"]):
                self.assertLess(math.dist(a, b), 1e-6)
            with open(p, encoding="latin-1") as f:
                head = f.read(3000)
            self.assertNotIn(os.environ.get("USERNAME", "?!"), head)       # ni el nombre del usuario ni su carpeta

    def test_stl_and_3mf_are_closed(self):
        for k, d in self.parts.items():
            for ext, read in ((".stl", X.read_stl), (".3mf", X.read_3mf)):
                p = self.path(k + ext)
                r = X.export(self.e, d, p, deflection=0.005, angle=4)
                self.assertTrue(r["closed"])
                self.assertLess(r["error"], 1e-3)
                v, t = read(p)
                np.savez(self.path("m.npz"), v=v, t=t)
                out = subprocess.run([sys.executable, "-I", "-c", MANIFOLD, self.e.packages, self.path("m.npz")],
                                     capture_output=True, text=True, timeout=60).stdout
                if out:                                               # sin manifold3d en la carpeta del motor, no se mira
                    status, vol, genus = json.loads(out)
                    self.assertIn("noerror", status.lower().replace(" ", ""))
                    self.assertLess(abs(vol / r["volume"] - 1), 1e-3)
                    self.assertEqual(genus, {"cadena": 3}.get(k, 0))   # dos agujeros y una ranura

    def test_a_bad_export_leaves_the_old_file(self):
        p = self.path("buena.stl")
        X.export(self.e, self.parts["ranura"], p)
        with open(p, "rb") as f:
            old = f.read()
        d = D.new_form()
        with self.assertRaises(X.ExportError):
            X.export(self.e, d, p)
        with self.assertRaises(X.ExportError):
            X.export(self.e, self.parts["ranura"], self.path("a.fbx"))
        with open(p, "rb") as f:
            self.assertEqual(f.read(), old)
        self.assertFalse(os.path.exists(p + ".part"))

    def test_a_damaged_file_does_not_stop_anything(self):
        for ext in ("STEP", "IGES"):
            p = self.path("roto." + ext)
            with open(p, "wb") as f:
                f.write(b"ISO-10303-21;\nHEADER;\x00\xff basura" + bytes(range(256)) * 20)
            with self.assertRaises(E.EngineError):
                self.e.call("measure", {"path": p, "format": ext})
        self.assertTrue(self.e.call("check")["valid"])


if __name__ == "__main__":
    unittest.main()
