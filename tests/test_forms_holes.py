"""FORMS: agujeros con rosca y con cabeza de tornillo. Volúmenes y diámetros contra cuentas, y la mano de la rosca medida en
la hélice que sale, no en lo que dice la receta."""
import math
import os
import tempfile
import time
import unittest

import numpy as np

from forms import doc as D
from forms import export as X
from forms import halo as HA
from forms import holes as H
from tests import forms_parts as P
from tests.test_forms_ops import Base, block

PI = math.pi


def drilled(engine, at=((15, 20),), w=60, h=40, t=10, **more):
    """El bloque con un agujero en cada punto de la cara de arriba: (receta, id)."""
    d, _ = block(w, h, t)
    top = {"face": P.face(P.call(engine, d), "f2/end")["ref"]}
    from sketch2d import model as M
    sk = M.new_sketch()
    for c in at:
        M.add_constraint(sk, "fixed", [M.add_point(sk, *c)])
    return d, D.add(d, "hole", sketch=D.add(d, "sketch", plane=top, sketch=sk), **more)


def turns(engine, d, at, n=(0, 0, 1), near=4.5):
    """Las vueltas con signo de una arista de la hélice que rodea un eje: + a derechas, − a izquierdas (OCCT la parte en vueltas)."""
    r = P.call(engine, d, mesh={"deflection": 0.05, "angle": 10})
    at, n = np.array(at, float), np.array(n, float)
    x = np.cross(n, (1, 0, 0) if abs(n[0]) < 0.9 else (0, 1, 0))
    x /= np.linalg.norm(x)
    y, best = np.cross(n, x), 0.0
    for ln in r["mesh"]["edges"]:
        p = np.array(ln) - at
        a = np.unwrap(np.arctan2(p @ y, p @ x))
        if np.hypot(p @ x, p @ y).max() < near and abs((p @ n)[-1] - (p @ n)[0]) > 0.2:
            k = (a[-1] - a[0]) / (2 * PI) * np.sign((p @ n)[-1] - (p @ n)[0])
            best = k if abs(k) > abs(best) else best
    return best


class Cuentas(unittest.TestCase):
    def test_the_drill_comes_from_the_table_and_shows(self):
        h = H.with_thread(H.plain(), "M", "M6")
        self.assertEqual((h["diameter"], h["thread"]["pitch"], H.label(h["thread"])), (5.0, 1.0, "M6"))
        self.assertEqual([r["pitch"] for r in H.pitches("M", "M6")][:2], [1.0, 0.75])
        h = H.with_thread(H.with_thread(h, "M", "M6", hand="left"), "M", "M8")
        self.assertEqual((h["diameter"], H.label(h["thread"])), (6.8, "M8 izquierda"))         # la mano sigue
        self.assertIsNone(H.without_thread(h)["thread"])

    def test_the_groove_is_half_a_pitch_at_the_pitch_diameter(self):
        for kind, size in (("M", "M6"), ("G", "G 1/2"), ("UNC", "1/4"), ("Tr", "Tr 20")):
            t = H.resolve(H.with_thread(H.plain(), kind, size, make="model", gap=0), {})["thread"]
            self.assertAlmostEqual(H.width(t, t["mid"] / 2), t["pitch"] / 2)
            self.assertGreater(H.width(t, t["major"] / 2), 0)
            self.assertLess(H.width(t, t["minor"] / 2), t["pitch"])

    def test_what_does_not_fit_is_said(self):
        def why(f, *words):
            with self.assertRaises(ValueError) as e:
                H.resolve(f, {})
            for w in words:
                self.assertIn(w, str(e.exception))
        h = H.with_thread(H.plain(depth=10), "M", "M6")
        h["thread"]["depth"] = 12
        why(h, "más honda que el agujero")
        why(H.with_thread(H.plain(), "M", "M6", make="model", gap=3), "holgura")
        h = H.with_head(H.with_thread(H.plain(), "M", "M6"), "bore")
        h["head"]["d"] = 5.5                                    # más que la broca pero menos que la rosca
        why(h, "más ancha")
        why({**H.with_head(H.plain(depth=4), "bore", "M6")}, "más honda")
        self.assertTrue(H.hints(H.with_thread(H.plain(depth=10), "M", "M6")))
        self.assertFalse(H.hints(H.with_thread(H.plain(depth=10), "M", "M6", depth=8)))

    def test_heads(self):
        h = H.with_head(H.plain(), "bore", "M6")
        self.assertEqual(h["diameter"], 6.6)                    # sin rosca, el pasante del tornillo
        h = H.with_head(H.with_thread(H.plain(), "M", "M6"), "sink")
        self.assertEqual((h["diameter"], h["head"]["screw"]), (5.0, "M6"))
        self.assertIsNone(H.with_head(h, "")["head"])

    def test_an_old_hole_is_still_a_hole(self):
        self.assertEqual(H.resolve({"diameter": 6, "depth": None}, {}), {"diameter": 6, "depth": None, "thread": None, "head": None})


