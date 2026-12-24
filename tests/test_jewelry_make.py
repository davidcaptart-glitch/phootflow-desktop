"""Joyería de principio a fin: taller, tres versiones, coste, proyecto y archivos."""
import json
import math
import os
import tempfile
import unittest

import numpy as np

from forms import engine as E
from forms import export as X
from jewelry import checks as C
from jewelry import cost as CO
from jewelry import make as MK
from jewelry import project as PJ
from jewelry import rings as R
from jewelry import shop as SH
from jewelry import versions as V
from tests import forms_parts as P

SOL = {"size": 54, "metal": "silver925", "stone": {"w": 6.5}}


def full(shrink=2.0, seat="cut", metal="silver925", **kw):
    s = SH.new("Taller de prueba")
    for k, v in {"polish_out": 0.12, "polish_in": 0.08, "extra": 0.6, "seat_mode": seat, "sprue": 60, "loss": 5, "cast": 20, "clean": 15, "set": 12, "polish": 10, **kw}.items():
        SH.put(s, k, v)
    SH.put(s, "shrink", shrink, metal)
    SH.put(s, "price", 1.5, metal, "2026-12-24")
    return s


class Taller(unittest.TestCase):
    def test_empty_from_the_start(self):
        s = SH.new()
        self.assertTrue(all(v is None for v in [*s["data"].values(), *s["tariffs"].values()]))
        self.assertEqual(SH.limits(s), {})
        self.assertEqual(len(V.missing(SOL, s)), 5)
        self.assertEqual(len(V.missing({"size": 54}, s)), 3)
        with self.assertRaisesRegex(ValueError, "Falta de tu taller"):
            V.cast(SOL, s)

    def test_references_fill_gaps_with_their_name_and_unconfirmed(self):
        s = SH.new()
        SH.put(s, "band", 1.4)
        done = SH.copy_references(s, "stuller")
        self.assertNotIn("band", done)
        self.assertEqual(SH.get(s, "band"), 1.4)
        self.assertEqual(SH.get(s, "seat"), 0.25)
        SH.copy_references(s, "gia")
        self.assertEqual((SH.get(s, "seat"), SH.get(s, "cover")), (0.25, 0.33))
        self.assertIn("sin confirmar", SH.limits(s)["seat"]["source"])
        self.assertIn("Stuller", SH.limits(s)["seat"]["source"])
        self.assertNotIn("band", SH.unconfirmed(s))
        SH.confirm(s, "seat")
        self.assertNotIn("sin confirmar", SH.limits(s)["seat"]["source"])
        got = [i for i in C.ring(SOL, SH.limits(s)) if i.code == "seat"]
        self.assertEqual((got[0].level, got[0].limit), (C.ASK, 0.25))
        with self.assertRaises(ValueError):
            SH.confirm(SH.new(), "seat")

    def test_shrinkage_has_no_reference_to_copy(self):
        for r in SH.references():
            self.assertNotIn("shrink", r["values"])
            self.assertTrue(set(r["values"]) <= set(SH.DATA))
            self.assertTrue(r["url"].startswith("https://"))
            for k, v in r["values"].items():
                self.assertTrue(SH.DATA[k][1] <= v <= SH.DATA[k][2])

    def test_bad_values_never_get_in(self):
        s = SH.new()
        for k, v, m in (("polish_out", -1, ""), ("seat", 25, ""), ("polish_in", "0,1", ""), ("shrink", 50, "gold750y"), ("seat_mode", "x", "")):
            with self.assertRaises(ValueError):
                SH.put(s, k, v, m)
        s["data"]["band"], s["otra"] = {"value": float("nan")}, 7
        c = SH.clean(json.loads(json.dumps(s)))
        self.assertIsNone(c["data"]["band"])
        self.assertEqual(c["otra"], 7)
        for bad in ({}, [], {**s, "version": 9}):
            with self.assertRaises(ValueError):
                SH.clean(bad)


