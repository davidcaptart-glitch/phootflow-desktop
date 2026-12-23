"""SCULPT · subdividir, reducir y remallar: siempre cerrada, la misma forma, y con lo esculpido, la máscara y el color en su sitio."""
import os
import tempfile
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from sculpt import brush as B
from sculpt import live as LV
from sculpt import mesh as M
from sculpt import remesh as RM
from sculpt import scene as SN
from sculpt import store as ST
from sculpt.export import export
from tests.test_sculpt_brush import disc


def torus(n=48, k=24, r=30.0, s=10.0):
    a, b = np.meshgrid(np.arange(n) * 2 * np.pi / n, np.arange(k) * 2 * np.pi / k, indexing="ij")
    p = np.stack([(r + s * np.cos(b)) * np.cos(a), (r + s * np.cos(b)) * np.sin(a), s * np.sin(b)], axis=-1).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(n), np.arange(k), indexing="ij")
    q = [((i + x) % n * k + (j + y) % k).reshape(-1) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
    t = np.concatenate([np.stack([q[0], q[1], q[2]], axis=1), np.stack([q[0], q[2], q[3]], axis=1)])
    uvc = np.stack([np.stack([(i.reshape(-1) + x) / n, (j.reshape(-1) + y) / k], axis=1) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))], axis=1)
    uvc = np.concatenate([uvc[:, [0, 1, 2]], uvc[:, [0, 2, 3]]])
    return {"pos": p, "rest": p.copy(), "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p)), "uvc": uvc}


def sculpted():
    d = disc(4.0)
    s = B.Sculptor(d, "p1")
    h = s.pick((10, 5, 200), (0, 0, -1))
    st = s.stroke(B.Brush("grab", 18, 1.0), h["point"], h["normal"])
    st.move(np.array(h["point"]) + (5, 0, 25))
    st.end()
    for _ in range(4):
        s.stroke(B.Brush("mask", 15, 1.0), s.pick((-25, 0, 200), (0, 0, -1))["point"]).end()
    return d


class TestMalla(unittest.TestCase):
    def good(self, m, holes=0):
        r = M.report(m["pos"], m["tri"])
        self.assertTrue(r["closed"])
        self.assertEqual((r["pieces"], r["holes"], r["cuts"]), (1, holes, 0))
        self.assertGreater(r["volume"], 0)
        self.assertEqual({len(m["pos"])}, {len(m["rest"]), len(m["mask"]), len(np.unique(m["tri"]))})
        self.assertEqual(len(m["side"]), len(m["tri"]))
        return r["volume"]

    def test_la_misma_forma_y_lo_que_lleva_encima(self):
        m = sculpted().mesh("p1")
        was, n, vol = {k: m[k].copy() for k in ("pos", "tri", "mask")}, len(m["tri"]), M.volume(m["pos"], m["tri"])
        near = RM.Surface(m["pos"], m["tri"], 2.0)
        tip, held = m["pos"][:, 2].max(), m["pos"][m["mask"] > 0.5]
        for name, got, tris in (("subdividir", RM.subdivide(m), n * 4), ("reducir", RM.reduce(m, n // 3), n // 3),
                                ("remallar", RM.remesh(m, n)[0], n), ("remallar fina", RM.remesh(m, 3 * n)[0], 3 * n)):
            with self.subTest(name):
                self.assertAlmostEqual(self.good(got) / vol, 1, delta=0.02)
                self.assertAlmostEqual(len(got["tri"]) / tris, 1, delta=0.05)
                self.assertLess(near.at(got["pos"])[2].max(), 1.0)
                self.assertAlmostEqual(got["pos"][:, 2].max(), tip, delta=1.2)
                self.assertEqual(set(np.unique(got["side"])), {0, 1})
                # el frente sigue delante, y la máscara y lo movido, en su sitio
                c = got["rest"][got["tri"]].mean(axis=1)
                self.assertGreater(np.mean((c[:, 2] > 0) == (got["side"] == 0)), 0.93)
                on = got["pos"][got["mask"] > 0.5]
                self.assertLess(np.abs(on.mean(axis=0) - held.mean(axis=0)).max(), 2.0)
                self.assertGreater(np.linalg.norm(got["pos"] - got["rest"], axis=1).max(), 20)
        for k, x in was.items():
            np.testing.assert_array_equal(m[k], x)                    # la de antes no cambia

    def test_subdividir_no_mueve_los_puntos_y_deja_vivas_las_aristas(self):
        p = np.array([[x, y, z] for x in (0, 10) for y in (0, 10) for z in (0, 10)], float)
        t = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
        m = {"pos": p, "rest": p, "tri": t, "side": np.zeros(12, np.uint8), "mask": np.zeros(8)}
        got = RM.subdivide(RM.subdivide(m))
        np.testing.assert_array_equal(got["pos"][:8], p)
        self.assertAlmostEqual(self.good(got), 1000, places=6)        # un cubo sigue siendo un cubo
        self.assertAlmostEqual(self.good(RM.reduce(got, 12)), 1000, places=6)

    def test_reducir_respeta_la_mascara_y_para_a_tiempo(self):
        m = sculpted().mesh("p1")
        got = RM.reduce(m, 200)
        held = m["pos"][m["mask"] > 0.5]
        self.assertEqual(len({*map(tuple, held.round(6))} - {*map(tuple, got["pos"].round(6))}), 0)
        self.good(got)
        self.good(RM.reduce(torus(), 200), holes=1)
        got = RM.reduce(torus(), 4)                                   # pedir lo imposible no la rompe
        self.assertEqual((M.closed(got["tri"]), M.genus_holes(got["tri"])), (True, 1))

    def test_un_agujero_sigue_y_la_textura_tambien(self):
        m = torus()
        for name, got in (("subdividir", RM.subdivide(m)), ("reducir", RM.reduce(m, 900)), ("remallar", RM.remesh(m, 6000)[0])):
            with self.subTest(name):
                self.good(got, holes=1)
                # la u de la textura es el ángulo alrededor del aro
                q, uv = got["pos"][got["tri"]].reshape(-1, 3), got["uvc"].reshape(-1, 2)
                d = np.abs((np.arctan2(q[:, 1], q[:, 0]) / (2 * np.pi) - uv[:, 0] + 0.5) % 1 - 0.5)
                self.assertLess(np.percentile(d, 99), 0.02)
                self.assertLess(np.ptp(got["uvc"][:, :, 0], axis=1).max(), 0.5)      # ninguno cruza la textura entera

    def test_remallar_cierra_lo_abierto_y_lo_que_se_atraviesa(self):
        m = torus()
        hole = {**m, "tri": m["tri"][3:], "side": m["side"][3:], "uvc": m["uvc"][3:]}
        self.assertFalse(M.closed(hole["tri"]))
        vol = M.volume(m["pos"], m["tri"])
        self.assertAlmostEqual(self.good(RM.remesh(hole, 3000, wound=False)[0], holes=1) / vol, 1, delta=0.03)
        n = len(m["pos"])                                             # dos aros metidos uno en otro: una sola piel
        two = {"pos": np.vstack([m["pos"], m["pos"] + (0, 0, 12)]), "tri": np.vstack([m["tri"], m["tri"] + n]), "side": np.zeros(2 * len(m["tri"]), np.uint8),
               "mask": np.zeros(2 * n)}
        two["rest"] = two["pos"]
        got = RM.remesh(two, 6000)[0]
        r = M.report(got["pos"], got["tri"])
        self.assertEqual((r["closed"], r["pieces"], r["cuts"]), (True, 1, 0))
        self.assertGreater(r["volume"], 1.4 * vol)


class TestEnLaFigura(unittest.TestCase):
    def test_malla_propia_se_mueve_se_guarda_y_vuelve(self):
        d = sculpted()
        h = B.History(d)
        before = d.mesh("p1")
        h.run("Reducir", lambda: d.set_mesh("p1", RM.reduce(d.mesh("p1"), 500)))
        m = d.mesh("p1")
        self.assertEqual((len(m["tri"]), d.doc["parts"][0]["own"]), (500, {"kind": "mesh"}))
        z = m["pos"][:, 2].copy()
        h.change("p1", depth=7.0, thickness=90)                       # el adelanto la mueve; el grosor ya no la rehace
        np.testing.assert_allclose(d.mesh("p1")["pos"][:, 2], z + 7)
        B.Sculptor(d, "p1").stroke(B.Brush("inflate", 10), (0, 0, 27)).end()
        with tempfile.TemporaryDirectory() as tmp:
            ST.save(tmp, d)
            n, notes = ST.open(tmp, d.doc["id"])
            self.assertEqual(notes, "")
            np.testing.assert_allclose(n.mesh("p1")["pos"], d.mesh("p1")["pos"], atol=1e-4)
            self.assertEqual(n.change("p1", depth=0.0), [])
            np.testing.assert_allclose(n.mesh("p1")["rest"][:, 2], d.mesh("p1")["rest"][:, 2] - 7, atol=1e-4)
            self.assertEqual(export(d, os.path.join(tmp, "a.glb"))["tris"], 500)
        d.from_rings("p1")
        self.assertGreater(len(d.mesh("p1")["tri"]), 2000)
        self.assertFalse(d.sculpted(d.mesh("p1")))
        while h.undo():
            pass
        self.assertIs(d.mesh("p1"), before)
        self.assertIsNone(d.doc["parts"][0]["own"])

    def test_con_textura_propia_se_pinta_se_guarda_y_se_esculpe(self):
        d = disc(6.0)
        d.set_mesh("p1", torus(), {"kind": "model"})
        import cv2
        d.textures["x"] = cv2.imencode(".png", np.random.default_rng(1).integers(0, 255, (16, 16, 3), np.uint8))[1].tobytes()
        d.doc["parts"][0]["tex"], d.doc["parts"][0]["box"] = "x", [0, 0, 1, 1]
        self.assertTrue(np.array_equal(ST.unpack(ST.pack(d.mesh("p1")))["uvc"], torus()["uvc"].astype(np.float32)))
        live = LV.Live()
        sc = live.scene(d)
        s = B.Sculptor(d, "p1")
        st = s.stroke(B.Brush("inflate", 12, 1.0), (30, 0, 10))
        for prim, faces, data in live.moved("p1", s, st.dirty):
            np.testing.assert_allclose(prim["pos"][prim["tri"][faces]], data[:, :, :3], atol=1e-4)
        want = SN.scene(d)
        a, b = (x["meshes"][x["nodes"][0]["mesh"]]["prims"][0] for x in (sc, want))
        for k in ("pos", "uv", "tri"):
            np.testing.assert_allclose(a[k], b[k], atol=1e-4)
        with tempfile.TemporaryDirectory() as tmp:
            for ext in ("glb", "obj"):
                self.assertEqual(export(d, os.path.join(tmp, "a." + ext))["parts"], 1)


class TestCarasRectas(unittest.TestCase):
    def test_lo_recto_no_se_deforma(self):
        """Con caras rectas paralelas a la rejilla, reducir la piel se comía la figura."""
        p = np.array([[x, y, z] for z in (0, 20) for x, y in ((0, 0), (20, 0), (20, 20), (0, 20))], float)
        quads = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
        t = np.array([x for a, b, c, d in quads for x in ((a, b, c), (a, c, d))])
        m = {"pos": p, "rest": p, "tri": t, "side": np.zeros(12, np.uint8), "mask": np.zeros(8)}
        for _ in range(3):
            m = RM.subdivide(m)
        for n in (600, 3000, 8000):
            r, off = RM.remesh(m, n)
            c = M.report(r["pos"], r["tri"])
            self.assertEqual((len(r["tri"]), c["closed"], c["cuts"]), (n, True, 0))
            self.assertAlmostEqual(c["volume"] / 8000, 1, delta=0.04)
            self.assertLess(off, 3.2)


if __name__ == "__main__":
    unittest.main()
