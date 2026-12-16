"""Simetría en vivo de VECTOR (vector_symmetry): matrices, ejes, expandir y guardar."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import vector_geom as VG  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_symmetry as VSY  # noqa: E402


def pt(m, x, y):
    return tuple(round(v, 6) + 0.0 for v in VG.apply(m, x, y))


class TestSymmetry(unittest.TestCase):
    def test_normalize(self):
        self.assertIsNone(VSY.normalize(None))
        self.assertIsNone(VSY.normalize({"mode": "espiral"}))
        s = VSY.normalize({"mode": "radial", "n": 500, "cx": "10", "cy": float("nan"), "angle": -90})
        self.assertEqual(s, {"mode": "radial", "n": VSY.N_MAX, "cx": 10.0, "cy": 0.0, "angle": 270.0})
        self.assertEqual(VSY.normalize({"mode": "radial", "n": "x"})["n"], 6)
        with self.assertRaises(ValueError):
            VSY.make("nada", 0, 0)

    def test_vertical_and_horizontal(self):
        (m,) = VSY.transforms(VSY.make("v", 100, 50))
        self.assertEqual(pt(m, 120, 30), (80.0, 30.0))
        (m,) = VSY.transforms(VSY.make("h", 100, 50))
        self.assertEqual(pt(m, 120, 30), (120.0, 70.0))

    def test_both_axes(self):
        ms = VSY.transforms(VSY.make("vh", 0, 0))
        self.assertEqual(sorted(pt(m, 1, 2) for m in ms), [(-1.0, -2.0), (-1.0, 2.0), (1.0, -2.0)])

    def test_radial_and_kaleido(self):
        ms = VSY.transforms(VSY.make("radial", 0, 0, n=4))
        self.assertEqual(len(ms), 3)
        self.assertEqual(sorted(pt(m, 1, 0) for m in ms), [(-1.0, 0.0), (0.0, -1.0), (0.0, 1.0)])
        for m in ms:   # giros: sin reflejo
            self.assertGreater(m[0] * m[3] - m[1] * m[2], 0)
        k = VSY.transforms(VSY.make("kaleido", 0, 0, n=3))
        self.assertEqual(len(k), 5)
        self.assertEqual(VSY.copies(VSY.make("kaleido", 0, 0, n=3)), 6)
        self.assertEqual(sum(1 for m in k if m[0] * m[3] - m[1] * m[2] < 0), 3)

    def test_rotated_axis(self):
        (m,) = VSY.transforms(VSY.make("v", 0, 0, angle=45))
        self.assertEqual(pt(m, 1, 0), (0.0, -1.0))
        (a, b), = VSY.axes(VSY.make("v", 0, 0, angle=45), 1)
        # el punto reflejado sobre el eje es el mismo: el eje está donde se dibuja
        self.assertEqual(pt(m, *b), tuple(round(v, 6) + 0.0 for v in b))

    def test_axes(self):
        self.assertEqual(VSY.axes(VSY.make("v", 10, 20), 5), [((10.0, 15.0), (10.0, 25.0))])
        self.assertEqual(len(VSY.axes(VSY.make("vh", 0, 0), 5)), 2)
        self.assertEqual(len(VSY.axes(VSY.make("radial", 0, 0, n=5), 5)), 5)   # radios
        self.assertEqual(VSY.axes(None, 5), [])

    def test_expand(self):
        r = VM.rect(10, 10, 20, 10)
        g = VM.group([r])
        g["symmetry"] = VSY.make("v", 50, 0)
        self.assertTrue(VSY.has(g))
        new = VSY.expanded_children(g)
        self.assertEqual(len(new), 1)
        self.assertNotEqual(new[0]["id"], r["id"])
        x0, y0, x1, y1 = VG.node_bbox(new[0])
        self.assertEqual((round(x0, 6), round(x1, 6)), (70.0, 90.0))   # 10..30 reflejado en x = 50
        self.assertEqual(r["transform"], VM.IDENTITY)                   # el original no se toca
        g["symmetry"] = VSY.make("radial", 0, 0, n=6)
        self.assertEqual(len(VSY.expanded_children(g)), 5)

    def test_attr_roundtrip(self):
        s = VSY.make("kaleido", 1.5, 2, n=8, angle=30)
        self.assertEqual(VSY.from_attr(VSY.to_attr(s)), s)
        self.assertIsNone(VSY.from_attr("{roto"))
        self.assertIsNone(VSY.to_attr({"mode": "x"}))

    def test_survives_save(self):
        import tempfile
        doc = VM.new_document(100, 100)
        VM.layers(doc)[0]["symmetry"] = VSY.make("v", 50, 50)
        with tempfile.TemporaryDirectory() as d:
            p = VM.save(doc, os.path.join(d, "a" + VM.EXT))
            self.assertEqual(VM.layers(VM.load(p))[0]["symmetry"]["mode"], "v")


def _doc_with_rect(sym):
    doc = VM.new_document(100, 100)
    lay = VM.layers(doc)[0]
    lay["children"].append(VM.rect(10, 40, 20, 20, st=VM.style(fill="#000000")))
    if sym:
        lay["symmetry"] = sym
    return doc, lay


class TestSymmetryInVector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def dark(self, img, x, y):
        return img.pixelColor(x, y).value() < 60

    def test_render_paints_copies(self):
        import vector_render as VR
        doc, _ = _doc_with_rect(None)
        img = VR.render_image(doc)
        self.assertTrue(self.dark(img, 20, 50))
        self.assertFalse(self.dark(img, 80, 50))
        doc, _ = _doc_with_rect(VSY.make("v", 50, 50))
        img = VR.render_image(doc)
        self.assertTrue(self.dark(img, 20, 50) and self.dark(img, 80, 50))
        doc, _ = _doc_with_rect(VSY.make("radial", 50, 50, n=4))
        img = VR.render_image(doc)
        self.assertTrue(self.dark(img, 50, 20) and self.dark(img, 50, 80) and self.dark(img, 80, 50))

    def test_copies_are_not_hit(self):
        import vector_render as VR
        doc, lay = _doc_with_rect(VSY.make("v", 50, 50))
        self.assertIsNotNone(VR.hit_test(doc, 20, 50, 1))
        self.assertIsNone(VR.hit_test(doc, 80, 50, 1))

    def test_svg_roundtrip(self):
        import vector_svg as VS
        doc, _ = _doc_with_rect(VSY.make("v", 50, 50))
        svg = VS.to_svg(doc)
        self.assertIn('data-pf-symcopy="1"', svg)   # otro programa ve las copias
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.svg")
            with open(p, "w", encoding="utf-8") as f:
                f.write(svg)
            back, _rep = VS.open_svg_as_document(p)
        groups = [n for n, _, _ in VM.walk(back["root"]) if n.get("symmetry")]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["symmetry"]["mode"], "v")
        rects = [n for n, _, _ in VM.walk(back["root"]) if n.get("type") in ("rect", "path")]
        self.assertEqual(len(rects), 1)   # la copia no vuelve como nodo: la rehace la simetría

    def test_ops_and_undo(self):
        import vector_history as VH
        import vector_ops as VO
        doc, lay = _doc_with_rect(None)
        h = VH.History()
        with h.begin("simetría") as tx:
            VO.set_symmetry(tx, doc, lay["id"], VSY.make("radial", 50, 50, n=3))
        self.assertEqual(lay["symmetry"]["n"], 3)
        with h.begin("expandir") as tx:
            new = VO.expand_symmetry(tx, doc, lay["id"])
        self.assertEqual(len(new), 2)
        self.assertNotIn("symmetry", lay)
        self.assertEqual(len(lay["children"]), 3)
        h.undo()
        self.assertEqual(len(lay["children"]), 1)
        self.assertEqual(lay["symmetry"]["n"], 3)
        h.undo()
        self.assertNotIn("symmetry", lay)
        with self.assertRaises(ValueError):
            with h.begin("x") as tx:
                VO.set_symmetry(tx, doc, lay["children"][0]["id"], VSY.make("v", 0, 0))


class TestSymmetryUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import tempfile
        import vector
        self.tmp = tempfile.TemporaryDirectory()
        self.v = vector.VectorView(self.tmp.name)
        self.v.resize(900, 600)

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        self.tmp.cleanup()

    def test_stroke_unit_mm(self):
        import vector_symmetry_ui as VSYU
        v = self.v
        self.assertEqual(VSYU.unit(v.doc), "px")
        VSYU.set_unit(v, "mm")
        self.assertEqual(v.doc["view"]["stroke_unit"], "mm")
        self.assertIn("mm", v.f_sw.suffix())
        v.f_sw.setValue(0.5)   # 0,5 mm en el campo → px en el estilo
        self.assertAlmostEqual(v.canvas.current_style["stroke_w"], 0.5 * 96 / 25.4, 4)
        v._refresh_panels()
        self.assertAlmostEqual(v.f_sw.value(), 0.5, 2)
        self.assertAlmostEqual(v.c_sw.value(), 0.5, 2)

    def test_menu_set_and_expand(self):
        import vector_symmetry_ui as VSYU
        v = self.v
        lay = VSYU.target(v)
        self.assertTrue(lay.get("layer"))
        v._do("rect", lambda tx: VO_add(tx, v.doc, lay))
        VSYU.fill_menu(v, v.sym_menu)
        VSYU.set_mode(v, "radial", 5)
        sym = lay["symmetry"]
        ab = v.doc["artboards"][0]
        self.assertEqual((sym["n"], sym["cx"], sym["cy"]), (5, ab["x"] + ab["w"] / 2, ab["y"] + ab["h"] / 2))
        VSYU.fill_menu(v, v.sym_menu)
        self.assertTrue(any(a.isChecked() and a.text().startswith("Radial") for a in v.sym_menu.actions()))
        v.canvas.grab()   # pinta los ejes sin fallar
        VSYU.expand(v)
        self.assertEqual(len(lay["children"]), 5)
        v.undo()
        self.assertEqual(len(lay["children"]), 1)
        VSYU.set_mode(v, None)
        self.assertNotIn("symmetry", lay)


def VO_add(tx, doc, lay):
    import vector_ops as VO
    return VO.add_node(tx, doc, VM.rect(10, 10, 20, 20), lay["id"])


if __name__ == "__main__":
    unittest.main()
