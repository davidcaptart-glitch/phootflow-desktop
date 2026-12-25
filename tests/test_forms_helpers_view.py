"""Planos, ejes y puntos auxiliares en la ventana de FORMS: tocar, crear, usarlos y qué se dice si pierden su apoyo."""
import unittest
from unittest import mock

import forms_helper_card as AX
import forms_prefs as FPR
from forms import doc as D
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box


class Piezas(unittest.TestCase):
    def test_cruces(self):
        self.assertEqual([tuple(map(float, q)) for q in AX.crossings([[(0, 0), (10, 10)], [(0, 10), (10, 0)], [(20, 0), (20, 5)]])], [(5.0, 5.0)])

    def test_tocar(self):
        edge = {"kind": "edge", "on": {"edge": {}}, "say": "Arista", "p": [0, 0, 0]}
        with self.assertRaises(ValueError):
            AX.tap(AX.fresh(), edge)
        m = AX.tap(AX.fresh("axis"), {"kind": "round", "on": {"face": {}}, "say": "Agujero", "p": [0, 0, 0]})
        self.assertEqual((m["how"], AX.full(m)), ("hole", True))
        m = AX.tap(AX.fresh("plane", "tilt"), edge)                     # la arista antes que la cara
        self.assertFalse(AX.full(m))
        self.assertTrue(AX.full(AX.tap(m, {"kind": "plane", "on": {"face": {}}, "say": "Cara", "p": [0, 0, 0]})))


@unittest.skipUnless(P.HAS, P.WHY)
class Auxiliares(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def setUp(self):
        super().setUp()
        self.see = True
        for name, fn in (("helpers", lambda: self.see), ("set_helpers", lambda on: setattr(self, "see", on))):
            m = mock.patch.object(FPR, name, fn)
            m.start()
            self.addCleanup(m.stop)
        self.w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, 20), True)
        self.idle()

    def face(self, n):
        return next(f for f in self.v.shown.faces if f["kind"] == "plane" and [round(x) for x in f["frame"]["n"]] == n)

    def put(self, m):
        self.w.use_aux(m)
        for _k in range(40):
            V.wait(50)
            if not self.w.busy and self.w.trial:
                break
        self.idle()
        self.assertTrue(self.w.ui.aux_go.isEnabled(), self.said)
        self.w.ui.aux_go.click()
        self.idle()
        return self.w.sel

    def plane(self, d=10.0):
        self.w.set_tool("helper")
        top = self.face([0, 0, 1])
        return self.put({**AX.tap(AX.fresh(), {"kind": "plane", "on": {"face": top["ref"]}, "say": "Cara", "p": top["center"]}), "distance": d})

    def test_plano_croquis_ver_y_deshacer(self):
        w = self.w
        w.set_tool("helper")
        self.click(self.face([0, 0, 1])["center"])
        self.idle()
        self.assertEqual(w.aux["say"], ["Cara"])
        k = self.plane(34)
        self.assertEqual(w.op_name(k), "Plano 1")
        self.assertEqual(w.ui.note(D.get(w.part, k)), "a 34 mm")
        self.assertAlmostEqual(w.aux_now(k)["o"][2], 54)
        self.assertEqual([g["name"] for g in self.v.aux], ["Plano 1"])
        g = self.v.aux[0]
        w._did("rect", {"where": AX.where(g), "a": (-5, -5), "b": (5, 5)})
        self.idle()
        self.assertEqual(w.part["features"][-1]["plane"], {"helper": k})
        w.see_helpers(False)
        self.assertEqual(self.v.aux, [])
        w.undo()
        self.idle()
        w.undo()
        self.idle()
        self.assertFalse(any(f["type"] == "helper" for f in w.part["features"]))

    def test_eje_sin_agujero_se_queda_y_se_dice(self):
        w = self.w
        w.opts["hole.d"] = "8"
        w._did("hole", {"where": self.face([0, 0, 1]), "c": (10, 5)})
        self.idle()
        hole = w.part["features"][-1]["id"]
        cyl = next(f for f in self.v.shown.faces if f["kind"] == "cylinder")
        w.set_tool("helper")
        ax = self.put(AX.tap(AX.fresh("axis"), {"kind": "round", "on": {"face": cyl["ref"]}, "say": "Agujero", "p": cyl["center"]}))
        was = w.aux_now(ax)["c"]
        w.delete(hole)
        self.idle()
        self.assertIn(ax, [f["id"] for f in w.part["features"]])
        self.assertTrue(w.aux_now(ax)["lost"])
        self.assertEqual([round(x, 3) for x in w.aux_now(ax)["c"][:2]], [round(x, 3) for x in was[:2]])
        self.assertIn("Eje 1 se ha quedado sin agujero", " ".join(self.said))
        self.assertEqual([b.text() for b in w.ui.aux_lost], ["Apoyarlo en otro", "Dejarlo suelto", "Deshacer el borrado"])
        w.ui.aux_lost[1].click()
        self.idle()
        self.assertFalse(w.aux_now(ax)["lost"])

    def test_simetria_y_lineas_auxiliares(self):
        w = self.w
        k = self.plane()
        w.set_tool("mirror")
        w.set_opt("what", "body")
        w.set_opt("mirror.plane", "aux:" + k)
        w.apply()
        self.idle()
        self.assertEqual(w.part["features"][-1]["plane"], {"helper": k})
        self.assertAlmostEqual(w.s.shown["body"]["bbox"][1][2], 60, places=3)
        w.set_tool("line")
        self.assertTrue(w.flip_lines())
        w._did("path", {"where": "XY", "points": [(0, 0), (80, 0)], "bends": [None], "closed": False})
        self.idle()
        f = w.part["features"][-1]
        self.assertTrue(AX.only_lines(f))
        self.assertEqual(w.ui.note(f), "auxiliar")
        w.set_tool("select")
        w.select(f["id"])
        self.assertTrue(w.flip_lines())
        self.idle()
        self.assertFalse(AX.only_lines(D.get(w.part, f["id"])))


if __name__ == "__main__":
    unittest.main()
