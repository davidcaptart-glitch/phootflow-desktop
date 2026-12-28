"""Dos pasos (D-491) en las funciones cuenta, tienda y licencias, con Node: tests/dos_pasos_funcion.test.mjs."""
import os
import unittest

from tests.test_cuenta_funcion import NODE, _node_ok
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))


@unittest.skipUnless(_node_ok(), "sin Node con TypeScript")
class DosPasosFuncion(unittest.TestCase):
    def test_logica(self):
        r = subprocess.run([NODE, "--test", os.path.join(HERE, "dos_pasos_funcion.test.mjs")], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
        self.assertIn("pass 13", r.stdout)


if __name__ == "__main__":
    unittest.main()
