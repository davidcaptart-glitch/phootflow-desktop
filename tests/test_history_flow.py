"""Historial por acciones en Flow con la vista real: Ctrl+K, flechas y arrastre del lienzo (H2), miniaturas y
Ctrl+Z/Ctrl+Y tras reabrir (CO-32/35)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests._history_env import APP, AB, D, HL, HS, QPoint, QTest, Qt, _Base, _drag, _pump  # noqa: E402,F401


class Flow(_Base):
    env = "flow"

    def setUp(self):
        super().setUp()
        import flow
        import flow_model as FM
        import flow_store as FS
        self.cfg = os.path.join(self.tmp.name, "cfg")
        self.v = flow.FlowView(self.cfg)
        self.v.resize(1400, 900)
        self.v.show()
        doc = FM.new_document("Álbum", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=2)
        self.v.load_doc(doc, FS.doc_path(self.cfg, doc["id"]))
        _pump(10)

    def tearDown(self):
        self.v.shutdown()
        self.v.close()
        self.v.deleteLater()
        _pump()
        super().tearDown()

    def els(self):
        return self.v.doc["pages"][self.v.page]["elements"]

    def test_mouse_keys_thumbs_and_undo_after_reopen(self):
        v = self.v
        self.assertTrue(AB.run("flow.add.rect"))                     # Ctrl+K / receta: con el nombre de la acción
        el = self.els()[-1]
        v.canvas.sel = [el["id"]]
        x0 = el["x"]
        n0 = len(self.labels())
        v.canvas.setFocus()
        for _ in range(3):                                           # flechas del lienzo: seguidas, una acción
            QTest.keyClick(v.canvas, Qt.Key_Right)
        _pump()
        self.assertGreater(self.els()[-1]["x"], x0)
        self.assertEqual(len(self.labels()), n0 + 1)
        self.assertEqual(self.labels()[-1], "Mover")
        # ratón: arrastrar el elemento en el lienzo
        c = v.canvas
        e = self.els()[-1]
        o = c.page_origin(v.page)
        a = QPoint(round((e["x"] + e["w"] / 2 + o.x()) * c.scale + c.off.x()),
                   round((e["y"] + e["h"] / 2 + o.y()) * c.scale + c.off.y()))
        x_key = e["x"]
        _drag(c, a, a + QPoint(40, 30))
        self.assertGreater(self.els()[-1]["x"], x_key)
        self.assertEqual(self.labels()[-2:], ["Mover", "Mover"])
        self.assertEqual(len(self.labels()), n0 + 2)
        self.tr().flush()
        self.assertIsNotNone(self.st.thumb(self.cursor()["id"]))
        x1 = self.els()[-1]["x"]
        v.undo()                                                     # pila del módulo
        self.assertEqual(self.cursor()["state_sha"],
                         HS.sha(HS.canon(json_state(AB.history("flow")))))
        self.reopen()
        import flow_history as FH
        v.hist = FH.History(v.doc)                                   # recién abierto: pila vacía
        v.undo()                                                     # el Mover de las flechas
        self.assertEqual(self.els()[-1]["x"], x0)
        self.assertFalse(v.hist.can_undo())                          # sigue por el historial, no por la pila
        v.undo()                                                     # antes de añadir el rectángulo
        self.assertEqual(self.els(), [])
        v.redo()
        v.redo()
        v.redo()
        self.assertEqual(self.els()[-1]["x"], x1)


def json_state(h):
    import json
    return json.loads(h.token()[1])

if __name__ == "__main__":
    unittest.main()
