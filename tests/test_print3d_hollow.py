"""Impresión 3D · vaciar, reforzar por dentro y agujeros de salida."""
import aislar

aislar.activate(temp=True)

import unittest

import numpy as np

from print3d import check as C
from print3d import hollow as H
from print3d import layers as L
from sculpt import mesh as M
from tests.test_print3d_check import box, together
from tests.test_sculpt_remesh import torus


class TestDistancia(unittest.TestCase):
    def test_como_a_mano(self):
        a = np.random.default_rng(2).random((12, 11, 10)) > 0.03
        out = np.argwhere(~a)
        want = np.array([[[np.sqrt(((out - (x, y, z)) ** 2).sum(axis=1).min()) for z in range(10)] for y in range(11)] for x in range(12)])
        self.assertLess(np.abs(H.depth(a, 2.0, 40) - want * 2).max(), 1e-4)


class TestVaciar(unittest.TestCase):
    def good(self, r):
        self.assertTrue(M.closed(r["tri"]))
        self.assertEqual(len(C.cuts(r["pos"], r["tri"])), 0)
        self.assertTrue(r["ok"], r["notes"])
        self.assertEqual(r["trapped"], [])
        self.assertAlmostEqual(r["volume"], M.volume(r["pos"], r["tri"]))

    def test_un_cubo(self):
        p, t = box((0, 0, 0), (24, 24, 24))
        was = p.copy(), t.copy()
        r = H.make(p, t, {"wall_mm": 2, "hole_mm": 3})
        self.good(r)
        self.assertTrue(np.array_equal(p, was[0]) and np.array_equal(t, was[1]), "la original no cambia")
        self.assertAlmostEqual(r["wall"], 2, delta=0.02)
        self.assertEqual((r["rooms"], len(r["holes"]), M.genus_holes(r["tri"])), (1, 2, 1))
        solid = 24 ** 3 - 20 ** 3
        self.assertAlmostEqual(r["volume"], solid - 2 * 2 * np.pi * 1.5 ** 2, delta=0.02 * solid)
        self.assertAlmostEqual(r["saved"], 24 ** 3 - r["volume"])
        for h in r["holes"]:
            self.assertAlmostEqual(h["long"], 2, delta=0.02)
        self.assertLess(r["holes"][0]["at"][2], 6)
        self.assertGreater(r["holes"][0]["at"][2], 1.5, "no contra la plataforma")
        self.assertGreater(r["holes"][1]["at"][2], 15)

    def test_aligerado_es_el_mismo(self):
        m = torus(48, 24, 16, 7)
        a, b = (H.make(m["pos"], m["tri"], {"wall_mm": 1.5, "hole_mm": 2, "light": x}) for x in (False, True))
        self.good(b)
        self.assertLess(len(b["tri"]), 0.5 * len(a["tri"]))
        self.assertGreater(b["wall"], 1.46)
        self.assertAlmostEqual(b["volume"] / a["volume"], 1, delta=0.005)

    def test_una_rosca_con_cada_refuerzo(self):
        m = torus(48, 24, 16, 7)
        none = H.make(m["pos"], m["tri"], {"wall_mm": 1.5, "hole_mm": 2})
        self.good(none)
        for kind in H.KINDS:
            with self.subTest(kind):
                r = H.make(m["pos"], m["tri"], {"wall_mm": 1.5, "hole_mm": 2, "brace": {"kind": kind, "cell_mm": 8, "thick_mm": 1.5}})
                self.good(r)
                self.assertGreater(r["wall"], 1.4)
                self.assertGreater(r["volume"], none["volume"] * 1.01)
                self.assertLess(r["volume"], M.volume(m["pos"], m["tri"]) * 0.8)

    def test_dos_huecos_y_cada_uno_con_su_salida(self):
        """Un cuerpo estrecho por la cintura: el hueco se parte en dos."""
        z = [(0, 0), (12, 0), (16, 4.5), (20, 0), (32, 0)]
        ring = [np.array([[s, s, h], [12 - s, s, h], [12 - s, 12 - s, h], [s, 12 - s, h]], float) for h, s in z]
        q, f = np.vstack(ring), [[0, 2, 1], [0, 3, 2]]
        for k in range(len(z) - 1):
            for i in range(4):
                a, b = 4 * k + i, 4 * k + (i + 1) % 4
                f += [[a, b, b + 4], [a, b + 4, a + 4]]
        e = 4 * (len(z) - 1)
        f = np.array(f + [[e, e + 1, e + 2], [e, e + 2, e + 3]])
        self.assertGreater(M.volume(q, f), 0)
        r = H.make(q, f, {"wall_mm": 1.5, "hole_mm": 2})
        self.good(r)
        self.assertEqual((r["rooms"], len(r["holes"])), (2, 4))

    def test_sin_agujeros_se_dice(self):
        r = H.make(*box((0, 0, 0), (20, 20, 20)), {"wall_mm": 2, "holes": []})
        self.assertFalse(r["ok"])
        self.assertIn("sin salida", " ".join(r["notes"]))
        self.assertAlmostEqual(r["trapped"][0]["mm3"], 16 ** 3, delta=0.1 * 16 ** 3)

    def test_un_solo_agujero_avisa(self):
        r = H.make(*box((0, 0, 0), (20, 20, 20)), {"wall_mm": 2, "holes": [{"at": [0, 10, 5], "d": 3}]})
        self.assertTrue(r["ok"])
        self.assertIn("un solo agujero", " ".join(r["notes"]))

    def test_lo_que_no_puede_ser(self):
        p, t = box((0, 0, 0), (20, 20, 20))
        for recipe in ({"wall_mm": 0, "hole_mm": 2}, {"wall_mm": 11, "hole_mm": 2}, {"wall_mm": 2}, {"wall_mm": 2, "hole_mm": 2, "brace": {"kind": "panal"}},
                       {"wall_mm": 2, "hole_mm": 2, "brace": {"kind": "columns", "cell_mm": 3, "thick_mm": 2}}):
            with self.subTest(recipe), self.assertRaises(ValueError):
                H.make(p, t, recipe)
        with self.assertRaises(ValueError):
            H.hollow(p, t[1:], 2)


