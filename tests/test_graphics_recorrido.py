"""Recorrido entero de GRAPHICS con la ventana real (cierre de D-432): un diseño con foto y textos, la persona
delante, efectos y onda, versiones en otros tamaños, guardarlo como plantilla propia y hacer otro desde ella, cerrar
y volver a abrir, y exportar todas las versiones en PNG y en PDF CMYK. Todo inventado: ninguna foto real."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import graphics
import graphics_engine as G
import graphics_mytemplates as GT
import graphics_versions as GV
import graphics_versions_ui as GVU
from tests.test_graphics_subject import _design, _el

APP = QApplication.instance() or QApplication([])


class TestGraphicsWalkthrough(unittest.TestCase):
    def test_design_versions_template_reopen_export(self):
        cfg = tempfile.mkdtemp()
        v = graphics.GraphicsView(cfg)
        h = v.action_handlers()
        v.load_design(_design(cfg))

        def pick(*names):
            for it in v.canvas.sc.items():
                if hasattr(it, "el"):
                    it.setSelected(it.el.get("name") in names)

        # 1) el diseño: la persona delante del título, efecto y onda en el texto
        pick("la foto", "el título")
        h["graphics.object.text_behind"]()
        pick("el título")
        h["graphics.textfx.long"]()
        h["graphics.text.wave"]()
        t = _el(v.d, "el título")
        self.assertEqual((t["tfx"]["type"], t["wave"]["waves"]), ("long", 1.5))

        # 2) versiones: historia y cuadrado, en un paso
        n = len(v.undo_st)
        made = GVU.create_versions(v, GVU.FORMATS[:2])
        self.assertEqual(len(made), 2)
        self.assertEqual(len(v.undo_st), n + 1)
        for vv in GV.versions(v.d):                                      # la persona, con su foto en cada una
            dv = GV.view(v.d, vv["id"])
            ph, fr = _el(dv, "la foto"), _el(dv, "la persona, delante")
            self.assertAlmostEqual(fr["x"], ph["x"], places=3)
            self.assertAlmostEqual(fr["w"], ph["w"], places=3)
            self.assertAlmostEqual(fr["y"] + fr["h"], ph["y"] + ph["h"], places=3)
            ti = _el(dv, "el título")                                     # y el título sigue cruzando la foto
            self.assertTrue(ti["x"] < ph["x"] + ph["w"] and ph["x"] < ti["x"] + ti["w"]
                            and ti["y"] < ph["y"] + ph["h"] and ph["y"] < ti["y"] + ti["h"], vv["name"])
            self.assertTrue(0 <= ti["x"] and ti["x"] + ti["w"] <= dv["w"] + 0.5, vv["name"])
        GVU.switch(v, GV.versions(v.d)[0]["id"])                        # editar una versión y volver
        ph, fr = _el(v.d, "la foto"), _el(v.d, "la persona, delante")
        self.assertAlmostEqual(fr["w"], ph["w"], places=3)
        GVU.switch(v, GV.MAIN)
        ph, fr = _el(v.d, "la foto"), _el(v.d, "la persona, delante")
        self.assertAlmostEqual((fr["x"], fr["w"]), (ph["x"], ph["w"]))
        v.save_now()
        path = v.doc_path()

        # 3) plantilla propia y un diseño nuevo desde ella
        tpl = GT.make(v.d, "Cartel de prueba")
        GT.save(cfg, tpl)
        back = GT.get(cfg, tpl["id"])
        self.assertEqual(len(back["design"].get("versions") or []), 2)
        d2 = GT.fill(back, {"title": "OTRO TÍTULO"})
        self.assertEqual(d2["from_template"]["id"], tpl["id"])

        # 4) cerrar y volver a abrir: todo sigue igual y editable
        v.shutdown()
        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        v.load_design(G.load(path))
        self.assertEqual(len(GV.versions(v.d)), 2)
        names = [e.get("name") for e in v.d["elements"]]
        self.assertIn("la persona, delante", names)
        t = _el(v.d, "el título")
        self.assertEqual((t["tfx"]["type"], t["wave"]["amount"], t["text"]), ("long", 35.0, "HOLA"))
        t["text"] = "ADIÓS"
        v.commit()
        v.undo()
        self.assertEqual(_el(v.d, "el título")["text"], "HOLA")

        # 5) exportar todas las versiones: PNG y PDF CMYK, sin pisar nada
        out = tempfile.mkdtemp()
        pngs = GVU.export_all(v, out, "PNG", ask=False)
        pdfs = GVU.export_all(v, out, "PDF para imprenta (CMYK)", ask=False)
        self.assertEqual((len(pngs), len(pdfs)), (3, 3))                 # la principal + 2 versiones
        self.assertEqual(len(set(pngs + pdfs)), 6)
        for p in pngs + pdfs:
            self.assertGreater(os.path.getsize(p), 0)
        from PIL import Image
        sizes = sorted(Image.open(p).size for p in pngs)
        self.assertIn((1080, 1920), sizes)
        self.assertIn((1080, 1080), sizes)


if __name__ == "__main__":
    unittest.main()
