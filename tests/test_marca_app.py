"""El logo según el aspecto (D-529): de noche el de siempre, de día el del contorno; y nadie lo pide por su cuenta."""
import glob
import json
import os
import re
import subprocess
import sys
import unittest

import tests._qt_env  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def names(tema: str) -> list:
    env = {**os.environ, "PHOOTFLOW_TEMA": tema, "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-c", "import marca_app as M, os; print(M.mark()); print(M.wordmark())"], cwd=ROOT, env=env, capture_output=True, text=True)
    return [x for x in out.stdout.splitlines() if x]


class Logo(unittest.TestCase):
    def test_each_look_has_its_logo(self):
        for tema, want in (("noche", ["mark.png", "wordmark.png"]), ("dia", ["mark_dia.png", "wordmark_dia.png"])):
            got = names(tema)
            self.assertEqual([os.path.basename(x) for x in got], want)
            self.assertTrue(all(os.path.isfile(x) for x in got))

    def test_the_notch_of_the_icons(self):
        """La muesca de los logos de módulo y de espacio: de noche, pintada; de día, un corte sin negro."""
        for tema, black in (("noche", True), ("dia", False)):
            env = {**os.environ, "PHOOTFLOW_TEMA": tema, "PYTHONUTF8": "1"}
            code = "import brand_icons as B; print([('07090F' in B.svg(k)) for k in (*B._GLYPH, *B._SPACE_GLYPH)])"
            out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True).stdout
            self.assertEqual(set(json.loads(out.lower())), {black}, tema)

    def test_only_one_door(self):
        bad = [os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "*.py"))
               if os.path.basename(p) != "marca_app.py" and re.search(r"[\"'](word)?mark\.png[\"']", open(p, encoding="utf-8").read())]
        self.assertEqual(bad, [])

    def test_the_outline_reads_on_white(self):
        """Todo el borde de fuera es casi negro y no hay ningún hueco por dentro."""
        from PIL import Image
        im = Image.open(os.path.join(ROOT, "assets", "mark_dia.png")).convert("RGBA")
        w, h = im.size
        for y in range(20, h - 20, 40):
            xs = [x for x in range(w) if im.getpixel((x, y))[3] > 250]
            if y < h * .3:
                self.assertEqual(xs[-1] - xs[0] + 1, len(xs), y)
            for x in (xs[0], xs[-1]):
                self.assertLess(max(im.getpixel((x, y))[:3]), 60, (x, y))


if __name__ == "__main__":
    unittest.main()
