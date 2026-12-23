"""PhootFlow Visor, la ventana: abrir, pasar, acercar, datos y lo que no se puede leer. Con el lector de verdad."""
import tests._qt_env  # noqa: F401
import os
import subprocess
import sys
import tempfile
import time
import unittest

from PySide6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

import tests.visor_files as VF
from tests.test_visor_read import ROOT, state
from visor import files as F
from visor import window as W

app = QApplication.instance() or QApplication([])


class Base(unittest.TestCase):
    def setUp(self):
        t, s = tempfile.TemporaryDirectory(ignore_cleanup_errors=True), tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.addCleanup(s.cleanup)
        self.d, self.ini = t.name, os.path.join(s.name, "visor.ini")
        self.w = W.Window(store=QSettings(self.ini, QSettings.IniFormat))
        self.w.resize(1000, 700)
        self.w.show()
        self.addCleanup(self.w.close)

    def at(self, name, data=b""):
        p = os.path.join(self.d, name)
        if data:
            with open(p, "wb") as f:
                f.write(data)
        return p

    def wait(self, fn, s=40):
        t = time.monotonic()
        while not fn():
            self.assertLess(time.monotonic() - t, s, "no llega")
            app.processEvents()
            time.sleep(.005)

    def see(self, path):
        self.w.open(path)
        self.wait(lambda: self.w.shown is not None)

    def key(self, k):
        QTest.keyClick(self.w, k)

    def buttons(self):
        app.processEvents()                              # la fila de botones se enseña al colocarse
        return {b.text(): b for b in self.w.card.findChildren(QPushButton) if not b.isHidden()}


