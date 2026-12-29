"""«Volver a …» en el marco nuevo: en todos los módulos, espacios y Library (`shell_frame_back`)."""
from __future__ import annotations

import unittest
from unittest import mock

import shell_frame_back as BK
import shell_open as SO
import shell_shortcuts as K
from tests.shell_frame_case import FrameCase, pump

ENVS = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "forms", "sculpt", "render", "motion", "video", "cinematics")


class Back(FrameCase):
    def setUp(self):
        super().setUp()
        SO._trips(self.sh).clear()
        self.on()

    def travel(self, desde, destino, cb=None):
        self.assertTrue(self.sh.switch(destino), destino)
        SO._trips(self.sh).append({"desde": desde, "destino": destino, "ref": None, "label": SO._label(desde), "cb": cb})
        self.f.refresh()
        pump()

    def test_every_module_offers_it(self):
        envs = [e for e in ENVS if e in self.f.bar.buttons_]
        self.assertGreaterEqual(len(envs), 7)
        for env in envs:
            desde = "graphics" if env != "graphics" else "vector"
            self.travel(desde, env)
            b = self.f.b_back
            self.assertTrue(b.isVisible(), env)
            self.assertEqual(b.accessibleName(), f"Volver a {K.target_name(desde)}")
            self.assertIn(b, self.f.left.buttons())
            self.assertGreaterEqual(b.width(), b.sizeHint().width(), env)
            self.assertFalse(self.f.left.geometry().intersects(self.f.right.geometry()), env)
            SO._trips(self.sh).clear()
            self.f.refresh()
            self.assertFalse(b.isVisible(), env)

    def test_it_saves_and_goes_back(self):
        self.travel("graphics", "vector")
        with mock.patch.object(self.sh.shortcuts, "_safe", return_value=False):
            self.f.b_back.click()
            pump()
        self.assertEqual(self.sh.env, "vector")                          # no se ha podido guardar: se queda
        with mock.patch.object(self.sh.shortcuts, "_safe", return_value=True) as safe:
            self.f.b_back.click()
            pump(10)
        safe.assert_called_once()
        self.assertEqual((self.sh.env, SO.trip(self.sh)), ("graphics", None))
        self.assertFalse(self.f.b_back.isVisible())

    def test_only_there_and_over_when_back_alone(self):
        self.travel("graphics", "vector")
        self.sh.switch("flow")
        self.f.refresh()
        self.assertFalse(self.f.b_back.isVisible())
        self.assertIsNotNone(SO.trip(self.sh))                           # ha ido a otro sitio: el viaje sigue
        self.sh.switch("graphics")
        self.f.refresh()
        self.assertIsNone(SO.trip(self.sh))                              # ha vuelto por su cuenta

    def test_never_two(self):
        self.travel("graphics", "edits")
        self.assertTrue(self.f.b_back.isVisible())
        with mock.patch.object(self.sh.edits.banner_wrap, "isHidden", return_value=False):     # la suya, con lo que haya que decidir
            self.f.refresh()
            self.assertFalse(self.f.b_back.isVisible())

    def test_studio_says_it_in_the_note(self):
        self.travel("graphics", "studio")
        v, g = self.sh.studio, self.f.back_note
        self.assertTrue(self.f.b_back.isVisible() and g.isVisible())
        self.assertTrue(v.banner.isHidden())
        self.assertEqual(g.text.text(), "Tus ajustes se guardan solos.")
        g.shut.click()
        pump()
        self.assertFalse(g.isVisible())
        self.assertTrue(self.f.b_back.isVisible())                       # cerrar la nota no quita la vuelta
        self.f.set_on(False)
        pump()
        self.assertFalse(v.banner.isHidden())                            # sin el marco, la suya de siempre
        self.on()
        self.f.refresh()
        self.assertTrue(v.banner.isHidden())

    def test_vector_from_forms_says_what_it_is(self):
        import os

        import vector_model as VM
        v = self.sh.vector
        path = os.path.join(v.dir, "Caja · desplegado" + VM.EXT)
        VM.save(VM.new_document(300, 200, "Caja · desplegado"), path)
        self.sh.switch("graphics")
        self.assertTrue(self.sh.open_in("vector", path, "forms", True))
        pump()
        self.f.refresh()
        pump()
        self.assertTrue(v.vx_back.isHidden() and self.f.b_back.isVisible())
        self.assertIn("la pieza no cambia", self.f.back_note.accessibleName())
        self.assertTrue(self.f.root.rect().contains(self.f.back_note.geometry()))
        self.assertFalse(self.f.back_note.geometry().intersects(self.f.left.geometry()))

    def test_the_text_is_cut_before_the_selector_goes_down(self):
        self.travel("ws:brand", "graphics")
        d, b = self.sh.graphics.mc, self.f.b_back
        top = []
        for w in range(1700, 980, -60):
            self.sh.resize(w, 850)
            pump()
            self.f.place()
            up = d.sel.y() == self.f.left.y()
            top.append((b.text() != "Volver", up))
            self.assertTrue(d.sel.isVisible())
            self.assertFalse(d.sel.geometry().translated(d.sel.parentWidget().mapTo(self.f.root, d.sel.rect().topLeft())).intersects(self.f.left.geometry()) and up)
        self.assertIn((True, True), top)
        self.assertIn((False, True), top)                                # corto y con el selector arriba

    def test_library_and_a_space(self):
        self.assertTrue(self.sh.open_in("library", None, "graphics", True))
        self.f.refresh()
        self.assertTrue(self.f.b_back.isVisible())
        self.assertEqual(self.f.b_back.accessibleName(), "Volver a Graphics")
        SO._trips(self.sh).clear()
        self.travel("ws:brand", "vector")
        self.assertEqual(self.f.b_back.accessibleName(), "Volver a " + K.target_name("ws:brand"))

    def test_tab_and_a_small_window_keep_it(self):
        self.travel("graphics", "vector")
        self.f.tuck(True)
        pump()
        self.assertTrue(self.f.b_back.isVisible())
        self.f.tuck(False)
        self.sh.resize(1000, 700)
        pump()
        self.f.place()
        if self.root_width() < 1100:
            self.assertEqual(self.f.b_back.text(), "Volver")
        self.assertFalse(self.f.left.geometry().intersects(self.f.right.geometry()))

    def root_width(self):
        return self.f.root.width()


if __name__ == "__main__":
    unittest.main()
