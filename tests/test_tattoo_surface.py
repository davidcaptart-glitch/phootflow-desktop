"""Colocar un tatuaje sobre una malla: formas de resultado conocido, un antebrazo inventado, el enlace al dibujo y la hoja plana."""
import json
import math
import os
import sys
import tempfile
import unittest

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = QApplication.instance() or QApplication([])

import vector_model as VM  # noqa: E402
from render3d import scene as SC  # noqa: E402
from tattoo import model as TM  # noqa: E402
from tattoo import placement as P  # noqa: E402
from tattoo import store as ST  # noqa: E402
from tattoo.surface import OtherMesh, Surface, SurfaceError, from_scene  # noqa: E402
from tests import tattoo_shapes as T  # noqa: E402

FRONT = ((0, 0, 500), (0, 0, -1))


def on(shape, w, h, rot=0, ray=FRONT, **kw):
    s = Surface(*shape, **kw)
    a = s.hit(*ray)
    return s, a, s.lay(a, w, h, rot)


class KnownShapes(unittest.TestCase):
    def flat(self, p, tol):
        s = p.stretch()
        self.assertLess(np.abs(s - 1).max(), tol)
        self.assertFalse(p.folded().any())
        self.assertFalse((p.raster(1.0) < 0).any())

    def test_dome_does_not_tear(self):
        s = Surface(*T.dome())
        a = s.hit((0, 8, 500), (0, 0, -1))
        for quick in (False, True):
            p = s.lay(a, 88, 88, quick=quick)
            r = P.report(p)
            self.assertEqual(len(np.unique(p.faces)), len(p.faces))                          # ningún trozo puesto dos veces
            self.assertEqual((r["twice_mm2"], r["missing_mm2"]), (0, 0))
            z = {(q["row"], q["col"]): q["worst"] for q in r["zones"]}
            self.assertLess(max(z.values()), 0.2 if quick else 0.14)
            if not quick:
                for row in range(3):                                                         # la forma es simétrica: el dibujo, también
                    self.assertAlmostEqual(z[row, 0], z[row, 2], delta=0.025)

    def test_plano_exacto_y_giro_a_favor_del_reloj(self):
        s, a, p = on(T.plane(), 50, 50, 30)
        self.flat(p, 1e-6)
        top = p.point((0, 20)) - p.point((0, 0))                                            # «arriba» del dibujo, girado 30° hacia la derecha
        c = np.degrees(math.atan2(top[0], top[1]))
        self.assertAlmostEqual(c, 30, places=3)
        self.assertAlmostEqual(np.linalg.norm(top), 20, places=4)

    def test_cilindro_no_se_deforma_ni_en_la_costura(self):
        for ray in (FRONT, ((0, 0, -500), (0, 0, 1))):
            with self.subTest(ray=ray):
                _s, _a, p = on(T.cylinder(), 50, 50, ray=ray)
                self.flat(p, 2e-3)
                r = P.report(p)
                self.assertAlmostEqual(r["real_mm"][0], 50, delta=0.1)
                self.assertAlmostEqual(r["real_mm"][1], 50, delta=0.1)
                self.assertEqual(r["notes"], [])

    def test_cilindro_se_ve_del_derecho(self):
        _s, _a, p = on(T.cylinder(), 40, 40)
        self.assertGreater(p.point((15, 0))[0], 5)                                          # la derecha del dibujo, a la derecha de quien mira
        self.assertGreater(p.point((0, 15))[1], 5)

    def test_brazalete_de_vuelta_entera_sin_hueco(self):
        s, a, p = on(T.cylinder(), 2 * math.pi * 30, 20)
        self.assertLess((p.raster(0.5) < 0).mean(), 1e-3)
        self.assertLess(np.linalg.norm(p.point((-94.1, 0)) - p.point((94.1, 0))), 0.6)       # los dos extremos se encuentran

    def test_mas_de_una_vuelta_avisa(self):
        _s, _a, p = on(T.cylinder(), 245, 20)
        r = P.report(p)
        self.assertGreater(r["twice_mm2"], 0.7 * (245 - 188.5) * 20)
        self.assertIn("se pisa", " ".join(n["text"] for n in r["notes"]))

    def test_cono_no_se_deforma(self):
        _s, _a, p = on(T.cone(), 40, 40)
        self.flat(p, 2e-3)

    def test_esfera_pequeno_bien_y_grande_avisa_donde(self):
        s, a, p = on(T.sphere(), 50, 50)
        r = P.report(p)
        self.assertLess(r["worst"], 0.08)
        self.assertAlmostEqual(r["real_mm"][0], 50, delta=1)
        self.assertTrue(r["can"])
        big = P.report(s.lay(a, 130, 130, 0, quick=True))
        self.assertGreater(big["worst"], P.STRONG)
        mid = next(z for z in big["zones"] if z["row"] == z["col"] == 1)
        self.assertLess(mid["worst"], big["worst"])
        self.assertIn("Se deforma mucho", big["notes"][0]["text"])

    def test_antebrazo(self):
        _s, _a, p = on(T.forearm(), 60, 90)
        r = P.report(p)
        self.assertLess(r["worst"], 0.02)
        self.assertAlmostEqual(r["real_mm"][0], 60, delta=0.6)
        self.assertAlmostEqual(r["real_mm"][1], 90, delta=0.9)


