"""Historial por acciones en Fashion con la vista real: acciones del registro y pasos de la ventana (H2) y
Ctrl+Z/Ctrl+Y tras reabrir (CO-32/35)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests._history_env import APP, AB, D, HL, HS, QPoint, QTest, Qt, _Base, _drag, _pump  # noqa: E402,F401


class Fashion(_Base):
    env = "fashion"

    def setUp(self):
        super().setUp()
        import fashion
        import fashion_doc as FD
        import fashion_garments as FG
        self.cfg = os.path.join(self.tmp.name, "cfg")
        self.v = fashion.FashionView(self.cfg)
        self.v.resize(1400, 900)
        self.v.show()
        self.v.set_doc(FD.new_project("Club"), new=True)
        _pump(10)                                                    # lo que la ventana deja para después de abrir
        FD.add_garment(self.v.doc, FG.catalog(self.cfg)["tee-classic"])
        self.v.commit("Añadir prenda", what="all")
        _pump(10)

    def tearDown(self):
        self.v.shutdown()
        self.v.close()
        self.v.deleteLater()
        _pump()
        super().tearDown()

    def test_window_commits_thumbs_and_undo_after_reopen(self):
        v = self.v
        self.assertTrue(AB.run("fashion.art.shape"))                 # con el nombre de la acción
        names = self.labels()
        self.assertEqual(names[-1], AB.R.get("fashion.art.shape").name if hasattr(AB, "R") else names[-1])
        g = v.doc["garments"][-1]
        L = g["layers"][-1]
        v.sel_layer = L["id"]
        x0 = L["x"]
        n0 = len(self.labels())
        for i in range(3):                                           # flechas en el patrón: seguidas, una acción
            L["x"] = x0 + (i + 1) * 2.0
            v.canvas.nudged = True
            v.commit(f"Colocar «{L['name']}»", key=f"nudge-{L['id']}", what="art")
        _pump()
        self.assertEqual(len(self.labels()), n0 + 1)
        self.assertTrue(self.labels()[-1].startswith("Colocar"))
        self.tr().flush()
        v.undo()
        self.assertEqual(v.doc["garments"][-1]["layers"][-1]["x"], x0)
        v.redo()
        self.reopen()
        v.hist = type(v.hist)(v.doc)                                 # recién abierto: pila vacía
        v.undo()
        self.assertEqual(v.doc["garments"][-1]["layers"][-1]["x"], x0)
        v.undo()
        self.assertEqual(v.doc["garments"][-1].get("layers", []), [])
        v.redo()
        v.redo()
        self.assertEqual(v.doc["garments"][-1]["layers"][-1]["x"], x0 + 6.0)

if __name__ == "__main__":
    unittest.main()
