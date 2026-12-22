"""STUDIO S5: calibración de cámara (primarios RGB y matiz de las sombras)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import studio_engine as SE  # noqa: E402


def stage(rgb, **kw):
    s = SE.new_settings(**kw)
    return SE.calibration_stage(np.array([[rgb]], np.float32), s)[0, 0]


class Calibracion(unittest.TestCase):
    def test_neutro_no_cambia(self):
        self.assertIsNone(SE.calibration_matrix(SE.new_settings()))
        kw = dict(cal_red_hue=60, cal_red_sat=-40, cal_green_hue=-30, cal_green_sat=50, cal_blue_hue=20,
                  cal_blue_sat=30)
        for g in (0.05, 0.18, 0.7):
            out = stage([g, g, g], **kw)
            self.assertTrue(np.allclose(out, g, atol=1e-5), out)            # el gris sigue gris

    def test_tono_del_rojo(self):
        red = [0.5, 0.05, 0.05]
        up = stage(red, cal_red_hue=80)
        self.assertGreater(up[1] / up[0], 0.1)                              # + = hacia el amarillo
        down = stage(red, cal_red_hue=-80)
        self.assertGreater(down[2] / down[0], 0.1)                          # − = hacia el magenta
        blue = stage([0.05, 0.05, 0.5], cal_red_hue=80)
        self.assertAlmostEqual(float(blue[0]), float(blue[1]), 3)            # el azul sigue siendo azul
        self.assertGreater(blue[2], 8 * blue[0])

    def test_saturacion(self):
        red = np.array([0.5, 0.1, 0.1], np.float32)
        spread = lambda v: float(np.ptp(v) / max(v.mean(), 1e-6))  # noqa: E731
        self.assertGreater(spread(stage(red, cal_red_sat=60)), spread(red))
        self.assertLess(spread(stage(red, cal_red_sat=-60)), spread(red))

    def test_matiz_de_sombras(self):
        dark = stage([0.02, 0.02, 0.02], cal_shadow_tint=80)
        self.assertLess(dark[1], dark[0])                                   # + = magenta
        bright = stage([0.6, 0.6, 0.6], cal_shadow_tint=80)
        self.assertTrue(np.allclose(bright, 0.6, atol=1e-4))                # las luces no se tocan

    def test_revelado_y_lightroom(self):
        lin = np.zeros((30, 30, 3), np.float32)
        lin[..., 0] = 0.4
        lin[..., 1:] = 0.04
        a = SE.render(lin, SE.new_settings(), crop=False)
        b = SE.render(lin, SE.new_settings(cal_red_hue=100), crop=False)
        self.assertGreater(float(b[..., 1].mean()), float(a[..., 1].mean()))
        xmp = '<x:xmpmeta><rdf:Description crs:RedHue="+20" crs:BlueSaturation="-15" crs:ShadowTint="+5"/></x:xmpmeta>'
        s, _, ign = SE.lightroom_to_settings(xmp)
        self.assertEqual((s["cal_red_hue"], s["cal_blue_sat"], s["cal_shadow_tint"], ign), (20, -15, 5, 0))

    def test_propagar(self):
        import propagate as PG
        color = dict((g[0], g[2]) for g in PG.STUDIO_GROUPS)["color"]
        self.assertTrue(set(SE.CAL_KEYS) <= set(color))


if __name__ == "__main__":
    unittest.main()
