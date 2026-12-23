"""SCULPT dentro del Shell: carril, puerta, abrir archivos, menús, pestaña, historial, a RENDER y LIBRARY."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

import brand_icons as BI  # noqa: E402
import entitlements as ENT  # noqa: E402
import shell_open as SO  # noqa: E402
import shell_wiring as SW  # noqa: E402
import vector_model as VM  # noqa: E402
from sculpt import doc as D  # noqa: E402
from sculpt import store as ST  # noqa: E402
from tests import sculpt_drawing as SD  # noqa: E402

app = QApplication.instance() or QApplication([])


class EnElShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import history_shell as HSH
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.addClassCleanup(HSH.stop)
        old, A.CFG_DIR = A.CFG_DIR, os.path.join(cls.tmp.name, "cfg")
        cls.addClassCleanup(setattr, A, "CFG_DIR", old)
        A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.addClassCleanup(cls.sh.deleteLater)
        cls.addClassCleanup(cls.sh.close)
        cls.v = cls.sh.sculpt
        cls.said = []
        cls.sh._notify = lambda _t, text: cls.said.append(text)
        cls.v._warn = cls.v._info = cls.said.append
        cls.drawing = os.path.join(cls.tmp.name, "Brote" + VM.EXT)
        VM.save(SD.character(), cls.drawing)

    def setUp(self):
        self.said.clear()
        self.sh._entitlements = lambda: ENT.Entitlements(None)
        self.sh.apply_rights()
        self.v.new_doc()
        self.sh.switch("events", quiet=True)

    def idle(self, view=None):
        end = time.time() + 60
        app.processEvents()
        while (view or self.v).busy and time.time() < end:
            app.processEvents()
            time.sleep(.005)
        app.processEvents()

    def test_en_el_carril_y_para_todos(self):
        self.assertIn("sculpt", BI.MODULES)
        self.assertEqual(self.sh.rail.coming_buttons, {})
        self.sh._entitlements = lambda: ENT.Entitlements({"environment.events.access": None})
        self.sh.apply_rights()
        b = self.sh.env_btn["sculpt"]
        self.assertFalse(b.property("locked"))
        b.click()
        self.assertEqual(self.sh.env, "sculpt")
        self.assertIs(self.sh.stack.currentWidget(), self.v)
        self.sh.export_current()                                # sin figura, lo dice
        self.assertIn("trae un dibujo", self.v.ui.toast.text())

    def test_un_dibujo_su_pestana_y_sus_menus(self):
        self.assertTrue(self.sh.open_in("sculpt", self.drawing, "vector"))
        self.idle()
        self.assertEqual((self.sh.env, len(self.v.model.doc["parts"])), ("sculpt", 15))
        self.assertTrue(self.v.step)                            # lo primero, la profundidad
        self.assertEqual(self.sh.tabs.tabs["sculpt"].name.text(), "Brote")
        for fill, want in ((SW._fill_photo_extras, "Enviar la figura a RENDER"), (SW._fill_window_extras, "Atajos de SCULPT")):
            m = QMenu()
            fill(self.sh, m)
            self.assertIn(want, " ".join(a.text() for a in m.actions()))
        self.v.save_now(wait=True)
        path = SO.current_ref(self.sh)
        self.assertTrue(path.endswith(".pfsculpt"))
        # desde fuera, por su extensión
        self.v.new_doc()
        self.sh.switch("events", quiet=True)
        self.assertTrue(self.sh.open_in(None, path))
        self.idle()
        self.assertEqual((self.sh.env, self.v.path()), ("sculpt", path))
        import history.live as HL
        self.assertIsNotNone(HL.tracker("sculpt").current()[0])
        self.assertEqual(self.said, [])

    def test_a_render_con_vuelta(self):
        self.sh.open_in("sculpt", self.drawing, "vector")
        self.idle()
        rv = self.sh.render

        def until(ok):
            end = time.time() + 60
            while not ok() and time.time() < end:
                app.processEvents()
                time.sleep(.005)
            self.assertTrue(ok(), self.said)
        self.v.to_render()
        until(lambda: self.sh.env == "render" and not rv.empty)
        (mid, model), = rv.doc["models"].items()
        self.assertEqual({k: model["source"][k] for k in ("kind", "item", "linked")}, {"kind": "figure", "item": self.v.model.doc["id"], "linked": True})
        self.assertEqual(rv.states[mid], "ok")
        # cambia aquí: allí avisa; y al volver a enviarla se pone al día, no llega otra
        SO.go_back(self.sh, False)
        self.v.select(self.v.model.doc["parts"][0]["id"])
        self.v.change("Color de la parte", color="#123456")
        self.idle()
        self.v.save_now(wait=True)
        rv.check_links()
        self.assertEqual(rv.states[mid], "modified")
        self.v.to_render()
        until(lambda: self.sh.env == "render" and rv.states.get(mid) == "ok")
        self.assertEqual(list(rv.doc["models"]), [mid])
        self.assertEqual(SO.trip(self.sh)["desde"], "sculpt")
        SO.go_back(self.sh, False)
        self.assertEqual(self.sh.env, "sculpt")

    def test_teclas(self):
        """Los atajos, con el teclado: si el menú del Shell tuviera la misma tecla, no llegaría ninguna."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.sh.show()
        self.addCleanup(self.sh.hide)
        self.sh.activateWindow()
        self.sh.open_in("sculpt", self.drawing, "vector")
        self.idle()
        v = self.v
        v.set_step(False)
        v.select(v.model.doc["parts"][0]["id"])
        v.viewer.setFocus()
        QTest.keyClick(self.sh, Qt.Key_G)
        QTest.keyClick(self.sh, Qt.Key_G)                       # otra vez no lo suelta
        self.assertEqual(v.kind, "grab")
        px = v.viewer.px
        QTest.keyClick(self.sh, Qt.Key_BracketRight)
        self.assertGreater(v.viewer.px, px)
        v.flip(v.sel, "visible")
        self.idle()
        n = len(v.history.done)
        self.assertGreater(n, 0)
        QTest.keyClick(self.sh, Qt.Key_Z, Qt.ControlModifier)
        self.idle()
        self.assertEqual(len(v.history.done), n - 1)
        QTest.keyClick(self.sh, Qt.Key_Y, Qt.ControlModifier)
        self.idle()
        self.assertEqual(len(v.history.done), n)
        QTest.keyClick(self.sh, Qt.Key_S, Qt.ControlModifier)
        end = time.time() + 20
        while not v.versions() and time.time() < end:
            app.processEvents()
            time.sleep(.01)
        self.assertEqual(len(v.versions()), 1)

    def test_library(self):
        from library import catalog as C
        from library import link as LK
        from library import modules as LM
        from sculpt import source as S
        m = D.Model(*D.from_drawing(S.read(self.drawing)))
        ST.save(self.v.cfg, m)
        a = LM.SculptAdapter(self.v.cfg)
        path = ST.STORE.path_of(self.v.cfg, m.doc["id"])
        self.assertIn(path, a.files())
        doc = a.load(path)
        self.assertEqual((a.used(doc), a.meta(doc)), ([self.drawing], {"parts": 15}))
        cat = C.Catalog.for_cfg(self.v.cfg, False)
        self.addCleanup(cat.close)
        aid = cat.add_asset(path)
        t = LK.open_target(cat, aid if isinstance(aid, str) else aid["id"])
        self.assertEqual((t.kind, t.env), ("env", "sculpt"))


if __name__ == "__main__":
    unittest.main()
