"""Repaso como usuario nuevo de lo común (bienvenida, Ajustes, Academy, LIBRARY, Compartir, Colaboración, Historial y
encargo a la IA) en el Shell real: lo arreglado, con su prueba."""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
os.environ["APPDATA"] = tempfile.mkdtemp()


class CommonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import entitlements as EN
        cls.qa = A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()

    @classmethod
    def tearDownClass(cls):
        cls.sh.close()
        cls.sh.deleteLater()

    def test_welcome_missing_path(self):
        """Soltar en la bienvenida algo que ya no está, o abrir un reciente borrado, lo dice (antes no pasaba nada)."""
        from PySide6.QtWidgets import QMessageBox
        import shell_welcome_host as WH
        said = []
        old = QMessageBox.information
        QMessageBox.information = staticmethod(lambda *a, **k: said.append(a[2]))
        try:
            p = os.path.join(tempfile.mkdtemp(), "Álbum.pfflow")
            self.assertFalse(WH.open_path(self.sh, p))

            class R:
                kind, path, ref = "file", p, ""
            self.assertFalse(WH.open_recent(self.sh, R()))
        finally:
            QMessageBox.information = old
        self.assertEqual(len(said), 2)
        self.assertTrue(said[0].startswith("No se encuentra «Álbum.pfflow»: se ha movido o borrado."), said[0])

    def test_shortcuts_fill_fast(self):
        """Ajustes › Atajos con todas las acciones: antes 25 s (las columnas se medían con cada celda)."""
        import shortcuts_ui as SU
        ed = SU.ShortcutsEditor(tempfile.mkdtemp())
        ed.resize(900, 600)
        t = time.time()
        ed.refresh()
        self.assertGreater(ed.table.rowCount(), 300)
        self.assertLess(time.time() - t, 4.0)
        hh = ed.table.horizontalHeader()
        self.assertEqual(hh.sectionResizeMode(1), SU.QHeaderView.Stretch)     # el modo de cada columna, como estaba
        self.assertEqual(hh.sectionResizeMode(0), SU.QHeaderView.ResizeToContents)

    def test_collab_box_ready_before_the_views(self):
        """La caja del panel de Colaboración se hace con la zona de trabajo aún vacía: abrir el panel la primera vez
        ya no mueve todas las vistas (5 s parada). El panel sigue cerrado y la barra de avisos va encima de la caja."""
        from PySide6.QtWidgets import QApplication
        h = self.sh.history_host
        self.assertIsNotNone(h._dock)
        self.assertIs(self.sh.stack.parentWidget(), h._dock)
        self.sh.show()
        for _ in range(5):
            QApplication.processEvents()
        self.assertFalse(h.collab_panel.isVisible())
        bar = getattr(self.sh, "notice_bar", None)
        if bar is not None:
            self.assertIs(bar.parentWidget(), h._dock.parentWidget())
        self.sh.hide()

    def test_ctrl_k_back_keeps_the_events_retouch(self):
        """Ctrl+K «Volver a donde estabas» desde un retoque de Studio pedido por la revisión de EVENTS hace lo mismo
        que «Aprobar y volver a Events»: ese retoque se usa al exportar (antes volvía sin marcarlo)."""
        import actions.bind as AB
        import numpy as np
        from PIL import Image
        import review
        d = tempfile.mkdtemp()
        for i in range(2):
            Image.fromarray(np.full((60, 90, 3), 40 + 60 * i, np.uint8)).save(os.path.join(d, f"F{i}.jpg"))
        sh = self.sh
        sh.events.src.setText(d)
        self.assertTrue(sh.switch("studio", quiet=True))
        sh.studio.open_folder(d)
        for _ in range(40):
            self.qa.processEvents()
            time.sleep(0.01)
        path = os.path.join(d, "F1.jpg")
        used = []
        sh.studio.edit_for_events(path, {}, lambda: used.append(True), lambda: used.append(False))
        self.assertTrue(AB.run("shell.back"))
        self.assertEqual(used, [True])
        self.assertIn(os.path.normcase(path), review.pending_studio_paths(d))
        sh.events.src.setText("")
        sh.switch("events", quiet=True)

    def test_no_second_job_while_recovering(self):
        """Con el análisis que recupera una sesión al abrirla en marcha, «Exportar» (carril, Ctrl+K) y «Analizar» no
        empiezan otro trabajo encima: dos a la vez escribían los mismos archivos y Cancelar ya no paraba el primero."""
        m = self.sh.events

        class Busy:
            cancel = False

            def isRunning(self):
                return True
        started = []
        old = m.worker
        m.worker = Busy()
        try:
            from unittest import mock
            run = type(m).run
            with mock.patch.object(m, "save", lambda *a, **k: started.append("save")), \
                    mock.patch.object(m, "run", lambda w: started.append("run")), \
                    mock.patch.object(m, "fill_grid", lambda *a: started.append("grid")), \
                    mock.patch("app.QMessageBox.warning", lambda *a, **k: started.append("aviso")), \
                    mock.patch("app.QMessageBox.information", lambda *a, **k: started.append("aviso")):
                m.start_export(reviewed=True)
                m.start_analyze(False)
            fake = type("W", (), {"st": None, "mode": "export"})()
            try:
                run(m, fake)
            except AttributeError:                 # sin la comprobación, el trabajo falso no llega a empezar
                started.append("run2")
            self.assertEqual(started, [])
            self.assertIn("Espera a que termine", m.status.text())
            self.assertIsInstance(m.worker, Busy)
        finally:
            m.worker = old


if __name__ == "__main__":
    unittest.main()
