"""PhootFlow en directo: «Por la wifi del local» (`live/wifi.py`, `live/pcnet.py`), pidiendo las fotos como un móvil. Todo en 127.0.0.1, con
fotos sintéticas."""
import tests._qt_env  # noqa: F401
import http.client
import io
import json
import os
import socket
import threading
import time
import unittest
from unittest import mock

import numpy as np
from PIL import Image

import event_presets as EP
from live import pcnet as NET
from live import wifi as W
from tests import test_live_session as TS

ME = "ab" * 16


class Base(TS.Base):
    def setUp(self):
        super().setUp()
        self.cfg = os.path.join(self.root, "cfg")
        os.makedirs(self.cfg)
        self.where = "127.0.0.1"
        self.s = self.session()

    def shoot(self, n=1, keep=True):
        old = set(self.s.photos)
        for _ in range(n):
            self.cam.take(jpg_file=False)
        self.run_all(self.s)
        new = sorted(set(self.s.photos) - old)
        for k in new if keep else ():
            self.s.decide(k, keep=True)
        return new

    def make(self, s=None):
        w = W.Wifi(self.cfg, s or self.s, address=lambda: self.where, port=0)
        self.addCleanup(w._down)
        return w

    def wifi(self, **kw):
        w = self.make()
        w.open(kw.pop("title", "Boda de prueba"), **dict(dict(studio="Estudio Luz", contact="hola@estudio.example", ssid="Finca", password="olivar;26"), **kw))
        w.sync()
        return w

    def get(self, w, path="", method="GET", host=None, token=None, **head):
        c = http.client.HTTPConnection("127.0.0.1", w.srv.server_address[1], timeout=5)
        try:
            c.request(method, f"/{token or w._keys['token']}{path}", headers=dict({"Host": host or w.host}, **head))
            r = c.getresponse()
            return r.status, r.read(), dict(r.getheaders())
        finally:
            c.close()

    def list(self, w):
        w._list = (0.0, b"", "")
        code, b, _h = self.get(w, "/lista", **{"X-Movil": ME})
        self.assertEqual(code, 200)
        return json.loads(b)

    @staticmethod
    def pix(b):
        with Image.open(io.BytesIO(b)) as im:
            return im.size, dict(im.getexif()), np.asarray(im.convert("RGB")).astype(float)


