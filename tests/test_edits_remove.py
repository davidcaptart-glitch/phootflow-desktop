"""Quitar con un clic (edits_remove, D2): propone la zona del objeto clicado y lo quita en una capa nueva."""
import tempfile
import unittest

import cv2
import numpy as np

import tests._qt_env as QE
import edits_engine as EE
import edits_remove as ER


def scene():
    rng = np.random.default_rng(3)
    img = np.full((300, 400, 3), 0.55, np.float32) + rng.normal(0, 0.01, (300, 400, 3)).astype(np.float32)
    img[:, :, 1] += np.linspace(0, 0.1, 400, dtype=np.float32)[None, :]
    cv2.circle(img, (120, 150), 35, (0.85, 0.1, 0.1), -1)        # la mancha que sobra
    cv2.rectangle(img, (280, 60), (330, 240), (0.1, 0.1, 0.6), -1)  # otro objeto que no se toca
    return np.clip(img, 0, 1)


class RemoveTest(unittest.TestCase):
    def setUp(self):
        self._pp = EE.person_probs
        EE.person_probs = lambda img, key="": None       # sin el modelo de personas en las pruebas

    def tearDown(self):
        EE.person_probs = self._pp

    def test_propose_covers_the_object_only(self):
        img = scene()
        p = ER.propose(img, (120 / 399, 150 / 299))
        self.assertIsNotNone(p)
        a = EE.selection_mask(img.shape, p["sel"], img) > 0.5
        self.assertTrue(a[150, 120] and a[150, 152] and a[118, 120])   # el círculo entero…
        self.assertTrue(a[150, 157])                                    # …con margen
        self.assertFalse(a[150, 200] or a[150, 300])                    # y nada más
        self.assertLess(p["area"], 0.1)

    def test_background_click_is_refused(self):
        self.assertIsNone(ER.propose(scene(), (0.02, 0.5)))             # media foto no es «un elemento»

    def test_remove_in_new_layer(self):
        img = scene()
        p = ER.propose(img, (120 / 399, 150 / 299))
        doc = {"layers": []}
        lay = ER.remove_layer(doc, ER.remove_op(img.shape, p["sel"], img), p["why"])
        self.assertEqual(lay["kind"], "retouch")
        self.assertTrue(lay["name"].startswith("Quitar"))
        self.assertEqual(doc["layers"], [lay])
        out = EE.apply_retouch(img, lay)                               # sin LaMa: el relleno clásico
        self.assertLess(out[150, 120, 0], 0.7)                          # el rojo ya no está
        self.assertLess(np.abs(out[150, 300] - img[150, 300]).max(), 1e-6)

    def test_view(self):
        import edits
        QE.app()
        with tempfile.TemporaryDirectory() as cfg:
            v = edits.EditsView(cfg)
            v.base, v.doc = scene(), {"layers": []}
            v._commit = lambda label: setattr(self, "label", label)
            v._ensure_lama = lambda: None
            v.remove_click()
            self.assertTrue(v._remove_pick)
            v.propose_remove(120 / 399, 150 / 299)
            self.assertIsNotNone(v.sel)
            self.assertEqual(v.canvas.on_enter, v.remove_selection)
            v.remove_selection()
            self.assertEqual(self.label, "Quitar")
            self.assertEqual([l["kind"] for l in v.doc["layers"]], ["retouch"])
            self.assertIsNone(v.sel)
            self.assertEqual(v.canvas.on_enter, v.end_transform)
            v.shutdown()


if __name__ == "__main__":
    unittest.main()
