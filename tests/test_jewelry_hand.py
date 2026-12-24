"""Joyería ↔ FORMS: qué vuelve, qué no se pierde y qué pasa al cambiar el aro (D-370, D-373). Con el motor, de verdad."""
import copy
import math
import unittest

import numpy as np

from forms import doc as D
from forms import engine as E
from jewelry import gems as G
from jewelry import hand as HD
from jewelry import make as MK
from jewelry import project as PJ
from jewelry import rings as R
from jewelry import shop as SH
from tests import forms_parts as P
from tests.test_jewelry_gems import FULL, SOL

RING = R.clean(SOL)


def sent(ring, sink=R.SINKS[0]) -> dict:
    return D.clean_part(D.first(R.document(ring, sink=sink)))


def gems_op(part, ring, deg=38.0, **kw) -> str:
    """Una hilera engastada en el lomo del aro."""
    v, a = R.values(ring), math.radians(deg)
    ro = v["aro_fuera"]
    edge = next(e["id"] for e in part["features"][0]["sketch"]["entities"] if e["type"] == "arc")
    fid = part["features"][1]["id"]
    return D.add(part, "gems", **{"face": {"names": [f"{fid}/side/{edge}"]}, "start": [ro * math.sin(a), 0, ro * math.cos(a)], "d": [math.cos(a), 0, -math.sin(a)],
                                  "count": 3, "w": 1.4, "w2": 1.2, "gap": 0.13, "hold": "beads", "both": True, "gem": "sapphire", **kw})


