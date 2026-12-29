"""La persona delante (D-432, piezas 2 y 3): texto detrás de la persona y persona que sale del marco, con la vista
real. Foto inventada: fondo liso y una silueta."""
import os
import tempfile
import unittest

import numpy as np

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import graphics
import graphics_engine as G
import graphics_subject as GSB

APP = QApplication.instance() or QApplication([])
PERSON = (30, 60, 200)


def _photo(path):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (800, 1000), (235, 235, 235))
    dr = ImageDraw.Draw(im)
    dr.ellipse((330, 80, 470, 240), fill=PERSON)          # la cabeza, arriba
    dr.rectangle((280, 240, 520, 1000), fill=PERSON)      # el cuerpo
    im.save(path, quality=95)
    return path


def _design(cfg):
    d = G.ensure_pages(G.new_design(1080, 1350, name="Delante"))
    ph = G.base_el("image", 240, 450, 600, 600, path=_photo(os.path.join(cfg, "foto.jpg")), name="la foto",
                   zoom=1.0, fx=0.5, fy=1.0)              # enseña la parte de abajo: la cabeza queda fuera
    ph["as_camera"] = False
    tx = G.text_el(d, "HOLA", "title", x=140.0, y=640.0, w=800.0, color="#F50D8A", name="el título")
    d["elements"] += [ph, tx]
    G.sync_page(d)
    return d


def _el(d, name):
    return next(e for e in d["elements"] if e.get("name") == name)


def _png(d, path):
    from PIL import Image
    G.export_raster(d, path, G.ImageCache(), 0.5)
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


