"""«Engrane» (D-513): cada rueda, su pieza; el mismo diente de siempre, encajan sin meterse una en otra, giran juntas y se recolocan al cambiarlas."""
import copy
import math
import unittest

import numpy as np

from forms import assembly as A
from forms import doc as D
from forms import gear_asm as GA
from forms import gear_pair as GP
from forms import gearing as GG
from forms import gears as GE
from forms import store as ST
from tests.test_forms_assembly import Base

PAIRS = {"spur": {}, "small": {"kind": "spur", "z1": 9, "z2": 31}, "rack": {}, "worm": {}, "left": {"kind": "worm", "hand": "left", "starts": 2}, "bevel": {}, "same": {"kind": "bevel", "z1": 12, "z2": 12}}


def card(k, **more):
    q = PAIRS[k]
    return {**GP.fresh(q.get("kind", k)), **{a: b for a, b in q.items() if a != "kind"}, **more}


def m34(m):
    return np.array(m, float).reshape(3, 4)


class Cuentas(unittest.TestCase):
    def test_the_same_tooth_alone(self):
        for k in PAIRS:
            p = GA._temp(card(k))
            one, two = (f["id"] for f in p["features"])
            was, now = GP.solved(p), GA.apart(p)
            for i in (one, two):
                s = GE.resolve(now[i], {})
                for a, b in zip(was[i]["outline"] if "outline" in was[i] else (), s.get("outline", ())):
                    self.assertTrue(np.allclose(a["p"], b["p"], atol=1e-9), (k, i))
                self.assertEqual({x: s.get(x) for x in ("twist", "blank", "thread", "lead", "bore", "made")}, {x: was[i].get(x) for x in ("twist", "blank", "thread", "lead", "bore", "made")})
                self.assertEqual(s["pose"], [[0, 0, 0], [1, 0, 0], [0, 0, 1]])

    def test_why_not(self):
        a, b = (GE.resolve(f, {}) for f in GA.apart(GA._temp(card("spur"))).values())
        with self.assertRaisesRegex(ValueError, "módulo 2 y la otra 3"):
            GG.mesh(a, {**b, "module": 3.0})
        w = GE.resolve(list(GA.apart(GA._temp(card("left"))).values())[1], {})
        with self.assertRaisesRegex(ValueError, "otro sinfín"):
            GG.mesh(GE.resolve(list(GA.apart(GA._temp(card("worm"))).values())[0], {}), w)
        with self.assertRaisesRegex(ValueError, "no engranan entre sí"):
            GG.mesh(a, w)


