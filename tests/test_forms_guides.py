"""Las guías de ACADEMY de FORMS, hechas en el programa como las cuenta el texto: con sus medidas, sus botones y su resultado."""
import math
import os
import unittest

from tests._qt_env import mouse_move as move
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from forms import doc as D
from tests import forms_parts as P
from tests import test_forms_inplace_view as IV
from tests import test_forms_view as V
from tests.test_forms_combine import rod


FLOOR = (50, -50, 0)                                         # con la pieza vacía, el plano que pone «Suelo»


def only_the_window(cls, space):
    """La ventana de otra prueba sin repetir sus pruebas."""
    for k in dir(cls):
        if k.startswith("test_"):
            space[k] = None


@unittest.skipUnless(P.HAS, P.WHY)
class Guias(V.Ventana):
    only_the_window(V.Ventana, locals())

    def setUp(self):
        super().setUp()
        self.v.setAttribute(Qt.WA_TransparentForMouseEvents)                               # el ratón de verdad, si anda por encima, no dibuja

    def click(self, p, pane=None):
        move(self.v, self.at(p, pane))
        QTest.mouseClick(self.v, Qt.LeftButton, Qt.NoModifier, self.at(p, pane))

    def start(self, name, view="iso"):
        self.w._set_doc(D.new_form(name, D.new_part(name)), False)
        self.idle()
        self.look(view)

    def look(self, view):
        self.w.ui.look(view)
        self.w.ui.fit()
        self.idle()

    def draw(self, tool, at, to, size, on=None):
        """`on` = dónde se toca para elegir el sitio; None = ya estaba elegido, o es un croquis abierto."""
        self.w.set_tool(tool)
        if on:
            self.click(on)
        self.idle()
        self.assertEqual((self.w.tool, bool(self.w.skt)), (tool, True), self.said)
        self.click(at)
        move(self.v, self.at(to))
        self.type(size)

    def push(self, at, size):
        self.w.set_tool("push")
        self.click(at)
        self.type(size)

    def put(self, e, text):
        e.setText(text)
        e.setModified(True)
        e.editingFinished.emit()
        self.idle()

    def ready(self, done):
        for _k in range(160):
            V.wait(50)
            if not self.w.busy and done():
                break
        self.idle()
        self.assertTrue(done(), self.said)

    def box(self):
        lo, hi = self.w.s.shown["body"]["bbox"]
        return [round(float(b - a), 3) for a, b in zip(lo, hi)]

    def good(self, *types):
        self.assertEqual((self.types, self.w.s.failed), (list(types), []), self.said)

    def test_medidas_con_nombre(self):
        w = self.w
        self.start("Placa")
        self.draw("rect", (0, 0, 0), (20, 15, 0), "80x40", FLOOR)
        self.push((30, 20, 0), "6")
        w.set_tool("hole")
        self.put(w.ui.card["Diámetro"], "10")
        self.click((50, 20, 6))
        self.idle()
        w.set_tool("select")
        w.select("")
        for name, x in (("largo", "80"), ("ancho", "largo / 2"), ("grueso", "6")):
            a, b = w.ui.new_param
            a.setText(name)
            b.setText(x)
            b.returnPressed.emit()
            self.idle()
        sk, ex, at, _hole = (f["id"] for f in w.part["features"])
        w.select(sk)
        for k, name in enumerate(("largo", "ancho")):
            self.put(w.ui.fields[[x for x in w.ui.fields if x.startswith("dim:")][k]], name)
        w.select(ex)
        self.put(w.ui.fields["distance"], "grueso")
        w.select(at)
        for k, x in enumerate(("largo / 2", "ancho / 2")):
            self.put(w.ui.fields[[x for x in w.ui.fields if x.startswith("pt:")][k]], x)
        self.assertEqual(self.box(), [80, 40, 6])
        w.select(at)                                                                       # la cuenta se queda escrita
        self.assertEqual([e.text() for k, e in w.ui.fields.items() if k.startswith("pt:")], ["largo / 2", "ancho / 2"])
        w.set_param("largo", "120")
        self.idle()
        self.good("sketch", "extrude", "sketch", "hole")
        self.assertEqual(self.box(), [120, 60, 6])
        self.assertAlmostEqual(self.vol, 120 * 60 * 6 - math.pi * 25 * 6, delta=1e-3)
        c = next(f for f in w.s.shown["topology"]["faces"] if f["kind"] == "cylinder")["center"]
        self.assertEqual([round(x, 6) for x in c[:2]], [60, 30])
        w.set_param("largo", "0")                                                          # y si no vale, lo dice sin nombres de dentro
        self.idle()
        self.assertEqual(w.s.failed[0]["message"], "la distancia tiene que ser mayor que cero")
        w.undo()
        self.idle()
        self.assertEqual(self.box(), [120, 60, 6])
        w.set_value(at, "pt:e1:0", 20.0)                                 # con un número, ya no sigue a nadie
        self.idle()
        w.set_param("largo", "100")
        self.idle()
        c = next(f for f in w.s.shown["topology"]["faces"] if f["kind"] == "cylinder")["center"]
        self.assertEqual([round(x, 6) for x in c[:2]], [20, 25])

    def test_pomo_torneado(self):
        w = self.w
        self.start("Pomo", "front")
        w.set_tool("line")
        self.click((20, 0, 40))                                                            # el frente, que se ve de cara
        self.idle()
        self.click((0, 0, 0))
        for to, size in (((10, 0, 0), "6"), ((6, 0, 10), "12"), ((20, 0, 12), "9"), ((15, 0, 25), "18"), ((0, 0, 30), "15")):
            move(self.v, self.at(to))
            self.type(size)
        self.click((0, 0, 0))
        self.idle()
        w.set_tool("revolve")
        self.idle()
        self.click((4, 0, 10))
        self.idle()
        self.good("sketch", "revolve")
        self.assertAlmostEqual(self.vol, math.pi * (36 * 12 + 225 * 18), delta=1e-3)
        self.look("iso")
        w.set_tool("fillet")
        self.click((0, -15, 30))
        self.type("5")
        self.look("bottom")
        w.set_tool("hole")
        w.ui.card["Agujero:thread"].click()
        self.idle()
        self.put(w.ui.card["Fondo de rosca"], "10")
        self.click((0, 0, 0))
        self.idle()
        self.good("sketch", "revolve", "fillet", "sketch", "hole")
        t = w.s.shown["threads"][0]
        self.assertEqual((t["label"], t["to"], [round(x, 6) for x in t["at"]]), ("M6", 10, [0, 0, 0]))

    def test_nombre_en_una_pieza_redonda(self):
        w = self.w
        self.start("Bote")
        self.draw("circle", (0, 0, 0), (20, 0, 0), "50", FLOOR)
        self.push((0, 0, 0), "70")
        one = self.vol
        self.look("front")
        w.set_tool("text3d")
        self.click((0, -25, 35))
        self.idle()
        QTest.keyClicks(w.ui.rel_text, "MARTA")
        V.wait(500)
        self.ready(lambda: w.ui.rel_go.isEnabled() and w.rel["art"]["text"] == "MARTA")
        self.assertIn("Cabe y aguanta", w.ui.rel_say[-1])
        self.assertIn("En una cara curva:wrap", w.ui.card)
        w.ui.rel_go.click()
        self.idle()
        self.good("sketch", "extrude", "relief")
        self.assertLess(self.vol, one)
        w.ui.card["Cómo:False"].click()
        V.wait(500)
        self.ready(lambda: self.vol > one)
        self.good("sketch", "extrude", "relief")

    def test_chapa_a_dxf(self):
        from sketch2d import dxf
        w = self.w
        self.start("Bandeja")
        self.draw("rect", (0, 0, 0), (20, 15, 0), "120x80", FLOOR)
        self.push((30, 20, 0), "1,5")
        self.look("iso")
        w.set_tool("flange")
        for p in ((60, 0, 1.5), (120, 40, 1.5)):
            self.click(p)
        self.ready(lambda: w.ui.flange.go.isEnabled() and w.ui.flange.go.text() == "Hacer 2 pestañas")
        w.ui.flange.go.click()
        self.idle()
        self.good("sketch", "extrude", "flange")
        w.ui.unfold_btn.click()
        sh = w.ui.sheet
        self.ready(lambda: bool(sh.u) and sh.u["ok"])
        self.assertEqual(len(sh.u["bends"]), 2)
        out = os.path.join(self.cfg, "bandeja.dxf")
        w._save_path = lambda *_a: out
        next(b for b in w.findChildren(QPushButton) if b.isVisible() and b.text() == "Guardar DXF…").click()
        sk, _rep = dxf.read(out)
        self.assertEqual({e.get("layer") for e in sk["entities"] if e["type"] == "line"}, {"CORTE", "PLIEGUE_ARRIBA"})

    def test_maceta(self):
        w = self.w
        self.start("Maceta")
        self.draw("circle", (0, 0, 0), (20, 0, 0), "70", FLOOR)
        w.set_tool("helper")
        self.put(w.ui.card["Distancia"], "90")
        self.click((10, 10, 0))
        self.ready(lambda: bool(w.trial))
        w.apply()
        self.idle()
        self.look("iso")                                                                   # «Encajar» enseña también el plano
        self.assertTrue(self.v.rect().contains(self.at((0, 0, 90))))
        self.draw("circle", (0, 0, 90), (20, 0, 90), "110")
        self.assertEqual(w.part["features"][-1]["plane"], {"helper": w.part["features"][1]["id"]})
        w.set_tool("loft")
        self.ready(lambda: bool(w.trial))
        w.ui.loft_go.click()
        self.idle()
        self.assertAlmostEqual(self.vol, math.pi * 90 / 3 * (35 ** 2 + 35 * 55 + 55 ** 2), delta=1)
        w.set_tool("shell")
        self.click((10, 10, 90))
        self.type("3")
        self.good("sketch", "helper", "sketch", "loft", "shell")
        self.look("top")
        w.set_tool("hole")
        self.put(w.ui.card["Diámetro"], "8")
        full = self.vol
        self.click((0, 0, 3))
        self.idle()
        self.good("sketch", "helper", "sketch", "loft", "shell", "sketch", "hole")
        self.assertAlmostEqual(full - self.vol, math.pi * 16 * 3, delta=1e-2)               # el fondo tiene los 3 mm de la pared
        w.set_tool("select")
        w.set_value(w.part["features"][1]["id"], "distance", 120.0)                         # y se cambia después: más alta y con otra boca
        self.idle()
        top = w.part["features"][2]
        w.set_value(top["id"], "dim:" + top["sketch"]["dims"][0]["id"], 90.0)
        self.idle()
        self.good("sketch", "helper", "sketch", "loft", "shell", "sketch", "hole")
        self.assertEqual(self.box(), [90, 90, 120])


    def test_bote_con_tapa(self):
        w = self.w
        self.start("Bote")
        self.draw("circle", (0, 0, 0), (20, 0, 0), "60", FLOOR)
        self.push((5, 5, 0), "40")
        self.look("iso")
        self.draw("circle", (0, 0, 40), (15, 0, 40), "48", (10, 0, 40))
        self.push((5, 5, 40), "14")
        self.look("iso")
        self.draw("circle", (0, 0, 54), (15, 0, 54), "40", (10, 0, 54))
        self.push((5, 5, 54), "-51")
        self.good(*("sketch", "extrude") * 3)
        self.assertAlmostEqual(self.vol, math.pi * (900 * 40 + 576 * 14 - 400 * 51), delta=1)
        w.set_tool("thread")
        self.click((17, -17, 47))
        self.ready(w.thread_ready)
        c = w.ui.card["Paso"]
        self.assertEqual((w.th["size"], w.th["dia"]), ("M48", 48))
        i = next(i for i in range(c.count()) if c.itemText(i).startswith("3 mm"))
        c.setCurrentIndex(i)
        c.activated.emit(i)
        self.ready(w.thread_ready)
        w.ui.card["Tapa:True"].click()
        self.ready(w.thread_ready)
        w.ui.thread_go.click()
        self.idle()
        self.good(*("sketch", "extrude") * 3, "thread", "cap")
        lid = w.part["features"][-1]["id"]
        w.set_tool("move")
        self.click((0, 0, 56.4))
        self.assertEqual(w.mv["body"], lid)
        self.put(w.ui.mv_f[0], "90")
        w.ui.mv_go.click()
        self.idle()
        self.assertEqual(w.s.failed, [])
        self.assertAlmostEqual(self.box()[0], 30 + 90 + 26.4, delta=0.1)

    def test_dos_engranajes(self):
        w = self.w
        self.start("Pareja")
        w.set_tool("gear")
        self.ready(w.gear_ready)
        for k, v in (("Dientes", "16"), ("Sus dientes", "32"), ("Entre ejes", "48"), ("Agujero", "5,4"), ("Su agujero", "5,4")):
            self.put(w.ui.card[k], v)
            self.ready(w.gear_ready)
        self.assertEqual((w.gr["m"]["module"], w.ui.card["Dato:Entre ejes"].text(), w.ui.card["Dato:Una vuelta de la segunda"].text()), (2, "48 mm", "2 de la primera"))
        w.ui.gear_go.click()
        done = lambda: w.asm is not None and not w.asm.busy  # noqa: E731
        self.assertTrue(V.wait(until=lambda: done() and len(w.asm.doc["copies"]) == 2))
        a = w.asm
        one, two = (c["id"] for c in a.doc["copies"])
        self.assertEqual([a.names[k] for k in (one, two)], ["Rueda de 16 dientes", "Rueda de 32 dientes"])
        turn = lambda k: (lambda m: math.degrees(math.atan2(m[4], m[0])))(next(c["m"] for c in a.doc["copies"] if c["id"] == k))  # noqa: E731
        was = turn(two)
        a.select([one])
        a.set_tool("rotate")
        k, (x0, y0, _w, _h) = next(iter(a.v.layout3d.rects(a.v.width(), a.v.height()).items()))
        ring, = a.v.handles(k)
        front = [p for p, f in zip(ring["pts"], ring["front"]) if f] or ring["pts"]
        at = [QPoint(round(float(p[0]) + x0), round(float(p[1]) + y0)) for p in (front[len(front) // 2], front[len(front) // 2 + 5])]
        QTest.mousePress(a.v, Qt.LeftButton, Qt.NoModifier, at[0])
        move(a.v, at[1], Qt.LeftButton)
        QTest.mouseRelease(a.v, Qt.LeftButton, Qt.NoModifier, at[1])
        self.assertTrue(V.wait(until=done))
        QTest.keyClicks(a.v, "45")
        QTest.keyClick(a.v, Qt.Key_Return)
        self.assertTrue(V.wait(until=done))
        self.assertAlmostEqual(turn(one), 45, 4)
        self.assertAlmostEqual((turn(two) - was + 180) % 360 - 180, -22.5, 4)
        a.set_tool("clash")
        a.search()
        self.assertTrue(V.wait(until=lambda: done() and a.hits is not None))
        self.assertEqual(a.hits["pairs"], [])
        jid = a.doc["joints"][0]["id"]
        a.set_tab("piezas")
        a.select([one])
        a.ui.fields[jid].click()
        self.put(a.ui.card["Sus dientes"], "48")
        a.ui.gear_go.click()
        self.assertTrue(V.wait(until=done))
        self.assertEqual((a.names[two], a.got["report"].failed), ("Rueda de 48 dientes", {}))
        self.assertAlmostEqual(math.dist(*[[c["m"][i] for i in (3, 7, 11)] for c in a.doc["copies"]]), 64, 4)


class AMedida(IV.Aqui):
    only_the_window(IV.Aqui, locals())

    def test_pieza_a_medida_de_otra(self):
        w = self.w
        cid, = self.add(self.form("Tubo", lambda p: rod(p, "XY", 6, 30)))
        self.place({cid: (30, 20, 10)})                                                    # atraviesa la tapa
        self.enter(self.c2)
        w.v.layout3d.cams[0].set_view("top")
        w.v.fit()
        w.v.setAttribute(Qt.WA_TransparentForMouseEvents)
        V.wait(30)
        at = lambda *p: QPoint(*(round(x) for x in self.at(p)))  # noqa: E731
        w.set_tool("circle")
        QTest.mouseClick(w.v, Qt.LeftButton, Qt.NoModifier, at(10, 10, 5))                  # la cara de arriba
        self.idle()
        self.assertTrue(w.inside.magnet.isChecked())
        move(w.v, at(30, 20, 5))
        QTest.mouseClick(w.v, Qt.LeftButton, Qt.NoModifier, at(30, 20, 5))
        move(w.v, at(38, 20, 5))
        QTest.keyClicks(w.v, "12,4")
        QTest.keyClick(w.v, Qt.Key_Return)
        self.idle()
        w.set_tool("push")
        QTest.mouseClick(w.v, Qt.LeftButton, Qt.NoModifier, at(31, 21, 5))
        QTest.keyClicks(w.v, "-5")
        QTest.keyClick(w.v, Qt.Key_Return)
        self.idle()
        self.assertEqual(w.s.failed, [])
        w.inside.finish()
        self.idle()
        self.assertAlmostEqual(self.volume(self.c2), 60 * 40 * 5 - math.pi * 6.2 ** 2 * 5, delta=1e-3)


if __name__ == "__main__":
    unittest.main()
