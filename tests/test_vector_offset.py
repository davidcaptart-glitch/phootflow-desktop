"""VECTOR: expandir trazo y desplazar trazado (vector_offset, vector_offset_ui)."""
import math
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_geom as VG  # noqa: E402
import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_offset as VOF  # noqa: E402


def _doc(*nodes):
    d = VM.new_document(800, 600)
    VM.layers(d)[0]["children"].extend(nodes)
    return d


def _samples(node, n=24):
    """Puntos sobre las curvas del trazado (en sus coordenadas)."""
    out = []
    for s in node["subs"]:
        ns = s["nodes"]
        for a, b in zip(ns, ns[1:] + ns[:1] if s.get("closed") else ns[1:]):
            p0, p1, p2, p3 = a["p"], a["o"], b["i"], b["p"]
            for k in range(n):
                t = k / n
                u = 1 - t
                out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def _rect_dist(x, y, r):
    """Distancia con signo al borde de un rectángulo (x0, y0, x1, y1): + fuera, − dentro."""
    x0, y0, x1, y1 = r
    dx, dy = max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)
    if dx == 0 and dy == 0:
        return -min(x - x0, x1 - x, y - y0, y1 - y)
    return math.hypot(dx, dy)


class ExpandTest(unittest.TestCase):
    def test_rect_with_fill_becomes_group(self):
        r = VM.rect(100, 100, 200, 100, st=VM.style(fill="#FF0000", stroke="#000000", stroke_w=20))
        d = _doc(r)
        h = VH.History()
        with h.begin("x") as tx:
            out = VOF.expand_stroke(tx, d, [r["id"]])
        g = VM.find(d, out[0])[0]
        self.assertEqual(g["type"], "group")
        body, line = g["children"]
        self.assertEqual(body["style"]["fill"], "#FF0000")
        self.assertIsNone(body["style"]["stroke"])
        self.assertEqual(line["style"]["fill"], "#000000")
        self.assertIsNone(line["style"]["stroke"])
        self.assertEqual(len(line["subs"]), 2)  # contorno de fuera y agujero
        for a, b in zip(VG.subs_bbox(line["subs"]), (90, 90, 310, 210)):
            self.assertAlmostEqual(a, b, delta=0.2)
        h.undo()
        self.assertEqual([n["id"] for n in VM.layers(d)[0]["children"]], [r["id"]])

    def test_line_round_cap_and_stretched(self):
        ln = VM.line(100, 100, 300, 100, st=VM.style(fill=None, stroke="#0000FF", stroke_w=10, cap="round"))
        ln["transform"] = [1.0, 0.0, 0.0, 3.0, 0.0, -200.0]  # estirada en vertical: el trazo, tres veces más alto
        d = _doc(ln)
        h = VH.History()
        with h.begin("x") as tx:
            out = VOF.expand_stroke(tx, d, [ln["id"]])
        p = VM.find(d, out[0])[0]
        self.assertEqual(p["type"], "path")
        self.assertEqual(p["style"]["fill"], "#0000FF")
        b = VG.subs_bbox(p["subs"])
        self.assertAlmostEqual(b[0], 95, delta=0.3)
        self.assertAlmostEqual(b[2], 305, delta=0.3)
        self.assertAlmostEqual(b[3] - b[1], 30, delta=0.3)  # 10 × 3

    def test_dash_gives_pieces_and_no_stroke_is_skipped(self):
        ln = VM.line(0, 50, 200, 50, st=VM.style(fill=None, stroke="#000000", stroke_w=4, dash=[20, 20]))
        plain = VM.rect(300, 300, 50, 50, st=VM.style(fill="#00FF00"))
        d = _doc(ln, plain)
        h = VH.History()
        with h.begin("x") as tx:
            out = VOF.expand_stroke(tx, d, [ln["id"], plain["id"]])
        self.assertEqual(len(out), 1)
        self.assertEqual(len(VM.find(d, out[0])[0]["subs"]), 5)  # 200 / (20 + 20)
        self.assertIsNotNone(VM.find(d, plain["id"])[0])


