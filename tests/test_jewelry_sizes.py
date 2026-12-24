"""Joyería: un diseño en varias tallas. Lo que se calcula sin motor se compara con el sólido de verdad."""
import unittest

from forms import doc as D
from forms import engine as E
from jewelry import project as PJ
from jewelry import rings as R
from jewelry import several as SV
from jewelry import sizes as SZ
from jewelry import versions as V
from tests import forms_parts as P
from tests.test_jewelry_gems import FULL, HALF, put, SOL
from tests.test_jewelry_make import full

SHOP = full(metal="gold750y")


class Tallas(unittest.TestCase):
    def test_list_is_clean(self):
        self.assertEqual(SV.clean([58, 54, 50.0, 50, 7, "x", None], 54.0), [50.0, 58.0])
        self.assertEqual(SV.clean({"a": 1}, 54.0), [])
        d = PJ.normalize({**PJ.new(ring=FULL), "sizes": [58, 58, 900]})
        self.assertEqual(d["sizes"], [58.0])

    def test_what_changes_and_what_does_not(self):
        known = {"finished": 214.0, "cast": 273.0}
        a, b = (SV.row(FULL, mm, SHOP, known) for mm in (54.0, 56.0))
        self.assertTrue(a["now"])
        self.assertGreater(b["metal"], 0)
        self.assertLess(SV.row(FULL, 50.0, SHOP, known)["metal"], 0)
        yes, no = SV.changes(a, b)
        self.assertIn("El aro: 17,2 → 17,8 mm por dentro", yes)
        self.assertTrue(any("peso" in t and "más" in t for t in yes))
        self.assertIn("Las gemas y su tamaño", no)
        self.assertIsNone(SV.row(FULL, 56.0, SHOP, {})["metal"])                 # aún sin sólido no se inventa

    def test_a_size_where_they_do_not_fit_says_so(self):
        long = put(SOL, "row", 1.5, count=16)
        self.assertFalse(SV.row(long, 54.0, SHOP, {})["stop"])
        self.assertTrue(SV.row(long, 44.0, SHOP, {})["stop"])

    def test_each_one_has_its_name(self):
        d = PJ.new(ring=FULL)
        self.assertEqual(SV.job_doc(d, 58.0, "es")["name"], R.title(R.resized(FULL, 58)))
        d["name"] = "Anillo de Marina"
        self.assertEqual(SV.job_doc(d, 58.0, "es")["name"], "Anillo de Marina · talla " + SZ.label(58, "es"))
        self.assertEqual(d["ring"], FULL)

    @unittest.skipUnless(P.HAS, P.WHY)
    def test_calculated_weight_is_the_real_one(self):
        e = E.Engine()
        try:
            def vol(r, cast):
                return e.call("rebuild", {**D.plan(R.build(r, cast=cast)), "topology": False})["body"]["volume"]
            for ring in (R.clean(SOL), HALF):
                cast = V.cast(ring, SHOP)
                known = {"finished": vol(ring, None), "cast": vol(ring, cast)}
                for mm in (46.0, 62.0):
                    got = SV.volumes(ring, mm, SHOP, known)
                    r = R.resized(ring, mm)
                    self.assertLess(abs(got["finished"] / vol(r, None) - 1), 0.004, (mm, ring["groups"]))
                    self.assertLess(abs(got["cast"] / vol(r, cast) - 1), 0.004, (mm, ring["groups"]))
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
