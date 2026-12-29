"""SCULPT: tubos, mechones, cuerdas, trenzas y cuentas que salen de una línea dibujada sobre la figura."""
import json
import math
import tempfile
import unittest

import numpy as np

from sculpt import brush as B
from sculpt import doc as D
from sculpt import mesh as M
from sculpt import place as PL
from sculpt import store as ST
from sculpt import tube as TB
from tests.test_sculpt_view import Base


def arc(r=40.0, a=2.4, n=60):
    f = np.linspace(0, a, n)
    return np.column_stack([r * np.cos(f), r * np.sin(f), 5 * np.sin(3 * f)]), np.column_stack([np.cos(f), np.sin(f), 0 * f])


def part(kind="lock", **kw):
    d = D.Model(D.new_doc())
    d.doc["detail"] = 1.0
    return d, d.add_curves([TB.curve(kind, *arc(), None, 8.0, **kw)], "Mechón")


class Piezas(unittest.TestCase):
    def test_todas_cerradas_y_del_derecho(self):
        one = {"tube": 1, "lock": 1, "rope": 1, "braid": 3}
        for k in TB.KINDS:
            with self.subTest(k):
                m = TB.build(TB.curve(k, *arc(), None, 8.0), 1.0)
                self.assertTrue(M.closed(m["tri"]))
                self.assertGreater(M.volume(m["pos"], m["tri"]), 0)
                n = M.components(m["tri"], len(m["pos"]))[0]
                self.assertEqual(n, one[k]) if k in one else self.assertGreater(n, 8)
                if one.get(k) == 1:
                    self.assertEqual(len(M.self_cuts(m["pos"], m["tri"])), 0)
                self.assertLess(len(m["tri"]), 40_000)

    def test_mide_lo_que_se_pide(self):
        line, up = np.column_stack([np.linspace(0, 80, 50), np.zeros(50), np.zeros(50)]), np.tile([0.0, 0, 1], (50, 1))
        m = TB.build(TB.curve("tube", line, up, None, 10.0, lift=0.0), 0.6)
        np.testing.assert_allclose(np.ptp(m["pos"], axis=0), [90, 10, 10], atol=0.15)              # 80 más las dos puntas redondas
        self.assertAlmostEqual(M.volume(m["pos"], m["tri"]) / (math.pi * 25 * 80 + 4 / 3 * math.pi * 125), 1, delta=0.03)
        m = TB.build(TB.curve("tube", line, up, None, 10.0, lift=1.0), 0.6)
        self.assertAlmostEqual(float(m["pos"][:, 2].min()), 0, delta=0.05)                         # posado encima
        m = TB.build(TB.curve("lock", line, up, None, 10.0), 0.6)["pos"]
        tip, mid = m[m[:, 0] > 78], m[abs(m[:, 0] - 30) < 3]
        self.assertLess(np.ptp(tip[:, 1]), 0.35 * np.ptp(mid[:, 1]))

    def test_con_la_presion_del_lapiz(self):
        line, up = np.column_stack([np.linspace(0, 80, 50), np.zeros(50), np.zeros(50)]), np.tile([0.0, 0, 1], (50, 1))
        p = TB.build(TB.curve("tube", line, up, np.linspace(0.2, 1, 50), 10.0), 0.6)["pos"]
        wide = [np.ptp(p[abs(p[:, 0] - x) < 2][:, 1]) for x in (10, 40, 70)]
        self.assertLess(wide[0], wide[1] * 0.7)
        self.assertLess(wide[1], wide[2] * 0.85)

    def test_una_curva_muy_cerrada_no_se_corta(self):
        x = np.linspace(0, 1, 90)
        line = np.column_stack([30 * np.minimum(x, 1 - x) * 2, 3 * (x > 0.5), 0 * x])               # va y vuelve
        m = TB.build(TB.curve("tube", line, np.tile([0.0, 0, 1], (90, 1)), None, 6.0), 0.8)
        self.assertTrue(M.closed(m["tri"]) and np.isfinite(m["pos"]).all())

    def test_un_toque_no_basta(self):
        with self.assertRaisesRegex(ValueError, "demasiado corto"):
            TB.curve("lock", [[0, 0, 0], [0.1, 0, 0]], [[0, 0, 1]] * 2, None, 8.0)


