"""ENGINEERING: los datos de un caso. Nada se inventa, y lo que no está confirmado no se usa."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engineering import case as C  # noqa: E402


def full():
    c = {**C.new(), "part": "p1", "holds": [{"face": "a"}], "forces": [{"face": "b", "n": [0, -400, 0]}]}
    for k, v in (("young", 69000), ("poisson", .33), ("limit", 240)):
        c = C.put(c, "material", k, v, "Ficha del fabricante", True)
    return c


class Case(unittest.TestCase):
    def test_nothing_is_invented(self):
        c = C.new()
        self.assertEqual(len(C.missing(c)), 6)
        for g, t in (("material", C.MATERIAL), ("entorno", C.ENTORNO)):
            self.assertTrue(all(c[g]["values"][k]["v"] is None and C.value(c, g, k) is None for k in t))
        self.assertEqual(C.missing(full()), [])

    def test_only_what_is_confirmed_counts(self):
        c = C.put(full(), "material", "young", 70000, "Ficha del fabricante")
        self.assertIsNone(C.value(c, "material", "young"))                           # al cambiarlo hay que confirmarlo otra vez
        self.assertEqual(C.missing(c), ["la rigidez del material"])
        self.assertFalse(C.put(c, "material", "young", 70000, "", True)["material"]["values"]["young"]["ok"])      # sin decir de dónde sale, tampoco
        self.assertIn("un Poisson entre 0 y 0,5", C.missing(C.put(full(), "material", "poisson", .5, "x", True)))
        self.assertIn("una rigidez mayor que cero", C.missing(C.put(full(), "material", "young", 0, "x", True)))

    def test_the_place_has_its_room_and_says_it_is_not_used(self):
        c = full()
        self.assertEqual(C.unused(c), [])
        c["entorno"].update(place="exterior", zone="Burgos")
        self.assertEqual(C.unused(c), ["Este cálculo no tiene en cuenta dónde va a estar."])
        c = C.put(c, "entorno", "t_max", 45, "Lo ha escrito la persona", True)
        self.assertEqual((C.value(c, "entorno", "t_max"), c["entorno"]["values"]["t_max"]["unit"], c["entorno"]["zone"]), (45, "°C", "Burgos"))
        self.assertEqual(C.unused(c), ["Este cálculo no tiene en cuenta la temperatura más alta."])
        self.assertEqual(C.missing(c), [])

    def test_the_treatment_changes_the_limit(self):
        c = C.choose(full(), "Aluminio 6061", "T6")
        self.assertEqual(len(C.missing(c)), 3)                                        # lo confirmado era de otro material
        c = C.put(c, "material", "limit", 240, "Ficha del fabricante", True)
        self.assertEqual(C.value(C.choose(c, "Aluminio 6061", " T6"), "material", "limit"), 240)
        self.assertIsNone(C.value(C.choose(c, "Aluminio 6061", "O"), "material", "limit"))

    def test_the_finish_never_adds_strength(self):
        c = full()
        was = c["material"]
        c["finish"].update(kind="pintura", color="#101010", look="render:mate")
        c = C.put(c, "finish", "thickness", 80, "Lo ha escrito la persona", True)
        self.assertEqual((C.value(c, "finish", "thickness"), c["finish"]["look"]), (80, "render:mate"))
        self.assertEqual(c["material"], was)
        self.assertEqual(C.missing(c), [])
        self.assertIn("no suma resistencia", C.unused(c)[0])

    def test_the_worst_cases_together(self):
        c = full()
        c["entorno"]["combos"] = [{"on": True, "with": ["snow", "t_min"], "x": 1}, {"on": "sí", "with": "nada"}, 3]
        self.assertEqual(C.clean(c)["entorno"]["combos"], [{"on": True, "with": ["snow", "t_min"], "x": 1}, {"on": False, "with": []}])
        self.assertEqual(C.new()["entorno"]["combos"], [])

    def test_keeps_what_it_does_not_know_and_survives_rubbish(self):
        c = full()
        c["nuevo"], c["entorno"]["values"]["uv"], c["entorno"]["values"]["wind"]["nota"], c["v"] = 1, {"v": 3}, "z", 9
        again = C.clean(json.loads(json.dumps(c)))
        self.assertEqual(again, c)
        self.assertEqual(C.clean(again), again)
        for bad in (None, 3, [], {"material": 1, "entorno": [], "holds": 2, "forces": [1], "v": "x"}, {"entorno": {"place": "luna", "values": {"wind": {"v": float("nan"), "ok": True}}}}):
            self.assertEqual(len(C.missing(C.clean(bad))), 6)


if __name__ == "__main__":
    unittest.main()
