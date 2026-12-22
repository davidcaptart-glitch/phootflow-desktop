"""`app.py --selftest`: al pasar borra solo la carpeta que creó; lo que siga abierto no lo hace fallar y lo dice."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402


class SelftestCleanup(unittest.TestCase):
    def test_removes_only_its_folder(self):
        import app as A
        base = tempfile.mkdtemp()
        d = tempfile.mkdtemp(prefix="phootflow_", dir=base)
        other = tempfile.mkdtemp(prefix="phootflow_", dir=base)     # la de otro proceso: no se toca
        os.makedirs(os.path.join(d, ".phootflow", "x"))
        with open(os.path.join(d, "t0.jpg"), "wb") as f:
            f.write(b"x")
        self.assertEqual(A._selftest_cleanup(d), "")
        self.assertFalse(os.path.exists(d))
        self.assertTrue(os.path.isdir(other))

    @unittest.skipUnless(os.name == "nt", "en Windows un archivo abierto no se deja borrar")
    def test_file_in_use_is_reported_not_raised(self):
        import atexit
        import app as A
        d = tempfile.mkdtemp(prefix="phootflow_")
        f = open(os.path.join(d, "abierto.db"), "wb")
        try:
            line = A._selftest_cleanup(d)
            self.assertIn(d, line)
            self.assertTrue(os.path.exists(d))
        finally:
            f.close()
            import shutil
            atexit.unregister(shutil.rmtree)       # ya lo borra la prueba; no dejar el reintento registrado
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
