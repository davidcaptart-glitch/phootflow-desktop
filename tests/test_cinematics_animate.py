"""ANIMATE en la ventana de CINEMATICS: el selector, el esqueleto, posar con el ratón, los movimientos y que se deshaga."""
import os
import unittest
from fractions import Fraction as F
from unittest import mock

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

import cinematics.anim as A
import cinematics.bring as BR
import cinematics.poses as P
import cinematics.rig as R
import cinematics.model as M
from render3d import gizmo as GZ
from tests.test_cinematics_view import CS, Cinema, off
from tests.test_shell_frame import FrameCase


class Animate(FrameCase):
    work = Cinema.__dict__["work"]

    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {CS.ENV_VAR: "1"})
        cls.env.start()
        super().setUpClass()
        from tools.captura_cinematics import walker
        cls.sh.switch("ws:cinematics")
        cls.space = cls.sh._ws_views()["ws:cinematics"]
        cls.v = v = cls.space.film
        walker(v.cfg)
        v.bring_row(BR.rows(v.cfg, "scene")[0])
        cls.work()
        cls.start = M.clone(v.doc)
        cls.nico, cls.ball = (next(n["id"] for n in v.sc["nodes"] if n["name"] == k) for k in ("Nico", "Pelota"))
        cls.sh.switch("events")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.env.stop()
        off()

    def deck(self, rig=True):
        f, v = self.on(), self.v
        f.set_environment("PF-3D")
        self.assertTrue(self.sh.switch("ws:cinematics"))
        self.space.go_scene()
        QTest.qWait(80)
        v.show_page("")
        v.put_back(M.clone(self.start))
        v.go_part("animate")
        v.player.seek(0)
        v.stage.select([self.nico])
        if rig:
            v.add_rig()
        QTest.qWait(40)
        return v.mc

    def bones(self):
        return A.bones(self.v.doc, self.nico)

    def spot(self, joint):
        cam, x, y, w, h = self.v.stage.panes()[0]
        q, ok = GZ.project(cam, w, h, [self.v.rig_points()[joint]])
        self.assertTrue(ok[0])
        return QPoint(round(x + float(q[0][0])), round(y + float(q[0][1])))

    def drag(self, joint, by):
        a, s = self.spot(joint), self.v.stage
        QTest.mousePress(s, Qt.LeftButton, Qt.NoModifier, a)
        for i in range(1, 5):
            QTest.mouseMove(s, a + by * i / 4)
        QTest.mouseRelease(s, Qt.LeftButton, Qt.NoModifier, a + by)

    def test_the_selector_changes_the_tasks_and_simulate_waits(self):
        d = self.deck(False)
        self.assertFalse(d.picks["simulate"].isEnabled())
        self.assertIn("Próximamente", d.picks["simulate"].toolTip())
        mine = {t for _k, _w, ts in self.v.PARTS for t in ts} & set(self.v.bt)             # «A Video», solo con Video encendido
        for k in ("animate", "cinema"):
            d.picks[k].click()
            self.assertEqual(self.v.part, k)
            ts = next(ts for p, _w, ts in self.v.PARTS if p == k)
            self.assertEqual({t for t in mine if not self.v.bt[t].isHidden()}, set(ts) & mine)
        self.v.set_part("simulate")
        self.assertEqual(self.v.part, "cinema")

    def test_a_skeleton_goes_on_by_itself_and_only_on_a_person(self):
        self.deck(False)
        v = self.v
        v.stage.select([self.ball])
        v.add_rig()
        self.assertFalse(v.rigs())
        v.stage.select([next(n["id"] for n in v.sc["nodes"] if n["name"] == "Paseo de Nico")])      # lo traído entero: la persona que lleva dentro
        v.add_rig()
        self.assertEqual(list(v.rigs()), [self.nico])
        self.assertEqual(v.open_page, "skeleton")
        self.assertEqual(v.still(), self.nico)
        v.undo()
        self.assertFalse(v.rigs())

    def test_placing_a_joint_moves_both_sides(self):
        self.deck()
        v = self.v
        was = {k: list(p) for k, p in v.rigs()[self.nico]["joints"].items()}
        self.drag("elbow_l", QPoint(14, 0))
        now = v.rigs()[self.nico]["joints"]
        self.assertNotEqual(now["elbow_l"], was["elbow_l"])
        self.assertNotEqual(now["elbow_r"], was["elbow_r"])
        self.assertFalse(self.bones())
        v.undo()
        self.assertEqual({k: list(p) for k, p in v.rigs()[self.nico]["joints"].items()}, was)

    def test_dragging_a_hand_poses_the_arm_at_this_hour(self):
        self.deck()
        v = self.v
        v.show_page("pose")
        v.player.seek(F(1))
        at = self.spot("wrist_l") + QPoint(20, -40)
        self.drag("wrist_l", QPoint(20, -40))
        self.assertEqual(v.bone, "forearm_l")
        self.assertEqual({A.limb(t["on"])[1] for t in self.bones()} - {"arm_l", "forearm_l"}, set())
        self.assertEqual(A.hours(v.doc, self.nico), [F(1)])
        end = self.spot("wrist_l")
        self.assertLess(abs(end.x() - at.x()) + abs(end.y() - at.y()), 4)
        v.undo()
        self.assertFalse(self.bones())

    def test_the_sliders_say_forward_and_out_the_same_on_both_sides(self):
        self.deck()
        v = self.v
        v.show_page("pose")
        for side in "lr":
            v.bone = "arm_" + side
            v._sync()
            v.rows["b_out"].set(60, True)
            j = R.joints(v.rigs()[self.nico], v.limbs())
            self.assertGreater(abs(j["elbow_" + side][0]), abs(j["shoulder_" + side][0]) + 60)
            v.rows["b_out"].set(0, True)
            v.rows["b_front"].set(60, True)
            j = R.joints(v.rigs()[self.nico], v.limbs())
            self.assertGreater(j["elbow_" + side][2], j["shoulder_" + side][2] + 60)
            v._sync()
            self.assertAlmostEqual(v.rows["b_front"].value(), 60, delta=1)

    def test_ready_poses_mine_and_copying(self):
        self.deck()
        v = self.v
        v.show_page("pose")
        v.player.seek(F(0))
        jump = next(d for d in P.every(v.cfg) if d["id"] == "jump")
        v.set_pose(jump)
        there = v.limbs()
        with mock.patch("cinematics.animate_view.QInputDialog.getText", return_value=("La mía", True)):
            v.keep_pose()
        self.assertIn("La mía", [d["name"] for d in P.every(v.cfg)])
        v.copy_pose()
        v.player.seek(F(2))
        v.set_pose(next(d for d in P.every(v.cfg) if d["id"] == "stand"))
        v.player.seek(F(3))
        v.paste_pose()
        self.assertEqual(A.hours(v.doc, self.nico), [F(0), F(2), F(3)])
        for b, turn in there.items():
            for x, y in zip(turn, v.limbs()[b]):
                self.assertAlmostEqual((x - y + 180) % 360 - 180 if b != "move" else x - y, 0, delta=.6)
        v.go_pose(-1)
        self.assertEqual(v.player.t, F(2))
        v.clear_pose()
        self.assertEqual(A.hours(v.doc, self.nico), [F(0), F(3)])
        v.drop_pose(next(d for d in P.every(v.cfg) if d["mine"]))
        self.assertFalse([d for d in P.every(v.cfg) if d["mine"]])

    def test_walking_and_bouncing(self):
        self.deck()
        v = self.v
        v.show_page("moves")
        v.set_moves("walk")
        self.assertTrue(A.track(v.doc, self.nico))                      # avanza de verdad
        self.assertEqual(v._move_name(), "Andar")
        v.c_go.click()
        self.assertFalse(v.rigs()[self.nico]["move"]["go"])
        self.assertIsNone(A.track(v.doc, self.nico))
        v.rows["every"].set(1.6, True)
        self.assertAlmostEqual(float(v.rigs()[self.nico]["move"]["every"]), 1.6, delta=.05)
        v.drop_moves()
        self.assertFalse(self.bones())
        v.stage.select([self.ball])
        v.set_moves("bounce")
        tr = A.track(v.doc, self.ball)
        self.assertEqual(tr["move"], "bounce")
        far = A.loop_of(tr)[0]
        v.rows["loop_far"].set(far * 2, True)
        self.assertAlmostEqual(A.loop_of(A.track(v.doc, self.ball))[0], far * 2, delta=far * .1)
        v.drop_moves()
        self.assertIsNone(A.track(v.doc, self.ball))

    def test_one_row_per_figure_in_cinema_and_one_per_bone_here(self):
        self.deck()
        v = self.v
        v.set_moves("wave")
        self.assertEqual(sum(r[0] == "bone" for r in v.tl.rows()), len(self.bones()))
        v.go_part("cinema")
        self.assertEqual([r[0] for r in v.tl.rows() if r[0] in ("bone", "figure")], ["figure"])
        v.tl.grab()
        _w, tid, *_r = next(r for r in v.tl.rows() if r[0] == "figure")
        v.pick_track({"what": "figure", "on": self.nico})
        self.assertEqual((v.part, v.figure()), ("animate", self.nico))

    def test_the_curve_is_for_the_whole_body_or_one_bone(self):
        self.deck()
        v = self.v
        for t, k in ((0, "walk"), (2, "jump")):
            v.player.seek(F(t))
            v.set_pose(next(d for d in P.every(v.cfg) if d["id"] == k))
        v.player.seek(F(1))
        v.show_page("curve")
        v._pose_eased("linear", True)
        self.assertEqual({t["keys"][0]["ease"] for t in self.bones()}, {"linear"})
        v.k_who.b["one"].click()
        v.bone = "arm_l"
        v._pose_eased("bounce", True)
        self.assertEqual([A.limb(t["on"])[1] for t in self.bones() if t["keys"][0]["ease"] == "bounce"], ["arm_l"])

    def test_every_page_and_action_without_a_figure_says_so(self):
        self.deck(False)
        from actions import bind as AB
        import cinematics_actions as CA
        v = self.v
        v.stage.select([])
        was = v.doc["tracks"], v.rigs()
        for k, fn in CA.handlers(v).items():
            if k.split(".")[1] in ("pose", "rig", "figure") or k.split(".", 1)[1] in ("panel.skeleton", "panel.pose", "panel.moves", "panel.keys", "panel.curve"):
                fn()
        self.assertEqual((v.doc["tracks"], v.rigs()), was)


del Cinema, FrameCase                           # sus pruebas, en su archivo
if __name__ == "__main__":
    unittest.main()
