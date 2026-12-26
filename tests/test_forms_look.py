"""Una pieza y un ensamblaje de FORMS en RENDER y en SCULPT, con sus materiales puestos (D-293). Con el motor (si no, se salta)."""
import collections
import copy
import os
import tempfile
import types
import unittest

import numpy as np

from forms import assembly as A
from forms import colors as C
from forms import doc as D
from forms import engine as E
from forms import gestures as G
from forms import look as LK
from forms.store import STORE
from render3d import scene_doc as SD
from render3d import link as L
from render3d import materials as MT
from render3d import scene as SC
from tests import forms_parts as P
from tests.test_forms_colors import BLUE, RED, board

MESH = {"deflection": 0.2, "angle": 15}


def two():
    """Dos cajas sueltas en la misma pieza."""
    d = board()
    p = D.first(d)
    G.draw_rect(p, "XY", (200, 0), (240, 40))
    D.add(p, "extrude", sketch=p["features"][-1]["id"], distance=30.0, op="new")
    return d


@unittest.skipUnless(P.HAS, P.WHY)
class ConMotor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.engine.close()

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = t.name
        self.wood, self.steel = (next(m for m in MT.Library(self.cfg).all() if m["name"].startswith(n) and bool(m.get("texture")) == tex) for n, tex in (("Roble", True), ("Acero", False)))

    def scene(self, d, **kw):
        return LK.scene(self.cfg, d, self.engine, STORE.project_dir(self.cfg, d["id"]), MESH, **kw)

    def mats(self, sc):
        """{objeto: {nombre del material: triángulos}}"""
        out = {}
        for n in sc["nodes"]:
            out[n["id"]] = collections.Counter()
            for q in sc["meshes"][n["mesh"]]["prims"]:
                out[n["id"]][sc["materials"][q["mat"]]["name"]] += len(q["tri"])
        return out

    def test_each_body_wears_its_own(self):
        d = two()
        p = D.first(d)
        p["material"], p["materials"] = self.wood["name"], {"f4": self.steel["name"]}
        C.set_op(p, "f2", RED)                                                   # debajo de un material no se ve: en RENDER manda el material
        before = copy.deepcopy(d)
        sc, notes = self.scene(d)
        self.assertEqual((notes, d), ([], before))
        got = self.mats(sc)
        self.assertEqual({k: list(v) for k, v in got.items()}, {"body-f2": [self.wood["name"]], "body-f4": [self.steel["name"]]})
        m = next(m for m in sc["materials"].values() if m["name"] == self.wood["name"])
        self.assertTrue(m["maps"])
        self.assertEqual(m["tex"]["map"], "real")
        flat, _ = self.scene(d, flat=True)
        m = next(m for m in flat["materials"].values() if m["name"] == self.wood["name"])
        self.assertFalse(m["maps"] or flat["textures"])
        r, g, b = (int(m["color"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(r > g > b, m["color"])                                   # el color medio de la madera, no blanco

    def test_colors_where_there_is_no_material(self):
        d = two()
        p = D.first(d)
        p["materials"] = {"f4": self.steel["name"]}
        C.set_op(p, "f2", RED)
        got = self.mats(self.scene(d)[0])
        self.assertEqual(list(got["body-f4"]), [self.steel["name"]])
        self.assertEqual(sum(got["body-f2"].values()), 12)
        self.assertTrue(all("ojo" in n for n in got["body-f2"]), got)
        p["materials"] = {"f4": "Uno que no está"}
        sc, notes = self.scene(d)
        self.assertEqual(len(notes), 1)
        self.assertIn("Uno que no está", notes[0])
        self.assertEqual(sum(self.mats(sc)["body-f4"].values()), 12)

    def linked(self, d):
        STORE.save(self.cfg, d)
        return {"kind": "part", "path": STORE.path_of(self.cfg, d["id"]), "project": d["id"], "item": d["id"]}

    def test_render_keeps_what_was_changed_there(self):
        d = two()
        p = D.first(d)
        p["material"] = self.wood["name"]
        src = self.linked(d)
        doc, blobs = SD.new_doc(), SD.Blobs(self.cfg)
        mid, notes = L.add(doc, blobs, L.read(self.cfg, src))
        self.assertEqual((notes, L.state(self.cfg, doc, mid)), ([], "ok"))
        mats = [q for m in doc["meshes"].values() for q in m["prims"]]
        self.assertEqual({doc["materials"][q["mat"]]["name"] for q in mats}, {self.wood["name"]})
        # allí, a una se le pone otro
        node = next(n for n in doc["nodes"] if n["name"] == "Cuerpo 2")
        other = SC.add_material(doc, SC.material(name="El de la foto", color=BLUE))
        doc["meshes"][node["mesh"]]["prims"][0].update(mat=other, own=True)
        self.assertEqual(D.first(STORE.load(self.cfg, d["id"]))["material"], self.wood["name"])
        # y aquí se cambia de material: avisa, y al actualizar llega lo nuevo menos lo puesto allí
        p["material"] = self.steel["name"]
        STORE.save(self.cfg, d)
        self.assertEqual(L.state(self.cfg, doc, mid), "modified")
        L.update(doc, blobs, mid, L.read(self.cfg, L.source(doc, mid)))
        got = {n["name"]: doc["materials"][doc["meshes"][n["mesh"]]["prims"][0]["mat"]]["name"] for n in doc["nodes"] if n["mesh"]}
        self.assertEqual(got, {"Cuerpo 1": self.steel["name"], "Cuerpo 2": "El de la foto"})
        self.assertEqual(L.state(self.cfg, doc, mid), "ok")

    def test_a_body_is_the_same_when_there_are_more_or_fewer(self):
        """«Pieza» pasa a ser «Cuerpo 1» al hacer otro, y «Cuerpo 2» a «Pieza» al borrar el primero: lo puesto en cada uno sigue en el suyo."""
        d = two()
        p, every = D.first(d), copy.deepcopy(D.first(d)["features"])
        for before in (False, True):                                            # también en las escenas de antes, sin los cuerpos apuntados
            with self.subTest(before=before):
                p["features"] = copy.deepcopy(every[:2])
                doc, blobs = SD.new_doc(), SD.Blobs(self.cfg)
                mid, _n = L.add(doc, blobs, L.read(self.cfg, self.linked(d)))
                nodes = lambda: {n["name"]: n for n in doc["nodes"] if n["mesh"]}  # noqa: E731
                seen = lambda n: doc["materials"][doc["meshes"][n["mesh"]]["prims"][0]["mat"]]["name"]  # noqa: E731

                def paint(n, name):
                    doc["meshes"][n["mesh"]]["prims"][0].update(mat=SC.add_material(doc, SC.material(name=name, color=BLUE)), own=True)
                paint(nodes()["Pieza"], "El del primero")
                if before:
                    L.source(doc, mid).pop("bodies")
                p["features"] = copy.deepcopy(every)
                STORE.save(self.cfg, d)
                self.assertEqual(L.update(doc, blobs, mid, L.read(self.cfg, L.source(doc, mid))), [])
                self.assertEqual(seen(nodes()["Cuerpo 1"]), "El del primero")
                self.assertNotEqual(seen(nodes()["Cuerpo 2"]), "El del primero")
                paint(nodes()["Cuerpo 2"], "El del segundo")
                SD.STORE.save(self.cfg, doc)
                doc = SD.STORE.open(self.cfg, doc["id"])[0]
                p["features"] = copy.deepcopy(every[2:])
                STORE.save(self.cfg, d)
                self.assertEqual(L.update(doc, blobs, mid, L.read(self.cfg, L.source(doc, mid))), ["Ya no está «Cuerpo 1»."])
                self.assertEqual({k: seen(n) for k, n in nodes().items()}, {"Pieza": "El del segundo"})

    def test_names_and_hiding_do_not_warn(self):
        d = two()
        p = D.first(d)
        g = C.make_group(p, ["f1", "f2"], "Base")
        a = L._piece_sig(d)
        C.edit_group(p, g, name="Otra", hide=True)
        p["name"] = "x"
        self.assertEqual(L._piece_sig(d), a)
        C.edit_group(p, g, color=RED)
        self.assertNotEqual(L._piece_sig(d), a)

    def test_an_assembly_goes_whole(self):
        d = two()
        D.first(d)["material"] = self.wood["name"]
        STORE.save(self.cfg, d)
        a = A.Assembly(self.engine, self.cfg, None, MESH)
        first = a.add_form(d["id"])
        pid = A.item(a.doc, "copies", first)["part"] if first.startswith("c") else first
        cid = a.doc["copies"][0]["id"]
        a.add_copy(pid, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 500])
        a.save()
        src = next(r for r in L.pieces(self.cfg) if r["item"] == a.doc["id"])
        got = L.read(self.cfg, src)
        self.assertEqual(got["notes"], [])
        nodes = got["scene"]["nodes"]
        self.assertEqual([n["name"] for n in nodes], ["Tablero 1", "Tablero 2"])
        self.assertEqual({m for c in self.mats(got["scene"]).values() for m in c}, {self.wood["name"]})
        box = SC.bbox(got["scene"])
        np.testing.assert_allclose(box[1] - box[0], (240, 530, 60), atol=1e-6)      # aquí lo de arriba es Z; allí, Y
        # el material puesto en el ensamblaje manda sobre el de la pieza
        a.dress(pid, self.steel)
        a.save()
        doc, blobs = SD.new_doc(), SD.Blobs(self.cfg)
        mid, _n = L.add(doc, blobs, got)
        self.assertEqual(L.state(self.cfg, doc, mid), "modified")
        got = L.read(self.cfg, src)
        self.assertEqual({m for c in self.mats(got["scene"]).values() for m in c}, {self.steel["name"]})
        self.assertIn(cid, [n["id"].removeprefix("copy-") for n in got["scene"]["nodes"]])

    def test_sculpt_gets_closed_bodies_with_their_color(self):
        import forms_send as SEND
        from sculpt import bring as BR
        d = two()
        p = D.first(d)
        p["materials"] = {"f4": self.steel["name"]}
        C.set_op(p, "f2", RED)
        STORE.save(self.cfg, d)
        said, sent = [], []
        v = types.SimpleNamespace(cfg=self.cfg, doc=d, path=lambda: STORE.path_of(self.cfg, d["id"]), engine=self.engine, ui=types.SimpleNamespace(say=said.append), _warn=said.append)
        v.shell = types.SimpleNamespace(open_in=lambda *a: True, sculpt=types.SimpleNamespace(add_model=lambda path, fresh: sent.append((path, fresh))))

        def work(fn, end, _t):
            end(fn(), None)
            return True
        v.work = work
        self.assertTrue(SEND.to_sculpt(v))
        (path, fresh), = sent
        self.assertEqual((os.path.basename(path), fresh, said), ("Tablero.glb", True, []))
        info = BR.read(path)
        self.assertFalse(info["ask"])
        got = BR.objects(info)
        self.assertEqual((len(got["layers"]), got["notes"]), (2, []))
        self.assertTrue(20_000 < info["tris"] < 150_000, info["tris"])            # repartida: 24 triángulos no se pueden esculpir
        vols = []
        for layer in got["layers"]:
            pos, tri = layer["mesh"]["pos"], layer["mesh"]["tri"]
            edges = collections.Counter(map(tuple, np.stack([tri, np.roll(tri, -1, axis=1)], axis=2).reshape(-1, 2).tolist()))
            self.assertTrue(all(n == 1 and (b, a) in edges for (a, b), n in edges.items()))      # sigue cerrada
            a, b, c = (np.asarray(pos, float)[tri[:, j]] for j in range(3))
            vols.append(float((a * np.cross(b, c)).sum() / 6))
        np.testing.assert_allclose(sorted(vols), [48_000, 120_000], rtol=1e-4)
        np.testing.assert_allclose(sorted(info["size"]), sorted((240, 30, 60)), atol=1e-3)
        STORE.load(self.cfg, d["id"])                                            # la pieza sigue donde estaba
        self.assertEqual(len(STORE.list_projects(self.cfg)), 1)


if __name__ == "__main__":
    unittest.main()
