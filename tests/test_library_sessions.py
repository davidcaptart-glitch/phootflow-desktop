"""Ficha de una sesión de Events en LIBRARY (`library.sessions` + `library_ui.SessionSheet`): lo editado delante,
las descartadas nunca, y los originales archivados en Originales.zip con «Recuperar originales». Sintético."""
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from library import adapters as A  # noqa: E402
from library import catalog as C  # noqa: E402
from library import modules as M  # noqa: E402
from library import sessions as LS  # noqa: E402


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w", **({} if isinstance(data, bytes) else
                                                                 {"encoding": "utf-8"})) as f:
        f.write(data if isinstance(data, (bytes, str)) else json.dumps(data))
    return path


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.ses = os.path.join(self.tmp, "Boda")
        out = os.path.join(self.ses, "Editadas")
        work = os.path.join(out, ".phootflow")
        names = ["IMG_1.ARW", "IMG_2.ARW", "IMG_3.ARW"]
        _w(os.path.join(work, "analisis.json"), {n: {"sig": 1, "data": {}} for n in names})
        _w(os.path.join(work, "revision.json"), {"IMG_3.ARW": {"keep": False, "reviewed": True}})
        _w(os.path.join(self.ses, "IMG_3.ARW"))                      # la descartada sigue (en la carpeta)
        for n in ("IMG_1", "IMG_2"):
            _w(os.path.join(out, "Entrega", "Color", n + ".jpg"))
        _w(os.path.join(out, "Entrega", "Blanco y negro", "IMG_1.jpg"))
        # los dos aprobados, solo en el ZIP (Events los archivó y quitó de la carpeta)
        self.zip = os.path.join(self.ses, "Originales.zip")
        with zipfile.ZipFile(self.zip, "w") as z:
            for n in ("IMG_1.ARW", "IMG_2.ARW"):
                z.writestr(n, b"raw-" + n.encode())
        _w(os.path.join(work, "originales.json"), {"IMG_1.ARW": 1_600_000_000_000_000_000})
        self.assertTrue(M.add_session(self.cfg, self.ses))
        self.cat = C.Catalog.for_cfg(self.cfg)
        self.cat.refresh()
        self.ref = A.session_ref(self.ses)

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sheet_shows_edited_first(self):
        d = LS.sheet(self.cat, self.ref)
        self.assertEqual(d["main"], "edited")
        self.assertEqual([a["name"] for a in d["edited"]], ["IMG_1.jpg", "IMG_2.jpg"])
        self.assertEqual(len(d["bw"]), 1)
        self.assertEqual(d["originals"], [])                          # los aprobados ya no están en la carpeta
        self.assertEqual(d["discarded"], 1)                           # se cuenta, no se enseña

    def test_archive_and_restore(self):
        a = LS.archive_info(self.ses, os.path.join(self.ses, "Editadas"))
        self.assertEqual((a["count"], a["missing"], a["in_folder"]), (2, 2, 0))
        self.assertEqual(a["zip"], self.zip)
        self.assertTrue(LS.archive_text(a).startswith("Originales archivados (2, "))
        self.assertEqual(LS.restore(self.ses, os.path.join(self.ses, "Editadas")), 2)
        with open(os.path.join(self.ses, "IMG_1.ARW"), "rb") as f:
            self.assertEqual(f.read(), b"raw-IMG_1.ARW")
        self.assertEqual(os.stat(os.path.join(self.ses, "IMG_1.ARW")).st_mtime_ns, 1_600_000_000_000_000_000)
        self.assertEqual(LS.restore(self.ses, os.path.join(self.ses, "Editadas")), 0)    # nada que pisar
        self.assertEqual(LS.archive_info(self.ses, os.path.join(self.ses, "Editadas"))["missing"], 0)

    def test_no_zip(self):
        os.remove(self.zip)
        self.assertEqual(LS.archive_text(LS.archive_info(self.ses)), "Sin originales archivados")

    def test_screen_session_sheet(self):
        from PySide6.QtWidgets import QApplication
        import library_ui as LU
        app = QApplication.instance() or QApplication([])
        scr = LU.LibraryScreen(self.cfg, None, catalog=self.cat)
        scr.sync_refresh = True
        scr.ask = lambda _t: True
        msgs = []
        scr.info = msgs.append
        try:
            scr.show_entity(self.ref)
            sh = scr.board.session
            self.assertIs(scr.board.stack.currentWidget(), sh)
            self.assertEqual(sh.kind, "edited")
            self.assertEqual(sh.grid.count(), 2)
            self.assertIn("descartadas", scr.board.sub.text())
            self.assertTrue(sh.b_restore.isEnabled())
            sh.sync_restore = True
            sh.restore()
            self.assertTrue(os.path.isfile(os.path.join(self.ses, "IMG_2.ARW")))
            self.assertIn("2 originales", msgs[-1])
            self.assertFalse(sh.b_restore.isEnabled())
            self.assertEqual(len(sh.data["originals"]), 2)             # vuelven a contar en LIBRARY
            sh.show_kind("bw")
            self.assertEqual(sh.grid.count(), 1)
        finally:
            scr.shutdown()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
