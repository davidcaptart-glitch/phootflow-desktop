"""Engastar gemas en la ventana de FORMS: tocar la cara, probar, engastar, cambiar, quitar y deshacer."""
import math
import unittest

from forms import doc as D
from forms import gems as GM
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box


@unittest.skipUnless(P.HAS, P.WHY)
class Gemas(V.Ventana):
    def shut(self):
        for k in range(60):
            V.wait(50)
            if not self.w.busy:
                break
        self.idle()

    def test_a_row_from_the_first_touch_to_undo(self):
        w = self.w
        w.change("Chapa", lambda p: box(p, 0, 0, 20, 6, 3), True)
        self.idle()
        one = self.vol
        w.ui._press("gem_many")
        self.assertFalse(w.ui.gem_go.isEnabled())
        self.click((3, 3, 3))
        self.shut()
        self.assertEqual(w.trial_bad(), "")
        self.assertEqual(w.ui.gem_go.text(), "Engastar 3 gemas")
        self.assertTrue(w.ui.gem_go.isEnabled(), w.ui.gem_say.text())
        self.assertIn("mm de metal", w.ui.gem_say.text())
        self.assertEqual(len(w.v.gems), 3)
        self.assertEqual(len(w.part["features"]), 2)                                    # aún no ha cambiado nada
        w.use_gems({**w.gem, "count": 30})
        self.shut()
        self.assertIn("En esta cara caben", w.ui.gem_say.text())
        self.assertFalse(w.ui.gem_go.isEnabled())
        w.use_gems({**w.gem, "count": 2, "gem": "sapphire"})
        self.shut()
        w.ui.gem_go.click()
        self.shut()
        self.assertEqual((w.tool, w.feature()["type"], len(w.v.gems), w.s.failed), ("select", "gems", 2, []))
        self.assertLess(self.vol, one)
        fid = w.sel
        w.ui.card["Engaste:prongs"].click()
        self.shut()
        self.assertEqual((D.get(w.part, fid)["hold"], w.s.failed), ("prongs", []))
        w._did("gem_off", "")                                                          # la de la joya de partida no se toca aquí
        self.assertIn("Joyería", w.ui.toast.text())
        w.ui._press("gem_off")
        g = w.v.gems[0]
        self.click([a + (GM.ratios(g["stone"])["crown"] + 0.01) * g["w"] * b for a, b in zip(g["o"], g["n"])])
        self.shut()
        self.assertEqual((w.v.gems, len(w.part["features"])), ([], 2))
        self.assertAlmostEqual(self.vol, one, places=5)
        w.undo()
        self.shut()
        self.assertEqual(len(w.v.gems), 2)

    def test_the_row_goes_away_from_the_others(self):
        import forms_gem_card as GC
        ring = {"kind": "torus", "center": [9, 0, 0], "round": [[0, 0, 0], [0, 1, 0]]}
        p = [10 * math.sin(0.6), 0, 10 * math.cos(0.6)]
        d = GC.follow(ring, p, [{"o": [0, 0, 10]}])
        self.assertLess(math.dist(d, (math.cos(0.6), 0, -math.sin(0.6))), 1e-9)
        d = GC.follow(ring, p, [], True)
        self.assertAlmostEqual(abs(d[1]), 1)


for _n in [n for n in dir(V.Ventana) if n.startswith("test_")]:                              # solo las de aquí
    setattr(Gemas, _n, None)

if __name__ == "__main__":
    unittest.main()
