"""Documento de escena .pfscene: guardar, abrir igual, versiones, archivos dañados y reutilizar la geometría."""
import json
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flow_history import History  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from tests.test_render3d import cube  # noqa: E402

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c49444154789c63f8cfc0000003010100"
                    "c9fe92ef0000000049454e44ae426082")


def read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def model() -> dict:
    """Un cubo por caras dentro de un grupo, con un material con textura y otro sin ella."""
    sc = SC.new_scene()
    t = SC.add_texture(sc, PNG, name="punto")
    a = SC.add_material(sc, SC.material("gold", maps={"base": t}))
    b = SC.add_material(sc, SC.material("paint"))
    prims = [SC.prim(p["pos"], p["tri"], p["nrm"], mat=a if i % 2 else b, face=[i, i])
             for i, p in enumerate(cube(100)["pieces"].values())]
    root = SC.add_node(sc, None, "Grupo")
    m = np.eye(4)
    m[0, 3] = 25
    SC.add_object(sc, prims, "Cubo", m, root)
    sc["lights"].append(SC.light("area"))
    sc["cameras"].append(SC.camera(name="Delante"))
    return sc


class Escena(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = tmp.name
        self.doc = SD.new_doc("Prueba")
        self.blobs = SD.STORE.blobs(self.cfg, self.doc["id"])
        self.tops = SD.add_scene(self.doc, model(), self.blobs, extras=True)

    def save(self) -> str:
        return SD.STORE.save(self.cfg, self.doc)

    def test_saved_and_opened_is_the_same(self):
        p = self.save()
        first = read(p)
        doc = SD.STORE.load(self.cfg, self.doc["id"])
        self.assertEqual(json.dumps(doc, sort_keys=True), json.dumps(self.doc, sort_keys=True))
        doc2 = json.loads(json.dumps(doc))
        SD.FS._write_json(p, SD.normalize(doc2), compact=False)
        self.assertEqual(read(p), first)
        a, _ = SD.resolve(self.doc, self.blobs)
        b, warn = SD.resolve(doc, SD.STORE.blobs(self.cfg, doc["id"]))        # otra sesión: todo desde el disco
        self.assertEqual(warn, [])
        for k, me in a["meshes"].items():
            for p1, p2 in zip(me["prims"], b["meshes"][k]["prims"]):
                for x in ("pos", "nrm", "uv", "tri", "face"):
                    np.testing.assert_array_equal(p1[x], p2[x])
        self.assertEqual(next(iter(b["textures"].values()))["data"], PNG)
        self.assertEqual(SC.problems(b), [])

    def test_geometry_is_stored_once_and_reused(self):
        n = len(os.listdir(os.path.join(self.blobs.folder, "geo")))
        SD.add_scene(self.doc, model(), self.blobs)
        self.assertEqual(len(os.listdir(os.path.join(self.blobs.folder, "geo"))), n)
        a, _ = SD.resolve(self.doc, self.blobs)
        self.doc["nodes"][0]["matrix"][0][3] = 9.0
        b, _ = SD.resolve(self.doc, self.blobs)
        for k in a["meshes"]:
            self.assertTrue(all(x is y for x, y in zip(a["meshes"][k]["prims"], b["meshes"][k]["prims"])))
        self.assertTrue(all(a["textures"][k] is b["textures"][k] for k in a["textures"]))

    def test_undo_does_not_carry_the_geometry(self):
        h = History(self.doc)
        self.doc["nodes"][0]["matrix"][1][3] = 40.0
        self.assertTrue(h.commit(self.doc, "Mover"))
        back = h.undo()
        self.assertEqual(back["nodes"][0]["matrix"][1][3], 0.0)
        self.assertEqual(SD.resolve(back, self.blobs)[1], [])
        self.assertLess(len(json.dumps(self.doc)), 20000)

    def test_missing_and_damaged_files_are_said(self):
        self.save()
        geo = os.path.join(self.blobs.folder, "geo")
        files = sorted(os.listdir(geo))
        os.remove(os.path.join(geo, files[0]))
        with open(os.path.join(geo, files[1]), "wb") as f:
            f.write(bytes(500))                                    # el archivo a ceros de un apagón
        tex = os.path.join(self.blobs.folder, "tex")
        with open(os.path.join(tex, os.listdir(tex)[0]), "wb") as f:
            f.write(b"otra cosa")
        sc, warn = SD.resolve(self.doc, SD.STORE.blobs(self.cfg, self.doc["id"]))
        self.assertEqual(len(warn), 2)                             # la malla y la textura
        self.assertEqual(len(next(iter(sc["meshes"].values()))["prims"]), 4)

    def test_a_damaged_project_opens_its_last_version(self):
        p = self.save()
        with open(p, "wb") as f:
            f.write(bytes(2000))
        doc, warn = SD.STORE.open(self.cfg, self.doc["id"])
        self.assertIn("dañada", warn)
        self.assertEqual(len(doc["nodes"]), 2)
        self.assertEqual(SD.STORE.open(self.cfg, self.doc["id"])[1], "")          # ya arreglado
        self.assertTrue([f for f in os.listdir(os.path.dirname(p)) if f.endswith("dañado")])

    def test_import_brings_geometry_and_never_overwrites(self):
        p = self.save()
        with tempfile.TemporaryDirectory() as other:
            doc = SD.STORE.import_file(other, p)
            self.assertEqual(SD.resolve(doc, SD.STORE.blobs(other, doc["id"]))[1], [])
            again = SD.STORE.import_file(other, p)
            self.assertNotEqual(again["id"], doc["id"])
            self.assertEqual(SD.resolve(again, SD.STORE.blobs(other, again["id"]))[1], [])

    def test_bad_documents(self):
        for bad in ([], "x", {"format": "otro"}, {"version": 99}):
            with self.assertRaises(ValueError):
                SD.normalize(bad)
        d = SD.normalize({"id": "../../x", "nodes": [{"id": "a", "parent": "b", "matrix": [[1]]}, {"id": "b", "parent": "a"}, 7,
                                                     {"id": "a", "mesh": "no"}],
                          "meshes": {"m": {"prims": [{"geo": "..\\..\\algo"}, None]}}, "materials": {"x": {"color": 3}, "y": 1},
                          "textures": {"t": {"mime": "text/html", "file": "a"}}, "lights": [{"type": "neón", "pos": ["a"]}],
                          "cameras": [None, {"fov": "x"}], "env": 5, "shots": {}, "propio": 1})
        self.assertRegex(d["id"], r"^\w+$")
        self.assertEqual(len({n["id"] for n in d["nodes"]}), 3)
        self.assertEqual(d["meshes"]["m"]["prims"], [])
        self.assertEqual((d["textures"], d["propio"], d["cameras"][0]["fov"]), ({}, 1, 30.0))
        SC.world_matrices(d)
        self.assertEqual(SD.resolve(d, self.blobs)[1], [])

    def test_removing_cleans_what_nobody_uses(self):
        extra = SC.new_id()
        self.doc["materials"][extra] = SC.material("silver")
        SD.remove_nodes(self.doc, self.tops)
        self.assertEqual((self.doc["nodes"], self.doc["meshes"], self.doc["textures"]), ([], {}, {}))
        self.assertEqual(list(self.doc["materials"]), [extra])


if __name__ == "__main__":
    unittest.main()
