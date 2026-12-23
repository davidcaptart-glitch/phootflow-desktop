"""«Guardar para otros programas» (D-288): cada formato, con una pieza, varios cuerpos y un ensamblaje, y vuelto a leer."""
import os
import shutil
import tempfile
import unittest

from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import out as O
from forms import store as ST
from tests import forms_parts as P
from tests.test_forms_combine import box, rod

ALL = (".step", ".igs", ".stl", ".3mf", ".obj", ".glb")


@unittest.skipUnless(P.HAS, P.WHY)
class Salidas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.to = os.path.join(self.cfg, "fuera")
        os.makedirs(self.to)

    def form(self, name, *fns, **k):
        d = D.new_form(name)
        for fn in fns:
            fn(D.first(d))
        D.first(d).update(k)
        ST.STORE.save(self.cfg, d)
        return d

    def assembly(self):
        base = self.form("Peana «ñ»", lambda p: box(p, 0, 0, 60, 40, 20), color="#CC3311", material="S235JR")
        pin = self.form("Pivote", lambda p: rod(p, "XY", 4, 30))
        s = A.Assembly(self.e, self.cfg, A.new("Conjunto año"))
        s.add_form(base["id"])
        s.add_form(pin["id"])
        p2 = s.doc["parts"][1]["id"]
        s.doc["copies"][1]["m"] = [1, 0, 0, 10, 0, 1, 0, 10, 0, 0, 1, 20]
        s.add_copy(p2, [0, 0, 1, 60, 0, 1, 0, 20, -1, 0, 0, 10])
        s.save()
        return s

    def test_assembly_to_everything(self):
        s = self.assembly()
        t = O.tree(s.doc, s.folder)
        for ext in ALL:
            with self.subTest(ext):
                r = O.save(self.e, t, os.path.join(self.to, "conjunto" + ext))
                self.assertEqual((r["bodies"], r["solids"], r["warnings"], r["say"]), (3, 3, [], []))
                self.assertLess(r["error"], 5e-3 if ext not in (".step", ".igs") else 1e-6)
                self.assertTrue(all(os.path.isfile(f) for f in r["files"]))
        self.assertEqual(sorted(os.listdir(self.to)), sorted(["conjunto" + e for e in ALL] + ["conjunto.mtl"]))
        with open(os.path.join(self.to, "conjunto.step"), encoding="ascii") as f:            # sin acentos sueltos: forma de la norma
            step = f.read()
        self.assertIn("AP242", step)
        self.assertEqual(step.count("NEXT_ASSEMBLY_USAGE_OCCURRENCE("), 3)                   # el árbol: tres copias de dos piezas
        self.assertEqual(sum(ln.split("= ")[-1].startswith("PRODUCT(") for ln in step.splitlines()), 3)
        self.assertIn("S235JR", step)
        back = self.e.call("back", {"format": "step", "path": os.path.join(self.to, "conjunto.step")})["solids"]
        self.assertEqual(sorted((x["name"], x["color"]) for x in back), [("Peana «ñ»", "#CC3311"), ("Pivote", D.COLOR), ("Pivote", D.COLOR)])
        iges = self.e.call("back", {"format": "iges", "path": os.path.join(self.to, "conjunto.igs")})["solids"]
        self.assertTrue(all(x["name"].isascii() and x["name"] for x in iges), iges)

    def test_bodies_keep_their_names(self):
        d = self.form("Caja", lambda p: box(p, 0, 0, 20, 20, 5), lambda p: box(p, 0, 0, 20, 20, 5, z=10))
        ids = D.alive(D.first(d))
        for i, n in zip(ids, ("Fondo", "Tapa")):
            D.get(D.first(d), i)["name"] = n
        for ext in ALL:
            r = O.save(self.e, O.tree(d, self.cfg), os.path.join(self.to, "a" + ext))
            self.assertEqual(r["bodies"], 2)
            self.assertIn("2 cuerpos sueltos", r["say"][0])
        got = self.e.call("back", {"format": "step", "path": os.path.join(self.to, "a.step")})["solids"]
        self.assertEqual({x["name"] for x in got}, {"Fondo", "Tapa"})

    def test_never_over_a_good_file(self):
        """Si lo escrito no cuadra, el archivo de antes sigue y no queda nada a medias."""
        d = self.form("Caja", lambda p: box(p, 0, 0, 20, 20, 5))
        p = os.path.join(self.to, "a.step")
        with open(p, "w") as f:
            f.write("lo de antes")
        call, self.e.call = self.e.call, lambda op, *a, **k: {"solids": [], "kinds": {}} if op == "back" else call(op, *a, **k)
        try:
            with self.assertRaisesRegex(O.ExportError, "salen 0 sólidos"):
                O.save(self.e, O.tree(d, self.cfg), p)
        finally:
            del self.e.call
        with open(p) as f:
            self.assertEqual(f.read(), "lo de antes")
        self.assertEqual(os.listdir(self.to), ["a.step"])
        with self.assertRaisesRegex(O.ExportError, "vacío"):
            O.tree(A.new(), self.cfg)

    def test_obj_does_not_take_another_mtl(self):
        d = self.form("Caja", lambda p: box(p, 0, 0, 20, 20, 5))
        with open(os.path.join(self.to, "a.mtl"), "w") as f:
            f.write("de otro")
        for _ in range(2):                                    # la segunda vez reconoce el suyo
            r = O.save(self.e, O.tree(d, self.cfg), os.path.join(self.to, "a.obj"))
            self.assertEqual([os.path.basename(x) for x in r["files"]], ["a.obj", "a-2.mtl"])
        with open(os.path.join(self.to, "a.mtl")) as f:
            self.assertEqual(f.read(), "de otro")
        self.assertEqual(len(os.listdir(self.to)), 3)


if __name__ == "__main__":
    unittest.main()
