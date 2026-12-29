"""PhootFlow en directo: la ventana «Invitados» con tu nube (`live/sharing_view.py`), con el motor de verdad y un Drive de mentira.
Fotos sintéticas; nada sale a internet."""
import tests._qt_env  # noqa: F401
import http.client
import json
import os
import time
import unittest
from unittest import mock

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication, QDialog

import event_presets as EP
from live import cloud as N
from live import guests_view as GV
from live import sharing_view as SV
from tests import test_live_view as TV
from tests.fake_drive import FakeDrive
from tests.test_live_guests_view import read_qr, texts

app = TV.app


def reads(im, text):
    """El lector de OpenCV falla con uno de cada diez códigos buenos según el tamaño: se mira a varios, como al acercar el móvil."""
    return any(read_qr(im.scaled(round(im.width() * k), round(im.height() * k), Qt.KeepAspectRatio, Qt.SmoothTransformation)) == text
               for k in (1, .5, .75, .6, 1.4))


class Base(TV.Base):
    def setUp(self):
        super().setUp()
        self.d = FakeDrive()
        self.v.cloud_drive = self.d
        self.v.wifi_kw = {"address": lambda: self.where, "port": 0}
        self.where = "127.0.0.1"
        self.net = {"name": "Finca", "wifi": True, "public": False, "wall": "ok"}
        self.v.share.look_net = lambda: dict(self.net)
        self.p = self.v.share
        self.on = True
        self.p.is_connected = lambda: self.on
        self.p.has_client = lambda: True
        self.p.connect_drive = lambda: setattr(self, "on", True)
        self.p._ask = mock.Mock(return_value=True)
        self.p._warn = mock.Mock()
        self.p._open_url = mock.Mock()
        self.begin()

    def keep(self, n=1):
        old = set(self.v.s.photos)
        self.arrive(n)
        new = sorted(set(self.v.s.photos) - old)
        for k in new:
            self.v.s.decide(k, keep=True)
        return new

    def setup_page(self):
        self.v.frame.go("guests")
        self.until(lambda: self.p.space or not self.on)
        self.p.studio.setText("Estudio Luz")
        app.processEvents()

    def open(self):
        self.setup_page()
        self.assertTrue(self.p.b_open.isEnabled(), self.p.missing.text())
        self.p.b_open.click()
        self.assertEqual(self.p.view, "open")
        return self.v.cloud

    def wait(self, **kw):
        c = self.v.cloud
        self.until(lambda: all(c.state()[k] == v for k, v in kw.items()))
        self.p.refresh()
        app.processEvents()

    def pick(self, *keys):
        m = self.p.list.selectionModel()
        m.clear()
        for i, r in enumerate(self.p.model.rows):
            if r["key"] in keys:
                m.select(self.p.model.index(i), QItemSelectionModel.Select)

    def press(self, text):
        app.processEvents()
        b = next(b for b in self.p.findChildren(SV.VK.QPushButton) if b.text() == text and b.isVisibleTo(self.p))
        b.click()
        app.processEvents()


