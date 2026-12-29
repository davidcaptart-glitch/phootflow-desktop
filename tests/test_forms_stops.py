"""Uniones con topes y posiciones con nombre (tanda 3): una tapa que se abre hasta donde debe, un cajón que no se sale, «Abierto» y «Cerrado»."""
import math
import unittest

import numpy as np

from forms import assembly as A
from forms import doc as D
from tests import test_forms_assembly as TA
from tests.test_forms_combine import box


def turned(deg, at=(0, 0, 0)):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [c, -s, 0, at[0], s, c, 0, at[1], 0, 0, 1, at[2]]


class Topes(TA.Uniones):
    for _n in [k for k in dir(TA.Uniones) if k.startswith("test_")]:
        locals()[_n] = None

    def angle(self):
        m = self.at(self.b)
        return math.degrees(math.atan2(m[4], m[0]))

    def hinge(self):
        """La clavija es ahora una hoja con su eje: gira en el agujero de la base."""
        s = self.s
        s.remove(self.b)
        leaf = self.form("Hoja", lambda p: (TA.rod(p, "XY", 5, 40), box(p, 0, -2, 50, 4, 40)))
        self.b = s.add_form(leaf)
        s.join("axes", self.face(self.a, "cylinder"), self.face(self.b, "cylinder"))
        return s.join("angle", self.face(self.a, n=[1, 0, 0]), self.face(self.b, n=[1, 0, 0]), 0)

    def test_a_hinge_that_stops(self):
        s, j = self.s, self.hinge()
        s.change("Topes", lambda d: A.set_limits(d, j, 0, 110))
        self.assertEqual(s.report.failed, {})
        at = self.at(self.b)[3::4]
        for asked, got in ((60, 60), (150, 110), (-20, 0)):
            s.move(self.b, turned(asked, at))
            self.assertAlmostEqual(abs(self.angle()), got, 4)
            self.assertAlmostEqual(A.item(s.doc, "joints", j)["angle"], got, 4)
        s.set_joint(j, angle=90)
        self.assertAlmostEqual(abs(self.angle()), 90, 6)
        with self.assertRaisesRegex(ValueError, "va de 0 a 110°"):
            s.set_joint(j, angle=120)
        s.change("Topes", lambda d: A.set_limits(d, j, None, 45))                             # al estrecharlo, se queda en el tope
        self.assertAlmostEqual(abs(self.angle()), 45, 6)
        for lo, hi, say in ((50, 10, "menor"), (-400, 0, "360")):
            with self.assertRaisesRegex(ValueError, say):
                s.change("Topes", lambda d: A.set_limits(d, j, lo, hi))
        s.change("Topes", lambda d: A.set_limits(d, j, None, None))
        s.move(self.b, turned(80, at))                                                        # sin topes, como siempre: la medida manda
        self.assertAlmostEqual(abs(self.angle()), 45, 6)

    def test_a_drawer(self):
        s = self.s
        j = s.join("faces", self.face(self.a, n=[0, 0, 1]), self.face(self.b, n=[0, 0, -1]), 5)
        s.change("Topes", lambda d: A.set_limits(d, j, 0, 30))
        for z, d in ((32, 12), (90, 30), (3, 0)):
            m = list(self.at(self.b))
            m[11] = z
            s.move(self.b, m)
            self.assertAlmostEqual(A.item(s.doc, "joints", j)["distance"], d, 5)
            self.assertAlmostEqual(self.at(self.b)[11], 20 + d, 5)

    def test_named_positions(self):
        s, j = self.s, self.hinge()
        shut = s.change("Posición", lambda d: A.save_pose(d, "Cerrado"))
        s.set_joint(j, angle=90)
        open_ = s.change("Posición", lambda d: A.save_pose(d, "Abierto"))
        with self.assertRaisesRegex(ValueError, "Ya hay"):
            A.save_pose(s.doc, "abierto")
        s.change("Cerrado", lambda d: A.use_pose(d, shut))
        self.assertAlmostEqual(self.angle(), 0, 6)
        s.add_form(self.f)                                                                    # lo que llega después se queda donde está
        s.change("Abierto", lambda d: A.use_pose(d, open_))
        self.assertAlmostEqual(abs(self.angle()), 90, 6)
        self.assertEqual(s.report.failed, {})
        s.save()
        self.assertEqual([q["name"] for q in A.open_doc(self.cfg, s.doc["id"])[0]["poses"]], ["Cerrado", "Abierto"])
        d = dict(s.doc, poses=[{"id": "v1"}, *s.doc["poses"]])
        self.assertEqual(len(A.clean(d)["poses"]), 2)
        s.change("Quitar", lambda d: (A.remove_pose(d, shut), A.remove_pose(d, open_)) and None)
        self.assertNotIn("poses", s.doc)



if __name__ == "__main__":
    unittest.main()
