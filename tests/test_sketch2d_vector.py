"""sketch2d (5): ida y vuelta con VECTOR sin perder precisión (girado, escalado, en espejo y a 100 m)."""
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import vector_geom as VG  # noqa: E402
import vector_model as VM  # noqa: E402
from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as M  # noqa: E402
from sketch2d import profile as PF  # noqa: E402
from sketch2d import tol  # noqa: E402
from sketch2d import vector_bridge as VB  # noqa: E402


def drawing(o=(0.0, 0.0)):
    ox, oy = o
    sk = M.new_sketch()
    a = M.add_line(sk, (ox, oy), (ox + 40, oy + 5))
    M.add_circle(sk, (ox + 20, oy + 30), 9.5)
    M.add_arc_angles(sk, (ox + 60, oy), 12, 0.3, 2.4)
    M.add_arc_angles(sk, (ox + 90, oy), 7, 2.0, 0.5, ccw=False)
    M.add_ellipse(sk, (ox, oy + 60), (15 * math.cos(0.4), 15 * math.sin(0.4)), 0.4)
    M.add_ellipse(sk, (ox + 50, oy + 60), (10, 3), 0.6, 0.5, 4.0)
    w = math.sqrt(2) / 2
    M.add_bspline(sk, [(ox + 100, oy + 40), (ox + 100, oy + 50), (ox + 90, oy + 50)], 2, weights=[1, w, 1])
    M.add_bspline(sk, [(ox + 110, oy), (ox + 120, oy + 20), (ox + 130, oy - 5), (ox + 140, oy + 10),
                       (ox + 150, oy)], 3)
    p = M.add_point(sk, ox + 5, oy - 5)
    M.add_constraint(sk, "horizontal", [a])
    M.add_dim(sk, "aligned", [a], at=(ox + 20, oy - 10))
    return sk, p


def max_dev(sk1, sk2, eid):
    """Distancia máxima entre la curva eid de los dos croquis, muestreada por la primera."""
    c1, c2 = GE.curve(sk1, M.get(sk1, eid)), GE.curve(sk2, M.get(sk2, eid))
    worst = 0.0
    for i in range(17):
        q = c1.point(c1.t0 + (c1.t1 - c1.t0) * i / 16)
        worst = max(worst, c2.nearest(q)[2])
    a1, b1 = c1.ends()
    a2, b2 = c2.ends()
    if not c1.closed:
        worst = max(worst, math.hypot(a1[0] - a2[0], a1[1] - a2[1]), math.hypot(b1[0] - b2[0], b1[1] - b2[1]))
    return worst


def rot_scale(ang, sx, sy, tx, ty):
    c, s = math.cos(ang), math.sin(ang)
    return VB.mul([c, s, -s, c, tx, ty], [sx, 0, 0, sy, 0, 0])


