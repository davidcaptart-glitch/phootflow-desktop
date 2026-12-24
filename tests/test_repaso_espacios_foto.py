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
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton, QToolButton  # noqa: E402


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


class CelebrationTest(Base):
    def view(self):
        import celebration.view as V
        with mock.patch.object(V, "QSettings", lambda *a: self.qs):
            v = self.keep(V.CelebrationView(os.path.join(self.d, "cfg")))
        self.said = []
        v._info = lambda t: self.said.append(t)
        return v

    def test_tables_say_what_is_missing(self):
        """Editar, quitar y mover en gris sin una fila elegida; en la cronología, por qué no se mueve lo que tiene hora."""
        import celebration.model as CM
        v = self.view()
        doc = CM.new_project("Boda", "boda", "2026-11-14")
        a = CM.add(doc, "moments", name="Ceremonia", start="12:00")
        CM.add(doc, "moments", name="Cena", start="21:00")
        v._set_doc(doc)
        v.frame.go("timeline")
        t = v.tables["moments"][0]
        up, down = (b for b in t.findChildren(QToolButton) if b.toolTip().startswith("Elige antes una fila que no"))
        self.assertFalse(t.b_edit.isEnabled())
        self.assertFalse(button(v, "Marcar hecho").isEnabled())
        t.t.selectRow(0)
        self.assertTrue(t.b_edit.isEnabled())
        self.assertFalse(up.isEnabled())
        self.assertTrue(down.isEnabled())
        down.click()
        self.assertEqual([m["id"] for m in v.doc["moments"]][0], a["id"])
        self.assertIn("cambia su hora", self.said[-1])

    def test_photos_open_thumbs_when_seen(self):
        """La página de fotos abría 600 miniaturas de golpe (4 s) y no enseñaba más; ahora, todas y al verse."""
        import celebration.model as CM
        import portrait.thumbs as TH
        v = self.view()
        doc = CM.new_project("Boda", "boda", "2026-11-14")
        CM.link_source(doc, session(self.d, 700))
        v._set_doc(doc)
        opened = []
        real = TH.Thumbs.icon
        with mock.patch.object(TH.Thumbs, "icon", lambda s, r: (opened.append(r["key"]), real(s, r))[1]):
            v.frame.go("photos")
        self.assertEqual(v.photos.grid.count(), 700)
        self.assertLess(len(set(opened)), 100)


class NightlifeTest(Base):
    def test_fits_and_says_what_is_missing(self):
        """Descarte hacía crecer la ventana hasta 1100 px de alto; los botones sin nada elegido, en gris."""
        import nightlife.model as NM
        import nightlife.view as V
        with mock.patch.object(V, "QSettings", lambda *a: self.qs):
            v = self.keep(V.NightlifeView(os.path.join(self.d, "cfg")))
        doc = NM.new_event("Neón", "club", "2026-11-14")
        NM.add_artist(doc, "Vera Lux", "dj", "18:00", "20:00")
        NM.link_session(doc, session(self.d, 12))
        v._set_doc(doc)
        self.assertLess(v.minimumSizeHint().height(), 620)
        quit_ = next(b for b in v.findChildren(QPushButton) if b.toolTip() == "Elige antes un artista de la tabla")
        self.assertFalse(quit_.isEnabled())
        v.t_art.selectRow(0)
        self.assertTrue(quit_.isEnabled())
        self.assertTrue(button(v, "Ver carpeta").isEnabled())          # una sola sesión: no hace falta elegirla
        button(v, "Galería y entrega").click()
        self.assertEqual(v.frame.current(), "gallery")


if __name__ == "__main__":
    unittest.main()
