"""Grabar y relieve en el motor de FORMS (D-386, D-392)."""
import copy
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
from PySide6.QtWidgets import QApplication  # noqa: E402

import relief_art as RA  # noqa: E402
from forms import doc as D  # noqa: E402
from forms import engine as E  # noqa: E402
from forms import relief as RL  # noqa: E402
from tests import forms_parts as P  # noqa: E402
from tests.test_forms_combine import box, rod  # noqa: E402

APP = QApplication.instance() or QApplication([])


def square(w, h=None, hole=0.0):
    def r(a, b):
        return [[[-a, -b], [a, -b]], [[a, -b], [a, b]], [[a, b], [-a, b]], [[-a, b], [-a, -b]]]
    return [{"outer": r(w / 2, (h or w) / 2), "holes": [[s[::-1] for s in reversed(r(hole / 2, hole / 2))]] if hole else []}]


class Datos(unittest.TestCase):
    def test_lo_que_no_vale(self):
        ok = {"face": {}, "p": [0, 0, 0], "depth": 1, "shapes": square(4)}
        self.assertEqual(RL.resolve(ok, {})["depth"], 1)
        for k, v in (("depth", 0), ("depth", -1), ("face", None), ("shapes", []), ("way", "x"), ("p", [0, 0]), ("shapes", [{"outer": [[[0, 0], [1, 0]]], "holes": []}])):
            with self.assertRaises(ValueError, msg=k):
                RL.resolve({**ok, k: v}, {})

    def test_avisos_solo_con_minimos_del_taller(self):
        info = {"size": [126, 15], "face": [120, 60], "past": True, "holes": 2, "deep": True, "depth": 1.2, "left": 0.8}
        self.assertEqual([w["key"] for w in RL.warn(info, 0.3)], ["past", "holes"])
        w = RL.warn(info, 0.3, 0.8, 1.0)
        self.assertEqual([x["key"] for x in w], ["past", "holes", "thin"])
        w.append(RL.warn({**info, "past": False}, 0.3, 0.8, 1.0)[-1])
        self.assertIn("mide 126 mm de ancho y la cara, 120", w[0]["text"])
        self.assertLess(126 * w[0]["scale"], 120)
        self.assertEqual(w[3]["depth"], 1.0)


