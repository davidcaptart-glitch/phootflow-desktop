"""Biblioteca de perfiles de FORMS (D-286): medidas, pesos, búsqueda, los del usuario y los del taller. Sin red ni OCCT."""
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forms import profiles as P  # noqa: E402
from forms.shops import Shops  # noqa: E402
from sketch2d import dxf, model as SK  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.lib = P.Library(self.t.name)

    def file(self, name, text, enc="utf-8"):
        path = os.path.join(self.t.name, name)
        with open(path, "w", encoding=enc, newline="") as f:
            f.write(text)
        return path


class Included(Case):
    def test_every_weight_matches_its_section(self):
        """Los kg/m publicados contra área × 7850: 3 % en los tubos finos (cada fabricante redondea a su manera), 0,6 % en lo demás."""
        self.assertGreater(len(self.lib.items), 400)
        self.assertEqual(len({p["id"] for p in self.lib.items}), len(self.lib.items))
        for p in self.lib.items:
            said, mine, warn = P.weight(p)
            self.assertEqual(warn, "", p["name"])
            top = 0.03 if p["kind"] in ("tube", "pipe") else 0.006
            self.assertLess(abs(mine / said - 1), top, p["name"])
            self.assertTrue(p["norm"].startswith("EN "), p["name"])
            self.assertTrue(p["source"]["url"].startswith("https://"), p["name"])

    def test_known_ones(self):
        by = {p["name"]: p for p in self.lib.items}
        self.assertEqual(P.weight(by["Tubo cuadrado 40×40×3"])[0], 3.30)
        for name, size in (("IPE 120", (64, 120)), ("HEA 100", (100, 96)), ("HEB 200", (200, 200)), ("UPN 100", (50, 100)), ("T 40", (40, 40)),
                           ("Tubo redondo Ø33,7×2,6", (33.7, 33.7)), ("Pletina 40×5", (40, 5)), ("Ángulo de lados desiguales 60×40×5", (40, 60))):
            for a, b in zip(P.box(by[name]), size):
                self.assertAlmostEqual(a, b, 6, name)

    def test_section_is_centred_and_exact(self):
        a = P.area({"kind": "tube", "dims": {"h": 40, "b": 40, "t": 3}})
        self.assertAlmostEqual(a, 40 * 40 - 34 * 34 - (4 - math.pi) * (36 - 9), 9)

    def test_impossible_sizes(self):
        for kind, d in (("tube", {"h": 20, "b": 20, "t": 10}), ("pipe", {"d": 20, "t": 10}), ("angle", {"h": 30, "b": 30, "t": 30, "r": 3}),
                        ("flat", {"b": 40}), ("flat", {"b": -4, "t": 3}), ("beam", {"h": 20, "b": 40, "tw": 4, "tf": 10, "r": 2}),
                        ("angle", {"h": 30, "b": 30, "t": 3, "r": 28})):
            with self.assertRaises(ValueError):
                P.area({"kind": kind, "dims": d})


class Search(Case):
    def first(self, q, **k):
        got = self.lib.search(q, **k)
        return got[0]["name"] if got else None

    def test_as_people_write(self):
        for q, name in (("40x40x3", "Tubo cuadrado 40×40×3"), ("40X3", "Tubo cuadrado 40×40×3"), ("IPE 120", "IPE 120"), ("ipe120", "IPE 120"),
                        ("cuadrado 40 3", "Tubo cuadrado 40×40×3"), ("tubo redondo 33,7x2,6", "Tubo redondo Ø33,7×2,6"),
                        ("angulo 50x5", "Ángulo de lados iguales 50×50×5"), ("L 50x50x5", "Ángulo de lados iguales 50×50×5"),
                        ("40x60x3", "Tubo rectangular 60×40×3"), ("pletina 40x5", "Pletina 40×5"), ("redondo macizo 12", "Redondo macizo Ø12"),
                        ("T 40", "T 40"), ("upn 80", "UPN 80")):
            self.assertEqual(self.first(q), name, q)
        self.assertEqual(self.lib.search("40x40x3,7"), [])
        self.assertIn("IPE 120", [p["name"] for p in self.lib.search("ipe 1")])

    def test_mine_first(self):
        fav = next(p for p in self.lib.items if p["name"] == "Tubo cuadrado 40×40×4")
        self.assertEqual(self.first("tubo cuadrado", favorites=[fav["id"]]), fav["name"])


