"""Mezclador de canales, corrección selectiva y los modos «Luz intensa» y «Mezcla definida» como en Photoshop."""
import unittest

import numpy as np

import tests._qt_env  # noqa: F401

import edits_adjust as A
import edits_engine as EE


def px(*v):
    return np.array([[v]], np.float32) / 255.0


class ChannelMixer(unittest.TestCase):
    def test_defaults_leave_the_photo_alone(self):
        img = np.random.default_rng(1).random((9, 11, 3), np.float32)
        for k in ("channel_mixer", "selective_color"):
            self.assertLess(float(np.abs(A.apply(img, k, A.defaults(k)) - img).max()), 1e-6, k)

    def test_rows_and_constant(self):
        p = dict(A.defaults("channel_mixer"), r=[11, 12, 13, 14], g=[21, 22, 23, 24], b=[31, 32, 33, 34])
        np.testing.assert_allclose(A.apply(px(255, 255, 255), "channel_mixer", p)[0, 0], [.50, .90, 1.0], atol=1e-5)
        mono = dict(A.defaults("channel_mixer"), mono=True, gray=[50, 0, 0, 10])
        np.testing.assert_allclose(A.apply(px(102, 7, 200), "channel_mixer", mono)[0, 0], [.3] * 3, atol=1e-5)

    def test_the_three_layers_of_a_real_file(self):
        """Los números de un PSD de prueba sobre blanco: Photoshop guardó (255, 0, 25)."""
        img = px(255, 255, 255)
        for p in (dict(r=[11, 12, 13, 14], g=[21, 22, 23, 24], b=[31, 32, 33, 34]), dict(mono=True, gray=[41, 42, 43, 44]),
                  dict(r=[200, -200, 200, 200], g=[-200, 200, -200, 0], b=[1, 2, 3, 4])):
            img = A.apply(img, "channel_mixer", p)
        np.testing.assert_allclose(img[0, 0] * 255, [255, 0, 25], atol=1)


class SelectiveColor(unittest.TestCase):
    def run_(self, color, inks, rgb, absolute=False):
        p = A.defaults("selective_color")
        p["colors"][color], p["absolute"] = inks, absolute
        return A.apply(px(*rgb), "selective_color", p)[0, 0] * 255

    def test_only_its_own_colors(self):
        for color, mine, other in (("reds", (255, 0, 0), (0, 255, 0)), ("cyans", (0, 255, 255), (255, 0, 0)),
                                   ("whites", (255, 255, 255), (0, 0, 0)), ("blacks", (0, 0, 0), (255, 255, 255))):
            self.assertGreater(np.abs(self.run_(color, [-60 if color == "blacks" else 60] * 3 + [0], mine, True) - mine).max(), 100, color)
            np.testing.assert_allclose(self.run_(color, [60, 60, 60, 0], other, True), other, atol=1e-3)

    def test_ink_goes_the_right_way(self):
        self.assertLess(self.run_("neutrals", [40, 0, 0, 0], (128, 128, 128))[0], 128)          # más cian = menos rojo
        self.assertGreater(self.run_("neutrals", [-40, 0, 0, 0], (128, 128, 128))[0], 128)
        self.assertTrue((self.run_("neutrals", [0, 0, 0, 40], (128, 128, 128)) < 128).all())    # negro: los tres

    def test_the_three_layers_of_a_real_file(self):
        """Photoshop guardó un gris de 234."""
        img = px(255, 255, 255)
        for whites, neutrals, blacks, ab in (((22, 25, 28, 31), (34, 37, 40, 43), (46, 49, 52, 55), False),
                                             ((27, 30, 33, 36), (39, 42, 45, 48), (51, 54, 57, 60), True),
                                             ((-66, -75, -84, -93), (-100,) * 4, (-100,) * 4, False)):
            p = {"absolute": ab, "colors": dict(whites=whites, neutrals=neutrals, blacks=blacks)}
            img = A.apply(img, "selective_color", p)
        self.assertLess(float(np.abs(img * 255 - 234).max()), 6)


class Blends(unittest.TestCase):
    def test_extremes_like_photoshop(self):
        for mode, base, top, want in (("vivid_light", 0, 255, 255), ("vivid_light", 255, 0, 0), ("hard_mix", 0, 255, 0),
                                      ("hard_mix", 255, 0, 255), ("hard_mix", 200, 100, 255), ("hard_mix", 100, 100, 0)):
            lay = EE.new_layer("adjust", adj="solid", blend=mode)
            self.assertEqual(float(A.blend(px(base), px(top), A.mode_of(lay))[0, 0, 0]) * 255, want, (mode, base, top))

    def test_what_was_saved_before_looks_the_same(self):
        rng = np.random.default_rng(3)
        img = np.round(rng.random((24, 24, 3)) * 4).astype(np.float32) / 4
        for mode in A.BLEND_MODES:
            new = EE.new_layer("adjust", adj="solid", p={"color": "#ff0080"}, blend=mode)
            old = {k: v for k, v in new.items() if k != "blend_v"}
            self.assertEqual(A.mode_of(old), mode)
            a, b = (EE.Compositor().render(img.copy(), {"layers": [l]}, (0.0, 0.0, 1.0, 1.0)) for l in (old, new))
            a, b = (x[0] if isinstance(x, tuple) else x for x in (a, b))
            self.assertEqual(np.array_equal(a, b), mode not in A.EXACT_BLENDS, mode)


class Panel(unittest.TestCase):
    def test_every_slider_writes_its_own_value(self):
        from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox
        self.app = QApplication.instance() or QApplication([])
        import edits_ui as UI
        from studio import SliderRow
        for kind in ("channel_mixer", "selective_color"):
            ed = next(c for c in vars(UI).values() if isinstance(c, type) and hasattr(c, "_ui_" + kind))(SliderRow)
            got = []
            ed.changed.connect(lambda p, final: got.append(p))
            ed.load(kind, A.defaults(kind), None)
            pick, rows = ed.findChild(QComboBox), ed.findChildren(SliderRow)
            self.assertEqual(len(rows), 4)
            pick.setCurrentIndex(1)
            rows[2].changed.emit(rows[2].key, 33.0, True)
            self.assertEqual((got[-1]["g"] if kind == "channel_mixer" else got[-1]["colors"]["yellows"])[2], 33.0)
            pick.setCurrentIndex(0)                                      # al volver, los reguladores enseñan lo de ese canal
            self.assertEqual((ed.p["r"] if kind == "channel_mixer" else ed.p["colors"]["reds"])[2], 0.0)
            ed.findChild(QCheckBox).setChecked(True)
            self.assertTrue(got[-1]["mono" if kind == "channel_mixer" else "absolute"])
            if kind == "channel_mixer":
                self.assertFalse(pick.isEnabled())
            ed.deleteLater()


if __name__ == "__main__":
    unittest.main()
