"""«Doblar» y «Chapa doblada» en la ventana de FORMS: tocar las líneas, las medidas de la tarjeta, el árbol, el asa del ángulo y el desplegado."""
import math
import os
import unittest

from PySide6.QtWidgets import QPushButton

from forms import doc as D
from forms import grips as GR
from forms import sheet as S
from sketch2d import dxf
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_bend import lines, plate


@unittest.skipUnless(P.HAS, P.WHY)
class Doblar(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:                       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def start(self, *ls, plane="XY", offset=2.0, base=True):
        """Una chapa plana con unas líneas dibujadas encima."""
        def go(p):
            if base:
                p["features"] = plate()["features"]
                p["next"] = 3
            sk, self.ids = lines(*ls)
            self.sk = D.add(p, "sketch", plane=plane, offset=offset, sketch=sk)
        self.w.change("Chapa", go, True)
        self.idle()

    def ready(self, bad=False):
        for _k in range(120):
            V.wait(50)
            if not self.w.busy and self.w.bend_ready():
                break
        self.idle()
        self.assertEqual(bool(self.w.bend_bad()), bad, self.w.bend_bad())
        self.assertEqual(self.w.ui.bend_go.isEnabled(), not bad)

    def write(self, key, text):
        e = self.w.ui.card[key]
        e.setText(text)
        e.setModified(True)
        e.editingFinished.emit()

    def last(self):
        return self.w.part["features"][-1]

    def flat(self):
        return S.unfold(S.read(self.w.engine, D.plan(self.w.part)))

    def test_bend_by_the_line(self):
        w = self.w
        self.start(((60, 0), (60, 40)))
        w.set_tool("bend")
        self.assertEqual((w.bd["sketch"], w.bd["lines"]), (self.sk, self.ids))            # lo que se acaba de dibujar ya va puesto
        self.ready()
        self.write("Ángulo", "60")
        self.ready()
        self.write("Radio interior", "3")
        self.ready()
        w.ui.card["Hacia:True"].click()
        self.ready()
        w.apply()
        self.idle()
        f = self.last()
        self.assertEqual((f["type"], f["angle"], f["radius"], f["down"], w.tool, w.s.failed), ("bend", 60, 3, True, "select", []))
        self.assertAlmostEqual(max(self.flat()["size"]), 100, 5)
        self.assertEqual(w.op_name(f["id"]), "Doblar 1")
        self.assertEqual(w.ui.note(f), "60°")
        # el asa del ángulo, al tenerla elegida
        w.select(f["id"])
        self.idle()
        g, = w.v.grips.items
        self.assertEqual((g.key, g.value), ("angle", 60))
        z = lambda a: float(g.at_value(a)[2])  # noqa: E731
        self.assertLess(z(90), z(60))                          # hacia abajo: más ángulo, más abajo
        # y con doble clic se vuelve a la tarjeta, con lo suyo puesto
        self.assertTrue(w.open_bend(f["id"]))
        self.assertEqual((w.bd["edit"], w.bd["angle"], w.bd["down"]), (f["id"], 60, True))
        self.ready()
        w.ui.card["Otro lado"].click()
        self.ready()
        w.apply()
        self.idle()
        self.assertEqual([f["type"] for f in w.part["features"]].count("bend"), 1)
        self.assertEqual(self.last()["flip"], self.ids)
        self.dxf(1, self.flat()["size"])

    def test_touching_lines(self):
        w = self.w
        self.start(((30, 0), (30, 40)), ((70, 0), (70, 40)))
        w.set_tool("bend")
        self.ready()
        self.assertEqual(len(w.bd["lines"]), 2)
        layer = w.v.stamp
        for x in range(0, w.v.width(), 30):                    # pasar por encima no falla
            for y in range(0, w.v.height(), 30):
                layer.touch(x, y)
        w._did("way", {"kind": "line", "sketch": self.sk, "line": self.ids[0]})
        self.ready()
        self.assertEqual(w.bd["lines"], self.ids[1:])
        w._did("way", {"kind": "line", "sketch": self.sk, "line": self.ids[1]})
        self.idle()
        self.assertEqual((w.bd["lines"], w.bd["sketch"], w.ui.bend_go.isEnabled()), ([], "", False))
        self.assertIn("Dibujar", w.ui.card)

    def test_says_why_not(self):
        self.start(((60, 60), (60, 90)))
        self.w.set_tool("bend")
        self.ready(bad=True)
        self.assertIn("sobre la chapa", self.w.bend_bad())

    def test_needs_a_sheet(self):
        self.w.set_tool("bend")
        self.assertEqual(self.w.tool, "select")

    def test_from_a_profile(self):
        w = self.w
        self.start(((0, 0), (30, 0)), ((30, 0), (30, 25)), ((30, 25), (60, 25)), plane="XZ", offset=0, base=False)
        w.set_tool("fold")
        self.ready()
        self.assertNotIn("Qué hace", w.ui.card)                # es lo primero: no hay a qué sumarla
        self.write("Espesor", "1,5")
        self.ready()
        self.write("Ancho", "80")
        self.ready()
        w.ui.card["Crece:both"].click()
        self.ready()
        w.apply()
        self.idle()
        f = self.last()
        self.assertEqual((f["type"], f["thickness"], f["length"], f["both"], w.s.failed), ("fold", 1.5, 80, True, []))
        self.assertEqual(w.ui.note(f), "80 mm")
        u = self.flat()
        self.assertEqual((len(u["bends"]), round(u["t"], 6)), (2, 1.5))
        g, = GR.of(w.part, f["id"], w.v.shown, w.s.result["frames"], {})
        self.assertEqual((g.key, g.gain), ("length", 2.0))
        self.assertAlmostEqual(abs(float(g.at[1])), 40, 4)
        self.assertTrue(math.isfinite(g.value))
        self.dxf(2, u["size"])

    def dxf(self, bends, size):
        """«Desplegar» y «Guardar DXF…», desde la ventana."""
        w = self.w
        w.ui.unfold_btn.click()
        sh = w.ui.sheet
        for _k in range(160):
            V.wait(50)
            if not w.busy and sh.u:
                break
        self.idle()
        self.assertTrue(sh.u["ok"])
        out = os.path.join(self.cfg, "chapa.dxf")
        w._save_path = lambda *_a: out
        next(b for b in w.findChildren(QPushButton) if b.isVisible() and b.text() == "Guardar DXF…").click()
        es = dxf.read(out)[0]
        self.assertEqual(len([e for e in es["entities"] if e.get("layer", "").startswith("PLIEGUE")]), bends)
        got = [p for e in es["entities"] if e["type"] == "point" for p in [e["p"]]]
        self.assertAlmostEqual(max(max(p[k] for p in got) - min(p[k] for p in got) for k in (0, 1)), max(size), 4)

    def test_a_named_measure(self):
        w = self.w
        self.start(((60, 0), (60, 40)))
        w.set_param("giro", "30")
        self.idle()
        w.set_tool("bend")
        self.ready()
        self.write("Ángulo", "giro * 2")
        self.ready()
        w.apply()
        self.idle()
        self.assertEqual((w.ui.note(self.last()), w.s.failed), ("60°", []))


if __name__ == "__main__":
    unittest.main()
