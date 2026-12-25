"""La ventana de Joyería con colgantes, pendientes y pulseras (Joyeria5, D-383). El motor es de mentira."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np
from PySide6.QtCore import QSettings

from jewelry import checks as C
from jewelry import make as MK
from jewelry import pieces as PC
from jewelry import project as PJ
from jewelry import quick as Q
from jewelry import quick_pieces as QP
from jewelry import rings as R
from jewelry import shop as SH
from jewelry import versions as V
from jewelry.view import JewelryView
from tests.test_jewelry_view import Base as _Base, FakeEngine, full_shop

EVERY = [(k, b) for k, v in PC.BASES.items() for b in v]


def state(job):
    """El dibujo rápido hace de sólido."""
    def solid(cast=None):
        pos, tri = QP.join([(p, t) for p, t, _n in Q.mesh(job.ring, cast).values()])
        return MK.Solid(abs(QP.volume(pos, tri)), pos, tri, kind=np.zeros(len(tri), np.int8))
    made = {"finished": solid()}
    if not V.missing(job.ring, job.shop):
        made["cast"] = made["finished"]
    return made, "", "", 0.1


class Pieces(unittest.TestCase):
    wait, texts = _Base.wait, _Base.texts

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        p = mock.patch.object(MK.Job, "state", state)
        p.start()
        self.addCleanup(p.stop)
        self.v = JewelryView(self.cfg, ask=False, settings=QSettings(os.path.join(self.cfg, "q.ini"), QSettings.IniFormat), engine=FakeEngine())
        self.v.calc_timer.setInterval(0)

    def tearDown(self):
        self.v.shutdown()
        self.v.deleteLater()
        shutil.rmtree(self.cfg, ignore_errors=True)

    def start(self, kind, base):
        self.v.gallery.start.picks[kind].picked.emit(base)
        self.wait(self.v.solid_ok)
        return self.v

    def test_every_base_from_its_card_through_the_six_steps(self):
        s = full_shop()
        SH.put(s, "thin", 0.5)
        for k, b in EVERY:
            with self.subTest(k, base=b):
                v = self.start(k, b)
                v.use_shop(s)
                self.assertEqual((v.ring["kind"], v.ring["base"], v.page()), (k, b, "design"))
                for p in ("stones", "check", "cost", "photos", "deliver", "design"):
                    v.frame.go(p)
                    self.assertEqual(v.page(), p)
                    self.assertNotIn(" al dedo", self.texts(v.of[p]))
                for t in ("fit", "gems", "band"):
                    v.design.show_tab(t)
                for ver in ("cast", "print", "finished"):
                    v.set_version(ver)

    def test_the_ring_gallery_is_one_step_away(self):
        g = self.v.gallery
        self.assertIs(g.pages.currentWidget(), g.start)
        g.start.go["ring"].click()
        self.assertIs(g.pages.currentWidget(), g.body)
        g.b_back.click()
        self.assertIs(g.pages.currentWidget(), g.start)

    def test_a_ring_after_a_pendant_has_its_own_controls(self):
        v = self.start("pendant", "bezel")
        v.design.show_tab("fit")
        self.assertTrue(v.design.ring_box.isHidden())
        v.gallery.start.picks["ring"].picked.emit("sol6")
        self.assertNotIn("kind", v.ring)
        self.assertFalse(v.design.ring_box.isHidden())
        self.assertTrue(v.design.piece.isHidden())
        self.assertTrue(v.design.fit.isHidden())

    def test_the_chain_is_written_and_the_bail_grows(self):
        v = self.start("pendant", "medal")
        v.design.show_tab("fit")
        self.assertIn("chain", {i.code for i in v.issues() if i.level == C.MISSING})
        v.design.fit.known["chain"].edit.setText("1,9")
        v.design.fit.known["chain"].edit.editingFinished.emit()
        self.assertEqual(v.ring["fit"]["chain"], 1.9)
        self.assertEqual(v.design.fit.known["chain"].state.text(), "Pasa")
        v.design.fit.known["chain"].done.emit(3.0)
        self.assertEqual(v.design.fit.known["chain"].state.text(), "No pasa")
        v.design.fit._arrange("chain", "Agrandar el asa")[1]()
        self.assertEqual(v.design.fit.known["chain"].state.text(), "Pasa")

    def test_the_head_box_counts_centimetres(self):
        v = self.start("pendant", "medal")
        self.assertEqual(v.b_size.text(), "Cadena 45 cm")
        v.step_size(1)
        self.assertEqual(v.ring["size"], 500.0)
        v = self.start("bracelet", "open")
        v._text = lambda *_a: "16,2 cm"
        v.write_size()
        self.assertEqual(v.ring["size"], 162.0)
        v.undo()
        self.assertEqual(v.ring["size"], R.clean({"kind": "bracelet"})["size"])
        v = self.start("earrings", "stud")
        self.assertTrue(v.size_box.isHidden())
        self.assertEqual(v.pair_lbl.text(), "Son un par")

    def test_changing_the_base_keeps_what_fits(self):
        v = self.start("pendant", "bezel")
        v.edit(lambda r: r.update(stone={"gem": "ruby", "w": 5.0}), "x")
        v.set_metal("silver925")
        v.design.piece.change("prongs")
        self.assertEqual((v.ring["stone"]["gem"], v.ring["stone"]["w"], v.ring["metal"], v.ring["setting"]["type"]), ("ruby", 5.0, "silver925", "prongs"))
        v.design.piece.change("medal")
        self.assertIsNone(v.ring["stone"])
        for k, bases in PC.BASES.items():                      # de cualquiera a cualquiera
            for a in bases:
                for b in bases:
                    self.start(k, a).design.piece.change(b)
                    self.assertEqual((v.ring["base"], v.ring["kind"]), (b, k))

    def test_weight_is_told_per_ear(self):
        v = self.start("earrings", "hoop")
        both = v.weight("finished")
        self.assertIn("el par", self.texts(v.design))
        v.edit(lambda r: r["fit"].update(pair="one"), "x")
        self.wait(v.solid_ok)
        self.assertAlmostEqual(v.weight("finished").low, both.low / 2, delta=both.low * 0.02)

    def test_a_bought_clasp_is_asked_and_adds_up(self):
        v = self.start("bracelet", "links")
        v.frame.go("cost")
        c = v.cost.cost("gold750y")
        self.assertTrue(any("cierre" in t for t in c.missing))
        v._text = lambda *_a: "12"
        v.cost.ask("bought")
        self.assertEqual(v.doc["bought_price"], 12.0)
        self.assertFalse(any("cierre" in t for t in v.cost.cost("gold750y").missing))
        v.save_now()
        self.assertEqual(PJ.STORE.load(self.cfg, v.doc["id"])["bought_price"], 12.0)

    def test_check_goes_to_the_place_and_fixes(self):
        v = self.start("bracelet", "open")
        v.frame.go("check")
        v.check.go_to("wrist")
        i = next(i for i in v.issues() if i.code == "wrist")
        (text, new), = v.check._ways(i)
        self.assertEqual(text, "Abrir más")
        v.replace(new, "x")
        self.assertNotIn("wrist", {i.code for i in v.issues()})

    def test_engraving_opens_forms_with_its_tool(self):
        from types import SimpleNamespace
        v = self.start("bracelet", "plate")
        forms = mock.Mock()
        v.host = SimpleNamespace(open_in=mock.Mock(return_value=True), _made_views={"forms": forms}, switch=mock.Mock())
        v.trips.ready = lambda: True
        v.result = lambda: {"state": ({}, "", "", 0.0)}
        v.run_dialog = lambda d: True
        v.engrave()
        self.assertEqual(v.host.open_in.call_args[0][0], "forms")
        forms.set_tool.assert_called_once_with("text3d")

    def test_a_row_only_on_a_rigid_bracelet(self):
        v = self.start("bracelet", "closed")
        v.design.gems_box.add("row")
        self.assertEqual(len(v.ring["groups"]), 1)
        v.design.show_tab("gems")
        v.design.gems_box.remove()
        self.assertEqual(v.ring["groups"], [])


if __name__ == "__main__":
    unittest.main()
