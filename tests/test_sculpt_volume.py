"""SCULPT: de un contorno a una malla cerrada (docs/SCULPT_V1.md §2; criterio de silueta del §9.2)."""
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np

from sculpt import mesh as M
from sculpt import net as N
from sculpt import volume as V
from sculpt.outline import Outline
from tests.sculpt_drawing import circle

STAR = [[(50 if k % 2 == 0 else 22) * f(math.pi / 2 + k * math.pi / 5) for f in (math.cos, math.sin)] for k in range(10)]
TEE = [[0, 0], [10, 0], [10, 60], [40, 60], [40, 70], [-30, 70], [-30, 60], [0, 60]]


def make(rings, h=2.5, **recipe):
    o = Outline(rings)
    net = V.plan(o, h)
    return o, net, V.build(net, recipe)


class TestVolumen(unittest.TestCase):
    def good(self, o, m, holes=0, pieces=1, least=0.975):
        r = M.report(m["pos"], m["tri"])
        self.assertTrue(r["closed"], r)
        self.assertEqual((r["cuts"], r["holes"], r["pieces"]), (0, holes, pieces), r)
        self.assertGreater(r["volume"], 0)
        ref, q, org = o.mask()
        self.assertGreater(M.overlap(ref, M.silhouette(m["pos"], m["tri"], org, q, ref.shape[::-1])), least)
        return r

    def test_un_circulo_es_una_bola(self):
        o, _n, m = make([circle(50, n=360)])
        self.good(o, m)
        self.assertAlmostEqual(M.volume(m["pos"], m["tri"]) / (4 / 3 * math.pi * 50 ** 3), 1, delta=0.01)
        self.assertLess(np.abs(np.linalg.norm(m["pos"], axis=1) - 50).max(), 0.6)

    def test_formas_con_todas_las_recetas(self):
        for name, rings, holes in (("estrella", [STAR], 0), ("te", [TEE], 0), ("aro", [circle(50), circle(25)], 1),
                                   ("tres agujeros", [circle(50), circle(8, (-20, 10)), circle(8, (20, 10)), circle(5, (0, -25))], 3)):
            for inflate, back in ((1.0, 1.0), (0.4, 0.0), (0.0, 1.0)):
                with self.subTest(name, inflate=inflate):
                    o, _n, m = make(rings, inflate=inflate, thickness=20, back=back)
                    self.good(o, m, holes)
                    self.assertAlmostEqual(np.ptp(m["pos"][:, 2]), 20 if back else 10, delta=0.01)

    def test_dos_trozos_en_una_capa(self):
        o, _n, m = make([circle(10, (-20, 0)), circle(10, (20, 0))], 1.5)
        self.good(o, m, pieces=2)

    def test_lo_fino_se_afina_solo_y_lo_imposible_se_dice(self):
        thin = [[0, 0], [100, 0], [100, 1.5], [0, 1.5]]
        o, n, m = make([thin])
        self.assertLess(n["h"], 2.5)
        self.good(o, m)
        with self.assertRaises(N.TooThin):
            make([[[0, 0], [100, 0], [100, 0.05], [0, 0.05]]])

    def test_placa_plana_y_globo(self):
        for inflate, flat in ((0.0, True), (1.0, False)):
            _o, _n, m = make([[[0, 0], [100, 0], [100, 60], [0, 60]]], inflate=inflate, thickness=10)
            z = m["pos"][:, 2]
            self.assertEqual((z > 4.8).sum() > 0.25 * len(z), flat)

    def test_triangulos_que_se_pueden_esculpir(self):
        _o, _n, m = make([circle(50)], 2.0)
        e = M.edges(m["tri"])
        ln = np.linalg.norm(m["pos"][e[:, 0]] - m["pos"][e[:, 1]], axis=1)
        self.assertLess(np.percentile(ln, 99), 3 * np.median(ln))

    def test_igual_a_los_dos_lados(self):
        net = V.plan(Outline([circle(30, (7.0, 0))]), 2.0, axis=7.0)
        p = V.build(net, {})["pos"] - [7.0, 0, 0]
        d = np.array([np.abs(p - q * [-1, 1, 1]).max(axis=1).min() for q in p[::17]])
        self.assertLess(np.percentile(d, 95), 0.5 * net["h"])

    def test_recetas_imposibles(self):
        r = V.clean_recipe({"thickness": "x", "inflate": 7, "back": float("nan")})
        self.assertEqual(r, {"thickness": 0.0, "inflate": 1.0, "back": 1.0})
        for bad in ([], [[[0, 0], [1, 1]]], [[[0, 0], [1, 0], [2, 0]]]):
            with self.assertRaises(ValueError):
                Outline(bad)

    def test_un_dibujo_que_se_roza_a_si_mismo(self):
        """Una rendija de grosor casi cero y una punta que toca el otro lado: ni pegadas ni atravesadas."""
        slit = [[0, 0], [60, 0], [60, 40], [30.0001, 40], [30, 10], [29.9999, 40], [0, 40]]
        beak = [[0, 0], [60, 0], [60, 40], [30, 40], [30, 30], [10, 20.0001], [30, 15], [30, 20], [10.0, 20], [0, 40]]
        for rings in ([slit], [beak], [circle(10, (-10.0, 0)), circle(10, (10.0, 0))]):
            for inflate in (0.0, 1.0):
                _o, _n, m = make(rings, 1.5, inflate=inflate, thickness=12)
                self.assertTrue(M.closed(m["tri"]))
                self.assertEqual(len(M.self_cuts(m["pos"], m["tri"])), 0)

    def test_figuras_al_azar(self):
        from sculpt.source import union
        rng = np.random.default_rng(5)
        for i in range(8):
            rings = []
            for _ in range(3):
                k = int(rng.integers(3, 25))
                a, r = np.sort(rng.random(k)) * 2 * np.pi, rng.uniform(12, 50, k)
                q = np.column_stack([r * np.cos(a), r * np.sin(a)]) + rng.uniform(-30, 30, 2)
                rings = union(rings, [q])
            o = Outline(rings)
            net = V.plan(o, o.size / 40)
            m = V.build(net, {"inflate": float(rng.choice([0, 0.5, 1])), "thickness": 15})
            r = M.report(m["pos"], m["tri"])
            self.assertTrue(r["closed"] and not r["cuts"], (i, r))
            self.assertLess(net["lost"], 0.03)


class TestComprobaciones(unittest.TestCase):
    """Que las comprobaciones encuentran lo que tienen que encontrar."""

    def test_agujero_y_autocorte(self):
        _o, _n, m = make([circle(20)], 2.0)
        self.assertFalse(M.closed(m["tri"][1:]))
        p = m["pos"].copy()
        k = np.argsort(np.linalg.norm(p - [0, 0, 20], axis=1))[:12]
        p[k, 2] -= 60                                     # el frente, atravesando la espalda
        self.assertGreater(len(M.self_cuts(p, m["tri"])), 0)

    def test_lineas_que_se_cruzan(self):
        p = np.array([[0, 0], [10, 10], [0, 10], [10, 0], [20, 0], [30, 0.0]])
        self.assertEqual(M.line_cuts(p, np.array([[0, 1], [2, 3], [4, 5]])).tolist(), [0, 1])


if __name__ == "__main__":
    unittest.main()
