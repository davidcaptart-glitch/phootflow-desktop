"""La ventana de «Crear en 3D con IA» y la pestaña Color de SCULPT (D-283), con una red de mentira: nada se descarga."""
import os
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel, QPushButton  # noqa: E402

from sculpt import ai as A  # noqa: E402
from sculpt import mesh as M  # noqa: E402
from sculpt import progress as PG  # noqa: E402
from sculpt import skin as SK  # noqa: E402
from tests.test_sculpt_view import APP, Base  # noqa: E402


def ball(n=24, r=50.0):
    """Una bola cerrada, partiendo un octaedro."""
    p = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float)
    t = np.array([[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]])
    for _ in range(4):
        mid, out, pts = {}, [], list(p)

        def m(a, b):
            k = (min(a, b), max(a, b))
            if k not in mid:
                pts.append((pts[a] + pts[b]) / 2)
                mid[k] = len(pts) - 1
            return mid[k]
        for a, b, c in t:
            x, y, z = m(a, b), m(b, c), m(c, a)
            out += [[a, x, z], [x, b, y], [z, y, c], [x, y, z]]
        p, t = np.array(pts), np.array(out)
    return p / np.linalg.norm(p, axis=1)[:, None] * r, t.astype(np.int32)


def made(fit=0.9, notes=()):
    p, t = ball()
    uv = 0.02 + 0.96 * (p[:, :2] + 50) / 100
    uvc = uv[t].astype(np.float32)
    png = {k: cv2.imencode(".png", np.full((64, 64, 3), c, np.uint8))[1].tobytes() for k, c in ((True, (0, 0, 200)), (False, (0, 200, 0)))}
    return {"name": "bola", "pos": {True: p, False: p * 1.02}, "tri": t, "uvc": uvc, "tex": png, "seen": 0.4, "fit": fit, "many": 1, "notes": list(notes)}


class Con(Base):
    def setUp(self):
        self.said.clear()
        w = self.w
        w.new_doc()
        self.c = w.create
        w.resize(1370, 846)
        w.show()
        self.img = os.path.join(self.tmp.name, "mi_bola.png")
        im = np.zeros((200, 200, 4), np.uint8)
        cv2.circle(im, (100, 100), 70, (40, 60, 220, 255), -1)
        cv2.imwrite(self.img, im)
        w._open_path = lambda *_a: self.img
        self.ready = mock.patch.object(A, "model_ready", return_value=True)
        self.ready.start()
        self.addCleanup(self.ready.stop)
        self.addCleanup(self._clean)

    def _clean(self):
        self.c.cancel.set()
        self.until(lambda: not self.c.job)
        self.c._leave_look()
        self.c._hide()
        self.c._float()

    def until(self, f, s=20):
        t = time.time()
        while not f():
            APP.processEvents()
            time.sleep(0.002)
            self.assertLess(time.time() - t, s, "no llega")

    def text(self):
        b = self.c.shade.box
        return " · ".join(x.text() for k in (QLabel, QPushButton) for x in b.findChildren(k))

    def click(self, text, of=None):
        next(b for b in (of or self.c.shade.box).findChildren(QPushButton) if b.text() == text).click()

    def read(self):
        self.c.start()
        self.until(lambda: self.c.pic is not None)

    def make(self, got=None, make=None):
        with mock.patch.object(A, "make", make or (lambda *_a, **_k: got or made())):
            self.click("Crear la figura")
            self.until(lambda: not self.c.job)


