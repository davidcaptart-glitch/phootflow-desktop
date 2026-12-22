"""G3 · Buscatrazos común: Graphics (`G.pathfinder`) usa el núcleo de Vector (`vector_bool.boolean_qpaths`).

- Graphics: la silueta del resultado es la misma que la del código de antes (IoU ≥ 0,995 rasterizando), con el
  mismo tipo de elemento, color, degradado y caja (±0,5 px); un resultado vacío sigue siendo None.
- Vector: `boolean_subs` da exactamente lo mismo que antes (copia literal del código viejo).
Las funciones «old_*» son copias del código del 22/12/2026."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QTransform  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import graphics_engine as G  # noqa: E402
import vector_bool as VB  # noqa: E402
import vector_geom as VG  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402

app = QApplication.instance() or QApplication([])


def old_g_pathfinder(els, op):
    if len(els) < 2:
        return None
    paths = [G.element_qpath(e).simplified() for e in els]
    res = paths[0]
    for q in paths[1:]:
        if op == "union":
            res = res.united(q)
        elif op == "subtract":
            res = res.subtracted(q)
        elif op == "intersect":
            res = res.intersected(q)
        else:
            res = res.united(q).subtracted(res.intersected(q))
    r = res.boundingRect()
    if r.isEmpty():
        return None
    res = QTransform.fromTranslate(-r.x(), -r.y()).map(res)
    base = els[0]
    fill = base.get("fill") if base["type"] == "shape" else \
        (base.get("paths") or [{}])[0].get("fill", "#05070F") if base["type"] == "vector" else "#05070F"
    return G.base_el("vector", r.x(), r.y(), r.width(), r.height(), viewbox=[r.width(), r.height()],
                     paths=[{"fill": fill or "#05070F", "d": G.qpath_to_d(res)}], grad=base.get("grad"))


def old_v_boolean_subs(doc, ids, op):
    ids = VO.paint_order(doc, VO.top_level(doc, ids))
    if len(ids) < 2:
        return None
    areas = [VB.node_area(VM.find(doc, i)[0], VG.parent_matrix(doc, i)) for i in ids]
    box = None
    for a in areas:
        r = a.boundingRect()
        if not r.isEmpty():
            box = VG.union(box, (r.left(), r.top(), r.right(), r.bottom()))
    if box is None:
        return None
    s = VB.WORK / max(box[2] - box[0], box[3] - box[1], 1e-9)
    T = QTransform(s, 0, 0, s, -box[0] * s, -box[1] * s)
    res = VB.combine([T.map(a) for a in areas], op)
    subs = VB.qpath_to_clean_subs(res)
    if not subs:
        return [], ids[0] if op == "minus_front" else ids[-1]
    back = VG.inv([s, 0, 0, s, -box[0] * s, -box[1] * s])
    return VG.transform_subs(subs, back), (ids[0] if op == "minus_front" else ids[-1])


def _mask(path, box, side=900):
    x0, y0, x1, y1 = box
    k = side / max(x1 - x0, y1 - y0, 1e-9)
    img = QImage(side + 4, side + 4, QImage.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, False)
    p.setTransform(QTransform(k, 0, 0, k, -x0 * k + 2, -y0 * k + 2))
    p.fillPath(path, QColor(255, 255, 255))
    p.end()
    import numpy as np
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width()]
    return a > 127


def _iou(a, b):
    import numpy as np
    u = np.logical_or(a, b).sum()
    return 1.0 if u == 0 else float(np.logical_and(a, b).sum()) / float(u)


def _cases():
    d = G.design_from_preset("Instagram cuadrado")
    S = lambda kind, **kw: G.shape_el(d, kind, **kw)  # noqa: E731
    star = G.path_el(d, [{"nodes": [{"p": [10, 10], "i": [10, 10], "o": [60, 0]},
                                     {"p": [200, 100], "i": [150, 0], "o": [200, 100]},
                                     {"p": [50, 200], "i": [50, 200], "o": [50, 200]}], "closed": True}])
    star["paths"][0]["fill"] = "#2E86AB"
    t = G.text_el(d, "Hola", "title", x=100, y=100)
    out = [
        [S("rect", x=0, y=0, w=100, h=100), S("rect", x=50, y=0, w=100, h=100)],
        [S("ellipse", x=0, y=0, w=200, h=120), S("rect", x=80, y=40, w=200, h=100, rot=30)],
        [S("star", x=0, y=0, w=300, h=300), S("ellipse", x=100, y=100, w=200, h=200)],
        [S("triangle", x=0, y=0, w=300, h=260, fill="#C9A86A", grad={"a": 1}),
         S("ellipse", x=50, y=50, w=80, h=80), S("rect", x=150, y=100, w=120, h=120, rot=12)],
        [S("rect", x=0, y=0, w=300, h=300, radius=40), S("ellipse", x=60, y=60, w=180, h=180)],
        [star, S("ellipse", x=40, y=40, w=120, h=120)],
        [S("rect", x=60, y=80, w=500, h=160), t],
        [S("rect", x=0, y=0, w=100, h=100), S("rect", x=300, y=300, w=100, h=100)],  # no se tocan
    ]
    return out


class GraphicsPathfinderNoRegression(unittest.TestCase):
    def test_same_silhouette_as_before(self):
        for k, els in enumerate(_cases()):
            for op in G.PATHFINDER:
                with self.subTest(case=k, op=op):
                    old = old_g_pathfinder(copy.deepcopy(els), op)
                    new = G.pathfinder(copy.deepcopy(els), op)
                    if old is None:
                        self.assertIsNone(new)
                        continue
                    self.assertIsNotNone(new)
                    self.assertEqual(new["type"], "vector")
                    self.assertEqual(new["paths"][0]["fill"], old["paths"][0]["fill"])
                    self.assertEqual(new.get("grad"), old.get("grad"))
                    self.assertEqual(set(new), set(old))
                    for key in ("x", "y", "w", "h"):
                        self.assertAlmostEqual(new[key], old[key], delta=0.5)
                    po, pn = G.element_qpath(old), G.element_qpath(new)
                    r = po.boundingRect().united(pn.boundingRect())
                    box = (r.left(), r.top(), r.right(), r.bottom())
                    self.assertGreaterEqual(_iou(_mask(po, box), _mask(pn, box)), 0.995)

    def test_curves_stay_curves(self):
        d = G.design_from_preset("Instagram cuadrado")
        a = G.shape_el(d, "ellipse", x=0, y=0, w=200, h=200)
        b = G.shape_el(d, "ellipse", x=120, y=0, w=200, h=200)
        new = G.pathfinder([a, b], "union")
        self.assertLess(len(G.d_to_nodes(new["paths"][0]["d"])[0]["nodes"]), 24)


class VectorBooleanNoRegression(unittest.TestCase):
    def test_boolean_subs_identical(self):
        mk = [
            lambda: [VM.ellipse(0, 0, 50, 50), VM.ellipse(60, 0, 50, 50)],
            lambda: [VM.rect(0, 0, 100, 80), VM.polygon(50, 40, 60, sides=5, star=0.5)],
            lambda: [VM.rect(0, 0, 100, 100), VM.rect(200, 200, 50, 50)],
            lambda: [VM.ellipse(0, 0, 80, 40), VM.rect(-20, -20, 40, 40), VM.polygon(30, 0, 30, sides=3)],
        ]
        for k, f in enumerate(mk):
            for op in VB.OPS:
                with self.subTest(case=k, op=op):
                    nodes = f()
                    nodes[1]["transform"] = [0.9, 0.3, -0.3, 0.9, 5, 7]
                    d = VM.new_document(400, 300)
                    VM.layers(d)[0]["children"] += nodes
                    ids = [n["id"] for n in nodes]
                    self.assertEqual(VB.boolean_subs(d, ids, op), old_v_boolean_subs(d, ids, op))


if __name__ == "__main__":
    unittest.main()
