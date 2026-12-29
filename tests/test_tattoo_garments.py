"""Las prendas que se eligen en TATTOO (D-532): solo adultos y solo aquí; opacas y pegadas al cuerpo en cualquier postura; el tatuaje no se
mueve y se dice cuánto tapa la tela. Todo con números: estas pruebas no pintan nada. Se salta sin los archivos del cuerpo."""
import glob
import json
import os
import unittest

import numpy as np

from body3d import figure as F
from body3d import garments as G
from body3d import source as S
from body3d import wear as W
from tattoo import body as B
from tattoo import placement as PL
from tattoo.surface import SurfaceError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALL = {"female": [{"top": t, "bottom": b} for t, b in (("bra", "brief"), ("sport", "culotte"), ("band", "thong"))],
       "male": [{"bottom": "boxer"}, {"bottom": "slip"}]}


class OnlyTattoo(unittest.TestCase):
    def test_nobody_else_chooses(self):
        for f in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
            r = os.path.relpath(f, ROOT).replace("\\", "/")
            if r.split("/")[0] in ("tattoo", "body3d", "tests") or r.startswith((".", "build", "dist")):
                continue
            with open(f, encoding="utf-8", errors="replace") as h:
                x = h.read()
            self.assertFalse("body3d.garments" in x or "import garments" in x or '"garments"' in x and "bodymaps" in x, r)

    def test_what_is_not_for_that_body_is_the_usual_one(self):
        self.assertEqual(G.clean("male", {"top": "bra", "bottom": "thong"}), {"top": "base", "bottom": "base"})
        self.assertEqual(G.clean("female", {"top": "bra", "bottom": "slip"}), {"top": "bra", "bottom": "base"})
        self.assertEqual(G.clean("female", "x"), {"top": "base", "bottom": "base"})


