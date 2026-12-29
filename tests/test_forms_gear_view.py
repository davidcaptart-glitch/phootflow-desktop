"""Los engranajes en la ventana de FORMS: la pareja con la distancia entre ejes a la vista, la que se escribe, una rueda más, sus asas y cambiarla."""
import math
import unittest

import numpy as np

import forms_gear_card as GA
from forms import doc as D
from forms import gear_pair as GP
from forms import gestures as G
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box


class Cuentas(unittest.TestCase):
    def test_every_pair_goes_in_and_comes_back(self):
        for k in GP.KINDS:
            m = GP.fresh(k)
            d = D.new_part("Pareja")
            ids = GP.put(d, m)
            self.assertEqual(len(GP.solved(d)), 2, k)
            for fid in ids:
                self.assertEqual(GP.of(d, fid), ({**m, "width2": None if m["width2"] in (None, m["width"]) else m["width2"]}, ids))
            self.assertEqual(GP.change(d, {**m, "z2": m["z2"] + 1}, ids), ids)
            self.assertEqual(GP.of(d, ids[1])[0]["z2"], m["z2"] + 1)
            self.assertTrue(dict(GP.facts(*GP.look(m, {}))))
            for other in GP.KINDS:
                GP.look(GP.to_kind(m, other), {})

    def test_the_distance_you_need(self):
        """Se escribe entre ejes y cambia el módulo, también con ruedas de pocos dientes, que llevan corrección."""
        for z1, z2 in ((20, 40), (9, 20), (10, 10)):
            m = {**GP.fresh(), "z1": z1, "z2": z2}
            for d in (50, 33.3):
                self.assertAlmostEqual(GP.look({**m, "module": GP.module_for(m, {}, d)}, {})[1]["centers"], d, 5)
        with self.assertRaises(ValueError):
            GP.module_for(GP.fresh(), {}, 0)

    def test_words(self):
        f = dict(GP.facts(*GP.look(GP.fresh(), {})))
        self.assertEqual((f["Entre ejes"], f["Una vuelta de la segunda"], f["Miden por fuera"]), ("60 mm", "2 de la primera", "Ø 44 y Ø 84 mm"))
        self.assertIn("Del eje a la cremallera", dict(GP.facts(*GP.look(GP.fresh("rack"), {}))))


