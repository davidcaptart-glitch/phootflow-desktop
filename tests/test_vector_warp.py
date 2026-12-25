"""Deformar letras y dibujos: exactitud, malla, molde, volver a editar, deshacer, guardar, SVG, PDF y ventana."""
import copy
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

import vector_geom as VG  # noqa: E402
import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402
import vector_render as VR  # noqa: E402
import vector_svg as VS  # noqa: E402
import vector_warp as VWP  # noqa: E402

app = QApplication.instance() or QApplication([])


def rgba(img):
    img = img.convertToFormat(QImage.Format_RGBA8888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4).astype(int)


def scene(*nodes):
    doc = VM.new_document(400, 300)
    VM.layers(doc)[0]["children"] += nodes
    h = VH.History()
    VWP.install(h, lambda: doc)
    return doc, h


class Engine(unittest.TestCase):
    def warped(self, kind="arc", **kw):
        r = VM.rect(100, 100, 200, 60, st=VM.style(fill="#2050C0", stroke="#000000", stroke_w=2))
        t = VM.text("Hola", 120, 145)
        doc, h = scene(r, t)
        with h.begin("Deformar") as tx:
            gid = VWP.create(tx, doc, [r["id"], t["id"]], kind, **kw)
        return doc, h, VM.find(doc, gid)[0]

    def test_fiel_a_la_formula(self):
        """El borde deformado no se aparta de la fórmula más de lo prometido, con pocos nodos."""
        for kind, _ in VWP.KINDS:
            doc, h, g = self.warped(kind, bend=0.7)
            w = g["warp"]
            f, size = VWP.mapping(w), 200
            flat = VG.shape_subs(w["src"][0])
            exact = np.concatenate([f(np.array([VG.cubic_point(s, t) for t in np.linspace(0, 1, 40)])) if s[0] != s[1] else
                                    f(np.array([[s[0][k] + (s[3][k] - s[0][k]) * t for k in (0, 1)] for t in np.linspace(0, 1, 40)]))
                                    for sub in flat for s in VG.segments(sub)])
            got = [s for sub in g["children"][0]["subs"] for s in VG.segments(sub)]
            dense = np.array([VG.cubic_point(s, t) for s in got for t in np.linspace(0, 1, 500)])
            far = max(np.hypot(*(dense - e).T).min() for e in exact)
            self.assertLess(far, size * 0.004, kind)
            self.assertLess(len(got), 90, kind)

    def test_malla_recta_no_cambia_nada(self):
        r = VM.ellipse(200, 150, 80, 50)
        doc, h = scene(r)
        a = rgba(VR.render_image(doc, 0))
        with h.begin("x") as tx:
            VWP.create(tx, doc, [r["id"]], "mesh")
        self.assertLessEqual(np.abs(rgba(VR.render_image(doc, 0)) - a).max(), 6)

    def test_sobre_a_malla(self):
        doc, h, g = self.warped("flag", bend=0.5)
        a = rgba(VR.render_image(doc, 0))
        with h.begin("x") as tx:
            VWP.set_params(tx, g, kind="mesh", cols=8, rows=2)
        self.assertLess(np.abs(rgba(VR.render_image(doc, 0)) - a).mean(), 2)

    def test_mover_un_punto(self):
        doc, h, g = self.warped("mesh")
        before = copy.deepcopy(g["children"])
        pts = [list(p) for p in g["warp"]["pts"]]
        pts[0] = [pts[0][0] - 30, pts[0][1] - 20]
        with h.begin("Malla") as tx:
            VWP.set_points(tx, g, pts)
        n0 = g["children"][0]["subs"][0]["nodes"][0]["p"]
        self.assertAlmostEqual(n0[0], pts[0][0], places=3)
        self.assertAlmostEqual(n0[1], pts[0][1], places=3)
        h.undo()
        self.assertEqual(g["children"], before)

    def test_texto_se_vuelve_a_escribir(self):
        doc, h, g = self.warped("arc")
        with h.begin("Editar") as tx:
            VWP.edit_content(tx, g)
        self.assertEqual(g["children"][1]["type"], "text")
        with h.begin("Texto") as tx:
            tx.set(g["children"][1], "text", "Adiós a todos")
        with h.begin("Terminar") as tx:
            VWP.edit_content(tx, g, False)
        self.assertEqual(g["children"][1]["type"], "path")
        self.assertEqual(g["warp"]["src"][1]["text"], "Adiós a todos")
        self.assertGreater(len(g["children"][1]["subs"]), 10)
        with h.begin("Quitar") as tx:
            VWP.release(tx, g)
        self.assertEqual(g["children"][1]["text"], "Adiós a todos")
        self.assertNotIn("warp", g)

    def test_el_color_se_conserva(self):
        """Cambiar el color del resultado y luego la curva: el color sigue."""
        doc, h, g = self.warped("arc")
        with h.begin("Color") as tx:
            VO.set_style(tx, doc, [g["children"][0]["id"]], "fill", "#00AA00")
        self.assertEqual(g["warp"]["src"][0]["style"]["fill"], "#00AA00")
        self.assertEqual(g["warp"]["src"][0]["style"]["stroke_w"], 2)
        with h.begin("Curva") as tx:
            VWP.set_params(tx, g, bend=-0.4)
        self.assertEqual(g["children"][0]["style"]["fill"], "#00AA00")
        h.undo(), h.undo()
        self.assertEqual(g["children"][0]["style"]["fill"], "#2050C0")
        self.assertEqual(g["warp"]["src"][0]["style"]["fill"], "#2050C0")

    def test_molde(self):
        r, e = VM.rect(50, 50, 100, 20), VM.ellipse(250, 150, 90, 70)
        doc, h = scene(r, e)
        with h.begin("Molde") as tx:
            gid = VWP.with_shape(tx, doc, [r["id"], e["id"]])
        b = VG.world_bbox(doc, gid)
        for a, z in zip(b, (160, 80, 340, 220)):
            self.assertAlmostEqual(a, z, delta=0.6)
        self.assertIsNone(VM.find(doc, e["id"])[0])
        with h.begin("nada") as tx:
            self.assertIsNone(VWP.with_shape(tx, doc, [gid]))

    def test_imagen_no(self):
        n = VM.image("x.png", 0, 0, 10, 10)
        doc, h = scene(n)
        with h.begin("x") as tx:
            self.assertIsNone(VWP.create(tx, doc, [n["id"]]))

    def test_guardar_y_svg(self):
        doc, h, g = self.warped("twist", bend=0.3)
        want = rgba(VR.render_image(doc, 0))
        with tempfile.TemporaryDirectory() as d:
            back = VM.load(VM.save(doc, os.path.join(d, "w.pfvector")))
            import vector_pdf as VPDF
            VPDF.export_pdf(doc, os.path.join(d, "w.pdf"))
        self.assertEqual(VWP.of(back, [g["id"]])["warp"], g["warp"])
        for untrusted in (False, True):
            got, _ = VS.parse_svg(VS.to_svg(doc), untrusted=untrusted)
            d2 = VM.new_document(400, 300)
            VM.layers(d2)[0]["children"] = [got]
            VM.normalize(d2)
            self.assertLess(np.abs(rgba(VR.render_image(d2, 0)) - want).mean(), 1.0)
            self.assertEqual(any(n.get("warp") for n, _, _ in VM.walk(d2["root"])), not untrusted)
        doc2 = copy.deepcopy(doc)
        VWP.of(doc2, [g["id"]])["warp"]["kind"] = "nada"
        VM.normalize(doc2)                                             # roto: se queda el dibujo, sin sobre
        self.assertIsNone(VWP.of(doc2, [g["id"]]))

    def test_mucho_texto_a_buen_paso(self):
        t = VM.text("Deformar un párrafo entero con muchas letras seguidas\n" * 8, 20, 40)
        t["size"] = 12
        doc, h = scene(t)
        with h.begin("x") as tx:
            gid = VWP.create(tx, doc, [t["id"]], "mesh")
        g = VM.find(doc, gid)[0]
        t0 = time.time()
        with h.begin("x") as tx:
            VWP.set_points(tx, g, [[x + 3, y + 4 * math.sin(x)] for x, y in g["warp"]["pts"]])
        self.assertLess(time.time() - t0, 6)


