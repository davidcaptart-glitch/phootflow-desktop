"""El lector de piezas de Inventor, con piezas inventadas (`asm_maker`): ningún archivo de terceros."""
import math
import os
import random
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import asm_maker as A
from asm_maker import NONE, P, R, W

from cad_read import asm, bridge, registry, seam, solid
from cad_read.errors import CadError
from forms import engine as FE

SQUARE = [(0, 0), (3, 0), (3, 2), (0, 2)]


def one(faces, mm=10.0) -> bytes:
    a = A.Asm(mm)
    a.body(faces(a))
    return a.data()


def net(a, reverse=False, margin=0.0) -> R:
    """La tapa de `SQUARE` a la altura 1 como B-spline de un solo trozo."""
    x = [(0, 0), (3, 0), (0, 2), (3, 2)]
    if reverse:
        x = [x[0], x[2], x[1], x[3]]
    pts = [float(v) for p in x for v in (*p, 1)]
    return a.put("spline-surface", reverse, W("{"), W("exact_spl_sur"), 22601, 0, W("nubs"), 1, 1, 0, 0, 0, 0, 2, 2,
                 0.0, 1, 1.0, 1, 0.0, 1, 1.0, 1, *pts, margin, W("}"), False, False, False, False)


class Base(unittest.TestCase):
    def fails(self, code, fn, *a):
        with self.assertRaises(CadError) as e:
            fn(*a)
        self.assertEqual(e.exception.code, code, str(e.exception))


class TestReading(Base):
    def test_a_box_in_millimetres(self):
        for mm in (10.0, 1.0):
            s, = asm.solids(one(lambda a: A.prism(a, SQUARE, 1), mm))
            self.assertEqual([len(s[k]) for k in ("faces", "edges", "vertices")], [6, 12, 8])
            self.assertEqual(np.max([v["p"] for v in s["vertices"]], 0).tolist(), [3 * mm, 2 * mm, mm])
            self.assertFalse(any(e["flip"] for e in s["edges"]))

    def test_a_whole_ring_has_no_corner(self):
        s, = asm.solids(one(lambda a: A.rod(a, 1, 4)))
        self.assertEqual([(e["a"], e["b"], e["curve"]["type"]) for e in s["edges"]], [(None, None, "circle")] * 2)
        self.assertEqual(s["vertices"], [])
        self.assertEqual(s["faces"][2]["surface"]["r"], 10)

    def test_the_history_behind_the_shape_is_not_read(self):
        a = A.Asm()
        a.body(A.prism(a, SQUARE, 1))
        good = a.block("Begin-of-ASM-History-Data")
        self.assertEqual(len(asm.solids(A.file(good + b"\xff" * 50))), 1)

    def test_a_loose_sheet_is_not_a_solid(self):
        a = A.Asm()
        a.body(A.prism(a, SQUARE, 1)[:1])
        self.fails("no_solid", asm.solids, a.data())
        a.body(A.prism(a, SQUARE, 1))
        self.assertEqual([len(s["faces"]) for s in asm.solids(a.data())], [6])

    def test_a_missing_face_is_an_error(self):
        self.fails("mismatch", asm.solids, one(lambda a: A.prism(a, SQUARE, 1)[1:]))

    def test_a_spline_and_a_quote_of_it(self):
        def lid(a, quote):
            faces = A.prism(a, SQUARE, 1)
            s = net(a, margin=0.0003)
            if quote:
                s = a.put("spline-surface", False, W("{"), W("ref"), 0, W("}"), False, False, False, False)
            return [faces[0], (s, False, faces[1][2]), *faces[2:]]
        for quote in (False, True):
            s, = asm.solids(one(lambda a: lid(a, quote)))
            top = s["faces"][1]["surface"]
            self.assertEqual((top["type"], top["umults"], top["vmults"]), ("bspline", [2, 2], [2, 2]))
            self.assertEqual(top["poles"], [[[0, 0, 10], [0, 20, 10]], [[30, 0, 10], [30, 20, 10]]])
            self.assertAlmostEqual(s["approx"], 0.003)
            self.assertLess(s["gap"], 1e-9)                         # lo que declara es un tope: aquí no se aparta nada

    def test_what_it_does_not_know_is_said(self):
        def odd(a):
            faces = A.prism(a, SQUARE, 1)
            return [(a.put("rara-surface", P((0, 0, 0))), False, faces[0][2]), *faces[1:]]
        self.fails("unknown", asm.solids, one(odd))

        def leaning(a):
            low, top, side = A.rod(a, 1, 4, 0.5)
            a.rows[side[0]][10:12] = [0.6, 0.8]
            return [low, top, side]
        self.fails("unknown", asm.solids, one(leaning))

    def test_other_files(self):
        self.fails("not_inventor", asm.solids, b"hola" * 500)
        self.fails("no_shape", asm.solids, A.M.old_sldprt({"Contents": b"hola" * 500}))
        self.fails("no_shape", asm.solids, A.file(b"otra cosa" * 90))

    def test_damaged_files_never_break_the_program(self):
        a = A.Asm()
        faces = A.prism(a, SQUARE, 1)
        a.body([faces[0], (net(a), False, faces[1][2]), *faces[2:]])
        good, rnd = a.block(), random.Random(7)
        for n in range(700):
            b = bytearray(good)
            if n % 3:
                for _ in range(rnd.randint(1, 4)):
                    b[rnd.randrange(31, len(b))] = rnd.randrange(256)
            else:
                b = b[:rnd.randrange(31, len(b))]
            try:
                for s in asm.solids(A.file(bytes(b))):
                    seam.sew(s)
            except CadError:
                pass


