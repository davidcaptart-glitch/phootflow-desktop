"""SCULPT: separar una zona, y unir o restar partes."""
import math
import unittest

import numpy as np

from sculpt import cut as CT
from sculpt import doc as D
from sculpt import mesh as M
from sculpt import shapes as SH
from tests.test_sculpt_view import Base


def figure(*parts):
    """Partes puestas en su sitio: (forma, tamaño, color, dónde, estirada)."""
    d, ids = D.Model(D.new_doc()), []
    for k, size, color, by, scale in parts:
        ids += d.add_models({"layers": [{"name": k, "color": color, "mesh": SH.shape(k, size, 6000), "tex": None}]})
        m = d.mesh(ids[-1])
        c = (m["pos"].min(axis=0) + m["pos"].max(axis=0)) / 2
        p = (m["pos"] - c) * scale + by
        d.set_mesh(ids[-1], {**m, "pos": p, "rest": p.copy()}, {"kind": "model"})
    return d, ids


def volume(m):
    return M.volume(m["pos"], m["tri"])


class Zona(unittest.TestCase):
    def good(self, m):
        self.assertTrue(M.closed(m["tri"]))
        self.assertGreater(volume(m), 0)
        self.assertEqual(len(M.self_cuts(m["pos"], m["tri"])), 0)

    def test_dos_trozos_que_encajan(self):
        d, (a,) = figure(("sphere", 60, "#C8C8C8", 0, 1))
        m = d.mesh(a)
        whole = volume(m)
        for mask in (m["pos"][:, 1] > 10, abs(m["pos"][:, 1]) < 8, abs(m["pos"][:, 0]) > 15):       # un casquete, una faja y dos a la vez
            p, q = CT.split({**m, "mask": mask.astype(float)})
            self.good(p)
            self.good(q)
            self.assertAlmostEqual((volume(p) + volume(q)) / whole, 1, delta=1e-6)
            self.assertFalse(p["mask"].any() or q["mask"].any())
            self.assertLess(len(p["tri"]) + len(q["tri"]), 2.2 * len(m["tri"]))

    def test_con_grosor(self):
        d, (a,) = figure(("sphere", 60, "#C8C8C8", 0, 1))
        m = {**d.mesh(a)}
        m["mask"] = (m["pos"][:, 1] > 0).astype(float)
        s = CT.peel(m, 3.0)
        self.good(s)
        r = np.linalg.norm(s["pos"], axis=1)
        self.assertAlmostEqual(r.max(), 33, delta=0.2)
        self.assertGreater(r.min(), 29)

    def test_sin_mascara_o_entera_se_dice(self):
        d, (a,) = figure(("cube", 40, "#C8C8C8", 0, 1))
        for v in (0.0, 1.0):
            with self.assertRaises(ValueError):
                CT.split({**d.mesh(a), "mask": np.full(len(d.mesh(a)["pos"]), v)})

    def test_en_la_figura(self):
        d, (a, _b) = figure(("sphere", 60, "#C8C8C8", 0, 1), ("cube", 10, "#FF0000", [0, 60, 0], 1))
        m = d.mesh(a)
        m["mask"][m["pos"][:, 1] > 10] = 1
        n = CT.apart(d, a)
        self.assertEqual([p["id"] for p in d.doc["parts"]][:2], [a, n])
        self.assertLess(d.mesh(a)["pos"][:, 1].max(), 11.5)
        self.assertGreater(d.mesh(n)["pos"][:, 1].min(), 8.5)
        was = d.mesh(a)["pos"]
        d.mesh(a)["mask"][d.mesh(a)["pos"][:, 1] < -10] = 1
        k = CT.apart(d, a, 2.0)
        self.assertIs(d.mesh(a)["pos"], was)
        self.assertEqual(D.get(d.doc, k)["name"], "sphere · encima")


