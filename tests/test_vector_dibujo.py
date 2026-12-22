"""VECTOR: barra «Dibujo» (vector_dibujo: reparto aprobado de herramientas y acciones, estilo con theme.py) y lo
activo en verde en la zona de trabajo de Vector."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import theme as T  # noqa: E402
import vector_canvas as VC  # noqa: E402
import vector_dibujo as VD  # noqa: E402
from actions import registry as R  # noqa: E402


class Dibujo(unittest.TestCase):
    def test_approved_split(self):
        self.assertEqual([n for _g, n, _i in VD.GROUPS], ["Dibujar", "Formas", "Nodos", "Texto", "Color", "Combinar"])
        self.assertEqual(VD.tools("draw"), ["pen", "pencil", "brush", "paint", "erase"])
        self.assertEqual(VD.tools("shapes"), ["rect", "ellipse", "polygon", "line", "builder", "artboard",
                                              "perspective"])
        self.assertEqual(VD.tools("nodes"), ["direct", "width"])
        self.assertEqual(VD.tools("text"), ["text"])
        self.assertEqual(VD.tools("color"), ["eyedropper", "gradient", "fill"])
        self.assertEqual(VD.tools("combine"), [])
        for g in VD.KEYS:                                   # Selección, Mano y Zoom, siempre primero
            self.assertEqual(VD.items(g)[:3], [("tool", "select"), ("tool", "hand"), ("tool", "zoom")])
        self.assertIsNone(VD.group_of("select"))
        self.assertIsNone(VD.group_of("zoom"))
        self.assertEqual(VD.group_of("artboard"), "shapes")
        self.assertEqual(VD.group_of("perspective"), "shapes")
        # todas las herramientas del lienzo tienen sitio
        for t in VC.TOOLS:
            self.assertTrue(t in VD.ALWAYS or VD.group_of(t), t)
        self.assertEqual(VD.group_of("fill"), "color")

    def test_items_exist(self):
        R.load_builtin()
        for aid in VD.action_ids():
            self.assertIsNotNone(R.get(aid), aid)
        for g in VD.KEYS:
            for it in VD.items(g):
                if it[0] == "tool":
                    self.assertIn(it[1], VC.TOOLS)
        VD.register_icons()
        import icons as I
        for k in VD.ICONS:
            self.assertFalse(I.pixmap(k, 22, T.TEXT).isNull())

    def test_style_uses_theme(self):
        q = VD.qss()
        self.assertEqual(VD.GREEN.lower(), "#4cc38a")
        self.assertIn(f"QFrame#vxCtx {{ background: {T.SURFACE}", q)
        self.assertIn(f"QFrame#vxSeg {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 10px", q)
        self.assertIn(f"background: {VD.GREEN}; color: {T.BORDER}; font-weight: 700", q)
        self.assertNotIn(T.ACCENT, q)

    def test_active_is_green_in_vector(self):
        import inspect
        import vector_studio as VST
        self.assertEqual(VC.ACTIVE, T.OK)
        self.assertNotIn("245, 13, 138", VST.QSS)            # selección de capas y listas, en verde
        src = inspect.getsource(VC)
        # el magenta solo queda en las guías y líneas discontinuas del lienzo
        self.assertEqual(src.count("T.ACCENT"), 4)


if __name__ == "__main__":
    unittest.main()
