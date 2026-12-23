"""La biblioteca de materiales de FORMS, SCULPT y RENDER (D-293): datos con su fuente, los tuyos, listas y ponerlos en una pieza. Sin ventana."""
import copy
import json
import os
import tempfile
import unittest

from forms import assembly as A
from forms import doc as D
from forms import mass as M
from forms import materials as FM
from forms import out as OUT
from forms import weld as W
from render3d import materials as MT
from tests.test_forms_weld import table

KINDS = {"Metal", "Madera", "Plástico", "Cristal", "Piedra", "Tela y cuero", "Pintura", "Joyería", "Luz"}


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = t.name
        self.lib = MT.Library(t.name)


class Biblioteca(Base):
    def test_every_figure_says_where_it_comes_from(self):
        with open(MT.BUILTIN, encoding="utf-8") as f:
            raw = json.load(f)
        self.assertEqual(len({m["name"].casefold() for m in raw}), len(raw))
        self.assertEqual({m["category"] for m in raw}, KINDS)
        ids = {m["id"] for m in raw}
        for m in raw:
            self.assertTrue("look" not in m or m["look"] in ids, m["id"])
            for k in MT.FACTS:
                if k in m:
                    d = MT.fact(m, k)
                    self.assertTrue(d and d["source"] and d["url"].startswith("https://"), (m["id"], k))
        self.assertNotIn("density", next(m for m in raw if m["id"] == "pf.pineboard"))      # no se ha encontrado: vacía
        for m in self.lib.all():
            self.lib.load(m["id"])                                                          # todos se pueden pintar

    def test_what_old_files_say(self):
        """Los nombres que escribía la pieza soldada siguen existiendo y pesan lo mismo."""
        for n, v in {"Acero S235": 7850, "Acero S275": 7850, "Acero S355": 7850, "Acero inoxidable 1.4301": 7900, "Aluminio": 2700}.items():
            self.assertEqual((W.density(n), self.lib.densities()[n]), (v, v))
        self.assertIsNone(W.density("Lo que sea"))
        self.assertIsNone(W.density(""))

    def test_written_figures(self):
        for t, v in {"7.850": 7850, "7850": 7850, "7850 kg/m³": 7850, "0,7 g/cm3": 700, "1.234,5": 1234.5, "7.85": 7.85, "2,7 kg/dm³": 2700}.items():
            self.assertAlmostEqual(MT.number(t), v, msg=t)
        for t in ("", "0", "-3", "mucho", "1e9", "40000", None, True, float("nan")):
            self.assertIsNone(MT.number(t), t)

    def test_search_and_lists(self):
        names = lambda *a: [m["name"] for m in self.lib.search(*a)]  # noqa: E731
        self.assertIn("Roble", names("roble"))
        self.assertIn("Acero S275", names("en 10025"))
        self.assertIn("Latón CW614N", names("laton"))
        self.assertTrue(all(m["kind"] == "Madera" for m in self.lib.search("", "Madera")))
        self.assertEqual(names("", "shop"), [])
        self.lib.mark("pf.oak", "shop", True)
        self.lib.mark("pf.oak", "fav", True)
        self.lib.mark("pf.s235", "fav", True)
        self.lib.mark("pf.oak", "fav", False)
        again = MT.Library(self.cfg)
        self.assertEqual((again.marks(), [m["id"] for m in again.search("", "fav")]), ({"fav": ["pf.s235"], "shop": ["pf.oak"]}, ["pf.s235"]))
        with open(os.path.join(self.lib.dir, "listas.json"), "wb") as f:
            f.write(bytes(50))
        self.assertEqual(again.marks(), {"fav": [], "shop": []})

    def test_mine(self):
        i = self.lib.make("pf.s235", "Acero de Talleres Ruiz")
        m = self.lib.get(i)
        self.assertEqual((m["mine"], m["base_name"], m["density"]["value"], m["density"]["source"]), (True, "Acero S235", 7850, "EN 1993-1-1, 3.2.6"))
        self.assertEqual(([x["id"] for x in self.lib.search("", "mine")], i in {x["id"] for x in self.lib.search("", "Metal")}), ([i], True))
        with self.assertRaises(ValueError):
            self.lib.make("pf.s235", "acero de talleres ruiz")
        with self.assertRaises(ValueError):
            self.lib.set_density("pf.s235", 1)                                             # los incluidos no se tocan
        with self.assertRaises(ValueError):
            self.lib.set_density(i, "mucha")
        self.lib.set_density(i, "7.700", "La ficha del taller")
        self.assertEqual(self.lib.densities()["Acero de Talleres Ruiz"], 7700)
        j = self.lib.make("pf.pineboard", "Tablero de la tienda", "520")
        self.assertEqual(self.lib.get(j)["density"], {"value": 520.0, "source": "Puesta a mano", "url": ""})
        self.assertIn("base", self.lib.load(j)[1])                                         # con su veta
        self.lib.set_density(j, "")
        self.assertNotIn("Tablero de la tienda", self.lib.densities())


