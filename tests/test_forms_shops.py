"""Distancias mínimas de chapa por taller, material y espesor (D-277), dentro de los perfiles de fabricante de siempre."""
import json
import os
import tempfile
import unittest

import production as PR
from forms import sheet_check as C
from forms.shops import Shops


class Talleres(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = Shops(self.tmp.name)

    def test_saved_by_shop_material_and_thickness(self):
        a, b = self.s.add("Plegados Ruiz"), self.s.add("Otro")
        self.s.save(a["id"], "Acero", 1.5, {"flange": 9.0}, {"k": 0.42, "x": 1})
        self.s.save(a["id"], "Acero", 3, {"flange": 18.0}, {"bd": 5.1})
        s = Shops(self.tmp.name)                                                  # otra pieza, otro día
        self.assertEqual(s.look(a["id"], "Acero", 1.5), {"mins": C.minimums(1.5, {"flange": 9.0}), "rule": {"k": 0.42}})
        self.assertEqual(s.look(a["id"], "Acero", 3.0)["rule"], {"bd": 5.1})
        for other in ((a["id"], "Aluminio", 1.5), (a["id"], "Acero", 2.0), (b["id"], "Acero", 1.5), ("nada", "Acero", 1.5)):
            self.assertIsNone(s.look(*other), other)                              # nunca se toma lo de otro
        self.assertEqual(s.last(), (a["id"], "Acero"))
        s.save(a["id"], "Acero", 1.5, {"flange": 8.0})
        self.assertEqual(s.look(a["id"], "Acero", 1.5)["mins"]["flange"], 8.0)
        s.forget(a["id"], "Acero", 1.5)
        self.assertIsNone(s.look(a["id"], "Acero", 1.5))
        self.assertIsNotNone(s.look(a["id"], "Acero", 3))

    def test_print_lists_stay_the_same(self):
        db = PR.Profiles(self.tmp.name)
        imp = db.save({"name": "Imprenta", "bleed_mm": 4})
        self.s.add("Taller")
        self.assertEqual([p["name"] for p in db.all()][1:], ["Imprenta"])
        self.assertEqual([p["name"] for p in self.s.all()], ["Taller"])
        both = self.s.add(" imprenta ")                                           # también pliega: la misma ficha
        self.assertEqual((both["id"], both["bleed_mm"]), (imp["id"], 4))
        self.assertEqual(len(db.all()), 2)
        self.assertEqual(len(self.s.all()), 2)

    def test_names_and_damaged_files(self):
        t = self.s.add("Taller")
        self.assertEqual(self.s.add_material(t["id"], "aluminio"), "Aluminio")
        self.assertEqual(self.s.add_material(t["id"], " Corten "), "Corten")
        self.assertEqual(self.s.materials(t["id"])[-1], "Corten")
        self.assertNotIn("Corten", self.s.materials())
        for bad in (lambda: self.s.add("  "), lambda: self.s.save("x", "Acero", 1, {}), lambda: self.s.save(t["id"], "Acero", 1, {"flange": -2}), lambda: self.s.add_material("", "X")):
            with self.assertRaises(ValueError):
                bad()
        p = os.path.join(self.s.db.dir, t["id"] + ".json")
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d["sheet"]["Acero"] = {"1.5": {"mins": {"flange": "mucho"}}, "raro": 3}
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertIsNone(self.s.look(t["id"], "Acero", 1.5))
        self.s.save(t["id"], "Acero", 1.5, {})
        self.assertIsNotNone(self.s.look(t["id"], "Acero", 1.5))


if __name__ == "__main__":
    unittest.main()