class Setup(Base):
    def test_what_it_says_before_opening(self):
        self.keep()
        self.setup_page()
        t = texts(self.p)
        for x in ("Hasta el ", "en cuanto abras PhootFlow", "También si se lo pasan", "unas 1.000 fotos", "0,9 GB", "Te quedan 7,0 GB de 15,0 GB",
                  "Cabe de sobra", "Nada sale a internet hasta que pulses aquí", "OneDrive y Dropbox vendrán después"):
            self.assertIn(x, t)
        self.assertNotIn("Próximamente", t)
        self.assertEqual(self.p.status.text(), "●  Cerrada")
        self.assertFalse(self.d.calls and any(c[0] == "upload" for c in self.d.calls))

    def test_not_connected_and_connect(self):
        self.on = False
        self.setup_page()
        self.assertFalse(self.p.b_open.isEnabled())
        self.assertIn("Conecta antes", self.p.missing.text())
        self.p.b_connect.click()
        self.until(lambda: self.p.b_open.isEnabled() and self.p.space)
        self.assertEqual(self.p.b_connect.text(), "Cambiar de cuenta…")

    def test_connect_fails(self):
        self.on = False
        self.setup_page()

        def no():
            raise N.gdrive.DriveError("No se completó la autorización de Google")
        self.p.connect_drive = no
        self.p.b_connect.click()
        self.until(lambda: not self.p.linking)
        self.assertIn("No se completó", self.p._warn.call_args[0][0])

    def test_does_not_fit(self):
        self.d.used = self.d.limit - 10 ** 8
        self.setup_page()
        self.assertIn("Puede que no quepan", texts(self.p))
        self.press("Hacer sitio en Drive ›")
        self.p._open_url.assert_called_with(SV.MAKE_ROOM)

    def test_the_mark_needs_a_name(self):
        self.setup_page()
        self.p.studio.setText(" ")
        self.assertFalse(self.p.b_open.isEnabled())
        self.p.sw_mark.click()
        self.assertTrue(self.p.b_open.isEnabled())
        self.assertFalse(self.p.studio.isVisible())

    def test_choose_a_preset_and_the_draft_stays(self):
        self.keep()
        self.setup_page()
        self.assertEqual([c.p.id for c in self.p.cards][0], "")
        c = self.p.cards[1]
        self.until(lambda: self.p.picture(c.p) is not None and self.p.picture(self.p.cards[0].p) is not None)
        self.assertFalse(self.p.picture(c.p).isNull())
        c.chosen.emit(c.p.id)
        TV.spin(20)
        self.assertTrue(self.p.power.isVisible())
        self.p.power.s.setValue(60)
        self.p.power.changed.emit(60)
        self.p.c_days[7].click()
        look = self.p.look()
        self.assertEqual((EP.parse(look)[0], EP.parse(look)[2]), (c.p.id, 60))
        self.v.stop_event()
        self.v.resume_event({"folder": self.folder})
        self.v.frame.go("guests")
        app.processEvents()
        self.assertEqual((self.p.look(), self.p.days), (look, 7))

    def test_all_presets(self):
        self.setup_page()
        d = SV.PresetsDialog(self.p, self.p.lib, self.p.picture, "", "boda")
        n = len(d.cards)
        self.assertGreater(n, 3)
        d.find.setText("Dorado")
        self.assertEqual([c.p.id for c in d.cards], ["look:Dorado"])
        d.cards[0].chosen.emit("look:Dorado")
        self.assertEqual((d.result(), d.chosen), (QDialog.Accepted, "look:Dorado"))
        d.deleteLater()


