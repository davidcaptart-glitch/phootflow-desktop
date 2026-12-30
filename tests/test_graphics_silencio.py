"""Ninguna orden de GRAPHICS se queda callada: si no hay nada que cambiar, lo dice y no apunta un paso vacío."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import graphics  # noqa: E402
import graphics_engine as G  # noqa: E402


class Silencio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.v = v = graphics.GraphicsView(os.path.join(self.tmp.name, "cfg"))
        self.addCleanup(v.deleteLater)
        self.els = [G.rect_el(v.d, w=80.0, h=80.0) if hasattr(G, "rect_el") else G.shape_el(v.d, "rect") for _ in range(3)]
        for i, e in enumerate(self.els):
            e.update(x=100.0 + 200 * i, y=100.0, w=80.0, h=80.0)
        v.d["elements"] += self.els
        v.rebuild()
        v.commit()

    def pick(self, *idx):
        self.v.rebuild(select=[self.els[i]["id"] for i in idx])

    def quiet(self, fn, words):
        n = len(self.v.undo_st)
        fn()
        self.assertEqual(len(self.v.undo_st), n)
        self.assertIn(words, self.v.saved_lbl.text())

    def test_nothing_to_do(self):
        v = self.v
        self.pick(0, 1, 2)
        self.quiet(lambda: v.align("top"), "Ya está alineado")
        self.quiet(lambda: v.distribute("h"), "mismo hueco")
        self.quiet(v.ungroup, "no es un grupo")
        self.pick(2)
        self.quiet(lambda: v.order("front"), "delante de todo")
        self.quiet(lambda: v.distribute("h"), "tres elementos")
        self.quiet(v.group, "dos elementos")
        self.quiet(lambda: v.text_wave(False), "Elige antes un texto")
        self.quiet(v.text_photo_out, "foto dentro")
        self.quiet(v.person_front_remove, "ninguna persona")
        self.quiet(v.redo, "rehacer")
        self.els[2]["locked"] = True
        self.quiet(lambda: v.align("left"), "bloqueado")
        self.pick()
        self.quiet(lambda: v.align("top"), "Elige antes")
        for fn in (v.remove_bg, v.remove_bg_group):
            self.quiet(fn, "Elige antes una foto")
        for fn in (lambda: v.text_style("b"), lambda: v.text_size(1.1), lambda: v.apply_text_fx("shadow"), v.outline_text):
            self.quiet(fn, "Elige antes un texto")
        for fn in (v.copy, v.duplicate, v.delete, v.toggle_lock):
            self.quiet(fn, "Elige antes algo")
        self.quiet(v.update_linked_vectors, "poner al día")
        said = []
        v._nothing = said.append
        v._template_unlock()
        v._template_undeliver()
        self.assertEqual(len(said), 2)
        v.mine.setCurrentItem(None)
        self.quiet(v.open_design, "uno de tus diseños")
        self.quiet(v.delete_design, "uno de tus diseños")


if __name__ == "__main__":
    unittest.main()
