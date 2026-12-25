"""Documentos grandes: buscar un objeto, sus cajas y arrastrar sin repintarlo todo (docs/vector_cierre.md)."""
import copy
import math
import os
import random
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import vector_geom as VG  # noqa: E402
import vector_model as VM  # noqa: E402

app = QApplication.instance() or QApplication([])


def slow_find(doc, nid):
    for n, p, _ in VM.walk(doc["root"]):
        if p is not None and n["id"] == nid:
            return n, p, next(i for i, c in enumerate(p["children"]) if c is n)
    return None, None, -1


class Engine(unittest.TestCase):
    def test_buscar_acierta_aunque_el_dibujo_cambie(self):
        r = random.Random(1)
        docs, gone = [VM.new_document(9, 9), VM.new_document(9, 9)], []
        for _ in range(1500):
            d = docs[r.random() < 0.1]
            nodes = [(n, p) for n, p, _ in VM.walk(d["root"]) if p is not None and p is not d["root"]]
            groups = [n for n, _, _ in VM.walk(d["root"]) if n.get("type") == "group" and n is not d["root"]]
            k = r.random()
            if k < 0.5 or not nodes:
                g = r.choice(groups)
                g["children"].insert(r.randint(0, len(g["children"])), r.choice([VM.group, lambda: VM.rect(0, 0, 1, 1)])())
            else:
                n, p = r.choice(nodes)
                if k < 0.75:
                    p["children"] = [c for c in p["children"] if c is not n]
                    gone.append(n["id"])
                elif k < 0.85:
                    p["children"] = copy.deepcopy(p["children"])
                else:
                    r.shuffle(p["children"])
            for i in [n["id"] for n, p, _ in VM.walk(d["root"]) if p is not None][:9] + gone[-2:]:
                a, b = VM.find(d, i), slow_find(d, i)
                self.assertTrue(a[0] is b[0] and a[1] is b[1] and a[2] == b[2])
                m = VM.parent_chain(d, i)
                self.assertTrue(not m if b[0] is None else m[0] is d["root"] and m[-1] is b[1])

    def test_caja_rapida_igual_que_la_exacta(self):
        r = random.Random(2)
        for _ in range(300):
            e = VM.ellipse(r.uniform(-50, 50), r.uniform(-50, 50), r.uniform(1, 90), r.uniform(1, 90))
            subs = VG.transform_subs(VG.shape_subs(e), VG.rotate(r.choice((0, 0, 30, 77))))
            pts = np.array([VG.cubic_point(s, t) for s in VG.segments(subs[0]) for t in np.linspace(0, 1, 400)])
            for a, b in zip(VG.subs_bbox(subs), (*pts.min(0), *pts.max(0))):
                self.assertLess(abs(a - b), 0.01)


class Drag(unittest.TestCase):
    def test_arrastrar_se_ve_igual_que_repintar_todo(self):
        import vector
        import vector_canvas as VC
        import vector_ops as VO
        r = random.Random(3)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            v = vector.VectorView(tmp)
            v.resize(1100, 700)
            v.show()
            c = v.canvas
            kids = VM.layers(v.doc)[0]["children"]
            ns = [(VM.ellipse if k % 2 else VM.rect)(r.uniform(0, 1000), r.uniform(0, 1000), 60, 40,
                                                       st=VM.style(fill="#%06X90" % r.randrange(1 << 24), stroke="#000000"))
                  for k in range(VC.LIVE_FROM + 20)]
            inner = VM.group(ns[200:230])
            c.do("x", lambda tx: [tx.append(kids, n) for n in ns[:200] + [inner] + ns[230:]])
            app.processEvents()

            def look(live):
                keep, VC.LIVE_FROM = VC.LIVE_FROM, VC.LIVE_FROM if live else 10 ** 9
                c._cache = c._live = None
                img = c.grab().toImage().convertToFormat(QImage.Format_RGBA8888)
                VC.LIVE_FROM = keep
                self.assertEqual(c._live is not None and c._live[1] is not None, live)
                return np.frombuffer(img.constBits(), np.uint8).astype(int)
            for sel in ([ns[210]["id"]], [ns[300]["id"], ns[310]["id"]], [inner["id"]]):
                c.set_selection(sel)
                tx = c.begin("Mover")
                c.drag = {"mode": "move", "tx": tx}
                VO.transform_world(tx, v.doc, sel, VG.translate(35, 20))
                c.touch()
                self.assertLessEqual(np.abs(look(True) - look(False)).max(), 3)
                c.drag = None
                tx.cancel()
            # con una fusión por encima no se puede partir: se pinta todo, como siempre
            ns[-1]["blend"] = "multiply"
            c.set_selection([ns[5]["id"]])
            c.drag = {"mode": "move", "tx": None}
            c._live = c._cache = None
            c.grab()
            self.assertIsNone(c._live[1])
            c.drag = None
            v.close()
            v.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
