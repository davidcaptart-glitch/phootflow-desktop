"""El giro de 360° y el recorrido entre cámaras: la geometría del movimiento y los archivos que salen de la cola."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from render3d import motion as MO  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import shots as SH  # noqa: E402
from tests import test_render3d_queue as TQ  # noqa: E402
from tests.test_render3d_viewer import at, one, solid  # noqa: E402


class Movimiento(unittest.TestCase):
    def test_turn_keeps_backdrop_and_geometry(self):
        sc = one()
        child = SC.add_object(sc, solid(10), matrix=at(50, 0, 0), parent=sc["nodes"][0]["id"])
        back = SC.add_object(sc, solid(10), matrix=at(0, 0, -900))
        sc["nodes"][-1]["role"] = "backdrop"
        t = MO.turned(sc, 90, (100, 5, 0))
        wm, was = SC.world_matrices(t), SC.world_matrices(sc)
        np.testing.assert_allclose(wm[back], was[back])
        p = was[child][:3, 3] - [100, 0, 0]
        np.testing.assert_allclose(wm[child][:3, 3], [100 + p[2], p[1], -p[0]], atol=1e-9)      # el hijo gira una sola vez
        self.assertIs(t["meshes"], sc["meshes"])
        full = SC.world_matrices(MO.turned(sc, 360, (100, 5, 0)))
        np.testing.assert_allclose(full[child], was[child], atol=1e-9)

    def test_path_passes_through_the_shots(self):
        sc = one()
        a, b, c = SH.new(sc, "a"), SH.new(sc, "b"), SH.new(sc, "c")
        a["view"]["yaw"], b["view"]["yaw"], c["view"]["yaw"] = 350.0, 10.0, 60.0
        b.update(fstop=2.8, focal=50.0)
        for t, s in ((0, a), (0.5, b), (1, c)):
            got = MO.between([a, b, c], t)
            np.testing.assert_allclose(SH.camera(got).eye(), SH.camera(s).eye(), atol=1e-6)
            self.assertAlmostEqual(got["focal"], s["focal"])
            np.testing.assert_allclose(SH.lens(got), SH.lens(s), rtol=1e-6)
        mid = SH.camera(MO.between([a, b], 0.5)).yaw % 360
        self.assertAlmostEqual(min(mid, 360 - mid), 0, places=6)                                 # por el lado corto
        eyes = np.array([SH.camera(MO.between([a, b, c], k / 60)).eye() for k in range(61)])
        step = np.linalg.norm(np.diff(eyes, axis=0), axis=1)
        self.assertLess(step[0], step.max() / 5)                                                 # arranca y frena
        self.assertLess(np.abs(np.diff(step)).max(), step.max() / 4)                             # sin tirones

    def test_sizes_and_frames(self):
        self.assertEqual(MO.video_size((3000, 3750)), (1536, 1920))
        self.assertEqual(MO.video_size((301, 200)), (300, 200))
        s = SH.new(one())
        self.assertEqual(MO.frames(MO.turntable_task(s, "x", 6)), 180)
        self.assertEqual(MO.frames(MO.turntable_task(s, "x", photos=36)), 36)
        self.assertEqual(MO.frames(MO.path_task([s, s, s], "x", 2)), 120)
        with self.assertRaises(ValueError):
            MO.path_task([s], "x")


@unittest.skipUnless(TQ.OK, "sin OpenGL 3.3")
class Salida(unittest.TestCase):
    setUp, queue, slow = TQ.Cola.setUp, TQ.Cola.queue, TQ.Cola.slow

    def test_turntable_video(self):
        import cv2
        job = self.q.add(self.doc, [MO.turntable_task(self.shot, self.out, 1, quality="draft")])
        self.assertTrue(job.wait(60))
        self.assertEqual((job.status, job.warnings, os.listdir(self.out)), ("done", [], ["Frente_ 1 · giro.mp4"]))
        v = cv2.VideoCapture(job.result[0])
        got = []
        while True:
            ok, f = v.read()
            if not ok:
                break
            got.append(f.astype(int))
        v.release()
        self.assertEqual((len(got), got[0].shape), (30, (200, 160, 3)))
        diff = [np.abs(a - got[0]).mean() for a in got]
        self.assertLess(diff[-1], max(diff) * 0.7)                                               # vuelve a donde empezó
        self.assertGreater(max(diff), 2)

    def test_turntable_photos(self):
        job = self.q.add(self.doc, [MO.turntable_task(self.shot, self.out, photos=4, quality="draft")])
        self.assertTrue(job.wait(60))
        self.assertEqual(sorted(os.listdir(job.result[0])), ["001.png", "002.png", "003.png", "004.png"])
        self.assertEqual(os.listdir(self.out), ["Frente_ 1 · giro"])

    def test_path_and_cancel(self):
        b = SH.clean({**self.shot, "id": "b"})
        b["view"]["yaw"] += 40
        job = self.q.add(self.doc, [MO.path_task([self.shot, b], self.out, 0.5, quality="draft")])
        self.assertTrue(job.wait(60))
        self.assertEqual((job.status, job.warnings), ("done", []))
        self.slow()
        for t in (MO.path_task([self.shot, b], self.out), MO.turntable_task(self.shot, self.out, photos=24)):
            job = self.q.add(self.doc, [t])
            while job.progress < 0.01:
                self.assertFalse(job.is_final)
            job.cancel()
            self.assertTrue(job.wait(5))
            self.assertEqual(os.listdir(self.out), ["Frente_ 1 · recorrido.mp4"])


if __name__ == "__main__":
    unittest.main()
