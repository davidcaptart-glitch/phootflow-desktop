"""PhootFlow en directo: las ventanas «Invitados» y «Recibir fotos» con los motores de verdad, contra un servidor de mentira en este
equipo. Fotos sintéticas; nada sale a Internet."""
import tests._qt_env  # noqa: F401
import ftplib
import json
import os
import re
import unittest
from unittest import mock

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QDialog, QLabel, QPushButton

import settings_link as SL
from live import guests as G
from live import guests_view as GV
from live import phone as P
from live import receive as RC
from live import receive_view as RV
from live import ui_kit as K
from tests import test_live_view as TV
from tests.fake_guests_server import FakeServer
from tests.test_live_guests import jpg

app = TV.app


def read_qr(im: QImage) -> str:
    import cv2
    import numpy as np
    g = im.convertToFormat(QImage.Format_Grayscale8)
    a = np.frombuffer(g.constBits(), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()]
    return cv2.QRCodeDetector().detectAndDecode(a.copy())[0]


def texts(w) -> str:
    app.processEvents()                                         # lo recién añadido se enseña en la vuelta siguiente
    return "\n".join(x.text() for x in w.findChildren(QLabel) + w.findChildren(QPushButton) if x.isVisibleTo(w))


class Base(TV.Base):
    server_on = True

    def setUp(self):
        super().setUp()
        self.srv = FakeServer()
        self.addCleanup(self.srv.stop)
        os.makedirs(self.cfg, exist_ok=True)
        if self.server_on:
            with open(G.config_path(self.cfg), "w") as f:
                json.dump({"server": self.srv.url}, f)
        self.v.desk_kw = dict(address=lambda: "127.0.0.1", ports=(0, 0), min_free=0)
        self.begin()
        self.p = self.v.gpage
        self.v.ways.choose(True)                                # la galería con servidor, aunque esté apagado
        self.p._ask = mock.Mock(return_value=True)
        self.p._warn = mock.Mock()

    def keep(self, n=1):
        old = set(self.v.s.photos)
        self.arrive(n)
        new = sorted(set(self.v.s.photos) - old)
        for k in new:
            self.v.s.decide(k, keep=True)
        return new

    def open(self, **kw):
        self.v.frame.go("guests")
        app.processEvents()
        self.p.f["title"].setText("Boda <b>de</b> prueba")
        self.p.f["studio"].setText("Estudio Luz")
        self.p.f["contact"].setText("hola@ejemplo.test")
        for k, on in kw.items():
            getattr(self.p, k).setChecked(on)
        self.assertTrue(self.p.b_open.isEnabled())
        self.p.b_open.click()
        self.assertEqual(self.p.view, "open")
        return self.v.guests

    def again(self):
        g = self.v.guests
        g._checked = g._asked = -1e9
        g.poke()

    def pick(self, *keys):
        m = self.p.list.selectionModel()
        for i, r in enumerate(self.p.model.rows):
            if r["key"] in keys:
                m.select(self.p.model.index(i), QItemSelectionModel.Select)


class Off(Base):
    server_on = False

    def test_without_a_server_it_says_so_and_publishes_nothing(self):
        self.keep()
        self.v.frame.go("guests")
        app.processEvents()
        self.p.f["studio"].setText("Estudio Luz")
        self.p.c_mark[G.TILED].click()
        self.assertTrue(self.p.off.isVisible())
        self.assertIn("no se publica nada", texts(self.p))
        self.assertFalse(self.p.b_open.isEnabled())
        self.assertEqual(self.p.status.text(), "●  Apagada")
        self.assertFalse(self.v.guests.is_open())
        self.v.stop_event()                                     # lo preparado sigue ahí
        self.v.resume_event({"folder": self.folder})
        self.v.ways.choose(True)
        self.v.frame.go("guests")
        app.processEvents()
        self.assertEqual(self.p.f["studio"].text(), "Estudio Luz")
        self.assertTrue(self.p.c_mark[G.TILED].isChecked())
        self.assertEqual(self.srv.log, [])


