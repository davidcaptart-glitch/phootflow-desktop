"""PhootFlow en directo: publicar para los invitados (`live/guests.py`). Contra un servidor de mentira y, si está en este equipo, contra
el simulado de `PhootFlow Capture Live`. Fotos sintéticas; nada sale a Internet."""
import tests._qt_env  # noqa: F401
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from PIL import Image

from live import guests as G
from tests import test_live_session as TS
from tests.fake_guests_server import FakeServer

CAPTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "PhootFlow Capture Live")
EVENT = {"title": "Boda de prueba", "date": "Sábado", "place": "Finca", "studio": "Estudio Luz", "contact": "hola@ejemplo.test"}


def jpg(color=(200, 30, 30), size=(800, 600)):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "JPEG")
    return b.getvalue()


class Moments(unittest.TestCase):
    def test_by_hour_and_past_midnight(self):
        ms = [{"id": "c", "from": "17:00"}, {"id": "x"}, {"id": "b", "from": "23:30"}, {"id": "f", "from": "02:00"}]
        first = dt.datetime(2026, 5, 16, 15, 0)
        at = lambda d, h, m=0: G.moment_at(ms, dt.datetime(2026, 5, d, h, m), first)       # noqa: E731
        self.assertEqual([at(16, 16, 59), at(16, 17), at(16, 23, 40), at(17, 0, 30), at(17, 3)], ["", "c", "b", "b", "f"])
        self.assertEqual(G.moment_at(ms, None, first), "")


class Config(unittest.TestCase):
    def test_off_without_a_safe_server(self):
        import tempfile
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        self.assertFalse(G.enabled(cfg))
        for url, ok in (("http://ejemplo.test", False), ("https://ejemplo.test/", True), ("http://127.0.0.1:5180", True), ("ftp://x", False),
                        ("https://u:p@ejemplo.test", False), ("https://ejemplo.test/?a=1", False), (7, False)):
            with open(G.config_path(cfg), "w") as f:
                json.dump({"server": url}, f)
            self.assertEqual(G.enabled(cfg), ok, url)


