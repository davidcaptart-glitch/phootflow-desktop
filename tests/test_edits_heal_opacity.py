"""Opacidad del corrector de Edits: el trazo la guarda y el motor mezcla el resultado con lo de debajo."""
import hashlib
import os
import tempfile
import time
import unittest

import numpy as np

import edits_engine as EE


def _img():
    rng = np.random.default_rng(7)
    img = (rng.random((120, 160, 3)) * 0.3 + 0.35).astype(np.float32)
    img[50:70, 70:90] = 0.95
    return img


def _digest(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()[:16]


# huellas del motor antes de la opacidad (comprobadas contra el edits_engine.py anterior)
OPS = [
    ({"tool": "heal", "r": 0.06, "pts": [[0.5, 0.5], [0.55, 0.52]], "src": None}, "990b40fd236f2d7f"),
    ({"tool": "heal", "r": 0.06, "pts": [[0.5, 0.5]], "src": None, "freq": "color"}, "da65a9e4e406bd5c"),
    ({"tool": "hairs", "r": 0.06, "pts": [[0.5, 0.5]]}, "b9c6c84daeb172bb"),
]


class Engine(unittest.TestCase):
    def test_without_key_is_as_before(self):
        for op, digest in OPS:
            self.assertEqual(_digest(EE.apply_retouch(_img(), {"ops": [op]})), digest, op)

    def test_full_opacity_is_as_before(self):
        for op, digest in OPS:
            self.assertEqual(_digest(EE.apply_retouch(_img(), {"ops": [dict(op, opa=1.0)]})), digest, op)

    def test_half_opacity_is_half(self):
        for op, _ in OPS:
            img = _img()
            full = EE.apply_retouch(img.copy(), {"ops": [op]})
            half = EE.apply_retouch(img.copy(), {"ops": [dict(op, opa=0.5)]})
            self.assertTrue(np.abs(full - img).max() > 0.05, op)
            np.testing.assert_allclose(half, img + (full - img) * 0.5, atol=1e-5)

    def test_zero_opacity_changes_nothing(self):
        img = _img()
        out = EE.apply_retouch(img.copy(), {"ops": [dict(OPS[0][0], opa=0.0)]})
        np.testing.assert_allclose(out, img, atol=1e-6)

    def test_export_uses_it(self):
        img = _img()
        doc = EE.new_doc()
        lay = EE.add_layer(doc, "retouch")
        lay["ops"].append(dict(OPS[0][0], opa=0.5))
        full = EE.apply_retouch(img.copy(), {"ops": [OPS[0][0]]})
        out, _ = EE.compose(img.copy(), doc, [0.0, 0.0, 1.0, 1.0])
        np.testing.assert_allclose(out, img + (full - img) * 0.5, atol=1e-4)


class View(unittest.TestCase):
    def test_slider_stroke_and_undo(self):
        import cv2
        import tests._qt_env as QE
        app = QE.app()
        import edits
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as cfg:
            cv2.imwrite(os.path.join(d, "a.jpg"), np.full((200, 300, 3), (40, 90, 150), np.uint8))
            v = edits.EditsView(cfg)
            try:
                v.open_folder(d)
                t0 = time.time()
                while (v.doc is None or v.base is None) and time.time() - t0 < 20:
                    app.processEvents()
                    time.sleep(0.05)
                self.assertIsNotNone(v.doc)
                v.set_tool("heal")
                self.assertTrue(v.opt_str.isVisibleTo(v))
                self.assertEqual(v.opt_str.lab.text(), "Opacidad")
                v._set_opt("str", 100)
                v.stroke_u = [[0.4, 0.5], [0.6, 0.5]]
                v._commit_stroke()
                v._set_opt("str", 50)
                for mode in ("both", "texture", "hairs"):
                    v.mode["heal"] = mode
                    v.stroke_u = [[0.4, 0.5], [0.6, 0.5]]
                    v._commit_stroke()
                ops = [o for l in v.doc["layers"] if l["kind"] == "retouch" for o in l["ops"]]
                self.assertNotIn("opa", ops[0])            # al 100 % el trazo es el de siempre
                self.assertEqual([o.get("opa") for o in ops[1:]], [0.5, 0.5, 0.5])
                self.assertEqual(ops[2].get("freq"), "texture")
                self.assertEqual(ops[3]["tool"], "hairs")
                v.undo()
                ops = [o for l in v.doc["layers"] if l["kind"] == "retouch" for o in l["ops"]]
                self.assertEqual(len(ops), 3)
                t0 = time.time()
                while time.time() - t0 < 3:   # que la vista termine de componer antes de cerrarla
                    app.processEvents()
                    time.sleep(0.05)
            finally:
                v.shutdown()


if __name__ == "__main__":
    unittest.main()
