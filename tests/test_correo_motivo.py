"""Motivo de un correo que no sale (tests/correo_motivo.test.mjs), con Node."""
import os
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "sin Node")
class CorreoMotivo(unittest.TestCase):
    def test_motivo(self):
        r = subprocess.run([NODE, "--test", os.path.join(HERE, "correo_motivo.test.mjs")], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
