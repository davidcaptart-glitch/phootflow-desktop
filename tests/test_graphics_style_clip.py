"""Copiar y pegar el estilo (D-432, pieza 1), con la vista real: un paso de Ctrl+Z, guardar y abrir, y exportar
igual que se ve."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import graphics
import graphics_engine as G
import graphics_style_clip as GSC

APP = QApplication.instance() or QApplication([])


def _design():
    d = G.ensure_pages(G.new_design(1080, 1080, name="Estilos"))
    a = G.text_el(d, "TÍTULO", "title", font="Impact", color="#F50D8A", outline="#05070F", outline_w=6.0,
                  tfx={"kind": "shadow"}, name="el título")
    b = G.text_el(d, "fecha", "body", y=800.0, name="la fecha")
    c = G.shape_el(d, "rect", fill="#1F7A4C", name="la caja")
    d["elements"] += [a, b, c]
    G.sync_page(d)
    return d


def _pixels(d, path):
    """Lo exportado (el mismo pintor que el lienzo) en bytes."""
    from PIL import Image
    G.export_raster(d, path, G.ImageCache(), 0.25)
    return Image.open(path).convert("RGB").tobytes()


def _el(d, name):
    return next(e for e in d["elements"] if e.get("name") == name)


class TestStyleClip(unittest.TestCase):
    def test_engine(self):
        d = _design()
        clip = GSC.copy_style(_el(d, "el título"))
        self.assertNotIn("text", clip["style"])
        self.assertNotIn("x", clip["style"])
        fecha = _el(d, "la fecha")
        x0 = fecha["x"]
        self.assertIn("font", GSC.paste_style(clip, fecha))
        self.assertEqual((fecha["font"], fecha["color"], fecha["text"], fecha["x"]), ("Impact", "#F50D8A", "fecha", x0))
        caja = _el(d, "la caja")
        GSC.paste_style(clip, caja)
        self.assertEqual(caja["fill"], "#F50D8A")                             # el color del texto = relleno
        self.assertNotIn("font", caja)
        caja["locked"] = True
        self.assertEqual(GSC.paste_style(GSC.copy_style(fecha), caja), [])    # bloqueado: no se toca

    def test_view_undo_save_export(self):
        cfg = tempfile.mkdtemp()
        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        v.load_design(_design())
        h = v.action_handlers()
        pick = lambda name: [it.setSelected(it.el.get("name") == name) for it in v.canvas.sc.items()
                             if hasattr(it, "el")]
        pick("el título")
        self.assertTrue(h["graphics.edit.copy_style"]())
        pick("la fecha")
        n = len(v.undo_st)
        self.assertEqual(h["graphics.edit.paste_style"](), 1)
        self.assertEqual(len(v.undo_st), n + 1)                               # un paso
        self.assertEqual(_el(v.d, "la fecha")["font"], "Impact")
        v.save_now()
        back = G.load(v.doc_path())
        self.assertEqual(_el(back, "la fecha")["outline_w"], 6.0)              # guardado
        after = _pixels(v.d, os.path.join(cfg, "despues.png"))
        G.export_image_pdf(v.d, os.path.join(cfg, "despues.pdf"), G.ImageCache(), 0.25, cmyk=True)
        self.assertTrue(os.path.getsize(os.path.join(cfg, "despues.pdf")) > 0)
        v.undo()
        self.assertEqual(_el(v.d, "la fecha")["font"], "Segoe UI")
        self.assertNotEqual(after, _pixels(v.d, os.path.join(cfg, "antes.png")))   # lo exportado lo lleva


if __name__ == "__main__":
    unittest.main()
