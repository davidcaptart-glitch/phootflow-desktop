"""D1: pincel «Pelos sueltos» (modo del Corrector): borra solo las líneas finas que hay dentro del trazo."""
import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)

import edits_engine as EE  # noqa: E402

H, W = 900, 1200
HAIR = (0.12, 0.08, 0.06)


def _scene():
    rng = np.random.default_rng(1)
    img = np.zeros((H, W, 3), np.float32)
    img[:] = (0.80, 0.62, 0.52)                                    # piel
    img += rng.normal(0, 0.012, (H, W, 1)).astype(np.float32)       # grano
    cv2.circle(img, (600, 0), 380, HAIR, -1)                       # melena
    hairs = np.zeros((H, W), np.uint8)
    for x0 in (420, 520, 640, 760):                                # pelos sueltos
        pts = np.array([[x0, 370], [x0 + 30, 470], [x0 + 10, 560]], np.int32)
        cv2.polylines(hairs, [pts], False, 255, 1, cv2.LINE_AA)
    a = (hairs / 255.0)[..., None] * 0.8
    img = np.clip(img * (1 - a) + np.float32(HAIR) * a, 0, 1).astype(np.float32)
    for c in ((470, 470), (900, 700)):                             # poros: uno dentro del trazo
        cv2.circle(img, c, 3, (0.55, 0.40, 0.35), -1)
    return img, hairs


def _op(**kw):
    op = {"tool": "hairs", "r": 0.06, "protect": False,
          "pts": [[x / W, y / H] for x, y in [(350, 470), (500, 470), (650, 470), (850, 470)]]}
    op.update(kw)
    return op


class StrayHairs(unittest.TestCase):
    def test_removes_hairs_inside_the_stroke_only(self):
        img, hairs = _scene()
        out = EE.apply_retouch(img, {"ops": [_op()]})
        diff = np.abs(out - img).max(2)
        inside = hairs > 100
        inside[:400] = False
        inside[540:] = False
        self.assertGreater(float(diff[inside].mean()), 0.15, "los pelos dentro del trazo se van")
        self.assertLess(float(np.abs(out[inside] - img[0, 0]).mean()), 0.08, "queda la piel de alrededor")
        tips = hairs > 100
        tips[380:] = False
        self.assertLess(float(diff[tips].max()), 1e-6, "fuera del trazo no se toca")

    def test_keeps_hair_edge_and_round_pores(self):
        img, hairs = _scene()
        out = EE.apply_retouch(img, {"ops": [_op()]})
        diff = np.abs(out - img).max(2)
        edge = np.zeros((H, W), np.uint8)
        cv2.circle(edge, (600, 0), 380, 255, 6)
        self.assertLess(float(diff[edge > 0].max()), 0.02, "el borde de la melena no es un pelo suelto")
        self.assertLess(float(diff[465:476, 465:476].max()), 0.02, "un poro redondo no es un pelo")

    def test_protect_mask_keeps_real_hair(self):
        img, hairs = _scene()
        prot = np.zeros((H, W), np.float32)
        prot[:, :580] = 1.0                                        # «esto es pelo de verdad»
        m = EE.stray_hair_mask(img, EE._op_mask(img, _op(), 0.06 * W), 0.0008 * W, prot)
        self.assertEqual(float(m[:, :560].max()), 0.0)
        self.assertGreater(float(m[:, 620:].max()), 0.5)

    def test_smooth_skin_is_left_alone(self):
        img = np.full((300, 400, 3), 0.7, np.float32)
        img += np.random.default_rng(2).normal(0, 0.01, (300, 400, 1)).astype(np.float32)
        op = {"tool": "hairs", "r": 0.1, "protect": False, "pts": [[0.2, 0.5], [0.8, 0.5]]}
        self.assertTrue(np.array_equal(EE.apply_retouch(img, {"ops": [op]}), img))

    def test_heal_offers_the_mode(self):
        import edits
        self.assertIn("hairs", dict(edits.HEAL_MODES))

    def test_heal_in_hairs_mode_adds_a_hairs_op(self):
        import tempfile
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        import edits
        with tempfile.TemporaryDirectory() as cfg:
            v = edits.EditsView(cfg)
            try:
                v.base = np.full((300, 400, 3), 0.5, np.float32)
                v.doc = EE.new_doc()
                v._commit = lambda label: setattr(v, "_label", label)
                v.set_tool("heal")
                v.mode["heal"] = "hairs"
                v.stroke_u = [[0.2, 0.5], [0.5, 0.5], [0.8, 0.5]]
                v._commit_stroke()
                ops = [o for l in v.doc["layers"] if l["kind"] == "retouch" for o in l["ops"]]
                self.assertEqual([o["tool"] for o in ops], ["hairs"])
                self.assertNotIn("src", ops[0])
                self.assertEqual(v._label, "Pelos sueltos")
            finally:
                v.shutdown()


if __name__ == "__main__":
    unittest.main()
