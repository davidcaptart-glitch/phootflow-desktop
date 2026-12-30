"""Reconocer operaciones con la ventana real: preguntar al traer la pieza, cambiarlas, quitarlas y volver a pedirlo (D-530)."""
import os
import unittest

from PySide6.QtWidgets import QPushButton

from forms import export as X
from forms import gestures as G
from forms import recognize as RZ
from tests import test_forms_view as V


class Reconocer(V.Ventana):
    def drilled(self):
        """La placa de 60 × 40 × 8 con dos agujeros y un redondeo, en un STEP."""
        w = self.w
        self.plate()
        top = next(f for f in w.s.shown["topology"]["faces"] if f.get("frame") and f["frame"]["n"][2] > 0.9)
        w.change("Agujeros", lambda p: [G.drill(p, top, (x, 20), 6.0) for x in (15, 45)][-1])
        self.idle()
        e = next(e for e in w.s.shown["topology"]["edges"] if e["kind"] == "line" and abs(e["ends"][0][2] - e["ends"][1][2]) > 7)
        w.change("Redondeo", lambda p: G.round_edges(p, [e], 4.0))
        self.idle()
        p = os.path.join(self.cfg, "placa.step")
        X.export(w.engine, w.part, p)
        vol = self.vol
        w.save_now()
        w.new_doc()
        self.idle()
        w._choose_body = lambda r: (0, None, False)
        return p, vol

    def test_se_pregunta_se_cambia_y_se_quita(self):
        p, vol = self.drilled()
        w, asked = self.w, []
        w._ask = lambda t: (asked.append(t), True)[1]
        w.import_file(p)
        self.assertTrue(V.wait(until=lambda: not w.busy and RZ.found(w.part), most=60000))
        self.idle()
        self.assertIn("extrusiones con 2 agujeros y 1 redondeo", asked[0])
        self.assertIn("propuesta de PhootFlow", asked[0])
        self.assertEqual(self.types, ["import", "sketch", "extrude", "sketch", "hole", "fillet"])
        self.assertAlmostEqual(self.vol, vol, delta=1e-3)
        w.toggle_off(w.part["features"][0]["id"])             # la que se trajo no se enciende: saldría dos veces
        self.idle()
        self.assertTrue(w.part["features"][0]["off"])
        hole = w.part["features"][4]
        w.select(hole["id"])
        self.assertIn("Dejarla como venía", [b.text() for b in w.ui.props.findChildren(QPushButton)])
        w.unrecognize(hole["id"])                             # solo esa
        self.idle()
        self.assertEqual(self.types, ["import", "sketch", "extrude", "fillet"])      # los agujeros, dentro del croquis de la base
        self.assertAlmostEqual(self.vol, vol, delta=1e-3)
        w.undo()
        self.idle()
        self.assertEqual(self.types, ["import", "sketch", "extrude", "sketch", "hole", "fillet"])
        w.change("Diámetro", lambda q: next(f for f in q["features"] if f["type"] == "hole").update(diameter=10))
        self.idle()
        self.assertLess(self.vol, vol - 500)
        n = len(asked)
        w.unrecognize()                                       # todo: avisa de que se pierde el cambio
        self.idle()
        self.assertEqual(len(asked), n + 1)
        self.assertEqual(self.types, ["import"])
        self.assertAlmostEqual(self.vol, vol, delta=1e-3)
        w.save_now()
        self.assertTrue(w.recognize())                        # y se puede volver a pedir
        self.idle()
        self.assertEqual(self.types, ["import", "sketch", "extrude", "sketch", "hole", "fillet"])
        pid = w.s.doc["id"]
        w.save_now()
        w.new_doc()
        self.idle()
        w.open_id(pid)
        self.idle()
        self.assertAlmostEqual(self.vol, vol, delta=1e-3)
        w.unrecognize()                                       # también después de cerrar y abrir
        self.idle()
        self.assertEqual(self.types, ["import"])
        self.assertAlmostEqual(self.vol, vol, delta=1e-3)

    def test_decir_que_no_la_deja_como_vino(self):
        p, vol = self.drilled()
        w, asked = self.w, []
        w._ask = lambda t: (asked.append(t), False)[1]
        w.import_file(p)
        self.assertTrue(V.wait(until=lambda: not w.busy and asked, most=60000))
        self.idle()
        self.assertEqual((self.types, len(asked)), (["import"], 1))
        self.assertAlmostEqual(self.vol, vol, delta=1e-3)


for _n in [n for n in dir(V.Ventana) if n.startswith("test")]:      # solo las de aquí
    setattr(Reconocer, _n, None)

if __name__ == "__main__":
    unittest.main()
