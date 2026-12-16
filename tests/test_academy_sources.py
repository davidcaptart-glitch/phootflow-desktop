"""ACADEMY B3: datos de las fuentes por oEmbed público. La red es un servidor local que imita a YouTube."""
import http.server
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from academy import model as M  # noqa: E402
from academy import sources as SRC  # noqa: E402
from academy import store as S  # noqa: E402

GOOD = {"title": "Look de cine\x00 en 5 min", "author_name": "Canal X", "html": "<iframe src=x></iframe>",
        "thumbnail_url": "https://i.ytimg.com/vi/abc/hqdefault.jpg", "duration": 312}


class FakeOEmbed(http.server.BaseHTTPRequestHandler):
    seen = []
    reply = {}

    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        FakeOEmbed.seen.append((q.get("url", [""])[0], self.headers.get("User-Agent")))
        code, body = FakeOEmbed.reply.get("code", 200), FakeOEmbed.reply.get("body", GOOD)
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOEmbed)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{cls.srv.server_address[1]}/oembed?url="
        cls.ep = {"youtube": base, "vimeo": base}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        FakeOEmbed.seen = []
        FakeOEmbed.reply = {}


class Canonical(unittest.TestCase):
    def test_youtube_forms(self):
        c = SRC.canonical
        want = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        for u in ("https://youtu.be/dQw4w9WgXcQ?si=abc", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&feature=share",
                  "https://m.youtube.com/watch?v=dQw4w9WgXcQ", "https://www.youtube.com/shorts/dQw4w9WgXcQ",
                  "https://www.youtube.com/embed/dQw4w9WgXcQ"):
            self.assertEqual(c(u), want, u)

    def test_tracking_removed_elsewhere(self):
        self.assertEqual(SRC.canonical("https://www.instagram.com/reel/abc/?igsh=xyz&utm_source=ig"),
                         "https://www.instagram.com/reel/abc/")
        self.assertEqual(SRC.canonical("https://example.com/a?id=3&fbclid=9"), "https://example.com/a?id=3")
        self.assertEqual(SRC.canonical("no es url"), "no es url")