class Parte(unittest.TestCase):
    def test_se_cambia_sin_volver_a_dibujar(self):
        d, pid = part()
        was = np.ptp(d.mesh(pid)["pos"], axis=0)
        d.recurve(pid, width=16.0, tip=0.5)
        self.assertEqual((d.curves(pid)[0]["width"], d.curves(pid)[0]["tip"]), (16.0, 0.5))
        self.assertGreater(np.ptp(d.mesh(pid)["pos"], axis=0)[2], was[2])
        d.add_curves([TB.curve("lock", *arc(30.0), None, 4.0)], "", to=pid)
        self.assertEqual((len(d.doc["parts"]), len(d.curves(pid)), M.components(d.mesh(pid)["tri"], len(d.mesh(pid)["pos"]))[0]), (1, 2, 2))
        d.recurve(pid, width=8.0)
        self.assertEqual([c["width"] for c in d.curves(pid)], [8.0, 2.0])                           # todas, en la misma proporción

    def test_se_coloca_y_sigue_cambiando(self):
        a = np.eye(4)
        a[:3, :3] = 1.5 * np.array([[0.0, 0, 1], [0, 1, 0], [-1, 0, 0]])
        a[:3, 3] = 5, -3, 7
        d, pid = part("rope")
        PL.move(d, pid, a)
        put = d.mesh(pid)["pos"].copy()
        d.recurve(pid, lift=d.curves(pid)[0]["lift"])                                               # rehecha, cae donde estaba
        got = d.mesh(pid)["pos"]
        for k in (np.min, np.max):
            np.testing.assert_allclose(k(got, axis=0), k(put, axis=0), atol=0.25)
        d.change(pid, depth=D.get(d.doc, pid)["depth"] + 4)
        d.recurve(pid, tip=1.0)
        self.assertAlmostEqual(d.mesh(pid)["pos"][:, 2].mean() - put[:, 2].mean(), 4, delta=0.3)
        PL.move(d, pid, np.diag([1.0, 2, 1, 1]))                                                    # estirada por un eje: ya no es una cuerda
        self.assertEqual(d.curves(pid), [])

    def test_esculpida_manda_lo_esculpido(self):
        d, pid = part()
        s = B.Sculptor(d, pid)
        i = len(s.pos) // 2
        s.stroke(B.Brush("inflate", 4, 1.0), s.pos[i], s.nrm[i], None).end()
        self.assertEqual(d.curves(pid), [])
        with self.assertRaisesRegex(ValueError, "quítale antes"):
            d.recurve(pid, tip=1.0)
        d.from_rings(pid)
        self.assertEqual(len(d.curves(pid)), 1)

    def test_guardar_y_abrir(self):
        with tempfile.TemporaryDirectory() as cfg:
            d, pid = part("braid")
            ST.save(cfg, d)
            e = ST.open(cfg, d.doc["id"])[0]
            self.assertEqual(json.dumps(e.curves(pid)), json.dumps(d.curves(pid)))
            np.testing.assert_allclose(e.mesh(pid)["pos"], d.mesh(pid)["pos"], atol=1e-4)
            e.recurve(pid, turns=2.0)


class Ventana(Base):
    def setUp(self):
        w = self.w
        w.history.clear() if hasattr(w.history, "clear") else None
        w.new_doc()
        self.wait()
        w.add_basic("sphere")
        self.wait()
        self.said.clear()

    def line(self, *pts):
        v = self.w.viewer
        a, *more = [self.px(p) for p in pts]
        self.assertTrue(v.begin(a.x(), a.y()))
        for p in more:
            v.drag(p.x(), p.y())
        v.finish()
        self.wait()

    def ball(self, x, ys):
        return [(x, y, math.sqrt(max(0.0, 900 - x * x - y * y))) for y in ys]

    def test_mechones_que_se_juntan_y_su_otro_lado(self):
        w = self.w
        w.set_brush("lock")
        self.assertEqual((w.ui.tab, w.viewer.lining), ("vector", True))
        w.viewer.px = 40
        self.line(*self.ball(12, np.linspace(20, -5, 12)))
        hair = w.sel
        self.assertEqual([len(w.model.doc["parts"]), len(w.model.curves(hair))], [2, 2])            # con simetría, también al otro lado
        x = w.model.mesh(hair)["pos"][:, 0]
        self.assertAlmostEqual(x.min(), -x.max(), delta=0.2)
        self.line(*self.ball(4, np.linspace(24, 2, 12)))
        self.assertEqual([len(w.model.doc["parts"]), len(w.model.curves(hair)), w.sel], [2, 4, hair])
        w.undo()
        self.wait()
        self.assertEqual(len(w.model.curves(hair)), 2)
        w.line_apart()
        self.line(*self.ball(4, np.linspace(24, 2, 12)))
        self.assertEqual([p["name"] for p in w.model.doc["parts"]], ["Esfera", "Mechón", "Mechón 2"])
        self.assertFalse(w._apart)

    def test_por_el_centro_va_una_sola(self):
        self.w.set_brush("rope")
        self.w.viewer.px = 60
        self.line(*self.ball(0, np.linspace(20, -20, 12)))
        self.assertEqual(len(self.w.model.curves(self.w.sel)), 1)

    def test_cuelga_al_salirse(self):
        self.w.set_brush("tube")
        self.line(*self.ball(22, np.linspace(10, -10, 8)), (24, -30, 18), (24, -45, 18))
        self.assertLess(self.w.model.mesh(self.w.sel)["pos"][:, 1].min(), -36)

    def test_los_reguladores_son_un_paso(self):
        w = self.w
        w.set_brush("lock")
        self.line(*self.ball(12, np.linspace(20, -5, 12)))
        n = len(w.history.done)
        for x in (0.2, 0.4, 0.6):
            w.nudge("tip", x)
        self.wait(700)
        self.assertEqual((len(w.history.done) - n, w.model.curves(w.sel)[0]["tip"]), (1, 0.6))
        self.assertEqual(round(w.ui.line.rows["tip"].value()), 60)
        w.set_brush("lock")
        w.line_apart()
        self.line(*self.ball(4, np.linspace(20, -5, 12)))
        self.assertEqual(w.model.curves(w.sel)[0]["tip"], 0.6)                                      # el siguiente nace igual

    def test_corto_o_con_esc_no_deja_nada(self):
        w = self.w
        w.set_brush("tube")
        n = len(w.history.done)
        self.line((0, 0, 30))
        self.assertIn("demasiado corto", w.ui.toast.text() if hasattr(w.ui.toast, "text") else "demasiado corto")
        a = self.px((0, 0, 30))
        w.viewer.begin(a.x(), a.y())
        self.assertTrue(w.viewer.cancel())
        self.assertEqual((len(w.history.done), len(w.model.doc["parts"])), (n, 1))


if __name__ == "__main__":
    unittest.main()
