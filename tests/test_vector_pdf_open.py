"""Abrir PDF y AI en VECTOR (interchange.pdf, vector_pdf_open; D-431)."""
import hashlib
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication

import pdf_samples as PS
import vector_model as VM
import vector_paint as VP
import vector_pdf as VPD
import vector_pdf_open as VO
import vector_svg as VS
from interchange import pdf as IP

app = QApplication.instance() or QApplication([])
FONTS = {"arial": "Arial"}


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.res = os.path.join(t.name, "recursos")

    def put(self, data, name="a.pdf"):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def open(self, data, name="a.pdf", **kw):
        kw.setdefault("fonts", FONTS)
        self.path = self.put(data, name)
        return VO.open_pdf(self.path, self.res, **kw)

    @staticmethod
    def nodes(doc, kind=None):
        return [n for n, _, _ in VM.walk(doc["root"]) if kind is None or n.get("type") == kind]

    @staticmethod
    def whats(rep, kind):
        return {e.what: e.count for e in rep.entries(kind)}


class Leer(Base):
    def test_el_recorte_de_un_conjunto_entero(self):
        """Una foto redonda de Illustrator: el círculo recorta el formulario que la lleva, no la foto."""
        k = 27.6
        circle = b"100 50 m 100 %g %g 100 50 100 c %g 100 0 %g 0 50 c 0 %g %g 0 50 0 c %g 0 100 %g 100 50 c h W n" % (
            50 + k, 50 + k, 50 - k, 50 + k, 50 - k, 50 - k, 50 + k, 50 - k)
        page = b"q 1 0 0 1 100 50 cm " + circle + b" /F1 Do Q"
        data = PS.build([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                         b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</XObject<</F1 5 0 R>>>>>>", PS.stream(b"", page),
                         PS.stream(b"/Type/XObject/Subtype/Form/BBox[0 0 100 100]/Resources<</XObject<</I1 6 0 R>>>>", b"q 100 0 0 100 0 0 cm /I1 Do Q"),
                         PS.stream(b"/Type/XObject/Subtype/Image/Width 2/Height 2/BitsPerComponent 8/ColorSpace/DeviceRGB",
                                   bytes([200, 40, 60] * 4))])
        doc, _rep = self.open(data)
        self.assertEqual(len([n for n in self.nodes(doc) if n.get("mask")]), 1)
        self.assertGreater(VO.compare(doc, self.path, [0], side=600)[0]["ink"], .97)

    def test_la_mascara_de_opacidad_de_un_conjunto_con_una_foto(self):
        """Así guarda Illustrator una foto redonda: el conjunto lleva una máscara de opacidad con el círculo."""
        k = 27.6
        circle = b"1 g 200 100 m 200 %g %g 150 150 150 c %g 150 100 %g 100 100 c 100 %g %g 50 150 50 c %g 50 200 %g 200 100 c h f" % (
            100 + k, 150 + k, 150 - k, 100 + k, 100 - k, 150 - k, 150 + k, 100 - k)
        data = PS.build([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                         b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</XObject<</F1 5 0 R>>"
                         b"/ExtGState<</GS<</SMask<</S/Luminosity/G 7 0 R>>>>>>>>>>", PS.stream(b"", b"q /GS gs 1 0 0 1 100 50 cm /F1 Do Q"),
                         PS.stream(b"/Type/XObject/Subtype/Form/BBox[0 0 100 100]/Group<</S/Transparency>>/Resources<</XObject<</I1 6 0 R>>>>",
                                   b"q 100 0 0 100 0 0 cm /I1 Do Q"),
                         PS.stream(b"/Type/XObject/Subtype/Image/Width 40/Height 40/BitsPerComponent 8/ColorSpace/DeviceRGB", bytes([200, 40, 60] * 1600)),
                         PS.stream(b"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Group<</S/Transparency/CS/DeviceGray>>/Resources<<>>", circle)])
        doc, _rep = self.open(data)
        img, = self.nodes(doc, "image")
        with Image.open(img["href"] if os.path.isabs(img["href"]) else os.path.join(self.res, img["href"])) as im:
            px = np.asarray(im.convert("RGBA"))
        self.assertEqual((px[0, 0, 3], px[20, 20, 3]), (0, 255))                              # la esquina no se ve; el centro, sí
        self.assertGreater(VO.compare(doc, self.path, [0], side=600)[0]["same"], .985)

    def test_de_todo_un_poco(self):
        data = PS.everything()
        doc, rep = self.open(data)
        with open(self.path, "rb") as f:
            self.assertEqual(hashlib.sha256(data).digest(), hashlib.sha256(f.read()).digest())
        b = doc["artboards"][0]
        self.assertEqual((b["w"], b["h"]), (400, round(200 * 96 / 72, 4)))               # 300 × 200 pt
        self.assertEqual([la["name"] for la in VM.layers(doc)], ["Página 1", "Capa roja", "Página 1 (2)"])
        rects = self.nodes(doc, "rect")
        self.assertEqual([round(rects[0][k], 2) for k in "xywh"], [13.33, 186.67, 66.67, 66.67])
        self.assertAlmostEqual(rects[1]["opacity"], .5, 2)
        self.assertEqual(rects[2]["blend"], "multiply")
        grads = [n["style"]["fill"] for n in rects if VP.is_grad(n["style"]["fill"])]
        self.assertEqual([g["type"] for g in grads], ["linear", "linear", "radial"])
        a0, a1 = (VP.rgba(grads[0]["stops"][i]["c"])[3] for i in (0, -1))                # la máscara suave: se va apagando
        self.assertGreater(a0, 245)
        self.assertLess(a1, 10)
        r, _, bl, _ = VP.rgba(grads[1]["stops"][0]["c"])
        self.assertGreater(r, 245)
        self.assertLess(bl, 10)
        groups = [n for n in self.nodes(doc, "group") if abs(n["opacity"] - .5) < .01]
        self.assertEqual(len(groups), 1)
        self.assertEqual(sum(1 for n in self.nodes(doc) if n.get("mask")), 3)
        t = self.nodes(doc, "text")
        self.assertEqual([(n["text"], n["family"], n["weight"], round(n["size"], 2)) for n in t],
                         [("Hola mundo", "Arial", 700, 26.67), ("otro", "Arial", 700, 26.67)])
        self.assertFalse(any(k.startswith("_") for n in self.nodes(doc) for k in n))
        dash = next(n for n in self.nodes(doc) if (n.get("style") or {}).get("dash"))
        self.assertEqual((dash["style"]["cap"], dash["style"]["join"]), ("round", "round"))
        self.assertNotEqual(dash["transform"][0], abs(dash["transform"][3]))             # el trazo estirado, como está
        im = self.nodes(doc, "image")[0]
        self.assertTrue(im["href"].startswith(self.res) and os.path.isfile(im["href"]))
        with Image.open(im["href"]) as px:
            self.assertAlmostEqual(px.getextrema()[3][1], 128, delta=2)                  # su opacidad va en la imagen
        self.assertIn("Capas apagadas", self.whats(rep, "failed"))
        self.assertIn("Líneas discontinuas", self.whats(rep, "changed"))
        self.assertEqual(self.whats(rep, "kept")["Degradados"], 3)
        c = VO.compare(doc, self.path, [0])[0]
        self.assertGreater(c["same"], .975)                                             # la foto de 2 × 2 px se suaviza al ampliarla
        self.assertGreater(c["ink"], .92)

    def test_ida_y_vuelta_de_vector(self):
        st = VM.style
        d = VM.new_document(600, 500, "Mío")
        L = d["root"]["children"][0]["children"]
        L += [VM.rect(20, 20, 200, 120, st=st(fill=VP.linear([{"o": 0, "c": "#FF2A6D"}, {"o": .4, "c": "#FFD166"}, {"o": 1, "c": "#2A6DFF"}], 0, 0, 1, 1))),
              VM.ellipse(400, 90, 120, 70, st(fill=VP.radial([{"o": 0, "c": "#FFFFFF"}, {"o": 1, "c": "#118844"}]), stroke="#000000", stroke_w=6)),
              VM.polygon(120, 300, 90, 5, .45, st=st(fill="#8844CC80", stroke="#221144", stroke_w=8, join="round", dash=[20, 12], cap="round")),
              VM.line(300, 200, 560, 350, st(fill=None, stroke="#E63946", stroke_w=14, cap="round")),
              VM.text("Texto de VECTOR", 40, 460, st(fill="#112233"), size=40, family="Georgia")]
        t = VM.rect(-40, -40, 80, 80, st=st(fill="#F4A261", stroke="#264653", stroke_w=10))
        t["transform"] = [1.6, .5, -.2, .6, 450, 430]
        L.append(t)
        d["artboards"].append(VM.artboard(700, 0, 300, 200))
        L.append(VM.rect(750, 40, 200, 120, 30, st=st(fill="#06D6A0")))
        p = os.path.join(self.dir, "v.pdf")
        VPD.export_pdf(d, p, bleed_mm=3, marks=True)
        doc, rep = VO.open_pdf(p, self.res)
        self.assertEqual(len(doc["artboards"]), 2)
        self.assertAlmostEqual(doc["artboards"][0]["w"], 600, delta=.8)                 # la mesa es la página cortada
        self.assertAlmostEqual(doc["artboards"][1]["h"], 200, delta=.8)
        self.assertFalse(rep.entries("failed"))
        for c in VO.compare(doc, p, [0, 1]):
            self.assertGreater(c["same"], .985, c)
            self.assertGreater(c["ink"], .95, c)
        ell = next(n for n in self.nodes(doc, "ellipse"))
        self.assertAlmostEqual(ell["rx"] / ell["ry"], 120 / 70, 2)

    def test_letras_sueltas_y_justificado(self):
        parts = b"BT /T1 20 Tf 1 0 0 1 10 100 Tm (B) Tj 1 0 0 1 24.44 100 Tm (oda) Tj 1 0 0 1 75 100 Tm (de) Tj 1 0 0 1 115 100 Tm (Ana) Tj ET " \
                b"BT /T1 20 Tf 1 0 0 1 10 60 Tm (Izquierda) Tj 1 0 0 1 220 60 Tm (Lejos) Tj ET " \
                b"BT /T1 20 Tf .866 .5 -.5 .866 150 120 Tm (Gira) Tj ET"
        doc, _ = self.open(PS.simple(parts))
        t = self.nodes(doc, "text")
        self.assertEqual([n["text"] for n in t], ["Boda de Ana", "Izquierda", "Lejos", "Gira"])
        self.assertGreater(t[0]["word_spacing"], 50)
        self.assertLess(abs(t[0].get("tracking", 0)), 30)
        self.assertAlmostEqual(np.degrees(np.arctan2(*t[3]["transform"][1::-1])), -30, 1)
        self.assertGreater(VO.compare(doc, self.path, [0])[0]["ink"], .8)
        back = VS.parse_svg(VS.to_svg(doc))                                            # el espacio entre palabras va y vuelve por SVG
        back = back[0] if isinstance(back, tuple) else back
        words = [n for n, _, _ in VM.walk(back) if n.get("text") == "Boda de Ana"]
        self.assertAlmostEqual(words[0]["word_spacing"], t[0]["word_spacing"], 0)

    def test_fuente_que_falta(self):
        data = PS.simple(b"BT /T1 30 Tf 20 80 Td (Hola que tal) Tj ET", res=b"/Font<</T1<</Type/Font/Subtype/Type1/BaseFont/RaraSans-Bold>>>>")
        doc, rep = self.open(data)
        self.assertFalse(self.nodes(doc, "text"))
        self.assertEqual(len(self.nodes(doc, "path")), 1)
        self.assertEqual(len(rep.missing), 1)
        self.assertIn("contornos", " ".join(rep.lines()))
        doc, rep = self.open(data, texts="edit")
        self.assertEqual(self.nodes(doc, "text")[0]["text"], "Hola que tal")
        self.assertIn("con otra fuente", " ".join(rep.lines()))
        doc, rep = self.open(PS.everything(), texts="outline")
        self.assertFalse(self.nodes(doc, "text"))
        self.assertGreater(VO.compare(doc, self.path, [0])[0]["same"], .975)

    def test_nombres_de_fuentes(self):
        inst = {IP._key(f): f for f in ("Arial", "Segoe UI", "Segoe UI Semibold", "Open Sans", "Times New Roman")}
        self.assertEqual(IP.font_of("ABCDEF+Arial-BoldItalicMT", "Arial", inst), ("Arial", 700, True, True))
        self.assertEqual(IP.font_of("OpenSans-Light", "", inst)[:2], ("Open Sans", 300))
        self.assertEqual(IP.font_of("SegoeUI-Semibold", "Segoe UI Semibold", inst), ("Segoe UI Semibold", 400, False, True))
        self.assertEqual(IP.font_of("TimesNewRomanPSMT", "", inst)[0], "Times New Roman")
        self.assertFalse(IP.font_of("Garabato-Regular", "Garabato", inst)[3])

    def test_paginas_giradas_y_con_corte(self):
        body = b"1 0 0 rg 10 10 60 30 re f 0 0 1 rg 200 150 40 30 re f"
        for rot in (0, 90, 180, 270):
            doc, _ = self.open(PS.simple(body, page=b"/Rotate %d/CropBox[5 5 290 195]/TrimBox[8 8 280 190]" % rot))
            w, h = 272 * IP.PT, 182 * IP.PT
            b = doc["artboards"][0]
            self.assertAlmostEqual(b["w"], h if rot % 180 else w, 2)
            c = VO.compare(doc, self.path, [0])[0]
            self.assertGreater(c["same"], .995, rot)

    def test_elegir_paginas(self):
        p = self.put(PS.simple(b"0 0 50 50 re f", pages=5))
        self.assertEqual(len(IP.info(p).pages), 5)
        self.assertEqual(IP.info(p).pages[0], (round(300 * 25.4 / 72, 2), round(200 * 25.4 / 72, 2)))
        doc, _ = VO.open_pdf(p, self.res, pages=[1, 3], fonts=FONTS)
        self.assertEqual([a["name"] for a in doc["artboards"]], ["Página 2", "Página 4"])
        a, b = doc["artboards"]
        self.assertGreater(b["x"], a["x"] + a["w"])
        with self.assertRaises(IP.PdfError):
            VO.open_pdf(p, self.res, pages=[77], fonts=FONTS)
        with self.assertRaises(IP.Cancelled):
            VO.open_pdf(p, self.res, fonts=FONTS, progress=lambda f, t: True)


