"""Impresión 3D · aprovechar la altura: unas sobre otras, en un hueco y en torres."""
import aislar

aislar.activate(temp=True)

import unittest

import numpy as np

from print3d import clash as CL
from print3d import plate as PL
from print3d import tower as TW
from tests.test_print3d_check import box, cup, together
from tests.test_print3d_clash import STAND, ring

PR = {"kind": "resin", "x_mm": 100, "y_mm": 60, "z_mm": 80, "margin_mm": 2, "layer_mm": 0.05}


def bodies(items, solids):
    out = []
    for o in items:
        s = solids[o["id"]]
        r, d = PL.pose(o, s.hi - s.lo)
        out.append({"key": (o["id"], o["copy"]), "solid": s, "rot": r, "at": d - r @ s.lo * 0})
    return out


def solid(m):
    p, t = m
    return CL.Solid(p - p.min(axis=0), t)


class TestAltura(unittest.TestCase):
    def ok(self, got, pieces, gap, slack=0.03):
        """Nada se pisa, nada va más junto de lo pedido, todo cabe y todo sale."""
        by = {x["id"]: x["solid"] for x in pieces}
        seen = []
        for t in got["trays"]:
            r = CL.look(bodies(t["items"], by), gap)
            self.assertEqual((r["clash"], r["stuck"]), ([], []))
            self.assertGreater(min((c["mm"] for c in r["close"]), default=gap), gap - slack)
            self.assertEqual(PL.outside(t["items"], [{"id": i, "size": s.hi - s.lo} for i, s in by.items()], PR), [])
            seen += [(o["id"], o["copy"]) for o in t["items"]]
        seen += [(x["id"], x["copy"]) for x in got["left"]]
        self.assertEqual(sorted(seen), sorted((x["id"], c) for x in pieces for c in range(x["qty"])))

    def test_anillos(self):
        s = solid(ring())
        s = CL.Solid(s.p @ STAND.T - (s.p @ STAND.T).min(axis=0), s.t)               # de pie
        pieces = [{"id": "a", "solid": s, "qty": 90}]
        flat, high = TW.fill(pieces, PR, 1.6, flat=True), TW.fill(pieces, PR, 1.6)
        self.ok(flat, pieces, 1.6)
        self.ok(high, pieces, 1.6)
        self.assertGreater(len(high["trays"][0]["items"]), len(flat["trays"][0]["items"]))
        self.assertLess(len(high["trays"]), len(flat["trays"]))
        self.assertTrue(all(not o.get("z") for t in flat["trays"] for o in t["items"]))

    def test_mezcladas_y_volcadas(self):
        pieces = [{"id": "vaso", "solid": solid(cup()), "qty": 4}, {"id": "palo", "solid": solid(box((0, 0, 0), (30, 6, 4))), "qty": 12},
                  {"id": "dado", "solid": solid(box((0, 0, 0), (7, 8, 9))), "qty": 20}]
        for tilt in (False, True):
            self.ok(TW.fill(pieces, PR, 2, tilt=tilt), pieces, 2)

    def test_lo_que_lleva_candado_no_se_mueve(self):
        pieces = [{"id": "dado", "solid": solid(box((0, 0, 0), (20, 20, 20))), "qty": 9}]
        keep = [{"id": "dado", "copy": 3, "x": 41.3, "y": 17.7, "turned": False, "locked": True, "tray": 0}]
        got = TW.fill(pieces, PR, 2, keep=keep)
        self.ok(got, pieces, 2)
        self.assertEqual([(o["x"], o["y"]) for t in got["trays"] for o in t["items"] if o["locked"]], [(41.3, 17.7)])

    def test_hasta_que_altura(self):
        pieces = [{"id": "dado", "solid": solid(box((0, 0, 0), (20, 20, 20))), "qty": 30}, {"id": "largo", "solid": solid(box((0, 0, 0), (5, 5, 60))), "qty": 1}]
        got = TW.fill(pieces, PR, 2, tall=45)
        self.assertTrue(all(t["height"] <= 45.01 for t in got["trays"]))
        self.assertEqual([x["why"] for x in got["left"]], ["Pasa de la altura"])

    def test_en_un_hueco(self):
        s = solid(together(box((0, 0, 0), (40, 40, 3)), box((0, 0, 2.5), (3, 40, 40)), box((37, 0, 2.5), (40, 40, 40)), box((2, 0, 2.5), (38, 3, 40)), box((2, 37, 2.5), (38, 40, 40))))
        host = {"key": ("caja", 0), "solid": s, "rot": np.eye(3), "at": np.array([5.0, 5, 0])}
        d = solid(box((0, 0, 0), (12, 12, 25)))
        got = TW.nest(host, [{"key": ("d", c), "solid": d} for c in range(9)], [], PR, 2, tilt=False)
        self.assertEqual(len(got), 4)
        r = CL.look([host, *bodies(got, {"d": d})], 2)
        self.assertEqual((r["clash"], r["stuck"]), ([], []))
        self.assertGreater(min((c["mm"] for c in r["close"]), default=2), 1.97)
        self.assertTrue(all(o["z"] >= 4.99 for o in got))
        self.assertGreater(len(TW.nest(host, [{"key": ("d", c), "solid": d} for c in range(9)], [], PR, 2)), 4)       # volcadas caben más
        self.assertEqual(TW.nest(host, [{"key": ("d", 0), "solid": solid(box((0, 0, 0), (36, 36, 36)))}], [], PR, 2), [])


