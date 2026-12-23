"""Colores de trabajo y grupos de operaciones de FORMS (D-294): qué manda, qué pasa al cambiar la pieza y cómo salen."""
import collections
import copy
import os
import tempfile
import unittest

from forms import colors as C
from forms import doc as D
from forms import engine as E
from forms import gestures as G
from forms import out as OUT
from forms import session as SS
from tests import forms_parts as P

RED, BLUE, GREEN, PINK = "#E5636B", "#6AA8F0", "#8FCB62", "#F08CC0"


def board():
    """Una caja de 100 × 60 × 20 con dos agujeros en la tapa y un redondeo."""
    d = D.new_form("Tablero")
    p = D.first(d)
    G.draw_rect(p, "XY", (0, 0), (100, 60))
    D.add(p, "extrude", sketch="f1", distance=20.0)
    return d


class Cuentas(unittest.TestCase):
    """Sin motor: las caras son datos."""

    def part(self, **more):
        return {"color": "#B9BDC6", "features": [{"id": f"f{i}", "type": "hole"} for i in range(1, 7)], **more}

    faces = [{"names": ["f2/side/e1"], "body": "f2", "ref": {"names": ["f2/side/e1"]}, "center": [0, 0, 0]},
             {"names": ["f3/wall"], "body": "f2", "ref": {"names": ["f3/wall"]}, "center": [1, 0, 0]},
             {"names": ["f4/wall"], "body": "f2", "ref": {"names": ["f4/wall"]}, "center": [2, 0, 0]},
             {"names": ["f2/top", "f5/top"], "body": "f2", "ref": None, "center": [3, 0, 0]}]

    def who(self, p, painted=None):
        return C.of_faces(p, self.faces, painted)

    def test_the_most_concrete_wins(self):
        p = self.part()
        self.assertEqual(self.who(p), [("#B9BDC6", "piece")] * 4)
        C.set_body(p, "f2", GREEN)
        self.assertEqual({w for _, w in self.who(p)}, {"body"})
        g = C.make_group(p, ["f3", "f4"], "Agujeros")
        C.edit_group(p, g, color=BLUE)
        self.assertEqual(self.who(p)[1:3], [(BLUE, "group")] * 2)
        C.set_op(p, "f4", RED)
        self.assertEqual(self.who(p)[1:3], [(BLUE, "group"), (RED, "op")])
        C.set_faces(p, [2], PINK, self.faces)
        self.assertEqual(self.who(p)[2], (PINK, "face"))
        C.set_faces(p, [2], "", self.faces)
        self.assertEqual(self.who(p)[2], (RED, "op"))
        C.set_op(p, "f4", "")
        self.assertEqual(self.who(p)[2], (BLUE, "group"))
        with self.assertRaises(ValueError):                                    # sin referencia no se podría seguir
            C.set_faces(p, [3], RED, self.faces)

    def test_a_shared_face_is_of_the_last_one_painted(self):
        p = self.part()
        C.set_op(p, "f2", RED)
        self.assertEqual(self.who(p)[3], (RED, "op"))
        C.set_op(p, "f5", BLUE)
        self.assertEqual(self.who(p)[3], (BLUE, "op"))

    def test_groups_are_consecutive(self):
        p = self.part()
        self.assertEqual(C.runs(p, {"f1", "f3", "f4"}), [["f3", "f4"], ["f1"]])
        with self.assertRaises(ValueError):
            C.make_group(p, ["f1", "f3", "f4"], "No")
        self.assertNotIn("groups", p)
        a = C.make_group(p, ["f2", "f3", "f4", "f5"], "Uno")
        C.make_group(p, ["f3"], "Dos")                                         # sale del otro, que se queda con lo de delante
        self.assertEqual([(g["name"], g["ops"]) for g in C.groups(p)], [("Uno", ["f2"]), ("Dos", ["f3"])])
        C.ungroup(p, a)
        self.assertEqual([g["name"] for g in C.groups(p)], ["Dos"])
        self.assertEqual(len(p["features"]), 6)

    def test_bad_data_is_dropped(self):
        p = D.clean_part(self.part(paint={"ops": {"f1": "rojo", "f2": "#abcdef", "f99": RED}, "faces": [{"id": "c1"}, 3], "bodies": 4},
                                   groups=[{"id": "g1", "ops": ["f1", "f99"]}, "x", {"id": "g2", "ops": ["f77"]}, {"id": "g3", "ops": ["f1", "f2"]}]))
        self.assertEqual(p["paint"], {"ops": {"f2": "#ABCDEF"}, "bodies": {}, "faces": []})
        self.assertEqual([(g["id"], g["ops"]) for g in p["groups"]], [("g1", ["f1"]), ("g3", ["f2"])])

    def test_no_paint_no_change(self):
        """Una pieza sin colores se guarda y se calcula igual que siempre."""
        p = D.clean_part(self.part())
        self.assertFalse({"paint", "groups"} & set(p))
        self.assertNotIn("paint", D.plan(D.first(board())))


