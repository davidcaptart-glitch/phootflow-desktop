"""Impresión 3D · postura, bandejas, fichas, material, tiempo y coste."""
import aislar

aislar.activate(temp=True)

import json
import os
import tempfile
import unittest

import numpy as np

from print3d import cards as K
from print3d import estimate as E
from print3d import orient as O
from print3d import plate as PL
from sculpt import mesh as M
from tests.test_print3d_check import box, cup, together

PR = {"kind": "filament", "x_mm": 130, "y_mm": 100, "z_mm": 100, "margin_mm": 5, "overhang_deg": 45}


def near(items, pieces, gap):
    """Las que van más juntas de `gap`, por su forma."""
    from print3d import clash as CL
    by = {x["id"]: (x["size"], CL.Solid(*box((0, 0, 0), x["size"]))) for x in pieces}
    got = CL.look([dict(zip(("rot", "at"), PL.pose(o, by[o["id"]][0])), key=(o["id"], o["copy"]), solid=by[o["id"]][1]) for o in items], gap)
    return [(c["a"], c["b"]) for c in got["clash"] + got["close"]]


def turned(seed=3):
    r = np.linalg.qr(np.random.default_rng(seed).normal(size=(3, 3)))[0]
    return r * np.sign(np.linalg.det(r))


class TestPostura(unittest.TestCase):
    def test_una_mesa_se_pone_patas_arriba(self):
        m = together(box((8, 8, 0), (12, 12, 20)), box((0, 0, 20), (30, 20, 23)))
        for r in (np.eye(3), turned()):                   # venga como venga
            got = O.propose(m[0] @ r.T, m[1], PR)
            best = got[0]
            self.assertIn("menos soportes", best["why"])
            self.assertAlmostEqual(best["facts"]["support_cm3"], 0, delta=0.05)    # lo que tapa cada pata
            self.assertAlmostEqual(best["facts"]["base_mm2"], 600, delta=6)
            self.assertTrue(np.allclose(best["turn"] @ best["turn"].T, np.eye(3)))
            self.assertAlmostEqual(np.linalg.det(best["turn"]), 1)
            self.assertAlmostEqual(min(x["facts"]["height"] for x in got), 20, delta=0.3)
            self.assertFalse(best["facts"]["guessed"])

    def test_dos_posturas_casi_iguales_son_una(self):
        p, t = cup()
        p = p @ turned().T
        try:
            O.ALIKE, near = 1.1, O.ALIKE                  # como si cada una fuera distinta
            before = O.propose(p, t, {"kind": "resin"})
        finally:
            O.ALIKE = near
        got = O.propose(p, t, {"kind": "resin"})
        self.assertLessEqual(len(got), len(before))
        self.assertEqual(sorted(sum((x["why"] for x in got), [])), sorted(sum((x["why"] for x in before), [])))     # ninguna razón se pierde
        for i, a in enumerate(got):
            for b in got[i + 1:]:
                self.assertTrue(a["turn"][2] @ b["turn"][2] <= near or abs(a["facts"]["height"] - b["facts"]["height"]) > 0.02 * min(a["facts"]["height"], b["facts"]["height"]))

    def test_la_cara_que_se_ve(self):
        p, t = cup()
        r = O.propose(p, t, PR, show=(0, 0, 1))
        look = next(x for x in r if "mejor cara a la vista" in x["why"])
        self.assertAlmostEqual(look["facts"]["marked_mm2"], 0)
        self.assertNotIn("mejor cara a la vista", sum((x["why"] for x in O.propose(p, t, PR)), []))

    def test_solo_lo_que_cabe(self):
        p, t = box((0, 0, 0), (10, 10, 95))
        for x in O.propose(p, t, {**PR, "z_mm": 50}):
            self.assertLessEqual(x["facts"]["height"], 50)
        self.assertEqual(O.propose(p, t, {**PR, "z_mm": 50, "x_mm": 60, "y_mm": 60}), [])

    def test_en_resina_dice_islas_ventosas_y_la_capa_mayor(self):
        p, t = cup()
        r = O.propose(p, t, {"kind": "resin"})
        self.assertTrue(all({"islands", "cups", "most_mm2"} <= set(x["facts"]) for x in r))
        self.assertTrue(all(x["facts"]["guessed"] for x in r))
        self.assertGreaterEqual(max(x["facts"]["most_mm2"] for x in r), 300)


