"""Textos y cotas de un plano DXF en Vector: sitio, alto, giro, alineación, letra e informe. Archivos escritos aquí."""
import math
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import vector_model as VM
import vector_render as VR
import vector_technical as VTE
import vector_technical_dxf as VX
import vector_technical_text as VTX
from sketch2d import cadtext as CT
from sketch2d import dxf as D

app = QApplication.instance() or QApplication([])
PX = VTE.PX_PER_MM


def tags(kind, **k):
    return "".join(f"{a}\n{b}\n" for a, b in [(0, kind)] + [(int(c.strip("_")), v) for c, v in k.items()])


def dxf(ents, blocks="", tables="", units=4):
    return ("0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n%d\n0\nENDSEC\n" % units
            + (f"0\nSECTION\n2\nTABLES\n{tables}0\nENDSEC\n" if tables else "")
            + (f"0\nSECTION\n2\nBLOCKS\n{blocks}0\nENDSEC\n" if blocks else "") + f"0\nSECTION\n2\nENTITIES\n{ents}0\nENDSEC\n0\nEOF\n")


LINE = tags("LINE", _8="Pieza", _10=0, _20=0, _11=100, _21=50)
STYLES = tags("STYLE", _2="Taller", _3="simplex.shx") + tags("STYLE", _2="Rotulo", _3="miletra.ttf")


