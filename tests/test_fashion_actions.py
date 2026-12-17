"""FASHION: acciones en el registro común (actions/fashion.py) y su enlace con la ventana (fashion_actions)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402

# las teclas que FashionView y su lienzo ya tenían (no deben cambiar)
OLD_KEYS = {"Ctrl+S", "Ctrl+Z", "Ctrl+Y", "Ctrl+Shift+Z", "Delete", "Backspace"}


class Registro(unittest.TestCase):
    def test_valid_and_no_conflicts(self):
        acts = R.actions("fashion")
        self.assertGreater(len(acts), 30)
        self.assertEqual(R.conflicts(), [])
        self.assertEqual({k for a in acts for k in a.keys}, OLD_KEYS)
        self.assertTrue(all(a.via == "host" for a in acts if a.keys), "las teclas las pone la ventana")


class Ventana(unittest.TestCase):
    def test_bound_and_recipe_rollback(self):
        import fashion
        import fashion_doc as FD
        import fashion_garments as FG
        with tempfile.TemporaryDirectory() as cfg:
            v = fashion.FashionView(cfg)
            self.assertEqual(AB.missing("fashion"), [])
            v.set_doc(FD.new_project("Club"), new=True)
            g = FD.add_garment(v.doc, FG.catalog(cfg)["tee-classic"])
            v.commit("Añadir prenda", what="all")
            h = AB.history("fashion")
            tok = h.token()
            self.assertTrue(AB.run("fashion.art.shape"))
            self.assertTrue(AB.run("fashion.art.stripes"))
            g = v.doc["garments"][-1]
            self.assertEqual([L["type"] for L in g["layers"]], ["shape", "stripes"])
            self.assertTrue(AB.run("fashion.view.3d"))
            self.assertEqual(v.view_mode, "3d")
            self.assertTrue(h.rollback(tok))
            self.assertEqual(v.doc["garments"][-1].get("layers", []), [])
            v.undo()                                                     # el rollback es un paso más
            self.assertEqual(len(v.doc["garments"][-1]["layers"]), 2)
            self.assertIn("Club", h.describe())
            self.assertFalse(h.rollback(("otro", "{}")))                 # otro proyecto: no
            v.shutdown()
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()
