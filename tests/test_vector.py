"""VECTOR: modelo, geometría, historial, operaciones, SVG, pintor y lienzo (sin fotos reales ni red)."""
import math
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)
# sin pantalla (offscreen) Qt no ve las fuentes del sistema y las letras salen como cajas
_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_fonts):
    os.environ.setdefault("QT_QPA_FONTDIR", _fonts)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtWidgets import QTreeWidget  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import vector_bool as VB  # noqa: E402
import vector_paint as VP  # noqa: E402
import vector_snap as VSN  # noqa: E402
import vector_canvas as VC  # noqa: E402
import vector_geom as VG  # noqa: E402
import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402
import vector_render as VR  # noqa: E402
import vector_svg as VS  # noqa: E402


def _plain(doc):
    """Sin reglas ni imán: las pruebas del lienzo hacen clic en coordenadas exactas cerca del borde."""
    doc["view"].update(rulers=False, snap=False)
    return doc


def _doc(*nodes):
    d = VM.new_document(400, 300)
    VM.layers(d)[0]["children"] += list(nodes)
    return d


def _close(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class GeomTest(unittest.TestCase):
    def test_matrix_inverse_and_decompose(self):
        m = VG.mul_all(VG.translate(10, -4), VG.rotate(30), VG.scale(2, -3))
        self.assertTrue(_close(VG.mul(m, VG.inv(m)), VM.IDENTITY))
        d = VG.decompose(m)
        self.assertAlmostEqual(d["angle"], 30)
        self.assertAlmostEqual(d["sx"], 2)
        self.assertAlmostEqual(d["sy"], -3)
        self.assertAlmostEqual(d["skew"], 0)

    def test_exact_bbox_of_curves(self):
        self.assertTrue(_close(VG.node_bbox(VM.ellipse(50, 40, 30, 20)), (20, 20, 80, 60), 1e-9))
        r = VM.rect(0, 0, 100, 50)
        r["transform"] = VG.about(VG.rotate(90), 50, 25)
        self.assertTrue(_close(VG.node_bbox(r), (25, -25, 75, 75), 1e-9))

    def test_insert_node_keeps_the_shape(self):
        sub = VG.ellipse_subs(0, 0, 50, 30)[0]
        before = [VG.cubic_point(VG.segments(sub)[1], t) for t in (0.1, 0.5, 0.9)]
        k = VG.insert_node(sub, 1, 0.5)
        self.assertEqual(len(sub["nodes"]), 5)
        self.assertTrue(_close(sub["nodes"][k]["p"], before[1], 1e-9))
        left, right = VG.segments(sub)[1], VG.segments(sub)[2]
        self.assertTrue(_close(VG.cubic_point(left, 0.2), before[0], 1e-9))
        self.assertTrue(_close(VG.cubic_point(right, 0.8), before[2], 1e-9))

    def test_fit_curve_follows_freehand_points(self):
        pts = [(x, 40 * math.sin(x / 30)) for x in range(0, 300, 3)]
        subs = VG.fit_curve(pts, 1.0)
        self.assertLess(len(subs[0]["nodes"]), 20)  # mucho menos que los 100 puntos
        for x, y in pts[::7]:
            self.assertLess(VG.nearest_on_subs(subs, x, y)[3], 1.5)

    def test_fit_curve_closes_loops(self):
        pts = [(50 * math.cos(a / 20), 50 * math.sin(a / 20)) for a in range(0, 126)]
        subs = VG.fit_curve(pts, 0.5, closed=True)
        self.assertTrue(subs[0]["closed"])

    def test_baked_scale_keeps_stroke_and_rotation(self):
        r = VM.rect(0, 0, 10, 20, rx=0)
        r["transform"] = VG.mul_all(VG.translate(5, 5), VG.rotate(45), VG.scale(3, 2))
        before = VG.node_bbox(r)
        r.update(VG.baked(r))
        self.assertAlmostEqual(r["w"], 30)
        self.assertAlmostEqual(r["h"], 40)
        self.assertAlmostEqual(VG.decompose(r["transform"])["sx"], 1)
        self.assertTrue(_close(VG.node_bbox(r), before, 1e-9))
        p = VM.path(VG.ellipse_subs(0, 0, 10, 10))
        p["transform"] = VG.scale(2, 3)
        p.update(VG.baked(p))
        self.assertTrue(VG.is_identity(p["transform"]))
        self.assertTrue(_close(VG.node_bbox(p), (-20, -30, 20, 30), 1e-9))

    def test_align_and_distribute(self):
        boxes = [(0, 0, 10, 10), (40, 5, 60, 25), (100, 0, 110, 30)]
        self.assertEqual([o[0] for o in VG.align_offsets(boxes, "left")], [0, -40, -100])
        self.assertEqual([o[1] for o in VG.align_offsets(boxes, "bottom")], [20, 5, 0])
        offs = VG.distribute_offsets(boxes, "h")
        moved = [(b[0] + o[0], b[2] + o[0]) for b, o in zip(boxes, offs)]
        self.assertAlmostEqual(moved[1][0] - moved[0][1], moved[2][0] - moved[1][1])

    def test_star_points(self):
        pts = VG.polygon_points(0, 0, 10, 10, 5, star=0.5)
        self.assertEqual(len(pts), 10)
        self.assertAlmostEqual(math.hypot(*pts[1]), 5)


class HistoryTest(unittest.TestCase):
    def test_undo_redo_set_insert_remove(self):
        d = _doc()
        h = VH.History()
        lay = VM.layers(d)[0]
        r = VM.rect(0, 0, 10, 10)
        with h.begin("añadir") as tx:
            tx.append(lay["children"], r)
        with h.begin("mover") as tx:
            tx.set(r, "x", 5)
            tx.set(r, "x", 7)  # un arrastre: un solo paso
        with h.begin("borrar") as tx:
            tx.remove(lay["children"], r)
        self.assertEqual(lay["children"], [])
        h.undo()
        self.assertIs(lay["children"][0], r)
        h.undo()
        self.assertEqual(r["x"], 0)
        h.redo()
        self.assertEqual(r["x"], 7)
        h.undo()
        h.undo()
        self.assertEqual(lay["children"], [])
        h.redo()
        h.redo()
        h.redo()
        self.assertEqual(lay["children"], [])

    def test_merge_and_replace(self):
        r = VM.rect(0, 0, 10, 10)
        h = VH.History()
        for v in (1, 2, 3):
            with h.begin("nudge", merge="nudge") as tx:
                tx.set(r, "x", v)
        self.assertEqual(len(h.undo_stack), 1)
        with h.begin("convertir") as tx:
            tx.replace(r, VG.to_path(r))
        self.assertEqual(r["type"], "path")
        self.assertNotIn("w", r)
        h.undo()
        self.assertEqual(r["type"], "rect")
        self.assertEqual(r["w"], 10)
        h.undo()
        self.assertEqual(r["x"], 0)

    def test_cancel_restores(self):
        r = VM.rect(0, 0, 10, 10)
        h = VH.History()
        tx = h.begin("x")
        tx.set(r, "w", 99)
        tx.cancel()
        self.assertEqual(r["w"], 10)
        self.assertFalse(h.can_undo())


class OpsTest(unittest.TestCase):
    def setUp(self):
        self.a = VM.rect(0, 0, 10, 10)
        self.b = VM.ellipse(50, 50, 10, 5)
        self.c = VM.rect(100, 0, 20, 20)
        self.d = _doc(self.a, self.b, self.c)
        self.h = VH.History()

    def test_group_ungroup_keep_world_geometry(self):
        before = {n["id"]: VG.world_bbox(self.d, n["id"]) for n in (self.a, self.b)}
        with self.h.begin("g") as tx:
            gid = VO.group(tx, self.d, [self.a["id"], self.b["id"]])
        g, _, _ = VM.find(self.d, gid)
        with self.h.begin("t") as tx:
            tx.set(g, "transform", VG.translate(5, 7))
        with self.h.begin("u") as tx:
            VO.ungroup(tx, self.d, [gid])
        for n in (self.a, self.b):
            b0, b1 = before[n["id"]], VG.world_bbox(self.d, n["id"])
            self.assertTrue(_close(b1, (b0[0] + 5, b0[1] + 7, b0[2] + 5, b0[3] + 7), 1e-9))
        self.h.undo()
        self.h.undo()
        self.h.undo()
        self.assertEqual([c["id"] for c in VM.layers(self.d)[0]["children"]], [self.a["id"], self.b["id"],
                                                                               self.c["id"]])

    def test_transform_world_inside_scaled_layer(self):
        lay = VM.layers(self.d)[0]
        lay["transform"] = VG.scale(2)
        with self.h.begin("m") as tx:
            VO.transform_world(tx, self.d, [self.a["id"]], VG.translate(10, 0))
        self.assertTrue(_close(VG.world_bbox(self.d, self.a["id"]), (10, 0, 30, 20), 1e-9))

    def test_align_reorder_duplicate_delete(self):
        with self.h.begin("a") as tx:
            VO.align(tx, self.d, [self.a["id"], self.b["id"], self.c["id"]], "top")
        self.assertAlmostEqual(VG.world_bbox(self.d, self.b["id"])[1], 0)
        with self.h.begin("r") as tx:
            VO.reorder(tx, self.d, [self.a["id"]], "front")
        self.assertIs(VM.layers(self.d)[0]["children"][-1], self.a)
        with self.h.begin("d") as tx:
            ids = VO.duplicate(tx, self.d, [self.c["id"]], 5, 5)
        self.assertEqual(len(VM.layers(self.d)[0]["children"]), 4)
        self.assertTrue(_close(VG.world_bbox(self.d, ids[0]), (105, 5, 125, 25), 1e-9))
        with self.h.begin("x") as tx:
            VO.delete(tx, self.d, [VM.layers(self.d)[0]["id"]])  # la última capa no se borra
        self.assertEqual(len(VM.layers(self.d)), 1)

    def test_set_world_bbox_and_style_in_groups(self):
        with self.h.begin("g") as tx:
            gid = VO.group(tx, self.d, [self.a["id"], self.b["id"]])
        with self.h.begin("s") as tx:
            VO.set_world_bbox(tx, self.d, [gid], x=200, y=100, w=120, keep_ratio=True)
        box = VG.world_bbox(self.d, gid)
        self.assertTrue(_close(box[:3], (200, 100, 320), 1e-6))
        with self.h.begin("c") as tx:
            VO.set_style(tx, self.d, [gid], "fill", "#00FF00")
        self.assertEqual(self.a["style"]["fill"], "#00FF00")
        self.assertEqual(self.b["style"]["fill"], "#00FF00")

    def test_save_and_load(self):
        p = os.path.join(tempfile.mkdtemp(), "d" + VM.EXT)
        VM.save(self.d, p)
        d2 = VM.load(p)
        self.assertEqual(d2["root"], self.d["root"])
        with open(p, "w", encoding="utf-8") as f:
            f.write('{"format": "otra cosa"}')
        with self.assertRaises(ValueError):
            VM.load(p)


class SvgTest(unittest.TestCase):
    def test_round_trip_keeps_everything(self):
        st = VM.style(fill="#112233", stroke="#AABBCC80", stroke_w=3, cap="round", join="bevel", dash=[4, 2],
                      fill_rule="evenodd")
        nodes = [VM.rect(10, 20, 100, 50, rx=8, st=st), VM.ellipse(200, 200, 50, 30),
                 VM.polygon(300, 100, 40, 5, 0.5, 10), VM.line(0, 0, 50, 60),
                 VM.path(VG.fit_curve([(x, x * x / 50) for x in range(0, 100, 5)], 1.0))]
        nodes[1]["transform"] = VG.about(VG.rotate(20), 200, 200)
        nodes[2]["opacity"] = 0.5
        d = _doc(*nodes)
        g, rep = VS.parse_svg(VS.to_svg(d))
        self.assertEqual(rep.shapes, 5)
        got = g["children"][0]["children"]
        self.assertEqual([n["type"] for n in got], ["rect", "ellipse", "polygon", "line", "path"])
        self.assertEqual(got[0]["style"], st)
        self.assertEqual(got[2]["sides"], 5)
        self.assertAlmostEqual(got[2]["star"], 0.5)
        self.assertAlmostEqual(got[2]["opacity"], 0.5)
        d2 = _doc(*got)
        for a, b in zip(nodes, got):
            self.assertTrue(_close(VG.world_bbox(d, a["id"]), VG.world_bbox(d2, b["id"]), 2e-3), a["type"])

    def test_path_grammar(self):
        subs = VS.parse_d("M10 10 h20 v20 H10 z m40 0 a10 10 0 1 0 20 0 a10 10 0 1 0 -20 0 "
                          "M0 100 q 10 -20 20 0 t 20 0 s 10 10 20 0 c 1 2 3 4 5 6")
        self.assertEqual(len(subs), 3)
        self.assertTrue(subs[0]["closed"])
        self.assertTrue(_close(VG.subs_bbox([subs[1]]), (50, 0, 70, 20), 1e-6))
        packed = VS.parse_d("M50 10a10 10 0 1020 0")  # banderas pegadas
        self.assertTrue(_close(packed[0]["nodes"][-1]["p"], (70, 10), 1e-9))
        broken = VS.parse_d("M0 0 L10 10 L 20")  # se pinta hasta el error
        self.assertEqual(len(broken[0]["nodes"]), 2)

    def test_styles_classes_units_viewbox_use(self):
        svg = b"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
            width="20mm" height="10mm" viewBox="0 0 200 100">
          <defs><style>.st0{fill:#FF0000;stroke:blue;stroke-width:2}</style>
            <linearGradient id="g"><stop offset="0" stop-color="#00FF00"/></linearGradient>
            <rect id="tpl" width="10" height="10"/></defs>
          <g fill="#123456" transform="translate(10 0)">
            <circle class="st0" cx="50" cy="50" r="10"/>
            <rect x="0" y="0" width="10" height="10"/>
            <path d="M0 0L5 5" style="fill:none; stroke:rgb(255,0,0); stroke-opacity:.5"/>
          </g>
          <rect x="0" y="0" width="5" height="5" fill="url(#g)"/>
          <use xlink:href="#tpl" x="100" y="50"/>
          <text>hola</text>
        </svg>"""
        g, rep = VS.parse_svg(svg)
        self.assertAlmostEqual(rep.width, 20 * 96 / 25.4, 3)
        self.assertEqual(rep.texts, 1)
        inner = g["children"][0]["children"]
        self.assertEqual(inner[0]["style"]["fill"], "#FF0000")
        self.assertEqual(inner[0]["style"]["stroke"], "#0000FF")
        self.assertEqual(inner[1]["style"]["fill"], "#123456")  # heredado del grupo
        self.assertIsNone(inner[2]["style"]["fill"])
        self.assertEqual(inner[2]["style"]["stroke"], "#FF000080")
        self.assertEqual(VP.main_color(g["children"][1]["style"]["fill"]), "#00FF00")  # degradado, 1.ª parada
        d = _doc(g)
        s = 20 * 96 / 25.4 / 200
        self.assertTrue(_close(VG.world_bbox(d, inner[0]["id"]), (50 * s, 40 * s, 70 * s, 60 * s), 1e-6))
        self.assertTrue(_close(VG.world_bbox(d, g["children"][2]["id"]), (100 * s, 50 * s, 110 * s, 60 * s), 1e-6))

    def test_rejects_entities(self):
        with self.assertRaises(ValueError):
            VS.parse_svg(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><svg xmlns="'
                         b'http://www.w3.org/2000/svg">&a;</svg>')

    def test_open_svg_as_document_uses_layers(self):
        p = os.path.join(tempfile.mkdtemp(), "capas.svg")
        d = _doc(VM.rect(0, 0, 10, 10))
        VS.export_svg(d, p, background=True)
        doc, _rep = VS.open_svg_as_document(p)
        self.assertEqual(len(VM.layers(doc)), 1)
        self.assertEqual(VM.layers(doc)[0]["name"], "Capa 1")
        self.assertEqual(len(VM.layers(doc)[0]["children"]), 1)  # el fondo de la mesa no es contenido


class RenderTest(unittest.TestCase):
    def test_png_export_and_hit_test(self):
        r = VM.rect(100, 100, 200, 100, st=VM.style(fill="#00FF00"))
        ln = VM.line(0, 290, 400, 290)
        d = _doc(r, ln)
        d["artboards"][0]["bg"] = "#FFFFFF"
        p = os.path.join(tempfile.mkdtemp(), "a.png")
        VR.export_png(d, p, 0, 2.0)
        from PySide6.QtGui import QImage
        img = QImage(p)
        self.assertEqual((img.width(), img.height()), (800, 600))
        self.assertEqual(img.pixelColor(400, 300).name(), "#00ff00")
        self.assertEqual(img.pixelColor(20, 20).name(), "#ffffff")
        self.assertEqual(VR.hit_test(d, 150, 150, 1), r["id"])
        self.assertEqual(VR.hit_test(d, 50, 291, 2), ln["id"])
        self.assertIsNone(VR.hit_test(d, 50, 50, 1))
        img = VR.render_image(d, 0, 1.0, transparent=True)
        self.assertEqual(img.pixelColor(5, 5).alpha(), 0)

    def test_image_nodes_paint(self):
        from PySide6.QtGui import QImage
        src = os.path.join(tempfile.mkdtemp(), "i.png")
        q = QImage(4, 4, QImage.Format_RGB32)
        q.fill(QColor("#ff0000"))
        q.save(src)
        d = _doc(VM.image(src, 0, 0, 400, 300))
        self.assertEqual(VR.render_image(d).pixelColor(200, 150).name(), "#ff0000")
        out = VS.to_svg(d)
        self.assertIn("data:image/png;base64,", out)


class CanvasTest(unittest.TestCase):
    def setUp(self):
        self.c = VC.VectorCanvas()
        self.c.resize(800, 600)
        self.doc = _plain(VM.new_document(400, 300))
        self.h = VH.History()
        self.c.set_document(self.doc, self.h)
        self.c.zoom, self.c.pan = 1.0, [0.0, 0.0]

    def drag(self, a, b, mods=Qt.NoModifier):
        QTest.mousePress(self.c, Qt.LeftButton, mods, QPoint(*a))
        for k in range(1, 6):
            QTest.mouseMove(self.c, QPoint(a[0] + (b[0] - a[0]) * k // 5, a[1] + (b[1] - a[1]) * k // 5))
        QTest.mouseRelease(self.c, Qt.LeftButton, mods, QPoint(*b))

    def test_draw_move_scale_undo(self):
        self.c.set_tool("rect")
        self.drag((50, 50), (150, 100))
        kids = VM.layers(self.doc)[0]["children"]
        self.assertEqual(len(kids), 1)
        r = kids[0]
        self.assertTrue(_close((r["x"], r["y"], r["w"], r["h"]), (50, 50, 100, 50)))
        self.c.set_tool("select")
        self.drag((100, 75), (130, 95))
        self.assertTrue(_close(VG.world_bbox(self.doc, r["id"]), (80, 70, 180, 120), 1e-6))
        self.drag((180, 120), (230, 145))  # asa «se»
        self.assertTrue(_close(VG.world_bbox(self.doc, r["id"]), (80, 70, 230, 145), 1e-6))
        self.assertAlmostEqual(r["w"], 150)  # la escala quedó en la geometría
        self.assertTrue(VG.is_identity(r["transform"]) or abs(VG.decompose(r["transform"])["sx"] - 1) < 1e-9)
        self.assertEqual(len(self.h.undo_stack), 3)
        self.h.undo()
        self.h.undo()
        self.assertTrue(_close(VG.world_bbox(self.doc, r["id"]), (50, 50, 150, 100), 1e-6))

    def test_pen_and_nodes(self):
        self.c.set_tool("pen")
        QTest.mouseClick(self.c, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
        self.drag((100, 10), (120, 40))  # curva
        QTest.mouseClick(self.c, Qt.LeftButton, Qt.NoModifier, QPoint(100, 100))
        QTest.mouseClick(self.c, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))  # cerrar
        p = VM.layers(self.doc)[0]["children"][0]
        self.assertEqual(p["type"], "path")
        self.assertTrue(p["subs"][0]["closed"])
        self.assertEqual(len(p["subs"][0]["nodes"]), 3)
        self.assertEqual(p["subs"][0]["nodes"][1]["o"], [120.0, 40.0])
        self.c.set_tool("direct")
        self.c.set_selection([p["id"]], set())
        self.drag((100, 100), (100, 130))  # mover un nodo
        self.assertTrue(_close(p["subs"][0]["nodes"][2]["p"], (100, 130)))
        self.c.delete_selection()  # Supr con nodos elegidos quita los nodos, no el objeto
        self.assertEqual(len(p["subs"][0]["nodes"]), 2)

    def test_pencil_and_marquee(self):
        self.c.set_tool("pencil")
        QTest.mousePress(self.c, Qt.LeftButton, Qt.NoModifier, QPoint(20, 200))
        for x in range(20, 300, 4):
            QTest.mouseMove(self.c, QPoint(x, int(200 + 30 * math.sin(x / 25))))
        QTest.mouseRelease(self.c, Qt.LeftButton, Qt.NoModifier, QPoint(300, 200))
        p = VM.layers(self.doc)[0]["children"][0]
        self.assertEqual(p["type"], "path")
        self.assertLess(len(p["subs"][0]["nodes"]), 30)
        self.c.set_tool("select")
        self.c.set_selection([])
        self.drag((5, 150), (350, 260))
        self.assertEqual(self.c.sel, [p["id"]])



class TextTest(unittest.TestCase):
    def test_outline_bbox_align_and_bake(self):
        t = VM.text("Hola\nmundo", 100, 100, size=40)
        b = VG.node_bbox(t)
        self.assertLess(b[1], 100)  # las letras suben desde la línea base
        self.assertGreater(b[3], 100 + 40 * 1.2 - 15)  # la segunda línea está debajo
        self.assertAlmostEqual(b[0], 100, delta=6)
        c = dict(t, align="center")
        bc = VG.node_bbox(c)
        self.assertAlmostEqual((bc[0] + bc[2]) / 2, 100, delta=1.5)
        r = dict(t, align="right")
        self.assertAlmostEqual(VG.node_bbox(r)[2], 100, delta=6)
        wide = VG.node_bbox(dict(t, tracking=200))
        self.assertGreater(wide[2] - wide[0], b[2] - b[0] + 10)
        t["transform"] = VG.mul(VG.rotate(30), VG.scale(2))
        before = VG.node_bbox(t)
        t.update(VG.baked(t))
        self.assertAlmostEqual(t["size"], 80)
        self.assertTrue(_close(VG.node_bbox(t), before, 1e-6))

    def test_convert_to_outlines_keeps_shape_and_holes(self):
        t = VM.text("ob", 0, 100, size=100)
        before = VG.node_bbox(t)
        h = VH.History()
        with h.begin("c") as tx:
            VO.convert_to_path(tx, t)
        self.assertEqual(t["type"], "path")
        self.assertNotIn("family", t)
        self.assertTrue(_close(VG.node_bbox(t), before, 1e-6))
        self.assertGreaterEqual(len(t["subs"]), 4)  # o: 2 contornos, b: 2 contornos
        img = VR.render_image(_doc(t), None, 1.0)
        box = VG.node_bbox(t)
        # el centro de la «o» es un agujero
        o = VG.node_bbox({"type": "path", "subs": [t["subs"][0]], "transform": VM.IDENTITY})
        cx, cy = (o[0] + o[2]) / 2 - box[0], (o[1] + o[3]) / 2 - box[1]
        self.assertEqual(img.pixelColor(int(cx), int(cy)).alpha(), 0)

    def test_svg_round_trip_and_outlines(self):
        t = VM.text("Feliz\ncumpleaños & más", 50, 80, VM.style(fill="#AA0000"), family="Arial", size=30,
                    weight=700, italic=True, align="center", line_height=1.5, tracking=50)
        d = _doc(t)
        g, rep = VS.parse_svg(VS.to_svg(d))
        self.assertEqual(rep.texts, 1)
        t2 = g["children"][0]["children"][0]
        for k in ("text", "family", "size", "weight", "italic", "align", "line_height", "x", "y"):
            self.assertEqual(t2[k], t[k], k)
        self.assertAlmostEqual(t2["tracking"], 50, places=3)
        self.assertEqual(t2["style"]["fill"], "#AA0000")
        out = VS.to_svg(d, outline_text=True)
        self.assertNotIn("<text", out)
        self.assertIn("data-pf-text=", out)

    def test_import_tspans_from_other_apps(self):
        svg = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 200">
          <text transform="translate(20 40)" style="font-family:'Montserrat-Bold', Montserrat;font-size:24px;
                font-weight:700;fill:#123456"><tspan x="0" y="0">Primera</tspan><tspan x="0" y="30">Segunda</tspan></text>
          <text x="10" y="150" font-size="12">  suelto   con espacios </text>
        </svg>"""
        g, rep = VS.parse_svg(svg)
        a, b = g["children"]
        self.assertEqual(a["text"], "Primera\nSegunda")
        self.assertEqual(a["family"], "Montserrat-Bold")
        self.assertEqual(a["weight"], 700)
        self.assertEqual(a["style"]["fill"], "#123456")
        self.assertEqual(b["text"], "suelto con espacios")
        self.assertEqual((b["x"], b["y"], b["size"]), (10, 150, 12))


class BooleanTest(unittest.TestCase):
    def _run(self, op, *nodes):
        d = _doc(*nodes)
        h = VH.History()
        with h.begin(op) as tx:
            nid = VB.apply(tx, d, [n["id"] for n in nodes], op)
        return d, h, nid

    def test_unite_keeps_curves_accurate(self):
        a, b = VM.ellipse(0, 0, 50, 50), VM.ellipse(60, 0, 50, 50, VM.style(fill="#00FF00"))
        d, h, nid = self._run("unite", a, b)
        kids = VM.layers(d)[0]["children"]
        self.assertEqual(len(kids), 1)
        p = kids[0]
        self.assertEqual(p["style"]["fill"], "#00FF00")  # el de arriba
        self.assertTrue(_close(VG.world_bbox(d, nid), (-50, -50, 110, 50), 0.15))
        self.assertLess(len(p["subs"][0]["nodes"]), 24)  # curvas, no cientos de rectas
        for sub in p["subs"]:
            for seg in VG.segments(sub):
                for t in (0.25, 0.5, 0.75):
                    x, y = VG.cubic_point(seg, t)
                    r = min(math.hypot(x, y), math.hypot(x - 60, y))
                    self.assertAlmostEqual(r, 50, delta=0.25)
        h.undo()
        self.assertEqual([k["id"] for k in VM.layers(d)[0]["children"]], [a["id"], b["id"]])

    def test_minus_front_intersect_exclude(self):
        base = VM.rect(0, 0, 100, 100, st=VM.style(fill="#111111"))
        hole = VM.rect(25, 25, 50, 50, st=VM.style(fill="#222222"))
        d, _h, nid = self._run("minus_front", base, hole)
        p = VM.find(d, nid)[0]
        self.assertEqual(p["style"]["fill"], "#111111")
        self.assertEqual(sorted(len(s["nodes"]) for s in p["subs"]), [4, 4])  # rectas, sin nodos de más
        self.assertEqual(VR.hit_test(d, 50, 50, 0.5), None)  # el agujero
        self.assertEqual(VR.hit_test(d, 10, 10, 0.5), nid)
        d, _h, nid = self._run("intersect", VM.rect(0, 0, 100, 100), VM.rect(50, 50, 100, 100))
        self.assertTrue(_close(VG.world_bbox(d, nid), (50, 50, 100, 100), 0.05))
        d, _h, nid = self._run("intersect", VM.rect(0, 0, 10, 10), VM.rect(50, 50, 10, 10))
        self.assertIsNone(nid)
        self.assertEqual(VM.layers(d)[0]["children"], [])
        d, _h, nid = self._run("exclude", VM.rect(0, 0, 100, 100), VM.rect(50, 50, 100, 100))
        self.assertEqual(len(VM.find(d, nid)[0]["subs"]), 2)

    def test_boolean_with_text_and_groups(self):
        t = VM.text("O", 0, 100, size=100)
        r = VM.rect(-20, 0, 40, 200)
        g = VM.group([r])
        d, _h, nid = self._run("minus_front", t, g)
        self.assertEqual(VM.find(d, nid)[0]["type"], "path")

    def test_compound_and_release(self):
        a, b = VM.rect(0, 0, 100, 100), VM.ellipse(50, 50, 20, 20)
        d = _doc(a, b)
        h = VH.History()
        with h.begin("c") as tx:
            nid = VO.make_compound(tx, d, [a["id"], b["id"]])
        p = VM.find(d, nid)[0]
        self.assertEqual(len(p["subs"]), 2)
        self.assertEqual(p["style"]["fill_rule"], "evenodd")
        self.assertIsNone(VR.hit_test(d, 50, 50, 0.5))
        with h.begin("r") as tx:
            ids = VO.release_compound(tx, d, [nid])
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(VM.layers(d)[0]["children"]), 2)


class TextToolTest(unittest.TestCase):
    def test_click_type_and_finish(self):
        c = VC.VectorCanvas()
        c.resize(800, 600)
        c.show()
        doc = _plain(VM.new_document(400, 300))
        c.set_document(doc, VH.History())
        c.zoom, c.pan = 1.0, [0.0, 0.0]
        c.set_tool("text")
        QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, QPoint(50, 100))
        self.assertIsNotNone(c.editor)
        QTest.keyClicks(c.editor, "Hola")
        t = VM.layers(doc)[0]["children"][0]
        self.assertEqual(t["text"], "Hola")  # escribir sustituye el «Texto» de partida
        self.assertEqual(t["name"], "Hola")
        self.assertEqual((t["x"], t["y"]), (50, 100))
        QTest.keyClick(c.editor, Qt.Key_Escape)
        self.assertIsNone(c.editor)
        c.set_tool("text")
        QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, QPoint(300, 250))
        c.editor.selectAll()
        QTest.keyClick(c.editor, Qt.Key_Delete)
        c.finish_text_edit()  # un texto vacío no se queda
        self.assertEqual(len(VM.layers(doc)[0]["children"]), 1)
        c.close()



