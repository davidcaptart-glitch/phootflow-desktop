"""CINEMATICS, el esqueleto de una figura (`cinematics.rig`), sin Qt: la piel sigue al hueso, los codos no se aplastan y la mano llega adonde se arrastra."""
import tempfile
import time
import unittest
from fractions import Fraction as F

import numpy as np

import cinematics.anim as A
import cinematics.bring as BR
import cinematics.film as X
import cinematics.model as M
import cinematics.ops as O
import cinematics.poses as P
import cinematics.rig as R
import cinematics.to_video as TV
from render3d import scene as SC
from render3d import scene_doc as SD
from tools.captura_cinematics import person


def volume(pos, tri):
    a, b, c = (pos[tri[:, i]] for i in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


class Rig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sc = SC.new_scene()
        cls.id = person(cls.sc)
        cls.rig = R.guess(cls.sc, cls.id)

    def whole(self, sc):
        """(puntos, triángulos) de toda la figura."""
        ps, ts, n = [], [], 0
        for node, m in R.parts(sc, self.id):
            for p in sc["meshes"][node["mesh"]]["prims"]:
                ps.append(np.asarray(p["pos"], float) @ m[:3, :3].T + m[:3, 3])
                ts.append(np.asarray(p["tri"]) + n)
                n += len(ps[-1])
        return np.concatenate(ps), np.concatenate(ts)

    def test_it_finds_where_the_joints_are(self):
        j = self.rig["joints"]
        for k, want in (("shoulder_l", (185, 1400)), ("elbow_l", (300, 1150)), ("wrist_l", (385, 915)), ("hip_r", (-90, 880)), ("knee_r", (-100, 480)), ("ankle_l", (105, 80)), ("head", (0, 1560))):
            self.assertLess(np.hypot(j[k][0] - want[0], j[k][1] - want[1]), 75, k)
        self.assertGreater(j["toe_l"][2], j["ankle_l"][2] + 100)
        lying = {**self.sc, "nodes": [{**n, "matrix": [[0, 1, 0, 0], [-1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]} for n in self.sc["nodes"]]}
        self.assertIsNotNone(R.guess(lying, self.id))                                       # tumbar la figura no cambia sus propios ejes
        squat = SC.new_scene()
        p = {**self.sc["meshes"][self.sc["nodes"][0]["mesh"]]["prims"][3]}
        p["pos"] = np.asarray(p["pos"]) * [1, .1, 1]
        self.assertIsNone(R.guess(squat, SC.add_object(squat, p, "Mesa")))                  # algo bajo y ancho no es una figura de pie

    def test_every_point_has_its_bones(self):
        p, t = self.whole(self.sc)
        w = R.weights(p, t, self.rig)
        self.assertTrue(np.allclose(w.sum(1), 1) and (w >= 0).all() and ((w > 0).sum(1) <= 4).all())
        i = {b: k for k, b in enumerate(R.ORDER)}
        near = lambda x, y, z=0: np.linalg.norm(p - (x, y, z), axis=1).argmin()
        self.assertGreater(w[near(385, 1000, 60)][i["forearm_l"]], .7)
        self.assertGreater(w[near(100, 700, 110)][i["thigh_l"]], .9)
        side = p[(np.abs(p[:, 1] - 1080) < 40) & (np.abs(p[:, 0]) < 175)]                  # el costado, con el brazo al lado
        ws = R.weights(p, t, self.rig)[[np.linalg.norm(p - q, axis=1).argmin() for q in side[::7]]]
        self.assertLess(ws[:, [i["arm_l"], i["arm_r"], i["forearm_l"], i["forearm_r"]]].sum(1).max(), .05)

    def test_still_is_the_same_scene(self):
        self.assertIs(R.posed(self.sc, self.id, self.rig, {}), self.sc)
        self.assertIs(R.posed(self.sc, self.id, self.rig, {"head": [0, 0, 0]}), self.sc)
        for v in R.joints(self.rig, {}).items():
            self.assertTrue(np.allclose(v[1], self.rig["joints"][v[0]]))

    def test_bent_without_breaking_or_flattening(self):
        p0, t = self.whole(self.sc)
        v0 = volume(p0, t)
        _u, first, back = np.unique(p0, axis=0, return_index=True, return_inverse=True)      # los bordes que comparten dos colores: el mismo punto, dos veces
        back = back.reshape(-1)
        self.assertGreater(len(p0) - len(first), 300)
        for pose, lost in (({"forearm_l": [-90, 0, 0]}, .02), ({"shin_r": [90, 0, 0]}, .03), ({"arm_r": [0, -70, 0]}, .03), ({"forearm_l": [0, 0, 150]}, .02), ({"head": [0, 0, 80]}, .02)):
            now = R.posed(self.sc, self.id, self.rig, pose)
            p, _t = self.whole(now)
            self.assertTrue(np.isfinite(p).all())
            self.assertLess(abs(volume(p, t) / v0 - 1), lost, pose)
            self.assertTrue(np.allclose(p, p[first][back], rtol=0, atol=1e-3), pose)       # las costuras de color no se abren
            for n, _m in R.parts(now, self.id):
                for pr in now["meshes"][n["mesh"]]["prims"]:
                    self.assertTrue(np.allclose(np.linalg.norm(pr["nrm"], axis=1), 1, atol=1e-4))
        self.assertTrue(np.allclose(self.whole(self.sc)[0], p0))                           # la de partida, sin tocar

    def test_what_hangs_goes_along(self):
        j0, j = self.rig["joints"], R.joints(self.rig, {"arm_l": [0, 90, 0]})
        for a, b in (("shoulder_l", "elbow_l"), ("elbow_l", "wrist_l"), ("wrist_l", "hand_l")):
            self.assertAlmostEqual(np.linalg.norm(j[a] - j[b]), np.linalg.norm(np.subtract(j0[a], j0[b])), 4)
        self.assertGreater(j["hand_l"][1], j0["hand_l"][1] + 300)
        self.assertTrue(np.allclose(j["knee_l"], j0["knee_l"]))

    def test_turns_there_and_back(self):
        rnd = np.random.default_rng(3)
        for _ in range(200):
            r = R.rotation(rnd.uniform(-179, 179, 3))
            self.assertTrue(np.allclose(R.rotation(R.turns(r)), r, atol=1e-7))
        for t in ((30, 90, 0), (10, -90, 20)):
            self.assertTrue(np.allclose(R.rotation(R.turns(R.rotation(t))), R.rotation(t), atol=1e-6))

    def test_the_hand_goes_where_it_is_dragged(self):
        s = np.array(self.rig["joints"]["shoulder_l"])
        for to in (s + [250, 100, 200], s + [100, -200, 300], s + [-200, -100, 250], s + [50, 350, 50]):
            pose = R.pull(self.rig, {"chest": [10, 0, 15]}, "hand_l", to)
            self.assertLess(np.linalg.norm(R.joints(self.rig, pose)["wrist_l"] - to), 1)
        far = R.joints(self.rig, R.pull(self.rig, {}, "hand_l", s + [5000, 0, 0]))
        self.assertLess(abs(far["wrist_l"][1] - s[1]), 12)                                # no llega: estirado hacia allí
        up = R.joints(self.rig, R.pull(self.rig, {}, "foot_r", np.array(self.rig["joints"]["ankle_r"]) + [0, 250, 60]))
        self.assertGreater(up["knee_r"][2], self.rig["joints"]["knee_r"][2] + 100)       # la rodilla dobla hacia delante

    def test_the_other_way_round(self):
        pose = {"arm_l": [20, 60, 10], "chest": [5, 8, 30], "move": [10, 20, 30]}
        self.assertEqual(R.flipped(R.flipped(pose)), pose)
        rig = {"joints": {k: list(v) for k, v in self.rig["joints"].items()}}
        for k in list(rig["joints"]):
            if k.endswith("_l"):
                rig = R.mirrored(rig, k)
        a, b = R.joints(rig, pose), R.joints(rig, R.flipped(pose))
        x0 = rig["joints"]["hips"][0]
        for k, v in a.items():
            if k.endswith("_l"):
                self.assertTrue(np.allclose(b[R.other(k)], [2 * x0 - v[0], v[1], v[2]], atol=1e-6), k)

    def test_only_whole_rigs_stay(self):
        bad = {"joints": {**self.rig["joints"], "head": [1, float("nan"), 0]}}
        self.assertEqual(list(R.clean({"a": self.rig, "b": self.rig, "c": bad, "d": 3}, {"a", "c", "d"})), ["a"])

    def test_quick_enough_to_drag(self):
        R.posed(self.sc, self.id, self.rig, {"arm_l": [0, 10, 0]})
        t = time.perf_counter()
        for k in range(5):
            R.posed(self.sc, self.id, self.rig, {"arm_l": [0, 10 + k, 0]})
        self.assertLess((time.perf_counter() - t) / 5, .2)


class Poses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sc = SC.new_scene()
        cls.id = person(cls.sc)
        cls.rig = R.guess(cls.sc, cls.id)

    def test_a_pose_goes_to_another_figure_and_back(self):
        there = P.to_rig(P.READY["jump"][1], self.rig)
        back = P.from_rig(there, self.rig)
        a, b = R.joints(P.STRAIGHT, {k: v for k, v in P.READY["jump"][1].items() if k != "move"}), R.joints(P.STRAIGHT, {k: v for k, v in back.items() if k != "move"})
        for k in ("elbow_l", "wrist_r", "knee_l", "ankle_r", "top"):
            self.assertTrue(np.allclose(a[k], b[k], atol=.05), k)
        self.assertTrue(np.allclose(back["move"], P.READY["jump"][1]["move"], atol=1e-6))
        down = R.joints(self.rig, P.to_rig({}, self.rig))                                  # brazos caídos aunque la figura los tenga abiertos
        self.assertLess(abs(down["wrist_l"][0] - down["shoulder_l"][0]), 2)

    def test_the_foot_on_the_ground_does_not_slide(self):
        rows, step = P.cycle(self.rig, "walk"), P.pace(self.rig)
        self.assertEqual(rows[0][1], rows[-1][1])
        at = {f: R.joints(self.rig, p)["ankle_l"][2] + step * f for f, p in rows if f < .5}
        self.assertLess(max(at.values()) - min(at.values()), 2)
        low = [min(R.joints(self.rig, p)[k][1] for k in ("toe_l", "toe_r", "ankle_l", "ankle_r")) for _f, p in rows]
        self.assertGreater(min(low), -25)                                                  # ni se hunde en el suelo
        self.assertLess(max(low), 40)
        for kind in P.CYCLES:
            self.assertEqual(P.cycle(self.rig, kind)[-1][0], 1.0)

    def test_yours_are_kept(self):
        with tempfile.TemporaryDirectory() as cfg:
            n = len(P.every(cfg))
            d = P.save(cfg, "Mi postura", {"arm_l": [0, 40, 0]}, self.rig, 5)
            self.assertEqual([p["name"] for p in P.every(cfg)][n:], ["Mi postura"])
            got = P.to_rig(P.every(cfg)[-1]["pose"], self.rig)
            self.assertTrue(np.allclose(got["arm_l"], [0, 40, 0], atol=1e-3))
            P.drop(cfg, d["id"])
            self.assertEqual(len(P.every(cfg)), n)


class InTheFilm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.doc = M.new_project("Paseo")
        self.blobs = M.SD.Blobs(self.tmp.name) if hasattr(M.SD, "Blobs") else None
        sc = SC.new_scene()
        person(sc)
        SD.add_scene(self.doc["scene"], sc, self.blobs)
        self.sc, _n = SD.resolve(self.doc["scene"], self.blobs)
        self.id = next(n["id"] for n in self.doc["scene"]["nodes"] if n["name"] == "Nico")
        O.add_shot(self.doc, self.sc, dur=F(6))
        A.set_rig(self.doc, self.id, R.guess(self.sc, self.id))

    def again(self):
        return M.normalize(M.to_json(self.doc))

    def test_poses_at_their_hour(self):
        d = self.doc
        A.set_limbs(d, self.id, 1, {"arm_l": [0, 60, 0]})
        A.set_limbs(d, self.id, 3, {"thigh_r": [-40, 0, 0]})
        self.assertEqual(A.limbs(d, self.id, 1).get("thigh_r"), [0, 0, 0])                 # la pierna que se mueve luego no estaba ya movida
        self.assertAlmostEqual(A.limbs(d, self.id, 2)["thigh_r"][0], -20, 3)
        self.assertEqual(A.limbs(d, self.id, 3)["arm_l"], [0, 60, 0])
        self.assertEqual(A.hours(d, self.id), [F(1), F(3)])
        self.assertEqual(A.name(d, A.bones(d, self.id)[0]), "Brazo izquierdo")
        self.assertEqual(self.again()["tracks"], d["tracks"])
        now = A.pose(d, self.sc, 3)
        self.assertNotEqual({n["id"]: n["mesh"] for n in now["nodes"]}[self.id], {n["id"]: n["mesh"] for n in self.sc["nodes"]}[self.id])
        self.assertEqual({n["id"]: n["mesh"] for n in A.pose(d, self.sc, 3, still=self.id)["nodes"]}, {n["id"]: n["mesh"] for n in self.sc["nodes"]})
        A.clear_hour(d, self.id, 3)
        self.assertEqual(A.hours(d, self.id), [F(1)])
        A.set_rig(d, self.id, None)
        self.assertEqual((d["tracks"], d["rigs"]), ([], {}))

    def test_turns_go_the_short_way(self):
        A.set_limbs(self.doc, self.id, 0, {"arm_l": [170, 0, 0]})
        A.set_limbs(self.doc, self.id, 1, {"arm_l": [-170, 0, 0]})
        self.assertAlmostEqual(A.limbs(self.doc, self.id, F(1, 2))["arm_l"][0], 180, 3)

    def test_walking_repeats_and_gets_there(self):
        d = self.doc
        A.set_cycle(d, self.sc, self.id, "walk", 0, 5, 1.0, 1.0, True)
        a, b = A.limbs(d, self.id, F(3, 10)), A.limbs(d, self.id, F(33, 10))
        self.assertTrue(np.allclose(a["thigh_l"], b["thigh_l"]))
        self.assertEqual(A.limbs(d, self.id, 6), A.limbs(d, self.id, 5))                   # y al acabar se queda
        self.assertAlmostEqual(A.value(A.track(d, self.id), 5)["at"][2], P.pace(d["rigs"][self.id]) * 5, 1)
        self.assertEqual(self.again()["tracks"], d["tracks"])
        g = TV.sig(d, d["shots"][0]["id"])
        A.set_limbs(d, self.id, F(22, 10), {"head": [0, 0, 40]})                           # en la tercera vuelta: cambia en todas
        self.assertAlmostEqual(A.limbs(d, self.id, F(12, 10))["head"][2], 40, 3)
        self.assertNotIn("move", d["rigs"][self.id])
        self.assertNotEqual(TV.sig(d, d["shots"][0]["id"]), g)
        O.set_dur(d, d["shots"][0]["id"], F(3))                                            # un plano más corto no acelera el paso
        self.assertAlmostEqual(float(A.track(d, self.id + "/thigh_l")["until"]), 2.5, 1)
        self.assertTrue(np.allclose(A.limbs(d, self.id, F(3, 10))["thigh_l"], a["thigh_l"]))

    def test_the_seam_of_a_loop_stays_closed(self):
        A.set_cycle(self.doc, self.sc, self.id, "breathe", 0, 6)
        A.set_limbs(self.doc, self.id, 0, {"head": [30, 0, 0]})
        ks = A.track(self.doc, self.id + "/head")["keys"]
        self.assertEqual(ks[0]["turn"], ks[-1]["turn"])

    def test_things_that_float_and_bounce(self):
        for k in A.LOOPS:
            tr = A.set_move(self.doc, self.sc, self.id, k, 0, 5)
            much, every = A.loop_of(tr)
            self.assertGreater(much, 0)
            self.assertAlmostEqual(every, A.LOOPS[k], delta=.05)
            self.assertEqual(A.value(tr, F(1, 25)), A.value(tr, F(1, 25) + tr["keys"][-1]["t"]))
            A.set_loop(self.doc, self.sc, self.id, much * 2, every * 1.5)
            self.assertAlmostEqual(A.loop_of(tr)[0], much * 2, 5)
            self.assertEqual(self.again()["tracks"], self.doc["tracks"])
        A.set_move(self.doc, self.sc, self.id, "turn", 0, 5)
        self.assertNotIn("until", tr)

    def test_gone_from_the_scene(self):
        A.set_limbs(self.doc, self.id, 1, {"arm_l": [0, 60, 0]})
        root = next(iter(self.doc["scene"]["models"].values()))["root"] if self.doc["scene"]["models"] else self.id
        BR.remove(self.doc, [root])
        self.assertEqual((self.doc["rigs"], self.doc["tracks"]), ({}, []))

    def test_a_photo_keeps_the_pose(self):
        A.set_cycle(self.doc, self.sc, self.id, "walk", 0, 5)
        d = {**self.doc, "tracks": X._limbs(self.doc, F(17, 10))}
        self.assertEqual(A.limbs(d, self.id, 0), A.limbs(self.doc, self.id, F(17, 10)))


if __name__ == "__main__":
    unittest.main()
