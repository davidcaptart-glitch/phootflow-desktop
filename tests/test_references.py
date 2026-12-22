"""Referencias de apoyo, motor sin Qt (references/): copiar o enlazar, origen, marca, paleta, descargas y LIBRARY."""
import http.server
import io
import os
import shutil
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from references import fetch as RF  # noqa: E402
from references import model as RM  # noqa: E402
from references import palette as RP  # noqa: E402


def png_bytes(color=(200, 30, 30), size=(64, 48), split=None) -> bytes:
    a = np.zeros((size[1], size[0], 3), np.uint8)
    a[:] = color
    if split:
        a[:, size[0] // 2:] = split
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, "PNG")
    return buf.getvalue()


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {}

    def do_GET(self):  # noqa: N802
        r = self.routes.get(self.path)
        if r is None:
            self.send_response(404)
            self.end_headers()
            return
        code, ctype, body, extra = r
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in extra.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.proj = os.path.join(self.tmp, "Boda Ana")
        os.makedirs(self.proj)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def file(self, name, **kw):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(png_bytes(**kw))
        return p


class BoardTest(Base):
    def test_link_does_not_copy_and_dedupes(self):
        src = self.file("idea.png")
        b = RM.Board.open(self.proj, self.cfg)
        it = b.add_file(src, {"url": "https://example.com/a", "author": "Ana"})
        self.assertFalse(it["copied"])
        self.assertEqual(b.path_of(it), os.path.abspath(src))
        self.assertTrue(it["ref_only"])                         # «Solo referencia» por defecto
        self.assertEqual(it["w"], 64)
        self.assertIs(b.add_file(src), it)                       # mismo contenido, misma ficha
        b.save()
        self.assertEqual(os.listdir(b.root), [RM.FILE])          # nada copiado
        self.assertTrue(os.path.isfile(src))

    def test_paste_copies_into_project_or_appdata(self):
        b = RM.Board.open(self.proj, self.cfg)
        it = b.add_bytes(png_bytes(), "pegada.png")
        self.assertTrue(it["copied"])
        self.assertEqual(b.root, os.path.join(self.proj, ".phootflow", "referencias"))
        self.assertTrue(os.path.isfile(b.path_of(it)))
        g = RM.Board.open(None, self.cfg)
        self.assertEqual(g.root, os.path.join(self.cfg, "referencias"))
        self.assertEqual(g.name, "Mis referencias")
        with self.assertRaises(RM.RefError):
            b.add_bytes(b"<html>no</html>")

    def test_save_open_roundtrip_and_view(self):
        b = RM.Board.open(self.proj, self.cfg)
        it = b.add_bytes(png_bytes(), "x.png")
        b.update(it["id"], tags=["luz", "luz", " "], label="blue", notes="la luz de la ventana",
                 pos={"x": 10, "y": 20})
        n = b.add_note("probar contraluz")
        c = b.add_color("#AA3300")
        b.set_view("board")
        b.save()
        b2 = RM.Board.open(self.proj, self.cfg)
        self.assertEqual(b2.data["view"], "board")
        got = b2.get(it["id"])
        self.assertEqual(got["tags"], ["luz"])
        self.assertEqual(got["label"], "blue")
        self.assertEqual(got["pos"]["x"], 10)
        self.assertEqual(b2.get(n["id"])["text"], "probar contraluz")
        self.assertEqual(b2.get(c["id"])["color"], "#aa3300")
        with self.assertRaises(RM.RefError):
            b2.update(it["id"], ref_only=False)                  # la marca solo se quita con mark_own
        with self.assertRaises(RM.RefError):
            b2.add_color("rojo")

    def test_place_choices_and_mark(self):
        b = RM.Board.open(self.proj, self.cfg)
        it = b.add_bytes(png_bytes(), "x.png")
        self.assertEqual(b.place(it["id"], RM.CALCO, "cartel.json"), RM.CALCO)
        self.assertTrue(it["ref_only"])
        self.assertIsNone(b.place(it["id"], RM.NONE, "cartel.json"))
        self.assertEqual(b.place(it["id"], RM.OWN, "cartel.json"), RM.OWN)
        self.assertFalse(it["ref_only"])
        whats = [e["what"] for e in b.data["log"]]
        self.assertIn("own", whats)                              # quitar la marca queda registrado
        self.assertEqual([u["mode"] for u in it["uses"]], ["calco", "own"])
        b.mark_reference(it["id"])
        self.assertTrue(it["ref_only"])

    def test_remove_moves_copied_aside_and_never_touches_linked(self):
        src = self.file("enlazada.png", color=(10, 200, 10))
        b = RM.Board.open(self.proj, self.cfg)
        linked = b.add_file(src)
        copied = b.add_bytes(png_bytes(), "x.png")
        cp = b.path_of(copied)
        b.remove(linked["id"])
        b.remove(copied["id"])
        self.assertTrue(os.path.isfile(src))
        self.assertFalse(os.path.exists(cp))
        self.assertTrue(os.path.isfile(os.path.join(b.root, RM.REMOVED, os.path.basename(cp))))
        self.assertEqual(b.items, [])

    def test_status_missing_and_modified(self):
        src = self.file("v.png")
        b = RM.Board.open(self.proj, self.cfg)
        it = b.add_file(src)
        self.assertEqual(b.status(it), "ok")
        with open(src, "wb") as f:
            f.write(png_bytes(color=(1, 2, 3), size=(30, 30)))
        os.utime(src, (1, 1))
        self.assertEqual(b.status(it), "modified")
        os.remove(src)
        self.assertEqual(b.status(it), "missing")

    def test_search_all_boards_and_adopt(self):
        a = RM.Board.open(self.proj, self.cfg)
        ia = a.add_bytes(png_bytes(), "rojo.png")
        a.update(ia["id"], tags=["Atardecer"], label="red")
        a.save()
        other = os.path.join(self.tmp, "Comunión Leo")
        os.makedirs(other)
        b = RM.Board.open(other, self.cfg)
        b.add_note("nada")
        b.save()
        found = RM.search_all(self.cfg, tag="atardecer")
        self.assertEqual([(bb.name, it["id"]) for bb, it in found], [("Boda Ana", ia["id"])])
        self.assertEqual(RM.search_all(self.cfg, label="red", exclude=a.root), [])
        self.assertEqual(len(RM.search_all(self.cfg, project="comunion")), 1)
        new = b.adopt(ia, a)
        self.assertFalse(new["copied"])                          # de otro proyecto: enlazada, no copiada
        self.assertEqual(new["tags"], ["Atardecer"])

    def test_share_rules(self):
        b = RM.Board.open(self.proj, self.cfg)
        it = b.add_bytes(png_bytes(), "x.png")
        mine = self.file("mia.png", color=(5, 5, 200))
        own = b.add_file(mine)
        b.mark_own(own["id"])
        b.save()
        free = self.file("otra.png", color=(9, 9, 9))
        ok, refs = RM.split_shareable([b.path_of(it), mine, free], self.cfg)
        self.assertEqual(refs, [b.path_of(it)])
        self.assertEqual(ok, [mine, free])
        self.assertEqual(RM.omitted_text(len(refs)), "1 referencia no se compartirá")
        self.assertEqual(RM.omitted_text(3), "3 referencias no se compartirán")


