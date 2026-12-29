"""SCULPT, tanda 1 de las fichas 3D: la silueta, llevar a IMPRESIÓN 3D y aclarar aristas al pintar."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402
from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import views as VW  # noqa: E402
from sculpt import brush as B  # noqa: E402
from sculpt import edges as ED  # noqa: E402
from sculpt import skin as SK  # noqa: E402
from tests.test_render3d_viewer import ball, one  # noqa: E402
from tests.test_sculpt_view import Base  # noqa: E402

OFF = pbr.SceneOffscreen()


def tearDownModule():
    OFF.close()


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Silueta(unittest.TestCase):
    def shot(self, sc, **opts):
        c = VW.ViewCamera("persp")
        c.fit((np.full(3, -60.0), np.full(3, 60.0)), 1.0)
        im = OFF.render(sc, c, QSize(160, 160), opts=opts).convertToFormat(QImage.Format_RGBA8888)
        return np.frombuffer(im.constBits(), np.uint8).reshape(160, 160, 4).astype(int)

    def test_black_on_white_whatever_it_is_made_of(self):
        sc = one(ball(50, 32), SC.material("matte", color="#D04060"))
        seen = self.shot(sc, mode="shape", grid=True, edges=True)[..., :3].sum(-1)
        self.assertLess(seen[80, 80], 60)
        self.assertGreater(seen[4, 4], 700)
        mid = ((seen > 60) & (seen < 700)).mean()                       # solo el borde, suavizado
        self.assertLess(mid, 0.05)
        glass = one(ball(50, 32), SC.material("glass"))
        np.testing.assert_allclose(self.shot(glass, mode="shape")[..., :3].sum(-1), seen, atol=30)

    def test_the_other_looks_do_not_change(self):
        self.assertEqual(list(pbr.MODES)[:4], ["shaded", "clay", "hidden", "wire"])


def bola(cordon: float = 0.0, surco: float = 0.0) -> dict:
    """Una bola de 50 mm de radio, con un cordón en y = 15 y un surco en y = −15 de esos mm."""
    from sculpt import mesh as M
    b = ball(50, 60)
    p, t = np.asarray(b["pos"], float), np.asarray(b["tri"])
    p, i = np.unique(np.round(p, 5), axis=0, return_inverse=True)
    t = i.reshape(-1)[t]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    up = np.clip(1 - np.abs(p[:, 1] - 15) / 3, 0, 1) * cordon - np.clip(1 - np.abs(p[:, 1] + 15) / 3, 0, 1) * surco
    p = p + p / 50 * up[:, None]
    assert M.closed(t)
    return {"pos": p, "tri": t, "y": p[:, 1]}


class Aristas(unittest.TestCase):
    """Aclarar aristas y oscurecer huecos: solo lo que sobresale o se hunde, y se deshace entero."""
    @classmethod
    def setUpClass(cls):
        import tempfile

        from tests import sculpt_drawing as SD
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.model = SD.model(cls.tmp.name, 2.0)[0]
        cls.pid = next(p["id"] for p in cls.model.doc["parts"] if p["name"] == "Bolsillo")

    def test_smooth_things_have_no_edges(self):
        m = bola()
        self.assertEqual(np.abs(ED.relief(m, ED.usual(m))).max(), 0)

    def test_what_sticks_out_and_what_sinks(self):
        m = bola(3, 3)
        r = ED.relief(m, ED.usual(m))
        self.assertGreater(r[np.abs(m["y"] - 15) < 1.6].mean(), 0.3)
        self.assertLess(r[np.abs(m["y"] + 15) < 1.6].mean(), -0.3)
        self.assertEqual(np.abs(r[m["y"] > 35]).max(), 0)

    def test_paints_over_and_undoes_to_the_byte(self):
        s = B.Sculptor(self.model, self.pid)
        k = SK.ensure(self.model, self.pid)
        clean = k.page.copy()
        self.assertIsNone(ED.shade(s, 0, 0, 1.0))
        h = B.History(self.model)
        h.push(ED.shade(s, 0.6, 0.6, ED.usual(s.m)))
        self.assertTrue(k.painted)
        more = k.page.astype(int).sum(-1) - clean.astype(int).sum(-1)
        self.assertGreater(more.max(), 60)
        self.assertLess(more.min(), -60)
        h.undo()
        np.testing.assert_array_equal(k.page, clean)
        s.m["mask"][:] = 1                                       # tapado: ni se toca
        try:
            self.assertIsNone(ED.shade(s, 0.6, 0.6, ED.usual(s.m)))
        finally:
            s.m["mask"][:] = 0


class Reguladores(Base):
    def test_moving_the_dial_is_one_step(self):
        w = self.w
        self.bring()
        w.select(self.id["Bolsillo"])
        w.pick_tab("color")
        self.wait(100)
        light, dark, wide = w.ui.color_side.edges
        self.assertEqual((light.value(), dark.value()), (0, 0))
        n = len(w.history.done)
        for x in (20, 55, 40):
            light._go(x)
            self.wait(400)
        self.assertEqual(len(w.history.done), n + 1)
        self.assertEqual(w.edge_dials()[:2], (40, 0))
        self.assertEqual(w.history.done[-1]["name"], "Aclarar aristas")
        w.undo()
        w.ui.color_side.sync()
        self.assertEqual((len(w.history.done), light.value()), (n, 0))
        w.redo()
        w.ui.color_side.sync()
        self.assertEqual(light.value(), 40)
        light._go(0)                                             # a cero: como si no se hubiera tocado
        self.wait(400)
        self.assertEqual(len(w.history.done), n)
        self.assertFalse(w.model.mesh(self.id["Bolsillo"])["skin"].painted)
        dark._go(50)
        self.wait(400)
        w.select(self.id["Nariz"])                               # otra parte: empieza de cero, y la de antes se queda
        w.ui.color_side.sync()
        self.assertEqual(dark.value(), 0)
        self.assertTrue(w.model.mesh(self.id["Bolsillo"])["skin"].painted)


if __name__ == "__main__":
    unittest.main()
