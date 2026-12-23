"""Registro de errores en la ventana: aviso, «Enviar informe», informes guardados, Ajustes › Privacidad y Qt.
Sin red: nada se envía (solo se marca)."""
import os
import shutil
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402

import errores  # noqa: E402
import errores_ui as EU  # noqa: E402

app = QApplication.instance() or QApplication([])


def _boom():
    raise RuntimeError("falló C:\\Users\\Ana\\Boda\\a.ARW")


class UI(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="pf_err_ui_")
        os.environ["PHOOTFLOW_ERRORES_DIR"] = os.path.join(self.root, "errores")
        self.hooks = (sys.excepthook, threading.excepthook)
        threading.excepthook = lambda a: None
        errores.install(fault=False)
        errores.set_context(entorno="studio")

    def tearDown(self):
        errores.uninstall()
        sys.excepthook, threading.excepthook = self.hooks
        os.environ.pop("PHOOTFLOW_ERRORES_DIR", None)
        shutil.rmtree(self.root, ignore_errors=True)

    def _crash_in_thread(self):
        t = threading.Thread(target=_boom)
        t.start()
        t.join()

    def test_aviso_desde_un_hilo(self):
        host = EU.install(None)
        self._crash_in_thread()
        app.processEvents()
        self.assertIsNotNone(host.notice)
        self.assertTrue(host.notice.isVisible())
        self.assertTrue(host.notice.b_send.isVisibleTo(host.notice))       # apagado = «Enviar informe»
        host.notice.close()

    def test_enviar_marca_y_limpia(self):
        self._crash_in_thread()
        rep = errores.pending()[0]
        d = EU.SendDialog(rep)
        d.comment.setPlainText("exportaba D:\\Clientes\\Pepe, escribid a pepe@x.es")
        d.auto.setChecked(True)
        d.accept()
        r = errores.cola.get(rep["id"])
        self.assertTrue(r["para_enviar"])
        self.assertNotIn("Pepe", r["comentario"])
        self.assertNotIn("pepe@", r["comentario"])
        self.assertTrue(errores.sending())

    def test_encendido_marca_sin_preguntar(self):
        self._crash_in_thread()
        rep = errores.pending()[0]
        errores.set_sending(True)
        n = EU.Notice(rep)
        self.assertFalse(n.b_send.isVisibleTo(n))
        self.assertTrue(errores.cola.get(rep["id"])["para_enviar"])
        self.assertIn("STUDIO", EU.module_name(rep))

    def test_informes_guardados(self):
        self._crash_in_thread()
        try:
            {}["x"]
        except KeyError as e:
            errores.report(e)
        d = EU.ReportsDialog(ask=False)
        self.assertEqual(d.list.count(), 2)
        self.assertIn('"tipo"', d.text.toPlainText())
        self.assertNotIn("Ana", d.text.toPlainText())
        d._delete_one()
        self.assertEqual(d.list.count(), 1)
        d._delete_all()
        self.assertEqual(d.list.count(), 0)
        self.assertEqual(errores.pending(), [])

    def test_ajustes(self):
        import app_settings_ui as ASU
        page = ASU.Page("privacy")
        rows = EU.SettingsRows(page)
        rows.ask = False
        self.assertFalse(rows.toggle.isChecked())           # apagado por defecto
        rows.toggle.click()
        self.assertTrue(errores.sending())
        rows.toggle.click()
        self.assertFalse(errores.sending())
        old = errores.report_id()
        self.assertTrue(rows.l_id.toolTip() == old)
        rows._new_id()
        self.assertNotEqual(errores.report_id(), old)
        self._crash_in_thread()
        rows.refresh()
        self.assertEqual(rows.l_count.text(), "1 informe")
        rows._clear()
        self.assertEqual(rows.l_count.text(), "Ninguno")
        rows._copy()
        self.assertEqual(QApplication.clipboard().text(), errores.report_id())

    def test_un_solo_interruptor_en_ajustes(self):
        import app_settings_ui as ASU
        import insights_consent as IC
        cfg = errores.cola.cfg_dir()
        scr = ASU.SettingsScreen(cfg)
        self.assertNotIn("diagnostics", scr.w_insights)     # D-148: no hay dos
        self.assertNotIn("insights_diagnostics", scr.rows_by_key)
        scr.w_errors.click()
        self.assertTrue(IC.perms(cfg)["diagnostics"])
        scr.w_insights["usage"].click()                     # tocar otro permiso no lo apaga
        self.assertTrue(IC.perms(cfg)["diagnostics"] and IC.perms(cfg)["usage"])
        self.assertIn("Texto", scr.l_insights.text())

    def test_mensajes_de_qt(self):
        from PySide6.QtCore import QtMsgType
        seen = []
        EU._prev_qt = lambda k, c, m: seen.append(m)
        EU._qt_handler(QtMsgType.QtCriticalMsg, None, "QPainter::begin falló en C:\\Users\\Ana\\x.png")
        self.assertEqual(len(seen), 1)
        from errores import captura as C
        self.assertNotIn("Ana", C.S.trace[-1][2])
        EU._qt_handler(QtMsgType.QtFatalMsg, None, "OpenGL no arranca")
        self.assertEqual(errores.pending()[0]["tipo"], "QtFatal")
        EU._prev_qt = None


if __name__ == "__main__":
    unittest.main()
