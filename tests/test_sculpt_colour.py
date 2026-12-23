"""Pintar color sobre la figura: pinceles, deshacer, guardar, y que llegue a RENDER y a los archivos exportados."""
import os
import tempfile
import unittest

import cv2
import numpy as np

from sculpt import atlas as A
from sculpt import brush as B
from sculpt import doc as D
from sculpt import export as X
from sculpt import live as LV
from sculpt import mesh as M
from sculpt import remesh as RM
from sculpt import scene as SC
from sculpt import store as ST

RED = np.float32([1, 0, 0])


def ball(r=20.0, n=40):
    g = np.linspace(-r - 2, r + 2, n)
    f = r - np.linalg.norm(np.stack(np.meshgrid(g, g, g, indexing="ij"), -1), axis=-1)
    p, t = RM.level(f, (g[0],) * 3, g[1] - g[0])
    return {"pos": p, "rest": p.copy(), "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p))}


def figure(tex=None, uvc=None, color="#C8C8C8"):
    m = D.Model(D.new_doc())
    b = ball()
    if uvc is not None:
        b["uvc"] = uvc(b)
    pid, = m.add_models({"layers": [{"name": "Bola", "mesh": b, "color": color, "tex": tex}]})
    return m, pid


def paint(m, pid, at=(0, 0, 60), way=(0, 0, -1), sym=None, to=None, **kw):
    s = B.Sculptor(m, pid)
    h = s.pick(at, way)
    st = s.stroke(B.Brush(**{"kind": "paint", "radius": 8, "strength": 1, "color": "#FF0000", **kw}), h["point"], h["normal"], sym)
    if to:
        h = s.pick(to, way)
        st.move(h["point"], h["normal"])
    return st.end()


def colour(m, pid, at, way):
    return B.colour_at(m, pid, B.Sculptor(m, pid).pick(at, way))


class Base(unittest.TestCase):
    def sees(self, m, pid, at, way, want, tol=8, msg=""):
        a, b = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (colour(m, pid, at, way), want))
        self.assertLessEqual(max(abs(x - y) for x, y in zip(a, b)), tol, f"{a} y no {b} {msg}")


class TestPintar(Base):
    def test_pinta_sin_mover_y_se_deshace(self):
        m, pid = figure()
        h, before = B.History(m), m.mesh(pid)["pos"].copy()
        step = paint(m, pid, to=(10, 0, 60))
        h.push(step)
        self.assertEqual((step["kind"], step["name"]), ("color", "Pintar"))
        np.testing.assert_array_equal(m.mesh(pid)["pos"], before)
        self.assertFalse(m.sculpted(m.mesh(pid)))
        self.sees(m, pid, (5, 0, 60), (0, 0, -1), "#FF0000")
        self.sees(m, pid, (0, 0, -60), (0, 0, 1), "#C8C8C8", msg="la espalda no se mancha")
        self.assertEqual(h.undo(), "Pintar")
        self.assertFalse(A.painted(m.mesh(pid)))
        h.redo()
        self.sees(m, pid, (5, 0, 60), (0, 0, -1), "#FF0000")

    def test_simetria(self):
        m, pid = figure()
        paint(m, pid, at=(10, 3, 60), sym=0.0, radius=4)
        for x in (-10, 10):
            self.sees(m, pid, (x, 3, 60), (0, 0, -1), "#FF0000")
        self.sees(m, pid, (0, -12, 60), (0, 0, -1), "#C8C8C8")

    def test_la_presion_es_cuanto_tapa(self):
        got = []
        for f in (0.1, 0.4, 1.0):
            m, pid = figure()
            paint(m, pid, strength=f)
            got.append(float(m.mesh(pid)["col"][:, 3].max()))
        self.assertTrue(got[0] < 0.05 < got[1] < 0.4 < 0.95 < got[2], got)

    def test_la_mascara_protege(self):
        m, pid = figure()
        me = m.mesh(pid)
        me["mask"][me["pos"][:, 0] > 0] = 1
        paint(m, pid)
        self.assertEqual(me["col"][me["mask"] == 1, 3].max(), 0)
        self.assertGreater(me["col"][:, 3].max(), 0.9)

    def test_borrar_fundir_y_encima(self):
        m, pid = figure()
        B.fill(m, pid, "#0000FF")
        paint(m, pid)
        self.sees(m, pid, (0, 0, 60), (0, 0, -1), "#FF0000")
        edge = m.mesh(pid)["col"][:, 0].std()
        for _ in range(4):
            paint(m, pid, kind="blend", radius=14, to=(4, 0, 60))
        self.assertLess(m.mesh(pid)["col"][:, 0].std(), edge)
        self.assertAlmostEqual(float(m.mesh(pid)["col"][:, 3].min()), 1, places=5)
        paint(m, pid, invert=True, to=(1, 0, 60))
        self.sees(m, pid, (0, 0, 60), (0, 0, -1), "#C8C8C8")

    def test_rellenar_y_quitar_son_un_paso(self):
        m, pid = figure()
        h = B.History(m)
        h.push(B.fill(m, pid, "#12AB34"))
        self.assertIsNone(B.fill(m, pid, "#12AB34"))
        self.sees(m, pid, (0, 0, -60), (0, 0, 1), "#12AB34")
        h.push(B.unpaint(m, pid))
        self.assertFalse(A.painted(m.mesh(pid)))
        h.undo()
        self.sees(m, pid, (0, 0, -60), (0, 0, 1), "#12AB34")
        with self.assertRaises(ValueError):
            B.Brush("paint", color="rojo")


