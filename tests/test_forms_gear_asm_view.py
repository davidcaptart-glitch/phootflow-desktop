"""Los engranajes en la ventana (D-513): de la tarjeta sale un ensamblaje con una pieza por rueda; se añaden, se unen, se cambian y se giran juntas."""
import math
import unittest

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

import forms_gear_asm as GQ
from forms import assembly as A
from forms import doc as D
from forms import gear_pair as GP
from forms import gestures as G
from forms import store as ST
from tests import test_forms_assembly_view as AV
from tests._qt_env import mouse_move
from tests.test_forms_combine import box
from tests.test_forms_view import wait


class Engranes(AV.Base):
    def m(self, cid):
        return np.array(A.item(self.w.asm.doc, "copies", cid)["m"], float).reshape(3, 4)

    def write(self, key, text):
        e = self.a.ui.card[key]
        e.setText(text)
        e.setModified(True)
        e.editingFinished.emit()

    def good(self):
        self.assertEqual((self.a.got["report"].failed, self.a.got["errors"], self.a.got["trouble"]), ({}, {}, ""))

    def pair(self, **q):
        self.a.set_tool("gears")
        self.a.use_gear({**self.a.gr["m"], "with": "", **q})
        self.a.ui.gear_go.click()
        self.idle()
        self.good()
        return [c["id"] for c in self.a.doc["copies"]][-2:]

    def test_make_change_and_add(self):
        a = self.a
        a.add_form(self.box)
        self.idle()
        one, two = self.pair()
        self.assertEqual((a.tool, a.names[one], a.names[two], len(a.got["rows"])), ("select", "Rueda de 20 dientes", "Rueda de 40 dientes", 3))
        self.assertGreater(self.m(one)[0, 3], 60)                                         # al lado de la caja
        self.assertAlmostEqual(float(np.linalg.norm(self.m(two)[:, 3] - self.m(one)[:, 3])), 60, 5)
        jid = a.doc["joints"][0]["id"]
        a.select([], jid)
        a.ui.fields[jid].click()
        self.idle()
        self.assertEqual((a.tool, a.gr["m"]["z2"], a.ui.gear_go.text()), ("gears", 40, "Cambiar"))
        self.write("Sus dientes", "30")
        wait(30)
        a.ui.gear_go.click()
        self.idle()
        self.good()
        self.assertEqual((a.names[two], round(float(np.linalg.norm(self.m(two)[:, 3] - self.m(one)[:, 3])), 5)), ("Rueda de 30 dientes", 50))
        a.select([two])
        a.set_tool("gears")                                                              # con una rueda elegida: otra para ella
        wait(30)
        self.assertEqual((a.gr["m"]["with"].split("/")[0], len(a.v.stamp.seen)), (two, 2))
        a.v.grab()
        self.write("Hacia dónde", "90")
        wait(30)
        a.make_gears()
        self.idle()
        self.good()
        last = a.doc["copies"][-1]["id"]
        self.assertTrue(np.allclose(self.m(last)[:2, 3] - self.m(two)[:2, 3], [0, 70], atol=1e-5))
        self.assertEqual((len(a.doc["copies"]), len(a.doc["joints"])), (4, 2))
        a.undo()
        self.idle()
        self.assertEqual(len(a.doc["copies"]), 3)

    def test_join_two_that_were_apart(self):
        a = self.a
        one, two = self.pair()
        a.remove_joint(a.doc["joints"][0]["id"])
        self.idle()
        m = self.m(two).copy()
        m[:, 3] = [90, 10, 7]
        a.do("Mover", lambda s: s.move(two, m.ravel().tolist()))
        self.idle()
        a.set_tool("gear")
        for c in (one, two):
            a._end({"copy": c, "face": 0, "at": np.zeros(3)})
            self.idle()
        self.assertFalse(a.j["trial"]["bad"])
        a.ui._main()
        self.idle()
        self.good()
        self.assertEqual((a.doc["joints"][0]["type"], round(float(self.m(two)[2, 3]), 6), round(float(np.linalg.norm(self.m(two)[:, 3])), 5)), ("gear", 0, 60))
        a.add_form(self.box)
        self.idle()
        a.set_tool("gear")
        a._end({"copy": a.doc["copies"][-1]["id"], "face": 0, "at": np.zeros(3)})
        self.assertIn("no es un engranaje", a.j["note"])

    def test_turn_with_the_mouse(self):
        a, v = self.a, self.a.v
        one, two = self.pair()
        a.select([one])
        a.set_tool("rotate")
        self.assertEqual(v.spin["copy"], one)
        k, (x0, y0, _w, _h) = next(iter(v.layout3d.rects(v.width(), v.height()).items()))
        v.layout3d.cams[k].set_view("top")
        v.fit()
        wait(30)
        ring, = v.handles(k)                                                             # quieta: solo el aro de su eje
        q = [QPoint(round(float(x) + x0), round(float(y) + y0)) for x, y in np.array(ring["pts"])[::6]]
        QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, q[0])
        for p in q[1:3]:
            mouse_move(v, p, Qt.LeftButton)
        self.assertTrue(v._live)
        now = next(np.array(n["matrix"]) for n in v.sc["nodes"] if n["id"] == "copia-" + two)
        self.assertFalse(np.allclose(now, G.ZUP @ v.items[two]["m"]))                    # la otra, a la vez
        QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, q[2])
        self.idle()
        self.good()
        turn = lambda c: math.degrees(math.atan2(self.m(c)[1, 0], self.m(c)[0, 0]))  # noqa: E731
        was = turn(two)
        v.type_amount("90")                                                              # la medida escrita corrige el mismo giro
        self.idle()
        self.assertAlmostEqual(turn(one), 90, 5)
        self.assertEqual([n for n, _d in a._undo].count("Girar"), 1)
        self.assertNotAlmostEqual(turn(two), was, 3)
        a.undo()
        self.idle()
        self.assertAlmostEqual(turn(one), 0, 6)

    def test_every_kind_is_drawn_before(self):
        a = self.a
        a.set_tool("gears")
        for k in GP.KINDS:
            a.ui.card["Tipo:" + k].click()
            wait(30)
            self.assertEqual((a.gear_bad(), len(a.v.stamp.seen), a.ui.gear_go.isEnabled()), ("", 2, True), k)
            a.v.grab()
        a.gear_with("one") if a.gr["m"]["kind"] != "rack" else None
        self.assertEqual(len(a.v.stamp.seen), 1)
        QTest.keyClick(a.v, Qt.Key_Escape)
        self.assertEqual((a.tool, a.v.stamp), ("select", None))

    def test_from_a_piece(self):
        """En una pieza con algo, la pareja sale a un ensamblaje con ella; y una de las de antes se pasa solo si se pide."""
        w = self.w
        w.new_doc()
        self.idle()
        w.change("Base", lambda p: box(p, 0, 0, 60, 40, 5))
        self.idle()
        w.set_tool("gear")
        self.assertTrue(wait(until=w.gear_ready))
        w.ui.gear_go.click()
        self.idle()
        self.a = w.asm
        self.good()
        self.assertEqual(([bool(c.get("fixed")) for c in self.a.doc["copies"]], len(self.a.doc["joints"])), ([True, True, False], 1))
        w.new_doc()
        self.idle()
        self.assertIsNone(w.asm)
        w.change("Pareja", lambda p: GP.put(p, GP.fresh("bevel"))[-1])
        self.idle()
        fid = w.s.doc["id"]
        w.select(w.part["features"][0]["id"])
        w.ui.card["Pasar"].click()
        self.idle()
        self.a = w.asm
        self.good()
        self.assertEqual((len(self.a.doc["copies"]), len(self.a.doc["joints"])), (2, 1))
        self.assertEqual(len(D.first(ST.STORE.load(self.cfg, fid))["features"]), 2)
        self.assertTrue(all(p["link"]["id"] != fid for p in self.a.doc["parts"]))


for _k in [k for k in vars(AV.Base) if k.startswith("test")]:
    setattr(Engranes, _k, None)

if __name__ == "__main__":
    unittest.main()
