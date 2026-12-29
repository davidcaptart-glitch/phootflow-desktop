"""SCULPT: formas básicas y colocar partes (mover, girar, escalar, duplicar, copiar al otro lado)."""
import copy
import math
import tempfile
import unittest

import numpy as np

from sculpt import brush as B
from sculpt import doc as D
from sculpt import mesh as M
from sculpt import place as PL
from sculpt import shapes as SH
from sculpt import skin as SK
from tests import sculpt_drawing as SD
from tests.test_sculpt_view import Base


def at(x=0.0, y=0.0, z=0.0, turn=0.0, k=1.0):
    a, r = np.eye(4), math.radians(turn)
    a[:3, :3] = np.array([[math.cos(r), 0, math.sin(r)], [0, 1, 0], [-math.sin(r), 0, math.cos(r)]]) * k
    a[:3, 3] = x, y, z
    return a


class Formas(unittest.TestCase):
    def test_cerradas_parejas_y_a_su_medida(self):
        for k in SH.SHAPES:
            with self.subTest(k):
                m = SH.shape(k, 60, 8000)
                p, t = m["pos"], m["tri"]
                self.assertTrue(M.closed(t))
                self.assertEqual((M.components(t, len(p))[0], len(M.self_cuts(p, t))), (1, 0))
                self.assertAlmostEqual(float(np.ptp(p, axis=0).max()), 60, delta=0.01)
                self.assertGreater(M.volume(p, t), 0)
                self.assertLess(abs(len(t) / 8000 - 1), 0.25)
                e = M.edges(t)
                d = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1)
                self.assertLess(d.max() / np.median(d), 2.6)
        self.assertAlmostEqual(M.volume(*(SH.shape("sphere", 60)[k] for k in ("pos", "tri"))) / (4 / 3 * math.pi * 30 ** 3), 1, delta=0.01)

    def test_una_forma_se_esculpe_y_vuelve(self):
        d = D.Model(D.new_doc())
        pid = d.add_models({"layers": [{"name": "Esfera", "color": "#C8C8C8", "mesh": SH.shape("sphere", 60, 4000), "tex": None}]})[0]
        s = B.Sculptor(d, pid)
        s.stroke(B.Brush("inflate", 8, 1.0), [0, 0, 30], [0, 0, 1], None).end()
        self.assertTrue(d.sculpted(d.mesh(pid)))
        d.from_rings(pid)
        self.assertFalse(d.sculpted(d.mesh(pid)))