class GradientTest(unittest.TestCase):
    def test_paint_helpers(self):
        g = VP.linear([(1, "#000000"), (0, "#FFFFFF")])
        self.assertEqual([s["o"] for s in g["stops"]], [0, 1])  # ordenadas
        self.assertEqual(VP.color_at(g, 0.5), "#808080")
        g2, i = VP.add_stop(g, 0.25)
        self.assertEqual((len(g2["stops"]), i, g2["stops"][1]["c"]), (3, 1, "#BFBFBF"))
        self.assertEqual(len(g["stops"]), 2)  # el original no cambia
        self.assertEqual(len(VP.remove_stop(VP.remove_stop(g2, 1), 0)["stops"]), 2)  # nunca menos de dos
        self.assertEqual(VP.reversed_grad(g)["stops"][0]["c"], "#000000")
        a = VP.with_angle(g, 90, 200, 100)
        self.assertAlmostEqual(VP.angle(a, 200, 100), 90)
        self.assertAlmostEqual(a["x1"], 0.5)
        self.assertAlmostEqual(a["y1"], 0.0)
        self.assertAlmostEqual(a["y2"], 1.0)
        box = (10, 20, 210, 120)
        r = VP.radial([(0, "#FFFFFF"), (1, "#000000")])
        h = VP.handles(r, box)
        self.assertEqual(h["center"], (110, 70))
        r2 = VP.from_handles(r, box, center=(60, 70), radius_y=(60, 120))
        self.assertAlmostEqual(r2["cx"], 0.25)
        self.assertAlmostEqual(VP.ry_of(r2), 0.5)
        self.assertAlmostEqual(r2["fx"], 0.25)  # el foco va con el centro

    def test_render_linear_radial_and_stroke(self):
        r = VM.rect(0, 0, 200, 100, st=VM.style(fill=VP.linear([(0, "#FF0000"), (1, "#0000FF")])))
        d = _doc(r)
        d["artboards"][0].update(x=0, y=0, w=200, h=100)
        img = VR.render_image(d, 0, 1.0)
        self.assertGreater(img.pixelColor(3, 50).red(), 240)
        self.assertGreater(img.pixelColor(196, 50).blue(), 240)
        # radial circular en un objeto apaisado (ry): igual a la misma distancia en horizontal y vertical
        r["style"] = VM.style(fill=VP.radial([(0, "#FFFFFF"), (1, "#000000")], r=0.25, ry=0.5))
        img = VR.render_image(d, 0, 1.0)
        self.assertAlmostEqual(img.pixelColor(125, 50).red(), img.pixelColor(100, 25).red(), delta=8)
        # el degradado sigue al objeto al escalarlo (la escala pasa a la geometría)
        r["style"] = VM.style(fill=VP.linear([(0, "#FF0000"), (1, "#0000FF")]))
        r["transform"] = VG.scale(0.5)
        r.update(VG.baked(r))
        img = VR.render_image(d, 0, 1.0)
        self.assertGreater(img.pixelColor(97, 25).blue(), 230)
        # trazo con degradado
        ln = VM.line(0, 90, 200, 90, VM.style(fill=None, stroke=VP.linear([(0, "#00FF00"), (1, "#FF00FF")]),
                                             stroke_w=8))
        VM.layers(d)[0]["children"].append(ln)
        img = VR.render_image(d, 0, 1.0)
        self.assertGreater(img.pixelColor(3, 90).green(), 230)
        self.assertGreater(img.pixelColor(196, 90).red(), 230)

    def test_svg_round_trip_and_import(self):
        g = VP.radial([(0, "#FF000080"), (0.4, "#00FF00"), (1, "#0000FF")], 0.3, 0.4, 0.6, 0.2, 0.3, "reflect",
                      ry=0.9)
        r = VM.rect(10, 10, 200, 100, st=VM.style(fill=VP.linear([(0, "#FF0000"), (1, "#0000FF")], 0, 0, 1, 1),
                                                  stroke=g, stroke_w=4))
        out = VS.to_svg(_doc(r))
        self.assertIn("<defs>", out)
        self.assertIn("url(#", out)
        back = VS.parse_svg(out)[0]["children"][0]["children"][0]["style"]
        self.assertEqual(back["fill"], r["style"]["fill"])
        for k in ("cx", "cy", "r", "fx", "fy", "ry"):
            self.assertAlmostEqual(back["stroke"][k], g[k], places=4)
        self.assertEqual(back["stroke"]["stops"], g["stops"])
        self.assertEqual(back["stroke"]["spread"], "reflect")
        svg = b"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
             viewBox="0 0 400 200"><defs>
          <linearGradient id="a"><stop offset="0" stop-color="#fff"/>
            <stop offset="100%" style="stop-color:#000;stop-opacity:.5"/></linearGradient>
          <linearGradient id="b" xlink:href="#a" gradientUnits="userSpaceOnUse" x1="100" y1="0" x2="300" y2="0"/>
          <radialGradient id="c" xlink:href="#a" gradientUnits="userSpaceOnUse" cx="50" cy="150" r="25"
             gradientTransform="translate(10 0)"/></defs>
          <rect x="100" y="20" width="200" height="50" fill="url(#b)" fill-opacity="0.5"/>
          <circle cx="60" cy="150" r="50" style="fill:url(#c)"/></svg>"""
        a, c = VS.parse_svg(svg)[0]["children"]
        fa = a["style"]["fill"]
        self.assertEqual((fa["x1"], fa["x2"]), (0.0, 1.0))  # de 100 a 300 = toda la caja
        self.assertEqual([s["c"] for s in fa["stops"]], ["#FFFFFF80", "#00000040"])  # stop-opacity × fill-opacity
        fc = c["style"]["fill"]
        self.assertAlmostEqual(fc["cx"], 0.5)
        self.assertAlmostEqual(fc["r"], 0.25)
        self.assertEqual(VM.doc_colors(_doc(a))[:2], ["#FFFFFF80", "#00000040"])

    def test_gradient_tool_on_canvas(self):
        c = VC.VectorCanvas()
        c.resize(800, 600)
        c.show()
        doc = _plain(VM.new_document(400, 300))
        c.set_document(doc, VH.History())
        c.zoom, c.pan = 1.0, [0.0, 0.0]
        r = VM.rect(0, 0, 200, 100)
        VM.layers(doc)[0]["children"].append(r)
        c.touch()
        c.set_selection([r["id"]])
        c.set_tool("gradient")
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(0, 50))
        for x in (40, 120, 200):
            QTest.mouseMove(c, QPoint(x, 50))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(200, 50))
        g = r["style"]["fill"]
        self.assertTrue(VP.is_grad(g))
        self.assertAlmostEqual(g["x1"], 0.0)
        self.assertAlmostEqual(g["x2"], 1.0)
        self.assertEqual(g["stops"][0]["c"], "#F50D8A")  # sale del color que tenía
        # mover el punto final
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(200, 50))
        QTest.mouseMove(c, QPoint(150, 50))
        QTest.mouseMove(c, QPoint(100, 50))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(100, 50))
        self.assertAlmostEqual(r["style"]["fill"]["x2"], 0.5)
        c.history.undo()
        self.assertAlmostEqual(r["style"]["fill"]["x2"], 1.0)
        c.history.undo()
        self.assertEqual(r["style"]["fill"], "#F50D8A")
        c.close()



class SnapGuidesTest(unittest.TestCase):
    def _doc(self):
        d = VM.new_document(400, 300)
        d["artboards"][0].update(x=0, y=0)
        a = VM.rect(100, 100, 50, 50)
        p = VM.path([{"nodes": [VM.corner(10, 200), VM.corner(60, 250)], "closed": False}], VM.style())
        VM.layers(d)[0]["children"] += [a, p]
        d["guides"] = [VM.guide("x", 333), VM.guide("y", 77)]
        return d, a, p

    def test_snap_point_lines_grid(self):
        d, a, p = self._doc()
        t = VSN.targets(d)
        self.assertEqual(VSN.snap_point(t, 61, 248, 4)[:2], (60.0, 250.0))  # nodo de un trazado
        x, y, lines, mark = VSN.snap_point(t, 150.5, 99, 4)
        self.assertEqual((x, y), (150.0, 100.0))  # esquina de la caja del rectángulo
        x, y, lines, _ = VSN.snap_point(t, 331, 222, 4)
        self.assertEqual((x, y), (333, 222))  # guía vertical
        self.assertIn(("x", 333), lines)
        # un nodo que se mueve no se pega a sí mismo (al mover nodos no cuentan las cajas: el lienzo usa boxes=False)
        tn = VSN.targets(d, boxes=False)
        self.assertEqual(VSN.snap_point(tn, 61, 248, 4, frozenset({(p["id"], 0, 1)}))[:2], (61, 248))
        d["view"]["snap_grid"] = True
        d["view"]["snap_points"] = False
        t = VSN.targets(d)
        self.assertEqual(VSN.snap_point(t, 23.7, 196.2, 2)[:2], (20.0, 200.0))
        d["view"]["guides"] = False  # guías ocultas: no pegan
        self.assertNotIn(333, VSN.targets(d).xs)
        d["view"]["snap"] = False
        self.assertEqual(VSN.snap_point(VSN.targets(d), 61, 248, 4)[:2], (61, 248))

    def test_snap_delta_box_and_grab(self):
        d, a, p = self._doc()
        t = VSN.targets(d, [a["id"]])
        box = (100, 100, 150, 150)
        dx, dy, lines, _ = VSN.snap_delta(t, box, 181, 0.5, 4)  # borde derecho a la guía x=333
        self.assertEqual((dx, dy), (183, 0))
        dx, dy, _, mark = VSN.snap_delta(t, box, -88, 101, 4, grab=(150, 150))  # esquina al nodo (60, 250)
        self.assertEqual((dx, dy, mark), (-90, 100, (60.0, 250.0)))
        self.assertTrue(all(k is None or k[0] != a["id"] for k in t.keys))  # lo que se mueve no cuenta

    def test_ruler_steps(self):
        for z in (0.01, 0.2, 1, 3.3, 17, 250):
            step, parts = VSN.ruler_steps(z)
            self.assertGreaterEqual(step * z, 63.9)
            self.assertLess(step * z, 64 * 2.6)
            self.assertGreaterEqual(step / parts * z, 5 if parts > 1 else 0)
        self.assertEqual(VSN.fmt(-0.0, 1), "0")
        self.assertEqual(VSN.fmt(2.5, 0.5), "2.5")

    def test_guides_from_ruler_move_delete_undo(self):
        c = VC.VectorCanvas()
        c.resize(800, 600)
        c.show()
        doc = VM.new_document(400, 300)
        doc["view"]["snap"] = False
        h = VH.History()
        c.set_document(doc, h)
        c.zoom, c.pan = 1.0, [0.0, 0.0]
        doc["artboards"][0].update(x=0, y=0)
        # de la regla de arriba sale una guía horizontal
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(300, 10))
        for y in (40, 90, 120):
            QTest.mouseMove(c, QPoint(300, y))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(300, 120))
        self.assertEqual([(g["axis"], g["pos"]) for g in doc["guides"]], [("y", 120.0)])
        # de la izquierda, una vertical; se mueve con la selección y se quita soltándola en la regla
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(8, 300))
        QTest.mouseMove(c, QPoint(100, 300))
        QTest.mouseMove(c, QPoint(250, 300))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(250, 300))
        self.assertEqual(doc["guides"][1]["pos"], 250.0)
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(251, 400))
        QTest.mouseMove(c, QPoint(200, 400))
        QTest.mouseMove(c, QPoint(180, 400))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(180, 400))
        self.assertEqual(doc["guides"][1]["pos"], 180.0)
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(180, 400))
        QTest.mouseMove(c, QPoint(60, 400))
        QTest.mouseMove(c, QPoint(10, 400))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(10, 400))
        self.assertEqual(len(doc["guides"]), 1)
        h.undo()
        self.assertEqual(doc["guides"][1]["pos"], 180.0)
        h.undo()
        h.undo()
        self.assertEqual(len(doc["guides"]), 1)
        c.guides_from_selection()  # sin nada elegido: bordes y centro de la mesa
        self.assertEqual(len(doc["guides"]), 7)
        c.close()

    def test_snap_while_drawing(self):
        c = VC.VectorCanvas()
        c.resize(800, 600)
        c.show()
        doc = VM.new_document(400, 300)
        doc["view"]["rulers"] = False
        doc["guides"] = [VM.guide("x", 200)]
        c.set_document(doc, VH.History())
        c.zoom, c.pan = 1.0, [0.0, 0.0]
        doc["artboards"][0].update(x=0, y=0)
        c.set_tool("rect")
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(52, 48))
        for x in (100, 150, 197):
            QTest.mouseMove(c, QPoint(x, 120))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(197, 120))
        r = VM.layers(doc)[0]["children"][0]
        self.assertTrue(_close(VG.world_bbox(doc, r["id"]), (52, 48, 200, 120), 1e-6))  # a la guía
        c.close()


class LayerOrderTest(unittest.TestCase):
    def test_move_into_keeps_world_position(self):
        d = VM.new_document()
        lay1 = VM.layers(d)[0]
        lay2 = VM.group(name="Capa 2", layer=True)
        d["root"]["children"].append(lay2)
        a, b = VM.rect(0, 0, 10, 10), VM.rect(20, 0, 10, 10)
        g = VM.group([b], name="G")
        g["transform"] = VG.translate(100, 50)
        lay1["children"] += [a, g]
        h = VH.History()
        before = VG.world_bbox(d, a["id"])
        with h.begin("m") as tx:
            moved = VO.move_into(tx, d, [a["id"]], g["id"], 1)
        self.assertEqual(moved, [a["id"]])
        self.assertEqual([x["id"] for x in g["children"]], [b["id"], a["id"]])  # delante de b
        self.assertTrue(_close(VG.world_bbox(d, a["id"]), before, 1e-9))
        with h.begin("m") as tx:  # un grupo no entra en sí mismo; una capa no va dentro de un grupo
            self.assertEqual(VO.move_into(tx, d, [g["id"]], g["id"], 0), [])
            self.assertEqual(VO.move_into(tx, d, [lay2["id"]], g["id"], 0), [])
            self.assertEqual(VO.move_into(tx, d, [a["id"]], "root", 0), [])
        with h.begin("m") as tx:  # capas: orden entre ellas
            VO.move_into(tx, d, [lay2["id"]], "root", 0)
        self.assertEqual([x["id"] for x in VM.layers(d)], [lay2["id"], lay1["id"]])
        with h.begin("m") as tx:  # mismo padre, hacia delante: el índice cuenta sin el que se mueve
            VO.move_into(tx, d, [b["id"]], g["id"], 2)
        self.assertEqual([x["id"] for x in g["children"]], [a["id"], b["id"]])
        h.undo()
        h.undo()
        h.undo()
        self.assertEqual([x["id"] for x in lay1["children"]], [a["id"], g["id"]])
        self.assertEqual([x["id"] for x in g["children"]], [b["id"]])

    def test_tree_drop_targets(self):
        import vector
        v = vector.VectorView(tempfile.mkdtemp())
        lay = VM.layers(v.doc)[0]
        a, b = VM.rect(0, 0, 10, 10, name="A"), VM.rect(20, 0, 10, 10, name="B")
        g = VM.group([VM.rect(40, 0, 5, 5)], name="G")
        v.canvas.do("x", lambda tx: [VO.add_node(tx, v.doc, n, lay["id"]) for n in (a, b, g)])
        v._rebuild_tree()
        items = {it.data(0, Qt.UserRole): it for it in v._tree_items()}
        t = v.tree
        t.clearSelection()
        items[a["id"]].setSelected(True)
        self.assertEqual(t.drop_target(items[b["id"]], QTreeWidget.AboveItem), (lay["id"], 2))
        self.assertEqual(t.drop_target(items[b["id"]], QTreeWidget.BelowItem), (lay["id"], 1))
        self.assertEqual(t.drop_target(items[g["id"]], QTreeWidget.OnItem), (g["id"], 1))
        self.assertEqual(t.drop_target(items[lay["id"]], QTreeWidget.AboveItem), (lay["id"], 3))
        v.move_layers([a["id"]], g["id"], 1)
        self.assertEqual(VM.find(v.doc, a["id"])[1]["id"], g["id"])
        v.shutdown()


class StudioUITest(unittest.TestCase):
    """Ventana al estilo de Affinity: modos, paneles, barra de contexto, color, muestras, historial, exportar."""

    def setUp(self):
        import vector
        self.cfg = tempfile.mkdtemp()
        self.v = vector.VectorView(self.cfg)
        self.v.resize(1400, 860)
        self.v.show()
        QApplication.processEvents()
        lay = VM.layers(self.v.doc)[0]
        self.r = VM.rect(10, 10, 100, 60, st=VM.style(fill="#F50D8A"))
        self.v.canvas.do("x", lambda tx: VO.add_node(tx, self.v.doc, self.r, lay["id"]))

    def tearDown(self):
        self.v.shutdown()
        self.v.close()

    def test_export_names(self):
        import vector_studio as VST
        d = VM.new_document(100, 100, "Cartel")
        d["artboards"].append(VM.artboard(200, 0, 50, 50, "Story"))
        names = VST.export_names(d, {"boards": [0, 1], "png": True, "svg": True, "scales": [1.0, 2.0, 0.5]})
        self.assertEqual([n for n, *_ in names][:4],
                         ["Cartel - Mesa de trabajo 1.png", "Cartel - Mesa de trabajo 1@2x.png",
                          "Cartel - Mesa de trabajo 1@0,5x.png", "Cartel - Mesa de trabajo 1.svg"])
        self.assertEqual(len(names), 8)

    def test_personas_tools_panels_and_saved_layout(self):
        import vector
        import vector_studio as VST
        v = self.v
        self.assertEqual(v.persona, "vector")
        self.assertTrue(v.host.docks["color"].isVisible())
        self.assertFalse(v.host.docks["export"].isVisible())
        v.canvas.set_tool("artboard")
        v.set_persona("brush")
        self.assertEqual(v.canvas.tool, "select")  # la mesa no está en Pincel
        self.assertFalse(v.tool_btn["artboard"].isVisible())
        self.assertTrue(v.tool_btn["pencil"].isVisible())
        shapes = v.tool_btn["rect"]  # el grupo de formas solo deja la línea
        self.assertEqual(shapes.current, "line")
        self.assertEqual([a.isVisible() for a in shapes.menu().actions()], [False, False, False, True])
        v.set_persona("export")
        self.assertTrue(v.host.docks["export"].isVisible())
        self.assertFalse(v.host.docks["color"].isVisible())
        v.set_persona("vector")
        self.assertFalse(v.host.docks["export"].isVisible())
        self.assertTrue(v.host.docks["color"].isVisible())
        v.set_persona("brush")
        v.shutdown()
        st = VST.load_ui_state(os.path.join(self.cfg, "vector_interfaz.json"))
        self.assertEqual(st["persona"], "brush")
        self.assertIn("vector", st["layouts"])
        v2 = vector.VectorView(self.cfg)  # se abre en el último modo
        self.assertEqual(v2.persona, "brush")
        v2.shutdown()

    def test_tool_groups_and_context_bar(self):
        v = self.v
        ctx = v.ctx.groups
        v.canvas.set_tool("ellipse")
        QApplication.processEvents()
        self.assertEqual(v.tool_btn["rect"].current, "ellipse")
        self.assertTrue(v.tool_btn["rect"].isChecked())
        self.assertTrue(ctx["style"].isVisibleTo(v.ctx))
        v.canvas.set_tool("polygon")
        self.assertTrue(ctx["shape"].isVisibleTo(v.ctx) and v.w_sides.isVisibleTo(v.ctx))
        v.canvas.set_tool("text")
        self.assertTrue(ctx["text"].isVisibleTo(v.ctx))
        v.canvas.set_tool("artboard")
        self.assertTrue(ctx["artboard"].isVisibleTo(v.ctx))
        self.assertFalse(ctx["style"].isVisibleTo(v.ctx))
        v.canvas.set_tool("pencil")
        self.assertTrue(ctx["pencil"].isVisibleTo(v.ctx))
        v.c_smooth.setValue(8)
        self.assertEqual(v.canvas.pencil_smooth, 2.0)
        v.canvas.set_tool("rect")
        v.f_rx.setValue(12)  # sin nada elegido: para los rectángulos nuevos
        self.assertEqual(v.canvas.rect_radius, 12.0)
        v.canvas.set_tool("select")
        v.canvas.set_selection([self.r["id"]])
        self.assertTrue(ctx["shape"].isVisibleTo(v.ctx) and v.w_rx.isVisibleTo(v.ctx))
        self.assertEqual(v.ctx.title.text(), "Rectángulo")
        v.c_sw.setValue(3.5)  # el grosor de la barra de contexto y el del panel Trazo van juntos
        self.assertEqual(v.f_sw.value(), 3.5)
        self.assertEqual(self.r["style"]["stroke_w"], 3.5)

    def test_color_panel_swatches_and_history(self):
        v = self.v
        v.canvas.set_selection([self.r["id"]])
        cp = v.color_panel
        self.assertEqual(cp.target, "fill")
        n0 = len(v.history.undo_stack)
        cp._hue(0.33, False)  # arrastrar el tono: un solo paso en el historial
        cp._hue(0.40, False)
        cp._sv(0.8, 0.7, True)
        self.assertEqual(len(v.history.undo_stack), n0 + 1)
        fill = self.r["style"]["fill"]
        r, g, b, _a = VP.rgba(fill)
        self.assertGreater(g, r)
        cp.hex.setText("00ff00")
        cp._hex_typed()
        self.assertEqual(self.r["style"]["fill"], "#00FF00")
        cp._target("stroke")
        cp.hex.setText("#112233")
        cp._hex_typed()
        self.assertEqual(self.r["style"]["stroke"], "#112233")
        self.assertGreater(self.r["style"]["stroke_w"], 0)  # un trazo nuevo no se queda en 0
        # muestras: guardar el color actual, usarla y quitarla
        v._add_swatch()
        self.assertEqual(v.doc["swatches"], ["#112233"])
        cp._target("fill")
        v.swatch_panel.picked.emit("#ABCDEF")
        self.assertEqual(self.r["style"]["fill"], "#ABCDEF")
        v._remove_swatch("#112233")
        self.assertEqual(v.doc["swatches"], [])
        # historial: volver a un paso anterior y otra vez adelante
        total = len(v.history.undo_stack)
        v.history_panel.refresh(v.history)
        self.assertEqual(v.history_panel.count(), total + 1)
        v._history_jump(n0)
        self.assertEqual(self.r["style"]["fill"], "#F50D8A")
        v._history_jump(total)
        self.assertEqual(v.doc["swatches"], [])
        self.assertEqual(self.r["style"]["fill"], "#ABCDEF")

    def test_export_persona_batch(self):
        v = self.v
        v.set_persona("export")
        out = tempfile.mkdtemp()
        p = v.export_panel
        p.folder.setText(out)
        p.f_svg.setChecked(True)
        p.scales[2.0].setChecked(True)
        self.assertEqual(p.count(), 3)
        done = v.export_batch(p.options())
        self.assertEqual(len(done), 3)
        self.assertEqual(sorted(os.listdir(out)), sorted(os.path.basename(x) for x in done))
        from PySide6.QtGui import QImage
        big = [x for x in done if "@2x" in x][0]
        a = v.doc["artboards"][0]
        self.assertEqual(QImage(big).width(), round(a["w"] * 2))

    def test_navigator_moves_view(self):
        v = self.v
        v.host.docks["nav"].show()
        v.host.docks["nav"].raise_()
        QApplication.processEvents()
        nv = v.nav_panel.view
        nv.rebuild()
        self.assertIsNotNone(nv._map)
        s, dx, dy, _ = nv._map
        from PySide6.QtCore import QPointF
        nv._center_at(QPointF(55 * s + dx, 35 * s + dy))  # centro del rectángulo
        c = v.canvas
        cx, cy = c.to_world(c.width() / 2, c.height() / 2)
        self.assertAlmostEqual(cx, 55, delta=0.5)
        self.assertAlmostEqual(cy, 35, delta=0.5)


class BrushEngineTest(unittest.TestCase):
    """Pincel vectorial: grosor con presión, afilado, plumilla, estabilizador y el nodo «brush» en todo el motor."""

    def setUp(self):
        import vector_brush
        self.B = vector_brush

    def _height(self, pts, size, prm):
        poly = self.B.outline(pts, size, prm)[0]
        return float(poly[:, 1].max() - poly[:, 1].min())

    def test_pressure_taper_and_nib(self):
        B = self.B
        line = lambda p: [[x, 0.0, p] for x in range(0, 101, 10)]  # noqa: E731
        prm = dict(B.PRESETS["gpen"], taper_s=0, taper_e=0, velocity=0)
        self.assertGreater(self._height(line(1.0), 10, prm), self._height(line(0.2), 10, prm) * 2)
        self.assertAlmostEqual(self._height(line(1.0), 10, prm), 10, delta=0.6)
        marker = B.PRESETS["marker"]  # rotulador: sin presión, siempre el grosor entero
        self.assertAlmostEqual(self._height(line(0.1), 6, marker), 6, delta=0.4)
        # afilado: el principio es mucho más fino que el centro
        c = B.centerline(line(1.0), 2.0)
        r = B.radii(c, 10, B.params_of(dict(prm, taper_s=0.3)))
        self.assertLess(r[0], r[len(r) // 2] * 0.2)
        # plumilla: fina en la dirección del canto (40°), gruesa a 90° de él
        cal = B.params_of(B.PRESETS["calli"])
        along = B.radii(np.array([[0, 0, 1], [math.cos(math.radians(40)), math.sin(math.radians(40)), 1]]) * 50,
                        14, cal)
        across = B.radii(np.array([[0, 0, 1], [math.cos(math.radians(130)), math.sin(math.radians(130)), 1]]) * 50,
                         14, cal)
        self.assertLess(along.mean(), across.mean() * 0.3)
        # un solo punto = una gota redonda
        dot = B.outline([[5, 5, 1]], 8, prm)[0]
        self.assertAlmostEqual(float(dot[:, 0].max() - dot[:, 0].min()), 8, delta=0.3)

    def test_stabilizer_and_simplify(self):
        B = self.B
        rng = np.random.default_rng(3)
        raw = [(x, float(rng.normal(0, 3)), 1.0) for x in range(200)]
        st = B.Stabilizer(6)
        out = [st.add(*q) for q in raw] + st.finish()
        self.assertLess(np.std([q[1] for q in out]), np.std([q[1] for q in raw]) * 0.5)
        self.assertEqual(out[-1][0], 199)  # termina en el último punto real
        pts = B.simplify([[x, 0.0, 1.0] for x in range(100)], 0.5)
        self.assertEqual(pts, [[0.0, 0.0, 1.0], [99.0, 0.0, 1.0]])
        kept = B.simplify([[x, 0.0, 0.2 if x < 50 else 1.0] for x in range(100)], 0.5)
        self.assertGreater(len(kept), 2)  # el salto de presión se conserva
        self.assertLess(B.velocity_pressure(1.0, 5.0, 0.5), 0.6)
        self.assertEqual(B.velocity_pressure(0.7, 5.0, 0.0), 0.7)

    def test_brush_node_everywhere(self):
        B = self.B
        d = VM.new_document(400, 200)
        lay = VM.layers(d)[0]
        n = VM.brush_stroke(B.sample_points(380, 180), 14, B.node_brush(B.PRESETS["ink"]), "#202020")
        lay["children"].append(n)
        VM.normalize(d)
        x0, y0, x1, y1 = VG.world_bbox(d, n["id"])
        self.assertTrue(0 < x0 < 12 and 370 < x1 < 380)
        mid = n["pts"][20]
        self.assertEqual(VR.hit_test(d, mid[0], mid[1], 1.0), n["id"])
        # SVG: se ve como su contorno y vuelve como trazo de pincel con su línea central
        svg = VS.to_svg(d)
        self.assertIn('data-pf-type="brush"', svg)
        g, _rep = VS.parse_svg(svg)
        back = [x for x, _, _ in VM.walk(g) if x.get("type") == "brush"]
        self.assertEqual(len(back), 1)
        self.assertEqual(back[0]["size"], 14)
        self.assertEqual(back[0]["brush"]["name"], "Pincel de tinta")
        self.assertEqual(len(back[0]["pts"]), len(n["pts"]))
        self.assertEqual(back[0]["style"]["fill"].upper(), "#202020")
        # escalar: la línea central absorbe la matriz y el grosor crece igual
        h = VH.History()
        tx = h.begin("s")
        VO.transform_world(tx, d, [n["id"]], VG.scale(2, 2), {n["id"]: list(n["transform"])}, bake=True)
        tx.commit()
        self.assertEqual(n["size"], 28)
        self.assertTrue(VG.is_identity(n["transform"]))
        # a trazado: un relleno con la forma del trazo
        p = VG.to_path(n)
        self.assertEqual(p["type"], "path")
        self.assertNotIn("pts", p)
        self.assertTrue(p["subs"] and p["subs"][0]["closed"])
        # cambiar el pincel y el grosor de un trazo ya pintado (se deshace)
        tx = h.begin("b")
        k = VO.set_brush(tx, d, [n["id"]], B.node_brush(B.PRESETS["marker"]), size=5.0, opacity=0.5)
        tx.commit()
        self.assertEqual((k, n["size"], n["opacity"], n["brush"]["name"]), (1, 5.0, 0.5, "Rotulador"))
        h.undo()
        self.assertEqual((n["size"], n["brush"]["name"]), (28, "Pincel de tinta"))


class BrushToolTest(unittest.TestCase):
    """Herramienta Pincel en la ventana: ratón, tableta, panel Pinceles y barra de contexto."""

    def setUp(self):
        import vector
        self.cfg = tempfile.mkdtemp()
        self.v = vector.VectorView(self.cfg)
        self.v.resize(1400, 860)
        self.v.show()
        QApplication.processEvents()
        _plain(self.v.doc)
        self.c = self.v.canvas

    def tearDown(self):
        self.v.shutdown()
        self.v.close()

    def strokes(self):
        return [n for n, _, _ in VM.walk(self.v.doc["root"]) if n.get("type") == "brush"]

    def test_mouse_and_tablet(self):
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QPointingDevice, QTabletEvent
        v, c = self.v, self.c
        v.set_persona("brush")
        c.set_tool("brush")
        QApplication.processEvents()
        self.assertTrue(v.host.docks["brushes"].isVisible())
        self.assertTrue(v.b_size.isVisible())
        x0, y0 = c.to_screen(100, 300)
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(int(x0), int(y0)))
        for k in range(1, 30):
            QTest.mouseMove(c, QPoint(int(x0 + k * 10), int(y0 + math.sin(k / 5) * 40)))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(int(x0 + 290), int(y0)))
        s = self.strokes()
        self.assertEqual(len(s), 1)
        self.assertEqual(s[0]["brush"]["name"], "Pluma G")
        self.assertEqual(s[0]["style"]["fill"], c.current_style["fill"])
        # tableta: la presión llega a los puntos
        v._brush_preset("ink")
        dev = QPointingDevice.primaryPointingDevice()

        def tab(t, x, y, p, btns=Qt.LeftButton):
            pos = QPointF(x, y)
            QApplication.sendEvent(c, QTabletEvent(t, dev, pos, c.mapToGlobal(pos), p, 0, 0, 0, 0, 0,
                                                   Qt.NoModifier, Qt.LeftButton, btns))
        x0, y0 = c.to_screen(100, 500)
        tab(QEvent.TabletPress, x0, y0, 0.05)
        for k in range(1, 50):
            tab(QEvent.TabletMove, x0 + k * 6, y0, math.sin(k / 50 * math.pi))
        tab(QEvent.TabletRelease, x0 + 300, y0, 0.0, Qt.NoButton)
        s = self.strokes()
        self.assertEqual(len(s), 2)
        ps = [p for *_, p in s[1]["pts"]]
        self.assertLess(min(ps), 0.2)
        self.assertGreater(max(ps), 0.4)
        self.assertEqual(s[1]["brush"]["name"], "Pincel de tinta")
        # deshacer quita el trazo entero de una vez
        c.history.undo()
        self.assertEqual(len(self.strokes()), 1)

    def test_panel_context_and_selection(self):
        import vector
        v, c = self.v, self.c
        c.set_tool("brush")
        lay = VM.layers(v.doc)[0]
        n = VM.brush_stroke([[0, 0, 1], [100, 50, 1]], 8, {"name": "x"})
        c.do("x", lambda tx: VO.add_node(tx, v.doc, n, lay["id"]))
        # el panel cambia el pincel activo y la barra de contexto lo enseña
        v.brush_panel.list.setCurrentRow(list(self.B().PRESETS).index("calli"))
        self.assertEqual(c.brush["key"], "calli")
        self.assertEqual(v.b_preset.currentData(), "calli")
        self.assertEqual(c.brush["angle"], 40.0)
        v.b_size.setValue(33)
        self.assertEqual(c.brush["size"], 33)
        self.assertEqual(n["size"], 8)  # sin elegirlo, el trazo no cambia
        # [ y ] cambian el tamaño mientras pintas
        c.setFocus()
        QTest.keyClick(c, Qt.Key_BracketRight)
        self.assertAlmostEqual(c.brush["size"], 33 * 1.15, delta=0.06)
        self.assertAlmostEqual(v.b_size.value(), c.brush["size"], delta=0.01)
        # con el trazo elegido, el grosor y el pincel se le aplican
        c.set_tool("select")
        c.set_selection([n["id"]])
        QApplication.processEvents()
        self.assertAlmostEqual(v.b_size.value(), 8)
        v.b_size.setValue(12)
        self.assertEqual(n["size"], 12)
        v._brush_preset("marker")
        self.assertEqual(n["brush"]["name"], "Rotulador")
        # el pincel se recuerda en la configuración de la interfaz
        v.shutdown()
        v2 = vector.VectorView(self.cfg)
        self.assertEqual(v2.canvas.brush["key"], "marker")
        v2.shutdown()

    def B(self):
        import vector_brush
        return vector_brush

    def test_old_layout_is_ignored(self):
        h = self.v.host
        self.assertFalse(h.restore("AAAA"))  # distribución de antes de los pinceles: se usa la de fábrica
        self.assertTrue(h.restore(h.state()))


class RetouchTest(unittest.TestCase):
    """Retoque de líneas: borrador de zona, de línea entera y hasta el cruce; corregir grosor; simplificar."""

    def setUp(self):
        import vector_brush
        import vector_retouch
        self.B, self.R = vector_brush, vector_retouch
        self.d = VM.new_document(400, 400)
        self.lay = VM.layers(self.d)[0]
        self.h = VH.History()

    def add(self, *ns):
        self.lay["children"].extend(ns)
        VM.normalize(self.d)
        return ns

    def run_tx(self, fn, *a):
        tx = self.h.begin("t")
        out = fn(tx, self.d, *a)
        tx.commit()
        return out

    def of(self, t):
        return [n for n in self.lay["children"] if n["type"] == t]

    def test_erase_area_splits_and_undoes(self):
        b, = self.add(VM.brush_stroke([[0, 100, 1], [200, 100, 1], [400, 100, 1]], 10,
                                      self.B.node_brush(self.B.PRESETS["gpen"])))
        self.assertEqual(self.run_tx(self.R.erase_circle, 100, 100, 10), 1)
        pcs = self.of("brush")
        self.assertEqual(len(pcs), 2)
        ends = sorted((round(p["pts"][0][0]), round(p["pts"][-1][0])) for p in pcs)
        self.assertEqual(ends[0][0], 0)
        self.assertAlmostEqual(ends[0][1], 100 - 12.5, delta=1)  # radio + medio grosor / 2
        self.assertAlmostEqual(ends[1][0], 100 + 12.5, delta=1)
        self.assertEqual(ends[1][1], 400)
        self.assertEqual(pcs[0]["style"], b["style"])
        self.assertNotEqual(pcs[0]["id"], b["id"])
        self.h.undo()
        self.assertEqual(self.lay["children"], [b])
        # lo que no toca, no cambia (ni se registra)
        self.assertEqual(self.run_tx(self.R.erase_circle, 100, 300, 10), 0)
        self.assertEqual(self.lay["children"], [b])

    def test_paths_keep_exact_curves_and_filled_shapes_are_safe(self):
        curve = VM.path(VG.fit_curve([(x, 200 + 50 * math.sin(x / 40)) for x in range(0, 400, 5)], 0.5),
                        VM.style(fill=None, stroke="#000000", stroke_w=2))
        sq = VM.path([{"nodes": [VM.corner(50, 250), VM.corner(150, 250), VM.corner(150, 350),
                                 VM.corner(50, 350)], "closed": True}], VM.style(fill=None, stroke="#000000"))
        filled = VM.rect(250, 250, 100, 100, st=VM.style(fill="#FF0000"))
        self.add(curve, sq, filled)
        x = 200
        y = 200 + 50 * math.sin(x / 40)
        self.run_tx(self.R.erase_circle, x, y, 6)
        parts = [n for n in self.of("path") if n is not sq and len(n["subs"][0]["nodes"]) and n["subs"][0]["nodes"]
                 [0]["p"][1] > 140 and not n["subs"][0]["closed"] and n["subs"][0]["nodes"][0]["p"][0] < 300]
        self.assertGreaterEqual(len([n for n in self.of("path") if n.get("subs") and
                                     n["subs"][0]["nodes"][0]["p"][0] < 1]), 1)
        # los trozos siguen la curva de antes (puntos de la curva nueva sobre la original)
        for n in parts:
            for seg in VG.segments(n["subs"][0]):
                px, py = VG.cubic_point(seg, 0.5)
                self.assertAlmostEqual(py, 200 + 50 * math.sin(px / 40), delta=1.0)
        # un cuadrado sin relleno se abre por donde se borra
        self.run_tx(self.R.erase_circle, 100, 250, 8)
        opened = [n for n in self.of("path") if len(n["subs"][0]["nodes"]) == 6]
        self.assertEqual(len(opened), 1)
        self.assertFalse(opened[0]["subs"][0]["closed"])
        # una forma rellena no se toca
        self.assertEqual(self.run_tx(self.R.erase_circle, 300, 340, 10), 0)
        self.assertIn(filled, self.lay["children"])

    def test_erase_to_cross_and_whole_line(self):
        h1 = VM.brush_stroke([[0, 100, 1], [400, 100, 1]], 6, self.B.node_brush(self.B.PRESETS["marker"]))
        h2 = VM.brush_stroke([[0, 300, 1], [400, 300, 1]], 6, self.B.node_brush(self.B.PRESETS["marker"]))
        v = VM.line(200, 0, 200, 400)
        self.add(h1, h2, v)
        # clic en el sobrante de arriba de la vertical: se va hasta el primer cruce
        self.assertTrue(self.run_tx(self.R.erase_to_cross, 200, 40, 3))
        ln, = self.of("line")
        self.assertAlmostEqual(min(ln["y1"], ln["y2"]), 100, delta=0.5)
        self.assertAlmostEqual(max(ln["y1"], ln["y2"]), 400, delta=0.5)
        # clic entre los dos cruces: solo ese tramo
        self.run_tx(self.R.erase_to_cross, 200, 200, 3)
        spans = sorted((round(min(n["y1"], n["y2"])), round(max(n["y1"], n["y2"]))) for n in self.of("line"))
        self.assertEqual(spans, [(300, 400)])
        # en un trazo de pincel: del extremo hasta el cruce con lo que queda de la vertical
        self.run_tx(self.R.erase_to_cross, 380, 300, 3)
        b = [n for n in self.of("brush") if abs(n["pts"][0][1] - 300) < 1]
        self.assertEqual(len(b), 1)
        self.assertAlmostEqual(max(p[0] for p in b[0]["pts"]), 200, delta=0.6)
        # línea entera: todo lo que toca desaparece
        self.assertEqual(self.run_tx(self.R.erase_lines, 100, 100, 4), 1)
        self.assertNotIn(h1, self.lay["children"])

    def test_width_and_simplify(self):
        R, B = self.R, self.B
        n = VM.brush_stroke([[0, 0, 1], [100, 0, 1], [200, 0, 1]], 10, B.node_brush(B.PRESETS["marker"]))
        # presión plana con margen: misma forma, pero se puede engordar por encima del máximo
        b, pts, size = R.flat_pressure(dict(n, pts=R.densify(n)))
        self.assertEqual((b["min"], size), (0.0, 20.0))
        before = B.outline(pts, size, b)[0]
        self.assertAlmostEqual(float(before[:, 1].max() - before[:, 1].min()), 10, delta=0.6)
        for _ in range(6):
            R.adjust_width(pts, VM.IDENTITY, 100, 0, 30, 0.6)
        pts2, size2 = R.fit_size(pts, size, b)
        out = B.outline(pts2, size2, b)[0]
        self.assertGreater(float(out[:, 1].max() - out[:, 1].min()), 14)  # en el centro, más gordo
        self.assertAlmostEqual(max(p for *_, p in pts2), 1.0)
        ends = [p for x, _y, p in pts2 if x < 20]
        self.assertLess(max(ends), 0.75)  # lejos del retoque, igual que antes
        # adelgazar no pasa de cero
        R.adjust_width(pts, VM.IDENTITY, 100, 0, 30, -1.0)
        self.assertTrue(all(p >= 0 for *_, p in pts))
        # simplificar: menos nodos, misma forma
        wav = VM.path(VG.fit_curve([(x, 50 * math.sin(x / 30)) for x in range(0, 400, 2)], 0.05),
                      VM.style(fill=None, stroke="#000000"))
        vals = R.simplify_values(wav, 1.0)
        self.assertLess(len(vals["subs"][0]["nodes"]), len(wav["subs"][0]["nodes"]))
        for seg in VG.segments(vals["subs"][0]):
            px, py = VG.cubic_point(seg, 0.5)
            self.assertAlmostEqual(py, 50 * math.sin(px / 30), delta=1.5)
        sq = VM.path([{"nodes": [VM.corner(0, 0), VM.corner(50, 0), VM.corner(100, 0), VM.corner(100, 100),
                                 VM.corner(0, 100)], "closed": True}], VM.style(fill="#000000"))
        s2 = R.simplify_values(sq, 1.0)["subs"][0]
        self.assertEqual(len(s2["nodes"]), 4)  # el nodo sobrante del lado recto se va; las esquinas, no
        self.assertTrue(s2["closed"])
        dense = VM.brush_stroke([[x, 0, 1] for x in range(100)], 5, {})
        self.assertEqual(len(R.simplify_values(dense, 0.5)["pts"]), 2)


class RetouchToolTest(unittest.TestCase):
    """Borrador y Corregir grosor en la ventana."""

    def setUp(self):
        import vector
        import vector_brush
        self.v = vector.VectorView(tempfile.mkdtemp())
        self.v.resize(1400, 860)
        self.v.show()
        QApplication.processEvents()
        _plain(self.v.doc)
        self.c = self.v.canvas
        lay = VM.layers(self.v.doc)[0]
        self.h = VM.brush_stroke([[60, 200, 1], [700, 200, 1]], 9, vector_brush.node_brush(vector_brush.PRESETS["gpen"]))
        self.vv = VM.brush_stroke([[300, 60, 1], [300, 560, 1]], 9, vector_brush.node_brush(vector_brush.PRESETS["gpen"]))
        self.c.do("x", lambda tx: [VO.add_node(tx, self.v.doc, n, lay["id"]) for n in (self.h, self.vv)])
        self.c.set_zoom(1.0)
        QApplication.processEvents()

    def tearDown(self):
        self.v.shutdown()
        self.v.close()

    def drag(self, pts, mods=Qt.NoModifier):
        c = self.c
        s = [c.to_screen(*p) for p in pts]
        QTest.mousePress(c, Qt.LeftButton, mods, QPoint(int(s[0][0]), int(s[0][1])))
        for x, y in s[1:]:
            QTest.mouseMove(c, QPoint(int(x), int(y)))
        QTest.mouseRelease(c, Qt.LeftButton, mods, QPoint(int(s[-1][0]), int(s[-1][1])))

    def strokes(self):
        return [n for n, _, _ in VM.walk(self.v.doc["root"]) if n.get("type") == "brush"]

    def test_eraser_modes(self):
        v, c = self.v, self.c
        c.set_tool("erase")
        QApplication.processEvents()
        self.assertTrue(v.e_size.isVisible())
        self.assertFalse(v.b_size.isVisible())
        n0 = len(c.history.undo_stack)
        self.drag([(150, 195), (160, 200), (170, 205)])
        self.assertEqual(len(self.strokes()), 3)
        self.assertEqual(len(c.history.undo_stack), n0 + 1)  # un arrastre = un paso
        self.assertEqual(c.history.undo_stack[-1].label, "Borrar")
        v._erase_mode("cross")
        self.drag([(650, 200)])  # sobrante a la derecha del cruce
        right = max(p[0] for n in self.strokes() for p in n["pts"] if abs(p[1] - 200) < 1)
        self.assertAlmostEqual(right, 300, delta=1)
        v._erase_mode("line")
        self.drag([(300, 500)])
        self.assertNotIn(self.vv["id"], [n["id"] for n in self.strokes()])
        # un clic que no toca nada no deja paso en el historial
        k = len(c.history.undo_stack)
        self.drag([(600, 600)])
        self.assertEqual(len(c.history.undo_stack), k)
        # [ y ] cambian el tamaño del borrador y la barra lo enseña
        c.setFocus()
        QTest.keyClick(c, Qt.Key_BracketRight)
        self.assertAlmostEqual(v.e_size.value(), c.erase_size, delta=0.6)
        self.assertGreater(c.erase_size, 12)

    def test_width_tool_and_simplify(self):
        v, c = self.v, self.c
        c.set_tool("width")
        size0 = self.h["size"]
        self.drag([(400 + t * 5, 200) for t in range(30)])
        self.assertEqual(c.history.undo_stack[-1].label, "Corregir grosor")
        self.assertGreater(self.h["size"], size0)  # ha engordado por encima del máximo
        self.assertEqual(self.h["brush"]["min"], 0.0)
        c.history.undo()
        self.assertEqual(self.h["size"], size0)
        self.drag([(400 + t * 5, 200) for t in range(30)], Qt.AltModifier)
        ps = [p for *_xy, p in self.h["pts"]]
        self.assertLess(min(ps), 0.9)  # adelgazado en el centro
        self.assertAlmostEqual(max(ps), 1.0)  # lo demás, igual
        self.assertAlmostEqual(self.h["size"], size0, delta=0.05)
        # simplificar desde la barra (con lo elegido)
        c.set_tool("select")
        c.set_selection([self.h["id"]])
        QApplication.processEvents()
        self.assertTrue(v.s_tol.isVisible())
        before = len(self.h["pts"])
        v.s_tol.setValue(30)
        v.simplify()
        self.assertLess(len(self.h["pts"]), before)
        self.assertEqual(c.history.undo_stack[-1].label, "Simplificar")


class SymmetryDrawTest(unittest.TestCase):
    """Con simetría en la capa activa, el trazo en curso (pincel, lápiz, pluma) se ve repetido mientras se dibuja."""

    def test_preview_repeats_live(self):
        import vector
        import vector_symmetry as VSY
        v = vector.VectorView(tempfile.mkdtemp())
        try:
            v.resize(1200, 800)
            v.show()
            QApplication.processEvents()
            _plain(v.doc)
            c = v.canvas
            self.assertEqual(c.symmetry_screen(), [])
            lay = VM.layers(v.doc)[0]
            ab = v.doc["artboards"][0]
            cx, cy = ab["x"] + ab["w"] / 2, ab["y"] + ab["h"] / 2
            c.do("s", lambda tx: VO.set_symmetry(tx, v.doc, lay["id"], VSY.make("v", cx, cy)))
            ts = c.symmetry_screen()
            self.assertEqual(len(ts), 1)
            # el espejo de pantalla manda un punto a su simétrico respecto al eje (en pantalla)
            sx, sy = c.to_screen(cx - 100, cy + 20)
            q = ts[0].map(QPointF(sx, sy))
            ex, ey = c.to_screen(cx + 100, cy + 20)
            self.assertAlmostEqual(q.x(), ex, delta=0.01)
            self.assertAlmostEqual(q.y(), ey, delta=0.01)
            # pintando un trazo de pincel a medias, sale en los dos lados
            c.set_tool("brush")
            x0, y0 = c.to_screen(cx - 200, cy)
            QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, QPoint(int(x0), int(y0)))
            for k in range(1, 15):
                QTest.mouseMove(c, QPoint(int(x0 + k * 6), int(y0 + k * 4)))
            img = c.grab().toImage()
            px, py = c.drag["pts"][len(c.drag["pts"]) // 2][:2]
            mx, my = c.to_screen(2 * cx - px, py)  # reflejo de un punto del trazo
            self.assertGreater(abs(2 * cx - px - px) * c.zoom, 50)  # lejos del original
            ox, oy = mx, my + 40  # un poco más abajo, aún en la mesa blanca
            self.assertGreater(img.pixelColor(int(ox), int(oy)).lightness(), 240)  # y nada donde no toca
            col = img.pixelColor(int(mx), int(my))
            self.assertLess(col.lightness(), 200)  # hay tinta al otro lado del eje
            QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, QPoint(int(x0 + 84), int(y0 + 56)))
        finally:
            v.shutdown()
            v.close()


if __name__ == "__main__":
    unittest.main()


class FillTest(unittest.TestCase):
    """Relleno K: cierra huecos entre líneas y toma la zona del clic."""

    def _doc(self, gap_angle):
        doc = VM.new_document(800, 600)
        _plain(doc)
        lay = VM.layers(doc)[0]
        a0, a1 = gap_angle, 2 * math.pi
        pts = [[300 + 150 * math.cos(a), 300 + 150 * math.sin(a), 1.0]
               for a in [a0 + (a1 - a0) * i / 80 for i in range(81)]]
        ink = VM.brush_stroke(pts, 6, __import__("vector_brush").node_brush(__import__("vector_brush").PRESETS["gpen"]), "#000000")
        lay["children"].append(ink)
        return doc, lay

    def test_gap_closing(self):
        import vector_fill as VF
        doc, lay = self._doc(0.3)  # hueco de ≈45 unidades
        got = VF.fill_region(doc, 300, 300, 0.0)
        self.assertIsNotNone(got)
        self.assertTrue(got[1])  # sin cerrar: se escapa al borde
        subs, border = VF.fill_region(doc, 300, 300, 80.0)
        self.assertFalse(border)
        box = VG.subs_bbox(subs)
        self.assertLess(box[2] - box[0], 330)
        self.assertGreater(box[2] - box[0], 270)
        node = VF.make_fill(subs, "#FF0000", VM.IDENTITY)
        self.assertTrue(node["bucket"])
        self.assertEqual(node["style"]["fill"], "#FF0000")

    def test_click_on_line(self):
        import vector_fill as VF
        doc, _ = self._doc(0.0)
        self.assertIsNone(VF.fill_region(doc, 450, 300, 0.0))

    def test_tool_adds_and_recolors(self):
        import vector
        v = vector.VectorView(tempfile.mkdtemp())
        try:
            v.resize(1200, 800)
            v.show()
            QApplication.processEvents()
            _plain(v.doc)
            c = v.canvas
            doc, lay0 = self._doc(0.05)
            lay = VM.layers(v.doc)[0]
            c.do("x", lambda tx: VO.add_node(tx, v.doc, __import__("copy").deepcopy(lay0["children"][0]), lay["id"]))
            c.current_style["fill"] = "#00FF00"
            nid = c.bucket(300, 300)
            self.assertIsNotNone(nid)
            self.assertEqual(lay["children"][0]["id"], nid)  # detrás de las líneas
            c.current_style["fill"] = "#0000FF"
            self.assertEqual(c.bucket(310, 290), nid)  # misma zona: cambia el color
            self.assertEqual(sum(1 for n in lay["children"] if n.get("bucket")), 1)
            self.assertEqual(VM.find(v.doc, nid)[0]["style"]["fill"], "#0000FF")
            v.undo()
            self.assertEqual(VM.find(v.doc, nid)[0]["style"]["fill"], "#00FF00")
        finally:
            v.close()


class BuilderTest(unittest.TestCase):
    """Generador de formas: regiones de los solapes, unir y borrar."""

    def _doc(self):
        doc = VM.new_document(800, 600)
        _plain(doc)
        lay = VM.layers(doc)[0]
        r = VM.rect(100, 100, 200, 200, st=VM.style(fill="#FF0000"))
        e = VM.rect(200, 150, 200, 100, st=VM.style(fill="#0000FF"))
        lay["children"] += [r, e]
        return doc, lay, r, e

    def test_regions_and_merge(self):
        import vector_builder as VBU
        doc, lay, r, e = self._doc()
        b = VBU.board(doc, [r["id"], e["id"]])
        self.assertEqual(len(b.regions), 3)
        k_left, k_mid, k_right = b.at(150, 200), b.at(250, 200), b.at(350, 200)
        self.assertEqual(len({k_left, k_mid, k_right}), 3)
        h = VH.History()
        with h.begin("b") as tx:
            out = VBU.apply(tx, doc, b, [k_left, k_mid])
        self.assertTrue(out)
        names = sorted(n["name"] for n in lay["children"])
        self.assertEqual(names, ["Forma", "Forma unida"])
        h.undo()
        self.assertEqual([n["id"] for n in lay["children"]], [r["id"], e["id"]])

    def test_delete(self):
        import vector_builder as VBU
        doc, lay, r, e = self._doc()
        b = VBU.board(doc, [r["id"], e["id"]])
        h = VH.History()
        with h.begin("b") as tx:
            VBU.apply(tx, doc, b, [b.at(250, 200)], delete=True)
        self.assertEqual(len(lay["children"]), 2)
        self.assertTrue(all(n["name"] == "Forma" for n in lay["children"]))

    def test_needs_two(self):
        import vector_builder as VBU
        doc, lay, r, e = self._doc()
        self.assertIsNone(VBU.board(doc, [r["id"]]))


class PerspectiveTest(unittest.TestCase):
    """Reglas de perspectiva de 1, 2 y 3 puntos."""

    AB = {"x": 0, "y": 0, "w": 1000, "h": 800}

    def test_directions_by_mode(self):
        import vector_perspective as VPE
        kinds = {m: [d[0] for d in VPE.directions(VPE.make(m, self.AB), 500, 700)] for m in (1, 2, 3)}
        self.assertEqual(kinds[1], ["vp0", "h", "v"])
        self.assertEqual(kinds[2], ["vp0", "vp1", "v"])
        self.assertEqual(kinds[3], ["vp0", "vp1", "vp2"])

    def test_constrain_goes_to_vanishing_point(self):
        import vector_perspective as VPE
        p = VPE.make(2, self.AB)
        x, y = VPE.constrain(p, 500, 700, 800, 640)  # hacia la derecha y algo arriba: hacia el de la derecha
        vx, vy = p["vps"][1]
        cross = (x - 500) * (vy - 700) - (y - 700) * (vx - 500)
        self.assertAlmostEqual(cross, 0.0, delta=1e-6)
        self.assertEqual(VPE.constrain(p, 500, 700, 505, 400), (500.0, 400.0))  # casi vertical: vertical

    def test_modes_keep_horizon_and_normalize(self):
        import vector_perspective as VPE
        p2 = VPE.make(2, self.AB)
        hy = p2["vps"][0][1]
        p1 = VPE.with_mode(p2, 1, self.AB)
        self.assertEqual(p1["vps"][0][1], hy)
        p3 = VPE.with_mode(p1, 3, self.AB)
        self.assertEqual(len(p3["vps"]), 3)
        self.assertEqual(p3["vps"][0][1], hy)
        self.assertEqual(VPE.move_vp(p2, 0, 10, 50)["vps"][1][1], 50.0)  # horizonte recto
        self.assertEqual(VPE.move_vp(p2, 0, 10, 50, keep_level=False)["vps"][1][1], hy)
        self.assertIsNone(VPE.normalize({"mode": 3, "vps": [[0, 0]]}))
        self.assertIsNone(VPE.normalize("x"))
        self.assertTrue(VPE.rays(p2, (0, 0, 1000, 800)))

    def test_lock(self):
        import vector_perspective as VPE
        p = VPE.make(1, self.AB)
        lk = VPE.Lock(p, 100, 600, 10)
        self.assertFalse(lk.feed(103, 601))
        self.assertEqual(lk.apply(103, 601), (103, 601))  # aún libre
        self.assertTrue(lk.feed(130, 604))  # casi horizontal
        self.assertEqual(lk.apply(200, 612), (200.0, 600.0))

    def test_document_roundtrip(self):
        import vector_perspective as VPE
        d = VM.new_document(1000, 800)
        self.assertIsNone(d["perspective"])
        d["perspective"] = VPE.make(3, self.AB)
        d2 = VM.normalize(__import__("json").loads(__import__("json").dumps(d)))
        self.assertEqual(d2["perspective"], VPE.normalize(d["perspective"]))
        d2["perspective"] = {"mode": 9}
        self.assertIsNone(VM.normalize(d2)["perspective"])

    def test_tools_follow_perspective(self):
        import vector
        import vector_perspective as VPE
        v = vector.VectorView(tempfile.mkdtemp())
        try:
            v.resize(1200, 800)
            v.show()
            QApplication.processEvents()
            _plain(v.doc)
            c = v.canvas
            c.set_view_opt("snap", False)
            v.set_perspective(2)
            p = VPE.normalize(v.doc["perspective"])
            lay = VM.layers(v.doc)[0]

            def drag(pts, mods=Qt.NoModifier):
                s = [c.to_screen(*q) for q in pts]
                QTest.mousePress(c, Qt.LeftButton, mods, QPoint(round(s[0][0]), round(s[0][1])))
                for x, y in s[1:]:
                    QTest.mouseMove(c, QPoint(round(x), round(y)))
                QTest.mouseRelease(c, Qt.LeftButton, mods, QPoint(round(s[-1][0]), round(s[-1][1])))

            ab = v.doc["artboards"][0]
            x0, y0 = ab["x"] + ab["w"] / 2, ab["y"] + ab["h"] * 0.8
            c.set_tool("line")
            drag([(x0, y0), (x0 + 150, y0 - 20), (x0 + 250, y0 - 50)])
            ln = lay["children"][-1]
            vx, vy = p["vps"][1]
            d1 = math.atan2(ln["y2"] - ln["y1"], ln["x2"] - ln["x1"])
            d2 = math.atan2(vy - ln["y1"], vx - ln["x1"])
            self.assertAlmostEqual(d1, d2, delta=0.02)  # va al punto de fuga
            c.set_tool("brush")
            drag([(x0 - 100, y0), (x0 - 96, y0 - 60), (x0 - 104, y0 - 120), (x0 - 98, y0 - 200)])
            br = lay["children"][-1]
            self.assertEqual(br["type"], "brush")
            xs = [q[0] for q in br["pts"]]
            self.assertLess(max(xs) - min(xs), 0.5)  # vertical
            drag([(x0 + 100, y0), (x0 + 96, y0 - 60), (x0 + 104, y0 - 120)], Qt.ControlModifier)  # Ctrl: libre
            xs = [q[0] for q in lay["children"][-1]["pts"]]
            self.assertGreater(max(xs) - min(xs), 2)
            # mover un punto de fuga con la herramienta: un paso del historial
            c.set_tool("perspective")
            n_before = len(lay["children"])
            hx, hy = p["vps"][0]
            c.set_zoom(c.zoom / 4)  # para que el punto quede en pantalla
            QApplication.processEvents()
            drag([(hx, hy), (hx + 40, hy + 30)])
            self.assertNotEqual(v.doc["perspective"]["vps"], p["vps"])
            self.assertEqual(v.doc["perspective"]["vps"][0][1], v.doc["perspective"]["vps"][1][1])
            v.undo()
            self.assertEqual(v.doc["perspective"]["vps"], p["vps"])
            self.assertEqual(len(lay["children"]), n_before)
            v.set_perspective(None)
            self.assertIsNone(v.doc["perspective"])
        finally:
            v.close()