class TestSeQuedaDondeEstaba(Base):
    """El color sigue en su sitio aunque cambie la malla."""

    def _same(self, a, b, tol):
        """Los mismos colores en los mismos sitios."""
        f, w, _d = RM.Surface(a["pos"], a["tri"], 1.0).at(b["pos"])
        want = D.mix(a["col"][a["tri"][f]], np.clip(w, 0, 1))
        err = np.abs(want[:, 3] - b["col"][:, 3])
        self.assertLess(float(err.mean()), tol)

    def test_mallas_nuevas(self):
        m, pid = figure()
        paint(m, pid, to=(8, 0, 60))
        a = m.mesh(pid)
        for b, tol in ((RM.subdivide(a), 1e-3), (RM.reduce(a, len(a["tri"]) // 2), 0.03), (RM.remesh(a, 4000)[0], 0.03)):
            self.assertEqual(b["col"].shape, (len(b["pos"]), 4))
            self._same(a, b, tol)
            red = b["col"][b["col"][:, 3] > 0.05, :3]
            np.testing.assert_allclose(red, np.tile(RED, (len(red), 1)), atol=0.02, err_msg="lo no pintado no ensucia el borde")

    def test_mover_cambiar_la_receta_y_quitar_lo_esculpido(self):
        doc = D.new_doc()
        ring = [[20 * np.cos(a), 20 * np.sin(a)] for a in np.linspace(0, 2 * np.pi, 40, endpoint=False)]
        doc["parts"] = [D.clean_part({"id": "p", "name": "Disco", "rings": [ring], "color": "#808080"})]
        m = D.Model(doc)
        paint(m, "p")
        m.change("p", depth=5.0)
        m.change("p", thickness=25.0)
        self.sees(m, "p", (0, 0, 90), (0, 0, -1), "#FF0000")
        paint(m, "p", at=(0, 0, 90), kind="inflate", radius=6)
        m.set_mesh("p", RM.subdivide(m.mesh("p")))
        m.from_rings("p")
        self.assertFalse(m.sculpted(m.mesh("p")))
        self.sees(m, "p", (0, 0, 90), (0, 0, -1), "#FF0000")
        self.sees(m, "p", (0, 0, -90), (0, 0, 1), "#808080")

    def test_guardar_y_abrir(self):
        with tempfile.TemporaryDirectory() as cfg:
            m, pid = figure()
            path = ST.save(cfg, m)
            paint(m, pid)
            ST.save(cfg, m)
            n = ST.open(cfg, m.doc["id"])[0] if isinstance(ST.open(cfg, m.doc["id"]), tuple) else ST.open(cfg, m.doc["id"])
            np.testing.assert_allclose(n.mesh(pid)["col"], m.mesh(pid)["col"], atol=1e-4)
            self.assertTrue(os.path.exists(path))
        data = ST.pack(m.mesh(pid))
        self.assertIn("col", ST.unpack(data))
        self.assertNotIn("col", ST.unpack(ST.pack(ball() | {"xy": None})))


def _tex_at(prim, png, p, n):
    """El color de la textura en el punto de la primitiva más cercano a `p` que mira hacia `n`."""
    im = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    d = np.linalg.norm(prim["pos"] - p, axis=1) + 100 * (prim["nrm"] @ np.asarray(n, float) < 0.3)
    u = prim["uv"][d.argmin()] * im.shape[1::-1] - 0.5
    return cv2.remap(im, np.float32([[u[0]]]), np.float32([[u[1]]]), cv2.INTER_LINEAR)[0, 0, ::-1]


class TestTextura(Base):
    def _one(self, sc):
        pr, = [p for me in sc["meshes"].values() for p in me["prims"]]
        return pr, sc["textures"][sc["materials"][pr["mat"]]["maps"]["base"]]["data"]

    def test_nada_se_pisa_y_el_color_es_el_mismo(self):
        m, pid = figure()
        me = m.mesh(pid)
        rgb = 0.5 + 0.5 * np.sin(me["pos"] / 5)
        B.values(me, "color")[:] = np.column_stack([rgb, np.ones(len(rgb))])
        png, uvc = A.baked(m, pid)
        im = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
        n = np.zeros(im.shape[0] * im.shape[1], int)
        for _f, at, bar in A.pixels(uvc * im.shape[1::-1], im.shape[1]):
            np.add.at(n, at[bar.min(axis=1) > 1e-6], 1)
        self.assertEqual(n.max(), 1)
        q = (uvc.mean(axis=1) * im.shape[1::-1] - 0.5).astype(np.float32)
        got = np.concatenate([cv2.remap(im, x[None, :, 0], x[None, :, 1], cv2.INTER_LINEAR)[0, :, ::-1] for x in np.array_split(q, len(q) // 20_000 + 1)]) / 255
        self.assertLess(np.abs(got - rgb[me["tri"]].mean(axis=1)).mean(), 0.012)
        self.assertIs(A.baked(m, pid)[0], png, "no se rehace si no cambia nada")

    def test_trozos_que_se_tapan_van_aparte(self):
        """Un muelle visto de arriba pasa por encima de sí mismo."""
        a = np.linspace(0, 6 * np.pi, 300)
        p = np.concatenate([np.column_stack([r * np.cos(a), r * np.sin(a), a * 2]) for r in (10, 14)])
        i = np.arange(299)
        t = np.concatenate([np.column_stack([i, i + 300, i + 1]), np.column_stack([i + 1, i + 300, i + 301])])
        c, w, h = A.unfold(p, t, 3.0)
        n = np.zeros(w * h, int)
        for _f, at, bar in A.pixels(c, w):
            np.add.at(n, at[bar.min(axis=1) > 1e-6], 1)
        self.assertEqual(n.max(), 1)

    def test_el_dibujo_sigue_debajo(self):
        im = np.zeros((64, 64, 3), np.uint8)
        im[:, :32], im[:, 32:] = (0, 255, 0), (255, 0, 0)         # BGR: izquierda verde, derecha azul
        png = cv2.imencode(".png", im)[1].tobytes()
        m, pid = figure(png, lambda b: (b["pos"][b["tri"]][..., :2] * [1, -1] + 24) / 48)
        self.assertIsNone(A.baked(m, pid))
        paint(m, pid, at=(0, 12, 60), radius=5)
        pr, data = self._one(SC.scene(m))
        for at, want in (((0, 12, 16), (255, 0, 0)), ((-12, 0, 16), (0, 255, 0)), ((12, 0, 16), (0, 0, 255))):
            np.testing.assert_allclose(_tex_at(pr, data, at, (0, 0, 1)), want, atol=12)
        self.sees(m, pid, (-12, 0, 60), (0, 0, -1), "#00FF00")

    def test_en_pantalla_se_ve_lo_pintado(self):
        m, pid = figure()
        live = LV.Live()
        a = live.scene(m)
        self.assertFalse(a["textures"])
        step = paint(m, pid)
        b = live.scene(m)
        self.assertEqual(len(b["textures"]), 1)
        self._one(b)
        self.assertIs(live.scene(m)["meshes"].popitem()[1]["prims"][0], b["meshes"].popitem()[1]["prims"][0])
        s = B.Sculptor(m, pid)
        self.assertTrue(live.moved(pid, s, s.moved(step["ids"].astype(np.int64))), "y se puede seguir esculpiendo")


class TestExportar(unittest.TestCase):
    def test_el_color_sale_y_vuelve(self):
        from sculpt import bring as BR
        with tempfile.TemporaryDirectory() as tmp:
            m, pid = figure(color="#3060C0")
            paint(m, pid)
            for ext in (".glb", ".obj"):
                r = X.export(m, os.path.join(tmp, "a" + ext))
                self.assertEqual(r["tris"], len(m.mesh(pid)["tri"]))
                info = BR.read(r["files"][0])
                n = D.Model(D.new_doc())
                q, = n.add_models(BR.objects(info, "mm" if info["ask"] else None))
                self.assertTrue(M.closed(n.mesh(q)["tri"]))
                for at, way, want in (((0, 0, 60), (0, 0, -1), (255, 0, 0)), ((0, 0, -60), (0, 0, 1), (0x30, 0x60, 0xC0)), ((60, 0, 0), (-1, 0, 0), (0x30, 0x60, 0xC0))):
                    c = colour(n, q, at, way)
                    np.testing.assert_allclose([int(c[i:i + 2], 16) for i in (1, 3, 5)], want, atol=6, err_msg=ext)

    def test_3mf_de_pie_y_con_color(self):
        with tempfile.TemporaryDirectory() as tmp:
            m, pid = figure(color="#3060C0")
            m.change(pid, name='Bola <"1"> & ñ')
            paint(m, pid, at=(0, 60, 0), way=(0, -1, 0))
            r = X.export(m, os.path.join(tmp, "a.3mf"))
            (name, p, t, rgb), = X._read_3mf(r["files"][0])
            self.assertEqual(name, 'Bola <"1"> & ñ')
            self.assertTrue(M.closed(t))
            self.assertGreater(M.volume(p, t), 0)
            top = p[t].mean(axis=1)[:, 2].argmax()
            np.testing.assert_allclose(rgb[top], np.tile([255, 0, 0], (3, 1)), atol=3)
            np.testing.assert_array_equal(rgb[p[t].mean(axis=1)[:, 2].argmin()], np.tile([0x30, 0x60, 0xC0], (3, 1)))
            self.assertTrue(any("no lleva color" in n for n in X.export(m, os.path.join(tmp, "a.stl"))["notes"]))


class TestDeFuera(Base):
    """Un modelo hecho en otro programa (como los de Tripo): malla en muchos trozos de textura, JPEG o WebP, y a veces con agujeros."""

    def _sources(self, tmp, holes):
        from render3d import scene as RS
        from render3d import scene_glb as SG
        b = ball()
        m, pid = figure()
        me = m.mesh(pid)
        rgb = np.where(me["pos"][:, :1] > 0, [0.9, 0.2, 0.1], [0.1, 0.3, 0.9])
        B.values(me, "color")[:] = np.column_stack([rgb, np.ones(len(rgb))])
        png, uvc = A.baked(m, pid)
        im, t = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR), me["tri"]
        keep = np.linalg.norm(me["pos"][t].mean(axis=1) - [0, 20, 0], axis=1) > (4 if holes else 0)
        t, uvc = t[keep], uvc[keep]
        pos, uv, tri = b["pos"][t.reshape(-1)], uvc.reshape(-1, 2), np.arange(3 * len(t)).reshape(-1, 3)
        for kind in ("jpeg", "webp"):
            data, sc = cv2.imencode("." + kind, im)[1].tobytes(), RS.new_scene()
            maps = {k: RS.add_texture(sc, data, "image/" + kind, k) for k in ("base", "normal")}
            RS.add_object(sc, [RS.prim(pos, tri, None, uv, RS.add_material(sc, RS.material(name="tripo_mat", color="#FFFFFF", maps=maps)))], "tripo_node")
            path = os.path.join(tmp, kind + ".glb")
            SG.export(path, sc, "tripo")
            yield path
        with open(os.path.join(tmp, "tripo texture 0.jpg"), "wb") as f:
            f.write(cv2.imencode(".jpg", im)[1].tobytes())
        with open(os.path.join(tmp, "a.mtl"), "w") as f:
            f.write("newmtl tripo_mat\nKd 1 1 1\nmap_Kd tripo texture 0.jpg\n")
        with open(os.path.join(tmp, "a.obj"), "w") as f:
            f.write("mtllib a.mtl\no tripo_node\nusemtl tripo_mat\n" + "".join("v %f %f %f\n" % tuple(x) for x in pos)
                    + "".join("vt %f %f\n" % (u, 1 - v) for u, v in uv) + "".join("f %d/%d %d/%d %d/%d\n" % (a, a, b_, b_, c, c) for a, b_, c in tri + 1))
        yield os.path.join(tmp, "a.obj")

    def test_llega_con_su_color_y_se_puede_pintar_encima(self):
        from sculpt import bring as BR
        for holes in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                for path in list(self._sources(tmp, holes))[:1 if holes else None]:      # con agujeros se remalla: basta uno
                    with self.subTest(os.path.basename(path), holes=holes):
                        info = BR.read(path)
                        d = BR.objects(info, "mm" if info["ask"] else None)
                        self.assertEqual(any("abierta" in n for n in d["notes"]), holes)
                        m = D.Model(D.new_doc())
                        pid, = m.add_models(d)
                        self.assertTrue(M.closed(m.mesh(pid)["tri"]))
                        for x, want in ((10, "#E6331A"), (-10, "#1A4DE6")):
                            for z in (60, -60):
                                self.sees(m, pid, (x, 3, z), (0, 0, -np.sign(z)), want, 14)
                        paint(m, pid, at=(10, 3, 60), radius=5, color="#00FF00")
                        self.sees(m, pid, (10, 3, 60), (0, 0, -1), "#00FF00", 14)
                        self.sees(m, pid, (-10, 3, 60), (0, 0, -1), "#1A4DE6", 14)


class TestRender(unittest.TestCase):
    def test_llega_a_render_y_avisa_al_cambiar(self):
        from render3d import link as RL
        with tempfile.TemporaryDirectory() as cfg:
            m, pid = figure()
            path = ST.save(cfg, m)
            src = {"kind": "figure", "path": path, "project": m.doc["id"]}
            a = RL.read(cfg, src)
            self.assertFalse(a["scene"]["textures"])
            paint(m, pid)
            ST.save(cfg, m)
            b = RL.read(cfg, src)
            self.assertNotEqual(a["sig"], b["sig"])
            self.assertEqual(len(b["scene"]["textures"]), 1)


if __name__ == "__main__":
    unittest.main()
