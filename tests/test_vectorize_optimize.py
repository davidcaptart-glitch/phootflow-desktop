"""Optimizador de trazados del vectorizado (ai_core/vectorize/optimize.py): lectura, escritura compacta sin
deriva, simplificación dentro de la tolerancia, esquinas, y lo que recibe Graphics."""
import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ai_core.vectorize import engine as EN  # noqa: E402
from ai_core.vectorize import optimize as O  # noqa: E402
import importlib  # noqa: E402

S = importlib.import_module("ai_core.vectorize.sanitize")  # el paquete reexporta la función con ese nombre


def dense(subs, per=400):
    """Puntos densos de todos los subtrazados (para comparar formas; `per` por segmento, para que una curva larga
    del resultado no deje huecos)."""
    out = []
    for s in subs:
        q = s["start"]
        segs = list(s["segs"]) + ([("L", s["start"])] if s["closed"] else [])
        for seg in segs:
            if seg[0] == "L":
                t = np.linspace(0, 1, per)[:, None]
                out.append((1 - t) * np.asarray(q) + t * np.asarray(seg[1]))
            else:
                out.append(O._bez(q, seg[1], seg[2], seg[3], per))
            q = seg[-1]
    return np.concatenate(out)


def hausdorff(a, b):
    d = ((a[:, None, :] - b[None, :, :]) ** 2).sum(-1)
    return math.sqrt(max(d.min(1).max(), d.min(0).max()))


def circle_d(cx=100, cy=100, r=60, n=40):
    """Círculo hecho de n cúbicas cortas (como las que da el Clásico)."""
    k = 4 / 3 * math.tan(math.pi / (2 * n))
    pts = [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
    out = [f"M {pts[0][0]:.3f} {pts[0][1]:.3f}"]
    for i in range(n):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
        c1 = (pts[i][0] - k * r * math.sin(a0), pts[i][1] + k * r * math.cos(a0))
        c2 = (pts[i + 1][0] + k * r * math.sin(a1), pts[i + 1][1] - k * r * math.cos(a1))
        out.append(f"C {c1[0]:.3f} {c1[1]:.3f} {c2[0]:.3f} {c2[1]:.3f} {pts[i + 1][0]:.3f} {pts[i + 1][1]:.3f}")
    return " ".join(out) + " Z"


class TestParse(unittest.TestCase):
    def test_commands(self):
        subs = O.parse("M10 10 h10 v10 H10 Z m40 0 l5 0 q5 0 5 5 t-5 5 s-5-5-5-5 c0-1 1-2 2-2z")
        self.assertEqual(len(subs), 2)
        a, b = subs
        self.assertEqual([s[1] for s in a["segs"]], [(20, 10), (20, 20), (10, 20)])
        self.assertTrue(a["closed"])
        self.assertEqual(b["start"], (50, 10))            # m relativo al punto de inicio tras Z
        self.assertEqual(b["segs"][1][-1], (60, 15))      # q pasa a cúbica con su final
        self.assertEqual([s[0] for s in b["segs"]], ["L", "C", "C", "C", "C"])

    def test_refuses(self):
        self.assertIsNone(O.parse("M0 0 A5 5 0 0 1 10 10"))   # arcos: no se tocan
        self.assertIsNone(O.parse("10 10 L 5 5"))
        self.assertIsNone(O.parse("M0 0 L 5"))


class TestWrite(unittest.TestCase):
    def test_compact_round_trip(self):
        subs = O.parse(circle_d())
        d = O.to_d(subs, 2)
        self.assertNotIn("C ", d)
        self.assertTrue(d.startswith("M"))
        back = O.parse(d)
        self.assertLess(hausdorff(dense(subs, 12), dense(back, 12)), 0.01)
        self.assertLess(len(d), len(circle_d()) * 0.7)

    def test_no_drift(self):
        # 2000 pasos de 0,333: en relativo, redondear cada paso por separado se iría ~0,3 px al final
        d = "M 0 0 " + " ".join(f"L {i * 0.333:.3f} {(i % 2) * 0.333:.3f}" for i in range(1, 2001))
        back = O.parse(O.to_d(O.parse(d), 1))
        end = back[0]["segs"][-1][1]
        self.assertAlmostEqual(end[0], 666.0, delta=0.051)

    def test_absolute_for_graphics(self):
        import graphics_engine as G
        compact = O.to_d(O.parse(circle_d(n=12)), 1)
        absd = O.to_abs(compact)
        self.assertTrue(absd.startswith("M ") and " C " in absd)
        subs = G.d_to_nodes(absd)
        self.assertEqual(len(subs), 1)
        self.assertTrue(subs[0]["closed"])
        self.assertEqual(len(subs[0]["nodes"]), 12)


class TestSimplify(unittest.TestCase):
    def test_circle_fewer_curves_within_tolerance(self):
        subs = O.parse(circle_d(n=40))
        for tol in (0.05, 0.3):
            out = O.simplify(subs, tol)
            self.assertLess(len(out[0]["segs"]), 10)
            r = np.hypot(*(dense(out) - 100).T)            # distancia exacta al círculo, sin muestreo
            self.assertLess(np.abs(r - 60).max(), tol)
            self.assertTrue(out[0]["closed"])

    def test_corners_and_lines(self):
        d = "M 0 0 L 50 0.05 L 100 0 L 100 50 L 100 100 L 0 100 L 0 0 Z"
        out = O.simplify(O.parse(d), 0.2)[0]
        self.assertEqual([s[1] for s in out["segs"]], [(100, 0), (100, 100), (0, 100)])  # la Z cierra
        line = "M 0 0 C 10 0.01 20 -0.01 30 0"   # una curva que es una recta
        self.assertEqual(O.simplify(O.parse(line), 0.2)[0]["segs"], [("L", (30, 0))])

    def test_zero_tolerance_is_identity(self):
        subs = O.parse(circle_d(n=8))
        self.assertIs(O.simplify(subs, 0), subs)


class TestSanitize(unittest.TestCase):
    SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
           f'<path fill="#FF0000" fill-rule="evenodd" d="{circle_d(n=40)}"/>'
           '<path fill="#00FF00" d="M 0 0 A 10 10 0 0 1 20 20 Z"/></svg>')

    def test_optimized_paths(self):
        plain = S.sanitize(self.SVG)
        opt = S.sanitize(self.SVG, simplify=1.0)        # 1 ‰ de 200 = 0,2 px
        self.assertNotIn("nodes_in", plain.stats)
        self.assertLess(opt.stats["nodes"], opt.stats["nodes_in"])
        self.assertLess(opt.stats["bytes"], plain.stats["bytes"] * 0.6)
        self.assertIn("A 10 10", opt.svg)                # con arcos, el trazado queda como venía
        self.assertEqual(opt.stats["paths"], 2)

    def test_graphics_vector_gets_absolute(self):
        res = S.sanitize(self.SVG.replace('<path fill="#00FF00" d="M 0 0 A 10 10 0 0 1 20 20 Z"/>', ""),
                         simplify=1.0)
        vec = EN.svg_to_graphics_vector(res.svg)
        self.assertTrue(vec["paths"][0]["d"].startswith("M ") and " C " in vec["paths"][0]["d"])


if __name__ == "__main__":
    unittest.main()
