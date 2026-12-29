"""Las asas de las operaciones, con el motor de verdad y sin ventana: dónde están, cuánto cambia la medida y qué se escribe (`forms.grips`)."""
import math
import unittest

import numpy as np

from forms import doc as D
from forms import engine as E
from forms import gestures as G
from forms import grips as GR
from forms import session as S
from tests import forms_parts as P
from tests.test_forms_combine import box


@unittest.skipUnless(P.HAS, P.WHY)
class Asas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def make(self, *fns, b=(0, 0, 60, 40, 20)):
        s = self.s = S.Session(self.e, D.new_form("x", D.new_part()), {"linear": 0.1, "angular": 0.3})
        s.change("b", lambda p: box(p, *b) and None)
        for f in fns:
            s.change("x", lambda p: f(p, G.Shown(s.result)))
        self.assertEqual(s.failed, [])
        return s.part["features"][-1]["id"]

    def grips(self, fid):
        return GR.of(self.s.part, fid, G.Shown(self.s.result), self.s.result["frames"])

    def pull(self, g, to, step=None):
        """Coge el asa y la lleva al punto `to` de la pieza, mirando desde un lado cualquiera."""
        eye = np.array([310.0, -420.0, 530.0])
        self.assertTrue(g.grab((eye, g.at - eye)))
        a = np.asarray(to, float)
        v = None
        for k in (0.25, 0.5, 0.75, 1.0):
            q = g.at + (a - g.at) * k
            v = g.value_at((eye, q - eye), step)
        return v

    def put(self, g, v):
        n = len(self.s.part["features"])
        self.s.change("tirar", lambda p: GR.put(p, g, v))
        self.assertEqual((self.s.failed, len(self.s.part["features"])), ([], n))      # cambia la que hay, no añade otra
        return G.Shown(self.s.result)

    @staticmethod
    def edge(sh, m):
        return [x for x in sh.edges if max(abs(a - b) for a, b in zip(x["mid"], m)) < .1]

    @staticmethod
    def top(sh):
        return next(f for f in sh.faces if "f2/end" in f["names"])

    def test_extrude_and_pocket(self):
        self.make()
        g, = self.grips("f2")
        np.testing.assert_allclose(g.at, (30, 20, 20), atol=1e-6)
        v = self.pull(g, g.at + (0, 0, 7.2))
        self.assertEqual((v, g.text(v)), (27, "27 mm"))
        self.assertAlmostEqual(self.put(g, v).pos[:, 2].max(), 27, places=4)
        f = self.make(lambda p, sh: G.draw_rect(p, self.top(sh), (5, 5), (15, 15)), lambda p, sh: G.pull(p, "f3", -6))
        g, = self.grips(f)
        self.assertEqual((g.value, round(g.at[2], 6), g.dir[2]), (6, 14, -1))
        self.put(g, self.pull(g, g.at - (0, 0, 3)))
        self.assertEqual(D.get(self.s.part, f)["distance"], -9)

    def test_hole(self):
        f = self.make(lambda p, sh: G.drill(p, self.top(sh), (10, 10), 6))
        rim, mid = self.grips(f)
        np.testing.assert_allclose(rim.at, (13, 10, 20), atol=1e-6)
        v = self.pull(rim, rim.at + (2, 0, 0))
        self.assertEqual((v, rim.text(v)), (10, "Ø 10 mm"))
        self.put(rim, v)
        _rim, mid = self.grips(f)
        got = self.pull(mid, mid.at + (12.3, 8.8, 0))
        np.testing.assert_allclose(mid.at_value(got), (22, 19, 20), atol=1e-6)
        sh = self.put(mid, got)
        c = next(x for x in sh.faces if x["kind"] == "cylinder")
        np.testing.assert_allclose(c["center"][:2], (22, 19), atol=1e-4)

    def test_fillet_and_chamfer(self):
        """El asa va pegada al ratón: al hacer el redondeo nuevo, su cara pasa por donde se ha dejado."""
        for how, key in ((G.round_edges, "radius"), (G.bevel, "distance")):
            f = self.make(lambda p, sh: how(p, self.edge(sh, (30, 0, 20)), 5))
            g, = self.grips(f)
            to = g.at + g.dir * 1.5
            v = self.pull(g, to, 0)
            self.assertGreater(v, 5.5)
            self.put(g, v)
            self.assertAlmostEqual(D.get(self.s.part, f)[key], v, places=5)
            np.testing.assert_allclose(self.grips(f)[0].at, to, atol=0.05)
            self.assertEqual(self.pull(g, g.at - g.dir * 90), g.least)

    def test_revolve(self):
        f = self.make(lambda p, sh: G.draw_rect(p, "XZ", (80, 0), (90, 10)), lambda p, sh: G.spin(p, "f3", "Y", 120, "new"))
        g, = self.grips(f)
        to = g.o + GR.turn(g.at - g.o, g.dir, math.radians(43))
        v = self.pull(g, to)
        self.assertEqual((v, g.text(v)), (165, "165°"))
        np.testing.assert_allclose(g.at_value(163), to, atol=1e-6)
        self.put(g, v)
        np.testing.assert_allclose(self.grips(f)[0].at, g.at_value(165), atol=1e-3)
        self.s.change("v", lambda p: D.get(p, f).update(angle=360))
        g, = self.grips(f)
        self.assertEqual((g.value, self.pull(g, g.o + GR.turn(g.at - g.o, g.dir, -math.radians(90)))), (360, 270))

    def test_copies(self):
        f = self.make(lambda p, sh: G.drill(p, self.top(sh), (8, 10), 6), lambda p, sh: D.add(p, "linear", of=["f4"], dir="X", step=12, count=3))
        g, = self.grips(f)
        self.assertAlmostEqual(g.at[0], 32, places=4)
        v = self.pull(g, g.at + (13, 0, 0))
        self.assertEqual((v, g.text(v)), (4, "4 copias"))
        self.put(g, v)
        self.assertEqual(D.get(self.s.part, f)["count"], 4)
        self.assertEqual(self.pull(g, g.at - (80, 0, 0)), 2)
        f = self.make(lambda p, sh: G.drill(p, self.top(sh), (45, 20), 4), lambda p, sh: G.drill(p, self.top(sh), (30, 20), 6),
                      lambda p, sh: D.add(p, "circular", of=["f4"], axis={"face": next(x for x in sh.faces if any(n.startswith("f6/") for n in x["names"]))["ref"], "d": [0, 0, 1]}, count=4, angle=360))
        g, = self.grips(f)
        v = self.pull(g, g.at_value(6))
        self.assertEqual(v, 6)
        self.put(g, v)

    def test_flange(self):
        f = self.make(lambda p, sh: D.add(p, "flange", edges=[dict(self.edge(sh, (30, 0, 2))[0]["ref"])], length=15, radius=2, angle=90), b=(0, 0, 60, 40, 2))
        tip, bend = self.grips(f)
        v = self.pull(tip, tip.at + (0, 0, 10))
        self.assertEqual(v, 25)
        self.put(tip, v)
        _tip, bend = self.grips(f)
        v = self.pull(bend, bend.at_value(118))
        self.assertEqual(v, 120)
        self.put(bend, v)
        np.testing.assert_allclose(self.grips(f)[1].at, bend.at_value(120), atol=2.0)

    def test_what_has_no_grip_and_a_parameter(self):
        f = self.make(lambda p, sh: G.hollow(p, [self.top(sh)], 2))
        self.assertEqual((self.grips(f), self.grips("f1"), self.grips("nada")), ([], [], []))
        self.s.change("p", lambda p: (D.set_param(p, "alto", 20), D.get(p, "f2").update(distance="alto")) and None)
        g, = self.grips("f2")
        self.put(g, 31.0)
        self.assertEqual((self.s.part["params"]["alto"]["value"], D.get(self.s.part, "f2")["distance"]), (31, "alto"))


if __name__ == "__main__":
    unittest.main()
