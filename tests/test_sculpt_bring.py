"""SCULPT · traer modelos 3D: unidades, ejes, malla cerrada, partes y pintura."""
import os
import struct
import tempfile
import unittest

import cv2
import numpy as np

from forms import export as FX
from render3d import scene as SC
from render3d import scene_glb as SG
from sculpt import bring as BR
from sculpt import doc as D
from sculpt import mesh as M
from sculpt import remesh as RM
from sculpt import scene as S
from sculpt import store as ST

QUADS = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def cube(a=20.0, at=(0, 0, 0), b=None, c=None):
    p = np.array([[x, y, z] for z in (0, 1) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))], float) * [a, b or a, c or a] + at
    return p, np.array([t for q in QUADS for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))])


def fine(p, t, times=3):
    m = {"pos": p, "rest": p, "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p))}
    for _ in range(times):
        m = RM.subdivide(m)
    return m["pos"], m["tri"]


def stl(path, p, t):
    FX.write_stl(path, p, t)


def obj(path, groups, extra=""):
    n, out = 1, [extra]
    for name, (p, t) in groups:
        out += [f"o {name}"] + ["v {} {} {}".format(*q) for q in p.tolist()] + ["f {} {} {}".format(*(q + n)) for q in t]
        n += len(p)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def png(*rows):
    return cv2.imencode(".png", np.array(rows, np.uint8)[..., ::-1])[1].tobytes()


class TestTraer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def at(self, name):
        return os.path.join(self.tmp.name, name)

    def good(self, m, pieces=1):
        r = M.report(m["pos"], m["tri"])
        self.assertEqual((r["closed"], r["pieces"], r["cuts"]), (True, pieces, 0))
        return r["volume"]

    def test_las_unidades_no_se_suponen(self):
        stl(self.at("a.stl"), *cube(20, b=30, c=50))
        info = BR.read(self.at("a.stl"))
        self.assertEqual((info["ask"], info["suggest"], info["up"], info["tris"]), (True, "mm", "Z", 12))
        with self.assertRaisesRegex(ValueError, "unidades"):
            BR.objects(info)
        L, = BR.objects(info, "cm")["layers"]
        np.testing.assert_allclose(np.ptp(L["mesh"]["pos"], axis=0), [200, 500, 300])      # de pie: la Z, hacia arriba
        np.testing.assert_allclose(L["mesh"]["pos"].min(axis=0) + L["mesh"]["pos"].max(axis=0), 0, atol=1e-9)
        self.assertAlmostEqual(self.good(L["mesh"]), 200 * 500 * 300, delta=1)
        self.assertEqual((len(L["mesh"]["tri"]), L["color"], L["tex"], L["name"]), (12, BR.GREY, None, "a"))
        np.testing.assert_allclose(np.ptp(BR.objects(info, "mm", "Y")["layers"][0]["mesh"]["pos"], axis=0), [20, 30, 50])
        with self.assertRaisesRegex(ValueError, "50 metros"):
            stl(self.at("g.stl"), *cube(60))
            BR.objects(BR.read(self.at("g.stl")), "m")

    def test_cada_formato(self):
        p, t = cube(20)
        FX.write_3mf(self.at("a.3mf"), [(p, t)], "Dado")
        with open(self.at("a.ply"), "wb") as f:
            f.write(b"ply\nformat binary_little_endian 1.0\nelement vertex 8\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\n"
                    b"element face 12\nproperty list uchar int vertex_indices\nend_header\n")
            f.write(b"".join(struct.pack("<3fB", *q, 9) for q in p) + b"".join(struct.pack("<B3i", 3, *q) for q in t))
        obj(self.at("a.obj"), [("Uno", (p, t)), ("Dos", cube(10, (40, 0, 0)))])
        sc = SC.new_scene()
        SC.add_object(sc, SC.prim(p, t), "Dado")
        with open(self.at("a.glb"), "wb") as f:
            f.write(SG.glb_bytes(sc))
        for ext, ask in (("3mf", False), ("ply", True), ("obj", True), ("glb", False)):
            info = BR.read(self.at("a." + ext))
            self.assertEqual(info["ask"], ask, ext)
            d = BR.objects(info, "mm" if ask else None)
            self.assertAlmostEqual(self.good(d["layers"][0]["mesh"]), 8000, delta=0.1, msg=ext)
            self.assertEqual(bool(d["notes"]), ext == "ply", (ext, d["notes"]))
        self.assertEqual([L["name"] for L in BR.objects(BR.read(self.at("a.obj")), "mm")["layers"]], ["Uno", "Dos"])
        for name, data in (("a.fbx", b"x"), ("mal.stl", b"solid"), ("mal.glb", b"glTF")):
            with open(self.at(name), "wb") as f:
                f.write(data)
            with self.assertRaises(ValueError):
                BR.read(self.at(name))

    def test_del_reves_y_con_hueco(self):
        p, t = cube(20)
        stl(self.at("a.stl"), p, t[:, ::-1])
        self.assertAlmostEqual(self.good(BR.objects(BR.read(self.at("a.stl")), "mm")["layers"][0]["mesh"]), 8000, delta=0.01)
        q, u = cube(10, (5, 5, 5))
        r, v = cube(6, (40, 0, 0))
        stl(self.at("b.stl"), np.vstack([p, q, r]), np.vstack([t, u[:, ::-1] + 8, v[:, ::-1] + 16]))       # hueco dentro y otro trozo del revés
        self.assertAlmostEqual(self.good(BR.objects(BR.read(self.at("b.stl")), "mm")["layers"][0]["mesh"], 3), 8000 - 1000 + 216, delta=0.01)

    def test_abierto_se_cierra_y_se_dice(self):
        p, t = fine(*cube(20))
        hole = np.delete(t, np.argsort(np.linalg.norm(p[t].mean(axis=1) - [10, 10, 20], axis=1))[:6], axis=0)
        whole = cube(8, (40, 0, 0))
        obj(self.at("a.obj"), [("Caja", (np.vstack([p, whole[0]]), np.vstack([hole, whole[1] + len(p)])))])
        d = BR.objects(BR.read(self.at("a.obj")), "mm")
        self.assertRegex(d["notes"][0], "venía abierta")
        self.assertAlmostEqual(self.good(d["layers"][0]["mesh"], 2) / 8512, 1, delta=0.05)
        sheet = np.array([[0, 0, 0], [20, 0, 0], [20, 20, 0], [0, 20, 0]], float), np.array([[0, 1, 2], [0, 2, 3]])
        obj(self.at("b.obj"), [("Caja", cube(20)), ("Papel", sheet)])
        d = BR.objects(BR.read(self.at("b.obj")), "mm")
        self.assertEqual([L["name"] for L in d["layers"]], ["Caja"])
        self.assertIn("lámina", d["notes"][0])
        obj(self.at("c.obj"), [("Papel", sheet)])
        with self.assertRaisesRegex(ValueError, "lámina"):
            BR.objects(BR.read(self.at("c.obj")), "mm")

    def test_abierto_con_mucho_detalle_se_elige_con_cuanto_se_cierra(self):
        from unittest import mock
        p, t = fine(*cube(20), times=7)
        stl(self.at("a.stl"), p, t[6:])
        info = BR.read(self.at("a.stl"))
        self.assertEqual(info["open"], [len(t) - 6])
        stl(self.at("b.stl"), p, t)
        self.assertEqual(BR.read(self.at("b.stl"))["open"], [])                 # cerrado: se queda como está, sin preguntar
        got = []

        def fake(m, target, wound=True):
            got.append(target)
            q, s = fine(*cube(20), times=2)
            return {"pos": q, "rest": q, "tri": s, "side": np.zeros(len(s), np.uint8), "mask": np.zeros(len(q))}, 0.0
        with mock.patch.object(BR.RM, "remesh", fake):
            d = BR.objects(info, "mm")
            BR.objects(info, "mm", detail=250_000)
        self.assertEqual(got, [60_000, len(t) - 6])                             # nunca más de los que traía
        self.assertIn("de 196.602 a 192", d["notes"][0])

    def test_cuanto_detalle_cabe(self):
        got = BR.choices([1_000_000], free=16e9)
        self.assertEqual([(o["tris"], o["fits"]) for o in got], [(60_000, True), (250_000, True), (500_000, True), (1_000_000, True)])
        self.assertEqual([o["fits"] for o in BR.choices([1_000_000], free=4e9)], [True, True, False, False])
        self.assertEqual([o["fits"] for o in BR.choices([1_000_000], free=0)], [True, False, False, False])     # el de siempre, siempre
        self.assertEqual([o["tris"] for o in BR.choices([100_000, 80_000], free=16e9)], [120_000, 180_000])
        self.assertEqual([o["tris"] for o in BR.choices([1_000_000], others=1_600_000, free=16e9)], [60_000, 250_000])
        self.assertGreater(BR.free_ram(), 0)

    def test_su_pintura(self):
        p, t = cube(20)
        four = png([[255, 0, 0], [0, 255, 0]], [[0, 0, 255], [255, 255, 0]])
        sc = SC.new_scene()
        tid = SC.add_texture(sc, four, "image/png", "t")
        ms = [SC.add_material(sc, SC.material(color="#FFFFFF", maps={"base": tid})), SC.add_material(sc, SC.material(color="#102030"))]
        c = p[t].reshape(-1, 3)
        uv = np.tile([0.25, 0.25], (18, 1))
        uv[9:] = [1.75, 0.75]                                   # se repite: el (1.75, 0.75) es el (0.75, 0.75)
        SC.add_object(sc, [SC.prim(c[:18], np.arange(18).reshape(-1, 3), None, uv, ms[0]), SC.prim(c[18:], np.arange(18).reshape(-1, 3), None, None, ms[1])], "Dado")
        info = {"scene": sc, "name": "x", "ask": False, "up": "Y", "notes": []}
        d = BR.objects(info)
        L, = d["layers"]
        self.good(L["mesh"])
        im = cv2.imdecode(np.frombuffer(L["tex"], np.uint8), 1)
        at = (L["mesh"]["uvc"].mean(axis=1) * [im.shape[1], im.shape[0]]).astype(int)
        got = [tuple(int(v) for v in im[y, x][::-1]) for x, y in at]
        self.assertEqual(got, [(255, 0, 0)] * 3 + [(255, 255, 0)] * 3 + [(16, 32, 48)] * 6)
        # en la figura: se pinta, se guarda, se subdivide y vuelve igual
        m = D.Model(D.new_doc("x"))
        a, = m.add_models(d)
        b, = m.add_models(BR.objects(info))
        self.assertAlmostEqual(m.mesh(b)["pos"][:, 2].min(), m.mesh(a)["pos"][:, 2].max())
        m.change(b, depth=5.0)
        self.assertAlmostEqual(m.mesh(b)["pos"][:, 2].min(), 15)
        m.set_mesh(a, RM.subdivide(m.mesh(a)))
        self.assertEqual(D.get(m.doc, a)["own"]["kind"], "model")
        ST.save(self.tmp.name, m)
        n, note = ST.open(self.tmp.name, m.doc["id"])
        self.assertEqual(note, "")
        np.testing.assert_allclose(n.mesh(a)["uvc"], m.mesh(a)["uvc"], atol=1e-6)
        self.assertEqual([len(o["prims"]) for o in S.scene(n)["meshes"].values()], [1, 1])

    def test_liso_y_del_mismo_color(self):
        p, t = cube(20)
        with open(self.at("m.mtl"), "w") as f:
            f.write("newmtl a\nKd 1 0 0\nnewmtl b\nKd 1 0 0\n")
        obj(self.at("a.obj"), [("Uno", (p, t))], "mtllib m.mtl\nusemtl a")
        L, = BR.objects(BR.read(self.at("a.obj")), "mm")["layers"]
        self.assertEqual((L["color"], L["tex"], "uvc" in L["mesh"]), ("#FF0000", None, False))

    def test_muchos_objetos_llegan_en_uno(self):
        obj(self.at("a.obj"), [(f"o{i}", cube(5, (i * 10, 0, 0))) for i in range(BR.MANY + 1)])
        d = BR.objects(BR.read(self.at("a.obj")), "mm")
        self.assertEqual((len(d["layers"]), "unidos" in d["notes"][0]), (1, True))
        self.good(d["layers"][0]["mesh"], BR.MANY + 1)


class TestSacar(unittest.TestCase):
    def test_dos_zonas_que_se_tocan_en_un_punto_salen_enteras(self):
        """Al leer el archivo, los puntos se unen por su sitio: eso no es un agujero. Que falte un triángulo, sí."""
        from sculpt import export as X
        (p, t), (q, u) = cube(20), cube(10, (20, 0, 0))                # comparten un lado entero y dos puntos
        w, s = X._weld([(p, t), (q, u)])
        self.assertLess(len(w), 16)
        self.assertTrue(X._whole(s))
        self.assertFalse(X._whole(s[1:]))


if __name__ == "__main__":
    unittest.main()
