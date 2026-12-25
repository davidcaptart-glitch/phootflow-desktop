"""«Equipo de la temporada»: una serie de carteles, uno por equipo. Sin fotos reales ni nombres."""
import os
import tempfile
import unittest

import numpy as np

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import team_series as TS


def _cut(path, n=6, w=900, h=520):
    from PIL import Image
    a = np.zeros((h, w, 4), np.uint8)
    for k in range(n):
        a[40:500, 30 + k * (w - 60) // n:30 + k * (w - 60) // n + 80] = (200, 160, 40, 255)
    Image.fromarray(a, "RGBA").save(path)
    return path


class TestTeamSeries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_words(self):
        self.assertEqual(TS.split_word("Benjamín"), "BENJAMÍN")
        self.assertEqual(TS.split_word("Infantil femenino"), "INFANTIL\nFEMENINO")
        self.assertEqual(TS.safe_name('Sénior A: "1"'), "Sénior A 1")

    def test_series(self):
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        s = TS.new()
        a = TS.add_team(s, _cut(os.path.join(cfg, "a.png"), 6), "", "DSC0001.ARW")
        b = TS.add_team(s, _cut(os.path.join(cfg, "b.png"), 12, 1400), "Infantil femenino")
        self.assertEqual(TS.label(s, a), "EQUIPO 1")                  # sin categoría: nunca se adivina
        TS.update_all(s, cfg)
        da, db = G.load(a["design"]), G.load(b["design"])
        role = lambda d, r: next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == r)
        self.assertEqual(role(da, "year")["text"], "26/27")
        for d in (da, db):                                            # la palabra llena el ancho sin salirse
            w = role(d, "word")
            self.assertGreater(w["w"], d["w"] * 0.9)
            self.assertLessEqual(w["x"] + w["w"], d["w"] + 1)
        self.assertEqual(role(db, "word")["text"], "INFANTIL\nFEMENINO")
        fa, fb = (role(d, "team")["y"] + role(d, "team")["h"] for d in (da, db))
        self.assertAlmostEqual(fa, fb, delta=2)                       # el mismo suelo en toda la serie
        # retocar uno suelto: lo añadido a mano se queda al cambiar lo común
        extra = G.text_el(da, "Gracias", "body")
        extra["champ"] = None
        da["elements"].append(extra)
        G.save(da, G.designs_dir(cfg))
        s["season"] = "27/28"
        TS.update_all(s, cfg)
        da = G.load(a["design"])
        self.assertEqual(role(da, "year")["text"], "27/28")
        self.assertTrue(any(e.get("text") == "Gracias" for e in da["elements"]))
        out = TS.export_all(s, cfg, os.path.join(cfg, "salida"))
        self.assertEqual([os.path.basename(p) for p in out], ["EQUIPO 1.jpg", "Infantil femenino.jpg"])

    def test_dialog(self):
        from team_series_ui import SeriesDialog
        cfg = tempfile.mkdtemp()
        s = TS.new()
        TS.add_team(s, _cut(os.path.join(cfg, "a.png")), "Benjamín")
        opened = []
        dlg = SeriesDialog(None, cfg, s, open_design=opened.append)
        self.assertEqual(dlg.table.rowCount(), 1)
        dlg.season.setText("27/28")
        dlg.update_all()
        self.assertEqual(s["season"], "27/28")
        self.assertTrue(os.path.exists(s["items"][0]["design"]))
        dlg.retouch(s["items"][0])
        self.assertEqual(opened, [s["items"][0]["design"]])


if __name__ == "__main__":
    unittest.main()