class View(unittest.TestCase):
    def test_ventana(self):
        import vector
        import vector_hooks as VHK
        import vector_warp_ui as VWPU
        import actions.bind as AB
        from PySide6.QtWidgets import QMenu
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            v = vector.VectorView(tmp)
            v.resize(1300, 800)
            v.show()
            c = v.canvas
            t = VM.text("Hola", 300, 500)
            t["size"] = 200
            c.do("x", lambda tx: VO.add_node(tx, v.doc, t, c.active_layer))
            c.set_selection([t["id"]])
            AB.run("vector.warp.arc")
            g = VWPU.group_of(c)
            dlg = VWPU.options(v, run=False)
            dlg.bend.setValue(80)
            dlg.reject()
            self.assertEqual(g["warp"]["bend"], 0.5)
            dlg = VWPU.options(v, run=False)
            dlg.kind.setCurrentIndex(dlg.kind.findData("mesh"))
            dlg.cols.setValue(2)
            dlg.accept()
            self.assertEqual((g["warp"]["kind"], g["warp"]["cols"]), ("mesh", 2))
            c.set_tool("direct")
            c.set_view_opt("snap", False)
            c.grab()
            q = VWPU._screen(c, g)[4]
            before = list(g["warp"]["pts"][4])
            for typ, p, btn, held in ((QEvent.MouseButtonPress, q, Qt.LeftButton, Qt.LeftButton),
                                      (QEvent.MouseMove, q + QPointF(0, 30), Qt.NoButton, Qt.LeftButton),
                                      (QEvent.MouseButtonRelease, q + QPointF(0, 30), Qt.LeftButton, Qt.NoButton)):
                app.sendEvent(c, QMouseEvent(typ, p, QPointF(c.mapToGlobal(p.toPoint())), btn, held, Qt.NoModifier))
            self.assertAlmostEqual(g["warp"]["pts"][4][1] - before[1], 30 / c.zoom, delta=0.5)
            v.undo()
            self.assertEqual(g["warp"]["pts"][4], before)
            AB.run("vector.warp.edit")
            self.assertEqual(VM.find(v.doc, c.sel[0])[0]["type"], "text")
            AB.run("vector.warp.edit")
            self.assertEqual(VM.find(v.doc, c.sel[0])[0]["id"], g["id"])
            m = QMenu()
            VHK.fill_object_menu(v, m)
            self.assertTrue(any(a.text() == "Deformar" for a in m.actions()))
            AB.run("vector.warp.expand")
            self.assertNotIn("warp", g)
            v.close()
            v.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