class Serve(Base):
    def test_only_what_you_keep(self):
        a, b, _c = self.shoot(3, keep=False)
        self.s.decide(a, keep=True)
        self.s.decide(b, keep=False)
        w = self.wifi()
        d = self.list(w)
        self.assertEqual((len(d["photos"]), d["title"], d["studio"], d["state"], d["ssid"]), (1, "Boda de prueba", "Estudio Luz", "open", "Finca"))
        p = d["photos"][0]
        self.assertNotIn("DSC", json.dumps(d))                  # ni nombres ni rutas del PC
        for kind in "mfg":
            code, body, h = self.get(w, f"/{kind}/{p['id']}/{p['v']}")
            self.assertEqual((code, h["Content-Type"], h["Cache-Control"]), (200, "image/jpeg", "no-store"))
            self.assertEqual(self.pix(body)[1], {})
        self.assertIn('attachment; filename="DSC00001.jpg"', h["Content-Disposition"])
        self.assertEqual((w.state()["published"], w.state()["saved"], w.state()["phones"]), (1, 1, 1))

    def test_nothing_else_answers(self):
        self.shoot()
        w = self.wifi()
        p = self.list(w)["photos"][0]
        for path in ("/../directo.json", "/f/../../directo.json/x", f"/f/{p['id']}/otra", "/f/x/y", "/x", "/lista/x", "/%2e%2e/a"):
            self.assertEqual(self.get(w, path)[0], 404, path)
        self.assertEqual(self.get(w, "/lista", token="x" * 24)[0], 404)
        self.assertEqual(self.get(w, "/lista", host="malo.example")[0], 404)     # una página de fuera que apunte aquí
        self.assertEqual(self.get(w, "/lista", method="POST")[0], 404)
        code, b, h = self.get(w)
        self.assertEqual(code, 200)
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        self.assertNotIn(b"http://", b.replace(b"http://www.w3.org/2000/svg", b""))   # sin internet: nada de fuera
        self.assertNotIn(b"innerHTML", b)

    def test_taking_out_is_immediate(self):
        a, b, c = self.shoot(3)
        w = self.wifi()
        by = {k: r for k, r in w._rows().items()}
        w.hide([a])                                             # sin esperar a la siguiente vuelta
        self.s.decide(b, keep=False)
        for k in (a, b):
            for kind in "mfg":
                self.assertEqual(self.get(w, f"/{kind}/{by[k]['id']}/{by[k]['v']}")[0], 404)
        self.assertEqual([p["id"] for p in self.list(w)["photos"]], [by[c]["id"]])
        w.sync()
        self.assertEqual(sorted(os.listdir(w.dir)), sorted([f"{by[c]['id']}-{by[c]['v']}{x}.jpg" for x in ("", "-m")]))
        w.hide([a], False)
        w.sync()
        self.assertEqual(len(self.list(w)["photos"]), 2)

    def test_someone_said_no(self):
        a, b = self.shoot(2)
        real = W.Copies._allowed

        def no(w, want):
            real(w, want)
            if a in want:
                w.blocked[a] = "Ana ha dicho que no"
            return {k: v for k, v in want.items() if k != a}
        w = self.wifi()
        with mock.patch.object(W.Copies, "_allowed", no):
            w._checked = -1e9
            w.sync()
        self.assertEqual((len(self.list(w)["photos"]), w.state()["blocked"]), (1, {a: "Ana ha dicho que no"}))

    def test_unread_privacy_publishes_nothing_new(self):
        self.shoot()
        with mock.patch("live.guests.allowed", lambda _c, _w: ({}, {}, ["SPORTS"])):
            w = self.wifi()
        self.assertEqual((self.list(w)["photos"], w.state()["unread"]), ([], ["SPORTS"]))

    def test_same_and_changes(self):
        self.shoot()
        w = self.wifi()
        _c, b, h = self.get(w, "/lista")
        self.assertEqual(json.loads(self.get(w, "/lista", **{"X-Tengo": h["X-Marca"]})[1]), {"same": True})
        self.shoot()
        w.sync()
        self.assertEqual(len(json.loads(self.get(w, "/lista", **{"X-Tengo": h["X-Marca"]})[1])["photos"]), 2)

    def test_preset_instead_of_the_session_one_not_on_top(self):
        k, = self.shoot()
        w = self.wifi(mark=W.CLEAN)
        p = self.list(w)["photos"][0]
        plain = self.pix(self.get(w, f"/f/{p['id']}/{p['v']}")[1])[2]
        look = next(x for x in EP.Library(self.cfg).all() if x.spec and x.mono and not x.id.startswith("look:")).look(100)
        w.configure(look=look)
        w.sync()
        q = self.list(w)["photos"][0]
        self.assertEqual(q["id"], p["id"])                      # la misma foto para quien ya la tenía
        self.assertNotEqual(q["v"], p["v"])
        got = self.pix(self.get(w, f"/f/{q['id']}/{q['v']}")[1])[2]
        self.assertGreater(np.ptp(plain, axis=2).mean(), 20)
        self.assertLess(np.ptp(got, axis=2).mean(), 12)
        self.assertEqual(self.get(w, f"/f/{p['id']}/{p['v']}")[0], 404)
        with mock.patch.object(w, "_redevelop", side_effect=AssertionError):    # el mismo de la sesión no se vuelve a poner
            w.configure(look=self.s.st.look or "Natural")
            w.sync()
        self.assertEqual(w.state()["failed"], {})

    def test_the_mark_once(self):
        self.shoot()
        w = self.wifi()
        p = self.list(w)["photos"][0]
        marked = self.pix(self.get(w, f"/f/{p['id']}/{p['v']}")[1])[2]
        w.configure(mark=W.CLEAN)
        w.sync()
        q = self.list(w)["photos"][0]
        clean = self.pix(self.get(w, f"/f/{q['id']}/{q['v']}")[1])[2]
        self.assertGreater(np.abs(marked - clean).max(), 25)
        with self.assertRaises(W.Trouble):
            w.configure(mark=W.CORNER, studio=" ")

    def test_pause(self):
        self.shoot()
        w = self.wifi()
        w.pause()
        self.shoot()
        w.sync()
        self.assertEqual((len(self.list(w)["photos"]), w.state()["waiting"]), (1, 1))
        w.pause(False)
        w.sync()
        self.assertEqual(len(self.list(w)["photos"]), 2)

    def test_removed_while_it_is_being_prepared(self):
        k, = self.shoot()
        w = self.make()
        real = w._copy

        def slow(key, x):
            path = real(key, x)
            self.s.decide(k, keep=False)
            return path
        w.open("Boda", studio="E")
        with mock.patch.object(w, "_copy", slow):
            w.sync()
        self.assertEqual((self.list(w)["photos"], os.listdir(w.dir)), ([], []))


