"""Cargar las letras de las plantillas con un selector de fuentes abierto: ni se cuelga ni cambia la letra de nadie."""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = """
import sys
from PySide6.QtWidgets import QApplication, QFontComboBox
app = QApplication([])
import graphics_fonts as GF
box, seen = QFontComboBox(), []
def changed(f):
    seen.append(f.family())
    GF.load()                      # lo que hace FLOW al repasar sus fuentes
box.currentFontChanged.connect(changed)
n = len(GF.load())
assert n == len(GF.FILES) and GF._loaded, n
assert not seen, seen
assert not box.signalsBlocked()
GF._loaded = False                 # y si alguien avisa a mitad de la carga, vuelve sin esperar
with GF._lock:
    GF._loading = True
    GF.load()
    GF._loading = False
print("bien")
"""


class QuietTest(unittest.TestCase):
    def test_load_with_font_box(self):
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
        r = subprocess.run([sys.executable, "-c", CODE], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("bien", r.stdout)


if __name__ == "__main__":
    unittest.main()
