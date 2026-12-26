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
        import shell_welcome as W
        import shell_welcome_host as WH
        said = []
        old = QMessageBox.information
        QMessageBox.information = staticmethod(lambda *a, **k: said.append(a[2]))
        try:
            p = os.path.join(tempfile.mkdtemp(), "Álbum.pfflow")
            self.assertFalse(WH.open_path(self.sh, p))

            self.assertFalse(WH.open_recent(self.sh, W.Recent("Álbum", "Flow", "flow", 0.0, p)))
            self.assertFalse(WH.open_recent(self.sh, W.Recent("Álbum", "Flow", "flow", 0.0, p, target="flow", missing=True)))
        finally:
            QMessageBox.information = old
        self.assertEqual(len(said), 3)
        for s in said[:2]:
            self.assertTrue(s.startswith("No se encuentra «Álbum.pfflow»: se ha movido o borrado."), s)
        self.assertTrue(said[2].startswith("No se encuentra «Álbum»: se ha movido o borrado.") and p in said[2], said[2])   # «Últimos trabajos»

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

    def test_exported_session_offers_to_keep_reviewing(self):
        """Al reabrir una sesión revisada a medias: si ya está exportada no se abre sola la revisión, se ofrece
        «Seguir revisando»; si no, se abre como siempre."""
        from types import SimpleNamespace as NS
        from unittest import mock
        import app as A
        m = self.sh.events
        old = m.photos
        m.photos = [NS(thumb=b"x", error="", reviewed=i < 2, keep=True, fav=False, warns=[], name=f"F{i}")
                    for i in range(5)]
        opened = []
        try:
            for exported, want in (({"F0.jpg"}, []), (set(), ["abre"])):
                opened.clear()
                with mock.patch.object(A.E, "review_meta", lambda *a: {"last": 1}), \
                        mock.patch.object(A.E, "exported_names", lambda *a: exported), \
                        mock.patch.object(m, "open_review", lambda *a: opened.append("abre")):
                    m._after_resume()
                    for _ in range(40):
                        self.qa.processEvents()
                        time.sleep(0.01)
                self.assertEqual(opened, want)
                if exported:
                    self.assertIn("Seguir revisando", m.status.text())
            m.update_steps()
            self.assertIn("Seguir revisando", m.b_rev.text())
        finally:
            m.photos = old
            m.update_steps()
        self.assertNotIn("Seguir", m.b_rev.text())

    def test_counts_once_while_photos_arrive(self):
        """Con 10.000 fotos la ventana se quedaba parada minutos al analizar: cada foto que llegaba volvía a contar
        todas. Ahora, mientras llegan seguidas, se cuenta una vez cada poco y al final sale bien."""
        from types import SimpleNamespace as NS
        from unittest import mock
        m = self.sh.events
        old = m.photos
        m.photos = [NS(thumb=b"x", error="", reviewed=False, keep=i % 3 != 0, fav=False, warn="", name=f"F{i}",
                       path=f"F{i}.jpg") for i in range(300)]
        calls = []
        real = m.refresh_counts
        try:
            with mock.patch.object(m, "refresh_counts", lambda: (calls.append(1), real())):
                m._counts_timer = None
                for i in range(300):
                    m.on_photo(i)
                self.assertEqual(calls, [])                # ninguna cuenta mientras llegan seguidas
                t = time.time()
                while not calls and time.time() - t < 3:
                    self.qa.processEvents()
                    time.sleep(0.01)
            self.assertEqual(len(calls), 1)
            self.assertIn("200", m.seg_btn["keep"].text())
        finally:
            m.photos = old
            m.refresh_counts()

    def test_review_burst_saves_once(self):
        """Con 10.000 fotos cada decisión de la revisión tardaba casi un segundo en guardarse todo: decidir seguido
        guarda una vez cuando se para (y al cerrar, siempre)."""
        from types import SimpleNamespace as NS
        from unittest import mock
        import app as A
        import review
        m = self.sh.events
        old = m.photos
        m.photos = [NS(thumb=b"x", error="", reviewed=False, keep=True, fav=False, warn="", name=f"F{i}",
                       path=f"F{i}.jpg") for i in range(5)]
        saved = []

        class Fake:
            def __init__(self, *a, on_change=None, **k):
                self.on_change, self.action = on_change, ""

            def exec(self):
                for _ in range(5):
                    self.on_change()
                return 0
        try:
            with mock.patch.object(review, "ReviewDialog", Fake), \
                    mock.patch.object(review, "pending_studio_paths", lambda *a: {}), \
                    mock.patch.object(A.E, "save_review", lambda *a, **k: saved.append(1)), \
                    mock.patch.object(m, "on_select", lambda *a: None):
                m.autosave = True
                m.open_review(0)
                t = time.time()
                while time.time() - t < 0.8:
                    self.qa.processEvents()
                    time.sleep(0.01)
            self.assertEqual(len(saved), 1)
        finally:
            m.photos = old
            m.refresh_counts()

    def test_preview_missing_says_it_in_words(self):
        """Con la carpeta de la sesión desconectada, la vista previa lo dice con una frase (antes, una traza)."""
        import numpy as np
        from PIL import Image
        import engine as E
        d = tempfile.mkdtemp()
        Image.fromarray(np.full((20, 30, 3), 90, np.uint8)).save(os.path.join(d, "F0.jpg"))
        ph = E.list_photos(d)[0]
        ph.preview_path = os.path.join(d, "no", "F0.prev.jpg")
        m = self.sh.events
        old = m.cur
        m.cur = ph
        try:
            m.show_preview()
            self.assertIsNone(m.preview.pm)
            self.assertIn("desconectado", m.preview.message)
            m.preview.repaint()
        finally:
            m.cur = old

    def test_progress_panel_late_item_after_finish(self):
        """«Internal C++ object (QListWidgetItem) already deleted»: `finish` vaciaba la lista de las fotos en curso
        (Qt borra sus elementos) y `running` seguía apuntando a ellos; el «hecha» que llegaba después —de un segundo
        trabajo o tras cerrar— tocaba un elemento borrado. Ahora se ignora."""
        import progress_panel as PP
        pp = PP.ExportProgress(self.sh.events)
        try:
            pp.on_item("edit", "start", "C:/x/F0.jpg")
            pp.finish("Exportación cancelada (lo ya exportado se conserva).", ok=False)
            pp.on_item("edit", "done", "C:/x/F0.jpg")       # antes: RuntimeError
            self.assertEqual(pp.running, {})
        finally:
            pp.close()
            pp.deleteLater()


if __name__ == "__main__":
    unittest.main()