@unittest.skipUnless(P.HAS, P.WHY)
class ConMotor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.eng.close()

    def open(self):
        s = SS.Session(self.eng, board(), {"deflection": 0.2, "angle": 15})
        s.rebuild()
        for x in (30, 60):
            top = self.face(s, "f2/end")
            s.change("Agujero", lambda p, top=top, x=x: G.drill(p, top, (x, 30), 8.0, 15.0))
        return s

    @staticmethod
    def face(s, name):
        return next(f for f in s.shown["topology"]["faces"] if name in f["names"])

    def num(self, s, name):
        return s.shown["topology"]["faces"].index(self.face(s, name))

    @staticmethod
    def holes(s):
        return [f["id"] for f in s.part["features"] if f["type"] == "hole"]

    def of(self, s):
        return [c for c, _ in G.Shown(s.shown).colors(s.part)]

    def test_color_follows_its_face(self):
        s = self.open()
        self.assertFalse(s.failed)
        h1, _ = self.holes(s)
        i = self.num(s, "f2/end")
        s.change("Color", lambda p: C.set_faces(p, [i], RED, s.shown["topology"]["faces"], s.shown.get("painted")))
        self.assertEqual([c == RED for c in self.of(s)].count(True), 1)
        s.change("Medida", lambda p: D.get(p, "f2").update(distance=35.0))     # la tapa sube: sigue siendo la suya
        self.assertEqual(self.of(s)[self.num(s, "f2/end")], RED)
        s.change("Color", lambda p: C.set_op(p, h1, BLUE))
        got = collections.Counter(self.of(s))
        self.assertEqual((got[RED], got[BLUE]), (1, sum(any(n.startswith(h1 + "/") for n in f["names"]) for f in s.shown["topology"]["faces"])))
        self.assertGreaterEqual(got[BLUE], 1)
        s.undo()
        self.assertNotIn(BLUE, self.of(s))
        self.assertEqual(C.lost(s.part, s.shown["topology"]["faces"], s.shown["painted"]), [])

    def test_lost_face_is_told_and_not_moved(self):
        s = self.open()
        h1 = self.holes(s)[0]
        wall = next(i for i, f in enumerate(s.shown["topology"]["faces"]) if any(n.startswith(h1 + "/") for n in f["names"]))
        s.change("Color", lambda p: C.set_faces(p, [wall], RED, s.shown["topology"]["faces"], s.shown.get("painted")))
        s.change("Borrar", lambda p: p.update(features=[f for f in p["features"] if f["id"] != h1]))
        self.assertNotIn(RED, self.of(s))
        gone = C.lost(s.part, s.shown["topology"]["faces"], s.shown["painted"])
        self.assertEqual(len(gone), 1)
        self.assertEqual(len(gone[0]["at"]), 3)
        s.undo()                                                               # vuelve el agujero, y con él su color
        self.assertIn(RED, self.of(s))
        s.redo()
        s.change("Olvidar", lambda p: C.forget(p, {gone[0]["id"]}))
        self.assertEqual(C.lost(s.part, s.shown["topology"]["faces"], s.shown.get("painted")), [])

    def test_color_does_not_touch_the_solid(self):
        s = self.open()
        a = {k: v for k, v in s.shown["body"].items()}
        steps = D.plan(s.part)["steps"]
        s.change("Color", lambda p: [C.set_op(p, "f2", RED), C.set_faces(p, [0], BLUE, s.shown["topology"]["faces"])] and None)
        self.assertEqual(D.plan(s.part)["steps"], steps)
        self.assertEqual(s.shown["body"], a)

    def test_neighbours_are_not_needed(self):
        """El segundo agujero no necesita al primero aunque estén en la misma cara: ni se borra con él ni falla sin él."""
        s = self.open()
        h1, h2 = self.holes(s)
        self.assertEqual(D.uses(s.part, h1), [])
        self.assertTrue(D.uses(s.part, "f2"))
        s.change("Fuera", lambda p: D.get(p, h1).update(off=True))
        self.assertFalse(s.failed)

    def test_scene_is_one_mesh(self):
        s = self.open()
        C.set_op(s.part, self.holes(s)[0], BLUE)
        shown = G.Shown(s.shown)
        sc = shown.scene("#B9BDC6", part=s.part)[0]
        (mesh,), (mat,) = sc["meshes"].values(), sc["materials"].values()
        self.assertEqual(len(mesh["prims"]), 1)
        self.assertEqual(len(mesh["prims"][0]["tri"]), len(shown.tri))
        import cv2
        import numpy as np
        px = cv2.imdecode(np.frombuffer(sc["textures"][mat["maps"]["base"]]["data"], np.uint8), 1)[0]
        q, cols = mesh["prims"][0], [c for c, _ in shown.colors(s.part)]
        for t, f in zip(q["tri"], q["face"]):
            at = {int(u * len(px)) for u in q["uv"][t][:, 0]}
            self.assertEqual("#%02X%02X%02X" % tuple(int(v) for v in px[at.pop()][::-1]), cols[f])
            self.assertFalse(at)
        parts = G.by_color(q, cols)
        self.assertEqual({c for c, _ in parts}, set(cols))
        self.assertEqual(sum(len(x["tri"]) for _, x in parts), len(shown.tri))

    def test_goes_out(self):
        """STEP y GLB (y OBJ), con el color de cada cara, comprobado al volver a leerlos; en un ensamblaje, también."""
        s = self.open()
        h1, h2 = self.holes(s)
        faces = s.shown["topology"]["faces"]
        s.change("Color", lambda p: [C.edit_group(p, C.make_group(p, [h1, h2], "Agujeros"), color=BLUE), C.set_op(p, h2, GREEN),
                                     C.set_faces(p, [self.num(s, "f2/end")], RED, faces)] and None)
        want = collections.Counter()
        for c, f in zip(self.of(s), s.shown["topology"]["faces"]):
            want[c] += f["area"]
        self.assertEqual(set(want), {"#B9BDC6", RED, BLUE, GREEN})
        with tempfile.TemporaryDirectory() as t:
            tree = OUT.tree(s.doc, t)
            for ext in (".step", ".igs", ".glb", ".obj", ".3mf"):
                with self.subTest(ext):
                    OUT.save(self.eng, tree, os.path.join(t, "pieza" + ext))
            for fmt, ext in (("step", ".step"), ("iges", ".igs")):
                got = self.eng.call("back", {"format": fmt, "path": os.path.join(t, "pieza" + ext)})["solids"][0]["tints"]
                self.assertEqual(set(got), set(want), fmt)
                for c in want:
                    self.assertAlmostEqual(got[c], want[c], delta=1e-3 * want[c])
            from render3d import scene_glb as SG
            sc = SG.load(os.path.join(t, "pieza.glb"))[0]
            self.assertEqual({m["name"]: m["color"].upper() for m in sc["materials"].values()},
                             {"Tablero": "#B9BDC6", "Tablero · rojo": RED, "Tablero · azul": BLUE, "Tablero · verde": GREEN})

    def test_hidden_group(self):
        s = self.open()
        g = C.make_group(s.part, self.holes(s), "Agujeros")
        self.assertEqual(len(C.get_group(s.part, g)["ops"]), 4)                # cada uno con su croquis
        n = len(G.Shown(s.shown).tri)
        self.assertEqual(sum(len(p["tri"]) for m in G.Shown(s.shown).scene(part=s.part)[0]["meshes"].values() for p in m["prims"]), n)
        C.edit_group(s.part, g, hide=True)
        off = C.hidden(s.part, s.shown["topology"]["faces"])
        self.assertGreaterEqual(len(off), 2)
        self.assertLess(sum(len(p["tri"]) for m in G.Shown(s.shown).scene(part=s.part)[0]["meshes"].values() for p in m["prims"]), n)


if __name__ == "__main__":
    unittest.main()