class RoundTripTest(unittest.TestCase):
    def roundtrip(self, o, parent, origin=(0.0, 0.0)):
        sk, p = drawing(o)
        g = VB.to_vector(sk, origin=origin, parent_matrix=parent)
        back, rep = VB.from_vector(g, parent_matrix=parent)
        self.assertEqual(rep["changed"], [])
        self.assertEqual(rep["converted"], [])
        scale = max(1.0, abs(o[0]), abs(o[1]))
        for e in sk["entities"]:
            if e["type"] == "point":
                continue
            self.assertLessEqual(max_dev(sk, back, e["id"]), 1e-12 * scale * 10, e["type"])
        self.assertEqual(len(back["constraints"]), 1)
        self.assertEqual(len(back["dims"]), 1)
        q = M.xy(back, p)
        self.assertLessEqual(math.hypot(q[0] - o[0] - 5, q[1] - o[1] + 5), 1e-12 * scale * 10)
        self.assertEqual(M.problems(back), [])
        return sk, back

    def test_identity(self):
        sk, back = self.roundtrip((0, 0), None)
        self.assertEqual([e["type"] for e in back["entities"] if e["type"] != "point"],
                         [e["type"] for e in sk["entities"] if e["type"] != "point"])

    def test_rotated_scaled_far(self):
        """En un grupo girado 37° y escalado ×2,5, con el croquis a 100 m del origen."""
        self.roundtrip((100000.0, -100000.0), rot_scale(math.radians(37), 2.5, 2.5, 1234.5, -987.25),
                       origin=(500.0, 300.0))

    def test_mirrored(self):
        self.roundtrip((10.0, 20.0), rot_scale(0.2, -1.0, 1.0, 50, 50))

    def test_non_uniform_scale_turns_circle_into_ellipse(self):
        sk, p = drawing()
        g = VB.to_vector(sk)
        # escalar el grupo en VECTOR (solo su matriz): el croquis vuelve con la geometría escalada exacta
        g["transform"] = [2.0, 0.0, 0.0, 0.5, 0.0, 0.0]
        back, rep = VB.from_vector(g)
        circ = next(e for e in sk["entities"] if e["type"] == "circle")
        b = M.get(back, circ["id"])
        self.assertEqual(b["type"], "ellipse")
        cv = GE.curve(back, b)
        # el círculo (20, 30) r 9,5 en mm → en px y abajo → escalado → en mm: (40, 7,5 + …)
        S = VB.mul(VB.px_to_mm(), VB.mul(g["transform"], VB.mm_to_px()))
        for i in range(12):
            th = i / 12 * 2 * math.pi
            q = VB.ap(S, (20 + 9.5 * math.cos(th), 30 + 9.5 * math.sin(th)))
            self.assertLess(cv.nearest(q)[2], 1e-11)
        arc = next(e for e in sk["entities"] if e["type"] == "arc")
        self.assertEqual(M.get(back, arc["id"])["type"], "ellipse")

    def test_survives_vector_save_and_load(self):
        sk, _ = drawing((3.5, -7.25))
        doc = VM.new_document(800, 600)
        VM.layers(doc).append(VB.to_vector(sk))
        with tempfile.TemporaryDirectory() as d:
            path = VM.save(doc, os.path.join(d, "t.pfvector"))
            doc2 = VM.load(path)
        back, rep = VB.from_vector(VM.layers(doc2)[-1])
        for e in sk["entities"]:
            if e["type"] != "point":
                self.assertLessEqual(max_dev(sk, back, e["id"]), 1e-12)

    def test_vector_draws_it(self):
        """Los nodos son los de VECTOR: su geometría sale por vector_geom y se parece a la exacta."""
        sk, _ = drawing()
        g = VB.to_vector(sk)
        S = VB.px_to_mm()
        for n in g["children"]:
            subs = VG.shape_subs(n)
            self.assertTrue(subs)
            cv_mm = GE.curve(VB.from_vector(VM.group([n]))[0],
                             M.curves(VB.from_vector(VM.group([n]))[0])[0])
            for s in subs:
                for q in s["nodes"]:
                    self.assertLess(cv_mm.nearest(VB.ap(S, q["p"]))[2], 1e-9)

    def test_edited_in_vector_comes_back_from_drawing(self):
        sk = M.new_sketch()
        M.add_arc_angles(sk, (0, 0), 10, 0, 1.5)
        g = VB.to_vector(sk)
        g["children"][0]["subs"][0]["nodes"][0]["p"][0] += 3.0
        back, rep = VB.from_vector(g)
        self.assertEqual(len(rep["changed"]), 1)
        self.assertTrue(M.curves(back))


