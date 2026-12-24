"""La ventana «Probar en 3D» y la hoja: colocar, deshacer, seguir al dibujo en vivo, candado, soltar fuera y tamaños. Sin tarjeta gráfica."""
import os
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QSettings, QSize, Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from tests.test_tattoo_stage import APP, FRONT, Stage

import tattoo.joints as J  # noqa: E402
import tattoo.placement as P  # noqa: E402
import tattoo.sheets as SH  # noqa: E402
import tattoo.split as SP  # noqa: E402
import tattoo.stage as S  # noqa: E402
import tattoo.store as TS  # noqa: E402
import tattoo.try3d as TR  # noqa: E402
import vector_live as VL  # noqa: E402
import vector_model as VM  # noqa: E402
from tattoo.view import TattooView  # noqa: E402
from vector_history import History  # noqa: E402


class FakeVector(QWidget):
    """Lo que se usa de VectorView, con el historial de verdad."""

    def __init__(self):
        super().__init__()
        self.path, self.doc, self.history, self.saved = "", None, None, 0

    def open_path(self, path, *_a):
        self.path, self.doc = path, VM.load(path)
        self.history = History()

    def save_now(self):
        self.saved += 1
        if self.doc is not None:
            VM.save(self.doc, self.path)

    def stroke(self, w=None):
        with self.history.begin("Trazo") as tx:
            if w:
                tx.set(self.doc["artboards"][0], "w", w)
            tx.insert(VM.layers(self.doc)[0]["children"], 0, VM.rect(1, 1, 20, 20, 0, VM.style(fill="#112233")))


class Host:
    def __init__(self):
        self.vector, self.holder = None, None

    def borrow_view(self, _env, holder):
        self.vector, self.holder = self.vector or FakeVector(), holder
        return self.vector

    def return_views(self):
        h, self.holder = self.holder, None
        if h is not None:
            h.release_view("vector", self.vector)


