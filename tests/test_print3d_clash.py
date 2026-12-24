"""Impresión 3D · piezas que se pisan, que van muy juntas o que no se podrían separar."""
import aislar

aislar.activate(temp=True)

import unittest

import numpy as np

from print3d import clash as CL
from tests.test_print3d_check import box, cup, together

I = np.eye(3)
STAND = np.array([[1, 0, 0], [0, 0, -1.0], [0, 1, 0]])                  # de tumbada a de pie


def ring(R=10.0, r=1.0, n=60, m=20):
    """Un aro tumbado, centrado en el origen."""
    a, b = np.meshgrid(np.arange(n) * 2 * np.pi / n, np.arange(m) * 2 * np.pi / m, indexing="ij")
    p = np.stack([(R + r * np.cos(b)) * np.cos(a), (R + r * np.cos(b)) * np.sin(a), r * np.sin(b)], axis=-1).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(n), np.arange(m), indexing="ij")
    k = lambda u, v: (u % n) * m + v % m  # noqa: E731
    q = np.stack([k(i, j), k(i + 1, j), k(i + 1, j + 1), k(i, j + 1)], axis=-1).reshape(-1, 4)
    return p, np.vstack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])


def put(*rows):
    """(clave, malla o sólido, sitio, giro) → cuerpos."""
    return [{"key": k, "solid": s if isinstance(s, CL.Solid) else CL.Solid(*s), "at": np.array(d, float), "rot": I if not r else r[0]} for k, s, d, *r in rows]


class TestChoques(unittest.TestCase):
    def how(self, *rows, gap=2):
        got = CL.look(put(*rows), gap)
        return [c["how"] for c in got["clash"]], [round(c["mm"], 2) for c in got["close"]], [(s["who"], s["how"]) for s in got["stuck"]]

    def test_se_atraviesan(self):
        self.assertEqual(self.how(("a", box((0, 0, 0), (20, 20, 20)), (0, 0, 0)), ("b", box((0, 0, 0), (20, 20, 20)), (15.3, 4.1, 7.2)))[0], ["cross"])

    def test_dice_donde(self):
        at = CL.look(put(("a", box((0, 0, 0), (20, 20, 20)), (0, 0, 0)), ("b", box((0, 0, 0), (20, 20, 20)), (19, 5, 0.5))), 2)["clash"][0]["at"]
        self.assertGreater(np.array(at)[:, 0].min(), 14)

    def test_una_punta_finisima_tambien(self):
        """Una aguja de una décima que se clava media décima en una placa grande."""
        n = box((0, 0, 0), (0.1, 0.1, 10))
        self.assertEqual(self.how(("placa", box((0, 0, 0), (100, 100, 5)), (0, 0, 0)), ("aguja", n, (43.21, 57.13, 4.95)))[0], ["cross"])
        self.assertEqual(self.how(("placa", box((0, 0, 0), (100, 100, 5)), (0, 0, 0)), ("aguja", n, (43.21, 57.13, 5.5)))[:2], ([], [0.5]))

    def test_tocarse_es_chocar(self):
        self.assertEqual(self.how(("a", box((0, 0, 0), (20, 20, 20)), (0, 0, 0)), ("b", box((0, 0, 0), (10, 10, 10)), (5, 5, 20)))[0], ["touch"])

    def test_metida_en_lo_macizo(self):
        self.assertEqual(self.how(("a", box((0, 0, 0), (20, 20, 20)), (0, 0, 0)), ("b", box((0, 0, 0), (4, 4, 4)), (8, 8, 8)))[0], ["inside"])

    def test_por_la_forma_y_no_por_la_caja(self):
        """Una dentro del vaso: sus cajas se pisan y ellas no."""
        clash, close, stuck = self.how(("vaso", cup(), (0, 0, 0)), ("dado", box((0, 0, 0), (8, 8, 8)), (6, 6, 5)))
        self.assertEqual((clash, close, stuck), ([], [], []))

    def test_separacion_en_las_tres_direcciones(self):
        a = box((0, 0, 0), (10, 10, 10))
        for d in ((11.2, 0, 0), (0, 11.2, 0), (0, 0, 11.2)):
            clash, close, _s = self.how(("a", a, (0, 0, 0)), ("b", a, d))
            self.assertEqual((clash, close), ([], [1.2]))
        self.assertEqual(self.how(("a", a, (0, 0, 0)), ("b", a, (12.01, 0, 0))), ([], [], []))

    def test_sin_separacion_pedida(self):
        a = box((0, 0, 0), (10, 10, 10))
        self.assertEqual(self.how(("a", a, (0, 0, 0)), ("b", a, (10.5, 0, 0)), gap=0), ([], [], []))
        self.assertEqual(self.how(("a", a, (0, 0, 0)), ("b", a, (9.5, 0.3, 0.2)), gap=0)[0], ["cross"])


