"""Joyería ↔ SCULPT: el relieve se guarda aparte, lo bloqueado no se toca y en otra talla se estira con el aro (D-370, D-373)."""
import json
import math
import os
import shutil
import tempfile
import unittest

import numpy as np

from forms import engine as E
from forms import export as X
from jewelry import hand as HD
from jewelry import make as MK
from jewelry import project as PJ
from jewelry import quick as Q
from jewelry import relief as RL
from jewelry import rings as R
from jewelry import shop as SH
from sculpt import brush as B
from sculpt import mesh as SM
from sculpt import remesh as RM
from sculpt import store as SST
from tests import forms_parts as P

RING = R.clean({"size": 54.0, "metal": "gold750y", "band": {"type": "half_round", "width": 2.8, "thick": 1.8}, "stone": {"w": 6.0}, "setting": {"type": "prongs", "count": 6, "prong": 0.9}})


def shop() -> dict:
    s = SH.new("Prueba")
    for k, v in {"polish_out": 0.1, "polish_in": 0.05, "extra": 0.4, "seat_mode": "cut"}.items():
        SH.put(s, k, v)
    return s


def pencil(m, pid, deg, y=0.0, n=9, size=0.3):
    """Un trazo de «Dibujar» a lo largo del aro."""
    s = B.Sculptor(m, pid)

    def at(d):
        a = math.radians(d)
        return s.pick(RL.up(np.array([20 * math.sin(a), y, 20 * math.cos(a)])), RL.up(np.array([-math.sin(a), 0, -math.cos(a)])))
    h = at(deg)
    st = s.stroke(B.Brush("draw", size, 0.6), h["point"], h["normal"])
    for k in range(1, n):
        h = at(deg + k)
        st.move(h["point"], h["normal"])
    st.end()


class Partir(unittest.TestCase):
    def test_split_keeps_it_closed_and_in_place(self):
        p, t = RL._whole(*[x for x in Q.mesh({"size": 54})["band"][:2]])
        q, s = RM.split_long(p, t, lambda p, u: np.linalg.norm(p[u[:, 0]] - p[u[:, 1]], axis=1) > 0.4)
        self.assertTrue(SM.closed(t) and SM.closed(s))
        self.assertGreater(len(s), len(t))
        self.assertAlmostEqual(SM.volume(p, t), SM.volume(q, s), places=6)

    def test_points_almost_the_same_are_still_two_in_a_stl(self):
        a = np.array([[12.5, 3.0, 1.0], [12.5 + 1e-9, 3.0, 1.0], [12.5, 3.0 + 1e-9, 1.0], [-7.0, 0.0, 1.0]])
        p = MK.distinct(a)
        self.assertEqual(len(np.unique(p, axis=0)), 4)
        self.assertLess(np.abs(p - a).max(), 5e-6)
        far = np.random.default_rng(1).random((50, 3)) * 10
        self.assertTrue((MK.distinct(far) == far.astype(np.float32)).all())

    def test_missing_file_is_said(self):
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        with self.assertRaisesRegex(ValueError, "Falta el archivo del relieve"):
            RL.load(cfg, "0" * 64)
        self.assertEqual([i.code for i in RL.issues({**RING, "hand": {"relief": "0" * 64}}, shop(), cfg)], ["relief_lost"])


