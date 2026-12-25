"""Abrir PDF y AI en las ventanas de VECTOR, GRAPHICS y FLOW (vector_pdf_open_ui; D-431)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication

import pdf_samples as PS
import vector_model as VM
import vector_pdf_open_ui as VPO
from interchange import pdf as IP

app = QApplication.instance() or QApplication([])


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.cfg = os.path.join(t.name, "cfg")
        self.warns, self.reports = [], []
        for name, fn in (("SYNC", True), ("_warn", lambda _p, t: self.warns.append(t)),
                         ("_report", lambda _p, r: self.reports.append(r)),
                         ("_ask_password", mock.Mock(side_effect=AssertionError("contraseña"))),
                         ("_ask_pages", mock.Mock(side_effect=AssertionError("páginas"))),
                         ("_ask_missing", mock.Mock(side_effect=AssertionError("fuentes")))):
            p = mock.patch.object(VPO, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def put(self, data, name="Cartel.pdf"):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(data)
        return p


class Vector(Base):
    def setUp(self):
        super().setUp()
        import vector
        self.v = vector.VectorView(self.cfg)
        self.v.resize(1200, 800)
        self.addCleanup(self.v.deleteLater)

    def all(self, kind):
        return [n for n, _, _ in VM.walk(self.v.doc["root"]) if n.get("type") == kind]

    def test_abrir_y_soltar(self):
        p = self.put(PS.everything())
        with open(p, "rb") as f:
            before = f.read()
        self.assertTrue(self.v.open_path(p))
        self.assertTrue(self.v.path.endswith("Cartel.pfvector"))
        self.assertTrue(os.path.isfile(self.v.path))
        self.assertEqual([n["text"] for n in self.all("text")], ["Hola mundo", "otro"])
        self.assertTrue(any("Comparado con el PDF" in n for n in self.reports[0].notes))
        self.assertGreater(self.reports[0].check[0]["same"], .95)
        with open(p, "rb") as f:
            self.assertEqual(f.read(), before)
        VM.load(self.v.path)
        # con dibujo: soltar pone la página como un grupo, en un paso
        n, path = len(self.all("rect")), self.v.path
        self.v._files_dropped([self.put(PS.simple(b"1 0 0 rg 0 0 50 50 re f"), "logo.ai")], 500, 400)
        self.assertEqual((len(self.all("rect")), self.v.path), (n + 1, path))
        import vector_geom as VG
        b = VG.world_bbox(self.v.doc, self.v.canvas.sel[0])
        self.assertAlmostEqual((b[0] + b[2]) / 2, 500, 1)
        self.v.canvas.undo() if hasattr(self.v.canvas, "undo") else self.v.undo()
        self.assertEqual(len(self.all("rect")), n)

    def test_soltar_en_vacio_abre(self):
        self.v._files_dropped([self.put(PS.simple(b"0 0 50 50 re f"), "logo.pdf")], 0, 0)
        self.assertTrue(self.v.path.endswith("logo.pfvector"))

    def test_no_se_puede(self):
        path = self.v.path
        for data, name, word in ((b"%!PS-Adobe-3.0 EPSF-3.0", "a.eps", "EPS"), (PS.ai_without_pdf(), "a.ai", "compatible con PDF"), (b"nada", "a.pdf", "dañado")):
            self.assertFalse(self.v.open_path(self.put(data, name)))
            self.assertIn(word, self.warns[-1])
        self.assertEqual(self.v.path, path)
        self.assertFalse(self.reports)

    def test_contrasena_paginas_y_fuentes(self):
        asked = []
        with mock.patch.object(VPO, "_ask_password", lambda _p, _n, wrong: asked.append(wrong) or ("mal" if len(asked) < 2 else "clave")):
            self.assertTrue(self.v.open_path(self.put(PS.locked(b"0 0 50 50 re f"))))
        self.assertEqual(asked, [False, True])
        with mock.patch.object(VPO, "_ask_password", lambda *_a: None):
            self.assertFalse(self.v.open_path(self.put(PS.locked(b"0 0 50 50 re f"))))
        self.assertFalse(self.warns)
        many = self.put(PS.simple(b"0 0 50 50 re f", pages=4))
        with mock.patch.object(VPO, "_ask_pages", lambda _p, info, single, _pw: ([0, 2], "auto")):
            self.assertTrue(self.v.open_path(many))
        self.assertEqual([a["name"] for a in self.v.doc["artboards"]], ["Página 1", "Página 3"])
        rare = self.put(PS.simple(b"BT /T1 30 Tf 20 80 Td (Hola) Tj ET", res=b"/Font<</T1<</Type/Font/Subtype/Type1/BaseFont/RaraSans>>>>"))
        for how, kind in (("auto", "path"), ("edit", "text")):
            with mock.patch.object(VPO, "_ask_missing", lambda _p, _f: how):
                self.assertTrue(self.v.open_path(rare))
            self.assertEqual(len(self.all(kind)), 1)

    def test_accion_y_menu(self):
        import actions.bind as AB
        with mock.patch("vector.QFileDialog.getOpenFileName", return_value=(self.put(PS.simple(b"0 0 9 9 re f"), "x.pdf"), "")):
            self.assertTrue(AB.run("vector.file.open_pdf"))
        self.assertTrue(self.v.path.endswith("x.pfvector"))

    def test_ventana_de_paginas(self):
        p = self.put(PS.simple(b"0 0 50 50 re f", pages=20))
        d = VPO.PagesDialog(self.v, IP.info(p), False)
        self.assertEqual((d.pages(), d.edit.text()), ([0], "1"))
        d.set_pages(VPO.parse_pages("2-4, 7, 99", 20))
        self.assertEqual((d.pages(), d.edit.text()), ([1, 2, 3, 6], "2-4, 7"))
        d.set_pages([])
        self.assertFalse(d.ok.isEnabled())
        d.radios["outline"].setChecked(True)
        self.assertEqual(d.texts(), "outline")
        d.worker.run()
        im = d.list.item(3).icon().pixmap(150, 150).toImage()
        self.assertEqual(im.pixelColor(im.width() - 3, 3).name(), "#ffffff")
        d.done(0)
        self.assertEqual(VPO.parse_pages("3-", 5), [2, 3, 4])
        self.assertEqual(VPO.format_pages([4, 0, 1]), "1-2, 5")

    def test_en_un_hilo(self):
        with mock.patch.object(VPO, "SYNC", False):
            self.assertTrue(self.v.open_path(self.put(PS.everything(), "hilo.pdf")))
        self.assertTrue(self.v.path.endswith("hilo.pfvector"))


class OtrosModulos(Base):
    def test_graphics(self):
        import graphics
        g = graphics.GraphicsView(self.cfg)
        self.addCleanup(g.deleteLater)
        el = g.place_photo(self.put(PS.simple(b"1 0 0 rg 0 0 50 50 re f"), "logo.ai"))
        self.assertTrue(el["link"]["orig"].endswith("logo.pfvector"))
        self.assertTrue(os.path.isfile(el["link"]["orig"]))
        with mock.patch.object(VPO, "_ask_pages", lambda *_a: None):
            self.assertIsNone(g.place_pdf(self.put(PS.simple(b"0 0 9 9 re f", pages=3))))

    def test_flow(self):
        with mock.patch.object(VPO, "_ask_pages", lambda *_a: ([1], "auto")):
            out = VPO.with_drawings(None, [self.put(PS.simple(b"0 0 50 50 re f", pages=3)), "foto.jpg"], self.cfg)
        self.assertEqual(out[1], "foto.jpg")
        self.assertTrue(out[0].endswith("Cartel · página 2.pfvector"))
        import flow_assets as FA
        lib = FA.Library(self.cfg)
        self.assertEqual(lib.import_files(out[:1])[0]["kind"], "vector")


if __name__ == "__main__":
    unittest.main()
