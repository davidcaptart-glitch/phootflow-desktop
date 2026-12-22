"""Retocar la capa técnica (D-216, pieza 4): recortar, alargar, redondear esquina y partir, sin ventana."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_technical as VTE  # noqa: E402
import vector_technical_draw as TD  # noqa: E402
import vector_technical_edit as TE  # noqa: E402
from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as SM  # noqa: E402


class EditTest(unittest.TestCase):
    def setUp(self):
        self.doc = VM.new_document(400, 300)
        self.h = VH.History()
        with self.h.begin("capa") as tx:
            self.lid = VTE.new_layer(tx, self.doc)
        self.lay = VM.find(self.doc, self.lid)[0]

    def add(self, *ents):
        with self.h.begin("dibujar") as tx:
            return TD.add_entities(tx, self.doc, self.lay, list(ents))

    def model(self):
        return TE.Model.read(self.doc, self.lay)

    def do(self, pv):
        self.assertTrue(pv.ok, pv.text)
        m = self.model()
        with self.h.begin("retocar") as tx:
            TE.apply(tx, self.doc, self.lay, m, pv)

    def lines(self):
        sk = TD.layer_sketch(self.doc, self.lay)
        return sk, [e for e in sk["entities"] if e["type"] in ("line", "arc", "circle")]

    def test_ids_are_node_ids(self):
        ids = self.add({"type": "line", "a": [0, 0], "b": [10, 0]})
        m = self.model()
        self.assertEqual(set(m.nodes), set(ids))

    def test_trim_middle_piece_and_undo(self):
        self.add({"type": "line", "a": [0, 0], "b": [100, 0]}, {"type": "line", "a": [30, -10], "b": [30, 10]},
                 {"type": "line", "a": [70, -10], "b": [70, 10]})
        m = self.model()
        eid, t, d = TE.pick(m, (50, 0.2), 1.0)
        pv = TE.trim_preview(m, eid, (50, 0))
        self.assertTrue(pv.ok)
        gone = pv.show[0][1]
        self.assertAlmostEqual(gone[0][0], 30, places=9)
        self.assertAlmostEqual(gone[-1][0], 70, places=9)
        n_before = len(self.lay["children"])
        self.do(pv)
        sk, ents = self.lines()
        horiz = sorted((SM.xy(sk, e["a"])[0], SM.xy(sk, e["b"])[0]) for e in ents if e["type"] == "line"
                       and abs(SM.xy(sk, e["a"])[1]) < 1e-9 and abs(SM.xy(sk, e["b"])[1]) < 1e-9)
        self.assertEqual([tuple(round(x, 9) for x in h) for h in horiz], [(0, 30), (70, 100)])
        self.assertEqual(len(self.lay["children"]), n_before + 1)
        self.h.undo()
        self.assertEqual(len(self.lay["children"]), n_before)

    def test_pick_prefers_real_line_over_construction(self):
        ids = self.add({"type": "line", "a": [-10, 0], "b": [10, 0], "construction": True},
                       {"type": "line", "a": [-10, 0.0], "b": [10, 0.0]})
        self.assertEqual(TE.pick(self.model(), (0, 0), 1)[0], ids[1])

    def test_trim_without_crossing_asks(self):
        self.add({"type": "line", "a": [0, 0], "b": [10, 0]})
        m = self.model()
        pv = TE.trim_preview(m, TE.pick(m, (5, 0), 1)[0], (5, 0))
        self.assertIn("¿Borrarla entera?", pv.text)
        self.assertTrue(pv.extra.get("whole"))
        self.do(pv)
        self.assertEqual(self.lines()[1], [])

    def test_circle_needs_two_crossings(self):
        self.add({"type": "circle", "c": [0, 0], "r": 10})
        m = self.model()
        pv = TE.trim_preview(m, TE.pick(m, (10, 0), 1)[0], (10, 0))
        self.assertFalse(pv.ok)
        self.assertIn("no se cruza", pv.text)

    def test_extend_line_to_wall(self):
        self.add({"type": "line", "a": [0, 0], "b": [20, 0]}, {"type": "line", "a": [50, -10], "b": [50, 10]})
        m = self.model()
        eid = TE.pick(m, (19, 0), 1)[0]
        pv = TE.extend_preview(m, eid, (19, 0))
        self.assertTrue(pv.ok)
        self.assertAlmostEqual(pv.extra["gain"], 30, places=9)
        self.assertIn("30 mm", pv.text)
        self.do(pv)
        sk, ents = self.lines()
        self.assertTrue(any(abs(SM.xy(sk, e["b"])[0] - 50) < 1e-9 for e in ents))

    def test_extend_circle_refused(self):
        self.add({"type": "circle", "c": [0, 0], "r": 5})
        m = self.model()
        pv = TE.extend_preview(m, TE.pick(m, (5, 0), 1)[0], (5, 0))
        self.assertFalse(pv.ok)
        self.assertEqual(pv.text, "Un círculo no tiene extremos: no se puede alargar.")

    def test_fillet_corner_and_too_big(self):
        self.add({"type": "line", "a": [0, 0], "b": [40, 0]}, {"type": "line", "a": [40, 0], "b": [40, 30]})
        m = self.model()
        e1, e2 = TE.pick(m, (20, 0), 1)[0], TE.pick(m, (40, 15), 1)[0]
        pv = TE.fillet_preview(m, e1, e2, 6, (20, 0), (40, 15))
        self.assertTrue(pv.ok, pv.text)
        self.do(pv)
        sk, ents = self.lines()
        arc = next(e for e in ents if e["type"] == "arc")
        self.assertAlmostEqual(GE.curve(sk, arc).r, 6, places=9)
        m = self.model()
        e1, e2 = TE.pick(m, (5, 0), 1)[0], TE.pick(m, (40, 25), 1)[0]
        bad = TE.fillet_preview(m, e1, e2, 40, (5, 0), (40, 25))
        self.assertFalse(bad.ok)
        self.assertIn("máximo R", bad.text)
        self.assertNotIn("elipse", bad.text)            # la elipse solo se nombra cuando la hay
        self.assertLess(bad.extra["max"], 40)

    def test_split_line(self):
        self.add({"type": "line", "a": [0, 0], "b": [100, 0]})
        m = self.model()
        eid = TE.pick(m, (25, 0), 1)[0]
        pv = TE.split_preview(m, eid, (25, 0))
        self.assertTrue(pv.ok)
        self.assertIn("25 mm y 75 mm", pv.text)
        self.do(pv)
        self.assertEqual(len([e for e in self.lines()[1] if e["type"] == "line"]), 2)
        self.assertEqual(TE.split_preview(m, None, (0, 0)).text, "Toca una línea: un punto suelto no se puede partir.")

    def test_not_exact_is_refused(self):
        ids = self.add({"type": "line", "a": [0, 0], "b": [100, 0]})
        n = VM.find(self.doc, ids[0])[0]
        n["x2"] += 5                                # cambiada a mano: la entidad exacta queda propuesta
        m = self.model()
        eid = TE.pick(m, (50, 0), 1)[0]
        self.assertFalse(TE.split_preview(m, eid, (50, 0)).ok)
        self.assertIn("ya no es exacta", TE.split_preview(m, eid, (50, 0)).text)


if __name__ == "__main__":
    unittest.main()