class TestTorres(unittest.TestCase):
    def test_cuanto_sube(self):
        self.assertAlmostEqual(TW.step(solid(box((0, 0, 0), (30, 20, 4))), 0.2), 4.2, delta=0.02)
        cone = solid(cup())
        cone = CL.Solid(np.column_stack([(cone.p[:, 0] - 10) * (1 + cone.p[:, 2] / 15), (cone.p[:, 1] - 10) * (1 + cone.p[:, 2] / 15), cone.p[:, 2]]) + [20, 20, 0], cone.t)
        up = TW.step(cone, 1.0)
        self.assertLess(up, 10)                                      # encajan una en otra: suben menos que sus 15 mm
        got = CL.look([{"key": k, "solid": cone, "rot": np.eye(3), "at": [0, 0, k * up]} for k in range(2)], 1.0)
        self.assertEqual((got["clash"], got["stuck"]), ([], []))
        self.assertGreater(min((c["mm"] for c in got["close"]), default=1), 0.97)

    def test_repartirlas(self):
        s = solid(box((0, 0, 0), (30, 20, 4)))
        pieces = [{"id": "tapa", "size": [30, 20, 4], "qty": 11}, {"id": "otra", "size": [10, 10, 10], "qty": 2}]
        got = TW.towers(pieces, PR, 3, {"tapa": (5, 4.2)})
        items = [o for t in got["trays"] for o in t["items"]]
        self.assertEqual(sorted(o["copy"] for o in items if o["id"] == "tapa"), list(range(11)))
        self.assertEqual(len([o for o in items if o["id"] == "otra"]), 2)
        self.assertAlmostEqual(max(o.get("z", 0) for o in items), 16.8)
        self.assertEqual(len({o.get("tower") for o in items if o["id"] == "tapa"}), 3)
        self.assertEqual(TW.most(s, 4.2, PR), 19)

    def test_torres_con_candado(self):
        pieces = [{"id": "tapa", "size": [30, 20, 4], "qty": 6}]
        got = TW.towers(pieces, PR, 3, {"tapa": (3, 4.2)}, [{"id": "tapa", "copy": 2, "x": 60.0, "y": 30.0, "tray": 0}])
        items = [o for t in got["trays"] for o in t["items"]]
        self.assertEqual(sorted(o["copy"] for o in items), list(range(6)))
        self.assertEqual([(o["x"], o["y"]) for o in items if o["locked"]], [(60.0, 30.0)])


class TestCuentas(unittest.TestCase):
    def test_aire(self):
        a, b = solid(box((0, 0, 0), (20, 20, 10))), solid(box((0, 0, 0), (10, 10, 5)))
        put = lambda k, s, d: {"key": k, "solid": s, "rot": np.eye(3), "at": np.array(d, float)}  # noqa: E731
        self.assertEqual(TW.air([put("a", a, (0, 0, 0))])["mm3"], 0)
        got = TW.air([put("a", a, (0, 0, 0)), put("b", b, (5, 5, 14)), put("c", b, (40, 0, 7))])
        self.assertAlmostEqual(got["mm3"], 400 + 700, delta=60)
        self.assertAlmostEqual(got["between"], 400, delta=30)
        self.assertEqual((got["flying"], round(got["tall"])), (["b", "c"], 7))

    def test_que_se_gana_y_que_cuesta(self):
        none, some = {"mm3": 0, "between": 0, "flying": [], "tall": 0}, {"mm3": 900, "between": 500, "flying": [1, 2, 3], "tall": 9}
        one = {"most": 56, "trays": 2, "count": 112, "height": 32, "air": none, "seconds": 12_000}
        two = {"most": 112, "trays": 1, "count": 112, "height": 58, "air": some, "seconds": 11_000}
        got = TW.tell(one, two, PR)
        self.assertEqual(len(got["gain"]), 2)
        self.assertIn("3 piezas van en el aire", got["cost"][0])
        got = TW.tell(two, two, PR)
        self.assertEqual((got["gain"], got["worth"]), ([], False))
        got = TW.tell({**one, "seconds": None}, {**two, "seconds": None}, {"kind": "filament"})
        self.assertTrue(any("se pierden las de encima" in c for c in got["cost"]))


if __name__ == "__main__":
    unittest.main()
