"""Partir en la ventana de FORMS: el plano, el encaje, lo que el corte pisa y las dos piezas, camino de IMPRESIÓN 3D."""
import unittest

import numpy as np

import forms_send as SEND
import forms_split_card as PT
from forms import doc as D
from forms import gestures as G
from sketch2d import model as M
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import box


def rack(p):
    """Un perchero de 260 con cuatro ganchos."""
    a = box(p, 0, 0, 260, 20, 40)
    for x in (50, 100, 160, 210):
        sk = M.new_sketch()
        M.add_circle(sk, M.add_point(sk, x, 20), 6)
        D.add(p, "extrude", sketch=D.add(p, "sketch", plane="XZ", sketch=sk), distance=30, op="add")
    return a


class Tarjeta(unittest.TestCase):
    def test_names(self):
        d = D.new_part("Perchero")
        a = rack(d)
        s = G.split(d, "YZ", 130)
        self.assertEqual(D.half_names(d, "Perchero"), {a: "Perchero · izquierda", s: "Perchero · derecha"})
        t = G.split(d, "XY", 20, body=s)
        self.assertEqual((D.half_names(d, "Perchero")[s], D.half_names(d, "Perchero")[t]), ("Perchero · derecha · abajo", "Perchero · derecha · arriba"))
        D.get(d, s)["keep"] = "back"
        self.assertNotIn(a, D.half_names(d, "Perchero"))
        self.assertEqual(PT.words((0, -1, 0)), ("detrás", "delante"))
        self.assertEqual(PT.words((.7, .7, 0)), ("un lado", "el otro lado"))

    def test_side_by_side_on_the_bed(self):
        a, b = np.array([[0, 0, 5], [145, 50, 45.0]]), np.array([[130, 0, 5], [260, 50, 45.0]])
        by = PT.lay_out(a, b)
        a, b = a + by[0], b + by[1]
        self.assertGreater(b[0][1] - a[1][1], 5)                                          # a lo ancho: a lo largo mediría el doble
        self.assertEqual((a[0][2], b[0][2]), (0, 0))
        self.assertAlmostEqual((a[0][1] + b[1][1]) / 2, 25)