class Window(Stage):
    def setUp(self):
        super().setUp()
        self.model()
        self.put(w_mm=30)
        TS.save(self.cfg, self.doc)
        self.host = Host()
        self.v = TattooView(self.cfg, self.host)
        self.v.qs = QSettings(os.path.join(self.dir, "t.ini"), QSettings.IniFormat)
        self.addCleanup(self._close)
        self.v.open_project(self.doc["id"])
        self.t = self.v.try3d
        self.t.sheet.qs = QSettings(os.path.join(self.dir, "h.ini"), QSettings.IniFormat)
        self.v.show_section("body_mapping")
        self.ready()

    def _close(self):
        self.v.shutdown()
        self.v.deleteLater()
        APP.sendPostedEvents(None, QEvent.DeferredDelete)

    def ready(self):
        end = time.time() + 40
        while time.time() < end:
            APP.processEvents()
            r = self.t.last
            if r is not None and r["gen"] == self.t.gen and not r["quick"] and self.t.engine.idle() and not self.t.settle:
                APP.processEvents()
                return
            time.sleep(0.005)
        self.fail("el 3D no termina")

    @property
    def p(self):
        return self.v.doc["bodymaps"][0]["placements"][-1] if hasattr(self, "v") else self._p

    @p.setter
    def p(self, x):
        self._p = x

    # ------------------------------------------------------------------ colocar
    def test_size_turn_and_undo(self):
        self.assertAlmostEqual(self.t.s_w.value(), 30, delta=0.1)
        self.t.s_w.setValue(24)
        self.ready()
        self.assertAlmostEqual(self.p["size_mm"][0], 24)
        self.t.s_rot.setValue(20)
        self.ready()
        self.assertEqual(self.p["rot"], 20)
        self.v.undo()
        self.v.undo()
        self.assertEqual((self.p["rot"], self.p["size_mm"][0]), (0, 30))

    def test_drag_is_a_draft_until_it_fits(self):
        a = self.p["anchor"]
        self.t._moved({"rot": 40.0}, False)
        self.assertEqual(self.p["rot"], 0)                                                   # aún no está en el proyecto
        self.assertIsNotNone(self.t.draft)
        self.t.cancel()
        self.assertIsNone(self.t.draft)
        self.t._moved({"w_mm": 400.0}, True)                                                  # no cabe en un brazo
        self.ready()
        self.assertTrue(self.t.canvas.red)
        self.assertEqual(self.p["size_mm"][0], 30)
        self.assertIn("Mientras esté en rojo", self.t.one_fit.text())
        self.assertEqual(self.p["anchor"], a)

    def test_a_new_one_that_does_not_fit_stays_in_hand(self):
        """Un clic donde no cabe no lo suelta: antes, el clic siguiente lo hacía desaparecer sin decir nada."""
        cv = self.t.canvas
        self.t.carry(self.did)
        self.t._moved({"anchor": cv.stage.hit((0, 30, 500), (0, 0, -1))}, False)
        self.t.draft["size_mm"] = [900.0, 900.0]
        self.t._release("Colocar un tatuaje")
        self.ready()
        self.assertTrue(cv.red and cv.carry and self.t.new)
        self.assertIn("llévalo a otro sitio", cv.say)
        self.t.draft["size_mm"] = [20.0, 20.0]
        self.t._moved({"anchor": cv.stage.hit((0, -20, 500), (0, 0, -1))}, False)
        self.t._release("Colocar un tatuaje")
        self.ready()
        self.assertEqual(len(self.v.doc["bodymaps"][0]["placements"]), 2)
        self.assertFalse(cv.carry)

    def test_a_model_that_moved_is_found_again(self):
        m = self.v.doc["bodymaps"][0]
        old, new = m["path"], os.path.join(self.dir, "otra carpeta.glb")
        os.replace(old, new)
        self.t.engine._key = None                                                             # como al abrir el proyecto otro día
        self.t._use(m["id"])
        self.t.refresh()
        end = time.time() + 20
        while self.t.b_lost.isHidden() and time.time() < end:
            APP.processEvents()
            time.sleep(0.005)
        self.assertFalse(self.t.b_lost.isHidden())
        self.assertIsNone(self.t.canvas.sc)                                                   # no se queda a la vista el modelo de antes
        self.assertIn("No se encuentra", self.t.wait.text())
        with open(old + ".glb", "wb") as f:
            f.write(Path(new).read_bytes()[:3000])
        with mock.patch.object(TR.QFileDialog, "getOpenFileName", return_value=(old + ".glb", "")), \
                mock.patch.object(TR.QMessageBox, "warning") as w:
            self.t.find_model()
        self.assertIn("dañado", w.call_args[0][2])
        self.assertEqual(m["path"], old)
        with mock.patch.object(TR.QFileDialog, "getOpenFileName", return_value=(new, "")):
            self.t.find_model()
        self.ready()
        self.assertTrue(self.t.b_lost.isHidden())
        self.assertEqual((m["path"], len(self.t.last["layers"])), (new, 1))

    def test_new_one_goes_with_the_mouse(self):
        self.t.carry(self.did)
        self.assertTrue(self.t.canvas.carry)
        self.t._moved({"anchor": self.t.canvas.stage.hit((0, 30, 500), (0, 0, -1))}, False)
        self.assertEqual(len(self.v.doc["bodymaps"][0]["placements"]), 1)
        self.t._release("Colocar un tatuaje")
        self.ready()
        self.assertEqual(len(self.v.doc["bodymaps"][0]["placements"]), 2)
        self.v.undo()
        self.assertEqual(len(self.v.doc["bodymaps"][0]["placements"]), 1)

    def test_lock_and_remove(self):
        self.t._flag("locked")
        self.ready()
        self.assertFalse(self.t.s_w.isEnabled())
        self.t._moved({"rot": 40.0}, True)
        self.assertIsNone(self.t.draft)
        self.assertIn("Con candado", self.t.canvas.say)
        self.t._flag("locked")
        self.t.remove()
        self.assertEqual(self.v.doc["bodymaps"][0]["placements"], [])
        self.assertFalse(self.t.b_sheet.isEnabled())

    def test_fixed_model_does_not_bend(self):
        self.t._panel("body")
        self.assertFalse(self.t.fixed.isHidden())
        self.assertTrue(self.t.bend.isHidden())

    def test_lost_file(self):
        os.remove(self.path)
        self.t.refresh()
        self.ready()
        self.assertIn("Se sigue viendo su último dibujo", self.t.one_say.text())
        self.assertEqual(len(self.t.last["layers"]), 1)
        self.assertFalse(self.t.b_find.isHidden())

    # ------------------------------------------------------------------ el dibujo al lado
    def test_the_drawing_is_in_sight_at_the_side(self):
        """VECTOR ya lo tenía abierto, con otra vista: al lado del 3D salía fuera del hueco y se dibujaba en la nada."""
        from types import SimpleNamespace
        self.t.set_mode("both")
        self.ready()
        vec, fits = self.t.vector, []
        self.t.set_mode("3d")
        vec.canvas = SimpleNamespace(fit_artboard=lambda: fits.append(1), current_style={})
        self.addCleanup(lambda: delattr(vec, "canvas"))
        self.t.set_mode("both")                                                               # el mismo dibujo, sin abrirlo otra vez
        APP.processEvents()
        self.assertIs(self.t.vector, vec)
        self.assertTrue(VL.same(vec.path, self.path))
        self.assertEqual(fits, [1])

    def test_live_stroke_keeps_the_place(self):
        self.t.set_mode("both")
        self.ready()
        vec = self.t.vector
        self.assertTrue(VL.same(vec.path, self.path))
        self.assertFalse(any(q.isEnabled() for q in self.v._undo_keys))                       # Ctrl+Z es del dibujo
        self.t._side_on("3d")
        self.assertTrue(all(q.isEnabled() for q in self.v._undo_keys))
        disk, undo, a, art = Path(self.path).read_bytes(), self.v.hist.can_undo(), self.p["anchor"], self.t.last["scene"]
        gen = self.t.gen
        was = self.p["size_mm"][1]
        vec.stroke(w=vec.doc["artboards"][0]["w"] * 2)                                        # otro trazo: lo dibujado cambia de proporciones
        APP.processEvents()
        self.assertGreater(self.t.gen, gen)
        self.ready()
        self.assertIsNot(self.t.last["scene"], art)
        self.assertEqual(Path(self.path).read_bytes(), disk)                                  # no hace falta guardar
        w, h = self.t.last["layers"][0]["size_mm"]
        _box, ink = P.drawn_mm(self.path, 0, vec.doc)                                         # lo dibujado, no la mesa (D-353)
        self.assertAlmostEqual(w, 30)
        self.assertAlmostEqual(h, 30 * ink[1] / ink[0], delta=0.1)                            # el alto sigue al ancho
        self.assertGreater(abs(h - was), 1)
        self.t.set_mode("3d")                                                                # se devuelve: se guarda y se sigue desde el archivo
        self.ready()
        self.assertIsNone(self.t.vector)
        self.assertAlmostEqual(self.p["size_mm"][1], h, delta=0.1)
        self.assertEqual(self.p["anchor"], a)
        self.assertEqual(self.v.hist.can_undo(), undo)

    def test_inks_when_vector_already_had_the_drawing(self):
        """VECTOR ya tenía abierto este dibujo (se venía de dibujarlo): el trazo del estilo se pone igual."""
        self.host.vector = FakeVector()
        self.host.vector.open_path(self.path)
        self.t.set_mode("both")
        self.ready()
        self.assertGreater(self.t.s_line.value(), self.t.s_line.minimum())
        self.assertGreater(self.t.ink_row.count(), 0)

    def test_no_size_without_a_tattoo(self):
        self.t.remove()
        self.ready()
        self.assertEqual((self.t.s_w.text(), self.t.s_h.text()), ("—", "—"))
        self.assertFalse(self.t.s_w.isEnabled())
        self.v.undo()
        self.ready()
        self.t.choose(self.t.map()["placements"][0]["id"])
        self.ready()
        self.assertIn("30", self.t.s_w.text())

    def test_locked_ignores_strokes(self):
        self.t._flag("locked")
        self.t.set_mode("both")
        self.ready()
        size = list(self.t.last["layers"][0]["size_mm"])
        self.t.vector.stroke(w=self.t.vector.doc["artboards"][0]["w"] * 2)
        self.ready()
        self.assertEqual(self.t.last["layers"][0]["size_mm"], size)
        self.t.set_mode("3d")
        self.ready()
        self.assertEqual(self.p["size_mm"], size)
        self.assertIn("aquí no cambia", self.t.one_say.text())

    def test_strokes_are_grouped_and_only_mine(self):
        v, got = FakeVector(), []
        v.open_path(self.path)
        w = VL.Watch(v, lambda path: VL.same(path, self.path), lambda path, photo: got.append(photo))
        v.stroke()
        v.stroke()
        APP.processEvents()
        self.assertEqual(len(got), 1)
        self.assertEqual(VL.load(got[0]), v.doc)
        w.wants = lambda path: False
        v.stroke()
        APP.processEvents()
        w.stop()
        self.assertEqual(len(got), 1)

    # ------------------------------------------------------------------ la hoja
    def test_sheet(self):
        s = self.t.sheet
        with mock.patch.object(type(s), "_ask_mirror", return_value=True) as ask:
            self.t.open_sheet()
            self.assertTrue(s.mirror.isChecked())
            self.t.close_sheet()
            self.t.open_sheet()
            self.assertEqual(ask.call_count, 1)                                               # solo la primera vez
        self.assertIn(30.0, s.widths)
        n = len(s.widths)
        s.add()
        self.assertEqual(len(s.widths), n + 1)
        s.use(s.widths[0])
        self.assertAlmostEqual(self.p["size_mm"][0], s.widths[0])
        out = os.path.join(self.dir, "hoja.png")
        with mock.patch("tattoo.sheet_ui.QFileDialog.getSaveFileName", return_value=(out, "")):
            s.save()
        self.assertTrue(os.path.isfile(out))
        self.assertEqual(P.sheets(self.v.doc, self.p)[-1]["widths"], s.widths)

    def test_the_divider_is_remembered_and_the_drawing_keeps_its_zoom(self):
        self.t.set_mode("both")
        self.t.split.shared.emit(0.6)
        self.t.split.share = 0.1
        self.t.set_mode("3d")
        self.t.set_mode("both")
        self.assertAlmostEqual(self.t.split.share, 0.6)
        c = self.t.vector.canvas = QWidget()
        self.addCleanup(delattr, self.t.vector, "canvas")
        c.pan, c.zoom = [100.0, 50.0], 2.5
        APP.sendEvent(c, QResizeEvent(QSize(400, 300), QSize(500, 320)))
        self.assertEqual((c.pan, c.zoom), ([50.0, 40.0], 2.5))                                # el mismo punto en el centro

    def test_the_bar_leaves_room(self):
        nav = self.v.nav
        self.assertLess(nav.width(), 60)
        self.assertEqual((nav.item(1).text(), nav.item(1).toolTip()), ("", "Diseños"))
        self.v._toggle_nav()
        self.assertGreater(nav.maximumWidth(), 150)
        self.assertEqual(nav.item(1).text(), "Diseños")
        self.v._toggle_nav()
        self.v.show_section("designs")
        self.assertEqual(nav.item(1).text(), "Diseños")
        self.assertGreater(nav.maximumWidth(), 150)
        self.assertTrue(self.v.b_nav.isHidden())

    def test_forgetting_a_scan_leaves_no_undo(self):
        self.v.doc["bodymaps"][0]["private"] = True
        with mock.patch.object(self.t, "_sure", return_value=True), mock.patch.object(TS, "forget_scan", side_effect=lambda c, d, m: d["bodymaps"].clear() or ""):
            self.t.forget_model()
        self.assertFalse(self.v.hist.can_undo())
        self.assertEqual(self.t.currentIndex(), 0)


