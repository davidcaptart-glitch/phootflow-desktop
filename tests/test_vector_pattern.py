"""Patrón sin costura de VECTOR: sin juntas, editable, deshacer, guardar, SVG (propio y ajeno), PDF, EPS y ventana."""
import copy
import json
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402
import vector_paint as VP  # noqa: E402
import vector_pattern as VPT  # noqa: E402
import vector_render as VR  # noqa: E402
import vector_svg as VS  # noqa: E402

app = QApplication.instance() or QApplication([])


def rgba(img: QImage):
    img = img.convertToFormat(QImage.Format_RGBA8888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4).astype(int)


def scene(arr="grid"):
    """Una mesa de 200 × 200 con el motivo fuera y un rectángulo relleno con él. El círculo cruza el borde de la baldosa."""
    doc = VM.new_document(200, 200)
    lay = VM.layers(doc)[0]
    a = VM.rect(300, 0, 40, 30, st=VM.style(fill="#FFE0A0", stroke=None))
    b = VM.ellipse(340, 15, 10, 10, st=VM.style(fill="#1030C0", stroke=None))
    r = VM.rect(20, 10, 160, 120, st=VM.style(fill="#FF0000", stroke=None))
    lay["children"] += [a, b, r]
    h = VH.History()
    VPT.install(h, lambda: doc)
    with h.begin("Crear patrón") as tx:
        gid = VPT.create(tx, doc, [a["id"], b["id"]])
        pid = VM.find(doc, gid)[0]["pattern_src"]["id"]
        VPT.set_tile(tx, doc, pid, x=300, y=0, w=40, h=30, arr=arr)
    with h.begin("Rellenar") as tx:
        VPT.fill(tx, doc, [r["id"]], VPT.patterns(doc)[0])
    return doc, h, gid, r


class Engine(unittest.TestCase):
    def test_sin_costura(self):
        """Cada punto es igual al de una baldosa más allá, y el círculo que se sale entra por el otro lado."""
        for arr, step in (("grid", ((40, 0), (0, 30))), ("brick", ((40, 0), (20, 30))), ("drop", ((0, 30), (40, 15)))):
            doc, *_ = scene(arr)
            im = rgba(VR.render_image(doc, 0, 2.0))
            for dx, dy in step:
                a, b = im[30:140, 60:240], im[30 + 2 * dy:140 + 2 * dy, 60 + 2 * dx:240 + 2 * dx]
                self.assertLessEqual(np.abs(a - b).max(), 3, (arr, dx, dy))
        doc, *_ = scene()
        im = rgba(VR.render_image(doc, 0, 1.0))
        self.assertEqual(tuple(im[25, 24, :3]), (0x10, 0x30, 0xC0))        # la mitad que sale por la derecha
        self.assertEqual(tuple(im[25, 40, :3]), (0xFF, 0xE0, 0xA0))
        self.assertEqual(tuple(im[5, 40, :3]), (255, 255, 255))

    def test_imagen_y_vector_iguales(self):
        """La baldosa repetida (pantalla) y el dibujo recortado (PDF, muy cerca) se ven igual."""
        doc, _, _, r = scene("brick")
        fill = r["style"]["fill"]
        r["style"]["fill"] = VP.normalize(dict(fill, scale=1.3, angle=20, dx=7, dy=-4))
        a = rgba(VR.render_image(doc, 0, 3.0))
        import vector_compose as VCP
        real = VCP.is_raster_device
        VCP.is_raster_device = lambda p: False
        try:
            b = rgba(VR.render_image(doc, 0, 3.0))
        finally:
            VCP.is_raster_device = real
        self.assertLess(np.abs(a - b).mean(), 2.5)

    def test_editar_deshacer_y_guardar(self):
        doc, h, gid, r = scene()
        g = VM.find(doc, gid)[0]
        before = copy.deepcopy(r["style"]["fill"])
        with h.begin("Color") as tx:
            VO.set_style(tx, doc, [g["children"][0]["id"]], "fill", "#00AA00")
        self.assertNotEqual(r["style"]["fill"]["tile"]["sig"], before["tile"]["sig"])
        self.assertEqual(tuple(rgba(VR.render_image(doc, 0))[25, 40, :3]), (0, 0xAA, 0))
        h.undo()
        self.assertEqual(r["style"]["fill"], before)
        h.redo()
        with tempfile.TemporaryDirectory() as d:
            back = VM.load(VM.save(doc, os.path.join(d, "p.pfvector")))
        self.assertTrue((rgba(VR.render_image(back, 0)) == rgba(VR.render_image(doc, 0))).all())
        with h.begin("Borrar el motivo") as tx:
            VO.delete(tx, doc, [gid]) if hasattr(VO, "delete") else tx.remove(VM.layers(doc)[0]["children"], g)
        self.assertEqual(len(VPT.patterns(doc)), 1)
        with h.begin("Volver a poner") as tx:
            n = VPT.place_source(tx, doc, before["id"], None, 100, 100)
        self.assertEqual(VM.find(doc, n)[0]["pattern_src"]["id"], before["id"])

    def test_motivo_duplicado_es_otro_patron(self):
        doc, h, gid, r = scene()
        with h.begin("Duplicar") as tx:
            VO.add_node(tx, doc, VM.clone(VM.find(doc, gid)[0]), VM.layers(doc)[0]["id"])
        self.assertEqual(len({p["id"] for p in VPT.patterns(doc)}), 2)
        self.assertEqual(r["style"]["fill"]["id"], VM.find(doc, gid)[0]["pattern_src"]["id"])

    def test_svg_propio(self):
        doc, *_ = scene("drop")
        svg = VS.to_svg(doc)
        self.assertIn("<pattern ", svg)
        for untrusted in (False, True):
            g, _ = VS.parse_svg(svg, untrusted=untrusted)
            d2 = VM.new_document(200, 200)
            VM.layers(d2)[0]["children"] = [g]
            VM.normalize(d2)
            self.assertLess(np.abs(rgba(VR.render_image(d2, 0)) - rgba(VR.render_image(doc, 0))).mean(), 1.0, untrusted)
            self.assertEqual(len(VPT.sources(d2)), 1)

    def test_svg_ajeno(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><defs>'
               '<pattern id="a" width="0.25" height="0.5"><rect width="10" height="10" fill="#0000ff"/></pattern>'
               '<pattern id="b" patternUnits="userSpaceOnUse" width="20" height="20" patternTransform="rotate(90)">'
               '<rect width="10" height="20" fill="#00ff00"/></pattern>'
               '<pattern id="c" width="10" height="10" patternUnits="userSpaceOnUse"><rect width="9" height="9" fill="url(#c)"/></pattern>'
               '</defs><rect width="80" height="40" fill="url(#a)"/><rect y="50" width="60" height="40" fill="url(#b)"/>'
               '<rect x="70" y="60" width="20" height="20" fill="url(#c)"/></svg>')
        g, _ = VS.parse_svg(svg, untrusted=True)
        d = VM.new_document(100, 100)
        VM.layers(d)[0]["children"] = [g]
        VM.normalize(d)
        im = rgba(VR.render_image(d, 0))
        self.assertEqual(tuple(im[5, 25, :3]), (0, 0, 255))
        self.assertEqual(tuple(im[25, 45, :3]), (0, 0, 255))
        self.assertEqual(tuple(im[5, 35, :3]), (255, 255, 255))
        self.assertEqual(tuple(im[65, 30, :3]), (0, 255, 0))
        self.assertEqual(tuple(im[75, 30, :3]), (255, 255, 255))

    def test_pdf_y_eps(self):
        import vector_export as VX
        import vector_pdf as VPDF
        doc, _, _, r = scene("brick")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.pdf")
            VPDF.export_pdf(doc, p)
            with open(p, "rb") as f:
                self.assertNotIn(b"/Subtype /Image", f.read())            # sigue siendo vector
            files, rep = VX.export(doc, os.path.join(d, "p.eps"))
            self.assertGreater(rep.paths, 20)
            files, rep = VX.export(doc, os.path.join(d, "p.dxf"))
            self.assertTrue(os.path.getsize(files[0]) > 1000)

    def test_archivo_raro(self):
        self.assertIsNone(VP.normalize({"type": "pattern"}))
        doc, _, _, r = scene()
        f = VP.normalize(json.loads(json.dumps(dict(r["style"]["fill"], scale=0, angle="x", arr="?"))))
        self.assertEqual((f["scale"], f["angle"], f["arr"]), (0.01, 0.0, "grid"))
        r["style"]["fill"] = f                                         # repeticiones diminutas: se pinta y no se cuelga
        VR.render_image(doc, 0)