class OffsetTest(unittest.TestCase):
    R = (100, 100, 300, 200)

    def _rect(self):
        return VM.rect(100, 100, 200, 100, st=VM.style(fill="#FF0000"))

    def _offset(self, node, dist, join):
        d = _doc(node)
        h = VH.History()
        with h.begin("x") as tx:
            out = VOF.offset_path(tx, d, [node["id"]], dist, join)
        return d, h, out

    def test_outward_miter_and_round(self):
        d, h, out = self._offset(self._rect(), 20, "miter")
        n = VM.find(d, out[0])[0]
        for a, b in zip(VG.subs_bbox(n["subs"]), (80, 80, 320, 220)):
            self.assertAlmostEqual(a, b, delta=0.2)
        self.assertEqual(sum(len(s["nodes"]) for s in n["subs"]), 4)
        self.assertEqual(len(VM.layers(d)[0]["children"]), 2)  # el original se queda
        d, h, out = self._offset(self._rect(), 20, "round")
        n = VM.find(d, out[0])[0]
        for x, y in _samples(n):
            self.assertAlmostEqual(_rect_dist(x, y, self.R), 20, delta=0.6)

    def test_inward_and_too_far(self):
        d, h, out = self._offset(self._rect(), -20, "miter")
        n = VM.find(d, out[0])[0]
        for a, b in zip(VG.subs_bbox(n["subs"]), (120, 120, 280, 180)):
            self.assertAlmostEqual(a, b, delta=0.2)
        d, h, out = self._offset(self._rect(), -60, "miter")  # más que la mitad del alto: no queda nada
        self.assertEqual(out, [])

    def test_ellipse_is_smooth(self):
        e = VM.ellipse(400, 300, 80, 50, st=VM.style(fill="#00AA00"))
        for join in ("round", "miter"):
            d, h, out = self._offset(e, 20, join)
            n = VM.find(d, out[0])[0]
            self.assertLessEqual(sum(len(s["nodes"]) for s in n["subs"]), 16)
            for a, b in zip(VG.subs_bbox(n["subs"]), (300, 230, 500, 370)):
                self.assertAlmostEqual(a, b, delta=0.3)

    def test_open_line_gives_outline(self):
        ln = VM.line(100, 100, 300, 100, st=VM.style(fill=None, stroke="#123456", stroke_w=2))
        d, h, out = self._offset(ln, 10, "round")
        n = VM.find(d, out[0])[0]
        self.assertEqual(n["style"]["stroke"], "#123456")
        self.assertIsNone(n["style"]["fill"])
        for a, b in zip(VG.subs_bbox(n["subs"]), (90, 90, 310, 110)):
            self.assertAlmostEqual(a, b, delta=0.3)
        d, h, out = self._offset(VM.line(0, 0, 10, 0, st=VM.style(fill=None, stroke="#000")), -5, "miter")
        self.assertEqual(out, [])


class FarTest(unittest.TestCase):
    """Más distancia que el tamaño de la forma: antes dejaba el programa parado medio minuto."""

    def test_far_is_quick(self):
        e = VM.ellipse(330, 640, 120, 110, VM.style(fill="#2B7A78", stroke=None))
        t = VM.text("Olas & 8", 120, 300, VM.style(fill="#000000", stroke=None), size=190)
        d = _doc(e, t)
        t0 = time.time()
        for dist in (300, 5000):
            x0, y0, x1, y1 = VG.subs_bbox(VOF.offset_subs(d, e["id"], dist, "round"))
            for a, b in zip((x0, y0, x1, y1), (210 - dist, 530 - dist, 450 + dist, 750 + dist)):
                self.assertAlmostEqual(a, b, delta=.001 * (2 * dist + 240))
        self.assertTrue(VOF.offset_subs(d, t["id"], 40, "round"))
        self.assertLess(time.time() - t0, 6)

    def test_holes_shrink_and_close(self):
        ring = VM.path(VG.rect_subs(200, 200, 600, 500) + VG.ellipse_subs(420, 450, 120, 110), VM.style(fill="#000000", stroke=None, fill_rule="evenodd"))
        d = _doc(ring)
        near = VOF.offset_subs(d, ring["id"], 40, "miter")
        self.assertEqual(sorted(round(VG.subs_bbox([s])[2] - VG.subs_bbox([s])[0]) for s in near), [160, 680])
        self.assertEqual(len(VOF.offset_subs(d, ring["id"], 130, "miter")), 1)


class UiTest(unittest.TestCase):
    def test_dialog_preview_cancel_and_accept(self):
        import vector
        import vector_offset_ui as VOFU
        v = vector.VectorView(tempfile.mkdtemp())
        try:
            lay = VM.layers(v.doc)[0]
            r = VM.rect(100, 100, 200, 100, st=VM.style(fill="#FF0000", stroke="#000000", stroke_w=8))
            v.canvas.do("x", lambda tx: tx.insert(lay["children"], len(lay["children"]), r))
            v.canvas.set_selection([r["id"]])
            n0 = len(lay["children"])
            dlg = VOFU.OffsetDialog(v)
            self.assertEqual(len(lay["children"]), n0 + 1)  # vista previa en el lienzo
            dlg.d.setValue(15)
            self.assertEqual(len(lay["children"]), n0 + 1)  # se rehace, no se acumula
            dlg.reject()
            self.assertEqual(len(lay["children"]), n0)
            dlg = VOFU.OffsetDialog(v)
            dlg.d.setValue(12)
            dlg.accept()
            self.assertEqual(len(lay["children"]), n0 + 1)
            self.assertEqual(v.canvas.sel, dlg.out)
            v.undo()
            self.assertEqual(len(lay["children"]), n0)
            v.canvas.set_selection([r["id"]])
            out = VOFU.expand(v)
            self.assertEqual(VM.find(v.doc, out[0])[0]["type"], "group")
            v.undo()
            self.assertEqual(VM.find(v.doc, r["id"])[0]["style"]["stroke"], "#000000")
        finally:
            v.close()


if __name__ == "__main__":
    unittest.main()
