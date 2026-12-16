"""NIGHTLIFE STUDIO N4: atmósfera (láser, neón, humo, focos) y movimiento (zoom, arrastre, estelas, fantasmas,
ráfaga) como capas de Edits, con el sujeto y las caras protegidos. Imágenes sintéticas, sin red ni modelos."""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import night_atmos as NA  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H, W = 300, 450


def scene():
    """Fondo oscuro, una persona (elipse) en el centro, un cartel de neón magenta y dos lámparas."""
    rng = np.random.default_rng(1)
    img = np.full((H, W, 3), 0.05, np.float32) + rng.random((H, W, 3), dtype=np.float32) * 0.03
    cv2.putText(img, "NEON", (290, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (1.0, 0.1, 0.85), 4)
    for x in (40, 410):
        cv2.circle(img, (x, 30), 6, (1, 1, 0.9), -1)
    a = np.zeros((H, W), np.float32)
    cv2.ellipse(a, (225, 190), (45, 100), 0, 0, 360, 1, -1)
    img[a > 0] = (0.55, 0.42, 0.35)
    return np.clip(img, 0, 1), a


class Base(unittest.TestCase):
    def setUp(self):
        self.img, self.a = scene()
        self.face = np.zeros((H, W), np.float32)
        self._subject, self._faces = NA.subject, NA.faces_mask
        NA.subject = lambda im, key="": cv2.resize(self.a, (im.shape[1], im.shape[0]))
        NA.faces_mask = lambda im, key="": cv2.resize(self.face, (im.shape[1], im.shape[0]))

    def tearDown(self):
        NA.subject, NA.faces_mask = self._subject, self._faces

    def inside(self):
        return cv2.erode((self.a > 0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0

    def outside(self):
        return cv2.dilate((self.a > 0).astype(np.uint8), np.ones((31, 31), np.uint8)) == 0


class Conversiones(unittest.TestCase):
    def test_tablas_precisas(self):
        x = np.random.default_rng(0).random((64, 64, 3), dtype=np.float32)
        ref = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
        self.assertLess(float(np.abs(NA._lin(x) - ref).max()), 1e-4)
        self.assertLess(float(np.abs(NA._srgb(NA._lin(x)) - x).max()), 1e-4)


class Atmosfera(Base):
    def test_cada_tipo_cambia_el_fondo_y_no_el_sujeto(self):
        for kind in NA.ATMOS:
            lay = NA.atmos_defaults(atmo=kind, amount=80, protect=100, density=60)
            out = NA.atmosphere(self.img, lay)
            self.assertEqual(out.shape, self.img.shape)
            self.assertLess(float(np.abs(out - self.img)[self.inside()].max()), 1e-3, kind)
            self.assertGreater(float(np.abs(out - self.img)[self.outside()].mean()), 1e-3, kind)

    def test_sin_cantidad_no_hace_nada(self):
        self.assertIs(NA.atmosphere(self.img, NA.atmos_defaults(amount=0)), self.img)

    def test_caras_limpias_aunque_no_se_proteja_a_la_persona(self):
        cv2.ellipse(self.face, (225, 120), (22, 28), 0, 0, 360, 1, -1)
        lay = NA.atmos_defaults(atmo="laser", amount=100, protect=0, count=24, spread=180, angle=270, y=0.0)
        out = NA.atmosphere(self.img, lay)
        f = cv2.erode((self.face > 0).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        self.assertLess(float(np.abs(out - self.img)[f].max()), 1e-3)
        body = (self.a > 0) & (self.face == 0)
        self.assertGreater(float(np.abs(out - self.img)[body].max()), 0.02)   # el cuerpo sí lo cruza
        lay["faces"] = False
        self.assertGreater(float(np.abs(NA.atmosphere(self.img, lay) - self.img)[f].max()), 1e-3)

    def test_laser_fino_y_de_su_color(self):
        lay = NA.atmos_defaults(atmo="laser", color="#00ff00", amount=80, protect=100, count=6)
        out = NA.atmosphere(self.img, lay)
        d = (out - self.img)[self.outside()]
        lit = d.max(-1) > 0.05
        self.assertTrue(lit.any())
        self.assertLess(float(lit.mean()), 0.5)                      # haces, no un velo
        self.assertGreater(float(d[lit][:, 1].mean()), float(d[lit][:, 0].mean()) * 2)

    def test_mas_haces_mas_luz(self):
        few = NA.atmosphere(self.img, NA.atmos_defaults(atmo="laser", count=2, protect=100))
        many = NA.atmosphere(self.img, NA.atmos_defaults(atmo="laser", count=16, protect=100))
        self.assertGreater(float(many.mean()), float(few.mean()))

    def test_neon_solo_desde_luces_saturadas(self):
        gray = np.full((H, W, 3), 0.3, np.float32)
        self.assertLess(float(np.abs(NA.atmosphere(gray, NA.atmos_defaults(atmo="neon", protect=0)) - gray).max()),
                        1e-3)
        out = NA.atmosphere(self.img, NA.atmos_defaults(atmo="neon", amount=80, protect=100, size=50))
        near = np.zeros((H, W), bool)
        near[40:140, 260:450] = True
        halo = near & (self.img.max(-1) < 0.2)                        # junto al cartel, fuera de las letras
        d = (out - self.img)[halo]
        self.assertGreater(float(d[:, 0].mean()), float(d[:, 1].mean()))   # magenta: más rojo y azul que verde

    def test_humo_baja_el_contraste_y_mas_lejos_del_sujeto(self):
        out = NA.atmosphere(self.img, NA.atmos_defaults(atmo="haze", amount=90, protect=0, density=60, y=0.5))
        self.assertLess(float(out.max(-1).std()), float(self.img.max(-1).std()))
        d = np.abs(out - self.img).mean(-1)
        self.assertGreater(float(d[self.outside()].mean()), float(d[self.inside()].mean()))

    def test_focos_desde_arriba(self):
        out = NA.atmosphere(self.img, NA.atmos_defaults(atmo="spot", amount=80, protect=100, y=0.0, angle=270))
        d = (out - self.img).max(-1)
        self.assertGreater(float(d[:H // 3].mean()), 0.01)

    def test_looks(self):
        self.assertEqual(len(NA.PRESETS), 8)
        for name, p in NA.PRESETS.items():
            self.assertIn(p["atmo"], NA.ATMOS, name)
            self.assertFalse(set(p) - set(NA.ATMOS_DEFAULTS), name)
            out = NA.atmosphere(self.img, NA.atmos_defaults(**p))
            self.assertTrue(np.isfinite(out).all(), name)
            self.assertGreater(float(np.abs(out - self.img).mean()), 1e-3, name)

    def test_cada_tipo_declara_sus_reguladores(self):
        for kind in NA.ATMOS:
            self.assertTrue(set(NA.ATMOS_CTRLS[kind]) <= set(NA.CTRL_RANGES))
        for kind in NA.MOTIONS:
            self.assertTrue(set(NA.MOTION_CTRLS[kind]) <= set(NA.CTRL_RANGES))


class Movimiento(Base):
    def test_sujeto_nitido(self):
        for kind in ("zoom", "ghosts"):
            out = NA.motion(self.img, NA.motion_defaults(motion=kind, amount=70))
            self.assertLess(float(np.abs(out - self.img)[self.inside()].max()), 1e-3, kind)

    def test_zoom_y_arrastre_mueven_el_fondo(self):
        for kind in ("zoom", "drag", "trails"):
            out = NA.motion(self.img, NA.motion_defaults(motion=kind, amount=70, threshold=30))
            self.assertGreater(float(np.abs(out - self.img)[self.outside()].mean()), 1e-3, kind)

    def test_arrastre_luces_por_encima_del_sujeto(self):
        img = self.img.copy()
        cv2.circle(img, (290, 190), 6, (1, 1, 1), -1)              # una luz a la derecha: su estela va hacia atrás
        out = NA.motion(img, NA.motion_defaults(motion="drag", amount=80, angle=0))
        self.assertGreater(float((out - img)[self.inside()].max()), 0.01)

    def test_estelas_conservan_el_color_de_la_luz(self):
        out = NA.motion(self.img, NA.motion_defaults(motion="trails", amount=80, angle=0, threshold=40))
        d = out - self.img
        lit = (d.max(-1) > 0.05) & (self.img.max(-1) < 0.3)          # rastro fuera del cartel
        self.assertTrue(lit.any())
        tr = d[lit]
        self.assertGreater(float(tr[:, 2].mean()), float(tr[:, 1].mean()))   # magenta, no blanco ni rojo

    def test_fantasmas_detras(self):
        out = NA.motion(self.img, NA.motion_defaults(motion="ghosts", amount=60, angle=0, count=3))
        d = np.abs(out - self.img).mean(-1)
        left = d[100:280, 60:170].mean()                            # moviéndose a la derecha: copias a la izquierda
        right = d[100:280, 280:390].mean()
        self.assertGreater(float(left), float(right) * 3)

    def test_rafaga_alineada(self):
        with tempfile.TemporaryDirectory() as tmp:
            rng = np.random.default_rng(5)
            base = np.clip(cv2.GaussianBlur(rng.random((H, W, 3), dtype=np.float32), (0, 0), 2) * 0.8 + 0.1, 0, 1)
            paths = []
            for i, dx in enumerate((4, -3)):
                M = np.float32([[1, 0, dx], [0, 1, 0]])
                f = cv2.warpAffine(base, M, (W, H), borderMode=cv2.BORDER_REFLECT)
                p = os.path.join(tmp, f"r{i}.png")
                cv2.imwrite(p, (f[..., ::-1] * 255).astype(np.uint8))
                paths.append(p)
            out, used = NA.burst(base, paths + [os.path.join(tmp, "no.png")], "mean")
            self.assertEqual(used, 2)
            inner = (slice(20, -20), slice(20, -20))
            self.assertLess(float(np.abs(out - base)[inner].mean()), 0.03)   # alineadas: casi la misma foto
            lay = NA.motion_defaults(motion="burst", amount=100, paths=paths, protect=0)
            self.assertEqual(NA.motion(base, lay).shape, base.shape)
            self.assertIs(NA.burst(base, [], "mean")[0], base)


class EnEdits(Base):
    def test_capas(self):
        import edits_engine as EE
        for kind in ("atmosphere", "motion"):
            lay = EE.new_layer(kind)
            self.assertIn(kind, EE.KINDS)
            self.assertIn(kind, EE.PIXEL_ORDER)
            self.assertTrue(EE._layer_active(lay))
            out, alpha = EE.apply_pixel_layer(self.img, lay, "")
            self.assertEqual(out.shape, self.img.shape)
            self.assertIsNone(alpha)
            lay["amount"] = 0
            self.assertFalse(EE._layer_active(lay))

    def test_opacidad_de_capa(self):
        import edits_engine as EE
        lay = EE.new_layer("atmosphere", atmo="laser", protect=0, amount=100)
        full, _ = EE.apply_pixel_layer(self.img, lay, "")
        lay["opacity"] = 50
        half, _ = EE.apply_pixel_layer(self.img, lay, "")
        np.testing.assert_allclose(half, (self.img + full) / 2, atol=1e-4)


class Interfaz(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_paginas_y_reguladores(self):
        import edits
        import edits_engine as EE
        import night_atmos_ui as NAU
        with tempfile.TemporaryDirectory() as d:
            v = edits.EditsView(d)
            lay = EE.new_layer("atmosphere", atmo="neon")
            v._layer = lambda: lay
            NAU.load(v, lay)
            page = v._pages["atmosphere"]
            self.assertFalse(v.na_aw["count"].isVisibleTo(page))     # el neón no tiene «Cuántos»
            self.assertTrue(v.na_aw["size"].isVisibleTo(page))
            self.assertFalse(v.na_color.isVisibleTo(page))
            lay["atmo"] = "laser"
            NAU.load(v, lay)
            self.assertTrue(v.na_aw["count"].isVisibleTo(page))
            self.assertEqual(v.na_atmo.currentData(), "laser")
            m = EE.new_layer("motion", motion="burst")
            v._layer = lambda: m
            NAU.load(v, m)
            mp = v._pages["motion"]
            self.assertTrue(v.na_paths.isVisibleTo(mp))
            self.assertIn("Sin otras fotos", v.na_paths_lbl.text())
            m["motion"] = "zoom"
            NAU.load(v, m)
            self.assertFalse(v.na_paths.isVisibleTo(mp))
            self.assertTrue(v.na_mw["x"].isVisibleTo(mp))
            v.deleteLater()

    def test_sin_estilos_propios(self):
        with open(os.path.join(ROOT, "night_atmos_ui.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("setStyleSheet", src)
        code = "\n".join(line.split("#", 1)[0] for line in src.splitlines())
        self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}[\"'](?!\s*\))", code.replace('"#b9a8ff"', "")
                                    .replace('"#fff4e0"', "")))


if __name__ == "__main__":
    unittest.main()
