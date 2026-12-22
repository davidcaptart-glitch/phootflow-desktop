"""FLOW: acciones en el registro común (actions/flow.py) y su enlace con la ventana (flow_actions)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
from PySide6.QtGui import QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402

# lo que ya pone la ventana (QShortcut del editor) y el lienzo (Supr y Retroceso borran lo elegido)
CANVAS_KEYS = {"Delete", "Backspace"}


def _norm(k: str) -> str:
    return QKeySequence(k).toString(QKeySequence.PortableText)


class Registro(unittest.TestCase):
    def test_valid_and_no_conflicts(self):
        acts = R.actions("flow")
        self.assertGreater(len(acts), 50)
        self.assertEqual(R.conflicts(), [])
        self.assertTrue(all(a.via == "host" for a in acts if a.keys), "las teclas las pone la ventana")


class Ventana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import flow
        import flow_model as FM
        import flow_store as FS
        cls.cfg = tempfile.mkdtemp()
        cls.v = flow.FlowView(cls.cfg)
        doc = FM.new_document("Álbum de prueba", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=2)
        cls.v.load_doc(doc, FS.doc_path(cls.cfg, doc["id"]))

    @classmethod
    def tearDownClass(cls):
        cls.v.shutdown()
        cls.v.deleteLater()

    def test_all_bound(self):
        self.assertEqual(AB.missing("flow"), [])
        host = [a.id for a in R.actions("flow") if a.via == "host"]
        self.assertEqual([aid for aid in host if AB.handler(aid) is None], [])

    def test_keys_are_the_windows(self):
        win = {_norm(s.key().toString(QKeySequence.PortableText)) for s in self.v.editor.findChildren(QShortcut)}
        reg = {_norm(k) for a in R.actions("flow") for k in a.keys}
        self.assertEqual(reg - {_norm(k) for k in CANVAS_KEYS}, win)

    def test_run_and_recipe_rollback(self):
        v = self.v
        h = AB.history("flow")
        tok = h.token()
        n = len(v.doc["pages"][v.page]["elements"])
        self.assertTrue(AB.run("flow.add.title"))
        self.assertTrue(AB.run("flow.add.rect"))
        self.assertEqual(len(v.doc["pages"][v.page]["elements"]), n + 2)
        self.assertTrue(AB.run("flow.page.add"))
        self.assertEqual(len(v.doc["pages"]), 3)
        v.canvas.sel = [v.doc["pages"][v.page]["elements"][-1]["id"]] if v.doc["pages"][v.page]["elements"] else []
        self.assertTrue(h.rollback(tok))
        self.assertEqual(len(v.doc["pages"]), 2)
        self.assertEqual(h.token(), tok)
        v.undo()                                                     # el rollback es un paso más
        self.assertEqual(len(v.doc["pages"]), 3)
        v.redo()
        self.assertIn("Álbum de prueba", h.describe())
        self.assertFalse(h.rollback(("otro", "{}")))                 # otro documento: no

    def test_delete_selected(self):
        v = self.v
        AB.run("flow.add.ellipse")
        el = v.doc["pages"][v.page]["elements"][-1]
        v.canvas.sel = [el["id"]]
        self.assertTrue(AB.run("flow.edit.delete"))
        self.assertNotIn(el["id"], [e["id"] for e in v.doc["pages"][v.page]["elements"]])


if __name__ == "__main__":
    unittest.main()
