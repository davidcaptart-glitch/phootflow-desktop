"""VECTOR: texto en trazado (vector_textpath, vector_textpath_ui)."""
import math
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_geom as VG  # noqa: E402
import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402
import vector_render  # noqa: E402,F401  (contorno real de las letras: VG.TEXT_OUTLINE)
import vector_svg as VS  # noqa: E402
import vector_textpath as VTP  # noqa: E402


def _doc(*nodes):
    d = VM.new_document(800, 600)
    VM.layers(d)[0]["children"].extend(nodes)
    return d


def _circle_text(text="CIRCULO DE PRUEBA", r=150.0, **kw):
    c = VM.ellipse(400, 300, r, r)
    d = _doc(c)
    h = VH.History()
    with h.begin("t") as tx:
        tid = VTP.put_on_path(tx, d, None, c["id"], text, defaults={"size": 30, **kw})
    return d, h, c, VM.find(d, tid)[0]


def _box(n):
    return VG.subs_bbox(VG.shape_subs(n))


class EngineTest(unittest.TestCase):
    def test_circle_text_sits_on_the_circle(self):
        d, h, c, n = _circle_text()
        self.assertEqual(n["align"], "center")
        self.assertAlmostEqual(n["on_path"]["start"], 0.75, delta=0.01)  # arriba del círculo (y hacia abajo)
        x0, y0, x1, y1 = _box(n)
        self.assertLess(y0, 300 - 150)               # las letras salen por fuera, arriba
        self.assertGreater(y1, 300 - 150 - 5)
        self.assertLess(y1, 300)                     # y no bajan a la mitad de abajo
        self.assertAlmostEqual((x0 + x1) / 2, 400, delta=12)  # centradas arriba
        # la anchura del texto es casi la longitud del arco que ocupa
        self.assertGreater(x1 - x0, 200)

    def test_flip_goes_inside_and_shift_moves_out(self):
        d, h, c, n = _circle_text()
        with h.begin("f") as tx:
            VTP.set_params(tx, n, flip=True, start=0.25)
        x0, y0, x1, y1 = _box(n)
        self.assertGreater(y0, 300 + 50)             # abajo, dentro del círculo
        self.assertLess(y1, 300 + 150 + 2)
        h.undo()
        self.assertFalse(n["on_path"]["flip"])
        with h.begin("s") as tx:
            VTP.set_params(tx, n, shift=20)
        self.assertLess(_box(n)[1], 300 - 150 - 40)  # la base sube 20 px

    def test_letters_follow_tangent(self):
        """En una recta inclinada, las letras van inclinadas igual."""
        p = VM.path([{"nodes": [VM.corner(100, 500), VM.corner(500, 100)], "closed": False}])
        d = _doc(p)
        h = VH.History()
        with h.begin("t") as tx:
            tid = VTP.put_on_path(tx, d, None, p["id"], "MMMMMMMMMMMM", defaults={"size": 40})
        n = VM.find(d, tid)[0]
        x0, y0, x1, y1 = _box(n)
        self.assertGreater(x1 - x0, 200)
        self.assertGreater(y1 - y0, 200)             # sube a 45°, no en horizontal
        self.assertEqual(VTP.overflow(n), 0)

    def test_overflow_on_open_path(self):
        p = VM.line(100, 100, 200, 100)
        d = _doc(p)
        h = VH.History()
        with h.begin("t") as tx:
            tid = VTP.put_on_path(tx, d, None, p["id"], "Un texto demasiado largo", defaults={"size": 30})
        n = VM.find(d, tid)[0]
        self.assertGreater(VTP.overflow(n), 5)
        self.assertLessEqual(_box(n)[2], 205)

    def test_existing_text_and_undo(self):
        c = VM.ellipse(400, 300, 120, 120)
        t = VM.text("Hola", 50, 50)
        d = _doc(c, t)
        h = VH.History()
        with h.begin("t") as tx:
            VTP.put_on_path(tx, d, t["id"], c["id"])
        self.assertTrue(VTP.get(t))
        h.undo()
        self.assertIsNone(VTP.get(t))
        self.assertEqual((t["x"], t["y"]), (50, 50))

    def test_follows_transform_and_scale_bakes(self):
        d, h, c, n = _circle_text()
        b0 = _box(n)
        n["transform"] = VG.scale(2, 2)
        nb = VG.baked(n)
        self.assertAlmostEqual(nb["size"], 60)
        n.update(nb)
        b1 = _box(n)
        self.assertAlmostEqual(b1[2] - b1[0], 2 * (b0[2] - b0[0]), delta=4)
        # la forma de partida se puede borrar: el texto guarda su curva
        with h.begin("del") as tx:
            VO.delete(tx, d, [c["id"]])
        self.assertTrue(VTP.get(n))

    def test_release_and_convert(self):
        d, h, c, n = _circle_text()
        with h.begin("r") as tx:
            pid = VTP.release(tx, d, n)
        self.assertIsNone(VTP.get(n))
        self.assertEqual(VM.find(d, pid)[0]["type"], "path")
        h.undo()
        p = VG.to_path(n)
        self.assertEqual(p["type"], "path")
        self.assertGreater(len(p["subs"]), 10)


