"""Historial por acciones en Vector con la vista real: pasos de la ventana (menús y arrastrar con el ratón, H2),
acción del registro, miniatura y Ctrl+Z/Ctrl+Y tras reabrir (CO-32/35)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests._history_env import AB, HL, QPoint, _Base, _drag, _pump  # noqa: E402,F401


class Vector(_Base):
    env = "vector"

    def setUp(self):
        super().setUp()
        import vector as V
        self.v = V.VectorView(os.path.join(self.tmp.name, "cfg"))
        self.v.resize(1400, 900)
        self.v.show()
        _pump(10)

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        _pump()
        super().tearDown()

    def _nodes(self):
        out = []

        def walk(n):
            if isinstance(n, dict):
                if n.get("type") == "rect":
                    out.append(n)
                for ch in n.get("children", []) or []:
                    walk(ch)
        walk(self.v.doc.get("root"))
        return out

    def test_window_steps_drag_thumbs_and_undo_after_reopen(self):
        import vector_model as VM
        import vector_ops as VO
        v = self.v
        c = v.canvas
        n0 = len(self._nodes())
        a = VM.rect(100, 100, 80, 80)
        c.do("Rectángulo", lambda tx: VO.add_node(tx, c.doc, a, c.active_layer))   # como la ventana
        self.assertEqual(self.labels()[-1], "Rectángulo")
        self.assertEqual(len(self.labels()), 2)                     # Abrir (sin el rectángulo) y Rectángulo
        c.set_selection([a["id"]])
        c.set_tool("select")
        _pump()
        p0 = QPoint(*[int(x) for x in c.to_screen(140, 140)])
        _drag(c, p0, p0 + QPoint(60, 30))                            # arrastrarlo con el ratón
        self.assertEqual(len(self.labels()), 3)
        moved = self.labels()[-1]
        self.assertTrue(AB.run("vector.edit.duplicate"))             # con el nombre de la acción
        self.assertEqual(self.labels()[-1], AB.R.get("vector.edit.duplicate").name)
        self.assertEqual(len(self._nodes()), n0 + 2)
        self.assertTrue(self.cursor()["thumb"])
        v.undo()
        self.assertEqual(len(self._nodes()), n0 + 1)
        self.assertEqual(self.cursor()["label"], moved)
        v.redo()
        self.assertEqual(len(self.labels()), 4)                      # deshacer y rehacer no apuntan de más
        self.reopen()
        v.history.clear()                                            # recién abierto: pila vacía
        v.undo()                                                     # sigue por el historial
        self.assertEqual(len(self._nodes()), n0 + 1)
        v.undo()
        v.undo()
        self.assertEqual(len(self._nodes()), n0)
        v.redo()
        v.redo()
        v.redo()
        self.assertEqual(len(self._nodes()), n0 + 2)


if __name__ == "__main__":
    unittest.main()
