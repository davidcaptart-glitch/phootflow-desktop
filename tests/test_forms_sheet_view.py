"""La chapa en la ventana de FORMS de verdad (D-275): desplegar, ajustar, avisos, cancelar, sacar y pestañas. Piezas sintéticas."""
import math
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

import theme as T
from forms import doc as D
from forms import engine as E
from forms import gestures as G
from forms import sheet as S
from forms import store as ST
from render3d import gizmo as GZ
from tests import forms_parts as P
from tests.test_forms_sheet import add, disc, rect
from tests.test_forms_view import wait

APP = QApplication.instance() or QApplication([])
UP = G.ZUP[:3, :3]


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin OpenGL")
class Chapa(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine(test=True)

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        from forms_view import FormsView
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.w = w = FormsView(self.cfg, self.e)
        w.setStyleSheet(T.QSS + w.styleSheet())
        self.said = []
        say = w.ui.say
        w.ui.say = lambda t, *a: (self.said.append(t), say(t))
        w._warn = w._info = self.said.append
        w.resize(1330, 780)
        w.show()
        wait(120)
        self.v, self.sh, self.fl = w.v, w.ui.sheet, w.ui.flange
        self.addCleanup(self.close)
        if not self.v.r.ok:
            self.skipTest("sin OpenGL")

    def close(self):
        wait(until=lambda: not self.w.busy)
        self.w.close()
        self.w.deleteLater()
        wait(30)

    def idle(self):
        self.assertTrue(wait(until=lambda: not self.w.busy and not self.sh._again.isActive() and self.sh._asked is None, most=60000))

    def base(self, *more):
        """La placa de 120 × 80 × 1,5 y lo que se añada después."""
        def go(p):
            add(p, rect(0, 0, 120, 80), "XY", 1.5)
            for fn in more:
                fn(p)
        self.w.change("Base", go, True)
        self.assertTrue(wait(until=lambda: not self.w.busy))
        self.assertEqual(self.w.s.failed, [])

    def edge(self, p):
        return next(k for k, ln in enumerate(self.v.shown.lines) if np.allclose((np.array(ln[0]) + ln[-1]) / 2, p, atol=1e-6))

    def at(self, p):
        lay = self.v.layout3d
        x, y, w, h = self.v._rect(lay.active)
        q, ok = GZ.project(lay.cams[lay.active], w, h, UP @ np.array(p, float))
        self.assertTrue(ok[0])
        return QPoint(round(x + q[0, 0]), round(y + q[0, 1]))

    def flanges(self, *mids, length="25"):
        """Con el ratón: la herramienta, un clic en cada arista y el botón."""
        self.w.ui.tool_btn["flange"].click()
        self.w.ui.fit()
        wait(80)
        for p in mids:
            QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, self.at(p))
        self.assertEqual(len(self.fl.edges()), len(mids))
        self.fl._type("flange.l", length)
        self.assertTrue(wait(until=lambda: self.fl.trial is not None and not self.w.busy))

    def tray(self):
        self.base()
        self.flanges((60, 0, 1.5), (120, 40, 1.5), (60, 80, 1.5), (0, 40, 1.5))
        self.fl.go.click()
        self.assertTrue(wait(until=lambda: not self.w.busy))
        self.assertEqual(self.w.s.failed, [])

    def open(self):
        self.w.ui.tabs["sheet"].click()
        self.idle()

    def texts(self):
        from PySide6.QtWidgets import QLabel
        wait(40)
        return " ".join(x.text() for x in self.sh.box.findChildren(QLabel) if x.isVisible())

    def press(self, text):
        wait(40)
        next(b for b in self.sh.box.findChildren(QPushButton) if b.isVisible() and b.text() == text).click()

    # ---------------------------------------------------------------- pestañas
    def test_flanges_from_scratch(self):
        w = self.w
        w.set_tool("flange")
        self.assertEqual(w.tool, "select")                            # sin base no hay dónde
        self.assertIn("Haz antes la base", self.said[-1])
        self.base()
        before = w.s.doc
        self.flanges((60, 0, 1.5), (120, 40, 1.5), length="3")
        self.assertIn("mide como poco 3,5 mm", self.fl.why())
        self.assertFalse(self.fl.go.isEnabled())
        self.assertFalse(w.ui.unfold_btn.isEnabled())
        for key, bad, why in (("flange.a", "180", "menos de 180°"), ("flange.r", "x", "«x» no vale")):
            was = w.opts[key]
            self.fl._type("flange.l", "25")
            self.fl._type(key, bad)
            self.assertTrue(wait(until=lambda: self.fl.trial is not None and not w.busy))
            self.assertIn(why, self.fl.why())
            self.fl._type(key, was)
        self.assertTrue(wait(until=lambda: self.fl.trial is not None and not w.busy))
        self.assertEqual(self.fl.why(), "")
        self.assertTrue(self.v.promised)                              # se ve antes de hacerla
        self.assertIs(w.s.doc, before)                                # y la receta no ha cambiado
        self.assertEqual(self.fl.go.text(), "Hacer 2 pestañas")
        self.v.setFocus()
        QTest.keyClick(self.v, Qt.Key_Return)
        self.assertTrue(wait(until=lambda: not w.busy))
        f = w.part["features"][-1]
        self.assertEqual((f["type"], len(f["edges"]), f["length"]), ("flange", 2, 25))
        self.assertFalse(self.v.promised)
        w.undo()
        self.assertTrue(wait(until=lambda: not w.busy))
        self.assertEqual([f["type"] for f in w.part["features"]], ["sketch", "extrude"])

    def test_a_flange_is_edited_in_the_tree(self):
        self.tray()
        w = self.w
        w.set_tool("select")
        fid = w.part["features"][-1]["id"]
        w.select(fid)
        self.assertEqual(set(w.ui.fields), {"length", "angle", "radius", "from", "to"})
        self.assertTrue(w.type_value(fid, "length", "30"))
        self.assertTrue(wait(until=lambda: not w.busy))
        self.assertEqual(w.s.failed, [])
        self.open()
        self.assertAlmostEqual(self.sh.u["size"][0], 120 + 2 * (30 - 3.5 + S.width(math.pi / 2, 2, 1.5, {})), 6)

    # ---------------------------------------------------------------- desplegar
    def test_the_three_places_agree(self):
        self.tray()
        self.open()
        sh = self.sh
        self.assertIn("Sale exacto", self.texts())
        self.assertIn("4 pliegues", self.texts())
        self.assertTrue(sh.to_vector.isEnabled())
        self.assertFalse(self.w.ui.std.isVisible())
        sh.table.selectRow(1)                                         # en la lista
        self.assertEqual((sh.sel, sh.flat.sel, self.v.folds["sel"]), (2, 2, 2))
        q = sh.flat.spots()[3]                                        # en el desplegado
        QTest.mouseClick(sh.flat, Qt.LeftButton, Qt.NoModifier, q.toPoint())
        self.assertEqual((sh.sel, sh.table.selectedItems()[0].text(), self.v.folds["sel"]), (3, "3", 3))
        q = self.v._spots(self.v.layout3d.active)[1]                  # en la pieza
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, QPoint(round(q[0]), round(q[1])))
        self.assertEqual((sh.sel, sh.flat.sel, sh.table.selectedItems()[0].text()), (1, 1, "1"))
        self.v.setFocus()
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.assertEqual((sh.sel, self.w.tool), (0, "unfold"))
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.assertEqual(self.w.tool, "select")
        self.assertTrue(self.w.ui.std.isVisible() and self.w.ui.bar.isVisible())
        self.assertFalse(sh.pane.isVisible() or sh.list.isVisible() or sh.panel.isVisible())

    def test_k_and_deduction_for_all_and_for_one(self):
        self.tray()
        self.open()
        sh, w = self.sh, self.w
        was = list(sh.u["size"])
        solid = w.s.shown
        e = sh.fields["k"]
        e.setFocus()
        e.selectAll()
        QTest.keyClicks(e, "0,4")
        QTest.keyClick(e, Qt.Key_Return)
        self.idle()
        self.assertIs(w.s.shown, solid)                               # el sólido no se rehace
        self.assertAlmostEqual(was[0] - sh.u["size"][0], 2 * math.pi / 2 * 0.04 * 1.5, 9)
        self.assertFalse(sh.set_rule({"k": 0.7}, "Factor K"))
        self.assertIn("más de 0 y como mucho 0,5", self.texts())
        self.assertEqual(sh.conf["rule"], {"k": 0.4})
        sh.pick(2)
        self.idle()
        self.press("Descuento")
        self.idle()
        self.assertAlmostEqual(sh.conf["bends"]["2"]["bd"], S.unfold(sh.sheet, {"k": 0.4})["bends"][1]["deduction"], 3)
        self.assertTrue(sh.set_rule({"bd": 3.2}, "Descuento"))
        self.idle()
        self.assertIn("solo este", sh.table.item(1, 6).text())
        self.assertNotIn("solo este", sh.table.item(0, 6).text())
        self.assertRegex(self.texts(), "(Ancho|Alto), antes")
        self.assertEqual(w.s._undo[-1][0], "Descuento del pliegue 2")
        now = list(sh.u["size"])
        w.undo()
        self.idle()
        self.assertNotEqual(sh.u["size"], now)
        w.redo()
        self.idle()
        self.assertEqual(sh.u["size"], now)
        w.save_now()                                                  # se guarda con la pieza
        self.assertEqual(D.first(ST.open(self.cfg, w.s.doc["id"])[0])["sheet"]["rule"], {"k": 0.4})
        self.press("Igual que los demás")
        self.idle()
        self.assertEqual(sh.conf["bends"], {})

    def test_an_own_rule_does_not_jump_to_another_fold(self):
        self.tray()
        self.open()
        sh, w = self.sh, self.w
        sh.pick(1)
        sh.set_rule({"bd": 3.2}, "Descuento")
        self.idle()
        sh.pick(0)
        w.set_value(w.part["features"][-1]["id"], "radius", 3)       # ahora todos los pliegues son otros
        self.assertTrue(wait(until=lambda: not w.busy))
        self.idle()
        self.assertFalse(any(b["own"] for b in sh.u["bends"]))
        self.assertIn("ya no se usa el ajuste propio del pliegue 1", self.texts())

    def test_other_side(self):
        self.tray()
        self.open()
        self.assertEqual({b["dir"] for b in self.sh.u["bends"]}, {"up"})
        self.press("La de fuera")
        self.idle()
        self.assertEqual({b["dir"] for b in self.sh.u["bends"]}, {"down"})

    def test_warnings_and_what_does_not_unfold(self):
        w, sh = self.w, self.sh

        def hole(p):
            add(p, disc(120, 40, 7), "XY", 10, "cut", both=True)
        self.base()
        self.flanges((120, 40, 1.5))
        self.fl.go.click()
        self.assertTrue(wait(until=lambda: not w.busy))
        w.change("Agujero", hole)
        self.open()
        self.assertIn("Sale, con partes aproximadas", self.texts())
        self.assertIn("Agujero encima de un pliegue", self.texts())
        self.assertTrue(sh.to_dxf.isEnabled())
        self.press("Ver dónde")
        x, y, z = self.v.folds["note"][0]
        self.assertLess(math.hypot(x - 120, y - 40), 8)
        w.new_doc()
        self.base(lambda p: add(p, rect(120, 0, 1.5, 80), "XY", 25, "add"))
        self.open()
        self.assertIn("1 se arregla sin riesgo", self.texts())       # un pliegue en pico ya se arregla solo (D-276)
        sh.fix.show_tab("bends")
        self.assertIn("No se puede sacar", self.texts())
        self.press("Arreglar")
        self.assertEqual(sh.fix.tab, "review")
        self.assertFalse(sh.to_vector.isEnabled() or sh.to_dxf.isEnabled())
        self.assertFalse(sh.send_vector())
        self.assertIn("mira por qué", self.said[-1])
        w.new_doc()
        w.change("Tubo", lambda p: (add(p, disc(0, 0, 20), "XY", 60), add(p, disc(0, 0, 18), "XY", 60, "cut")) and None)
        self.assertTrue(wait(until=lambda: not w.busy))
        self.open()
        self.assertIsNone(sh.u)
        self.assertIn("Es un tubo cerrado", self.texts())

    def test_cancel_and_deadline(self):
        """Un desplegado que no acaba: se cancela, o se para solo, y se sigue trabajando."""
        self.tray()
        self.open()
        sh, w = self.sh, self.w
        good = sh.u

        def stuck(eng, *_a, cancel=None, **_k):
            eng.call("_hang", {}, 60, None, cancel)
        with mock.patch.object(S, "unfold_in", stuck):
            sh.set_rule({"k": 0.3}, "Factor K")
            self.assertTrue(wait(until=lambda: sh.stop.isVisible()))
            self.assertIs(sh.u, good)                                 # el de antes sigue a la vista
            self.assertFalse(sh.to_vector.isEnabled())                # pero no se saca: no es el que se ha pedido
            sh.stop.click()
            self.assertTrue(wait(until=lambda: not w.busy, most=5000))
        wait(150)
        self.assertIn("Has cancelado el cálculo", self.texts())
        self.assertIs(sh.u, good)
        self.assertFalse(sh.to_vector.isEnabled())
        self.press("Volver a calcular")
        self.idle()
        self.assertNotEqual(sh.u["size"], good["size"])
        self.assertTrue(sh.to_vector.isEnabled())

        def late(*_a, **_k):
            raise ValueError("Este desplegado tarda más de 20 segundos y se ha parado")
        with mock.patch.object(S, "unfold_in", late):
            sh.set_rule({"k": 0.35}, "Factor K")
            self.idle()
        self.assertIn("se ha parado", self.texts())
        sh.again()
        self.idle()
        self.assertTrue(sh.u["ok"])

    # ---------------------------------------------------------------- sacar
    def test_to_vector_and_dxf(self):
        import vector_model as VM
        from sketch2d import dxf
        self.tray()
        self.w.s.doc["name"] = "Bandeja"
        self.open()
        sh, w = self.sh, self.w
        asked = []

        class Shell:
            def open_in(self, *a):
                asked.append(a)
                return True
        w.shell = Shell()
        self.assertTrue(sh.send_vector())
        env, path, since, back = asked[0]
        self.assertEqual((env, since, back, os.path.basename(path)), ("vector", "forms", True, "Bandeja · desplegado" + VM.EXT))
        names = [c["name"] for c in VM.load(path)["root"]["children"]]
        self.assertCountEqual(names, ["CORTE", "PLIEGUE_ARRIBA", "Notas de pliegue"])
        w.shell = None
        out = os.path.join(self.cfg, "b.dxf")
        w._save_path = lambda *_a: out
        self.assertEqual(sh.save_dxf(), out)
        sk, _rep = dxf.read(out)
        self.assertEqual({e.get("layer") for e in sk["entities"] if e["type"] == "line"}, {"CORTE", "PLIEGUE_ARRIBA"})
        w._save_path = lambda *_a: ""
        self.assertEqual(sh.save_dxf(), "")

    def test_actions(self):
        from actions import bind as AB
        self.tray()
        AB.run("forms.sheet.unfold")
        self.idle()
        self.assertEqual(self.w.tool, "unfold")
        got = []
        with mock.patch("forms_sheet_view.SO.save_vector", lambda *a: got.append(a) or os.path.join(self.cfg, "x.pfvector")):
            AB.run("forms.sheet.to_vector")
        self.assertEqual(len(got), 1)
        AB.run("forms.sheet.flange")
        self.assertEqual(self.w.tool, "flange")


if __name__ == "__main__":
    unittest.main()
