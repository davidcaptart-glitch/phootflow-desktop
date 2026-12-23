"""SCULPT · tornear un perfil y extruir un trazo de VECTOR: medidas, eje, cambios del dibujo y guardar."""
import math
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
import vector_model as VM  # noqa: E402
from sculpt import brush as B  # noqa: E402
from sculpt import doc as D  # noqa: E402
from sculpt import lathe as LA  # noqa: E402
from sculpt import mesh as M  # noqa: E402
from sculpt import source as S  # noqa: E402
from sculpt import store as ST  # noqa: E402
from tests import sculpt_drawing as SD  # noqa: E402

PX = S.PX_MM
ARC = np.linspace(-math.pi / 2, math.pi / 2, 60)


def drawing(path, *nodes):
    d = VM.new_document(400, 400, "d")
    d["root"]["children"] = [SD.layer(f"Capa {i}", n) for i, n in enumerate(nodes)]
    VM.save(d, path)
    return d


def curve(*pts, closed=False):
    return [{"nodes": [VM.corner(x, y) for x, y in pts], "closed": closed}]


class TestTorno(unittest.TestCase):
    def turned(self, pts, closed=False, axis="auto", h=2.0):
        m = LA.lathe([{"pts": pts, "closed": closed}], axis, h)
        r = M.report(m["pos"], m["tri"])
        self.assertEqual((r["closed"], r["pieces"], r["cuts"]), (True, 1, 0))
        return m, r

    def test_medidas(self):
        cylinder = math.pi * 400 * 50
        for pts, closed, axis, want in (([[0, 0], [20, 0], [20, 50], [0, 50]], False, "auto", cylinder),
                                        ([[7, 0], [27, 0], [27, 50], [7, 50]], True, "left", cylinder),
                                        ([[-20, 0], [-20, 50], [0, 50], [0, 0]], True, "right", cylinder),
                                        (np.c_[30 * np.cos(ARC), 30 * np.sin(ARC)].tolist(), False, "auto", 4 / 3 * math.pi * 27000)):
            m, r = self.turned(pts, closed, axis)
            self.assertAlmostEqual(r["volume"] / want, 1, delta=0.01)
            self.assertAlmostEqual(np.ptp(m["pos"][:, 0]), np.ptp(m["pos"][:, 2]), delta=0.2)       # redonda
        _m, r = self.turned([[0, 0], [30, 5], [40, 40], [37, 40], [27, 8], [0, 3]], True)            # un cuenco: hueco de verdad
        self.assertLess(r["volume"], 40_000)

    def test_el_eje_que_toca(self):
        half = [[0, 0], [25, 0], [35, 30], [12, 60], [18, 80]]
        for pts, closed, want in ((half, False, "left"), ([[-x, y] for x, y in half], False, "right"), (half[::-1], False, "left"),
                                  ([[0, 0], [30, 0], [30, 9], [12, 40], [0, 40]], True, "left"),
                                  ([[-20, 0], [20, 0], [30, 30], [0, 50], [-30, 30]], True, "center")):
            self.assertEqual(LA.guess([{"pts": pts, "closed": closed}]), want)

    def test_una_recta_sobre_el_eje_se_explica(self):
        with self.assertRaisesRegex(ValueError, "no encierra nada"):
            LA.lathe([{"pts": [[5, 0], [5, 40]], "closed": False}], "left", 2.0)


