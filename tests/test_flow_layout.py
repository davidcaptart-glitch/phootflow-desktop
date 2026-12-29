"""Flow con la distribución aprobada (FlowMezcla): piezas, grupos, la foto elegida y los menús del Shell."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

os.environ["APPDATA"] = tempfile.mkdtemp()   # la vista no toca los documentos de verdad

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402


class TestFlowLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])
        import flow
        import flow_assets as FA
        import flow_layout as FLL
        import flow_model as FM
        import flow_store as FS
        cls.FLL, cls.FM = FLL, FM
        cls.v = flow.FlowView(tempfile.mkdtemp())
        FLL.install(cls.v)
        cls.v.resize(1440, 860)
        cls.v.show()
        doc = FM.new_document("Boda", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=4)
        cls.v.load_doc(doc, FS.doc_path(cls.v.cfg_dir, doc["id"]))
        p = os.path.join(tempfile.mkdtemp(), "DSC_0398.jpg")
        cv2.imwrite(p, np.full((300, 400, 3), 120, np.uint8))
        cls.v.place_asset(cls.v.lib.add(FA.asset_record(p)))
        cls.photo = cls.v.doc["pages"][cls.v.page]["elements"][-1]

    def _select(self, ids):
        self.v.canvas.sel = list(ids)
        self.v.canvas.selection_changed.emit()
        self.qa.processEvents()

    def test_pieces(self):
        v = self.v
        self.assertFalse(v.fl_top.isVisible())          # la barra de flow.py va al menú Foto
        self.assertEqual(v.fl_left.width(), 250)
        self.assertEqual(v.fl_right.width(), 320)
        self.assertEqual([b.text() for b in v.fl_group_btn.values()],
                         ["Páginas", "Fotos", "Texto", "Diseño", "Producción", "Compartir"])
        self.assertEqual(v.fl_kind.text(), "MULTIPÁGINA")
        self.assertEqual(set(v.fl_tool_btn), {"select", "frame", "text", "connector", "hand"})
        self.assertTrue(v.fl_pill.isVisible())
        self.assertIn(v.fl_pill_btn.text(), ("Rellenar el álbum", "Maquetar con fotos"))
        self.assertIs(v.canvas.parent().parent(), v.editor)

    def test_groups(self):
        v, FLL = self.v, self.FLL
        FLL.select_group(v, "photos")
        self.assertIs(v.fl_lstack.currentWidget(), v.fl_pages_ui["photos"])
        self.assertEqual(v.fl_l_title.text(), "Fotos")
        self.assertTrue(v.lib_list.isVisibleTo(v.fl_left))
        FLL.select_group(v, "text")
        names = {b.text() for b in v.fl_left.findChildren(type(v.fl_undo)) if b.isVisibleTo(v.fl_left)}
        self.assertIn("Colocar texto…", names)
        self.assertIn("Título", names)
        self.assertNotIn("Rectángulo", names)
        self.assertNotIn("Taladro Ø 5 mm", names)
        FLL.select_group(v, "design")
        names = {b.text() for b in v.fl_left.findChildren(type(v.fl_undo)) if b.isVisibleTo(v.fl_left)}
        self.assertIn("Rectángulo", names)
        self.assertNotIn("Título", names)
        import flow_extras as FX
        titles = {t for t, _ in v.fl_sections}
        for t, g in FX.GROUPS.items():   # las secciones de flow_extras van a su grupo
            if t.upper() in titles:
                FLL.select_group(v, g)
                head = next(items[0].widget() for tt, items in v.fl_sections if tt == t.upper())
                self.assertTrue(head.isVisibleTo(v.fl_left), t)
        FLL.select_group(v, "production")
        names = {b.text() for b in v.fl_left.findChildren(type(v.fl_undo)) if b.isVisibleTo(v.fl_left)}
        self.assertIn("Taladro Ø 5 mm", names)
        self.assertIn("Revisar (preflight)", names)
        FLL.select_group(v, "pages")
        self.assertTrue(v.pages_list.isVisibleTo(v.fl_left))
        self.assertEqual(v.pages_list.count(), 4)

    def test_photo_panel(self):
        v, FLL = self.v, self.FLL
        self._select([self.photo["id"]])
        self.assertTrue(v.fl_photo_box.isVisibleTo(v.fl_right))
        self.assertTrue(v.fl_r_title.text().startswith("Foto · DSC_0398"))
        self.assertTrue(v.fl_chk["dpi"].val.text().endswith("ppp") or "mín." in v.fl_chk["dpi"].val.text())
        self.photo.update(zoom=2.0, fx=0.1, fy=0.9)
        v.commit("Encuadre")
        before = v.hist.cur
        FLL.fill_frame(v)
        self.assertEqual((self.photo["zoom"], self.photo["fx"], self.photo["fy"]), (1.0, 0.5, 0.5))
        self.assertNotEqual(v.hist.cur, before)   # un paso del historial
        self._select([])
        self.assertFalse(v.fl_photo_box.isVisibleTo(v.fl_right))
        self.assertTrue(v.fl_r_title.text().startswith("Página"))

    def test_a_photo_without_bleed_says_so(self):
        """Fallo de antes: «Dentro del sangrado» decía siempre «correcto»."""
        v = self.v
        el = self.photo
        old = {k: el[k] for k in ("x", "y", "w", "h")}
        W, H = self.FM.page_size(v.doc, v.doc["pages"][v.page])
        try:
            for box, says in (((0, 40, W / 2, H / 2), "sin sangrado"), ((W * 3, 0, 100, 100), "fuera"), ((W / 4, H / 4, 200, 150), "correcto")):
                el.update(zip(("x", "y", "w", "h"), box))
                self.FLL._run_preflight(v)
                self._select([el["id"]])
                self.assertEqual(v.fl_chk["bleed"].val.text(), says)
            self.assertIn("ICC", v.fl_chk["icc"].toolTip())          # el aviso cuenta por qué
        finally:
            el.update(old)
            self._select([])

    def test_tools_and_folds(self):
        v, FLL = self.v, self.FLL
        n = len(v.doc["pages"][v.page]["elements"])
        FLL.use_tool(v, "frame")
        self.assertEqual(len(v.doc["pages"][v.page]["elements"]), n + 1)
        self.assertEqual(v.fl_tool, "select")
        FLL.use_tool(v, "hand")
        self.assertTrue(v.fl_tool_btn["hand"].isChecked())
        FLL.use_tool(v, "select")
        FLL.toggle_left(v, False, remember=False)
        self.assertFalse(v.fl_left.isVisible())
        self.assertTrue(v.fl_left_rail.isVisible())
        FLL.select_group(v, "share")   # elegir un grupo vuelve a abrir el panel
        self.assertTrue(v.fl_left.isVisible())
        FLL.toggle_right(v, False, remember=False)
        self.assertTrue(v.fl_right_rail.isVisible())
        FLL.toggle_right(v, True, remember=False)

    def test_menus(self):
        v, FLL = self.v, self.FLL
        m = QMenu()
        texts = [a.text() for a in FLL.fill_photo_menu(v, m)]
        self.assertIn("Documentos de Flow…", texts)
        self.assertTrue(any(t.startswith("Exportar…") for t in texts))
        self.assertTrue(any(t.startswith("Preflight") for t in texts))
        self.assertIn("Ver", texts)
        view = next(a.menu() for a in m.actions() if a.text() == "Ver")
        self.assertEqual({a.text() for a in view.actions()} >= {"Doble página", "Cuadrícula", "Imán"}, True)
        self.assertIn("Cambiar el nombre del documento…", texts)
        w = QMenu()
        texts = [a.text() for a in FLL.fill_window_menu(v, w)]
        self.assertIn("Panel de la izquierda", texts)
        self.assertIn("Producción", texts)


if __name__ == "__main__":
    unittest.main()