class Colocar(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.d = SD.model(tmp, 4.0)[0]
        self.by = {p["name"]: p["id"] for p in self.d.doc["parts"]}
        self.face = next(p["on"] for p in self.d.doc["parts"] if p["on"])          # una que lleva algo encima
        self.up = PL.riders(self.d.doc, self.face)

    def test_mover_no_la_saca_de_su_dibujo(self):
        d, f = self.d, self.face
        B.Sculptor(d, f).stroke(B.Brush("inflate", 6, 1.0), d.mesh(f)["pos"][0], [0, 0, 1], None).end()
        was = {i: d.mesh(i)["pos"].copy() for i in (f, *self.up)}
        self.assertFalse(PL.move(d, f, at(12, -5, 7)))
        for i in was:
            self.assertIsNone(D.get(d.doc, i)["own"])
            np.testing.assert_allclose(d.mesh(i)["pos"], was[i] + [12, -5, 7], atol=2e-3)
        self.assertTrue(d.sculpted(d.mesh(f)))
        d.change(f, thickness=d.thickness(f) * 1.2)                                     # sus reguladores siguen valiendo
        PL.move(d, f, at(1), follow=False)
        self.assertAlmostEqual(d.mesh(self.up[0])["xy"][0, 0], was[self.up[0]][0, 0] + 12, delta=0.01)

    def test_girar_y_escalar_se_quedan_con_su_malla(self):
        d, f = self.d, self.face
        was = {i: d.mesh(i) for i in (f, *self.up)}
        uv = {i: d.uv(i)[was[i]["tri"]] for i in was}
        self.assertTrue(PL.move(d, f, at(3, 0, 0, 40, 1.5)))
        for i, m in was.items():
            now = d.mesh(i)
            np.testing.assert_allclose(now["pos"], m["pos"] @ at(turn=40, k=1.5)[:3, :3].T + [3, 0, 0], atol=1e-6)
            if D.get(d.doc, i)["tex"]:
                np.testing.assert_allclose(now["uvc"], uv[i], atol=1e-6)          # el dibujo gira con ella
        d.from_rings(f)
        self.assertIsNone(D.get(d.doc, f)["own"])

    def test_el_dibujo_nuevo_respeta_donde_se_ha_puesto(self):
        d, f = self.d, self.face
        p = D.get(d.doc, f)
        L = {"rings": [np.array(r) for r in p["rings"]], "box": list(p["box"])}
        PL.move(d, f, at(12, -5))
        PL.move(d, f, at(1))
        got = D._where(p, L)
        np.testing.assert_allclose(got["rings"][0], p["rings"][0], atol=1e-4)
        np.testing.assert_allclose(got["box"], p["box"], atol=1e-6)

    def test_duplicar(self):
        d, f = self.d, self.face
        n = len(d.doc["parts"])
        ids = PL.twin(d, f, by=[50, 0, 0])
        self.assertEqual(len(d.doc["parts"]), n + 1 + len(self.up))
        self.assertEqual(D.get(d.doc, ids[1])["on"], ids[0])                             # la copia de lo de encima va en la copia
        np.testing.assert_allclose(d.mesh(ids[0])["pos"], d.mesh(f)["pos"] + [50, 0, 0], atol=2e-3)
        was = d.mesh(f)["pos"].copy()
        d.mesh(ids[0])["pos"][:] += 1
        np.testing.assert_array_equal(d.mesh(f)["pos"], was)                              # nada en común
        D.normalize(copy.deepcopy(d.doc))
        self.assertEqual(len({p["name"] for p in d.doc["parts"]}), len(d.doc["parts"]))

    def test_al_otro_lado_con_lo_pintado(self):
        d = D.Model(D.new_doc())
        pid = d.add_models({"layers": [{"name": "Ojo", "color": "#FFFFFF", "mesh": SH.shape("sphere", 20, 3000), "tex": None}]})[0]
        PL.move(d, pid, at(30))
        s = B.Sculptor(d, pid)
        h = s.pick(np.array([38.0, 0, 50]), np.array([0.0, 0, -1]))
        SK.ensure(d, pid)
        s.stroke(B.Brush("paint", 2, 1.0, color="#C01020", edge=0), h["point"], h["normal"], None).end()
        got = PL.twin(d, pid, axis=5.0)[0]
        m = d.mesh(got)
        self.assertGreater(M.volume(m["pos"], m["tri"]), 0)
        np.testing.assert_allclose(m["pos"][:, 0], 10 - d.mesh(pid)["pos"][:, 0], atol=1e-9)
        t = B.Sculptor(d, got)
        for x, want in ((10 - 38.0, "#C01020"), (10 - 22.0, "#FFFFFF")):
            self.assertEqual(SK.colour_at(d, got, t.pick(np.array([x, 0.0, 50]), np.array([0.0, 0, -1]))), want)


class Ventana(Base):
    def setUp(self):
        self.w._put(D.Model(D.new_doc("Prueba")))
        self.wait()

    def grab(self, axis, way):
        """Arrastra una flecha del asa `way` veces su largo."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        v = self.w.viewer
        x, y, _w, _h = v._rect(v.layout3d.active)
        pts = next(h for h in v.handles(v.layout3d.active) if h["id"] == axis)["pts"]
        a, b = pts if len(pts) == 2 else (2 * pts[4] - pts[8], pts[8])        # un aro: por un trozo suyo
        p = (a + b) / 2 + [x, y]
        QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, QPoint(*np.round(p).astype(int).tolist()))
        for k in (0.5, 1):
            QTest.mouseMove(v, QPoint(*np.round(p + (b - a) * way * k).astype(int).tolist()))
        return lambda: (QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, QPoint(*np.round(p + (b - a) * way).astype(int).tolist())), self.wait())

    def test_de_la_nada_a_una_figura_de_formas(self):
        w = self.w
        w.add_basic("sphere")
        self.wait()
        self.assertEqual((len(w.model.doc["parts"]), w.viewer.tool, w.fresh), (1, "select", False))
        w.add_basic("cone")
        self.wait()
        self.assertEqual((w.part["name"], w.viewer.tool, w.viewer.held()), ("Cono", "move", [w.sel]))
        was, n = w.model.mesh(w.sel)["pos"].copy(), len(w.history.done)
        self.grab("y", 1.2)()
        moved = w.model.mesh(w.sel)["pos"] - was
        self.assertGreater(moved[0, 1], 1)
        np.testing.assert_allclose(moved, np.broadcast_to(moved[0], moved.shape), atol=1e-6)
        self.assertTrue(w.viewer.type_amount("35"))                          # la medida exacta, después de soltar: el mismo paso
        self.wait()
        np.testing.assert_allclose((w.model.mesh(w.sel)["pos"] - was)[0], [0, 35, 0], atol=1e-6)
        self.assertEqual(len(w.history.done), n + 1)
        w.undo()
        self.wait()
        np.testing.assert_allclose(w.model.mesh(w.sel)["pos"], was, atol=1e-9)

    def test_la_guia_del_muneco_se_puede_seguir(self):
        """Academy, «un muñeco con formas básicas, sin dibujo»: los mismos pasos, y ninguna pieza queda flotando."""
        w = self.w

        def put(kind, tool, *typed):
            if kind:
                w.add_basic(kind)
                self.wait()
            w.set_tool(tool)
            for axis, text in typed:
                self.grab(axis, 0.6)()
                self.assertTrue(w.viewer.type_amount(text))
                self.wait()

        def box(pid):
            p = w.model.mesh(pid)["pos"]
            return p.min(axis=0), p.max(axis=0)
        w.add_basic("sphere")
        self.wait()
        body = w.sel
        z = w.model.mesh(body)["pos"][:, 2].mean()
        self.assertAlmostEqual(w.height_mm(), 60, delta=0.1)
        put("sphere", "move", ("y", "36"))
        head = w.sel
        back = z - w.model.mesh(head)["pos"][:, 2].mean()                    # sale delante de la figura
        put(None, "move", ("z", f"{back:.2f}".replace(".", ",")))
        put("capsule", "rotate", ("z", "60"))
        put(None, "move", ("x", "28"))
        arm = w.sel
        w.copy_part(True)
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 4)
        lo, hi = box(arm)
        a, b = box(w.sel)
        self.assertAlmostEqual(lo[0] + b[0], hi[0] + a[0], delta=1e-6)       # el otro brazo, reflejado
        self.assertLess(box(head)[0][1], box(body)[1][1])                    # la cabeza entra un poco en el cuerpo
        w.set_brush("grab")
        self.assertEqual(w.viewer.tool, "select")

    def test_esc_la_deja_donde_estaba(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.w
        w.add_basic("cube")
        self.wait()
        w.set_tool("move")
        was, n = w.model.mesh(w.sel)["pos"].copy(), len(w.history.done)
        up = self.grab("x", 1)
        QTest.keyClick(w.viewer, Qt.Key_Escape)
        up()
        np.testing.assert_array_equal(w.model.mesh(w.sel)["pos"], was)
        self.assertEqual(len(w.history.done), n)
        np.testing.assert_allclose(w.viewer.sc["nodes"][0]["matrix"], np.eye(4))

    def test_lo_que_no_se_puede_lo_dice(self):
        w = self.w
        w.set_tool("move")
        self.assertEqual(w.viewer.tool, "select")
        w.add_basic("sphere")
        self.wait()
        w.copy_part(True)                                                     # centrada: su reflejo es ella misma
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 1)
        w.flip(w.sel, "locked")
        self.wait()
        w.set_tool("move")
        self.assertEqual((w.viewer.tool, w.viewer.held()), ("select", []))
        w.flip(w.sel, "locked")
        self.wait()
        w.model.doc["jewel"] = {"part": w.sel}                                # el relieve de una joya va encima de ella
        w.set_tool("rotate")
        self.assertEqual(w.viewer.tool, "select")
        w.model.doc.pop("jewel")

    def test_duplicar_y_volver_a_esculpir(self):
        w = self.w
        w.add_basic("capsule")
        self.wait()
        first = w.sel
        w.copy_part()
        self.wait()
        self.assertNotEqual(w.sel, first)
        w.copy_part(True)
        self.wait()
        self.assertEqual([p["name"] for p in w.model.doc["parts"]], ["Cápsula", "Cápsula · copia", "Cápsula · copia 2"])
        w.set_brush("clay")
        self.assertEqual((w.viewer.tool, w.viewer.held()), ("select", []))


if __name__ == "__main__":
    unittest.main()
