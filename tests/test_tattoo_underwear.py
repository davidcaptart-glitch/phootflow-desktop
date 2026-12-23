"""«Ropa interior» (D-322, D-336): piel entera y lisa, solo con cuerpos adultos, solo en TATTOO y apagándola a propósito. Todo con números:
estas pruebas no pintan nada. Se salta sin los archivos del cuerpo."""
import glob
import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from body3d import figure as F  # noqa: E402
from body3d import source as S  # noqa: E402
from body3d import wear as W  # noqa: E402
from tattoo import body as B  # noqa: E402
from tattoo import placement as PL  # noqa: E402
from tattoo.surface import SurfaceError  # noqa: E402


def cross(p, t, cell=12.0):
    """Cuántas parejas de triángulos que no se tocan se cortan entre sí."""
    a = p[t]
    lo, hi = a.min(1), a.max(1)
    box = {}
    for i, (x, y) in enumerate(zip(np.floor(lo / cell).astype(int), np.floor(hi / cell).astype(int))):
        for k in np.ndindex(*(y - x + 1)):
            box.setdefault(tuple(x + k), []).append(i)
    pairs = [np.stack(np.triu_indices(len(v), 1)) for v in box.values()]
    n = np.unique(np.concatenate([np.asarray(v, np.int64)[q[0]] * len(t) + np.asarray(v)[q[1]] for v, q in zip(box.values(), pairs)]))
    i, j = n // len(t), n % len(t)
    ok = ((lo[i] <= hi[j]) & (lo[j] <= hi[i])).all(1) & ~(t[i][:, :, None] == t[j][:, None]).any((1, 2))
    i, j = i[ok], j[ok]
    bad = np.zeros(len(i), bool)
    for x, y in ((i, j), (j, i)):
        o, e1, e2 = a[y, 0], a[y, 1] - a[y, 0], a[y, 2] - a[y, 0]
        for k in range(3):
            d, f = a[x, (k + 1) % 3] - a[x, k], a[x, k] - o
            h, q = np.cross(d, e2), np.cross(f, e1)
            det = np.sum(e1 * h, 1)
            det = np.where(np.abs(det) < 1e-9, 1e9, det)
            u, v, w = np.sum(f * h, 1) / det, np.sum(d * q, 1) / det, np.sum(e2 * q, 1) / det
            bad |= (u > 0) & (v > 0) & (u + v < 1) & (w > 0) & (w < 1)
    return int(bad.sum())


class OnlyTattoo(unittest.TestCase):
    def test_nobody_else_can_ask_for_it(self):
        """`body3d` y TATTOO, y nadie más, nombran el interruptor o la piel entera."""
        for f in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
            r = os.path.relpath(f, ROOT).replace("\\", "/")
            if r.split("/")[0] in ("tattoo", "body3d", "tests") or r.startswith((".", "build", "dist")):
                continue
            with open(f, encoding="utf-8", errors="replace") as h:
                x = h.read()
            if "body3d" in x or "tattoo" in x:
                self.assertFalse("bare=" in x or "wear.BARE" in x or "W.BARE" in x or '"underwear"' in x, r)


