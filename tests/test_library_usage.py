"""LIBRARY R3: «Dónde se usa» — lo colocado en una prenda de Fashion (un diseño de Graphics, una imagen) «se usa en»
el proyecto, la copia de los recursos sale del original, y la ficha lo enseña. Archivos sintéticos, sin red."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

app = QApplication.instance() or QApplication([])

import library_ui as LU  # noqa: E402
from library import catalog as C  # noqa: E402


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w", **({} if isinstance(data, bytes) else
                                                                 {"encoding": "utf-8"})) as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data))
    return path


class UsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        rec = os.path.join(self.cfg, "fashion", "recursos")
        self.design = _w(os.path.join(self.cfg, "diseños", "escudo.json"),
                         {"id": "escudo", "name": "Escudo", "w": 100, "h": 100, "elements": [], "pages": [{"elements": []}]})
        self.design_copy = _w(os.path.join(rec, "1111.svg"), b"<svg/>")
        self.photo = _w(os.path.join(self.tmp, "fotos", "logo.png"))
        self.photo_copy = _w(os.path.join(rec, "2222.png"))
        self.lost_copy = _w(os.path.join(rec, "3333.png"))                  # su original ya no está
        self.kit = _w(os.path.join(self.cfg, "fashion", "proyectos", "kit.pffashion"),
                      {"id": "kit", "name": "Equipación", "garments": [
                          {"garment": "tshirt", "size": "M", "layers": [
                              {"type": "image", "src": self.design_copy, "orig": self.design,
                               "design": {"page": 0}},
                              {"type": "image", "src": self.photo_copy, "orig": self.photo},
                              {"type": "image", "src": self.lost_copy,
                               "orig": os.path.join(self.tmp, "borrada.png")},
                              {"type": "text", "text": "10"}]}]})
        self.cat = C.Catalog.for_cfg(self.cfg)
        self.assertEqual(self.cat.refresh(), [])

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def a(self, path):
        a = self.cat.by_path(path)
        self.assertIsNotNone(a, path)
        return a

    def test_se_usa_en_la_prenda(self):
        kit = self.a(self.kit)
        for orig in (self.design, self.photo, self.lost_copy):              # el original, o la copia si se perdió
            u = self.cat.usage(self.a(orig)["ref"])
            self.assertEqual([b["id"] for b in u["used_in"]], [kit["id"]], orig)
        self.assertEqual(self.a(self.design)["module"], "graphics")         # el diseño sigue siendo de Graphics
        uses = {b["id"] for b in self.cat.usage(kit["ref"])["uses"]}
        self.assertEqual(uses, {self.a(p)["id"] for p in (self.design, self.photo, self.lost_copy)})
        self.assertNotIn(self.a(self.design_copy)["id"], uses)             # la copia no se cuenta dos veces
        rels = {(r["predicate"], r["object"]) for r in self.cat.relations(self.a(self.design_copy)["ref"])}
        self.assertIn(("derived_from", self.a(self.design)["ref"]), rels)   # la copia sale del original
        self.assertEqual(self.a(self.photo_copy)["module"], "fashion")
        card = self.cat.asset_card(self.a(self.design)["id"])
        self.assertEqual([b["name"] for b in card["used_in"]], ["Equipación"])

    def test_ficha(self):
        win = LU.LibraryScreen(self.cfg, None, catalog=self.cat)
        win.sync_refresh = True
        try:
            p = win.panel
            opened = []
            win.open_asset = opened.append
            p.show_asset(self.a(self.design)["id"])
            btns = [p.use_box.itemAt(i).widget() for i in range(p.use_box.count())]
            btns = [b for b in btns if isinstance(b, QPushButton)]
            self.assertEqual([b.text() for b in btns], ["Equipación · Fashion"])
            self.assertFalse(p.use_head.isHidden())
            self.assertEqual(p.use_head.text(), "DÓNDE SE USA")
            btns[0].click()
            self.assertEqual(opened, [self.a(self.kit)["id"]])
            p.show_asset(self.a(self.kit)["id"])
            self.assertEqual(p.use_head.text(), "LO QUE USA")
            self.assertEqual(p.use_box.count(), 3)
            p.show_asset(None)
            self.assertTrue(p.use_head.isHidden())
        finally:
            win.shutdown()
            win.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