class TestTouching(Base):
    """Dos trozos que se tocan en una línea."""

    def part(self):
        a = A.Asm()
        one_, two = A.prism(a, SQUARE, 1), A.prism(a, [(3, 2), (5, 2), (5, 3), (3, 3)], 1)
        ends = lambda e: tuple(a.rows[a.rows[a.rows[e][k]][6]][4] for k in (4, 6))
        at = P((3, 2, 0.0)), P((3, 2, 1))
        mine, other = (next(e for f in q for lp in f[2] for e, _ in lp if ends(e) == at) for q in (one_, two))
        two = [(s, flip, [[(mine if e == other else e, way) for e, way in lp] for lp in loops]) for s, flip, loops in two]
        a.body(one_ + two)
        return a, a.uses[int(mine)]

    def test_each_side_gets_its_own_edge(self):
        a, uses = self.part()
        # dando la vuelta: de una cara que recorre la arista al revés a la otra del mismo trozo hay material
        ring = [c for q in (uses[:2], uses[2:]) for c in sorted(q, key=lambda c: not a.rows[c][8])]
        a.around(ring)
        s, = asm.solids(a.data())
        self.assertEqual((len(s["faces"]), len(s["edges"])), (12, 24))
        used = [{i for k in q for lp in s["faces"][k]["loops"] for i, _ in lp} for q in (range(6), range(6, 12))]
        self.assertFalse(used[0] & used[1])

    def test_a_ring_that_does_not_alternate_is_refused(self):
        a, uses = self.part()
        a.around(sorted(uses, key=lambda c: a.rows[c][8]))
        self.fails("mismatch", asm.solids, a.data())


class TestSeam(unittest.TestCase):
    def test_a_line_that_goes_and_comes_back_alone_is_dropped(self):
        self.assertEqual(seam._no_slits([[4, True], [4, False]]), [])
        self.assertEqual(seam._no_slits([[1, True], [4, True], [4, False], [2, True]]), [[1, True], [2, True]])

    def test_the_seam_does_not_run_along_an_edge(self):
        around = np.linspace(-3, 3, 13)
        corner = np.concatenate([around[:7], [0.0], around[7:]])           # un vértice: acaba una arista y empieza otra
        along = np.concatenate([around[:7], np.zeros(9), around[7:]])      # una arista entera a ese ángulo
        self.assertTrue(seam._once(corner, 0.0))
        self.assertFalse(seam._once(along, 0.0))


@unittest.skipUnless(FE.find(), "sin motor de sólidos")
class TestSolid(Base):
    def open(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pieza.ipt")
            with open(p, "wb") as f:
                f.write(data)
            return solid.open_part(p, d)["solids"]

    def test_volumes(self):
        def lid(a, reverse):
            faces = A.prism(a, SQUARE, 1)
            return [faces[0], (net(a, reverse), reverse, faces[1][2]), *faces[2:]]
        for name, faces, vol in (("caja", lambda a: A.prism(a, SQUARE, 1), 6000), ("barra", lambda a: A.rod(a, 1, 4), 4000 * math.pi),
                                 ("ovalada", lambda a: A.rod(a, 1, 4, 0.5), 2000 * math.pi), ("tapa libre", lambda a: lid(a, False), 6000)):
            with self.subTest(name):
                s, = self.open(one(faces))
                self.assertTrue(s["ok"], s)
                self.assertAlmostEqual(s["volume"], vol, delta=1e-3)

    def test_forms_and_the_converter_take_it(self):
        self.assertEqual(registry.state("inventor", registry.READ), registry.ON)
        self.assertTrue(bridge.takes("a.ipt"))
        self.assertIn(".ipt", bridge.extensions())
        self.fails("assembly", bridge.look, None, "a.iam")


if __name__ == "__main__":
    unittest.main()
