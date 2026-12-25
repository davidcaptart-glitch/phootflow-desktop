"""El cuerpo común: solo personas adultas, medidas, posturas y prenda. Lo que necesita los archivos de
MakeHuman se salta si no están en el equipo."""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from body3d import figure as F  # noqa: E402
from body3d import pose as P  # noqa: E402
from body3d import source as S  # noqa: E402
from body3d import wear as W  # noqa: E402


class SinArchivos(unittest.TestCase):
    def test_only_adults(self):
        for h in (0, 1100, 1399, 2300, "x"):
            with self.assertRaises(F.BodyError):
                F.clean({"height_mm": h})
        s = F.clean({"sex": "male", "weight": 9, "shape": {"waist": -5, "nada": 1}, "mio": 3})
        self.assertEqual((s["height_mm"], s["weight"], s["shape"], s["mio"]), (1770.0, 1.0, {"waist": -1.0}, 3))

    def test_pose_controls(self):
        self.assertEqual(P.clean({"elbow.": 200, "knee.L": -9, "x": 3, "bend": "a"}), {"elbow.L": 145, "elbow.R": 145, "knee.L": 0})

    def test_finer_mesh(self):
        q = np.array([[0, 1, 4, 3], [1, 2, 5, 4], [3, 4, 7, 6], [4, 5, 8, 7]])
        v = np.array([[x, y, 0.0] for y in range(3) for x in range(3)])
        f = W._Fine(q, 9)
        s = f.smooth(v)
        self.assertEqual((len(f.quads), len(s)), (16, 9 + 12 + 4))
        np.testing.assert_allclose(s[4], [1, 1, 0])                                          # un plano sigue plano y centrado
        self.assertEqual(np.ptp(s[:, 2]), 0)

    def test_cut_is_straight(self):
        t, p, k = W._cut(np.array([[0, 1, 2], [0, 2, 3]]), np.array([1.0, 1, -1, -1]))
        v = np.array([[0, 0], [2, 0], [2, 2], [0, 2.0]])
        x = v[p[:, 0]] * (1 - k)[:, None] + v[p[:, 1]] * k[:, None]
        self.assertAlmostEqual(x[:, 1].max(), 1)
        e = x[t]
        a = np.abs((e[:, 1, 0] - e[:, 0, 0]) * (e[:, 2, 1] - e[:, 0, 1]) - (e[:, 1, 1] - e[:, 0, 1]) * (e[:, 2, 0] - e[:, 0, 0])).sum() / 2
        self.assertAlmostEqual(a, 2)


