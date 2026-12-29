"""«Probar en 3D» sin ventana: el modelo abierto, la copia del dibujo, seguir al original, la hoja y lo privado. Formas inventadas."""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tests._qt_env  # noqa: F401,E402

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import tattoo_shapes as T  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import tattoo.model as TM  # noqa: E402
import tattoo.placement as P  # noqa: E402
import tattoo.stage as S  # noqa: E402
import tattoo.store as TS  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402
from tattoo.surface import SurfaceError  # noqa: E402
from test_tattoo_surface import drawing  # noqa: E402

FRONT = ((0, 0, 500), (0, 0, -1))


def arm(path, gap=False, size=1.0):
    """Un antebrazo inventado; con `gap`, el lado derecho sin datos."""
    pos, tri = T.forearm()
    sc = SC.new_scene()
    skin = SC.add_material(sc, SC.material(name="Piel"))
    prims = [SC.prim(pos * size, tri, mat=skin)]
    if gap:
        no = SC.add_material(sc, SC.material(name="Sin datos"))
        k = pos[tri].mean(axis=1)[:, 0] > 15
        prims = [SC.prim(pos * size, tri[~k], mat=skin), SC.prim(pos * size, tri[k], mat=no)]
    SC.add_object(sc, prims, "Brazo")
    SG.export(path, sc)
    return path


def pixels(lk):
    return cv2.imdecode(np.frombuffer(lk["texture"]["data"], np.uint8), cv2.IMREAD_UNCHANGED)[..., [2, 1, 0, 3]]


