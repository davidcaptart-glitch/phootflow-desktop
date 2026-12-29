"""«Tamaños» en la ventana de FORMS: la tabla, comprobar, guardar todos y pasar de uno a otro."""
import os
import tempfile
import unittest
from unittest import mock

from forms import doc as D
from forms import sizes as SZ
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_sizes import piece


@unittest.skipUnless(P.HAS, P.WHY)
class Tabla(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:                       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def start(self):
        got = piece()
        self.w.change("Caja", lambda p: p.update({k: got[k] for k in ("features", "params", "next")}), True)
        self.idle()
        d = self.w.sizes_dialog()
        self.addCleanup(lambda: d.isVisible() and d.reject())
        return d

    def done(self, d):
        for _k in range(400):
            V.wait(50)
            if not d.busy and not self.w.busy:
                return
        self.fail("no acaba")

    def test_the_table(self):
        w, d = self.w, self.start()
        d.add()
        d.table.item(1, 0).setText("Grande")
        d.table.item(1, 1).setText("25,5")
        d.table.item(1, 2).setText("no existe")                # no vale: se dice y se queda lo de antes
        self.assertTrue(d.say.text())
        self.assertEqual(d.table.item(1, 2).text(), "alto * 2")
        cut = w.part["features"][-1]["id"]
        next(a for a in d.ops_menu().actions() if a.text() == w.op_name(cut)).setChecked(False)
        self.assertEqual(d.table.item(1, 3).text(), w.op_name(cut))
        d.check()
        self.done(d)
        self.assertEqual([d.table.item(i, 4).text() for i in (0, 1)], ["40 × 30 × 10 mm", "40 × 30 × 25,5 mm"])
        self.assertNotIn("sizes", w.part)                      # la pieza, sin tocar
        d.use()
        self.idle()
        self.assertEqual((w.part["sizes"]["now"], D.values(w.part)["alto"], w.s.failed), ("t2", 25.5, []))
        self.assertAlmostEqual(w.s.shown["bodies"][0]["volume"], 40 * 30 * 25.5, 3)
        # y desde el panel, de uno a otro
        w.select("")
        self.idle()
        self.assertEqual(w.ui.size_box.currentText(), "Grande")
        w.ui.size_box.activated.emit(0)
        self.idle()
        self.assertAlmostEqual(w.s.shown["bodies"][0]["volume"], 40 * 30 * 10 - 100 * 10, 3)
        w.undo()
        self.idle()
        self.assertEqual(w.part["sizes"]["now"], "t2")

    def test_save_them_all(self):
        d = self.start()
        d.add()
        d.table.item(1, 0).setText("L")
        d.table.item(1, 1).setText("20")
        with tempfile.TemporaryDirectory() as t:
            self.w._format = lambda: ".stl"
            name = self.w.file_doc()["name"]
            open(os.path.join(t, f"{name} - L.stl"), "w").close()                          # el que ya estaba no se pisa
            with mock.patch("forms_sizes_ui.QFileDialog.getExistingDirectory", return_value=t):
                d.save_all()
            self.done(d)
            self.assertEqual(sorted(os.listdir(t)), sorted([f"{name} - L (2).stl", f"{name} - L.stl", f"{name} - Normal.stl"]))
            self.assertEqual(os.path.getsize(os.path.join(t, f"{name} - L.stl")), 0)
        d.keep()
        self.idle()
        self.assertEqual(([r["name"] for r in SZ.rows(self.w.part)], self.w.part["sizes"]["now"]), (["Normal", "L"], "t1"))

    def test_without_named_measures(self):
        self.assertIsNone(self.w.sizes_dialog())


if __name__ == "__main__":
    unittest.main()