class Receta(unittest.TestCase):
    def test_nothing_changed_leaves_no_trace(self):
        for ring in (RING, R.clean(FULL)):
            back, said = HD.take(ring, sent(ring), {}, R.SINKS[0])
            self.assertEqual((back, said["named"], said["extras"], said["changed"]), (ring, [], 0, 0))

    def test_named_measures_come_back_to_their_knobs(self):
        p = sent(FULL)
        p["params"]["ancho"] = {"value": 2.8}
        p["params"]["piedra"] = {"value": 6.2}
        p["params"]["hilera_hueco"] = {"value": 0.2}
        back, said = HD.take(R.clean(FULL), p, {}, R.SINKS[0])
        self.assertEqual((back["band"]["width"], back["stone"]["w"], [g["gap"] for g in back["groups"] if g["kind"] == "row"]), (2.8, 6.2, [0.2]))
        self.assertEqual(sorted(said["named"]), ["ancho", "hilera_hueco", "piedra"])
        self.assertFalse(HD.made(back))

    def test_a_measure_joyeria_does_not_admit_stays_in_forms(self):
        p = sent(RING)
        p["params"]["ancho"] = {"value": 40.0}
        back, _s = HD.take(RING, p, {}, R.SINKS[0])
        self.assertEqual((back["band"]["width"], HD.form(back)["params"]), (2.4, {"ancho": {"value": 40.0}}))
        self.assertEqual(R.build(back)["params"]["ancho"], {"value": 40.0})

    def test_what_was_added_goes_on_another_recipe(self):
        p = sent(RING)
        a = gems_op(p, RING)
        b = D.add(p, "fillet", radius=0.1, edges=[{"ends": [[["f2/side/e9"], [f"{a}/seat0/1"]]], "near": [0, 0, 0]}])
        back, said = HD.take(RING, p, {}, R.SINKS[0])
        self.assertEqual((said["extras"], said["changed"]), (2, 0))
        self.assertEqual(sent(back)["features"], p["features"])                               # ida y vuelta, idéntica
        cast = {"out": 0.1, "in": 0.1, "extra": 0.4, "seat": "cut"}
        c = R.build(back, cast=cast)
        op, fil = c["features"][-2:]
        self.assertEqual((op["type"], op["make"]), ("gems", {"polish": 0.1, "extra": 0.4, "seat": "cut"}))
        self.assertIn(op["id"] + "/seat0/1", str(fil["edges"]))
        self.assertNotIn(b, [f["id"] for f in R.base(RING, cast=cast)["features"]])
        self.assertEqual(R.clean(back), back)
        again, _s = HD.take(back, sent(back), {}, R.SINKS[0])                                 # otro viaje sin tocar nada: igual
        self.assertEqual(HD.form(again), HD.form(back))

    def test_what_was_added_does_not_ask_the_workshop_for_more(self):
        from jewelry import versions as V
        p = sent(RING)
        D.add(p, "fillet", radius=0.1, edges=[{"ends": [[["f2/side/e9"], ["f2/side/e8"]]], "near": [0, 0, 0]}])
        back, _s = HD.take(RING, p, {}, R.SINKS[0])
        shop = SH.new("Prueba")
        for k, v in {"polish_out": 0.1, "polish_in": 0.05, "extra": 0.4, "seat_mode": "cut"}.items():
            SH.put(shop, k, v)
        SH.put(shop, "shrink", 1.5, RING["metal"])
        self.assertEqual(V.missing(back, shop), [])
        self.assertTrue(any("sin metal de más" in t for t in V.applied(back, shop)))

    def test_touching_our_own_steps_is_kept_and_said(self):
        p = sent(RING)
        p["features"][-1]["off"] = True
        back, said = HD.take(RING, p, {}, R.SINKS[0])
        self.assertEqual((said["changed"], HD.bent(back)), (1, True))
        self.assertTrue(R.build(back)["features"][-1]["off"])
        self.assertEqual(R.build(back, cast={"out": 0.1, "in": 0.05, "extra": 0.4, "seat": "cut"})["params"]["pulido_dentro"], {"value": 0.05})

    def test_forms_shows_our_gems_where_they_are(self):
        from forms import gems as FG
        for ring in (RING, R.clean(FULL), R.clean({"size": 54, "groups": [{"kind": "row", "count": 7, "stone": {"w": 1.5}}]})):
            p = sent(ring)
            got = FG.standing(p, D.values(p))
            want = R.stones_at(ring)
            self.assertEqual(len(got), len(want))
            far = [min(math.dist(a["o"], b["at"]) for b in want) for a in got]
            self.assertLess(max(far), 1e-9)

    def test_named_versions_are_never_thrown_away(self):
        import shutil
        import tempfile
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        d = PJ.new(ring=RING)
        PJ.STORE.save(cfg, d)
        PJ.STORE.snapshot(cfg, d, "Antes de FORMS")
        for _ in range(PJ.STORE.keep_versions + 5):
            PJ.STORE.snapshot(cfg, d)
        rows = PJ.STORE.versions(cfg, d["id"])
        self.assertIn("Antes de FORMS", [r["label"] for r in rows])
        self.assertEqual(len(rows), PJ.STORE.keep_versions + 1)      # las últimas, y la que tiene nombre

    def test_two_versions_at_the_same_instant(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as cfg:
            d = PJ.new(ring=RING)
            t = iter([1000.0, 1000.0, 1000.0, 1000.002])
            with mock.patch("workspaces.project_store.time.time", lambda: next(t, 1000.003)):
                PJ.STORE.snapshot(cfg, d, "Antes de FORMS")
                PJ.STORE.snapshot(cfg, d)
            self.assertEqual([r["label"] for r in PJ.STORE.versions(cfg, d["id"])], ["", "Antes de FORMS"])


@unittest.skipUnless(P.HAS, P.WHY)
class DeVerdad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()
        p = sent(RING)
        gems_op(p, RING)
        r = cls.e.call("rebuild", {**D.plan(p), "topology": False})
        assert not r["failed"], r["failed"]
        cls.ring, _s = HD.take(RING, p, r["gems"], R.SINKS[0])

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def test_the_gems_set_in_forms_count_everywhere(self):
        r = self.ring
        self.assertEqual((G.total(r), len(r["extra"])), (7, 6))
        self.assertEqual(sum(n for _s, n in G.stones(r)), 7)
        self.assertGreater(G.carats(r), G.carats(RING))
        self.assertEqual(HD.rows(r), [("Aro y 1 gema", "Joyería", "jewelry"), ("6 zafiros", "FORMS", "forms")])
        self.assertEqual(len(MK.stone_meshes(r)), 7)

    def test_finished_and_cast_in_two_sizes(self):
        shop = SH.new("Prueba")
        for k, v in {"polish_out": 0.1, "polish_in": 0.05, "extra": 0.4, "seat_mode": "cut"}.items():
            SH.put(shop, k, v)
        for size in (54.0, 58.0):
            r = R.resized(self.ring, size)
            arc = [math.atan2(g["o"][0], g["o"][2]) * R.values(r)["aro_fuera"] for g in r["extra"]]
            was = [math.atan2(g["o"][0], g["o"][2]) * R.values(self.ring)["aro_fuera"] for g in self.ring["extra"]]
            self.assertLess(np.abs(np.array(arc) - was).max(), 1e-9)                          # la misma distancia por fuera
            job = MK.Job(self.e, {**PJ.new(ring=RING), "ring": r}, shop)
            a, b = job.finished(), job.cast()
            self.assertGreater(b.volume, a.volume)
            self.assertAlmostEqual(MK.inner_size(a.pos), size, delta=0.02)
            for g in r["extra"]:                                                              # en cada gema no hay metal: su sitio está vacío
                d = np.linalg.norm(a.pos - np.array(g["o"]), axis=1)
                self.assertGreater(d.min(), 0.1 * g["stone"]["w"])
                self.assertLess(d.min(), 0.6 * g["stone"]["w"])


if __name__ == "__main__":
    unittest.main()
