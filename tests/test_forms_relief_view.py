"""«Grabar y relieve» en la ventana de FORMS: tocar, escribir, avisos con arreglo, arrastrar el marco, grabar, cambiar y deshacer."""
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

import forms_prefs as FPR
import forms_relief_card as RC
import relief_art as RA
from forms import doc as D
from forms import relief as RL
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box, rod

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="20mm" viewBox="0 0 40 20"><g fill="none" stroke="#000" stroke-width="1">'
       '<path d="M2 10 L38 10"/><circle cx="20" cy="10" r="6"/></g></svg>')


class Piezas(unittest.TestCase):
    def test_en_dos_lineas(self):
        self.assertEqual(RC.two_lines("TALLER SOLANA"), "TALLER\nSOLANA")
        self.assertIsNone(RC.two_lines("SOLANA"))

    def test_esquivar_los_agujeros(self):
        info = {"size": [40, 10], "span": [[-50, -30], [50, 30]], "near": [[-20, -4, -12, 4], [12, -4, 20, 4]]}
        self.assertEqual([abs(x) for x in RL.dodge(info)], [0, 9.5])
        self.assertIsNone(RL.dodge({**info, "size": [40, 58]}))


@unittest.skipUnless(P.HAS, P.WHY)
class Grabar(V.Ventana):
    def setUp(self):
        super().setUp()
        self.least = {}
        for name, fn in (("least", lambda k: self.least.get(k)), ("set_least", self.least.__setitem__)):
            m = mock.patch.object(FPR, name, fn)
            m.start()
            self.addCleanup(m.stop)

    def shut(self):
        V.wait(420)
        for _k in range(80):
            V.wait(50)
            if not self.w.busy:
                break
        self.idle()

    def block(self, *size):
        self.w.change("Bloque", lambda p: box(p, 0, 0, *size), True)
        self.idle()

    def text(self, words, **k):
        w = self.w
        w.use_relief({**w.rel, "art": {**w.rel["art"], "text": words, **k}})
        self.shut()

    def test_de_la_primera_cara_a_deshacer(self):
        w = self.w
        self.block(120, 60, 8)
        one = self.vol
        w.ui._press("text3d")
        self.assertFalse(w.ui.rel_go.isEnabled())
        self.click((60, 30, 8))
        self.shut()
        w.ui.rel_text.setText("")
        V.QTest.keyClicks(w.ui.rel_text, "SOLANA")
        self.shut()
        self.assertEqual((w.rel["art"]["text"], w.ui.rel_text.text(), w.trial_bad()), ("SOLANA", "SOLANA", ""))
        self.assertIn("Cabe y aguanta", w.ui.rel_say[-1])
        self.assertTrue(w.ui.rel_go.isEnabled())
        self.assertIsNotNone(w.v.stamp)
        self.assertEqual(len(w.part["features"]), 2)                                    # aún no ha cambiado nada
        w.ui.rel_go.click()
        self.shut()
        self.assertEqual((w.tool, w.feature()["type"], w.s.failed), ("select", "relief", []))
        self.assertIn("SOLANA", w.op_name(w.sel))
        self.assertLess(self.vol, one)
        fid = w.sel
        w.ui.card["Cómo:False"].click()                                                # hundido → relieve
        self.shut()
        self.assertEqual((D.get(w.part, fid)["deep"], w.s.failed), (False, []))
        self.assertGreater(self.vol, one)
        w.undo()
        self.shut()
        w.undo()
        self.shut()
        self.assertAlmostEqual(self.vol, one, places=5)

    def test_avisos_y_sus_arreglos(self):
        w = self.w
        self.block(60, 40, 2)
        w.set_tool("text3d")
        w._did("relief", {"face": next(f for f in w.v.shown.faces if f["frame"]["n"][2] > 0.9), "p": [30, 20, 2]})
        self.text("TALLER SOLANA", size=14)
        self.assertIn("Reducirlo", w.ui.rel_fix[0].text())
        self.assertEqual(w.ui.rel_fix[1].text(), "En dos líneas")
        w.ui.rel_fix[0].click()
        self.shut()
        self.assertEqual((w.ui.rel_warns, w.trial_bad()), ([], ""))
        self.least["wall"] = 1.5
        w.changed.emit()
        self.assertEqual(w.ui.rel_go.text(), "Grabar igual")
        w.ui.rel_fix[0].click()
        self.shut()
        self.assertEqual((w.rel["depth"], w.ui.rel_warns), (0.5, []))

    def test_probar_los_arreglos_rodear_y_alinear(self):
        w = self.w
        w.change("Placa", lambda p: (box(p, 0, 0, 80, 40, 2), rod(p, "XY", 3, 10, at=(52, 20), op="cut")), True)
        self.idle()
        self.least.update(wall=1.5, line=0.4)
        w.set_tool("text3d")
        w._did("relief", {"face": next(f for f in w.v.shown.faces if f["frame"]["n"][2] > 0.9), "p": [20, 20, 2]})
        self.text("TALLER", size=8)
        self.assertEqual({x["key"] for x in w.ui.rel_warns} >= {"holes", "wall"}, True, w.ui.rel_warns)
        w.ui.rel_all.click()
        for _k in range(6):
            self.shut()
        self.assertEqual((w.ui.rel_warns, w.trial_bad(), w.rel["depth"], w.rel_fixed), ([], "", 0.5, None))
        self.text("TALLER", size=8)
        w.use_relief({**RC.middle(w.rel), "around": 0.0})
        self.shut()
        b = next(b for b in w.ui.rel_fix if "Rodear" in b.text())
        b.click()
        self.shut()
        self.assertEqual((w.rel["around"], w.ui.rel_warns, w.trial_bad()), (1.0, [], ""))
        self.assertIn("Libre al rodear", w.ui.card)
        w.ui.rel_side.menu().actions()[3].trigger()                                    # abajo
        self.shut()
        self.assertEqual((w.rel["to"], w.trial_bad()), ([0, -1], ""))
        self.assertAlmostEqual(min(p[1] for s in w.v.stamp.info["box"] for p in s), 5, places=3)
        w.ui.rel_mid.click()
        self.shut()
        self.assertEqual(w.rel["to"], [0, 0])
        s = w.ui.card["Profundidad:deslizador"]
        s.setValue(12)
        self.shut()
        self.assertEqual((w.rel["depth"], w.trial_bad()), (1.2, ""))

    def test_el_marco_se_arrastra(self):
        w = self.w
        self.block(120, 60, 8)
        w.set_tool("text3d")
        w._did("relief", {"face": next(f for f in w.v.shown.faces if f["frame"]["n"][2] > 0.9), "p": [60, 30, 8]})
        self.text("SOLANA")
        g = w.v.stamp
        ps = g.points()

        def drag(a, b):
            Q = V.QTest
            Q.mousePress(self.v, V.Qt.LeftButton, V.Qt.ControlModifier, self.at(a))
            Q.mouseMove(self.v, self.at(b))
            w.v.stamp.move(self.at(b).x(), self.at(b).y(), True)
            w.v.paint_ok = self.v.grab()                                             # se pinta mientras se arrastra
            Q.mouseRelease(self.v, V.Qt.LeftButton, V.Qt.ControlModifier, self.at(b))
            self.shut()
        o = np.array(g.info["frame"]["o"])
        drag(o, o + [10, 5, 0])
        self.assertLess(np.abs(np.abs(w.rel["move"]) - [10, 5]).max(), 0.8, w.rel["move"])
        size = w.rel["art"]["size"]
        ps = w.v.stamp.points()
        c = np.array(w.v.stamp.info["frame"]["o"])
        drag(ps["size(1, 1)"], c + (ps["size(1, 1)"] - c) * 1.3)
        self.assertAlmostEqual(w.rel["art"]["size"] / size, 1.3, delta=0.06)
        self.assertEqual(w.trial_bad(), "")

    def test_curva_y_dibujo_de_lineas(self):
        w = self.w
        w.change("Barra", lambda p: rod(p, "XY", 20, 60), True)
        self.idle()
        w.set_tool("text3d")
        f = next(f for f in w.v.shown.faces if f["kind"] == "cylinder")
        w._did("relief", {"face": f, "p": [0, -20, 30]})
        self.text("SOL")
        self.assertEqual(w.trial_bad(), "")
        self.assertIn("En una cara curva:straight", w.ui.card)
        w.ui.card["En una cara curva:straight"].click()
        self.shut()
        self.assertEqual((w.rel["way"], w.trial_bad()), ("straight", ""))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "marca.svg")
            with open(p, "w", encoding="utf-8") as h:
                h.write(SVG)
            with mock.patch.object(w, "ask_drawing", lambda: p):
                w.ui.card["Qué pones:drawing"].click()
        self.shut()
        self.assertEqual((w.rel["art"]["kind"], w.trial_bad()), ("drawing", ""))
        for k in ("Líneas abiertas:left", "Líneas cerradas:in", "Puntas:flat"):
            self.assertIn(k, w.ui.card)
        w.ui.card["Líneas cerradas:in"].click()
        self.shut()
        self.assertEqual(w.rel["art"]["line"]["closed"], "in")
        w.ui.card["Qué pones:text"].click()                                            # el texto de antes sigue ahí
        self.shut()
        self.assertEqual(w.rel["art"]["text"], "SOL")
        self.assertIsNotNone(RA.regions(w.rel["art"]))


for _n in [n for n in dir(V.Ventana) if n.startswith("test_")]:                              # solo las de aquí
    setattr(Grabar, _n, None)

if __name__ == "__main__":
    unittest.main()
