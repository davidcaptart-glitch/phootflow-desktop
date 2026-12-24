"""STUDIO S9: presets de Lightroom con temperatura absoluta (wb_abs.py) y máscaras (lr_masks.py)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lr_masks as LRM  # noqa: E402
import studio_engine as SE  # noqa: E402
import wb_abs as WB  # noqa: E402

XMP = """<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
 crs:Temperature="3200" crs:Tint="+12" crs:Exposure2012="+0.50" crs:Contrast2012="+10">
<crs:Name><rdf:Alt><rdf:li xml:lang="x-default">Tungsteno</rdf:li></rdf:Alt></crs:Name>
<crs:GradientBasedCorrections><rdf:Seq>
 <rdf:li><rdf:Description crs:What="Correction" crs:CorrectionAmount="1" crs:CorrectionActive="true"
   crs:LocalExposure2012="-0.25" crs:LocalSaturation="0.3">
  <crs:CorrectionMasks><rdf:Seq><rdf:li crs:What="Mask/Gradient" crs:MaskValue="1"
   crs:ZeroX="0.5" crs:ZeroY="0.6" crs:FullX="0.5" crs:FullY="0.0"/></rdf:Seq></crs:CorrectionMasks>
 </rdf:Description></rdf:li>
</rdf:Seq></crs:GradientBasedCorrections>
<crs:CircularGradientBasedCorrections><rdf:Seq>
 <rdf:li><rdf:Description crs:What="Correction" crs:CorrectionAmount="0.5" crs:CorrectionActive="true"
   crs:LocalExposure2012="0.5">
  <crs:CorrectionMasks><rdf:Seq><rdf:li crs:What="Mask/CircularGradient" crs:MaskValue="1"
   crs:Top="0.2" crs:Left="0.3" crs:Bottom="0.8" crs:Right="0.7" crs:Angle="0" crs:Feather="40"
   crs:Flipped="true"/></rdf:Seq></crs:CorrectionMasks>
 </rdf:Description></rdf:li>
</rdf:Seq></crs:CircularGradientBasedCorrections>
<crs:MaskGroupBasedCorrections><rdf:Seq>
 <rdf:li><rdf:Description crs:What="Correction" crs:CorrectionAmount="1" crs:CorrectionName="Cielo"
   crs:LocalTemperature="-0.2">
  <crs:CorrectionMasks><rdf:Seq>
   <rdf:li crs:What="Mask/Image" crs:MaskSubType="2"/>
   <rdf:li crs:What="Mask/Paint" crs:MaskValue="1"/>
  </rdf:Seq></crs:CorrectionMasks>
 </rdf:Description></rdf:li>
