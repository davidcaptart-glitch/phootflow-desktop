"""STUDIO S6: encuesta, varias fotos a la vez (survey.py)."""
import os
import shutil
import sys
import tempfile
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Rejilla(unittest.TestCase):
    def test_grid(self):
        import survey as SV
        self.assertEqual(SV.grid(0, 800, 600), (0, 0))
        self.assertEqual(SV.grid(2, 1600, 600, 1.5), (2, 1))           # ancho: una al lado de otra
        self.assertEqual(SV.grid(2, 600, 1600, 1.5), (1, 2))           # alto: una encima de otra
        self.assertEqual(SV.grid(4, 1200, 800, 1.5), (2, 2))
        cells = SV.cells(3, 1200, 800, 1.5)
        self.assertEqual(len(cells), 3)
        for x, y, w, h in cells:
            self.assertTrue(x >= 0 and y >= 0 and x + w <= 1200 + 1e-6 and y + h <= 800 + 1e-6)
        xs = sorted(c[0] for c in cells)
        self.assertEqual(len(set(round(x) for x in xs)), 3)            # sin solaparse


class Ventana(unittest.TestCase):
    def test_encuesta(self):
        import cv2

        import tests._qt_env  # noqa: F401
        from PySide6.QtCore import QPointF
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import studio
        tmp = tempfile.mkdtemp()
        try:
            photos = os.path.join(tmp, "fotos")
            os.makedirs(photos)
            for n, c in (("a", 60), ("b", 120), ("c", 200)):
                cv2.imwrite(os.path.join(photos, n + ".png"), np.full((60, 90, 3), c, np.uint8))
            v = studio.StudioView(os.path.join(tmp, "cfg"))
            v.resize(1200, 800)
            v.open_folder(photos)
            app.processEvents()
            v.film.clearSelection()
            v.film.item(0).setSelected(True)
            self.assertFalse(v.set_survey(True))                      # una sola: no
            v.film.item(1).setSelected(True)
            v.film.item(2).setSelected(True)
            self.assertTrue(v.set_survey(True))
            self.assertTrue(v.survey_on())
            self.assertEqual(len(v.survey.keys), 3)
            t0 = time.time()
            while time.time() - t0 < 20 and any(v.survey.images.get(k) is None or v.survey.images[k].width() < 80
                                                for k in v.survey.keys):
                app.processEvents()
                time.sleep(0.02)
            self.assertTrue(all(v.survey.images[k].width() >= 80 for k in v.survey.keys))
            second = v.survey.keys[1]
            v.survey.active = second
            v.set_rating(4)
            v.set_flag(1)
            ratings = [(v.items[k].settings or {}).get("rating", 0) for k in v.survey.keys]
            self.assertEqual(ratings, [0, 4, 0])                       # solo la activa
            self.assertEqual(v.survey.meta[second], (4, 1))
            v.survey.remove(v.survey.keys[0])
            self.assertEqual(len(v.survey.keys), 2)
            v.survey.resize(1000, 600)
            r = v.survey.rects()[0]
            self.assertEqual(v.survey.key_at(QPointF(r.center().x(), r.center().y()))[0], v.survey.keys[0])
            v._survey_open(second)
            self.assertFalse(v.survey_on())
            self.assertIs(v.cur, v.items[second])
            v.film.selectAll()                                         # encuesta, y luego una carpeta con una sola foto
            v.set_survey(True)
            v.set_survey(False)
            one = os.path.join(tmp, "una")
            os.makedirs(one)
            cv2.imwrite(os.path.join(one, "z.png"), np.full((60, 90, 3), 90, np.uint8))
            v.open_folder(one)
            app.processEvents()
            v.film.setCurrentRow(0)
            v.set_rating(3)                                            # daba error: miraba las fotos de la carpeta de antes
            self.assertEqual(v.items[0].settings["rating"], 3)
            from studio_actions import ViewHost
            v._proxy.clear()                                           # aún sin cargar: una orden de la IA la espera
            self.assertIs(ViewHost(v).settings(v.cur), v.cur.settings)
            v.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