class TestBandejas(unittest.TestCase):
    def test_en_varias_y_sin_tocarse(self):
        pieces = [{"id": "a", "size": [40, 30, 12], "qty": 14}, {"id": "b", "size": [20, 20, 50], "qty": 3}]
        r = PL.arrange(pieces, PR, 4)
        self.assertEqual(sorted((i["id"], i["copy"]) for x in r["trays"] for i in x["items"]), [("a", k) for k in range(14)] + [("b", k) for k in range(3)])
        self.assertGreater(len(r["trays"]), 1)
        self.assertIn("Propuesta", r["text"])
        for x in r["trays"]:
            self.assertEqual((PL.outside(x["items"], pieces, PR), near(x["items"], pieces, 4)), ([], []))
            self.assertLessEqual(x["used"], 1)

    def test_lo_que_no_cabe_se_dice(self):
        r = PL.arrange([{"id": "a", "size": [200, 5, 5]}, {"id": "b", "size": [5, 5, 101]}, {"id": "c", "size": [85, 115, 5]},
                        {"id": "d", "size": [85, 115, 5], "turn": False}], PR, 4)
        self.assertEqual({x["id"]: x["why"] for x in r["left"]}, {"a": "No cabe en la cama", "b": "Es más alta que la impresora", "d": "No cabe en la cama"})
        self.assertTrue(r["trays"][0]["items"][0]["turned"])

    def test_el_candado(self):
        keep = [{"id": "a", "copy": 1, "x": 50.0, "y": 40.0, "tray": 0}]
        pieces = [{"id": "a", "size": [40, 30, 12], "qty": 5}]
        r = PL.arrange(pieces, PR, 4, keep)
        items = [i for x in r["trays"] for i in x["items"]]
        self.assertEqual(len({i["copy"] for i in items}), 5)
        self.assertEqual([(i["x"], i["y"]) for i in items if i["locked"]], [(50.0, 40.0)])
        for x in r["trays"]:
            self.assertEqual(near(x["items"], pieces, 4), [])

    def test_movida_a_mano(self):
        pieces = [{"id": "a", "size": [40, 30, 12]}]
        items = [{"id": "a", "copy": 0, "x": 5, "y": 5}, {"id": "a", "copy": 1, "x": 47, "y": 5}, {"id": "a", "copy": 2, "x": 100, "y": 60}]
        self.assertEqual((near(items, pieces, 4), PL.outside(items, pieces, PR)), ([(("a", 0), ("a", 1))], [("a", 2)]))
        self.assertEqual(PL.outside([{**items[0], "z": 88.5}], pieces, PR), [("a", 0)])           # 12 mm subida a 88,5 pasa de 100

    def test_girada_como_se_quiera(self):
        p, _t = box((0, 0, 0), (40, 30, 12))
        r = turned()
        o = {"x": 7.0, "y": 9.0, "z": 3.0, **PL.turned_box(p, r)}
        m, d = PL.pose(o, [40, 30, 12])
        q = p @ m.T + d
        np.testing.assert_allclose(q.min(axis=0), [7, 9, 3], atol=1e-9)
        np.testing.assert_allclose(np.ptp(q, axis=0), PL.extent(o, None))
        q = p @ PL.pose({"x": 7, "y": 9, "turned": True}, [40, 30, 12])[0].T + PL.pose({"x": 7, "y": 9, "turned": True}, [40, 30, 12])[1]
        np.testing.assert_allclose((q.min(axis=0), q.max(axis=0)), ([7, 9, 0], [37, 49, 12]))

    def test_sin_medidas_no_se_inventan(self):
        with self.assertRaises(ValueError):
            PL.arrange([], {"kind": "resin"}, 4)


class TestFichas(unittest.TestCase):
    def test_lo_que_falta_queda_vacio(self):
        c = K.printer({"name": "La mía", "kind": "resin", "x_mm": "143,4", "y_mm": -3, "z_mm": "nan", "extra": 1})
        self.assertEqual((c["x_mm"], c["y_mm"], c["z_mm"], c["extra"]), (143.4, None, None, 1))
        self.assertEqual(len(K.missing(c)), 4)
        self.assertEqual(K.missing(K.material({"kind": "filament", "density": 1.2, "price": 20, "min_wall_mm": 1})), ["si el precio es por kilo o por litro"])

    def test_los_de_empezar_llevan_fuente_y_ningun_precio(self):
        s = {x["name"]: x for x in K.starters()}
        self.assertAlmostEqual(s["PLA"]["density"], 1.24)
        self.assertTrue(all(x["source"] and "price" not in x for x in s.values()))

    def test_guardar_apartar_y_danada(self):
        with tempfile.TemporaryDirectory() as d:
            lib = K.Library(d, "printer")
            a = lib.save({"name": "Una", "kind": "resin"})
            self.assertEqual(lib.get(a["id"])["name"], "Una")
            with open(os.path.join(lib.dir, "mala.json"), "w") as f:
                f.write("{")
            self.assertEqual(len(lib.all()), 1)
            self.assertTrue(os.path.isfile(os.path.join(lib.dir, "mala.dañado")))
            self.assertFalse(lib.delete("../x"))
            self.assertTrue(lib.delete(a["id"]))
            self.assertEqual((lib.all(), len(os.listdir(os.path.join(lib.dir, "eliminados")))), ([], 1))
            self.assertEqual(K.Library(d, "material").all(), [])