class TestCrear(Con):
    def test_elegir_mirar_y_quedarsela(self):
        w, c = self.w, self.c
        self.read()
        self.assertIn("Lo de detrás se lo inventa la IA", self.text())
        self.assertIn("200 × 200 px", self.text())
        self.assertFalse(any(s.isEnabled() for s in w.shortcuts))
        self.make()
        self.assertTrue(c.look.isVisible())
        self.assertFalse(c.shade.isVisible())
        self.assertEqual(w.model.doc["parts"], [])              # todavía no está en la figura
        c.look.on["front"].setChecked(False)
        c.look.on["smooth"].setChecked(False)
        self.assertEqual(len(c.look._made), 2 + 1)
        self.click("Quedármela y esculpir", c.look)
        self.wait()
        p = w.part
        self.assertEqual((p["name"], w.model.doc["name"], w.kind), ("Mi bola", "Mi bola", "inflate"))
        self.assertEqual(p["own"]["ai"]["image"], "mi_bola.png")
        self.assertAlmostEqual(np.ptp(w.model.mesh(p["id"])["pos"][:, 1]), 102, 3)      # sin alisar, como se dejó
        self.assertEqual(self.names(), ["Crear en 3D con IA"])
        self.assertTrue(all(s.isEnabled() for s in w.shortcuts))
        self.assertIsNone(c.got)
        w.undo()
        self.wait()
        self.assertEqual(w.model.doc["parts"], [])

    def test_girar_una_gira_la_otra(self):
        self.read()
        self.make()
        k = self.c.look
        a, b = (x.layout3d.cams[x.layout3d.main] for x in (k.front, k.back))
        self.assertEqual((a.yaw, b.yaw), (0, 180))
        b.yaw, b.dist = 250, 300
        k.back.cameraChanged.emit(0)
        self.assertEqual((a.yaw % 360, a.dist), (70, 300))

    def test_descartar_no_deja_nada(self):
        self.read()
        self.make()
        self.click("Descartar", self.c.look)
        self.assertIsNone(self.c.look)
        self.assertIsNone(self.c.got)
        self.assertEqual((self.w.model.doc["parts"], self.names()), ([], []))

    def test_con_otra_figura_pregunta_donde(self):
        w = self.w
        self.bring()
        n, first = len(w.model.doc["parts"]), w.model.doc["id"]
        self.read()
        self.make()
        self.c.keep()
        self.assertIn("¿Dónde la pongo?", self.text())
        self.click("Como otra parte")
        self.wait()
        self.assertEqual((len(w.model.doc["parts"]), w.model.doc["id"]), (n + 1, first))
        self.read()
        self.make()
        self.c.keep()
        self.click("En una figura nueva")
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 1)
        self.assertNotEqual(w.model.doc["id"], first)

    def test_si_no_se_parece_lo_dice(self):
        self.read()
        self.make(made(0.5, ["La figura no encaja bien con tu imagen"]))
        s = self.c.look.on["front"]
        self.assertEqual((s.isChecked(), s.isEnabled()), (False, False))
        self.assertIn("No se parece del todo a tu imagen", [x.text() for x in self.c.look.findChildren(QLabel)])

    def test_seguir_trabajando_y_avisar(self):
        c, go = self.c, []

        def slow(*_a, **_k):
            while not go:
                PG.tick(0.2, "Imaginar la figura")
                time.sleep(0.005)
            return made()
        self.read()
        with mock.patch.object(A, "make", slow):
            self.click("Crear la figura")
            self.until(lambda: c._v > 0.1)
            self.click("Seguir trabajando")
            self.assertTrue(c._frame.isVisible())
            self.assertTrue(all(s.isEnabled() for s in self.w.shortcuts))
            self.assertFalse(self.w.busy)                       # se puede seguir esculpiendo
            go.append(1)
            self.until(lambda: not c.job)
        self.assertIsNone(c.look)
        self.assertEqual(c._note.text(), "Tu figura ya está hecha")
        c._see.click()
        self.assertTrue(c.look.isVisible())

    def test_cancelar(self):
        def slow(*_a, **_k):
            while True:
                PG.tick(0.2, "Imaginar la figura")
                time.sleep(0.005)
        self.read()
        with mock.patch.object(A, "make", slow):
            self.click("Crear la figura")
            self.until(lambda: self.c._v > 0.1)
            self.click("Cancelar")
            self.until(lambda: not self.c.job)
        self.assertEqual((self.c.look, self.c.got, self.c.shade.isVisible()), (None, None, False))

    def test_los_fallos_se_dicen(self):
        def boom(e):
            def f(*_a, **_k):
                raise e
            return f
        for e, want in ((MemoryError(), "2,5 GB"), (A.NoFigure("x"), "dibújala por capas en VECTOR"), (RuntimeError("se ha roto"), "se ha roto")):
            self.read()
            self.make(make=boom(e))
            self.assertIn(want, self.text())
            self.assertTrue(self.c.shade.isVisible())
        with mock.patch.object(A, "picture", boom(A.NoFigure("x"))):
            self.c.start()
            self.until(lambda: "No encuentra una figura" in self.text())

    def test_el_modelo_solo_si_se_pide(self):
        self.ready.stop()
        with mock.patch.object(A, "model_ready", return_value=False), mock.patch.object(A, "ensure_model", side_effect=lambda f: f(5, 10)) as get:
            self.read()
            self.click("Crear la figura")
            self.assertIn("1,7 GB, una sola vez", self.text())
            get.assert_not_called()
            self.click("Ahora no")
            get.assert_not_called()
            self.c.create()
            self.click("Descargar")
            self.until(lambda: not self.c.job)
            get.assert_called_once()
        self.ready.start()

    def test_escape_y_soltar_una_imagen(self):
        self.w.open_path(self.img)
        self.until(lambda: self.c.pic is not None)
        self.assertTrue(self.c.shade.isVisible())
        QTest.keyClick(self.c.shade, Qt.Key_Escape)
        self.assertFalse(self.c.shade.isVisible())

    def test_sin_quitar_el_fondo(self):
        im = np.full((100, 100, 3), 200, np.uint8)
        got = A.picture(im, False)
        self.assertEqual(got["size"], (100, 100))
        self.assertGreater((got["rgba"][..., 3] > 0.5).mean(), 0.5)


