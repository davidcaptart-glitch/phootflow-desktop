"""PODCAST en la ventana de VIDEO, con una charla dibujada: preparar, decidir planos, silencios, equipos, al Editor, guardar y volver. Ningún archivo real."""
import os
import tempfile
import time
import unittest
from fractions import Fraction as F
from unittest import mock

import tests._qt_env as QE
from tests import podcast_media as PM

APP = QE.app()

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox  # noqa: E402

import video.media as MD  # noqa: E402
import video.model as M  # noqa: E402
import video.podcast as P  # noqa: E402
import video.podcast_teams as PT  # noqa: E402
import video.podcast_ui as PU  # noqa: E402
import video.view as VV  # noqa: E402

REAL = MD.probe


def probe(p):
    r = REAL(p)
    return dict(r, sound=True) if r["kind"] == "video" else r


def wait(fn, s=60):
    end = time.monotonic() + s
    while time.monotonic() < end and not fn():
        APP.processEvents()
        time.sleep(.004)
    return fn()


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir, cls.cfg = tempfile.mkdtemp(), tempfile.mkdtemp()
        cls.got = PM.make(cls.dir, size=(320, 180))
        PM.cached(cls.cfg, cls.got)
        cls.patch = mock.patch.object(MD, "probe", probe)
        cls.patch.start()
        a, b, g = cls.got["cams"]
        cls.rows = [("cam", "Ana", a), ("cam", "Leo", b), ("cam", "", g), ("mic", "Ana", cls.got["mics"][0]), ("mic", "Leo", cls.got["mics"][1])]
        v = cls._new()
        v.pod.start(cls.rows)
        wait(lambda: v.pod.work is None)
        assert v.doc.get("podcast"), v._said
        v.save()
        cls.base, cls.pid = M.to_json(v.doc), v.doc["id"]
        v.close()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()

    @classmethod
    def _new(cls, doc=None):
        v = VV.VideoView(cls.cfg, doc)
        v.resize(1366, 768)
        v.show()
        v.set_part("pod")
        APP.processEvents()
        return v

    def setUp(self):
        self.v = self._new(M.normalize(self.base))
        self.pod = self.v.pod
        self.addCleanup(self.v.close)

    def shots(self):
        return self.v.doc["podcast"]["shots"]

    def test_everything_in_its_place(self):
        off = {self.v.doc["media"][s["media"]]["name"]: s["offset"] for s in self.v.doc["podcast"]["cams"] + self.v.doc["podcast"]["mics"]}
        for name, start in self.got["starts"].items():
            self.assertAlmostEqual(off[name], -start, delta=.03, msg=name)
        self.assertEqual([PU.cam_name(self.v.doc, s["cam"]) for s in self.shots()], ["General", "Ana", "Leo", "General", "Ana", "Leo", "Ana", "General"])
        self.assertTrue(self.v.has() and self.v.stage.isVisible() and self.pod.column.isVisible() and self.pod.line.isVisible())
        self.assertFalse(self.v.tl.isVisible())
        self.assertEqual(M.duration(self.v.seen), 40)
        self.assertEqual(M.frames(self.v.doc), 0)                                            # el montaje sigue vacío
        r = self.v.stage.geometry()
        self.assertFalse(self.pod.column.geometry().intersects(r))
        self.assertTrue(r.contains(self.pod.offer.geometry()))
        self.assertTrue(wait(lambda: all(b.im is not None or not b.isEnabled() for b in self.pod.cams.values()), 10))
        self.assertTrue(wait(lambda: len(self.v.sounds.peaks) >= 3, 20))

    def test_offer_accept_refuse_and_undo(self):
        self.v.player.seek(F(3))
        self.assertIn("Ana", self.pod.said[1])
        self.pod.b_yes.click()
        self.assertEqual(self.shots()[1]["state"], P.ACCEPTED)
        self.assertEqual(self.v.player.t, F(self.shots()[2]["a"], 25))                       # y ya se ve la siguiente
        self.assertEqual(self.pod.b_no.text(), "Seguir con Ana")
        self.pod.b_no.click()
        self.assertEqual([PU.cam_name(self.v.doc, s["cam"]) for s in self.shots()][:4], ["General", "Ana", "Ana", "General"])
        self.v.undo()
        self.v.undo()
        self.assertEqual({s["state"] for s in self.shots()}, {P.PROPOSED})
        self.pod.accept_all()
        self.assertFalse(self.pod.offer.isVisible())
        self.assertEqual(self.pod.value("pshots"), "decididos")

    def test_cameras_and_keys(self):
        self.v.player.seek(F(10))
        cams = {b.name: b for b in self.pod.cams.values()}
        self.assertEqual((cams["Leo"].on, cams["Leo"].state, cams["Ana"].state), (True, "habla ahora", "escucha"))
        cams["General"].click()
        s = self.shots()[P.shot_at(self.v.doc, 250)]
        self.assertEqual((PU.cam_name(self.v.doc, s["cam"]), s["state"]), ("General", P.HAND))
        QTest.keyClick(self.v, Qt.Key_1)
        self.assertEqual(PU.cam_name(self.v.doc, self.shots()[P.shot_at(self.v.doc, 250)]["cam"]), "Ana")
        self.v.player.seek(F(1))
        self.assertEqual((cams["Ana"].state, cams["Ana"].isEnabled()), ("no grababa", False))
        self.v.player.seek(F(12))
        self.v.show_page("pshots")
        next(b for b in self.pod.turns.values() if b.text() == "General").click()            # desde aquí
        self.assertEqual(self.shots()[P.shot_at(self.v.doc, 300)]["a"], 300)

    def test_dragging_a_cut_is_one_step(self):
        line = self.pod.line
        i = 2
        f = self.shots()[i]["b"]
        y = line.rows()[2] + 20
        x0, x1 = line.x(F(f, 25)), line.x(F(f + 20, 25))
        self.assertEqual(line.edge(QPointF(x0, y)), i)
        n = len(self.v.ed.history.undo_stack)
        QTest.mousePress(line, Qt.LeftButton, pos=QPointF(x0, y).toPoint())
        for k in (.3, .6, 1):
            QTest.mouseMove(line, QPointF(x0 + (x1 - x0) * k, y).toPoint())
        QTest.mouseRelease(line, Qt.LeftButton, pos=QPointF(x1, y).toPoint())
        self.assertAlmostEqual(self.shots()[i]["b"], f + 20, delta=2)
        self.assertEqual(len(self.v.ed.history.undo_stack), n + 1)
        self.v.undo()
        self.assertEqual(self.shots()[i]["b"], f)

    def test_silences_and_the_editor(self):
        self.v.press("pquiet")
        self.pod.b_all.click()
        self.assertIn("Recuperar", self.pod.b_all.text())
        self.pod.b_goto.click()
        self.assertTrue(self.pod.b_one.isEnabled())
        self.v.press("pedit")
        self.assertEqual(self.v.part, "cut")
        clips = M.main_track(self.v.doc)["clips"]
        self.assertTrue(self.v.tl.isVisible())
        self.assertAlmostEqual(float(M.duration(self.v.doc)), 40 - 2.8, delta=.3)
        self.assertGreater(min(c["dur"] for c in clips), F(9, 10))                           # ningún trocito suelto junto al silencio
        self.assertEqual(M.main_track(self.v.doc).get("mute"), True)
        self.v.set_part("pod")
        self.assertEqual(self.pod.value("pedit"), "al día")
        self.pod.strike(None)
        self.assertEqual(self.pod.value("pedit"), "ha cambiado")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No) as ask:      # sin retocar en Montar no hace falta preguntar
            self.assertTrue(self.pod.to_editor())
            self.assertFalse(ask.called)
            self.v.tl.choose(M.main_track(self.v.doc)["clips"][0]["id"])
            self.v.press("remove")
            self.v.set_part("pod")
            self.assertFalse(self.pod.to_editor())
            self.assertTrue(ask.called)

    def test_parts_do_not_mix(self):
        for k in ("add", "split", "remove", "clip"):
            self.assertFalse(self.v.bt[k].isEnabled(), k)
        self.v.set_part("cut")
        self.assertFalse(self.v.has())
        self.assertTrue(self.v.start.isVisible())
        self.assertEqual(self.v.l_start[0].text(), "Empieza tu vídeo")
        self.v.show_page("pcams")
        self.assertEqual(self.v.part, "pod")

    def test_offset_by_hand_asks_to_listen_again(self):
        self.v.show_page("pmics")
        s = self.v.doc["podcast"]["mics"][0]
        self.pod.slots["pmics" + s["media"]]["spin"].setValue(1.0)
        self.assertEqual(self.v.doc["podcast"]["mics"][0]["offset"], -1.0)
        self.assertTrue(self.pod.again[1].isVisibleTo(self.v))
        self.pod.again[1].click()
        self.assertTrue(wait(lambda: self.pod.work is None))
        self.assertFalse(self.v.doc["podcast"].get("stale"))
        self.assertEqual(self.v.doc["podcast"]["mics"][0]["offset"], -1.0)

    def test_cancel_and_error_leave_it_as_it_was(self):
        before, folder = M.to_json(self.v.doc), os.path.join(os.path.dirname(self.v.path), "voz")
        files = sorted(os.listdir(folder))
        self.pod.start(None)
        self.assertEqual(self.v._told[1], "Cancelar")
        self.v._notice_do()
        self.assertTrue(wait(lambda: self.pod.work is None))
        self.assertEqual(M.to_json(self.v.doc), before)
        self.assertEqual(sorted(os.listdir(folder)), files)
        self.pod.start([("cam", "", os.path.join(self.dir, "no está.mp4"))])
        self.assertTrue(wait(lambda: self.pod.work is None))
        self.assertIn("ya no está ahí", self.v.l_notice.text())
        self.assertEqual(M.to_json(self.v.doc), before)
        with mock.patch.object(P, "mix", side_effect=OSError(28, "lleno")):
            self.pod.start(None, False)
            self.assertTrue(wait(lambda: self.pod.work is None))
        self.assertIn("espacio", self.v.l_notice.text())
        self.assertEqual(sorted(os.listdir(folder)), files)

    def test_saved_and_opened_again(self):
        self.pod.accept_all()
        self.v.set_name("Charla de prueba")
        self.assertTrue(self.v.save())
        want = M.to_json(self.v.doc)["podcast"]
        v = VV.VideoView(self.cfg)
        self.addCleanup(v.close)
        v.show()
        v.open_project(self.pid)
        self.assertEqual(v.part, "pod")                                                       # a medias: se abre donde se dejó
        self.assertEqual(M.to_json(v.doc)["podcast"], want)
        self.assertEqual(v.lost, [])
        v.new_doc()
        self.assertFalse(v.has())
        self.assertFalse(v.pod.column.isVisible())

    def test_which_part_it_opens_in(self):
        self.assertEqual(self.v.part_for("cut"), "pod")                                       # la charla manda sobre la última usada
        v = VV.VideoView(self.cfg)
        self.addCleanup(v.close)
        self.assertEqual((v.part_for("pod"), v.part_for("sound"), v.part_for("")), ("pod", "sound", "cut"))
        v.set_part("pod")
        doc = M.normalize(M.to_json(self.v.doc))
        P.build(doc)
        doc.pop("podcast")
        v.open_doc(doc)
        self.assertEqual(v.part, "cut")                                                       # un montaje no se abre en un Podcast vacío
        self.assertEqual(v.part_for("pod"), "cut")

    def test_the_player_skips_what_is_out(self):
        self.pod.strike(None)
        q = self.v.doc["podcast"]["quiet"][0]
        self.v.player.seek(F(q["a"] - 5, 25))
        self.v.player.play()
        self.assertTrue(wait(lambda: self.v.player.t >= F(q["b"], 25), 1.5))                  # dura casi 3 s: se ha saltado
        self.v.player.stop()

    def test_export_takes_what_is_seen(self):
        with mock.patch.object(VV.QFileDialog, "getSaveFileName", return_value=("", "")) as ask:
            self.v.export()
        self.assertTrue(ask.called)
        self.assertEqual(P.built(self.v.doc), "ok")
        self.assertEqual(self.v.part, "pod")


