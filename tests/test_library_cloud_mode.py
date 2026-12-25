"""D-437: las pantallas de la nube de LIBRARY (lámina LibraryNube) con el modo Nube, en la ventana real: el estado de
cada ficha, «Conflicto» y «Liberar espacio» los hace el espejo. Dos equipos y el Drive falso; nada sale a la red."""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests._qt_env  # noqa: E402,F401

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import library_ui as LU  # noqa: E402
from library import catalog as C  # noqa: E402
from library import schema as S  # noqa: E402
from storage import cloud_mode as CM  # noqa: E402
from storage import mirror_status as MS  # noqa: E402
from storage import status as ST  # noqa: E402
from tests.test_library_cloud import wait  # noqa: E402
from tests.test_library_ui import Host  # noqa: E402
from tests.test_storage_mirror import Base, read, write  # noqa: E402


class CloudModeScreen(Base):
    def setUp(self):
        super().setUp()
        for k in ("A", "B"):
            CM.enable(self.pc[k], "drive")
        MS.make_provider = lambda acc: self.prov()
        self.addCleanup(setattr, MS, "make_provider", None)
        self.bin = os.path.join(self.tmp, "Papelera")
        os.makedirs(self.bin)
        import storage.providers.local as LP
        old = LP._default_trash
        LP._default_trash = lambda ps: [shutil.move(x, os.path.join(self.bin, os.path.basename(x))) for x in ps]
        self.addCleanup(setattr, LP, "_default_trash", old)
        self.win = None

    def tearDown(self):
        if self.win is not None:
            self.win.shutdown()
            self.win.deleteLater()
            app.processEvents()
        ST.Storage._shared.clear()
        super().tearDown()

    def sync(self, k, prov=None, **kw):
        return super().sync(k, prov, account="drive", **kw)

    def screen(self, k, paths):
        cat = C.Catalog(C.default_path(self.pc[k]), S.Schema(self.pc[k]))
        ids = {p: cat.add_asset(p, type="photo")["id"] for p in paths}
        self.win = LU.LibraryScreen(self.pc[k], Host(), catalog=cat)
        self.win.sync_refresh = True
        self.msgs = []
        self.win.info = self.msgs.append
        self.win.resize(1366, 800)
        self.win.go("explore")
        self.win.refresh_results()
        c = self.win.cloud
        self.assertTrue(wait(lambda: c.on and len(c.statuses) >= len(paths)), "LIBRARY enseña la nube en modo Nube")
        return c, ids

    def test_free_space_page(self):
        p = write(self.p("A", "vectores/recursos/foto.jpg"), b"JPG")
        self.sync("A")
        c, ids = self.screen("A", [p])
        self.assertEqual(c.statuses[ids[p]].state, "both")
        c.open_free()
        page = c.free_page
        self.assertIn(os.path.normcase(p), [os.path.normcase(x) for _cb, g in page.checks for x in g.paths])
        page.do_free()
        self.assertTrue(wait(lambda: page.result.isVisibleTo(page), 10))
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.isfile(os.path.join(self.bin, "foto.jpg")))     # a la Papelera

    def test_conflict_page(self):
        rel = "diseños/recortes/logo.png"
        write(self.p("A", rel), b"1")
        self.sync("A")
        self.sync("B")
        write(self.p("A", rel), b"de A")
        write(self.p("B", rel), b"de B")
        self.sync("A")
        self.sync("B")
        p = self.p("B", rel)
        c, ids = self.screen("B", [p])
        self.assertTrue(wait(lambda: c.statuses[ids[p]].state == "conflict"))
        c.open_conflict(c.statuses[ids[p]])
        page = c.conflict_page
        self.assertTrue(page.radios["both"].isChecked())                     # de entrada, las dos
        self.assertTrue(wait(lambda: page.b_do.isEnabled()))
        page.radios["cloud"].setChecked(True)
        page.do_it()
        self.assertTrue(wait(lambda: self.msgs))
        self.assertEqual(read(p), b"de A")
        self.assertTrue(wait(lambda: c.statuses.get(ids[p]) and c.statuses[ids[p]].state == "both", 10))


if __name__ == "__main__":
    unittest.main()
