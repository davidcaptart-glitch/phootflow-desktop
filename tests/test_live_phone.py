"""PhootFlow en directo: el móvil manda fotos al PC por la red del local (`live/phone.py`). Todo en este equipo, con fotos sintéticas."""
import tests._qt_env  # noqa: F401
import base64
import hashlib
import http.client
import json
import os
import re
import unittest

from live import phone as P
from scan import crypt as X
from tests import live_camera as C
from tests import test_live_session as TS

ME = "m" * 22


class Phone(TS.Base):
    def setUp(self):
        super().setUp()
        self.s = self.session()
        self.keys, self.seen = P.new_keys(), []
        self.r = self.receiver()
        self.roll = os.path.join(self.root, "tarjeta")
        os.makedirs(self.roll)
        self.shots = C.Camera(self.roll, size=(240, 160))

    def receiver(self):
        r = P.Receiver(self.s.inbox(), self.keys, P.StoreDone(self.s.store), "Boda", lambda k, d: self.seen.append(k), "127.0.0.1", 0, 0)
        r.start()
        self.addCleanup(r.stop)
        return r

    def ask(self, path, body=b"", sealed=True, me=ME, key=None, token=None, headers=None, code=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        k = key or self.r.key
        c = http.client.HTTPConnection("127.0.0.1", self.r.port, timeout=10)
        self.addCleanup(c.close)
        h = dict({"X-Movil": me}, **({"X-Sealed": "1"} if sealed else {}), **(headers or {}))
        c.request("POST", f"/{token or self.keys['token']}/{path}", X.seal(k, body, f"{me}/{path}".encode()) if sealed else body, h)
        r = c.getresponse()
        b = r.read()
        c.close()
        self.assertEqual(r.status, code, b[:200])
        if sealed and r.getheader("Content-Type") == "application/octet-stream":
            b = X.unseal(self.r.key, b, f"r/{me}/{path}".encode())
        return json.loads(b)

    def photo(self):
        p = self.shots.take(jpg_file=False)[0]
        p = p if os.path.isabs(p) else os.path.join(self.roll, p)
        with open(p, "rb") as f:
            return os.path.basename(p), f.read()

    def fin(self, name, b, **kw):
        return dict({"name": name, "size": len(b), "mtime": 1_770_000_000_000, "sha256": hashlib.sha256(b).hexdigest()}, **kw)

    def test_piece_by_piece_ciphered_and_into_the_session(self):
        name, b = self.photo()
        fid = "a" * 40
        self.assertEqual(self.ask("hola", {"device": "Móvil"})["title"], "Boda")
        r = self.ask("lista", {"files": [{"id": fid, "name": name}, {"id": "b" * 40, "name": "clip.mp4"}]})
        self.assertEqual((r["have"], r["refused"]), ({fid: 0}, ["b" * 40]))
        at = 0
        while at < len(b):
            n = self.ask(f"foto/{fid}/{at}", b[at:at + 20000])["next"]
            self.assertEqual(self.ask(f"foto/{fid}/{at}", b[at:at + 20000])["next"], n)      # repetido: no se pega dos veces
            at = n
        self.r.stop()                                           # se cierra a mitad
        self.r = self.receiver()
        self.assertEqual(self.ask("lista", {"files": [{"id": fid, "name": name}]})["have"], {fid: len(b)})
        self.ask(f"fin/{fid}", self.fin(name, b))
        self.ask(f"fin/{fid}", self.fin(name, b))
        self.run_all(self.s)
        self.assertEqual(list(self.s.photos), [name])
        with open(os.path.join(self.folder, name), "rb") as f:
            self.assertEqual(f.read(), b)
        self.assertEqual(self.ask("lista", {"files": [{"id": fid, "name": name}]})["have"], {fid: -1})
        self.assertEqual((self.r.phones[ME]["photos"], self.r.phones[ME]["left"], self.seen.count("photo")), (1, 0, 1))

    def test_changed_on_the_way_starts_again(self):
        name, b = self.photo()
        fid = "c" * 40
        self.ask(f"foto/{fid}/0", b[:-1] + b"!")
        self.assertEqual(self.ask(f"fin/{fid}", self.fin(name, b), code=422)["next"], 0)
        self.assertEqual(self.ask("lista", {"files": [{"id": fid, "name": name}]})["have"], {fid: 0})
        self.run_all(self.s)
        self.assertEqual(len(self.s.photos), 0)

    def test_two_cards_with_the_same_name(self):
        for fid in ("d" * 40, "e" * 40):
            _n, b = self.photo()
            self.ask(f"foto/{fid}/0", b)
            self.ask(f"fin/{fid}", self.fin("DSC0001.ARW", b))
        self.run_all(self.s)
        self.assertEqual(sorted(self.s.photos), ["DSC0001-2.ARW", "DSC0001.ARW"])

    def test_wrong_code_wrong_key_or_moved_piece(self):
        name, b = self.photo()
        self.ask("hola", {}, token="x" * 24, code=404)
        self.ask("hola", {}, headers={"Host": "malo.test"}, code=404)
        self.ask("hola", {}, key=b"k" * 32, code=422)
        path = "foto/" + "f" * 40 + "/0"
        body = X.seal(self.r.key, b, f"{ME}/foto/{'g' * 40}/0".encode())        # un trozo de otra foto
        c = http.client.HTTPConnection("127.0.0.1", self.r.port, timeout=10)
        self.addCleanup(c.close)
        c.request("POST", f"/{self.keys['token']}/{path}", body, {"X-Movil": ME, "X-Sealed": "1"})
        self.assertEqual(c.getresponse().status, 422)
        for _ in range(P.STRIKES):
            self.ask("hola", {}, token="x" * 24, code=404)
        self.ask("hola", {}, code=404)                          # ni con el bueno, un rato
        self.assertFalse([n for _d, _s, names in os.walk(self.s.inbox()) for n in names])

    def test_names_never_leave_the_tray_and_only_photos(self):
        _n, b = self.photo()
        for i, name in enumerate(("../../../X.ARW", "C:\\Y.ARW", "a/b.ARW")):
            fid = f"{i}" * 40
            self.ask(f"foto/{fid}/0", b)
            self.ask(f"fin/{fid}", self.fin(name, b))
        self.ask("foto/" + "z" * 40 + "/0", b"MZ")
        self.ask("fin/" + "z" * 40, self.fin("virus.exe", b"MZ"), code=422)
        tray = os.path.realpath(self.s.inbox())
        got = [os.path.join(d, n) for d, _s, names in os.walk(self.root) for n in names if n.endswith("ARW") and "tarjeta" not in d]
        self.assertEqual(len(got), 3)
        self.assertTrue(all(os.path.realpath(g).startswith(tray) for g in got))

    def test_no_room(self):
        self.r.min_free = 1 << 60
        self.assertEqual(self.ask("foto/" + "a" * 40 + "/0", b"x", code=507)["error"], "full")

    def test_the_page_for_any_phone(self):
        c = http.client.HTTPConnection("127.0.0.1", self.r.port, timeout=10)
        self.addCleanup(c.close)
        c.request("GET", "/" + self.keys["token"])
        r = c.getresponse()
        page = r.read().decode()
        self.assertEqual(r.status, 200)
        self.assertIn("Elegir las fotos", page)
        self.assertNotIn(self.keys["key"], page)
        self.assertFalse(re.search(r"https?://", page))         # nada de fuera
        c.request("GET", f"/{self.keys['token']}/lista")
        self.assertEqual(c.getresponse().status, 404)
        name, b = self.photo()
        self.ask("foto/" + "p" * 40 + "/0", b, sealed=False)
        self.ask("fin/" + "p" * 40, self.fin(name, b), sealed=False)
        self.run_all(self.s)
        self.assertEqual(len(self.s.photos), 1)
        self.assertEqual(len(base64.urlsafe_b64decode(self.keys["key"] + "=")), 32)


if __name__ == "__main__":
    unittest.main()
