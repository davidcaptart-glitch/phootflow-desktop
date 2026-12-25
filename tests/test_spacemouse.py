"""El ratón 3D con un aparato simulado: informes, movimiento del visor, botones y la escucha de Windows. No se ha probado con uno de verdad."""
import struct
import sys
import time
import unittest
from unittest import mock

import numpy as np
from PySide6.QtWidgets import QApplication

from render3d import nav as NV
from render3d import scene as SC
from render3d import spacemouse as SM
from render3d.viewer import SceneViewer

app = QApplication.instance() or QApplication([])


def rep(i, *v):
    return bytes([i]) + struct.pack(f"<{len(v)}h", *v)


class Informes(unittest.TestCase):
    def test_leer(self):
        self.assertTrue(np.allclose(SM.read(rep(1, 350, 0, 0))["move"], (1, 0, 0)))
        self.assertTrue(np.allclose(SM.read(rep(1, 0, 350, 0))["move"], (0, 0, 1)))
        self.assertTrue(np.allclose(SM.read(rep(2, 0, 0, -350))["spin"], (0, 1, 0)))
        both = SM.read(rep(1, 0, 0, -175, 350, 0, 0))
        self.assertTrue(np.allclose(both["move"], (0, .5, 0)) and np.allclose(both["spin"], (1, 0, 0)))
        self.assertTrue(np.allclose(SM.read(rep(1, 9000, 5, -9))["move"], (1, 0, 0)))       # tope y zona quieta
        self.assertEqual(SM.read(bytes([3, 2, 0])), {"keys": 2})

    def test_lo_que_no_se_entiende(self):
        for d in (b"", b"\x01", b"\x01\x02\x03", bytes([23, 90, 0]), b"\x09" * 13):
            self.assertEqual(SM.read(d), {})


class Mano(unittest.TestCase):
    def setUp(self):
        self.v = v = type("Visor", (SceneViewer,), {"cad": True})()
        v.env = "forms"
        v.resize(600, 400)
        sc = SC.new_scene()
        SC.add_object(sc, SC.prim(np.array([[-50, 0, 50], [50, 0, 50], [50, 0, -50]], float), np.array([[0, 1, 2]])), "Suelo", oid="a")
        v.set_scene(sc)
        v._fit = False
        v._fit_views()
        self.cam = v.layout3d.cams[v.layout3d.main]
        self.h = h = SM.Hub()
        self.here = v
        for o, n, f in ((h, "target", lambda: self.here), (SM, "speed", lambda: self.speed), (SM, "inverted", lambda: self.inv)):
            m = mock.patch.object(o, n, f)
            m.start()
            self.addCleanup(m.stop)
        self.speed, self.inv = "", False
        self.addCleanup(v.deleteLater)
        self.addCleanup(h.close)

    def push(self, *data, n=5):
        """La mano se queda empujando `n` instantes de 20 ms y suelta."""
        was = self.cam.state()
        for d in data:
            self.h.feed(d)
        for _i in range(n):
            self.h.last = time.monotonic() - .02
            self.h.tick()
        self.h.feed(rep(1, 0, 0, 0)), self.h.feed(rep(2, 0, 0, 0)), self.h.tick()
        self.assertFalse(self.h.timer.isActive())
        now = self.cam.state()
        return was, now

    def right(self):
        return (self.cam.axes() @ -self.cam.target)[0]

    def test_empujar_y_girar(self):
        a = self.right()
        self.push(rep(1, 300, 0, 0))
        self.assertGreater(self.right(), a)                            # la pieza va con la mano
        was, now = self.push(rep(1, 0, 300, 0))
        self.assertLess(now["dist"], was["dist"])                      # hacia ti, más cerca
        front = self.cam.target + self.cam.axes()[2] * 10
        self.push(rep(2, 0, 0, -300))
        self.assertGreater((self.cam.axes() @ (front - self.cam.target))[0], 0.1)

    def test_velocidad_y_al_reves(self):
        def step():
            a = self.right()
            self.push(rep(1, 300, 0, 0))
            return self.right() - a
        one = step()
        self.speed = "fast"
        self.assertGreater(step(), one * 1.5)
        self.inv = True
        self.assertLess(step(), 0)

    def test_sin_nadie_delante_o_desenchufado(self):
        self.here = None
        was, now = self.push(rep(1, 300, 0, 0))
        self.assertEqual(was, now)
        self.here = self.v
        self.h.feed(rep(1, 300, 0, 0))
        self.h.at -= 5
        was = self.cam.state()
        self.h.tick()
        self.assertEqual((self.cam.state(), self.h.timer.isActive()), (was, False))

    def test_botones_una_vez_por_pulsacion(self):
        with mock.patch("actions.bind.run") as run:
            for k in (1, 1, 0, 2, 0, 4):
                self.h.feed(bytes([3, k, 0]))
        self.assertEqual([c.args[0] for c in run.call_args_list], ["forms.views.menu", "forms.nav.fit"])


@unittest.skipUnless(sys.platform == "win32", "Raw Input es de Windows")
class Windows(unittest.TestCase):
    def test_se_escucha_y_se_suelta(self):
        SM._bye()
        for _i in range(2):
            got = []
            p = SM.Port(got.append)
            self.assertTrue(p.hwnd)
            SM._u.SendMessageW(SM.W.HWND(p.hwnd), SM.WM_INPUT, 0, 0)   # un aviso sin datos no rompe nada
            self.assertEqual(got, [])
            p.close()
            self.assertIsNone(p.hwnd)

    def test_el_paquete_de_windows(self):
        raw = bytes(SM._Header(2, 0, None, 0)) + struct.pack("<II", 7, 2) + rep(1, 350, 0, 0) + rep(2, 0, 0, 0)
        self.assertEqual(SM.reports(raw), [rep(1, 350, 0, 0), rep(2, 0, 0, 0)])
        self.assertEqual(SM.reports(raw[:-3]), [rep(1, 350, 0, 0)])
        self.assertEqual(SM.reports(bytes(40)), [])

    def test_nav_instala_un_solo_receptor(self):
        v = type("Visor", (SceneViewer,), {"cad": True})()
        self.addCleanup(v.deleteLater)
        NV.install(v, "forms")
        self.assertIn(v, SM._hub.viewers)


if __name__ == "__main__":
    unittest.main()
