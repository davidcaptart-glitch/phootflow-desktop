"""SCULPT, el pincel «Textura»: los dibujos incluidos, el relieve de una foto, una sola capa por zona y la ficha."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from sculpt import brush as B  # noqa: E402
from sculpt import texture as TX  # noqa: E402
from tests.test_sculpt_view import Base  # noqa: E402
from tools.medir_sculpt import ball  # noqa: E402


def picture(d: str, name: str = "foto de prueba.jpg") -> str:
    y, x = np.mgrid[0:300, 0:420]
    a = np.uint8(120 + 80 * np.sin(x / 11) * np.sin(y / 11) + x / 8)
    p = os.path.join(d, name)
    Image.fromarray(a).save(p)
    return p


class Dibujos(unittest.TestCase):
    def test_the_included_ones_repeat_without_a_seam(self):
        for k in TX.BUILTIN:
            a = TX.height(k)
            self.assertEqual((a.shape, a.dtype), ((TX.SIDE, TX.SIDE), np.float32))
            self.assertTrue(np.isfinite(a).all() and np.abs(a).max() <= 1.001 and np.ptp(a) > 0.5, k)
            for ax in (0, 1):                                     # el salto del borde no es mayor que el de dentro
                inside = np.abs(np.diff(a, axis=ax)).mean(axis=1 - ax)
                edge = np.abs(np.take(a, 0, ax) - np.take(a, -1, ax)).mean()
                self.assertLessEqual(edge, inside.max() * 1.05 + 0.01, (k, ax))
            np.testing.assert_array_equal(a, TX._make(k).astype(np.float32))

    def test_a_photo_becomes_a_relief_and_nothing_else_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            src = picture(d)
            k = TX.add(d, src)
            self.assertEqual(TX.add(d, src), k)                   # la misma no se repite
            self.assertEqual(TX.own(d), [(k, "foto de prueba")])
            a = TX.height(k, d)
            self.assertLess(abs(float(a.mean())), 0.1)            # ni sube ni baja la pieza entera
            im = Image.open(os.path.join(TX.folder(d), k[4:] + ".png"))
            self.assertFalse(im.info.get("exif") or im.getexif())
            self.assertEqual(TX.picture(k, d).shape, (96, 96))
            TX.remove(d, k)
            self.assertEqual(TX.own(d), [])
            self.assertTrue(os.path.exists(src))

    def test_what_cannot_be_used_says_why(self):
        with tempfile.TemporaryDirectory() as d:
            flat, bad = os.path.join(d, "lisa.png"), os.path.join(d, "rota.png")
            Image.new("L", (64, 64), 90).save(flat)
            with open(bad, "wb") as f:
                f.write(b"esto no es una imagen")
            for p in (flat, bad):
                with self.assertRaises(ValueError):
                    TX.add(d, p)
            self.assertEqual(TX.own(d), [])
            with self.assertRaises(KeyError):
                TX.height("own:nada", d)

    def test_a_cut_out_drawing_keeps_its_shape(self):
        with tempfile.TemporaryDirectory() as d:
            a = np.zeros((200, 200, 4), np.uint8)
            a[60:140, 60:140] = 255
            p = os.path.join(d, "sello.png")
            Image.fromarray(a).save(p)
            h = TX.from_photo(p)
            self.assertAlmostEqual(float(h[256, 256]), 1, 2)
            self.assertAlmostEqual(float(h[20, 20]), 0, 2)


class Pincel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = ball(100)
        cls.base = cls.m.mesh("p")["pos"].copy()

    def setUp(self):
        self.m.mesh("p")["pos"][:] = self.base
        self.s = B.Sculptor(self.m, "p")
        self.s.moved(np.arange(len(self.base)))

    def brush(self, **kw):
        return B.Brush("texture", kw.pop("r", 12), 1, "flat", **{"tex": TX.height("leather"), "period": 60, "deep": 1.5, **kw})

    def paint(self, b, at, sym=None):
        st = None
        for x, y in at:
            h = self.s.pick((x, y, 300), (0, 0, -1))
            if st is None:
                st = self.s.stroke(b, h["point"], h["normal"], sym)
            else:
                st.dab(h["point"], h["normal"])
        return st.end()

    def out(self):
        return np.linalg.norm(self.s.pos - self.base, axis=1)

    def test_insisting_never_goes_over_the_height(self):
        self.paint(self.brush(), [(0, 0)] * 12)
        once = self.s.pos.copy()
        self.assertGreater(self.out().max(), 1.0)
        self.assertLess(self.out().max(), 1.5 * 1.001)
        self.paint(self.brush(), [(0, 0)] * 5)                    # ni con otro trazo igual
        np.testing.assert_allclose(self.s.pos, once, atol=2e-3)

    def test_two_strokes_make_one_drawing(self):
        self.paint(self.brush(r=40), [(0, 0)])
        full = self.s.pos.copy()
        self.setUp()
        for x in range(-24, 25, 6):
            self.paint(self.brush(r=14), [(x, y) for y in range(-24, 25, 6)])
        c = np.nonzero((np.hypot(self.base[:, 0], self.base[:, 1]) < 18) & (self.base[:, 2] > 0))[0]
        np.testing.assert_allclose(self.s.pos[c], full[c], atol=0.02)

    def test_undoing_starts_a_new_layer(self):
        step = self.paint(self.brush(), [(0, 0)])
        self.assertEqual((step["kind"], step["name"]), ("points", "Textura"))
        after = self.s.pos.copy()
        self.s.pos[step["ids"]] = step["before"]
        self.s.moved(step["ids"].astype(np.int64))
        np.testing.assert_array_equal(self.s.pos, self.base)
        self.paint(self.brush(), [(0, 0)])
        np.testing.assert_allclose(self.s.pos, after, atol=1e-4)

    def test_ctrl_goes_in_and_the_mask_holds(self):
        k = self.m.mesh("p")
        k["mask"][:] = np.where(self.base[:, 0] > 0, 1, 0).astype(k["mask"].dtype) * (255 if k["mask"].dtype == np.uint8 else 1)
        self.paint(self.brush(invert=True), [(0, 0)])
        d = (self.s.pos - self.base) @ [0, 0, 1]
        self.assertLess(d[self.base[:, 0] < 0].min(), -0.8)
        self.assertEqual(np.abs(d[self.base[:, 0] > 0]).max(), 0)
        k["mask"][:] = 0

    def test_symmetry_is_a_mirror(self):
        self.paint(self.brush(tex=TX.height("scales"), turn=30), [(14, 0), (18, 4)], 0.0)
        for x, y in ((12, 0), (18, 3), (22, -2)):
            a, b = (self.s.pick((k * x, y, 300), (0, 0, -1))["point"][2] for k in (1, -1))
            self.assertAlmostEqual(a, b, delta=0.12)

    def test_the_stamp_is_one_and_turns(self):
        tex = np.zeros((TX.SIDE, TX.SIDE), np.float32)
        tex[:TX.SIDE // 2] = 1                                    # solo la mitad de arriba
        b = self.brush(tex=tex, stamp=True, r=20)
        h = self.s.pick((0, 0, 300), (0, 0, -1))
        st = self.s.stroke(b, h["point"], h["normal"])
        up = self.out()
        self.assertGreater(up[(self.base[:, 1] > 4) & (np.abs(self.base[:, 0]) < 4)].max(), 1.4)
        self.assertEqual(up[self.base[:, 1] < -1].max(), 0)
        st.move(np.add(h["point"], [15, 0, 0]))                   # arriba pasa a mirar a la derecha
        side = self.out()
        self.assertLess(side.max(), 1.501)
        self.assertEqual(side[self.base[:, 0] < -1].max(), 0)
        self.assertGreater(side[self.base[:, 0] > 4].max(), 1.4)
        st.end()

    def test_it_asks_for_a_drawing(self):
        with self.assertRaises(ValueError):
            B.Brush("texture", 5)


class Ficha(Base):
    def test_the_card_the_strokes_and_a_photo(self):
        self.bring()
        v, vw = self.w, self.w.viewer
        soft = (vw.px, vw.strength, vw.falloff)
        v.set_brush("texture")
        card = v.ui.tex
        self.assertEqual(vw.strength, 1.0)                        # su fuerza es suya
        self.assertTrue(card.items["scales"].isChecked())
        auto = vw.texture()
        self.assertGreater(auto["size"], 0.4)
        card.items["pores"].click()
        card.set(size=3.0, turn=45)
        self.assertEqual((vw.texture()["id"], vw.texture()["size"], vw.texture()["turn"]), ("pores", 3.0, 45))
        card.items["scales"].click()
        self.assertEqual(vw.texture(), auto)                      # cada una recuerda lo suyo
        card.set(size=0.5)
        self.assertTrue(vw.coarse())
        self.assertFalse(card.more.isHidden())
        n = len(v.history.done)
        with tempfile.TemporaryDirectory() as d:
            v._open_path = lambda *_a: picture(d)
            card.bring()
            self.wait()
        self.assertTrue(vw.relief["id"].startswith(TX.OWN))
        self.assertEqual(len(v.history.done), n)                  # traer una foto no es un cambio de la figura
        key = vw.relief["id"]
        card.menu(key).actions()[0].trigger()
        self.assertNotIn(key, card.items)
        self.assertEqual(vw.relief["id"], "scales")
        v.set_brush("inflate")
        self.assertEqual((vw.px, vw.strength, vw.falloff), soft)
        self.assertTrue(v.ui.tex_btn.isHidden())


if __name__ == "__main__":
    unittest.main()
