"""Guardar PSD y PSB desde EDITS (D-431). Se mide lo que se ve en EDITS contra lo que compone psd-tools con las capas guardadas."""
import os
import unittest

import cv2
import numpy as np

import edits_engine as EE
import edits_psd as EP
import studio_engine as SE
import tests.psd_factory as F
from interchange.psd_read import open_psd
from interchange.safe import UnsafeFile
from interchange.psd_write import PsdWriter
from psd_tools import PSDImage
from tests.test_psd_open import Base


class Save(Base):
    def setUp(self):
        super().setUp()
        self.photo = os.path.join(self.d, "foto.png")
        cv2.imwrite(self.photo, F.scene()[..., ::-1])
        self.doc = EE.new_doc(dict(EE.ORIGINAL))
        self.pics = 0

    def pic(self, arr):
        self.pics += 1
        p = os.path.join(self.d, f"p{self.pics}.png")
        cv2.imwrite(p, cv2.cvtColor(arr, cv2.COLOR_RGBA2BGRA))
        return p

    def img(self, name, size, color, x, y, **kw):
        lay = EE.add_layer(self.doc, "image", path=self.pic(F.disc(size, size, color, soft=3)), width=size / F.W * 100, x=x / F.W,
                           y=y / F.H, anchor="lt")
        lay.update(name=name, **kw)
        self.doc["layers"].remove(lay)
        self.doc["layers"].append(lay)
        return lay

    def save(self, name="x.psd"):
        EE.normalize(self.doc)
        out = os.path.join(self.d, "Edits", name)
        self.rep = EP.export_psd(self.d, self.photo, self.doc, out, 240)
        self.e = {(e.kind, e.what): e for e in self.rep.entries()}
        mine, a = EE.render_final(self.d, self.photo, self.doc)
        if a is not None:
            mine = mine * a[..., None] + (1 - a[..., None])
        mine = np.clip(mine, 0, 1) * 255
        psd = PSDImage.open(out)
        flat = np.asarray(psd.topil().convert("RGB"), np.float32)
        self.assertLess(np.abs(flat - mine).max(), 1.01)                   # la acoplada, lo que se ve
        c = np.asarray(psd.composite(force=True).convert("RGBA"), np.float32)
        theirs = c[..., :3] * c[..., 3:] / 255 + 255 - c[..., 3:]             # sobre blanco
        self.names = {l.name: l for l in psd.descendants()}
        self.psd, self.out = psd, out
        return float(np.abs(theirs - mine).mean())

    def test_images_groups_masks_and_blends(self):
        self.img("Ana ñ", 160, (250, 60, 40), 30, 40, opacity=70, blend="multiply")
        base = self.img("Base", 160, (40, 200, 90), 220, 60, mask={"shapes": [{"type": "rect", "op": "add", "box": [0.5, 0.2, 0.7, 0.6]}],
                                                                  "feather": 0.02})
        self.img("Encima", 150, (240, 240, 40), 260, 60, clip=True, blend="screen")
        g = EE.new_layer("group")
        g.update(name="Equipo", opacity=60)
        for n, x in (("Uno", 100), ("Dos", 160)):
            self.img(n, 120, (90, 40, 200), x, 170, parent=g["id"])
        self.doc["layers"].append(g)
        self.assertLess(self.save(), 0.5)
        self.assertEqual(self.names["Ana ñ"].blend_mode.name, "MULTIPLY")
        self.assertTrue(self.names["Encima"].clipping)
        self.assertTrue(self.names["Base"].has_mask())
        self.assertEqual(self.names["Uno"].parent.name, "Equipo")
        self.assertEqual([l.name for l in self.psd], ["Fondo", "Ana ñ", "Base", "Encima", "Equipo"])
        self.assertAlmostEqual(open_psd(self.out).dpi, 240, places=2)
        self.assertIsNotNone(base)

    def test_text_adjustments_and_retouch_go_as_images_and_it_says_so(self):
        self.img("Ana", 160, (250, 60, 40), 30, 40)
        a = EE.new_layer("adjust", adj="hue_sat", p={"hue": 60, "saturation": 20})
        a.update(opacity=70, mask={"shapes": [{"type": "rect", "op": "add", "box": [0, 0, 0.6, 1]}], "feather": 0.0})
        t = EE.new_layer("text", text="Sant Andreu", size=12, x=0.5, y=0.9, anchor="mb")
        self.doc["layers"] += [a, t]
        self.assertLess(self.save(), 0.6)
        self.assertEqual(self.e["changed", "Ajustes"].how, "como imagen")
        self.assertIn(("changed", "Textos"), self.e)
        self.assertIn(EP.SAVE_NOTE, self.rep.notes)

    def test_effects_and_clipped_adjustments(self):
        self.img("Con sombra", 160, (250, 60, 40), 60, 60, fx={"shadow": {"on": True, "distance": 3, "size": 1.5},
                                                              "glow": {"on": True}})
        self.img("Base", 140, (40, 200, 90), 260, 60)
        a = EE.new_layer("adjust", adj="invert")
        a["clip"] = True
        b = EE.new_layer("adjust", adj="brightness", p={"brightness": 60, "contrast": 0})
        b["clip"] = True
        self.doc["layers"] += [a, b]
        self.assertLess(self.save(), 0.8)
        self.assertIn("Sombra de Con sombra", self.names)

    def test_transparent_canvas_and_removed_background(self):
        self.doc["layers"].append(dict(EE.new_layer("background", mode="empty"), name="Lienzo transparente"))
        self.img("Ana", 160, (250, 60, 40), 30, 40, opacity=80)
        self.img("Bea", 160, (20, 60, 240), 100, 60, opacity=50)
        self.assertLess(self.save(), 0.6)
        self.assertNotIn("Fondo", self.names)

    def test_cropped_photo(self):
        self.doc["base"] = SE.new_settings(crop=[0.25, 0.25, 0.75, 1.0])
        self.img("Ana", 100, (250, 60, 40), 100, 90)
        self.assertLess(self.save(), 0.6)
        self.assertEqual((self.psd.width, self.psd.height), (240, 240))

    def test_hidden_layers_are_saved_hidden(self):
        self.img("Ana", 100, (250, 60, 40), 100, 90, visible=False)
        a = EE.new_layer("adjust", adj="invert")
        a["visible"] = False
        self.doc["layers"].append(a)
        self.save()
        self.assertFalse(self.names["Ana"].visible)
        self.assertIn(("failed", "Ajustes y retoques ocultos"), self.e)

    def test_open_what_was_saved(self):
        self.img("Ana", 160, (250, 60, 40), 30, 40, opacity=70, blend="multiply")
        for name in ("x.psd", "x.psb"):
            self.save(name)
            _, doc, rep = EP.import_psd(self.out, self.d)
            self.assertEqual([l["name"] for l in doc["layers"]], ["Ana", EP.MERGED])
            self.assertLess(EP.likeness(_, doc), 0.6)
            self.assertEqual(rep.fmt, name[-3:].upper())
        self.assertTrue(rep.clean, rep.lines())

    def test_too_big_for_psd(self):
        with self.assertRaises(UnsafeFile) as cm:
            PsdWriter(40000, 100)
        self.assertIn("PSB", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
