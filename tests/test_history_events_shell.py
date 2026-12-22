"""La tira «Historial ▴» en Events con el Shell y la ventana real: la barra sale, cada fila dice qué foto cambió y
«Volver aquí» devuelve las marcas sin Ctrl+Z (Events no tiene uno propio)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QCoreApplication  # noqa: E402


def _pump(n: int = 5) -> None:
    for _ in range(n):
        QCoreApplication.processEvents()


class EventsStrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import entitlements as EN
        import history_shell as HSH
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.A = A
        cls.old_cfg = A.CFG_DIR
        A.CFG_DIR = os.path.join(cls.tmp.name, "cfg")          # el historial de la prueba, no el del usuario
        HSH.stop()
        # sin red: con CFG_DIR vacío, Events descargaría los modelos de IA (89 MB) y buscaría actualizaciones
        cls.saved = (A.Main.load_models, A.Main.check_update)
        A.Main.load_models = lambda self: None
        A.Main.check_update = lambda self, manual: None
        A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        cls.sh.resize(1400, 900)
        cls.sh.show()
        _pump()

    @classmethod
    def tearDownClass(cls):
        import history_shell as HSH
        cls.sh.close()
        cls.sh.deleteLater()
        _pump()
        HSH.stop()
        cls.A.CFG_DIR = cls.old_cfg
        cls.A.Main.load_models, cls.A.Main.check_update = cls.saved
        cls.tmp.cleanup()

    def test_strip_names_the_photo_and_goes_back(self):
        import engine as E
        from actions import bind as AB
        import history_ui as HU
        sh = self.sh
        m = sh.events
        sesion = os.path.join(self.tmp.name, "Sesion")
        os.makedirs(sesion)
        m.src.setText(sesion)
        m.out.setText(os.path.join(sesion, "Editadas"))
        m.photos = [E.Photo(os.path.join(sesion, n), thumb=b"x") for n in ("a.jpg", "b.jpg", "c.jpg")]
        m.fill_grid()
        sh.switch("events", quiet=True)
        _pump()
        host = sh.history_host
        self.assertTrue(host.bar.isVisible())                       # la barra, también en Events
        m.save_review(force=True)                                    # sesión abierta: la revisión del disco
        m.grid.setCurrentRow(1)
        _pump()
        self.assertIs(m.cur, m.photos[1])
        self.assertTrue(AB.run("events.photo.reject"))               # X: con el nombre de la acción
        m.save_review(force=True)
        m.grid.setCurrentRow(2)
        _pump()
        m.set_fav(True)                                              # F en la ventana: se guarda al momento
        from history import live as HL
        HL.tracker("events").flush()     # se apunta en un hilo: la barra lo vería en su siguiente repaso (POLL_MS)
        host.refresh()
        self.assertIn("2 acciones", host.bar.sum.text())
        host.toggle()
        _pump()
        self.assertTrue(host.strip.isVisible())
        cards = host.strip.scroll.widget().findChildren(HU.Card)
        labels = [c.it["label"] for c in cards]
        self.assertEqual(labels[-1], "Marcar como favorita «c.jpg»")   # qué foto cambió
        self.assertEqual(labels[-2], "Descartar «b.jpg»")               # también las acciones del registro
        self.assertTrue(host.strip.goto(cards[-2].it["id"]))         # «Volver aquí», sin Ctrl+Z
        self.assertFalse(m.photos[2].fav)
        self.assertFalse(m.photos[1].keep)
        n = E.load_review(m.photos, os.path.join(sesion, "Editadas", ".phootflow"))
        self.assertGreaterEqual(n, 0)
        self.assertFalse(m.photos[2].fav)                            # y la revisión del disco también
        host.toggle()


if __name__ == "__main__":
    unittest.main()
