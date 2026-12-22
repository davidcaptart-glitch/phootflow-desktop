"""«Colaboración ▴» (collab_ui, Colab7, D-233): botón con número o punto, panel y dónde sale. Sin red."""
import os
import shutil
import tempfile
import time
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication, QStackedWidget, QVBoxLayout, QWidget

import collab_ui as CU
import history_shell as HSH
import history_ui as HU
from collab import inbox as IB
from collab import review as RV
from collab import seen as SN
from collab.transport import drive as LD

APP = QApplication.instance() or QApplication([])


class Datos(unittest.TestCase):
    def test_badge_and_state(self):
        self.assertEqual([CU.badge_text(n) for n in (0, 1, 12, 99, 100, 512)], ["", "1", "12", "99", "99+", "99+"])
        off = CU.button_state({}, False)
        self.assertTrue(off["off"])
        self.assertEqual(off["tip"], "Aún no compartes nada aquí")
        st = CU.button_state({"count": 0, "dot": True, "decide": 2, "text": ""}, True)
        self.assertEqual((st["badge"], st["dot"], st["tip"]), ("", True, "2 cosas esperan tu decisión"))
        st = CU.button_state({"count": 5, "dot": True, "decide": 1, "text": "3 respuestas · 2 comentarios"}, True)
        self.assertEqual((st["badge"], st["dot"], st["tip"]), ("5", False, "3 respuestas · 2 comentarios"))

    def test_ago(self):
        now = time.mktime((2026, 12, 22, 18, 0, 0, 0, 0, -1))
        self.assertEqual(CU.ago(now - 600, now), "hace 10 min")
        self.assertEqual(CU.ago(now - 3600, now), "hace 1 h")
        self.assertEqual(CU.ago(now - 8 * 3600, now), "hoy 10:00")
        self.assertEqual(CU.ago(now - 8 * 86400, now), "14/12")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = os.path.join(self.tmp, "cfg")
        self.photo = os.path.join(self.tmp, "DSC04211.jpg")
        with open(self.photo, "wb") as f:
            f.write(b"x")

    def fill(self):
        rv = RV.Reviews.for_cfg(self.cfg)
        r = rv.create("Boda", items=[{"path": self.photo, "version": "v1"}], approvers=["Laura"])
        rv.submit(r["id"])
        key = rv.items(r["id"])[0]["key"]
        rv.decide(r["id"], key, "Laura", "approved", version="v1")
        rv.refresh(r["id"], versions={key: "v2"})
        rv.comment(r["id"], "Laura", "¿Le quitas el reflejo de las gafas?", key=key)
        box = IB.Inbox(rv.st)
        box.propose("flow", "f9", "c1", "la v2 me encanta", path=self.photo, link_id="g1", title="Galería Laura y Pablo",
                    author="Laura")
        ln = LD.Links(rv.st)
        ln.record("flow", "g1", "gallery", "Galería Laura y Pablo", "fold", "https://drive.google.com/x")
        self.rid, self.key = r["id"], key
        rv.close()


class PanelTest(Fixture):
    def test_empty_and_full(self):
        p = CU.CollabPanel(self.cfg)
        self.addCleanup(p.deleteLater)
        p.load(self.photo, None, "DSC04211", can_propose=True)
        self.assertTrue(hasattr(p, "share_btn"))                            # «Aún no compartes nada aquí»
        self.assertFalse(os.path.exists(SN.db_path(self.cfg)))              # mirar no crea colab.db
        self.fill()
        self.assertEqual(SN.summary(self.cfg)["count"], 2)                  # respuesta + comentario
        p.load(self.photo, None, "DSC04211")
        self.assertEqual(p.title.text(), "Colaboración · DSC04211")
        self.assertEqual([r["kind"] for r in p.rows], ["reply", "comment"] if p.rows[0]["kind"] == "reply"
                         else ["comment", "reply"])
        self.assertEqual(p.view["shared"][0]["title"], "Galería Laura y Pablo")
        texts = [r["text"] for r in p.view["reviews"]]
        self.assertTrue(any(t.startswith("Versión anterior aprobada · Laura") for t in texts), texts)
        self.assertTrue(any(t.startswith("Esta versión") for t in texts), texts)
        self.assertEqual(p.view["comments"][0]["body"], "¿Le quitas el reflejo de las gafas?")
        s = SN.summary(self.cfg)
        self.assertEqual((s["count"], s["dot"]), (0, True))                 # visto; la respuesta espera decisión
        th = p.body.itemAt(p.body.count() - 2).widget()                     # el último hilo
        th.reply_edit.setText("Hecho en esta versión")
        th.reply_btn.click()
        self.assertEqual(SN.summary(self.cfg)["count"], 0)                  # lo tuyo nunca cuenta
        self.assertEqual(p.view["comments"][0]["replies"][0]["body"], "Hecho en esta versión")
        p.resolve(p.view["comments"][0])
        self.assertEqual(p.view["comments"], [])