class Metadata(Base):
    def test_ok_fills_empty_and_is_safe(self):
        src = M.new_source("https://youtu.be/dQw4w9WgXcQ?si=rastreo")
        new, st = SRC.fetch_metadata(src, endpoints=self.ep)
        self.assertEqual(st, SRC.OK)
        self.assertEqual(new["title"], "Look de cine en 5 min")         # sin caracteres de control
        self.assertEqual(new["creator"], "Canal X")
        self.assertEqual(new["duration"], 312.0)
        self.assertEqual(new["thumbnail"], GOOD["thumbnail_url"])
        self.assertEqual(new["availability"], "ok")
        self.assertNotIn("html", new)                                    # el reproductor no entra nunca
        sent, ua = FakeOEmbed.seen[0]
        self.assertEqual(sent, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")   # solo la URL, limpia
        self.assertEqual(ua, SRC.UA)

    def test_manual_values_kept(self):
        src = M.new_source("https://youtu.be/dQw4w9WgXcQ", creator="Mi nombre", title="Mi título")
        new, _ = SRC.fetch_metadata(src, endpoints=self.ep)
        self.assertEqual((new["creator"], new["title"]), ("Mi nombre", "Mi título"))
        new, _ = SRC.fetch_metadata(src, endpoints=self.ep, overwrite=True)
        self.assertEqual(new["creator"], "Canal X")

    def test_bad_thumbnail_and_long_text(self):
        FakeOEmbed.reply = {"body": {"title": "x" * 1000, "author_name": 5,
                                     "thumbnail_url": "https://evil.example/t.jpg", "duration": "mucho"}}
        new, st = SRC.fetch_metadata(M.new_source("https://youtu.be/dQw4w9WgXcQ"), endpoints=self.ep)
        self.assertEqual(st, SRC.OK)
        self.assertEqual(len(new["title"]), 300)
        self.assertEqual(new["creator"], "")
        self.assertEqual(new["thumbnail"], "")
        self.assertIsNone(new["duration"])

    def test_missing_offline_error_unsupported(self):
        src = M.new_source("https://youtu.be/dQw4w9WgXcQ", title="Guardado")
        FakeOEmbed.reply = {"code": 404, "body": {}}
        new, st = SRC.fetch_metadata(src, endpoints=self.ep)
        self.assertEqual((st, new["availability"], new["title"]), (SRC.MISSING, "missing", "Guardado"))
        FakeOEmbed.reply = {"body": b"<html>no</html>"}
        self.assertEqual(SRC.fetch_metadata(src, endpoints=self.ep)[1], SRC.ERROR)
        FakeOEmbed.reply = {"body": b"{" + b" " * (SRC.MAX_JSON + 10) + b"}"}
        self.assertEqual(SRC.fetch_metadata(src, endpoints=self.ep)[1], SRC.ERROR)
        new, st = SRC.fetch_metadata(src, endpoints={"youtube": "http://127.0.0.1:1/x?url="})
        self.assertEqual((st, new["title"], new["availability"]), (SRC.OFFLINE, "Guardado", "unknown"))
        n = len(FakeOEmbed.seen)
        _, st = SRC.fetch_metadata(M.new_source("https://www.instagram.com/reel/abc/"), endpoints=self.ep)
        self.assertEqual(st, SRC.UNSUPPORTED)
        self.assertEqual(len(FakeOEmbed.seen), n)                         # Instagram: ni se pregunta

    def test_refresh_tutorial(self):
        d = tempfile.mkdtemp()
        try:
            b = os.path.join(d, "a")
            os.makedirs(os.path.join(b, "tutoriales"))
            inc = M.new_tutorial("Incluido", id="inc-1", sources=[M.new_source("https://youtu.be/dQw4w9WgXcQ",
                                                                               creator="C")])
            with open(os.path.join(b, "tutoriales", "inc-1.json"), "w", encoding="utf-8") as f:
                json.dump(inc, f)
            st = S.Store(os.path.join(d, "cfg"), builtin_dir=b)
            t, states = SRC.refresh_tutorial(st, "inc-1", endpoints=self.ep)
            self.assertEqual(states, [SRC.OK])
            self.assertEqual(t["sources"][0]["title"], "Look de cine en 5 min")
            self.assertFalse(st.is_user("inc-1"))                        # no crea una copia solo por esto
            own = st.save(M.new_tutorial("Mío", sources=[M.new_source("https://youtu.be/dQw4w9WgXcQ",
                                                                      creator="C")]))
            t, _ = SRC.refresh_tutorial(st, own["id"], endpoints=self.ep)
            self.assertEqual(st.get(own["id"])["sources"][0]["title"], "Look de cine en 5 min")
            self.assertEqual(st.get(own["id"])["version"], 2)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Thumbnails(unittest.TestCase):
    def test_only_known_hosts_and_images(self):
        calls = []

        def opener(req, timeout):
            calls.append(req.full_url)
            return io.BytesIO(b"\xff\xd8\xff" + b"0" * 100 if "ok" in req.full_url else b"<html>")
        SRC._THUMBS.clear()
        self.assertIsNone(SRC.fetch_thumbnail("https://evil.example/ok.jpg", opener))
        self.assertIsNone(SRC.fetch_thumbnail("http://i.ytimg.com/ok.jpg", opener))     # sin https
        self.assertEqual(calls, [])
        self.assertTrue(SRC.fetch_thumbnail("https://i.ytimg.com/vi/x/ok.jpg", opener).startswith(b"\xff\xd8"))
        SRC.fetch_thumbnail("https://i.ytimg.com/vi/x/ok.jpg", opener)
        self.assertEqual(len(calls), 1)                                   # en memoria
        self.assertIsNone(SRC.fetch_thumbnail("https://i.ytimg.com/vi/x/no.jpg", opener))


class UI(unittest.TestCase):
    """Editor y ficha con el trabajo en segundo plano hecho en el acto."""
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from academy.ui.bg import Background
        self.d = tempfile.mkdtemp()
        self.store = S.Store(os.path.join(self.d, "cfg"), builtin_dir=os.path.join(self.d, "nada"))
        self.p = mock.patch.object(Background, "run", lambda bg, tag, fn: bg.done.emit(tag, fn()))
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.d, ignore_errors=True)

    def test_editor_fill_from_link(self):
        from academy.ui.editor import TutorialEditor
        fetched = M.new_source("https://www.youtube.com/watch?v=dQw4w9WgXcQ", creator="Canal X", title="Look",
                               thumbnail="https://i.ytimg.com/vi/x/hq.jpg", duration=300.0, availability="ok")
        dlg = TutorialEditor(self.store)
        dlg.s_url.setText("https://www.instagram.com/reel/abc/")
        self.assertFalse(dlg.b_fetch.isEnabled())                         # Instagram: a mano
        dlg.s_url.setText("https://youtu.be/dQw4w9WgXcQ?si=x")
        self.assertTrue(dlg.b_fetch.isEnabled())
        dlg.s_title.setText("Título mío")
        with mock.patch.object(SRC, "fetch_metadata", return_value=(fetched, SRC.OK)):
            dlg.fetch()
        self.assertEqual(dlg.s_creator.text(), "Canal X")                 # vacío → se rellena
        self.assertEqual(dlg.s_title.text(), "Título mío")               # escrito → se respeta
        dlg.e_title.setText("Cine")
        src = dlg.collect()["sources"][0]
        self.assertEqual(src["url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual((src["thumbnail"], src["duration"]), (fetched["thumbnail"], 300.0))

    def test_card_refresh_and_thumbnail(self):
        from PySide6.QtGui import QImage
        from PySide6.QtCore import QBuffer, QByteArray
        from PySide6.QtWidgets import QLabel, QPushButton
        from academy.ui.library import TutorialCard
        t = self.store.save(M.new_tutorial("Cine", summary="x", sources=[M.new_source(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ", creator="C", thumbnail="https://i.ytimg.com/vi/x/hq.jpg")]))
        img = QImage(64, 36, QImage.Format_RGB32)
        img.fill(0xff3366)
        ba = QByteArray()
        buf = QBuffer(ba)
        img.save(buf, "PNG")
        with mock.patch.object(SRC, "fetch_thumbnail", return_value=bytes(ba)):
            card = TutorialCard(self.store)
            card.show_tutorial(t["id"])
        thumbs = [lab for lab in card.findChildren(QLabel) if lab.pixmap() is not None and not lab.pixmap().isNull()]
        self.assertEqual(len(thumbs), 1)
        missing = dict(t["sources"][0], availability="missing")
        with mock.patch.object(SRC, "refresh_tutorial", return_value=({**t, "sources": [missing]}, [SRC.MISSING])), \
                mock.patch("academy.ui.library.QMessageBox.information") as info, \
                mock.patch.object(SRC, "fetch_thumbnail", return_value=None):
            next(b for b in card.findChildren(QPushButton) if "Actualizar datos" in b.text()).click()
            info.assert_called_once()
        self.assertTrue(any("No disponible" in lab.text() for lab in card.findChildren(QLabel)))
        card.deleteLater()


if __name__ == "__main__":
    unittest.main()