class Publish(TS.Base):
    def boot(self):
        self.srv = FakeServer()
        self.addCleanup(self.srv.stop)
        return self.srv.url

    def setUp(self):
        super().setUp()
        self.cfg = os.path.join(self.root, "cfg")
        os.makedirs(self.cfg)
        self.url = self.boot()
        with open(G.config_path(self.cfg), "w") as f:
            json.dump({"server": self.url}, f)
        self.s = self.session()

    def shoot(self, n, keep=True):
        old = set(self.s.photos)
        for _ in range(n):
            self.cam.take(jpg_file=False)
        self.run_all(self.s)
        new = sorted(set(self.s.photos) - old)
        for k in new if keep else ():
            self.s.decide(k, keep=True)
        return new

    def gallery(self, **kw):
        g = G.Guests(self.cfg, self.s)
        g.open(EVENT, **kw)
        g.sync()
        self.assertEqual((g.offline, g.error), (False, ""))
        return g

    def again(self, g):
        g._checked = g._asked = -1e9                            # como si hubiera pasado el rato
        g.sync()

    def guest(self, g, method="GET", path="", body=None, raw=False, code=200):
        d = g.link().split("#")[1]
        h = {"Authorization": "Galeria " + d, "X-Movil": "m" * 22}
        req = urllib.request.Request(self.url + (path if raw else "/api/g" + path), data=body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode(),
                                     method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                got, st = r.read(), r.status
        except urllib.error.HTTPError as e:
            got, st = e.read(), e.code
        self.assertIn(st, (code, 201) if code == 200 else (code,))
        return got if raw else json.loads(got)

    def test_only_what_you_keep_reduced_and_without_metadata(self):
        a, b, c = self.shoot(3, keep=False)
        self.s.decide(a, keep=True)
        self.s.decide(b, keep=False)
        g = self.gallery()
        d = self.guest(g)
        self.assertEqual(len(d["fotos"]), 1)                    # ni la descartada ni la que no se ha mirado
        self.assertEqual(d["fotos"][0][1], self.s.photos[a].when.strftime("%Y-%m-%dT%H:%M"))
        self.assertNotIn("ARW", json.dumps(d))                  # ni el nombre del archivo
        im = Image.open(io.BytesIO(self.guest(g, path=f"/f/{d['id']}/{d['fotos'][0][0]}/grande.jpg", raw=True)))
        self.assertEqual(dict(im.getexif()), {})
        self.assertLessEqual(max(im.size), 2048)
        self.assertFalse(os.path.exists(g.tmp))
        self.assertEqual(g.state()["published"], 1)
        self.s.decide(c, keep=True)
        g.sync()
        self.s.decide(a, keep=False)
        g.sync()
        self.assertEqual(len(self.guest(g)["fotos"]), 1)
        g.choose([])
        g.configure(which=G.HAND)
        g.sync()
        self.assertEqual(self.guest(g)["fotos"], [])
        g.choose([c])
        g.sync()
        self.assertEqual(len(self.guest(g)["fotos"]), 1)
        g.hide([c])
        g.sync()
        self.assertEqual(self.guest(g)["fotos"], [])

    def test_a_no_never_goes_up_and_takes_down_what_was_up(self):
        a, b = self.shoot(2)
        from library import catalog as C
        cat = C.Catalog.for_sharing(self.cfg)
        self.addCleanup(cat.close)
        x = cat.add_asset(self.s.photos[a].path, module="events")
        cat.update_asset(x["id"], perms={"share": False})
        g = self.gallery()
        self.assertEqual((len(self.guest(g)["fotos"]), list(g.blocked)), (1, [a]))
        y = cat.add_asset(self.s.photos[b].path, module="events")
        cat.update_asset(y["id"], perms={"share": False})
        self.again(g)
        self.assertEqual(self.guest(g)["fotos"], [])
        cat.update_asset(y["id"], perms={"share": True})
        self.again(g)
        self.assertEqual(len(self.guest(g)["fotos"]), 1)

    def test_if_a_space_cannot_be_read_nothing_new_goes_up(self):
        self.shoot(1)
        g = self.gallery()
        k = self.shoot(1)
        with mock.patch("library.catalog.Catalog.read_errors", lambda s: ["Un espacio dañado"]):
            self.again(g)
            self.assertEqual(len(self.guest(g)["fotos"]), 1)    # lo de antes sigue
            self.assertTrue(g.state()["unread"])
        self.again(g)
        self.assertEqual(len(self.guest(g)["fotos"]), 2)
        self.assertNotIn(k[0], g.blocked)

    def test_no_network_waits_and_nothing_is_repeated_after_closing_the_program(self):
        self.shoot(3)
        g = G.Guests(self.cfg, self.s)
        with mock.patch.object(g._opener, "open", side_effect=urllib.error.URLError("x")):
            g.open(EVENT)
            g.sync()
        self.assertTrue(g.offline)
        self.assertEqual((g.state()["waiting"], g.link()), (3, ""))
        real, n = g._opener.open, []

        def cut(*a, **k):                                       # se corta a mitad de la segunda foto
            n.append(1)
            if len(n) > 5:
                raise urllib.error.URLError("x")
            return real(*a, **k)
        with mock.patch.object(g._opener, "open", side_effect=cut):
            g.sync()
        self.assertTrue(g.offline)
        ids = {k: r["id"] for k, r in self.s.store.section(G.P).items()}
        self.assertTrue(ids)
        self.crash(self.s)
        self.s = self.session()
        self.run_all(self.s)
        g = G.Guests(self.cfg, self.s)
        g.sync()
        d = self.guest(g)
        self.assertEqual(len(d["fotos"]), 3)
        self.assertLessEqual(set(ids.values()), {f[0] for f in d["fotos"]})
        with mock.patch.object(g, "_call", wraps=g._call) as call:
            g.sync()
            self.assertFalse([c for c in call.call_args_list if c.args[0] != "GET"])

    def test_developed_again_goes_up_again_in_the_same_place(self):
        a, = self.shoot(1)
        g = self.gallery()
        f = self.guest(g)["fotos"][0]
        with self.s._lk:
            self.s.rec[a]["at"] = "otra"
        g.sync()
        f2 = self.guest(g)["fotos"][0]
        self.assertEqual((f2[0], f2[7]), (f[0], f[7] + 1))

    def test_moments_groups_and_settings_do_not_upload_again(self):
        a, b = self.shoot(2)
        g = self.gallery()
        t = min(self.s.photos[k].when for k in (a, b))
        with mock.patch.object(g, "_call", wraps=g._call) as call:
            g.configure(moments=[{"name": "Ceremonia", "from": t.strftime("%H:%M")}, "Sin hora"], groups=["Mesa 1", "Mesa 1", " "], event={"place": "Otra finca"},
                        upload=True)
            m1 = g.state()["groups"][0]["id"]
            g.tag([a], group=m1)
            g.tag([b], moment="sin-hora")
            g.sync()
            self.assertNotIn("PUT", [c.args[0] for c in call.call_args_list])
        d = self.guest(g)
        self.assertEqual((d["ev"]["lugar"], d["subir"], [x["nombre"] for x in d["grupos"]]), ("Otra finca", True, ["Mesa 1"]))
        self.assertEqual(sorted((f[2], f[3]) for f in d["fotos"]), [("ceremonia", [m1]), ("sin-hora", [])])
        g.tag([a], group=m1, on=False)
        g.tag([b], on=False)
        g.sync()
        self.assertEqual([(f[2], f[3]) for f in self.guest(g)["fotos"]], [("ceremonia", [])] * 2)

    def test_link_is_secret_and_can_be_changed(self):
        self.shoot(1)
        g = self.gallery()
        old = g.link()
        self.assertRegex(old, r"^http://127\.0\.0\.1:\d+/#[\w-]{43}$")
        secret = old.split("#")[1].encode()
        for d, _s, names in os.walk(self.root):
            for n in names:
                if "servidor" not in d and not n.endswith(".lock"):
                    with open(os.path.join(d, n), "rb") as f:
                        self.assertNotIn(secret, f.read(), n)
        g.new_link()
        self.assertEqual(g.link(), "")                          # hasta que el servidor lo sepa, ninguno
        g.sync()
        self.assertNotEqual(g.link(), old)
        self.assertEqual(len(self.guest(g)["fotos"]), 1)
        with mock.patch.object(g, "link", lambda: old):
            self.guest(g, code=404)

    def test_asked_to_be_removed(self):
        a, b = self.shoot(2)
        g = self.gallery()
        f = self.s.store.get(G.P, a)["id"]
        self.guest(g, "POST", "/retirar", {"foto": f, "motivo": "menor", "nota": "Es mi hija", "contacto": "x"})
        self.again(g)
        r, = g.inbox()
        self.assertEqual((r["photo"], r["why"], r["note"], g.state()["requests"]), (a, "menor", "Es mi hija", 1))
        g.answer(r["key"], True)
        self.again(g)
        self.assertEqual((g.inbox(), len(self.guest(g)["fotos"])), ([], 1))
        self.assertIn(a, self.s.wall_hidden())
        self.assertTrue(os.path.exists(self.s.photos[a].path))
        from collab.transport import module_share as MS
        self.assertEqual(len(MS.plan(self.cfg, [MS.Item(self.s.photos[a].path, "a")])["blocked"]), 1)
        self.s.wall_hide(a, False)                              # ni volviendo a ponerla
        self.again(g)
        self.assertEqual(len(self.guest(g)["fotos"]), 1)

    def test_removal_without_network_already_counts(self):
        a, = self.shoot(1)
        g = self.gallery()
        self.guest(g, "POST", "/retirar", {"foto": self.s.store.get(G.P, a)["id"], "motivo": "yo"})
        self.again(g)
        r, = g.inbox()
        with mock.patch.object(g._opener, "open", side_effect=urllib.error.URLError("x")), self.assertRaises(G.Offline):
            g.answer(r["key"], True)
        self.assertEqual(g.wanted(), {})
        self.again(g)
        self.assertEqual((self.guest(g)["fotos"], g.inbox()), ([], []))

    def test_guest_photos_only_with_your_ok(self):
        self.shoot(1)
        g = self.gallery(upload=True)
        for c in ((10, 200, 10), (10, 10, 200)):
            self.guest(g, "POST", "/subir", jpg(c))
        self.again(g)
        yes, no = g.inbox()
        self.assertEqual(len(self.guest(g)["fotos"]), 1)
        self.assertEqual(Image.open(io.BytesIO(g.look(yes["key"]))).size, (800, 600))
        name = g.accept(yes["key"], True)
        g.accept(no["key"], False)
        self.assertEqual(os.listdir(g.dir), [name])
        self.again(g)
        self.assertEqual((len(self.guest(g)["fotos"]), g.inbox()), (2, []))
        self.look(self.s)
        self.assertEqual(len(self.s.photos), 1)                 # no se mezcla con las tuyas

    def test_what_is_not_a_photo_is_never_kept(self):
        self.shoot(1)
        g = self.gallery(upload=True)
        self.guest(g, "POST", "/subir", jpg())
        self.again(g)
        r, = g.inbox()
        for bad in (b"MZ" + b"\0" * 500, jpg(size=(5000, 40)), jpg()[:400]):
            with mock.patch.object(g, "_call", return_value=bad), self.assertRaises(G.GuestError):
                g.accept(r["key"], True)
        self.assertFalse(os.path.exists(g.dir) and os.listdir(g.dir))

    def test_warns_before_the_copies_are_deleted(self):
        g = G.Guests(self.cfg, self.s)
        g.open(EVENT)
        day = 86400
        end = g.state()["until"]
        self.assertAlmostEqual(end, time.time() + 30 * day, delta=60)
        self.assertEqual((g.state()["ends_soon"], G.expiring(self.cfg)), (False, []))
        r, = G.expiring(self.cfg, now=end - 2 * day)            # también sin tener abierto el evento
        self.assertEqual((r["title"], r["folder"], r["left"]), (EVENT["title"], self.s.folder, 2))
        with open(G._ends_path(self.cfg), encoding="utf-8") as f:
            self.assertNotIn(g.keys.read()["enlace"], f.read())
        g.configure(days=2)
        self.assertTrue(g.state()["ends_soon"])
        self.assertEqual(len(G.expiring(self.cfg)), 1)
        g.configure(days=60)                                    # alargada
        self.assertEqual((g.state()["ends_soon"], G.expiring(self.cfg)), (False, []))
        self.assertEqual(G.expiring(self.cfg, now=end + 40 * day), [])
        g.configure(days=1)
        g.close()
        self.assertEqual(G.expiring(self.cfg), [])

    def test_closing_also_without_network(self):
        self.shoot(1)
        g = self.gallery()
        link = g.link()
        g.close()
        with mock.patch.object(g._opener, "open", side_effect=urllib.error.URLError("x")):
            g.sync()
        self.assertTrue(g.is_open() and g.state()["closing"])
        g.sync()
        self.assertFalse(g.is_open() or g.keys.exists())
        self.assertEqual((g.link(), g.state()["published"]), ("", 0))
        with mock.patch.object(g, "link", lambda: link):
            self.guest(g, code=410)
        g.open(EVENT)                                           # y se puede abrir otra
        g.sync()
        self.assertEqual(len(self.guest(g)["fotos"]), 1)

    def test_the_thread_publishes_by_itself(self):
        self.shoot(1)
        g = G.Guests(self.cfg, self.s)
        g.start()
        self.addCleanup(g.stop)
        g.open(EVENT)
        t = time.time()
        while g.state()["published"] < 1 and time.time() - t < 20:
            time.sleep(0.05)
        self.assertEqual(len(self.guest(g)["fotos"]), 1)


def _node():
    n = shutil.which("node")
    return n if n and os.path.isfile(os.path.join(CAPTURE, "servidor", "local.ts")) else ""


@unittest.skipUnless(_node(), "sin el servidor simulado de PhootFlow Capture Live en este equipo")
class PublishForReal(Publish):
    """Lo mismo contra el servidor simulado: si el contrato cambia en un lado, se ve aquí."""

    def boot(self):
        p = subprocess.Popen([_node(), os.path.join(CAPTURE, "servidor", "local.ts"), "--puerto", "0", "--datos", os.path.join(self.root, "servidor")],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        def stop():
            p.kill()
            p.wait()
            p.stdout.close()
        self.addCleanup(stop)
        return re.search(r"http://\S+", p.stdout.readline()).group(0)


if __name__ == "__main__":
    unittest.main()