class Guests(Base):
    def test_open_with_the_corner_mark_and_a_code_that_reads(self):
        a, b = self.keep(2)
        self.v.frame.go("guests")
        app.processEvents()
        self.assertTrue(self.p.c_mark[G.CORNER].isChecked())    # D-375
        self.assertTrue(self.p.o_which[G.KEPT].isChecked())
        self.assertFalse(self.p.sw_up.isChecked())
        self.assertFalse(self.p.b_open.isEnabled())             # falta tu estudio
        self.assertIn("tu estudio", self.p.missing.text())
        g = self.open()
        self.until(lambda: g.state()["published"] == 2 and self.p.qr.text)
        self.assertEqual(self.p.qr.text, g.link())
        self.assertEqual(read_qr(self.p.qr.grab().toImage()), g.link())
        self.until(lambda: self.p.n_out.value.text() == "2" and self.p.n_wait.value.text() == "0")
        self.assertEqual(self.p.status.text(), "●  Abierta")
        self.assertEqual(self.v.published.text()[:22], "Ahora mismo no se publ")     # hasta volver a «Evento»
        self.v.frame.go("event")
        self.assertIn("abierta", self.v.published.text())
        self.assertEqual(GV.about(self.cfg)["studio"], "Estudio Luz")
        self.assertEqual(self.p.s.store.get("meta", "guest_draft"), None)

    def test_changing_the_mark_sends_the_copies_again(self):
        self.keep()
        g = self.open()
        self.until(lambda: g.state()["published"] == 1 and not g.state()["waiting"])
        old = next(b for (_i, s), b in self.srv.files.items() if s == "grande")
        self.p.b_side.click()
        self.assertEqual(self.p.b_open.text(), "Guardar los cambios")
        self.p.c_mark[G.CLEAN].click()
        until = g.state()["until"]
        self.p.b_open.click()
        self.until(lambda: next(b for (_i, s), b in self.srv.files.items() if s == "grande") != old)
        self.assertEqual(g.state()["until"], until)             # la fecha no se toca sin pedirlo

    def test_take_out_put_back_and_groups(self):
        a, b = self.keep(2)
        g = self.open()
        self.until(lambda: self.p.n_out.value.text() == "2")
        self.assertFalse(self.p.b_off.isEnabled())
        self.pick(a)
        self.p._ask_text = lambda *x: "Mesa <i>1</i>"
        self.p._new_group([a])
        self.assertEqual([r["groups"] for r in g.listing()], [["mesa-i-1-i"], []] if g.listing()[0]["key"] == a else [[], ["mesa-i-1-i"]])
        self.assertIn("Mesa <i>1</i>", texts(self.p))            # tal cual, sin formato
        self.pick(a)
        self.p.b_off.click()
        self.until(lambda: g.state()["published"] == 1)
        self.assertEqual([r["key"] for r in self.p.model.rows], [b])
        self.p._filter("off")
        TV.spin(20)
        self.assertEqual([r["key"] for r in self.p.model.rows], [a])
        self.pick(a)
        self.assertEqual(self.p.b_off.text(), "Volver a ponerlas")
        self.p.b_off.click()
        self.until(lambda: g.state()["published"] == 2)
        self.assertTrue(self.v.s.photos[a].keep)                # quitarla de la galería no la descarta

    def test_one_by_one_nothing_goes_until_chosen(self):
        a, b = self.keep(2)
        self.v.frame.go("guests")
        self.p.o_which[G.HAND].click()
        g = self.open()
        self.until(lambda: g.state()["created"])
        self.assertEqual(g.state()["published"], 0)
        self.p._filter("pick")
        TV.spin(20)
        self.assertEqual(len(self.p.model.rows), 2)
        self.pick(b)
        self.assertEqual(self.p.b_off.text(), "Publicar")
        self.p.b_off.click()
        self.until(lambda: g.state()["published"] == 1)

    def test_moments_in_party_order_and_renaming_keeps_photos(self):
        self.assertEqual([m["name"] for m in GV.sorted_moments([{"name": "Baile", "from": "00:30"}, {"name": "x"}, {"name": "Cena", "from": "21:00"},
                                                                {"name": "Misa", "from": "12:00"}])], ["Misa", "Cena", "Baile", "x"])
        a, = self.keep()
        g = self.open()
        g.configure(groups=["Mesa 1", "Mesa 2"])
        g.tag([a], "mesa-1")

        def edit(d):
            d.rows[0][1].setText("Mesa de los novios")
            d.findChildren(QPushButton)
            return QDialog.Accepted
        self.p._exec = edit
        self.p.edit_names("groups")
        self.assertEqual([(x["id"], x["name"]) for x in g.state()["groups"]], [("mesa-1", "Mesa de los novios"), ("mesa-2", "Mesa 2")])
        self.assertEqual(g.listing()[0]["groups"], ["mesa-1"])

    def test_why_some_do_not_go_and_see_takes_you_there(self):
        a, b = self.keep(2)
        self.v.s.wall_hide(a)
        self.open()
        self.until(lambda: "1 foto no sale" in texts(self.p))
        self.assertIn("La has quitado tú", texts(self.p))
        next(x for x in self.p.findChildren(QPushButton) if x.text() == "Ver" and x.isVisible()).click()
        self.assertEqual((self.v.frame.current(), self.v.review.key), ("review", a))

    def test_extend_let_go_and_the_notice_outside(self):
        self.keep()
        g = self.open()
        g.configure(days=1)
        self.p.refresh()
        self.assertIn("Se borra mañana", texts(self.p))
        n, = [x for x in SL.notices(self.cfg) if x.section == "ws:live"]
        self.assertIn("Boda", n.text)
        until = g.state()["until"]
        self.p.extend()
        TV.spin(20)
        self.assertAlmostEqual(g.state()["until"], until + 30 * 86400, delta=5)
        self.assertNotIn("Se borra mañana", texts(self.p))
        self.until(lambda: abs(self.srv.g["set"]["cierra"] / 1000 - g.state()["until"]) < 2)
        g.configure(days=1)
        self.p._let_go()
        TV.spin(20)
        self.assertNotIn("Se borra mañana", texts(self.p))
        self.assertEqual([x for x in SL.notices(self.cfg) if x.section == "ws:live"], [])

    def test_the_panel_offers_the_event_that_ends_soon(self):
        self.keep()
        self.open().configure(days=1)
        self.v.stop_event()
        self.v.frame.go("panel")
        self.assertTrue(self.v.c_gone.isVisible())
        self.v.open_guests(self.folder)
        app.processEvents()
        self.assertEqual((self.v.frame.current(), self.p.view), ("guests", "open"))
        self.until(lambda: self.p.qr.text)

    def test_no_network_is_said_and_it_goes_out_later(self):
        self.srv.down = True
        self.keep()
        g = self.open()
        self.until(lambda: "Sin conexión" in texts(self.p))
        self.assertEqual(self.p.qr.text, "")
        self.assertFalse(self.p.b_print.isEnabled())
        self.assertEqual(self.p.status.text(), "●  Esperando conexión")
        self.srv.down = False
        g.poke()
        self.until(lambda: self.p.n_out.value.text() == "1" and "Sin conexión" not in texts(self.p))

    def test_close_now_wipes_and_a_new_one_has_another_code(self):
        self.keep()
        g = self.open()
        self.until(lambda: self.p.n_out.value.text() == "1")
        link = g.link()
        self.v.wall.set("qr", True)
        self.assertEqual(self.v.wall.stage.link, link)
        self.p.b_close.click()
        self.assertEqual(self.v.wall.stage.link, "")            # la sala no enseña un código que ya no vale
        self.until(lambda: self.p.view == "setup" and "Ya no queda ninguna copia" in texts(self.p))
        self.assertEqual((self.srv.files, g.state()["published"]), ({}, 0))
        self.p.b_open.click()
        self.until(lambda: g.link())
        self.assertNotEqual(g.link(), link)

    def test_new_link_leaves_the_room_until_it_works(self):
        self.keep()
        g = self.open()
        self.until(lambda: self.p.qr.text)
        old = g.link()
        self.srv.down = True
        self.p.b_link.click()
        self.assertEqual((self.p.qr.text, self.v.wall.stage.link), ("", ""))
        self.srv.down = False
        g.poke()
        self.until(lambda: self.p.qr.text and self.p.qr.text != old)
        self.until(lambda: self.v.wall.stage.link == g.link())

    def test_the_code_in_the_room_reads_and_is_never_inherited(self):
        self.keep()
        g = self.open()
        self.until(lambda: self.p.b_wall.isEnabled())
        self.p.b_wall.click()
        self.assertEqual(self.p.b_wall.text(), "Quitar de la pantalla del evento")
        self.until(lambda: self.v.wall.stage.link == g.link())
        st = self.v.wall.stage
        st.running = True
        im = QImage(1920, 1080, QImage.Format_RGB32)
        im.fill(QColor("red"))
        p = QPainter(im)
        st.paint(p, GV.QRectF(im.rect()), app.font())
        p.end()
        self.assertEqual(read_qr(im), g.link())
        with open(os.path.join(self.cfg, "directo", "pantalla.json"), encoding="utf-8") as f:
            self.assertNotIn('"qr"', f.read())

    def test_the_cards_read(self):
        im = QImage(1654, 2339, QImage.Format_RGB32)            # A4 a 200 ppp
        im.fill(QColor("white"))
        link = "https://ejemplo.test/#" + "aB3_" * 10 + "xyz"
        GV.print_cards(im, link, "Boda de Laura y Pablo en la Finca El Olivar de Arriba", "Estudio Luz")
        for x, y in ((0, 0), (827, 1169)):
            self.assertEqual(read_qr(im.copy(x, y, 827, 1169)), link)

    def test_the_tray(self):
        a, b = self.keep(2)
        g = self.open(sw_up=True)
        self.until(lambda: self.p.n_out.value.text() == "2")
        i = g.s.store.get(G.P, a)["id"]
        self.srv.g["pet"]["p" * 22] = {"foto": i, "motivo": "menor", "nota": "<img src=x> sale mi hija", "contacto": "m@ejemplo.test", "desde": 0, "oculta": True}
        self.srv.g["sub"]["u" * 22] = jpg()
        self.srv.g["sub"]["v" * 22] = b"MZ no es una foto"
        self.again()
        self.until(lambda: self.v.badge.text() == "3" and self.v.badge.isVisible())
        self.p.b_tray.click()
        self.assertIn("<img src=x> sale mi hija", texts(self.p))
        self.assertEqual(self.p.ask_note.textFormat(), Qt.PlainText)
        self.assertIn("Es un menor", self.p.ask_info.text())

        def button(text, on=True):
            return [x for x in self.p.w["inbox"].findChildren(QPushButton) if x.text() == text and x.isVisible() and x.isEnabled() == on]
        self.assertFalse(button("Aceptar"))                     # sin haberla visto no se acepta
        self.until(lambda: len(button("Aceptar")) == 1 and "no es una foto" in texts(self.p))
        button("Aceptar")[0].click()
        self.until(lambda: self.v.badge.text() == "2")
        self.assertEqual(len(os.listdir(g.dir)), 1)
        self.until(lambda: g.state()["published"] == 3)
        self.assertEqual(g.wanted()["invitado:" + "u" * 22]["mark"], G.CLEAN)     # su foto no lleva tu marca
        button("No")[0].click()
        self.until(lambda: self.v.badge.text() == "1")
        self.p.b_yes.click()
        self.until(lambda: not self.v.badge.isVisible())
        self.assertEqual(self.srv.g["veto"], [i])
        self.assertTrue(self.v.s.photos[a].keep)
        self.assertIn(a, self.v.s.wall_hidden())
        self.assertIn("Nadie ha pedido", texts(self.p))

    def test_removing_without_network_is_honest(self):
        a, = self.keep()
        g = self.open()
        self.until(lambda: self.p.n_out.value.text() == "1")
        self.srv.g["pet"]["p" * 22] = {"foto": g.s.store.get(G.P, a)["id"], "motivo": "yo", "nota": "", "contacto": "", "desde": 0, "oculta": True}
        self.again()
        self.until(lambda: self.v.badge.text() == "1")
        self.p._go("inbox")
        self.srv.down = True
        self.p.b_yes.click()
        self.until(lambda: "Ya no volverá a salir" in self.p.ask_said.text())
        self.assertNotIn(a, g.wanted())

    def test_nothing_about_faces(self):
        self.open()
        everything = " ".join(x.text() for x in self.p.findChildren(QLabel) + self.p.findChildren(QPushButton))
        self.assertIsNone(re.search(r"selfie|cara\b|rostro|reconoc", everything, re.I))