class Anchors(unittest.TestCase):
    def test_sigue_a_la_misma_malla_en_otra_postura_y_complexion(self):
        rest, tri = T.forearm()
        s = Surface(rest, tri)
        a = json.loads(json.dumps(s.hit(*FRONT)))
        for kw in ({"muscle": 6.0}, {"bend": 0.5}, {"twist": 0.4}):
            with self.subTest(**kw):
                s2 = s.posed(T.forearm(**kw)[0])
                f, g = s.frame(a), s2.frame(a)
                t = tri[a["tri"]]
                np.testing.assert_allclose(g[0], np.asarray(a["bary"]) @ s2.pos[t], atol=1e-6)   # el mismo punto de la piel
                self.assertTrue(np.isfinite(np.concatenate([np.ravel(x) for x in g])).all())
                p = s2.lay(a, 50, 60)
                self.assertFalse((p.raster(1.0) < 0).any())
                self.assertAlmostEqual(P.report(p)["real_mm"][0], 50, delta=1)
                self.assertEqual(len(f), len(g))

    def test_cuanto_se_estira_un_tatuaje_ya_hecho_al_cambiar(self):
        rest, tri = T.forearm()
        s = Surface(rest, tri)
        p = s.lay(s.hit(*FRONT), 50, 60)
        wide = s.posed(np.asarray(rest) * [1.1, 1, 1.1])                                     # un 10 % más de contorno, el mismo largo
        r = P.report(p, surface=wide)
        self.assertAlmostEqual(r["real_mm"][0], 55, delta=0.6)
        self.assertAlmostEqual(r["real_mm"][1], 60, delta=0.6)
        self.assertAlmostEqual(r["worst"], 0.1, delta=0.02)

    def test_otra_malla_se_rechaza(self):
        a = Surface(*T.cylinder()).hit(*FRONT)
        with self.assertRaises(OtherMesh):
            Surface(*T.sphere()).lay(a, 20, 20)
        with self.assertRaises(OtherMesh):
            Surface(*T.cylinder()).posed(T.sphere()[0])


class NoData(unittest.TestCase):
    def test_no_se_coloca_donde_no_hay_datos(self):
        pos, tri = T.cylinder()
        c = np.asarray(pos)[np.asarray(tri)].mean(axis=1)
        hole = (c[:, 2] > 0) & (np.hypot(c[:, 0], c[:, 1]) < 6)
        s = Surface(pos, tri, no_data=hole)
        with self.assertRaises(SurfaceError):
            s.hit(*FRONT)
        a = s.hit((0, 30, 500), (0, 0, -1))
        ok = P.report(s.lay(a, 20, 20))
        self.assertTrue(ok["can"])
        bad = P.report(s.lay(a, 20, 70))
        self.assertGreater(bad["missing_mm2"], 60)
        self.assertFalse(bad["can"])
        self.assertIn("no hay datos", bad["notes"][0]["text"])

    def test_el_dibujo_hueco_encima_de_lo_que_falta_vale(self):
        s, a, p = on(T.plane(), 400, 20)                                                     # se sale de la malla por los lados
        self.assertFalse(P.report(p)["can"])
        pic = np.zeros((40, 400, 4), np.uint8)
        pic[:, 150:250] = 255
        self.assertTrue(P.report(p, pic)["can"])


class Scene(unittest.TestCase):
    def test_desde_una_escena_con_su_nodo_en_su_sitio(self):
        pos, tri = T.cylinder()
        sc = SC.new_scene()
        nid = SC.add_object(sc, SC.prim(pos, tri), "Brazo")
        m = np.eye(4)
        m[:3, 3] = [100, 0, 0]
        SC.node(sc, nid)["matrix"] = m
        s = from_scene(sc)
        self.assertEqual(len(s.parts), 1)
        p = s.lay(s.hit((100, 0, 500), (0, 0, -1)), 30, 30)
        self.assertAlmostEqual(p.point((0, 0))[0], 100, delta=0.1)