class Divider(unittest.TestCase):
    """La división 2D/3D (D-327), con el ratón."""

    def setUp(self):
        self.s = SP.Split("#FF6B8A", (300, 200))
        self.got = []
        self.s.shared.connect(self.got.append)
        for _ in range(2):
            self.s.addWidget(QWidget())
        self.s.setAttribute(Qt.WA_DontShowOnScreen)
        self.s.resize(1012, 300)
        self.s.show()
        self.addCleanup(self.s.close)

    def drag(self, dx):
        h = self.s.handle(1)
        a = h.rect().center()
        QTest.mousePress(h, Qt.LeftButton, pos=a)
        QTest.mouseMove(h, a + QPoint(dx, 0))
        QTest.mouseRelease(h, Qt.LeftButton, pos=h.mapFromGlobal(h.mapToGlobal(a)))
        return self.s.sizes()

    def test_drag_least_and_double_click(self):
        self.assertGreaterEqual(self.s.handle(1).width(), 10)
        self.assertEqual(self.s.sizes(), [450, 550])
        self.assertEqual(self.drag(100), [550, 450])
        self.assertAlmostEqual(self.got[-1], 0.55)
        self.assertEqual(self.drag(5000)[1], 200)                                             # ninguno baja de su mínimo
        self.assertEqual(self.drag(-5000)[0], 300)
        self.assertAlmostEqual(self.got[-1], 0.3)
        QTest.mouseDClick(self.s.handle(1), Qt.LeftButton)
        self.assertEqual(self.s.sizes(), [500, 500])
        self.assertEqual(self.got[-1], 0.5)
        QTest.keyClick(self.s.handle(1), Qt.Key_Right)
        self.assertEqual(self.s.sizes(), [520, 480])

    def test_the_window_changes_but_not_the_share(self):
        self.s.set_share(0.7, True)
        n = len(self.got)
        self.s.resize(512, 300)                                                              # aquí mandan los mínimos
        self.assertEqual(self.s.sizes(), [300, 200])
        self.s.resize(2012, 300)
        self.assertEqual(self.s.sizes(), [1400, 600])
        self.assertEqual(len(self.got), n)                                                   # y no se ha olvidado lo elegido
        self.s.resize(412, 300)                                                              # ni los mínimos caben: se reparte
        self.assertEqual(sum(self.s.sizes()), 400)


