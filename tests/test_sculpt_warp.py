"""SCULPT: doblar y retorcer por donde se toca."""
import math
import unittest

import numpy as np

from sculpt import doc as D
from sculpt import mesh as M
from sculpt import shapes as SH
from sculpt import tube as TB
from sculpt import warp as WP
from tests.test_sculpt_view import Base


def rod(n=8000):
    m = SH.shape("capsule", 60, n)
    d = D.Model(D.new_doc())
    pid = d.add_models({"layers": [{"name": "Brazo", "color": "#C8C8C8", "mesh": m, "tex": None}]})[0]
    return d, pid


class Cuentas(unittest.TestCase):
    def test_un_lado_quieto_y_el_otro_de_una_pieza(self):
        d, pid = rod()
        p = d.mesh(pid)["pos"].copy()
        w = {**WP.start(p, "bend", [0, 5, 15]), "zone": 20.0, "angle": 40.0}
        self.assertEqual((w["axis"], w["to"], w["flip"]), (1, 0, False))
        q = WP.warp(p, w)
        still, far = p[:, 1] < -5, p[:, 1] > 15
        np.testing.assert_allclose(q[still], p[still], atol=1e-9)
        a, b = p[far][:50], q[far][:50]                                                            # lo de arriba, rígido y girado 40°
        np.testing.assert_allclose(np.linalg.norm(b - b[0], axis=1), np.linalg.norm(a - a[0], axis=1), atol=1e-9)
        up = WP.warp(np.array([[0, 20.0, 0], [0, 25, 0]]), w)
        self.assertAlmostEqual(math.degrees(math.atan2(*(up[1] - up[0])[:2])), 40, delta=1e-6)
        t = d.mesh(pid)["tri"]
        self.assertAlmostEqual(M.volume(q, t) / M.volume(p, t), 1, delta=0.01)
        self.assertEqual(len(M.self_cuts(q, t)), 0)
        np.testing.assert_allclose(WP.warp(p, {**w, "angle": 0.0}), p, atol=1e-9)

    def test_se_mueve_el_otro_lado(self):
        d, pid = rod()
        p = d.mesh(pid)["pos"].copy()
        w = WP.start(p, "bend", [0, -10, 15])
        self.assertTrue(w["flip"] is True)
        q = WP.warp(p, {**w, "zone": 10.0, "angle": 30.0})
        np.testing.assert_allclose(q[p[:, 1] > 0], p[p[:, 1] > 0], atol=1e-9)

    def test_avisa_si_no_cabe(self):
        d, pid = rod()
        p = d.mesh(pid)["pos"]
        w = WP.start(p, "bend", [0, 0, 15])
        self.assertFalse(WP.tight(p, {**w, "angle": 60}))
        self.assertTrue(WP.tight(p, {**w, "angle": 170}))

    def test_retorcer_gira_un_extremo(self):
        d, pid = rod()
        p = d.mesh(pid)["pos"].copy()
        w = {**WP.start(p, "twist"), "angle": 90.0}
        a = WP.warp(np.array([[10.0, 30, 0], [10, -30, 0], [10, 0, 0]]), {**w, "at": [0, 0, 0], "flip": False})
        np.testing.assert_allclose(a, [[0, 30, -10], [10, -30, 0], [math.sqrt(50), 0, -math.sqrt(50)]], atol=1e-9)

    def test_la_mascara_se_queda_quieta(self):
        d, pid = rod()
        m = d.mesh(pid)
        m["mask"][m["pos"][:, 1] > 20] = 1
        p = m["pos"].copy()
        WP.apply(d, [pid], {**WP.start(p, "bend", [0, 0, 15]), "angle": 40.0})
        np.testing.assert_allclose(d.mesh(pid)["pos"][p[:, 1] > 20], p[p[:, 1] > 20])

    def test_una_cuerda_sigue_siendo_cuerda(self):
        d = D.Model(D.new_doc())
        d.doc["detail"] = 1.0
        y = np.linspace(-30, 30, 40)
        pid = d.add_curves([TB.curve("rope", np.column_stack([0 * y, y, 0 * y]), np.tile([0.0, 0, 1], (40, 1)), None, 6.0)], "Cuerda")
        p = d.mesh(pid)["pos"].copy()
        WP.apply(d, [pid], {**WP.start(p, "bend", [0, 0, 3]), "zone": 20.0, "angle": 60.0})
        bent = d.mesh(pid)["pos"].copy()
        d.recurve(pid, tip=1.0)
        np.testing.assert_allclose(np.ptp(d.mesh(pid)["pos"], axis=0), np.ptp(bent, axis=0), atol=0.5)


class Ventana(Base):
    def setUp(self):
        w = self.w
        w.set_brush("")
        w.new_doc()
        self.wait()
        w.add_basic("capsule")
        self.wait()

    def turn(self, at, px):
        v = self.w.viewer
        a = self.px(at)
        self.assertTrue(v.begin(a.x(), a.y()))
        for k in (0.3, 0.7, 1):
            v.drag(a.x() + px * k, a.y())
            self.wait(120)
        v.finish()
        self.wait(200)

    def test_doblar_es_un_solo_paso(self):
        w = self.w
        w.set_brush("bend")
        self.assertTrue(w.ui.warp.angle.isHidden())
        was, n = w.model.mesh(w.sel)["pos"].copy(), len(w.history.done)
        self.turn((0, 5, 14.9), 100)
        self.assertEqual((len(w.history.done) - n, self.names()[-1]), (1, "Doblar"))
        self.assertGreater(abs(w.bend["w"]["angle"]), 30)
        self.assertEqual(w.bend["w"]["angle"] % 5, 0)
        self.assertEqual(w.ui.warp.angle.value(), w.bend["w"]["angle"])
        w.warp_to(angle=90.0)
        self.wait(300)
        w.warp_to(zone=30.0)
        self.wait(300)
        self.assertEqual(len(w.history.done) - n, 1)
        want = WP.warp(was, {**w.bend["w"]})
        np.testing.assert_allclose(w.model.mesh(w.sel)["pos"], want, atol=1e-6)                    # desde como estaba, no sobre lo ya doblado
        w.undo()
        self.wait()
        self.assertIsNone(w.bend)
        np.testing.assert_allclose(w.model.mesh(w.sel)["pos"], was)

    def test_volver_a_cero_no_deja_paso(self):
        w = self.w
        w.set_brush("twist")
        n = len(w.history.done)
        self.turn((0, 5, 14.9), 60)
        self.assertEqual(len(w.history.done), n + 1)
        w.warp_to(angle=0.0)
        self.wait(300)
        self.assertEqual(len(w.history.done), n)

    def test_toda_la_figura_o_solo_la_parte(self):
        w = self.w
        w.add_basic("sphere")
        self.wait()
        ball = w.sel
        one = w.model.doc["parts"][0]["id"]
        w.set_brush("bend")
        w.warp_start(one, [0, 5, 15])
        self.assertEqual(w.bend["ids"], [one])
        w.set_bend_all(True)
        self.assertEqual(set(w.bend["ids"]), {one, ball})
        w.flip(one, "locked")
        self.wait()
        w.set_brush("bend")
        w.warp_start(ball, [0, 5, 15])
        self.assertEqual(w.bend["ids"], [ball])
        w.set_bend_all(False)
        w.set_brush("")
        self.assertIsNone(w.viewer.warp)


if __name__ == "__main__":
    unittest.main()