class Stage(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir, self.cfg = t.name, os.path.join(t.name, "cfg")
        self.path = os.path.join(self.dir, "d.pfvector")
        drawing(self.path)
        self.doc = TM.new_project("Prueba")
        self.did = TM.add_design(self.doc, self.path)["id"]
        self.kept = TS.drawings_dir(self.cfg, self.doc["id"])

    def model(self, kind="object", adult=False, **kw):
        self.map = P.add_map(self.doc, arm(os.path.join(self.dir, "brazo.glb"), **kw), kind, adult)
        self.st = S.open_stage(self.map)
        return self.st

    def put(self, **kw):
        self.p = P.place(self.doc, self.map, self.did, self.st.hit(*FRONT), **kw)
        return self.p

    def test_scene_keeps_the_mesh_and_the_order(self):
        st = self.model()
        p = self.put(w_mm=30)
        patch = st.lay(p)
        im, _r = P.picture(self.doc, p, 10, self.kept)
        a, b = S.look(im, p["size_mm"], st.tint(patch, "3")), S.strain(patch, im)
        one, two = st.scene([(patch, b), (patch, a)]), st.scene([(patch, a)], None, "5")
        body = next(n for n in one["nodes"] if n["id"] != S.INK)["mesh"]
        self.assertIs(one["meshes"][body]["prims"][0], two["meshes"][body]["prims"][0])      # al cambiar el dibujo o el tono no se vuelve a subir la malla
        self.assertNotIn(S.INK, [n["id"] for n in st.scene()["nodes"]])
        prims = one["meshes"][S.INK]["prims"]
        mid = [(q["pos"].min(axis=0) + q["pos"].max(axis=0)) / 2 for q in prims]
        np.testing.assert_allclose(mid[0], mid[1])                                           # el visor las pinta en este orden
        self.assertFalse(SC.problems(one))
        skin = st.surface.p[st.surface.wt[patch.faces]]
        far = np.linalg.norm(prims[0]["pos"][:-2].reshape(-1, 3, 3) - skin, axis=2)
        self.assertLess(far.max(), 0.2)

    def test_the_ink_is_where_the_drawing_says(self):
        im = np.zeros((200, 300, 4), np.uint8)
        im[50:150, 60:240] = [0, 0, 0, 255]
        a = pixels(S.look(im, (60, 40), np.array([0.6, 0.4, 0.3])))
        self.assertGreater(a.shape[0], 200)
        y, x = a.shape[0] // 2, a.shape[1] // 2
        self.assertGreater(a[y, x, 3], 250)
        self.assertEqual(a[10, 10, 3], 0)
        self.assertLess(a[y, x, :3].max(), 60)
        red = pixels(S.look(im, (60, 40), np.array([0.6, 0.4, 0.3]), wrong=True))
        self.assertGreater(int(red[y, x, 0]) - int(red[y, x, 1]), 100)
        self.assertAlmostEqual(int(pixels(S.look(im, (60, 40), np.ones(3), 0.5))[y, x, 3]), 128, delta=2)

    def test_la_tinta_que_llega_al_borde_no_se_repite_fuera(self):
        """Fuera de la textura se repite su último píxel: sin tinta, tampoco en las copias reducidas con las que se ve de lejos."""
        im = np.zeros((1000, 800, 4), np.uint8)
        im[...] = [0, 0, 0, 255]
        look = S.look(im, (40, 50), np.array([0.6, 0.4, 0.3]))
        a = pixels(look)[..., 3].astype(np.float32)
        self.assertAlmostEqual(look["pad"][0] * a.shape[1], (a.shape[1] - 800) / 2, places=3)
        for _level in range(6):
            self.assertLess(max(a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max()), 0.5)
            a = cv2.resize(a, (a.shape[1] // 2, a.shape[0] // 2), interpolation=cv2.INTER_AREA)

    def test_strain_colours(self):
        pos, tri = T.sphere(50)
        from tattoo.surface import Surface
        s = Surface(pos, tri)
        a = s.hit(*FRONT)
        im = np.zeros((300, 300, 4), np.uint8)
        cv2.circle(im, (150, 150), 140, (0, 0, 0, 255), 4)
        small, big = pixels(S.strain(s.lay(a, 15, 15), im)), pixels(S.strain(s.lay(a, 110, 110), im))
        c = small.shape[0] // 2
        self.assertGreater(small[c, c, 3], 150)                                              # también dentro de lo que encierra el dibujo
        self.assertEqual(small[4, 4, 3], 0)
        self.assertGreater(int(small[c, c, 1]), int(small[c, c, 0]) + 80)                    # verde
        ring = big[c, 14 + 4]
        self.assertGreater(int(ring[0]), int(ring[1]))                                       # rojo en el borde

    def test_no_data_is_striped_and_cannot_be_used(self):
        st = self.model("scan", True, gap=True)
        self.assertTrue(st.has_gaps)
        self.assertIsNone(st.hit((25, 0, 500), (0, 0, -1)))
        p = self.put(w_mm=60)
        im, _r = P.picture(self.doc, p, 8, self.kept)
        self.assertFalse(st.report(st.lay(p), im)["can"])
        names = {m["name"]: m for m in st.scene()["materials"].values()}
        self.assertIn("base", names["Sin datos"]["maps"])

    def test_units_when_the_file_does_not_say(self):
        path = os.path.join(self.dir, "b.obj")
        pos, tri = T.plane(20, 4)
        with open(path, "w", encoding="utf-8") as f:
            f.writelines("v %f %f %f\n" % tuple(v) for v in pos)
            f.writelines("f %d %d %d\n" % tuple(t + 1) for t in tri)
        sc, info = S.read_model(path, "cm")
        self.assertTrue(info["asked"])
        self.assertAlmostEqual(S.size_mm(sc)[0], 200, delta=1e-3)
        with self.assertRaises(SurfaceError):
            S.read_model(os.path.join(self.dir, "no.glb"))

    def test_only_adults(self):
        m = P.add_map(self.doc, arm(os.path.join(self.dir, "b.glb")), "scan", True)
        m["adult"] = False
        with self.assertRaises(SurfaceError):
            S.open_stage(m)
        with self.assertRaises(SurfaceError):
            TS.add_scan(self.cfg, self.doc, m["path"], False)
        self.assertFalse(os.path.exists(TS.private_dir(self.cfg, self.doc["id"])))

    def test_last_drawing_survives(self):
        self.model()
        p = self.put()
        P.follow(self.doc, self.map, self.kept)
        self.assertTrue(os.path.isfile(os.path.join(self.kept, p["copy"])))
        a, reduced = P.picture(self.doc, p, 5, self.kept)
        self.assertFalse(reduced)
        os.remove(self.path)
        self.assertEqual(P.follow(self.doc, self.map, self.kept), [{"id": p["id"], "what": "missing"}])
        b, reduced = P.picture(self.doc, p, 5, self.kept)
        self.assertTrue(reduced)
        self.assertLess(np.abs(a.astype(int) - b)[..., 3].mean(), 2)
        two = TS.duplicate(self.cfg, self.doc)                                               # la copia viaja con el proyecto duplicado
        self.assertEqual(two["bodymaps"][0]["placements"][0]["copy"], p["copy"])

    def test_follows_the_original_except_locked(self):
        self.model()
        p, q = self.put(rot=20), P.place(self.doc, self.map, self.did, self.st.hit(*FRONT))
        q["locked"] = True
        P.follow(self.doc, self.map, self.kept)
        at, was = dict(p["anchor"]), q["sig"]
        sheet = os.path.join(self.dir, "hoja.png")
        P.save_flat(sheet, self.doc, p, 100, folder=self.kept)
        n = P.note_sheet(self.doc, p, sheet, False)
        self.assertEqual(P.sheet_state(p, n), "ok")
        before = open_bytes(sheet)
        drawing(self.path, "#FF0000", 60, 60)
        os.utime(self.path, (time.time() + 5,) * 2)
        got = P.follow(self.doc, self.map, self.kept)
        # la mesa pasa a 60 × 60 pero lo dibujado sigue midiendo 40 × 20 (D-353): el tamaño no cambia
        self.assertEqual(got, [{"id": p["id"], "what": "updated"}, {"id": q["id"], "what": "locked"}])
        np.testing.assert_allclose(p["size_mm"], [40, 20], atol=0.15)
        self.assertEqual((p["anchor"], p["rot"]), (at, 20))
        self.assertEqual(q["sig"], was)
        self.assertAlmostEqual(q["size_mm"][1], 20, delta=0.15)
        red = P.picture(self.doc, p, 2, self.kept)[0]
        old, reduced = P.picture(self.doc, q, 2, self.kept)
        self.assertTrue(reduced)
        self.assertGreater(red[red.shape[0] // 2, red.shape[1] // 2, 0], 200)                # el centro de lo dibujado
        self.assertLess(old[old.shape[0] // 2, old.shape[1] // 2, 0], 40)
        self.assertEqual(P.sheet_state(p, n), "old")
        self.assertEqual(open_bytes(sheet), before)
        self.assertEqual(P.follow(self.doc, self.map, self.kept), [{"id": q["id"], "what": "locked"}])

    def test_live_document_wins_over_the_saved_one(self):
        self.model()
        p = self.put()
        import vector_model as VM
        live = VM.load(self.path)
        VM.layers(live)[0]["children"].clear()
        self.assertEqual(P.picture(self.doc, p, 2, self.kept, live)[0][..., 3].max(), 0)
        self.assertGreater(P.picture(self.doc, p, 2, self.kept)[0][..., 3].max(), 200)

    def test_sheet_says_its_side(self):
        a = np.zeros((200, 300, 4), np.uint8)
        x, y = P.flat_sheet(a, [60, 40], 5), P.flat_sheet(a, [60, 40], 5, mirror=True)
        self.assertEqual(x.shape, y.shape)
        self.assertTrue((x[-30:] != y[-30:]).any())                                          # el texto de abajo cambia
        self.assertTrue((x[:-32] == y[:-32]).all())

    def test_a_copy_of_the_project_has_its_own_figure(self):
        """Una figura de SCULPT vive dentro del proyecto: la copia no puede depender del original."""
        d = os.path.join(TS.project_dir(self.cfg, self.doc["id"]), "modelos")
        os.makedirs(d)
        P.add_map(self.doc, arm(os.path.join(d, "f.glb")), "character", True)
        P.add_map(self.doc, arm(os.path.join(self.dir, "fuera.glb")), "object")
        TS.save(self.cfg, self.doc)
        new = TS.duplicate(self.cfg, self.doc)
        self.assertTrue(new["bodymaps"][0]["path"].startswith(TS.project_dir(self.cfg, new["id"])))
        self.assertTrue(os.path.isfile(new["bodymaps"][0]["path"]))
        self.assertEqual(new["bodymaps"][1]["path"], self.doc["bodymaps"][1]["path"])          # lo de fuera, enlazado como estaba

    def test_scan_is_private(self):
        src = arm(os.path.join(self.dir, "ana.glb"))
        TS.save(self.cfg, self.doc)
        m = TS.add_scan(self.cfg, self.doc, src, True)
        self.assertTrue(m["path"].startswith(TS.private_dir(self.cfg, self.doc["id"])))
        self.assertTrue(m["private"])
        S.open_stage(m)
        TS.save(self.cfg, self.doc, version=False)
        TS.snapshot(self.cfg, self.doc, "con escaneo")
        two = TS.duplicate(self.cfg, self.doc)
        self.assertEqual(two["bodymaps"], [])
        self.assertFalse(os.path.exists(TS.private_dir(self.cfg, two["id"])))
        from library.catalog import Catalog
        cat = Catalog(os.path.join(self.dir, "c.db"), adapters=[])
        self.addCleanup(cat.close)
        pv = cat.privacy(cat.add_asset(m["path"], module="file", name="x")["id"])
        self.assertTrue(any("escaneo" in r for r in pv["reasons"]))
        self.assertEqual(TS.forget_scan(self.cfg, self.doc, m["id"]), src)                   # el de partida se queda, y se dice
        self.assertFalse(os.path.exists(m["path"]))
        self.assertTrue(os.path.exists(src))
        for v in TS.versions(self.cfg, self.doc["id"]):
            with open(v["path"], encoding="utf-8") as f:
                self.assertEqual(json.load(f)["bodymaps"], [])


def open_bytes(p):
    with open(p, "rb") as f:
        return f.read()


if __name__ == "__main__":
    unittest.main()