class Paper(unittest.TestCase):
    def test_real_size_and_the_text_never_mirrored(self):
        sizes = [(100, 60), (50, 30), (900, 540)]
        plan = SH.arrange(sizes, "a4_h")
        self.assertEqual(plan["big"], [2])
        self.assertEqual(sorted(it["i"] for pg in plan["pages"] for it in pg), [0, 1])
        a = np.zeros((300, 500, 4), np.uint8)
        a[:, :100] = (0, 0, 0, 255)                                                          # una barra a la izquierda, de un quinto del ancho
        q = [SH.image(a)] * 3
        it = next(i for i in plan["pages"][0] if i["i"] == 0)
        k = 10
        for mirror in (False, True):
            im = SH.render(plan["pages"][0], sizes, q, "Prueba", mirror, "a4_h", dpi=254)
            row = [im.pixelColor(int((it["x"] + x) * k), int((it["y"] + 30) * k)).black() > 128 for x in np.arange(0.5, 100, 1)]
            self.assertAlmostEqual(sum(row), 20, delta=1)                                     # 20 mm de verdad
            self.assertEqual(row[2], not mirror)
            self.assertEqual(row[97], mirror)

    def test_every_size_has_its_letter_and_its_size(self):
        sizes, said = [(80, 112), (60, 84), (45, 63), (30, 42)], []
        a = np.zeros((280, 200, 4), np.uint8)
        real = SH._text

        def spy(p, x, y, w, mm, text, *r, **k):
            said.append((x, y, text))
            real(p, x, y, w, mm, text, *r, **k)
        plan = SH.arrange(sizes, "a4_h")
        with mock.patch.object(SH, "_text", spy):
            SH.render(plan["pages"][0], sizes, [SH.image(a)] * 4, "Flor", True, "a4_h", dpi=50)
        for it in plan["pages"][0]:
            w, h = sizes[it["i"]]
            under = [t for x, y, t in said if it["x"] - 1 < x < it["x"] + 10 and it["y"] + it["h"] < y < it["y"] + it["h"] + 7]
            self.assertEqual(under, ["ABCD"[it["i"]], "· Flor", f"{w} × {h} mm"])

    def test_thin_lines(self):
        a = np.zeros((1000, 1000, 4), np.uint8)
        a[100:900, 500:510] = (0, 0, 0, 255)
        self.assertAlmostEqual(SH.thinnest(a, 50), 0.5, delta=0.15)


class Joints(unittest.TestCase):
    def test_limits_and_quick(self):
        k = J.key("elbow", "L") if "elbow" in J.PARTS["arm"][2] else J.key(J.PARTS["arm"][2][0], "L")
        lo, hi = J.limits(k.split(".")[0] if not k.endswith(".L") else J.PARTS["arm"][2][0])
        self.assertLess(lo, hi)
        p = J.put({}, k, 9999)
        self.assertLessEqual(J.value(p, k), 180)
        self.assertTrue(J.is_normal({}))
        self.assertFalse(J.is_normal(p))
        for part, qs in J.QUICK.items():
            for _pic, _name, values in qs:
                J.quick({}, part, "L", values)


for _n in [n for n in dir(Stage) if n.startswith("test_")]:                                   # las del motor ya se pasan en su archivo
    setattr(Window, _n, None)
del Stage

if __name__ == "__main__":
    unittest.main()