class Own(Case):
    def test_own_family_wins_and_comes_back(self):
        fam = {"id": "ipe", "name": "Mis IPE", "word": "IPE", "kind": "beam", "cols": ["h", "b", "tw", "tf", "r"], "sizes": [[121, 64, 4.4, 6.3, 7]]}
        self.lib.save(fam)
        self.assertEqual([p["size"] for p in self.lib.items if p["family"] == "ipe"], ["IPE 121"])
        self.assertTrue(self.lib.delete("ipe"))
        self.assertEqual(sum(p["family"] == "ipe" for p in self.lib.items), 18)

    def test_a_broken_file_does_not_take_the_rest(self):
        os.makedirs(self.lib.dir)
        for n, text in (("a.json", "\0" * 40), ("b.json", '{"id": "x"}'), ("c.json", "[]")):
            with open(os.path.join(self.lib.dir, n), "w") as f:
                f.write(text)
        self.lib.reload()
        self.assertEqual(len(self.lib.errors), 3)
        self.assertGreater(len(self.lib.items), 400)

    def _u(self, gap=0.0, x=500.0):
        sk = SK.new_sketch()
        pts = [(x, 0), (x + 30, 0), (x + 30, 20), (x + 27, 20), (x + 27, 3), (x + 3, 3), (x + 3, 20), (x, 20)]
        ids = [SK.add_point(sk, *p) for p in pts]
        for a, b in zip(ids, ids[1:]):
            SK.add_line(sk, a, b)
        SK.add_line(sk, ids[-1], ids[0] if not gap else (x, gap))
        return sk

    def test_drawn(self):
        fam = self.lib.add_sketch("Guía", self._u(), 1.51)
        p = self.lib.search("guía")[0]
        self.assertEqual((p["id"], p["own"]), (fam["id"], True))
        self.assertAlmostEqual(P.area(p), 30 * 3 + 2 * 17 * 3, 6)
        xs = [e["p"][0] for e in p["sketch"]["entities"] if e["type"] == "point"]
        self.assertAlmostEqual(min(xs), -15)                   # centrada, viniera de donde viniera
        self.assertEqual(P.weight(p)[2], "")
        self.lib.add_sketch("Guía mal pesada", self._u(), 3)
        self.assertIn("La tabla dice 3 kg/m", P.weight(self.lib.search("guía mal")[0])[2])

    def test_open_crossed_or_double_is_said(self):
        with self.assertRaises(ValueError) as e:
            self.lib.add_sketch("Abierta", self._u(gap=1.0))
        self.assertTrue(str(e.exception))
        self.assertIsNotNone(e.exception.where)
        two = SK.new_sketch()
        SK.add_circle(two, (0, 0), 5)
        SK.add_circle(two, (20, 0), 5)
        with self.assertRaisesRegex(ValueError, "2 contornos separados"):
            self.lib.add_sketch("Dos", two)
        with self.assertRaisesRegex(ValueError, "ningún contorno"):
            self.lib.add_sketch("Nada", SK.new_sketch())
        self.assertFalse(os.path.isdir(self.lib.dir) and os.listdir(self.lib.dir))

    def test_from_dxf(self):
        path = os.path.join(self.t.name, "carril.dxf")
        dxf.write(self._u(), path)
        fam = None
        try:
            fam = self.lib.add_dxf(path)
        except P.NeedUnits as e:                               # un R12 no dice sus unidades: se pregunta
            self.assertTrue(e.hint["options"])
            fam = self.lib.add_dxf(path, units="mm")
        self.assertEqual(fam["name"], "carril")
        self.assertAlmostEqual(P.area(self.lib.search("carril")[0]), 192, 5)

    def test_supplier_table(self):
        path = self.file("Hierros Pérez.csv", "Tipo;Nombre;Alto (mm);Ancho (mm);Espesor;Radio;Kg/m\r\n"
                         "Tubo cuadrado;TC 45;45;;3;;3,77\r\nÁngulo;A 40;40;40;4;6;2,42\r\nTubo cuadrado;TC 20;20;;12;;1\r\n"
                         "Raíl;R1;4;4;4;;1\r\nPletina;;;80;x;;1\r\nPletina;;;80;10;;9,9\r\n", "cp1252")
        fams, bad = self.lib.add_csv(path)
        self.assertEqual({f["kind"] for f in fams}, {"tube", "angle", "flat"})
        self.assertEqual(len(bad), 4, bad)
        self.assertTrue(bad[0].startswith("Línea 4") and bad[1].startswith("Línea 5: no conozco"), bad)
        self.assertIn("La tabla dice" .lower(), bad[3])
        p = self.lib.search("tubo 45x45x3")[0]
        self.assertEqual((p["size"], p["kg_m"], p["source"]["name"]), ("TC 45", 3.77, "Hierros Pérez.csv"))

    def test_table_without_type_or_empty(self):
        for text in ("Alto;Ancho\n4;5\n", "", "Tipo;Alto\n"):
            with self.assertRaises(ValueError):
                self.lib.add_csv(self.file("x.csv", text))

    def test_portable_needs_no_library(self):
        for p in (self.lib.search("40x40x3")[0], self.lib.search("ipe 120")[0]):
            q = json.loads(json.dumps(P.portable(p)))
            self.assertEqual(P.area(q), P.area(p))


class Workshop(Case):
    def test_bars_by_shop(self):
        s = Shops(self.t.name)
        a, b = s.add("Taller A"), s.add("Taller B")
        s.set_bar(a["id"], "shs/40×40×3", 6000)
        s.set_bar(a["id"], "ipe/IPE120", 12000)
        s.set_kerf(a["id"], 2.5)
        s.save(a["id"], "Acero", 2, {})                        # lo de la chapa no se lleva por delante las barras
        s = Shops(self.t.name)
        self.assertEqual(s.bars(a["id"]), {"shs/40×40×3": 6000, "ipe/IPE120": 12000})
        self.assertEqual((s.bars(b["id"]), s.kerf(a["id"]), s.kerf(b["id"])), ({}, 2.5, None))
        s.set_bar(a["id"], "ipe/IPE120", None)
        self.assertEqual(list(s.bars(a["id"])), ["shs/40×40×3"])
        for bad in (0, -5, 1e9):
            with self.assertRaises(ValueError):
                s.set_bar(a["id"], "x", bad)


if __name__ == "__main__":
    unittest.main()