class Open(Base):
    def test_open_and_a_code_that_reads(self):
        self.keep(2)
        c = self.open()
        self.wait(uploaded=2, waiting=0)
        self.assertEqual(self.p.qr.text, c.link())
        self.assertEqual(read_qr(self.p.qr.grab().toImage()), c.link())
        self.assertEqual((self.p.n_out.value.text(), self.p.status.text()), ("2", "●  Abierta por internet"))
        self.assertTrue(self.p.good.isVisible())
        self.assertIn("quedan 30 días", self.p.until.text())
        self.assertEqual(self.v.wall.stage.link, c.link())            # el código en la sala
        self.assertEqual(self.d.sees(), ["DSC00001.jpg", "DSC00002.jpg"])
        self.assertEqual(self.d.files[c._get("folder")]["name"], self.v.info["name"])
        self.assertEqual(GV.about(self.cfg)["studio"], "Estudio Luz")
        self.p.b_copy.click()
        self.assertEqual(QApplication.clipboard().text(), c.link())
        self.p.b_see.click()
        self.p._open_url.assert_called_with(c.link())
        self.v.frame.go("event")
        self.assertIn("abierta", self.v.published.text())

    def test_goes_on_after_closing_and_opening(self):
        self.keep()
        self.open()
        self.wait(uploaded=1)
        link = self.v.cloud.link()
        self.v.stop_event()
        self.assertEqual(self.v.wall.stage.link, "")
        self.v.resume_event({"folder": self.folder})
        self.v.frame.go("guests")
        self.assertEqual((self.p.view, self.v.cloud.link()), ("open", link))
        self.keep()
        self.wait(uploaded=2)

    def test_take_one_out(self):
        a, b = self.keep(2)
        self.open()
        self.wait(uploaded=2)
        self.assertFalse(self.p.b_off.isEnabled())
        self.pick(a)
        self.p.b_off.click()
        self.assertIn("Quien ya la descargó, la conserva", self.p._ask.call_args[0][1])
        self.wait(uploaded=1)
        self.assertEqual(self.d.sees(), ["DSC00002.jpg"])
        self.pick(a)
        self.assertEqual(self.p.b_off.text(), "Volver a ponerlas")
        self.p.b_off.click()
        self.wait(uploaded=2)

    def test_change_the_preset_later(self):
        self.keep()
        c = self.open()
        self.wait(uploaded=1)
        fid = next(i for i, f in self.d.files.items() if f["name"] == "DSC00001.jpg")
        old, link = self.d.data[fid], c.link()
        self.p.b_look.click()
        self.assertEqual(self.p.b_open.text(), "Guardar los cambios")
        self.assertFalse(self.p.days_box.isVisible())
        self.p.choose_look("look:Dorado")
        self.p.b_open.click()
        self.until(lambda: self.d.data[fid] != old)
        self.assertEqual((c.link(), self.d.sees()), (link, ["DSC00001.jpg"]))
        self.assertIn("Dorado", self.p.v_look.text())

    def test_dates_and_removing_access(self):
        self.keep()
        c = self.open()
        self.wait(uploaded=1)
        self.p.b_more.click()
        self.assertEqual(c.state()["left"], 60)
        self.p._ask_date = lambda at: time.time() + 5 * N.DAY
        self.p.b_date.click()
        self.assertEqual(c.state()["left"], 5)
        self.p.b_close.click()
        self.until(lambda: not c.is_open())
        self.until(lambda: self.p.view == "setup")
        self.assertEqual((self.d.sees(), self.v.wall.stage.link), ([], ""))
        self.assertIn("ya no abren", texts(self.p))
        self.p.b_open.click()
        self.wait(uploaded=1)
        self.assertEqual(self.d.sees(), ["DSC00001.jpg"])


class Wrong(Base):
    def test_offline(self):
        self.keep()
        c = self.open()
        self.wait(uploaded=1)
        self.d.offline = True
        self.keep()
        self.wait(offline=True, waiting=1)
        self.assertIn("Hay 1 foto en espera", texts(self.p))
        self.assertTrue(self.p.qr.text)
        self.p.b_close.click()
        self.wait(closing=True)
        self.assertIn("el enlace sigue abriendo", texts(self.p))
        self.d.offline = False
        c.poke()
        self.until(lambda: not c.is_open())

    def test_full(self):
        self.keep()
        c = self.open()
        self.wait(uploaded=1)
        self.d.used = self.d.limit - N.RESERVE
        c.retry()
        self.keep()
        self.wait(full=True)
        self.assertIn("No caben en tu Drive", texts(self.p))
        self.press("Subirlas más pequeñas")
        self.assertEqual(c.state()["px"], N.SMALL)
        self.wait(full=True)
        self.assertNotIn("Subirlas más pequeñas", texts(self.p))
        self.d.used = 0
        self.press("Ya hay sitio")
        self.wait(uploaded=2, full=False)

    def test_log_in_again(self):
        self.keep()
        self.open()
        self.wait(uploaded=1)
        self.d.dead = True
        self.keep()
        self.wait(error="auth")
        self.p.connect_drive = lambda: setattr(self.d, "dead", False)
        self.press("Volver a conectar…")
        self.wait(uploaded=2, error="")

    def test_slow_downloads_text(self):
        self.open()
        self.p.b_slow.click()
        self.assertIn("Google frena las descargas", texts(self.p))
        self.press("Copiar un texto para avisarles")
        self.assertEqual(QApplication.clipboard().text(), SV.TELL_THEM)
        self.assertIsNotNone(self.p._alert_button("Copiado"))                # y se ve que se ha copiado

    def test_pause(self):
        self.keep()
        self.open()
        self.wait(uploaded=1)
        self.p.b_pause.click()
        self.assertEqual((self.p.status.text(), self.p.b_pause.text()), ("●  En pausa", "Seguir subiendo"))


