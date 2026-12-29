"""De día, lo elegido en Inicio y Ajustes va en tinta oscura: lo que lleva escrito encima se tiene que leer."""
import os
import subprocess
import sys
import unittest

import tests._qt_env  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = """
import re, shell_buttons as B, shell_inside as IN, shell_inside_old as OLD, theme as T
for tone in (T.TEXT_STRONG, B.color_of("events"), B.color_of("graphics"), B.color_of("flow")):
    assert B.contrast(B.on_fill(tone), tone) >= 4.5, tone
    for css in (IN.css(tone), OLD.modern("QPushButton#primary { background: %s; color: white; }" % T.ACCENT_FILL, tone), OLD.sheet(tone, "mouse")):
        for body in re.findall(r"\\{([^{}]*)\\}", css):
            bg, ink = re.search(r"background: (#\\w{6});", body), re.search(r"(?<![-\\w])color: (#\\w{6});", body)
            if bg and ink and bg.group(1).upper() == tone.upper():
                assert B.contrast(ink.group(1), tone) >= 4.5, body
print("bien")
"""


class DayInk(unittest.TestCase):
    def test_reads_on_the_chosen_colour(self):
        for theme in ("noche", "dia"):
            r = subprocess.run([sys.executable, "-X", "utf8", "-c", CODE], cwd=ROOT, capture_output=True, text=True, encoding="utf8",
                               env={**os.environ, "PHOOTFLOW_TEMA": theme, "PYTHONPATH": ROOT})
            self.assertIn("bien", r.stdout, theme + r.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
