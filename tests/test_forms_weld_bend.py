"""Tubo doblado en la pieza soldada (D-292): curvas entre líneas, un solo trozo, su largo de barra y su sólido."""
import copy
import math
import unittest

from forms import doc as D
from forms import engine as E
from forms import weld as W
from forms import weld_bend as WB
from forms import weld_pick as WP
from tests import forms_parts as P
from tests.test_forms_weld import prof


def bow(profile="tubo redondo 42,4x3,2", pts=((0, 0, 0), (0, 0, 500), (800, 0, 500), (800, 0, 0)), r=120, align=(0, 0)):
    """Un arco: sube, cruza y baja."""
    w = W.new_weld()
    ls = [W.add_line(w, p, q) for p, q in zip(pts, pts[1:])]
    ms = [W.add_member(w, k, prof(profile), align, name="Arco") for k in ls]
    for k in ls[1:]:
        WB.add(w, W.find(w, k)["a"], r)
    return w, ls, ms


class Cuentas(unittest.TestCase):
    def test_one_piece_and_its_length(self):
        w, ls, ms = bow()
        self.assertEqual([m["id"] for m in w["members"]], ms[:1])
        self.assertEqual(set(WB.cover(w)), set(ls))
        s = W.solve(w)
        self.assertEqual(s["errors"], {})
        me = s["members"][ms[0]]
        want = 380 + 560 + 380 + 2 * 120 * math.pi / 2
        self.assertAlmostEqual(me.length, want, 6)
        self.assertAlmostEqual(me.net, want, 6)
        r, = W.cutlist(w, s)["rows"]
        self.assertEqual((r["count"], r["bends"]), (1, "2 curvas de 90°, radio 120"))
        self.assertIn("2 curvas de 90°", WP.cuts(r))

    def test_what_cannot_be_bent(self):
        w, ls, _ = bow()
        n = [W.find(w, k)["a"] for k in ls]
        with self.assertRaisesRegex(ValueError, "solo acaba una"):
            WB.add(w, n[0], 80)
        for r, both, text in ((15, False, "medio tubo"), (550, False, "No cabe la curva"), (450, True, "curvas seguidas")):
            x = copy.deepcopy(w)
            for k in n[1:] if both else n[1:2]:
                WB.add(x, k, r)
            self.assertRegex(next(iter(W.solve(x)["errors"].values())), text)
        W.add_line(w, (0, 0, 500), (0, 300, 500))
        self.assertIn("llega otra línea", " ".join(W.solve(w)["errors"].values()))
        w = W.new_weld()
        q = [(0, 0, 0), (400, 0, 0), (400, 400, 0), (0, 400, 0)]
        ls = [W.add_line(w, q[i], q[(i + 1) % 4]) for i in range(4)]
        for k in ls[1:]:
            WB.add(w, W.find(w, k)["a"], 80)
        with self.assertRaisesRegex(ValueError, "Deja una esquina"):
            WB.add(w, W.find(w, ls[0])["a"], 80)

    def test_undoing_a_bend_and_removing_a_line(self):
        w, ls, ms = bow()
        g = W.add_plate(w, "foot", member=ms[0], end="b", size=[100, 100], t=8)
        WB.drop(w, WB.at(w, W.find(w, ls[2])["a"])["id"])
        self.assertEqual(len(w["members"]), 2)
        self.assertEqual(WB.cover(w)[ls[2]], W.find(w, g)["member"])                 # el pie sigue abajo, en su punta
        self.assertEqual(W.solve(w)["errors"], {})
        W.clean(copy.deepcopy(w))
        w, ls, ms = bow()
        W.remove(w, ls[1])
        self.assertEqual((len(w["members"]), w["bends"]), (2, []))
        W.clean(copy.deepcopy(w))
        self.assertEqual(W.solve(w)["errors"], {})

    def test_the_same_bow_drawn_backwards(self):
        pts = ((0, 0, 0), (0, 0, 500), (800, 0, 500), (800, 0, 100))
        for kind in ("tubo redondo 42,4x3,2", "40x40x3"):
            w, _l, _m = bow(kind, pts)
            for p in (pts[::-1],):
                p = [(x, 700, z) for x, _y, z in p]
                ls = [W.add_line(w, a, b) for a, b in zip(p, p[1:])]
                [W.add_member(w, k, prof(kind)) for k in ls]
                for k in ls[1:]:
                    WB.add(w, W.find(w, k)["a"], 120)
            s = W.solve(w)
            self.assertEqual(s["errors"], {})
            self.assertEqual([r["count"] for r in W.cutlist(w, s)["rows"]], [2])

    def test_a_leg_rests_on_the_straight_part(self):
        w, _ls, ms = bow("40x40x3")
        i = W.add_member(w, W.add_line(w, (400, 0, 0), (400, 0, 500)), prof("40x40x3"))
        s = W.solve(w)
        self.assertEqual(s["errors"], {})
        self.assertAlmostEqual(s["members"][i].length, 480)
        self.assertEqual([c["a"] for c in WP.corners(s)], [i])


@unittest.skipUnless(P.HAS, P.WHY)
class Solido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def volume(self, w):
        d = W.new_doc()
        d["parts"][0]["weld"] = w
        got = self.e.call("rebuild", {**D.plan(D.first(d)), "topology": True, "mesh": None})
        self.assertEqual(got["failed"], [])
        return got

    def test_the_solid_weighs_what_the_list_says(self):
        zig = ((0, 0, 0), (0, 0, 500), (800, 0, 500), (800, 400, 700))
        for kind, pts, al in (("tubo redondo 42,4x3,2", zig, (0, 0)), ("tubo rectangular 60x40x3", zig, (0, 0)), ("40x40x3", None, (1, 1)), ("L 40x40x4", None, (0, 0))):
            w, _ls, ms = bow(kind, *([pts] if pts else []), align=al)
            s = W.solve(w)
            self.assertEqual(s["errors"], {})
            me = s["members"][ms[0]]
            v = self.volume(w)["bodies"][0]["volume"]
            self.assertAlmostEqual(v / (me.net * me.sec["area"]), 1, delta=2e-5, msg=kind)

    def test_mitred_and_coped_tips(self):
        w, ls, ms = bow("40x40x3")
        a = W.add_member(w, W.add_line(w, (0, 0, 0), (-300, 0, 0)), prof("40x40x3"))
        W.add_bead(w, ms[0], a, "butt", 2)
        s = W.solve(w)
        self.assertEqual((s["errors"], s["members"][a].angles[0][1]), ({}, 45))
        got = self.volume(w)
        self.assertEqual(len(got["bodies"]), 2)


if __name__ == "__main__":
    unittest.main()
