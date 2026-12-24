"""Joyería: la central oval y el halo. Cuentas, avisos, dibujo rápido y, con el motor, el sólido de verdad."""
import copy
import math
import os
import unittest

import numpy as np

from forms import doc as D
from forms import engine as E
from forms import export as X
from forms import gems as GM
from jewelry import checks as C
from jewelry import fixes as F
from jewelry import gems as G
from jewelry import hand as HD
from jewelry import heads as H
from jewelry import quick as Q
from jewelry import rings as R
from jewelry import stones as ST
from tests import forms_parts as P

CAST = {"out": 0.1, "in": 0.1, "extra": 0.5, "seat": "cut"}


def ring(cut="oval", halo=False, w=5.0, **setting):
    return R.clean({"size": 54.0, "metal": "gold750y", "band": {"width": 2.4, "thick": 1.8}, "stone": {"cut": cut, "w": w}, "setting": {"type": "prongs", "count": 4, **setting},
                    "groups": [{"id": "h", "kind": "halo", "stone": {"w": 1.3}}] if halo else []})


class Oval(unittest.TestCase):
    def test_along_the_finger_unless_across(self):
        for across, k in ((False, 1), (True, 0)):
            s = R.stones_at(ring(across=across))[0]
            self.assertEqual(int(np.argmax(np.abs(s["m"][0]))), k)
        self.assertEqual(R.title(ring()), "Solitario oval · talla 14")

    def test_every_claw_touches_the_edge(self):
        """La piedra, en el sitio de cada garra, mide lo que dice su cuenta."""
        for n in (4, 6):
            r = ring(count=n)
            v, (hx, hy) = R.values(r), H.half(r["stone"], r["setting"])
            claws = H.claws(v, r["setting"])
            self.assertEqual(len(claws), n)
            for a, far, x in claws:
                a = math.radians(a)
                p = np.array([math.cos(a), math.sin(a)]) * x["piedra"] / 2 + np.array([-math.sin(a), math.cos(a)]) * far
                self.assertAlmostEqual((p[0] / hx) ** 2 + (p[1] / hy) ** 2, 1.0, places=6)

    def test_size_keeps_the_proportion(self):
        s = ST.clean({"cut": "oval", "w": 5, "l": 7})
        big = ST.clean(ST.resized(s, 6))
        self.assertAlmostEqual(big["l"] / big["w"], 1.4)
        self.assertEqual(ST.size_text(s), "7 × 5 mm")


class Halo(unittest.TestCase):
    def test_as_many_as_fit(self):
        for r in (ring(halo=True), ring("brilliant", True, 6.0), ring(halo=True, type="bezel")):
            g = r["groups"][0]
            h = G.halo(r, R.values(r))
            self.assertGreaterEqual(h["gap"], g["gap"] - 1e-6)
            a, b = (x + G.halo_far(r, g) + 0.65 for x in H.half(r["stone"], r["setting"]))
            more = GM.around(a, b, g["count"] + 1)
            self.assertLess(min(math.dist(p[:2], q[:2]) for p, q in zip(more, more[1:] + more[:1])) - 1.3, g["gap"])
            near = {(x["a"], x["b"]): x["gap"] for x in G.gaps(r, R.values(r))}
            self.assertGreater(near["", "h"], 0.05)
            self.assertEqual(len(R.stones_at(r)), g["count"] + 1)

    def test_too_close_is_told_and_fixed(self):
        r = copy.deepcopy(ring(halo=True))
        r["groups"][0]["far"] = 0.0
        r = R.clean(r)
        bad = [i for i in C.ring(r) if i.level == "stop"]
        self.assertTrue(bad)
        ways = [x for i in bad for x in F.options(r, i, {})]
        self.assertIn("Separarlo", [t for t, _x in ways])
        for _t, x in ways:
            self.assertFalse([i for i in C.ring(x) if i.level == "stop"])

    def test_only_around_a_stone_and_one(self):
        for bad in ({"stone": None, "groups": [{"kind": "halo"}]}, {"groups": [{"kind": "halo"}, {"kind": "halo"}]}, {"groups": [{"kind": "halo", "stone": {"w": 4}}]}):
            with self.assertRaises(ValueError, msg=bad):
                R.clean({**ring(), **({"setting": None} if "stone" in bad else {}), **bad})

    def test_with_sides_and_another_size(self):
        r = ring("brilliant", True, 6.0)
        r = R.clean({**r, "groups": [*r["groups"], G.new(r, "sides")]})
        self.assertFalse([i for i in C.ring(r) if i.level == "stop"])
        big = R.clean({**r, "size": 62.0})
        self.assertEqual([G.many(big, g) for g in big["groups"]], [G.many(r, g) for g in r["groups"]])

    def test_everything_counts_it(self):
        r = ring(halo=True)
        self.assertEqual(G.total(r), r["groups"][0]["count"] + 1)
        self.assertIn("con halo", R.title(r))


@unittest.skipUnless(P.HAS, P.WHY)
class Solido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def test_whole_and_the_same_as_the_drawing(self):
        for r, cast in ((ring(), None), (ring(count=6, across=True), CAST), (ring(type="bezel"), CAST), (ring(halo=True), None), (ring("brilliant", True, 6.0), CAST),
                        (ring(halo=True, type="bezel"), None)):
            with self.subTest(R.title(r), cast=bool(cast), kind=r["setting"]["type"]):
                x = self.e.call("rebuild", {**D.plan(R.build(r, cast=cast)), "topology": False, "mesh": {"deflection": 0.01, "angle": 6, "f64": True}})
                self.assertEqual(C.solid(x), [])
                pos, tri = X.read_mesh(os.path.join(x["dir"], x["mesh"]["file"]), x["mesh"])
                self.assertTrue(X.check(pos, tri)["closed"])
                every = np.concatenate([m[0] for m in Q.mesh(r, cast).values()])
                np.testing.assert_allclose(every.min(0), pos.min(0), atol=0.06)
                np.testing.assert_allclose(every.max(0), pos.max(0), atol=0.06)
                self.assertGreater(np.hypot(pos[:, 0], pos[:, 2]).min(), 54 / (2 * math.pi) - (0.11 if cast else 0.01))

    def test_wide_is_exact(self):
        """Un cilindro estirado mide lo que dice la cuenta, y el centro no se mueve."""
        part = D.new_part()
        sk, _p, _l = P.rect_sketch(0, 0, 3, 4, "3", "4")
        D.add(part, "revolve", sketch=D.add(part, "sketch", plane="XZ", sketch=sk), axis="Y", wide=1.4)
        x = self.e.call("rebuild", {**D.plan(part), "topology": False, "mesh": None, "mass": True})
        self.assertEqual(x["failed"], [])
        self.assertAlmostEqual(x["body"]["volume"], math.pi * 3 * 4.2 * 4, delta=1e-4)
        np.testing.assert_allclose(x["bodies"][0]["center"], [0, 0, 2], atol=1e-5)

    def test_there_and_back_from_forms_changes_nothing(self):
        r = ring(halo=True)
        x = self.e.call("rebuild", {**D.plan(R.build(r)), "topology": False, "mesh": None})
        now, _said = HD.take(r, R.build(r), x["gems"], R.SINKS[0])
        self.assertEqual(R.clean(now), r)