class SvgTest(unittest.TestCase):
    def test_round_trip(self):
        d, h, c, n = _circle_text(weight=700, tracking=50)
        with h.begin("s") as tx:
            VTP.set_params(tx, n, flip=True, shift=4)
        svg = VS.to_svg(d, None)
        self.assertIn("<textPath", svg)
        g, rep = VS.parse_svg(svg)
        t2 = next(x for x, _, _ in VM.walk(g) if x.get("type") == "text")
        self.assertEqual(t2["text"], n["text"])
        self.assertTrue(t2["on_path"]["flip"])
        self.assertAlmostEqual(t2["on_path"]["shift"], 4)
        a, b = _box(n), _box(t2)
        for u, v in zip(a, b):
            self.assertAlmostEqual(u, v, delta=0.5)

    def test_foreign_textpath(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
               'width="400" height="200"><defs><path id="c" d="M 20 150 Q 200 0 380 150"/></defs>'
               '<text font-size="24" font-family="Arial"><textPath xlink:href="#c" startOffset="50%" '
               'text-anchor="middle">Curva de otro programa</textPath></text></svg>')
        g, rep = VS.parse_svg(svg)
        t = next(x for x, _, _ in VM.walk(g) if x.get("type") == "text")
        self.assertEqual(t["text"], "Curva de otro programa")
        self.assertAlmostEqual(t["on_path"]["start"], 0.5)
        self.assertEqual(t["align"], "center")
        x0, y0, x1, y1 = _box(t)
        self.assertLess(y0, 100)
        self.assertGreater(x1 - x0, 150)
        self.assertAlmostEqual((x0 + x1) / 2, 200, delta=15)

    def test_outline_export(self):
        d, h, c, n = _circle_text()
        svg = VS.to_svg(d, None, outline_text=True)
        self.assertNotIn("<textPath", svg)


class UiTest(unittest.TestCase):
    def test_place_dialog_release(self):
        import tempfile
        import vector as V
        import vector_textpath_ui as VTU
        v = V.VectorView(tempfile.mkdtemp())
        c = v.canvas
        sh = VM.ellipse(300, 300, 120, 120)
        c.do("forma", lambda tx: VO.add_node(tx, c.doc, sh, c.active_layer))
        c.set_selection([sh["id"]])
        tid = VTU.place(v)
        self.assertTrue(tid)
        c.finish_text_edit()
        n = VM.find(c.doc, tid)[0]
        self.assertTrue(VTP.get(n))
        c.set_selection([tid])
        dlg = VTU.TextPathDialog(v, n)
        dlg.flip.setChecked(True)
        dlg.shift.setValue(6)
        self.assertTrue(n["on_path"]["flip"])        # vista previa en el lienzo
        dlg.reject()
        self.assertFalse(n["on_path"]["flip"])
        dlg = VTU.TextPathDialog(v, n)
        dlg.start.setValue(10)
        dlg.accept()
        self.assertAlmostEqual(n["on_path"]["start"], 0.10)
        c.history.undo()
        self.assertAlmostEqual(n["on_path"]["start"], 0.75, delta=0.01)
        self.assertTrue(VTU.release(v))
        self.assertIsNone(VTP.get(n))
        self.assertTrue(math.isfinite(n["x"]))


if __name__ == "__main__":
    unittest.main()
