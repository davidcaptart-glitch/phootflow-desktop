"""Versiones dentro del mismo diseño con la vista real de GRAPHICS (D-433, pieza 3): crear en un paso, la tira,
editar una versión (contenido común, sitio propio, «Solo en esta»), un solo deshacer, guardar y reabrir, «Ponerla
al día» y exportar todas. Diseños inventados."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402

APP = tests._qt_env.app()

import graphics  # noqa: E402
import graphics_engine as G  # noqa: E402
import graphics_versions as GV  # noqa: E402
import graphics_versions_ui as GVU  # noqa: E402
from tests.test_graphics_versions import _el, _poster  # noqa: E402


class VersionsViewTest(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.v = graphics.GraphicsView(self.cfg)
        self.addCleanup(self.v.shutdown)
        self.v.load_design(_poster())

    def test_create_edit_undo_save(self):
        v = self.v
        dlg = GVU.CreateDialog(v)
        self.assertEqual([n for n, s in dlg.chosen.items() if s["on"]], ["Historia", "Cuadrado", "Vertical 4:5", "A3"])
        self.assertEqual(dlg.b_create.text(), "Crear 4 versiones")
        dlg.big("Cuadrado")
        self.assertEqual(dlg.same.text(), "Nada más ha cambiado: lo he comparado con tu diseño.")
        dlg.stack.setCurrentIndex(0)
        n_undo = len(v.undo_st)
        dlg.create()
        self.assertEqual(len(v.d["versions"]), 4)
        self.assertEqual(len(v.undo_st), n_undo + 1)                              # un solo paso
        v.version_strip.refresh()
        self.assertFalse(v.version_strip.isHidden())
        self.assertEqual(v.version_strip.chips.count(), 5)
        story = v.d["versions"][0]["id"]
        GVU.switch(v, story)
        self.assertEqual((v.d["w"], v.d["h"]), (1080, 1920))
        it = next(i for i in v.items.values() if i.el.get("name") == "la persona")
        it.el["x"] = 21                                                           # sitio: de la historia
        _el(v.d, "el fondo")["fill"] = "#1F7A4C"                                  # color: de todas
        v.commit()
        v.save_now()
        with open(v.doc_path(), encoding="utf-8") as f:
            disk = json.load(f)
        self.assertEqual((disk["w"], disk["h"]), (1000, 1400))                    # en el disco, la principal
        self.assertNotIn("version_active", disk)
        self.assertEqual(_el(GV.view(disk, story), "la persona")["x"], 21)
        self.assertEqual(_el(GV.view(disk, disk["versions"][1]["id"]), "el fondo")["fill"], "#1F7A4C")
        v.undo()                                                                  # deshace el cambio
        self.assertNotEqual(_el(v.d, "la persona")["x"], 21)
        v.undo()                                                                  # y vuelve a la principal
        self.assertIs(GV.active(v.d), GV.MAIN)
        v.load_design(G.load(v.doc_path()))                                       # reabrir: en la principal
        self.assertIs(GV.active(v.d), GV.MAIN)
        self.assertEqual(len(v.d["versions"]), 4)

    def test_own_text_and_behind(self):
        v = self.v
        GVU.create_versions(v, [("Historia", 1080, 1920, "auto"), ("Cuadrado", 1080, 1080, "auto")])
        story, square = (x["id"] for x in v.d["versions"])
        GVU.switch(v, story)
        title = next(i for i in v.items.values() if i.el.get("name") == "el título")
        v.canvas.sc.clearSelection()
        title.setSelected(True)
        v.version_strip._sync_own()
        self.assertIn("El texto es de todas", v.version_strip.own_note.text())
        v.version_strip.c_own.setChecked(True)                                    # «Solo en esta»
        _el(v.d, "el título")["text"] = "TORNEO"
        v.commit()
        GVU.switch(v, GV.MAIN)
        self.assertEqual(_el(v.d, "el título")["text"], "TORNEO DE INVIERNO")
        self.assertEqual(GV.own_texts(v.d, story), [_el(v.d, "el título")["id"]])
        sponsor = G.base_el("image", 820, 1270, 140, 90, name="el patrocinador")
        v.d["elements"].append(sponsor)
        v.commit()
        self.assertEqual([x["id"] for x in GV.behind(v.d)], [story, square])
        dlg = GVU.BehindDialog(v, square)
        dlg.update_it()
        self.assertEqual(GV.active(v.d), square)
        self.assertEqual(GV.status(v.d, square)["state"], "ok")
        self.assertEqual(GV.status(v.d, story)["state"], "behind")
        v.undo()
        v.undo()
        self.assertEqual(GV.status(v.d, square)["state"], "behind")               # «Se deshace con Ctrl+Z»

    def test_export_all(self):
        v = self.v
        GVU.create_versions(v, [("Historia", 1080, 1920, "auto"), ("Cuadrado", 1080, 1080, "auto")])
        out = tempfile.mkdtemp()
        files = GVU.export_all(v, out, "PNG", ask=False)
        self.assertEqual(sorted(os.path.basename(f) for f in files),
                         ["Torneo de invierno - Cuadrado.png", "Torneo de invierno - Historia.png",
                          "Torneo de invierno - Principal.png"])
        from PIL import Image
        with Image.open(os.path.join(out, "Torneo de invierno - Historia.png")) as im:
            self.assertEqual(im.size, (1080, 1920))                               # cada una a su medida
        again = GVU.export_all(v, out, "PDF para imprenta (CMYK)", ask=False)
        self.assertEqual(len(again), 3)
        self.assertTrue(all(os.path.getsize(f) > 0 for f in again))


if __name__ == "__main__":
    unittest.main()
