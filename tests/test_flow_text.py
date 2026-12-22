"""Flow: marcos de texto enlazados (historias), reparto del texto, estilos de párrafo y de carácter, importar texto."""
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import flow_model as FM      # noqa: E402
import flow_render as FR     # noqa: E402
import flow_store as FS      # noqa: E402
import flow_text as FT       # noqa: E402
import graphics_engine as G  # noqa: E402
import production as PR      # noqa: E402

LONG = "\n".join(f"Párrafo {i}. " + "Texto de prueba para maquetar en columnas con palabras normales. " * 5
                 for i in range(80))


def _frames(doc, s):
    idx = FT._frame_index(doc)
    return [idx[f][1] for f in s["frames"]]


def _joined(doc, s):
    return "".join(f["text"] for f in _frames(doc, s)).replace("\n", "")


class StoryTest(unittest.TestCase):
    def test_place_flows_into_columns_and_pages_without_losing_text(self):
        d = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4")
        d["layout"]["columns"] = 2
        s = FT.place_story(d, 0, LONG)
        self.assertFalse(s["overflow"])
        self.assertGreater(len(d["pages"]), 1)
        self.assertEqual(len(s["frames"]), 2 * len(d["pages"]))       # un marco por columna
        self.assertEqual(_joined(d, s), LONG.replace("\n", ""))
        fr = _frames(d, s)
        self.assertEqual(fr[0]["align"], "justify")                   # estilo Cuerpo de imprenta
        self.assertAlmostEqual(fr[0]["size"], round(10 * d["dpi"] / 72, 1))
        for f in fr:                                                   # ningún marco crece: el texto pasa
            lays, h = G._text_layout(f)
            self.assertLessEqual(h, f["h"] + f["size"])
        # los marcos se pintan como textos normales: PDF de imprenta sin saber de historias
        tmp = tempfile.mkdtemp()
        self.assertTrue(PR.export_print_pdf(d, os.path.join(tmp, "r.pdf"), G.ImageCache(),
                                            PR.generic_profile())["ok"])

    def test_resize_reflows_and_overflow_is_reported(self):
        d = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4")
        s, fr = FT.new_story(d, 0, LONG[:3000], 100, 100, 800, 400)
        self.assertTrue(s["overflow"])
        issues = PR.preflight(d, PR.generic_profile(), G.ImageCache(), fonts={"segoe ui"})
        self.assertIn("overset", [i["code"] for i in issues if i["level"] == PR.ERROR])
        shown = s["shown"]
        fr["h"] = 2400
        FT.reflow(d)
        self.assertGreater(s["shown"], shown)
        fr["h"] = 20000
        FT.reflow(d)
        self.assertFalse(s["overflow"])
        self.assertEqual(fr["text"], LONG[:3000])

    def test_link_unlink_insert_and_delete(self):
        d = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4", pages=2)
        a = FM.add_text(d, 0, LONG[:2500], "body")
        a.update(x=100, y=100, w=700, h=500)
        b = FM.add_text(d, 1, "Texto suelto de b", "body")
        b.update(x=100, y=100, w=700, h=500)
        s = FT.link_frames(d, [a["id"], b["id"]])
        self.assertEqual(s["frames"], [a["id"], b["id"]])
        self.assertTrue(s["text"].endswith("\nTexto suelto de b"))     # lo que tenía b no se pierde
        self.assertTrue(b["text"])                                     # el texto continúa en la otra página
        c = G.base_el("text", 900, 100, 600, 300, text="")
        d["pages"][0]["elements"].append(c)
        FT.link_after(d, a["id"], c["id"])                             # se intercala entre a y b
        self.assertEqual(s["frames"], [a["id"], c["id"], b["id"]])
        FM.remove_elements(d, [c["id"]])                               # borrar un marco: el texto sigue
        self.assertEqual(s["frames"], [a["id"], b["id"]])
        self.assertEqual(_joined(d, s), s["text"][:s["shown"]].replace("\n", ""))
        FT.unlink_frame(d, b["id"])
        self.assertNotIn("story", b)
        self.assertEqual(b["text"], "")
        FT.unlink_frame(d, a["id"])                                    # el último se queda con todo
        self.assertEqual(a["text"], s["text"])
        self.assertFalse(d["stories"])
        with self.assertRaises(ValueError):
            FT.link_frames(d, [a["id"]])

    def test_copies_and_rich_runs(self):
        d = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4")
        runs = [{"t": "Inicio "}, {"t": "importante", "b": True}, {"t": " y el resto. " * 200}]
        text = "".join(r["t"] for r in runs)
        s, fr = FT.new_story(d, 0, text, 100, 100, 900, 600, runs=runs)
        j = FM.add_page(d, duplicate_of=0)
        copy = d["pages"][j]["elements"][-1]
        self.assertNotIn("story", copy)                                # la copia es un texto suelto
        self.assertEqual(s["frames"], [fr["id"]])
        self.assertEqual(G.text_runs(fr)[1], {"t": "importante", "b": True})
        FT.apply_char_style(s, 0, 6, FT.char_style(d, "destacado"))
        FT.apply_styles(d)
        self.assertEqual(G.text_runs(fr)[0]["cs"], "destacado")
        self.assertEqual(G.text_runs(fr)[0]["color"], "#F50D8A")


