"""Lo exportado fuera de lo que LIBRARY lee (`library.exports.record_export`): en una cola, nunca bloquea ni falla."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from library import catalog as C  # noqa: E402
from library import exports as LX  # noqa: E402


def _w(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x")
    return path


class ExportsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.cat = C.Catalog(C.default_path(self.cfg))       # la ventana de LIBRARY abierta a la vez

    def tearDown(self):
        LX.flush()
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_export_with_its_source(self):
        src = _w(os.path.join(self.tmp, "fotos", "IMG_1.jpg"))
        out = _w(os.path.join(self.tmp, "Escritorio", "cartel.png"))
        LX.record_export(out, derived_from=src, module="graphics", cfg_dir=self.cfg)
        self.assertTrue(LX.flush())
        a, s = self.cat.by_path(out), self.cat.by_path(src)
        self.assertEqual(a["module"], "graphics")
        rels = self.cat.relations(a["ref"], "derived_from", direction="out")
        self.assertEqual([(r["object"], r["state"], r["source"]) for r in rels], [(s["ref"], "confirmed", "export")])

    def test_at_exit_the_queue_is_done_and_the_thread_stops(self):
        out = _w(os.path.join(self.tmp, "Escritorio", "fin.png"))
        LX.record_export(out, module="graphics", cfg_dir=self.cfg)
        LX.shutdown()                                                       # lo que llama atexit
        self.assertFalse(LX._WORKER.is_alive())
        self.assertEqual(self.cat.by_path(out)["module"], "graphics")       # apuntado antes de irse

    def test_never_raises(self):
        n = len(LX.errors())
        LX.record_export(os.path.join(self.tmp, "no", "existe.png"), cfg_dir=self.cfg)
        LX.record_export("", cfg_dir=self.cfg)
        LX.record_export(None, cfg_dir=self.cfg)                            # noqa: lo que sea, sin lanzar
        self.assertTrue(LX.flush())
        self.assertEqual(len(LX.errors()), n + 1)                           # se apunta, el módulo no se entera

    def test_many_sources_and_same_file(self):
        a = _w(os.path.join(self.tmp, "a.jpg"))
        b = _w(os.path.join(self.tmp, "b.jpg"))
        out = _w(os.path.join(self.tmp, "x", "collage.jpg"))
        LX.record_export(out, derived_from=[a, b, out], module="flow", cfg_dir=self.cfg)
        LX.record_export(out, derived_from=a, module="flow", cfg_dir=self.cfg)      # dos veces: lo mismo
        self.assertTrue(LX.flush())
        rels = self.cat.relations(self.cat.by_path(out)["ref"], "derived_from", direction="out")
        self.assertEqual(len(rels), 2)


if __name__ == "__main__":
    unittest.main()