class Versiones(unittest.TestCase):
    def test_sizes_go_the_right_way(self):
        z = V.sizes(SOL, full())
        self.assertAlmostEqual(z["cast"], 54 - 2 * math.pi * 0.08)
        self.assertAlmostEqual(z["print"] * 0.98, z["cast"])
        self.assertAlmostEqual(V.sizes({"size": 54}, full(polish_in=0))["print"], 55.102, places=3)
        self.assertTrue(any("resina" in t for t in V.applied(SOL, full())))

    def test_only_the_finished_one_is_touched(self):
        a = R.clean(SOL)
        V.cast(a, full())
        self.assertEqual(a, R.clean(SOL))

    def test_prongs_that_would_melt_together(self):
        with self.assertRaisesRegex(ValueError, "se juntan"):
            V.cast({"size": 54, "stone": {"w": 2.5}, "setting": {"type": "prongs", "count": 6}}, full(polish_out=0.2))
        self.assertEqual(R.clean({"stone": {"w": 3}})["setting"]["count"], 4)


class Coste(unittest.TestCase):
    def test_known_numbers(self):
        c = CO.cost(SOL, full(), 200, 250, stones=300)
        self.assertAlmostEqual(c.cast.low, 2.6)
        self.assertAlmostEqual(c.melt[0], 4.16)
        self.assertAlmostEqual(c.total[0], 2.6 * 1.05 * 1.5 + 300 + 20 + 15 + 12 + 10)
        self.assertFalse(c.partial)
        s = full()
        SH.put(s, "shrink", None, "silver925")                 # se sabe todo el dinero, pero no se puede fundir: no hay total
        c = CO.cost(SOL, s, 200, 250, stones=300)
        self.assertTrue(c.partial)
        self.assertIn("Encogimiento", c.missing[0])
        self.assertIn("24/12/2026", c.lines[0].note)

    def test_what_is_missing_has_a_name(self):
        c = CO.cost({**SOL, "metal": "gold750w"}, SH.new(), 200, 250, plating=True)
        self.assertTrue(c.partial)
        for t in ("Densidad", "Precio por gramo", "Merma", "Precio de las piedras", "baño"):
            self.assertTrue(any(t in m for m in c.missing), (t, c.missing))
        self.assertEqual(c.total, (0, 0))
        self.assertFalse(any("contraste" in m for m in c.missing))


class Proyecto(unittest.TestCase):
    def test_there_and_back(self):
        with tempfile.TemporaryDirectory() as cfg:
            d, s = PJ.new("Ana"), full()
            PJ.save_shop(cfg, s)
            d.update(shop=s["id"], client="Ana", futuro={"x": 1})
            PJ.STORE.save(cfg, d)
            got = PJ.STORE.load(cfg, d["id"])
            self.assertEqual((got["ring"], got["futuro"]), (d["ring"], {"x": 1}))
            self.assertEqual(PJ.shop_of(cfg, got)["name"], "Taller de prueba")
            self.assertEqual(PJ.STORE.list_projects(cfg)[0]["what"], "Solitario · talla 14")
            self.assertEqual(len(V.missing(got["ring"], PJ.shop_of(cfg, {**got, "shop": "no-está"}))), 5)

    def test_damaged(self):
        for bad in ({}, {"format": PJ.FORMAT, "version": 1}, {**PJ.new(), "version": 2}, {**PJ.new(), "ring": {"size": 3}}):
            with self.assertRaises(ValueError):
                PJ.normalize(bad)
        self.assertIsNone(PJ.normalize({**PJ.new(), "stones_price": "mucho"})["stones_price"])


