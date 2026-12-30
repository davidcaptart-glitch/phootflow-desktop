"""Resistencia e Informe en la ventana de ENGINEERING (D-552), con un resultado puesto a mano: qué se puede usar, qué se dice y qué se guarda. Sin OpenGL ni el cálculo."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QLabel

import cinematics.model as M
import engineering.materials as MA
import engineering.strength as ST
import engineering.study as S
from render3d import scene_doc as SD
from tests import test_engineering_strength as TS


class Window(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        from engineering.view import MechanicsView
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.v = v = MechanicsView(self.cfg)
        self.addCleanup(v.deleteLater)
        self.addCleanup(v.shutdown)
        v.act("Traer", lambda d: SD.add_scene(d["scene"], TS.scene()[0], v.blobs))
        self.nid = S.solids(v.sc)[0][0]
        v.set_part("strength")

    def fill(self):
        v, pc = self.v, self.v.piece()
        v.set_case("Material", MA.take, "S235")
        v.set_case("Confirmar", MA.confirm)
        for page, at, n in (("hold", [0, 5, 10], [-1, 0, 0]), ("force", [60, 5, 10], [1, 0, 0])):
            v.show_page(page)
            v.touched({"node": pc.id, "point": at, "normal": n})
        v._newtons(v.case()["forces"][0]["id"], "1 000,5")

    def words(self, w):
        return " ".join(x.text() for x in w.findChildren(QLabel))

    def test_step_by_step(self):
        v = self.v
        self.assertEqual((v.part, v.study_on(), v.wants_line()), ("strength", self.nid, False))
        self.assertFalse(v.bt["views"].isEnabled() or v.bt["brand"].isEnabled())
        self.assertIsNone(v.result())
        with mock.patch.object(ST, "missing", list), mock.patch.object(ST, "Job") as job:
            v.press("calc")                                        # falta todo: lo dice y no calcula
            self.assertIn("dónde se sujeta", self.words(v.page["calc"]))
            v.set_case("Material", MA.take, "S235")
            self.assertTrue(MA.waiting(v.case()))
            self.fill()
            self.assertEqual(v.case()["forces"][0]["newtons"], 1000.5)
            self.assertEqual(v.lacks(), [])
            job.assert_not_called()
        k = S.key(v.case(), v.piece())
        v.undo()
        self.assertEqual(v.lacks(), ["cuánta fuerza"])
        v.redo()
        self.assertEqual(S.key(v.case(), v.piece()), k)
        d = M.normalize(M.clone(v.doc))                            # el caso va y vuelve con el proyecto
        self.assertEqual(d["studies"][self.nid], v.case())

    def test_without_its_pieces_it_says_which(self):
        with mock.patch.object(ST, "missing", lambda: ["SciPy"]):
            self.fill()
            self.v.show_page("calc")
            self.assertIn("SciPy", self.words(self.v.page["calc"]))
            self.assertFalse(self.v.b_calc.isEnabled())
            self.v.calculate()
            self.assertIsNone(self.v._calc_work)

    def finish(self, r):
        v = self.v
        self.fill()
        job = mock.Mock()
        job.run.return_value = r
        with mock.patch.object(ST, "missing", list), mock.patch.object(ST, "Job", return_value=job):
            v.press("calc")
            w = v._calc_work
            w.wait()
            for _i in range(20):
                self.app.processEvents()
        self.assertIsNone(v._calc_work)

    def test_a_result_is_shown_and_goes_away_with_a_change(self):
        v = self.v
        self.finish(TS.result())
        self.assertEqual(v.open_page, "result")
        self.assertIn("No llega a ceder", self.words(v.page["result"]))
        self.assertEqual(v.posed()["textures"].__len__(), 1)       # la pieza con su color
        v._newtons(v.case()["forces"][0]["id"], "2000")
        v.show_page("result")
        self.assertIn("Aún no hay resultado", self.words(v.page["result"]))
        self.assertFalse(v.b_export.isEnabled())
        v.undo()
        self.assertIsNotNone(v.result())                           # deshacer lo trae de vuelta
        v.show_page("compare")
        self.assertIn("el de ahora", self.words(v.page["compare"]))
        v.set_part("mech")
        self.assertEqual(len(v.posed()["textures"]), 0)

    def test_no_margin_when_it_is_not_to_be_trusted(self):
        self.finish(TS.result((100, 130, 170), (100, 130, 170)))
        text = self.words(self.v.page["result"])
        self.assertIn("no se puede dar por bueno", text)
        self.assertIn("No se puede dar", text)
        self.assertNotIn("veces", text)
        self.assertFalse(self.v.r_seen.b["margin"].isEnabled())

    def test_the_report(self):
        v = self.v
        self.finish(TS.result())
        im = QImage(160, 90, QImage.Format_RGB32)
        im.fill(0)
        p = os.path.join(self.cfg, "informe.pdf")
        with mock.patch.object(v, "_picture", lambda: im), mock.patch.object(v, "_ask_pdf", lambda _n: p):
            v.go_part("report")
            v._skip("mesh", False)
            v._sheet("Notas", notes="Para probar")
            self.assertEqual(v.sheet_args()[2][-1], ("mesh",))
            v.resize(1400, 900)
            v.sheets.grab()
            v.export()
        self.assertGreater(os.path.getsize(p), 2000)

    def test_cancelling_leaves_no_error(self):
        v = self.v
        self.fill()
        job = mock.Mock()
        job.run.side_effect = RuntimeError("Cancelado.")
        with mock.patch.object(ST, "missing", list), mock.patch.object(ST, "Job", return_value=job):
            v.press("calc")
            v.stop_calc()
            v._calc_work.wait()
            for _i in range(20):
                self.app.processEvents()
        job.cancel.assert_called()
        self.assertEqual((v._calc_error, v.result()), ("", None))
        self.assertTrue(np.isfinite(v.piece().size))


if __name__ == "__main__":
    unittest.main()
