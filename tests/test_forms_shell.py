"""FORMS dentro del Shell: carril, puerta, menús, abrir archivos, historial, LIBRARY y qué pasa sin su motor."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

import brand_icons as BI  # noqa: E402
import entitlements as ENT  # noqa: E402
import shell_open as SO  # noqa: E402
import shell_wiring as SW  # noqa: E402
from actions import bind as AB  # noqa: E402
from forms import doc as D  # noqa: E402
from forms import store as ST  # noqa: E402
from tests import forms_parts as P  # noqa: E402

app = QApplication.instance() or QApplication([])


class EnElShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        import history_shell as HSH
        cls.addClassCleanup(HSH.stop)
        cls.old, A.CFG_DIR = A.CFG_DIR, os.path.join(cls.tmp.name, "cfg")
        cls.addClassCleanup(lambda: setattr(A, "CFG_DIR", cls.old))
        A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.addClassCleanup(cls.sh.deleteLater)
        cls.addClassCleanup(cls.sh.close)
        cls.v = cls.sh.forms
        cls.said = []
        cls.sh._notify = lambda _t, text: cls.said.append(text)
        cls.sh._entitlements = lambda: ENT.Entitlements(None)
        cls.sh.apply_rights()
        cls.v._warn = cls.v._info = cls.said.append
        cls.pk = cls.v.engine.packages
        assert not cls.v.engine.running                         # crear la ventana no arranca el motor

    def setUp(self):
        self.said.clear()
        self.v.engine.packages, self.v.own = self.pk, True
        self.v.new_doc()
        self.idle()
        self.sh.switch("events", quiet=True)
        self.starts = self.v.engine.starts

    def idle(self):
        end = time.time() + 60
        while time.time() < end:
            app.processEvents()
            if not self.v.busy:
                break
            time.sleep(.01)
        app.processEvents()
        self.assertFalse(self.v.busy)

    def no_engine(self):
        self.v.own, self.v.engine.packages = False, None
        self.v.look_engine()

    def saved(self, name="Placa"):
        d = D.new_form(name, P.plate()[0])
        ST.STORE.save(self.v.cfg, d)
        return ST.STORE.path_of(self.v.cfg, d["id"]), d["id"]

    def test_rail_for_everyone(self):
        self.assertNotIn("forms", BI.COMING)
        self.assertEqual(set(self.sh.rail.coming_buttons), {"sculpt"})
        ent = self.sh._entitlements
        self.addCleanup(lambda: (setattr(self.sh, "_entitlements", ent), self.sh.apply_rights()))
        self.sh._entitlements = lambda: ENT.Entitlements({"environment.events.access": None})
        self.sh.apply_rights()
        b = self.sh.env_btn["forms"]
        self.assertFalse(b.property("locked"))
        b.click()
        self.assertEqual(self.sh.env, "forms")
        self.assertIs(self.sh.stack.currentWidget(), self.v)
        self.assertEqual(self.v.engine.starts, self.starts)     # entrar tampoco lo arranca

    def test_without_engine_it_says_so(self):
        path, _ = self.saved("Intacta")
        with open(path, "rb") as f:
            before = f.read()
        self.no_engine()
        self.assertTrue(self.sh.switch("forms"))
        ui = self.v.ui
        self.assertEqual(ui.pages.currentIndex(), 1)
        self.assertIn("Falta el motor", ui.c_title.text())
        self.assertIn("intactas", ui.c_text.text())
        self.assertTrue(ui.c_soon.isHidden())
        self.assertFalse(any(s.isEnabled() for s in self.v.shortcuts))
        AB.run("forms.draw.rect")
        AB.run("forms.file.new")
        self.assertEqual(self.v.tool, "select")
        self.sh.open_in(None, path)
        self.assertIn("«Intacta» no se ha abierto", ui.c_file.text())
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        m = QMenu()
        SW._fill_photo_extras(self.sh, m)
        self.assertFalse(m.actions())                           # ninguna entrada que no haga nada
        self.sh.export_current()                                # y «Exportar» del carril dice por qué no
        self.assertIn("no puede exportar", self.said[-1])
        ui.c_again.click()
        self.assertIn("sigue sin estar", ui.c_where.text())
        self.assertEqual(self.v.engine.starts, self.starts)

    def test_in_the_exe_it_is_coming(self):
        sys.frozen = True
        try:
            self.v.look_engine()
            self.assertEqual(self.v.why, "frozen")
            self.assertIn("aún no funciona", self.v.ui.c_title.text())
            self.assertFalse(self.v.ui.c_soon.isHidden())
            self.assertTrue(self.v.ui.c_again.isHidden())
        finally:
            del sys.frozen
        self.v.look_engine()

    def test_library_knows_the_pieces(self):
        from library import catalog as C
        from library import link as LK
        from library import modules as LM
        path, _ = self.saved("Con origen")
        step = os.path.join(self.tmp.name, "origen.step")
        with open(step, "w") as f:
            f.write("ISO-10303-21;")
        a = LM.FormsAdapter(self.v.cfg)
        self.assertIn(path, a.files())
        doc = a.load(path)
        doc["parts"][0]["sources"] = [{"id": "s1", "path": step}]
        self.assertEqual(a.used(doc), [step])
        self.assertGreater(a.meta(doc)["operations"], 0)
        cat = C.Catalog.for_cfg(self.v.cfg, False)
        self.addCleanup(cat.close)
        for p in (step, path):
            aid = cat.add_asset(p)
            t = LK.open_target(cat, aid if isinstance(aid, str) else aid["id"])
            self.assertEqual((t.kind, t.env), ("env", "forms"), p)

    @unittest.skipUnless(P.HAS, P.WHY)
    def test_open_tab_menus_and_history(self):
        import history.live as HL
        path, pid = self.saved()
        self.assertTrue(self.sh.open_in(None, path))
        self.idle()
        self.assertEqual((self.sh.env, self.v.s.doc["id"]), ("forms", pid))
        self.assertEqual(SW._doc_title(self.sh, "forms"), "Placa")
        self.assertEqual(self.sh.tabs.tabs["forms"].name.text(), "Placa")
        self.assertEqual(SO.current_ref(self.sh), path)
        for fill, want in ((SW._fill_photo_extras, "Exportar la pieza"), (SW._fill_window_extras, "Atajos de FORMS")):
            m = QMenu()
            fill(self.sh, m)
            self.assertIn(want, " ".join(a.text() for a in m.actions()))
        # el historial del Shell: cambiar, deshacer con la pila vacía y volver
        tr = HL.tracker("forms")
        self.assertIsNotNone(tr)
        self.v.set_color("#112233")
        self.idle()
        tr.flush()
        self.v._set_doc(ST.STORE.load(self.v.cfg, pid) if not self.v.save_now() else None, False)     # como recién abierta
        self.idle()
        self.assertEqual(self.v.part["color"], "#112233")
        self.v.undo()
        self.idle()
        self.assertNotEqual(self.v.part.get("color"), "#112233")
        self.v.redo()
        self.idle()
        self.assertEqual(self.v.part["color"], "#112233")
        # el de las recetas de Academy
        h = AB.history("forms")
        tok = h.token()
        self.v.set_color("#445566")
        self.idle()
        self.assertTrue(h.rollback(tok))
        self.idle()
        self.assertEqual(self.v.part["color"], "#112233")
        self.v.undo()                                            # un paso más, que se deshace
        self.idle()
        self.assertEqual(self.v.part["color"], "#445566")

    @unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin ventanas")
    def test_numbers_are_the_measure_while_drawing(self):
        self.sh.resize(1500, 900)
        self.sh.show()
        self.addCleanup(self.sh.hide)
        self.sh.switch("forms")
        QTest.qWait(200)
        self.v.v.setFocus()
        self.v.set_tool("fillet")
        mode = self.v.v.layout3d.cams[self.v.v.layout3d.active].ortho
        QTest.keyClicks(self.v.v, "7")
        self.assertEqual(self.v.v._typed, "7")
        self.assertEqual(self.v.v.layout3d.cams[self.v.v.layout3d.active].ortho, mode)
        QTest.keyClick(self.v.v, Qt.Key_Escape)


if __name__ == "__main__":
    unittest.main()
