"""Revisar y arreglar una chapa en la ventana de FORMS de verdad (D-277). Piezas sintéticas mal hechas a propósito."""
import os
import unittest
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLabel

import forms_sheet_fix_view as FV
import production as PR
from forms import doc as D
from forms import export as X
from forms import importer as I
from forms import sheet_check as C
from forms import sheet_fix as F
from tests import forms_parts as P
from tests import test_forms_sheet_view as TV
from tests.test_forms_sheet import add, disc, rect
from tests.test_forms_view import wait


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin OpenGL")
class Arreglar(unittest.TestCase):
    setUpClass, tearDownClass = TV.Chapa.__dict__["setUpClass"], TV.Chapa.__dict__["tearDownClass"]
    close, base, edge, at, texts, press = (TV.Chapa.__dict__[k] for k in ("close", "base", "edge", "at", "texts", "press"))

    def setUp(self):
        TV.Chapa.setUp(self)
        self.fx = self.sh.fix
        self.w._ask = lambda t: (self.said.append(t), self.yes)[1]
        self.yes = True

    def idle(self):
        self.assertTrue(wait(until=lambda: not self.w.busy and not self.sh._again.isActive() and self.sh._asked is None and self.fx._asked is None, most=60000))
        wait(60)

    def bad(self, short=True):
        """Lengüeta sin cortes y con poco radio, un agujero pegado al pliegue y, si se pide, una pestaña corta."""
        def go(p):
            add(p, rect(0, 0, 120, 80), "XY", 1.5)
            D.add(p, "flange", edges=[P.edge(P.call(self.e, p), (120, 40, 1.5))["ref"]], length=25, radius=0.5, **{"from": 20, "to": 20})
            if short:
                D.add(p, "flange", edges=[P.edge(P.call(self.e, p), (0, 40, 1.5))["ref"]], length=4.5, radius=1.5)
            add(p, disc(113, 40, 4), "XY", 10, "cut", both=True)
        self.w.change("Pieza", go, True)
        self.assertTrue(wait(until=lambda: not self.w.busy))
        self.assertEqual(self.w.s.failed, [])
        self.open()

    def open(self):
        self.w.ui.tabs["sheet"].click()
        self.idle()

    def rows(self):
        return " ".join(x.text() for x in self.fx.rows.findChildren(QLabel) if x.isVisible())

    def test_the_whole_way(self):
        w, sh, fx = self.w, self.sh, self.fx
        self.bad()
        solid = w.s.shown
        self.assertEqual((fx.tab, [(x["n"], x["code"]) for x in fx.items]), ("review", [(1, "radius"), (2, "relief"), (3, "hole_bend"), (4, "flange")]))
        self.assertIn("4 cosas por revisar", self.texts())
        self.assertEqual(fx.tabs["review"].text(), "Por revisar · 4")
        self.assertEqual({m[0] for m in sh.flat.marks}, {1, 2, 3, 4})             # en el desplegado y en la pieza
        self.assertEqual({m[0] for m in self.v.folds["marks"]}, {1, 2, 3, 4})
        # antes de sacarla sin arreglar, avisa
        self.yes = False
        self.assertFalse(sh.send_vector())
        self.assertIn("4 cosas siguen sin arreglar", self.said[-1])
        # lo seguro: se ve antes de hacerlo, y se puede quitar una
        self.press("Arreglar todo lo seguro")
        self.idle()
        self.assertTrue(fx.before.isVisible() and not self.v.isVisible())
        self.assertIs(w.s.shown, solid)
        self.assertEqual(fx.go.text(), "Hacer estos 2 arreglos")
        fx.tick(fx.todo("safe")[1], False)
        self.assertFalse(fx.do_safe())                                            # lo que se ve ya no es lo marcado
        self.idle()
        self.assertEqual(fx.go.text(), "Hacer este arreglo")
        fx.tick(fx.todo("safe")[1], True)
        self.idle()
        fx.go.click()
        self.idle()
        self.assertEqual(w.s.failed, [])
        self.assertTrue(self.v.isVisible())
        self.assertEqual(len(fx.done()), 2)
        # después, una decisión cada vez
        self.assertEqual((fx.mode, fx.now["code"]), ("ask", "hole_bend"))
        self.assertIn("Decisión 1 de 2", self.texts())
        self.assertIn("Las siguientes", self.rows())
        self.assertIsNotNone(sh.flat.focus)
        fx.go.click()
        self.idle()
        self.assertEqual(fx.now["code"], "flange")
        self.assertIn("Decisión 2 de 2", self.texts())
        fx.opts["keep"].click()
        self.assertEqual(fx.option, "keep")
        fx.go.click()
        self.idle()
        # el resultado
        self.assertEqual((fx.mode, len(fx.done()), fx.todo()), ("", 3, []))
        self.assertIn("3 arregladas, 1 como estaba", self.texts())
        self.assertIn("Igual que antes", self.texts())
        self.assertIn("Pestaña muy corta: como estaba", self.rows())
        self.assertIn("5,25 mm", self.rows())
        self.press("Comparar con la original")
        wait(60)
        self.assertTrue(fx.before.isVisible())
        self.assertNotEqual(fx.before.u["size"], sh.flat.u["size"])
        self.press("Volver a la pieza")
        # deshacer uno solo: los otros siguen
        fx.undo_one(next(x["id"] for x in fx.done() if x["what"] == "De un agujero a un pliegue"))
        self.idle()
        self.assertEqual((len(fx.done()), [x["code"] for x in fx.todo()]), (2, ["hole_bend"]))
        fx.undo_one()
        self.idle()
        self.assertEqual((fx.done(), len(fx.todo())), ([], 3))                    # lo dejado a propósito sigue dejado
        w.undo()
        self.idle()
        self.assertEqual(len(fx.done()), 2)

    def test_clicks_on_the_numbers(self):
        self.bad(False)
        n, q, *_r = next(m for m in self.sh.flat.marks if m[0] == 1)
        QTest.mouseClick(self.sh.flat, Qt.LeftButton, Qt.NoModifier, self.sh.flat.at(q).toPoint())
        self.assertEqual(self.fx.chosen()["n"], n)
        self.assertIn("se puede agrietar", self.texts())
        p3 = next(m[1] for m in self.v.folds["marks"] if m[0] == 3)
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, self.at(p3))
        self.assertEqual((self.fx.mode, self.fx.now["n"]), ("ask", 3))
        self.fx.leave()
        self.fx.show_tab("bends")
        self.sh.pick(1)
        self.assertEqual(self.sh.sel, 1)

    def test_an_imported_step_stays_as_it_was(self):
        w, fx = self.w, self.fx
        self.bad(False)
        src = os.path.join(self.cfg, "mal.step")
        X.export(self.e, w.part, src)
        with open(src, "rb") as f:
            raw = f.read()
        w.new_doc()
        w.change("STEP", lambda p: I.bring(p, I.look(self.e, src), 0, w.s.files), True)
        self.assertTrue(wait(until=lambda: not w.busy))
        self.open()
        fx.safe()
        self.idle()
        self.assertTrue(fx.do_safe())
        self.idle()
        fx.leave()
        wait(40)
        self.assertIn("mal.step sigue igual", self.texts())
        w._save_path = lambda *_a: src
        self.assertEqual(fx.save_step(), "")                                      # nunca encima del suyo
        out = os.path.join(self.cfg, "bien.step")
        w._save_path = lambda *_a: out
        fx.save_step()
        self.assertTrue(wait(until=lambda: not w.busy))
        self.assertGreater(os.path.getsize(out), 1000)
        with open(src, "rb") as f:
            self.assertEqual(f.read(), raw)

    def test_what_cannot_be_fixed(self):
        self.w.change("Tubo", lambda p: (add(p, disc(0, 0, 20), "XY", 60), add(p, disc(0, 0, 18), "XY", 60, "cut")) and None)
        self.assertTrue(wait(until=lambda: not self.w.busy))
        self.open()
        self.assertEqual(self.fx.tab, "review")
        self.assertIn("no puedo arreglar", self.texts())
        self.assertIn("tubo cerrado", self.texts())
        self.assertIn("Pregunta a tu taller", self.texts())

    def test_cancel_the_review(self):
        self.bad(False)
        fx = self.fx

        def stuck(eng, *_a, cancel=None, **_k):
            eng.call("_hang", {}, 60, None, cancel)
        with mock.patch.object(F, "review", stuck):
            fx.again()
            wait(100)
            self.assertTrue(self.w.busy)
            self.w.cancel.set()
            self.idle()
        self.assertIn("cancelado", fx.error)
        fx.again()
        self.idle()
        self.assertEqual((fx.error, len(fx.items)), ("", 3))

    def ask(self, what, fn=lambda d: None):
        """El diálogo de verdad, sin bucle propio."""
        got = []

        def run(d):
            got.append(d)
            fn(d)
            d.end(what)
            return QDialog.Accepted if d.got else QDialog.Rejected
        with mock.patch.object(FV.MinsDialog, "exec", run):
            ok = self.fx.distances()
        self.idle()
        return ok, got[0]

    def test_minimums_by_shop_and_material(self):
        w, fx = self.w, self.fx
        self.bad()
        self.sh.set_rule({"k": 0.4}, "Factor K")
        self.idle()
        ok, d = self.ask("shop", lambda d: d.edit["flange"].setText("mucho"))
        self.assertFalse(ok)
        self.assertIn("no es un número", d.bad.text())
        ok, d = self.ask("shop", lambda d: d.edit["flange"].setText("4"))
        self.assertTrue(ok)
        self.assertNotIn("flange", {x["code"] for x in fx.items})                 # ahora vale: se ha vuelto a revisar
        self.assertEqual([p["name"] for p in PR.Profiles(self.cfg).all()][1:], [])
        self.assertIn("Mi taller, acero", self.texts())
        # otra pieza, sin volver a escribirlas, con su factor K
        w.new_doc()
        self.bad()
        self.assertNotIn("flange", {x["code"] for x in fx.items})
        self.assertEqual(self.sh.rule(), {"k": 0.4})
        self.assertEqual(self.sh.u["bends"][0]["k"], 0.4)
        # otro material: las propuestas; y solo para esta pieza

        def alu(d):
            d.mat.setCurrentIndex(d.mat.findData("Aluminio"))
            d._mat()
            self.assertEqual(d.values(), C.minimums(1.5))
            d.edit["hole_bend"].setText("1")
        ok, _d = self.ask("own", alu)
        self.assertTrue(ok)
        self.assertIn("Solo en esta pieza", self.texts())
        self.assertNotIn("hole_bend", {x["code"] for x in fx.items})
        self.assertIsNone(fx.shops.look(fx.shops.all()[0]["id"], "Aluminio", 1.5))

        def more(d):
            w._name = lambda *_a: "Plegados Ruiz"
            d.shop.setCurrentIndex(d.shop.count() - 1)
            d._shop()
            self.assertEqual(d.shop.currentText(), "Plegados Ruiz")
            w._name = lambda *_a: "Corten"
            d.mat.setCurrentIndex(d.mat.count() - 1)
            d._mat()
            self.assertEqual(d.at[1], "Corten")
        ok, _d = self.ask("shop", more)
        self.assertTrue(ok)
        self.assertIn("Plegados Ruiz, corten", self.texts())


if __name__ == "__main__":
    unittest.main()
