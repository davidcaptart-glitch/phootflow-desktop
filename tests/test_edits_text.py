"""Capa de texto de Edits con formato (de Graphics) y en arco (de VECTOR): edits_text, D4."""
import hashlib
import tempfile
import unittest

import numpy as np

import tests._qt_env as QE
import edits_engine as EE
import edits_text as ET


def txt(**kw):
    return EE.new_layer("text", **dict(dict(text="Hola mundo", font="Arial", size=8.0, color="#ff0000", x=0.5, y=0.5,
                                            anchor="mm", shadow=False), **kw))


class TextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QE.app()

    def test_plain_layers_use_the_old_painter(self):
        lay = txt()
        self.assertFalse(ET.wants(lay))
        got = EE.text_rgba((200, 300), lay)
        self.assertIsNotNone(got)
        lay["runs"] = [{"t": "Hola mundo"}]            # tramos sin formato: lo de siempre
        self.assertFalse(ET.wants(lay))
        h = lambda r: hashlib.sha256(np.round(r[0] * 255).astype(np.uint8).tobytes()).hexdigest()  # noqa: E731
        self.assertEqual(h(EE.text_rgba((200, 300), lay)), h(got))

    def test_rich_runs(self):
        lay = txt(runs=[{"t": "Hola "}, {"t": "mundo", "color": "#0000ff", "b": True}])
        self.assertTrue(ET.wants(lay))
        out, (x0, y0, x1, y1) = EE.text_rgba((200, 300), lay)
        self.assertEqual(out.shape, (200, 300, 4))
        a = out[..., 3] > 0.5
        self.assertTrue(a.any())
        ys, xs = np.nonzero(a)
        left, right = xs < x0 + 0.25 * (x1 - x0), xs > x0 + 0.75 * (x1 - x0)
        self.assertGreater(out[ys[left], xs[left], 0].mean(), 0.8)     # «Hola» en rojo
        self.assertGreater(out[ys[right], xs[right], 2].mean(), 0.8)   # «mundo» en azul
        self.assertLess(abs((xs.min() + xs.max()) / 2 - 150), 8)       # centrado en x = 0.5
        bad = txt(runs=[{"t": "Otra cosa", "b": True}])                # no suman el texto: se ignoran
        self.assertFalse(ET.wants(bad))

    def test_text_on_arc(self):
        flat = EE.text_rgba((300, 300), txt(text="PHOOTFLOW"))[0][..., 3] > 0.5
        up = EE.text_rgba((300, 300), txt(text="PHOOTFLOW", on_path={"bend": 60}))[0][..., 3] > 0.5
        down = EE.text_rgba((300, 300), txt(text="PHOOTFLOW", on_path={"bend": -60}))[0][..., 3] > 0.5

        def ends_vs_middle(a):
            ys, xs = np.nonzero(a)
            mid = np.abs(xs - xs.mean()) < 0.15 * (xs.max() - xs.min())
            end = np.abs(xs - xs.mean()) > 0.35 * (xs.max() - xs.min())
            return ys[end].mean() - ys[mid].mean()
        self.assertLess(abs(ends_vs_middle(flat)), 3)
        self.assertGreater(ends_vs_middle(up), 5)       # arco hacia arriba: los extremos más abajo
        self.assertLess(ends_vs_middle(down), -5)
        circle = EE.text_rgba((300, 300), txt(text="PHOOTFLOW · PHOOTFLOW · ", size=6,
                                              on_path={"bend": 100}))[0][..., 3] > 0.5
        ys, xs = np.nonzero(circle)
        self.assertLess(abs((xs.max() - xs.min()) - (ys.max() - ys.min())), 12)   # casi redondo

    def test_arc_sub_length(self):
        import vector_geom as VG
        for bend in (30, -45, 80):
            sub = ET.arc_sub(200.0, bend)
            L = sum(np.hypot(*(np.subtract(VG.cubic_point(s, (i + 1) / 40), VG.cubic_point(s, i / 40))))
                    for s in VG.segments(sub) for i in range(40))
            self.assertAlmostEqual(L, 204.0, delta=2.0)

    def test_view(self):
        import edits
        with tempfile.TemporaryDirectory() as cfg:
            v = edits.EditsView(cfg)
            v.base, v.doc = np.zeros((200, 300, 3), np.float32), EE.new_doc()
            v._commit = lambda *a: None
            lay = EE.add_layer(v.doc, "text", text="Hola")
            v.layer_id = lay["id"]
            v._show_props()
            v.txt_rich.selectAll()
            v.txt_rich.toggle("b")
            v._prop_timer.timeout.emit() if hasattr(v, "_prop_timer") else None
            self.assertEqual(lay["text"], "Hola")
            self.assertTrue(lay.get("runs") and lay["runs"][0].get("b"))
            self.assertFalse(v.txt_arc.head.isChecked())            # «Curvar» plegado
            self.assertIs(v.txt_bend.parentWidget(), v.txt_arc.body)
            v.txt_bend.changed.emit("bend", 40, True)
            self.assertEqual(lay["on_path"]["bend"], 40.0)
            v.txt_bend.changed.emit("bend", 0, True)
            self.assertIsNone(lay["on_path"])
            v.shutdown()


if __name__ == "__main__":
    unittest.main()
