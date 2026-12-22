"""Flow: texto que rodea objetos y combinación de datos (CSV/XLSX → documento con una versión por registro)."""
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import flow_merge as MG      # noqa: E402
import flow_model as FM      # noqa: E402
import flow_render as FR     # noqa: E402
import flow_store as FS      # noqa: E402
import flow_text as FT       # noqa: E402
import graphics_engine as G  # noqa: E402

TEXT = "\n".join(f"Párrafo {i}. " + "Un día de septiembre junto al mar se reunieron las familias. " * 5
                 for i in range(25))


class WrapTest(unittest.TestCase):
    def _doc(self):
        d = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4")
        d["layout"]["columns"] = 1
        s = FT.place_story(d, 0, TEXT, flow=False)
        return d, s, FT._frame_index(d)[s["frames"][0]][1]

    def test_lines_avoid_box_and_shape(self):
        d, s, fr = self._doc()
        shown = s["shown"]
        pic = FM.add_frame(d, 0, fr["x"] + fr["w"] / 2, fr["y"] + 200, fr["w"] / 2, 800)
        pic["wrap"] = "box"
        FT.reflow(d)
        self.assertLess(s["shown"], shown)                       # el objeto quita sitio al texto
        x0 = fr["w"] / 2 - FT.wrap_gap(d, pic)
        lays, _ = G._text_layout(fr)
        for lay in lays:
            for k in range(lay.lineCount()):
                ln = lay.lineAt(k)
                y = ln.y()
                if 200 - FT.wrap_gap(d, pic) < y < 1000:          # junto a la foto: no la pisa
                    self.assertLessEqual(ln.x() + ln.width(), x0 + 0.5)
        # forma: la elipse deja más sitio en sus extremos que en el centro
        pic["wrap"] = None
        e = FM.add_shape(d, 0, "ellipse", x=fr["x"] + fr["w"] * 0.4, y=fr["y"] + 200, w=fr["w"] * 0.6, h=900)
        e["wrap"] = "shape"
        FT.reflow(d)
        self.assertEqual(fr["wrap_ex"][0][4], 1)
        widths = {}
        lays, _ = G._text_layout(fr)
        for lay in lays:
            for k in range(lay.lineCount()):
                ln = lay.lineAt(k)
                widths[round(ln.y())] = ln.width()
        mid = min(widths, key=lambda y: abs(y - (200 + 450)))
        top = min(widths, key=lambda y: abs(y - 230))
        self.assertLess(widths[mid], widths[top])
        e["wrap"] = None
        FT.reflow(d)
        self.assertNotIn("wrap_ex", fr)
        self.assertEqual(s["shown"], shown)

    def test_line_jumps_below_full_width_object(self):
        d, s, fr = self._doc()
        band = FM.add_shape(d, 0, "rect", x=0, y=fr["y"] + 300, w=d["w"], h=400)
        band["wrap"] = "box"
        band["wrap_gap"] = 0
        FT.reflow(d)
        lays, _ = G._text_layout(fr)
        ys = [lay.lineAt(k).y() for lay in lays for k in range(lay.lineCount())]
        self.assertFalse([y for y in ys if 300 < y < 700 - 1])   # ninguna línea dentro de la franja
        self.assertTrue([y for y in ys if y >= 700])

    def test_loose_text_grows(self):
        d = FM.new_document("Folleto", FM.MULTIPAGE, "Revista A4")
        t = FM.add_text(d, 0, TEXT[:600], "body")
        t.update(x=100, y=100, w=1500)
        t["h"] = G.text_height(t)
        h0 = t["h"]
        sq = FM.add_shape(d, 0, "rect", x=800, y=100, w=900, h=300)
        sq["wrap"] = "box"
        FT.reflow(d)
        self.assertGreater(t["h"], h0)