class HostTest(Fixture):
    def setUp(self):
        super().setUp()
        self.addCleanup(HSH.stop)
        HSH.start(self.cfg, background=False, clean=False)
        self.shell = QWidget()
        self.addCleanup(self.shell.close)
        col = QVBoxLayout(self.shell)
        self.host = HU.install(self.shell, col, self.cfg)
        self.host.sync = True
        self.shell.stack = QStackedWidget()
        col.addWidget(self.shell.stack, 1)
        self.view = QWidget()
        self.shell.library_screen = QWidget()
        self.shell.stack.addWidget(self.view)
        self.shell.stack.addWidget(self.shell.library_screen)
        self.shell.resize(1400, 800)
        self.shell.show()

    def test_never_grows_the_window(self):
        self.view.setMinimumWidth(1200)                                    # un módulo ancho, como Studio
        self.host.on_switch("graphics")
        self.shell.resize(1400, 800)
        APP.processEvents()
        self.host.show_collab(True)
        APP.processEvents()
        p, box = self.host.collab_panel, self.host._dock
        self.assertEqual(self.shell.width(), 1400)                         # no la agranda
        self.assertEqual(self.host.mode, "over")                           # no cabe al lado: encima, a la derecha
        self.assertTrue(self.shell.stack.isVisible())                      # el lienzo sigue a la vista
        self.assertEqual(self.shell.stack.width(), box.width())
        self.assertEqual(p.width(), CU.PANEL_W)
        self.assertEqual(p.geometry().right(), box.width() - 1)
        self.assertEqual(p.height(), box.height())
        self.host.narrow = True                                            # ventana de verdad estrecha (< 1100 px)
        self.host._fit_collab()
        self.assertEqual(self.host.mode, "full")
        self.assertFalse(self.shell.stack.isVisible())
        self.host.show_collab(False)
        self.assertTrue(self.shell.stack.isVisible())
        self.shell.resize(1700, 800)
        APP.processEvents()
        self.host.show_collab(True)
        APP.processEvents()
        self.assertEqual(self.host.mode, "column")                         # con sitio, columna al lado
        self.assertTrue(self.shell.stack.isVisible())
        self.assertEqual(self.host.collab_panel.width(), CU.PANEL_W)

    def test_everywhere_with_count_and_panel(self):
        self.host.on_switch("graphics")
        b = self.host.bar.collab
        self.assertTrue(b.state["off"])                                     # sin colab.db: apagado
        self.fill()
        self.host.update_collab()
        self.assertEqual(b.state["badge"], "2")
        self.assertFalse(b.badge.isHidden())
        self.shell.stack.setCurrentWidget(self.shell.library_screen)       # Library: sin Historial, con Colaboración
        self.assertFalse(self.host.bar.btn.isVisible())
        self.assertTrue(b.isVisible())
        self.host.on_switch("")                                            # un espacio
        self.assertTrue(b.isVisible())
        full = self.shell.stack.width()
        self.host.show_collab(True)
        APP.processEvents()
        p = self.host.collab_panel
        self.assertTrue(p.isVisible())
        self.assertIs(p.parentWidget(), self.host._dock)                    # columna, no flotante
        self.assertLess(self.shell.stack.width(), full)                     # la zona de trabajo se acorta
        self.assertEqual(p.mapTo(self.shell, p.rect().topLeft()).y(),
                         self.shell.stack.mapTo(self.shell, self.shell.stack.rect().topLeft()).y())   # de arriba
        self.assertEqual(p.width(), CU.PANEL_W)
        self.assertTrue(b.btn.isChecked())
        self.assertIn("▾", b.btn.text())
        self.host.update_collab()
        self.assertEqual((b.state["badge"], b.state["dot"]), ("", True))   # visto: queda el punto
        bar_top = self.host.bar.mapTo(self.shell, self.host.bar.rect().topLeft()).y()
        self.assertLessEqual(p.mapTo(self.shell, p.rect().bottomLeft()).y(), bar_top)
        self.assertGreater(p.mapTo(self.shell, p.rect().topLeft()).x(), self.shell.width() // 2)   # a la derecha
        b.clicked.emit()
        self.assertFalse(p.isVisible())
        APP.processEvents()
        self.assertEqual(self.shell.stack.width(), full)                    # cerrado: todo el ancho otra vez

    def test_narrow_and_strip(self):
        self.host.on_switch("graphics")
        self.shell.resize(900, 700)
        APP.processEvents()
        self.assertEqual(self.host.bar.btn.text(), "")                     # en icono
        self.assertEqual(self.host.bar.collab.btn.text(), "")
        self.shell.resize(1400, 800)
        APP.processEvents()
        self.assertEqual(self.host.bar.collab.btn.text(), "Colaboración ▴")
        self.host.toggle()
        full = self.host.strip.width()
        self.host.show_collab(True)
        APP.processEvents()
        self.host.place()
        px = self.host.collab_panel.mapTo(self.shell, self.host.collab_panel.rect().topLeft()).x()
        self.assertLess(self.host.strip.width(), full)                     # la tira se acorta hasta el panel
        self.assertLess(self.host.strip.geometry().right(), px)
        self.shell.resize(900, 700)                                        # estrecha: el panel ocupa el ancho
        APP.processEvents()
        APP.processEvents()
        self.host._fit_collab()
        self.assertFalse(self.shell.stack.isVisible())
        self.assertGreater(self.host.collab_panel.width(), CU.PANEL_W)
        self.host.show_collab(False)
        self.assertTrue(self.shell.stack.isVisible())


if __name__ == "__main__":
    unittest.main()