class TestSalir(unittest.TestCase):
    how = TestChoques.how

    def test_dos_aros_enganchados(self):
        a = CL.Solid(*ring())
        self.assertEqual(self.how(("a", a, (0, 0, 0)), ("b", a, (10, 0, 0), STAND)), ([], [], [(["a", "b"], "chain")]))
        self.assertEqual(self.how(("a", a, (0, 0, 0)), ("b", a, (25, 0, 0), STAND)), ([], [], []))

    def test_aro_en_un_palo(self):
        rod = box((-2, -2, -20), (2, 2, 20))
        tilt = np.linalg.qr(np.random.default_rng(4).normal(size=(3, 3)))[0]
        tilt *= np.sign(np.linalg.det(tilt))
        for r in (I, tilt):                                # también inclinados los dos
            self.assertEqual(self.how(("aro", ring(), (0, 0, 0), r), ("palo", rod, (0, 0, 0), r)), ([], [], []))

    def test_aro_en_un_carrete(self):
        """El palo con un tope en cada punta: no sale."""
        reel = together(box((-2, -2, -10), (2, 2, 10)), box((-12, -12, 10.5), (12, 12, 13)), box((-12, -12, -13), (12, 12, -10.5)))
        reel = (reel[0] * [1, 1, 1], reel[1])
        got = CL.look(put(("aro", ring(), (0, 0, 0)), ("carrete", reel, (0, 0, 0))), 0.3)
        self.assertEqual([(sorted(s["who"]), s["how"]) for s in got["stuck"]], [(["aro", "carrete"], "inside")])

    def test_encerrada_en_una_caja(self):
        shell = together(box((0, 0, 0), (30, 30, 30)), box((2, 2, 2), (28, 28, 28), True))
        got = self.how(("caja", shell, (0, 0, 0)), ("dado", box((0, 0, 0), (8, 8, 8)), (11, 11, 11)))
        self.assertEqual(got, ([], [], [(["dado", "caja"], "inside")]))

    def test_por_orden(self):
        """Tres vasos uno dentro de otro: hay que quitar antes el de dentro."""
        def big(k):
            p, t = cup()
            return (p - [10, 10, 0]) * [k, k, 1.0], t
        self.assertEqual(self.how(("a", big(1), (0, 0, 0)), ("b", big(1.6), (0, 0, -4)), ("c", big(2.3), (0, 0, -8)), gap=1)[2], [])

    def test_una_cadena_de_muchos_y_sueltos(self):
        a = CL.Solid(*ring())
        rows = [(f"s{i}", a, (40 + 25 * (i % 5), 30 * (i // 5), 0)) for i in range(20)]
        got = self.how(("a", a, (0, 0, 0)), ("b", a, (10, 0, 0), STAND), *rows)
        self.assertEqual((got[0], got[2]), ([], [(["a", "b"], "chain")]))


if __name__ == "__main__":
    unittest.main()
