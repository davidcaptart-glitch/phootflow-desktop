"""CINEMATICS en el programa (`cinematics_shell`, `cinematics.view`, `video_frame.CinemaDeck`): apagado no se nombra; encendido, sus mandos y cada cambio, un paso.
Sin OpenGL (la escena no se pinta, lo demás sí)."""
import os
import tempfile
import unittest
from fractions import Fraction as F
from unittest import mock

import numpy as np
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QMenu

import brand_icons as BI
import cinematics.anim as A
import cinematics.bring as BR
import cinematics.film as X
import cinematics.mech as ME
import cinematics.model as M
import cinematics.ops as O
import cinematics_shell as CS
import shell_frame as SF
import shell_open as SO
import shell_panes as SP
import video_shell as VS
from cinematics.store import STORE
from render3d import scene_doc as SD
from tests import forms_parts as P
from tests.shell_frame_case import FrameCase, pump


def off():
    VS.turn(False)
    CS.turn(False)


class Switch(unittest.TestCase):
    tearDown = staticmethod(off)

    def test_off_nobody_names_it_and_back(self):
        s = QSettings(os.path.join(tempfile.mkdtemp(), "a.ini"), QSettings.IniFormat)
        with mock.patch.dict(os.environ):
            os.environ.pop(CS.ENV_VAR, None)
            os.environ.pop(VS.ENV_VAR, None)
            os.environ.pop(SF.ENV_VAR, None)
            VS.start(s)

            def named():
                return [x for x in (BI.MODULES, SP.ENVS, SP.CHOICES, SO.ENVS, tuple(SF.environments().get("PF-3D", {}).get("modules", ()))) if "cinematics" in x]
            before = (BI.MODULES, SP.ENVS, SP.CHOICES, SO.ENVS)
            self.assertFalse(CS.on() or named() or VS.has("cinematics"))
            self.assertIn("cinematics", VS.asleep())
            from academy.store import Store
            guides = Store(tempfile.mkdtemp())
            self.assertFalse([t["id"] for t in guides.tutorials() if "cinematics" in t["envs"]])
            s.setValue(CS.KEY, "true")
            VS.start(s)
            self.assertFalse(CS.on())                                    # sin el marco nuevo, tampoco
            s.setValue(SF.KEY, "true")
            VS.start(s)
            self.assertTrue(CS.on() and all("cinematics" in x for x in (BI.MODULES, SP.ENVS, SP.CHOICES, SO.ENVS)))
            self.assertFalse(VS.on() or "video" in BI.MODULES)           # cada uno con el suyo
            mine = [t for t in guides.tutorials() if "cinematics" in t["envs"]]
            self.assertTrue(mine)
            self.assertEqual([p for t in mine for p in guides.problems(t)], [])
            self.assertEqual(SF.home_of("cinematics"), "PF-3D")
            s.setValue(CS.KEY, "false")
            VS.start(s)
            self.assertEqual(before, (BI.MODULES, SP.ENVS, SP.CHOICES, SO.ENVS))
            self.assertFalse(named())

    def test_its_colour(self):
        import cinematics.view as CV
        self.assertEqual(BI.ACCENT["cinematics"].lower(), CV.TONE.lower())