class Wifi(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch("live.wifi.secrets.token_urlsafe", side_effect=(f"clave-de-prueba-{i:08}" for i in range(10 ** 6)))
        p.start()
        self.addCleanup(p.stop)

    def prepare(self):
        self.v.frame.go("guests")
        self.p.o_wifi.click()
        self.until(lambda: self.p.net)
        self.p.studio.setText("Estudio Luz")
        app.processEvents()

    def open_wifi(self):
        self.prepare()
        self.p.password.setText("olivar;26")
        self.assertTrue(self.p.b_open.isEnabled(), self.p.missing.text())
        self.p.b_open.click()
        self.assertEqual((self.p.view, self.p.way), ("open", SV.WIFI), self.p._warn.call_args)
        return self.v.wifi

    def lista(self, path="/lista"):
        w = self.v.wifi
        c = http.client.HTTPConnection("127.0.0.1", w.srv.server_address[1], timeout=5)
        try:
            c.request("GET", f"/{w._keys['token']}{path}", headers={"Host": w.host, "X-Movil": "ab" * 16})
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def published(self, n):
        self.until(lambda: self.v.wifi.state()["published"] == n)
        self.p.refresh()
        app.processEvents()

    def test_prepare(self):
        self.keep()
        self.prepare()
        t = texts(self.p)
        self.assertEqual(self.p.ssid.text(), "Finca")            # la que dice Windows
        for x in ("Nada sale de este PC a internet", "Cuando lo pares o apagues el PC", "sin cifrar", "Guardarlas en su móvil", "vendrá al final"):
            self.assertIn(x, t)
        for x in ("Google Drive", "Hasta cuándo", "Cuánto va a ocupar"):
            self.assertNotIn(x.lower(), t.lower())
        self.until(lambda: self.p.shot.pm is not None)
        self.p.ssid.setText("")
        self.assertFalse(self.p.b_open.isEnabled())
        self.assertIn("nombre de la wifi", self.p.missing.text())
        self.p.o_cloud.click()
        self.assertIn("Google Drive", texts(self.p))
        self.assertFalse(self.v.wifi.is_open())

    def test_two_codes_that_read(self):
        self.keep(2)
        w = self.open_wifi()
        self.published(2)
        self.assertTrue(reads(self.p.qr1.grab().toImage(), "WIFI:T:WPA;S:Finca;P:olivar\\;26;;"))
        self.assertTrue(reads(self.p.qr2.grab().toImage(), w.link()))
        self.assertEqual(self.p.status.text(), "●  Abierta por wifi")
        self.assertIn("Pruébalo ahora con tu móvil", texts(self.p))
        self.assertEqual(len(json.loads(self.lista()[1])["photos"]), 2)
        self.p.refresh()
        self.assertEqual([f.value.text() for f in (self.p.n_out, self.p.n_wait, self.p.n_size)], ["1", "2", "0"])
        self.assertNotIn("Pruébalo ahora", texts(self.p))
        self.assertTrue(self.p.good.isVisible())
        st = self.v.wall.stage
        self.assertEqual((st.link, st.net), (w.link(), w.wifi()))
        self.assertFalse(self.p.b_copy.isVisible())
        self.assertNotIn("olivar;26", json.dumps(self.v.s.store.data))
        self.v.frame.go("event")
        self.assertIn("por la wifi del local", self.v.published.text())

    def test_poster(self):
        from PySide6.QtGui import QImage
        self.keep()
        w = self.open_wifi()
        self.published(1)
        im = QImage(1240, 1754, QImage.Format_RGB32)
        im.fill(0xffffffff)
        SV.print_poster(im, w.wifi(), w.link(), w.state())
        self.assertTrue(reads(im.copy(0, 600, 620, 480), w.wifi()))
        self.assertTrue(reads(im.copy(620, 600, 620, 480), w.link()))


    def test_take_out_change_preset_and_close(self):
        a, b = self.keep(2)
        w = self.open_wifi()
        self.published(2)
        self.pick(a)
        self.p.b_off.click()
        self.assertIn("Desaparece de todos los móviles", self.p._ask.call_args[0][1])
        self.assertEqual(len(json.loads(self.lista()[1])["photos"]), 1)      # en el acto
        self.p.b_look.click()
        self.assertEqual((self.p.b_open.text(), self.p.password.text()), ("Guardar los cambios", "olivar;26"))
        link = w.link()
        self.p.choose_look("look:Dorado")
        self.p.b_open.click()
        self.until(lambda: "Dorado" in str(w._rows().get(b)))
        self.assertEqual(w.link(), link)
        self.p.b_close.click()
        self.assertIn("ahora mismo", self.p._ask.call_args[0][1])
        self.assertEqual((w.is_open(), self.v.wall.stage.link), (False, ""))
        self.assertEqual(json.loads(self.lista()[1])["state"], "ended")
        self.until(lambda: self.p.view == "setup")
        self.assertIn("saldrán otros códigos", texts(self.p))
        self.until(lambda: not os.path.isdir(w.dir))

    def test_same_codes_after_closing_phootflow(self):
        self.keep()
        w = self.open_wifi()
        self.published(1)
        link = w.link()
        self.v.stop_event()
        self.v.resume_event({"folder": self.folder})
        self.v.frame.go("guests")
        app.processEvents()
        self.assertEqual((self.p.way, self.p.view, self.v.wall.stage.link), (SV.WIFI, "open", ""))
        self.assertIn("Se quedó abierta", texts(self.p))
        self.press("Seguir con los mismos códigos")
        self.assertEqual(self.v.wifi.link(), link)
        self.until(lambda: self.v.wall.stage.link == link)

    def test_when_something_fails(self):
        self.keep()
        w = self.open_wifi()
        self.published(1)
        self.press("No me abre")
        self.until(lambda: "La wifi del local no deja llegar" in texts(self.p))
        self.p._info = mock.Mock()
        self.press("Cómo se hace")
        self.assertIn("propio router", self.p._info.call_args[0][1])
        self.press("Probar otra vez")                           # nada ha cambiado: lo dice, y se puede volver a pulsar
        self.until(lambda: self.p._alert_button("Sigue igual") is not None)
        self.until(lambda: self.p._alert_button("Probar otra vez") is not None)
        self.net["wall"], self.net["public"] = "no", True
        self.press("Probar otra vez")
        self.until(lambda: "Windows lo está bloqueando" in texts(self.p))
        self.assertIn("públicas", texts(self.p))
        self.where = "127.0.0.2"
        w.tick(force=True)
        self.p.refresh()
        self.assertIn("El PC ha cambiado de wifi", texts(self.p))
        self.assertEqual((self.p.status.text(), self.p.qr2.text), ("●  No les llega", ""))
        self.press("Volver a la de antes")
        self.p._open_url.assert_called_with("ms-settings:network-wifi")
        self.press("Imprimir otros…")
        self.assertIn("127.0.0.2", w.link())
        self.assertEqual(self.p.view, "setup")                  # para poner el nombre de la nueva

    def test_no_network(self):
        self.where = "8.8.8.8"
        self.prepare()
        self.p.b_open.click()
        self.assertIn("directamente en internet", self.p._warn.call_args[0][0])
        self.assertFalse(self.v.wifi.is_open())

    def test_both_at_once(self):
        self.keep()
        c = self.open()
        self.wait(uploaded=1)
        self.press("También por la wifi…")
        self.until(lambda: self.p.net)
        self.p.b_open.click()
        self.published(1)
        self.assertEqual(self.v.wall.stage.link, c.link())      # en la sala, el que vale en cualquier sitio
        self.v.wall.set("qr", False)
        self.p.b_wall.click()
        self.assertEqual(self.v.wall.stage.link, self.v.wifi.link())
        self.press("Ver la de tu nube ›")
        self.assertEqual((self.p.way, self.p.view), (SV.CLOUD, "open"))


class Sizes(unittest.TestCase):
    def test_like_google(self):
        self.assertEqual([SV.size(n) for n in (0, 900_000, 45_000_000, 900_000_000, 6_400_000_000, None)],
                         ["0,0 MB", "0,9 MB", "45 MB", "0,9 GB", "6,4 GB", "—"])


if __name__ == "__main__":
    unittest.main()