@unittest.skipUnless(S.ready(), "sin los archivos del cuerpo")
class Chosen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = {s: F.figure({"sex": s}) for s in F.SEX}

    def body(self, sex, **g):
        m = B.add({"bodymaps": []}, {"sex": sex})
        for k, v in g.items():
            B.wear(m, k, v)
        return B.Body(m)

    def test_adults_and_never_comic(self):
        f = self.f["female"]
        for spec in ({**f.spec, "child": True}, {**f.spec, "height_mm": 1200}):
            with self.assertRaises(F.BodyError):
                W.model(F.Figure(f.base, spec, f.v), None, wear={"top": "bra"})
        with self.assertRaises(F.BodyError):
            W.model(F.Figure(f.base, {**f.spec, "toon": {"head": 1}}, f.v), None, wear={"top": "bra"})
        m = B.add({"bodymaps": []}, {"sex": "female"})
        for bad in ({**m, "adult": False}, {**m, "body": {**m["body"], "child": True}}):
            with self.assertRaises((SurfaceError, F.BodyError)):
                B.wear(dict(bad), "top", "bra")
        with self.assertRaises(SurfaceError):
            B.wear(m, "bottom", "slip")

    def test_the_usual_one_is_the_same(self):
        for sex, f in self.f.items():
            a, b = W.model(f, {"leg_forward.L": 30})["wear"], W.model(f, {"leg_forward.L": 30}, wear={})["wear"]
            np.testing.assert_array_equal(a["tri"], b["tri"])
            self.assertLess(np.abs(a["pos"] - b["pos"]).max(), 0.8, sex)

    def test_opaque_and_nothing_under_it(self):
        for sex, gs in ALL.items():
            for g in gs:
                m = W.model(self.f[sex], None, wear=g)
                sc = W.scene(m)
                self.assertEqual([n["name"] for n in sc["nodes"]], [W.SKIN, W.WEAR, W.EYES])
                mat = next(x for x in sc["materials"].values() if x["name"] == W.WEAR)
                self.assertEqual((mat["opacity"], mat["alpha"]), (1.0, "opaque"))
                deep = (m["depth"] > W.BURIED)[m["skin"]["tri"]].all(axis=1)
                t = m["skin"]["show"][deep]
                self.assertTrue((t == t[:, :1]).all(), g)

    def test_the_cloth_does_not_go_through_the_skin(self):
        """Cada punto de tela, contra la piel en la que se apoya de pie: también doblado queda por fuera de la que se ve. Bajo la tela la piel no
        se dibuja, y en un pliegue la tela toca la del otro lado: eso no cuenta."""
        def near(c, s):
            return np.concatenate([np.argmin(np.sum(x * x, 1)[:, None] - 2 * x @ s.T + np.sum(s * s, 1), axis=1) for x in np.array_split(c, 20)])
        for sex, gs in ALL.items():
            for g in gs:
                m = W.model(self.f[sex], None, wear=g)
                i = np.arange(0, len(m["wear"]["pos"]), 3)
                k = near(m["wear"]["pos"][i], m["skin"]["pos"])
                shown = np.zeros(len(m["depth"]), bool)
                t = m["skin"]["show"]
                shown[t[(t[:, 0] != t[:, 1])]] = True
                # hasta 60°: a 90°, al fondo del pliegue, la tanga mete 9 puntos de 4196 (hasta 2,5 mm); las demás, dos como mucho
                for pose in (None, {"leg_forward.L": 60, "knee.L": 60}, {"arm_out.L": 100, "bend": 25}):
                    m = W.model(self.f[sex], pose, wear=g)
                    out = np.sum((m["wear"]["pos"][i] - m["skin"]["pos"][k]) * m["skin"]["nrm"][k], axis=1)[shown[k]]
                    self.assertGreater(len(out), 40, g)
                    self.assertLess(np.mean(out < 0), 0.01, (sex, g, pose))
                    self.assertGreater(out.min(), -1.0, (sex, g, pose))

    def test_covered_whole_half_and_none(self):
        """Con cada prenda: el mismo sitio y los mismos milímetros, y el porcentaje que tapa la tela."""
        for sex, gs in ALL.items():
            for g in gs:
                b = self.body(sex, **g)
                bare = B.Body(B.dress(dict(b.map), False))
                h = bare.joint("upperleg01.L")
                arm = bare.hit("lowerarm01.L", (1, 0, 0))
                seen = {}
                for y in range(-160, 140, 12):
                    a = bare.surface.hit(h * [0, 1, 1] + [12, y, 600], (0, 0, -1))
                    if a is None:
                        continue
                    p = {"anchor": a, "size_mm": [30, 30], "rot": 0}
                    np.testing.assert_allclose(bare.surface.frame(a)[0], b.surface.frame(b.local(a))[0], atol=W.SINK + 0.1)
                    try:
                        k = b.report(b.lay(p))
                    except SurfaceError as e:
                        self.assertEqual(str(e), B.UNDER)
                        seen["whole"] = True
                        continue
                    np.testing.assert_allclose(b.lay(p).size, (30, 30))
                    seen["none" if k["covered"] < 0.01 else "half"] = True
                    if k["covered"] >= 0.01:
                        self.assertEqual(k["notes"][0]["text"], f"La prenda tapa un {k['covered'] * 100:.0f} % del tatuaje.")
                        self.assertTrue(k["can"])
                self.assertEqual(set(seen), {"whole", "half", "none"}, (sex, g))
                self.assertEqual(b.report(b.lay({"anchor": arm, "size_mm": [40, 40], "rot": 0}))["covered"], 0)

    def test_only_the_ink_counts(self):
        b = self.body("male", bottom="slip")
        bare = B.Body(B.dress(dict(b.map), False))
        h = bare.joint("upperleg01.L")
        for y in range(40, 120, 6):
            pa = b.surface.lay(bare.surface.hit(h * [0, 1, 1] + [12, y, 600], (0, 0, -1)), 40, 40)
            if 0.3 < b.covered(pa) < 0.7:
                break
        up = np.zeros((40, 40, 4), np.uint8)
        up[:6, :, 3] = 255                                                                   # tinta solo arriba: fuera de la tela
        self.assertLess(b.covered(pa, up), 0.05)
        self.assertGreater(b.covered(pa, up[::-1]), 0.9)

    def test_saved_with_the_project_and_old_ones_open_the_same(self):
        m = B.add({"bodymaps": []}, {"sex": "female"})
        self.assertNotIn("garments", m)
        self.assertEqual(B.garments(m), {"top": "base", "bottom": "base"})
        B.wear(B.wear(m, "top", "sport"), "bottom", "brief")
        again = PL.clean_map(json.loads(json.dumps(m)))
        self.assertEqual(B.garments(again), {"top": "sport", "bottom": "brief"})
        self.assertNotIn("garments", B.wear(B.wear(again, "top", "base"), "bottom", "base"))
        old = {"topo": B._topo(self.f["male"].base, "male"), "tri": 900, "bary": [0.4, 0.3, 0.3], "up": [1.0, 0.0]}
        k = W._kit(self.f["male"].base, "male")
        him = self.body("male")
        was = W.model(self.f["male"], B.PLACE)["skin"]
        p = np.asarray(old["bary"]) @ was["pos"][k.tri[900]]
        np.testing.assert_allclose(him.surface.frame(him.local(old))[0], p, atol=0.7)


if __name__ == "__main__":
    unittest.main()