class Cinema(FrameCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {CS.ENV_VAR: "1"})
        cls.env.start()
        super().setUpClass()
        from tools.captura_cinematics import demo
        cls.sh.switch("cinematics")
        cls.v = v = cls.sh.made("cinematics")
        cls.scene = demo(v.cfg)
        v.bring_row(BR.rows(v.cfg, "scene")[0])
        cls.work()
        cls.start = M.clone(v.doc)
        cls.sh.switch("events")

    @classmethod
    def work(cls):
        for _ in range(600):
            if cls.v.work is None and not cls.v.jobs:
                return
            QTest.qWait(20)
        raise AssertionError("no acaba")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.env.stop()
        off()

    def deck(self):
        f = self.on()
        f.set_environment("PF-3D")
        self.assertTrue(self.sh.switch("cinematics"))
        QTest.qWait(120)
        self.v.show_page("")
        self.v.put_back(M.clone(self.start))
        self.v.set_through(False)
        self.v.player.seek(0)
        QTest.qWait(60)
        return self.v.mc

    def test_bring_a_scene(self):
        v = self.v
        self.deck()
        self.assertEqual((v.doc["name"], [M.label(v.doc, s) for s in v.doc["shots"]]), ("Frasco Alba", [M.label(self.start, s) for s in self.start["shots"]]))
        self.assertEqual(len(v.doc["shots"]), 2)
        self.assertTrue(len(M.objects(v.doc)) and len(v.doc["scene"]["lights"]))
        v.show_page("scene")
        self.assertEqual(v._scene_of[0][2:], ("scene", "ok"))

    def test_a_changed_original_asks(self):
        d, v = self.deck(), self.v
        doc = SD.STORE.load(v.cfg, self.scene["id"])
        doc["env"]["strength"] = .4
        SD.STORE.save(v.cfg, doc)
        v.look()
        self.work()
        self.assertIn("ha cambiado en Render", v.l_notice.text())
        before = M.clone(v.doc)
        v.update_links(v._old())
        self.work()
        self.assertFalse(v._old())
        self.assertNotEqual(before["scene"]["models"], v.doc["scene"]["models"])
        v.undo()
        self.assertEqual(before, v.doc)
        v.redo()
        type(self).start = M.clone(v.doc)                                # las demás siguen con todo al día
        self.assertTrue(d.bar.isVisible())

    def test_icons_with_their_name(self):
        import shell_buttons as B
        d = self.deck()
        self.assertEqual(set(d.icons) - {"video"}, set(d.bt) - {"video"})             # «A Video», solo con Video encendido
        self.assertFalse([n for n in d.icons.values() if not os.path.isfile(os.path.join(B.TASKS, n + ".svg"))])
        for mode in ("mouse", "pen", "touch"):
            self.sh.menus.input.set_mode(mode, emit=True)
            QTest.qWait(80)
            self.assertFalse([k for k, x in d.bt.items() if x.isVisible() and x.width() < x.sizeHint().width()], mode)
        self.sh.menus.input.set_mode("auto", emit=True)

    def test_every_panel_and_menu(self):
        d, v = self.deck(), self.v
        for k in ("anim", "shots", "camera", "lights", "env"):
            d.press(k)
            QTest.qWait(60)
            self.assertEqual((v.open_page, d.panel.isVisible()), (k, True))
            self.assertLessEqual(v.page[k].minimumSizeHint().width(), 290, k)      # cabe con su barra de desplazar
        self.assertEqual((d.value("shots"), d.value("format")), ("2", "16:9"))
        d.press("camera")
        self.assertEqual(d.panel.title.text(), "Plano 1")
        for fill in (v.fill_name, v.fill_format, v.fill_place, v.fill_shot, v.fill_bring, d.fill_more):
            m = QMenu()
            fill(m)
            self.assertTrue(m.actions())

    def test_moves_are_one_step_each(self):
        v = self.v
        self.deck()
        v.show_page("camera")
        for k in M.MOVES:
            before = M.clone(v.doc)
            v.cards[k].click()
            self.assertEqual(v.shot()["move"], k)
            if before != v.doc:
                v.undo()
                self.assertEqual(before, v.doc)
        v.set_move("in", -1)
        self.assertEqual(v._way(v.shot(), "in"), -1)
        self.assertTrue(v.ways["in"].isVisibleTo(v.page["camera"]) and not v.ways["side"].isVisibleTo(v.page["camera"]))
        self.assertEqual(v.ways["in"].value(), "-1")

    def test_a_slider_is_one_step(self):
        v = self.v
        self.deck()
        v.show_page("camera")
        before, r = M.clone(v.doc), v.rows["focal"]
        for x in (60, 70, 85):
            r.changed.emit(x, False)
        self.assertAlmostEqual(v.now()["focal"], 85)
        r.changed.emit(85, True)
        v.undo()
        self.assertEqual(before, v.doc)

    def test_steering_through_the_camera(self):
        """Mover la vista mirando por la cámara mueve el plano, y es un solo paso."""
        v = self.v
        self.deck()
        v.set_move("still")
        v.set_through(True)
        before = M.clone(v.doc)
        cam = v.stage.layout3d.cams[v.stage.layout3d.main]
        for _ in range(3):
            cam.yaw += 5
            v._camera(0)
        v._steered()
        self.assertNotEqual(before["shots"][0]["keys"], v.doc["shots"][0]["keys"])
        self.assertEqual(before["shots"][1], v.doc["shots"][1])
        v.undo()
        self.assertEqual(before, v.doc)
        v.set_through(False)

    def test_shots_keys_and_time(self):
        v = self.v
        self.deck()
        v.set_move("still")
        v.player.seek(F(1))
        v.add_key()
        self.assertEqual(len(v.shot()["keys"]), 2)
        self.assertIsNotNone(v.tl.key_of())
        v.remove()                                                       # Supr: el punto, no el plano
        self.assertEqual((len(v.shot()["keys"]), len(v.doc["shots"])), (1, 2))
        v.duplicate()
        self.assertEqual((len(v.doc["shots"]), v.doc["shots"].index(v.shot())), (3, 1))
        v.remove_shot()
        self.assertEqual(len(v.doc["shots"]), 2)
        v.add_shot()
        self.assertEqual(len(v.doc["shots"]), 3)
        v.go_shot(v.doc["shots"][2]["id"])
        self.assertEqual(v.player.t, M.start(v.doc, v.doc["shots"][2]["id"]))

    def test_place_and_floor(self):
        v = self.v
        self.deck()
        nid = M.objects(v.doc)[0]["id"]
        m = np.eye(4)
        m[1, 3] = 500
        v._placed({"label": "Mover", "after": {nid: m}})
        self.assertEqual(v.sc["nodes"] and [n for n in v.doc["scene"]["nodes"] if n["id"] == nid][0]["matrix"][1][3], 500)
        with mock.patch.object(v, "picked", return_value=[nid]):
            v.to_floor()
        import cinematics.camera as C
        self.assertAlmostEqual(float(C.box(v.sc, nid)[0][1]), 0, places=3)

    def test_move_the_chosen_thing(self):
        import cinematics.anim as A
        d, v = self.deck(), self.v
        d.press("anim")
        self.assertTrue(v.l_none.isVisibleTo(v.page["anim"]))
        cap = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Tapón")
        way = v.stage.way_to(cap)
        self.assertEqual((way[0], way[-1]), (M.objects(v.doc)[0]["id"], cap))
        for want in (*way, way[0]):                                      # cada toque, una parte más dentro; y vuelta
            with mock.patch.object(v.stage, "pick", return_value={"node": cap}):
                v.stage._click(1, 1, False)
            self.assertEqual(v.picked(), [want])
        v.stage.select([cap])
        self.assertEqual(d.panel.title.text(), "Tapón")
        before = M.clone(v.doc)
        for k in ("turn", "slide", "lift", "show"):
            v.anims[k].click()
            self.assertEqual(A.track(v.doc, cap)["move"], k)
            self.assertEqual(sum(w.isVisibleTo(v.anim_box) for w in v.a_ways.values()), 1)
            self.assertLessEqual(v.page["anim"].minimumSizeHint().width(), 290)
        for _ in range(4):
            v.undo()
        self.assertEqual(before, v.doc)
        v.anims["lift"].click()
        v.rows["far"].changed.emit(80, True)
        self.assertEqual(A.amount(A.track(v.doc, cap)), (1, 80))
        dur = v.shot()["dur"]
        v.player.seek(dur / 2)
        now = np.asarray([n for n in v.stage.sc["nodes"] if n["id"] == cap][0]["matrix"])
        self.assertFalse(np.allclose(now, [n for n in v.sc["nodes"] if n["id"] == cap][0]["matrix"]))      # se ve moverse
        self.assertEqual(v.tl.rows()[2][0], "object")
        m = now.copy()
        m[0, 3] += 15
        n = len(A.track(v.doc, cap)["keys"])
        v._placed({"label": "Mover", "after": {cap: m}})
        self.assertEqual(len(A.track(v.doc, cap)["keys"]), n + 1)        # colocarlo a otra hora pone un punto
        v.tl.choose_key(A.track(v.doc, cap)["id"], A.track(v.doc, cap)["keys"][1]["id"])
        v.remove()
        self.assertEqual((len(A.track(v.doc, cap)["keys"]), len(v.doc["shots"])), (n, 2))
        v.remove_anim()
        self.assertFalse(v.doc["tracks"])

    def test_dragging_does_not_touch_the_document(self):
        """El asa mueve lo del visor; el proyecto cambia al soltar, y Ctrl+Z lo devuelve a su sitio."""
        v = self.v
        self.deck()
        nid = M.objects(v.doc)[0]["id"]
        before = M.clone(v.doc)
        n = next(n for n in v.stage.sc["nodes"] if n["id"] == nid)
        n["matrix"] = (np.eye(4) * 2).tolist()
        self.assertEqual(before, v.doc)
        m = np.eye(4)
        m[0, 3] = 70
        v._placed({"label": "Mover", "after": {nid: m}})
        self.assertNotEqual(before, v.doc)
        v.undo()
        self.assertEqual(before, v.doc)

    def test_the_view_fits_what_the_panels_leave(self):
        """Al abrir un panel se vuelve a encuadrar; si la vista se ha movido a mano, no se toca."""
        from PySide6.QtCore import QRect
        st = self.v.stage
        fits = []
        st._left = st._seen_at()
        with mock.patch.object(st, "fit", lambda *a: fits.append(1)):
            st.set_free(QRect(120, 20, 500, 300))
            self.assertEqual(len(fits), 1)
            st.set_free(QRect(120, 20, 500, 300))                        # lo mismo: nada
            self.assertEqual(len(fits), 1)
            st.layout3d.cams[st.layout3d.main].yaw += 10
            st.set_free(QRect(120, 20, 700, 300))
            self.assertEqual(len(fits), 1)

    def test_the_rows_of_what_moves_are_painted(self):
        """Un fallo al pintar tira el programa: se pintan de verdad, y las filas nuevas tienen su color."""
        v = self.v
        self.deck()
        v.stage.select([M.objects(v.doc)[0]["id"]])
        v.set_anim("turn")
        v.light = v.doc["scene"]["lights"][0]["id"]
        v.light_at(True)
        v.tl.resize(900, 260)
        fails = []
        with mock.patch("sys.excepthook", lambda *e: fails.append(e)):
            im = v.tl.grab().toImage()
        self.assertFalse(fails)
        k = im.devicePixelRatio()
        for (what, _i, _d, y, h), tone in zip(v.tl.rows()[2:], ("#6b2f52", "#4a3a86")):
            tr = v.tl.track(_i)
            x = v.tl.x(tr["keys"][0]["t"]) + (24 if what == "object" else 10)
            self.assertEqual(im.pixelColor(int(x * k), int((y + 5) * k)).name(), tone, what)

    def test_a_light_in_time(self):
        import cinematics.anim as A
        v = self.v
        self.deck()
        v.show_page("lights")
        li = v.doc["scene"]["lights"][1]["id"]
        v.pick_light(li)
        v.player.seek(1)
        v.light_at(True)
        self.assertEqual(v.l_when.text(), "Se enciende a 0:01,0.")
        v.player.seek(0)
        self.assertFalse(next(x for x in v.stage.sc["lights"] if x["id"] == li)["on"])
        v.b_same.click()
        self.assertIsNone(A.track(v.doc, li))

    def test_lights_and_background(self):
        v = self.v
        self.deck()
        v.show_page("lights")
        li = v.doc["scene"]["lights"][0]["id"]
        v.pick_light(li)
        v.rows["ev"].changed.emit(1.5, True)
        self.assertEqual(v.doc["scene"]["lights"][0]["ev"], 1.5)
        self.assertTrue(v.doc["scene"]["lights"][0].get("own"))
        v.show_page("env")
        on = v.c_floor.isChecked()
        v.c_floor.click()
        self.assertNotEqual(on, v.c_floor.isChecked())
        v.undo()
        self.assertEqual(on, v.c_floor.isChecked())

    def test_saved_and_opened_again(self):
        v = self.v
        self.deck()
        v.set_move("around")
        self.assertTrue(v.save())
        now = M.clone(v.doc)
        self.assertEqual(STORE.load(v.cfg, now["id"])["shots"], now["shots"])
        v.new_doc()
        self.assertTrue(v.fresh)
        self.assertTrue(v.start.isVisibleTo(v))
        self.assertTrue(v.open_project(now["id"]))
        self.assertEqual(v.doc["shots"], now["shots"])
        self.assertFalse(v.start.isVisibleTo(v))

    def test_history_and_ctrl_k(self):
        from actions import bind as AB
        import cinematics_actions as CA
        from actions import registry as R
        v = self.v
        self.deck()
        self.assertEqual({a.id for a in R.actions("cinematics")}, set(CA.handlers(v)))
        h = AB.history("cinematics")
        t = h.token()
        v.set_move("side")
        after = M.clone(v.doc)
        h.rollback(t)
        self.assertNotEqual(after, v.doc)
        v.undo()
        self.assertEqual(after, v.doc)
        AB.run("cinematics.camera.around")
        self.assertEqual(v.shot()["move"], "around")

    def test_the_last_works_and_a_new_one(self):
        self.deck()
        self.v.save()
        import recent_works as RW
        self.assertIn("Frasco Alba", [w.name for w in RW.collect(self.v.cfg)])

    def test_export_asks_and_goes_on(self):
        """El vídeo va a la cola; si se cierra a medias, se ofrece seguir."""
        v = self.v
        self.deck()
        v.show_page("export")
        self.assertIn("1920 × 1080", v.l_export.text())
        out = tempfile.mkdtemp()
        with mock.patch.object(v, "run_job") as go, mock.patch("free_export_ui.ask", return_value=True), \
                mock.patch("cinematics.view.QFileDialog.getSaveFileName", return_value=(os.path.join(out, "a.mp4"), "")):
            v.export_film()
        job = go.call_args[0][0]
        self.assertIsInstance(job, X.Export)
        with mock.patch.object(v, "run_job") as go, mock.patch("free_export_ui.ask", return_value=False):
            v.export_film()                                              # la versión gratuita dice que no
        go.assert_not_called()

    def test_everything_goes_back(self):
        d, v = self.deck(), self.v
        d.press("camera")
        self.f.set_on(False)
        pump(10)
        self.assertIsNone(v.mc)
        self.assertEqual((v.open_page, v.panel.isVisible()), ("camera", True))

    @unittest.skipUnless(P.HAS, P.WHY)
    def test_a_mechanism(self):
        """Sin mecanismo no hay Mechanics; con él, su selector, un motor, lo que lo sigue, y nada se mueve a mano por error."""
        from tools.captura_cinematics import gearbox
        d, v = self.deck(), self.v
        self.assertFalse(d.has_sel() or d.sel.isVisible() or d.bt["motor"].isVisible())
        v.show_page("motor")                                             # sin mecanismo no lleva a ninguna parte rara
        self.assertEqual(v.part, "cinema")
        v.show_page("")
        gearbox(v.cfg)
        v.bring_row(next(r for r in BR.rows(v.cfg, "part") if r["name"] == "Reductor"))
        self.work()
        QTest.qWait(150)
        self.assertTrue(d.has_sel() and d.sel.isVisible())
        d.picks["mech"].click()
        QTest.qWait(80)
        self.assertEqual((v.part, d.bt["motor"].isVisible(), d.bt["camera"].isVisible()), ("mech", True, False))
        d.press("motor")
        able = ME.movable(v.doc)
        self.assertEqual(v.motor_of.count(), len(able) + 1)
        nid = next(n for n, x in able if "20" in x["name"])
        v.motor_of.setCurrentIndex(v.motor_of.findData(nid))
        v.pick_motor(nid)
        v.b_motor.click()
        tr = v.doc["tracks"][-1]
        self.assertEqual((tr["what"], v.bt["motor"].value(), v.motor_box.isHidden()), ("motor", "30 rpm", False))
        self.assertIn("Rueda de 48 dientes  —  12,5 rpm al revés", v.l_moves.text())
        self.assertEqual([r[0] for r in v.tl.rows()][-3:], ["motor", "behind", "behind"])
        v.tl.grab()                                                      # se pinta
        steps = len(v.ed.history.undo) if hasattr(v.ed.history, "undo") and isinstance(v.ed.history.undo, list) else None
        v.rows["speed"].changed.emit(60, True)
        self.assertEqual(v.bt["motor"].value(), "60 rpm")
        v.m_way.changed.emit("-1")
        self.assertEqual(A.motor(v.doc, v.doc["tracks"][-1])["way"], -1)
        if steps is not None:
            self.assertEqual(len(v.ed.history.undo), steps + 2)
        v.m_way.changed.emit("1")
        for _ in range(900):                                             # los choques se buscan solos
            if v.clash is not None:
                break
            QTest.qWait(20)
        hits = v.clash["hits"]                                           # a 60 rpm la palanca pasa más de una vez
        hit = hits[0]
        self.assertEqual((hit["names"], v.bt["clash"].value()), (["Palanca", "Tope"], str(len(hits))))
        v.see_clash(hit)
        self.assertEqual([h["b"] for h in v.clashes_now()], [hit["b"]])
        v.tl.grab()
        self.assertEqual(v.red(), {hit["a"], hit["b"]})                  # las dos, en rojo
        v.stage.grab()
        self.assertEqual(v.bt["joints"].value(), "3")
        for page in ("joints", "limits", "trace", "measure"):
            d.press(page)
            self.assertEqual((v.open_page, v.part), (page, "mech"))
        d.press("joints")
        v.joint_box.itemAt(0).widget().click()
        self.assertEqual(len(v.stage.nodes), 2)
        v.stage.select([nid])
        d.press("limits")
        v.rows["lim_hi"].changed.emit(90, True)
        self.assertEqual((v.l_limit.text(), v.b_limit.isEnabled()), ("Límite puesto en este rodaje.", True))
        v.undo()
        self.assertFalse(v.b_limit.isEnabled())
        d.press("trace")
        v.stage.select([hit["a"]])
        self.assertIn("Recorre ", v.l_trace.text())
        d.press("measure")
        v.stage.select([hit["a"], hit["b"]])
        for _ in range(900):
            if v.gap is not None:
                break
            QTest.qWait(20)
        self.assertEqual(v.l_gap.text(), "Ahora: se tocan")
        for _ in range(900):
            if v.clash is not None:
                break
            QTest.qWait(20)
        hit = v.clash["hits"][0]
        d.press("clash")
        self.assertIn("«Palanca» toca «Tope» a 0:00,", v.clash_box.itemAt(0).widget().findChildren(QLabel)[0].text())
        v.stop_at_clash(hit)
        self.assertIsNone(v.clash)                                       # lo de antes ya no vale
        self.assertEqual(v.bt["motor"].value(), "60 rpm")
        for _ in range(900):
            if v.clash is not None:
                break
            QTest.qWait(20)
        self.assertEqual((v.clash["hits"], v.l_clash.text()), ([], "Nada se toca en todo el rodaje."))
        v.undo()
        v.stage.select([nid])
        v.show_page("motor")
        with mock.patch.object(A, "stops", return_value=(F(6, 5), 90.0)):
            v._fill()
        self.assertEqual(v.l_stop.text(), "Llega a su tope a 0:01,2 y ahí se queda.")
        v.stage.select([nid])
        was = M.clone(v.doc)
        for bad in (lambda: v.set_anim("turn"), lambda: v._placed({"label": "Mover", "after": {nid: np.eye(4)}})):
            bad()
            self.assertEqual(v.doc, was)
        v.player.seek(1)                                                 # lo que lleva el motor, colocado a mano a media vuelta, no salta
        arm = next(n["id"] for n in v.sc["nodes"] if n["name"].startswith("Palanca"))
        m = np.array(next(n for n in v.posed()["nodes"] if n["id"] == arm)["matrix"], float)
        v._placed({"label": "Mover", "after": {arm: m}})
        now = np.array(next(n for n in v.posed()["nodes"] if n["id"] == arm)["matrix"], float)
        self.assertTrue(np.allclose(m, now, atol=1e-6))
        v.stage.select([nid])
        v.remove_motor()
        self.assertFalse([t for t in v.doc["tracks"] if t["what"] == "motor"])
        v.put_back(M.clone(self.start))                                  # al irse el mecanismo, se vuelve a Cinema
        self.assertEqual((v.part, d.part), ("cinema", "cinema"))


if __name__ == "__main__":
    unittest.main()
