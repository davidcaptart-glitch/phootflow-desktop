"""«Probar en 3D» con el cuerpo de PhootFlow y el ratón de verdad: mover, agrandar y girar el tatuaje, también con el cuerpo doblado.

Sin tarjeta gráfica. Se salta si no están los archivos del cuerpo."""
import json
import math
import unittest
from pathlib import Path
from unittest import mock

import tests.test_tattoo_try3d as B

import numpy as np
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from body3d import source as BS
from tattoo import body as TB
from tattoo import placement as PL
from tattoo import stage as S

W, H = 900, 700


@unittest.skipUnless(BS.ready(), "sin los archivos del cuerpo")
class OnBody(B.Window):
    SPEC = {"sex": "male", "height_mm": 1780}

    def model(self, *_a, **_k):
        self.map = TB.add(self.doc, self.SPEC)
        self.st = S.open_stage(self.map)
        return self.st

    def put(self, **kw):
        b = self.st.body
        el, wr = b.joint("lowerarm01.L"), b.joint("wrist.L")
        self._p = PL.place(self.doc, self.map, self.did, b.hit(el + (wr - el) * 0.4, (0.9, 0, 0.5)), **kw)
        return self._p

    def setUp(self):
        super().setUp()
        self.c = self.t.canvas
        self.c.resize(W, H)
        self.c._fit = False
        self.c.look_at_tattoo(2.5)

    # ------------------------------------------------------------------ el ratón
    def mouse(self, kind, x, y, buttons=Qt.LeftButton):
        b = Qt.NoButton if kind == QMouseEvent.MouseMove else Qt.LeftButton
        q = QPointF(x, y)
        QApplication.sendEvent(self.c, QMouseEvent(kind, q, QPointF(self.c.mapToGlobal(QPoint(int(x), int(y)))), b, buttons, Qt.NoModifier))

    def drag(self, a, z, steps=4):
        self.mouse(QMouseEvent.MouseButtonPress, *a)
        for k in np.linspace(0, 1, steps + 1)[1:]:
            self.mouse(QMouseEvent.MouseMove, *(np.asarray(a) + (np.asarray(z) - a) * k))
            B.APP.processEvents()
        self.mouse(QMouseEvent.MouseButtonRelease, *z, Qt.NoButton)
        self.ready()

    def three_gestures(self):
        """Mover, agrandar y girar arrastrando; devuelve lo que ha cambiado en cada uno."""
        path = Path(self.path).read_bytes()
        k = self.c.knobs()
        c = np.array(k["center"])
        a = json.dumps(self.p["anchor"])
        inside = c + (np.array(k["br"]) - c) * 0.35                                          # dentro del dibujo, lejos de las asas
        self.drag(inside, inside + [4, 30])
        self.assertNotEqual(json.dumps(self.p["anchor"]), a)
        after = np.array(self.c.knobs()["center"])
        self.assertLess(np.linalg.norm(after - (c + [4, 30])), 6)                            # se queda donde se ha soltado
        self.assertAlmostEqual(self.p["size_mm"][0], 30, delta=0.05)
        k = self.c.knobs()
        c, br = np.array(k["center"]), np.array(k["br"])
        ratio = self.p["size_mm"][1] / self.p["size_mm"][0]
        self.drag(br, c + (br - c) * 1.3)
        self.assertAlmostEqual(self.p["size_mm"][0], 39, delta=0.3)
        self.assertAlmostEqual(self.p["size_mm"][1] / self.p["size_mm"][0], ratio, places=3)
        k = self.c.knobs()
        c, r = np.array(k["center"]), np.array(k["rot"]) - k["center"]
        t = math.radians(30)
        self.drag(c + r, c + [r[0] * math.cos(t) - r[1] * math.sin(t), r[0] * math.sin(t) + r[1] * math.cos(t)])
        self.assertAlmostEqual(self.p["rot"], 30, delta=1)
        self.assertEqual(Path(self.path).read_bytes(), path)                                 # el dibujo no se toca (D-309)
        for _ in range(3):
            self.v.undo()
        self.assertEqual((json.dumps(self.p["anchor"]), self.p["size_mm"][0], self.p["rot"]), (a, 30, 0))

    def test_move_size_and_turn_with_the_mouse(self):
        self.three_gestures()

    # ------------------------------------------------------------------ mover el cuerpo (D-318)
    def bend(self, i):
        self.t._panel("body")
        self.t.b_quick[i][0].click()
        self.ready()
        self.c.look_at_tattoo(3)

    def bent_gestures(self, i):
        self.bend(i)
        pose = dict(self.t.pose)
        self.assertEqual([b.isChecked() for b, _v in self.t.b_quick].index(True), i)
        self.three_gestures()
        self.assertEqual(self.t.pose, pose)                                                  # mover el tatuaje no endereza el brazo

    def test_gestures_elbow_bent(self):
        self.bent_gestures(1)

    def test_gestures_arm_up(self):
        self.bent_gestures(2)

    def test_gestures_fist(self):
        self.bent_gestures(4)

    def test_the_camera_looks_past_what_is_in_front(self):
        """Con el brazo doblado la cabeza tapaba el tatuaje: la vista se aparta hasta verlo."""
        from render3d.pick import ray_hit
        for k in (0, 1, 2):
            self.bend(k)
            self.c.look_at_tattoo(3)
            cam, p = self.c.layout3d.cams[self.c.layout3d.main], self.c._frame3["p"][-1]
            y, x = np.radians(cam.yaw), np.radians(cam.pitch)
            d = np.array([np.sin(y) * np.cos(x), np.sin(x), np.cos(y) * np.cos(x)])
            h = ray_hit(self.c.surface.pos, self.c.surface.tri, p + d * 3, d)
            self.assertTrue(h is None or h[3] > cam.dist, k)

    def test_off_and_closed_the_body_stays(self):
        self.bend(1)
        pose, undo = dict(self.t.pose), self.v.hist.labels()
        self.assertTrue(pose)
        self.assertTrue(self.c.joints)
        self.assertFalse(self.t.bend_mm.isHidden())
        self.assertEqual(self.t.mm["rest"].text(), "30 × 15 mm")                           # lo dibujado mide 40 × 20 (D-353)
        self.assertRegex(self.t.mm["bent"].text(), r"\d+ × \d+ mm")
        self.t.b_on.click()
        self.assertEqual(self.c.joints, [])
        self.assertEqual(self.t.pose, pose)
        self.assertTrue(self.c.knobs())                                                      # las asas siguen
        for k in ("list", ""):
            self.t._panel(k)
            self.assertEqual((self.t.pose, self.c.joints), (pose, []))
        self.assertEqual(self.v.hist.labels(), undo)                                         # mirar no gasta Ctrl+Z
        self.v.save_now()
        self.v.open_project(self.v.doc["id"])                                                # se guarda con el proyecto
        self.ready()
        self.assertEqual(self.t.pose, pose)
        self.t._panel("body")
        self.assertTrue(self.t.b_on.isChecked() and self.c.joints)
        self.t.b_normal.click()
        self.ready()
        self.assertEqual((self.t.pose, self.p["size_mm"][0]), ({}, 30))

    def test_undo_takes_back_the_last_thing_also_the_pose(self):
        t, h = self.t, self.v.hist
        n, size = len(h.labels()), list(self.p["size_mm"])
        self.bend(1)
        first = dict(t.pose)
        self.bend(2)
        second = dict(t.pose)
        self.assertEqual(h.labels()[n:], ["Cambiar la postura"] * 2)
        t.s_w.setValue(22)
        self.ready()
        self.assertNotEqual(self.p["size_mm"], size)
        self.v.undo()                                                                        # lo último: el tamaño
        self.ready()
        self.assertEqual((t.pose, self.v.doc["bodymaps"][0]["placements"][0]["size_mm"]), (second, size))
        self.v.undo()
        self.ready()
        self.assertEqual((t.pose, self.t.last["pose"]), (first, first))
        self.v.undo()
        self.ready()
        self.assertEqual((t.pose, t.b_normal.isEnabled(), len(h.labels())), ({}, False, n))
        self.v.redo()
        self.ready()
        self.assertEqual((t.pose, self.t.last["pose"]), (first, first))
        j = next(j for j in self.c.joints if j["name"] == "Codo")                           # arrastrar un punto: un paso, al soltar
        k = len(h.labels())
        t._bent(j, None, False)
        for i in range(4):
            t._bent(j, (10 * i, 10 * i), False)
        self.assertEqual(len(h.labels()), k)
        t._bent(j, (40, 40), True)
        self.ready()
        self.assertNotEqual(t.pose, first)
        self.assertEqual(len(h.labels()), k + 1)
        self.v.undo()
        self.ready()
        self.assertEqual(t.pose, first)

    def test_a_point_over_the_tattoo_moves_aside(self):
        b = self.st.body
        el = b.joint("lowerarm01.L")
        self.t._moved({"anchor": self.t.canvas.stage.hit(el + [300, 0, 0], (-1, 0, 0))}, True)   # encima del codo
        self.ready()
        self.bend(1)
        i = [j["name"] for j in self.c.joints].index("Codo")
        real, shown = (x[i] for x in self.c.joint_spots())
        self.assertGreater(np.linalg.norm(real - shown), 20)
        self.assertEqual(self.c._joint_at(*shown)["name"], "Codo")
        for k, v in self.c.knobs().items():
            self.assertTrue(k == "center" or self.c._joint_at(*v) is None, k)                 # ninguna asa queda debajo de un punto
        size, deg = list(self.p["size_mm"]), self.t.pose["elbow.L"]
        got = []
        for way in ((80, 0), (0, 80)):                                                       # el codo solo dobla en un plano: uno de los dos lo mueve
            shown = self.c.joint_spots()[1][i]
            self.drag(shown, shown + way)
            got.append(abs(self.t.pose["elbow.L"] - deg))
        self.assertGreater(max(got), 5, got)
        self.assertEqual(self.p["size_mm"], size)

    # ------------------------------------------------------------------ configurar el cuerpo (D-319, D-321)
    def test_another_body_same_tattoo(self):
        t, m = self.t, self.v.doc["bodymaps"][0]
        t._panel("setup")
        self.assertFalse(t.setup.box.isHidden())
        self.assertTrue(t.setup.rows["bust"].isHidden())                                     # en un hombre no salen
        a, was = json.dumps(self.p, sort_keys=True), json.dumps(m["body"], sort_keys=True)
        t.setup.s["weight"].setValue(80)
        t.setup.s["weight"].setValue(95)
        self.ready()
        self.assertEqual(m["body"]["weight"], 0.95)
        t.setup.b_preset["muscular"].click()
        t.setup.s["arm"].setValue(40)
        self.assertIn("1 cambiada", t.setup.b_parts.text())
        t.setup.b_sex["female"].click()
        self.ready()
        self.assertEqual((m["body"]["sex"], m["body"]["muscle"], m["body"]["shape"]), ("female", 1.0, {"arm": 0.4}))
        self.assertFalse(t.setup.rows["bust"].isHidden())
        t.setup.s["firm"].setValue(80)
        self.ready()
        self.assertAlmostEqual(m["body"]["firm"], 0.2)                                       # más caído = menos firme
        self.assertEqual(json.dumps(self.p, sort_keys=True), a)                              # ni el sitio ni los milímetros cambian
        la = self.c.current()
        self.assertEqual([round(x) for x in la["size_mm"]], [30, 15])
        self.assertTrue(t.last["report"]["can"])
        self.assertEqual(t.setup.say.text(), "")
        n = 0
        while json.dumps(self.v.doc["bodymaps"][0]["body"], sort_keys=True) != was and n < 9:
            self.v.undo()
            n += 1
        self.assertEqual(n, 5)                                                               # peso (las dos veces, uno), cuerpo, brazo, mujer y caída
        self.assertEqual(t.setup.s["weight"].value(), 50)

    def test_the_spot_is_the_same_piece_of_skin(self):
        """Centro del tatuaje respecto del codo y la muñeca, en hombre y en mujer."""
        def along():
            b = self.c.stage.body
            el, wr = b.joint("lowerarm01.L"), b.joint("wrist.L")
            p = self.c._frame3["p"][-1]
            return float((p - el) @ (wr - el) / ((wr - el) @ (wr - el)))
        a = along()
        self.t._panel("setup")
        self.t.setup.b_sex["female"].click()
        self.ready()
        self.assertAlmostEqual(along(), a, delta=0.05)

    def test_covered_in_the_other_body_is_told_not_removed(self):
        b = self.c.stage.body
        chest = self.c.stage.hit(b.joint("spine01") * [0, 1, 0] + [60, 0, 600], (0, 0, -1))
        self.t._moved({"anchor": chest}, True)
        self.ready()
        self.assertEqual(self.p["anchor"], chest)
        self.t._panel("setup")
        self.t.setup.b_sex["female"].click()
        self.ready()
        self.assertEqual(self.t.setup.say.text(), TB.UNDER)
        self.assertEqual((len(self.v.doc["bodymaps"][0]["placements"]), self.p["anchor"]), (1, chest))
        self.t.setup.b_sex["male"].click()
        self.ready()
        self.assertEqual(self.t.setup.say.text(), "")
        self.assertIsNotNone(self.c.current())

    def test_underwear_switch(self):
        """Solo la orden y el proyecto: la prueba no pinta el cuerpo sin ropa."""
        t, m = self.t, self.v.doc["bodymaps"][0]
        t._panel("setup")
        self.assertTrue(t.setup.b_under.isChecked())                                         # de fábrica, puesta
        self.assertNotIn("underwear", m)
        a = json.dumps(m["placements"], sort_keys=True)
        with mock.patch.object(t, "ask") as ask:
            t.setup.b_under.click()
            self.assertIs(m["underwear"], False)
            t.setup.b_sex["female"].click()                                                  # otro cuerpo: el interruptor no se mueve solo
            self.assertFalse(t.setup.b_under.isChecked())
            t.setup.b_under.click()
            self.assertNotIn("underwear", m)
            self.v.undo()
            self.assertFalse(t.setup.b_under.isChecked())
            self.v.undo()
            self.v.undo()
            self.assertTrue(t.setup.b_under.isChecked())
            self.assertTrue(ask.called)
        m = self.v.doc["bodymaps"][0]
        self.assertNotIn("underwear", m)
        self.assertEqual(json.dumps(m["placements"], sort_keys=True), a)

    def test_saved_with_a_name(self):
        t, m = self.t, self.v.doc["bodymaps"][0]
        self.assertEqual(t.b_model.text(), "Cuerpo · hombre, 178 cm")
        t._panel("setup")
        t.setup.s["height_mm"].setValue(182)
        self.assertEqual(t.b_model.text(), "Cuerpo · hombre, 182 cm")
        with mock.patch.object(t, "_ask_name", return_value="Luis"):
            t.setup.b_save.click()
        self.assertEqual((m["name"], t.b_model.text()), ("Luis", "Cuerpo · Luis, 182 cm"))
        t.setup.b_preset["slim"].click()
        self.ready()
        t._fill_models()
        acts = {a.text(): a for a in t.model_menu.actions()}
        self.assertTrue({"Configurar el cuerpo…", "Usar un escaneo…", "Otro modelo…"} <= set(acts))
        acts["Luis, 182 cm"].trigger()                                                       # vuelve el guardado, no el que se ha cambiado
        self.ready()
        self.assertEqual((m["body"]["weight"], t.setup.s["weight"].value(), self.p["size_mm"][0]), (0.5, 50, 30))
        t.setup.b_done.click()
        self.assertTrue(t.panel.isHidden() and t.inset.isHidden())

    def test_outside_turns_the_view_only(self):
        cam = self.c.layout3d.cams[self.c.layout3d.main]
        yaw, was = cam.yaw, json.dumps(self.v.doc["bodymaps"], sort_keys=True)
        self.drag((20, H - 200), (120, H - 200))
        self.assertNotAlmostEqual(cam.yaw, yaw, places=2)
        self.assertEqual(json.dumps(self.v.doc["bodymaps"], sort_keys=True), was)


for _n in [n for n in dir(B.Window) if n.startswith("test_")]:                                # las de la ventana ya se pasan en su archivo
    setattr(OnBody, _n, None)

if __name__ == "__main__":
    unittest.main()
