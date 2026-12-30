"""El cálculo de resistencia de ENGINEERING (D-552): la pieza y sus caras, el encargo, lo que se dice del resultado y el informe; y, si están las piezas del cálculo, una
barra de verdad de principio a fin. La batería entera va aparte (`python -m engineering.battery`)."""
import os
import shutil
import tempfile
import threading
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np

import engineering.case as C
import engineering.materials as MA
import engineering.mesher as MS
import engineering.strength as ST
import engineering.study as S
from cinematics.model import CinemaError
from render3d import scene as SC

BOX = np.array([[x, y, z] for x in (0, 60) for y in (0, 10) for z in (0, 20)], float)
TRI = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])


def scene(pos=BOX, tri=TRI, m=None):
    sc = SC.new_scene()
    mat = SC.add_material(sc, SC.material())
    p = SC.prim(np.asarray(pos)[tri].reshape(-1, 3), np.arange(tri.size).reshape(-1, 3), mat=mat)      # cada triángulo con sus puntos, como llega de Forms
    return sc, SC.add_object(sc, p, "Barra", m)


def ready(pc, newtons=100.0, way="down"):
    c = MA.confirm(MA.take(C.new(), "S235"))
    c = S.touch(c, pc, "holds", pc.off + [0, 5, 10], [-1, 0, 0])
    c = S.touch(c, pc, "forces", pc.off + [60, 5, 10], [1, 0, 0])
    c["forces"][0].update(newtons=newtons, dir=way)
    return c


def result(calm=(100.0, 101.0, 101.5), peaks=(100.0, 101.0, 101.5), move=.05, limit=235.0, top="", inner=""):
    m = dict(loads=(0, -100, 0), reactions=(0, 100, 0), move=move, size=60.0, limit=limit, applied=100.0)
    v = [ST.TR.judge(ST.TR.Measured(peaks=tuple(p), singular=("ahí",) if x else (), **m)) for p, x in ((peaks, top), (calm, inner))]
    a, b = ({"ok": x.ok, "why": list(x.why), "change": x.change, "margin": x.margin} for x in v)
    k = np.arange(len(BOX))
    return {"verdict": a, "rest": b, "peaks": list(peaks), "calm": list(calm), "spots": {"top": top, "calm": inner}, "move": move, "meshes": [{"tets": 10 ** i} for i in (2, 3, 4)], "volume": 12000.0, "top_at": [0, 0, 0],
            "calm_at": [30, 10, 10], "loads": [0, -100, 0], "reactions": [0, 100, 0], "pos": BOX, "tri": TRI, "moves": np.outer(k / 7, [0, -move, 0]), "mises": k / 7 * peaks[-1],
            "away": k > 3, "engine": "1"}


