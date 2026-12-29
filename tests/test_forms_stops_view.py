"""Topes y posiciones en la ventana del ensamblaje: se escriben, sale el deslizador, se ve mientras se tira, y se vuelve a una posición con un clic."""
import unittest

import tests._qt_env  # noqa: F401
import numpy as np

from forms import assembly as A
from forms import gestures as G
from tests import test_forms_assembly_view as AV


class Topes(AV.Base):
    def z(self, cid):
        return A.item(self.a.doc, "copies", cid)["m"][11]

    def test_a_lid_that_goes_up_and_stops(self):
        a = self.a
        for f in (self.box, self.lid):
            a.add_form(f)
            self.idle()
        c1, c2 = (c["id"] for c in a.doc["copies"])
        face = lambda c, up: next(f for f in a.got["shown"][A.item(a.doc, "copies", c)["part"]].faces if f["kind"] == "plane" and f["frame"]["n"][2] * up > .9)  # noqa: E731
        a.do("Unir", lambda s: s.join("faces", s.pick(c1, face(c1, 1)), s.pick(c2, face(c2, -1)), 0))
        self.idle()
        jid = a.doc["joints"][0]["id"]
        a.set_tab("piezas")
        a.select([c2])
        row = a.ui.stops[jid]
        self.assertFalse(row["lo"].isVisible())
        row["button"].click()
        for k, t in (("lo", "0"), ("hi", "30")):
            e = a.ui.stops[jid][k]
            self.assertTrue(e.isVisible())
            e.setText(t)
            e.setModified(True)
            e.editingFinished.emit()
            self.idle()
        a.ui.pose_name.setText("Cerrado")
        a.ui.pose_name.returnPressed.emit()
        self.idle()
        s = a.ui.stops[jid]["slider"]
        s.setSliderDown(True)
        s.setValue(s.maximum() // 2)
        now = next(np.array(n["matrix"]) for n in a.v.sc["nodes"] if n["id"] == "copia-" + c2)
        self.assertAlmostEqual((np.linalg.inv(G.ZUP) @ now)[2, 3], 35, 5)                 # se ve
        self.assertAlmostEqual(self.z(c2), 20, 6)                                         # y aún no ha cambiado nada
        s.setSliderDown(False)
        self.idle()
        self.assertAlmostEqual(self.z(c2), 35, 6)
        self.assertFalse(a.set_joint_value(jid, "40") and self.idle() or self.z(c2) > 50)
        self.idle()
        self.assertIn("va de 0 a 30 mm", a.ui.toast.text())
        a.save_pose("Abierto")
        self.idle()
        shut, open_ = (q["id"] for q in a.doc["poses"])
        a.ui.poses[shut].click()
        self.idle()
        self.assertAlmostEqual(self.z(c2), 20, 6)
        a.ui.poses[open_].click()
        self.idle()
        self.assertAlmostEqual(self.z(c2), 35, 6)
        a.save_pose("abierto")
        self.assertIn("Ya hay", a.ui.toast.text())
        a.undo()
        self.idle()
        self.assertAlmostEqual(self.z(c2), 20, 6)
        a.remove_pose(shut)
        self.idle()
        self.assertEqual([q["name"] for q in a.doc["poses"]], ["Abierto"])


if __name__ == "__main__":
    unittest.main()
