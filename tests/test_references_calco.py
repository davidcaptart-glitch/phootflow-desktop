"""Referencias de apoyo (3/4): calco en Vector y Graphics, y que exportar y compartir las omitan (R-2, R-5)."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import references_calco as RCA  # noqa: E402
import references_ui as RU  # noqa: E402
from references import model as RM  # noqa: E402
from tests.test_references import png_bytes  # noqa: E402


def _ref_board(cfg, project, color=(200, 30, 30)):
    """Un tablero con una referencia «Solo referencia» (copiada) y devuelve (tablero, ficha, ruta)."""
    b = RM.Board.open(project, cfg)
    it = b.add_bytes(png_bytes(color, (60, 40)), "ref.png")
    b.save()
    return b, it, b.path_of(it)


class Geometry(unittest.TestCase):
    def test_fit_rect(self):
        self.assertEqual(RCA.fit_rect(200, 100, [0, 0, 100, 100]), [0, 25.0, 100.0, 50.0])
        self.assertEqual(RCA.fit_rect(0, 0, [1, 2, 3, 4]), [1, 2, 3, 4])

    def test_make_fit_and_key(self):
        tmp = tempfile.mkdtemp()
        try:
            p = os.path.join(tmp, "a.png")
            with open(p, "wb") as f:
                f.write(png_bytes((10, 200, 10), (40, 20)))
            c = RCA.make(p, "r1", [0, 0, 400, 400], 0.5)
            self.assertTrue(RCA.valid(c))
            self.assertEqual(c["rect"], [0, 100.0, 400.0, 200.0])
            self.assertEqual(RCA.fit(c, [0, 0, 20, 20])["rect"], [0, 5.0, 20.0, 10.0])
            self.assertNotEqual(RCA.key(c), RCA.key(dict(c, opacity=0.9)))
            self.assertEqual(RCA.key(None), ())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class GuardDrop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.proj = os.path.join(self.tmp, "proyecto")
        os.makedirs(self.proj)
        self.b, self.it, self.path = _ref_board(self.cfg, self.proj)
        self.old = RU._place_dialog

    def tearDown(self):
        RU._place_dialog = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_not_a_reference_is_free(self):
        other = os.path.join(self.tmp, "mia.png")
        with open(other, "wb") as f:
            f.write(png_bytes((1, 2, 3)))
        self.assertEqual(RCA.guard_drop(None, other, self.cfg), RCA.FREE)

    def test_reference_asks(self):
        RU._place_dialog = lambda *a: RM.CALCO
        self.assertEqual(RCA.guard_drop(None, self.path, self.cfg, "doc"), RM.CALCO)
        RU._place_dialog = lambda *a: RM.OWN       # «Es mía»: ya sin la marca, no vuelve a preguntar
        self.assertEqual(RCA.guard_drop(None, self.path, self.cfg, "doc"), RM.OWN)
        self.assertEqual(RCA.guard_drop(None, self.path, self.cfg, "doc"), RCA.FREE)


class VectorCalco(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import vector as V
        cls.tmp = tempfile.mkdtemp()
        cls.cfg = os.path.join(cls.tmp, "cfg")
        cls.v = V.VectorView(cls.cfg)
        cls.img = os.path.join(cls.tmp, "calco.png")
        with open(cls.img, "wb") as f:
            f.write(png_bytes((0, 0, 0), (50, 50)))

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_calco_outside_the_drawing(self):
        import vector_render as VR
        import vector_svg as VS
        v = self.v
        before = VR.render_image(v.doc, 0, 0.25)
        v.set_calco(self.img, "r1")
        c = v.calco()
        self.assertTrue(RCA.valid(c))
        self.assertTrue(v.calco_row.isVisibleTo(v) or not v.isVisible())
        self.assertEqual(v.calco_row.title.text(), "Calco · calco.png")
        ab = v.doc["artboards"][0]                         # encajada en la mesa
        self.assertAlmostEqual(c["rect"][2], min(ab["w"], ab["h"]), places=3)
        # no es un nodo: ni capas, ni export PNG, ni SVG
        self.assertNotIn(self.img, json.dumps(v.doc["root"]))
        self.assertEqual(VR.render_image(v.doc, 0, 0.25), before)
        self.assertNotIn("calco.png", VS.to_svg(v.doc))
        # el lienzo sí la pinta (la caché cambia con ella)
        v.canvas.resize(300, 300)
        v.canvas.repaint()
        v._calco_opacity(0.8)
        self.assertAlmostEqual(v.calco()["opacity"], 0.8)
        v.calco_row.show_for(v.calco())
        self.assertEqual(v.calco_row.slider.value(), 80)
        v.remove_calco()
        self.assertIsNone(v.calco())
        self.assertFalse(v.calco_row.isVisibleTo(v))

    def test_drop_reference_as_calco(self):
        proj = os.path.join(self.tmp, "p")
        os.makedirs(proj, exist_ok=True)
        _b, _it, path = _ref_board(self.v.cfg_dir, proj, (9, 9, 200))
        old = RU._place_dialog
        try:
            RU._place_dialog = lambda *a: RM.CALCO
            n = sum(len(lay.get("children") or []) for lay in self.v.doc["root"]["children"])
            self.v._files_dropped([path], 0, 0)
            self.assertEqual(sum(len(lay.get("children") or []) for lay in self.v.doc["root"]["children"]), n)
            self.assertEqual(self.v.calco()["path"], os.path.abspath(path))
            RU._place_dialog = lambda *a: RM.NONE
            self.v.remove_calco()
            self.v._files_dropped([path], 0, 0)
            self.assertIsNone(self.v.calco())
        finally:
            RU._place_dialog = old
            self.v.remove_calco()


class GraphicsCalco(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import graphics
        cls.tmp = tempfile.mkdtemp()
        cls.cfg = os.path.join(cls.tmp, "cfg")
        cls.v = graphics.GraphicsView(cls.cfg)
        cls.img = os.path.join(cls.tmp, "calco.png")
        with open(cls.img, "wb") as f:
            f.write(png_bytes((0, 0, 0), (50, 100)))

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_calco_saved_apart(self):
        import graphics_engine as G
        v = self.v
        v.set_calco(self.img, "r1")
        self.assertTrue(RCA.valid(v.calco))
        self.assertNotIn("calco", v.d)
        self.assertEqual(RCA.load_side(v.ddir, v.d["id"])["path"], os.path.abspath(self.img))
        path = G.save(v.d, v.ddir)                       # el diseño guardado no la lleva
        with open(path, encoding="utf-8") as f:
            self.assertNotIn("calco.png", f.read())
        v.canvas.resize(300, 300)
        v.canvas.viewport().repaint()
        v._calco_opacity(0.6)
        self.assertAlmostEqual(RCA.load_side(v.ddir, v.d["id"])["opacity"], 0.6)
        v.fit_calco()
        self.assertTrue(RCA.valid(v.calco))
        # otro diseño no la tiene; al volver, sí
        d_id = v.d["id"]
        v.load_design(G.design_from_preset("Instagram vertical 4:5"))
        self.assertIsNone(v.calco)
        v.load_design(G.load(path) if hasattr(G, "load") else json.load(open(path, encoding="utf-8")))
        self.assertEqual(v.d["id"], d_id)
        self.assertTrue(RCA.valid(v.calco))
        v.remove_calco()
        self.assertIsNone(RCA.load_side(v.ddir, d_id))

    def test_place_reference_asks(self):
        proj = os.path.join(self.tmp, "p")
        os.makedirs(proj, exist_ok=True)
        _b, _it, path = _ref_board(self.v.cfg_dir, proj, (200, 9, 9))
        old = RU._place_dialog
        try:
            n = len(self.v.d["elements"])
            RU._place_dialog = lambda *a: RM.NONE
            self.v.place_photo(path)
            self.assertEqual(len(self.v.d["elements"]), n)
            RU._place_dialog = lambda *a: RM.CALCO
            self.v.place_photo(path)
            self.assertEqual(len(self.v.d["elements"]), n)
            self.assertEqual(self.v.calco["path"], os.path.abspath(path))
        finally:
            RU._place_dialog = old
            self.v.remove_calco()


class ShareRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.proj = os.path.join(self.tmp, "proyecto")
        os.makedirs(self.proj)
        self.b, self.it, self.ref = _ref_board(self.cfg, self.proj)
        self.photo = os.path.join(self.proj, "foto.png")
        with open(self.photo, "wb") as f:
            f.write(png_bytes((3, 3, 3)))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_flow_gallery_omits(self):
        import flow_share as FS
        recs = [{"id": "a", "kind": "photo", "path": self.photo, "name": "foto"},
                {"id": "b", "kind": "image", "path": self.ref, "name": "ref"}]
        items = FS.gallery_items(recs, self.cfg)
        self.assertEqual([i["key"] for i in items], ["a"])
        self.assertEqual(FS.omitted(recs, self.cfg), 1)
        self.b.mark_own(self.it["id"])
        self.b.save()
        self.assertEqual(len(FS.gallery_items(recs, self.cfg)), 2)

    def test_brand_package_omits(self):
        from brand_core import package as PK
        b = {"assets": [{"status": s, "category": "photo", "asset": {"path": p, "name": n}}
                        for s, p, n in (("approved", self.photo, "foto"), ("approved", self.ref, "ref"))]}
        if not any(st in PK.APPROVED for st in ("approved",)):
            b = {"assets": [dict(a, status=next(iter(PK.APPROVED))) for a in b["assets"]]}
        notes = []
        out = PK._write_assets(os.path.join(self.tmp, "paquete"), b, notes, self.cfg)
        self.assertEqual([os.path.basename(p) for p in out], ["foto.png"])
        self.assertTrue(any("referencia" in n for n in notes))

    def test_collab_share_omits(self):
        from collab import shares as SHR
        from collab.core import Collab
        from collab.store import Store
        from library import catalog as C
        from library import schema as S
        from storage import registry as RG
        cat = C.Catalog(C.default_path(self.cfg), S.Schema(self.cfg))
        reg = RG.Registry(RG.default_path(self.cfg))
        col = Collab(Store.for_cfg(self.cfg), cat, reg, self.cfg)
        try:
            a = cat.add_asset(self.photo)
            r = cat.add_asset(self.ref, type="reference", meta={"ref_only": True})
            self.assertTrue(SHR.is_reference(cat.asset(r["id"])))
            self.assertFalse(SHR.is_reference(cat.asset(a["id"])))
            sp = col.spaces.create("session", "Prueba")
            sh = col.shares.create(sp["id"], "selection", "asset", {"assets": [a["id"], r["id"]]})
            plan = col.shares.plan(sh["id"])
            self.assertEqual([i["asset_id"] for i in plan["items"]], [a["id"]])
            self.assertIn("1 referencia no se compartirá.", plan["notes"])
            col.shares.publish(sh["id"])
            self.assertEqual(col.shares.add_items(sh["id"], [r["id"]]), 0)
        finally:
            col.close()


if __name__ == "__main__":
    unittest.main()
