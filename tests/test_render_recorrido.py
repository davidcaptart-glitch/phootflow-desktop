"""RENDER, repaso de cierre: lo que no se puede perder (docs/render_cierre.md)."""
import errno
import os
import time
import unittest
from unittest import mock

from render3d import lights as LT
from render3d import scene_doc as SD
from tests.test_render_view import GL, Base


def full(*_a, **_k):
    raise OSError(errno.ENOSPC, "No space left on device")


class NoSePierde(Base):
    def setUp(self):
        super().setUp()
        self.asked, self.answer = [], False
        self.v._ask = lambda t: self.asked.append(t) or self.answer
        self.assertTrue(self.v.import_file(self.path))

    def test_con_el_disco_lleno_no_se_cambia_de_escena_sin_preguntar(self):
        v = self.v
        v.save_now()
        other = SD.STORE.duplicate(self.cfg, v.doc)["id"]
        v.add_light(next(iter(LT.TYPE_NAMES)))
        now = v.doc["id"]
        with mock.patch.object(SD.STORE, "save", full):
            for go in (v.new_scene, lambda: v.open_id(other)):
                self.asked.clear()
                go()
                self.assertEqual(v.doc["id"], now)
                self.assertIn("disco está lleno", self.asked[0])
            v.duplicate()
            self.assertEqual(v.doc["id"], now)
            self.assertTrue(v._save.isActive())              # se sigue intentando
        self.assertTrue(v.save_now())
        self.assertEqual(len(SD.STORE.load(self.cfg, now)["lights"]), len(v.doc["lights"]))

    def test_una_danada_se_abre_desde_library(self):
        v = self.v
        v.save_now(version=True)
        pid, path = v.doc["id"], v.path()
        v.new_scene()
        with open(path, "wb") as f:
            f.write(b"\0" * 300)
        self.said.clear()
        self.assertTrue(v.open_path(path))
        self.assertEqual(v.doc["id"], pid)
        self.assertFalse(v.empty)
        self.assertIn("dañada", self.said[0])

    @unittest.skipUnless(GL, "sin OpenGL 3.3")
    def test_un_video_cortado_no_se_da_por_bueno(self):
        import cv2
        real = cv2.VideoWriter

        class Short:
            """Un disco que se llena a la mitad: OpenCV no se queja."""
            def __init__(self, *a):
                self.w, self.n = real(*a), 0

            def write(self, img):
                self.n += 1
                if self.n <= 15:
                    self.w.write(img)

            def __getattr__(self, k):
                return getattr(self.w, k)
        v = self.v
        v.edit_shot(size=(320, 240))
        v.set_output(kind="turntable", photos=0, seconds=1.0, quality="draft")
        self.said.clear()
        with mock.patch.object(cv2, "VideoWriter", Short):
            v.render()
            self.wait(lambda: v.job().is_final, 90)
        self.wait(lambda: self.said, 10)
        self.assertEqual(v.job().status, "failed")
        self.assertIn("cortado", " ".join(self.said))
        self.assertEqual([f for f in os.listdir(v.renders_dir()) if f.endswith(".mp4")], [])

    @unittest.skipUnless(GL, "sin OpenGL 3.3")
    def test_cerrar_a_mitad_y_seguir_otro_dia(self):
        v = self.v
        v.edit_shot(size=(640, 480))
        v.set_output(kind="turntable", photos=0, seconds=4.0, quality="normal")
        v.render()
        self.wait(lambda: v.job().progress > 0.03, 60)
        v.shutdown()
        d = v.renders_dir()
        self.assertEqual([f for f in os.listdir(d) if ".part" in f] if os.path.isdir(d) else [], [])
        w = self.make()
        w.open_id(v.doc["id"])
        (p,) = w.queue.pending()
        w.resume_pending(p["id"])
        self.assertIsNotNone(w.job())
        time.sleep(0.2)
        w.cancel_render()
        self.wait(lambda: w.job().is_final, 30)
        self.assertEqual(w.queue.pending(), [])

    def test_sin_sitio_no_se_empieza_y_se_dice(self):
        v = self.v
        with mock.patch.object(v.queue, "add", full):
            self.assertFalse(v.render())
        self.assertIn("disco está lleno", self.said[-1])


if __name__ == "__main__":
    unittest.main()
