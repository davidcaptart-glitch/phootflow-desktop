"""STUDIO S4: perfiles de lente de Adobe (.lcp) instalados: leer, elegir, interpolar y corregir (lens.py)."""
import os
import shutil
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lens as LN  # noqa: E402
import studio_engine as SE  # noqa: E402

HEAD = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" '
        'xmlns:stCamera="http://ns.adobe.com/photoshop/1.0/camera-profile"><photoshop:CameraProfiles><rdf:Seq>')
TAIL = '</rdf:Seq></photoshop:CameraProfiles></rdf:Description></rdf:RDF></x:xmpmeta>'


def li_attr(focal, ap, k1, v1, raw=True):
    """Una toma en la forma de atributos (la de los perfiles de Sony). `ap` = ApertureValue en APEX (f/8 = 6)."""
    return (f'<rdf:li><rdf:Description stCamera:Make="SONY" stCamera:Lens="E 18-55mm F3.5-5.6 OSS" '
            f'stCamera:LensPrettyName="Sony E 18-55mm F3.5-5.6 OSS" stCamera:CameraRawProfile="{raw}" '
            f'stCamera:SensorFormatFactor="1.5" stCamera:FocalLength="{focal}" stCamera:FocusDistance="10000" '
            f'stCamera:ApertureValue="{ap}"><stCamera:PerspectiveModel><rdf:Description stCamera:Version="2" '
            f'stCamera:RadialDistortParam1="{k1}" stCamera:RadialDistortParam2="0" stCamera:RadialDistortParam3="0">'
            f'<stCamera:VignetteModel stCamera:VignetteModelParam1="{v1}" stCamera:VignetteModelParam2="0" '
            f'stCamera:VignetteModelParam3="0"/></rdf:Description></stCamera:PerspectiveModel>'
            f'</rdf:Description></rdf:li>')


LI_ELEM = ('<rdf:li rdf:parseType="Resource"><stCamera:Make>Apple</stCamera:Make><stCamera:Model>iPhone</stCamera:Model>'
           '<stCamera:LensPrettyName>Apple 4mm</stCamera:LensPrettyName>'
           '<stCamera:CameraRawProfile>False</stCamera:CameraRawProfile>'
           '<stCamera:PerspectiveModel rdf:parseType="Resource"><stCamera:FocalLengthX>0.7</stCamera:FocalLengthX>'
           '<stCamera:FocalLengthY>0.7</stCamera:FocalLengthY><stCamera:RadialDistortParam1>-0.02'
           '</stCamera:RadialDistortParam1><stCamera:ChromaticRedGreenModel rdf:parseType="Resource">'
           '<stCamera:ScaleFactor>1.001</stCamera:ScaleFactor><stCamera:FocalLengthX>0.7</stCamera:FocalLengthX>'
           '</stCamera:ChromaticRedGreenModel></stCamera:PerspectiveModel></rdf:li>')


class Perfiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dir = os.path.join(self.tmp, "PhootFlow", "perfiles_lente")
        os.makedirs(self.dir)
        self.sony = os.path.join(self.dir, "SONY (Sony E 18-55mm) - RAW.lcp")
        with open(self.sony, "w", encoding="utf-8") as f:
            f.write(HEAD + li_attr(18, 4, -0.2, -2.0) + li_attr(18, 6, -0.2, -1.0) + li_attr(55, 4, 0.1, -0.5)
                    + li_attr(55, 4, 0.9, -0.5, raw=False) + TAIL)
        self.apple = os.path.join(self.dir, "Apple.lcp")
        with open(self.apple, "w", encoding="utf-8") as f:
            f.write(HEAD + LI_ELEM + TAIL)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        LN._INDEX.clear()

    def test_leer_las_dos_formas(self):
        a = LN.parse(self.sony)
        self.assertEqual(len(a), 4)
        self.assertEqual((a[0]["focal"], a[0]["persp"]["RadialDistortParam1"]), (18.0, "-0.2"))
        self.assertEqual(a[0]["vig"]["VignetteModelParam1"], "-2.0")
        b = LN.parse(self.apple)
        self.assertEqual(b[0]["persp"]["FocalLengthX"], "0.7")
        self.assertEqual(b[0]["red"]["ScaleFactor"], "1.001")
        self.assertFalse(b[0]["raw"])

    def test_indice_y_buscar(self):
        cache = os.path.join(self.tmp, "idx.json")
        ix = LN.index([self.dir], cache)
        self.assertEqual(len(ix), 2)
        self.assertEqual(LN.index([self.dir], cache), ix)                    # de la caché, igual
        hit = LN.find(ix, "SONY", "ILCE-6700", "E 18-55mm F3.5-5.6 OSS")
        self.assertEqual(hit["path"], self.sony)
        self.assertIsNone(LN.find(ix, "SONY", "ILCE-6700", "FE 50mm F1.8"))
        self.assertIsNone(LN.find(ix, "SONY", "ILCE-6700", ""))

    def test_interpolar(self):
        d = LN.resolve(self.sony, 36.5, 4.0, raw=True)
        self.assertAlmostEqual(d["persp"][4], -0.05, places=6)                # a medio camino entre 18 y 55 mm
        self.assertAlmostEqual(d["persp"][0], 36.5 * 1.5 / 35, places=6)     # focal sin FocalLengthX
        self.assertAlmostEqual(LN.resolve(self.sony, 18, 8.0)["vig"][4], -1.0)   # el diafragma más parecido
        self.assertAlmostEqual(LN.resolve(self.sony, 18, 4.0)["vig"][4], -2.0)
        self.assertAlmostEqual(LN.resolve(self.sony, 55, 4.0, raw=False)["persp"][4], 0.9)  # JPEG: su toma

    def test_corregir_distorsion_sin_bordes(self):
        h, w = 400, 600
        img = np.zeros((h, w, 3), np.float32) + 0.2
        for x in range(30, w, 60):
            img[:, x:x + 3] = 0.9
        data = {"persp": [0.6, 0.6, 0.5, 0.5, -0.25, 0, 0, 0, 0, 1.0]}
        out = LN.profile_geometry(img, data)
        self.assertEqual(out.shape, img.shape)
        self.assertGreater(float(out[:, 0].min()), 0.1)                        # sin bordes vacíos
        self.assertGreater(float(np.abs(out - img).mean()), 0.01)              # ha movido algo
        none = LN.profile_geometry(img, data, amount=0)
        self.assertLess(float(np.abs(none - img).max()), 1e-4)                 # cantidad 0 = la foto

    def test_vineteo_del_perfil(self):
        h, w = 300, 450
        m = [0.6, 0.6, 0.5, 0.5, -0.6, 0, 0, 0, 0, 1.0]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r2 = ((xx - w / 2) / (0.6 * w)) ** 2 + ((yy - h / 2) / (0.6 * w)) ** 2
        dark = (0.3 * (1 - 0.6 * r2))[..., None].repeat(3, 2).astype(np.float32)
        flat = LN.profile_vignette(dark, m, 1.0)
        self.assertLess(float(flat.std()), 0.002)
        half = LN.profile_vignette(dark, m, 0.5)
        self.assertTrue(dark[0, 0, 0] < half[0, 0, 0] < flat[0, 0, 0])

    def test_foto_y_revelado(self):
        from PIL import Image
        photo = os.path.join(self.tmp, "a.jpg")
        im = Image.new("RGB", (300, 200), (90, 90, 90))
        ex = Image.Exif()
        ex[0x010F] = "SONY"
        ex[0x0110] = "ILCE-6700"
        sub = ex.get_ifd(0x8769)
        sub[0xA434] = "E 18-55mm F3.5-5.6 OSS"
        sub[0x920A] = 18.0
        sub[0x829D] = 8.0
        im.save(photo, exif=ex.tobytes())
        old = {k: os.environ.get(k) for k in ("APPDATA", "ProgramData")}
        os.environ["APPDATA"] = os.environ["ProgramData"] = self.tmp       # solo el perfil de la prueba
        try:
            data, why = LN.profile_for_photo(photo, os.path.join(self.tmp, "idx.json"))
            self.assertIsNotNone(data, why)
            self.assertEqual(data["for"], "a.jpg")
            self.assertAlmostEqual(data["persp"][4], 0.9)                         # JPEG: la toma de JPEG del perfil
            s = SE.new_settings(lens_prof=True, lens_prof_data={"for": "otra.jpg"})
            LN.ensure(s, photo)
            self.assertEqual(s["lens_prof_data"]["for"], "a.jpg")
            lin = np.full((200, 300, 3), 0.18, np.float32)
            base = SE.render(lin, SE.new_settings(), crop=False)
            out = SE.render(lin, s, crop=False)
            self.assertGreater(float(out[0, 0].mean()), float(base[0, 0].mean()))   # esquinas aclaradas
            s2 = dict(s, lens_prof_vig=0, lens_prof_dist=0)
            self.assertLess(float(np.abs(SE.render(lin, s2, crop=False) - base).max()), 1e-3)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_preset_sin_datos(self):
        self.assertIn("lens_prof_data", SE.PRESET_KEYS_EXCLUDED)


if __name__ == "__main__":
    unittest.main()
