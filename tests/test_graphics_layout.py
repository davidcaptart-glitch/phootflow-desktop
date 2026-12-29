"""Graphics con la distribución aprobada (GraphicsMezcla): carril, panel, barra de contexto, barra inferior y menús."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

os.environ["APPDATA"] = tempfile.mkdtemp()   # la vista no toca los diseños de verdad

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QToolButton  # noqa: E402

QSettings.setDefaultFormat(QSettings.IniFormat)   # ni el registro de Windows del usuario
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tempfile.mkdtemp())


class TestGraphicsLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])
        import graphics
        import graphics_engine as G
        import graphics_layout as GRL
        cls.G, cls.GRL = G, GRL
        cls.v = graphics.GraphicsView(tempfile.mkdtemp())
        GRL.install(cls.v)
        cls.v.resize(1440, 860)
        cls.v.show()
        d = G.design_from_preset("Instagram vertical 4:5")
        G.apply_template(d, "Post de evento")
        cls.v.load_design(d)
        cls.v.root_stack.setCurrentWidget(cls.v.editor)
        cls.qa.processEvents()

    def _select(self, kind):
        v = self.v
        v.canvas.sc.clearSelection()
        el = next(e for e in v.d["elements"] if e["type"] == kind)
        v.items[el["id"]].setSelected(True)
        self.qa.processEvents()
        return el

    def _ctx_texts(self):
        tb = self.v.taskbar
        out = []
        for i in range(tb.h.count()):
            w = tb.h.itemAt(i).widget()
            if w is not None and hasattr(w, "text"):
                out.append(w.text())
        return out

    def test_pieces(self):
        v = self.v
        self.assertFalse(v.gl_top.isVisible())          # la barra morada de graphics.py va al menú Foto
        self.assertIs(v.taskbar.parentWidget(), v.editor)   # la barra de contexto, a todo lo ancho
        self.assertEqual([b.text() for b in v.gl_rail.values()],
                         ["Plantillas", "Elementos", "Texto", "Fotos", "Subidos", "Marca", "Estilos"])
        self.assertEqual(v.gl_left.width(), 290)
        self.assertFalse(v.gl_right.isVisible())        # Propiedades y Capas: en Ventana
        self.assertTrue(v.gl_bottom.isVisible())
        self.assertTrue(v.gl_pagebar.isAncestorOf(v.page_strip))
        self.assertFalse(v.gl_pagebar.isVisible())          # la tira y «+ Añadir una página», con «Páginas»
        v.gl_pages.click()
        self.assertTrue(v.gl_pagebar.isVisible() and v.page_strip.isVisible())
        v.gl_pages.click()
        self.assertFalse(v.gl_pagebar.isVisible())
        self.assertRegex(v.gl_pages.text(), r"^Páginas \d+ / \d+$")

    def test_text_bar(self):
        self._select("text")
        t = self._ctx_texts()
        self.assertEqual(t[0], "TEXTO")
        for want in ("N", "K", "S", "Posición", "Animar", "Transparencia", "Bloquear", "Espaciado y lista ▾",
                     "Efectos ▾"):
            self.assertIn(want, t)
        self.assertLess(t.index("Posición"), t.index("Animar"))
        self.assertLess(t.index("Transparencia"), t.index("Efectos ▾"))

    def test_effects_popup_applies(self):
        v = self.v
        el = self._select("text")
        fx = next(b for b in v.taskbar.findChildren(QToolButton) if b.text() == "Efectos ▾")
        names = [b.text() for b in fx.menu().findChildren(type(v.gl_pin)) if b.objectName() == "glFx"]
        self.assertEqual(names[:6], ["Ninguno", "Sombra", "Elevar", "Contorno", "Neón", "Curvo"])
        sombra = next(b for b in fx.menu().findChildren(type(v.gl_pin)) if b.text() == "Sombra")
        sombra.click()
        self.assertEqual((el.get("tfx") or {}).get("type"), "shadow")
        v.apply_text_fx("none")

    def test_photo_and_empty_bar(self):
        self._select("image")
        self.assertEqual(self._ctx_texts()[0], "FOTO")
        self.v.canvas.sc.clearSelection()
        self.qa.processEvents()
        t = self._ctx_texts()
        self.assertEqual(t[0], "PÁGINA")
        self.assertIn("Estilos", t)

    def test_panels(self):
        v, GRL = self.v, self.GRL
        GRL.select(v, "photos")
        self.assertEqual(v.gl_title.text(), "Fotos")
        self.assertTrue(v.photos.isVisibleTo(v.gl_left))
        GRL.select(v, "uploads")
        self.assertTrue(v.uploads.isVisibleTo(v.gl_left))
        v.show_library(5)                                 # llamadas antiguas: Marca
        self.assertEqual(v.gl_title.text(), "Marca")
        self.assertTrue(v.gl_rail["brand"].isChecked())
        GRL.toggle_panel(v, "brand")                      # el mismo botón lo pliega
        self.assertFalse(v.gl_left.isVisible())
        GRL.select(v, "templates")
        self.assertTrue(v.gl_left.isVisible())
        self.assertTrue(v.templates.isVisibleTo(v.gl_left))

    def test_template_filter(self):
        v, GRL = self.v, self.GRL
        GRL._tpl_group(v, "Bodas")
        shown = [v.templates.item(i).data(0x0100) for i in range(v.templates.count()) if not v.templates.item(i).isHidden()]
        self.assertTrue(shown)
        self.assertTrue(all(self.G.TEMPLATE_GROUP.get(n) == "Bodas" for n in shown))
        GRL._tpl_group(v, "Bodas")                        # otra vez: todas
        self.assertFalse(any(v.templates.item(i).isHidden() for i in range(v.templates.count())))

    def test_page_notes_and_duration(self):
        v, GRL = self.v, self.GRL
        GRL._set_dur(v, 6)
        self.assertEqual(GRL._page(v)["dur"], 6.0)
        self.assertIn("6 s", v.gl_dur.text())
        n = len(v.d["pages"])
        v.page_op("add")
        self.assertEqual(len(v.d["pages"]), n + 1)
        self.assertEqual(v.gl_pages.text(), f"Páginas {v.d['page'] + 1} / {n + 1}")
        v.goto_page(0)

    def test_menus(self):
        v, GRL = self.v, self.GRL
        m = QMenu()
        texts = [a.text() for a in GRL.fill_photo_menu(v, m)]
        for want in ("Archivo", "Edición", "Objeto", "Texto", "Ver", "Redimensionar", "Páginas", "Exportar…  (Ctrl+E)"):
            self.assertIn(want, texts)
        arch = next(a.menu() for a in m.actions() if a.text() == "Archivo")
        self.assertIn("Llevar a una prenda…", [a.text() for a in arch.actions()])
        w = QMenu()
        texts = [a.text() for a in GRL.fill_window_menu(v, w)]
        self.assertIn("Propiedades y capas", texts)
        self.assertIn("Estilos", texts)
        GRL.toggle_right(v, True, remember=False)
        self.assertTrue(v.gl_right.isVisible())
        GRL.toggle_right(v, False, remember=False)


if __name__ == "__main__":
    unittest.main()