class View(unittest.TestCase):
    def setUp(self):
        import vector
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.v = vector.VectorView(self.tmp.name)
        self.v.resize(1300, 800)
        self.v.show()

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        app.processEvents()
        self.tmp.cleanup()

    def test_menu(self):
        import actions.bind as AB
        import vector_hooks as VHK
        import vector_pattern_ui as VPTU
        from PySide6.QtWidgets import QMenu
        v, c = self.v, self.v.canvas
        a, r = VM.rect(0, 0, 30, 30), VM.rect(200, 200, 300, 300)
        t = VM.text("Hola", 100, 700)
        c.do("x", lambda tx: [VO.add_node(tx, v.doc, n, c.active_layer) for n in (a, r, t) if n])
        c.set_selection([a["id"]])
        AB.run("vector.pattern.create")
        c.grab()                                                       # el motivo elegido, con su baldosa
        c.set_selection([r["id"]] + ([t["id"]] if t else []))
        self.assertEqual(len(v.swatch_panel.pats.btns), 1)
        v.swatch_panel.pats.btns[0].click()
        self.assertTrue(VP.is_pattern(r["style"]["fill"]))
        m = QMenu()
        VHK.fill_object_menu(v, m)
        self.assertTrue(any(x.text() == "Patrón" for x in m.actions()))
        dlg = VPTU.options(v, run=False)
        dlg.scale.setValue(200)
        dlg.w.setValue(45)
        dlg.arr.setCurrentIndex(1)
        dlg.accept()
        f = r["style"]["fill"]
        self.assertEqual((f["scale"], f["tile"]["w"], f["arr"]), (2.0, 45.0, "brick"))
        dlg = VPTU.options(v, run=False)
        dlg.scale.setValue(50)
        dlg.reject()
        self.assertEqual(r["style"]["fill"]["scale"], 2.0)
        v.undo()
        self.assertEqual(r["style"]["fill"]["scale"], 1.0)
        c.grab()
        AB.run("vector.pattern.edit")
        self.assertTrue(VM.find(v.doc, c.sel[0])[0].get("pattern_src"))
        c.set_selection([r["id"]])
        v._paint_kind("flat")                                          # y vuelve a color plano
        self.assertIsInstance(r["style"]["fill"], str)


if __name__ == "__main__":
    unittest.main()
