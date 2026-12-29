"""«Convertir un cartel en diseño» en la ventana de verdad (D-510): repasar, marcar, deshacer, cancelar y crear; con el marco nuevo y sin él."""
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

import cv2
import numpy as np
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import flat_poster as F
import flat_poster_ui as U
import flat_reader as R
import graphics_engine as G
from actions import bind as AB
from tests.shell_frame_case import FrameCase, pump
from tests.test_flat_poster import TEXTS, Fake, Foto, poster


class Same(Fake):
    """El mismo resultado en todas las lecturas de un cartel, también si se lee otra vez."""

    def read(self, im):
        r = super().read(im)
        if self.n == 3:
            self.n = 0
        return r


class Pantalla(FrameCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dir = tempfile.mkdtemp()
        cls.file = os.path.join(cls.dir, "Sol de tarde.png")
        cv2.imencode(".png", poster())[1].tofile(cls.file)
        cls.f.set_environment("PF-CRV")
        cls.sh.switch("graphics")
        cls.v = cls.sh.made("graphics")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.dir, True)

    def setUp(self):
        super().setUp()
        self.sh.switch("graphics")
        self.v._start(G.design_from_preset("Instagram vertical 4:5"))
        R.use(Same((), (("tarde", "tardo"), ("€", "e"))))
        self.said = []
        for name, fn in (("_warn", lambda _v, t, x: self.said.append(x)), ("_sure", lambda *_a: True)):
            p = mock.patch.object(U, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        R.use(None)
        if self.v.flat_page is not None:
            self.v.flat_page.leave()
        if self.v._flat_offer is not None:
            self.v._flat_offer.shut()
        pump()

    def until(self, ok, s=30):
        t = time.time() + s
        while not ok() and time.time() < t:
            QApplication.processEvents()
            time.sleep(.003)
        self.assertTrue(ok())

    def open(self, path="", fonts=False):
        U.open_flat(self.v, path or self.file)
        p = self.v.flat_page
        self.until(lambda: p.state != "wait" and (not fonts or not p.fonts.isActive()))
        pump()
        return p

    def words(self, p):
        return [b.text() for b in p.side.findChildren(U.IN.QPushButton)]

    def test_review_to_design(self):
        before = open_bytes(self.file)
        p = self.open()
        self.assertEqual((p.state, len(p.pieces), p.count.text()), ("review", len(TEXTS), "5 textos · 2 por mirar"))
        self.assertEqual((p.steps["next"].value(), p.steps["main"].value()), ("2 por mirar", "5 textos"))
        self.assertIn("Puede haber fallos sin marcar", " ".join(x.text() for x in p.side.findChildren(U.QLabel)))
        p.go_next()
        self.assertEqual(p.sel.text, "Sol de tarde")
        self.assertEqual([s.cursor.selectedText() for s in p.field.extraSelections()], ["tarde"])
        self.assertIn("La otra lectura: tardo", self.words(p))
        p.ok.click()                                          # «Está bien» lleva al siguiente por mirar
        self.assertEqual(p.sel.text, "8,50 €")
        p.ok.click()
        self.assertEqual((p.sel, p.steps["next"].value(), p.steps["next"].isEnabled()), (None, "todo mirado", False))
        p.show_tab("result")
        self.until(lambda: p.state == "review")
        self.assertEqual((p.tab, self.v.d["name"] != "Sol de tarde"), ("result", True))
        p.steps["main"].click()
        self.until(lambda: self.v.flat_page is None)
        d = self.v.d
        self.assertEqual((d["name"], d["w"], len(d["elements"]), d["elements"][0]["locked"]), ("Sol de tarde", 1000, 1 + len(TEXTS), True))
        self.assertEqual(sorted(e["text"] for e in d["elements"][1:]), sorted(t[0] for t in TEXTS))
        self.assertIs(self.v.root_stack.currentWidget(), self.v.editor)
        self.assertTrue(os.path.exists(self.v.doc_path()))
        self.assertEqual(open_bytes(self.file), before)

    def test_type_keep_and_undo(self):
        p = self.open()
        p.open(next(x for x in p.pieces if x.text.startswith("Sol")))
        p.field.selectAll()
        QTest.keyClicks(p.field, "Luna")
        self.assertEqual((p.sel.text, p.sel.pending(), len(p.past)), ("Luna", False, 1))      # escribir seguido es un paso
        p.keep(p.sel)
        self.assertEqual(p.steps["main"].value(), "4 textos")
        self.v.undo()                                         # los botones del marco y Ctrl+Z, aquí, son de esta pantalla
        self.v.undo()
        self.assertEqual([x.text for x in p.pieces if x.text.startswith(("Sol", "Luna"))], ["Sol de tarde"])
        AB.run("graphics.edit.redo", external=False)
        self.assertIn("Luna", [x.text for x in p.pieces])

    def test_half_done_is_not_lost(self):
        p = self.open()
        p.keep(p.pieces[0])
        self.v.open_home()
        AB.run("graphics.file.open_flat")
        self.assertIs(self.v.root_stack.currentWidget(), p)
        self.assertTrue(p.pieces[0].keep)

    def test_mark_by_hand(self):
        p = self.open()
        p.pieces = [x for x in p.pieces if not x.text.startswith("Sol")]
        R.use(R.NoReader(R.MAC))
        p.toggle_mark()
        self.assertTrue(p.steps["mark"].is_on())
        a, b = (p.board.to_view(*x).toPoint() for x in ((40, 110), (900, 320)))
        QTest.mousePress(p.board, Qt.LeftButton, Qt.NoModifier, a)
        QTest.mouseMove(p.board, (a + b) / 2)
        QTest.mouseMove(p.board, b)
        QTest.mouseRelease(p.board, Qt.LeftButton, Qt.NoModifier, b)
        self.until(lambda: p.sel is not None)
        self.assertTrue(p.sel.hand and p.sel.pending() and not p.ok.isEnabled())
        self.assertIn("Aquí no he podido leer nada", [x.text() for x in p.side.findChildren(U.QLabel)])
        QTest.keyClicks(p.field, "Sol de tarde")
        self.until(lambda: not p.later.isActive() and not p.fonts.isActive())
        self.assertIn("Pacifico", [f for f, _b, _i in p.sel.fonts])
        self.assertTrue(p.ok.isEnabled())

    def test_click_on_the_poster_opens_its_card(self):
        p = self.open()
        x = next(x for x in p.pieces if x.text.startswith("NUEVO"))
        QTest.mouseClick(p.board, Qt.LeftButton, Qt.NoModifier, p.board.to_view(x.cx, x.cy).toPoint())
        self.assertIs(p.sel, x)
        QTest.keyClick(p.board, Qt.Key_Escape)
        self.assertIsNone(p.sel)

    def test_photo_of_a_poster(self):
        im, q = Foto().shot()
        f = os.path.join(self.dir, "foto.png")
        cv2.imwrite(f, im)
        p = self.open(f)
        self.assertEqual((p.state, p.steps["main"].word(), p.steps["mark"].isVisible()), ("corners", "Enderezar y leer", False))
        a, b = p.board.to_view(*p.board.corners[0]).toPoint(), p.board.to_view(300, 240).toPoint()
        QTest.mousePress(p.board, Qt.LeftButton, Qt.NoModifier, a)
        QTest.mouseMove(p.board, b)
        QTest.mouseRelease(p.board, Qt.LeftButton, Qt.NoModifier, b)
        self.assertLess(abs(p.board.corners[0][0] - 300) + abs(p.board.corners[0][1] - 240), 6)
        p.steps["main"].click()
        self.until(lambda: p.state != "wait")
        self.assertEqual(p.state, "review")
        self.assertLess(p.im.shape[1], im.shape[1] - 300)

    def test_no_reader_and_nothing_found(self):
        R.use(R.NoReader(R.MAC))
        p = self.open()
        self.assertEqual(p.state, "none")
        self.assertIn("Mac", " ".join(x.text() for x in p.side.findChildren(U.QLabel)))
        self.assertEqual(self.words(p), ["Marcar los textos a mano", "Ponerlo entero como imagen", "Probar con otra imagen"])
        p.side.findChildren(U.IN.QPushButton)[0].click()
        self.assertTrue(p.state == "review" and p.board.marking)
        p.leave()
        R.use(Fake())
        with mock.patch.object(Fake, "read", lambda s, im: R.Read()):
            f = os.path.join(self.dir, "liso.png")
            cv2.imwrite(f, np.full((300, 200, 3), 90, np.uint8))
            p = self.open(f)
            self.assertIn("No encuentro ningún texto", [x.text() for x in p.side.findChildren(U.QLabel)])
            p.whole()
        self.assertEqual((self.v.d["w"], self.v.d["h"], self.v.flat_page), (200, 300, None))

    def test_cancel_while_reading_and_broken_file(self):
        d = self.v.d
        U.open_flat(self.v, self.file)
        p = self.v.flat_page
        self.assertEqual((p.state, [k for k, b in p.steps.items() if not b.isHidden()]), ("wait", ["cancel"]))
        p.steps["cancel"].click()
        pump(20)
        self.assertIsNone(self.v.flat_page)
        self.assertIs(self.v.d, d)
        self.assertIs(self.v.root_stack.currentWidget(), self.v.editor)
        f = os.path.join(self.dir, "roto.jpg")
        with open(f, "wb") as h:
            h.write(b"no soy una foto")
        U.open_flat(self.v, f)
        self.until(lambda: self.v.flat_page is None)
        self.assertEqual(len(self.said), 1)

    def test_dropping(self):
        """Soltar pone la imagen como siempre; solo si parece un cartel sale una línea, que se deja pasar."""
        n = len(self.v.d["elements"])
        self.v.place_photo(self.file, QPointF(300, 300))
        U.offer(self.v, self.file)
        self.assertEqual(len(self.v.d["elements"]), n + 1)
        o = self.v._flat_offer
        self.until(lambda: o.isVisible())
        o.shut()
        self.assertIsNone(self.v._flat_offer)
        with mock.patch.object(Same, "read", lambda s, im: R.Read([[R.Word("7", (400, 400, 60, 90))]])):
            U.offer(self.v, self.file)
            self.until(lambda: self.v._flat_offer is None)
        U.offer(self.v, "foto.arw")
        self.assertIsNone(self.v._flat_offer)

    def test_with_the_new_frame(self):
        self.on()
        try:
            for w, h in ((1366, 768), (1920, 1080), (1100, 700)):
                self.sh.resize(w, h)
                p = self.open()
                QTest.qWait(320)
                p.go_next()
                pump(20)
                fc = self.f

                def box(x):
                    return x.rect().translated(x.mapTo(fc.root, QPoint(0, 0)))
                own = [box(p.top), box(p.low), box(p.side)]
                frame = [box(g) for g in (fc.left, fc.right, fc.low_left, fc.low_right, fc.bar) if g.isVisible()]
                for i, a in enumerate(own):
                    self.assertTrue(fc.root.rect().contains(a), (w, i, a))
                    for b in frame + own[i + 1:]:
                        self.assertFalse(a.intersects(b), (w, i, a, b))
                self.assertGreater(p.board.free.height(), 300)
                p.keep(p.sel)
                fc._edit("undo")
                self.assertIs(self.v.root_stack.currentWidget(), p)
                self.assertFalse(p.past or any(x.keep for x in p.pieces))
                p.leave()
                pump()
                self.assertTrue(self.v.marco_flota)
        finally:
            self.f.set_on(False)
            pump()

    def test_everywhere_to_find_it(self):
        from actions import registry as REG
        self.assertIsNotNone(REG.get("graphics.file.open_flat"))
        with mock.patch.object(U, "_ask_open", lambda _v: ""):
            AB.run("graphics.file.open_flat")
        self.assertIsNone(self.v.flat_page)
        self.assertEqual(U.question(F.Piece("8,50 e", 0, 0, 1, 1, doubts=F.rules("8,50 e"))), "¿Es 8,50 €?")
        self.assertEqual(U.question(F.Piece("Del I de junio", 0, 0, 1, 1, doubts=F.rules("Del I de junio"))), "¿Es un 1?")


def open_bytes(f):
    with open(f, "rb") as h:
        return h.read()


if __name__ == "__main__":
    unittest.main()