class StaleTest(unittest.TestCase):
    """La entidad exacta guardada en el nodo deja de valer si cambia lo que se ve (no la matriz)."""

    def setUp(self):
        self.sk = M.new_sketch()
        self.c = M.add_circle(self.sk, (20, 10), 8)
        self.arc = M.add_arc_angles(self.sk, (60, 10), 10, 0.2, 2.0)
        self.g = VB.to_vector(self.sk)

    def node(self, i):
        return self.g["children"][i]

    def test_move_rotate_uniform_scale_keep_entity(self):
        for T in ([1, 0, 0, 1, 40, -12], rot_scale(0.7, 1.0, 1.0, 5, 5), rot_scale(-1.1, 3.0, 3.0, 0, 0)):
            with self.subTest(T=T):
                self.node(0)["transform"] = list(T)
                self.node(1)["transform"] = list(T)
                back, rep = VB.from_vector(self.g)
                self.assertEqual(rep["stale"], [])
                self.assertEqual(sorted(M.get(back, i)["type"] for i in (self.c, self.arc)), ["arc", "circle"])
                r = M.get(back, self.c)["r"]
                self.assertAlmostEqual(r, 8 * math.hypot(T[0], T[1]), places=12)

    def test_non_uniform_scale_turns_arc_into_elliptic_arc(self):
        self.node(1)["transform"] = [1.0, 0.0, 0.0, 2.0, 0.0, 0.0]
        back, rep = VB.from_vector(self.g)
        self.assertEqual(rep["stale"], [])
        e = M.get(back, self.arc)
        self.assertEqual(e["type"], "ellipse")
        self.assertLess(e["t1"] - e["t0"], 2 * math.pi - 0.1)          # sigue siendo un trozo

    def test_edited_nodes_proposal_and_accept(self):
        """Mover un nodo de la Bézier (o simplificar, o Buscatrazos: cambian los subtrazados) caduca la entidad."""
        import vector_geom as VGm
        n = self.node(0)
        n.clear()
        n.update(VM.path(VGm.ellipse_subs(20 * tol.PX_PER_MM, -10 * tol.PX_PER_MM, 8 * tol.PX_PER_MM,
                                          8 * tol.PX_PER_MM)))
        n["sketch"] = VB.to_vector(self.sk)["children"][0]["sketch"]
        n["subs"][0]["nodes"][0]["p"][0] += 2 * tol.PX_PER_MM          # 2 mm a la derecha
        back, rep = VB.from_vector(self.g)
        self.assertEqual(len(rep["stale"]), 1)
        st = rep["stale"][0]
        self.assertEqual(st["kind"], "circle")
        self.assertGreater(st["error"], 0.5)
        self.assertLess(st["error"], 2.5)
        self.assertIn("cambió en VECTOR", st["message"])
        self.assertNotIn(self.c, [e["id"] for e in back["entities"]])   # manda lo que se ve
        fixed, frep = VB.accept_stale(back, st)
        self.assertEqual(M.get(fixed, self.c)["type"], "circle")
        self.assertFalse(any(e["type"] == "bspline" for e in fixed["entities"]))   # lo del dibujo, fuera
        self.assertEqual(M.problems(fixed), [])

    def test_type_changed_in_vector(self):
        """Convertir la línea en trazado en VECTOR (otro tipo de nodo) también la caduca."""
        sk = M.new_sketch()
        M.add_line(sk, (0, 0), (10, 0))
        g = VB.to_vector(sk)
        ln = g["children"][0]
        data = ln["sketch"]
        g["children"][0] = VM.path(VG.shape_subs(ln))
        g["children"][0]["sketch"] = data
        back, rep = VB.from_vector(g)
        self.assertEqual(len(rep["stale"]), 1)
        self.assertLess(rep["stale"][0]["error"], 1e-9)               # lo mismo: se puede aceptar sin perder nada

    def test_copy_undo_reopen(self):
        import copy as _copy
        dup = _copy.deepcopy(self.node(0))
        dup["transform"] = [1, 0, 0, 1, 100, 0]
        self.g["children"].append(dup)                               # copiar = otro nodo con el mismo dato
        before = _copy.deepcopy(self.g)
        back, rep = VB.from_vector(self.g)
        circles = [e for e in back["entities"] if e["type"] == "circle"]
        self.assertEqual(len(circles), 2)
        self.assertEqual(len({c["id"] for c in circles}), 2)
        self.assertEqual(len({c["c"] for c in circles}), 2)          # cada uno su centro
        self.node(0)["subs"] = [{"nodes": [], "closed": False}]       # una edición…
        self.g = before                                              # …deshecha (el historial guarda los dicts)
        self.assertEqual(VB.from_vector(self.g)[1]["stale"], [])
        doc = VM.new_document(800, 600)
        VM.layers(doc).append(self.g)
        with tempfile.TemporaryDirectory() as d:
            doc2 = VM.load(VM.save(doc, os.path.join(d, "r.pfvector")))
        back2, rep2 = VB.from_vector(VM.layers(doc2)[-1])
        self.assertEqual(rep2["stale"], [])
        self.assertEqual(len(rep2["exact"]), 3)


