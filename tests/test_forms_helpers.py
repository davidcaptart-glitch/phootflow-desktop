"""Planos, ejes y puntos auxiliares de FORMS (D-394): dónde salen, que sigan a la pieza y que no rompan nada al perder su apoyo."""
import math
import unittest

from forms import doc as D
from forms import helpers as HE
from forms import session as SS
from tests import forms_parts as P
from tests.test_forms_combine import box, rod
from tests.test_forms_ops import Base


class Datos(unittest.TestCase):
    def test_lo_que_no_vale(self):
        f = {"what": "plane", "how": "offset", "on": ["XY"], "distance": "alto / 2"}
        self.assertEqual(HE.resolve(f, {"alto": 30})["distance"], 15)
        for k in ({"on": []}, {"on": ["XY", "XZ"]}, {"on": ["W"]}, {"what": "x"}, {"how": "hole"}, {"how": "fixed", "on": []}, {"how": "front", "on": [{"edge": {}}], "t": 2}):
            with self.assertRaises(ValueError, msg=k):
                HE.resolve({**f, **k}, {"alto": 30})

    def test_lo_que_cuelga(self):
        d = D.new_part()
        a = D.add(d, "helper", what="axis", how="edge", on=["Z"])
        b = D.add(d, "helper", what="plane", how="tilt", on=["XY", {"helper": a}], angle=3)
        c = D.add(d, "mirror", of="body", plane={"helper": b})
        self.assertEqual(HE.hang(d, a), [b, c])


