"""«Rosca por fuera» en la ventana de FORMS: tocar el cilindro, elegir la rosca, su tapa, cambiarla y deshacer."""
import unittest

import numpy as np

import forms_thread_card as TD
from forms import doc as D
from forms import holes as HO
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_sheet import disc


@unittest.skipUnless(P.HAS, P.WHY)
class Rosca(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:                       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def rod(self, dia=20, long=20, bore=0):
        def go(p):
            f = D.add(p, "sketch", plane="XY", offset=0, sketch=disc(0, 0, dia / 2))
            D.add(p, "extrude", sketch=f, op="new", distance=long)
            if bore:
                f = D.add(p, "sketch", plane="XY", offset=3, sketch=disc(0, 0, bore / 2))
                D.add(p, "extrude", sketch=f, op="cut", through=True)
        self.w.change("Cilindro", go, True)
        self.idle()

    def ready(self, bad=False):
        for _k in range(160):
            V.wait(50)
            if not self.w.busy and self.w.thread_ready():
                break
        self.idle()
        self.assertEqual(bool(self.w.thread_bad()), bad, self.w.trial["failed"])
        self.assertEqual(self.w.ui.thread_go.isEnabled(), not bad)

    def tap(self, radius):
        """Toca la pared de ese radio, donde esté en el lienzo."""
        c = self.w.v
        for x in range(4, c.width(), 9):
            for y in range(4, c.height(), 9):
                d = c.stamp.touch(x, y)
                if d and abs(d["radius"] - radius) < 1e-6:
                    self.w.tap_thread(d)
                    return d
        self.fail(f"no se ve ninguna pared de radio {radius}")

    def write(self, key, text):
        e = self.w.ui.card[key]
        e.setText(text)
        e.setModified(True)
        e.editingFinished.emit()

    def types(self):
        return [f["type"] for f in self.w.part["features"]]

    def test_a_jar_and_its_lid(self):
        w = self.w
        self.rod(dia=48, long=16, bore=36)
        w.set_tool("thread")
        self.assertFalse(w.ui.thread_go.isEnabled())
        self.tap(24)
        self.ready()
        self.assertEqual((w.th["size"], w.th["pitch"]), ("M48", 5))                       # la de su diámetro, sin buscarla
        i = next(i for i, r in enumerate(HO.pitches("M", "M48")) if r["pitch"] == 3)
        w.ui.card["Paso"].setCurrentIndex(i)
        w.ui.card["Paso"].activated.emit(i)
        self.ready()
        w.ui.card["Tapa:True"].click()
        self.ready()
        self.write("Pared", "3")
        self.ready()
        self.assertEqual(len(w.trial["bodies"]), 2)
        w.apply()
        self.idle()
        self.assertEqual((self.types()[-2:], w.tool, w.s.failed), (["thread", "cap"], "select", []))
        th, cap = w.part["features"][-2:]
        self.assertEqual((th["thread"]["kind"], th["thread"]["pitch"], cap["to"], cap["wall"]), ("MF", 3, th["id"], 3))
        self.assertEqual(w.ui.note(th), "M48 × 3 · modelada")
        self.assertEqual(w.op_name(cap["id"]), "Tapa de rosca 1")
        # con doble clic en la tapa se vuelve a la rosca, y quitarla deja solo la rosca
        w.select(cap["id"])
        self.idle()
        self.assertTrue(w.open_thread(cap["id"]))
        self.assertEqual((w.th["edit"], w.th["capid"], w.th["wall"]), (th["id"], cap["id"], 3))
        self.ready()
        self.assertIsNotNone(w.thread_face())
        w.ui.card["Tapa:False"].click()
        self.ready()
        w.apply()
        self.idle()
        self.assertEqual(self.types().count("cap"), 0)
        w.undo()
        self.idle()
        self.assertEqual(self.types()[-2:], ["thread", "cap"])

    def test_says_why_and_edits_the_one_there(self):
        w = self.w
        self.rod()
        w.set_tool("thread")
        with self.assertRaises(ValueError):
            w.tap_thread(None)
        self.tap(10)
        self.ready()
        self.write("Largo", "50")
        self.ready(bad=True)
        self.assertIn("no puede medir 50", w.thread_bad())
        self.write("Largo", "12")
        self.ready()
        w.apply()
        self.idle()
        fid = w.part["features"][-1]["id"]
        w.set_tool("thread")
        self.tap(9.8)
        self.assertEqual((w.th["edit"], w.th["length"]), (fid, 12))
        self.ready()
        w.set_tool("select")

    def test_from_a_picked_face_and_the_gap(self):
        w = self.w
        self.rod(dia=21)
        w.set_tool("thread")
        self.assertEqual(w.thread_gap(), HO.GAP)
        self.tap(10.5)
        self.assertEqual(w.th["size"], "M20")
        self.ready()
        self.assertFalse(np.isnan(w.th["dia"]))
        put = TD.put(D.new_part(), {**w.th, "gap": 0.35}, 0.35)
        self.assertTrue(put)


if __name__ == "__main__":
    unittest.main()
