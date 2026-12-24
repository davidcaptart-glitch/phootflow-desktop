"""Joyería: varias gemas en un anillo. Sitio, choques, la medida que sí cabe, tallas, avisos y cuentas; con el motor, el sólido de verdad."""
import copy
import math
import os
import unittest

import numpy as np

from forms import doc as D
from forms import engine as E
from forms import export as X
from jewelry import checks as C
from jewelry import cost as CO
from jewelry import fixes as F
from jewelry import gems as G
from jewelry import make as MK
from jewelry import project as PJ
from jewelry import quick as Q
from jewelry import rings as R
from jewelry import sheet as SE
from jewelry import stones as ST
from jewelry import versions as V
from tests import forms_parts as P
from tests.test_jewelry_make import full

SOL = {"size": 54.0, "metal": "gold750y", "band": {"width": 2.4, "thick": 1.7}, "stone": {"w": 6.0}, "setting": {"type": "prongs", "count": 6, "prong": 0.8}}
CAST = {"out": 0.1, "in": 0.1, "extra": 0.5, "seat": "cut"}


def put(ring, kind, w=None, **kw):
    r = R.clean(ring)
    g = G.new(r, kind)
    if w:
        g["stone"]["w"] = w
    r["groups"].append({**g, **kw})
    return R.clean(r)


SIDES = put(SOL, "sides", 3.0)
FULL = put(SIDES, "row", 1.5)
HALF = R.clean({"size": 54.0, "band": {"width": 2.4, "thick": 1.7}, "groups": [{"kind": "row", "stone": {"w": 1.5}, "count": 9}]})
BEZEL = R.clean({**SOL, "groups": [{"kind": "sides", "stone": {"w": 2.5}, "setting": {"type": "bezel"}}]})

ONE = R.clean({**SOL, "groups": [{"kind": "row", "side": "left", "stone": {"w": 1.6}, "count": 3}]})


def sized(ring, gid, w):
    r = copy.deepcopy(ring)
    G.group(r, gid)["stone"].update(w=w, l=w)
    return R.clean(r)


class Sitio(unittest.TestCase):
    def test_old_rings_have_no_groups_and_the_same_recipe(self):
        r = R.clean({k: v for k, v in SOL.items()})
        self.assertEqual(r["groups"], [])
        self.assertFalse([k for k in R.build(r)["params"] if k.startswith(("lateral", "hilera"))])

    def test_each_one_starts_next_to_the_last_with_its_gap(self):
        self.assertEqual((G.total(FULL), G.total(HALF), [G.many(FULL, g) for g in FULL["groups"]]), (11, 9, [2, 8]))
        near = {(x["a"], x["b"]): x["gap"] for x in G.gaps(FULL, R.values(FULL))}
        self.assertAlmostEqual(near["", "g1"], G.GAP["sides"], delta=0.01)
        self.assertAlmostEqual(near["g1", "g2"], G.GAP["row"], delta=0.01)
        self.assertAlmostEqual(near["g2", "g2"], G.ROW["gap"], delta=0.02)

    def test_both_sides_are_equal(self):
        for r in (FULL, HALF):
            a = sorted(p["angle"] for p in R.stones_at(r))
            np.testing.assert_allclose(a, [-x for x in reversed(a)], atol=1e-9)
        self.assertEqual(sum(p["id"] == "" for p in R.stones_at(FULL)), 1)

    def test_one_side_only(self):
        r = R.clean(G.split(FULL, "g2"))
        self.assertEqual([(g["id"], g["side"]) for g in r["groups"]], [("g1", "both"), ("g2", "right"), ("g3", "left")])
        self.assertEqual(sorted(p["angle"] for p in R.stones_at(r)), sorted(p["angle"] for p in R.stones_at(FULL)))
        G.group(r, "g3").update(count=2, at=None)
        r = R.clean(r)
        self.assertEqual((G.total(r), G.touching(r)), (9, []))
        self.assertAlmostEqual(G.group(r, "g3")["at"], G.group(r, "g2")["at"], places=2)
        self.assertEqual(R.clean(G.join(r, "g2")), FULL)

    def test_measures_have_names_forms_understands(self):
        for cast in (None, CAST, {**CAST, "seat": "leave"}):
            for r in (FULL, HALF, BEZEL, put(HALF, "row", 1.2)):
                p = R.build(r, cast=cast)
                self.assertEqual([s["error"] for s in D.plan(p)["steps"] if "error" in s], [])
                self.assertIn("hilera_piedra" if r is not BEZEL else "lateral_piedra", p["params"])

    def test_what_cannot_be_is_said(self):
        for bad in ([{"kind": "sides", "stone": {"w": 3}, "at": 99}], [{"kind": "corona"}], [{"kind": "row", "stone": {"w": 1.5}, "count": 0}],
                    [{"kind": "row", "id": "a"}, {"kind": "row", "id": "a"}], {"g1": 1}):
            with self.assertRaises(ValueError):
                R.clean({**SOL, "groups": bad})
        with self.assertRaisesRegex(ValueError, "central"):
            R.clean({"size": 54, "groups": [{"kind": "sides", "stone": {"w": 3}}]})


