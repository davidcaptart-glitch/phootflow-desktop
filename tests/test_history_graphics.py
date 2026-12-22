"""Historial por acciones en Graphics con la vista real: ratón, teclas y menús dejan su fila (H2), miniaturas,
Ctrl+Z/Ctrl+Y con la pila vacía siguen por el historial tras reabrir (CO-32/35). También el nombre por defecto
(`delta.describe`) y fundir los pasos seguidos de la misma clave."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests._history_env import APP, AB, D, HL, HS, QPoint, QTest, Qt, _Base, _drag, _pump  # noqa: E402,F401


class Delta(unittest.TestCase):
    def test_describe(self):
        a = {"pages": [{"elements": [{"id": "a", "x": 1, "y": 2, "w": 5, "fill": "#000"}]}]}
        b = {"pages": [{"elements": [{"id": "a", "x": 9, "y": 2, "w": 5, "fill": "#000"}]}]}
        self.assertEqual(D.describe(D.diff(a, b)), "Mover")
        c = {"pages": [{"elements": [{"id": "a", "x": 1, "y": 2, "w": 5, "fill": "#F00"}]}]}
        self.assertEqual(D.describe(D.diff(a, c)), "Cambiar el color")
        e = {"pages": [{"elements": a["pages"][0]["elements"] + [{"id": "b", "x": 0, "y": 0}]}]}
        self.assertEqual(D.describe(D.diff(a, e)), "Añadir")
        self.assertEqual(D.describe(D.diff(e, a)), "Eliminar")


class Merge(unittest.TestCase):
    def test_same_key_is_one_action(self):
        t = [1000.0]
        with tempfile.TemporaryDirectory() as root:
            st = HS.HistoryStore(root, clock=lambda: t[0])
            fid = st.file_for(key="x:1", module="flow")
            st.open(fid, {"x": 0})
            a = st.record(fid, {"x": 1}, label="Mover", key="move", merge=True)
            t[0] += 0.5
            b = st.record(fid, {"x": 2}, label="Mover", key="move", merge=True)
            self.assertEqual(a, b)
            self.assertEqual(st.state(a), {"x": 2})
            t[0] += 5                                               # pasado el tiempo, otra acción
            c = st.record(fid, {"x": 3}, label="Mover", key="move", merge=True)
            self.assertNotEqual(c, a)
            self.assertEqual(st.state(st.undo(fid) and st.active(fid)["cursor"]), {"x": 2})
            st.close()


class Graphics(_Base):
    env = "graphics"

    def setUp(self):
        super().setUp()
        import graphics
        self.v = graphics.GraphicsView(os.path.join(self.tmp.name, "cfg"))
        self.v.resize(1400, 900)
        self.v.show()
        self.v._show_editor()                                        # el editor a la vista (como al abrir un diseño)
        _pump(10)

    def tearDown(self):
        self.v.save_timer.stop()
        self.v.close()
        self.v.deleteLater()
        _pump()
        super().tearDown()

    def test_mouse_keys_menu_thumbs_and_undo_after_reopen(self):
        v = self.v
        ids0 = [e["id"] for e in v.d["elements"]]
        v.add_shape("rect")                                          # menú / panel de la ventana
        el = v.d["elements"][-1]
        it = v.items[el["id"]]
        x0 = el["x"]
        cv = v.canvas
        a = cv.mapFromScene(it.sceneBoundingRect().center())
        _drag(cv.viewport(), a, a + type(a)(60, 0))                  # arrastrar con el ratón
        self.assertGreater(el["x"], x0 + 20)
        self.assertEqual(self.labels()[-2:], ["Añadir", "Mover"])
        cv.setFocus()
        it.setSelected(True)
        QTest.keyClick(cv, Qt.Key_D, Qt.ControlModifier)             # tecla del registro (QShortcut): Duplicar
        _pump()
        self.assertEqual(self.labels()[-1], "Duplicar")
        self.assertEqual(len(self.labels()), 4)
        # miniaturas: la acción actual tiene la suya y una anterior también (Comparar con ahora)
        self.tr().flush()
        self.assertIsNotNone(self.st.thumb(self.cursor()["id"]))
        self.assertTrue(any(self.st.action(i)["thumb"] for i in self.st.chain(self.cursor()["id"])[:-1]))
        # el Ctrl+Z del módulo mueve el cursor
        moved_x = el["x"]
        v.undo()
        self.assertEqual(self.cursor()["label"], "Mover")
        self.assertEqual(len(v.d["elements"]), len(ids0) + 1)
        # cerrar y abrir: la pila en memoria vacía, Ctrl+Z sigue por el historial
        self.reopen()
        v.undo_st.clear()
        v.redo_st.clear()
        v.undo()
        self.assertAlmostEqual(v.d["elements"][-1]["x"], x0, places=3)
        self.assertEqual(self.cursor()["label"], "Añadir")
        self.assertEqual(v.undo_st, [])
        v.undo()                                                     # otra vez: antes de añadir
        self.assertEqual([e["id"] for e in v.d["elements"]], ids0)
        v.redo()
        v.redo()                                                     # rehacer, también desde el historial
        self.assertAlmostEqual(v.d["elements"][-1]["x"], moved_x, places=3)
        self.assertEqual(self.cursor()["label"], "Mover")           # «Duplicar» sigue para rehacer
        v.redo()
        self.assertEqual(self.cursor()["label"], "Duplicar")
        self.assertEqual(len(v.d["elements"]), len(ids0) + 2)

if __name__ == "__main__":
    unittest.main()
