"""CELEBRATION STUDIO, página «Entrega» (lámina CelebrationEntrega, D-338). Fotos sintéticas y Drive simulado."""
import os
import threading
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from tests.test_celebration_album import Base
from tests.test_celebration_final import Drive2, open_bytes

from PIL import Image
from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import celebration.delivery as CD
import celebration.final as CF
import celebration.model as CM
import celebration.store as CS
import portrait.delivery as PD


class TestPagina(Base):
    def setUp(self):
        super().setUp()
        import celebration.view as V
        self.v = V.CelebrationView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "c.ini"), QSettings.IniFormat)
        self.msgs, self.asked, self.yes = [], [], True
        self.v._info = self.msgs.append
        self.v._ask = lambda t, *a: self.asked.append(t) or self.yes
        self.f = self.v.final
        self.f.sync = self.v.selection.sync = True
        self.drive, self.bin = Drive2(), []
        self.f.drive_factory = lambda: self.drive
        self.f.share_dialog = lambda info: {"name": info["name"], "days": 30, "comments": True}
        self.f.trash = lambda ps: [self.bin.append(p) or os.remove(p) for p in ps]
        self.dest = os.path.join(self.dir, "entrega", "Marta y Javier")
        self.v.resize(1290, 700)                       # lo que deja el Shell a 1366 px

    def tearDown(self):
        self.v.shutdown()
        self.v.deleteLater()
        super().tearDown()

    def open(self, dest=True):
        CS.save(self.cfg, self.doc)
        self.v._set_doc(self.doc)
        self.v.show_section("delivery")
        if dest and not self.f.entry():
            self.f.dest = self.dest
            self.f._look()
        self.assertEqual(self.v.frame.current(), "delivery")

    def carmen(self):
        p = CM.add(self.doc, "participants", name="Carmen Ruiz")
        p["consent"]["image"] = "no"
        self.m["baile"]["people"].append(p["id"])
        return p

    def edit_photo(self, name):
        p = CD.finished(self.f.info["every"][self.k[name]])[1]
        self.before[p] = None
        Image.new("RGB", (610, 400), (1, 2, 3)).save(p)
        self.before[p] = open_bytes(p)

    def shown(self, n):
        return not n.isHidden() and n.t.text()

    def texts(self):
        lay = self.f.before
        ws = [lay.itemAt(i).widget() for i in range(lay.count())]
        return [w.t.text() for w in ws if hasattr(w, "t")]

    def test_antes_de_preparar_dice_que_saldra(self):
        self.carmen()
        self.open()
        f = self.f
        self.assertEqual(f.screen, "prepare")
        self.assertEqual([b.text().split("  ")[1] for b in f.chips.values()], ["16", "14", "0"])
        self.assertFalse(f.chips["client"].isEnabled())
        self.assertEqual([(x["name"], x["photos"]) for x in f.folders.items],
                         [("01 Ceremonia", 7), ("02 Cóctel", 5), ("03 Primer baile", 4)])
        self.assertIn("En el disco quedan", f.room.text())
        self.assertEqual(self.texts(), ["1 foto sin editar", "Carmen Ruiz no ha dado permiso de imagen y puede salir en 4"])
        self.assertFalse(f.opts["album"].isEnabled())
        self.assertEqual(f.opt_note["album"].text(), "aún no lo has hecho")
        self.assertFalse(os.path.exists(self.dest))                                 # mirar no escribe nada
        f.chips["picked"].click()
        self.assertEqual([x["photos"] for x in f.folders.items], [6, 4, 4])
        with mock.patch("celebration.final._free_space", return_value=10):
            f._look()
        self.assertEqual(self.shown(f.n_room), "No cabe en el disco")
        self.assertFalse(f.b_make.isEnabled())
        f.see("x", "y", f.info["look"]["base"])
        self.assertEqual([t.key for t in f.l_grid.tiles], [self.k["cer0"]])

    def test_preparar_y_ponerla_al_dia(self):
        self.make(size="20x20")
        self.open()
        f = self.f
        self.assertTrue(f.want("album"))
        self.assertIn("páginas", f.opt_note["album"].text())
        f.b_make.click()
        self.assertEqual((f.screen, self.msgs), ("ready", []))
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "Álbum.pdf")))
        self.assertIn("Preparada hoy a las", f.r_ok.t.text())
        self.assertIn("16 fotos en 3 carpetas · copia para el móvil · álbum en PDF", f.r_ok.s.text())
        self.assertEqual((f.r_sub.text(), f.b_update.isHidden()), ("Está al día", True))
        self.assertEqual(len(CS.load(self.cfg, self.doc["id"])["deliverables"]), 1)  # ya está guardado
        self.v.undo()                                                               # lo entregado no se deshace
        self.assertEqual(len(self.doc["deliverables"]), 1)
        self.edit_photo("cer1")
        self.edit_photo("cock2")
        f.edit()
        f.chips["picked"].click()
        self.assertIn("De la entrega anterior sobra: 2 fotos que ya no van", self.texts())
        f._leave_editing()
        self.assertEqual(sorted(t.caption for t in f.changed.tiles), ["Editada después"] * 2)
        self.assertEqual(f.r_note.text(), "Solo se hacen esas 2.")
        f.edit()
        f.chips["picked"].click()
        f.opts["web"].click()
        f.b_make.click()
        gone = {os.path.basename(p) for p in self.bin}
        self.assertTrue({"cer6.jpg", "cock4.jpg"} <= gone)
        self.assertFalse(os.listdir(os.path.join(self.dest, CF.WEB, "01 Ceremonia")))
        self.assertEqual((f.r_sub.text(), self.msgs), ("Está al día", []))
        self.assertIn("14 fotos en 3 carpetas · álbum en PDF", f.r_ok.s.text())
        with open(os.path.join(self.dest, CF.FULL, "01 Ceremonia", "cer2.jpg"), "ab") as h:
            h.write(b"x")                                                           # alguien toca uno
        f._look()
        self.assertEqual(self.shown(f.r_touch), "Ya tocaste 1 archivo de esa carpeta")

    def test_la_carpeta_ya_no_esta(self):
        self.open()
        self.f.b_make.click()
        os.rename(self.dest, self.dest + "x")
        self.f._look()
        self.assertEqual(self.shown(self.f.r_gone), "No encuentro la carpeta de la entrega")
        self.assertTrue(self.f.c_drive.isHidden())

    def test_elegir_carpeta(self):
        self.open()
        f, full = self.f, os.path.join(self.dir, "cosas")
        os.makedirs(os.path.join(full, "algo"))
        f.ask_folder = lambda: full
        f.choose()
        self.assertEqual(f.dest, os.path.join(full, "Marta y Javier"))              # con cosas dentro, en una suya
        f.ask_folder = lambda: os.path.join(full, "algo")
        f.choose()
        self.assertEqual(f.dest, os.path.join(full, "algo"))
        f.ask_folder = lambda: ""
        f.choose()
        self.assertEqual(f.dest, os.path.join(full, "algo"))

    def test_quien_sale_y_mandarla(self):
        p = self.carmen()
        self.open()
        f = self.f
        f.b_make.click()
        self.assertFalse(f.b_share.isEnabled())
        self.assertEqual(self.shown(f.d_doubt), "Antes de subir, di si Carmen Ruiz sale en 4 fotos")
        f.share()
        self.assertEqual(list(self.drive.files), ["root"])                          # sin contestar, ni una carpeta
        f.d_doubt.b.click()
        self.assertEqual((f.screen, f.w_t.text(), len(f.shows.tiles)), ("who", "¿Sale Carmen Ruiz?", 4))
        g = f.shows
        g.resize(900, g.height())
        QTest.mouseClick(g, Qt.LeftButton, pos=g.buttons(0)["yes"].center().toPoint())
        self.assertIs(f.said(g.tiles[0].key, p["id"]), True)
        self.assertEqual((self.shown(f.w_out), self.shown(f.w_left)), ("1 foto no irá en el enlace", "3 fotos por contestar"))
        g.focus = 1
        QTest.keyClick(g, Qt.Key_N)
        self.v.undo()                                                               # Ctrl+Z vuelve a preguntarlo
        self.assertEqual(self.shown(f.w_left), "3 fotos por contestar")
        self.yes = False
        f.none_left()
        self.assertEqual(self.shown(f.w_left), "3 fotos por contestar")
        self.yes = True
        f.none_left()
        f.b_done.click()
        self.assertEqual(f.screen, "ready")
        self.assertTrue(f.b_share.isEnabled())
        self.assertEqual(self.shown(f.d_out), "1 foto no irá en el enlace")
        self.yes = False
        f.share()
        self.assertEqual(list(self.drive.files), ["root"])
        self.yes = True
        f.share()
        up = [x["name"] for x in self.drive.files.values() if x["name"].endswith(".jpg")]
        self.assertEqual(len(up), 15)
        self.assertFalse(any("baile0" in n for n in up))
        self.assertIn("Entrega subida", self.msgs[-1])
        self.assertEqual(QGuiApplication.clipboard().text(), f.link()["url"])
        self.assertIn("Compartida hasta el", f.d_sub.text())
        self.assertNotIn("cut", f.entry())
        CM.item(self.doc, "participants", p["id"])["consent"]["image"] = "si"       # cambia de idea
        self.v._changed("Permiso")
        f._look()
        self.assertFalse(self.shown(f.d_out))

    def test_parar_y_retomar_la_subida(self):
        self.open()
        f = self.f
        f.b_make.click()
        real, n = self.drive.upload, []

        def cut(path, parent, progress=None):
            n.append(1)
            if len(n) == 6:
                raise ConnectionError("sin red")
            return real(path, parent)
        self.drive.upload = cut
        f.share()
        self.assertIn("se ha cortado", self.msgs[-1])
        self.assertEqual(self.shown(f.d_cut), "Subida a medias · 5 de 16")
        self.assertIsNone(f.link())                                                 # hasta acabar, nadie la ve
        f.share_dialog = lambda _i: self.fail("al seguir no se vuelve a preguntar")
        f.d_cut.b.click()
        self.assertFalse(self.shown(f.d_cut))
        up = [x["name"] for x in self.drive.files.values() if x["name"].endswith(".jpg")]
        self.assertEqual((len(up), len(set(up))), (16, 16))

    def wait(self, ok, s=20):
        t = time.time()
        while not ok() and time.time() - t < s:
            QApplication.processEvents()
            time.sleep(.005)
        self.assertTrue(ok())

    def test_en_un_hilo_parar_y_cambiar_de_celebracion(self):
        """Lo de verdad: la ventana sigue viva, se para sin dejar nada y lo hecho va a su celebración."""
        self.open()
        f, go, real = self.f, threading.Event(), CF._render
        f.sync = False
        inside = threading.Event()

        def slow(*a):
            inside.set()
            go.wait(10)
            return real(*a)
        with mock.patch("celebration.final._render", slow):
            f.b_make.click()
            self.wait(inside.is_set)
            self.assertIn("Preparando", f.run.t.text())
            self.assertFalse(f.b_make.isEnabled())
            f.run.b.click()
            go.set()
            self.wait(lambda: f.job is None and f.reader is None)
        self.assertEqual((os.path.exists(self.dest), self.doc["deliverables"], f.screen), (False, [], "prepare"))
        self.assertTrue(f.run.isHidden())
        first = self.doc["id"]
        go.clear(), inside.clear()
        with mock.patch("celebration.final._render", slow):
            f.b_make.click()
            self.wait(inside.is_set)
            other = CM.new_project("Otra boda", "boda", "2027-07-01")
            CS.save(self.cfg, other)
            self.v.open_project(other["id"])
            go.set()
            self.wait(lambda: f.job is None and f.reader is None)
        self.assertEqual(self.v.doc["deliverables"], [])
        self.assertEqual(CS.load(self.cfg, first)["deliverables"][0]["photos"], 16)
        self.v.open_project(first)
        self.v.show_section("delivery")
        self.wait(lambda: f.reader is None and f.info is not None)
        self.assertEqual((f.screen, f.r_sub.text()), ("ready", "Está al día"))

    def test_cabe_a_1366(self):
        p = self.carmen()
        self.open()
        self.v.show()
        f = self.f
        f.b_make.click()
        for k in ("prepare", "ready", "who"):
            f.editing = k == "prepare"
            f.pid = p["id"]
            f.show(k)
            QApplication.processEvents()
            body = f.screens[k].widget()
            self.assertLessEqual(body.minimumSizeHint().width(), f.screens[k].viewport().width(), k)
        self.assertGreater(f.shows.index_at(QPointF(20, 20)), -1)

    def test_errores_se_dicen(self):
        self.open()
        with mock.patch("celebration.final._render", side_effect=OSError("roto")):
            self.f.b_make.click()
        self.assertIn("No se han podido preparar", self.msgs[-1])
        with mock.patch("celebration.final.prepare", side_effect=PD.NotAllowed("El disco se ha llenado.")):
            self.f.editing = True
            self.f._look()
            self.f.b_make.click()
        self.assertIn("El disco se ha llenado", self.msgs[-1])


if __name__ == "__main__":
    unittest.main()