class Dos(unittest.TestCase):
    def test_volumenes_y_piel(self):
        r, h = 10, math.sqrt(900 - 100)
        cap = math.pi * (30 - h) ** 2 * (90 - (30 - h)) / 3
        common = math.pi * r * r * 2 * h + 2 * cap
        ball = 4 / 3 * math.pi * 27000
        for op, want in (("add", ball + math.pi * r * r * 88 - common), ("cut", ball - common), ("common", common)):
            d, (a, b) = figure(("sphere", 60, "#C8C8C8", 0, 1), ("cylinder", 40, "#D04040", 0, np.array([0.5, 2.2, 0.5])))
            CT.combine(d, a, b, op, keep=op == "cut")
            m = d.mesh(a)
            self.assertTrue(M.closed(m["tri"]), op)
            self.assertEqual(M.components(m["tri"], len(m["pos"]))[0], 1)
            self.assertEqual(len(M.self_cuts(m["pos"], m["tri"])), 0)
            self.assertAlmostEqual(volume(m) / want, 1, delta=0.015)
            self.assertEqual(len(d.doc["parts"]), 2 if op == "cut" else 1)
            self.assertEqual(M.genus_holes(m["tri"]), 1 if op == "cut" else 0)
            if op == "add":                                                                         # cada una con su color
                from sculpt import skin as SK
                p = m["pos"][m["tri"]].mean(axis=1)
                f = np.array([np.argmax(p[:, 1]), np.argmax(p[:, 0])])
                c = SK.rgb_at(d, a, f, np.full((2, 3), 1 / 3)) * 255
                np.testing.assert_allclose(c, [[0xD0, 0x40, 0x40], [0xC8] * 3], atol=6)

    def test_lo_que_no_se_toca_se_dice(self):
        d, (a, b) = figure(("cube", 20, "#C8C8C8", 0, 1), ("cube", 20, "#C8C8C8", [50, 0, 0], 1))
        s, touch = CT.touching(d.mesh(a), d.mesh(b))
        self.assertEqual((len(s), touch), (0, False))
        for op in ("cut", "common"):
            with self.assertRaises(ValueError):
                CT.merge(d.mesh(a), d.mesh(b), op)

    def test_la_costura(self):
        d, (a, b) = figure(("sphere", 60, "#C8C8C8", 0, 1), ("cylinder", 40, "#D04040", 0, np.array([0.5, 2.2, 0.5])))
        s, touch = CT.touching(d.mesh(a), d.mesh(b))
        self.assertTrue(touch)
        np.testing.assert_allclose(np.linalg.norm(s.reshape(-1, 3), axis=1), 30, atol=0.15)
        np.testing.assert_allclose(np.hypot(*s.reshape(-1, 3)[:, [0, 2]].T), 10, atol=0.15)


class Ventana(Base):
    def test_separar_y_restar_se_deshacen(self):
        w = self.w
        w.new_doc()
        self.wait()
        w.add_basic("sphere")
        self.wait()
        a = w.sel
        w.split_zone()                                                                              # sin máscara: se dice y no pasa nada
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 1)
        m = w.model.mesh(a)
        y = np.median(m["pos"][:, 1])
        m["mask"][m["pos"][:, 1] > y] = 1
        w.split_zone()
        self.wait()
        self.assertEqual((len(w.model.doc["parts"]), self.names()[-1]), (2, "Separar la zona"))
        self.assertNotEqual(w.sel, a)
        w.undo()
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 1)
        w.set_mask("clear")
        w.add_basic("cube")
        self.wait()
        b = w.sel
        w.model.mesh(b)["pos"] += w.model.mesh(a)["pos"].mean(axis=0) - w.model.mesh(b)["pos"].mean(axis=0) + [0, 25, 0]
        w.select(a)
        self.assertFalse(w.ui.join.isHidden())
        w.join_start()
        self.assertEqual(w.joining["with"], b)
        self.wait(1500)
        self.assertGreater(len(w.viewer.seam), 20)
        self.assertTrue(w.ui.join.ops["cut"].isEnabled())
        w.join("cut")
        self.assertIsNone(w.viewer.seam)
        self.wait()
        self.assertEqual((len(w.model.doc["parts"]), self.names()[-1]), (1, "Restar"))
        w.undo()
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 2)


if __name__ == "__main__":
    unittest.main()
