"""Arrastrar fotos de Events y Studio con la ficha de LIBRARY y soltarlas en Studio (`library_drag`, §4.2)."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)

from PySide6.QtCore import QMimeData, QUrl  # noqa: E402
from PySide6.QtWidgets import QApplication, QListWidget, QListWidgetItem  # noqa: E402

import library_drag as LD  # noqa: E402
from library import catalog as C  # noqa: E402
from library import link as LK  # noqa: E402

app = QApplication.instance() or QApplication([])


def _img(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, (np.random.default_rng(len(path)).random((120, 180, 3)) * 255).astype(np.uint8))
    return path


class Payload(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ficha_sin_catalogo(self):
        a = _img(os.path.join(self.tmp, "s", "a.jpg"))
        raw = os.path.join(self.tmp, "s", "b.ARW")
        open(raw, "wb").close()
        paths, data = LK.path_payload([a, a, raw, os.path.join(self.tmp, "no.jpg"), ""], "events")
        self.assertEqual(paths, [os.path.abspath(a), os.path.abspath(raw)])     # sin repetir ni lo que falta
        rows = LK.read_payload(data)
        self.assertEqual(rows[0]["id"], C.asset_id(a))                         # el id de LIBRARY para esa ruta
        self.assertEqual(rows[0]["ref"], "asset:" + C.asset_id(a))
        self.assertEqual(rows[0]["module"], "events")
        self.assertTrue(rows[0]["type"].startswith("photo"))
        self.assertTrue(rows[1]["type"].startswith("photo"))
        self.assertEqual(json.loads(data)["v"], LK.PAYLOAD_VERSION)

    def test_mime_y_lo_soltado(self):
        a = _img(os.path.join(self.tmp, "a.jpg"))
        self.assertIsNone(LD.mime_data([os.path.join(self.tmp, "no.jpg")]))
        md = LD.mime_data([a], "studio")
        self.assertEqual([u.toLocalFile() for u in md.urls()], [os.path.abspath(a).replace("\\", "/")])
        self.assertTrue(md.hasFormat(LK.MIME))
        self.assertEqual([os.path.normcase(p) for p in LD.dropped_paths(md)], [os.path.normcase(os.path.abspath(a))])
        ex = QMimeData()                                                       # del Explorador: solo URL
        ex.setUrls([QUrl.fromLocalFile(a), QUrl.fromLocalFile(a), QUrl("https://example.com/x.jpg")])
        self.assertEqual(len(LD.dropped_paths(ex)), 1)
        self.assertEqual(LD.dropped_paths(None), [])
        txt = os.path.join(self.tmp, "n.txt")
        open(txt, "w").close()
        self.assertEqual(LD.usable([txt, a, self.tmp]), [a, self.tmp])         # Studio no abre un .txt

    def test_que_se_arrastra(self):
        a, b = _img(os.path.join(self.tmp, "a.jpg")), _img(os.path.join(self.tmp, "b.jpg"))
        lw = QListWidget()
        lw.setSelectionMode(QListWidget.ExtendedSelection)
        for p in (a, b):
            it = QListWidgetItem(os.path.basename(p))
            it.setData(256, p)
            lw.addItem(it)
        got = []
        src = LD.enable_drag(lw, lambda its: [i.data(256) for i in its], "events")
        src.start = lambda items: got.append([i.data(256) for i in items])
        self.assertIs(lw._library_drag, src)
        src._item = lw.item(1)
        self.assertEqual(src.items(), [lw.item(1)])                            # sin elegir: la de debajo
        lw.item(0).setSelected(True)
        lw.item(1).setSelected(True)
        self.assertEqual(len(src.items()), 2)                                   # sobre lo elegido: todo lo elegido
        lw.item(1).setSelected(False)
        self.assertEqual(src.items(), [lw.item(1)])


class SoltarEnStudio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.one = os.path.join(self.tmp, "uno")
        self.two = os.path.join(self.tmp, "dos")
        self.a, self.b = _img(os.path.join(self.one, "a.jpg")), _img(os.path.join(self.one, "b.jpg"))
        self.c = _img(os.path.join(self.two, "c.jpg"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _settle(self, secs=0.6):
        t0 = time.time()
        while time.time() - t0 < secs:
            app.processEvents()
            time.sleep(0.02)

    def test_studio(self):
        import studio
        v = studio.StudioView(os.path.join(self.tmp, "cfg"))
        try:
            self.assertTrue(v.acceptDrops())
            self.assertTrue(hasattr(v.film, "_library_drag"))
            self.assertEqual(LD.open_in_studio(v, [os.path.join(self.tmp, "nada.txt")]), "")
            msg = LD.open_in_studio(v, [self.b])                                  # otra carpeta: la abre y elige
            self.assertTrue(LD._same(v.folder, self.one))
            self.assertTrue(LD._same(v.cur.path, self.b))
            self.assertIn("b.jpg", msg)
            new = _img(os.path.join(self.one, "nueva.jpg"))                     # de la carpeta pero aún no en la tira
            LD.open_in_studio(v, [new])
            self.assertTrue(LD._same(v.cur.path, new))
            self.assertEqual(len(v.items), 3)
            LD.open_in_studio(v, [new])                                          # no se repite
            self.assertEqual(len(v.items), 3)
            msg = LD.open_in_studio(v, [self.c, self.a])                         # mezcla: la carpeta de la primera
            self.assertTrue(LD._same(v.folder, self.two))
            self.assertIn("otras carpetas", msg)
            LD.open_in_studio(v, [self.one])                                     # una carpeta
            self.assertTrue(LD._same(v.folder, self.one))
            self.assertEqual(sorted(f for f in os.listdir(self.one) if f != ".phootflow"), ["a.jpg", "b.jpg", "nueva.jpg"])  # nada copiado ni movido
            md = LD.mime_data([self.a], "library")                               # lo arrastrado de Events/Studio
            self.assertTrue(LD.usable(LD.dropped_paths(md)))
            self._settle()
        finally:
            v.close()
            v.deleteLater()
            self._settle(0.3)


if __name__ == "__main__":
    unittest.main()
