"""Superficies de FORMS (`forms.subd`, `forms.occt_free`): la forma, tirar de ella, cerrarla y lo que dice cada sitio cuando está abierta."""
import copy
import json
import math
import os
import tempfile
import unittest

import numpy as np

from forms import doc as D
from forms import laser as L
from forms import mass as MA
from forms import out as O
from forms import subd as S
from tests import forms_parts as P


def bottle() -> dict:
    """La botella: el borde de un tubo hacia dentro y hacia arriba."""
    c = S.start("tube")
    for a, b in (((34, 0, 160), (-20, 0, 0)), ((14, 0, 160), (0, 0, 45))):
        c = S.Pull(c, a, 0, False, 0, "turn").to(np.array(b, float))
    return c


class Shape(unittest.TestCase):
    def test_start_closed_and_open(self):
        for k in S.SHAPES:
            c = S.start(k)
            self.assertEqual(len(S.net(c).rims), {"plate": 1, "tube": 1, "ball": 0, "box": 0}[k], k)
            json.dumps(c)

    def test_pull_moves_what_is_taken_and_not_the_rest(self):
        c = S.start("tube")
        p = S.Pull(c, (34, 0, 160), 0, False, 0, "turn")
        up = p.to(np.array([0, 0, 45.]))
        self.assertAlmostEqual(S.net(up).surface(up["v"])[:, 2].max(), 205, delta=.6)
        self.assertAlmostEqual(S.net(up).surface(up["v"])[:, 2].min(), 0, delta=1e-6)
        np.testing.assert_allclose(p.surface(np.array([0, 0, 45.])), S.net(up).surface(up["v"]), atol=2e-3)        # lo ligero es lo mismo que lo que se guarda

    def test_too_thick_says_how_much_fits(self):
        most, _at = S.thickest(S.start("tube"), False)
        f = {"shape": "tube", "cage": S.start("tube"), "finish": "wall", "thickness": most * 3}
        with self.assertRaises(ValueError) as e:
            S.resolve(f, {})
        self.assertIn("caben como mucho", str(e.exception))

    def test_plate_cannot_be_solid(self):
        with self.assertRaises(ValueError) as e:
            S.resolve({"shape": "plate", "cage": S.start("plate"), "finish": "solid"}, {})
        self.assertIn("dale grosor", str(e.exception))


@unittest.skipUnless(P.HAS, P.WHY)
class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from forms import engine as E
        cls.e = E.Engine()
        cls.e.start()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def doc(self, finish: str = "", cage=None, **more) -> dict:
        d = D.new_form("Botella")
        D.add(D.first(d), "free", op="new", shape="tube", cage=cage or S.start("tube"), sym="turn", finish=finish, **more)
        return d

    def go(self, d) -> dict:
        return self.e.call("rebuild", {**D.plan(D.first(d)), "topology": True, "mass": True})

    def test_bottle_open_solid_and_wall(self):
        c = bottle()
        r = self.go(self.doc("", c))
        self.assertTrue(r["body"]["open"] and r["body"]["valid"] and not r["failed"])
        full = self.go(self.doc("solid", c))["body"]
        wall = self.go(self.doc("wall", c, thickness=2))["body"]
        for b in (full, wall):
            self.assertTrue(b["valid"] and b["solids"] == 1 and "open" not in b)
        self.assertAlmostEqual(wall["volume"] / (r["body"]["area"] * 2), 1, delta=.06)                      # 2 mm de pared, algo menos por dentro de la curva
        self.assertGreater(full["volume"], 4 * wall["volume"])

    def test_cut_needs_it_closed_and_takes_only_its_own(self):
        from sketch2d import model as SM
        got = {}
        for fin in ("", "wall"):
            d = self.doc(fin, thickness=2)
            p, sk = D.first(d), SM.new_sketch()
            SM.add_circle(sk, (0, 80), 5)
            D.add(p, "extrude", sketch=D.add(p, "sketch", plane="XZ", sketch=sk), op="cut", through=True, distance=1)
            got[fin] = self.go(d)
        self.assertIn("está abierta", got[""]["failed"][0]["message"])
        gone = self.go(self.doc("wall", thickness=2))["body"]["volume"] - got["wall"]["body"]["volume"]
        self.assertFalse(got["wall"]["failed"])
        self.assertAlmostEqual(gone, math.pi * 25 * 2, delta=6)

    def test_out_and_back(self):
        with tempfile.TemporaryDirectory() as t:
            for ext in (".step", ".stl"):
                path = os.path.join(t, "botella" + ext)
                r = O.save(self.e, O.tree(self.doc("wall", thickness=2), t), path)
                self.assertGreater(r["volume"], 60000)
                self.assertTrue(os.path.getsize(path))

    def test_open_says_what_to_do(self):
        d = self.doc()
        with self.assertRaises(O.ExportError) as e:
            O.tree(d, "")
        self.assertIn("dale grosor", str(e.exception))
        self.assertEqual(L.targets(d)[0]["no"], D.OPEN)
        p = D.first(d)
        p["material"] = "Acero S235"
        row = MA.part(p, self.go(d)["bodies"], {"Acero S235": 7850}).rows[0]
        self.assertTrue(row["open"] and row["kg"] is None)

    def test_one_skin_for_render(self):
        from forms import gestures as G
        from forms import look as K
        r = self.e.call("rebuild", {**D.plan(D.first(self.doc("wall", thickness=2))), "topology": True, "mesh": {"deflection": .1, "angle": 15}})
        sh = G.Shown(r)
        q = next(iter(sh.scene("#AAAAAA", apart=True)[0]["meshes"].values()))["prims"][0]
        self.assertGreater(len(np.unique(q["face"])), 50)
        self.assertLess(len(np.unique(K.one_skin(q, sh.faces)["face"])), 20)

    def test_open_goes_to_render_with_both_sides(self):
        from forms import look as K
        sc, notes = K.scene("", self.doc(), self.e, "", {"deflection": .1, "angle": 15})
        self.assertEqual((notes, [m["double_sided"] for m in sc["materials"].values()]), ([], [True]))

    def test_saved_and_opened_the_same(self):
        d = self.doc("wall", bottle(), thickness=2)
        again = json.loads(json.dumps(copy.deepcopy(d)))
        self.assertEqual(D.plan(D.first(d)), D.plan(D.first(again)))


if __name__ == "__main__":
    unittest.main()
