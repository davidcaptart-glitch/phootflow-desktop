"""VECTOR: grupos aislados, fusión, máscaras y recorte (ILLUSTRATION fase 2), con imágenes sintéticas."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication  # noqa: E402

import vector_model as VM  # noqa: E402
import vector_render as VR  # noqa: E402

APP = QApplication.instance() or QApplication([])   # QApplication: hay pruebas con el lienzo (QWidget)


def doc_with(*nodes, bg=None):
    d = VM.new_document(200, 200)
    d["artboards"][0]["bg"] = bg
    lay = VM.layers(d)[0]
    lay["children"].extend(nodes)
    VM.normalize(d)
    return d


def rect(x, y, w, h, fill, **kw):
    n = VM.rect(x, y, w, h)
    n["style"] = VM.style(fill=fill, stroke=None)
    n.update(kw)
    return n


def px(doc, x, y):
    img = VR.render_image(doc, 0, 1.0, transparent=doc["artboards"][0].get("bg") is None)
    c = img.pixelColor(x, y)
    return c.red(), c.green(), c.blue(), c.alpha()


class TestIsolation(unittest.TestCase):
    def test_group_opacity_is_isolated(self):
        a = rect(20, 20, 100, 100, "#FF0000")
        b = rect(60, 60, 100, 100, "#FF0000")
        g = VM.group([a, b])
        g["opacity"] = 0.5
        d = doc_with(g)
        one, both = px(d, 30, 30), px(d, 80, 80)
        self.assertAlmostEqual(one[3], 128, delta=2)
        self.assertEqual(one, both)            # el cruce no se oscurece: se compone el grupo entero

    def test_layer_opacity_is_isolated(self):
        d = doc_with(rect(20, 20, 100, 100, "#0000FF"), rect(60, 60, 100, 100, "#0000FF"))
        VM.layers(d)[0]["opacity"] = 0.5
        self.assertEqual(px(d, 30, 30), px(d, 80, 80))

    def test_opaque_group_unchanged(self):
        a = rect(20, 20, 100, 100, "#00FF00", opacity=0.5)
        b = rect(60, 60, 100, 100, "#00FF00", opacity=0.5)
        d = doc_with(VM.group([a, b]))
        self.assertGreater(px(d, 80, 80)[3], px(d, 30, 30)[3])   # sin aislar: los hijos se suman como antes


class TestBlend(unittest.TestCase):
    def test_multiply(self):
        d = doc_with(rect(0, 0, 200, 200, "#00FFFF"), rect(50, 50, 100, 100, "#FFFF00", blend="multiply"),
                     bg="#FFFFFF")
        self.assertEqual(px(d, 100, 100)[:3], (0, 255, 0))
        self.assertEqual(px(d, 10, 10)[:3], (0, 255, 255))

    def test_group_blend_composes_once(self):
        inner = VM.group([rect(50, 50, 100, 100, "#808080")])
        inner["blend"] = "screen"
        d = doc_with(rect(0, 0, 200, 200, "#404040"), inner, bg="#FFFFFF")
        r = px(d, 100, 100)[0]
        self.assertAlmostEqual(r, round(255 * (1 - (1 - 64 / 255) * (1 - 128 / 255))), delta=2)

    def test_separable_modes_match_numpy(self):
        """QPainter y edits_adjust.blend dan lo mismo en los modos separables comunes."""
        import edits_adjust as EA
        import vector_compose as VCP
        base, top = "#3366CC", "#CC9933"
        cb = np.array([0x33, 0x66, 0xCC]) / 255.0
        cs = np.array([0xCC, 0x99, 0x33]) / 255.0
        for mode in VCP.QT_MODES:
            if mode == "exclusion":
                want = cb + cs - 2 * cb * cs
            else:
                want = EA.blend(cb, cs, mode)
            d = doc_with(rect(0, 0, 200, 200, base), rect(50, 50, 100, 100, top, blend=mode), bg="#FFFFFF")
            got = np.array(px(d, 100, 100)[:3]) / 255.0
            np.testing.assert_allclose(got, want, atol=4 / 255, err_msg=mode)

    def test_nonseparable_luminosity(self):
        import edits_adjust as EA
        d = doc_with(rect(0, 0, 200, 200, "#3366CC"), rect(50, 50, 100, 100, "#808080", blend="luminosity"),
                     bg="#FFFFFF")
        want = EA.blend(np.array([[0x33, 0x66, 0xCC]]) / 255.0, np.array([[0.502, 0.502, 0.502]]), "luminosity")[0]
        got = np.array(px(d, 100, 100)[:3]) / 255.0
        np.testing.assert_allclose(got, want, atol=3 / 255)
        self.assertEqual(px(d, 10, 10)[:3], (0x33, 0x66, 0xCC))   # fuera, intacto

    def test_unknown_blend_is_normal(self):
        d = doc_with(rect(0, 0, 200, 200, "#FF0000", blend="no-existe"))
        self.assertEqual(px(d, 10, 10), (255, 0, 0, 255))


class TestClipAndMask(unittest.TestCase):
    def test_clip_to_base(self):
        base = VM.ellipse(100, 100, 40, 40)
        base["style"] = VM.style(fill="#000000", stroke=None)
        over = rect(0, 0, 200, 200, "#FF0000", clip=True)
        d = doc_with(base, over)
        self.assertEqual(px(d, 100, 100), (255, 0, 0, 255))
        self.assertEqual(px(d, 10, 10)[3], 0)

    def test_clip_without_base_hidden(self):
        d = doc_with(rect(0, 0, 200, 200, "#FF0000", clip=True))
        self.assertEqual(px(d, 10, 10)[3], 0)

    def test_clip_uses_base_opacity(self):
        base = rect(0, 0, 200, 200, "#000000", opacity=0.5)
        d = doc_with(base, rect(0, 0, 200, 200, "#FF0000", clip=True))
        r, g, b, a = px(d, 50, 50)
        self.assertAlmostEqual(a, 128, delta=2)
        self.assertEqual((g, b), (0, 0))

    def test_layer_clips_layer_below(self):
        d = doc_with(VM.ellipse(100, 100, 40, 40))
        VM.layers(d)[0]["children"][0]["style"] = VM.style(fill="#000000", stroke=None)
        top = VM.group([rect(0, 0, 200, 200, "#00FF00")], name="Color", layer=True)
        top["clip"] = True
        d["root"]["children"].append(top)
        VM.normalize(d)
        self.assertEqual(px(d, 100, 100)[:3], (0, 255, 0))
        self.assertEqual(px(d, 5, 5)[3], 0)

    def test_shape_mask_and_invert(self):
        m = rect(0, 0, 100, 200, "#FFFFFF")
        n = rect(0, 0, 200, 200, "#0000FF", mask=m)
        d = doc_with(n)
        self.assertEqual(px(d, 50, 100)[3], 255)
        self.assertEqual(px(d, 150, 100)[3], 0)
        m["invert"] = True
        self.assertEqual(px(d, 50, 100)[3], 0)
        self.assertEqual(px(d, 150, 100)[3], 255)

    def test_raster_mask_hides_where_painted(self):
        import vector_raster as VRA
        from draw.input import Sample
        VRA.forget()
        mk = VRA.make(0, 0, 200, 200)
        mk["invert"] = True
        st = VRA.begin(mk, {"size": 40, "hardness": 1}, "#000000")
        st.add([Sample(150, 100, 1.0)])
        st.flush()
        st.end()
        d = doc_with(rect(0, 0, 200, 200, "#FF00FF", mask=mk))
        self.assertEqual(px(d, 150, 100)[3], 0)
        self.assertEqual(px(d, 40, 40)[3], 255)

    def test_group_mask_moves_with_group(self):
        g = VM.group([rect(0, 0, 100, 100, "#FF0000")])
        g["mask"] = rect(0, 0, 50, 100, "#FFFFFF")
        g["transform"] = [1, 0, 0, 1, 100, 50]
        d = doc_with(g)
        self.assertEqual(px(d, 125, 100)[3], 255)
        self.assertEqual(px(d, 175, 100)[3], 0)

    def test_hidpi_device(self):
        """En un dispositivo con relación de píxeles 2 (pantallas de alta densidad) la capa aparte casa."""
        from PySide6.QtGui import QImage, QPainter
        a = rect(20, 20, 100, 100, "#FF0000")
        g = VM.group([a, rect(60, 60, 100, 100, "#FF0000")])
        g["opacity"] = 0.5
        d = doc_with(g)
        img = QImage(400, 400, QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(2)
        img.fill(0)
        p = QPainter(img)
        VR.paint_document(p, d)
        p.end()
        self.assertEqual(img.pixelColor(60, 60), img.pixelColor(160, 160))
        self.assertAlmostEqual(img.pixelColor(60, 60).alpha(), 128, delta=2)


class TestLayerOps(unittest.TestCase):
    def setUp(self):
        import vector_raster as VRA
        VRA.forget()

    def test_blend_clip_lock_with_undo(self):
        import vector_history as VH
        import vector_layer_ops as VLO
        import vector_raster as VRA
        r = rect(0, 0, 50, 50, "#FF0000")
        ra = VRA.make(0, 0, 100, 100)
        d = doc_with(r, ra)
        h = VH.History()
        with h.begin("Fusión") as tx:
            self.assertEqual(VLO.set_blend(tx, d, [r["id"]], "multiply"), 1)
            VLO.set_clip(tx, d, [r["id"]], True)
            self.assertEqual(VLO.set_lock_alpha(tx, d, [r["id"], ra["id"]], True), 1)   # solo el raster
        self.assertEqual((r["blend"], r["clip"], ra["lock_alpha"]), ("multiply", True, True))
        h.undo()
        self.assertEqual((r.get("blend", "normal"), bool(r.get("clip")), ra["lock_alpha"]), ("normal", False, False))
        with self.assertRaises(ValueError):
            with h.begin("x") as tx:
                VLO.set_blend(tx, d, [r["id"]], "nada")

    def test_shape_becomes_mask(self):
        import vector_history as VH
        import vector_layer_ops as VLO
        n = rect(0, 0, 200, 200, "#0000FF")
        s = rect(0, 0, 100, 200, "#FFFFFF")
        g = VM.group([n])
        g["transform"] = [1, 0, 0, 1, 0, 0]
        d = doc_with(g, s)
        h = VH.History()
        with h.begin("Máscara") as tx:
            self.assertIsNotNone(VLO.mask_from_shape(tx, d, g["id"], s["id"]))
        self.assertIsNone(VM.find(d, s["id"])[0])            # la forma sale del dibujo
        self.assertEqual(px(d, 50, 100)[3], 255)
        self.assertEqual(px(d, 150, 100)[3], 0)
        with h.begin("Invertir") as tx:
            VLO.invert_mask(tx, d, g["id"])
        self.assertEqual(px(d, 50, 100)[3], 0)
        with h.begin("Desactivar") as tx:
            VLO.set_mask_visible(tx, d, g["id"], False)
        self.assertEqual(px(d, 50, 100)[3], 255)
        h.undo()
        h.undo()
        h.undo()
        self.assertIsNotNone(VM.find(d, s["id"])[0])
        self.assertFalse(g.get("mask"))

    def test_paint_mask_on_canvas(self):
        """Pintar en la máscara de una capa la tapa donde se pinta; borrar la destapa; deshacer vuelve."""
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import vector_canvas as VC
        import vector_history as VH
        import vector_layer_ops as VLO
        import vector_raster as VRA
        from draw.input import Sample
        d = doc_with(rect(0, 0, 200, 200, "#00AA00"))
        lay = VM.layers(d)[0]
        h = VH.History()
        cv = VC.VectorCanvas()
        cv.resize(400, 400)
        cv.set_document(d, h)
        with h.begin("Máscara") as tx:
            m = VLO.add_paint_mask(tx, d, lay["id"])
        self.assertTrue(m["invert"])
        self.assertEqual(px(d, 150, 100)[3], 255)          # vacía: no oculta nada
        self.assertIn(m, VRA.raster_nodes(d))               # se guarda con las demás pinturas
        cv.set_tool("paint")
        rt = cv.raster
        rt.mask_mode = True
        rt.set_brush("ink")
        rt.set_size(40)
        self.assertTrue(rt.press(150, 100, Sample(150, 100, 1.0)))
        rt.move(150, 120, Sample(150, 120, 1.0))
        cv.grab()                                            # vista en vivo con la máscara
        rt.release()
        self.assertEqual(px(d, 150, 110)[3], 0)
        self.assertEqual(px(d, 40, 40)[3], 255)
        h.undo()
        cv.touch()
        self.assertEqual(px(d, 150, 110)[3], 255)

    def test_mask_mode_without_mask(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import vector_canvas as VC
        import vector_history as VH
        from draw.input import Sample
        d = doc_with(rect(0, 0, 200, 200, "#00AA00"))
        cv = VC.VectorCanvas()
        cv.resize(300, 300)
        cv.set_document(d, VH.History())
        cv.set_tool("paint")
        cv.raster.mask_mode = True
        self.assertFalse(cv.raster.press(10, 10, Sample(10, 10, 1.0)))


class TestRasterEverywhere(unittest.TestCase):
    def setUp(self):
        import vector_raster as VRA
        VRA.forget()

    def _painted(self):
        import vector_raster as VRA
        from draw.input import Sample
        n = VRA.make(10, 10, 200, 200, scale=0.5)
        st = VRA.begin(n, {"size": 30, "hardness": 1}, "#FF8800")
        st.add([Sample(40, 40, 1.0), Sample(160, 40, 1.0)])
        st.flush()
        st.end()
        n["bounds"] = list(VRA.pixels(n).surface.bounds())
        return n

    def test_duplicate_unsaved_keeps_pixels(self):
        import vector_history as VH
        import vector_ops as VO
        import vector_raster as VRA
        n = self._painted()
        d = doc_with(n)
        with VH.History().begin("Duplicar") as tx:
            new = VO.duplicate(tx, d, [n["id"]], 30, 0)
        dup = VM.find(d, new[0])[0]
        self.assertNotEqual(dup["id"], n["id"])
        a = VRA.pixels(n).surface.read(0, 0, 256, 256)
        b = VRA.pixels(dup).surface.read(0, 0, 256, 256)
        np.testing.assert_array_equal(a, b)
        b[...] = 0                                           # copias independientes
        self.assertTrue(VRA.pixels(dup).surface.read(0, 0, 256, 256).any())

    def test_svg_round_trip_as_raster(self):
        import vector_raster as VRA
        import vector_svg as VS
        n = self._painted()
        d = doc_with(n)
        before = px(d, 50, 30)
        svg = VS.to_svg(d)
        VRA.forget()
        g, _rep = VS.parse_svg(svg)
        d2 = doc_with(g)
        nodes = VRA.raster_nodes(d2)
        self.assertEqual(len(nodes), 1)
        self.assertAlmostEqual(nodes[0]["scale"], 0.5)
        got = px(d2, 50, 30)
        self.assertTrue(all(abs(x - y) <= 3 for x, y in zip(got, before)), (got, before))


class TestPdf(unittest.TestCase):
    def test_pdf_keeps_vectors(self):
        """En PDF no hay capas aparte: la máscara de forma es un recorte y el resultado sigue siendo vector."""
        import tempfile
        from PySide6.QtCore import QMarginsF, QSizeF
        from PySide6.QtGui import QPageSize, QPainter, QPdfWriter
        g = VM.group([rect(0, 0, 200, 200, "#FF0000")])
        g["opacity"] = 0.5
        g["mask"] = rect(0, 0, 100, 200, "#FFFFFF")
        d = doc_with(g, rect(0, 0, 200, 200, "#00FF00", clip=True))
        with tempfile.TemporaryDirectory() as t:
            path = os.path.join(t, "x.pdf")
            w = QPdfWriter(path)
            w.setPageSize(QPageSize(QSizeF(200, 200), QPageSize.Point))
            w.setPageMargins(QMarginsF(0, 0, 0, 0))
            p = QPainter(w)
            VR.paint_document(p, d)
            p.end()
            data = open(path, "rb").read()
        self.assertGreater(len(data), 300)
        self.assertNotIn(b"/Subtype /Image", data)


if __name__ == "__main__":
    unittest.main()
