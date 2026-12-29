"""Impresión 3D · avisos antes de imprimir y arreglar la malla."""
import aislar

aislar.activate(temp=True)

import os
import tempfile
import unittest

import numpy as np

from forms import export as FE
from print3d import check as C
from print3d import layers as L
from print3d import piece as P
from sculpt import mesh as M


def box(a, b, inside=False):
    a, b = np.array(a, float), np.array(b, float)
    p = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)]) * (b - a) + a
    t = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return p, t[:, ::-1] if inside else t


def together(*parts):
    return P.join([{"pos": p, "tri": t} for p, t in parts])


def cup(up=True):
    """Un vaso cuadrado de 20 × 20 × 15 con 2 mm de pared."""
    p, t = together(box((0, 0, 0), (20, 20, 15)), box((2, 2, 2), (18, 18, 15), True))
    t = t[[not np.allclose(p[f][:, 2], 15) for f in t]]
    ring = [f for a, b in ((1, 5), (5, 7), (7, 3), (3, 1)) for f in ([a, b, b + 8], [a, b + 8, a + 8])]
    t = np.vstack([t, ring])
    if not up:
        p, t = p * (1, 1, -1) + (0, 0, 15), t[:, ::-1]
    return p, t


RESIN = {"kind": "resin", "x_mm": 100, "y_mm": 60, "z_mm": 100, "min_wall_mm": 1.0}
FDM = {"kind": "filament", "x_mm": 100, "y_mm": 60, "z_mm": 100, "min_wall_mm": 1.0, "overhang_deg": 45}