class Choose(unittest.TestCase):
    def setUp(self):
        self.v = VV.VideoView(tempfile.mkdtemp())
        self.addCleanup(self.v.close)
        self.d = PU.Setup(self.v, [])
        self.addCleanup(self.d.deleteLater)

    def test_kinds_people_and_what_is_missing(self):
        d = self.d
        self.assertFalse(d.go.isEnabled())
        d.add(["C:/x/voz 3.wav", "C:/x/foto.jpg", "C:/x/tema.pfmusic"])                    # una canción de MUSIC no es un micrófono
        self.assertEqual((len(d.items), d.go.isEnabled()), (1, False))
        d.add(["C:/x/a 1.mp4", "C:/x/b 1.mp4", "C:/x/a 1.mp4"])
        self.assertEqual((len(d.items), d.go.isEnabled()), (3, True))
        self.assertIn("no se sabe quién habla", d.note.text())
        d.items[0]["who"].setCurrentText("Ana")
        d._names()
        self.assertGreaterEqual(d.items[1]["who"].findText("Ana"), 0)
        self.assertEqual(d.rows()[0], ("mic", "Ana", "C:/x/voz 3.wav"))
        self.assertEqual(d.rows()[1][1], "")
        d._drop(d.items[0])
        self.assertEqual(len(d.rows()), 2)

    def test_a_team_is_kept_and_used_with_other_files(self):
        d = self.d
        d.add(["C:/x/SONY 001.mp4", "C:/x/GOPRO 001.mp4", "C:/x/rode_01.wav", "C:/x/zoom_01.wav"])
        for it, who in zip(d.items, ("Ana", "Leo", "Leo", "Ana")):
            it["who"].setCurrentText(who)
        with mock.patch.object(QInputDialog, "getText", return_value=("Los jueves", True)):
            d.b_keep.click()
        self.assertEqual([t["name"] for t in PT.load(self.v.cfg)], ["Los jueves"])
        e = PU.Setup(self.v, [])
        e.add(["C:/y/zoom_09.wav", "C:/y/GOPRO 044.mp4", "C:/y/rode_09.wav", "C:/y/SONY 107.mp4"])
        e.team.setCurrentText("Los jueves")
        e.use_team()
        self.assertEqual([r[1] for r in e.rows()], ["Ana", "Leo", "Leo", "Ana"])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            e.b_drop.click()
        self.assertEqual(PT.load(self.v.cfg), [])
        raw = open(os.path.join(self.v.cfg, "video", "equipos.json"), encoding="utf-8").read()
        self.assertNotIn("C:/x", raw)
        e.deleteLater()

    def test_a_broken_list_of_teams_is_put_aside(self):
        p = os.path.join(self.v.cfg, "video", "equipos.json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write("{no")
        self.assertEqual(PT.load(self.v.cfg), [])
        self.assertTrue(os.path.exists(p[:-5] + ".dañado.json"))

    def test_cancelling_starts_nothing(self):
        self.v.set_part("pod")
        with mock.patch.object(PU.Setup, "exec", return_value=QDialog.Rejected):
            self.v.b_start.click()
        self.assertIsNone(self.v.pod.work)
        self.assertFalse(self.v.has())


if __name__ == "__main__":
    unittest.main()
