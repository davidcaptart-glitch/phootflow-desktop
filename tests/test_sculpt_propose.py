"""La profundidad propuesta, el avance que se puede cancelar y los cambios seguidos en un solo paso."""
import copy
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QGuiApplication  # noqa: E402

APP = QGuiApplication.instance() or QGuiApplication([])
from sculpt import brush as B  # noqa: E402
from sculpt import doc as D  # noqa: E402
from sculpt import progress as PG  # noqa: E402
from sculpt import propose as P  # noqa: E402
from tests import sculpt_drawing as SD  # noqa: E402


class TestPropuesta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.d = SD.model(cls.tmp.name)[1]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.m = D.Model(*D.from_drawing(self.d, "Brote"))
        self.id = {p["name"]: p["id"] for p in self.m.doc["parts"]}

    def test_no_cambia_nada_y_dice_por_que(self):
        antes = copy.deepcopy(self.m.doc)
        got = P.propose(self.m)
        self.assertEqual(self.m.doc, antes)
        self.assertEqual(set(got), set(self.id.values()))
        self.assertTrue(all(g["why"].endswith(".") and g["set"]["thickness"] > 0 for g in got.values()))

    def test_se_parece_mas_a_lo_puesto_a_mano_que_el_punto_de_partida(self):
        def error():
            return [abs(self.m.thickness(self.id[n]) - r["thickness"]) / r["thickness"] for n, r in SD.RECIPES.items()]
        antes = error()
        P.apply(self.m)
        ahora = error()
        self.assertLess(sum(ahora), 0.4 * sum(antes))
        self.assertGreater(sum(e < 0.35 for e in ahora), 11)

    def test_se_pone_en_las_partes(self):
        P.apply(self.m)
        bota = D.get(self.m.doc, self.id["Bota"])
        self.assertGreater(bota["depth"], 0)
        self.assertIn("pie", bota["why"])
        self.assertEqual(P.propose(D.Model(D.new_doc())), {})

    def test_eje(self):
        self.assertAlmostEqual(P.axis_of(self.m), 0.0, delta=0.01)

    def test_avance_y_cancelar(self):
        seen = []
        pid = self.id["Cuerpo"]
        with PG.watching(lambda v, n: seen.append((v, n))):
            self.m.mesh(pid)
        self.assertEqual({n for _v, n in seen}, {"Cuerpo"})
        self.assertTrue(all(0 <= v <= 1 for v, _n in seen))
        PG.tick(0.5)                                      # sin nadie mirando no hace nada

        def stop(v, _n):
            if v > 0.1:
                raise PG.Cancelled
        h = B.History(self.m)
        for q in self.m.doc["parts"]:
            self.m.mesh(q["id"])
        antes, malla = copy.deepcopy(self.m.doc), self.m.mesh(pid)["pos"].copy()
        with self.assertRaises(PG.Cancelled), PG.watching(stop):
            h.change(pid, thickness=33.0)
        self.assertEqual(self.m.doc, antes)
        self.assertTrue((self.m.mesh(pid)["pos"] == malla).all())
        self.assertFalse(h.done)

    def test_un_arrastre_es_un_paso(self):
        P.apply(self.m)
        for q in self.m.doc["parts"]:
            self.m.mesh(q["id"])
        h, pid = B.History(self.m), self.id["Oreja"]
        antes, malla = h.begin(), self.m.mesh(pid)["pos"].copy()
        for t in (9, 10, 11):
            self.m.change(pid, thickness=t)
        h.commit("Grosor", antes)
        h.commit("Nada", h.begin())
        self.assertEqual([s["name"] for s in h.done], ["Grosor"])
        self.assertEqual(h.undo(), "Grosor")
        self.assertTrue((self.m.mesh(pid)["pos"] == malla).all())
        h.redo()
        self.assertEqual(self.m.thickness(pid), 11)


if __name__ == "__main__":
    unittest.main()
