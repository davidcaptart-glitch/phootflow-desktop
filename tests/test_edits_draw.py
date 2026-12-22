"""Edits pinta con el motor de pinceles común (edits_draw): los trazos de antes se ven igual y los nuevos usan
la biblioteca de draw/ (dinámicas, pintura húmeda, importados)."""
import hashlib
import tempfile
import unittest

import numpy as np

import edits_draw as ED
import edits_engine as EE


def old_layer():
    pts = [[0.1 + 0.08 * i, 0.3 + 0.04 * (i % 3), 0.4 + 0.06 * i] for i in range(10)]
    strokes = []
    for k, b in enumerate(["round", "watercolor", "oil", "charcoal", "spray", "marker"]):
        strokes.append({"c": ["#C8102E", "#1A7F37", "#123456", "#000000", "#F50D8A", "#E8B04A"][k],
                        "r": 0.02 + 0.005 * k, "h": 0.2 * (k % 4), "o": 0.9, "b": b,
                        "pts": [[x, y + 0.1 * k, p] for x, y, p in pts]})
    strokes.append({"c": "#000000", "r": 0.03, "h": 0.5, "o": 1, "erase": True, "pts": [[0.5, 0.0, 1], [0.5, 1.0, 1]]})
    return {"id": "ref", "kind": "paint", "strokes": strokes}


def digest(a):
    return hashlib.sha256(np.round(a * 255).astype(np.uint8).tobytes()).hexdigest()[:16]


class EditsDrawTest(unittest.TestCase):
    def setUp(self):
        EE._PAINT_CACHE.clear()
        self.lib = ED.library(tempfile.mkdtemp())

    def test_old_layers_look_the_same(self):
        # huellas tomadas con el código de antes del motor común (commit 0bcba22): no pueden cambiar
        self.assertEqual(digest(EE.paint_rgba((300, 400), old_layer())), "6e7d143d76ccfb5b")
        EE._PAINT_CACHE.clear()
        self.assertEqual(digest(EE.paint_rgba((600, 450), old_layer())), "a0a027a078ac359c")

    def line(self, mode, c="#C8102E", y=0.5, r=0.03, o=1.0, h=0.5):
        st = {"c": c, "r": r, "h": h, "o": o, "pts": [[0.1 + 0.08 * i, y, 1.0] for i in range(11)]}
        return ED.stroke(st, mode, self.lib, h)

    def test_new_strokes_use_the_engine(self):
        st = self.line("round")
        self.assertIn("draw", st)
        self.assertNotIn("b", st)
        lay = {"id": "n1", "kind": "paint", "strokes": [st]}
        small = EE.paint_rgba((200, 300), lay)
        EE._PAINT_CACHE.clear()
        big = EE.paint_rgba((800, 1200), lay)
        self.assertGreater(small[100, 150, 3], 0.9)
        self.assertGreater(big[400, 600, 3], 0.9)
        self.assertAlmostEqual(float((small[..., 3] > 0.5).mean()), float((big[..., 3] > 0.5).mean()), delta=0.01)
        self.assertLess(big[400, 600, 1], 0.1)            # el color del trazo
        self.assertEqual(small[10, 10, 3], 0)

    def test_every_mode_paints(self):
        keys = [k for k, _ in ED.modes(self.lib)]
        self.assertEqual(keys[:6], list(ED.LEGACY))
        self.assertIn("lib:pf.smudge", keys)
        self.assertNotIn("lib:pf.eraser", keys)
        for k in keys:
            EE._PAINT_CACHE.clear()
            if k == "lib:pf.smudge":
                continue                                    # difuminar sin nada debajo no pone color
            out = EE.paint_rgba((200, 300), {"id": k, "kind": "paint", "strokes": [self.line(k)]})
            self.assertTrue(out is not None and out[..., 3].max() > 0.1, k)

    def test_wet_mixes_with_the_layer(self):
        red = self.line("round", "#FF0000", h=1.0)
        smear = self.line("lib:pf.smudge", "#0000FF", r=0.03)
        smear["pts"] = [[0.5, 0.2 + 0.06 * i, 1.0] for i in range(11)]
        out = EE.paint_rgba((300, 300), {"id": "w", "kind": "paint", "strokes": [red, smear]})
        self.assertGreater(out[200, 150, 3], 0.02)       # el rojo se arrastra hacia abajo
        self.assertLess(out[200, 150, 2], 0.1)           # sin pintura azul nueva

    def test_eraser_and_opacity(self):
        st = self.line("round")
        er = {"r": 0.05, "h": 1, "o": 1, "erase": True, "pts": [[0.5, 0.0, 1], [0.5, 1.0, 1]]}
        er["draw"] = ED.brush_for(self.lib, "round", 1.0)
        out = EE.paint_rgba((200, 300), {"id": "e", "kind": "paint", "strokes": [st, er]})
        self.assertLess(out[100, 150, 3], 0.05)
        EE._PAINT_CACHE.clear()
        half = EE.paint_rgba((200, 300), {"id": "h", "kind": "paint", "strokes": [self.line("round", o=0.5)]})
        self.assertAlmostEqual(float(half[100, 120, 3]), 0.5, delta=0.05)

    def test_missing_library_brush_falls_back_to_round(self):
        b = ED.brush_for(self.lib, "lib:no-existe", 0.3)
        self.assertEqual(b["tip"], {"kind": "round", "hardness": 0.3})


if __name__ == "__main__":
    unittest.main()