class StyleTest(unittest.TestCase):
    def test_paragraph_styles_inheritance_overrides_and_delete(self):
        d = FM.new_document("Folleto", FM.MULTIPAGE, "Revista A4")
        FT.ensure_styles(d)
        t = FM.add_text(d, 0, "Hola", "title")
        FT.set_para_style(d, t, "titulo")
        self.assertTrue(t["bold"])
        self.assertEqual(t["font"], "Segoe UI")                        # heredado de Cuerpo
        FT.para_style(d, "cuerpo")["font"] = "Georgia"
        FT.apply_styles(d)
        self.assertEqual(t["font"], "Georgia")                         # cambiar la base cambia el título
        FT.set_text_prop(d, t, "color", "#FF0000")                     # a mano: modificación local
        FT.para_style(d, "titulo")["color"] = "#00FF00"
        FT.apply_styles(d)
        self.assertEqual(t["color"], "#FF0000")
        FT.clear_overrides(d, t)
        self.assertEqual(t["color"], "#00FF00")
        mine = FT.new_para_style(d, "Entradilla", "titulo", size=60)
        FT.delete_style(d, "para", "titulo")
        self.assertEqual(mine["based_on"], "cuerpo")
        self.assertNotIn("pstyle", t)
        self.assertEqual(t["color"], "#00FF00")                        # se queda como estaba

    def test_story_style_and_brand(self):
        d = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4")
        s, fr = FT.new_story(d, 0, LONG[:800], 100, 100, 900, 2000)
        FT.set_para_style(d, s, "cita")
        self.assertEqual((fr["align"], fr["italic"]), ("center", True))
        FM.apply_brand(d, {"name": "M", "colors": ["#123456"], "fonts": {"title": "Georgia", "body": "Verdana"}})
        self.assertEqual(fr["font"], "Verdana")
        self.assertEqual(FT.para_style(d, "titulo")["font"], "Georgia")

    def test_screen_documents_get_page_relative_sizes(self):
        d = FM.new_document("Post", FM.CANVAS, w=1080, h=1080)
        st = FT.ensure_styles(d)
        body = FT.resolve_para(d, "cuerpo")
        self.assertAlmostEqual(body["size"], 0.035 * 1080, places=0)
        self.assertEqual(FT.ensure_styles(d), st)                      # no duplica