class HandDrawnTest(unittest.TestCase):
    def test_shapes(self):
        g = VM.group([VM.rect(0, 0, 3.7795275590551185 * 40, 3.7795275590551185 * 20, rx=3.7795275590551185 * 4),
                      VM.ellipse(400, 400, 30, 30), VM.ellipse(600, 400, 30, 12),
                      VM.polygon(800, 400, 40, sides=5), VM.line(0, 500, 100, 520)])
        back, rep = VB.from_vector(g)
        types = sorted(e["type"] for e in back["entities"] if e["type"] != "point")
        self.assertEqual(types.count("arc"), 4)
        self.assertEqual(types.count("circle"), 1)
        self.assertEqual(types.count("ellipse"), 1)
        self.assertEqual(types.count("line"), 4 + 5 + 1)
        # el rectángulo redondeado de 40×20 mm con r = 4 es un contorno cerrado con su área exacta
        p = PF.profiles(back)
        areas = sorted(abs(L.area) for L in p.loops)
        self.assertTrue(any(abs(a - (800 - 4 * (16 - 4 * math.pi))) < 1e-9 for a in areas), areas)

    def test_path_bezier_exact_and_circle_suggestion(self):
        subs = [{"nodes": [VM.corner(0, 0), VM.corner(100, 0),
                           {"p": [200, 0], "i": [200, 0], "o": [230, 40]},
                           {"p": [300, 100], "i": [260, 100], "o": [300, 100]}], "closed": False}]
        g = VM.group([VM.path(subs), VM.path(VG.ellipse_subs(500, 500, 80, 80))])
        back, rep = VB.from_vector(g)
        lines = [e for e in back["entities"] if e["type"] == "line"]
        splines = [e for e in back["entities"] if e["type"] == "bspline"]
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(splines), 2)
        # la B-spline es la misma Bézier
        bs = GE.curve(back, splines[0])
        P = [VB.ap(VB.px_to_mm(), q) for q in ((200, 0), (230, 40), (260, 100), (300, 100))]
        for t in (0.0, 0.3, 0.7, 1.0):
            mt = 1 - t
            x = mt ** 3 * P[0][0] + 3 * mt * mt * t * P[1][0] + 3 * mt * t * t * P[2][0] + t ** 3 * P[3][0]
            y = mt ** 3 * P[0][1] + 3 * mt * mt * t * P[1][1] + 3 * mt * t * t * P[2][1] + t ** 3 * P[3][1]
            q = bs.point(bs.t0 + (bs.t1 - bs.t0) * t)
            self.assertAlmostEqual(q[0], x, places=12)
            self.assertAlmostEqual(q[1], y, places=12)
        # el círculo de 4 Bézier se propone, no se convierte; su error es el de la Bézier (≈ 0,027 % del radio)
        self.assertEqual(len(rep["suggestions"]), 1)
        sug = rep["suggestions"][0]
        r_mm = 80 / tol.PX_PER_MM
        self.assertAlmostEqual(sug["r"], r_mm, delta=r_mm * 1e-3)
        self.assertLess(sug["error"], r_mm * 5e-4)

    def test_text_and_images_are_skipped(self):
        g = VM.group([VM.rect(0, 0, 10, 10)])
        g["children"].append({"id": "x", "type": "image", "x": 0, "y": 0, "w": 5, "h": 5, "transform": VB.IDENT})
        back, rep = VB.from_vector(g)
        self.assertEqual(rep["skipped"], ["x"])


if __name__ == "__main__":
    unittest.main()
