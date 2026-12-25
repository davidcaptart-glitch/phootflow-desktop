"""La entrada en pantalla (`entrada_ui.EntryScreen`): el paso 1 manda, «Lo demás, como recomiendas», quien ya usaba
PhootFlow, nada baja hasta pulsar, caras encendidas y el resumen con «Cambiar»."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import entrada as EN  # noqa: E402
import entrada_descargas as ED  # noqa: E402
import entrada_ui as EU  # noqa: E402
from storage import config as SC  # noqa: E402
from storage import setup as SU  # noqa: E402


class EntryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.s = QSettings(os.path.join(self.tmp, "s.ini"), QSettings.IniFormat)
        ED._ONE.pop(self.cfg, None)
        self.calls = []
        ED.shared(self.cfg).ensure = lambda mid, cfg, progress=None: self.calls.append(mid)

    def make(self, kind="new"):
        scr = EU.EntryScreen(self.s, self.cfg, None, kind)
        scr.resize(1366, 860)
        self.addCleanup(scr.deleteLater)
        return scr

    def test_step_one_is_required(self):
        scr = self.make()
        self.assertEqual(scr.current(), "where")
        self.assertFalse(scr.go_btn.isEnabled())
        self.assertFalse(scr.cols.below.isVisibleTo(scr))
        scr.storage.cards["local"].click()
        self.assertEqual(SU.mode(SC.load(self.cfg)), "local")
        self.assertTrue(scr.go_btn.isEnabled())
        self.assertTrue(scr.cols.below.isVisibleTo(scr))
        scr.next()
        self.assertEqual(scr.current(), "look")
        self.assertEqual(scr.go_btn.text(), "Aceptar lo recomendado ›")
        scr._pick_look("list")
        self.assertEqual(scr.go_btn.text(), "Siguiente ›")      # cambió algo
        scr.next()
        self.assertEqual(self.s.value("welcome_style"), "list")

    def test_account_first_only_with_a_server(self):
        """D-440: con servidor de cuentas, lo primero es entrar o crearla; sin red se sigue; sin servidor, no sale."""
        self.assertNotIn("account", self.make().keys)
        import cuenta_phootflow as CP
        CP.write_config(self.cfg, "https://cuentas.example.test")
        scr = self.make()
        self.assertEqual(scr.current(), "account")
        self.assertTrue(scr.go_btn.isEnabled())                     # sin entrar también se sigue
        scr.next()
        self.assertEqual(scr.current(), "where")
        scr.prev()
        self.assertEqual(scr.current(), "account")

    def test_rest_as_recommended_then_start(self):
        scr = self.make()
        scr.storage.cards["hybrid"].click()
        scr.rest.click()
        self.assertEqual(scr.current(), "done")
        self.assertEqual(self.s.value("ai/mode"), "hybrid")
        self.assertTrue(EU._truthy(self.s.value(EN.FACES_KEY)))   # D-348
        self.assertEqual(scr.done_list.count(), 7)
        done = []
        scr.finished.connect(lambda: done.append(1))
        scr.go_btn.click()
        self.assertEqual(done, [1])
        self.assertTrue(EN.finished(self.s))
        self.assertEqual(self.calls, [])                          # nada se ha descargado

    def test_nothing_downloads_until_pressed(self):
        scr = self.make()
        scr.storage.cards["local"].click()
        scr.go("ai")
        self.assertTrue(scr.pack_checks["basic"].isChecked())
        self.assertEqual(scr.dl_btn.text(), "Descargar 173 MB")
        self.assertEqual(self.calls, [])
        scr.dl_btn.click()
        ED.shared(self.cfg).thread.join(5)
        self.assertEqual(self.calls, list(ED.pack("basic")[3]))

    def test_returning_person_keeps_what_they_had(self):
        self.s.setValue("first_run/done", "1")
        self.s.setValue("welcome_style", "search")
        self.s.setValue("ai/mode", "manual")
        self.assertEqual(EN.at_open(self.s, self.cfg), "returning")
        scr = self.make("returning")
        self.assertEqual(scr.current(), "notice")
        scr.notice_rev.click()
        self.assertEqual(scr.current(), "where")
        scr.storage.cards["local"].click()
        scr.next()
        self.assertEqual(scr.current(), "done")                   # el resto, como lo tenía
        scr.finish()
        self.assertEqual(self.s.value("welcome_style"), "search")
        self.assertEqual(self.s.value("ai/mode"), "manual")
        self.assertIsNone(EN.at_open(self.s, self.cfg))

    def test_change_from_summary_and_privacy(self):
        scr = self.make()
        scr.storage.cards["local"].click()
        scr.go("privacy")
        self.assertTrue(scr.w_faces.isChecked())
        self.assertIn("39 MB", scr.faces_lbl.text())
        scr._answer("none")
        scr.next()
        import insights_consent as IC
        self.assertFalse(IC.needs_asking(self.cfg))
        self.assertEqual(scr.current(), "done")
        rows = [scr.done_list.itemAt(i).widget() for i in range(scr.done_list.count())]
        from PySide6.QtWidgets import QPushButton
        rows[2].findChild(QPushButton).click()                    # «Cómo se ve» › Cambiar
        self.assertEqual(scr.current(), "look")

    def test_watermark_and_name(self):
        scr = self.make()
        scr.storage.cards["local"].click()
        scr.go("deliver")
        scr.w_name.setText("Ana Luz")
        scr.w_mark.set_current("high")
        scr.next()
        from collab.transport import protection_prefs as PPF
        self.assertEqual(PPF.defaults(self.cfg)["gallery"], "high")
        self.assertEqual(self.s.value("user_name"), "Ana Luz")


if __name__ == "__main__":
    unittest.main()