@unittest.skipUnless(S.ready(), "sin los archivos del cuerpo")
class Bare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = {s: F.figure({"sex": s}) for s in F.SEX}
        cls.m = {s: W.model(f, None, True) for s, f in cls.f.items()}

    def pelvis(self, sex):
        """(puntos ya unidos, triángulos de la cadera sin las manos, de qué punto sale cada uno)."""
        f, d = self.f[sex], self.m[sex]["skin"]
        _u, first, of = np.unique(np.round(d["pos"] / 1e-3).astype(np.int64), axis=0, return_index=True, return_inverse=True)
        p, t = d["pos"][first], of.reshape(-1)[d["tri"]]
        c = (f.joint("upperleg01.L") + f.joint("upperleg01.R")) / 2
        t = t[(np.linalg.norm(p - c, axis=1) < 230)[t].all(axis=1)]
        from sculpt import mesh as M
        ids, w = np.unique(t, return_inverse=True)
        w = w.reshape(-1, 3)
        g = M.components(w, len(ids))[1]
        return p, t[g[w[:, 0]] == np.bincount(g).argmax()], first

    def test_dressed_unless_told_and_adults_only(self):
        doc = {"bodymaps": []}
        m = B.add(doc, {"sex": "female"})
        self.assertTrue(B.dressed(m))
        self.assertIsNotNone(B.Body(m)._model(None)["wear"])
        for x in (None, 0, "", True, "no"):                                                  # solo un «no» claro la quita
            self.assertTrue(B.dressed({**m, "underwear": x}), x)
        self.assertIsNone(B.Body(B.dress(m, False))._model(None)["wear"])
        self.assertTrue(B.dressed(PL.clean_map(B.dress(m, True))))
        for bad in ({**m, "adult": False}, {**m, "body": {**m["body"], "height_mm": 1200}}):
            with self.assertRaises((SurfaceError, F.BodyError)):
                B.dress(dict(bad), False)
            with self.assertRaises((SurfaceError, F.BodyError)):
                B.Body({**bad, "underwear": False})
        f = self.f["male"]
        for spec in ({**f.spec, "child": True}, {**f.spec, "height_mm": 1200}):
            with self.assertRaises(F.BodyError):
                W.model(F.Figure(f.base, spec, f.v), None, True)

    def test_whole_and_without_crossings(self):
        """Cada lado de la piel, entre dos triángulos: ni agujeros ni costuras abiertas; y no se corta a sí misma, tampoco andando."""
        for sex in F.SEX:
            d = self.m[sex]["skin"]
            _u, of = np.unique(np.round(d["pos"] / 1e-3).astype(np.int64), axis=0, return_inverse=True)
            t = of.reshape(-1)[d["tri"]]
            e = np.sort(np.stack([t, np.roll(t, -1, axis=1)], -1).reshape(-1, 2), axis=1)
            self.assertEqual(set(np.unique(e, axis=0, return_counts=True)[1]), {2}, sex)
            p, t, first = self.pelvis(sex)
            self.assertEqual(cross(p, t), 0, sex)
            for pose in ({"leg_forward.L": 45}, {"leg_forward.L": -25}, {"leg_out.L": 45, "leg_out.R": 45}):
                q = W.model(self.f[sex], pose, True)["skin"]["pos"][first]
                self.assertEqual(cross(q, t), 0, (sex, pose))

    def test_smooth_like_a_mannequin(self):
        """En las zonas lisas ningún punto se aparta de la media de sus vecinos (respecto de lo lejos que están) más que en la piel de alrededor."""
        for sex, spec in (("male", {}), ("female", {}), ("female", {"bust": 1, "firm": 0})):
            f = F.figure({"sex": sex, **spec})
            k, v = W._kit(f.base, W.BARE), f.v
            e = np.unique(np.sort(np.stack([f.base.quads, np.roll(f.base.quads, -1, axis=1)], -1).reshape(-1, 2), axis=1), axis=0)

            def rough(x):
                n, far, s = np.zeros(len(x)), np.zeros(len(x)), np.zeros_like(x)
                side = np.linalg.norm(x[e[:, 0]] - x[e[:, 1]], axis=1)
                for a, b in (e.T, e.T[::-1]):
                    np.add.at(n, a, 1)
                    np.add.at(far, a, side)
                    np.add.at(s, a, x[b])
                return np.linalg.norm(x - s / np.maximum(n, 1)[:, None], axis=1) / np.maximum(far / np.maximum(n, 1), 1e-9)
            self.assertEqual(len(k.calm), 3)
            for i, j, m in k.calm:
                x = v.copy()
                x[i] = m @ v[j]
                self.assertLess(rough(x)[i].max(), 0.32, (sex, spec))
                self.assertLess(rough(x)[i].max(), 0.65 * rough(v)[i].max(), (sex, spec))
                self.assertLess(rough(x)[i].max(), rough(v)[j].max(), (sex, spec))

    def test_the_tattoo_keeps_its_piece_of_skin(self):
        """De vestido a sin ropa, y al revés, mismo sitio y mismos milímetros; lo que tapa la prenda se avisa y no se quita."""
        for sex in F.SEX:
            m = B.add({"bodymaps": []}, {"sex": sex})
            on, off = B.Body(m), B.Body(B.dress(dict(m), False))
            el, wr = on.joint("lowerarm01.L"), on.joint("wrist.L")
            a = on.hit(el + (wr - el) * 0.4, (0.9, 0, 0.5))
            self.assertLess(np.linalg.norm(on.surface.frame(a)[0] - off.surface.frame(off.local(a))[0]), 0.01)
            q = off.hit(off.joint("upperleg01.L"), (0.1, 0, -1))
            self.assertIsNotNone(q)
            p = {"anchor": q, "size_mm": [60, 60], "rot": 0}
            self.assertTrue(np.allclose(off.lay(p).size, (60, 60)))
            with self.assertRaisesRegex(SurfaceError, "debajo de la ropa"):
                on.lay(p)

    def test_places_it_is_for(self):
        """Cadera, glúteo, ingle y bajo vientre: 60 × 60 mm bien puestos, y con el muslo a 45° la piel se estira lo creíble."""
        for sex in F.SEX:
            b = B.Body(B.dress(B.add({"bodymaps": []}, {"sex": sex}), False))
            h = b.joint("upperleg01.L")
            for name, at, look in (("cadera", h + [0, 0, 0], None), ("glúteo", h + [10, 0, -600], (0, 0, 1)), ("ingle", h + [10, 10, 600], (0, 0, -1)),
                                   ("vientre", h * [0, 1, 1] + [0, 60, 600], (0, 0, -1))):
                a = b.hit(at, (1, 0, 0.2)) if look is None else b.surface.hit(at, look)
                self.assertIsNotNone(a, (sex, name))
                z = b.surface.frame(a)[0] - h
                self.assertTrue({"cadera": z[0] > 30, "glúteo": z[2] < -40}.get(name, z[2] > 30), (sex, name, z))
                r = b.report(b.surface.lay(a, 60, 60), pose={"leg_forward.L": 45})
                self.assertLess(r["worst"], 0.12, (sex, name))
                self.assertLess(r["missing_mm2"], 1, (sex, name))
                np.testing.assert_allclose(r["real_mm"], (60, 60), atol=2.5, err_msg=f"{sex} {name}")
                self.assertLess(r["longer"], 0.6, (sex, name))

    def test_scene_has_no_garment_and_the_dressed_one_no_hidden_skin(self):
        for sex in F.SEX:
            self.assertEqual([n["name"] for n in W.scene(self.m[sex])["nodes"]], [W.SKIN, W.EYES])
            self.assertLess(len(W.model(self.f[sex])["skin"]["tri"]), len(self.m[sex]["skin"]["tri"]))
        b = B.Body(B.dress(B.add({"bodymaps": []}, {"sex": "male"}), False))
        a = b.hit(b.joint("upperleg01.L"), (1, 0, 0.2))
        ink = np.full((60, 60, 4), 255, np.uint8)
        sc = b.scene([(b.surface.lay(a, 60, 60), ink, 1.0)], {"leg_forward.L": 45}, ppmm=1.0)
        self.assertEqual([n["name"] for n in sc["nodes"]], [W.SKIN, W.EYES])


if __name__ == "__main__":
    unittest.main()
