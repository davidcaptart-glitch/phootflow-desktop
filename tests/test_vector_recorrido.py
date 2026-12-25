"""VECTOR de punta a punta con la ventana real: un logo, una ilustración con pintura, una pieza técnica en DXF y un dibujo grande
(docs/vector_cierre.md). Sin archivos reales ni red."""
import math
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import actions.bind as AB  # noqa: E402
import vector_export as VX  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402
import vector_pdf as VPDF  # noqa: E402
import vector_render as VR  # noqa: E402
import vector_svg as VS  # noqa: E402


def rgb(doc):
    i = VR.render_image(doc, 0).convertToFormat(QImage.Format_RGBA8888)
    return np.frombuffer(i.constBits(), np.uint8).reshape(i.height(), i.width(), 4)[..., :3].astype(int)


class Recorrido(unittest.TestCase):
    def setUp(self):
        import vector
        import vector_layout as VXL
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = self._tmp.name
        self.v = vector.VectorView(self.tmp)
        VXL.install(self.v, None)
        self.v.resize(1366, 760)
        self.v.show()
        self.c = self.v.canvas
        self.v.new_document(ask=False)
        self.c.set_view_opt("snap", False)
        app.processEvents()

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        app.processEvents()
        self._tmp.cleanup()

    def ev(self, t, p, btn, held):
        q = QPointF(*self.c.to_screen(*p))
        app.sendEvent(self.c, QMouseEvent(t, q, QPointF(self.c.mapToGlobal(q.toPoint())), btn, held, Qt.NoModifier))

    def drag(self, *pts):
        self.ev(QEvent.MouseButtonPress, pts[0], Qt.LeftButton, Qt.LeftButton)
        for p in pts[1:]:
            self.ev(QEvent.MouseMove, p, Qt.NoButton, Qt.LeftButton)
        self.ev(QEvent.MouseButtonRelease, pts[-1], Qt.LeftButton, Qt.NoButton)
        app.processEvents()

    def deliver(self):
        """Guardar y reabrir, SVG, PDF y EPS: todo dice lo mismo que la pantalla."""
        v, want = self.v, rgb(self.v.doc)
        v.save()
        self.assertEqual(np.abs(rgb(VM.load(v.path)) - want).max(), 0)
        svg = os.path.join(self.tmp, "a.svg")
        VS.export_svg(v.doc, svg, 0, True, True, False)
        self.assertLess((np.abs(rgb(VS.open_svg_as_document(svg)[0]) - want).max(-1) > 40).mean(), 0.0005)
        self.assertTrue(VPDF.export_pdf(v.doc, os.path.join(self.tmp, "a.pdf")).get("ok"))
        self.assertTrue(VX.export(v.doc, os.path.join(self.tmp, "a.eps"))[0])

    def test_logo(self):
        c, v = self.c, self.v
        t = VM.text("FARO", 540, 520)
        t.update(size=220, align="center", weight=800, style=VM.style(fill="#0B2545", stroke=None))
        c.do("Texto", lambda tx: VO.add_node(tx, v.doc, t, c.active_layer))
        c.set_selection([t["id"]])
        AB.run("vector.warp.arch")
        rings = []
        for x in (340, 500):
            c.set_tool("ellipse")
            self.drag((x, 600), (x + 50, 650), (x + 220, 820))
            rings.append(c.sel[0])
        c.set_selection(rings)
        for k, val in (("fill", None), ("stroke", "#E4572E"), ("stroke_w", 36)):
            c.apply_style_to_selection(k, val)
        AB.run("vector.weave.create")
        self.deliver()
        done = rgb(v.doc)
        while v.history.can_undo():
            v.undo()
        self.assertEqual(VM.layers(v.doc)[0]["children"], [])
        while v.history.can_redo():
            v.redo()
        self.assertEqual(np.abs(rgb(v.doc) - done).max(), 0)

    def test_ilustracion_con_pintura(self):
        c, v = self.c, self.v
        c.set_tool("rect")
        self.drag((0, 0), (300, 300), (1080, 1080))
        c.apply_style_to_selection("fill", "#BFE3F0")
        c.apply_style_to_selection("stroke", None)
        c.set_tool("ellipse")
        self.drag((250, 250), (500, 500), (830, 830))
        c.apply_style_to_selection("fill", "#F4A259")
        c.set_selection([])
        c.set_tool("paint")
        c.current_style["fill"] = "#7A2E0E"
        self.drag(*[(200 + i * 12, 540 + 80 * math.sin(i / 6)) for i in range(60)])
        ras = VM.layers(v.doc)[0]["children"][-1]
        self.assertEqual(ras["type"], "raster")
        before = rgb(v.doc)
        c.set_selection([ras["id"]])
        AB.run("vector.layer.clip")
        self.assertTrue(ras["clip"])
        self.assertGreater(np.abs(rgb(v.doc) - before).max(), 100)              # lo pintado fuera del círculo ya no se ve
        c.set_selection([])
        c.set_tool("brush")
        self.drag(*[(300 + i * 8, 300 + 60 * math.sin(i / 5)) for i in range(60)])
        self.assertEqual(VM.layers(v.doc)[0]["children"][-1]["type"], "brush")
        self.deliver()

    def test_pieza_tecnica_en_dxf(self):
        import vector_technical as VTE
        import vector_technical_contours as VTC
        import vector_technical_draw as TD
        import vector_technical_dxf_ui as VDU
        import vector_technical_ui as VTEU
        from sketch2d import geom as GE
        c, v = self.c, self.v
        lay = VM.find(v.doc, VTEU.new_layer(v))[0]
        c.set_view_opt("snap", True)
        app.processEvents()

        def click(x, y):
            p = TD.mm_to_world(lay, x, y)
            self.ev(QEvent.MouseMove, p, Qt.NoButton, Qt.NoButton)
            self.ev(QEvent.MouseButtonPress, p, Qt.LeftButton, Qt.LeftButton)
            self.ev(QEvent.MouseButtonRelease, p, Qt.LeftButton, Qt.NoButton)
        c.set_tool("tec_line")
        for p in ((20, 20), (140, 20), (140, 100), (20, 100), (20, 20)):
            click(*p)
        c.set_tool("tec_circle")
        click(80, 60)
        click(100, 60)
        rep = VTC.check(v.doc, lay)
        self.assertEqual((rep.items, [x.holes for x in rep.closed]), ([], [1]))

        def sizes(la):
            sk = TD.layer_sketch(v.doc, la)
            return sorted((e["type"], round(GE.curve(sk, e).length(), 5)) for e in sk["entities"] if e["type"] != "point")
        want, dxf = sizes(lay), os.path.join(self.tmp, "pieza.dxf")
        keep, VDU._ask_save = VDU._ask_save, lambda *_a: dxf
        try:
            self.assertEqual(VDU.save_dialog(v), dxf)
        finally:
            VDU._ask_save = keep
        self.assertTrue(v.open_path(dxf))
        self.assertEqual(sizes(VTE.technical_layers(v.doc)[0]), want)

    def test_dibujo_grande(self):
        """1500 objetos: elegirlo todo, cambiar el color y deshacer. Antes eran minutos; el tope es holgado por si el equipo va cargado."""
        c, v = self.c, self.v
        kids = VM.layers(v.doc)[0]["children"]
        ns = [(VM.rect if i % 2 else VM.ellipse)(i % 40 * 26, i // 40 * 26, 20, 14) for i in range(1500)]
        c.do("x", lambda tx: [tx.append(kids, n) for n in ns])
        t0 = time.time()
        AB.run("vector.edit.select_all")
        c.apply_style_to_selection("fill", "#336699")
        self.assertTrue(all(n["style"]["fill"] == "#336699" for n in ns))
        v._rebuild_tree()                                                       # en la ventana lo hace un temporizador
        self.assertEqual(len(v.tree.selectedItems()), 1500)
        v.undo()
        self.assertFalse(any(n["style"]["fill"] == "#336699" for n in ns))
        self.assertLess(time.time() - t0, 25)

    def test_la_barra_no_monta_unas_opciones_sobre_otras(self):
        c, v = self.c, self.v
        c.set_tool("text")
        app.processEvents()
        st = v.vx_ctx_strip
        self.assertGreaterEqual(v.ctx.width(), v.ctx.minimumSizeHint().width())
        self.assertTrue(st.more.isVisible())
        st.more.click()
        self.assertGreater(st.horizontalScrollBar().value(), 0)


if __name__ == "__main__":
    unittest.main()