class NoSePuede(Base):
    def test_contrasena(self):
        p = self.put(PS.locked(b"0 0 50 50 re f"))
        with self.assertRaises(IP.NeedsPassword) as e:
            IP.info(p)
        self.assertFalse(e.exception.wrong)
        with self.assertRaises(IP.NeedsPassword) as e:
            IP.info(p, "otra")
        self.assertTrue(e.exception.wrong)
        doc, _ = VO.open_pdf(p, self.res, password="clave", fonts=FONTS)
        self.assertEqual(len(self.nodes(doc, "rect")), 1)

    def test_ai(self):
        with self.assertRaisesRegex(IP.PdfError, "compatible con PDF"):
            IP.info(self.put(PS.ai_without_pdf(), "a.ai"))
        with self.assertRaisesRegex(IP.PdfError, "compatible con PDF"):
            IP.info(self.put(b"\x00\x01cosas", "c.ai"))
        for data, name in ((b"%!PS-Adobe-3.0 EPSF-3.0\n", "v.ai"), (b"\xc5\xd0\xd3\xc6" + bytes(40), "v.eps")):
            with self.assertRaisesRegex(IP.PdfError, "EPS"):
                IP.info(self.put(data, name))
        doc, rep = self.open(PS.everything(), "bueno.ai")
        self.assertEqual(IP.info(self.path).kind, "ai")
        self.assertIn("Illustrator", rep.fmt)
        self.assertTrue(any("Illustrator" in n for n in rep.notes))

    def test_danados_y_topes(self):
        for data in (b"", b"hola", b"%PDF-1.7\nroto", PS.everything()[:900]):
            with self.assertRaises(IP.PdfError):
                IP.info(self.put(data))
        old = IP.MAX_OBJECTS
        self.addCleanup(setattr, IP, "MAX_OBJECTS", old)
        IP.MAX_OBJECTS = 5
        doc, rep = self.open(PS.everything())                                          # demasiados: la página, como imagen
        self.assertEqual([n["type"] for n in self.nodes(doc) if n["type"] != "group"], ["image"])
        self.assertIn("Página entera", self.whats(rep, "changed"))
        self.assertGreater(VO.compare(doc, self.path, [0])[0]["same"], .97)
        IP.MAX_OBJECTS = old
        self.addCleanup(setattr, IP, "MAX_FILE", IP.MAX_FILE)
        IP.MAX_FILE = 100
        with self.assertRaisesRegex(IP.PdfError, "tope"):
            IP.info(self.path)

    def test_transparencia_que_no_se_lee(self):
        """Una forma que dice ser negra y opaca pero no pinta nada: oculta y dicho, nunca una mancha negra."""
        pdf = PS.build([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</ExtGState<</GS<</SMask"
                        b"<</S/Luminosity/G 5 0 R>>>>>>>>>>",
                        PS.stream(b"", b"q /GS gs 0 0 0 rg 20 20 100 100 re f Q 1 0 0 rg 150 20 100 100 re f"),
                        PS.stream(b"/Type/XObject/Subtype/Form/BBox[0 0 300 200]/Group<</S/Transparency/CS/DeviceGray>>",
                                  b"0 g 0 0 300 200 re f")])
        doc, rep = self.open(pdf)
        self.assertEqual([n.get("visible", True) for n in self.nodes(doc, "rect")], [False, True])
        self.assertTrue(self.whats(rep, "failed"))
        self.assertGreater(VO.compare(doc, self.path, [0])[0]["same"], .99)

    def test_nada_se_ejecuta_ni_se_enlaza(self):
        data = PS.simple(b"0 0 50 50 re f", page=b"/AA<</O<</S/JavaScript/JS(app.alert\\(1\\))>>>>"
                         b"/Annots[<</Type/Annot/Subtype/Link/Rect[0 0 9 9]/A<</S/URI/URI(http://127.0.0.1:9/)>>>>]")
        doc, rep = self.open(data)
        self.assertEqual(len(self.nodes(doc, "rect")), 1)
        self.assertIn("Comentarios, enlaces y campos de formulario", self.whats(rep, "failed"))


if __name__ == "__main__":
    unittest.main()