class TestCoste(unittest.TestCase):
    PRINT = {"kind": "resin", "layer_mm": 0.05, "lift_s": 6, "watts": 50, "hour_price": 1}
    MAT = {"kind": "resin", "density": 1.1, "price": 30, "per": "kg", "exposure_s": 2, "bottom_exposure_s": 30, "bottom_layers": 5}

    def test_el_cubo_de_referencia(self):
        """50 mm en PLA, 1,2 mm de piel: 155 g macizo, 41,3 g al 15 % y 34,6 g al 10 %."""
        p, t = box((0, 0, 0), (50, 50, 50))
        for infill, want in ((1, 155), (0.15, 41.32), (0.10, 34.63)):
            self.assertAlmostEqual(E.plastic(p, t, 1.2, infill) / 1000 * 1.24, want, delta=want * 0.01)
        self.assertAlmostEqual(E.plastic(p, t, 30, 0.1), M.volume(p, t))

    def test_otros_rellenos(self):
        p, t = box((0, 0, 0), (30, 30, 30))
        r = E.fills(p, t, 0.4, {"walls": 3, "infill": 0.2}, 1.24)
        self.assertEqual([x["mm3"] for x in r], sorted(x["mm3"] for x in r))
        self.assertEqual([(x["walls"], x["infill"], x["saved"]) for x in r if x["now"]], [(3, 0.2, 0.0)])
        self.assertAlmostEqual(r[0]["mm3"], 27_000 - 28.4 ** 3 * 0.95, delta=120)
        self.assertGreater(r[0]["saved"], 0.4)
        self.assertIsNone(E.fills(p, t, 0.4, {"walls": 5, "infill": 0.5})[-1]["grams"])

    def test_resina_con_todo(self):
        r = E.cost([{"mm3": 20_000, "height": 50, "qty": 2}], self.PRINT, self.MAT, {"waste_pct": 10, "kwh_price": 0.2, "work_min": 30, "work_price": 20, "fail_pct": 10})
        self.assertEqual((r["layers"], r["missing"], r["partial"]), (2000, [], False))
        self.assertEqual(r["seconds"], 2 * (5 * 30 + 995 * 2 + 1000 * 6))
        h = r["seconds"] / 3600
        self.assertAlmostEqual(r["grams"], 48.4)
        made = 0.0484 * 30 + h + h * 0.05 * 0.2
        self.assertAlmostEqual(r["total"], made * 1.1 + 10)
        self.assertAlmostEqual(r["total"], sum(x["value"] for x in r["lines"]))

    def test_lo_que_falta_se_nombra_y_no_se_suma(self):
        r = E.cost([{"mm3": 20_000, "height": 50}], {**self.PRINT, "lift_s": None}, {**self.MAT, "density": None})
        self.assertTrue(r["partial"])
        self.assertEqual((r["grams"], r["seconds"], r["total"], r["lines"]), (None, None, None, []))
        self.assertIn(K.NAMES["density"], r["missing"])
        self.assertIn(K.NAMES["lift_s"], r["missing"])
        self.assertIn("el tiempo de impresión", r["missing"])

    def test_por_litro_no_hace_falta_la_densidad(self):
        r = E.cost([{"mm3": 100_000, "height": 50}], self.PRINT, {**self.MAT, "density": None, "per": "l"})
        self.assertAlmostEqual(r["lines"][0]["value"], 3)

    def test_filamento_no_inventa_el_tiempo(self):
        pr, mt = {"kind": "filament", "hour_price": 2}, {"density": 1.24, "price": 20, "per": "kg"}
        r = E.cost([{"mm3": 33_000, "height": 50}], pr, mt)
        self.assertIsNone(r["seconds"])
        self.assertIn("laminador", " ".join(r["notes"]))
        self.assertEqual([x["what"] for x in r["lines"]], ["Material"])
        r = E.cost([{"mm3": 33_000, "height": 50}], pr, mt, {"hours": 3})
        self.assertAlmostEqual(r["total"], 33 * 1.24 / 1000 * 20 + 6)
        json.dumps(r)


if __name__ == "__main__":
    unittest.main()
