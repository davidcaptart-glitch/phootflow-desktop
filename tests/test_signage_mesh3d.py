"""SIGNAGE: la malla 3D del vehículo sale de su ficha (signage.mesh3d)."""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from render3d import loaders as RL  # noqa: E402
from render3d import pick as RP  # noqa: E402
from signage import catalog as C  # noqa: E402
from signage import mesh3d as M  # noqa: E402

CAT = C.Catalog(None)


class Caras(unittest.TestCase):
    def test_world_and_face_are_inverse(self):
        for f in M.FACES3D:
            P3 = M.to_world(f, 120.0, 340.0, 900.0)
            np.testing.assert_allclose(M.to_face(f, P3), [120, 340], atol=1e-9)


class Vehiculos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = {v["id"]: (v, M.build(v)) for v in CAT.all()}

    def test_every_builtin_matches_its_sheet(self):
        self.assertGreaterEqual(len(self.m), 10)
        for vid, (v, m) in self.m.items():
            with self.subTest(vid):
                body = np.vstack([p["pos"] for p in m["pieces"].values() if p["shading"] == "paint"])
                ext = body.max(axis=0) - body.min(axis=0)
                self.assertLessEqual(ext[0], v["dims_mm"]["width"] + 1)
                self.assertAlmostEqual(ext[0], v["dims_mm"]["width"], delta=v["dims_mm"]["width"] * 0.01)
                self.assertAlmostEqual(body[:, 1].max(), v["dims_mm"]["height"], delta=1)
                for pid, p in m["pieces"].items():
                    self.assertTrue(np.isfinite(p["pos"]).all() and np.isfinite(p["nrm"]).all(), pid)
                    np.testing.assert_allclose(np.linalg.norm(p["nrm"], axis=1), 1, atol=1e-6)
                    if p["face"] and p["shading"] == "paint":      # uv = mm de su cara, sin deformar
                        np.testing.assert_allclose(M.to_face(p["face"], p["pos"]), p["uv"], atol=1e-6)

    def test_the_sides_shade_like_their_shape(self):
        """La luz de cada triángulo de los laterales va con su forma: sin bordes mordidos en los chaflanes."""
        import numpy as np
        for v, mesh in self.m.values():
            bad = total = 0
            for p in mesh["pieces"].values():
                if p["shading"] != "paint" or p["face"] not in ("left", "right"):
                    continue
                t, n = p["pos"][p["tri"]], p["nrm"][p["tri"]]
                g = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
                g /= np.maximum(np.linalg.norm(g, axis=1, keepdims=True), 1e-9)
                bad += int((np.abs((n * g[:, None]).sum(axis=2)).min(axis=1) < 0.9).sum())
                total += len(t)
            self.assertLess(bad / total, 0.02, v["id"])

    def test_every_panel_has_a_piece(self):
        """Salvo los de las lunas muy tumbadas de un turismo: por su normal, esa piel es del techo."""
        for vid, (v, m) in self.m.items():
            want = {k for k, p in v["panels"].items() if p["face"] in M.FACES3D
                    and not (k in ("cab_front", "rear_frame") and vid.startswith("car_"))}
            self.assertEqual(want - set(m["pieces"]), set(), vid)

    def test_truck_step_is_a_clean_wall(self):
        """El salto cabina → caja es exacto (sin dientes) y tiene su pared."""
        v, m = self.m["truck_box_generic"]
        x = np.abs(m["pieces"]["box_side_l"]["pos"][:, 0])
        np.testing.assert_allclose(x, 1225, atol=0.01)
        self.assertIn("body_steps", m["pieces"])
        # detrás de la cabina la caja no recibe la cara delantera (el parabrisas no se repite)
        for p in m["pieces"].values():
            if p["face"] == "front":
                behind = (p["pos"][:, 1] < 2400) & (p["pos"][:, 2] < 1600)
                self.assertTrue((np.abs(p["pos"][behind, 0]) >= 1049.9).all())

    def test_pick_gives_mm_of_the_face(self):
        v, m = self.m["van_medium_generic"]
        hit = RP.pick(m, (5000, 1000, -900), (-1, 0, 0))
        self.assertEqual(m["pieces"][hit[0]]["face"], "left")
        np.testing.assert_allclose(hit[1], (900, 1000), atol=1e-3)


class Modelo(unittest.TestCase):
    def test_glb_with_names_and_scale(self):
        with tempfile.TemporaryDirectory() as tmp:
            L, H, W = 4.0, 1.5, 1.8
            box = np.array([(x, y, z) for x in (-L / 2, L / 2) for y in (0, H) for z in (-W / 2, W / 2)])
            tri = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5]]
            RL.write_glb(os.path.join(tmp, "m.glb"), {"panel:puerta": {"pos": box, "tri": tri},
                                                      "wheel:w1": {"pos": box * .1, "tri": tri}})
            v = {"origin": "imported", "geometry": "m.glb", "panels": {"puerta": {"face": "left", "name": "Puerta"}},
                 "dims_mm": {"length": 4000.0, "width": 1800.0, "height": 1500.0}}
            m = M.vehicle_mesh(v, tmp)
            self.assertTrue(m["scale_ok"])
            self.assertEqual(m["pieces"]["puerta"]["face"], "left")
            self.assertEqual(m["pieces"]["w1"]["shading"], "rubber")
            v["dims_mm"]["length"] = 5000.0
            self.assertFalse(M.vehicle_mesh(v, tmp)["scale_ok"])


if __name__ == "__main__":
    unittest.main()
