"""Escena común (materiales, luces, objetos), UV y su ida y vuelta a GLB."""
import math
import os
import random
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from render3d import glb as G  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402
from render3d import uv as UV  # noqa: E402
from tests.test_render3d import cube  # noqa: E402


def ball(r=100.0, n=24):
    """Esfera con vértices compartidos (los polos, uno solo)."""
    pos, tri = [(0, r, 0)], []
    for i in range(1, n):
        a = math.pi * i / n
        for j in range(2 * n):
            b = math.pi * j / n
            pos.append((r * math.sin(a) * math.sin(b), r * math.cos(a), r * math.sin(a) * math.cos(b)))
    pos.append((0, -r, 0))
    ring = lambda i, j: 1 + (i - 1) * 2 * n + j % (2 * n)  # noqa: E731
    for j in range(2 * n):
        tri.append((0, ring(1, j), ring(1, j + 1)))
        tri.append((len(pos) - 1, ring(n - 1, j + 1), ring(n - 1, j)))
        for i in range(1, n - 1):
            tri += [(ring(i, j), ring(i + 1, j), ring(i + 1, j + 1)), (ring(i, j), ring(i + 1, j + 1), ring(i, j + 1))]
    pos = np.array(pos, float)
    return SC.prim(pos, tri, pos / r)


def demo():
    sc = SC.new_scene()
    t = SC.add_texture(sc, b"\x89PNG-de-mentira", "image/png", "logo", "clamp")
    gold = SC.add_material(sc, SC.material("gold"))
    lab = SC.add_material(sc, SC.material(name="Etiqueta", color="#336699", roughness=0.7, clearcoat=0.4, ior=1.4,
                                          emissive="#102030", emissive_strength=3, maps={"base": t, "normal": t}))
    b = ball()
    b["mat"] = gold
    m = np.eye(4)
    m[:3, 3] = 100, 200, 300
    group = SC.add_node(sc, None, "Grupo", m)
    SC.add_object(sc, [b, SC.prim(np.eye(3) * 50, [[0, 1, 2]], uv=[[0, 0], [1, 0], [0, 1]], mat=lab)], "Bola", m, group)
    sc["lights"] += [SC.light("sun", name="Sol", dir=[1, -2, -1]), SC.light("spot", name="Foco", pos=[10, 20, 30], color="#FFCC88", intensity=800),
                     SC.light("area", name="Softbox", size=[900, 1200], intensity=500)]
    sc["cameras"].append(SC.camera(name="Frente", eye=[0, 100, 2500], target=[0, 50, 0], fov=24))
    sc["cameras"].append(SC.camera(name="Planta", eye=[0, 2500, 0], target=[0, 0, 0], up=[0, 0, -1], ortho=800))
    return sc