class Tren(Base):
    def pair(self, k, **more):
        return self.s.change("Engranajes", lambda d: GA.add_pair(self.cfg, d, self.s.folder, card(k, **more)))

    def m(self, cid):
        return m34(A.item(self.s.doc, "copies", cid)["m"])

    def good(self):
        self.assertEqual(self.s.report.failed, {})

    def test_every_pair_fits_and_turns(self):
        for k in PAIRS:
            for way in (0, 35):
                self.s = A.Assembly(self.e, self.cfg)
                (a, b), (j,) = self.pair(k, dir=way)
                self.good()
                at = {c: self.m(c) for c in (a, b)}
                self.assertTrue(all(np.allclose(at[c], self.m(c)) for c in at))
                self.assertEqual(self.s.clashes(tol=0.5)["pairs"], [], (k, way))
                self.assertEqual(self.s.report.dof, 0)
                self.s.turn(a, 23.0)
                self.good()
                self.assertFalse(np.allclose(at[b], self.m(b)))
                self.assertEqual(self.s.clashes(tol=0.5)["pairs"], [], (k, way, "girada"))
                far = GG.turn(self.s.doc, self.s.folder, b, 3 if k == "rack" else 12.5)      # desde la otra, lo mismo al revés
                back = GG.Train({**self.s.doc, "copies": [{**c, "m": far[c["id"]]} for c in self.s.doc["copies"]]}, self.s.folder).turn(b, -3 if k == "rack" else -12.5)
                self.assertTrue(np.allclose(back[a], self.m(a).ravel(), atol=1e-9))

    def test_ratio_and_more_than_a_turn(self):
        (a, b), _ = self.pair("spur")
        r = self.s.train().ratios(a)
        self.assertAlmostEqual(r[b], -0.5)
        got, home = GG.turn(self.s.doc, self.s.folder, a, 720 * 5), self.m(b).ravel()
        self.assertTrue(np.allclose(got[b], home, atol=1e-9))
        (a, b), _ = self.pair("left")
        self.assertAlmostEqual(abs(self.s.train().ratios(a)[b]), 2 / 30)
        (a, b), _ = self.pair("rack")
        got = GG.turn(self.s.doc, self.s.folder, a, 360)
        self.assertAlmostEqual(float(np.linalg.norm(m34(got[b])[:, 3] - self.m(b)[:, 3])), math.pi * 2 * 20)

    def test_a_train_and_two_on_one_axle(self):
        (a, b), _ = self.pair("spur")
        e = GA._end(self.s.doc, self.s.folder, b)
        (c,), _ = self.s.change("Otra", lambda d: GA.add_to(self.cfg, d, self.s.folder, {**GP.fresh(), "z2": 15, "dir": 60}, e))
        self.good()
        self.assertAlmostEqual(self.s.train().ratios(a)[c], 20 / 15)
        self.assertEqual(self.s.clashes(tol=0.5)["pairs"], [])
        top = self.m(b).copy()
        top[2, 3] += 10
        d = self.s.change("Encima", lambda d: A.add_copy(d, A.item(d, "copies", a)["part"], top.ravel().tolist()))
        self.s.join("fixed", {"copy": b}, {"copy": d})
        self.assertAlmostEqual(self.s.train().ratios(a)[d], -0.5)
        with self.assertRaisesRegex(ValueError, "en círculo"):
            self.s.change("x", lambda q: q["joints"].append({"id": "jx", "type": "gear", "a": GA._end(q, self.s.folder, a), "b": GA._end(q, self.s.folder, c), "side": None}))
            t = self.s.train()
            t.turn(a, 10)

    def test_change_teeth_and_module(self):
        (a, b), (j,) = self.pair("spur", dir=90)
        e = GA._end(self.s.doc, self.s.folder, b)
        (c,), _ = self.s.change("Otra", lambda d: GA.add_to(self.cfg, d, self.s.folder, {**GP.fresh(), "z2": 15}, e))
        m = GA.of(self.s.doc, self.s.folder, j)
        self.assertEqual((m["z1"], m["z2"], m["module"], m["dir"]), (20, 40, 2.0, 90))
        self.s.change("Cambiar", lambda d: GA.change(self.e, self.cfg, d, self.s.folder, j, {**m, "z2": 30, "module": 3}))
        self.good()
        self.assertAlmostEqual(self.m(b)[1, 3], 3 * 50 / 2, places=6)
        t = self.s.train()                                     # la tercera, con el módulo nuevo; con 15 dientes lleva corrección y queda algo más lejos
        far = next(x["d"] for q, x in t.joints if q["b"]["copy"] == c)
        self.assertTrue(67.5 < far < 68)
        self.assertAlmostEqual(float(np.linalg.norm(self.m(c)[:, 3] - self.m(b)[:, 3])), far, places=6)
        self.assertEqual(self.s.clashes(tol=0.5)["pairs"], [])
        self.assertIn("Rueda de 30 dientes", A.copy_names(self.s.doc)[b])
        # solo una de las dos, por su cuenta: se dice, no se arregla sola
        fid = A.item(self.s.doc, "parts", A.item(self.s.doc, "copies", a)["part"])["link"]["id"]
        self.edit(fid, lambda d: D.first(d)["features"][0].update(module=4.0))
        self.s.refresh(A.item(self.s.doc, "copies", a)["part"])
        self.assertIn("módulo 4 y la otra 3", self.s.report.failed[j])

    def test_move_goes_around_and_axles_rule(self):
        (a, b), (j,) = self.pair("spur")
        m = self.m(b).copy()
        m[:, 3] = [0, 80, 5]
        self.s.move(b, m.ravel().tolist())
        self.good()
        self.assertTrue(np.allclose(self.m(b)[:, 3], [0, 60, 0], atol=1e-6))

    def test_an_old_pair_becomes_an_assembly(self):
        p = GA._temp(card("worm", dir=20))
        was = copy.deepcopy(p)
        r = self.e.call("rebuild", {**D.plan(p), "topology": True})
        ids, js = self.s.change("Pasar", lambda d: GA.bring(self.cfg, d, self.s.folder, p, r["gears"]))
        self.good()
        self.assertEqual((len(ids), len(js), p), (2, 1, was))
        for k, cid in zip(r["gears"], ids):
            self.assertTrue(np.allclose(self.m(cid)[:, 3], r["gears"][k]["o"], atol=1e-7))
        self.assertTrue(all(ST.STORE.load(self.cfg, q["link"]["id"]) for q in self.s.doc["parts"]))


if __name__ == "__main__":
    unittest.main()
