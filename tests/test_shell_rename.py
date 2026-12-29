"""Cambiar el nombre del trabajo en su sitio, con la ventana de verdad (`shell_rename`)."""
from __future__ import annotations

import os
from unittest import mock

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

import cinematics_shell as CS
import shell_rename as SRN
import shell_wiring as SW
import video_shell as VS
from tests.shell_frame_case import FrameCase, pump


class Rename(FrameCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {VS.ENV_VAR: "1", CS.ENV_VAR: "1"})
        cls.env.start()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.env.stop()
        VS.turn(False)

    def setUp(self):
        super().setUp()
        self.on()
        p = mock.patch("PySide6.QtWidgets.QInputDialog.getText", side_effect=AssertionError("ha salido una ventana"))
        p.start()
        self.addCleanup(p.stop)

    def edit(self):
        ed = self.sh.frame_c.renaming
        self.assertTrue(ed.isVisible())
        return ed

    def click_name(self):
        pump()
        b = self.sh.frame_c.b_name
        QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, QPoint(b.width() // 2, b.height() // 2))

    def test_every_module_writes_in_place(self):
        s, fc = self.sh, self.sh.frame_c
        for env in ("graphics", "vector", "flow", "fashion", "forms", "sculpt", "render", "video", "motion", "cinematics"):
            with self.subTest(env):
                if not s.switch(env):
                    self.fail("no entra")
                v = getattr(s, env)
                if env == "flow":
                    with mock.patch("flow.QInputDialog.getItem", side_effect=lambda *a: (a[3][0], True)):
                        v.new_document("multipage")
                pump()
                if not SW._doc_title(s, env):                # recién abierto: se le da nombre desde su menú
                    self.menu(env, v)
                    ed = self.edit()
                    ed.setText("Uno")
                    QTest.keyClick(ed, Qt.Key_Return)
                    pump()
                self.assertTrue(SW._doc_title(s, env))
                self.click_name()
                self.assertIsNone(fc.pop, (fc.name_x, fc.key(), fc.env, fc.b_name.width(), fc.b_name.text(), SW._doc_title(s, env)))
                ed = self.edit()
                ed.selectAll()
                QTest.keyClicks(ed, "Boda de prueba")
                QTest.keyClick(ed, Qt.Key_Return)
                pump()
                self.assertEqual(SW._doc_title(s, env), "Boda de prueba")
                self.assertEqual(fc.b_name.property("mcName")[0], "Boda de prueba")
                self.click_name()                            # Esc: el de antes
                ed = self.edit()
                ed.setText("Otra cosa")
                QTest.keyClick(ed, Qt.Key_Escape)
                self.assertEqual(SW._doc_title(s, env), "Boda de prueba")
                self.menu(env, v)                            # y el menú y Ctrl+K, en el mismo sitio
                if env in ("graphics", "render"):
                    self.sh.grab().save(os.path.join(os.environ.get("PF_CAP", self.cfg), env + "_nombre.png"))
                self.edit().finish(False)

    def menu(self, env, v):
        import fashion_layout as FL
        import flow_layout as FLL
        import graphics_layout as GL
        import vector_layout as VL
        m = {"graphics": GL, "vector": VL, "flow": FLL, "fashion": FL}.get(env)
        m.rename(v) if m else (v.front if env == "forms" else v).rename()

    def test_a_space_too(self):
        for ws in ("tattoo", "jewelry", "food"):
            with self.subTest(ws):
                self.sh.switch("ws:" + ws)
                pump()
                v, fc = self.sh.stack.currentWidget(), self.sh.frame_c
                ed = next(x for x in v.frame.header.findChildren(QLineEdit) if x.objectName() == "wsTitle")
                self.assertIsNone(SRN.target(self.sh))        # sin nada abierto no hay nombre que cambiar
                with mock.patch.object(v, "_rename", create=True):
                    ed.setEnabled(True)
                    ed.setText("Antes")
                    n, apply = SRN.target(self.sh)
                    self.assertEqual(n, "Antes")
                    self.assertTrue(SRN.here(v, n, apply))
                    e = self.edit()
                    e.setText("Después")
                    e.finish(True)
                    self.assertEqual(ed.text(), "Después")

    def test_arrow_opens_the_works(self):
        s, fc = self.sh, self.sh.frame_c
        s.switch("graphics")
        pump()
        b = fc.b_name
        QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, QPoint(b.width() - 12, b.height() // 2))
        self.assertIsNotNone(fc.pop)
        fc.close_pop()

    def test_file_names_are_not_touched(self):
        self.sh.switch("events")
        pump()
        self.assertIsNone(SRN.target(self.sh))
