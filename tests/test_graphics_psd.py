"""Abrir PSD en GRAPHICS (D-431), con archivos sintéticos. Se mide el diseño pintado contra la imagen acoplada."""
import os
import tempfile
import unittest

import numpy as np

import tests._qt_env  # noqa: F401
import edits_psd as EP
import graphics_engine as G
import graphics_psd as GP
import tests.psd_factory as F
from interchange.safe import UnsafeFile
from psd_tools import PSDImage
from psd_tools.constants import BlendMode, Tag


class Graphics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.qa = QApplication.instance() or QApplication([])

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def load(self, p):
        path = F.save(p, os.path.join(self.d, "Cartel.psd"))
        self.doc, self.rep = GP.import_psd(path, self.d)
        self.E = {e["name"]: e for e in self.doc["elements"]}
        self.r = {(e.kind, e.what): e for e in self.rep.entries()}
        out = os.path.join(self.d, "x.png")
        G.export_raster(self.doc, out, G.ImageCache(), F.W / self.doc["w"])
        from PIL import Image
        mine = np.asarray(Image.open(out).convert("RGBA"), np.float32)
        ref = np.asarray(PSDImage.open(path).composite(force=True).convert("RGBA"), np.float32)
        a, b = (x[..., :3] * x[..., 3:] / 255 + 255 - x[..., 3:] for x in (mine, ref))
        return float(np.abs(a - b).mean())

    def test_layers_become_elements(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.layer(p, F.disc(160, 120, (250, 60, 40)), "Círculo", 40, 30, opacity=180)
        g = p.create_group(name="Grupo")
        m = np.zeros((100, 60), np.uint8)
        m[:, :40] = 255
        F.layer(p, F.disc(140, 140, (40, 200, 90)), "Con máscara", 220, 60, parent=g, mask=(m, 240, 80))
        F.layer(p, F.disc(100, 100, (40, 20, 190)), "Otra", 330, 60, parent=g)
        F.layer(p, F.disc(60, 60, (0, 0, 0)), "Oculta", 10, 200, visible=False)
        F.text(p, "Hola a todos", 40, 230, 44, color=(255, 240, 0))
        self.assertLess(self.load(p), 1.5)
        E = self.E
        self.assertEqual([e["name"] for e in self.doc["elements"]],
                         ["Fondo", "Círculo", "Con máscara", "Otra", "Oculta", EP.MERGED, "Hola a todos"])
        self.assertAlmostEqual(E["Círculo"]["opacity"], 180 / 255, places=2)
        self.assertEqual(E["Con máscara"]["group"], E["Otra"]["group"])
        self.assertTrue(E["Oculta"]["hidden"] and E[EP.MERGED]["hidden"] and E["Fondo"]["locked"])
        self.assertEqual((E["Hola a todos"]["type"], E["Hola a todos"]["font"]), ("text", "Arial"))
        self.assertTrue(all(os.path.exists(e["path"]) for e in self.doc["elements"] if e["type"] == "image"))
        self.assertIn(("changed", "Máscaras, recortes y sombras"), self.r)

    def test_blends_are_merged_and_told(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.layer(p, F.disc(160, 120, (250, 60, 40)), "Multiplica", 40, 30, blend=BlendMode.MULTIPLY)
        F.adjust(p, Tag.LEVELS, F.levels(20, 230, 1.2), "Niveles")
        F.layer(p, F.disc(160, 120, (50, 60, 240)), "Suelta", 200, 130)
        self.assertLess(self.load(p), 1.0)
        self.assertEqual([e["name"] for e in self.doc["elements"]], ["Fondo y capas unidas", "Suelta", EP.MERGED])
        e = self.r["changed", "Capas con fusiones o ajustes, y las de debajo"]
        self.assertEqual(e.where, ["Multiplica", "Niveles"])

    def test_transparent_group_opacity_and_multiline(self):
        p = F.new()
        g = p.create_group(name="Medio", opacity=128)
        F.layer(p, F.disc(140, 140, (40, 200, 90)), "Uno", 100, 60, parent=g)
        F.layer(p, F.disc(140, 140, (240, 20, 90)), "Dos", 160, 90, parent=g)
        F.text(p, "Sant Andreu\nCategoría juvenil", 30, 210, 30, color=(0, 0, 0))
        self.assertLess(self.load(p), 4.5)                       # letra negra sobre blanco: Pillow redondea cada avance
        self.assertEqual(self.doc["bg"], "#FFFFFF00")
        self.assertEqual((self.E["Medio"]["type"], round(self.E["Medio"]["opacity"], 1)), ("image", 0.5))
        self.assertEqual(self.E["Sant Andreu"]["type"], "text")

    def test_print_size_in_mm(self):
        from interchange.psd_write import PsdWriter
        w = PsdWriter(F.W, F.H, 150)
        w.image(F.scene(), "Fondo")
        w.image(F.disc(100, 100, (9, 9, 200)), "Disco", 50, 40)
        path = w.save(os.path.join(self.d, "i.psd"), F.scene())
        d, _ = GP.import_psd(path, self.d)
        self.assertEqual((d["unit"], d["w"], d["h"]), ("mm", F.W * 2, F.H * 2))
        self.assertEqual([d["elements"][1][k] for k in "xywh"], [100, 80, 200, 200])

    def test_window(self):
        import time
        from unittest import mock
        import edits_psd_ui as EPU
        import graphics
        from actions import bind as AB
        v = graphics.GraphicsView(self.d)
        self.addCleanup(v.shutdown)
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.text(p, "Hola", 200, 200, 40)
        path = F.save(p, os.path.join(self.d, "Cartel.psd"))
        reps, warns = [], []

        def wait():
            end = time.time() + 30
            while getattr(v, "_psd_task", None) is not None and time.time() < end:
                self.qa.processEvents()
                time.sleep(0.01)
        with mock.patch.object(EPU, "_report", lambda _, r: reps.append(r)), \
                mock.patch.object(EPU, "_warn", lambda _, t, m: warns.append(m)), \
                mock.patch.object(EPU, "_ask_open", lambda *a: path):
            self.assertTrue(AB.run("graphics.file.open_psd"))
            wait()
            self.assertEqual((v.d["name"], len(reps), warns), ("Cartel", 1, []))
            self.assertTrue(os.path.exists(os.path.join(v.ddir, v.d["id"] + ".json")))
            was = v.d["id"]
            v.place_photo(path)                                  # soltarlo en el lienzo: otro diseño
            self.qa.processEvents()
            wait()
            self.assertNotEqual(v.d["id"], was)
            bad = os.path.join(self.d, "malo.psd")
            with open(bad, "wb") as f:
                f.write(b"nada")
            EPU.open_in_graphics(v, bad)
            wait()
            self.assertIn("malo.psd", warns[0])

    def test_errors_and_cancel_leave_nothing(self):
        bad = os.path.join(self.d, "malo.psd")
        with open(bad, "wb") as f:
            f.write(b"nada")
        with self.assertRaises(UnsafeFile):
            GP.import_psd(bad, self.d)
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.layer(p, F.disc(60, 60, (0, 0, 0)), "Uno")
        path = F.save(p, os.path.join(self.d, "b.psd"))
        with self.assertRaises(GP.Cancelled):
            GP.import_psd(path, self.d, None, lambda: os.path.isdir(os.path.join(self.d, "psd")))
        self.assertEqual(os.listdir(os.path.join(self.d, "psd")), [])


if __name__ == "__main__":
    unittest.main()
