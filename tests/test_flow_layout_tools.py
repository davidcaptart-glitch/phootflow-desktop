"""FLOW: índice de contenidos, tablas y sugerencias de composición (sin interfaz)."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import flow_model as FM  # noqa: E402
import flow_suggest as SG  # noqa: E402
import flow_table as TB  # noqa: E402
import flow_text as FT  # noqa: E402
import flow_toc as TOC  # noqa: E402


def _doc_with_chapters(n=6):
    d = FM.new_document("Prueba")
    for k in range(n):
        j = FM.add_page(d)
        d["pages"][j]["section"] = f"Capítulo {k // 2 + 1}"
        el = FM.add_text(d, j, f"Artículo {k}", "title")
        FT.set_para_style(d, el, "titulo")
    return d


class TocTest(unittest.TestCase):
    def test_entries_in_order(self):
        d = _doc_with_chapters()
        ens = TOC.entries(d)
        self.assertEqual([e["text"] for e in ens][:3], ["Capítulo 1", "Artículo 0", "Artículo 1"])
        self.assertEqual(ens[0]["number"], FM.page_number(d, 1))
        self.assertEqual(len([e for e in ens if e["level"] == 1]), 3)

    def test_build_update_remove(self):
        d = _doc_with_chapters(40)
        info = TOC.build(d, 0)
        self.assertGreater(len(info["pages"]), 1, "un índice largo sigue en páginas nuevas")
        self.assertFalse(TOC.outdated(d))
        FM.add_page(d, 0)
        self.assertTrue(TOC.outdated(d), "una página delante cambia los números")
        TOC.update(d)
        self.assertFalse(TOC.outdated(d))
        n = len(d["pages"])
        TOC.remove(d)
        self.assertEqual(len(d["pages"]), n - (len(info["pages"]) - 1))
        self.assertFalse(any(e.get("toc") for pg in d["pages"] for e in pg["elements"]))

    def test_toc_text_not_listed_in_itself(self):
        d = _doc_with_chapters(4)
        TOC.build(d, 0)
        self.assertNotIn("Índice", [e["text"] for e in TOC.entries(d)])


class TableTest(unittest.TestCase):
    def setUp(self):
        self.d = FM.new_document("Prueba")
        self.t = TB.new_table(self.d, 0, [["A", "B"], ["1", "un texto bastante largo para varias líneas " * 3]])

    def test_elements_and_height(self):
        els = TB.elements(self.d, self.t["id"])
        self.assertEqual(len(els), 8)
        self.assertEqual(len({e["group"] for e in els}), 1)
        boxes = [e for e in els if e["type"] == "shape" and e["cell"][0] == 1]
        self.assertGreater(boxes[0]["h"], [e for e in els if e["type"] == "shape"][0]["h"])

    def test_rows_cols(self):
        tid = self.t["id"]
        TB.insert_row(self.d, tid)
        TB.insert_col(self.d, tid, 0)
        TB.set_cell(self.d, tid, 2, 0, "x")
        self.assertEqual(TB.to_rows(self.d, tid)[2][0], "x")
        self.assertAlmostEqual(sum(self.t["widths"]), 1.0)
        TB.remove_col(self.d, tid, 0)
        TB.remove_row(self.d, tid, 2)
        self.assertEqual(TB.to_rows(self.d, tid), [["A", "B"], ["1", self.t["rows"][1][1]]])

    def test_sync_and_prune(self):
        tid = self.t["id"]
        for e in TB.elements(self.d, tid):
            e["x"] += 20
            if e["type"] == "text" and e["cell"] == [0, 0]:
                e["text"] = "Nuevo"
        self.assertTrue(TB.sync_from_elements(self.d, tid))
        self.assertEqual(self.t["rows"][0][0], "Nuevo")
        FM.remove_elements(self.d, [e["id"] for e in TB.elements(self.d, tid)])
        self.assertEqual(TB.prune(self.d), 1)

    def test_from_sheet(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "datos.csv")
            with open(p, "w", encoding="utf-8") as f:
                f.write("Nombre;Precio\nÁlbum;450\nCopia;2\n")
            t = TB.from_sheet(self.d, 0, p)
        self.assertEqual(t["rows"][0], ["Nombre", "Precio"])
        self.assertEqual(len(t["rows"]), 3)


class SuggestTest(unittest.TestCase):
    def test_suggest_and_apply(self):
        d = FM.new_document("Prueba")
        sizes = {"v": (2000, 3000), "h1": (3000, 2000), "h2": (3000, 2000)}
        for p, x in zip(sizes, (50, 400, 750)):
            FM.add_frame(d, 0, x, 100, 300, 300, path=p)
        title = FM.add_text(d, 0, "Título", "title")
        title["y"] = FM.margins(d, 0)[0]
        size_of = sizes.get
        now = SG.current_loss(d, 0, size_of)
        sug = SG.suggest(d, 0, size_of)
        self.assertTrue(sug and sug[0]["loss"] <= sug[-1]["loss"])
        self.assertEqual(SG.apply(d, 0, sug[0]), 3)
        self.assertLessEqual(SG.current_loss(d, 0, size_of), now)
        for e in SG.frames(d, 0):
            self.assertGreaterEqual(e["y"], title["y"] + title["h"] - 1, "las fotos no tapan el título")

    def test_many_photos_grid(self):
        d = FM.new_document("Prueba")
        for k in range(7):
            FM.add_frame(d, 0, 10 * k, 10, 50, 50, path=f"p{k}")
        sug = SG.suggest(d, 0, lambda p: (3000, 2000))
        self.assertTrue(sug)
        self.assertTrue(all(len(s["boxes"]) == 7 for s in sug))


if __name__ == "__main__":
    unittest.main()