class Close(Base):
    def test_closing_says_it_is_over_and_deletes_the_copies(self):
        self.shoot()
        w = self.wifi()
        p = self.list(w)["photos"][0]
        w.close()
        self.assertEqual(self.get(w, f"/f/{p['id']}/{p['v']}")[0], 410)
        d = json.loads(self.get(w, "/lista", **{"X-Movil": ME})[1])
        self.assertEqual((d["state"], d["contact"]), ("ended", "hola@estudio.example"))
        self.assertNotIn("password", d)
        self.assertNotIn("photos", d)
        w._clean()
        self.assertFalse(os.path.isdir(w.dir))
        self.assertFalse(w._box.exists())
        self.assertEqual((w.link(), w.is_open()), ("", False))
        w.ended -= W.GRACE + 1
        w.tick(force=True)
        self.assertIsNone(w.srv)
        old = w._keys["token"]
        w.open("Boda", studio="E")                              # otra vez: otro código
        self.assertNotEqual(w._keys["token"], old)

    def test_going_on_with_the_same_codes(self):
        self.shoot()
        w = self.wifi()
        link, code = w.link(), w.wifi()
        w._down()                                               # se apaga el PC
        w2 = self.make()
        self.assertTrue(w2.is_open())
        self.assertEqual((w2.link(), w2.state()["running"], w2.srv), ("", False, None))     # no vuelve sola
        w2.sync()
        w2.resume()
        self.assertEqual((w2.link(), w2.wifi()), (link, code))
        self.assertEqual(len(self.list(w2)["photos"]), 1)

    def test_the_wifi_password_is_not_in_the_clear(self):
        self.wifi()
        for base, _d, files in os.walk(self.root):
            for f in files:
                if f.endswith(".lock"):                          # lo tiene cogido la sesión
                    continue
                with open(os.path.join(base, f), "rb") as h:
                    self.assertNotIn(b"olivar;26", h.read(), f)


