"""Abrir y guardar PSD desde la ventana de EDITS (D-431), con la vista real y archivos sintéticos."""
import os
import tempfile
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
import tests.psd_factory as F
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtWidgets import QApplication

import edits_psd as EP
import edits_psd_ui as EPU
from actions import bind as AB


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])

    def setUp(self):
        import edits
        self.d = tempfile.mkdtemp()
        self.v = edits.EditsView(tempfile.mkdtemp())
        self.addCleanup(self.v.shutdown)
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.layer(p, F.disc(120, 120, (250, 60, 40)), "Círculo", 40, 30)
        F.text(p, "Hola", 200, 200, 40)
        self.psd = F.save(p, os.path.join(self.d, "Cartel.psd"))
        self.reps, self.warns = [], []
        for name, fn in (("_report", lambda v, r: self.reps.append(r)), ("_warn", lambda v, t, m: self.warns.append(m))):
            q = mock.patch.object(EPU, name, fn)
            q.start()
            self.addCleanup(q.stop)

    def wait(self, cond, s=30):
        end = time.time() + s
        while time.time() < end:
            self.qa.processEvents()
            if cond():
                return
            time.sleep(0.01)
        self.fail("no ha acabado")

    def idle(self):
        self.wait(lambda: self.v._psd_task is None)

    def test_open_then_save(self):
        with mock.patch.object(EPU, "_ask_open", lambda v, s: self.psd):
            AB.run("edits.file.open_psd")
        self.idle()
        self.assertEqual((len(self.reps), self.warns), (1, []))
        self.assertEqual(self.v.folder, self.d)
        self.wait(lambda: self.v.doc is not None and self.v.base is not None)
        self.assertEqual([l["name"] for l in self.v.doc["layers"]], ["Círculo", EP.MERGED, "Hola"])
        out = os.path.join(self.d, "Edits", "Otro")
        with mock.patch.object(EPU, "_ask_save", lambda v, s: out):
            AB.run("edits.file.save_psd")
        self.idle()
        self.assertEqual(len(self.reps), 2, self.warns)
        self.assertTrue(os.path.getsize(out + ".psd") > 1000)
        from psd_tools import PSDImage
        self.assertEqual([l.name for l in PSDImage.open(out + ".psd")], ["Fondo", "Círculo", "Hola"])

    def test_drop_opens_a_document(self):
        m = QMimeData()
        m.setUrls([QUrl.fromLocalFile(self.psd)])
        e = mock.Mock(mimeData=lambda: m)
        self.v.dropEvent(e)
        e.acceptProposedAction.assert_called()
        self.wait(lambda: self.reps)
        self.assertIn("nuevo", self.v.status.text())

    def test_errors_and_cancel_are_told(self):
        bad = os.path.join(self.d, "malo.psd")
        with open(bad, "wb") as f:
            f.write(b"nada")
        EPU.open_psd(self.v, bad)
        self.idle()
        self.assertIn("malo.psd", self.warns[0])
        EPU.open_psd(self.v, self.psd)
        self.v._psd_task.stop.set()
        self.idle()
        self.assertEqual((len(self.warns), self.reps), (1, []))
        self.assertIn("cancelado", self.v.status.text())

    def test_free_version(self):
        import free_export_ui as FEU
        EPU.open_psd(self.v, self.psd)
        self.idle()
        self.wait(lambda: self.v.doc is not None)
        with mock.patch.object(FEU, "deny", lambda *a: True), mock.patch.object(EPU, "_ask_save") as ask:
            EPU.save_psd(self.v)
        ask.assert_not_called()

    def test_report_window(self):
        import interchange_ui
        _, _, rep = EP.import_psd(self.psd, self.d)
        dlg = interchange_ui.ReportDialog(rep)
        self.assertIn("falta comprobarlo", dlg.text.toPlainText())
        dlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