class TestSubjectFront(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.v = graphics.GraphicsView(self.cfg)
        self.addCleanup(self.v.shutdown)
        self.v.load_design(_design(self.cfg))
        self.h = self.v.action_handlers()

    def pick(self, *names):
        for it in self.v.canvas.sc.items():
            if hasattr(it, "el"):
                it.setSelected(it.el.get("name") in names)

    def test_text_behind(self):
        v = self.v
        before = _png(v.d, os.path.join(self.cfg, "a.png"))
        self.pick("la foto", "el título")
        n = len(v.undo_st)
        self.h["graphics.object.text_behind"]()
        self.assertEqual(len(v.undo_st), n + 1)                                  # un paso
        names = [e.get("name") for e in v.d["elements"]]
        self.assertEqual(names, ["la foto", "el título", "la persona, delante"])  # encima del texto
        front = _el(v.d, "la persona, delante")
        self.assertEqual(front["group"], _el(v.d, "la foto")["group"])           # se mueven juntas
        after = _png(v.d, os.path.join(self.cfg, "b.png"))
        # donde el título cruza el cuerpo: antes, magenta; ahora, la persona (el texto, detrás)
        body = before[int(600 * 0.5):int(800 * 0.5), int(460 * 0.5):int(620 * 0.5)]   # el título sobre el cuerpo
        mag = (body[..., 0] > 180) & (body[..., 1] < 90)
        self.assertGreater(mag.sum(), 20)
        now = after[int(600 * 0.5):int(800 * 0.5), int(460 * 0.5):int(620 * 0.5)]
        self.assertLess(np.abs(now[mag] - np.array(PERSON)).max(axis=1).mean(), 40)    # ahora, la persona
        # el texto sigue siendo texto: se cambia y sigue detrás
        _el(v.d, "el título")["text"] = "ADIÓS"
        v.commit()
        # mover la foto: la capa la sigue
        _el(v.d, "la foto")["x"] += 50
        v.commit()
        self.assertAlmostEqual(_el(v.d, "la persona, delante")["x"], _el(v.d, "la foto")["x"])
        v.save_now()
        back = G.load(v.doc_path())
        self.assertEqual(_el(back, "la persona, delante")["front_of"], _el(back, "la foto")["id"])
        G.export_image_pdf(v.d, os.path.join(self.cfg, "c.pdf"), G.ImageCache(), 0.25, cmyk=True)
        self.assertGreater(os.path.getsize(os.path.join(self.cfg, "c.pdf")), 0)
        for _ in range(3):
            v.undo()
        self.assertNotIn("la persona, delante", [e.get("name") for e in v.d["elements"]])

    def test_pop_out_and_remove(self):
        v = self.v
        self.pick("la foto")
        self.h["graphics.object.pop_out"]()
        front = _el(v.d, "la persona, delante")
        photo = _el(v.d, "la foto")
        self.assertLess(front["y"], photo["y"])                                  # sube por encima del marco
        img = _png(v.d, os.path.join(self.cfg, "p.png"))
        cx = int(540 * 0.5)
        above = int((photo["y"] - 40) * 0.5)                                     # justo encima del marco
        self.assertLess(abs(img[above, cx] - np.array(PERSON)).max(), 40)        # la cabeza asoma
        self.assertGreater(img[above, int(260 * 0.5)].min(), 230)               # el fondo de la foto, no
        self.pick("la foto")
        self.assertTrue(self.h["graphics.object.front_remove"]())
        self.assertNotIn("group", _el(v.d, "la foto"))
        self.assertEqual(len(v.d["elements"]), 2)


if __name__ == "__main__":
    unittest.main()


class TestWordPhoto(unittest.TestCase):
    """La palabra con la foto dentro (D-432, pieza 4)."""

    def test_fill_edit_export_out(self):
        cfg = tempfile.mkdtemp()
        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        d = _design(cfg)
        t = _el(d, "el título")
        t.update(y=100.0, size=300.0, size_max=300.0, bold=True, h=360.0)
        v.load_design(d)
        for it in v.canvas.sc.items():
            if hasattr(it, "el"):
                it.setSelected(it.el.get("name") in ("la foto", "el título"))
        n = len(v.undo_st)
        self.assertTrue(v.action_handlers()["graphics.text.photo_fill"]())
        self.assertEqual(len(v.undo_st), n + 1)
        self.assertEqual([e.get("name") for e in v.d["elements"]], ["el título"])   # la foto, dentro
        img = _png(v.d, os.path.join(cfg, "w.png"))
        inside = img[int(150 * 0.5):int(450 * 0.5), :]
        blue = (np.abs(inside - np.array(PERSON)).max(axis=2) < 40).sum()
        self.assertGreater(blue, 50)                                         # las letras llevan la foto
        self.assertEqual((np.abs(inside - np.array((245, 13, 138))).max(axis=2) < 30).sum(), 0)   # no el magenta
        _el(v.d, "el título")["text"] = "ADIÓS"                              # sigue siendo texto
        v.commit()
        v.save_now()
        self.assertIn("photo_fill", _el(G.load(v.doc_path()), "el título"))
        G.export_image_pdf(v.d, os.path.join(cfg, "w.pdf"), G.ImageCache(), 0.25, cmyk=True)
        for it in v.canvas.sc.items():
            if hasattr(it, "el"):
                it.setSelected(True)
        self.assertTrue(v.action_handlers()["graphics.text.photo_out"]())
        self.assertEqual([e.get("name") for e in v.d["elements"]], ["la foto", "el título"])
        self.assertNotIn("photo_fill", _el(v.d, "el título"))


class TestTextEffectsAndWave(unittest.TestCase):
    """Más efectos de texto (sombra larga, tinta, trama de puntos) y el texto en onda (D-432, pieza 5)."""

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.v = graphics.GraphicsView(self.cfg)
        self.addCleanup(self.v.shutdown)
        d = G.ensure_pages(G.new_design(1000, 600, name="Efectos"))
        t = G.text_el(d, "ONDA", "title", x=100.0, y=150.0, w=800.0, color="#F50D8A", name="el título")
        t.update(size=200.0, size_max=200.0, bold=True, h=260.0)
        d["elements"].append(t)
        G.sync_page(d)
        self.v.load_design(d)
        for it in self.v.canvas.sc.items():
            if hasattr(it, "el"):
                it.setSelected(True)
        self.h = self.v.action_handlers()

    def test_effects_wave_save_export_undo(self):
        v = self.v
        plain = _png(v.d, os.path.join(self.cfg, "0.png"))
        seen = []
        for k in ("long", "ink", "dots"):
            self.assertIn("graphics.textfx." + k, self.h)
            self.h["graphics.textfx." + k]()
            self.assertEqual(_el(v.d, "el título")["tfx"]["type"], k)
            img = _png(v.d, os.path.join(self.cfg, k + ".png"))
            self.assertGreater(np.abs(img - plain).sum(), 0)                     # se ve distinto
            seen.append(img)
        self.assertGreater(np.abs(seen[0] - seen[1]).sum(), 0)
        n = len(v.undo_st)
        self.assertEqual(self.h["graphics.text.wave"](), 1)
        self.assertEqual(len(v.undo_st), n + 1)
        t = _el(v.d, "el título")
        self.assertEqual(t["wave"]["waves"], 1.5)
        self.assertEqual(t["text"], "ONDA")                                     # sigue siendo texto
        waved = _png(v.d, os.path.join(self.cfg, "w.png"))
        self.assertGreater(np.abs(waved - seen[-1]).sum(), 0)
        v.save_now()
        back = _el(G.load(v.doc_path()), "el título")
        self.assertEqual((back["tfx"]["type"], back["wave"]["amount"]), ("dots", 35.0))
        G.export_image_pdf(v.d, os.path.join(self.cfg, "w.pdf"), G.ImageCache(), 0.25, cmyk=True)
        self.assertGreater(os.path.getsize(os.path.join(self.cfg, "w.pdf")), 0)
        before = len(v.undo_st)
        v.wave_bars["waves"].setValue(12)                                 # sus barras, en las propiedades del texto
        v.wave_bars["amount"].setValue(60)
        self.assertEqual((v.selected()[0]["wave"]["waves"], v.selected()[0]["wave"]["amount"]), (3.0, 60.0))
        self.assertEqual(len(v.undo_st), before + 1)
        v.undo()
        v.rebuild(select=[t["id"]])
        self.h["graphics.text.wave_off"]()
        self.assertNotIn("wave", _el(v.d, "el título"))
        v.undo()
        self.assertIn("wave", _el(v.d, "el título"))
