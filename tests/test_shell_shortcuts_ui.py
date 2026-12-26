"""Los atajos en la ventana real: la fila del inicio, «Atajos ▴», la ventanita y la vuelta."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMenu  # noqa: E402

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import shell_shortcuts as K  # noqa: E402
import shell_shortcuts_ui as U  # noqa: E402

RING = {"name": "Anillo solitario", "target": "ws:jewelry", "section": "design", "start": {"kind": "new", "value": "sol6"}}
POST = {"name": "Post", "target": "vector", "start": {"kind": "new", "value": "Post cuadrado"}}


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.cfg = tempfile.mkdtemp()
        cls.ps = [mock.patch.object(A, "CFG_DIR", cls.cfg), mock.patch.object(A.Main, "load_models", lambda s: None),
                  mock.patch.object(A.Main, "check_update", lambda s, m: None), mock.patch.object(A.Shell, "remember_start", False)]
        for p in cls.ps:
            p.start()
        A.make_app()
        cls.sh = A.Shell()
        cls.sh.resize(1500, 900)
        cls.sh.show()
        QApplication.processEvents()
        cls.c = cls.sh.shortcuts

    @classmethod
    def tearDownClass(cls):
        cls.sh.close()
        for p in cls.ps:
            p.stop()
        shutil.rmtree(cls.cfg, True)

    def setUp(self):
        import ai_mode_ui as AMU
        self.sh._ent = EN.Entitlements(None)
        self.sh.apply_rights()
        AMU.set_mode(self.sh, "manual")
        self.c.store._put([])
        self.c.gone = None
        self.sh._open_trips = []
        self.said = []
        p = mock.patch.object(self.c, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.c.close_panel)

    def home(self, style="cards"):
        import shell_welcome as W
        import shell_welcome_host as WH
        self.sh.s.setValue(W.STYLE_KEY, style)
        WH.show(self.sh)
        return self.sh.welcome

    def names(self):
        return [x["name"] for x in K.Store(self.cfg).items]

    def edit(self, fn, ok=True):
        """La próxima ventanita la rellena `fn` y se acepta."""
        def run(d):
            fn(d)
            self.assertLessEqual(d.sizeHint().height(), 820)
            return QDialog.Accepted if ok else QDialog.Rejected
        return mock.patch.object(U.Editor, "exec", run)

    # ---- el inicio
    def test_only_in_manual_and_in_the_three_styles(self):
        import ai_mode_ui as AMU
        self.c.store.add(RING)
        for st in ("cards", "list", "diary"):
            row = self.home(st).my_row
            self.assertEqual([t.sid for t in row.tiles], [self.c.store.items[0]["id"]])
            self.assertTrue(row.plus.isVisibleTo(self.sh))
        AMU.set_mode(self.sh, "hybrid")
        self.assertIsNone(self.sh.welcome.my_row)
        self.assertTrue(self.c.button().isVisibleTo(self.sh))      # el de abajo, en todos los modos
        AMU.set_mode(self.sh, "manual")
        self.assertIsNotNone(self.sh.welcome.my_row)

    def test_a_click_goes_there_and_back(self):
        self.c.store.add(RING)
        self.home().my_row.tiles[0].clicked.emit()
        self.assertEqual((self.sh.env, K.way_back(self.sh), self.said), ("ws:jewelry", "Volver al inicio", []))
        self.c.back()
        self.assertIs(self.sh.stack.currentWidget(), self.sh.welcome)
        self.assertEqual(K.way_back(self.sh), "")

    def test_the_plus_at_home_asks_where(self):
        self.home()

        def fill(d):
            self.assertIsNone(d.shot)
            d.go_to("ws:jewelry")
            self.assertEqual(d.e_name.text(), "Joyería")
            d.start_btn["new"].setChecked(True)
            d.what.setCurrentIndex(d.what.findData("sol6"))
        with self.edit(fill):
            self.sh.welcome.my_row.plus.click()
        x = self.c.store.items[0]
        self.assertEqual((x["target"], x["start"]["value"], x["sub"]), ("ws:jewelry", "sol6", "Joyería · nuevo: Solitario, 6 garras"))
        self.assertEqual(len(self.sh.welcome.my_row.tiles), 1)     # sale al momento

    def test_a_very_long_name_does_not_widen_the_window(self):
        for _ in range(12):
            self.c.store.add({**RING, "name": "Un nombre larguísimo que no cabe en ningún sitio de esta pantalla"})
        for st in ("cards", "list", "diary"):
            w = self.home(st)
            QApplication.processEvents()
            self.assertLessEqual(w.minimumSizeHint().width(), 1200)
            self.assertEqual(len(w.my_row.tiles), 3 if st == "diary" else U.SHOWN)
            self.assertIn("12", w.my_row.manage.text())

    # ---- guardar la pantalla
    def test_menu_saves_what_is_on_screen(self):
        import shell_wiring as SW
        K.run(self.sh, RING)
        m = QMenu()
        SW.fill_space_menu(self.sh, m)
        self.assertEqual(m.actions()[0].text(), "Guardar esta pantalla como atajo…")

        def fill(d):
            self.assertFalse(d.shot.isNull())
            self.assertTrue(d.start_btn["copy"].isEnabled())
            d.e_name.setText("Mi anillo")
            d.start_btn["copy"].setChecked(True)
        with self.edit(fill):
            m.actions()[0].trigger()
        x = self.c.store.items[0]
        self.assertEqual((x["name"], x["section"], x["start"]["kind"]), ("Mi anillo", "design", "copy"))
        v = self.sh._ws_views()["ws:jewelry"]
        path, name = v.current_path(), v.doc["name"]
        with open(path, "rb") as f:
            was = f.read()
        self.assertTrue(self.c.open(x["id"]).ok)
        self.assertEqual(v.doc["name"], name + " (copia)")
        self.assertNotEqual(v.current_path(), path)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), was)
        self.c.back()                                              # vuelve al original, aunque sea el mismo sitio
        self.assertEqual(v.current_path(), path)

    def test_cancel_saves_nothing_and_change_keeps_what_it_does_not_know(self):
        K.run(self.sh, POST)
        with self.edit(lambda d: None, ok=False):
            self.c.new()
        self.assertEqual(self.names(), [])
        sid = self.c.store.add({**POST, "futuro": 7})["id"]
        with self.edit(lambda d: d.e_name.setText("Otro")):
            self.c.change(sid)
        self.assertEqual((self.names(), self.c.store.get(sid)["futuro"], self.c.store.get(sid)["start"]), (["Otro"], 7, POST["start"]))

    # ---- la lista de abajo
    def test_the_panel_opens_up_and_does_not_move_anything(self):
        K.run(self.sh, POST)
        self.c.store.add(RING)
        was = self.sh.stack.geometry()
        self.c.button().click()
        p = self.c.panel
        self.assertTrue(p.isVisible())
        self.assertEqual(self.sh.stack.geometry(), was)
        b = self.c.button()
        self.assertLessEqual(p.geometry().bottom(), b.mapToGlobal(QPoint(0, 0)).y())
        self.assertGreaterEqual(p.rows[0].height(), 44)            # se acierta con el dedo
        QTest.keyClick(p, Qt.Key_Escape)
        self.assertFalse(p.isVisible())
        self.sh.history_host.bar.set_narrow(True)
        self.assertEqual((b.text(), b.accessibleName()), ("", "Atajos"))
        self.sh.history_host.bar.set_narrow(False)

    def test_empty_says_what_it_is_for(self):
        K.run(self.sh, POST)
        self.c.show_panel()
        p = self.c.panel
        self.assertTrue(p.empty.isVisibleTo(p))
        self.assertIn("Guardar esta pantalla", p.b_add.text())

    def _drag(self, grip, dy):
        def ev(t, y, b):
            pos = QPointF(10, y)
            return QMouseEvent(t, pos, QPointF(grip.mapToGlobal(pos.toPoint())), Qt.LeftButton if t != QEvent.MouseMove else Qt.NoButton, b, Qt.NoModifier)
        QApplication.sendEvent(grip, ev(QEvent.MouseButtonPress, 10, Qt.LeftButton))
        QApplication.sendEvent(grip, ev(QEvent.MouseMove, 10 + dy, Qt.LeftButton))
        QApplication.processEvents()
        QApplication.sendEvent(grip, ev(QEvent.MouseButtonRelease, 10, Qt.NoButton))

    def test_drag_keys_remove_and_undo(self):
        for n in "ABC":
            self.c.store.add({**POST, "name": n})
        self.c.show_panel()
        QApplication.processEvents()
        p = self.c.panel
        self._drag(p.rows[0].grip, 2 * (U.ROW_H + 2))
        self.assertEqual(self.names(), ["B", "C", "A"])
        QApplication.processEvents()
        self._drag(p.rows[1].grip, 3)                              # un toque en el asa no abre ni mueve
        self.assertEqual((self.names(), p.isVisible()), (["B", "C", "A"], True))
        QTest.keyClick(p.rows[2], Qt.Key_Up, Qt.AltModifier)
        self.assertEqual(self.names(), ["B", "A", "C"])
        self.c.remove(self.c.store.items[0]["id"])
        self.assertEqual(self.names(), ["A", "C"])
        self.assertTrue(p.b_undo.isVisibleTo(p))
        p.b_undo.click()
        self.assertEqual(self.names(), ["B", "A", "C"])
        acts = [a.text() for a in self.c.build_menu(self.c.store.items[0]["id"]).actions() if a.text()]
        self.assertEqual(acts, ["Abrir", "Cambiar nombre, icono o cómo empieza…", "Mover antes", "Mover después", "Quitar el atajo"])

    def test_inicio_fijo_en_la_barra_en_atajos_y_en_ctrl_k(self):
        import shell_welcome_host as WH
        from actions import bind as AB
        b = self.sh.history_host.bar.home
        for env in ("events", "vector", "ws:engraving"):
            self.sh.switch(env)
            QApplication.processEvents()
            self.assertTrue(b.isVisible() and not b.isChecked(), env)
        self.assertEqual(self.sh.history_host.bar.layout().itemAt(0).widget(), b)
        QTest.mouseClick(b, Qt.LeftButton)
        self.assertTrue(WH.is_shown(self.sh) and b.isChecked())
        QTest.mouseClick(b, Qt.LeftButton)                          # ya estás: sigue marcado y no pasa nada
        self.assertTrue(WH.is_shown(self.sh) and b.isChecked())
        self.sh.switch("vector")
        self.assertFalse(b.isChecked())
        self.c.show_panel()                                         # sin atajos también sale, y no cuenta como uno
        p = self.c.panel
        self.assertTrue(p.home.isVisible() and not p.rows and not self.c.store.items)
        QTest.keyClick(p, Qt.Key_Down)
        self.assertTrue(p.home.hasFocus())
        QTest.keyClick(p.home, Qt.Key_Return)
        self.assertTrue(WH.is_shown(self.sh) and not p.isVisible())
        self.sh.switch("vector")
        self.c.store.add(POST)
        self.c.show_panel()
        self.assertLess(p.home.y(), p.scroll.y())                    # el primero, fuera de lo que se ordena
        QTest.mouseClick(p.home, Qt.LeftButton)
        self.assertTrue(WH.is_shown(self.sh))
        self.sh.switch("vector")
        next(e for e in AB.palette_entries() if e[1].split(" › ")[-1] == "Inicio")[3]()
        self.assertTrue(WH.is_shown(self.sh))

    def test_ctrl_k_finds_them_in_any_mode(self):
        import ai_mode_ui as AMU
        from actions import bind as AB
        AMU.set_mode(self.sh, "autonomous")
        self.c.store.add(POST)
        got = [e for e in AB.palette_entries() if e[1] == "Atajo › Post"]
        self.assertEqual(len(got), 1)
        got[0][3]()
        self.assertEqual(self.sh.env, "vector")

    # ---- lo que falta
    def test_missing_file_and_no_licence(self):
        gone = self.c.store.add({"name": "Marta", "target": "ws:jewelry", "start": {"kind": "file", "value": r"D:\Clientes\Marta.pfjewel"}})["id"]
        row = self.home().my_row
        self.assertIn("No encuentro", row.tiles[0].toolTip())
        self.assertFalse(self.c.open(gone).ok)
        self.assertEqual((self.sh.env, len(self.said)), ("ws:jewelry", 1))
        self.sh._ent = SimpleNamespace(allowed=lambda g, ahora=None: g in (D.env_grant("vector"), D.env_grant("forms")))
        locked, why = self.c.look(self.c.store.items[0])
        self.assertTrue(locked)
        self.assertIn("Te quedas en la pantalla de inicio", why)

    def test_what_cannot_be_saved_is_asked_and_staying_is_staying(self):
        K.run(self.sh, POST)
        v = self.sh.vector
        v.history.dirty = True
        sid = self.c.store.add(RING)["id"]
        with mock.patch("vector_model.save", side_effect=OSError(28, "No space left")), \
                mock.patch.object(self.c, "_ask_leave", return_value=False) as ask:
            self.assertIsNone(self.c.open(sid))
        ask.assert_called_once()
        self.assertIn("Vector", ask.call_args[0][0])
        self.assertEqual((self.sh.env, v.history.dirty), ("vector", True))
        self.assertTrue(self.c.open(sid).ok)                       # con sitio, se guarda y va
        self.assertFalse(v.history.dirty)
        with open(v.path, encoding="utf-8") as f:
            self.assertIn("root", json.load(f))

    def test_back_to_another_module_with_its_document(self):
        K.run(self.sh, POST)
        path = self.sh.vector.path
        self.sh.vector.save()
        self.c.open(self.c.store.add({**POST, "name": "Otro"})["id"])
        self.assertNotEqual(self.sh.vector.path, path)
        self.assertIn("Volver a Vector", K.way_back(self.sh))
        self.c.back()
        self.assertEqual(os.path.normcase(self.sh.vector.path), os.path.normcase(path))


if __name__ == "__main__":
    unittest.main()
