"""G9: historial de Graphics con páginas compartidas (`graphics_history`) y en la ventana."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import graphics_engine as G  # noqa: E402
import graphics_history as GH  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import bench_graphics_history as BH  # noqa: E402


def design(pages=4):
    d = G.new_design(400, 300, name="H")
    for i in range(pages):
        if i:
            G.add_page(d)
        d["elements"].append(G.shape_el(d, "rect", x=10 * i, y=10, w=50, h=50))
    G.sync_page(d)
    return d


class SnapTest(unittest.TestCase):
    def test_shares_unchanged_pages(self):
        d = design()
        a = GH.snap(d)
        G.set_page(d, 2)
        d["elements"][0]["x"] += 5
        G.sync_page(d)
        b = GH.snap(d, a)
        self.assertEqual(GH.changed_pages(a, b), [2])
        for j in (0, 1, 3):
            self.assertIs(a.pages[j], b.pages[j])
        self.assertIs(a.meta, b.meta)
        self.assertLess(GH.size([a, b]), 2 * GH.size([a]))
        self.assertEqual(GH.snap(d, b), b, "sin cambios, el mismo paso")

    def test_roundtrip_and_page_moves(self):
        d = design()
        a = GH.snap(d)
        back = GH.load(a)
        self.assertEqual(back["pages"], d["pages"])
        self.assertNotIn("elements", back)
        d["pages"].append(d["pages"].pop(0))
        G.ensure_pages(d)
        b = GH.snap(d, a)
        self.assertIs(b.pages[-1], a.pages[0], "una página movida no se duplica")
        self.assertEqual(GH.changed_pages(a, b), [0, 1, 2, 3])

    def test_trim(self):
        d = design(2)
        st, last = [], None
        for k in range(10):
            d["name"] = f"n{k}"
            last = GH.snap(d, last)
            st.append(last)
        GH.trim(st, max_steps=5)
        self.assertEqual(len(st), 5)
        GH.trim(st, max_bytes=1)
        self.assertEqual(len(st), 1, "deja al menos uno")

    def test_bench_is_lighter(self):
        r = BH.run(steps=60, pages=12)
        self.assertLess(r["new_mb"], r["old_mb"] / 3)


class ViewTest(unittest.TestCase):
    def test_undo_redo_in_view(self):
        import graphics
        with tempfile.TemporaryDirectory() as cfg:
            v = graphics.GraphicsView(cfg)
            v.load_design(design())
            G.set_page(v.d, 3)
            v.canvas.set_page()
            v.rebuild()
            v.d["elements"][0]["x"] = 333
            v.commit()
            self.assertIsInstance(v._last, GH.Snap)
            G.set_page(v.d, 0)
            v.canvas.set_page()
            v.undo()
            self.assertEqual(v.d["page"], 3, "deshacer va a la página que cambia")
            self.assertEqual(v.d["elements"][0]["x"], 30)
            v.redo()
            self.assertEqual(v.d["pages"][3]["elements"][0]["x"], 333)
            tok = v.history_token()
            v.d["elements"][0]["x"] = 1
            v.commit()
            self.assertTrue(v.history_rollback(tok))
            self.assertEqual(v.d["pages"][3]["elements"][0]["x"], 333)
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()
