"""FORMS: inclinar caras y escalar."""
import math
import unittest

from forms import doc as D
from tests import forms_parts as P
from tests.test_forms_combine import box, rod
from tests.test_forms_ops import Base

PI = math.pi
TAN5 = math.tan(math.radians(5))


def frustum(a, b, h):
    """El volumen entre dos rectángulos paralelos (a = abajo, b = arriba)."""
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    return h / 6 * (a[0] * a[1] + 4 * m[0] * m[1] + b[0] * b[1])


class Inclinar(Base):
    def test_all_walls(self):
        d = D.new_part("Molde")
        box(d, 0, 0, 60, 40, 20)
        s = D.add(d, "draft", faces="sides", angle=5)
        k = 2 * 20 * TAN5
        self.ok(d, frustum((60, 40), (60 - k, 40 - k), 20))
        D.get(d, s)["angle"] = -5
        self.ok(d, frustum((60, 40), (60 + k, 40 + k), 20))
        D.get(d, s).update(angle=5, offset=20)                                          # la de arriba, quieta: abajo es más ancha
        self.ok(d, frustum((60 + k, 40 + k), (60, 40), 20))

    def test_one_face_from_another(self):
        d = D.new_part("Cuña")
        box(d, 0, 0, 60, 40, 20)
        r = P.call(self.e, d)
        pick = lambda n: next(f for f in r["topology"]["faces"] if all(abs(a - b) < 1e-9 for a, b in zip(f["frame"]["n"], n)))  # noqa: E731
        s = D.add(d, "draft", faces=[pick((1, 0, 0))["ref"]], angle=5, plane={"face": pick((0, 0, 1))["ref"]})
        self.ok(d, 40 * 20 * (60 - 20 * TAN5 / 2))                                      # se afina al alejarse de la cara de arriba
        D.get(d, s)["flip"] = True
        self.ok(d, 40 * 20 * (60 + 20 * TAN5 / 2))
        D.get(d, s)["faces"] = [pick((0, 0, -1))["ref"]]
        self.bad(d, "es paralela al plano")

    def test_a_rod_becomes_a_cone(self):
        d = D.new_part("Cono")
        rod(d, "XY", 10, 30)
        D.add(d, "draft", faces="sides", angle=5)
        q = 10 - 30 * TAN5
        self.ok(d, PI * 10 * (100 + 10 * q + q * q))

    def test_rounded_corners_go_along(self):
        d = D.new_part("Bandeja")
        box(d, 0, 0, 60, 40, 20)
        r = P.call(self.e, d)
        up = [e["ref"] for e in r["topology"]["edges"] if abs(e["ends"][0][2] - e["ends"][1][2]) > 1]
        D.add(d, "fillet", radius=8, edges=up)
        D.add(d, "draft", faces="sides", angle=5)
        r = P.call(self.e, d)
        self.assertEqual((r["failed"], r["body"]["valid"]), ([], True))
        k = 20 * TAN5
        area = lambda q: (60 - 2 * q) * (40 - 2 * q) - (4 - PI) * (8 - q) ** 2  # noqa: E731
        self.assertAlmostEqual(r["body"]["volume"], 20 / 6 * (area(0) + 4 * area(k / 2) + area(k)), places=3)

    def test_what_cannot_be(self):
        d = D.new_part("No")
        box(d, 0, 0, 20, 20, 40)
        s = D.add(d, "draft", faces="sides", angle=30)
        self.bad(d, "No se pueden inclinar 30°")                                        # se cerraría en punta antes de llegar arriba
        for more, why in (({"angle": 0}, "más de 0°"), ({"angle": 5, "faces": []}, "Falta elegir")):
            D.get(d, s).update(more)
            self.bad(d, why)


class Escalar(Base):
    def test_even(self):
        d = D.new_part("Pieza")
        box(d, 0, 0, 60, 40, 20)
        s = D.add(d, "scale", factor=1.5)
        r = self.ok(d, 48000 * 1.5 ** 3)
        self.assertEqual([[round(x, 6) for x in p] for p in r["body"]["bbox"]], [[-15, -10, -5], [75, 50, 25]])
        D.get(d, s).update(factor=None, size=[None, 20, None], even=True, about="base")
        r = self.ok(d, 6000)
        self.assertEqual([[round(x, 6) for x in p] for p in r["body"]["bbox"]], [[15, 10, 0], [45, 30, 10]])

    def test_one_way(self):
        d = D.new_part("Pieza")
        a = rod(d, "XY", 10, 20)
        s = D.add(d, "scale", factor=[2, 1, 1], about=[0, 0, 0])
        r = self.ok(d, PI * 200 * 20)
        self.assertEqual([[round(x, 4) for x in p] for p in r["body"]["bbox"]], [[-20, -10, 0], [20, 10, 20]])
        top = next(f for f in r["topology"]["faces"] if f"{a}/end" in f["names"])
        self.assertEqual(top["kind"], "plane")                                          # y sigue sirviendo para apoyarse
        D.add(d, "push", face=top["ref"], distance=5)
        self.ok(d, PI * 200 * 25, rel=1e-6)
        D.get(d, s).update(factor=None, size=[30, None, 40])
        self.ok(d, PI * 15 * 10 * 45, rel=1e-6)

    def test_what_cannot_be(self):
        d = D.new_part("No")
        box(d, 0, 0, 60, 40, 20)
        s = D.add(d, "scale", factor=1)
        self.bad(d, "No cambia de tamaño")
        for more, why in (({"factor": -1}, "mayor que cero"), ({"factor": None}, "Di cuántas veces"), ({"size": [10, 10, None], "even": True}, "basta con una"), ({"size": None, "factor": 5000}, "entre 0,001")):
            D.get(d, s).update(more)
            self.bad(d, why)


if __name__ == "__main__":
    unittest.main()