class TestEnLaFigura(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "d.pfvector")
        self.draw = drawing(self.path, VM.path(curve((200, 100), (260, 150), (240, 300), (200, 300)), SD.line("#AA3322", 3), "Jarrón"))
        self.m = D.Model(D.new_doc("x"))

    def test_torneada_con_su_color_su_eje_y_su_dibujo(self):
        d = S.read(self.path, by="profile")
        pid, = self.m.add_lathe(d)
        p, m = self.m.doc["parts"][0], self.m.mesh(pid)
        self.assertEqual((p["name"], p["color"], p["own"]["axis"]), ("Jarrón", "#AA3322", "left"))
        self.assertAlmostEqual(np.ptp(m["pos"][:, 0]), 120 * PX, delta=0.2)
        self.assertAlmostEqual(m["pos"][:, 0].mean(), 0, delta=0.3)                 # el eje, en el medio de la mesa
        self.assertAlmostEqual(np.ptp(m["pos"][:, 1]), 200 * PX, delta=0.05)
        self.m.turn(pid, "right")
        self.assertAlmostEqual(self.m.mesh(pid)["pos"][:, 0].mean(), 60 * PX, delta=0.3)
        self.m.turn(pid, "left")
        self.m.change(pid, depth=5.0)
        # el dibujo cambia: sin esculpir se rehace, esculpida no se toca
        node = self.draw["root"]["children"][0]["children"][0]
        node["subs"][0]["nodes"][1]["p"][0] = 300
        VM.save(self.draw, self.path)
        d = S.read(self.path, by="profile")
        self.assertEqual(D.changes(self.m.doc, d)["shape"], [pid])
        self.assertIn("perfil al día", self.m.refresh(d)[0])
        self.assertAlmostEqual(np.ptp(self.m.mesh(pid)["pos"][:, 0]), 200 * PX, delta=0.3)
        self.assertAlmostEqual(self.m.mesh(pid)["pos"][:, 2].mean(), 5, delta=0.3)
        self.assertEqual(D.changes(self.m.doc, d), {"color": [], "shape": [], "gone": [], "new": []})

    def test_guardar_dañarse_y_volver(self):
        pid, = self.m.add_lathe(S.read(self.path, by="profile"))
        start = self.m.mesh(pid)["pos"].copy()
        s = B.Sculptor(self.m, pid)
        s.stroke(B.Brush("inflate", 10, 1.0), start[start[:, 2].argmax()], (0, 0, 1)).end()
        ST.save(self.tmp.name, self.m)
        n, notes = ST.open(self.tmp.name, self.m.doc["id"])
        self.assertEqual(notes, "")
        np.testing.assert_allclose(n.mesh(pid)["pos"], self.m.mesh(pid)["pos"], atol=1e-4)
        self.m.from_rings(pid)
        np.testing.assert_allclose(self.m.mesh(pid)["pos"], start)

    def test_extruir_un_trazo_fino(self):
        drawing(self.path, VM.path(curve((100, 200), (200, 120), (300, 200)), SD.line("#0055CC", 1), "Raya"),
                VM.path(curve((100, 300), (300, 300)), SD.line("#00AA55", 20), "Gruesa"))
        d = S.read(self.path, by="stroke")
        thin, thick = self.m.add_ribbon(d, 8.0)
        for pid, wide in ((thin, S.THIN), (thick, 20 * PX)):
            m, p = self.m.mesh(pid), D.get(self.m.doc, pid)
            r = M.report(m["pos"], m["tri"])
            self.assertEqual((r["closed"], r["pieces"], r["cuts"]), (True, 1, 0))
            self.assertAlmostEqual(np.ptp(m["pos"][:, 2]), 8, delta=0.05)
            long = sum(math.dist(a, b) for a, b in {thin: (((100, 200), (200, 120)), ((200, 120), (300, 200))), thick: (((100, 300), (300, 300)),)}[pid]) * PX
            self.assertAlmostEqual(r["volume"] / (long * wide * 8), 1, delta=0.15)
            self.assertEqual((p["seat"], p["own"]), ("plane", None))
        self.m.change(thick, thickness=20)
        self.assertAlmostEqual(np.ptp(self.m.mesh(thick)["pos"][:, 2]), 20, delta=0.1)
        self.assertEqual(D.changes(self.m.doc, S.read(self.path, by="stroke"))["shape"], [])

    def test_no_se_mezcla_con_el_dibujo_de_la_figura(self):
        main = os.path.join(self.tmp.name, "m.pfvector")
        drawing(main, VM.ellipse(200, 200, 100, 100, SD.fill("#88AA22")))
        self.m = D.Model(*D.from_drawing(S.read(main)))
        self.m.add_lathe(S.read(self.path, by="profile"))
        self.assertEqual([s["by"] for s in D.sources(self.m.doc)], ["layer", "profile"])
        for p, by in ((main, "layer"), (self.path, "profile")):
            self.assertEqual(D.changes(self.m.doc, S.read(p, by=by)), {"color": [], "shape": [], "gone": [], "new": []})


if __name__ == "__main__":
    unittest.main()