class Escena(unittest.TestCase):
    def test_material_limits_and_presets(self):
        m = SC.material(roughness=7, metallic="x", color="rojo", alpha="?", maps={"base": "t", "otro": "z"}, mio=1)
        self.assertEqual((m["roughness"], m["metallic"], m["color"], m["alpha"]), (1, 0, SC.MATERIAL["color"], "opaque"))
        self.assertEqual((m["maps"], m["mio"]), ({"base": "t"}, 1))
        self.assertEqual(SC.material(roughness=float("nan"))["roughness"], 0.5)
        for k in SC.PRESETS:
            self.assertEqual(SC.material(k)["name"], SC.PRESETS[k]["name"])
        self.assertEqual(SC.MATERIAL["maps"], {})

    def test_light_and_camera_are_sane(self):
        li = SC.light("raro", dir=[0, 0, 0], intensity=-4, inner=80, outer=30, size=None)
        self.assertEqual((li["type"], li["dir"], li["intensity"]), ("sun", [0, -1, 0], 0))
        self.assertLess(li["inner"], li["outer"])
        self.assertEqual(SC.camera(fov=900, eye="x")["fov"], 150)

    def test_prim_checks(self):
        with self.assertRaises(ValueError):
            SC.prim(np.eye(3), [[0, 1, 3]])
        with self.assertRaises(ValueError):
            SC.prim([[0, 0, float("nan")]] * 3, [[0, 1, 2]])
        with self.assertRaises(ValueError):
            SC.prim(np.eye(3), [[0, 1, 2]], face=[1, 2])

    def test_hierarchy_bbox_visibility_and_cycles(self):
        sc = demo()
        lo, hi = SC.bbox(sc)
        np.testing.assert_allclose((lo + hi) / 2, [200, 400, 600], atol=1)
        self.assertEqual(SC.problems(sc), [])
        sc["nodes"][0]["visible"] = False
        self.assertIsNone(SC.bbox(sc))
        sc["nodes"][0]["parent"] = sc["nodes"][1]["id"]
        self.assertEqual(len(SC.world_matrices(sc)), 2)
        SC.visible_nodes(sc)
        sc["nodes"][1]["mesh"] = "nada"
        sc["nodes"][0]["parent"] = "nadie"
        self.assertEqual(len(SC.problems(sc)), 2)

    def test_from_pieces(self):
        sc = SC.from_pieces(cube(), {"front": {"color": "#112233", "roughness": .2}}, "Cubo",
                            {"top": (b"png", (-500, -500, 500, 500))})
        self.assertEqual(len(sc["meshes"]), 6)
        mats = {m["name"]: m for m in sc["materials"].values()}
        self.assertEqual((mats["front"]["color"], mats["front"]["roughness"]), ("#112233", 0.2))
        self.assertIn("base", mats["top"]["maps"])
        lo, hi = SC.bbox(sc)
        np.testing.assert_allclose([lo, hi], [[-500] * 3, [500] * 3])


class Uves(unittest.TestCase):
    def test_box_is_real_scale_and_reads_right(self):
        c = cube()["pieces"]
        for name, right, down in (("front", (1, 0, 0), (0, -1, 0)), ("back", (-1, 0, 0), (0, -1, 0)),
                                  ("left", (0, 0, -1), (0, -1, 0)), ("right", (0, 0, 1), (0, -1, 0)),
                                  ("top", (1, 0, 0), (0, 0, 1)), ("bottom", (1, 0, 0), (0, 0, -1))):
            q = UV.box(SC.prim(c[name]["pos"], c[name]["tri"], c[name]["nrm"]), 250)
            u = q["pos"] @ np.array(right, float) / 250
            v = q["pos"] @ np.array(down, float) / 250
            np.testing.assert_allclose(q["uv"], np.stack([u, v], -1), atol=1e-6, err_msg=name)
            self.assertAlmostEqual(UV.report(q)["stretch"], 1, places=5)

    def test_sphere_and_cylinder_seam_and_poles(self):
        for fn in (UV.sphere, UV.cylinder):
            q = fn(ball())
            width = np.ptp(q["uv"][q["tri"]][..., 0], axis=1)
            self.assertLess(width.max(), 0.06, fn.__name__)       # ningún triángulo rodea la bola
            self.assertEqual(len(q["tri"]), len(ball()["tri"]))
            np.testing.assert_allclose(np.sort(q["pos"][q["tri"]].reshape(-1)), np.sort(ball()["pos"][ball()["tri"]].reshape(-1)))
        q = UV.sphere(ball())
        k = int(np.argmin(np.linalg.norm(q["pos"] - [0, 0, 100], axis=1)))
        np.testing.assert_allclose(q["uv"][k], [0.5, 0.5], atol=1e-6)

    def test_tangents(self):
        c = cube()["pieces"]["front"]
        p = UV.planar(SC.prim(c["pos"], c["tri"], c["nrm"]))
        np.testing.assert_allclose(UV.tangents(p), [[1, 0, 0, 1]] * 4, atol=1e-9)
        p["uv"] = p["uv"] * [-1, 1]                                # imagen en espejo
        np.testing.assert_allclose(UV.tangents(p), [[-1, 0, 0, -1]] * 4, atol=1e-9)
        t = UV.tangents(ball())                                    # sin UV: perpendicular a la normal igualmente
        np.testing.assert_allclose(np.sum(t[:, :3] * ball()["nrm"], axis=1), 0, atol=1e-9)
        np.testing.assert_allclose(np.linalg.norm(t[:, :3], axis=1), 1, atol=1e-9)

    def test_report(self):
        self.assertTrue(UV.report(ball())["missing"])
        self.assertGreater(UV.report(UV.sphere(ball()))["stretch"], 1.5)


