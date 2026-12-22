"""STUDIO: «Volver a …» al llegar con ida y vuelta (shell_open) y «Versión ilustrada» directa a VECTOR."""
import os
import shutil
import sys
import tempfile
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FakeShell:
    def __init__(self):
        self.env = "edits"
        self.opened, self.switched = [], []

    def switch(self, env):
        self.switched.append(env)
        self.env = env
        return True

    def open_in(self, dest, ref, desde=None, volver=None):
        self.opened.append((dest, ref, desde, volver))
        return True


class Enlaces(unittest.TestCase):
    def setUp(self):
        import cv2

        import tests._qt_env  # noqa: F401
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        import studio
        self.tmp = tempfile.mkdtemp()
        photos = os.path.join(self.tmp, "fotos")
        os.makedirs(photos)
        img = np.full((90, 120, 3), 40, np.uint8)
        cv2.circle(img, (60, 45), 25, (30, 60, 220), -1)
        cv2.imwrite(os.path.join(photos, "a.png"), img)
        self.v = studio.StudioView(os.path.join(self.tmp, "cfg"))
        self.v.open_folder(photos)
        self.app.processEvents()
        self.shell = FakeShell()
        self.v._shell = lambda: self.shell

    def tearDown(self):
        self.v.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_volver_al_modulo(self):
        import shell_open as SO
        SO._trips(self.shell).append({"desde": "edits", "destino": "studio", "ref": None,
                                      "label": SO._label("edits"), "cb": None})
        self.v._sync_trip()
        self.assertFalse(self.v.banner.isHidden())
        self.assertEqual(self.v.b_use.text(), "Volver a EDITS")
        self.assertTrue(self.v.b_back.isHidden())
        self.v.b_use.click()
        self.assertEqual(self.shell.switched, ["edits"])
        self.assertTrue(self.v.banner.isHidden())
        self.assertIsNone(SO.trip(self.shell))
        self.v._sync_trip()                                  # sin viaje pendiente: nada
        self.assertTrue(self.v.banner.isHidden())

    def test_ilustrada_a_vector(self):
        import vectorize_ui as VU
        from ai_core.vectorize import engine as VE
        eng = VE.VectorizeEngine(os.path.join(self.tmp, "ia", "vectorizar"))
        old, VE._ENGINE = VE._ENGINE, eng
        saved = []
        real = VU.save_as_vector_doc

        def fake_save(e, job_id, cfg, name=""):
            saved.append((job_id, cfg, name))
            return real(e, job_id, self.tmp, name)
        VU.save_as_vector_doc = fake_save
        try:
            t0 = time.time()
            while self.v.cur is None and time.time() - t0 < 10:
                self.app.processEvents()
            path = self.v.illustration_to_vector(wait=lambda job: job.wait(60))
        finally:
            VU.save_as_vector_doc = real
            VE._ENGINE = old
        self.assertTrue(path and os.path.isfile(path) and path.endswith(".pfvector"))
        self.assertEqual(saved[0][2], "a (ilustración)")
        self.assertEqual(self.shell.opened, [("vector", path, "studio", True)])


if __name__ == "__main__":
    unittest.main()