class Receive(Base):
    def setUp(self):
        super().setUp()
        self.r = self.v.receive
        self.r._ask = mock.Mock(return_value=True)

    def test_the_camera_off_by_default_and_on_until_you_turn_it_off(self):
        self.assertEqual((self.v.desk.cam, self.v.desk.tel), (None, None))      # nada escucha sin pedirlo
        self.v.now.b_receive.click()
        self.assertEqual(self.v.frame.current(), "receive")
        it = self.v.frame.nav.currentItem()
        self.assertEqual(it.text().split("\n")[0], "En directo")
        self.v.frame.nav.itemClicked.emit(it)
        self.assertEqual(self.v.frame.current(), "now")
        self.v.now.b_receive.click()
        t = texts(self.r)
        for x in ("La Sony α6700 no puede", "Aún sin probar", "no va cifrado", "Apagado"):
            self.assertIn(x, t)
        self.r.sw_cam.click()
        d = self.v.desk
        self.assertIsNotNone(d.cam)
        self.assertEqual((self.r.vals["address"].text(), self.r.vals["port"].text()), ("127.0.0.1", str(d.cam.port)))
        self.assertEqual(self.r.vals["password"].text().replace(" ", ""), d.password)
        f = ftplib.FTP(encoding="utf-8")
        f.connect("127.0.0.1", d.cam.port, timeout=10)
        with self.assertRaises(ftplib.error_perm):
            f.login("phootflow", "00000000" if d.password != "00000000" else "1")
        self.until(lambda: "Contraseña equivocada" in texts(self.r))
        f.login("phootflow", d.password)
        roll = TV.C.Camera(os.path.join(self.root, "rollo"), size=(240, 160)) if os.makedirs(os.path.join(self.root, "rollo")) is None else None
        p = roll.take(jpg_file=False)[0]
        p = p if os.path.isabs(p) else os.path.join(self.root, "rollo", p)
        with open(p, "rb") as b:
            f.storbinary("STOR " + os.path.basename(p), b)
        self.until(lambda: "Cámara 1" in texts(self.r) and "1 foto" in texts(self.r) and "Contraseña equivocada" not in texts(self.r))
        self.until(lambda: os.path.basename(p) in self.v.s.photos)
        f.close()
        old = d.password
        self.v.stop_event()
        self.assertIsNone(d.cam)
        self.v.resume_event({"folder": self.folder})
        self.assertIsNotNone(self.v.desk.cam)                   # vuelve sola, con la misma contraseña
        self.assertEqual(self.v.desk.password, old)
        self.v.desk.camera(False)
        self.v.stop_event()
        self.v.resume_event({"folder": self.folder})
        self.assertIsNone(self.v.desk.cam)

    def test_the_phone_code_and_who_is_sending(self):
        self.v.open_receive(RV.PHONE)
        d = self.v.desk
        self.assertEqual(self.r.qr.text, d.tel.url)
        self.assertEqual(read_qr(self.r.qr.grab().toImage()), d.tel.url)
        d.tel.hello("m" * 22, {"device": "<b>Pixel</b>"})
        d.tel.list("m" * 22, {"files": [{"id": "a" * 40, "name": "A.ARW"}, {"id": "b" * 40, "name": "B.ARW"}, {"id": "c" * 40, "name": "c.txt"}]})
        self.until(lambda: "faltan 2" in texts(self.r))
        t = texts(self.r)
        self.assertIn("<b>Pixel</b> · navegador", t)
        self.assertIn("1 archivo no era una foto", t)
        url = d.tel.url
        self.r.new_code()
        self.assertNotEqual(self.r.qr.text, url)
        self.r.sw_tel.click()
        self.assertEqual((d.tel, self.r.qr.text), (None, ""))
        self.v.open_receive(RV.PHONE)
        self.assertIsNone(d.tel)                                # si lo apagas tú, no vuelve solo

    def test_each_event_has_its_own_phone_code_and_the_camera_keeps_hers(self):
        s = self.v.s
        a = RC.Desk(self.cfg, s, "Uno", **self.v.desk_kw)
        other = mock.Mock(out=os.path.join(self.root, "otra"), store=s.store)
        b = RC.Desk(self.cfg, other, "Dos", **self.v.desk_kw)
        self.assertEqual(a.password, b.password)
        self.assertNotEqual(a._secret(a._keys, P.new_keys), b._secret(b._keys, P.new_keys))
        for n in os.listdir(os.path.join(self.cfg, "directo", "recibir")):
            with open(os.path.join(self.cfg, "directo", "recibir", n), "rb") as f:
                self.assertNotIn(a.password.encode(), f.read())

    def test_public_network_and_changing_networks(self):
        d = self.v.desk
        where = ["8.8.8.8"]
        d._address = lambda: where[0]
        d.camera(True)
        self.assertEqual((d.cam, d.state()["error"]["camera"]), (None, "public"))
        self.v.open_receive()
        self.r.refresh()
        self.assertIn("Esta Wi-Fi es pública", self.r.cam_err.text())
        where[0] = "127.0.0.1"
        d.tick()
        self.assertEqual(d.cam.address, "127.0.0.1")
        where[0] = "127.0.0.2"                                  # el PC ha pasado a otra red
        d.tick()
        self.assertEqual(d.cam.address, "127.0.0.2")
        self.r.refresh()
        self.assertEqual(self.r.vals["address"].text(), "127.0.0.2")


class Look(unittest.TestCase):
    def test_only_one_option_at_a_time(self):
        g, a, b = GV.QButtonGroup(), K.Option("A"), K.Option("B")
        g.addButton(a)
        g.addButton(b)
        for x in (a, b, b, a):
            x.click()
            self.assertEqual([o for o in (a, b) if o.isChecked()], [x])

    def test_qr_view_reads_and_says_why_not(self):
        q = K.QrView(206)
        q.set("https://ejemplo.test/#" + "a" * 43)
        self.assertEqual(read_qr(q.grab().toImage()), q.text)
        q.set("", "Sin red")
        self.assertEqual(q.accessibleName(), "Sin red")



if __name__ == "__main__":
    unittest.main()
