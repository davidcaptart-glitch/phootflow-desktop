"""SCULPT · los pinceles: qué mueven, qué no, simetría, máscara y deshacer."""
import os
import sys
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sculpt import brush as B
from sculpt import doc as D
from sculpt import mesh as M
from tests.sculpt_drawing import circle


def disc(detail=2.0, **kw):
    """Un disco de 100 mm hecho cojín, sin simetría puesta."""
    doc = D.new_doc("disco")
    doc["detail"] = detail
    doc["parts"] = [{"id": "p1", "name": "Disco", "rings": [np.array(circle(50))], "recipe": {"thickness": 40, "inflate": 1.0, "back": 1.0}, **kw}]
    m = D.Model(D.normalize(doc))
    m.mesh("p1")
    return m


class TestPinceles(unittest.TestCase):
    def setUp(self):
        self.m = disc()
        self.s = B.Sculptor(self.m, "p1")
        self.start = self.s.pos.copy()
        self.hit = self.s.pick((10, 5, 200), (0, 0, -1))

    def run_(self, brush, to=None, sym=None):
        st = self.s.stroke(brush, self.hit["point"], self.hit["normal"], sym)
        if to is not None:
            st.move(np.asarray(self.hit["point"]) + to)
        return st.end()

    def fresh(self):
        """Las normales y las cajas llevadas a trozos dan lo mismo que hechas de nuevo."""
        np.testing.assert_allclose(self.s.nrm, M.normals(self.s.pos, self.s.s.tri), atol=2e-5)
        for b in (self.s.s.points, self.s.s.faces):
            b.fresh()
            c = b.corners(b.idx).reshape(len(b.idx), -1, 3)
            np.testing.assert_allclose(b.lo, c.min(axis=1), atol=1e-4)
            np.testing.assert_allclose(b.hi, c.max(axis=1), atol=1e-4)

    def test_apuntar(self):
        self.assertAlmostEqual(self.hit["point"][0], 10, places=6)
        self.assertGreater(self.hit["point"][2], 15)
        self.assertGreater(self.hit["normal"][2], 0.9)
        self.assertIsNone(self.s.pick((200, 0, 200), (0, 0, -1)))
        back = self.s.pick((10, 5, -200), (0, 0, 1))
        self.assertLess(back["point"][2], 0)

    def test_inflar_y_hundir(self):
        v = M.volume(self.start, self.s.s.tri)
        self.run_(B.Brush("inflate", 12, 1.0), (15, 0, 0))
        self.assertGreater(M.volume(self.s.pos, self.s.s.tri), v)
        far = np.linalg.norm(self.start - np.asarray(self.hit["point"]), axis=1) > 32
        self.assertTrue(np.array_equal(self.s.pos[far], self.start[far]))
        self.assertTrue(M.closed(self.s.s.tri))
        self.fresh()
        self.s.pos[:] = self.start
        self.s.moved(np.arange(len(self.start)))
        self.run_(B.Brush("inflate", 12, 1.0, invert=True))
        self.assertLess(M.volume(self.s.pos, self.s.s.tri), v)

    def test_inflar_el_pecho_no_mueve_la_espalda(self):
        thin = disc()
        thin.change("p1", thickness=4)
        s = B.Sculptor(thin, "p1")
        a = s.pos.copy()
        h = s.pick((0, 0, 99), (0, 0, -1))
        s.stroke(B.Brush("inflate", 15, 1.0), h["point"], h["normal"]).end()
        behind = a[:, 2] < -0.5
        self.assertTrue(np.array_equal(s.pos[behind], a[behind]))
        self.assertFalse(np.array_equal(s.pos, a))

    def test_suavizar_quita_el_ruido(self):
        ids, _d = self.s.near(np.float32(self.hit["point"]), 20)
        rng = np.random.default_rng(1)
        self.s.pos[ids, 2] += rng.normal(0, 0.4, len(ids))
        self.s.moved(ids)
        core, _d = self.s.near(np.float32(self.hit["point"]), 8)

        def rough():
            return float(np.linalg.norm(self.s.mean(core) - self.s.pos[core], axis=1).mean())
        a = rough()
        for _ in range(6):
            self.run_(B.Brush("smooth", 16, 1.0))
        self.assertLess(rough(), 0.4 * a)
        self.fresh()

    def test_arrastrar_va_y_vuelve(self):
        st = self.s.stroke(B.Brush("grab", 20), self.hit["point"], self.hit["normal"])
        p = np.asarray(self.hit["point"])
        st.move(p + (0, 12, 6))
        i = int(np.argmin(np.linalg.norm(self.start - p, axis=1)))
        np.testing.assert_allclose(self.s.pos[i] - self.start[i], (0, 12, 6), atol=0.4)
        self.fresh()
        st.move(p)
        np.testing.assert_allclose(self.s.pos, self.start, atol=1e-5)

    def test_pellizcar_junta_y_abre(self):
        ids, _d = self.s.near(np.float32(self.hit["point"]), 7)

        def spread():
            q = self.s.pos[ids] - self.hit["point"]
            return float(np.linalg.norm(q, axis=1).mean())
        a = spread()
        step = self.run_(B.Brush("pinch", 14, 1.0))
        self.assertLess(spread(), a)
        self.assertEqual(step["name"], "Pellizcar")
        self.s.pos[:] = self.start
        self.run_(B.Brush("pinch", 14, 1.0, invert=True))
        self.assertGreater(spread(), a)

    def bump(self, at, r=6.0, h=3.0):
        """Un bulto en la superficie, para ver qué hace cada pincel con él."""
        d = np.linalg.norm(self.s.pos - np.asarray(at), axis=1)
        ids = np.nonzero(d < r)[0]
        self.s.pos[ids, 2] += h * (1 - d[ids] / r)
        self.s.moved(ids)
        return ids

    def test_dibujar_y_arcilla_ponen_y_quitan(self):
        v = M.volume(self.start, self.s.s.tri)
        for kind in ("draw", "clay"):
            for inv in (False, True):
                self.s.pos[:] = self.start
                self.s.moved(np.arange(len(self.start)))
                step = self.run_(B.Brush(kind, 12, 1.0, invert=inv), (15, 0, 0))
                w = M.volume(self.s.pos, self.s.s.tri)
                (self.assertLess if inv else self.assertGreater)(w, v, (kind, inv))
                self.assertEqual(step["name"], B.KINDS[kind])
                self.fresh()

    def test_dibujar_empuja_todo_hacia_el_mismo_lado(self):
        self.run_(B.Brush("draw", 14, 1.0))
        d = self.s.pos - self.start
        d = d[np.linalg.norm(d, axis=1) > 1e-3]
        d /= np.linalg.norm(d, axis=1)[:, None]
        self.assertGreater((d @ d[0]).min(), 0.9999)

    def test_la_arcilla_rellena_antes_lo_hundido(self):
        p = np.asarray(self.hit["point"])
        hole = self.bump(p, 5, -2.5)
        core = hole[np.linalg.norm(self.s.pos[hole, :2] - p[:2], axis=1) < 2]
        ids, d = self.s.near(np.float32(p), 9)
        ring = ids[(d > 6) & (self.s.pos[ids, 2] > 0)]
        a = self.s.pos.copy()
        for _ in range(3):
            self.run_(B.Brush("clay", 12, 0.6, "flat"))
        up = (self.s.pos - a)[:, 2]
        self.assertGreater(up[core].mean(), 1.5 * up[ring].mean())
        self.assertGreater(up[ring].mean(), 0)

    def test_aplanar_deja_la_zona_plana_y_al_reves_la_marca(self):
        self.bump(self.hit["point"])
        self.hit = self.s.pick((10, 5, 200), (0, 0, -1))
        ids, _d = self.s.near(np.float32(self.hit["point"]), 7)

        def rough():
            q = self.s.pos[ids] - self.s.pos[ids].mean(axis=0)
            return float(np.linalg.svd(q, compute_uv=False)[2])
        a = rough()
        self.run_(B.Brush("flatten", 14, 0.5, invert=True))
        self.assertGreater(rough(), a)
        for _ in range(12):
            self.run_(B.Brush("flatten", 14, 1.0))
        self.assertLess(rough(), 0.3 * a)
        self.fresh()

    def test_recortar_plano_solo_quita_y_no_baja_mas(self):
        self.bump(self.hit["point"])
        self.hit = self.s.pick((10, 5, 200), (0, 0, -1))
        a, v = self.s.pos.copy(), M.volume(self.s.pos, self.s.s.tri)
        st = self.s.stroke(B.Brush("plane_cut", 12, 1.0, "flat"), self.hit["point"], self.hit["normal"])
        (at, n), = st.cut
        for x in (6, -6, 6, -6, 0):
            st.move(np.asarray(self.hit["point"]) + (x, 0, 0))
        st.end()
        self.assertLess(M.volume(self.s.pos, self.s.s.tri), v)
        self.assertLess(((self.s.pos - a) @ n).max(), 1e-5)                    # nada sube
        moved = np.linalg.norm(self.s.pos - a, axis=1) > 1e-6
        self.assertGreater(moved.sum(), 20)
        self.assertGreater(((self.s.pos[moved] - at) @ n).min(), -1e-3)        # y nada pasa del plano
        ids, d = self.s.near(np.float32(self.hit["point"]), 6)
        ids = ids[self.s.pos[ids, 2] > 0]
        self.assertLess(((self.s.pos[ids] - at) @ n).max(), 0.05)              # el centro, plano
        self.fresh()

    def test_los_nuevos_respetan_mascara_simetria_y_deshacer(self):
        s = self.s
        s.m["mask"][s.pos[:, 1] > 5] = 1.0
        for kind in ("clay", "draw", "flatten", "plane_cut"):
            s.pos[:] = self.start
            s.moved(np.arange(len(self.start)))
            h = B.History(self.m)
            h.push(self.run_(B.Brush(kind, 14, 1.0), (4, 0, 0), sym=0.0))
            d = s.pos - self.start
            self.assertFalse(d[self.start[:, 1] > 5].any(), kind)
            left, right = d[self.start[:, 0] < 0], d[self.start[:, 0] > 0]
            self.assertTrue(right.any() and left.any(), kind)
            self.assertAlmostEqual(abs(left).sum() / abs(right).sum(), 1.0, delta=0.05, msg=kind)
            h.undo()
            np.testing.assert_allclose(s.pos, self.start, atol=1e-6)
            self.fresh()

    def test_simetria(self):
        m = disc(mirror=0.0)
        for kind in ("inflate", "smooth", "grab", "pinch"):
            s = B.Sculptor(m, "p1")
            for x in (22, 3):                             # lejos del eje y pisándose
                h = s.pick((x, 5, 99), (0, 0, -1))
                st = s.stroke(B.Brush(kind, 12, 1.0), h["point"], h["normal"], symmetry=0.0)
                st.move(np.asarray(h["point"]) + (4, 6, 2))
                st.end()
            import cv2
            q = np.float32(s.pos)
            flip = q * np.float32([-1, 1, 1])
            _i, d2 = cv2.flann.Index(q, {"algorithm": 4}).knnSearch(flip, 1, params={})
            self.assertLess(float(np.sqrt(d2.max())), 0.02, kind)

    def test_en_el_eje_no_cuenta_doble(self):
        got = []
        for sym in (None, 0.0):
            m = disc()
            s = B.Sculptor(m, "p1")
            a = s.pos.copy()
            h = s.pick((0, 0, 99), (0, 0, -1))
            s.stroke(B.Brush("inflate", 12, 1.0), (0, 0, h["point"][2]), (0, 0, 1), sym).end()
            got.append(float(np.linalg.norm(s.pos - a, axis=1).max()))
        self.assertAlmostEqual(got[0], got[1], places=4)

    def test_mascara(self):
        self.run_(B.Brush("mask", 15, 1.0, falloff="flat"), (0, 5, 0))
        for _ in range(4):
            self.run_(B.Brush("mask", 15, 1.0, falloff="flat"))
        full = self.s.m["mask"] >= 1
        self.assertGreater(full.sum(), 50)
        self.assertTrue(np.array_equal(self.s.pos, self.start))
        for k in ("inflate", "smooth", "grab", "pinch"):
            self.run_(B.Brush(k, 30, 1.0), (3, 3, 3))
        self.assertTrue(np.array_equal(self.s.pos[full], self.start[full]))
        self.assertFalse(np.array_equal(self.s.pos, self.start))

    def test_el_trazo_no_depende_de_como_llegue_el_raton(self):
        out = []
        for n in (1, 7):
            m = disc()
            s = B.Sculptor(m, "p1")
            st = s.stroke(B.Brush("inflate", 10, 0.6), self.hit["point"], (0, 0, 1))
            for i in range(1, n + 1):
                st.move(np.asarray(self.hit["point"]) + np.array([-24.0, 0, 0]) * i / n, (0, 0, 1))
            out.append(s.pos.copy())
        np.testing.assert_allclose(out[0], out[1], atol=2e-3)

    def test_pinceles_que_no_existen(self):
        with self.assertRaises(ValueError):
            B.Brush("escoba")
        self.assertIsNone(self.s.stroke(B.Brush("inflate", 5), (500, 0, 0)).end())