class EnLaPieza(Base):
    def test_whole_and_some(self):
        p = D.new_part("Mesa")
        FM.put(p, self.lib.get("pf.oak"))
        FM.put(p, self.lib.get("pf.s235"), ["f3"])
        self.assertEqual((p["material"], p["materials"], sorted(p["mats"])), ("Roble", {"f3": "Acero S235"}, ["Acero S235", "Roble"]))
        self.assertEqual(M.body_material(p, "f3"), "Acero S235")
        FM.put(p, self.lib.get("pf.oak"))
        self.assertEqual((FM.used(p), sorted(p["mats"])), (["Roble"], ["Roble"]))
        FM.put(p, None)
        self.assertEqual((FM.used(p), p["mats"]), ([""], {}))

    def test_a_welded_part(self):
        d, w, m = table()
        part = D.first(d)
        FM.put(part, self.lib.get("pf.alu"))
        self.assertEqual(({x["material"] for k in ("members", "plates") for x in w[k]}, part["material"]), ({"Aluminio"}, "Aluminio"))
        light = W.cutlist(w, W.solve(w))
        FM.put(part, self.lib.get("pf.s235"))
        heavy = W.cutlist(w, W.solve(w))
        self.assertAlmostEqual(heavy["kg"] / light["kg"], 7850 / 2700, 6)
        FM.put(part, self.lib.get("pf.pineboard"), [m["long"]])
        cut = W.cutlist(w, W.solve(w))
        self.assertEqual((cut["partial"], [r["material"] for r in cut["rows"] if r["kg"] is None], part["material"]), (True, ["Tablero de pino"], ""))
        self.assertLess(cut["kg"], heavy["kg"])

    def test_it_travels(self):
        """Un material tuyo pesa lo mismo en un equipo que no lo tiene; donde está, manda la biblioteca."""
        i = self.lib.make("pf.oak", "Roble de Soria", "712", "Medido")
        p = D.new_part("Tabla")
        FM.put(p, self.lib.get(i))
        doc = D.clean(json.loads(json.dumps({**D.new_form("Tabla", p)})))
        got = D.first(doc)
        with tempfile.TemporaryDirectory() as other:
            lib = MT.Library(other)
            self.assertEqual(FM.densities(lib, got)["Roble de Soria"], 712)
            self.assertIsNotNone(FM.skin(lib, got, "Roble de Soria"))                      # y se ve como el roble
        self.assertEqual(OUT.tree(doc, self.cfg)["parts"][0]["density"], 712)               # va en el STEP
        self.lib.set_density(i, "700")
        self.assertEqual(FM.densities(self.lib, got)["Roble de Soria"], 700)
        bad = copy.deepcopy(doc)
        D.first(bad)["mats"] = {"Roble de Soria": {"density": -4}, "x": 3}
        self.assertEqual(D.first(D.clean(bad))["mats"]["Roble de Soria"]["density"], None)

    def test_only_what_is_put_in_the_assembly_wins(self):
        d = A.new()
        d["parts"] = [{"id": "p1", "name": "Tapa", "material": "Aluminio", "color": "#FFFFFF"}]
        d["copies"] = [{"id": "c1", "part": "p1", "m": list(D.HERE)}]
        own = {**D.new_part("Tapa"), "material": "Acero S235"}
        b = {"p1": [{"id": "f1", "volume": 1e6, "area": 6e4, "center": [50, 50, 50]}]}
        self.assertAlmostEqual(M.assembly(d, {"p1": own}, b).kg, 7.85)
        d["parts"][0]["own_material"] = True
        self.assertAlmostEqual(M.assembly(d, {"p1": own}, b).kg, 2.7)


if __name__ == "__main__":
    unittest.main()
