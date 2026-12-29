"""Abrir PSD y PSB en EDITS (D-431), con archivos sintéticos. La referencia es la imagen acoplada de psd-tools."""
import json
import os
import struct
import tempfile
import unittest
from unittest import mock

import numpy as np

import tests._qt_env  # noqa: F401
import edits_engine as EE
import edits_psd as EP
import tests.psd_factory as F
from interchange import psd_read as PR
from interchange.safe import UnsafeFile
from psd_tools.constants import BlendMode, Tag
from psd_tools.psd import adjustments as PA
from psd_tools.psd.base import EmptyElement, ShortIntegerElement


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.qa = QApplication.instance() or QApplication([])

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def load(self, p, name="Cartel ñ.psd"):
        path = F.save(p, os.path.join(self.d, name))
        with open(path, "rb") as f:
            was = f.read()
        self.canvas, self.doc, self.rep = EP.import_psd(path, self.d)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), was)                      # el original no se toca
        self.L = {l["name"]: l for l in self.doc["layers"]}
        self.e = {(e.kind, e.what): e for e in self.rep.entries()}
        return EP.likeness(self.canvas, self.doc)


class Open(Base):
    def test_layers_groups_masks_blends_and_clipping(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.layer(p, F.disc(200, 150, (250, 60, 40)), "Círculo", 40, 30, opacity=180, blend=BlendMode.MULTIPLY, fill=128)
        g = p.create_group(name="Grupo", opacity=200)
        m = np.zeros((100, 60), np.uint8)
        m[:, :40] = 255
        F.layer(p, F.disc(140, 140, (40, 200, 90)), "Con máscara", 220, 60, parent=g, mask=(m, 240, 80))
        F.layer(p, F.disc(120, 120, (240, 240, 40)), "Base", 300, 150)
        F.layer(p, F.scene(200, 200, 3), "Recortada", 280, 140, clip=True, blend=BlendMode.SCREEN)
        F.layer(p, F.disc(60, 60, (0, 0, 0)), "Oculta", -20, 280, visible=False)
        self.assertLess(self.load(p), 0.6)
        L = self.L
        self.assertEqual([l["name"] for l in self.doc["layers"]],
                         ["Círculo", "Con máscara", "Grupo", "Base", "Recortada", "Oculta", EP.MERGED])
        self.assertEqual((L["Círculo"]["blend"], round(L["Círculo"]["opacity"])), ("multiply", 35))   # opacidad × relleno
        self.assertEqual(L["Con máscara"]["parent"], L["Grupo"]["id"])
        self.assertTrue(L["Recortada"]["clip"])
        self.assertFalse(L["Oculta"]["visible"])
        self.assertAlmostEqual(L["Oculta"]["x"] * F.W, -20, places=3)
        self.assertTrue(self.rep.clean, self.rep.lines())
        self.assertIn(("kept", "Fondo"), self.e)

    def test_the_document_is_saved_and_new(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.layer(p, F.disc(90, 90, (9, 9, 200)), "Uno", 10, 10)
        self.load(p)
        self.assertEqual(json.dumps(EE.load(self.d, self.canvas), sort_keys=True), json.dumps(self.doc, sort_keys=True))
        first = self.canvas
        self.load(p)
        self.assertNotEqual(self.canvas, first)                  # abrirlo otra vez hace otro, no pisa lo editado
        self.assertTrue(os.path.exists(first))
        self.assertIn(EP.UNTESTED, self.rep.notes)

    def test_transparent_document(self):
        p = F.new()
        F.layer(p, F.disc(200, 200, (250, 60, 40), soft=12), "Suave", 40, 30)
        F.layer(p, F.disc(200, 200, (20, 60, 240), soft=12), "Otra", 150, 60, opacity=150)
        self.load(p)
        img, a = EE.render_final(self.d, self.canvas, self.doc)
        ref = np.asarray(PR.open_psd(os.path.join(self.d, "Cartel ñ.psd")).psd.composite(force=True).convert("RGBA")).astype(np.float32) / 255
        self.assertLess(np.abs(a - ref[..., 3]).max(), 0.02)
        on = ref[..., 3] > 0.1
        self.assertLess(np.abs(img - ref[..., :3])[on].max(), 0.03)       # sin halo blanco en lo semitransparente

    def test_all_blend_modes(self):
        for code, name in PR.BLENDS.items():
            p = F.new()
            F.layer(p, F.scene(), "Fondo")
            F.layer(p, F.scene(300, 200, 9), "Capa", 60, 40, blend=BlendMode(code))
            d = self.load(p, f"{name}.psd")
            self.assertEqual(self.L["Capa"]["blend"], name)
            self.assertLess(d, 1.2 if name != "hard_mix" else 6, name)

    def test_adjustments(self):
        f = [("Niveles", Tag.LEVELS, F.levels(20, 230, 1.3, (5, 250)), "levels", 2.5),
             ("Curvas", Tag.CURVES, F.curves([(0, 0), (100, 130), (255, 255)]), "curves", 1.5),
             ("Tono", Tag.HUE_SATURATION, F.hue_sat(25, -20, 10), "hue_sat", 3),
             ("Invertir", Tag.INVERT, EmptyElement(), "invert", 0.6),
             ("Umbral", Tag.THRESHOLD, ShortIntegerElement(120), "threshold", 3),
             ("Posterizar", Tag.POSTERIZE, ShortIntegerElement(5), "posterize", 2)]
        for name, tag, data, want, tol in f:
            p = F.new()
            F.layer(p, F.scene(), "Fondo")
            F.adjust(p, tag, data, name)
            d = self.load(p, name + ".psd")
            if not F.SCIPY and want in ("curves", "hue_sat"):
                d = 0                                            # psd-tools no pinta la referencia sin scipy
            self.assertEqual((self.L[name]["kind"], self.L[name]["adj"]), ("adjust", want))
            self.assertLess(d, tol, name)

    def test_channel_mixer_and_selective_color(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.adjust(p, Tag.CHANNEL_MIXER, PA.ChannelMixer(version=1, monochrome=0, data=[90, 10, 0, 0, 5], unknown=struct.pack(
            ">15h", 0, 80, 20, 0, 0, 0, 0, 100, 0, -5, 0, 0, 0, 0, 0)), "Mezclador 1")
        F.adjust(p, Tag.SELECTIVE_COLOR, PA.SelectiveColor(version=1, method=1, data=[[0] * 4, [10, 20, 30, 40]] + [[0] * 4] * 8),
                 "Corrección 1")
        self.load(p)
        m, c = self.L["Mezclador 1"], self.L["Corrección 1"]
        self.assertEqual((m["adj"], m["p"]["mono"], m["p"]["r"], m["p"]["g"], m["p"]["b"]),
                         ("channel_mixer", False, [90, 10, 0, 5], [0, 80, 20, 0], [0, 0, 100, -5]))
        self.assertEqual((c["adj"], c["p"]["absolute"], c["p"]["colors"]["reds"], c["p"]["colors"]["blacks"]),
                         ("selective_color", True, [10, 20, 30, 40], [0, 0, 0, 0]))
        self.assertEqual(self.rep.entries("failed"), [])

    def test_unknown_adjustment_is_told(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.adjust(p, Tag.CHANNEL_MIXER, PA.ChannelMixer(version=1, monochrome=0, data=[100, 0, 0, 0, 0]), "Mezclador 1")
        self.load(p)
        e = self.e["failed", "Ajuste «Mezclador de canales»"]
        self.assertEqual(e.where, ["Mezclador 1"])

    def test_simple_effects_stay_editable_and_the_rest_go_in_the_image(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.effects(F.layer(p, F.disc(120, 120, (240, 240, 40)), "Sombra", 40, 60), shadow=dict(color=(0, 0, 0), angle=120, distance=12, size=10))
        F.effects(F.layer(p, F.disc(120, 120, (40, 240, 240)), "Trazo", 280, 60), stroke=dict(size=8, color=(255, 0, 0)))
        F.effects(F.layer(p, F.disc(60, 60, (40, 40, 240)), "Bisel", 200, 220), bevel=True)
        d = self.load(p)
        fx = self.L["Sombra"]["fx"]["shadow"]
        self.assertAlmostEqual(fx["distance"] * F.W / 100, 12, places=2)
        self.assertEqual((fx["angle"], fx["color"]), (120, "#000000"))
        self.assertAlmostEqual(self.L["Trazo"]["width"] * F.W / 100, 136, delta=5)       # 120 + 8 por lado y su margen
        self.assertIn(("changed", "Trazo"), self.e)
        self.assertEqual(self.e["failed", "Bisel y relieve"].where, ["Bisel"])
        if F.SCIPY:                                              # la referencia de psd-tools lo necesita
            self.assertLess(d, 1.5)

    def test_baked_effects(self):
        """Trazo por dentro, en medio y por fuera, color encima, sombra con máscara y relleno a cero."""
        for i, kw in enumerate((dict(stroke=dict(size=10, color=(255, 0, 0), where=b"InsF")),
                                dict(stroke=dict(size=10, color=(255, 0, 0), where=b"CtrF")),
                                dict(stroke=dict(size=6, color=(0, 0, 255)), overlay=(20, 200, 60)),
                                dict(stroke=dict(size=4, color=(0, 0, 255)), shadow=dict(color=(0, 0, 0), angle=120, distance=14, size=12)))):
            for fill in (255, 0):
                p = F.new()
                F.layer(p, F.scene(), "Fondo")
                m = np.zeros((160, 80), np.uint8)
                m[:] = 255
                F.effects(F.layer(p, F.disc(160, 160, (240, 240, 40)), "Disco", 100, 60, mask=(m, 100, 60), fill=fill), **kw)
                d = self.load(p, f"{i}-{fill}.psd")
                self.assertEqual(self.rep.entries("failed"), [])
                if F.SCIPY:
                    self.assertLess(d, 1.0, (kw, fill))

    def test_what_cannot_be_painted_in_a_group_is_told(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        g = p.create_group(name="Aislado", blend_mode=BlendMode.MULTIPLY)
        F.effects(F.layer(p, F.disc(140, 140, (40, 200, 90)), "Dentro", 220, 60, parent=g), bevel=True)
        F.adjust(p, Tag.CHANNEL_MIXER, PA.ChannelMixer(version=1, monochrome=0, data=[100, 0, 0, 0, 0]), "Mezclador 1", parent=g)
        F.adjust(p, Tag.CURVES, F.curves([(0, 0), (100, 130), (255, 255)]), "Curvas 1", parent=g)
        with mock.patch.object(PR, "_has", lambda m: False):
            self.load(p)
        how = "no se ha podido pintar en la imagen"
        got = {e.what: e.where for e in self.rep.entries("failed") if e.how == how}
        self.assertEqual((self.L["Aislado"]["kind"], self.L["Aislado"]["visible"]), ("image", True))
        self.assertEqual(got, {"Bisel y relieve": ["Dentro"], "Mezclador de canales": ["Mezclador 1"], "Curvas": ["Curvas 1"]})

    def test_groups_that_edits_cannot_mix_alike(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        g = p.create_group(name="Multiplica", blend_mode=BlendMode.MULTIPLY)
        F.layer(p, F.disc(140, 140, (240, 200, 90)), "Dentro", 100, 60, parent=g)
        g2 = p.create_group(name="Aislado", blend_mode=BlendMode.NORMAL)
        F.layer(p, F.disc(140, 140, (40, 200, 90)), "Abajo", 220, 60, parent=g2)
        F.layer(p, F.disc(140, 140, (240, 60, 90)), "Mezcla", 260, 90, parent=g2, blend=BlendMode.DIFFERENCE)
        self.assertLess(self.load(p), 0.8)
        for n in ("Multiplica", "Aislado"):
            self.assertEqual((self.L[n]["kind"], self.L[n]["visible"]), ("image", True))
            self.assertEqual((self.L[n + " (capas)"]["kind"], self.L[n + " (capas)"]["visible"]), ("group", False))
        self.assertEqual(self.L["Dentro"]["parent"], self.L["Multiplica (capas)"]["id"])
        self.assertEqual(sum(e.count for e in self.rep.entries("changed") if e.what == "Grupos"), 2)

    def test_nested_groups(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        g = p.create_group(name="Fuera")
        a = g.create_group(name="Sencillo")
        F.layer(p, F.disc(140, 140, (240, 200, 90)), "Uno", 100, 60, parent=a)
        b = g.create_group(name="Con opacidad", opacity=100)
        F.layer(p, F.disc(140, 140, (40, 200, 90)), "Dos", 200, 60, parent=b)
        F.layer(p, F.disc(140, 140, (40, 20, 90)), "Tres", 250, 90, parent=b)
        self.assertLess(self.load(p), 0.8)
        self.assertEqual(self.L["Uno"]["parent"], self.L["Fuera"]["id"])
        self.assertEqual((self.L["Con opacidad"]["kind"], self.L["Con opacidad"]["parent"]), ("image", self.L["Fuera"]["id"]))
        self.assertIn("Con opacidad (capas)", self.L)

    def test_clipping_on_a_group_and_on_nothing(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        g = p.create_group(name="Base grupo")
        F.layer(p, F.disc(140, 140, (240, 200, 90)), "Dentro", 100, 60, parent=g)
        F.layer(p, F.scene(300, 200, 4), "Encima", 60, 40, clip=True)
        self.assertLess(self.load(p), 0.8)
        self.assertEqual((self.L["Base grupo"]["kind"], self.L["Encima"]["clip"]), ("image", True))

    def test_text(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.text(p, "Debajo", 40, 40, 40)
        F.layer(p, F.disc(90, 90, (9, 9, 200)), "Tapa", 90, 30)
        F.text(p, "Sant Andreu\nño 24-25", 30, 180, 44, scale=2.0)
        self.assertLess(self.load(p), 1.5)
        t = self.L["Sant Andreu"]
        self.assertEqual((t["kind"], t["text"], t["font"], t["visible"]), ("text", "Sant Andreu\nño 24-25", "Arial", True))
        self.assertAlmostEqual(t["size"] * F.H / 100, 44, delta=0.5)
        self.assertEqual((self.L["Debajo"]["kind"], self.L["Debajo"]["visible"]), ("image", True))      # tapado: su imagen
        self.assertEqual((self.L["Debajo (texto)"]["kind"], self.L["Debajo (texto)"]["visible"]), ("text", False))

    def test_text_with_a_missing_font_or_rotated(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        F.text(p, "Sin fuente", 40, 40, 40, font="NoExisteNunca-Bold")
        F.text(p, "Girado", 200, 160, 40, angle=20)
        self.load(p)
        self.assertEqual((self.L["Sin fuente"]["kind"], self.L["Sin fuente"]["visible"]), ("text", True))
        self.assertEqual((self.L["Sin fuente (imagen original)"]["kind"], self.L["Sin fuente (imagen original)"]["visible"]), ("image", False))
        self.assertIn("NoExisteNunca-Bold", self.e["changed", "Fuentes que faltan"].how)
        self.assertEqual((self.L["Girado"]["kind"], self.L["Girado"]["visible"]), ("image", True))
        self.assertFalse(self.L["Girado (texto)"]["visible"])

    def test_16_bits_grey_cmyk_and_psb(self):
        g = F.new(depth=16)
        a = (F.scene().astype(np.uint16) * 257)
        F.layer(g, a, "Fondo")
        F.layer(g, F.disc(120, 120, (240, 40, 40)), "Disco", 60, 60, opacity=128)
        self.assertLess(self.load(g, "dieciseis.psd"), 1)
        self.assertIn(("changed", "Capas de 16 bits"), self.e)
        g = F.new("L")
        F.layer(g, F.scene()[..., 0], "Fondo")
        F.layer(g, F.disc(120, 120, (240, 40, 40))[..., [0, 3]], "Disco", 60, 60)
        self.assertLess(self.load(g, "gris.psd"), 1)
        c = F.new("CMYK")
        F.layer(c, np.dstack([F.scene(), np.full((F.H, F.W), 230, np.uint8)]), "Fondo")
        F.layer(c, np.dstack([F.disc(120, 120, (240, 40, 40))[..., :3], np.full((120, 120), 255, np.uint8),
                              F.disc(120, 120, (0, 0, 0))[..., 3]]), "Disco", 60, 60)
        self.assertLess(self.load(c, "cmyk.psd"), 2)
        self.assertIn("RGB", self.e["changed", "Color"].how)
        self.assertEqual(EE._cutout_arr(self.L["Disco"]["path"], "none", 0)[0, 0, 3], 0)       # la transparencia se conserva

    def test_bad_files(self):
        def bad(data, name="x.psd"):
            q = os.path.join(self.d, name)
            with open(q, "wb") as f:
                f.write(data)
            with self.assertRaises(UnsafeFile) as cm:
                EP.import_psd(q, self.d)
            return str(cm.exception)
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        with open(F.save(p, os.path.join(self.d, "b.psd")), "rb") as f:
            good = f.read()
        self.assertIn("no es un archivo", bad(b"\xff\xd8\xff" * 40))
        self.assertIn("dañado", bad(good[:len(good) // 3]))
        self.assertIn("mide", bad(good[:14] + (90000).to_bytes(4, "big") + good[18:]))
        was, PR.MAX_LAYERS = PR.MAX_LAYERS, 0
        try:
            self.assertIn("capas", bad(good))
        finally:
            PR.MAX_LAYERS = was
        self.assertFalse(os.path.isdir(EE.canvases_dir(self.d)) and os.listdir(EE.canvases_dir(self.d)))

    def test_cancel_leaves_nothing(self):
        p = F.new()
        F.layer(p, F.scene(), "Fondo")
        for i in range(4):
            F.layer(p, F.disc(90, 90, (9, 9, 200)), f"C{i}", 10 * i, 10)
        path = F.save(p, os.path.join(self.d, "b.psd"))
        n = []
        with self.assertRaises(EP.Cancelled):
            EP.import_psd(path, self.d, lambda k, t, name: n.append((k, t)), lambda: len(n) >= 3)
        self.assertEqual(n, [(0, 0), (1, 5), (2, 5)])            # el primero, mientras se lee el archivo
        self.assertEqual(os.listdir(os.path.join(EE.edits_dir(self.d), "capas")), [])

    def test_big_layers_keep_their_size(self):
        p = F.new(size=(4000, 600))
        a = np.zeros((600, 4000, 3), np.uint8)
        a[:, ::2] = 255                                          # rayas de 1 px: al reducir se volverían grises
        F.layer(p, np.zeros_like(a), "Fondo")
        F.layer(p, np.dstack([a, np.full((600, 4000), 255, np.uint8)]), "Rayas", 0, 0)
        self.load(p)
        img, _ = EE.render_final(self.d, self.canvas, self.doc)
        self.assertEqual((img[300, 3000:3004, 0] * 255).round().tolist(), [255, 0, 255, 0])


if __name__ == "__main__":
    unittest.main()
