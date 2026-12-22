"""Contornos de la capa técnica (D-216, pieza 5): avisos con dónde y por qué, y lo cerrado, sin ventana."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_technical as VTE  # noqa: E402
import vector_technical_contours as VCO  # noqa: E402
import vector_technical_draw as TD  # noqa: E402


def plate(gap=0.0):
    """Rectángulo 120 × 60 con la esquina de abajo a la izquierda abierta `gap` mm."""
    return [{"type": "line", "a": [gap, 0], "b": [120, 0]}, {"type": "line", "a": [120, 0], "b": [120, 60]},
            {"type": "line", "a": [120, 60], "b": [0, 60]}, {"type": "line", "a": [0, 60], "b": [0, 0]}]


class ContoursTest(unittest.TestCase):
    def setUp(self):
        self.doc = VM.new_document(800, 600)
        self.h = VH.History()
        with self.h.begin("capa") as tx:
            self.lid = VTE.new_layer(tx, self.doc)
        self.lay = VM.find(self.doc, self.lid)[0]

    def add(self, *ents):
        with self.h.begin("dibujar") as tx:
            TD.add_entities(tx, self.doc, self.lay, list(ents))

    def test_empty(self):
        r = VCO.check(self.doc, self.lay)
        self.assertEqual(r.empty_text(), VCO.EMPTY)
        self.assertEqual(r.count_text(), "nada que comprobar")

    def test_closed_plate_with_holes(self):
        self.add(*plate(), {"type": "circle", "c": [15, 15], "r": 5}, {"type": "circle", "c": [105, 15], "r": 5},
                 {"type": "line", "a": [-10, 30], "b": [130, 30], "construction": True})
        r = VCO.check(self.doc, self.lay)
        self.assertTrue(r.ok)
        self.assertEqual(r.items, [])
        self.assertEqual(len(r.closed), 1)
        self.assertIn("Contorno de 120 × 60 mm · 2 agujeros", r.closed[0].text)
        self.assertIn("mm²", r.closed[0].text)
        self.assertEqual(r.count_text(), "todo cerrado")

    def test_open_gap_said_once_with_distance(self):
        self.add(*plate(gap=0.4))
        r = VCO.check(self.doc, self.lay)
        self.assertEqual([i.kind for i in r.items], ["open"])
        it = r.items[0]
        self.assertEqual(it.title, "Abierto aquí")
        self.assertIn("Esquina de abajo, izquierda", it.where)
        self.assertIn("falta 0,4 mm para cerrar", it.where)
        self.assertAlmostEqual(it.gap, 0.4, places=9)
        self.assertAlmostEqual(it.p[0], 0.2, places=9)
        self.assertEqual(r.count_text(), "1 aviso")
        self.assertFalse(r.ok)

    def test_cross_named_and_deduplicated(self):
        self.add(*plate(), {"type": "circle", "c": [120, 30], "r": 5})
        r = VCO.check(self.doc, self.lay)
        cross = [i for i in r.items if i.kind == "cross"]
        self.assertEqual(len(cross), 1)                  # el círculo corta el lado derecho en dos sitios: un aviso
        self.assertIn("(en 2 sitios)", cross[0].detail)
        self.assertEqual(len(cross[0].points), 2)
        self.assertIn("círculo de Ø\u00a010", cross[0].detail)
        self.assertIn("línea de 60\u00a0mm", cross[0].detail)
        self.assertIn("Lado de la derecha", cross[0].where)

    def test_lone_line_is_loose_not_a_gap(self):
        self.add({"type": "line", "a": [0, 0], "b": [10, 0]})
        r = VCO.check(self.doc, self.lay)
        self.assertEqual(len(r.items), 1)
        self.assertIn("La línea de 10\u00a0mm va suelta", r.items[0].detail)
        self.assertIsNone(r.items[0].gap)

    def test_almost_closed_arc_is_a_gap(self):
        self.add({"type": "arc", "c": [0, 0], "r": 10, "a0": 0.0, "sweep": 6.28})
        r = VCO.check(self.doc, self.lay)
        self.assertEqual([i.kind for i in r.items], ["open"])
        self.assertIn("para cerrar", r.items[0].where)

    def test_world_point_roundtrip(self):
        wx, wy = VCO.world_point(self.lay, (10, 20))
        self.assertEqual(tuple(round(v, 9) for v in TD.world_to_mm(self.lay, wx, wy)), (10, 20))

    def test_numbers_in_spanish(self):
        self.assertEqual(VCO.fmt(6635.0), "6 635")
        self.assertEqual(VCO.fmt(0.4), "0,4")
        self.assertEqual(VCO.fmt(120), "120")


if __name__ == "__main__":
    unittest.main()
