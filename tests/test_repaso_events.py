"""Repaso como usuario nuevo de EVENTS en el Shell real: lo arreglado, con su prueba."""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
os.environ["APPDATA"] = tempfile.mkdtemp()


class ShellCase(unittest.TestCase):
    """El Shell real, con todo abierto (sin licencia), para el repaso como usuario nuevo."""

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

    def _pump(self, cond, timeout=60):
        t = time.time()
        while not cond() and time.time() - t < timeout:
            self.qa.processEvents()
            time.sleep(0.02)


class EventsTest(ShellCase):
    def test_events_fill_grid_refreshes_once(self):
        """Llenar la rejilla de EVENTS repasa el panel una vez por tanda, no una por foto (2 000 fotos = 27 s)."""
        import engine as E
        import events_layout as EL
        d = tempfile.mkdtemp()
        from PIL import Image
        for k in range(60):
            Image.new("RGB", (64, 48), (k * 4, 90, 120)).save(os.path.join(d, f"F{k:03d}.jpg"))
        m = self.sh.events
        self.sh.switch("events", quiet=True)
        m.photos = E.list_photos(d)
        calls = []
        old = EL.refresh
        EL.refresh = lambda mm: calls.append(1)
        try:
            m.fill_grid()
            self._pump(lambda: False, 0.3)
        finally:
            EL.refresh = old
        self.assertEqual(m.grid.count(), 60)
        self.assertLessEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
