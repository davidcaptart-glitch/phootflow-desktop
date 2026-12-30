"""CINEMATICS sin ventana: el proyecto, los planos, por dónde va la cámara, y traer enlazado de RENDER, FORMS y un archivo."""
import json
import os
import tempfile
import unittest
from fractions import Fraction as F
from unittest import mock

import numpy as np

import cinematics.bring as BR
import cinematics.camera as C
import cinematics.film as X
import cinematics.model as M
import cinematics.ops as O
from cinematics.store import STORE
from render3d import lights as LT
from render3d import link as LNK
from render3d import motion as MO
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d import shots as SH


def box(sc, name="Caja", at=(0, 0, 0), size=100.0):
    m = np.eye(4)
    m[:3, 3] = at
    v = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * size / 2
    q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    p = SC.prim(v[np.array(q)].reshape(-1, 3), [[4 * i + a for a in t] for i in range(6) for t in ((0, 1, 2), (0, 2, 3))])
    p["mat"] = SC.add_material(sc, SC.material(name=name, color="#C04020"))
    return SC.add_object(sc, p, name, m)


def scene(*names):
    sc = SC.new_scene()
    for i, n in enumerate(names or ("Caja",)):
        box(sc, n, (i * 200, 50, 0))
    return sc


def render_scene(cfg, name="Lámpara", shots=2):
    """Una escena guardada en RENDER, con su luz, su fondo y sus cámaras."""
    d = SD.new_doc(name)
    b = SD.STORE.blobs(cfg, d["id"])
    SD.add_scene(d, scene("Pie", "Pantalla"), b)
    LT.apply(d, SD.resolve(d, b)[0], b, "product")
    sc = SD.resolve(d, b)[0]
    for i in range(shots):
        s = SH.new(sc, f"Cámara {i + 1}", [3000, 2000], 50 + 35 * i)
        s["view"]["yaw"] = 40.0 * i
        d["shots"].append(s)
    SD.STORE.save(cfg, d)
    return d


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = self.tmp.name
        self.doc = M.new_project()
        self.blobs = STORE.blobs(self.cfg, self.doc["id"])

    def bring_box(self, *names):
        return BR.add(self.doc, self.blobs, {"scene": scene(*names), "notes": [], "name": "Cosa", "source": {"kind": "file", "linked": False}})[0]

    def sc(self):
        return SD.resolve(self.doc["scene"], self.blobs)[0]


class Project(Case):
    def test_round_trip(self):
        self.bring_box()
        s = self.doc["shots"][0]
        O.set_move(self.doc, s["id"], "around")
        STORE.save(self.cfg, self.doc)
        got = STORE.load(self.cfg, self.doc["id"])
        self.assertEqual(M.to_json(got), M.to_json(self.doc))
        self.assertIsInstance(got["shots"][0]["dur"], F)
        with open(STORE.path_of(self.cfg, self.doc["id"]), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["shots"][0]["dur"], "4")

    def test_damaged_and_newer(self):
        d = M.normalize({"shots": [1, {"keys": []}, {"dur": "x", "keys": [{"t": "9", "view": {}}, {"t": 0, "view": {}, "id": "a"}, {"t": 1, "view": {}, "id": "a"}], "aim": "nadie", "raro": 7}]})
        s, = d["shots"]
        self.assertEqual((s["dur"], s["aim"], s["raro"]), (M.SHOT_DUR, "", 7))
        self.assertEqual([k["t"] for k in s["keys"]], [0, 1, 4])
        self.assertEqual(len({k["id"] for k in s["keys"]}), 3)
        for bad in ([], {"version": 99}, {"scene": {"version": 99}}):
            with self.assertRaises(M.CinemaError):
                M.normalize(bad)

    def test_closed_halfway_is_recovered(self):
        self.bring_box()
        STORE.save(self.cfg, self.doc)
        O.rename_shot(self.doc, self.doc["shots"][0]["id"], "Entrada")
        STORE.autosave(self.cfg, self.doc)
        p = STORE.path_of(self.cfg, self.doc["id"])
        os.utime(p, (1, 1))
        got = STORE.recover(self.cfg, self.doc["id"], STORE.load(self.cfg, self.doc["id"]), lambda: True)
        self.assertEqual(got["shots"][0]["name"], "Entrada")

    def test_undo(self):
        self.bring_box()
        ed = O.Editor(self.doc)
        ed.do("Plano", O.duplicate_shot, ed.doc["shots"][0]["id"])
        self.assertEqual(len(ed.doc["shots"]), 2)
        ed.undo()
        self.assertEqual(len(ed.doc["shots"]), 1)
        ed.redo()
        self.assertEqual(M.duration(ed.doc), 8)