class TestColor(Con):
    def setUp(self):
        super().setUp()
        d = A.layer(made())
        d["layers"][0]["own"]["ai"]["image"] = "mi_bola.png"
        self.w.add_created(d, "Bola")
        self.wait()
        self.w.pick_tab("color")
        self.wait(50)
        self.w.look_front()

    def drag(self, a, b, mods=Qt.NoModifier):
        v = self.w.viewer
        QTest.mousePress(v, Qt.LeftButton, mods, self.px(np.array([a], float)))
        QTest.mouseMove(v, self.px(np.array([b], float)))
        QTest.mouseRelease(v, Qt.LeftButton, mods, self.px(np.array([b], float)))
        self.wait()

    def at(self, x, y):
        q = self.px(np.array([[x, y, (2500 - x * x - y * y) ** .5]], float))
        return SK.colour_at(self.w.model, self.w.sel, self.w.viewer.hit(q.x(), q.y()))

    def test_la_pestana(self):
        w = self.w
        self.assertEqual((w.kind, w.ui.tab, w.viewer.px, round(w.viewer.strength * 100)), ("paint", "color", 24, 75))
        self.assertTrue(w.ui.color_area.isVisibleTo(w))
        self.assertTrue(w.ui.tool_btn["paint"].isVisibleTo(w))
        self.assertFalse(w.ui.tool_btn["clay"].isVisibleTo(w))
        self.assertTrue(w.ui.tool_btn["symmetry"].isVisibleTo(w))
        self.assertEqual(w.ui.title.text(), "Color")
        w.press("mask")
        self.assertEqual(w.ui.tab, "color")
        w.pick_tab("brush")
        self.assertEqual((w.kind, w.ui.tab, w.viewer.px), ("inflate", "brush", 48))
        self.assertFalse(w.ui.tool_btn["paint"].isVisibleTo(w))

    def test_pintar_coger_borrar_y_deshacer(self):
        w = self.w
        base = self.at(0, 10)
        side = w.ui.color_side
        side.choose("#2040F0")
        w.ui.set_force(100)
        z = (2500 - 100) ** .5
        tri = w.model.mesh(w.sel)["tri"]
        self.drag([0, 10, z], [2, 10, z])
        self.assertEqual(self.at(0, 10), "#2040F0")
        self.assertIs(w.model.mesh(w.sel)["tri"], tri)           # la forma no se toca
        self.assertEqual((self.names()[-1], side.last[0]), ("Pintar color", "#2040F0"))
        self.assertTrue(side.clear.isEnabled())
        side.choose("#FFFFFF")
        w.press("pick")
        self.drag([0, 10, z], [0, 10, z])
        self.assertEqual((w.viewer.color, w.kind, side.hex.text()), ("#2040F0", "paint", "#2040F0"))
        w.undo()
        self.wait()
        self.assertEqual(self.at(0, 10), base)
        w.redo()
        self.wait()
        w.press("erase")
        self.drag([0, 10, z], [2, 10, z])
        self.assertEqual((self.at(0, 10), self.names()[-1]), (base, "Borrar lo pintado"))

    def test_rellenar_y_quitarlo_todo(self):
        w = self.w
        base = self.at(0, 0)
        w.ui.color_side.choose("#10A0F0")
        w.press("fill")
        self.drag([0, 0, 50], [0, 0, 50])
        self.assertEqual((self.at(20, 20), self.names()[-1]), ("#10A0F0", "Rellenar de color"))
        w.clear_paint()
        self.assertEqual((self.at(20, 20), self.names()[-1]), (base, "Quitar lo pintado"))

    def test_lo_pintado_sigue_tras_guardar_y_cambiar_el_alto(self):
        w = self.w
        w.ui.color_side.choose("#10A0F0")
        w.press("fill")
        self.drag([0, 0, 50], [0, 0, 50])
        w.set_part_height(50)
        self.wait()
        p = w.model.mesh(w.sel)["pos"]
        self.assertAlmostEqual(np.ptp(p[:, 1]), 50, 3)
        self.assertTrue(M.closed(w.model.mesh(w.sel)["tri"]))
        SK.ensure(w.model, w.sel)
        self.assertIn("#10A0F0", SK.palette(w.model))
        snap = w.snapshot()
        self.assertTrue(snap._mesh[w.sel]["skin"].painted)
        self.assertIsNot(snap._mesh[w.sel]["skin"], w.model._mesh[w.sel]["skin"])

    def test_el_hexadecimal(self):
        s = self.w.ui.color_side
        s.hex.setText("33aa55")
        s._typed()
        self.assertEqual(self.w.viewer.color, "#33AA55")
        s.hex.setText("nada")
        s._typed()
        self.assertEqual(s.hex.text(), "#33AA55")


if __name__ == "__main__":
    unittest.main()