class PaletteTest(Base):
    def test_palette_and_similar(self):
        p = self.file("dos.png", color=(220, 20, 20), size=(80, 40), split=(20, 20, 220))
        pal = RP.palette(p)
        self.assertEqual(len(pal), 2)
        reds = [c for c in pal if RP.hex_to_rgb(c)[0] > 180]
        self.assertTrue(reds)
        b = RM.Board.open(self.proj, self.cfg)
        r1 = b.add_bytes(png_bytes(color=(220, 20, 20)), "r1.png")
        r2 = b.add_bytes(png_bytes(color=(200, 30, 25), size=(70, 40)), "r2.png")
        g = b.add_bytes(png_bytes(color=(20, 200, 40)), "g.png")
        order = [it["id"] for it, _s in b.similar(r1["id"])]
        self.assertEqual(order, [r2["id"], g["id"]])
        self.assertEqual(RP.palette(os.path.join(self.tmp, "no.png")), [])


class FetchTest(Base):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        _Handler.routes = {
            "/a.png": (200, "image/png", png_bytes(), {}),
            "/pagina": (200, "text/html", b"<html></html>", {}),
            "/falsa.png": (200, "image/png", b"MZ\x90\x00 esto no es una imagen", {}),
            "/grande.png": (200, "image/png", png_bytes() + b"\0" * 5000, {}),
            "/redir": (302, "text/plain", b"", {"Location": "/a.png"}),
            "/afuera": (302, "text/plain", b"", {"Location": "file:///c:/windows/win.ini"}),
        }

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_download_rules(self):
        data, kind, _final = RF.download(self.base + "/a.png")
        self.assertEqual(kind, "png")
        self.assertEqual(RF.download(self.base + "/redir")[1], "png")
        for path in ("/pagina", "/falsa.png", "/afuera", "/no-existe"):
            with self.assertRaises(RF.FetchError, msg=path):
                RF.download(self.base + path)
        with self.assertRaises(RF.FetchError):
            RF.download(self.base + "/grande.png", max_bytes=1000)
        for bad in ("file:///c:/x.png", "ftp://h/x.png", "javascript:alert(1)", ""):
            with self.assertRaises(RF.FetchError):
                RF.check_url(bad)

    def test_add_url_copies_with_source(self):
        b = RM.Board.open(self.proj, self.cfg)
        it = b.add_url(self.base + "/a.png", author="Luz Pérez")
        self.assertTrue(it["copied"])
        self.assertEqual(it["source"]["site"], "127.0.0.1")
        self.assertEqual(it["source"]["author"], "Luz Pérez")
        self.assertTrue(it["file"].endswith(".png"))


class LibraryTest(Base):
    def test_adapter_lists_references(self):
        from library import catalog as C
        from references import library_adapter as RLA
        src = self.file("enlazada.png")
        b = RM.Board.open(self.proj, self.cfg)
        linked = b.add_file(src, {"url": "https://example.com/x", "author": "Ana"})
        b.update(linked["id"], tags=["Luz"])
        pasted = b.add_bytes(png_bytes(color=(0, 0, 0)), "p.png")
        b.save()
        cat = C.Catalog(os.path.join(self.cfg, "biblioteca", "catalogo.db"),
                        adapters=[RLA.ReferencesAdapter(self.cfg)])
        try:
            self.assertEqual(cat.refresh(), [])
            self.assertEqual(cat.entity(RLA.MINE)["name"], "Mis referencias")
            found = {a["path"] for a in cat.find(types=["reference"])}
            self.assertEqual(found, {os.path.abspath(src), b.path_of(pasted)})
            ids = cat.assets_of(RLA.MINE)
            self.assertEqual(len(ids), 2)
            board = cat.entity(RLA.board_ref(b))
            self.assertEqual(board["name"], "Boda Ana")
        finally:
            cat.close()

    def test_schema_has_reference_data(self):
        from library import schema as S
        s = S.Schema()
        self.assertIn("reference", s.assets)
        self.assertIn("references", s.entities)
        self.assertIn("reference_of", s.predicates)


if __name__ == "__main__":
    unittest.main()