class Caben(unittest.TestCase):
    def test_too_big_is_told_with_what_does_fit(self):
        """Lo de la lámina: con laterales de 4,5 mm se tocan; se dice, no se cambia nada y se ofrece la medida que cabe o separarlas."""
        big = sized(FULL, "g1", 4.5)
        self.assertEqual(big["groups"][0]["at"], FULL["groups"][0]["at"])
        stop = [i for i in C.ring(big) if i.level == C.STOP]
        self.assertEqual({i.code for i in stop}, {"touch@+g1", "touch@g1+g2"})
        self.assertIn("Laterales y central se tocan", [i.text for i in stop])
        w = G.most(big, "g1")
        self.assertGreaterEqual(w, 3.0)
        self.assertFalse(G.touching(sized(big, "g1", w)))
        self.assertTrue(G.touching(sized(big, "g1", round(w + 0.1, 1))))
        out = F.options(big, next(i for i in stop if i.code == "touch@+g1"), {})
        self.assertEqual([t.split()[0] for t, _r in out], ["Poner", "Separarlas"])
        for _t, r in out:
            self.assertFalse(G.touching(r))
        self.assertFalse(G.touching(F.fix_all(big, {})))
        self.assertEqual(out[1][1]["groups"][0]["stone"]["w"], 4.5)

    def test_a_long_row_bites_its_tail(self):
        r = put(SOL, "row", 1.5, count=30)
        i = next(i for i in C.ring(r) if i.code == "touch@g1+g1")
        text, got = F.options(r, i, {})[0]
        n = got["groups"][0]["count"]
        self.assertEqual(text, f"Dejar {n} por lado")
        self.assertTrue(10 < n < 30)
        self.assertFalse(G.touching(got))

    def test_row_wider_than_the_band_or_down_to_the_finger(self):
        wide = R.clean({**SOL, "groups": [{"kind": "row", "stone": {"w": 2.6}}]})
        self.assertIn("rim@g1", {i.code for i in C.ring(wide) if i.level == C.STOP})
        thin = R.clean({**SOL, "band": {"width": 4, "thick": 1.0}, "groups": [{"kind": "row", "stone": {"w": 2.4}}]})
        self.assertIn("culet@g1", {i.code for i in C.ring(thin) if i.level == C.STOP})
        for r in (wide, thin):
            for i in C.ring(r):
                if i.level == C.STOP:
                    self.assertNotIn(i.code, {x.code for x in C.ring(F.fix(r, i, {})[0])})

    def test_limits_come_only_from_the_workshop(self):
        lost = {i.code for i in C.ring(FULL) if i.level == C.MISSING}
        self.assertLessEqual({"prong@g1", "air@g1", "between@g2", "under@g2"}, lost)
        lim = {"between": 0.2, "under": 0.3, "prong": 0.9}
        ask = {i.code: i for i in C.ring(FULL, lim) if i.level == C.ASK}
        self.assertIn("between@g2", ask)
        self.assertIn("prong@g1", ask)
        for code in ("between@g2", "prong@g1"):
            got, v = F.fix(FULL, ask[code], lim)
            self.assertNotIn(code, {i.code for i in C.ring(got, lim) if i.level != C.MISSING})
            self.assertFalse(G.touching(got))
        self.assertLessEqual({i.code for i in C.ring(sized(FULL, "g1", 4.5), lim)}, set(Q.spots(sized(FULL, "g1", 4.5))) | {"band"})

    def test_size_changes_only_the_band(self):
        for mm in (46, 62):
            r = R.resized(FULL, mm)
            for a, b in zip(FULL["groups"], r["groups"]):
                self.assertEqual({k: v for k, v in a.items() if k != "at"}, {k: v for k, v in b.items() if k != "at"})
            self.assertEqual((r["stone"], r["setting"], r["band"]), (FULL["stone"], FULL["setting"], FULL["band"]))
            a, b = G.rooms(FULL), G.rooms(r)
            for k in a:
                self.assertAlmostEqual(a[k], b[k], delta=0.01)
        r = put(SOL, "row", 1.5, count=16)
        self.assertFalse(G.touching(r))
        self.assertTrue(G.touching(R.resized(r, 44)))


