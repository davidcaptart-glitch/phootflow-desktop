"""La tabla de roscas contra las fórmulas de sus normas y contra medidas publicadas."""
import unittest

from forms import threads as T


class TestRoscas(unittest.TestCase):
    def test_medidas_publicadas(self):
        for k, s, p, minor in (("M", "M6", 1, 4.917), ("M", "M10", 1.5, 8.376), ("M", "M45", 4.5, 40.129),
                               ("MF", "M12", 1.25, 10.647), ("MF", "M39", 3, 35.752), ("Tr", "Tr 16", 4, 12)):
            self.assertAlmostEqual(T.find(k, s, p)["minor"], minor, delta=.0011, msg=s)
        self.assertEqual(T.find("Tr", "Tr 40", 7)["major"], 41)
        self.assertEqual(T.find("Tr", "Tr 8")["major"], 8.3)

    def test_tubo_cuadra_con_su_formula(self):
        for n, _, _, minor, _ in T._G:
            self.assertAlmostEqual(T.find("G", f"G {n}")["minor"], minor, delta=.002, msg=n)

    def test_broca(self):
        """Nunca más estrecha que las crestas de la tuerca (menos 0,02 mm de redondeo) ni sin rosca que cortar."""
        for r in T.ROWS:
            depth = (r["d"] - r["drill"]) / (r["d"] - r["minor"])
            self.assertGreater(r["drill"], r["minor"] - .02, r["label"])
            self.assertGreater(depth, .6, r["label"])
            if r["kind"] in ("M", "MF"):
                self.assertAlmostEqual(r["drill"], r["d"] - r["pitch"], delta=.0501, msg=r["label"])

    def test_buscar(self):
        self.assertEqual(T.pitches("MF", "M8"), [1, .75])
        self.assertEqual(len({(r["kind"], r["size"], r["pitch"]) for r in T.ROWS}), len(T.ROWS))
        with self.assertRaises(ValueError):
            T.find("M", "M6", .9)

    def test_tornillos(self):
        for s, (hole, wide, deep, sink) in T.SCREWS.items():
            d = T.find("M", s)["d"]
            self.assertTrue(d < hole < wide and deep == d, s)
            self.assertAlmostEqual(sink, 2.24 * d, places=6)


if __name__ == "__main__":
    unittest.main()
