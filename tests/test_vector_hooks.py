"""VECTOR: enganches de la ventana (vector_hooks) — instalación, menús Objeto y Archivo, paneles y acciones."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

APP = QApplication.instance() or QApplication([])

from actions import bind as AB  # noqa: E402
from actions import registry as R  # noqa: E402
import vector_hooks as VHK  # noqa: E402
import vector_model as VM  # noqa: E402


def _ids_in(menu: QMenu) -> set:
    out = set()
    for a in menu.actions():
        if a.menu():
            out |= _ids_in(a.menu())
        elif a.data():
            out.add(a.data())
    return out


class HooksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import vector as V
        cls.cfg = tempfile.mkdtemp()
        cls.v = V.VectorView(cls.cfg)

    def setUp(self):
        self.v.new_document(ask=False)
        c = self.v.canvas
        self.a = VM.rect(0, 0, 100, 100)
        self.b = VM.ellipse(50, 50, 30, 30)
        for n in (self.a, self.b):
            n["style"] = {"fill": "#3366FF", "stroke": "#000000", "stroke_w": 4}
        lay = VM.find(c.doc, c.active_layer)[0]
        c.do("formas", lambda tx: [tx.insert(lay["children"], len(lay["children"]), n) for n in (self.a, self.b)])

    def test_install(self):
        self.assertTrue(getattr(self.v.history, "_symbols_hook", None))
        self.assertEqual(AB.missing("vector"), [])
        self.assertTrue(any("Vector › Exportar EPS" in e[1] for e in AB.palette_entries(envs=["vector"])))

    def test_menu_actions_are_registered_as_menu(self):
        m = QMenu()
        VHK.fill_object_menu(self.v, m)
        VHK.fill_file_extras(self.v, m)
        ids = _ids_in(m)
        for aid in ids:
            self.assertIsNotNone(R.get(aid), aid)
            a = R.get(aid)
            self.assertTrue(a.via == "menu" or a.keys, aid)   # sin teclas = de menú; con teclas, las de la ventana

    def test_object_menu(self):
        m = QMenu()
        self.v.canvas.set_selection([self.a["id"]])
        VHK.fill_object_menu(self.v, m)
        ids = _ids_in(m)
        for aid in ("vector.object.expand_stroke", "vector.object.offset_path", "vector.stroke.width_taper",
                    "vector.text.on_path", "vector.text.on_path_options", "vector.text.release_path",
                    "vector.object.symbol_create", "vector.object.symbol_detach", "vector.fx.shadow",
                    "vector.fx.clear", "vector.bool.unite", "vector.layer.blend_multiply", "vector.layer.clip",
                    "vector.layer.lock_alpha", "vector.layer.mask_paint", "vector.layer.mask_from_shape",
                    "vector.layer.mask_invert", "vector.layer.mask_toggle", "vector.layer.mask_remove",
                    "vector.layer.mask_mode"):
            self.assertIn(aid, ids)
        self.assertTrue(hasattr(self.v, "object_menu"))

    def test_file_menu(self):
        self.v._fill_file_menu()
        ids = _ids_in(self.v.file_menu)
        self.assertIn("vector.file.export_pdf", ids)
        self.assertIn("vector.file.export_eps", ids)

    def test_panels(self):
        for k in ("symbols", "effects", "paint_brushes"):
            self.assertIn(k, self.v.host.docks)
        self.assertTrue(self.v.host.docks["stroke"].isAncestorOf(self.v.width_editor))
        import vector_studio as VST
        names = {k for p in VST.PERSONAS.values() for g in p["docks"] for k in g}
        self.assertTrue({"symbols", "effects", "paint_brushes"} <= names)

    def test_layer_actions_and_undo(self):
        c = self.v.canvas
        c.set_selection([self.a["id"]])
        self.assertTrue(AB.run("vector.layer.blend_multiply"))
        self.assertEqual(self.a["blend"], "multiply")
        AB.run("vector.layer.clip")
        self.assertTrue(self.a["clip"])
        self.v.history.undo()
        self.assertFalse(self.a.get("clip"))
        c.set_selection([self.a["id"], self.b["id"]])
        AB.run("vector.layer.mask_from_shape")
        self.assertEqual(self.a["mask"]["type"], "ellipse")
        self.assertIsNone(VM.find(c.doc, self.b["id"])[0])
        AB.run("vector.layer.mask_invert")
        self.assertTrue(self.a["mask"]["invert"])
        AB.run("vector.layer.mask_toggle")
        self.assertFalse(self.a["mask"]["visible"])
        AB.run("vector.layer.mask_remove")
        self.assertFalse(self.a.get("mask"))
        AB.run("vector.layer.mask_paint")
        self.assertEqual(self.a["mask"]["type"], "raster")
        before = c.raster.mask_mode
        AB.run("vector.layer.mask_mode")
        self.assertNotEqual(c.raster.mask_mode, before)
        self.assertEqual(self.v.paint_brush_panel.mask.isChecked(), c.raster.mask_mode)
        AB.run("vector.layer.mask_mode")

    def test_export_eps(self):
        out = tempfile.mkdtemp()
        got = []
        old_ask, old_info = VHK._ask_path, VHK._info
        VHK._ask_path = lambda *a: os.path.join(out, "prueba.dxf")
        VHK._info = lambda view, title, text: got.append(text)
        try:
            self.assertTrue(AB.run("vector.file.export_eps"))
        finally:
            VHK._ask_path, VHK._info = old_ask, old_info
        self.assertTrue(any(f.endswith(".dxf") for f in os.listdir(out)))
        self.assertIn("trazados", got[0])

    def test_paint_brush_panel(self):
        p = self.v.paint_brush_panel
        n0 = p.list.count()
        self.assertGreater(n0, 3)
        p.search.setText("zzzz-no-existe")
        self.assertEqual(p.list.count(), 0)
        p.search.setText("")
        p.list.setCurrentRow(0)
        bid = p.current()
        p._fav()
        p.cat.setCurrentIndex(p.cat.findData(p.FAV))
        self.assertEqual([p.list.item(i).data(0x0100) for i in range(p.list.count())], [bid])
        p.cat.setCurrentIndex(0)
        p.list.setCurrentRow(0)
        p._dup()
        self.assertEqual(p.list.count(), n0 + 1)
        dup = p.current()
        self.assertNotEqual(dup, bid)
        p._choose(p.list.currentItem())
        self.assertEqual(p.tool._bid, dup)
        path = os.path.join(tempfile.mkdtemp(), "x.pfbrush")
        old = VHK._ask_path
        VHK._ask_path = lambda *a: path
        try:
            p._export()
        finally:
            VHK._ask_path = old
        self.assertTrue(os.path.exists(path))
        p._del()
        self.assertEqual(p.list.count(), n0)
        self.assertGreaterEqual(p.import_path(path), 1)
        self.assertEqual(p.list.count(), n0 + 1)
        self.assertGreater(self.v.r_preset.count(), 4)   # la barra ve toda la biblioteca


if __name__ == "__main__":
    unittest.main()