class Taller(Base):
    def test_only_the_drill_is_cut_and_the_thread_is_noted(self):
        d, h = drilled(self.e, t=20, **H.with_thread(H.plain(depth=15), "M", "M6", depth=12))
        r = self.ok(d, 60 * 40 * 20 - PI * 2.5 ** 2 * 15)
        t, = r["threads"]
        self.assertEqual((t["feature"], t["label"], t["make"], t["to"], t["left"]), (h, "M6", "tap", 12, False))
        self.assertAlmostEqual(P.face(r, f"{h}/side/e1")["radius"], 2.5)
        D.get(d, h)["depth"] = None                             # pasante: la rosca mide lo que hay de pieza
        D.get(d, h)["thread"]["depth"] = None
        r = self.ok(d, 60 * 40 * 20 - PI * 2.5 ** 2 * 20)
        self.assertAlmostEqual(r["threads"][0]["to"], 20)

    def test_bore_and_sink(self):
        d, h = drilled(self.e, t=20, **H.with_head(H.plain(), "bore", "M6"))
        hd = D.get(d, h)["head"]
        self.ok(d, 48000 - PI * 3.3 ** 2 * (20 - hd["h"]) - PI * (hd["d"] / 2) ** 2 * hd["h"])
        D.get(d, h).update(H.with_head(H.plain(), "sink", "M6"))
        a, b = D.get(d, h)["head"]["d"] / 2, 3.3
        r = self.ok(d, 48000 - PI * b * b * (20 - (a - b)) - PI * (a - b) * (a * a + a * b + b * b) / 3)
        self.assertEqual(P.face(r, f"{h}/head/e1")["kind"], "cone")

    def test_a_thread_that_is_no_longer_there_is_not_counted(self):
        d, h = drilled(self.e, **H.with_thread(H.plain(), "M", "M6"))
        self.assertEqual(len(P.call(self.e, d)["threads"]), 1)
        D.add(d, "hole", sketch=D.get(d, h)["sketch"], diameter=12, depth=None)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["threads"]), ([], []))

    def test_patterns_and_mirrors_carry_the_note_with_its_hand(self):
        d, h = drilled(self.e, **H.with_thread(H.plain(), "M", "M6", hand="left"))
        D.add(d, "mirror", of=[h], plane="YZ", offset=30)
        D.add(d, "linear", of=[h], dir="Y", count=2, step=12)
        r = self.ok(d, 24000 - 3 * PI * 2.5 ** 2 * 10)
        self.assertEqual([t["left"] for t in r["threads"]], [True] * 3)
        self.assertEqual(sorted(tuple(round(c) + 0 for c in t["at"][:2]) for t in r["threads"]), [(15, 20), (15, 32), (45, 20)])


