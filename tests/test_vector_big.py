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


class Turns(unittest.TestCase):
    """Con miles de objetos, todo a ratos y con el mismo resultado (vector_big)."""

    def setUp(self):
        import vector
        import vector_big as VBG
        import vector_ops as VO
        import vector_technical as VTE
        self.VBG, self.VO = VBG, VO
        self.keep = VBG.FROM, VBG.CHUNK
        VBG.FROM, VBG.CHUNK = 300, 70
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.v = v = vector.VectorView(self.tmp.name)
        v.resize(1100, 700)
        v.show()
        self.c = c = v.canvas
        r = random.Random(5)
        self.kids = VM.layers(v.doc)[0]["children"]
        ns = [(VM.ellipse if k % 2 else VM.rect)(r.uniform(0, 1000), r.uniform(0, 1000), 60, 40,
                                                   st=VM.style(fill="#%06X90" % r.randrange(1 << 24), stroke="#000000")) for k in range(400)]
        ns[100]["clip"] = True                                   # un recorte en el borde de una tanda
        ns[VBG.RUN]["clip"] = True
        ns[7]["blend"] = "multiply"
        inner = VM.group(ns[200:290])
        inner["transform"] = VG.rotate(12)
        half = VM.group(ns[290:350])
        half["opacity"] = 0.5
        self.ns, self.inner = ns, inner
        c.do("x", lambda tx: [tx.append(self.kids, n) for n in ns[:200] + [inner, half] + ns[350:]])
        c.do("capa", lambda tx: VTE.new_layer(tx, v.doc))
        app.processEvents()

    def tearDown(self):
        self.VBG.FROM, self.VBG.CHUNK = self.keep
        self.v.close()
        self.v.deleteLater()
        app.processEvents()
        self.tmp.cleanup()

    def shot(self):
        img = self.c.grab().toImage().convertToFormat(QImage.Format_RGBA8888)
        return np.frombuffer(img.constBits(), np.uint8).astype(int)

    def whole(self):
        """Pintado de una vez, como un dibujo normal."""
        keep, self.VBG.FROM = self.VBG.FROM, 10 ** 9
        self.c._big = self.c._cache = self.c._live = self.c._job = None
        img = self.shot()
        self.VBG.FROM = keep
        self.c._big = self.c._cache = None
        return img

    def test_painting_in_turns_gives_the_same_picture(self):
        c = self.c
        self.assertTrue(c.is_big())
        for angle in (0, 30):
            c.rotation = angle
            want = self.whole()
            keep, self.VBG.TURN = self.VBG.TURN, 0
            try:
                job = self.VBG.Paint
                turns = []
                run = job.run
                job.run = lambda s, budget=0: turns.append(1) or run(s, 0)
                c.finish_painting()
            finally:
                job.run, self.VBG.TURN = run, keep
            self.assertGreater(len(turns), 4)
            self.assertEqual(np.abs(self.shot() - want).max(), 0)

    def test_dragging_ends_like_painting_it_all(self):
        c = self.c
        # con un recorte no se puede partir en dos: lo que se mueve se ve encima, sin esperar
        c.finish_painting()
        c.set_selection([self.ns[20]["id"]])
        still = self.shot()
        tx = c.begin("Mover")
        c.drag = {"mode": "move", "tx": tx}
        self.VO.transform_world(tx, self.v.doc, [self.ns[20]["id"]], VG.translate(200, 90))
        c.touch()
        self.assertGreater(np.abs(self.shot() - still).max(), 40)
        self.assertIsNone(c._live[3])
        c.drag = None
        tx.cancel()
        c.set_selection([])
        c.finish_painting()
        app.processEvents()
        self.c.finish_painting()
        self.assertEqual(np.abs(self.shot() - self.whole()).max(), 0)
        for n in self.ns:
            n.pop("clip", None)
        for sel in ([self.ns[20]["id"]], [self.inner["id"]]):
            c.set_selection(sel)
            tx = c.begin("Mover")
            c.drag = {"mode": "move", "tx": tx}
            self.VO.transform_world(tx, self.v.doc, sel, VG.translate(35, 20))
            c.touch()
            for _ in range(50):
                got = self.shot()
                if c._live and c._live[1]:
                    break
            self.assertTrue(c._live[1])
            got = self.shot()
            self.assertLessEqual(np.abs(got - self.whole()).max(), 3)
            c.drag = None
            tx.cancel()

    def test_saving_in_turns_writes_the_same_file(self):
        import json
        v = self.v
        v.save_timer.stop()
        v.history.dirty = True
        self.assertTrue(v.saver.start())
        while v.saver.job:
            v.saver._turn()
        self.assertFalse(v.history.dirty)
        with open(v.path, encoding="utf-8") as f:
            got = f.read()
        self.assertEqual(got, json.dumps(v.doc, ensure_ascii=False, separators=(",", ":")))
        v.history.dirty = True                                    # un cambio a media tanda: esa no se escribe
        v.saver.start()
        keep, self.VBG.TURN = self.VBG.TURN, 0
        v.saver._turn()
        self.VBG.TURN = keep
        self.c.do("nombre", lambda tx: tx.set(self.ns[0], "name", "otro"))
        v.saver._turn()
        self.assertTrue(v.history.dirty)
        self.assertIsNone(v.saver.job)
        v.save_now()
        self.assertEqual(VM.load(v.path)["root"], v.doc["root"])

    def test_the_layer_list_goes_by_parts_and_always_shows_the_selection(self):
        import vector as V
        v, c = self.v, self.c
        keep, V.TREE_PAGE = V.TREE_PAGE, 30
        try:
            v._tree_more = {}
            v._rebuild_tree()
            ids = [it.data(0, V.Qt.UserRole) for it in v._tree_items()]
            self.assertLess(len(ids), 200)
            deep = self.ns[3]["id"]
            self.assertNotIn(deep, ids)
            c.set_selection([deep])
            self.assertEqual([it.data(0, V.Qt.UserRole) for it in v.tree.selectedItems()], [deep])
            c.set_selection([self.ns[250]["id"]])                  # dentro de un grupo
            self.assertEqual([it.data(0, V.Qt.UserRole) for it in v.tree.selectedItems()], [self.ns[250]["id"]])
            more = next(it for it in v._tree_items() if it.data(0, V.MORE_ROLE) and it.parent().parent() is None)
            n = more.parent().childCount()
            v._tree_clicked(more, 0)
            app.processEvents()
            self.assertGreater(v.tree.topLevelItem(v.tree.topLevelItemCount() - 1).childCount(), n)
        finally:
            V.TREE_PAGE = keep

    def test_box_and_nodes(self):
        import vector_svg as VS
        a, b = self.VBG.content_box(self.v.doc), VS.content_bbox(self.v.doc)
        self.assertTrue(all(abs(x - y) < 12 for x, y in zip(a, b)), (a, b))
        self.assertEqual([n["id"] for n in VM.flat(self.v.doc["root"])], [n["id"] for n, _, _ in VM.walk(self.v.doc["root"])])

    def test_contours_of_a_big_layer_arrive_from_a_thread(self):
        import time
        import vector_technical as VTE
        import vector_technical_draw as TD
        v, c = self.v, self.c
        L = VTE.technical_layers(v.doc)[0]
        c.do("t", lambda tx: TD.add_entities(tx, v.doc, L, [{"type": "line", "a": [k * 9.0, 0.0], "b": [k * 9.0 + 3, 5.0]} for k in range(60)]))
        c.active_layer = L["id"]
        p = v.contours_panel
        p.refresh()
        end = time.monotonic() + 20
        while p.report is None and time.monotonic() < end:
            app.processEvents()
        self.assertEqual(len(p.report.items), 60)
        self.assertEqual(len(p.cards), 40)                          # de cuarenta en cuarenta
        p.highlight(55)
        self.assertGreater(len(p.cards), 55)


if __name__ == "__main__":
    unittest.main()