class Cuentas(unittest.TestCase):
    def test_everything_counts_all_the_gems(self):
        s = full(metal="gold750y")
        one, many = (CO.cost(r, s, 200, 240, 100.0) for r in (R.clean(SOL), FULL))
        price = lambda c: next(x for x in c.lines if "ngast" in x.what)  # noqa: E731
        self.assertEqual(price(many).low, 11 * price(one).low)
        self.assertEqual(price(many).note, "11 piedras")
        rows = SE._stones(FULL)
        self.assertEqual([a for a, _b in rows if "·" in a], ["Laterales · 2", "Hilera · 8"])
        self.assertEqual(len(MK.stone_meshes(FULL)), 11)

    def test_quick_drawing_covers_every_part(self):
        for r in (FULL, HALF, BEZEL):
            self.assertLessEqual(set(Q.mesh(r)), set(Q.names(r)))
            for k, (pos, tri, nrm) in Q.mesh(r).items():
                f = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
                self.assertTrue(np.isfinite(nrm).all())
                self.assertGreater((np.einsum("ij,ij->i", f, nrm[tri].sum(axis=1)) >= -1e-9).mean(), 0.99, k)

    def test_project_keeps_them(self):
        d = PJ.normalize(PJ.new(ring=FULL))
        self.assertEqual(d["ring"], FULL)


@unittest.skipUnless(P.HAS, P.WHY)
class Solido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def make(self, ring, cast=None):
        r = self.e.call("rebuild", {**D.plan(R.build(ring, cast=cast)), "topology": False, "mesh": {"deflection": 0.01, "angle": 6, "f64": True}})
        self.assertEqual(C.solid(r), [])
        pos, tri = X.read_mesh(os.path.join(r["dir"], r["mesh"]["file"]), r["mesh"])
        self.assertTrue(X.check(pos, tri)["closed"])
        return pos, tri

    def test_one_piece_with_room_for_every_gem(self):
        """Sale entera, dentro de ninguna gema hay metal, cada una lo toca, y el dedo pasa."""
        for ring in (FULL, HALF, BEZEL, ONE):
            pos, _tri = self.make(ring)
            self.assertAlmostEqual(2 * math.pi * np.hypot(pos[:, 0], pos[:, 2]).min(), ring["size"], delta=0.01)
            for p in R.stones_at(ring):
                q = pos @ G.turn(p["angle"]).T
                h, w = ST.heights(p["stone"]), p["stone"]["w"] / 2
                z, rad = q[:, 2] - p["z"], np.hypot(q[:, 0], q[:, 1])
                edge = np.interp(z, [h["culet"], -h["edge"], h["edge"], h["top"]], [0, w, w, p["stone"]["table"] * w], left=0, right=0)
                self.assertGreater((rad - edge).min(), -0.012, (p["id"], p["angle"]))
                self.assertLess(np.abs(rad - edge)[(z > -h["edge"] - 0.2) & (z < h["top"])].min(), 0.012)

    def test_cast_is_whole_too(self):
        for seat in ("cut", "leave"):
            pos, tri = self.make(FULL, {**CAST, "seat": seat})
            kinds = Q.kinds(FULL, {**CAST, "seat": seat}, pos, tri)
            self.assertEqual({Q.names(FULL)[k] for k in set(kinds.tolist())}, {"band", "prongs", "rails", "prongs@g1", "rails@g1", "beads@g2"})

    def test_quick_drawing_is_the_same_size(self):
        shop = full(metal="gold750y")
        for cast in (None, V.cast(FULL, shop)):
            pos, _t = self.make(FULL, cast)
            p = np.concatenate([x[0] for x in Q.mesh(FULL, cast).values()])
            np.testing.assert_allclose(p.min(axis=0), pos.min(axis=0), atol=0.03)
            np.testing.assert_allclose(p.max(axis=0), pos.max(axis=0), atol=0.03)


if __name__ == "__main__":
    unittest.main()
