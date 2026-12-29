"""FORMS: los tamaños de una pieza, sin motor ni ventana."""
import copy
import json
import unittest

from forms import doc as D
from forms import sizes as SZ
from tests.test_forms_sheet import add, rect


def piece():
    d = D.new_part("Caja")
    add(d, rect(0, 0, 40, 30), "XY", 10)
    d["features"][-1]["distance"] = {"expr": "alto"}
    add(d, rect(5, 5, 10, 10), "XY", 10, op="cut", through=True)
    D.set_param(d, "alto", 10.0)
    D.set_param(d, "ancho", "alto * 2")
    return d


class Tamanos(unittest.TestCase):
    def setUp(self):
        self.d = piece()
        self.a = SZ.add(self.d, "S")
        self.b = SZ.add(self.d, "M")
        self.cut = self.d["features"][-1]["id"]

    def test_needs_named_measures(self):
        with self.assertRaisesRegex(ValueError, "Parámetros"):
            SZ.add(D.new_part("x"), "S")

    def test_values(self):
        d = self.d
        SZ.set_value(d, self.b, "alto", 25.0)
        self.assertEqual(D.values(d)["alto"], 10)              # la pieza sigue en el suyo
        self.assertEqual(D.values(SZ.at(d, self.b)), {"alto": 25, "ancho": 50})
        SZ.use(d, self.b)
        self.assertEqual((d["sizes"]["now"], D.values(d)["ancho"]), (self.b, 50))
        D.set_param(d, "alto", 26.0)                           # cambiado fuera de la tabla
        SZ.use(d, self.a)
        self.assertEqual((D.values(d)["alto"], D.values(SZ.at(d, self.b))["alto"]), (10, 26))

    def test_bad_value_touches_nothing(self):
        was = copy.deepcopy(self.d)
        for name, v in (("alto", "ancho + 1"), ("alto", "hola"), ("nada", 3.0)):
            with self.assertRaises(ValueError):
                SZ.set_value(self.d, self.b, name, v)
        self.assertEqual(self.d, was)

    def test_operations(self):
        d, f = self.d, D.get(self.d, self.cut)
        SZ.set_op(d, self.b, self.cut, False)
        self.assertFalse(f.get("off"))
        self.assertEqual((SZ.has_op(d, self.a, f), SZ.has_op(d, self.b, f)), (True, False))
        SZ.use(d, self.b)
        self.assertTrue(D.get(d, self.cut)["off"])
        D.get(d, self.cut).pop("off")                          # encendida con el ojo del árbol
        SZ.use(d, self.a)
        self.assertTrue(SZ.has_op(d, self.b, D.get(d, self.cut)))

    def test_what_all_share_stays_shared(self):
        """Una operación apagada que nadie ha hecho variar lo está en todos."""
        D.get(self.d, self.cut)["off"] = True
        SZ.use(self.d, self.b)
        self.assertTrue(D.get(self.d, self.cut)["off"])

    def test_new_measure_and_lost_operation(self):
        d = self.d
        SZ.set_op(d, self.b, self.cut, False)
        D.set_param(d, "largo", 5.0)
        d["features"] = [f for f in d["features"] if f["id"] != self.cut]
        SZ.sync(d)
        self.assertEqual(SZ.row(d, self.b)["values"]["largo"], {"value": 5.0})
        self.assertEqual((d["sizes"]["ops"], SZ.row(d, self.b)["off"]), ([], []))

    def test_names_and_removing(self):
        d = self.d
        SZ.rename(d, self.b, "s")
        self.assertEqual(SZ.row(d, self.b)["name"], "s 2")
        SZ.set_value(d, self.b, "alto", 25.0)
        SZ.remove(d, self.a)                                   # el de ahora: la pieza pasa al que queda
        self.assertEqual((d["sizes"]["now"], D.values(d)["alto"]), (self.b, 25))
        SZ.remove(d, self.b)
        self.assertNotIn("sizes", d)

    def test_saved_and_damaged(self):
        self.assertEqual(D.clean_part(json.loads(json.dumps(self.d))), self.d)
        for bad in (3, [], {}, {"rows": "x"}, {"rows": [3, {"id": 4}]}):
            self.assertNotIn("sizes", D.clean_part({**copy.deepcopy(self.d), "sizes": bad}))
        got = D.clean_part({**copy.deepcopy(self.d), "sizes": {"now": "zz", "rows": [{"id": "t1", "values": 4, "off": 5}, {"id": "t1"}], "mio": 1}})["sizes"]
        self.assertEqual((got["now"], got["next"], len(got["rows"]), got["mio"]), ("t1", 2, 1, 1))


if __name__ == "__main__":
    unittest.main()