@unittest.skipUnless(P.HAS, P.WHY)
class Solido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()
        cls.addClassCleanup(cls.e.close)

    def put(self, d, at, shapes, body=None, **k):
        """(sin él, con él, su informe)."""
        a = P.call(self.e, d)
        f = min((f for f in a["topology"]["faces"] if f.get("ref")), key=lambda f: k.pop("_by", self.near(at))(f))
        fid = D.add(d, "relief", face=copy.deepcopy(f["ref"]), p=list(at), shapes=shapes, **{**RL.START, **k})
        b = P.call(self.e, d)
        return a, b, (b.get("reliefs") or {}).get(fid), fid

    @staticmethod
    def near(at):
        return lambda f: math.dist(f["center"], at) + 1e3 * abs(f["center"][2] - at[2])

    def plate(self, w=80, h=40, t=8):
        d = D.new_part()
        box(d, 0, 0, w, h, t)
        return d

    def test_hundido_y_en_relieve_en_un_plano(self):
        for deep, k in ((True, -1), (False, 1)):
            a, b, i, _ = self.put(self.plate(), (40, 20, 8), square(10, hole=4), deep=deep, depth=1.2)
            self.assertEqual(b["failed"], [])
            self.assertAlmostEqual(b["body"]["volume"] - a["body"]["volume"], k * 84 * 1.2, 5)
            self.assertEqual((i["past"], i["holes"], [round(x, 6) for x in i["size"]], [round(x, 6) for x in i["face"]]), (False, 0, [10, 10], [80, 40]))
        self.assertIsNone(i["left"])

    def test_queda_debajo(self):
        *_, i, _ = self.put(self.plate(t=2), (40, 20, 2), square(10), depth=1.2)
        self.assertAlmostEqual(i["left"], 0.8, 5)

    def test_centrado_movido_y_girado(self):
        *_, i, _ = self.put(self.plate(), (10, 5, 8), square(10, 4))
        self.assertLess(math.dist(i["frame"]["o"], (40, 20, 8)), 1e-6)
        *_, i, _ = self.put(self.plate(), (10, 5, 8), square(10, 4), move=[3, -2], angle=90)
        self.assertLess(math.dist(i["frame"]["o"], (43, 18, 8)), 1e-6)
        self.assertLess(math.dist(i["frame"]["x"], (0, 1, 0)), 1e-9)
        *_, i, _ = self.put(self.plate(), (10, 5, 8), square(4), center=False)
        self.assertLess(math.dist(i["frame"]["o"], (10, 5, 8)), 1e-6)

    def test_sigue_centrado_si_crece_la_pieza(self):
        d, *_ = P.plate()
        *_, fid = self.put(d, (30, 20, 8), square(6))
        D.set_param(d, "ancho", 100)
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertLess(math.dist(r["reliefs"][fid]["frame"]["o"], (50, 20, 8)), 1e-6)

    def test_no_cabe_y_pisa_un_agujero(self):
        *_, i, _ = self.put(self.plate(), (40, 20, 8), square(90, 10))
        self.assertTrue(i["past"])
        d = self.plate()
        rod(d, "XY", 3, 20, at=(52, 20), op="cut")
        *_, i, _ = self.put(d, (40, 20, 8), square(30, 10))
        self.assertEqual((i["holes"], i["past"]), (1, False))
        d = self.plate()
        rod(d, "XY", 1, 20, at=(40, 20), op="cut")                                     # entero dentro del dibujo
        self.assertEqual(self.put(d, (30, 20, 8), square(30, 10))[2]["holes"], 1)

    def test_rodear_los_agujeros(self):
        for deep, k in ((True, -1), (False, 1)):
            d = self.plate()
            rod(d, "XY", 3, 20, at=(40, 20), op="cut")
            a, b, i, fid = self.put(d, (30, 20, 8), square(30, 20), deep=deep, depth=1.2, around=1.0)
            self.assertEqual((b["failed"], i["holes"], i["around"], i["past"]), ([], 0, 1, False))
            self.assertAlmostEqual(b["body"]["volume"] - a["body"]["volume"], k * 1.2 * (600 - math.pi * 16), 4)
            if deep:
                self.assertAlmostEqual(i["left"], 6.8, 4)
        d = self.plate()
        rod(d, "XY", 6, 20, at=(40, 20), op="cut")
        self.assertIn("cae en los agujeros", self.put(d, (30, 20, 8), square(4), around=1.0)[1]["failed"][0]["message"])

    def test_pegado_a_un_borde(self):
        *_, i, _ = self.put(self.plate(), (10, 5, 8), square(10, 4), to=[-1, 1], gap=3)
        self.assertLess(math.dist(i["frame"]["o"], (8, 35, 8)), 1e-6)
        *_, i, _ = self.put(self.plate(), (10, 5, 8), square(10, 4), to=[1, 0], gap=3, angle=90)     # girado cuenta lo que ocupa
        self.assertLess(math.dist(i["frame"]["o"], (75, 20, 8)), 1e-6)

    def test_en_un_cilindro_por_fuera_y_por_dentro(self):
        d = D.new_part()
        rod(d, "XY", 40, 60)
        a, b, i, _ = self.put(d, (0, -40, 30), square(20, 10), deep=False, _by=lambda f: f["kind"] != "cylinder")
        self.assertEqual((b["failed"], i["kind"], i["way"]), ([], "cylinder", "wrap"))
        self.assertAlmostEqual(b["body"]["volume"] - a["body"]["volume"], 200 * (1 + 1 / 80), 3)
        self.assertAlmostEqual(i["face"][0], 80 * math.pi, 3)
        self.assertAlmostEqual(i["face"][1], 60, 5)
        self.assertGreater(i["frame"]["y"][2], 0.999)                                    # las letras, de pie
        d = D.new_part()
        rod(d, "XY", 12, 6)
        rod(d, "XY", 10, 30, op="cut")
        inner = lambda f: f["area"] if f["kind"] == "cylinder" else 1e9  # noqa: E731
        a, b, i, _ = self.put(d, (0, 10, 3), square(8, 3), depth=0.3, _by=inner)
        self.assertEqual(b["failed"], [])
        self.assertAlmostEqual(a["body"]["volume"] - b["body"]["volume"], 24 * 0.3 * (1 + 0.3 / 20), 3)
        self.assertAlmostEqual(i["left"], 1.7, 2)

    def test_da_la_vuelta_y_se_pisa(self):
        d = D.new_part()
        rod(d, "XY", 10, 30)
        *_, b, _, _ = self.put(d, (0, -10, 15), square(80, 5), _by=lambda f: f["kind"] != "cylinder")
        self.assertIn("se pisa", b["failed"][0]["message"])

    def test_letras_de_verdad(self):
        regs = RL.packed(RA.regions(RA.text("NORTE 8&g", 9)))
        for deep in (True, False):
            a, b, i, _ = self.put(self.plate(), (40, 20, 8), regs, deep=deep)
            self.assertEqual(b["failed"], [])
            self.assertAlmostEqual(abs(b["body"]["volume"] - a["body"]["volume"]), RA.area(regs), delta=0.1)

    def test_no_rompe_la_pieza(self):
        """Una O que atraviesa dejaría caer su centro."""
        _, b, _, fid = self.put(self.plate(t=2), (40, 20, 2), square(12, hole=8), depth=3)
        self.assertEqual([x["feature"] for x in b["failed"]], [fid])
        self.assertIn("trozos", b["failed"][0]["message"])
        self.assertEqual(b["failed"][0]["info"]["left"], 0)

    def test_dos_en_la_misma_cara(self):
        """El segundo encuentra su cara aunque el primero haya dejado una isla."""
        d = self.plate()
        self.put(d, (20, 20, 8), square(12, hole=8), center=False)
        a, b, _, _ = self.put(d, (60, 20, 8), square(6), center=False)
        self.assertEqual(b["failed"], [])
        self.assertAlmostEqual(a["body"]["volume"] - b["body"]["volume"], 36, 5)


if __name__ == "__main__":
    unittest.main()