class Modelada(Base):
    def one(self, kind="M", size="M6", t=10.0, gap=0.0, at=((15, 20),), **more):
        d, h = drilled(self.e, at=at, t=t, **H.with_thread(H.plain(), kind, size, make="model", gap=gap, **more))
        return d, h, H.resolve(D.get(d, h), {})["thread"]

    def test_the_volume_is_the_one_of_the_accounts(self):
        for kind, size, t, gap in (("M", "M6", 10, 0), ("M", "M6", 10, 0.3), ("G", "G 1/4", 12, 0), ("UNC", "1/4", 10, 0), ("Tr", "Tr 12", 15, 0)):
            with self.subTest(size=size, gap=gap):
                d, h, th = self.one(kind, size, t, gap)
                self.ok(d, 60 * 40 * t - H.removed(th, t), rel=2e-6)

    def test_right_and_left(self):
        for hand, sign in (("right", 1), ("left", -1)):
            d, _, _ = self.one(hand=hand)
            r = P.call(self.e, d)
            self.assertAlmostEqual(turns(self.e, d, (15, 20, 0)), sign, delta=0.1)

    def test_blind_with_the_drill_deeper_and_a_head(self):
        d, h, th = self.one(t=20, depth=8)
        D.get(d, h)["depth"] = 12
        v = 48000 - H.removed(th, 8) - PI * (th["minor"] / 2) ** 2 * 4
        self.ok(d, v, rel=2e-6)
        D.get(d, h).update(H.with_head(D.get(d, h), "bore"))
        hd = D.get(d, h)["head"]
        D.get(d, h)["thread"]["depth"], D.get(d, h)["depth"] = 14, 16
        self.ok(d, 48000 - H.removed(th, 14 - hd["h"]) - PI * (th["minor"] / 2) ** 2 * 2 - PI * (hd["d"] / 2) ** 2 * hd["h"], rel=1e-5)

    def test_a_mirror_keeps_the_hand_that_was_asked(self):
        d, h, th = self.one()
        m = D.add(d, "mirror", of=[h], plane="YZ", offset=30)
        r = self.ok(d, 24000 - 2 * H.removed(th, 10), rel=4e-6)
        self.assertAlmostEqual(turns(self.e, d, (45, 20, 0)), 1, delta=0.1)
        self.assertEqual([t["left"] for t in r["threads"]], [False, False])
        D.add(d, "mirror", of=[m], plane="XZ", offset=-20)                  # el espejo del espejo cae en el mismo sitio
        self.assertTrue(P.call(self.e, d)["body"]["valid"])

    def test_mirroring_the_whole_part_turns_it_and_says_so(self):
        d, h = drilled(self.e, **H.with_thread(H.plain(), "M", "M6", make="model", gap=0))
        D.add(d, "mirror", of="body", plane="YZ", offset=60)
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertAlmostEqual(turns(self.e, d, (105, 20, 0)), -1, delta=0.1)
        self.assertEqual([(t["left"], t["want"]) for t in r["threads"]], [(False, False), (True, False)])
        self.assertIn("al revés", " ".join(X.threads_say(r["threads"])))

    def test_too_many_turns(self):
        d, _, _ = self.one(size="M3", t=60)
        self.bad(d, "vueltas", "para el taller")

    def test_times(self):
        t0 = time.time()
        d, h, th = self.one(at=((6, 8),))
        P.call(self.e, d)
        t1 = time.time()
        D.add(d, "linear", of=[h], dir="X", count=5, step=12, dir2="Y", count2=2, step2=24)
        r = self.ok(d, 24000 - 10 * H.removed(th, 10), rel=1e-5)
        t2 = time.time()
        print(f"\nuna M6 × 10 modelada: {t1 - t0:.2f} s; diez en un patrón: {t2 - t1:.2f} s más")
        self.assertEqual(len(r["threads"]), 10)
        self.assertLess(t2 - t0, 60)


