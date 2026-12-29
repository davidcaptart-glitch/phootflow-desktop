"""LIBRARY enseña el dibujo de lo que se hace en VECTOR, GRAPHICS y FLOW, no solo su icono, y lo repinta si cambia."""
import os
import shutil
import tempfile
import time
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

import flow_model as FM
import flow_store as FS
import graphics_engine as G
import library_ui as LU
import vector_model as VM

app = QApplication.instance() or QApplication([])


class Documentos(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.got = {}
        self.t = LU.ThumbLoader()
        self.t.ready.connect(self.got.__setitem__)
        self.t.docs = True
        self.t.start()
        self.addCleanup(self.t.stop)

    def wait(self, n, secs=20):
        end = time.time() + secs
        while len(self.got) < n and time.time() < end:
            app.processEvents()
            time.sleep(.005)

    def design(self, bg):
        d = G.design_from_preset("Instagram cuadrado")
        G.ensure_pages(d)
        d["bg"] = bg
        G.sync_page(d)
        d["id"] = "uno"
        os.makedirs(os.path.join(self.dir, "diseños"), exist_ok=True)
        return G.save(d, os.path.join(self.dir, "diseños"))

    def drawing(self):
        from tests import sculpt_drawing
        return sculpt_drawing.character()

    def test_the_three_kinds_are_painted(self):
        v, f = os.path.join(self.dir, "uno.pfvector"), os.path.join(self.dir, "uno.pfflow")
        VM.save(self.drawing(), v)
        doc = FM.new_document("Uno", FM.MULTIPAGE, w=200, h=100, unit="mm", pages=2)
        el = G.shape_el({"w": 200, "h": 100}, "rect")
        el.update(x=10, y=10, w=60, h=60, fill="#0000FF")
        doc["pages"][0]["elements"].append(el)
        FS.save(self.dir, doc, f)
        for k, p in (("g", self.design("#FF0000")), ("v", v), ("f", f)):
            self.t.want(k, p)
        self.wait(3)
        self.assertEqual(set(self.got), {"g", "v", "f"})
        for im in self.got.values():
            self.assertEqual(max(im.width(), im.height()), self.t.px)
        self.assertEqual(QColor(self.got["g"].pixel(60, 60)).name(), "#ff0000")

    def test_it_is_painted_again_only_when_it_changes(self):
        p = self.design("#FF0000")
        self.t.want("g", p)
        self.wait(1)
        self.t.want("g", p)
        self.assertTrue(self.t.q.empty())
        self.got.clear()
        self.design("#0000FF")
        os.utime(p, (time.time() + 5,) * 2)
        self.t.want("g", p)
        self.wait(1)
        self.assertEqual(QColor(self.got["g"].pixel(60, 60)).name(), "#0000ff")

    def test_without_the_frame_they_keep_their_icon(self):
        self.t.docs = False
        self.t.want("g", self.design("#FF0000"))
        self.assertTrue(self.t.q.empty())

    def test_a_blank_page_keeps_its_icon(self):
        self.t.want("g", self.design("#FFFFFF"))
        self.wait(1, 2)
        self.assertEqual(self.got, {})

    def test_damaged_missing_or_other_json(self):
        bad = os.path.join(self.dir, "mal.pfvector")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{esto no")
        self.t.want("bad", bad)
        self.t.want("no", os.path.join(self.dir, "no.pfvector"))
        self.assertEqual(LU.doc_module(os.path.join(self.dir, "ajustes.json")), "")
        self.wait(1, 1)
        self.assertEqual(self.got, {})
        self.assertTrue(self.t.isRunning())


if __name__ == "__main__":
    unittest.main()
