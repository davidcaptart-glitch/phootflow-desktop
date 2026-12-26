"""Recorrido entero de LIVE con la ventana de verdad y la cámara simulada, y lo que se rompía: dos cámaras, repetidas y a medias,
invitados por la wifi, cerrar, entregar, cambiar de idea, carpeta movida y disco lleno (todo inventado, sin red)."""
import tests._qt_env  # noqa: F401
import errno
import json
import os
import re
import shutil
import unittest
from unittest import mock

import engine as E
import export_state as ES
from live import copies as CP
from live import deliver as DL
from live import events as EV
from live import wifi as WF
from tests import live_camera as C
from tests import test_live_view as TV
from tests.test_live_view import spin

FULL = OSError(errno.ENOSPC, "No space left on device")


class Whole(TV.Close):
    def setUp(self):
        super().setUp()
        self.v.wifi_kw = dict(address=lambda: "127.0.0.1", port=0)

    def close_event(self):
        self.v.open_close()
        self.until(lambda: self.v.close_page.plan is not None and self.v.close_page.job is None)
        self.v.close_page.b_accept.click()
        self.finished()

    def open_wifi(self):
        w = self.v.wifi
        w.open("Boda", studio="Estudio Luz", ssid="Finca", password="olivar")
        w.start()
        return w

    def test_from_the_camera_to_events(self):
        self.begin()
        s = self.v.s
        other = C.Camera(self.folder, make="NIKON CORPORATION", model="NIKON D750", ext=".NEF", size=(480, 320))
        self.arrive(3)
        other.take()                                        # DSC00001.NEF y su JPG: mismo nombre que la primera
        self.until(lambda: len(s.photos) == 4 and s.idle())
        with open(os.path.join(self.folder, "DSC00099.ARW"), "wb") as f:
            f.write(b"II*\0rota")
        before = {f: os.path.getsize(os.path.join(self.folder, f)) for f in os.listdir(self.folder)
                  if os.path.isfile(os.path.join(self.folder, f))}
        ks = sorted(s.photos)
        self.assertEqual(len({s.photos[k].name for k in ks}), 4)
        for k in ks:
            s.decide(k, keep=k != ks[-1])
        w = self.open_wifi()
        self.until(lambda: w.state()["published"] == 3)
        self.assertEqual(len(s.wall()), 3)
        self.close_event()
        self.assertEqual(self.v.out_name.text(), "Entrega lista")
        self.assertEqual(len(self.jpgs()), 3)
        out, self.v.host = s.out, mock.Mock()
        self.v.open_events()                                # y seguir en Events, con lo decidido
        self.v.host.open_session_file.assert_called_once_with(self.folder)
        ph, st = E.list_photos(self.folder), E.Settings()
        E.load_session(ph, st, os.path.join(out, ".phootflow"))
        E.load_review(ph, os.path.join(out, ".phootflow"))
        good = [p for p in ph if p.thumb]
        self.assertEqual(sum(p.keep for p in good), 3)
        self.assertFalse(ES.plan(good, st, out).all)        # nada que rehacer
        self.assertEqual(before, {f: os.path.getsize(os.path.join(self.folder, f)) for f in before})

    def test_changing_your_mind_after_delivering(self):
        self.begin()
        self.arrive(3)
        s = self.v.s
        ks = sorted(s.photos)
        self.close_event()
        self.v.stay_live()
        s.decide(ks[0], keep=False)
        s.decide(ks[1], crop=(.2, .2, .5, .5))
        self.close_event()
        self.assertEqual(self.jpgs(), ["DSC00002.jpg", "DSC00003.jpg"])
        self.assertTrue(os.path.isfile(os.path.join(s.out, ES.RETIRED, "Entrega", "Color", "DSC00001.jpg")))    # no se borra
        self.assertIn("«Retiradas»", self.v.out_text.text())
        self.v.stay_live()
        s.decide(ks[0], keep=True)
        self.close_event()
        self.assertEqual(len(self.jpgs()), 3)

    def test_the_folder_was_moved(self):
        self.begin()
        self.v.name.setText("Boda de Ana y Luis")
        self.v._renamed()
        self.v.set_style("Mío", dict(EV.base_values(), style="Boda", quality=81))
        self.arrive(2)
        self.v.s.decide(sorted(self.v.s.photos)[0], fav=True)
        self.v.stop_event()
        old, new = self.folder, os.path.join(self.root, "Otro disco")
        shutil.move(old, new)
        w = self.v = self.view()
        self.folder = new
        w.new_event()
        w.pick_folder()
        self.assertEqual((w.name.text(), w.preset, w.values["quality"]), ("Boda de Ana y Luis", "Mío", 81))
        self.assertTrue(w.start_event())
        self.assertTrue(w.s.idle())                         # no se vuelve a revelar nada
        self.assertTrue(w.s.photos["DSC00001.ARW"].fav)
        self.assertFalse(os.path.isdir(old))

    def test_a_full_disk_while_delivering_says_so_and_goes_on_later(self):
        self.begin()
        self.arrive(2)
        with mock.patch.object(E, "export", side_effect=FULL):
            self.close_event()
        self.assertEqual(DL.state(self.v.s), DL.PENDING)
        self.assertIn("disco", self.v.out_text.text())
        self.assertTrue(self.v.b_go_on.isVisible())
        self.v.resume_delivery()
        self.finished()
        self.assertEqual(len(self.jpgs()), 2)

    def test_guests_catch_up_by_themselves(self):
        from protection import renditions as R
        self.begin()
        self.arrive(2)
        s = self.v.s
        for k in list(s.photos):
            s.decide(k, keep=True)
        with mock.patch.object(CP, "AGAIN", .1):
            with mock.patch.object(R, "render", side_effect=FULL):
                w = self.open_wifi()
                self.until(lambda: w.state()["failed"])
                self.assertIn("el disco está lleno", w.state()["failed"].values())
            self.until(lambda: w.state()["published"] == 2)             # ya hay sitio
            with mock.patch.object(WF.Wifi, "wanted", side_effect=RuntimeError("inesperado")):
                w.poke()
                self.until(lambda: any(n["kind"] == "internal" for n in s.notices))
            s.decide(sorted(s.photos)[0], keep=False)
            self.assertEqual(len(json.loads(w.listed()[0])["photos"]), 1)
            self.until(lambda: w.state()["published"] == 1)             # el hilo sigue
        spin(10)


class Guide(unittest.TestCase):
    def test_every_name_in_bold_is_on_screen(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "assets", "academy", "tutoriales", "live-evento-en-directo.json"), encoding="utf-8") as f:
            body = json.load(f)["body_md"]
        src = ""
        for f in os.listdir(os.path.join(root, "live")):
            if f.endswith(".py"):
                with open(os.path.join(root, "live", f), encoding="utf-8") as h:
                    src += h.read()
        for b in re.findall(r"\*\*([^*]+)\*\*", body):
            if not b.startswith("¿") and b not in ("P", "X", "F", "Espacio"):
                self.assertTrue('"' + " ".join(b.split()) in src, b)


for _n in [n for n in dir(TV.Close) if n.startswith("test_")]:
    setattr(Whole, _n, None)                                # las de la clase de la que hereda ya se pasan en su archivo

if __name__ == "__main__":
    unittest.main()