@unittest.skipUnless(P.HAS, P.WHY)
class DeVerdad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg, cls.e = tempfile.mkdtemp(), E.Engine()
        job = MK.Job(cls.e, PJ.new(ring=RING), shop())
        m = RL.figure(RING, job.rough(), "Anillo")
        SST.save(cls.cfg, m)
        cls.m, note = SST.open(cls.cfg, m.doc["id"])
        assert not note, note
        cls.pid = cls.m.doc["jewel"]["part"]
        pencil(cls.m, cls.pid, 100)
        pencil(cls.m, cls.pid, 170, 0.5)
        cls.r, cls.said = RL.take(cls.m)
        cls.sha = RL.save(cls.cfg, cls.r)
        cls.ring = {**RING, "hand": {"relief": cls.sha}}

    @classmethod
    def tearDownClass(cls):
        cls.e.close()
        shutil.rmtree(cls.cfg, ignore_errors=True)

    def job(self, ring):
        return MK.Job(self.e, {**PJ.new(ring=RING), "ring": R.clean(ring)}, shop(), cfg=self.cfg)

    def test_gems_prongs_and_finger_are_locked(self):
        m = self.m.mesh(self.pid)
        p = RL.down(m["rest"])
        inside = np.hypot(p[:, 0], p[:, 2]) < R.values(RING)["aro_dentro"] + 0.01
        self.assertTrue((m["mask"][inside] > 0.99).all())
        self.assertTrue((m["mask"][p[:, 2] > R.values(RING)["aro_fuera"] + 0.6] > 0.99).all())
        self.assertLess((m["mask"] > 0.99).mean(), 0.8)
        gems = next(q for q in self.m.doc["parts"] if q["id"] != self.pid)
        self.assertTrue(gems["locked"])

    def test_what_was_moved_there_does_not_come_back(self):
        m, _n = SST.open(self.cfg, self.m.doc["id"])
        x = m.mesh(m.doc["jewel"]["part"])
        x["pos"] = x["pos"].copy()
        i = int(np.argmax(x["pos"][:, 1]))                                                    # la punta de una garra, a la fuerza
        x["pos"][i] += 0.3
        r, said = RL.take(m)
        self.assertAlmostEqual(said["blocked"], 0.3 * math.sqrt(3), places=3)
        self.assertIsNone(r)

    def test_on_the_piece_in_three_sizes(self):
        high = {}
        for size in (54.0, 48.0, 62.0):
            r = R.resized(self.ring, size)
            self.assertEqual(HD.relief(r), self.sha)
            j = self.job(r)
            for which, cast in (("finished", None), ("cast", True)):
                s, bare = j._get(which), j._made[which + "_bare"]
                self.assertTrue(X.check(s.pos, s.tri)["closed"])
                self.assertGreater(s.volume, bare.volume)
                self.assertAlmostEqual(MK.inner_size(s.pos), MK.inner_size(bare.pos), places=6)
                self.assertAlmostEqual(s.pos[:, 2].max(), bare.pos[:, 2].max(), places=6)     # las garras, donde estaban
                rr = np.hypot(s.pos[:, 0], s.pos[:, 2])
                far = s.pos[:, 2] < 0.3 * rr
                high[size, which] = rr[far].max() - np.hypot(bare.pos[:, 0], bare.pos[:, 2])[bare.pos[:, 2] < 0.3 * np.hypot(bare.pos[:, 0], bare.pos[:, 2])].max()
                a = np.degrees(np.arctan2(s.pos[:, 0], s.pos[:, 2]))[far & (rr > rr[far].max() - 0.03)]
                self.assertTrue(((np.abs(a) > 95) & (np.abs(a) < 185)).all(), (a.min(), a.max()))     # en el mismo ángulo
        self.assertGreater(min(high.values()), 0.05)
        self.assertLess(max(high.values()) - min(high.values()), 0.02)                        # la altura no cambia con la talla

    def test_moving_the_whole_part_is_not_relief(self):
        m, _n = SST.open(self.cfg, self.m.doc["id"])
        pencil(m, self.pid, 100)
        was, _s = RL.take(m)
        m.change(self.pid, depth=2.0)
        again, _s = RL.take(m)
        self.assertAlmostEqual(float(np.abs(again.rest - was.rest).max()), 0, places=4)
        m.grow(self.pid, 1.1)
        with self.assertRaisesRegex(ValueError, "cambiado de tamaño"):
            RL.take(m)

    def test_going_again_keeps_working_on_it(self):
        j = self.job(self.ring)
        m = RL.figure(self.ring, j.rough(), "Otra vez", RL.load(self.cfg, self.sha))
        again, _s = RL.take(m)
        self.assertAlmostEqual(again.height, self.r.height, delta=0.03)

    def test_issues(self):
        got = {i.code for i in RL.issues(self.ring, shop(), self.cfg)}
        self.assertEqual(got, {"relief"})
        wide = json.loads(json.dumps(self.ring))
        wide["band"]["width"] = 3.4
        self.assertIn("relief_fit", {i.code for i in RL.issues(wide, shop(), self.cfg)})
        a = math.radians(104)
        ro = R.values(RING)["aro_fuera"]
        on = {**self.ring, "extra": [{"id": "z", "of": "+0", "stone": {"cut": "brilliant", "gem": "sapphire", "w": 1.5}, "o": [ro * math.sin(a), 0, ro * math.cos(a)],
                                      "n": [math.sin(a), 0, math.cos(a)], "x": [math.cos(a), 0, -math.sin(a)], "hold": "beads", "under": 0.7, "gap": 0.2}]}
        self.assertIn("relief_over", {i.code for i in RL.issues(R.clean(on), shop(), self.cfg)})
        self.assertIsNotNone(RL.place(self.cfg, self.ring))

    def test_the_file_is_not_touched_by_two_saves(self):
        path = RL._path(self.cfg, self.sha)
        t = os.stat(path).st_mtime_ns
        self.assertEqual(RL.save(self.cfg, self.r), self.sha)
        self.assertEqual(os.stat(path).st_mtime_ns, t)


if __name__ == "__main__":
    unittest.main()
