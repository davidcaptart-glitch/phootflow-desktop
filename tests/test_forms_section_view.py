"""La vista en sección y las piezas transparentes en la ventana (D-523): con el ratón, con el panel, y sin cambiar nada de la pieza."""
import unittest

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from forms import assembly as A
from forms import doc as D
from forms_canvas import UP
from render3d import gizmo as GZ
from tests import test_forms_assembly_view as AV


class Seccion(AV.Base):
    def spot(self, v, p):
        """Dónde se ve un punto del ensamblaje, en el lienzo."""
        i = v.layout3d.active
        x, y, w, h = v._rect(i)
        return GZ.project(v.layout3d.cams[i], w, h, UP @ np.array(p, float))[0][0] + (x, y)

    def drag(self, v, a, d):
        a = QPoint(*map(round, a))
        QTest.mouseMove(v, a)
        QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, a)
        for k in (0.5, 1.0):
            QTest.mouseMove(v, a + QPoint(round(d[0] * k), round(d[1] * k)))
        QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, a + QPoint(*d))
        self.idle()

    def test_section_and_see_through(self):
        a, v = self.a, self.a.v
        for f in (self.box, self.lid):
            a.add_form(f)
            self.idle()
        c1, c2 = (c["id"] for c in a.doc["copies"])
        was = {k: x for k, x in a.doc.items() if k not in ("section", "see")}
        a.ui.fit()
        a.set_tool("section")
        self.idle()
        s = a.doc["section"]
        self.assertTrue(s["on"] and s["plane"] == "xz")
        v.grabFramebuffer()
        self.assertEqual(set(v.sc["away"]), {"copia-" + c1, "copia-" + c2})
        self.assertNotEqual(*v.sc["hatch"].values())                  # cada pieza, su rayado: se distinguen donde se tocan
        self.assertGreater(len(v.sc["rim"]), 3)
        # con el ratón: la flecha lo mueve en un solo paso, y se deshace
        i, steps = v.layout3d.active, len(a.a._undo)
        x, y, w, h = v._rect(i)
        tip = next(g for g in v.cutter._handles(v.layout3d.cams[i], w, h) if g["id"] == "at")["pts"][1] + (x, y)
        self.drag(v, tip, (30, 22))
        self.assertEqual(len(a.a._undo), steps + 1)
        self.assertNotEqual(a.doc["section"]["at"], s["at"])
        a.undo()
        self.idle()
        self.assertEqual(a.doc["section"], s)
        # con el panel
        a.ui.cut_ui["at"].setText("7,5")
        a.ui.cut_ui["at"].returnPressed.emit()
        self.idle()
        self.assertEqual(a.doc["section"]["at"], 7.5)
        a.ui.cut_ui["flip"].click()
        self.idle()
        self.assertFalse(a.doc["section"]["flip"])
        a.ui.cut_ui["skip", c2].click()
        self.idle()
        self.assertEqual(a.doc["section"]["skip"], [c2])
        v.grabFramebuffer()
        self.assertEqual(set(v.sc["away"]), {"copia-" + c1})
        a.cut.put({**a.cut.s, "plane": "xy", "axis": [0, 0, 1], "at": 1.0, "c": [0, 0, 1], "skip": [], "flip": False})
        v.grabFramebuffer()
        c = np.array(v.center_of(c1))
        got = v.under(*self.spot(v, (c[0], c[1], 1.0)))      # se toca la cara del corte: elige la pieza, pero no une en ella
        self.assertTrue(got is None or got.get("cap"))
        a.ui.cut_ui["on"].click()
        self.idle()
        v.grabFramebuffer()
        self.assertNotIn("away", v.sc)
        # transparentes
        a.set_tool("see")
        a.select([c2])
        a.ui.see_ui["half"].click()
        self.idle()
        self.assertEqual(a.doc["see"], {c2: 0.3})
        v.grabFramebuffer()
        self.assertEqual(v.sc["see"], {"copia-" + c2: 0.3})
        self.assertEqual({k: x for k, x in a.doc.items() if k not in ("section", "see")}, was)
        a.select([])
        hit = self.spot(v, v.center_of(c2))
        behind = v.under(*hit)
        a.select([c2])
        self.assertEqual(v.under(*hit)["copy"], c2)           # ya elegida, se toca ella
        self.assertIn(behind["copy"], (c1, c2))
        a.ui.see_ui["opaque"].click()
        self.idle()
        self.assertNotIn("see", a.doc)

    def test_through_a_face(self):
        a = self.a
        a.add_form(self.box)
        self.idle()
        self.assertIsNone(a.section_face())
        k = next(i for i, f in enumerate(a.got["shown"][a.doc["parts"][0]["id"]].faces) if f["kind"] == "plane" and f["frame"]["n"][2] > .9)
        a.face_at = (a.doc["copies"][0]["id"], k)
        a.set_tool("section")
        self.idle()
        a.ui.cut_ui["face"].click()
        self.idle()
        s = a.doc["section"]
        self.assertEqual(s["plane"], "face")
        np.testing.assert_allclose(s["axis"], (0, 0, 1), atol=1e-9)
        self.assertEqual(A.item(a.doc, "copies", a.doc["copies"][0]["id"])["m"], D.HERE if isinstance(D.HERE, list) else list(D.HERE))


if __name__ == "__main__":
    unittest.main()