class IdaYVuelta(unittest.TestCase):
    def test_everything_survives(self):
        a = demo()
        b, skipped = SG.parse(SG.glb_bytes(a))
        self.assertEqual(skipped, [])
        self.assertEqual(SC.problems(b), [])
        self.assertEqual([n["name"] for n in b["nodes"]], ["Grupo", "Bola"])
        self.assertEqual(b["nodes"][1]["parent"], b["nodes"][0]["id"])
        np.testing.assert_allclose(SC.bbox(a), SC.bbox(b), atol=1e-2)
        ma, mb = list(a["materials"].values()), list(b["materials"].values())
        for x, y in zip(ma, mb):
            for k in SC.MATERIAL:
                if k in ("maps", "clearcoat_roughness"):
                    self.assertEqual(set(x["maps"]), set(y["maps"]))
                elif isinstance(x[k], float):
                    self.assertAlmostEqual(x[k], y[k], places=4, msg=k)
                else:
                    self.assertEqual(x[k], y[k], k)
        self.assertEqual([t["data"] for t in b["textures"].values()], [b"\x89PNG-de-mentira"])
        self.assertEqual(next(iter(b["textures"].values()))["wrap"], "clamp")
        for x, y in zip(a["lights"], b["lights"]):
            self.assertEqual((x["type"], x["name"], x["color"], x["intensity"]), (y["type"], y["name"], y["color"], y["intensity"]))
            np.testing.assert_allclose(np.array(x["dir"]) / np.linalg.norm(x["dir"]), y["dir"], atol=1e-6)
            np.testing.assert_allclose(x["pos"], y["pos"], atol=1e-6)
        self.assertEqual(b["lights"][2]["size"], [900, 1200])
        for x, y in zip(a["cameras"], b["cameras"]):
            for k in ("eye", "target", "fov", "ortho"):
                if not (k == "fov" and x["ortho"]):
                    np.testing.assert_allclose(x[k], y[k], atol=1e-4, err_msg=k)
        np.testing.assert_allclose(b["cameras"][1]["up"], [0, 0, -1], atol=1e-6)

    def test_hidden_does_not_travel(self):
        sc = demo()
        SC.add_object(sc, ball(), "Secreto")
        sc["nodes"][-1]["visible"] = False
        self.assertNotIn("Secreto", [n["name"] for n in SG.parse(SG.glb_bytes(sc))[0]["nodes"]])
        for n in sc["nodes"]:
            n["mesh"] = None
        with self.assertRaises(ValueError):
            SG.glb_bytes(sc)

    def test_required_extension_and_damage(self):
        data = SG.glb_bytes(demo())
        gl, _ = G.read(data)
        gl["extensionsRequired"] = ["KHR_draco_mesh_compression"]
        from tests.test_render3d_glb import pack
        with self.assertRaises(G.GlbError) as cm:
            SG.parse(pack(gl))
        self.assertIn("draco", str(cm.exception))
        rnd, js = random.Random(3), int.from_bytes(data[12:16], "little")
        for _ in range(600):
            bad = bytearray(data)
            for _ in range(rnd.randint(1, 5)):
                bad[rnd.randrange(20, 20 + js)] = rnd.choice(b'0123456789-,"[]{}:.e')
            try:
                SG.parse(bytes(bad))
            except G.GlbError:
                pass


if __name__ == "__main__":
    unittest.main()