@unittest.skipUnless(P.HAS, P.WHY)
class Ventana(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:                       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def ready(self):
        for _k in range(120):
            V.wait(50)
            if not self.w.busy and self.w.gear_ready():
                break
        self.idle()
        self.assertEqual(self.w.gear_bad(), "")
        self.assertTrue(self.w.ui.gear_go.isEnabled())

    def write(self, key, text):
        e = self.w.ui.card[key]
        e.setText(text)
        e.setModified(True)
        e.editingFinished.emit()

    def out(self, make, n):
        """Lo que se hace sale a un ensamblaje de `n` piezas, sin nada que no cuadre; luego se vuelve a una pieza vacía."""
        w = self.w
        make()
        self.assertTrue(V.wait(until=lambda: not w.busy and w.asm is not None and not w.asm.busy and len(w.asm.doc["copies"]) == n))
        self.assertEqual((w.asm.got["report"].failed, len(w.asm.doc["joints"])), ({}, 1))
        w.new_doc()
        self.idle()

    def gears(self):
        return [f for f in self.w.part["features"] if f["type"] == "gear"]

    def over(self, kinds):
        """El ratón por todo el lienzo: nada se rompe, y dice esto."""
        v, got = self.w.v, set()
        for x in range(60, v.width() - 60, 45):
            for y in range(60, v.height() - 60, 45):
                d = v.stamp.touch(x, y)
                got.add(d and d["kind"])
        self.assertLessEqual(kinds, got)

    def test_a_pair(self):
        """La pareja de fábrica, con otra distancia, en su sitio; un fallo dicho en palabras; hecha, cambiada y deshecha."""
        w = self.w
        w.set_tool("gear")
        self.ready()
        self.assertEqual((w.ui.r_title.text(), w.ui.card["Dato:Entre ejes"].text(), len(w.v.stamp.seen)), ("Engranajes", "60 mm", 2))
        a, b = GP.axle(*w.v.stamp.seen)
        self.assertAlmostEqual(float(np.linalg.norm(b - a)), 60)
        self.write("Entre ejes", "45")
        self.ready()
        self.assertEqual((w.gr["m"]["module"], w.ui.card["Dato:Entre ejes"].text()), (1.5, "45 mm"))
        w.tap_gear({"kind": "spot", "where": "XY", "p": (10, 5)})
        self.ready()
        self.assertEqual(w.v.stamp.seen[0]["o"][:2], [10, 5])
        self.write("Agujero", "90")
        self.idle()
        self.assertTrue(w.gear_bad())
        self.assertFalse(w.ui.gear_go.isEnabled())
        self.write("Agujero", "5")
        self.ready()
        m = dict(w.gr["m"])
        self.out(w.ui.gear_go.click, 2)                                                       # cada rueda, su pieza (D-513)
        w.change("Pareja", lambda p: GP.put(p, m)[-1])                                        # y una pareja de antes, en una sola pieza, se sigue pudiendo cambiar
        self.idle()
        one, two = self.gears()
        self.assertEqual((w.tool, w.sel, two["mate"], w.op_name(one["id"]), w.op_name(two["id"])), ("select", two["id"], one["id"], "Engranaje recto 1", "Engranaje recto 2"))
        self.assertEqual((w.s.failed, len(w.s.shown["bodies"]), w.ui.card["Dato:Entre ejes"].text()), ([], 2, "45 mm"))
        self.assertTrue(w.open_gear(one["id"]))
        self.ready()
        self.write("Sus dientes", "30")
        self.ready()
        w.apply()
        self.idle()
        self.assertEqual(([f["id"] for f in self.gears()], self.gears()[1]["teeth"], w.ui.card["Dato:Entre ejes"].text()), ([one["id"], two["id"]], 30, "37,5 mm"))
        w.undo()
        self.idle()
        w.undo()
        self.idle()
        self.assertEqual(self.gears(), [])

    def test_one_more_and_its_grips(self):
        """Una tercera que engrana con la segunda, por el lado que se toca; y las asas: dientes, ancho y de qué lado."""
        from forms import grips as GR
        w = self.w
        w.change("Pareja", lambda p: GP.put(p, GP.fresh())[-1])
        self.idle()
        two = self.gears()[1]["id"]
        w.set_tool("gear")
        self.ready()
        w.v.fit()
        self.over({"mate", "spot"})
        w.tap_gear({"kind": "mate", "id": two})
        self.ready()
        w.tap_gear({"kind": "spot", "where": "XY", "p": (60, 90)})
        self.ready()
        self.assertEqual(w.gr["m"]["dir"], 90)
        self.assertAlmostEqual(w.v.stamp.seen[1]["o"][1], 80, 4)
        doc, m = w.s.doc, dict(w.gr["m"])
        self.out(w.apply, 2)                                                                  # la pieza, que ya está, y la nueva
        w._set_doc(doc, False)
        self.idle()
        w.change("Otra", lambda p: GP.put(p, m)[-1])
        self.idle()
        self.assertEqual((len(self.gears()), w.s.failed), (3, []))
        w.select(two)
        self.idle()
        by = {g.key: g for g in w.v.grips.items}
        self.assertEqual({k: round(g.value, 6) for k, g in by.items()}, {"width": 10, "dir": 0, "teeth": 40})
        g = by["teeth"]
        ray = lambda q: (q + np.array([0, 0, 50.0]), np.array([0, 0, -1.0]))  # noqa: E731
        g.grab(ray(g.at))
        self.assertEqual(g.value_at(ray(g.at + g.dir * 4.2)), 42)
        w.change("Dientes", lambda p: GR.put(p, g, 42.0) and None)
        self.idle()
        now = next(x for x in w.v.grips.items if x.key == "teeth")
        self.assertAlmostEqual(float(np.linalg.norm(now.at - g.at_value(42))), 0, 4)                 # el asa se queda bajo el ratón
        turn = next(x for x in w.v.grips.items if x.key == "dir")
        w.change("Lado", lambda p: GR.put(p, turn, 30.0) and None)
        self.idle()
        at = next(x for x in w.v.grips.items if x.key == "dir").at
        self.assertAlmostEqual(float(np.linalg.norm(at - turn.at_value(30.0))), 0, 4)

    def test_the_others_and_on_a_face(self):
        w = self.w
        w.change("Bloque", lambda p: box(p, 0, 0, 80, 60, 20) and None, True)
        self.idle()
        top = next(f for f in w.v.shown.faces if f["kind"] == "plane" and f["frame"]["n"][2] > .9)
        w.set_tool("gear")
        self.ready()
        self.over({"spot"})
        w.tap_gear({"kind": "spot", "where": top, "p": (0, 0)})
        self.ready()
        self.assertAlmostEqual(w.v.stamp.seen[0]["o"][2], 20, 6)
        self.assertLess(float(np.linalg.norm(np.array(w.v.stamp.seen[0]["o"]) - G.frame_of(top)["o"])), 1e-6)
        for k in ("rack", "worm", "bevel"):
            w.ui.card["Tipo:" + k].click()
            self.ready()
            self.assertEqual(len(w.v.stamp.seen), 2, k)
        self.assertIsNone(GP.axle(*w.v.stamp.seen))                                           # los ejes de los cónicos se cruzan
        w.gear_with("one")
        self.ready()
        w.apply()
        self.idle()
        self.assertEqual((len(self.gears()), w.s.failed, w.op_name(w.sel)), (1, [], "Engranaje cónico 1"))
        self.assertTrue(math.isfinite(self.vol))
        self.assertEqual(GA.name_of(self.gears()[0]), "Engranaje cónico")
        w.change("Pareja", lambda p: GP.put(p, GP.fresh("bevel")), True)
        self.idle()
        self.assertEqual([w.ui.note(f) for f in self.gears()[1:]], ["20 dientes", "40 dientes"])


if __name__ == "__main__":
    unittest.main()
