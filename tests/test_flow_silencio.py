"""Ninguna orden de FLOW se queda callada: si no hay nada que cambiar, lo dice y no apunta un paso vacío."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import flow  # noqa: E402
import flow_model as FM  # noqa: E402
import flow_store as FS  # noqa: E402


class Silencio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.v = v = flow.FlowView(self.tmp.name)
        self.addCleanup(v.deleteLater)
        doc = FM.new_document("Prueba", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=2)
        v.load_doc(doc, FS.doc_path(self.tmp.name, doc["id"]))
        self.addCleanup(v.shutdown)
        for _ in range(3):
            v.add_shape("rect")
        self.els = v.doc["pages"][v.page]["elements"]
        for i, e in enumerate(self.els):
            e.update(x=100.0 + 200 * i, y=100.0, w=80.0, h=80.0)
        v.commit("Colocar")

    def pick(self, *idx):
        self.v.canvas.sel = [self.els[i]["id"] for i in idx]

    def quiet(self, fn, words):
        n = len(self.v.hist.undo_stack)
        fn()
        self.assertEqual(len(self.v.hist.undo_stack), n)
        lab = self.v.canvas.__dict__.get("_aviso")
        self.assertIsNotNone(lab)
        self.assertIn(words, lab.text())

    def test_nothing_to_do(self):
        v = self.v
        self.pick(0, 1, 2)
        self.quiet(lambda: v.align("top"), "Ya está alineado")
        self.quiet(lambda: v.distribute("h"), "mismo hueco")
        self.quiet(v.ungroup_sel, "no es un grupo")
        self.pick(2)
        self.quiet(lambda: v.order("front"), "delante de todo")
        self.quiet(lambda: v.distribute("h"), "tres elementos")
        self.quiet(v.group_sel, "dos elementos")
        self.quiet(v.edit_story, "marco de texto")
        self.quiet(v.update_link, "enlazado")
        self.quiet(v.redo, "rehacer")
        self.pick()
        self.quiet(lambda: v.align("top"), "Elige antes")

    def test_article_buttons_need_a_selection(self):
        dlg = flow.StoryEditor(self.v, {"id": "s", "text": "Hola a todos", "runs": [], "frames": []})
        self.addCleanup(dlg.deleteLater)
        b = next(b for b in dlg.findChildren(flow.QPushButton) if b.text() == "Quitar formato")
        self.assertFalse(b.isEnabled())
        dlg.ed.selectAll()
        self.assertTrue(b.isEnabled())


if __name__ == "__main__":
    unittest.main()
