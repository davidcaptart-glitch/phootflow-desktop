"""La capa «Retrato» se pinta en la vista y al exportar (faltaba en `_layer_active`: no hacía nada)."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import edits_engine as EE  # noqa: E402


class PortraitLayer(unittest.TestCase):
    def test_every_kind_says_when_it_is_active(self):
        for k in EE.KINDS:
            lay = EE.new_layer(k)
            lay.update(strokes=[[0]], ops=[{}], path="x", text="x", density=1)
            self.assertTrue(EE._layer_active(lay), k)

    def test_it_is_painted(self):
        img = np.full((40, 60, 3), 0.5, np.float32)
        d = EE.new_doc()
        lay = EE.add_layer(d, "portrait")
        self.assertTrue(EE.has_edits(d))
        with mock.patch.object(EE, "apply_portrait", side_effect=lambda i, l, k="": i * 0.5) as fn:
            self.assertAlmostEqual(float(EE.compose(img, d, [0, 0, 1, 1])[0].mean()), 0.25, places=4)
            lay.update({k: 0 for k in EE.PORTRAIT_LABELS})             # con todo a cero, ni se calcula
            fn.reset_mock()
            EE.compose(img, d, [0, 0, 1, 1])
            fn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