class TextsTest(unittest.TestCase):
    def open(self, *a, families=("Segoe UI", "Mi Letra", "miletra"), **k):
        sk, rep = D.parse(dxf(*a, **k))
        rep["fonts"] = VTX.font_plan(rep, families)
        doc = VX.build_document(sk, rep, "x")
        return doc, rep, [n for n, _, _ in VM.walk(doc["root"]) if n["type"] == "text"]

    def mm(self, doc, x, y):
        o = VTE.technical_layers(doc)[0]["sketch_meta"]["origin"]
        return o[0] + x * PX, o[1] - y * PX

    def box(self, n):
        from PySide6.QtGui import QTransform
        return QTransform(*n["transform"]).map(VR.text_qpath(n)).boundingRect()

    def test_height_place_and_alignment(self):
        ents = LINE + tags("TEXT", _8="Rótulos", _10=10, _20=20, _40=5, _1="HHH") \
            + tags("TEXT", _8="Rótulos", _10=0, _20=0, _11=50, _21=20, _40=5, _1="HHH", _72=2, _73=3) \
            + tags("TEXT", _8="Rótulos", _10=0, _20=0, _11=50, _21=20, _40=5, _1="HHH", _72=1, _73=2)
        doc, rep, (a, b, c) = self.open(ents)
        x, y = self.mm(doc, 10, 20)
        r = self.box(a)
        self.assertAlmostEqual(r.height(), 5 * PX, delta=0.3)                # el alto de un plano es el de las mayúsculas
        self.assertAlmostEqual(r.bottom(), y, delta=0.3)
        self.assertEqual((a["x"], a["transform"]), (x, list(VM.IDENTITY)))     # derecho: sin matriz
        x, y = self.mm(doc, 50, 20)
        r = self.box(b)                                                      # arriba a la derecha
        self.assertAlmostEqual(r.top(), y, delta=0.3)
        self.assertLess(abs(r.right() - x), 2.5)
        r = self.box(c)
        self.assertAlmostEqual(r.center().y(), y, delta=0.3)
        self.assertAlmostEqual(r.center().x(), x, delta=1.0)
        self.assertEqual([L["name"] for L in VM.layers(doc)], ["Rótulos", "Pieza"])
        self.assertEqual(rep["skipped"], {})

    def test_turned_mirrored_and_fitted(self):
        blk = tags("BLOCK", _2="B", _10=0, _20=0) + tags("TEXT", _8="0", _10=0, _20=0, _40=2, _1="L") + tags("ENDBLK")
        ents = LINE + tags("TEXT", _8="0", _10=10, _20=10, _40=5, _1="HH", _50=90) \
            + tags("TEXT", _8="0", _10=0, _20=0, _11=60, _21=0, _40=5, _1="HHH", _72=5) \
            + tags("INSERT", _8="0", _2="B", _10=30, _20=30, _41=-2, _42=2)
        doc, _, ns = self.open(ents, blk)
        up, fit, mir = ns
        r = self.box(up)
        x, y = self.mm(doc, 10, 10)
        self.assertAlmostEqual(r.right(), x, delta=0.3)                       # girado a la izquierda: crece hacia arriba
        self.assertGreater(r.height(), r.width())
        self.assertLessEqual(r.bottom(), y + 0.01)
        r = self.box(fit)
        self.assertAlmostEqual(r.width() / PX, 60, delta=6)       # lo que avanza, con el aire de los lados
        self.assertAlmostEqual(r.height(), 5 * PX, delta=0.3)
        self.assertLess(mir["transform"][0], 0)                              # un bloque en espejo da el texto en espejo
        self.assertAlmostEqual(self.box(mir).height(), 4 * PX, delta=0.3)

    def test_mtext_codes_lines_and_box(self):
        m = CT.mtext(r"{\fMi Letra|b1|i0|c0|p34;\H2x;Eje %%c20 \S+0,1^-0,2;}\Pdos\~tres \{a\} \U+00B1 {\fOtra|b0|i0;fin}")
        self.assertEqual(m["text"], "Eje Ø20 +0,1 -0,2\ndos tres {a} ± fin")
        self.assertEqual((m["family"], m["bold"], m["scale"], m["mixed"]), ("Mi Letra", True, 2.0, True))
        self.assertEqual(CT.mtext(r"\S1/2;")["text"], "1/2")
        ents = LINE + tags("MTEXT", _8="0", _10=0, _20=40, _40=3, _41=30, _71=1, _3="uno dos ", _1="tres cuatro cinco seis", _7="Rotulo")
        doc, rep, (n,) = self.open(ents, "", STYLES)
        self.assertEqual(n["text"].replace("\n", " "), "uno dos tres cuatro cinco seis")
        self.assertIn("\n", n["text"])
        self.assertLessEqual(self.box(n).width(), 31 * PX)
        self.assertAlmostEqual(self.box(n).top(), self.mm(doc, 0, 40)[1], delta=1.5)
        self.assertEqual(n["family"], "miletra")

    def test_the_report_says_which_letters_change(self):
        ents = LINE + tags("TEXT", _8="0", _10=0, _20=0, _40=5, _1="A", _7="Taller") + tags("TEXT", _8="0", _10=0, _20=0, _40=5, _1="B", _7="Rotulo") \
            + tags("ATTRIB", _8="0", _10=0, _20=0, _40=5, _1="oculto", _70=1) + tags("ATTRIB", _8="0", _10=0, _20=0, _40=5, _1="PLANO 7", _7="Rotulo") \
            + tags("TEXT", _8="0", _10=0, _20=0, _1="sin alto")
        sk, rep = D.parse(dxf(ents, "", STYLES))
        rep["fonts"] = VTX.font_plan(rep, ("Segoe UI", "miletra"))
        doc = VX.build_document(sk, rep, "x")
        b = VX.report_blocks(sk, rep)
        self.assertIn(("Textos", "2"), b["exact"])
        self.assertEqual([x for x in b["approx"] if "simplex.shx" in x[0]][0][1], "1")
        self.assertIn(("Textos (TEXT)", "1"), b["missing"])                   # sin alto no se puede poner, y se dice
        self.assertIn("3 textos van como texto.", VX.save_preview(doc)["ok"])

    def test_a_dimension_is_drawn_apart_from_the_piece(self):
        blk = tags("BLOCK", _2="*D1", _10=0, _20=0) + tags("LINE", _8="0", _10=0, _20=60, _11=100, _21=60) \
            + tags("SOLID", _8="0", _10=0, _20=60, _11=3, _21=61, _12=3, _22=59, _13=3, _23=59) \
            + tags("POINT", _8="Defpoints", _10=0, _20=0) + tags("MTEXT", _8="0", _10=50, _20=62, _40=3, _71=8, _1="100") + tags("ENDBLK")
        dim = dict(_8="Medidas", _70=0, _10=0, _20=60, _13=0, _23=0, _14=100, _24=0, _42=100)
        doc, rep, (n,) = self.open(LINE + tags("DIMENSION", _2="*D1", **dim) + tags("DIMENSION", **dim), blk)
        self.assertEqual([L["name"] for L in VM.layers(doc)], ["Pieza", "Cotas"])
        lay = VM.layers(doc)[1]
        self.assertFalse(VTE.is_technical(lay))                              # sus líneas no son contorno de la pieza
        (g,) = lay["children"]
        self.assertEqual((g["name"], n["text"], sorted(x["type"] for x in g["children"])), ("Cota 100", "100", ["line", "path", "text"]))
        x, y = self.mm(doc, 50, 62)
        self.assertAlmostEqual(self.box(n).bottom(), y, delta=0.3)
        self.assertAlmostEqual(self.box(n).center().x(), x, delta=1.0)
        sk = VX.drawing_sketch(doc)[0]
        self.assertEqual((sum(e["type"] == "line" for e in sk["entities"]), len(sk["dims"])), (1, 2))
        b = VX.report_blocks(sk, rep)
        self.assertIn(("Cotas, dibujadas con su número", "1"), b["exact"])
        self.assertTrue(any("se guardan como dato" in x for x, _ in b["approx"]))
        a = doc["artboards"][0]
        self.assertGreaterEqual(a["h"] / PX, 62)                             # la mesa llega a las cotas

    def again(self, doc, families=("Segoe UI", "Mi Letra", "miletra", "Arial")):
        """Guardarlo en DXF y volver a abrirlo."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "x.dxf")
        out = VX.save(doc, p)
        sk, rep = D.read(p)
        rep["fonts"] = VTX.font_plan(rep, families)
        with open(p, "rb") as f:
            raw = f.read().decode("cp1252")
        return VX.build_document(sk, rep, "x"), rep, out, raw

    def seen(self, doc):
        """Dónde cae cada texto, en mm desde el cero de la capa."""
        from PySide6.QtGui import QTransform
        o = VTE.technical_layers(doc)[0]["sketch_meta"]["origin"]
        out = []
        for n, par, _ in VM.walk(doc["root"]):
            if n["type"] == "text":
                r = QTransform(*n["transform"]).map(VR.text_qpath(n)).boundingRect()
                out.append((n["text"], *(round(v, 1) for v in ((r.left() - o[0]) / PX, (o[1] - r.top()) / PX, r.width() / PX, r.height() / PX))))
        return sorted(out)

    def test_texts_go_back_to_the_dxf(self):
        blk = tags("BLOCK", _2="B", _10=0, _20=0) + tags("TEXT", _8="0", _10=0, _20=0, _40=2, _1="Lado") + tags("ENDBLK")
        ents = LINE + tags("TEXT", _8="Rótulos", _10=10, _20=20, _40=5, _1="%%c20 %%d ^  Ω 100 %%% ñ", _50=30, _7="Taller") \
            + tags("TEXT", _8="Rótulos", _10=0, _20=0, _11=50, _21=20, _40=5, _1="Derecha", _72=2, _73=3, _7="Rotulo") \
            + tags("TEXT", _8="0", _10=0, _20=0, _11=60, _21=0, _40=5, _1="Ancho", _72=5) \
            + tags("INSERT", _8="0", _2="B", _10=30, _20=30, _41=-2, _42=2) \
            + tags("MTEXT", _8="0", _10=0, _20=40, _40=3, _71=5, _1=r"{\fArial|b1|i1;una\Pdos}")
        doc, rep, _ = self.open(ents, blk, STYLES, families=("Segoe UI", "Mi Letra", "miletra", "Arial"))
        doc2, rep2, out, raw = self.again(doc)
        self.assertEqual((out["texts"], rep2["skipped"]), (6, {}))
        a = [x for x in self.seen(doc) if "\n" not in x[0]]
        b = [x for x in self.seen(doc2) if x[0] not in ("una", "dos")]
        self.assertEqual([x[0] for x in a], [x[0] for x in b])
        self.assertIn("Ø20 ° ^ Ω 100 % ñ", [x[0] for x in b])
        for x, y in zip(a, b):
            for p, q in zip(x[1:], y[1:]):
                self.assertAlmostEqual(p, q, delta=0.05, msg=x[0])
        two = {n["text"]: n for n, _, _ in VM.walk(doc2["root"]) if n["type"] == "text"}
        self.assertEqual((two["una"]["family"], two["una"]["weight"], two["una"]["italic"]), ("Arial", 700, True))
        self.assertIn("simplex.shx", raw)                                    # la letra que pedía el plano, no la que la sustituye aquí
        self.assertEqual(self.seen(doc2), self.seen(self.again(doc2)[0]))     # y otra vez, igual

    def test_dimensions_go_back_as_dimensions_until_touched(self):
        blk = tags("BLOCK", _2="*D1", _10=0, _20=0) + tags("LINE", _8="0", _10=0, _20=60, _11=100, _21=60) \
            + tags("SOLID", _8="0", _10=0, _20=60, _11=3, _21=61, _12=3, _22=59, _13=3, _23=59) \
            + tags("MTEXT", _8="0", _10=50, _20=62, _40=3, _71=8, _1="100") + tags("ENDBLK")
        doc, rep, _ = self.open(LINE + tags("DIMENSION", _2="*D1", _8="Medidas", _70=0, _10=0, _20=60, _13=0, _23=0, _14=100, _24=0, _42=100), blk)
        self.assertIn("Una cota va como cota, con su número.", VX.save_preview(doc)["ok"])
        doc2, rep2, out, raw = self.again(doc)
        self.assertEqual((out["dims"], out["dims_skipped"], raw.count("\nDIMENSION\n")), (1, 0, 1))
        (g,) = VM.layers(doc2)[-1]["children"]
        self.assertEqual((g["name"], g["cad"]["layer"], g["cad"]["dim"]["value"]), ("Cota 100", "Medidas", 100.0))
        self.assertEqual(self.seen(doc), self.seen(doc2))
        self.assertEqual(self.seen(self.again(doc2)[0]), self.seen(doc2))
        next(n for n in g["children"] if n["type"] == "text")["text"] = "120"   # retocada: vale lo que se ve
        self.assertTrue(any("retocada" in x for x in VX.save_preview(doc2)["approx_lines"]))
        doc3, rep3, out, raw = self.again(doc2)
        self.assertEqual((out["dims"], raw.count("\nDIMENSION\n"), rep3["dims"]), (1, 0, 1))
        (g,) = VM.layers(doc3)[-1]["children"]
        self.assertEqual((g["name"], VTE.is_technical(VM.layers(doc3)[-1]), g["cad"]["kind"]), ("Cota 120", False, "dim"))
        VM.layers(doc3)[-1]["visible"] = False                                # lo que no se ve no se guarda
        self.assertEqual(self.again(doc3)[2]["dims"], 0)

    def test_arrows_with_a_note(self):
        style = tags("DIMSTYLE", _2="Taller", _41=2, _40=2)
        lead = "0\nLEADER\n8\nNotas\n3\nTaller\n71\n1\n40\n9\n10\n10\n20\n10\n10\n40\n20\n50\n10\n50\n20\n50\n"
        multi = ("0\nMULTILEADER\n8\nNotas\n300\nCONTEXT_DATA{\n40\n1\n41\n3\n140\n4\n304\nPulido\n12\n80\n22\n60\n13\n1\n23\n0\n43\n0\n171\n1\n"
                 "302\nLEADER{\n10\n70\n20\n60\n11\n1\n21\n0\n40\n5\n304\nLEADER_LINE{\n10\n60\n20\n20\n305\n}\n303\n}\n301\n}\n")
        doc, rep, ns = self.open(LINE + lead + multi, "", style)
        self.assertEqual((rep["leaders"], rep["skipped"], [n["text"] for n in ns]), (2, {}, ["Pulido"]))
        a, b = rep["dim_draw"]
        self.assertEqual((len(a["ents"]), len(b["ents"])), (2, 2))
        self.assertAlmostEqual(math.dist(a["fills"][0][0], a["fills"][0][1]), 4 * math.hypot(1, 1 / 6), places=6)      # la punta de su estilo: 2 × 2
        self.assertEqual(b["ents"][-1]["b"], [75.0, 60.0])                     # el tramo recto hasta el texto
        self.assertIn(("Flechas con nota", "2"), VX.report_blocks(D.M.new_sketch("mm"), rep)["exact"])
        self.assertEqual([L["name"] for L in VM.layers(doc)], ["Pieza", "Cotas"])
        doc2, rep2, out, _ = self.again(doc)
        self.assertEqual((out["leaders"], rep2["leaders"], out["dims"]), (2, 2, 0))
        self.assertEqual(self.seen(doc), self.seen(doc2))
        for bad in ("0\nLEADER\n8\n0\n", "0\nMULTILEADER\n8\n0\n302\nLEADER{\n10\nnan\n20\n1\n", "0\nLEADER\n10\n1\n10\n2\n20\n3\n"):
            self.open(LINE + bad)

    def test_the_paper_sheet_is_not_mixed_with_the_model(self):
        sheet = tags("LINE", _67=1, _8="0", _10=0, _20=0, _11=9, _21=9)
        sk, rep = D.parse(dxf(LINE + sheet))
        self.assertEqual(sum(e["type"] == "line" for e in sk["entities"]), 1)
        self.assertIn("presentaciones", rep["notes"][-1])
        self.assertEqual(sum(e["type"] == "line" for e in D.parse(dxf(sheet))[0]["entities"]), 1)

    def test_the_object_inside_a_2018_text_is_not_read_as_the_text(self):
        inside = "101\nEmbedded Object\n70\n1\n10\n1\n20\n0\n11\n0\n21\n1500\n40\n9\n"
        long = "101\nEmbedded Object\n10\n10\n20\n30\n40\n5\n41\n110\n71\n1\n1\nVER\\PDETALLE 4\n44\n1\n"
        attr = dict(_8="Datos", _10=10, _20=25, _40=5, _1="", _2="NOTA")
        doc, rep, ns = self.open(LINE + tags("MTEXT", _8="0", _10=0, _20=20, _40=5, _71=1, _1="Recto") + inside
                                 + tags("ATTRIB", _70=0, **attr) + long + tags("ATTRIB", _70=1, **attr) + long)
        a, b = sorted(ns, key=lambda n: n["text"])
        self.assertEqual((a["text"], a["transform"], b["text"]), ("Recto", list(VM.IDENTITY), "VER\nDETALLE 4"))
        self.assertAlmostEqual(self.box(a).top(), self.mm(doc, 0, 20)[1], delta=1.0)
        self.assertEqual([L["name"] for L in VM.layers(doc)][0], "Datos")

    def test_a_huge_angle_does_not_hang(self):
        e = dict(_8="0", _10=0, _20=0, _11=10, _21=0, _40=0.5)
        sk, rep = D.parse(dxf(LINE + tags("ELLIPSE", _41="1e300", _42=0, **e) + tags("ELLIPSE", _41=1, _42="-1e17", **e) + tags("ELLIPSE", _41=7, _42=1, **e)))
        self.assertEqual((rep["skipped"], sum(x["type"] == "ellipse" for x in sk["entities"])), ({"Números no válidos": 2}, 1))
        from sketch2d import geom as GE
        for t0, t1 in ((1e300, 0.0), (0.0, -1e17), (3.0, 3.0), (7.0, 1.0)):
            GE.Ellipse((0, 0), (1, 0), 0.5, t0, t1)
        self.assertTrue(GE.Ellipse((0, 0), (1, 0), 0.5, 3.0, 3.0).closed)

    def test_broken_texts_never_break(self):
        for s in ("\\", "\\S", "\\H;", "\\fsin fin", "{{{", "\\U+ZZZZ", "%%", "%%9", "^J^J", "\\S1", "\\M+1", "\\A1;x" * 500):
            CT.mtext(s)
        doc, rep, ns = self.open(LINE + tags("TEXT", _8="0", _10="nan", _20=0, _40=5, _1="A") + tags("TEXT", _8="0", _10=0, _20=0, _40=-5, _1="A"))
        self.assertEqual((ns, rep["skipped"]), ([], {"Números no válidos": 1}))
        self.assertTrue(math.isfinite(doc["artboards"][0]["w"]))


if __name__ == "__main__":
    unittest.main()