@unittest.skipUnless(P.HAS, P.WHY)
class Sitio(Base):
    def setUp(self):
        self.d = D.new_part()
        self.b = box(self.d, 0, 0, 60, 40, 20)
        self.r = P.call(self.e, self.d)

    def face(self, at, r=None):
        return {"face": min((f for f in (r or self.r)["topology"]["faces"]), key=lambda f: math.dist(f["center"], at))["ref"]}

    def edge(self, at, r=None):
        return {"edge": min((e for e in (r or self.r)["topology"]["edges"]), key=lambda e: math.dist(e["mid"], at))["ref"]}

    def put(self, kind, how, *on, d=None, **k):
        d = d or self.d
        fid = D.add(d, "helper", what=kind, how=how, on=list(on), **k)
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        return fid, r["helpers"][fid]

    def near(self, a, b):
        self.assertLess(math.dist(a, b), 1e-6, (a, b))

    def test_planos(self):
        top, bottom = self.face((30, 20, 20)), self.face((30, 20, 0))
        _, h = self.put("plane", "offset", top, distance=34)
        self.near(h["o"], (0, 0, 54))
        self.near(h["c"], (30, 20, 54))
        _, h = self.put("plane", "middle", top, bottom)
        self.near((*h["n"][:2], abs(h["n"][2]), h["o"][2], *h["c"][:2]), (0, 0, 1, 10, 30, 20))
        _, h = self.put("plane", "tilt", top, self.edge((30, 0, 20)), angle=90)
        self.assertAlmostEqual(abs(h["n"][1]), 1, 9)
        self.near(h["o"], (0, 0, 0))
        corner = [self.edge((30, 0, 20)), self.edge((0, 20, 20))]
        _, h = self.put("plane", "three", {"corner": [c["edge"] for c in corner]}, {"at": [60, 0, 20]}, {"at": [0, 40, 0]})
        self.near(h["n"], (0, 1 / math.sqrt(5), 2 / math.sqrt(5)))
        for t, x in ((0, 0), (0.25, 15), (1, 60)):
            _, h = self.put("plane", "front", self.edge((30, 0, 20)), t=t, **{"from": [0, 0, 20]})
            self.near(h["o"], (x, 0, 20))
            self.near(h["n"], (1, 0, 0))
        _, h = self.put("plane", "middle", top, self.face((60, 20, 10)))                    # dos caras que se cruzan: la bisectriz
        self.assertAlmostEqual(abs(h["n"][0]) + abs(h["n"][2]), math.sqrt(2), 9)
        self.assertAlmostEqual(sum(a * b for a, b in zip(h["n"], (60 - h["o"][0], 0 - h["o"][1], 20 - h["o"][2]))), 0, 6)

    def test_ejes_y_puntos(self):
        rod(self.d, "XY", 8, 20, at=(20, 15), op="cut")
        r = P.call(self.e, self.d)
        a, h = self.put("axis", "hole", self.face((20, 15, 10), r))
        self.near((*h["o"][:2], h["c"][2], abs(h["n"][2])), (20, 15, 10, 1))
        _, h = self.put("axis", "edge", self.edge((30, 0, 20), r))
        self.assertAlmostEqual(abs(h["n"][0]), 1, 9)
        _, h = self.put("point", "center", self.face((20, 15, 10), r))
        self.near(h["o"], (20, 15, 10))
        p, h = self.put("point", "mid", self.edge((30, 0, 20), r))
        self.near(h["o"], (30, 0, 20))
        _, h = self.put("axis", "two", {"helper": p}, {"at": [30, 40, 20]})
        self.near(h["n"], (0, 1, 0))
        self.assertAlmostEqual(P.call(self.e, self.d)["body"]["volume"], 48000 - math.pi * 64 * 20, 4)      # no pesan

    def test_siguen_a_la_pieza_y_sirven_de_apoyo(self):
        pl, _ = self.put("plane", "offset", self.face((30, 20, 20)), distance=5)
        ax, _ = self.put("axis", "two", {"at": [0, 0, 0]}, {"at": [0, 0, 9]})
        rod(self.d, {"helper": pl}, 5, 10, at=(30, 20), op="new")
        r = P.call(self.e, self.d)
        self.assertEqual(r["failed"], [])
        self.assertEqual([round(z, 6) for z in (r["bodies"][1]["bbox"][0][2], r["bodies"][1]["bbox"][1][2])], [25, 35])
        D.get(self.d, self.b)["distance"] = 30
        r = P.call(self.e, self.d)
        self.near(r["helpers"][pl]["o"], (0, 0, 35))
        self.assertAlmostEqual(r["bodies"][1]["bbox"][0][2], 35, 6)
        D.add(self.d, "circular", of="body", body=self.b, axis={"helper": ax, "d": [0, 0, 1]}, count=2, angle=360)
        r = P.call(self.e, self.d)
        self.assertEqual(r["failed"], [])
        self.assertAlmostEqual(r["bodies"][0]["bbox"][0][0], -60, 5)

    def test_simetria_y_revolucion(self):
        pl, _ = self.put("plane", "offset", self.face((60, 20, 10)), distance=5)
        D.add(self.d, "mirror", of="body", plane={"helper": pl})
        r = P.call(self.e, self.d)
        self.assertEqual(r["failed"], [])
        self.assertAlmostEqual(r["body"]["bbox"][1][0], 130, 5)
        d = D.new_part()
        ax = D.add(d, "helper", what="axis", how="two", on=[{"at": [-10, 0, 0]}, {"at": [-10, 9, 0]}])
        sk, *_ = P.rect_sketch(x=0, y=0, w=4, h=6, dw="4", dh="6")
        D.add(d, "revolve", sketch=D.add(d, "sketch", plane="XY", sketch=sk), axis={"helper": ax})
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertAlmostEqual(r["body"]["volume"], math.pi * (14 ** 2 - 10 ** 2) * 6, 4)

    def test_va_con_su_cuerpo_al_moverlo(self):
        pl, _ = self.put("plane", "offset", self.face((30, 20, 20)), distance=5)
        D.add(self.d, "rotate", body=self.b, about=[0, 0, 0], turns=[{"axis": "Y", "angle": 90}])
        r = P.call(self.e, self.d)
        self.assertEqual(r["failed"], [])
        self.near(r["helpers"][pl]["n"], (1, 0, 0))
        self.near(r["helpers"][pl]["o"], (25, 0, 0))

    def test_si_pierde_el_apoyo_se_queda_donde_estaba(self):
        s = SS.Session(self.e, D.new_form("x", self.d))
        cut = []
        s.change("Agujero", lambda p: cut.append(rod(p, "XY", 4, 20, at=(20, 15), op="cut")))
        ax = []
        s.change("Eje", lambda p: ax.append(D.add(p, "helper", what="axis", how="hole", on=[self.face((20, 15, 10), s.result)])))
        s.change("Repetir", lambda p: D.add(p, "circular", of="body", axis={"helper": ax[0], "d": [0, 0, 1]}, count=2, angle=360))
        self.assertEqual(s.failed, [])
        v = s.result["body"]["volume"]

        def drop(p):
            f = D.get(p, cut[0])
            p["features"] = [x for x in p["features"] if x["id"] not in (cut[0], f["sketch"])]
        s.change("Borrar el agujero", drop)
        h = s.result["helpers"][ax[0]]
        self.assertEqual(s.failed, [])
        self.assertTrue(h["lost"])
        self.near(h["o"][:2], (20, 15))
        self.assertGreater(s.result["body"]["volume"], v)
        self.assertTrue(s.rebuild()["helpers"][ax[0]]["lost"])                                # también desde la caché
        s.change("Dejarlo suelto", lambda p: HE.let_go(D.get(p, ax[0])))
        self.assertEqual((s.failed, s.result["helpers"][ax[0]]["lost"]), ([], ""))
        s.undo()
        s.undo()
        self.assertEqual(s.result["helpers"][ax[0]]["lost"], "")


if __name__ == "__main__":
    unittest.main()