class TestAgujero(unittest.TestCase):
    def setUp(self):
        self.m = together(box((0, 0, 0), (20, 20, 20)), box((2, 2, 2), (18, 18, 18), True))

    def test_exacto(self):
        p, t, far = H.drill(*self.m, [0, 9, 7], 4)
        self.assertTrue(M.closed(t))
        self.assertAlmostEqual(far, 2)
        area = H.SIDES * 4 * np.tan(np.pi / H.SIDES)      # el polígono de fuera del círculo: nunca más estrecho de lo pedido
        self.assertAlmostEqual(M.volume(p, t), 8000 - 4096 - 2 * area, places=5)
        self.assertEqual(len(C.cuts(p, t)), 0)

    def test_en_diagonal(self):
        p, t, far = H.drill(*self.m, [0, 9, 7], 2, w=[1, 0, 1])
        self.assertTrue(M.closed(t))
        self.assertAlmostEqual(far, 2 * 2 ** 0.5)
        self.assertEqual(len(C.cuts(p, t)), 0)

    def test_donde_no_cabe(self):
        for at, d in (([0, 0.5, 10], 3), ([0, 3, 10], 4), ([50, 50, 50], 3)):
            with self.subTest(at), self.assertRaises(H.NoRoom):
                H.drill(*self.m, at, d)
        with self.assertRaises(H.NoRoom):
            H.drill(*self.m, [0, 10, 10], 3, longest=1)

    def test_despues_no_queda_atrapada(self):
        self.assertEqual(len(L.look(L.grid(*self.m, 0.4))["trapped"]), 1)
        p, t, _far = H.drill(*self.m, [0, 9, 7], 4)
        self.assertEqual(L.look(L.grid(p, t, 0.4))["trapped"], [])


if __name__ == "__main__":
    unittest.main()
