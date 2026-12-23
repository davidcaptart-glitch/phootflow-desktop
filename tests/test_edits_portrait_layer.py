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


class BlemishTest(unittest.TestCase):
    def test_a_mole_cut_by_the_edge_of_the_zone_is_left_alone(self):
        """Un lunar pegado a la ceja: solo se ve una parte dentro de la zona de búsqueda y parecía un grano pequeño."""
        import json
        import tests.edits_scenes as X
        img, _who, marks = X.portrait()
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "cara_dibujada.json"), encoding="utf-8") as f:
            face = np.array(json.load(f)["points"], np.float32) * [X.W, X.H]
        mx, my, mr = marks[-1]
        for cut in (-6, -2, 2, 6):                                   # la zona acaba a esta altura del lunar
            skin = np.zeros(img.shape[:2], np.float32)
            skin[380:my + cut, 440:760] = 1
            got = EE.find_blemishes(img, [face], skin)
            self.assertFalse([g for g in got if np.hypot(g[0] - mx, g[1] - my) < 2 * mr], cut)
            self.assertTrue([g for g in got if np.hypot(g[0] - marks[2][0], g[1] - marks[2][1]) < 5], cut)   # el grano, sí

    def test_a_spot_cut_by_the_edge_is_healed_whole(self):
        import json
        import tests.edits_scenes as X
        img, _who, marks = X.portrait()
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "cara_dibujada.json"), encoding="utf-8") as f:
            face = np.array(json.load(f)["points"], np.float32) * [X.W, X.H]
        x, y, _r = marks[2]
        skin = np.zeros(img.shape[:2], np.float32)
        skin[y:900, 440:760] = 1                                     # solo la mitad de abajo del grano
        near = [g for g in EE.find_blemishes(img, [face], skin) if np.hypot(g[0] - x, g[1] - y) < 12]
        self.assertEqual(len(near), 1)
        self.assertLess(np.hypot(near[0][0] - x, near[0][1] - y), 1.5)


if __name__ == "__main__":
    unittest.main()