class Camera(Case):
    def setUp(self):
        super().setUp()
        self.mid = self.bring_box("Una", "Dos")
        self.s = self.doc["shots"][0]

    def look(self, t):
        return C.at(self.doc, t, self.sc())

    def eye(self, t):
        return SH.camera(self.look(t)).eye()

    def test_first_shot_sees_everything(self):
        cam = SH.camera(self.look(0))
        p, v = cam.matrices(16 / 9)
        lo, hi = SC.bbox(self.sc())
        q = np.array([[x, y, z, 1] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) @ (p @ v).T
        self.assertLess(np.abs(q[:, :2] / q[:, 3:]).max(), 1)

    def test_sideways_keeps_it_in_the_picture(self):
        """Lo que estaba en medio sigue dentro del encuadre de principio a fin, y repetirlo no lo va corriendo."""
        goal = np.array([*SH.camera(self.look(0)).target, 1])
        for _ in range(3):
            O.set_move(self.doc, self.s["id"], "side")
        for t in (0, 4):
            p, v = SH.camera(self.look(t)).matrices(16 / 9)
            q = p @ v @ goal
            self.assertAlmostEqual(abs(q[0] / q[3]), .45, places=6)

    def test_blur_takes_more_samples(self):
        self.assertEqual(X.samples(self.doc, "draft"), X.SAMPLES["draft"])
        self.s["keys"][0]["fstop"] = 2.0
        self.assertEqual((X.samples(self.doc, "draft"), X.samples(self.doc, "normal", self.s["id"])), (X.BLUR["draft"], X.BLUR["normal"]))

    def test_moves(self):
        a = self.eye(0)
        goal = SH.camera(self.look(0)).target
        for move in M.MOVES:
            O.set_move(self.doc, self.s["id"], move, target=M.objects(self.doc)[0]["id"])
            at = (self.eye(0) + self.eye(4)) / 2 if move == "side" else self.eye(0)
            self.assertTrue(np.allclose(at, a, atol=1e-6), move)                   # todos salen de donde estaba; «De lado» pasa por ahí a la mitad
        O.set_move(self.doc, self.s["id"], "in")
        self.assertAlmostEqual(np.linalg.norm(self.eye(4) - goal) / np.linalg.norm(a - goal), .6, 6)
        O.set_move(self.doc, self.s["id"], "in", way=-1)
        self.assertGreater(np.linalg.norm(self.eye(4) - goal), np.linalg.norm(a - goal))
        O.set_move(self.doc, self.s["id"], "around")
        self.assertAlmostEqual(np.dot((self.eye(4) - goal)[[0, 2]], (a - goal)[[0, 2]]), 0, 3)       # un cuarto de vuelta
        for t in np.linspace(0, 4, 17):
            self.assertAlmostEqual(np.linalg.norm(self.eye(F(t)) - goal), np.linalg.norm(a - goal), 3)   # sin acercarse por el camino
        O.set_move(self.doc, self.s["id"], "side")
        d = self.eye(4) - a
        self.assertAlmostEqual(d[1], 0, 6)
        self.assertGreater(np.linalg.norm(d), 10)
        O.set_move(self.doc, self.s["id"], "still")
        self.assertTrue(np.allclose(self.eye(3), a))

    def test_passes_each_point_on_time(self):
        """Con cualquier curva, a la hora de cada punto la cámara está en él."""
        O.set_move(self.doc, self.s["id"], "in")
        k = O.add_key(self.doc, self.s["id"], 1, {**self.s["keys"][0]["view"], "yaw": 70.0})
        O.add_key(self.doc, self.s["id"], F(7, 2), {**self.s["keys"][0]["view"], "yaw": -30.0})
        self.assertEqual(self.s["move"], "hand")
        for e in ("linear", "smooth", "bounce", [.1, .9, .3, 1.2]):
            O.set_ease(self.doc, self.s["id"], e)
            for k in self.s["keys"]:
                want = SH.camera(C.as_shot(self.doc, self.s, k)).eye()
                got = SH.camera(C.look(self.doc, self.s, k["t"])).eye()
                self.assertTrue(np.allclose(want, got, atol=1e-4), (e, k["t"]))

    def test_no_stop_in_the_middle(self):
        """Suave arranca y frena, pero no se para en los puntos de en medio."""
        O.set_move(self.doc, self.s["id"], "around")
        v = [np.linalg.norm(self.eye(F(t + 1, 25)) - self.eye(F(t, 25))) for t in range(100)]
        self.assertLess(v[0], max(v) * .1)
        self.assertLess(v[-1], max(v) * .1)
        self.assertGreater(v[50], max(v) * .8)

    def test_same_as_render_between(self):
        a, b = (SH.new(self.sc(), "", [1920, 1080], f, {**self.s["keys"][0]["view"], "yaw": y}) for f, y in ((35, 0), (85, 60)))
        for t in (0, .3, .5, 1):
            self.assertEqual(MO.between([a, b], t)["view"], MO.along([a, b], t * t * (3 - 2 * t))["view"])

    def test_aims_and_focuses(self):
        n = next(n for n in self.doc["scene"]["nodes"] if n["name"] == "Dos")
        O.set_move(self.doc, self.s["id"], "side")
        O.set_target(self.doc, self.s["id"], aim=n["id"], focus_on=n["id"])
        want = C.center(self.sc(), n["id"])
        for t in (0, 1, 4):
            s = self.look(t)
            cam = SH.camera(s)
            to = want - cam.eye()
            self.assertGreater(np.dot(to / np.linalg.norm(to), -cam.axes()[2]), 1 - 1e-9)
            self.assertTrue(np.allclose(s["focus"], want))
        with self.assertRaises(M.CinemaError):
            O.set_target(self.doc, self.s["id"], aim="nadie")

    def test_times(self):
        O.set_move(self.doc, self.s["id"], "around")
        O.set_dur(self.doc, self.s["id"], 6)
        self.assertEqual([k["t"] for k in self.s["keys"]], [0, 3, 6])
        O.move_key(self.doc, self.s["id"], self.s["keys"][1]["id"], 99)
        self.assertEqual(self.s["keys"][1]["t"], F(149, 25))
        O.set_dur(self.doc, self.s["id"], F(1, 25))
        self.assertEqual(self.s["dur"], F(1, 5))
        ts = [k["t"] for k in self.s["keys"]]
        self.assertEqual(ts, sorted(set(ts)))
        self.assertLessEqual(ts[-1], self.s["dur"])
        while len(self.s["keys"]) > 1:
            O.remove_key(self.doc, self.s["id"], self.s["keys"][-1]["id"])
        with self.assertRaises(M.CinemaError):
            O.remove_key(self.doc, self.s["id"], self.s["keys"][0]["id"])

    def test_shots_in_order(self):
        b = O.duplicate_shot(self.doc, self.s["id"])
        O.set_dur(self.doc, b["id"], 2)
        self.assertEqual((M.duration(self.doc), M.start(self.doc, b["id"]), M.frames(self.doc)), (6, 4, 150))
        self.assertIs(M.shot_at(self.doc, F(99, 25))[0], self.s)
        self.assertEqual(M.shot_at(self.doc, 4), (b, 0))
        self.assertEqual(M.shot_at(self.doc, 100), (b, 2))
        O.place_shot(self.doc, b["id"], 0)
        self.assertIs(self.doc["shots"][0], b)
        O.remove_shot(self.doc, b["id"])
        self.assertEqual(self.doc["shots"], [self.s])

    def test_lens_and_format_keep_the_subject(self):
        O.set_move(self.doc, self.s["id"], "in")
        half = [SH.camera(C.as_shot(self.doc, self.s, k)).half for k in self.s["keys"]]
        O.set_lens(self.doc, self.s["id"], focal=100, fstop=2.8)
        self.assertTrue(np.allclose(half, [SH.camera(C.as_shot(self.doc, self.s, k)).half for k in self.s["keys"]]))
        self.assertEqual({(k["focal"], k["fstop"]) for k in self.s["keys"]}, {(100, 2.8)})
        O.set_format(self.doc, 1080, 1920)
        self.test_first_shot_sees_everything_tall()

    def test_first_shot_sees_everything_tall(self):
        p, v = SH.camera(self.look(0)).matrices(self.doc["w"] / self.doc["h"])
        self.assertLess(np.abs((np.array([*C.center(self.sc(), M.objects(self.doc)[0]["id"]), 1]) @ (p @ v).T)[:2]).max(), 200)


class Bring(Case):
    def test_whole_scene(self):
        r = render_scene(self.cfg)
        row, = BR.rows(self.cfg, "scene")
        mid, notes = BR.add(self.doc, self.blobs, BR.read(self.cfg, row))
        self.assertEqual(notes, [])
        self.assertEqual(self.doc["name"], "Lámpara")
        self.assertEqual([s["name"] for s in self.doc["shots"]], ["Cámara 1", "Cámara 2"])
        self.assertEqual(self.doc["shots"][1]["keys"][0]["focal"], 85)
        a, b = SD.resolve(r, SD.STORE.blobs(self.cfg, r["id"]))[0], self.sc()
        self.assertEqual(len(a["lights"]), len(b["lights"]))
        self.assertEqual(a["env"], b["env"])
        self.assertTrue(np.allclose(SC.bbox(a), SC.bbox(b)))                       # en su sitio, no recolocada
        self.assertEqual(SC.problems(b), [])
        self.assertEqual(BR.state(self.cfg, self.doc, mid), "ok")
        d = M.normalize(json.loads(json.dumps(M.to_json(self.doc))))               # y entera después de guardarla
        self.assertEqual(d["scene"]["lights"], self.doc["scene"]["lights"])

    def test_scene_changes_and_you_decide(self):
        r = render_scene(self.cfg)
        row, = BR.rows(self.cfg, "scene")
        mid, _n = BR.add(self.doc, self.blobs, BR.read(self.cfg, row))
        r["shots"].pop()
        r["name"] = "Otro nombre"
        SD.STORE.save(self.cfg, r)
        self.assertEqual(BR.state(self.cfg, self.doc, mid), "ok")                  # las cámaras y el nombre no se ven aquí
        O.set_target(self.doc, self.doc["shots"][0]["id"], focus_on=next(n["id"] for n in self.doc["scene"]["nodes"] if n["name"] == "Pantalla"))
        mine = self.doc["scene"]["lights"][0]
        mine.update(own=True, ev=2.0)
        SD.remove_nodes(r, [n["id"] for n in r["nodes"] if n["name"] == "Pantalla"])
        r["lights"][0]["ev"], r["lights"][1]["ev"] = -1.0, -1.0
        SD.STORE.save(self.cfg, r)
        self.assertEqual(BR.state(self.cfg, self.doc, mid), "modified")
        self.assertIn("Pantalla", [n["name"] for n in self.doc["scene"]["nodes"]])  # nada cambia solo
        notes = BR.update(self.doc, self.blobs, mid, BR.read(self.cfg, BR.source(self.doc, mid)))
        self.assertEqual(BR.state(self.cfg, self.doc, mid), "ok")
        self.assertTrue(any("Pantalla" in n for n in notes))
        self.assertTrue(any("enfocaba" in n for n in notes))
        ev = {li["src"]: li["ev"] for li in self.doc["scene"]["lights"]}
        self.assertEqual((ev[r["lights"][0]["id"]], ev[r["lights"][1]["id"]]), (2.0, -1.0))       # la luz tocada aquí se queda
        self.assertEqual(len(self.doc["shots"]), 2)
        os.remove(row["path"])
        self.assertEqual(BR.state(self.cfg, self.doc, mid), "missing")
        self.assertEqual(SC.problems(self.sc()), [])                               # y aquí sigue entera
        BR.unlink(self.doc, mid)
        self.assertEqual(BR.state(self.cfg, self.doc, mid), "copied")

    def test_second_thing_goes_beside(self):
        self.bring_box()
        lights = len(self.doc["scene"]["lights"])
        self.assertGreater(lights, 0)                                              # lo primero que llega trae luz
        self.assertIsNotNone(LT.backdrop(self.doc["scene"]))
        render_scene(self.cfg)
        row, = BR.rows(self.cfg, "scene")
        _mid, notes = BR.add(self.doc, self.blobs, BR.read(self.cfg, row))
        self.assertEqual(len(self.doc["scene"]["lights"]), lights)
        self.assertIn("luces", notes[0])
        self.assertEqual(sum(n.get("role") == "backdrop" for n in self.doc["scene"]["nodes"]), 1)
        a, b = M.objects(self.doc)
        self.assertGreater(C.box(self.sc(), b["id"])[0][0], C.box(self.sc(), a["id"])[1][0])
        self.assertEqual(len(self.doc["shots"]), 1)

    def test_from_forms(self):
        """Una pieza llega por el enlace de RENDER, sin repetirlo."""
        got = {"scene": scene("Engranaje"), "notes": [], "sig": "1", "name": "Engranaje", "source": {"kind": "part", "path": "x.pfpart", "project": "p", "linked": True, "sig": "1"}}
        with mock.patch.object(LNK, "read", return_value=got):
            mid, _n = BR.add(self.doc, self.blobs, BR.read(self.cfg, {"kind": "part"}))
        with mock.patch.object(LNK, "_now", return_value="2"):
            self.assertEqual(BR.state(self.cfg, self.doc, mid), "modified")
        with mock.patch.object(LNK, "_now", side_effect=LookupError):
            self.assertEqual(BR.state(self.cfg, self.doc, mid), "missing")

    def test_file(self):
        p = os.path.join(self.cfg, "caja.obj")
        with open(p, "w") as f:
            f.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        with self.assertRaises(ValueError):
            BR.add_file(self.doc, self.blobs, p)
        mid, _n = BR.add_file(self.doc, self.blobs, p, "cm")
        self.assertEqual(BR.source(self.doc, mid)["kind"], "file")
        self.assertEqual(BR.state(self.cfg, self.doc, mid), "ok")

    def test_remove(self):
        self.bring_box("Una", "Dos")
        n = next(n for n in self.doc["scene"]["nodes"] if n["name"] == "Dos")
        O.set_target(self.doc, self.doc["shots"][0]["id"], aim=n["id"])
        BR.remove(self.doc, [n["id"]])
        self.assertEqual(self.doc["shots"][0]["aim"], "")

    def test_import_from_outside_with_its_geometry(self):
        self.bring_box()
        STORE.save(self.cfg, self.doc)
        with tempfile.TemporaryDirectory() as other:
            d = STORE.import_file(other, STORE.path_of(self.cfg, self.doc["id"]))
            self.assertEqual(SD.resolve(d["scene"], STORE.blobs(other, d["id"]))[1], [])


if __name__ == "__main__":
    unittest.main()
