"""E4: el exportador de EVENTS para «Exportar lo que ves» (sin ventana: un Main falso con la sesión)."""
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine as E  # noqa: E402
import export_visible as EV  # noqa: E402
import events_export_visible as EEV  # noqa: E402


class FakeMain:
    def __init__(self, photos, out):
        self.photos, self.cur, self._out = photos, (photos[0] if photos else None), out
        self.st = E.Settings()

    def settings(self):
        return self.st

    def out_dir(self):
        return self._out


class EventsExport(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        rng = np.random.default_rng(1)
        a = (rng.random((300, 400, 3)) * 200 + 30).astype(np.uint8)
        self.src = os.path.join(self.d, "boda_001.jpg")
        Image.fromarray(a).save(self.src, quality=92)
        ph = E.Photo(path=self.src, name="boda_001")
        ph.crops = {"Original": (0, 0, 1, 1), "1:1": (0.125, 0, 0.875, 1)}
        ph.best = "1:1"
        self.ph = ph
        self.out = os.path.join(self.d, "Editadas")
        self.main = FakeMain([ph], self.out)
        self.dest = os.path.join(self.d, "Exportado")
        self.ex = {"events": EEV.exporter(self.main)}

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def state(self, doc=None):
        return {"mode": "one", "panes": [{"env": "events", "doc": doc}], "active": 0}

    def test_reasons(self):
        ex = EEV.exporter(FakeMain([], self.out))
        self.assertEqual(ex.describe({"env": "events"}, {}), "Sin sesión abierta en EVENTS")
        self.main.cur = None
        self.assertEqual(self.ex["events"].describe({"env": "events"}, {}), "Ninguna foto elegida")
        self.assertIn("no es de la sesión", self.ex["events"].describe({"doc": "otra.jpg"}, {}))
        self.assertIn(".gif", self.ex["events"].describe({"doc": self.src}, {"format": "gif"}))

    def test_renders_the_suggested_crop(self):
        tasks = EV.plan(self.state(self.src), self.ex, self.dest, {"format": "png"})
        self.assertTrue(tasks[0].ok, tasks[0].reason)
        self.assertEqual(os.path.basename(tasks[0].path), "boda_001.png")
        res = EV.run(tasks, self.ex)
        self.assertEqual(res.failed, [])
        with Image.open(res.files[0]) as im:
            w, h = im.size
        self.assertAlmostEqual(w / h, 1.0, delta=0.02)   # recortada al 1:1 sugerido
        self.assertFalse(os.path.exists(self.out))        # nada en la carpeta de la sesión

    def test_tiff_is_16_bits(self):
        tasks = EV.plan(self.state(), self.ex, self.dest, {"format": "tiff"})  # sin documento: la elegida
        res = EV.run(tasks, self.ex)
        import cv2
        img = cv2.imread(res.files[0], cv2.IMREAD_UNCHANGED)
        self.assertEqual(img.dtype, np.uint16)

    def test_jpg_copies_the_delivered_photo(self):
        st = self.main.settings()
        p = E.delivery_path(self.out, "boda_001", E.delivery_size(st.sizes), False, st.sizes)
        os.makedirs(os.path.dirname(p))
        with open(p, "wb") as f:
            f.write(b"\xff\xd8entrega")
        res = EV.run(EV.plan(self.state(self.src), self.ex, self.dest), self.ex)
        with open(res.files[0], "rb") as f:
            self.assertEqual(f.read(), b"\xff\xd8entrega")
        res2 = EV.run(EV.plan(self.state(self.src), self.ex, self.dest), self.ex)  # nunca pisa
        self.assertEqual(os.path.basename(res2.files[0]), "boda_001 (2).jpg")


if __name__ == "__main__":
    unittest.main()
