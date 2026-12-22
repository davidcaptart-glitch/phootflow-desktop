"""Importar GLB y OBJ: medidas, unidades, ejes, materiales, archivos hostiles o dañados y actualizar lo enlazado."""
import copy
import json
import os
import random
import sys
import tempfile
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from render3d import model_import as MI  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402
from tests.test_render3d_doc import PNG, model  # noqa: E402

# Una losa de 4 × 2 × 1 (Z arriba, como los programas de CAD) y un triángulo suelto con textura
OBJ = """mtllib pieza.mtl
o Losa
v 0 0 0
v 4 0 0
v 4 2 0
v 0 2 0
v 0 0 1
v 4 0 1
v 4 2 1
v 0 2 1
usemtl Rojo mate
f 4 3 2 1
f 5 6 7 8
f 1 2 6 5
f 2 3 7 6
f 3 4 8 7
f 4 1 5 8
o Chapa
vt 0 0
vt 1 0
vt 0 1
vn 0 0 1
usemtl Dibujo
f -8/1/1 -7/2/1 \\
  -5/3/1
"""
MTL = """newmtl Rojo mate
Kd 1 0 0
Ns 8
newmtl Dibujo
Kd 0 0 0
Pr 0.2
Pm 1
map_Kd -s 1 1 1 textura uno.png
"""


