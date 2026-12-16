"""Geometría de Studio (S3): perspectiva vertical/horizontal, distorsión, aspecto, escala y desplazamiento con la
cámara virtual de perspective.py; zona ampliada, «Upright», presets de Lightroom y la sección de la ventana."""
import os
import shutil
import sys
import tempfile
import time
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine as E  # noqa: E402
import studio_engine as SE  # noqa: E402

H, W = 800, 1200


def edificio():
    """Fondo claro con verticales que convergen arriba (cámara inclinada hacia arriba)."""
    img = np.full((H, W, 3), 0.8, np.float32)
    for xb, xt in ((300, 400), (900, 800), (450, 525), (750, 675)):
        cv2.line(img, (xb, H - 1), (xt, 0), (0, 0, 0), 5)
    return img


def separacion(y):
    """Distancia entre las dos líneas de fuera, arriba y abajo."""
    g = y.mean(-1)
    out = []
    for f in (0.15, 0.85):
        xs = np.where(g[int(g.shape[0] * f)] < 0.4)[0]
        out.append(float(xs.max() - xs.min()))
    return out


def textura(seed=1):
    rng = np.random.default_rng(seed)
    return cv2.GaussianBlur(rng.random((H, W, 3)).astype(np.float32), (0, 0), 2)