class Network(Base):
    def test_no_network_or_not_private(self):
        w = self.make()
        self.where = "8.8.8.8"
        with self.assertRaises(W.Trouble) as e:
            w.open("Boda", studio="E")
        self.assertEqual((e.exception.code, w.is_open()), ("public", False))
        w = W.Wifi(self.cfg, self.s)
        with mock.patch("live.receive.lan_address", lambda: "127.0.0.1"), mock.patch("live.receive.socket.gethostbyname_ex", side_effect=OSError):
            with self.assertRaises(W.Trouble) as e:
                w.open("Boda", studio="E")
        self.assertEqual(e.exception.code, "net")

    def test_the_pc_changes_network(self):
        self.shoot()
        w = self.wifi()
        link = w.link()
        self.where = "127.0.0.2"
        w.tick(force=True)
        self.assertEqual((w.moved, w.link(), w.srv), ("127.0.0.2", "", None))
        self.where = "127.0.0.1"                                # vuelve a la de antes
        w.tick(force=True)
        self.assertEqual((w.moved, w.link()), ("", link))
        self.where = "127.0.0.2"
        w.tick(force=True)
        w.new_address()
        self.assertIn("127.0.0.2", w.link())
        self.assertNotEqual(w.link(), link)

    def test_the_port_of_the_poster_is_taken(self):
        w = self.wifi()
        w._down()
        with socket.socket() as other:
            other.bind(("127.0.0.1", w._get("port")))
            other.listen()
            w2 = self.make()
            w2.resume()
            self.assertEqual((w2.error, w2.link()), ("busy", ""))
        w2.tick(force=True)
        self.assertEqual(w2.error, "")

    def test_many_at_once(self):
        self.shoot(2)
        w = self.wifi()
        ps, bad = self.list(w)["photos"], []

        def phone(i):
            for p in ps:
                if self.get(w, f"/f/{p['id']}/{p['v']}", **{"X-Movil": f"{i:032x}"})[0] != 200:
                    bad.append(i)
            self.get(w, "/lista", **{"X-Movil": f"{i:032x}"})
        ts = [threading.Thread(target=phone, args=(i,)) for i in range(12)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual((bad, w.state()["phones"]), ([], 13))
        self.assertFalse(w.slow())
        w.took.extend([(time.monotonic(), 5.0)] * 60)
        self.assertTrue(w.slow())
        w.smaller()
        self.assertEqual((w.slow(), w.state()["px"]), (False, W.SMALL))

    def test_silent_connections_do_not_block(self):
        self.shoot()
        w = self.wifi()
        held = [socket.create_connection(("127.0.0.1", w.srv.server_address[1])) for _ in range(W.MOST_EACH - 2)]
        try:
            self.assertEqual(self.get(w, "/lista")[0], 200)
        finally:
            for h in held:
                h.close()

    def test_a_connection_from_before_ends_when_it_stops_listening(self):
        self.shoot()
        w = self.wifi()
        c = http.client.HTTPConnection("127.0.0.1", w.srv.server_address[1], timeout=5)
        self.addCleanup(c.close)
        path, head = f"/{w._keys['token']}/lista", {"Host": w.host}
        c.request("GET", path, headers=head)
        self.assertEqual(c.getresponse().read()[:9], b'{"state":')
        sock = c.sock
        w._down()
        sock.sendall(f"GET {path} HTTP/1.1\r\nHost: {w.host}\r\n\r\n".encode())
        self.assertEqual(sock.recv(100), b"")

    def test_the_live_goes_first(self):
        self.shoot()
        w = self.make()
        w.open("Boda", studio="E")
        busy = iter([False, False, True])
        waited = []
        with mock.patch.object(self.s, "idle", lambda: next(busy, True)), mock.patch.object(w._stop, "wait", waited.append):
            w.sync()
        self.assertEqual((len(waited), len(self.list(w)["photos"])), (2, 1))


class Windows(unittest.TestCase):
    def test_wall(self):
        self.assertEqual([NET.wall(x) for x in ({"fire": False}, {"rules": [1, 0]}, {"rules": [1]}, {"rules": []}, {"rules": [], "block": False})],
                         ["ok", "no", "ok", "ask", "ok"])

    def test_reads_what_windows_says_and_changes_nothing(self):
        got = mock.Mock(stdout='{"name":"Finca El Olivar 2","wifi":true,"public":true,"fire":true,"block":true,"rules":[]}'.encode())
        run = mock.Mock(return_value=got)
        with mock.patch.object(NET.os, "name", "nt"):
            self.assertEqual(NET.look("192.168.1.5", "x.exe", run), {"name": "Finca El Olivar", "wifi": True, "public": True, "wall": "ask"})
            run.side_effect = OSError
            self.assertEqual(NET.look("192.168.1.5", "x.exe", run)["wall"], "")
        for verb in ("Set-", "New-Net", "Add-", "Remove-", "Enable-", "Disable-"):
            self.assertNotIn(verb, NET._ASK)

    def test_wifi_code(self):
        self.assertEqual(NET.wifi_code("Finca; El", 'a:b"c\\'), 'WIFI:T:WPA;S:Finca\\; El;P:a\\:b\\"c\\\\;;')
        self.assertEqual(NET.wifi_code("Abierta", ""), "WIFI:T:nopass;S:Abierta;;")


if __name__ == "__main__":
    unittest.main()
