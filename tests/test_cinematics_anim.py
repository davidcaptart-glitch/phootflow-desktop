"""CINEMATICS: objetos y luces que cambian en el tiempo (`cinematics.anim`), sin Qt."""
import json
import tempfile
import unittest
from fractions import Fraction as F

import numpy as np
from PySide6.QtGui import QImage

import cinematics.anim as A
import cinematics.bring as BR
import cinematics.camera as C
import cinematics.film as X
import cinematics.model as M
import cinematics.ops as O
from cinematics.store import STORE
from render3d import scene as SC
from render3d import scene_doc as SD
from tools.captura_cinematics import demo


class Anim(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = tempfile.mkdtemp()
        demo(cls.cfg)
        doc = M.new_project()
        cls.blobs = STORE.blobs(cls.cfg, doc["id"])
        BR.add(doc, cls.blobs, BR.read(cls.cfg, BR.rows(cls.cfg, "scene")[0]))
        cls.base = doc

    def setUp(self):
        self.doc = M.clone(self.base)
        self.sc = SD.resolve(self.doc["scene"], self.blobs)[0]
        self.cap = next(n["id"] for n in self.sc["nodes"] if n["name"] == "Tapón")
        self.all = M.objects(self.doc)[0]["id"]

    def world(self, t, nid=None):
        now = A.pose(self.doc, self.sc, t)
        return np.asarray(SC.world_matrices(now)[nid or self.cap], float), now

    def test_nothing_moves_without_tracks(self):
        self.assertIs(A.pose(self.doc, self.sc, 1), self.sc)

    def test_turn_goes_round_its_own_centre(self):
        A.set_move(self.doc, self.sc, self.cap, "turn", 0, 4)
        c = C.center(self.sc, self.cap)
        w0, wq = self.world(0)[0], self.world(1)[0]
        self.assertTrue(np.allclose(self.world(4)[0], w0, atol=1e-6))                      # una vuelta entera
        self.assertFalse(np.allclose(wq, w0, atol=1e-3))
        for t in (0, 1, F(5, 2)):
            self.assertTrue(np.allclose(C.center(self.world(t)[1], self.cap), c, atol=.5))
        self.assertTrue(np.allclose((wq @ np.linalg.inv(w0))[:3, :3], A.rotation([0, 90, 0]), atol=1e-6))

    def test_the_eye_takes_it_out_of_the_film(self):
        import cinematics.to_video as TV
        sid = self.doc["shots"][0]["id"]
        was = TV.sig(self.doc, sid)
        inside = {i for i in SC.children(self.sc, [self.all])}
        O.show(self.doc, self.all, False)
        now = SD.resolve(self.doc["scene"], self.blobs)[0]
        self.assertFalse(inside & {n["id"] for n in SC.visible_nodes(A.pose(self.doc, now, 1))})
        self.assertNotEqual(TV.sig(self.doc, sid), was)                                    # Video avisa de que el plano ha cambiado
        O.show(self.doc, self.all, True)
        self.assertEqual(TV.sig(self.doc, sid), was)
        self.assertTrue(M.objects(self.doc))

    def test_numbered_photos_whole_or_nothing(self):
        import os
        from types import SimpleNamespace as NS
        d, n = tempfile.mkdtemp(), len(X.times(self.doc))
        img = QImage(6, 4, QImage.Format_RGB32)
        img.fill(0)
        t = {"sid": "", "folder": d, "name": "Faro", "quality": "draft"}

        def broken(*_a):
            yield img
            raise RuntimeError("se cortó")
        with self.assertRaises(RuntimeError):
            X._photos(NS(doc=self.doc, task=t, sc=self.sc, stills=broken))
        self.assertEqual(os.listdir(d), [])
        good = NS(doc=self.doc, task=t, sc=self.sc, stills=lambda _f, k, *_a: (img for _ in range(k)))
        for name in ("Faro", "Faro-2"):                                                     # la segunda no pisa la primera
            out = X._photos(good)
            self.assertEqual(os.path.basename(out), name)
            got = sorted(os.listdir(out))
            self.assertEqual((len(got), got[0]), (n, "Faro_0001.png"))

    def test_how_each_shot_goes(self):
        from types import SimpleNamespace as NS
        self.doc["shots"] = self.doc["shots"][:2]
        ids = [s["id"] for s in self.doc["shots"]]
        a, b = (len(X.times(self.doc, i)) for i in ids)
        e = X.Export(None, self.doc, "", "Faro")
        job = lambda ts, p, **kw: NS(progress=p, data={"d": {"doc": M.to_json(self.doc), "tasks": ts}, **kw})
        for p, want in ((0, (0, 0)), (.98 * a / 2 / (a + b), (a // 2, 0)), (.98 * (a + 3) / (a + b), (a, 3)), (1, (a, b))):
            e.job = job([e.task], p)
            got = e.shots()
            self.assertEqual([got[i][1] for i in ids], [a, b])
            for i, w in zip(ids, want):
                self.assertAlmostEqual(got[i][0], w, delta=1)
        ts = [{"kind": "shot", "sid": i, "done": k == 0} for k, i in enumerate(ids)]
        e.job = job(ts, .5 + .49 / 2, index=1)
        self.assertEqual([e.shots()[i][0] for i in ids], [a, b // 2])
        e.job = job(ts[:1], .1, paused=True)
        self.assertEqual((e.shots()[ids[0]], e.paused), ((a, a), True))

    def test_two_turns_are_two_turns(self):
        A.set_move(self.doc, self.sc, self.cap, "turn", 0, 4, -1)
        A.set_amount(self.doc, self.cap, 720)
        self.assertEqual(A.amount(A.track(self.doc, self.cap)), (-1, 720))
        self.assertAlmostEqual(A.value(A.track(self.doc, self.cap), 2)["turn"][1], -360)

    def test_lift_slide_and_show(self):
        c = C.center(self.sc, self.cap)
        A.set_move(self.doc, self.sc, self.cap, "lift", 1, 3, 1, 40)
        got = [C.center(self.world(t)[1], self.cap) - c for t in (0, 1, 2, 3, 9)]
        self.assertTrue(np.allclose([g[1] for g in got], [0, 0, 20, 40, 40], atol=1e-3))
        A.set_move(self.doc, self.sc, self.cap, "slide", 1, 3, -1, 30)
        self.assertAlmostEqual(float((C.center(self.world(3)[1], self.cap) - c)[0]), -30, places=3)
        A.set_move(self.doc, self.sc, self.cap, "show", 0, 1)
        lo, hi = C.box(self.world(0)[1], self.cap)
        self.assertLess(float((hi - lo).max()), .1)
        self.assertTrue(np.allclose(self.world(1)[0], self.world(9)[0]))
        self.assertEqual(len(self.doc["tracks"]), 1)                                        # uno por objeto

    def test_a_part_moves_inside_what_moves(self):
        A.set_move(self.doc, self.sc, self.all, "slide", 0, 2, 1, 100)
        A.set_move(self.doc, self.sc, self.cap, "lift", 0, 2, 1, 50)
        d = C.center(self.world(2)[1], self.cap) - C.center(self.sc, self.cap)
        self.assertTrue(np.allclose(d, [100, 50, 0], atol=1e-3))

    def test_placing_by_hand_comes_back_exact(self):
        """Lo que se deja con el asa es lo que se ve a esa hora, girado, movido y agrandado."""
        A.set_move(self.doc, self.sc, self.all, "turn", 0, 4)
        A.add_key(self.doc, self.sc, self.cap, 0)
        now = self.world(3)[1]
        m = np.asarray(SC.node(now, self.cap)["matrix"], float)
        want = np.eye(4)
        want[:3, :3] = A.rotation([20, 75, -10])
        want[:3, 3] = [12, 60, -7]
        want = want @ m @ np.diag([1.5, 1.2, 1.5, 1])
        k = A.set_pose(self.doc, self.sc, self.cap, 3, want)
        self.assertEqual(k["t"], 3)
        self.assertTrue(np.allclose(SC.node(self.world(3)[1], self.cap)["matrix"], want, atol=1e-3))
        self.assertEqual(self.doc["scene"], self.base["scene"])                              # su sitio de partida no cambia

    def test_angles_stay_close(self):
        rng = np.random.default_rng(3)
        for _ in range(300):
            near = rng.uniform(-900, 900, 3)
            v = near + rng.uniform(-40, 40, 3)
            self.assertTrue(np.allclose(A.rotation(A.angles(A.rotation(v), near)), A.rotation(v), atol=1e-6))
        self.assertAlmostEqual(A.angles(A.rotation([0, 370, 0]), [0, 350, 0])[1], 370)

    def test_without_a_track_it_is_its_place(self):
        m = np.asarray(SC.node(self.sc, self.all)["matrix"], float)
        m = m.copy()
        m[0, 3] += 25
        self.assertIsNone(A.set_pose(self.doc, self.sc, self.all, 2, m))
        self.assertFalse(self.doc["tracks"])

    def test_a_light_goes_on(self):
        li = self.doc["scene"]["lights"][0]
        A.switch(self.doc, li["id"], 1, True)

        def now(t):
            return next(x for x in A.pose(self.doc, self.sc, t)["lights"] if x["id"] == li["id"])
        self.assertFalse(now(0)["on"])
        self.assertLess(now(F(6, 5))["ev"], li["ev"])
        self.assertEqual((now(2)["on"], now(2)["ev"]), (li.get("on", True), li["ev"]))
        A.switch(self.doc, li["id"], 3, False)
        self.assertFalse(now(4)["on"])
        self.assertEqual(len(A.track(self.doc, li["id"])["keys"]), 4)

    def test_it_follows_its_shot(self):
        """Lo que pasa durante un plano sigue pasando en él si cambia de duración o de sitio."""
        a, b = (s["id"] for s in self.doc["shots"])
        da, db = (s["dur"] for s in self.doc["shots"])
        A.set_move(self.doc, self.sc, self.cap, "turn", da, da + db)                        # todo el segundo
        A.set_move(self.doc, self.sc, self.all, "slide", 0, da)                             # todo el primero

        def times():
            return [[k["t"] for k in A.track(self.doc, i)["keys"]] for i in (self.cap, self.all)]
        O.set_dur(self.doc, a, da * 2)
        self.assertEqual(times(), [[da * 2, da * 2 + db], [0, da * 2]])
        O.place_shot(self.doc, b, 0)
        self.assertEqual(times()[0], [0, db])
        self.assertEqual(times()[1], [db, db + da * 2])
        O.remove_shot(self.doc, b)
        self.assertIsNone(A.track(self.doc, self.cap))                                      # su plano se ha ido
        self.assertEqual([k["t"] for k in A.track(self.doc, self.all)["keys"]], [0, da * 2])

    def test_a_long_movement_survives_a_removed_shot(self):
        a, b = (s["id"] for s in self.doc["shots"])
        A.set_move(self.doc, self.sc, self.cap, "turn", 0, M.duration(self.doc))
        O.remove_shot(self.doc, b)
        self.assertEqual([k["t"] for k in A.track(self.doc, self.cap)["keys"]], [0, M.find(self.doc, a)["dur"]])

    def test_points_in_time(self):
        A.set_move(self.doc, self.sc, self.cap, "lift", 0, 2)
        tr = A.track(self.doc, self.cap)
        A.move_key(self.doc, tr["id"], tr["keys"][0]["id"], 99)
        self.assertEqual(tr["keys"][0]["t"], 2 - M.frame_dur(self.doc))                     # no se salta al de al lado
        A.move_track(self.doc, tr["id"], -50)
        self.assertEqual(tr["keys"][0]["t"], 0)
        for k in list(tr["keys"]):
            A.remove_key(self.doc, tr["id"], k["id"])
        self.assertFalse(self.doc["tracks"])

    def test_saved_whole_and_cleaned(self):
        A.set_move(self.doc, self.sc, self.cap, "turn", 0, 2)
        A.switch(self.doc, self.doc["scene"]["lights"][0]["id"], 1, True)
        again = M.normalize(json.loads(json.dumps(M.to_json(self.doc))))
        self.assertEqual(again["tracks"], self.doc["tracks"])
        bad = M.to_json(self.doc)
        bad["tracks"] += [{"on": "nadie", "keys": [{"t": "0"}]}, 7, {"on": self.all, "keys": [{"t": "x", "at": "?", "size": [0, "a", 2]}]}, dict(bad["tracks"][0])]
        got = M.normalize(bad)["tracks"]
        self.assertEqual([t["on"] for t in got], [t["on"] for t in again["tracks"]] + [self.all])
        self.assertEqual(got[-1]["keys"][0]["size"], [A.TINY, 1.0, 2.0])

    def test_gone_objects_take_their_movement(self):
        A.set_move(self.doc, self.sc, self.cap, "turn", 0, 2)
        BR.remove(self.doc, [self.all])
        self.assertFalse(self.doc["tracks"])

    def test_the_camera_follows_what_moves_and_the_film_too(self):
        A.set_move(self.doc, self.sc, self.all, "slide", 0, 2, 1, 200)
        s = self.doc["shots"][0]
        O.set_move(self.doc, s["id"], "follow", self.all)
        got = list(X.takes(self.doc, self.sc, [F(0), F(2)]))
        self.assertGreater(got[1][1]["view"]["target"][0] - got[0][1]["view"]["target"][0], 150)
        self.assertFalse(np.allclose(SC.node(got[0][0], self.all)["matrix"], SC.node(got[1][0], self.all)["matrix"]))
        still = X._as_it_is(self.doc, got[1][0])
        self.assertTrue(np.allclose(SC.node(still, self.all)["matrix"], SC.node(got[1][0], self.all)["matrix"]))


if __name__ == "__main__":
    unittest.main()