class Motor(unittest.TestCase):
    def test_sin_geometria_es_lo_de_siempre(self):
        s = SE.new_settings(angle=4)
        self.assertFalse(SE.geo_active(s))
        y = textura()
        np.testing.assert_array_equal(SE.render(y, s, display=True), np.clip(E.rotate(SE.render(
            y, SE.new_settings(), display=True), 4), 0, 1))

    def test_vertical_negativo_endereza_como_lightroom(self):
        img = edificio()
        arriba, abajo = separacion(SE.geometry_stage(img, SE.new_settings(persp_v=0.0, persp_scale=99.99)))
        self.assertLess(arriba / abajo, 0.8)
        arriba, abajo = separacion(SE.geometry_stage(img, SE.new_settings(persp_v=-45.0)))
        self.assertGreater(arriba / abajo, 0.93)
        arriba2, abajo2 = separacion(SE.geometry_stage(img, SE.new_settings(persp_v=30.0)))
        self.assertLess(arriba2 / abajo2, 0.75)  # al revés, cierra más

    def test_upright_propone_la_correccion(self):
        ch, why = SE.geo_auto(edificio() ** 2.2, SE.new_settings(), "vertical")
        self.assertTrue(ch, why)
        self.assertLess(ch["persp_v"], -20)
        arriba, abajo = separacion(SE.geometry_stage(edificio(), SE.new_settings(**ch)))
        self.assertGreater(arriba / abajo, 0.95)

    def test_el_giro_va_en_el_mismo_sentido(self):
        t = textura()
        a = E.rotate(t, 5)
        b = SE.geometry_stage(t, SE.new_settings(angle=5, persp_scale=99.999))
        ca = a[a.shape[0] // 2 - 80:a.shape[0] // 2 + 80, a.shape[1] // 2 - 80:a.shape[1] // 2 + 80]
        cb = b[b.shape[0] // 2 - 80:b.shape[0] // 2 + 80, b.shape[1] // 2 - 80:b.shape[1] // 2 + 80]
        self.assertLess(float(np.abs(ca - cb).mean()), 0.01)

    def test_zona_ampliada_igual_que_la_foto_entera(self):
        lin = textura(2)
        s = SE.new_settings(persp_v=-30, persp_h=15, lens_dist=40, persp_aspect=20, persp_scale=90, persp_x=20,
                            persp_y=-10, angle=3)
        full = SE.geometry_stage(lin, s)
        hh, ww = full.shape[:2]
        self.assertEqual((ww, hh), SE.geo_size(W, H, s))
        box = (0.3, 0.2, 0.6, 0.7)
        tile = SE.geo_region(lin, s, box, lambda p: p)
        y0, x0 = round(0.2 * hh), round(0.3 * ww)
        ref = full[y0:y0 + tile.shape[0], x0:x0 + tile.shape[1]]
        self.assertLess(float(np.abs(ref - tile[:ref.shape[0], :ref.shape[1]]).mean()), 1e-3)

    def test_escala_y_desplazamiento(self):
        lin = np.full((H, W, 3), 0.2, np.float32)
        y = SE.geometry_stage(lin, SE.new_settings(persp_scale=70))
        self.assertGreater(float(y[2, 2].mean()), 0.95)            # fuera de la foto: blanco
        self.assertAlmostEqual(float(y[y.shape[0] // 2, y.shape[1] // 2].mean()), 0.2, places=3)
        a = np.full((H, W, 3), 0.3, np.float32)
        a[:, W // 2:] = 0.6
        r = SE.geometry_stage(a, SE.new_settings(persp_x=40))
        c = SE.geometry_stage(a, SE.new_settings(persp_x=0.001))
        edge = lambda y: int(np.argmax(np.abs(y[y.shape[0] // 2, :, 0] - 0.6) < 0.05))  # noqa: E731
        self.assertGreater(edge(r), edge(c))                        # + = la foto se mueve a la derecha

    def test_distorsion_endereza_un_barril(self):
        import perspective as PSP
        img = np.full((H, W, 3), 0.8, np.float32)
        t = np.linspace(0, 1, 200)
        pts = np.c_[200 + t * 800, np.full(200, 120.0)]               # recta de arriba, sin distorsión
        bent = pts.copy()                                               # con barril (el inverso de quitarlo)
        mx, my = SE._dist_src(pts[:, 0].astype(np.float32), pts[:, 1].astype(np.float32), W, H, 0.3)
        bent[:, 0], bent[:, 1] = mx, my
        cv2.polylines(img, [bent.astype(np.int32).reshape(-1, 1, 2)], False, (0, 0, 0), 3)
        self.assertGreater(np.ptp(bent[:, 1]), 10)
        y = SE.geometry_stage(img, SE.new_settings(lens_dist=100))  # k1 = 0,3
        self.assertLess(PSP.params({"distortion": 100 * SE.GEO_DIST})["distortion"], 30.01)
        g = y.mean(-1)
        cols = [int(c) for c in np.linspace(y.shape[1] * 0.2, y.shape[1] * 0.8, 7)]
        rows = [int(np.argmax(g[:, c] < 0.4)) for c in cols]
        self.assertLess(max(rows) - min(rows), 4)

    def test_render_y_tamano(self):
        s = SE.new_settings(persp_v=-20, persp_aspect=10)
        y = SE.render(textura(), s, display=True)
        self.assertEqual((y.shape[1], y.shape[0]), SE.geo_size(W, H, s))
        self.assertLessEqual(float(y.max()), 1.0)


class Lightroom(unittest.TestCase):
    def test_transformar_entra(self):
        xmp = ('<x:xmpmeta><rdf:Description crs:PerspectiveVertical="-25" crs:PerspectiveHorizontal="+10" '
               'crs:PerspectiveScale="95" crs:PerspectiveAspect="5" crs:PerspectiveX="2" crs:PerspectiveY="-3" '
               'crs:LensManualDistortionAmount="12"/></x:xmpmeta>')
        out, _, ignored = SE.lightroom_to_settings(xmp)
        self.assertEqual(out, {"persp_v": -25.0, "persp_h": 10.0, "persp_scale": 95.0, "persp_aspect": 5.0,
                               "persp_x": 2.0, "persp_y": -3.0, "lens_dist": 12.0})
        self.assertEqual(ignored, 0)

    def test_presets_de_la_foto_sin_perspectiva(self):
        tmp = tempfile.mkdtemp()
        try:
            p = SE.save_preset(tmp, "x", SE.new_settings(persp_v=-20, lens_dist=10, persp_focal=35))
            import json
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            self.assertNotIn("persp_v", data)
            self.assertNotIn("persp_focal", data)
            self.assertEqual(data["lens_dist"], 10)                    # la lente sí va en el preset
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Ventana(unittest.TestCase):
    def test_upright_y_quitar(self):
        import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import studio
        tmp = tempfile.mkdtemp()
        try:
            photos = os.path.join(tmp, "fotos")
            os.makedirs(photos)
            cv2.imwrite(os.path.join(photos, "fachada.jpg"), (edificio() * 255).astype(np.uint8))
            v = studio.StudioView(os.path.join(tmp, "cfg"))
            v.open_folder(photos)
            t0 = time.time()
            while (v.cur is None or v.cur.path not in v._proxy) and time.time() - t0 < 30:
                app.processEvents()
                time.sleep(0.01)
            self.assertIn(v.cur.path, v._proxy)
            v.upright("vertical")
            self.assertLess(v.cur.settings["persp_v"], -20)
            self.assertEqual(v.rows["persp_v"].value(), v.cur.settings["persp_v"])
            self.assertTrue(SE.geo_active(v.cur.settings))
            w, h = v._view_size()
            self.assertEqual((w, h), SE.geo_size(W, H, v.cur.settings))
            v.upright("off")
            self.assertFalse(SE.geo_active(v.cur.settings))
            v.undo()
            self.assertTrue(SE.geo_active(v.cur.settings))
            v.close()
            v.deleteLater()
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