@unittest.skipUnless(S.ready(), "sin los archivos del cuerpo")
class Cuerpo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = {s: F.figure({"sex": s}) for s in F.SEX}

    def test_height_is_exact(self):
        for spec in ({"height_mm": 1500}, {"sex": "male", "height_mm": 2050, "weight": 0.9}, {"muscle": 1, "height_mm": 1720}):
            b = F.figure(spec).body
            self.assertAlmostEqual(np.ptp(b[:, 1]), spec["height_mm"], places=4)
            self.assertAlmostEqual(b[:, 1].min(), 0, places=6)

    def test_believable_measures_and_controls(self):
        m = self.f["female"].measures()
        for k, lo, hi in (("chest", 800, 1000), ("waist", 600, 800), ("hips", 860, 1050), ("wrist", 120, 170), ("thigh", 450, 620)):
            self.assertTrue(lo < m[k] < hi, (k, m[k]))
        self.assertLess(m["waist"], min(m["chest"], m["hips"]))
        for k in ("waist", "hips", "arm", "wrist", "thigh", "calf"):
            lo, hi = (F.figure({"shape": {k: x}}).measures()[k] for x in (-1, 1))
            self.assertLess(lo + 5, hi, k)
        self.assertGreater(F.figure({"weight": 1}).measures()["waist"], F.figure({"weight": 0}).measures()["waist"] + 60)

    def test_bends_what_it_says(self):
        for f in self.f.values():
            for a in (0, 45, 90, 140):
                v = P.move(f, {"elbow.": a, "knee.": a, "arm_out.": 50, "leg_forward.": 30})
                for s in "LR":
                    x = P.flexion(f, v, s)
                    self.assertAlmostEqual(x["elbow"], a, places=2)
                    self.assertAlmostEqual(x["knee"], a, delta=2)                                # la pierna no baja del todo recta

    def test_hands_and_feet(self):
        for f in self.f.values():
            def j(b, x, end="head"):
                return x[f.base.bones[b][end]].mean(axis=0)
            rest = P.move(f, {})
            for s in "LR":
                tip, palm = f"finger3-3.{s}", f"wrist.{s}"
                fist = P.move(f, {f"fingers.{s}": 85})
                far = np.linalg.norm(j(tip, rest, "tail") - j(palm, rest))
                self.assertLess(np.linalg.norm(j(tip, fist, "tail") - j(palm, fist)), 0.62 * far)
                a, b = j(f"finger3-1.{s}", rest) - j(palm, rest), P.move(f, {f"wrist.{s}": 50})
                b = j(f"finger3-1.{s}", b) - j(palm, b)
                self.assertAlmostEqual(np.degrees(np.arccos(a @ b / np.linalg.norm(a) / np.linalg.norm(b))), 50, delta=1)
                side = P._palm(f, s)[0]                                                      # hacia la palma, en las dos manos
                self.assertGreater((b - a) @ side, 20)
                up = P.move(f, {f"ankle.{s}": 20})
                self.assertGreater(j(f"toe1-1.{s}", up)[1] - j(f"foot.{s}", up)[1], j(f"toe1-1.{s}", rest)[1] - j(f"foot.{s}", rest)[1] + 15)

    def test_bones_keep_their_length_and_left_is_left(self):
        f = self.f["male"]
        v = P.move(f, {"elbow.L": 120, "arm_out.L": 80, "arm_forward.L": 40, "bend": 30, "turn": 20})
        def j(b, x):
            return x[f.base.bones[b]["head"]].mean(axis=0)
        for a, b in (("lowerarm01.L", "wrist.L"), ("upperarm01.L", "lowerarm01.L"), ("lowerleg01.R", "foot.R")):
            self.assertAlmostEqual(np.linalg.norm(j(a, v) - j(b, v)) / np.linalg.norm(j(a, f.v) - j(b, f.v)), 1, delta=0.03)
        u = P.move(f, {"elbow.L": 120}) - P.move(f, {})
        self.assertGreater(np.abs(u[np.nonzero(f.body[:, 0] > 400)[0]]).max(), 100)
        self.assertLess(np.abs(u[np.nonzero(f.body[:, 0] < 0)[0]]).max(), 1e-6)

    def test_cartoon_proportions(self):
        """D-387: la misma malla con otras medidas; las posturas valen igual, la prenda sigue puesta y no hay muñecos."""
        from body3d import toon
        a = F.figure({"sex": "male"})
        t = {"head": 1.35, "upper_arm": 1.5, "forearm": 1.4, "shoulders": 1.2, "calf": .9}
        b = F.figure({"sex": "male", "toon": t})
        self.assertEqual(b.spec["toon"], t)
        self.assertAlmostEqual(float(np.ptp(b.body[:, 1])), 1770.0, 3)
        k = np.linalg.norm(b.joint("spine01") - b.joint("spine05")) / np.linalg.norm(a.joint("spine01") - a.joint("spine05"))
        for part, one, two in (("upper_arm", "upperarm01.L", "lowerarm01.L"), ("forearm", "lowerarm01.R", "wrist.R"), ("calf", "lowerleg01.L", "foot.L"),
                               ("shoulders", "upperarm01.L", "upperarm01.R")):
            got = np.linalg.norm(b.joint(one) - b.joint(two)) / np.linalg.norm(a.joint(one) - a.joint(two)) / k
            self.assertAlmostEqual(got, t[part], 2, part)
        self.assertLess(toon.heads(b), toon.heads(a) - 1)
        m = b.joint("upperarm01.L") + b.joint("upperarm01.R")
        self.assertLess(abs(m[0]), 1)                                                        # igual por los dos lados
        v = P.move(b, {"elbow.": 100, "knee.": 80})
        self.assertAlmostEqual(P.flexion(b, v)["elbow"], 100, delta=1.5)
        self.assertAlmostEqual(P.flexion(b, v)["knee"], 80, delta=1.5)
        self.assertEqual({k: len(d["tri"]) for k, d in W.model(b).items() if k in ("skin", "wear")},
                         {k: len(d["tri"]) for k, d in W.model(a).items() if k in ("skin", "wear")})
        with self.assertRaises(F.BodyError):
            W.model(b, bare=True)                                                            # siempre con su ropa
        with self.assertRaises(F.BodyError):
            F.figure({"toon": {"head": 1.9, "neck": .5, "thigh": .8, "calf": .8}})
        self.assertNotIn("toon", F.clean({"toon": {"head": 1, "cola": 4, "calf": "x"}}))
        np.testing.assert_array_equal(F.figure({"sex": "male", "toon": {}}).v, a.v)

    def test_same_triangles_always(self):
        for sex in F.SEX:
            a = W.model(self.f[sex])
            b = W.model(F.figure({"sex": sex, "weight": 1, "height_mm": 1600}), P.POSES["flex"][1])
            for k in ("skin", "wear", "eyes"):
                np.testing.assert_array_equal(a[k]["tri"], b[k]["tri"])
                self.assertTrue(np.isfinite(b[k]["pos"]).all())

    def test_always_dressed(self):
        """Ni la escena ni el modelo llevan la piel que tapa la prenda, y la prenda es opaca."""
        for sex, f in self.f.items():
            m = W.model(f)
            sc = W.scene(m)
            self.assertEqual([n["name"] for n in sc["nodes"]], [W.SKIN, W.WEAR, W.EYES])
            mat = sc["materials"][sc["meshes"][sc["nodes"][1]["mesh"]]["prims"][0]["mat"]]
            self.assertEqual((mat["opacity"], mat["alpha"], mat["transmission"]), (1.0, "opaque", 0.0))
            crotch = f.joint("upperleg01.L")[1]
            for k in ([0, crotch - 60, None], *([[f.joint("breast.L", "tail")[0], f.joint("breast.L", "tail")[1], None]] if sex == "female" else [])):
                d = np.hypot(m["skin"]["pos"][:, 0] - k[0], m["skin"]["pos"][:, 1] - k[1])
                self.assertGreater(d.min(), 15, (sex, k))
                self.assertLess(np.hypot(m["wear"]["pos"][:, 0] - k[0], m["wear"]["pos"][:, 1] - k[1]).min(), 15)

    def test_needs_the_files(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(F.BodyError):
            F.base.__wrapped__(d)


if __name__ == "__main__":
    unittest.main()