@unittest.skipUnless(P.HAS, P.WHY)
class DePrincipioAFin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def test_several_rings_to_the_wax_printer(self):
        rings = ({"size": 46, "stone": {"w": 3}}, {"size": 54, "stone": {"w": 3.5}}, SOL, {"size": 66, "stone": {"w": 9, "gem": "sapphire"}}, {**SOL, "setting": {"type": "bezel"}, "band": {"type": "flat"}},
                 {"size": 60, "band": {"type": "comfort", "width": 4}})
        with tempfile.TemporaryDirectory() as out:
            for i, ring in enumerate(rings):
                for seat in ("cut", "leave") if i < 5 else ("cut",):
                    shop = full(1.7, seat)
                    job = MK.Job(self.e, PJ.new("x", ring), shop)
                    self.assertEqual([x for x in job.issues() if x.level == C.STOP], [])
                    a, b = job.finished(), job.cast()
                    self.assertGreater(b.volume, a.volume)
                    got = job.write_print(os.path.join(out, "cera.stl"))
                    pos, tri = X.read_stl(got["path"])
                    self.assertTrue(X.check(pos, tri)["closed"])
                    # de vuelta: encoge al fundir y se pule por dentro → la talla pedida
                    self.assertAlmostEqual(MK.inner_size(pos) * (1 - 0.017) + 2 * math.pi * 0.08, ring["size"], delta=0.02)
                    self.assertAlmostEqual(MK._volume(pos, tri) * (1 - 0.017) ** 3 / b.volume, 1, delta=0.004)
                    self.assertGreater(job.cost().cast.low, job.cost().finished.low)
            self.assertEqual(len(os.listdir(out)), 11)          # ninguno pisa a otro

    def test_the_finished_ring_is_inside_the_cast_one(self):
        """Al aro fundido le sobra metal por todas partes: nunca falta donde se va a pulir."""
        job = MK.Job(self.e, PJ.new("x", {"size": 54, "band": {"type": "flat"}}), full())
        a, b = job.finished().pos, job.cast().pos
        ra, rb = np.hypot(a[:, 0], a[:, 2]), np.hypot(b[:, 0], b[:, 2])
        self.assertAlmostEqual(ra.min() - rb.min(), 0.08, places=3)
        self.assertAlmostEqual(rb.max() - ra.max(), 0.12, places=3)
        self.assertAlmostEqual(np.ptp(b[:, 1]) - np.ptp(a[:, 1]), 0.24, places=3)

    def test_reference_and_log(self):
        with tempfile.TemporaryDirectory() as out:
            d = PJ.new("Ana", SOL)
            job = MK.Job(self.e, d, SH.new())
            p = job.write_reference(os.path.join(out, "referencia.3mf"))
            pos, _tri = X.read_3mf(p)
            self.assertGreater(pos[:, 2].max(), job.finished().pos[:, 2].max() - 0.5)
            self.assertEqual(len(PJ.note(d, "reference", p)["sha256"]), 64)
            with self.assertRaisesRegex(ValueError, "Falta de tu taller"):
                job.write_print(os.path.join(out, "cera.stl"))
            self.assertEqual(os.listdir(out), ["referencia.3mf"])
            self.assertTrue(any(i.code == "shop" for i in job.issues()))

    def test_the_workshop_sheet_squeezes_to_one_page_only_if_it_fits(self):
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])      # sin aplicación, medir letras tumba Python
        from jewelry import sheet

        def fill(rows):
            def go(_path, tight):
                g = sheet._start(None, "x", "y")
                sheet._pairs(g, [("a", "b")] * rows, tight)
                return g
            return go
        self.assertEqual(sheet._fits(fill(10)), 1.0)
        self.assertLess(sheet._fits(fill(40)), 1.0)
        self.assertEqual(sheet._fits(fill(200)), 1.0)          # ni apretada cabe: dos páginas que se lean bien

    def test_two_sheets(self):
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        from jewelry import sheet
        with tempfile.TemporaryDirectory() as out:
            for ring, shop in ((SOL, full()), (SOL, SH.new()), ({"size": 60}, full())):
                job = MK.Job(self.e, {**PJ.new("Anillo de Ana", ring), "notes": "Con cuidado", "plating": "Rodio"}, shop)
                for fn in (sheet.workshop, sheet.client):
                    with open(fn(os.path.join(out, "ficha.pdf"), job), "rb") as f:
                        raw = f.read()
                    self.assertTrue(raw.startswith(b"%PDF") and raw.rstrip().endswith(b"%%EOF"))
            self.assertEqual(sorted(os.listdir(out)), sorted(["ficha.pdf", *(f"ficha-{k}.pdf" for k in range(2, 7))]))
            job = MK.Job(self.e, PJ.new("x", {**SOL, "setting": {"type": "prongs", "air": 0.0}}), full())
            with self.assertRaisesRegex(MK.MakeError, "avisos"):
                sheet.client(os.path.join(out, "no.pdf"), job)

    def test_drawing_is_to_scale(self):
        from jewelry import sheet
        job = MK.Job(self.e, PJ.new("x", {"size": 54, "band": {"type": "flat"}}), SH.new())
        s = job.finished()
        im, box = sheet.drawing([(s.pos, s.tri, (200, 200, 200))], "front")
        a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, 3::4][:, :im.width()]
        cols = np.where(a.max(axis=0) > 128)[0]
        self.assertAlmostEqual((cols[-1] - cols[0] + 1) / sheet.PX, 2 * (54 / 2 / math.pi + 1.7), delta=0.15)


if __name__ == "__main__":
    unittest.main()