class MergeTest(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.tmp = tempfile.mkdtemp()
        Image.new("RGB", (60, 40), "red").save(os.path.join(self.tmp, "ana.jpg"))
        with open(os.path.join(self.tmp, "datos.csv"), "w", encoding="cp1252", newline="") as f:
            f.write("Nombre;Equipo;Foto\r\nAna López;Rojo;ana.jpg\r\nLuis;Azul;falta.jpg\r\nEva;Verde;\r\n;;\r\n")

    def test_read_csv_and_xlsx(self):
        cols, rows = MG.read_table(os.path.join(self.tmp, "datos.csv"))
        self.assertEqual(cols, ["Nombre", "Equipo", "Foto"])
        self.assertEqual(len(rows), 3)                               # fila vacía fuera
        self.assertEqual(rows[0]["Nombre"], "Ana López")
        p = os.path.join(self.tmp, "d.xlsx")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("xl/sharedStrings.xml", '<sst><si><t>Nombre</t></si><si><t>Dorsal</t></si>'
                                               '<si><t>Ana &amp; Eva</t></si></sst>')
            z.writestr("xl/worksheets/sheet1.xml",
                       '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
                       '</row><row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>7.0</v></c></row>'
                       '<row r="3"><c r="B3" t="inlineStr"><is><t>12</t></is></c></row></sheetData></worksheet>')
        cols, rows = MG.read_table(p)
        self.assertEqual(cols, ["Nombre", "Dorsal"])
        self.assertEqual(rows, [{"Nombre": "Ana & Eva", "Dorsal": "7"}, {"Nombre": "", "Dorsal": "12"}])

    def _template(self):
        d = FM.new_document("Credencial", FM.MULTIPAGE, "Revista A4")
        t = FM.add_text(d, 0, "Hola {{ nombre }}, equipo {{Equipo}} {{Sin columna}}", "title")
        t.update(x=60, y=60, w=600)
        t["runs"] = [{"t": "Hola "}, {"t": "{{ nombre }}", "b": True}, {"t": t["text"][len("Hola {{ nombre }}"):]}]
        f = FM.add_frame(d, 0, 60, 400, 300, 300)
        f["field"] = "Foto"
        return d, t

    def test_one_record_per_page_and_fields(self):
        d, t = self._template()
        cols, rows = MG.read_table(os.path.join(self.tmp, "datos.csv"))
        self.assertEqual(MG.check(d, cols), ["sin columna"])
        nd, warns = MG.merge(d, rows, self.tmp)
        self.assertEqual(len(nd["pages"]), 3)
        self.assertNotEqual(nd["id"], d["id"])
        txt = [e for e in nd["pages"][0]["elements"] if e["type"] == "text"][0]
        self.assertEqual(txt["text"], "Hola Ana López, equipo Rojo {{Sin columna}}")
        self.assertEqual(G.text_runs(txt)[1], {"t": "Ana López", "b": True})   # el formato del campo se queda
        img = [e for e in nd["pages"][0]["elements"] if e["type"] == "image"][0]
        self.assertEqual(nd["assets"][img["asset"]]["path"], os.path.join(self.tmp, "ana.jpg"))
        self.assertTrue(any("falta.jpg" in w for w in warns))
        self.assertTrue(any("sin columna" in w for w in warns))
        self.assertIn("{{ nombre }}", t["text"])                     # la plantilla no se toca
        ids = [e["id"] for pg in nd["pages"] for e in pg["elements"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(FR.render_page(nd, 0, G.ImageCache(), 0.1).isNull())

    def test_grid_of_records_and_stories(self):
        d, _ = self._template()
        s, fr = FT.new_story(d, 0, "Querido {{Nombre}}:\n" + "Gracias por venir. " * 30, 60, 800, 500, 400)
        cols, rows = MG.read_table(os.path.join(self.tmp, "datos.csv"))
        nd, _ = MG.merge(d, rows, self.tmp, cols=2, grid_rows=2)
        self.assertEqual(len(nd["pages"]), 1)
        texts = [e for e in nd["pages"][0]["elements"] if e["type"] == "text" and not e.get("story")]
        t, r, b, lm = FM.margins(d, 0)
        cw = (d["w"] - lm - r) / 2
        self.assertEqual(sorted(round(e["x"] - 60, 1) for e in texts), [0, 0, round(cw, 1)])
        self.assertEqual(len(nd["stories"]), 3)                       # un artículo por registro
        for st in nd["stories"].values():
            self.assertTrue(st["text"].startswith("Querido "))
            self.assertEqual(len(st["frames"]), 1)
        self.assertIn("Querido Luis:", [st["text"].split("\n")[0] for st in nd["stories"].values()])
        FM.add_page(d)
        with self.assertRaises(ValueError):                           # varios por página: una sola plantilla
            MG.merge(d, rows, self.tmp, pages=[0, 1], cols=2)

    def test_dialog_creates_and_opens_document(self):
        import flow
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg, lambda: "")
        d, _ = self._template()
        v.load_doc(d, FS.doc_path(cfg, d["id"]))
        dlg = flow.MergeDialog(v)
        dlg.load(os.path.join(self.tmp, "datos.csv"))
        self.assertIn("3 página", dlg.summary.text())
        dlg.cols.setValue(3)
        self.assertIn("1 página", dlg.summary.text())
        dlg.run()
        self.assertEqual(len(dlg.result_doc["pages"]), 1)


if __name__ == "__main__":
    unittest.main()