class ImportTest(unittest.TestCase):
    def test_txt_md_docx(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "a.txt")
        with open(p, "w", encoding="cp1252", newline="") as f:
            f.write("Año uno\r\nCanción")
        self.assertEqual(FT.read_text_file(p), ("Año uno\nCanción", None))
        p = os.path.join(tmp, "a.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# Título\n\nUn **gran** día y *algo* más.\n- punto")
        text, runs = FT.read_text_file(p)
        self.assertEqual(text, "Título\n\nUn gran día y algo más.\npunto")
        self.assertIn({"t": "gran", "b": True}, runs)
        self.assertIn({"t": "algo", "i": True}, runs)
        p = os.path.join(tmp, "a.docx")
        body = ('<w:document xmlns:w="w"><w:body><w:p><w:r><w:t>Hola </w:t></w:r><w:r><w:rPr><w:b/></w:rPr>'
                '<w:t>mundo</w:t></w:r></w:p><w:p><w:r><w:t xml:space="preserve">R&amp;D</w:t></w:r></w:p>'
                '</w:body></w:document>')
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", body)
        text, runs = FT.read_text_file(p)
        self.assertEqual(text, "Hola mundo\nR&D")
        self.assertIn({"t": "mundo", "b": True}, runs)


class ViewTest(unittest.TestCase):
    def test_panel_actions_editor_and_undo(self):
        import flow
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg, lambda: "")
        doc = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4")
        doc["layout"]["columns"] = 2
        v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
        self.assertTrue(FT.styles(v.doc)["para"])
        p = os.path.join(cfg, "art.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write(LONG)
        # lo mismo que place_text_file, sin su aviso modal
        text, runs = FT.read_text_file(p)
        s = FT.place_story(v.doc, 0, text, runs)
        v.canvas.sel = s["frames"][:1]
        v.commit("Colocar texto")
        v.refresh_props()
        self.assertTrue(v.story_row.isVisibleTo(v))
        self.assertFalse(v.p_text.isVisibleTo(v))
        pages = len(v.doc["pages"])
        # cambiar el tamaño desde el panel cambia todo el artículo y lo vuelve a repartir
        v.p_size.setValue(80)
        v._set_text_size()
        s = v.doc["stories"][s["id"]]
        self.assertTrue(all(f["size"] == 80 for f in _frames(v.doc, s)))
        self.assertEqual(s["over"].get("size"), 80)
        self.assertIn("+", v.p_pstyle.currentText())
        v._clear_over()
        self.assertNotEqual(_frames(v.doc, s)[0]["size"], 80)
        # editor de artículo: ida y vuelta con un estilo de carácter
        ed = flow.StoryEditor(v, s)
        c = ed.ed.textCursor()
        c.setPosition(0)
        from PySide6.QtGui import QTextCursor
        c.setPosition(8, QTextCursor.KeepAnchor)
        ed.ed.setTextCursor(c)
        ed.cs.setCurrentIndex(ed.cs.findData("negrita"))
        ed._apply_cs()
        t2, r2 = ed.result_text()
        self.assertEqual(t2, s["text"])
        self.assertEqual(r2[0], {"t": "Párrafo ", "b": True, "cs": "negrita"})
        # puertos: clic en la salida del último marco con texto desbordado → enlazar con un marco nuevo
        v.undo()
        v.undo()
        self.assertEqual(len(v.doc["pages"]), pages)
        s = next(iter(v.doc["stories"].values()))
        first = _frames(v.doc, s)[0]
        v.set_page(0)
        v.canvas.sel = [first["id"]]
        out = v.canvas._ports(first)[1].center()
        self.assertEqual(v.canvas.port_at(out)[0], "out")
        FT.unlink_frame(v.doc, _frames(v.doc, s)[1]["id"])
        v.canvas.linking = first["id"]
        v.canvas._link_click(flow.QPointF(10, 10), 0)
        st = FT.story_of(v.doc, first)
        self.assertEqual(st["frames"][1], v.canvas.sel[0])
        img = FR.render_page(v.doc, 0, v.cache, 0.1)
        self.assertFalse(img.isNull())


if __name__ == "__main__":
    unittest.main()