def drawing(path, color="#000000", w=60, h=40, name="x"):
    d = VM.new_document(w * TM.MM_PX, h * TM.MM_PX, name)
    k = TM.MM_PX
    VM.layers(d)[0]["children"].append(VM.rect(10 * k, 10 * k, 40 * k, 20 * k, 0, VM.style(fill=color, stroke=None)))
    VM.save(d, path)


class Placements(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.path = os.path.join(self.dir, "d.pfvector")
        drawing(self.path)
        self.body = os.path.join(self.dir, "brazo.glb")
        open(self.body, "wb").close()
        self.doc = TM.new_project("Prueba")
        self.did = TM.add_design(self.doc, self.path)
        self.did = self.did["id"] if isinstance(self.did, dict) else self.did
        self.surface = Surface(*T.forearm())
        self.at = self.surface.hit(*FRONT)
        self.map = P.add_map(self.doc, self.body, "body", adult=True)

    def test_solo_adultos(self):
        for kind in ("body", "scan", "character"):
            with self.assertRaises(SurfaceError):
                P.add_map(self.doc, self.body, kind)
        self.map["adult"] = False
        with self.assertRaises(SurfaceError):
            P.place(self.doc, self.map, self.did, self.at)
        P.add_map(self.doc, self.body, "object")

    def test_tamano_natural_capas_y_guardar(self):
        p = P.place(self.doc, self.map, self.did, self.at)
        np.testing.assert_allclose(p["size_mm"], [40, 20], atol=0.15)                       # lo dibujado, no la mesa de 60 × 40 (D-353)
        q = P.place(self.doc, self.map, self.did, self.at, w_mm=30, rot=-90)
        np.testing.assert_allclose(q["size_mm"], [30, 15], atol=0.15)
        self.assertEqual(q["rot"], 270)
        P.reorder(self.map, q["id"], 0)
        self.assertEqual([x["id"] for x in self.map["placements"]], [q["id"], p["id"]])
        back = TM.normalize(json.loads(json.dumps(self.doc)))
        self.assertEqual(back["bodymaps"], self.doc["bodymaps"])
        self.assertAlmostEqual(P.report(P.lay(self.surface, back["bodymaps"][0]["placements"][0]))["real_mm"][0], 30, delta=0.4)
        P.change(self.map, p["id"], w_mm=45, rot=10)
        np.testing.assert_allclose(P.get(self.map, p["id"])["size_mm"], [45, 22.5], atol=0.15)
        P.change(self.map, p["id"], locked=True)
        with self.assertRaises(SurfaceError):
            P.change(self.map, p["id"], rot=5)
        P.remove(self.map, q["id"])
        self.assertEqual(len(self.map["placements"]), 1)

    def test_colocaciones_rotas_se_quitan_y_no_tumban_el_proyecto(self):
        good = P.place(self.doc, self.map, self.did, self.at)
        self.map["placements"] += [None, {"asset": 3}, {**good, "anchor": {}}, {**good, "size_mm": [0, 5]},
                                   {**good, "anchor": {**good["anchor"], "up": [float("nan"), 1]}}]
        self.doc["bodymaps"] += ["x", 7]
        back = TM.normalize(self.doc)
        self.assertEqual(len(back["bodymaps"]), 1)
        self.assertEqual(len(back["bodymaps"][0]["placements"]), 1)

    def test_avisa_si_cambia_el_dibujo_de_vector(self):
        p = P.place(self.doc, self.map, self.did, self.at)
        self.assertEqual(P.state(self.doc, p), "ok")
        d = VM.load(self.path)
        VM.save(d, self.path)
        os.utime(self.path, (1, 1))                                                          # guardado sin cambiar nada
        self.assertEqual(P.state(self.doc, p), "ok")
        drawing(self.path, "#C8102E", h=60)
        self.assertEqual(P.state(self.doc, p), "changed")
        P.update(self.doc, p)
        self.assertEqual(P.state(self.doc, p), "ok")
        np.testing.assert_allclose(p["size_mm"], [40, 20], atol=0.15)                       # la mesa crece, lo dibujado no
        os.remove(self.path)
        self.assertEqual(P.state(self.doc, p), "missing")
        with self.assertRaises(SurfaceError):
            P.update(self.doc, p)

    def test_el_dibujo_a_tamano_real(self):
        a = P.art(self.path, [60, 40], 10)
        self.assertEqual(a.shape, (400, 600, 4))
        ink = a[..., 3] > 127
        self.assertAlmostEqual(ink.any(axis=0).sum() / 10, 40, delta=0.2)
        self.assertAlmostEqual(ink.any(axis=1).sum() / 10, 20, delta=0.2)

    def test_mide_y_recorta_lo_dibujado(self):
        """D-353: «70 mm» es lo que mide la tinta. El dibujo ocupa todo el tatuaje, en la hoja y en el 3D; las de antes, igual."""
        box, mm = P.drawn_mm(self.path)
        np.testing.assert_allclose(mm, [40, 20], atol=0.15)
        np.testing.assert_allclose(box, [10 / 60, 10 / 40, 50 / 60, 30 / 40], atol=0.002)
        p = P.place(self.doc, self.map, self.did, self.at, w_mm=70)
        np.testing.assert_allclose(p["size_mm"], [70, 35], atol=0.3)
        a = P.picture(self.doc, p, 4, self.dir)[0]
        self.assertEqual(a.shape[:2], (round(p["size_mm"][1] * 4), 280))
        ink = a[..., 3] > 127
        self.assertGreater(ink.any(axis=0).mean(), 0.98)                                    # de borde a borde, sin papel alrededor
        self.assertGreater(ink.any(axis=1).mean(), 0.97)
        old = {k: v for k, v in p.items() if k != "crop"}                                    # una colocación de antes: la mesa entera
        old = P._clean(old)
        self.assertNotIn("crop", old)
        b = P.picture(self.doc, {**old, "size_mm": [60, 40]}, 4, self.dir)[0]
        self.assertAlmostEqual((b[..., 3] > 127).any(axis=0).sum() / 4, 40, delta=0.5)
        back = TM.normalize(json.loads(json.dumps(self.doc)))
        self.assertEqual(back["bodymaps"][0]["placements"][0]["crop"], p["crop"])
        empty = os.path.join(self.dir, "vacio.pfvector")
        VM.save(VM.new_document(30 * TM.MM_PX, 20 * TM.MM_PX, "v"), empty)
        self.assertEqual(P.drawn_mm(empty)[0], None)                                         # sin nada dibujado: la mesa

    def test_en_una_imagen_el_papel_no_se_tatua(self):
        from PIL import Image
        path = os.path.join(self.dir, "a.png")
        im = np.full((100, 200, 3), 255, np.uint8)
        im[40:60, 50:150] = 0
        Image.fromarray(im).save(path, dpi=(254, 254))
        np.testing.assert_allclose(P.natural_mm(path), [20, 10], atol=0.01)
        np.testing.assert_allclose(P.drawn_mm(path)[1], [10, 2], atol=0.15)                 # la tinta, sin el papel
        a = P.art(path, [20, 10], 10)
        self.assertEqual(int(a[5, 5, 3]), 0)
        self.assertEqual(int(a[50, 100, 3]), 255)

    def test_hoja_plana_a_tamano_real(self):
        a = P.art(self.path, [60, 40], 10)
        page = P.flat_sheet(a, [60, 40], 10)
        dark = (page < 60).all(axis=2)
        x0 = (page.shape[1] - 600) // 2
        block = dark[120:520, x0:x0 + 600]
        self.assertAlmostEqual(block.any(axis=0).sum() / 10, 40, delta=0.2)
        rule = dark[540:]                                                                    # la regla de debajo mide 50 mm
        self.assertAlmostEqual(np.ptp(rule.any(axis=0).nonzero()[0]) / 10, 50, delta=0.5)
        out = os.path.join(self.dir, "plano.png")
        p = P.place(self.doc, self.map, self.did, self.at)
        P.save_flat(out, self.doc, p)
        from PIL import Image
        with Image.open(out) as im:
            mm = im.width / im.info["dpi"][0] * 25.4
        self.assertAlmostEqual(mm, 56 + 24, delta=0.3)                                      # 40 mm dibujados: la hoja, al ancho de la regla de 50

    def test_la_hoja_en_espejo(self):
        a = P.art(self.path, [60, 40], 5)
        a[:, 150:] = 0
        n = P.flat_sheet(a, [60, 40], 5)[60:260]
        m = P.flat_sheet(a, [60, 40], 5, mirror=True)[60:260]
        cx = n.shape[1] // 2
        self.assertTrue((n[100, :cx] < 60).any() and not (n[100, cx + 5:cx + 140] < 60).any())
        self.assertTrue((m[100, cx:] < 60).any() and not (m[100, cx - 140:cx - 5] < 60).any())

    def test_un_escaneo_es_privado_y_no_se_duplica(self):
        scan = P.add_map(self.doc, self.body, "scan", adult=True)
        self.assertTrue(scan["private"])
        scan["private"] = False
        self.assertTrue(P.clean_map(scan)["private"])
        cfg = os.path.join(self.dir, "cfg")
        ST.save(cfg, self.doc)
        two = ST.duplicate(cfg, self.doc)
        self.assertEqual([m["kind"] for m in two["bodymaps"]], ["body"])


if __name__ == "__main__":
    unittest.main()
