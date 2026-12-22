"""G3 · imán común (`snap_core`): Graphics (`G.snap`, también Flow) y Vector (`vector_snap.snap_delta`, cajas) dan
exactamente lo mismo que antes de unificarlos. Las funciones de referencia son copias literales del código viejo."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import graphics_engine as G  # noqa: E402
import vector_snap as VSN  # noqa: E402


# ------------------------------------------------------------------ copias del código de antes (22/12/2026)
def old_g_snap(box, xs, ys, tol):
    x0, y0, x1, y1 = box
    best = [None, None]
    for vals, cands, k in (((x0, (x0 + x1) / 2, x1), xs, 0), ((y0, (y0 + y1) / 2, y1), ys, 1)):
        for v in vals:
            for c in cands:
                dist = abs(c - v)
                if dist <= tol and (best[k] is None or dist < abs(best[k][0])):
                    best[k] = (c - v, c)
    dx = best[0][0] if best[0] else 0.0
    dy = best[1][0] if best[1] else 0.0
    gx = [best[0][1]] if best[0] else []
    gy = [best[1][1]] if best[1] else []
    return dx, dy, gx, gy


def _old_nearest(vals, v, tol):
    best = None
    for c in vals:
        d = abs(c - v)
        if d <= tol and (best is None or d < abs(best - v)):
            best = c
    return best


def old_v_snap_delta(t, box, dx, dy, tol, grab=None):
    import numpy as np
    if grab is not None and len(t.pts):
        gx, gy = grab[0] + dx, grab[1] + dy
        d = np.hypot(t.pts[:, 0] - gx, t.pts[:, 1] - gy)
        k = int(np.argmin(d))
        if d[k] <= tol:
            px, py = float(t.pts[k, 0]), float(t.pts[k, 1])
            return px - grab[0], py - grab[1], [], (px, py)
    if box is None:
        return dx, dy, [], None
    lines, out = [], []
    for axis, d, lo, hi, vals in (("x", dx, box[0], box[2], t.xs + VSN._box_vals(t, 0)),
                                  ("y", dy, box[1], box[3], t.ys + VSN._box_vals(t, 1))):
        best = None
        for m in (lo + d, (lo + hi) / 2 + d, hi + d):
            c = _old_nearest(vals, m, tol)
            if c is not None and (best is None or abs(c - m) < abs(best[0])):
                best = (c - m, c)
        if best:
            d += best[0]
            lines.append((axis, best[1]))
        elif t.grid > 0:
            d += round((lo + d) / t.grid) * t.grid - (lo + d)
        out.append(d)
    return out[0], out[1], lines, None


def old_v_snap_point(t, x, y, tol, exclude_keys=frozenset()):
    import numpy as np
    if len(t.pts):
        d = np.hypot(t.pts[:, 0] - x, t.pts[:, 1] - y)
        order = np.argsort(d)
        for k in order[:16]:
            if d[k] > tol:
                break
            if t.keys[k] is not None and t.keys[k] in exclude_keys:
                continue
            px, py = float(t.pts[k, 0]), float(t.pts[k, 1])
            return px, py, [], (px, py)
    lines = []
    out = []
    for axis, v, vals in (("x", x, t.xs), ("y", y, t.ys)):
        c = _old_nearest(vals, v, tol)
        if c is not None:
            lines.append((axis, c))
            out.append(c)
        elif t.grid > 0:
            out.append(round(v / t.grid) * t.grid)
        else:
            out.append(v)
    return out[0], out[1], lines, None


def old_v_snap_value(t, axis, v, tol):
    vals = [c for c in (t.xs if axis == "x" else t.ys)] + VSN._box_vals(t, 0 if axis == "x" else 1)
    c = _old_nearest(vals, v, tol)
    if c is not None:
        return c
    return round(v / t.grid) * t.grid if t.grid > 0 else v


def _lines(rng, n, span=400.0, step=None):
    """Líneas con empates a propósito (valores redondos repetidos) y números sueltos."""
    out = [round(rng.uniform(-span, span) / step) * step if step else rng.uniform(-span, span) for _ in range(n)]
    return out + out[: n // 4]


class NoRegresion(unittest.TestCase):
    CASES = 4000

    def test_graphics_and_flow_snap(self):
        rng = random.Random(7)
        for i in range(self.CASES):
            step = (None, 1.0, 5.0, 0.5)[i % 4]
            xs, ys = _lines(rng, rng.randint(0, 30), step=step), _lines(rng, rng.randint(0, 30), step=step)
            x0, y0 = rng.uniform(-300, 300), rng.uniform(-300, 300)
            if step:
                x0, y0 = round(x0 / step) * step, round(y0 / step) * step
            box = (x0, y0, x0 + rng.choice((0.0, 10.0, rng.uniform(1, 200))), y0 + rng.uniform(0, 200))
            tol = rng.choice((0.0, 1.0, 6.0, 12.5))
            self.assertEqual(G.snap(box, xs, ys, tol), old_g_snap(box, xs, ys, tol), (box, xs, ys, tol))

    def _targets(self, rng, i):
        import numpy as np
        step = (None, 1.0, 5.0)[i % 3]
        t = VSN.Targets()
        t.xs, t.ys = _lines(rng, rng.randint(0, 20), step=step), _lines(rng, rng.randint(0, 20), step=step)
        n = rng.randint(0, 25)
        pts = [(rng.uniform(-300, 300), rng.uniform(-300, 300)) for _ in range(n)]
        if step:
            pts = [(round(x / step) * step, round(y / step) * step) for x, y in pts]
        t.pts = np.asarray(pts, float) if pts else np.zeros((0, 2))
        t.keys = [(("n", k, 0) if rng.random() < 0.5 else None) for k in range(n)]
        t.grid = rng.choice((0.0, 0.0, 10.0, 7.5))
        return t

    def test_vector_snap_delta_point_value(self):
        rng = random.Random(11)
        for i in range(self.CASES):
            t = self._targets(rng, i)
            x0, y0 = rng.uniform(-300, 300), rng.uniform(-300, 300)
            box = None if i % 17 == 0 else (x0, y0, x0 + rng.uniform(0, 150), y0 + rng.uniform(0, 150))
            dx, dy = rng.uniform(-20, 20), rng.uniform(-20, 20)
            grab = (x0, y0) if i % 3 == 0 else None
            tol = rng.choice((0.0, 2.0, 6.0, 15.0))
            self.assertEqual(VSN.snap_delta(t, box, dx, dy, tol, grab), old_v_snap_delta(t, box, dx, dy, tol, grab))
            x, y = rng.uniform(-300, 300), rng.uniform(-300, 300)
            ex = frozenset(k for k in t.keys if k and rng.random() < 0.3)
            self.assertEqual(VSN.snap_point(t, x, y, tol, ex), old_v_snap_point(t, x, y, tol, ex))
            ax = rng.choice("xy")
            self.assertEqual(VSN.snap_value(t, ax, x, tol), old_v_snap_value(t, ax, x, tol))


if __name__ == "__main__":
    unittest.main()
