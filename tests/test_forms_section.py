"""La vista en sección y las transparencias (D-523), sin ventana: el plano, el corte y que nada de esto cambie la pieza."""
import copy
import math
import unittest

import tests._qt_env  # noqa: F401
import numpy as np

from forms import assembly as A
from forms import doc as D
from forms import section as SEC
from forms.session import Session
from render3d import exploded as EX
from render3d import pick as PK
from render3d import scene as SC

BOX = [[0, 0, 0], [90, 40, 14]]


def cube(side=10.0):
    p = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float) * side
    q = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    pos = np.array([p[k] for f in q for k in f])
    tri = np.array([t for i in range(6) for t in ((4 * i, 4 * i + 1, 4 * i + 2), (4 * i, 4 * i + 2, 4 * i + 3))])
    return SC.prim(pos, tri)


class Plane(unittest.TestCase):
    def test_which_side_goes(self):
        s = SEC.by_plane("xz", BOX)
        self.assertEqual((s["at"], s["plane"]), (20, "xz"))
        self.assertEqual(SEC.kept(SEC.away(s), [[0, 5, 0], [0, 35, 0], [0, 20, 0]]).tolist(), [False, True, True])      # se quita lo de delante
        self.assertEqual(SEC.kept(SEC.away({**s, "flip": False}), [[0, 5, 0], [0, 35, 0]]).tolist(), [True, False])
        self.assertIsNone(SEC.away({**s, "on": False}))
        self.assertEqual(SEC.kept(SEC.away(SEC.moved(s, 2)), [[0, 5, 0]]).tolist(), [True])

    def test_turning_keeps_the_grip(self):
        s = SEC.turned(SEC.by_plane("yz", BOX), (0, 0, 1), math.radians(90))
        np.testing.assert_allclose(s["axis"], (0, 1, 0), atol=1e-12)
        np.testing.assert_allclose(SEC.grip(s), (45, 20, 7), atol=1e-9)
        self.assertEqual(s["plane"], "free")

    def test_a_face(self):
        s = SEC.by_face((3, 4, 14), (0, 0, 2), {"skip": ["c1"]})
        self.assertEqual((s["at"], s["skip"]), (14, ["c1"]))
        self.assertEqual(SEC.kept(SEC.away(s), [[0, 0, 14], [0, 0, 15]]).tolist(), [True, False])

    def test_what_comes_from_a_file(self):
        self.assertIsNone(SEC.clean({"axis": [0, 0, 0], "at": 3}))
        self.assertIsNone(SEC.clean({"axis": [0, 0, 1], "at": float("nan")}))
        got = SEC.clean({"axis": [0, 0, 5], "at": 3, "plane": "x", "skip": ["c1", 4, "c1"], "nuevo": 1})
        self.assertEqual((got["axis"], got["plane"], got["skip"], got["on"], got["nuevo"]), ([0, 0, 1], "free", ["c1"], False, 1))
        self.assertEqual(SEC.clean_see({"c1": 0.01, "c2": 1, "c3": "x", "c4": 0.4}), {"c1": 0.1, "c4": 0.4})
        d = D.new_form()
        d["section"], d["see"] = "roto", {"c1": 0.5}
        self.assertEqual({k: v for k, v in D.clean(d).items() if k in SEC.KEYS}, {"see": {"c1": 0.5}})


class Cut(unittest.TestCase):
    def test_outline(self):
        m = np.eye(4)
        m[0, 3] = 100
        s = EX.rim([cube()], m, np.array([0, 0, 1.0, -4]))
        self.assertAlmostEqual(float(np.linalg.norm(s[:, 1] - s[:, 0], axis=1).sum()), 40)
        self.assertTrue(np.allclose(s[..., 2], 4) and s[..., 0].min() >= 100)
        self.assertEqual(len(EX.rim([cube()], m, np.array([0, 0, 1.0, -40]))), 0)

    def test_side_with_a_hole_in_the_mesh(self):
        p = cube()
        p["tri"] = p["tri"][:-1]                              # le falta un triángulo
        self.assertEqual((EX.solid([p]), EX.side([p]) != 0), (0, True))
        self.assertEqual(EX.side([p]), -EX.side([{**p, "tri": p["tri"][:, ::-1]}]))

    def test_touching(self):
        sc = SC.new_scene()
        SC.add_object(sc, cube(), "Cubo", oid="a")
        ray = (np.array([5.0, 5, 50]), np.array([0, 0, -1.0]))
        self.assertAlmostEqual(PK.pick_scene(sc, *ray)["point"][2], 10)
        sc["away"], sc["full"] = {"a": np.array([0, 0, 1.0, -4])}, True
        got = PK.pick_scene(sc, *ray)
        self.assertTrue(got["cap"])                           # la cara del corte, y no el fondo
        np.testing.assert_allclose(got["point"], (5, 5, 4))
        np.testing.assert_allclose(got["normal"], (0, 0, 1))
        self.assertIsNone(PK.pick_scene(sc, np.array([-20.0, 5, 8]), np.array([1.0, 0, 0])))      # por lo quitado se pasa
        self.assertNotIn("cap", PK.pick_scene(sc, np.array([-20.0, 5, 2]), np.array([1.0, 0, 0])))


class Step(unittest.TestCase):
    def test_a_step_that_calculates_nothing(self):
        s = Session(None)                                     # sin motor: si calculara, fallaría
        was = s.doc
        self.assertTrue(s.look("Vista en sección", SEC.with_section(s.doc, SEC.by_plane("xy", BOX))))
        self.assertEqual(D.first(s.doc), D.first(was))
        self.assertFalse(s.look("Lo mismo", copy.deepcopy(s.doc)))
        self.assertEqual(s.undo(), "Vista en sección")
        self.assertIs(s.doc, was)
        s.redo()
        self.assertEqual(s.doc["section"]["at"], 7)
        self.assertTrue(SEC.same_solid(was, s.doc))
        self.assertEqual(D.clean(copy.deepcopy(s.doc))["section"], s.doc["section"])

    def test_in_an_assembly(self):
        d = A.new()
        d["see"], d["section"] = {"c1": 0.3}, SEC.by_plane("yz", BOX)
        self.assertEqual(A.clean(d)["see"], {"c1": 0.3})


if __name__ == "__main__":
    unittest.main()