class Photos(Base):
    def test_a_raw_first_the_preview_then_all_of_it(self):
        p = VF.dng(self.at("a.dng"))
        before = state(self.d)
        seen = []
        self.w.loader.image.connect(lambda n, r: seen.append((r["stage"], r["levels"][0].width())))
        self.see(p)
        self.wait(lambda: len(seen) > 1)
        self.assertEqual(seen, [("quick", 300), ("full", 900)])
        self.assertTrue(self.w.pill.isHidden())
        self.key(Qt.Key_I)
        self.wait(lambda: self.w.rows)
        self.assertIn(("ISO", "200"), self.w.rows)
        self.assertEqual(state(self.d), before)

    def test_too_new_a_raw_keeps_the_preview_and_says_so(self):
        self.see(VF.dng(self.at("a.dng")))
        self.w.loader.stays.emit(self.w.loader.token, "damaged")
        self.assertIn("Vista previa de la cámara · ", self.w.pill.text())
        self.assertTrue(self.w.pill.property("warn"))

    def test_arrows_go_round_and_only_the_last_one_counts(self):
        for i in range(1, 6):
            self.at(f"f{i}.jpg", VF.jpeg(VF.picture(300 + i, 200)))
        self.see(self.at("f4.jpg"))
        self.assertEqual(self.w.windowTitle(), "f4.jpg   4 de 5")
        for _ in range(3):
            self.key(Qt.Key_Right)                       # deprisa: 5, 1, 2
        self.wait(lambda: self.w.res == (302, 200))
        self.assertTrue(self.w.windowTitle().startswith("f2.jpg "))
        self.key(Qt.Key_Left)
        self.wait(lambda: self.w.res == (301, 200))

    def test_one_alone_has_no_arrows(self):
        self.see(self.at("sola.jpg", VF.jpeg(VF.picture())))
        self.assertTrue(all(a.isHidden() for a in self.w.arrows))

    def test_a_big_one_comes_quick_and_stays_where_you_look(self):
        self.see(self.at("g.jpg", VF.jpeg(VF.picture(5000, 3000))))
        c = self.w.canvas
        self.assertEqual(c.full, (5000, 3000))
        c.set_zoom(1.0, QPointF(100, 100))
        at = QPointF(c.center)
        self.wait(lambda: c.levels[0].width() == 5000)
        self.assertEqual((c.zoom, c.center), (1.0, at))

    def test_cut_and_rubbish(self):
        j = VF.jpeg(VF.picture())
        self.see(self.at("b.jpg", j[:len(j) // 2]))
        self.assertEqual(self.w.shown, "image")
        self.assertIn("falta un trozo", self.w.pill.text())
        self.see(self.at("c.jpg", b"\xff\xd8\xff" + b"\3" * 90))
        self.assertEqual((self.w.shown, self.w.card.head.text()), ("card", "El archivo está dañado"))
        self.buttons()["Siguiente ›"].click()
        self.wait(lambda: self.w.shown == "image")
        self.assertTrue(self.w.windowTitle().startswith("b.jpg "))

    def test_an_svg_called_jpg_is_not_an_svg(self):
        self.see(self.at("a.jpg", VF.SVG.encode()))
        self.assertEqual(self.w.shown, "card")

    def test_what_the_file_says_is_text(self):
        self.see(self.at("a.jpg", VF.jpeg(VF.picture())))
        self.key(Qt.Key_I)
        self.w._data(self.w.loader.token, [("Cámara", "<img src='file:///c:/x.png'><b>x</b>")])
        labels = [x for x in self.w.panel.findChildren(W.QLabel, "vValue") if "<b>" in x.text()]
        self.assertEqual(labels[0].textFormat(), Qt.PlainText)
        self.assertNotIn("<b>", labels[0].toolTip())


class Zoom(Base):
    def setUp(self):
        super().setUp()
        self.see(self.at("a.jpg", VF.jpeg(VF.picture(1800, 1200))))
        self.c = self.w.canvas

    def test_keys(self):
        self.assertEqual(self.w.zoom.text(), "Encajada")
        self.key(Qt.Key_1)
        self.assertEqual((self.w.zoom.text(), self.w.one.isChecked(), self.w.fit_b.isChecked()), ("100 %", True, False))
        self.assertTrue(self.c.spills())
        self.key(Qt.Key_Plus)
        self.assertEqual(self.w.zoom.text(), "125 %")
        self.key(Qt.Key_0)
        self.assertTrue(self.w.fit_b.isChecked())
        self.assertFalse(self.c.spills())

    def test_the_point_under_the_mouse_stays(self):
        at = QPointF(500, 300)

        def under():
            r = self.c.rect_of()
            return round((at.x() - r.x()) / r.width(), 6), round((at.y() - r.y()) / r.height(), 6)
        a = under()
        self.c.step(6, at)
        self.assertEqual(under(), a)

    def test_drag_and_little_map(self):
        self.c.set_zoom(2.0)
        x = self.c.center.x()
        QTest.mousePress(self.c, Qt.LeftButton, pos=QPoint(400, 400))
        QTest.mouseMove(self.c, QPoint(300, 400))
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=QPoint(300, 400))
        self.assertGreater(self.c.center.x(), x)
        m = self.c.map_rect()
        QTest.mouseClick(self.c, Qt.LeftButton, pos=QPoint(int(m.x() + 2), int(m.y() + 2)))
        s = self.c.seen()
        self.assertAlmostEqual(s.x() + s.y(), 0, places=6)              # no se sale de la foto

    def test_full_screen(self):
        self.key(Qt.Key_F)
        self.assertTrue(self.w.isFullScreen() and self.w.bar.isHidden())
        self.key(Qt.Key_Escape)
        self.assertFalse(self.w.isFullScreen() or self.w.bar.isHidden())
        self.assertTrue(self.w.isVisible())


class Drawings(Base):
    def test_sharp_up_close(self):
        self.see(VF.svg(self.at("a.svg")))
        self.assertIn("se ve nítido a cualquier tamaño", self.w.pill.text())
        self.w.canvas.set_zoom(20.0)
        self.wait(lambda: self.w.canvas._patch)
        img, box = self.w.canvas._patch
        self.assertGreaterEqual(img.width(), self.w.canvas.width() - 2)
        self.assertLess(box.width(), .5)


class Models(Base):
    def test_a_box(self):
        ms = VF.models(self.d)
        before = state(self.d)
        self.see(ms["3mf"])
        self.assertEqual((self.w.shown, self.w.pill.text()), ("space", "Ancho 120 · Fondo 60 · Alto 80 mm · 12 triángulos"))
        self.assertTrue(self.w.ruler.isHidden() and self.w.one.isHidden())
        self.w.views["top"].click()
        self.assertTrue(self.w.views["top"].isChecked() and not self.w.views["persp"].isChecked())
        self.w.looks["wire"].click()
        self.assertEqual(self.w.space.r.opts["mode"], "wire")
        self.w.space._click(300, 300, False)
        self.assertEqual(self.w.space.nodes, [])                         # mirar no elige nada
        self.see(ms["stl"])
        self.assertIn("(sin unidades)", self.w.pill.text())
        self.assertTrue(self.w.views["persp"].isChecked())
        self.see(self.at("f.jpg", VF.jpeg(VF.picture())))               # y de vuelta a una foto
        self.assertTrue(self.w.views["top"].isHidden() and not self.w.one.isHidden())
        self.w.close()
        os.remove(self.at("f.jpg"))
        self.assertEqual(state(self.d), before)

    def test_forms_with_only_its_picture(self):
        self.see(VF.forms(self.at("a.pfpart")))
        self.assertEqual(self.w.shown, "image")
        self.assertIn("Solo su miniatura", self.w.pill.text())
        self.assertTrue(self.w.ruler.isHidden() and self.w.views["top"].isHidden() and not self.w.one.isHidden())

    def test_measure_in_mm(self):
        from visor.space import Space
        s = Space()
        s.measured.emit({"mm": 12.5})
        self.assertEqual(s.result, "12,5 mm")
        s.measured.emit(None)
        self.assertEqual(s.result, "")

    def test_a_broken_one_and_no_engine(self):
        self.see(self.at("a.glb", b"glTF" + b"\1" * 300))
        self.assertEqual(self.w.card.head.text(), "El archivo está dañado")
        self.w._failed(self.w.loader.token, "engine", "")
        self.assertEqual(self.w.card.head.text(), "Falta el motor de FORMS")


class Around(Base):
    def test_nothing_open_and_drop(self):
        self.assertIn("Elegir un archivo…", self.buttons())
        self.assertFalse(self.w.open_b.isEnabled())
        p, m = self.at("a.jpg", VF.jpeg(VF.picture())), QMimeData()
        m.setUrls([QUrl.fromLocalFile(self.at("x.exe", b"MZ")), QUrl.fromLocalFile(p)])
        e = QDropEvent(QPointF(5, 5), Qt.MoveAction | Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier)
        self.w.dropEvent(e)
        self.wait(lambda: self.w.shown == "image")
        self.assertEqual(e.dropAction(), Qt.CopyAction)                 # mover borraría el original
        self.assertTrue(os.path.isfile(p))

    def test_cancel(self):
        self.w.open(VF.dng(self.at("a.dng"), 3000, 2000, 0))            # sin vista previa: hay que esperar
        self.wait(lambda: "Cancelar" in self.buttons())
        self.buttons()["Cancelar"].click()
        self.assertEqual(self.w.card.head.text(), "Cancelado")
        self.buttons()["Volver a abrirlo"].click()
        self.wait(lambda: self.w.shown == "image")

    def test_every_reason_has_its_words(self):
        self.see(self.at("a.jpg", VF.jpeg(VF.picture())))
        for code, (head, _t) in F.CODES.items():
            self.w._failed(self.w.loader.token, code, "")
            self.assertEqual(self.w.card.head.text(), head)
        self.w._failed(self.w.loader.token - 1, "big", "")               # lo de un archivo anterior no cuenta
        self.assertNotEqual(self.w.card.head.text(), F.CODES["big"][0])

    def test_closing_takes_the_readers_with_it(self):
        self.see(VF.dng(self.at("a.dng"), 3000, 2000))
        c = self.w.loader.quick.client
        p = c._p
        self.w.close()
        self.assertIsNotNone(p.poll())
        self.assertFalse(self.w.loader.quick._t.is_alive() or self.w.loader.slow._t.is_alive())

    def test_it_is_light_and_closes_well(self):
        """En su proceso: ni el programa, ni la licencia, ni los motores de revelar."""
        p = self.at("a.jpg", VF.jpeg(VF.picture()))
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "from PySide6.QtCore import QTimer\nfrom PySide6.QtWidgets import QApplication\nimport visor.window as W\n"
                "from PySide6.QtCore import QSettings\nW.settings = lambda: QSettings(sys.argv[3], QSettings.IniFormat)\n"
                "a = QApplication([]); QTimer.singleShot(1500, a.closeAllWindows)\n"
                "from visor.main import run\nr = run([sys.argv[2]])\n"
                "print([m for m in ('app', 'engine', 'cv2', 'numpy', 'license', 'rawpy', 'entitlements') if m in sys.modules])\nsys.exit(r)")
        r = subprocess.run([sys.executable, "-c", code, ROOT, p, self.ini], capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "[]"), r.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
