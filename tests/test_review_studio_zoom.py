"""S3: el zoom de la revisión de Events usa el revelado de Studio (con su geometría) en las fotos de Studio; las
demás siguen con `tile_fn` exactamente igual que antes."""
import os
import shutil
import sys
import tempfile
import types
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _fake(studio: dict | None, calls: list):
    import review
    f = types.SimpleNamespace(bw=False)
    f.is_studio = lambda ph: studio is not None
    f._studio_s = lambda ph: studio
    f.tile_fn = lambda ph, box, bw: calls.append((ph, box, bw)) or np.full((4, 4, 3), 7, np.uint8)
    f._studio_tile = types.MethodType(review.ReviewDialog._studio_tile, f)
    return f


class ZoomRevision(unittest.TestCase):
    def setUp(self):
        import tests._qt_env  # noqa: F401
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_events_igual(self):
        import review
        calls = []
        ph = types.SimpleNamespace(path="x.jpg", enhance={})
        out = review.ReviewDialog._tile(_fake(None, calls), ph, (0.1, 0.2, 0.3, 0.4))
        self.assertEqual(calls, [(ph, (0.1, 0.2, 0.3, 0.4), False)])
        self.assertTrue(np.array_equal(out, np.full((4, 4, 3), 7, np.uint8)))

    def test_studio_con_perspectiva(self):
        import cv2

        import review
        import studio_engine as SE
        img = np.zeros((300, 400, 3), np.uint8)
        for x in range(0, 400, 40):
            cv2.line(img, (x, 0), (x, 299), (255, 255, 255), 3)
        path = os.path.join(self.tmp, "p.png")
        cv2.imwrite(path, img)
        s = SE.new_settings(persp_v=40, persp_focal=35)
        calls = []
        ph = types.SimpleNamespace(path=path, enhance={})
        t = review.ReviewDialog._tile(_fake(s, calls), ph, (0.0, 0.0, 1.0, 1.0))
        self.assertEqual(calls, [])                                   # no pasa por el revelado de Events
        lin = __import__("engine").load_linear(path, half=False, rebuild_highlights=True)
        whole = SE.render(lin, s, crop=False, key=path, display=True)
        whole = cv2.resize(whole, (t.shape[1], t.shape[0]), interpolation=cv2.INTER_AREA)
        self.assertLess(float(np.abs(t.astype(np.float32) - whole).mean()), 0.04)
        flat = SE.zone(lin, SE.new_settings(), (0.0, 0.0, 1.0, 1.0), path)
        self.assertGreater(float(np.abs(cv2.resize(flat, (t.shape[1], t.shape[0])) - t).mean()), 0.02)


if __name__ == "__main__":
    unittest.main()
