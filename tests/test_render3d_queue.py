"""La cola de RENDER: varias tomas, progreso, cancelar en menos de dos segundos y seguir tras un cierre."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from render3d import pbr  # noqa: E402
from render3d import queue as Q  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import shots as SH  # noqa: E402
from render3d import still as ST  # noqa: E402
from tests.test_render3d_viewer import one  # noqa: E402

app = QApplication.instance() or QApplication([])
OFF = pbr.SceneOffscreen()
OK = OFF.ok
OFF.close()


@unittest.skipUnless(OK, "sin OpenGL 3.3")
class Cola(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg, self.out = os.path.join(t.name, "cfg"), os.path.join(t.name, "salida")
        self.doc = SD.new_doc("Cubo")
        sc = one()
        SD.add_scene(self.doc, sc, SD.STORE.blobs(self.cfg, self.doc["id"]))
        SD.STORE.save(self.cfg, self.doc)
        self.shot = SH.new(sc, "Frente: 1", size=(160, 200))
        p = mock.patch("export_visible.note_exports")
        self.noted = p.start()
        self.addCleanup(p.stop)
        self.q = self.queue()

    def queue(self):
        q = Q.Queue(self.cfg)
        self.addCleanup(q.shutdown)
        return q

    def task(self, **k):
        return Q.task(self.shot, self.out, **{"quality": "draft", **k})

    def slow(self):
        """Muestras que tardan, para poder parar a medias."""
        step = ST.Still.step

        def wait(s):
            time.sleep(0.05)
            return step(s)
        p = mock.patch.object(ST.Still, "step", wait)
        p.start()
        self.addCleanup(p.stop)

    def test_several_shots(self):
        seen = []
        self.q.on_update = lambda j: seen.append((j.progress, j.message))
        job = self.q.add(self.doc, [self.task(), self.task(fmt="jpg"), self.task(fmt="tif", name="Otra")])
        self.assertTrue(job.wait(30), job.message)
        self.assertEqual((job.status, job.warnings), ("done", []))
        self.assertEqual(sorted(os.listdir(self.out)), ["Frente_ 1.jpg", "Frente_ 1.png", "Otra.tif"])
        for f in job.result:
            self.assertEqual((QImage(f).width(), QImage(f).height()), (160, 200))
        prog = [p for p, _m in seen]
        self.assertEqual(prog, sorted(prog))
        self.assertFalse(job.data["preview"].isNull())
        self.assertEqual(self.noted.call_count, 3)
        again = self.q.add(self.doc, [self.task()])
        again.wait(30)
        self.assertTrue(again.result[0].endswith("Frente_ 1-2.png"))                 # nunca pisa
        self.assertEqual(self.q.pending(), [])

    def test_cancel_quickly_and_leave_nothing(self):
        self.slow()
        job = self.q.add(self.doc, [self.task(quality="normal")])
        other = self.q.add(self.doc, [self.task()])
        while not job.progress:
            time.sleep(0.01)
        t = time.time()
        self.q.cancel(other.id)
        self.q.cancel(job.id)
        self.assertTrue(job.wait(20))
        self.assertLess(time.time() - t, 15)
        self.assertEqual((job.status, other.status, os.listdir(self.out)), ("cancelled", "cancelled", []))
        self.assertEqual(self.queue().pending(), [])                                 # cancelado no es «a medias»

    def test_goes_on_after_closing(self):
        self.slow()
        job = self.q.add(self.doc, [self.task(name="a"), self.task(name="b"), self.task(name="c")])
        while not job.data["files"]:
            time.sleep(0.01)
        self.q.shutdown()
        q = self.queue()
        (p,) = q.pending()
        self.assertEqual((p["name"], p["total"]), ("Cubo", 3))
        self.assertIn(p["done"], (1, 2))
        first = os.path.getmtime(os.path.join(self.out, "a.png"))
        job = q.resume(p["id"])
        self.assertIsNone(q.resume(p["id"]))                                         # dos veces, no
        self.assertTrue(job.wait(30))
        self.assertEqual(sorted(os.listdir(self.out)), ["a.png", "b.png", "c.png"])
        self.assertEqual(os.path.getmtime(os.path.join(self.out, "a.png")), first)   # lo hecho no se repite
        self.assertEqual(self.queue().pending(), [])

    def test_the_scene_is_the_one_of_then(self):
        self.slow()
        job = self.q.add(self.doc, [self.task()])
        self.doc["nodes"].clear()
        self.assertTrue(job.wait(30))
        self.assertEqual(job.status, "done")

    def test_one_that_fails_does_not_stop_the_rest(self):
        bad = os.path.join(self.cfg, "archivo")
        with open(bad, "w") as f:
            f.write("x")
        job = self.q.add(self.doc, [{**self.task(name="mal"), "folder": bad}, self.task(name="bien")])
        self.assertTrue(job.wait(30))
        self.assertEqual((job.status, len(job.warnings), os.listdir(self.out)), ("done", 1, ["bien.png"]))
        job = self.q.add(self.doc, [{**self.task(), "folder": bad}])
        self.assertTrue(job.wait(30))
        self.assertEqual(job.status, "failed")

    def test_damaged_files_and_discard(self):
        d = os.path.join(self.cfg, "render", "cola")
        os.makedirs(d)
        for n, data in (("x.json", b"\0" * 50), ("y.json", b"{}")):
            with open(os.path.join(d, n), "wb") as f:
                f.write(data)
        with open(os.path.join(d, "z.json"), "w") as f:
            json.dump({"id": "z", "status": "open", "doc": self.doc, "tasks": [self.task()]}, f)
        self.assertEqual([p["id"] for p in self.q.pending()], ["z"])
        self.q.discard("z")
        self.assertEqual(self.q.pending(), [])


if __name__ == "__main__":
    unittest.main()
