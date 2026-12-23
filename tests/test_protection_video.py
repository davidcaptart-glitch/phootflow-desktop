"""Copia protegida de un vídeo: reducida, con la marca en todos los fotogramas y sin dejar nada a medias."""
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from protection import profiles as PP  # noqa: E402
from protection import video as PV  # noqa: E402
from protection import watermark as WM  # noqa: E402


def movie(path, n=12, size=(640, 360)):
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 30, size)
    for k in range(n):
        w.write(np.full((size[1], size[0], 3), 60 + 8 * k, np.uint8))
    w.release()
    return path


def frames(path):
    cap, out = cv2.VideoCapture(path), []
    while True:
        ok, a = cap.read()
        if not ok:
            break
        out.append(a)
    cap.release()
    return out


class VideoProtegido(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.src = movie(os.path.join(t.name, "niño.mp4"))
        self.out = os.path.join(t.name, "copia", "vista.mp4")

    def test_marca_en_todos_y_reducido(self):
        with open(self.src, "rb") as f:
            before = f.read()
        prof = {**PP.get("medium"), "max_px": 320}
        seen = []
        r = PV.render(self.src, prof, self.out, {"studio": "Estudio"}, seen.append)
        got = frames(self.out)
        self.assertEqual([r["width"], r["height"], r["frames"], len(got), r["marked"], seen[-1]], [320, 180, 12, 12, True, 1.0])
        for a in got:
            self.assertGreater(np.ptp(a.astype(int)), 25)
        with open(self.src, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_la_marca_es_la_de_las_imagenes(self):
        marks = PP.get("high")["marks"]
        img = np.random.default_rng(1).integers(0, 255, (180, 320, 3), np.uint8)
        add, keep = PV._mark((320, 180), marks, {"studio": "Estudio"})
        fast = np.clip(img[..., ::-1] * keep + add + 0.5, 0, 255).astype(np.uint8)[..., ::-1]
        self.assertLessEqual(np.abs(fast.astype(int) - WM.apply(img, marks, {"studio": "Estudio"})).max(), 3)

    def test_sin_marca_solo_si_el_perfil_lo_dice(self):
        r = PV.render(self.src, PP.get("delivery"), self.out)
        self.assertEqual([r["marked"], r["width"]], [False, 640])

    def test_parar_o_fallar_no_deja_nada(self):
        def stop():
            raise InterruptedError
        with self.assertRaises(InterruptedError):
            PV.render(self.src, PP.get("medium"), self.out, check=stop)
        self.assertEqual(os.listdir(os.path.dirname(self.out)), [])
        bad = os.path.join(self.dir, "roto.mp4")
        with open(bad, "wb") as f:
            f.write(b"\0" * 5000)
        for p in (bad, os.path.join(self.dir, "no.mp4")):
            with self.assertRaises(PV.RenditionError):
                PV.render(p, PP.get("medium"), self.out)


if __name__ == "__main__":
    unittest.main()