@unittest.skipUnless(P.HAS, P.WHY)
class Partir(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:                       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def setUp(self):
        super().setUp()
        self.printer = {}
        self.w.print_settings = lambda: type("Q", (), {"value": lambda _s, _k, _d="": self.printer.get("id", "")})()

    def ready(self, bad=False):
        for _k in range(80):
            V.wait(50)
            if not self.w.busy and self.w.split_ready():
                break
        self.idle()
        self.assertEqual(bool(self.w.split_bad()), bad, self.w.split_bad())
        self.assertEqual(self.w.ui.split_go.isEnabled(), not bad)

    def start(self):
        w = self.w
        w.s.doc["name"] = "Perchero"
        w.change("Perchero", lambda p: rack(p) and None, True)
        self.idle()
        w.set_tool("split")
        self.ready()
        return w

    def texts(self):
        from PySide6.QtWidgets import QLabel
        return [x.text() for x in self.w.ui.props.findChildren(QLabel)]

    def write(self, key, text):
        e = self.w.ui.card[key]
        e.setText(text)
        e.setModified(True)
        e.editingFinished.emit()

    def test_the_rack(self):
        """Por la mitad, pasando por un gancho, esquivándolo, con cola de milano; hecho, visto en dos, cambiado y deshecho."""
        from print3d import cards as K
        w = self.start()
        was = self.vol
        self.assertEqual((w.spl["plane"], w.spl["offset"], w.split_cut.text()), ("YZ", 130, "A mitad · 130 + 130 mm"))
        self.assertEqual((w.split_got()["count"], w.split_cross), (2, None))
        self.assertIn("El corte no pisa nada", self.texts())
        # el plano, arrastrado en el lienzo
        lay = w.v.stamp
        lay.now = 100.0
        lay.release()
        self.ready()
        self.assertEqual((w.split_cross["what"], w.split_cut.text()), ("un saliente", "100 + 160 mm"))
        w.ui.card["Encaje:dovetail"].click()
        self.ready()
        w.ui.card["Esquivarlo"].click()
        self.ready()
        self.assertEqual((w.split_cross, w.split_got()["kind"]), (None, "dovetail"))
        w.ui.card["Encaje:round"].click()
        self.ready()
        self.write("Desde la izquierda", "130")
        self.ready()
        self.write("Diámetro", "6")
        self.ready()
        self.assertEqual(w.split_got()["diameter"], 6)
        self.printer.update(K.Library(w.cfg, "printer").save(K.printer({"name": "La mía", "kind": "fdm", "x_mm": 190, "y_mm": 190, "z_mm": 180})))
        w.ui.split_go.click()
        self.idle()
        fid = w.spl["done"]
        self.assertEqual((w.s.failed, w.op_name(fid), w.ui.r_title.text(), len(w.s.shown["bodies"])), ([], "Partir 1", "Listas para imprimir", 2))
        for t in ("Perchero · izquierda", "Perchero · derecha", "2 pasadores", "2 huecos", "Ahora sí caben", "Las dos están cerradas"):
            self.assertIn(t, self.texts())
        self.assertFalse(w.ui.apply_btn.isVisible())
        self.assertIn("ghost-bed", [n["id"] for n in w.v.sc["nodes"]])
        self.assertFalse(np.allclose(next(n for n in w.v.sc["nodes"] if n["id"] == f"body-{fid}")["matrix"], G.ZUP))
        w.set_tool("select")                                                              # vuelven a su sitio
        self.idle()
        self.assertNotIn("ghost-bed", [n["id"] for n in w.v.sc["nodes"]])
        self.assertTrue(w.open_split(fid))
        self.ready()
        self.assertEqual((w.spl["edit"], w.spl["offset"], w.spl["pegs"]["diameter"]), (fid, 130, 6))
        w.ui.card["Encaje:round"].click()                                                 # quitarlo: un corte liso
        self.ready()
        w.apply()
        self.idle()
        self.assertNotIn("pegs", D.get(w.part, fid))
        self.assertAlmostEqual(self.vol, was, 3)
        w.undo()
        self.idle()
        w.undo()
        self.idle()
        self.assertEqual((len(w.s.shown["bodies"]), w.spl["done"], w.spl["edit"]), (1, "", ""))
        w.set_tool("select")

    def test_it_does_not_fit_and_by_a_helper(self):
        w = self.start()
        self.write("Diámetro", "30")
        self.ready(True)
        w.ui.card["El que quepa"].click()
        self.ready()
        w.split_by("XZ")
        self.ready(True)                                                                  # por los ganchos: cuatro trozos
        self.assertIn("Aceptar trozos sueltos", w.ui.card)
        self.assertEqual(w.split_cut.text(), "A mitad · 25 + 25 mm")
        self.write("Desde delante", "40")
        self.ready()
        self.assertEqual(w.spl["offset"], -10)
        w.set_tool("select")
        w.change("Plano", lambda p: D.add(p, "helper", what="plane", how="offset", on=["YZ"], distance=70) and None)
        self.idle()
        self.assertEqual(w.s.failed, [])
        h = w.part["features"][-1]["id"]
        w.set_tool("split")
        self.ready()
        with self.assertRaises(ValueError):
            w.tap_split(None)
        w._did("way", {"kind": "helper", "id": h})
        self.ready()
        self.assertEqual((w.spl["plane"], w.split_cut.text()), ({"helper": h}, "70 + 190 mm"))
        w.apply()
        self.idle()
        self.assertEqual((w.s.failed, D.sides(D.get(w.part, w.spl["done"]))), ([], ("izquierda", "derecha")))

    def test_the_test_chunk(self):
        """Solo lo de al lado del corte: 5 mm más que el encaje, por los dos lados."""
        w = self.start()
        w.ui.split_go.click()
        self.idle()
        fid = w.spl["done"]
        p = w.s.result["pegs"][fid]
        d = SEND._stub(w.s.doc, w, fid)
        r = P.call(self.e, D.first(d))
        self.assertEqual(r["failed"], [])
        far = p["depth"] + p["gap"] + 5
        self.assertEqual([len(r["bodies"]), d["name"]], [2, "Prueba del encaje"])
        self.assertAlmostEqual(r["body"]["bbox"][0][0], 130 - far, 5)
        self.assertAlmostEqual(r["body"]["bbox"][1][0], 130 + far, 5)
        self.assertEqual(len(w.part["features"]), len(D.first(d)["features"]) - 2)        # la pieza no cambia

    def test_the_mouse_over_another_body(self):
        w = self.start()
        w.set_tool("select")
        w.change("Otro", lambda p: box(p, 0, 80, 260, 60, 40) and None, True)
        self.idle()
        w.set_tool("split")
        self.ready()
        v = w.v
        got = {str(v.stamp.touch(x, y)) for x in range(60, v.width() - 60, 40) for y in range(60, v.height() - 60, 40)}
        self.assertGreaterEqual(len([t for t in got if "body" in t]), 2)

    def test_nothing_to_split(self):
        w = self.w
        w.set_tool("split")
        self.idle()
        w.apply()
        self.assertIn("nada que partir", self.said[-1])


if __name__ == "__main__":
    unittest.main()