class TestAvisos(unittest.TestCase):
    def keys(self, m, pr=RESIN, **kw):
        self.r = C.look(*m, pr, detail=kw.pop("detail", 0.3), **kw)
        for i in self.r["issues"]:
            self.assertTrue(i["text"] and i["why"] and i["fix"] and i["level"] in C.LEVELS)
        lv = [C.LEVELS.index(i["level"]) for i in self.r["issues"]]
        self.assertEqual(lv, sorted(lv))
        return {i["key"]: i for i in self.r["issues"]}

    def test_una_pieza_buena_no_da_avisos(self):
        for pr in (RESIN, FDM):
            self.assertEqual(self.keys(box((0, 0, 0), (20, 20, 20)), pr), {})
            self.assertEqual(self.r["skipped"], [])

    def test_sin_ficha_se_dice_lo_que_no_se_mira(self):
        self.assertEqual(self.keys(box((0, 0, 0), (20, 20, 20)), {}), {})
        text = " ".join(self.r["skipped"])
        for word in ("medidas", "pared mínima", "ángulo"):
            self.assertIn(word, text)

    def test_abierta_y_del_reves(self):
        p, t = box((0, 0, 0), (20, 20, 20))
        k = self.keys((p, t[2:]))
        self.assertEqual(k["open"]["level"], "stop")
        self.assertEqual(len(k["open"]["at"]), 4)
        self.assertTrue(np.allclose(np.array(k["open"]["at"])[:, 0], 0))
        self.assertIn("inside_out", self.keys((p, t[:, ::-1])))

    def test_no_cabe_salvo_girada(self):
        self.assertIn("fits", self.keys(box((0, 0, 0), (70, 70, 5)), detail=1))
        self.assertNotIn("fits", self.keys(box((0, 0, 0), (55, 90, 5)), detail=1))
        self.assertIn("fits", self.keys(box((0, 0, 0), (55, 98, 5)), {**RESIN, "margin_mm": 2}, detail=1))

    def test_pared_fina_con_su_medida_y_su_sitio(self):
        m = together(box((0, 0, 0), (20, 20, 20)), box((0.5, 3, 3), (17, 17, 17), True))
        k = self.keys(m)["thin"]
        self.assertIn("0,5 mm", k["text"])
        self.assertLess(np.array(k["at"])[:, 0].max(), 0.51)
        self.assertNotIn("thin", self.keys(m, {**RESIN, "min_wall_mm": 0.45}))

    def test_hueco_cerrado(self):
        m = together(box((0, 0, 0), (20, 20, 20)), box((2, 2, 2), (18, 18, 18), True))
        self.assertEqual(self.keys(m)["trapped"]["level"], "stop")
        self.assertIn("4,1", self.keys(m)["trapped"]["text"])
        self.assertEqual(self.keys(m, FDM)["trapped"]["level"], "info")

    def test_un_vaso_hace_ventosa_boca_arriba_y_boca_abajo(self):
        for up in (True, False):
            m = cup(up)
            self.assertTrue(M.closed(m[1]))
            k = self.keys(m)
            self.assertIn("cups", k)
            self.assertNotIn("trapped", k)
            self.assertNotIn("cups", self.keys(m, FDM))
        p, t = cup()
        self.assertEqual(self.keys((p[:, [2, 0, 1]], t)), {}, "tumbado no")

    def test_isla_y_voladizo(self):
        t_shape = together(box((8, 8, 0), (12, 12, 20)), box((0, 0, 18), (20, 20, 22)))
        k = self.keys(t_shape, FDM)
        self.assertIn("4,0 cm²", k["overhang"]["text"])
        self.assertNotIn("islands", k)
        hung = together(box((0, 0, 0), (20, 4, 20)), box((0, 4, 16), (20, 20, 20)), box((8, 14, 8), (12, 18, 17)))
        k = self.keys(hung)
        self.assertEqual(len(k["islands"]["at"]), 1)
        self.assertAlmostEqual(k["islands"]["at"][0][2], 8, delta=0.4)
        self.assertNotIn("overhang", k)

    def test_apoya_poco(self):
        self.assertIn("base", self.keys(box((0, 0, 0), (3, 3, 60)), FDM))
        self.assertNotIn("base", self.keys(box((0, 0, 0), (3, 3, 60))))

    def test_voladizo_justo_en_el_limite(self):
        """Una cuña a 45°: con 45° en la ficha se sostiene; con 40°, no."""
        p = np.array([[0, 0, 0], [10, 0, 0], [20, 0, 10], [0, 0, 10], [0, 10, 0], [10, 10, 0], [20, 10, 10], [0, 10, 10]], float)
        q = [[0, 1, 2, 3], [7, 6, 5, 4], [0, 4, 5, 1], [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]
        t = np.array([f for a, b, c, d in q for f in ([a, b, c], [a, c, d])])
        self.assertAlmostEqual(M.volume(p, t), 1500)
        self.assertEqual(C.overhang(p, t, 45)[0], 0)
        self.assertAlmostEqual(C.overhang(p, t, 40)[0], 10 * 200 ** 0.5, places=6)


def bar(section, length=20.0):
    """Una sección (x, z) antihoraria y convexa, estirada en y."""
    a = np.asarray(section, float)
    n = len(a)
    p = np.array([[x, y, z] for y in (0, length) for x, z in a])
    t = [f for i in range(1, n - 1) for f in ([0, i, i + 1], [n, n + i + 1, n + i])]
    t += [f for i in range(n) for j in [(i + 1) % n] for f in ([i, i + n, j + n], [i, j + n, j])]
    t = np.array(t)
    return p, t if M.volume(p, t) > 0 else t[:, ::-1]


def wedge(degrees, h=15.0):
    return bar([[0, 0], [h, 0], [h, h * np.tan(np.radians(degrees))]])


def rod(d, n=8):
    a = np.arange(n) * 2 * np.pi / n
    return bar(np.column_stack([np.cos(a), np.sin(a)]) * d / 2 / np.cos(np.pi / n))


class TestFino(unittest.TestCase):
    """El canto vivo de algo grueso no es una pared fina; una pared, una hoja o una varilla, sí."""

    def test_aristas_y_cunas_no_avisan(self):
        for g in (30, 45, 60):               # la otra punta tiene 60, 45 y 30
            with self.subTest(g):
                self.assertIsNone(C.thin(*wedge(g), 1.0))
        self.assertIsNone(C.thin(*box((0, 0, 0), (10, 10, 10)), 1.0))
        self.assertIsNone(C.thin(*rod(3, 3), 1.0), "una barra de tres caras")

    def test_paredes_hojas_y_varillas_si(self):
        for name, m, want in (("pared", box((0, 0, 0), (20, 0.8, 20)), 0.8), ("varilla", rod(0.9), 0.9), ("varilla cuadrada", box((0, 0, 0), (0.7, 20, 0.7)), 0.7)):
            with self.subTest(name):
                r = C.thin(*m, 1.0)
                self.assertAlmostEqual(r["min"], want, places=6)
                self.assertGreater(r["share"], 0.4)
        self.assertIsNotNone(C.thin(*wedge(8), 1.0), "una hoja muy afilada")

    def test_una_varilla_corta_entre_dos_cosas_gruesas(self):
        """La antena de un muñeco: por los dos lados hay algo grueso cerca, y aun así es lo que se rompe."""
        a = np.arange(16) * np.pi / 8
        rows = [(5, 0), (5, 6), (0.45, 6), (0.45, 13), (3, 13), (3, 18)]                        # radio y altura
        p = np.vstack([[[r * np.cos(b), r * np.sin(b), z] for b in a] for r, z in rows] + [[[0, 0, 0], [0, 0, 18]]])
        k = np.arange(16)
        j, n = (k + 1) % 16, len(rows) * 16
        t = [np.column_stack(q) for i in range(len(rows) - 1) for q in ((16 * i + k, 16 * i + j, 16 * i + 16 + j), (16 * i + k, 16 * i + 16 + j, 16 * i + 16 + k))]
        t = np.vstack([*t, np.column_stack([np.full(16, n), j, k]), np.column_stack([np.full(16, n + 1), n - 16 + k, n - 16 + j])])
        got = C.thin(p, t, 1.5)
        self.assertIsNotNone(got)
        self.assertAlmostEqual(got["min"], 0.9, delta=0.05)
        self.assertTrue(all(6 < q[2] < 13 for q in got["at"]))

    def test_una_aleta_en_un_bloque(self):
        """Avisa en la aleta, no en el bloque, aunque al lado quepa la bola."""
        s = [[0, 0], [20, 0], [20, 10], [10.7, 10], [10.7, 20], [10, 20], [10, 10], [0, 10]]
        p = np.array([[x, y, z] for y in (0, 20) for x, z in s], float)
        cap = [[0, 1, 2], [0, 2, 3], [0, 3, 6], [0, 6, 7], [3, 4, 5], [3, 5, 6]]
        t = [f for a, b, c in cap for f in ([a, b, c], [a + 8, c + 8, b + 8])] + [f for i in range(8) for j in [(i + 1) % 8] for f in ([i, i + 8, j + 8], [i, j + 8, j])]
        t = np.array(t)
        self.assertTrue(M.closed(t))
        self.assertAlmostEqual(M.volume(p, t), 20 * (200 + 7))
        r = C.thin(p, t, 1.0)
        self.assertAlmostEqual(r["min"], 0.7, places=6)
        self.assertGreater(r["at"][:, 2].min(), 10)

    def test_una_pared_pegada_a_un_bloque_sin_tocarlo(self):
        r = C.thin(*together(box((0, 0, 0), (10, 20, 20)), box((10.2, 0, 0), (10.9, 20, 20))), 1.0)
        self.assertAlmostEqual(r["min"], 0.7, places=6)

    def test_lo_metido_en_otro_cuerpo_no_es_pared(self):
        """Una placa hundida a 0,5 mm de la cara del bloque: todo es macizo."""
        self.assertIsNone(C.thin(*together(box((0, 0, 0), (20, 20, 20)), box((5, 5, 19.5), (15, 15, 25))), 1.0))


class TestArreglar(unittest.TestCase):
    def test_lo_bueno_no_se_mueve(self):
        p, t = box((0, 0, 0), (20, 20, 20))
        q, s, notes = C.repair(p, t)
        self.assertEqual((len(s), notes), (12, []))
        self.assertAlmostEqual(M.volume(q, s), 8000)

    def test_del_reves(self):
        p, t = box((0, 0, 0), (20, 20, 20))
        q, s, notes = C.repair(p, t[:, ::-1])
        self.assertAlmostEqual(M.volume(q, s), 8000)
        self.assertEqual(len(notes), 1)

    def test_abierta_y_lamina(self):
        p, t = box((0, 0, 0), (20, 20, 20))
        q, s, notes = C.repair(p, t[1:], detail=20_000)
        self.assertTrue(M.closed(s))
        self.assertAlmostEqual(M.volume(q, s) / 8000, 1, delta=0.03)
        self.assertTrue(notes)
        with self.assertRaises(ValueError):
            C.repair(p, t[:2], detail=20_000)

    def test_un_agujero_plano_se_tapa_sin_mover_nada(self):
        """Sin la cara de abajo: vuelve la misma caja, con su base plana, y no una rehecha a ojo."""
        p, t = box((0, 0, 0), (40, 30, 20))
        n = M.face_normals(p, t)
        open_ = t[n[:, 2] > -1e-6 * np.abs(n).max()]
        self.assertEqual(len(open_), 10)
        q, s, notes = C.repair(p, open_)
        self.assertTrue(M.closed(s))
        self.assertAlmostEqual(M.volume(q, s), 24000)
        self.assertAlmostEqual(C.base_area(q, s), 1200)
        self.assertEqual(len(notes), 1)

    def test_la_boca_de_un_tubo_no_se_tapa_dos_veces(self):
        a = np.linspace(0, 2 * np.pi, 24, endpoint=False)
        ring = lambda r, z: np.stack([r * np.cos(a), r * np.sin(a), np.full(24, z)], 1)  # noqa: E731
        p = np.vstack([ring(20, 0), ring(20, 30), ring(15, 0), ring(15, 30)])
        i = np.arange(24)
        j = (i + 1) % 24
        out = [np.stack([i, j, j + 24], 1), np.stack([i, j + 24, i + 24], 1)]
        inn = [np.stack([i + 48, j + 72, j + 48], 1), np.stack([i + 48, i + 72, j + 72], 1)]
        self.assertIsNone(C._lids(p, np.vstack(out + inn)))

    def test_una_sola_piel(self):
        m = together(box((0, 0, 0), (10, 10, 20)), box((-5, -5, 15), (15, 15, 25)))
        q, s, _n = C.repair(*m)
        self.assertEqual(len(s), 24)
        q, s, notes = C.repair(*m, one_skin=True, detail=20_000)
        self.assertEqual((M.components(s, len(q))[0], len(M.self_cuts(q, s))), (1, 0))
        self.assertAlmostEqual(M.volume(q, s) / 5500, 1, delta=0.03)
        self.assertIn("mm", notes[-1])

    def test_lo_enterrado_no_cuenta_como_movido(self):
        """La punta de una caja, 12 mm dentro de otra, ya no existe al unirlas: por fuera nada se ha movido."""
        for at in (15, 20):                                         # la segunda, con un canto justo en la diagonal de las tapas de la otra
            with self.subTest(at):
                m = together(box((0, 0, 0), (40, 40, 40)), box((at, at, 28), (at + 10, at + 10, 60)))
                notes = C.repair(*m, one_skin=True, detail=20_000)[2]
                self.assertLess(float(notes[-1].split(": ")[1].split()[0].replace(",", ".")), 1.0)

    def test_lo_fino_que_se_pierde_si_cuenta(self):
        import sculpt.remesh as RM
        p, t = together(box((0, 0, 0), (40, 40, 40)), box((19.99, 19.99, 30), (20.01, 20.01, 70)))
        m = {"pos": p, "rest": p, "tri": t, "side": np.zeros(len(t), np.uint8), "mask": np.zeros(len(p))}
        self.assertGreater(RM.remesh(m, 4000)[1], 20)


class TestCapas(unittest.TestCase):
    def test_trozos(self):
        a = np.zeros((6, 6, 6), bool)
        a[1:3, 1:3, 1:5] = a[4, 4, 1] = a[4, 4, 3] = True
        a[1:5, 1, 5] = True                               # toca al primero por arriba
        lab, n = L.regions(a)
        self.assertEqual(n, 3)
        self.assertEqual(lab[1, 1, 1], lab[4, 1, 5])
        self.assertNotEqual(lab[4, 4, 1], lab[4, 4, 3])
        self.assertTrue(((lab > 0) == a).all())

    def test_en_u(self):
        """Dos patas que solo se juntan arriba son un trozo."""
        a = np.ones((5, 3, 4), bool)
        a[2, :, :3] = False
        self.assertEqual(L.regions(a)[1], 1)


class TestTraer(unittest.TestCase):
    def test_de_un_stl_y_en_su_sitio(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "taco.stl")
            FE.write_stl(f, *box((0, 0, 0), (10, 20, 30)))
            info = P.read(f)
            got, _notes = P.from_file(info, units="mm", up="Z")
        self.assertEqual(len(got), 1)
        q = P.drop(got[0]["pos"])
        self.assertTrue(np.allclose(np.ptp(q, axis=0), (10, 20, 30), atol=1e-3))
        self.assertTrue(np.allclose(q.min(axis=0), 0))
        self.assertAlmostEqual(M.volume(q, got[0]["tri"]), 6000, delta=1)

    def test_girar_sobre_la_cama(self):
        p, t = box((3, 3, 3), (13, 23, 33))
        self.assertTrue(np.array_equal(np.ptp(P.turn_z(p, 90), axis=0), (20, 10, 30)))
        self.assertAlmostEqual(M.volume(P.turn_z(p, 90), t), 6000)


if __name__ == "__main__":
    unittest.main()