class Vista(Base):
    """«Simplificada» y «detallada» solo cambian lo que se ve."""

    def both(self, d):
        return tuple(self.e.call("rebuild", {**D.plan(d), "topology": True, "mesh": {"deflection": 0.05, "angle": 10}, "simple": k}) for k in (True, False))

    def test_the_simple_one_is_the_plain_hole_and_says_so(self):
        d, h = drilled(self.e, **H.with_thread(H.plain(), "M", "M6", make="model", gap=0))
        th = H.resolve(D.get(d, h), {})["thread"]
        a, b = self.both(d)
        self.assertEqual((a["failed"], a["simple"], b["failed"], b["simple"]), ([], True, [], False))
        self.assertAlmostEqual(a["body"]["volume"], 24000 - PI * (th["minor"] / 2) ** 2 * 10, places=6)
        self.assertLess(abs(b["body"]["volume"] - 24000 + H.removed(th, 10)), 0.05)
        self.assertEqual(a["threads"], b["threads"])
        self.assertLess(a["mesh"]["tris"] * 10, b["mesh"]["tris"])

    def test_what_is_chosen_in_one_view_is_there_in_the_other(self):
        """Un chaflán en la boca, elegida con la hélice a la vista o sin ella, es el mismo y sale en las dos."""
        got = []
        for k in (0, 1):
            d, h = drilled(self.e, **H.with_thread(H.plain(), "M", "M6", make="model", gap=0))
            r = self.both(d)[k]
            rim = next(e for e in r["topology"]["edges"] if e["ref"] and abs(e["mid"][2] - 10) < 1e-6 and math.dist(e["mid"][:2], (15, 20)) < 4)
            D.add(d, "chamfer", distance=0.8, edges=[rim["ref"]])
            a, b = self.both(d)
            self.assertEqual((a["failed"], b["failed"]), ([], []))
            got.append((a["body"]["volume"], b["body"]["volume"]))
        self.assertEqual(got[0], got[1])

    def test_a_plugged_hole_is_not_threaded_through_the_plug(self):
        d, h = drilled(self.e, t=20, **H.with_thread(H.plain(), "M", "M6", make="model", gap=0))
        th = H.resolve(D.get(d, h), {})["thread"]
        sk, _ = P.circle_sketch([((15, "15"), (20, "20"), (2.7, "2.7"))])
        D.add(d, "extrude", sketch=D.add(d, "sketch", plane="XY", sketch=sk), op="add", distance=8)
        r = self.both(d)[1]
        self.assertEqual(r["failed"], [])
        self.assertLess(abs(r["body"]["volume"] - (48000 - H.removed(th, 12))), 0.1)

    def test_any_place_and_any_turn(self):
        """OCCT devolvía piezas válidas sin el surco según dónde empezara la vuelta: en círculo, cada una empieza en un sitio."""
        d, h = drilled(self.e, at=((30, 8),), **H.with_thread(H.plain(), "M", "M6", make="model", gap=0))
        th = H.resolve(D.get(d, h), {})["thread"]
        ax = P.circle_sketch([((30, "30"), (20, "20"), (3, "3"))])[0]
        D.add(d, "extrude", sketch=D.add(d, "sketch", plane="XY", sketch=ax), op="cut", distance=10)
        r = self.both(d)[0]
        wall = next(f for f in r["topology"]["faces"] if f["kind"] == "cylinder" and abs(f["radius"] - 3) < 1e-9)
        D.add(d, "circular", of=[h], axis={"face": wall["ref"]}, count=7, angle=360)
        r = self.both(d)[1]
        self.assertEqual((r["failed"], len(r["threads"])), ([], 7))
        self.assertLess(abs(r["body"]["volume"] - (24000 - PI * 90 - 7 * H.removed(th, 10))), 0.3)

    def test_the_halo(self):
        m = {"make": "tap", "left": False, "want": False, "major": 6.0, "pitch": 1.0, "r": 2.5, "at": (15, 20, 10), "n": (0, 0, -1), "from": 0, "to": 8,
             "through": False}
        got = HA.parts([m], False, "#111111", "#222222")
        self.assertEqual({p["color"] for p in got}, {"#111111"})
        rim = got[0]["seg"].reshape(-1, 3)
        np.testing.assert_allclose(np.hypot(rim[:, 0] - 15, rim[:, 1] - 20), 3)
        self.assertAlmostEqual(min(p["seg"][..., 2].min() for p in got), 2)      # hasta el fondo de la rosca
        self.assertEqual(HA.parts([{**m, "make": "model"}], False, "#111111", "#222222"), [])
        turned = HA.parts([{**m, "make": "model", "left": True}], True, "#111111", "#222222")
        self.assertEqual({p["color"] for p in turned}, {"#222222"})


class Exportar(Base):
    def test_what_travels(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, h = drilled(self.e, **H.with_thread(H.plain(), "M", "M6"))
            rep = X.export(self.e, d, os.path.join(tmp, "a.step"))
            self.assertIn("NO", " ".join(rep["threads"]))
            self.assertIn("M6", " ".join(rep["threads"]))
            D.get(d, h)["thread"].update(make="model", gap=0.2)
            for ext in ("step", "stl", "3mf"):
                rep = X.export(self.e, d, os.path.join(tmp, "b." + ext))
                self.assertTrue(rep["closed"])
                self.assertIn("va en la geometría", " ".join(rep["threads"]))


if __name__ == "__main__":
    unittest.main()
