"""«Probar en 3D» con el cuerpo de PhootFlow y el ratón de verdad: mover, agrandar y girar el tatuaje, también con el cuerpo doblado.

Sin tarjeta gráfica. Se salta si no están los archivos del cuerpo."""
import json
import math
import unittest
from pathlib import Path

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