class Piece(unittest.TestCase):
    def test_a_piece_comes_closed_and_faces_are_kept_by_place(self):
        turn = np.eye(4)
        turn[:3, :3] = [[0, 0, 1], [1, 0, 0], [0, 1, 0]]
        turn[:3, 3] = [500, 7, -3]
        for m in (None, turn):
            sc, nid = scene(m=m)
            pc = S.piece(sc, nid)
            self.assertTrue(MS.closed(pc.tri))
            self.assertAlmostEqual(MS.volume(pc.pos, pc.tri), 12000)
            r = np.eye(4) if m is None else m
            at, n = r[:3, :3] @ [60, 5, 10] + r[:3, 3], r[:3, :3] @ [1, 0, 0]
            s = S.spot(pc, at, n)
            self.assertTrue(np.allclose(s["at"], [60, 5, 10]))
            self.assertAlmostEqual(S.about(pc, S.face_of(pc, s))[2], 200)

    def test_a_face_that_is_gone_is_asked_again(self):
        sc, nid = scene()
        c = ready(S.piece(sc, nid))
        self.assertEqual(S.missing(c, S.piece(sc, nid)), [])
        sc2, _i = scene(BOX * [2, 1, 1])
        far = S.piece(sc2, _i)
        self.assertIn("volver a elegir una cara que ya no está", S.missing(c, far))
        self.assertEqual(S.key(c, far), "")

    def test_a_mirrored_piece_keeps_its_volume(self):
        m = np.diag([-1.0, 1, 1, 1])
        sc, nid = scene(m=m)
        pc = S.piece(sc, nid)
        self.assertAlmostEqual(MS.volume(pc.pos, pc.tri), 12000)

    def test_corners_that_point_inwards(self):
        import engineering.battery as B
        ell = B.prism([(0, 0), (60, 0), (60, 12), (12, 12), (12, 60), (0, 60)], 12)
        got = MS.corners(*ell)
        self.assertEqual(len(got), 1)
        self.assertTrue(np.allclose(got[0][:, :2], 12))
        self.assertAlmostEqual(MS.to_lines(np.array([15., 16, 6]), got), 5)
        self.assertEqual(len(MS.corners(BOX, TRI)), 0)
        t = np.linspace(0, 2 * np.pi, 49)[:-1]
        self.assertEqual(len(MS.corners(*B.prism([(0, 0), (60, 0), (60, 60), (0, 60)], 8, [[(30 + 10 * np.cos(a), 30 + 10 * np.sin(a)) for a in t]]))), 0)      # un agujero, no

    def test_touching(self):
        sc, nid = scene()
        pc = S.piece(sc, nid)
        c = ready(pc)
        with self.assertRaises(CinemaError):
            S.touch(c, pc, "forces", [0, 5, 10], [-1, 0, 0])          # ahí está sujeta
        self.assertEqual(S.touch(c, pc, "holds", [0, 2, 3], [-1, 0, 0])["holds"], [])
        for way, v in (("down", [0, -100, 0]), ("push", [-100, 0, 0]), ("pull", [100, 0, 0])):
            self.assertTrue(np.allclose(S.vector(pc, {**c["forces"][0], "dir": way}), v))

    def test_nothing_is_calculated_with_what_is_not_confirmed(self):
        sc, nid = scene()
        pc = S.piece(sc, nid)
        c = ready(pc)
        k = S.key(c, pc)
        self.assertTrue(k)
        loose = C.put(c, "material", "limit", 300, "ficha")
        self.assertIn(C.MATERIAL["limit"][0], S.missing(loose, pc))
        self.assertEqual(S.key(loose, pc), "")
        c["forces"][0]["newtons"] = None
        self.assertEqual(S.missing(c, pc), ["cuánta fuerza"])
        self.assertNotEqual(S.key(ready(pc, 101), pc), k)
        self.assertEqual(S.key(ready(pc), pc), k)                     # lo mismo, la misma huella

    def test_an_open_piece_says_so(self):
        sc, nid = scene(tri=TRI[:-1])
        pc = S.piece(sc, nid)
        with self.assertRaises(CinemaError):
            S.order(ready(pc), pc)

    def test_materials_are_only_proposed(self):
        for k in MA.TABLE:
            c = MA.take(C.new(), k)
            self.assertFalse(any(x["ok"] for x in c["material"]["values"].values()))
            self.assertTrue(all(x["source"] for x in c["material"]["values"].values() if x["v"] is not None))
        self.assertIsNone(MA.take(C.new(), "aluminio")["material"]["values"]["limit"]["v"])