class Importar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.doc = SD.new_doc()
        self.blobs = SD.STORE.blobs(self.dir, self.doc["id"])

    def file(self, name, data):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(data.encode() if isinstance(data, str) else data)
        return p

    def obj(self, text=OBJ):
        self.file("pieza.mtl", MTL)
        self.file("textura uno.png", PNG)
        return self.file("pieza.obj", text)

    def size(self):
        sc, warn = SD.resolve(self.doc, self.blobs)
        self.assertEqual((warn, SC.problems(sc)), ([], []))
        lo, hi = SC.bbox(sc)
        return lo, hi

    def test_obj_units_axes_and_floor(self):
        p = self.obj()
        info = MI.probe(p)
        self.assertEqual((info["ask_units"], info["objects"], info["tris"], info["skipped"]), (True, 2, 13, []))
        np.testing.assert_allclose(MI.size_mm(info, "cm"), [40, 20, 10])
        with self.assertRaises(ValueError):
            MI.add_model(self.doc, self.blobs, p)                         # nunca se suponen
        self.assertEqual(self.doc["nodes"], [])
        MI.add_model(self.doc, self.blobs, p, units="cm", up="Z")
        lo, hi = self.size()
        np.testing.assert_allclose(hi - lo, [40, 10, 20], atol=1e-4)      # 1 cm de alto, ahora en Y
        np.testing.assert_allclose([lo[1], lo[0] + hi[0], lo[2] + hi[2]], 0, atol=1e-4)

    def test_obj_faces_look_outwards_after_turning(self):
        from render3d.pick import pick_scene
        MI.add_model(self.doc, self.blobs, self.obj(OBJ.split("o Chapa")[0]), units="mm", up="Z")
        sc, _ = SD.resolve(self.doc, self.blobs)
        h = pick_scene(sc, (0.1, 100, 0.1), (0, -1, 0))
        nd = SC.node(sc, h["node"])
        p = sc["meshes"][nd["mesh"]]["prims"][0]
        n = SC.world_matrices(sc)[nd["id"]][:3, :3] @ np.cross(*(p["pos"][p["tri"][h["tri"], k]] - p["pos"][p["tri"][h["tri"], 0]] for k in (1, 2)))
        self.assertGreater(n[1], 0)

    def test_obj_materials(self):
        MI.add_model(self.doc, self.blobs, self.obj(), units="mm")
        m = {v["name"]: v for v in self.doc["materials"].values()}
        self.assertEqual(m["Rojo mate"]["color"], "#FF0000")
        self.assertEqual((m["Dibujo"]["color"], m["Dibujo"]["roughness"], m["Dibujo"]["metallic"]), ("#FFFFFF", 0.2, 1.0))
        self.assertEqual(self.doc["textures"][m["Dibujo"]["maps"]["base"]]["name"], "textura uno.png")
        sc, _ = SD.resolve(self.doc, self.blobs)
        uv = [p["uv"] for me in sc["meshes"].values() for p in me["prims"] if me["name"] == "Chapa"][0]
        self.assertEqual(sorted(map(tuple, uv.tolist())), [(0, 0), (0, 1), (1, 1)])     # la imagen, del derecho

    def test_an_obj_never_reads_outside_its_folder(self):
        sub = os.path.join(self.dir, "dentro")
        os.mkdir(sub)
        self.file("secreto.png", PNG)
        self.file("fuera.mtl", "newmtl X\nKd 1 1 1\n")
        for bad in ("../secreto.png", "..\\secreto.png", os.path.join(self.dir, "secreto.png"), "\\\\servidor\\x.png", "http://x/a.png"):
            self.file("dentro/m.mtl", f"newmtl A\nmap_Kd {bad}\n")
            p = self.file("dentro/a.obj", "mtllib m.mtl\nmtllib ../fuera.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nusemtl A\nf 1 2 3\n")
            sc, skipped = MI.load_obj(p)
            self.assertEqual(sc["textures"], {}, bad)
            self.assertEqual(len(sc["materials"]), 1)
            self.assertEqual(len(skipped), 2)

    def test_broken_obj(self):
        p = self.file("a.obj", "v 0 0 0\nv 1 0 0\nv 0 1 0\nv x 1\nv nan 0 0\nf 1 2 3\nf 1 2\nf 1 2 99\nf a b c\nf 1 2 5\nf 0 1 2\n")
        sc, skipped = MI.load_obj(p)
        self.assertEqual(sum(len(q["tri"]) for me in sc["meshes"].values() for q in me["prims"]), 1)
        self.assertEqual(skipped, ["5 caras no válidas"])
        for data in (b"", bytes(3000), b"hola", b"v 1 2 3\n"):
            with self.assertRaises(MI.ImportError3D):
                MI.read(self.file("b.obj", data))
        rnd = random.Random(3)
        self.obj()
        good = OBJ.encode()
        for _ in range(300):
            b = bytearray(good)
            for _ in range(rnd.randint(1, 12)):
                b[rnd.randrange(len(b))] = rnd.randrange(256)
            try:
                MI.read(self.file("c.obj", bytes(b)))
            except MI.ImportError3D:
                pass

    def test_other_formats_are_said(self):
        for name in ("a.step", "a.fbx", "a", "no_existe.obj"):
            with self.assertRaises(MI.ImportError3D):
                MI.read(os.path.join(self.dir, name))

    def test_glb_knows_its_units(self):
        p = SG.export(os.path.join(self.dir, "m.glb"), model())
        info = MI.probe(p)
        self.assertFalse(info["ask_units"])
        np.testing.assert_allclose(MI.size_mm(info, None), [100, 100, 100], atol=1e-3)
        MI.add_model(self.doc, self.blobs, p)
        lo, hi = self.size()
        np.testing.assert_allclose(hi - lo, 100, atol=1e-3)
        json.dumps(self.doc)
        self.assertEqual(SD.normalize(self.doc)["models"], self.doc["models"])

    # --- enlazado
    def by(self, name):
        return next(n for n in self.doc["nodes"] if n["name"] == name)

    def test_states(self):
        p = self.obj()
        mid, _ = MI.add_model(self.doc, self.blobs, p, units="mm")
        own, _ = MI.add_model(self.doc, self.blobs, p, units="mm", linked=False)
        self.assertEqual((MI.state(self.doc, mid), MI.state(self.doc, own)), ("ok", "copied"))
        os.utime(p, (time.time() + 50,) * 2)
        self.assertEqual(MI.state(self.doc, mid), "ok")                    # otra fecha, mismo contenido
        self.obj(OBJ + "# otra\n")
        self.assertEqual(MI.state(self.doc, mid), "modified")
        os.remove(p)
        self.assertEqual(MI.state(self.doc, mid), "missing")
        before = copy.deepcopy(self.doc)
        with self.assertRaises(MI.ImportError3D):
            MI.update(self.doc, self.blobs, mid)
        self.assertEqual(self.doc, before)
        self.size()                                                        # y se sigue viendo

    def test_update_keeps_what_was_done_here(self):
        p = self.obj()
        mid, _ = MI.add_model(self.doc, self.blobs, p, units="mm")
        losa, chapa = self.by("Losa"), self.by("Chapa")
        losa.update(visible=False, moved=True)
        losa["matrix"][0][3] = 77.0
        mat = self.doc["meshes"][losa["mesh"]]["prims"][0]["mat"]
        self.doc["materials"][mat].update(color="#00FF00", edited=True)
        lamp = SC.add_node(self.doc, None, "Mío", parent=chapa["id"])
        self.obj(OBJ.replace("v 4 2 1", "v 4 2 3").replace("o Chapa", "o Otra"))
        self.assertEqual(MI.update(self.doc, self.blobs, mid), ["Ya no está «Chapa»."])
        now = self.by("Losa")
        self.assertEqual((now["id"], now["visible"], now["matrix"][0][3]), (losa["id"], False, 77.0))
        prim = self.doc["meshes"][now["mesh"]]["prims"][0]
        self.assertEqual(self.doc["materials"][prim["mat"]]["color"], "#00FF00")
        self.assertEqual(self.blobs.geo(prim["geo"])["pos"][:, 2].max(), 3.0)
        self.assertEqual(SC.node(self.doc, lamp)["parent"], self.doc["models"][mid]["root"])
        self.assertEqual(MI.state(self.doc, mid), "ok")
        self.assertEqual(len(self.doc["materials"]), 2)                    # sin restos de la lectura anterior
        self.assertEqual(SD.normalize(self.doc)["nodes"], self.doc["nodes"])
        self.size()


if __name__ == "__main__":
    unittest.main()
