"""«Diseño libre» de Joyería en FORMS (D-539): «Añadir» y «Piedra», con la ventana y el motor de verdad."""
import math
import os
import unittest

from forms import doc as D
from jewelry import rings as R
from tests import forms_parts as P
from tests import test_forms_view as V

import forms_jewel as JW

SOL = R.clean({"size": 54.0, "metal": "gold750y", "band": {"width": 2.6, "thick": 1.9}, "stone": {"w": 6.0}, "setting": {"type": "prongs", "count": 6, "prong": 0.8}})
FLAT = R.clean({"size": 54.0, "metal": "gold750y", "band": {"width": 6.5, "thick": 2.0, "type": "flat"}, "stone": None, "setting": None})


class Reglas(unittest.TestCase):
    def test_each_way_brings_its_own_numbers(self):
        m = JW.fresh(JW.STONE)
        row = JW.change(m, many="row")
        self.assertEqual((m["hold"], row["hold"]), ("prongs", "beads"))
        self.assertGreaterEqual(row["count"], 4)
        self.assertEqual(JW.change({**row, "hold": "rail"}, many="zone")["hold"], "beads")      # un carril no cubre una zona
        self.assertEqual(JW.change({**row, "w": 2.2}, many="zone")["w"], 2.2)                   # lo puesto a mano no se pierde

    def test_it_is_never_all_the_way_in(self):
        m = JW.fresh(JW.ADD)
        self.assertLess(JW.change(m, size=1.0, sink=1.0)["sink"], 1.0)

    def test_without_a_metal_it_is_gold(self):
        self.assertIsNone(JW.look({}))
        self.assertEqual(JW.look({"jewel": {"metal": "no existe"}}).metal, "gold750y")


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin OpenGL")
class Libre(V.Ventana):
    test_a_result_after_closing_is_dropped = test_a_document_with_operations_without_a_screen = None                # son de `Ventana`
    test_the_options_go_to_their_own_row_when_they_do_not_fit = test_union_on_an_empty_part_does_not_fail = None

    def ring(self, ring) -> None:
        d = R.document(ring, "Prueba")
        v = R.values(ring)
        heart = []
        d["jewel"] = {**(d.get("jewel") if isinstance(d.get("jewel"), dict) else {"gems": heart}), "metal": ring["metal"]}
        self.ro = v["aro_fuera"]
        self.w._set_doc(d, False)
        self.done()

    def done(self, s: int = 150) -> None:
        w = self.w
        for _k in range(s * 10):
            V.wait(100)
            if not w.busy and not (w.jw and w.jw["spot"] and not w.jewel_ready() and not w.jw_left):
                break
        self.idle()

    def tap(self, deg: float) -> None:
        a = math.radians(deg)
        self.click((self.ro * math.sin(a), 0, self.ro * math.cos(a)))
        self.done()

    def kinds(self) -> list:
        return [f["type"] for f in self.w.part["features"] if f["type"] in ("stick", "gems")]

    def test_balls_on_both_sides_then_changed_undone(self):
        w = self.w
        self.ring(SOL)
        self.assertTrue(w.is_jewel())
        one = self.vol
        w.set_tool("jadd")
        self.tap(40)
        w.use_jewel(count=2, both=True)
        self.done()
        self.assertEqual((w.trial_bad(), self.kinds()), ("", []))                      # se ve, y aún no ha cambiado nada
        w.jewel_done()
        self.done()
        self.assertEqual((w.tool, self.kinds(), w.s.failed), ("select", ["stick"], []))
        self.assertGreater(self.vol, one)
        fid = next(f["id"] for f in w.part["features"] if f["type"] == "stick")
        self.assertEqual(w.s.shown["sticks"][fid]["count"], 4)
        self.assertTrue(w.open_jewel(fid))
        self.done()
        w.use_jewel(size=1.2)
        self.done()
        w.jewel_done()
        self.done()
        self.assertEqual((self.kinds(), D.get(w.part, fid)["size"]), (["stick"], 1.2))
        w.undo()
        self.done()
        w.undo()
        self.done()
        self.assertEqual(self.kinds(), [])
        self.assertAlmostEqual(self.vol, one, places=5)

    def test_another_tool_leaves_it_and_esc_does_not(self):
        w = self.w
        self.ring(FLAT)
        w.set_tool("jstone")
        self.tap(5)
        w.set_tool("jadd")                                                             # coger otra: se queda puesta
        self.done()
        self.assertEqual((w.tool, self.kinds()), ("jadd", ["gems"]))
        self.tap(60)
        w.drop_jewel()                                                                 # Esc: no
        w.set_tool("select")
        self.done()
        self.assertEqual(self.kinds(), ["gems"])

    def test_what_is_being_tried_does_not_jump_to_another_jewel(self):
        w = self.w
        self.ring(FLAT)
        w.set_tool("jstone")
        self.tap(5)
        self.ring(SOL)
        self.assertEqual((w.tool, w.jw, self.kinds(), w.s.failed), ("select", {}, [], []))

    def test_a_row_and_a_zone_fill_with_stones(self):
        w = self.w
        self.ring(FLAT)
        w.set_tool("jstone")
        w.use_jewel(many="row")
        self.tap(5)
        got = w.jewel_got()
        self.assertEqual(len(got["at"]), w.jw["count"])
        w.use_jewel(many="zone")
        self.done()
        n = len(w.jewel_got()["at"])
        self.assertGreater(n, 12)
        w.jewel_done()
        self.done()
        self.assertEqual((self.kinds(), w.s.failed, len(w.v.gems)), (["gems"], [], n))


if __name__ == "__main__":
    unittest.main()