class TestDeshacer(unittest.TestCase):
    def test_solo_lo_tocado_y_exacto(self):
        m = disc(1.0)
        hist, s = B.History(m), B.Sculptor(m, "p1")
        states = [(s.pos.copy(), s.m["mask"].copy())]
        for i, kind in enumerate(["inflate", "mask", "smooth", "grab", "pinch"]):
            h = s.pick((8 * i - 16, 5, 99), (0, 0, -1))
            st = s.stroke(B.Brush(kind, 8, 0.8), h["point"], h["normal"])
            st.move(np.asarray(h["point"]) + (3, 3, 1))
            step = st.end()
            self.assertLess(len(step["ids"]), 0.2 * len(s.pos))
            self.assertLess(step["bytes"], 0.3 * s.pos.nbytes)
            hist.push(step)
            states.append((s.pos.copy(), s.m["mask"].copy()))
        for want in reversed(states[:-1]):
            self.assertIsNotNone(hist.undo())
            np.testing.assert_array_equal(s.pos, want[0])
            np.testing.assert_array_equal(s.m["mask"], want[1])
        self.assertIsNone(hist.undo())
        self.assertFalse(m.sculpted(m.mesh("p1")))
        np.testing.assert_allclose(s.nrm, M.normals(s.pos, s.s.tri), atol=2e-5)
        for want in states[1:]:
            hist.redo()
            np.testing.assert_array_equal(s.pos, want[0])
        self.assertIsNone(hist.redo())

    def test_con_partes_apoyadas_y_cambios_de_receta(self):
        """Ojo sobre la cara: esculpir el ojo, luego la cara, luego cambiar el grosor; y todo atrás."""
        doc = D.new_doc("cara")
        doc["detail"] = 2.0
        doc["parts"] = [{"id": "p1", "name": "Cara", "rings": [np.array(circle(50))], "recipe": {"thickness": 40}},
                        {"id": "p2", "name": "Ojo", "rings": [np.array(circle(9, (15, 10)))], "recipe": {"thickness": 6}, "seat": "wrap", "on": "p1"}]
        m = D.Model(D.normalize(doc))
        hist = B.History(m)

        def snap():
            return [m.mesh(i)["pos"].copy() for i in ("p1", "p2")]

        def hit(pid):
            s = B.Sculptor(m, pid)
            h = s.pick((15, 10, 99), (0, 0, -1))
            hist.push(s.stroke(B.Brush("inflate", 6, 1.0), h["point"], h["normal"]).end())
        states = [snap()]
        for do in (lambda: hit("p2"), lambda: hit("p1"), lambda: hist.change("p1", thickness=60), lambda: hit("p2")):
            do()
            states.append(snap())
        self.assertGreater(states[2][1][:, 2].max(), states[1][1][:, 2].max())      # el ojo sube con la cara
        for i in range(len(states) - 2, -1, -1):
            hist.undo()
            for a, b in zip(snap(), states[i]):
                np.testing.assert_allclose(a, b, atol=1e-6, err_msg=str(i))
        for i in range(1, len(states)):
            hist.redo()
            for a, b in zip(snap(), states[i]):
                np.testing.assert_allclose(a, b, atol=1e-6, err_msg=str(i))

    def test_quitar_una_parte_se_deshace_y_el_tope(self):
        m = disc()
        hist = B.History(m, max_bytes=1)
        hist.run("Quitar", lambda: m.remove("p1"))
        self.assertEqual(m.doc["parts"], [])
        self.assertEqual(hist.undo(), "Quitar")
        self.assertEqual(len(m.doc["parts"]), 1)
        with self.assertRaises(KeyError):
            hist.change("p1", inventada=1)
        self.assertEqual(hist.done, [])
        for t in (30, 35, 45):
            hist.change("p1", thickness=t)
        self.assertEqual(len(hist.done), 1)


if __name__ == "__main__":
    unittest.main()