class Words(unittest.TestCase):
    def setUp(self):
        sc, nid = scene()
        self.pc = S.piece(sc, nid)
        self.c = ready(self.pc)

    def test_what_is_said(self):
        for r, kind, near, margin in ((result(), "ok", False, True), (result(peaks=(100, 130, 170)), "warn", True, True), (result((100, 130, 170), (100, 130, 170)), "warn", False, False),
                                      (result((300, 303, 304), (300, 303, 304)), "error", False, False), (result((400, 500, 700), (400, 500, 700)), "error", True, False),
                                      (result(move=5), "warn", False, False), (result(top="hold"), "warn", True, True), (result(top="corner", inner="corner"), "warn", False, False),
                                      (result((300, 303, 304), (300, 303, 304), top="corner", inner="corner"), "warn", False, False)):
            s = S.say(self.c, r)
            self.assertEqual((s["kind"], s["near"], s["margin"] is not None), (kind, near, margin), s)
        self.assertIn("malla más fina", S.say(self.c, result((100, 130, 170), (100, 130, 170)))["more"])
        self.assertNotIn("malla más fina", S.say({**self.c, "level": "fine"}, result((100, 130, 170), (100, 130, 170)))["more"])
        s = S.say(self.c, result(peaks=(100, 130, 170)))
        self.assertIn("Fuera de la sujeción", s["head"])
        self.assertAlmostEqual(s["margin"], 235 / 101.5)

    def test_the_report_always_says_it_is_not_certified(self):
        import engineering.sheet as SH
        from PySide6.QtGui import QGuiApplication, QPainter
        from PySide6.QtWidgets import QApplication
        self.app = QGuiApplication.instance() or QApplication([])
        said, real = [], QPainter.drawText
        QPainter.drawText = lambda p, r, f, t: (said.append(t), real(p, r, f, t))[1]
        try:
            n = len(SH.images(.3, "A4", "Prueba", self.c, self.pc, result(peaks=(100, 130, 170)), None, ("Tensión", "0", "1"), "", [k for k, _n in SH.PARTS]))
        finally:
            QPainter.drawText = real
        text = "\n".join(said)
        self.assertGreaterEqual(n, 1)
        for x in ("Orientativo, no certificado", "Fuera de la sujeción", "Cansancio", "peso de la propia pieza"):
            self.assertIn(x, text)
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "i.pdf")
        SH.pdf(p, "Carta", "Prueba", self.c, self.pc, result(), None, ("Tensión", "0", "1"))
        with open(p, "rb") as f:
            self.assertEqual(f.read(5), b"%PDF-")

    def test_results_are_kept_by_what_decides_them(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        k = S.key(self.c, self.pc)
        self.assertIsNone(S.load(d, k))
        S.save(d, k, result(), {"project": "p", "part": "x"})
        self.assertEqual(S.load(d, k)["move"], .05)
        self.assertEqual([r["key"] for r in S.before(d, "p", "x")], [k])
        self.assertEqual(S.before(d, "otro", "x"), [])

    def test_the_drawing(self):
        sc, _n = scene()
        r = result()
        out = S.result_scene(sc, self.pc, self.c, r, "mises", S.exaggerate(r))
        self.assertEqual(len(out["nodes"]), 1)
        self.assertEqual(S.shade(np.array([0., 50, 500]), 100, "mises").tolist(), [0, .5, 1])
        self.assertEqual(S.shade(np.array([1., 5, 9]), 1, "margin").tolist(), [1, 0, 0])
        self.assertEqual(len(S.edges(self.pc)), 12)
        self.assertEqual([S.num(v) for v in (4800, 0, .1912, 210000, 1.6)], ["4 800", "0", "0,191", "210 000", "1,6"])


@unittest.skipIf(ST.missing(), "faltan las piezas del cálculo")
class Real(unittest.TestCase):
    def setUp(self):
        sc, nid = scene()
        self.pc = S.piece(sc, nid)

    def test_a_bar_that_is_pulled(self):
        import engineering.solver as SO
        self.assertEqual(SO.VERSION, ST.VERSION)
        o = S.order({**ready(self.pc, 20000, "pull"), "level": "fast"}, self.pc)
        r = ST.Job(self.pc.pos, self.pc.tri, **o).run()
        self.assertAlmostEqual(float(np.median(r["mises"][r["away"]])), 100, delta=2)      # 20 000 N entre 200 mm²
        self.assertAlmostEqual(r["reactions"][0], -20000, delta=20)
        self.assertEqual(len(r["pos"]), len(r["mises"]))
        n, _a = MS.normals(r["pos"], r["tri"])
        self.assertGreater(MS.volume(r["pos"], r["tri"]), 11900)       # las caras miran hacia fuera

    def test_a_sharp_corner_is_never_trusted(self):
        """La batería lo cazó: una vez la cifra pareció asentarse por casualidad."""
        import engineering.battery as B
        pos, tri = B.prism([(0, 0), (60, 0), (60, 12), (12, 12), (12, 60), (0, 60)], 12)
        c, (n, _a) = pos[tri].mean(1), MS.normals(pos, tri)
        r = ST.study(pos, tri, {"young": 210000, "poisson": .3, "limit": 1e6}, [{"seed": int(np.flatnonzero(c[:, 1] > 59.9)[0])}],
                     [{"seed": int(np.flatnonzero(c[:, 0] > 59.9)[0]), "force": [0, -500, 0]}], "fast")
        self.assertEqual(r["spots"], {"top": "corner", "calm": "corner"})
        self.assertFalse(r["verdict"].ok or r["rest"].ok)

    def test_it_can_be_cancelled(self):
        o = S.order({**ready(self.pc), "level": "fine"}, self.pc)
        j = ST.Job(self.pc.pos, self.pc.tri, **o)
        threading.Timer(1.5, j.cancel).start()
        with self.assertRaisesRegex(RuntimeError, "Cancelado"):
            j.run()
        self.assertFalse(os.path.exists(j.folder))


if __name__ == "__main__":
    unittest.main()
