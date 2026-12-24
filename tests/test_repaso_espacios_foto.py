"""Repaso como usuario nuevo de los espacios de foto (PORTRAIT, CELEBRATION, NIGHTLIFE, SPORTS y PRODUCT): lo arreglado."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton  # noqa: E402


def session(root, n, name="sesion"):
    """Carpeta de fotos sintéticas ya analizada por Events."""
    import cv2
    folder = os.path.join(root, name)
    work = os.path.join(folder, "Editadas", ".phootflow")
    os.makedirs(work)
    data = cv2.imencode(".jpg", np.full((60, 90, 3), 120, np.uint8))[1].tobytes()
    rows = {}
    for i in range(n):
        nm = f"DSC{i:05d}.jpg"
        for p in (os.path.join(folder, nm), os.path.join(work, nm + ".thumb.jpg")):
            with open(p, "wb") as f:
                f.write(data)
        rows[nm] = {"data": {"when": f"2026-11-14T{18 + i // 3600:02d}:{i // 60 % 60:02d}:{i % 60:02d}", "sharp": 0.05,
                             "eyes_open": 1.0, "dhash": (i + 1) * 0x9E3779B97F4A7C15 % 2 ** 62, "faces": 1, "meta": {}}}
    with open(os.path.join(work, "analisis.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    return folder


def button(root, text):
    return next(b for b in root.findChildren(QPushButton) if b.text().strip() == text)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.qs = QSettings(os.path.join(self.d, "s.ini"), QSettings.IniFormat)

    def keep(self, w):
        self.addCleanup(w.deleteLater)
        return w


class PortraitTest(Base):
    def view(self):
        import portrait.view as V
        v = self.keep(V.PortraitView(os.path.join(self.d, "cfg"), settings=self.qs))
        v._info = v._warn = lambda t: self.said.append(t)
        v._confirm = lambda t: True
        self.said = []
        return v

    def test_link_button(self):
        """«Enlazar una carpeta…» daba un error: el botón pasaba su «pulsado» como si fuera la carpeta."""
        v = self.view()
        v.create_project("Ana")
        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value=session(self.d, 3)):
            button(v, "Enlazar una carpeta…").click()
        self.assertEqual(len(v.doc["sessions"]), 1)
        self.assertEqual(self.said, [])

    def test_undo_stays_in_its_session(self):
        """Ctrl+Z no toca las fotos de la sesión que había abierta antes, y volver a la página no lo olvida."""
        import ratings as RT
        import portrait.model as RM
        v = self.view()
        a = session(self.d, 4, "a")
        v.create_project("Una")
        RM.link_session(v.doc, a)
        v._set_doc(v.doc)
        v.frame.go("selection")
        v.apply_marks(None, rating=4)
        photo = os.path.join(a, "DSC00000.jpg")
        self.assertEqual(RT.read(photo)["rating"], 4)
        v.frame.go("photos")
        v.frame.go("selection")
        self.assertTrue(v.b_undo.isEnabled())
        v.create_project("Otra")
        RM.link_session(v.doc, session(self.d, 2, "b"))
        v._refresh_stats()
        v.frame.go("selection")
        self.assertFalse(v.b_undo.isEnabled())
        v.undo()
        self.assertEqual(RT.read(photo)["rating"], 4)

    def test_buttons_without_choice(self):
        """Sin nada elegido los botones están en gris y dicen por qué; antes se pulsaban y no pasaba nada."""
        v = self.view()
        self.assertFalse(button(v, "Usar en esta sesión").isEnabled())
        v.create_project("Ana")
        for text in ("Leer expresiones", "⚑ Elegida", "Aplicar el retoque", "Leer la luz", "Revisar las fotos", "Ver carpeta"):
            b = button(v, text)
            self.assertFalse(b.isEnabled(), text)
            self.assertTrue(b.toolTip(), text)
        v.link_folder(session(self.d, 3))
        v.frame.go("selection")
        for text in ("Leer expresiones", "⚑ Elegida", "Ver carpeta"):
            self.assertTrue(button(v, text).isEnabled(), text)
        v.apply_marks(None, flag=1)
        v.frame.go("retouch")
        self.assertTrue(button(v, "Aplicar el retoque").isEnabled())

    def test_many_chosen_photos(self):
        """Volver a «Selección» con todo elegido tardaba un minuto con 2000 fotos (una miniatura y un detalle por foto)."""
        v = self.view()
        v.create_project("Ana")
        v.link_folder(session(self.d, 300))
        v.frame.go("selection")
        v.s_grid.selectAll()
        asked = []
        with mock.patch.object(v, "_sel_detail", side_effect=lambda: asked.append(1)):
            v._sel_fill()
        self.assertEqual(len(v.s_grid.selectedItems()), 300)
        self.assertLessEqual(len(asked), 2)


if __name__ == "__main__":
    unittest.main()