</rdf:Seq></crs:MaskGroupBasedCorrections>
<crs:PaintBasedCorrections><rdf:Seq><rdf:li><rdf:Description crs:What="Correction"/></rdf:li></rdf:Seq>
</crs:PaintBasedCorrections>
</rdf:Description></rdf:RDF></x:xmpmeta>"""


class Ignorados(unittest.TestCase):
    """Qué se dice de lo que un preset trae y no se ha podido traer."""

    def _read(self, attrs, body=""):
        return SE.lightroom_to_settings(f'<rdf:Description {attrs}>{body}</rdf:Description>')

    def test_la_version_y_la_cantidad_no_son_ajustes(self):
        look = ('<crs:Look><rdf:Description crs:Name="Adobe Color" crs:Amount="1.000000"><crs:Parameters>'
                '<rdf:Description crs:Contrast2012="77"/></crs:Parameters></rdf:Description></crs:Look>')
        s, _, ign = self._read('crs:ProcessVersion="15.4" crs:Version="17.0" crs:Contrast2012="+10" crs:GrainSize="40"', look)
        self.assertEqual((s, ign, ign.names), ({"contrast": 10.0}, 0, ()))    # sin grano, su tamaño no hace nada

    def test_dice_cuales(self):
        _, _, ign = self._read('crs:GrainAmount="20" crs:GrainSize="40" crs:LensProfileEnable="1" crs:CosaNueva="3"',
                               '<crs:Look><rdf:Description crs:Name="Adobe Vivid"/></crs:Look>')
        self.assertEqual(ign, 4)
        self.assertEqual(set(ign.names), {"el perfil de color «Adobe Vivid»", "el tamaño del grano",
                                          "la corrección de lente", "«CosaNueva»"})

    def test_bn_con_mezcla_y_virado(self):
        s, _, ign = self._read('crs:ConvertToGrayscale="True" crs:GrayMixerRed="+60" crs:GrayMixerBlue="-60" '
                               'crs:LuminanceAdjustmentGreen="30" crs:ColorGradeShadowHue="35" crs:ColorGradeShadowSat="40"')
        self.assertEqual((s["bw_style"], s["hsl_red_l"], s["hsl_blue_l"], s["hsl_green_l"], ign),
                         (SE.BW_PRESET, 60, -60, 0, 0))
        lin = np.zeros((40, 40, 3), np.float32)
        lin[:20] = (0.25, 0.03, 0.03)
        lin[20:] = (0.03, 0.03, 0.4)
        out = SE.render(lin, s, display=True)
        gray = SE.render(lin, dict(s, hsl_red_l=0, hsl_blue_l=0), display=True)
        self.assertGreater(out[10, 10].mean(), gray[10, 10].mean() + 0.02)   # el rojo, más claro
        self.assertLess(out[30, 30].mean(), gray[30, 30].mean() - 0.02)      # el azul, más oscuro
        self.assertGreater(out[30, 30, 0], out[30, 30, 2] + 0.02)            # y virado a cálido
        flat = SE.render(lin, dict(s, grade_sh_sat=0), display=True)
        self.assertLess(float(np.ptp(flat, axis=-1).max()), 0.01)            # sin virado, gris

    def test_bn_a_secas_como_siempre(self):
        s, _, _ = self._read('crs:ConvertToGrayscale="True"')
        self.assertEqual(s, {"bw": True})
        lin = np.full((8, 8, 3), 0.2, np.float32)
        a = SE.new_settings(bw=True)
        self.assertIs(SE.mono_settings(a), a)
        # en color, la mezcla de grises no cuenta
        self.assertEqual(self._read('crs:ConvertToGrayscale="False" crs:GrayMixerRed="+60"')[0], {"bw": False})
        self.assertEqual(SE.render(lin, a).shape, (8, 8, 3))


class Temperatura(unittest.TestCase):
    def test_locus(self):
        w = WB.white_rgb(6500)
        self.assertLess(float(np.ptp(w / w.mean())), 0.08)                 # 6500 K ≈ blanco de sRGB
        self.assertGreater(WB.white_rgb(3000)[0] / WB.white_rgb(3000)[2], 2)   # tungsteno: rojizo

    def test_ganancias(self):
        same = WB.gains(5000, 5000)
        self.assertTrue(np.allclose(same, 1, atol=1e-5))
        warm_light = WB.gains(5500, 3200)          # decir «la luz era de 3200 K» = enfriar la foto
        self.assertLess(warm_light[0], warm_light[2])
        self.assertAlmostEqual(float(0.2126 * warm_light[0] + 0.7152 * warm_light[1] + 0.0722 * warm_light[2]), 1, 5)
        self.assertLess(WB.gains(5500, 5500, 30)[1], 1)                    # +matiz = menos verde

    def test_revelado_y_ensure(self):
        lin = np.full((40, 60, 3), 0.18, np.float32)
        base = SE.render(lin, SE.new_settings(), crop=False)
        s = SE.new_settings(wb_k=3200, wb_asshot={"for": "x.jpg", "k": 5500})
        out = SE.render(lin, s, crop=False)
        self.assertGreater(float(out[..., 2].mean()), float(base[..., 2].mean()))
        s2 = WB.ensure(dict(s), os.path.join("c:", "otra.png"))
        self.assertEqual(s2["wb_asshot"]["for"], "otra.png")
        self.assertEqual(s2["wb_asshot"]["k"], WB.DEFAULT_K)               # sin RAW: luz de día
        self.assertIn("wb_asshot", SE.PRESET_KEYS_EXCLUDED)


class Mascaras(unittest.TestCase):
    def test_preset(self):
        s, name, ignored = SE.lightroom_to_settings(XMP)
        self.assertEqual(name, "Tungsteno")
        self.assertEqual((s["wb_k"], s["wb_tint"], s["exposure"], s["contrast"]), (3200, 12.0, 0.5, 10.0))
        self.assertNotIn("saturation", s)                                    # lo local no pasa a lo global
        m = s["masks"]
        self.assertEqual([x["type"] for x in m], ["linear", "radial", "sky"])
        lin = m[0]
        self.assertEqual((lin["params"]["y0"], lin["params"]["y1"]), (0.0, 0.6))
        self.assertEqual((lin["adj"]["exposure"], lin["adj"]["saturation"]), (-1.0, 30.0))
        rad = m[1]
        self.assertFalse(rad["invert"])                                      # Flipped = por dentro
        self.assertEqual(rad["amount"], 50)
        self.assertAlmostEqual(rad["params"]["rx"], 0.2)
        self.assertEqual(m[2]["name"], "Cielo")
        self.assertEqual(m[2]["adj"]["temp"], -20.0)
        self.assertEqual(ignored, 2)                                         # la pincelada y PaintBased
        self.assertEqual(ignored.names, ("el pincel",))                      # y cuáles, sin repetir

    def test_radial_antiguo_por_fuera(self):
        txt = XMP.replace(' crs:Flipped="true"', "")
        rad = SE.lightroom_to_settings(txt)[0]["masks"][1]
        self.assertTrue(rad["invert"])

    def test_se_suman_a_las_de_la_foto(self):
        s = SE.new_settings(masks=[{"name": "mía"}], exposure=1.0)
        out = SE.merge_preset(s, {"masks": [{"name": "lr"}], "contrast": 5})
        self.assertEqual([x["name"] for x in out["masks"]], ["mía", "lr"])
        self.assertEqual((out["exposure"], out["contrast"]), (1.0, 5))
        self.assertEqual(len(s["masks"]), 1)                                 # la de entrada no cambia

    def test_mascara_se_pinta(self):
        import masks as M
        s, _, _ = SE.lightroom_to_settings(XMP)
        a = M.build_one(s["masks"][0], np.zeros((60, 40, 3), np.float32))
        self.assertGreater(float(a[0].mean()), 0.9)
        self.assertLess(float(a[-1].mean()), 0.05)

    def test_strip(self):
        self.assertNotIn("LocalExposure2012", LRM.strip(XMP))
        self.assertIn("Exposure2012", LRM.strip(XMP))


if __name__ == "__main__":
    unittest.main()
