"""Temas (D-518, D-522): la noche es exactamente lo de siempre; el día está apagado y se lee."""
import hashlib
import json
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import theme as T  # noqa: E402

NIGHT_QSS = "8a78833a92b1b64a816e962e0a678e4c9b657b7c6e474dddf7484de104bafef8"      # la hoja de noche del 30-12-2026, con los contrastes de D-525 y la barra de desplazamiento a la vista, y algún color movido una unidad para que no coincida con los escritos a mano (D-536). Si cambias a propósito el aspecto nocturno, cámbiala


def of(tid):
    env = {**os.environ, "PHOOTFLOW_TEMA": tid}
    return json.loads(subprocess.run([sys.executable, "-c", "import json, theme as T; print(json.dumps({'id': T.THEME['id'], 'qss': T.QSS, "
                                      "'c': {k: v for k, v in vars(T).items() if k.isupper() and isinstance(v, str) and v.startswith('#')}}))"],
                                     cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout)


def light(c):
    v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def contrast(a, b):
    a, b = sorted((light(a), light(b)), reverse=True)
    return (a + .05) / (b + .05)


class Temas(unittest.TestCase):
    def test_night_is_todays_look(self):
        n = of("noche")
        whole = n["qss"] + "".join(T.slider_qss(k) for k in T.GRADIENTS)
        self.assertEqual(hashlib.sha256(whole.encode()).hexdigest(), NIGHT_QSS)
        d = T.load_theme("noche")["colors"]
        self.assertEqual({k: v.upper() for k, v in d.items()}, {k: n["c"][k].upper() for k in d})
        self.assertEqual(set(n["c"]) - set(d), {"OPEN_ERR"})                      # todo color con nombre está en el tema

    def test_day_is_off_and_complete(self):
        self.assertEqual(T.load_theme("noche")["colors"].keys(), T.load_theme("dia")["colors"].keys())
        d = of("dia")
        self.assertEqual((d["id"], d["c"]["SURFACE"].upper(), d["c"]["OPEN_ERR"]), ("dia", "#FCFCFE", d["c"]["DANGER"]))
        self.assertIn(d["c"]["SURFACE"], d["qss"])

    def test_fill_and_tone(self):
        """El color de un módulo rellena igual en los dos temas; escrito, de día es el oscuro."""
        code = "import json, shell_buttons as B, brand_icons as BI; print(json.dumps([[B.color_of(k), B.tone_of(B.color_of(k)), B.contrast(B.tone_of(B.color_of(k)), B.under(0))] " \
               "for k in ('ws:' + w for w in BI.SPACE_GRADIENT)] + [B.color_of('studio', 'PF-PHO'), B.tone_of(B.color_of('studio', 'PF-PHO')), B.INK]))"
        for tid, tone in (("noche", "#FFB42D"), ("dia", "#905B06")):
            *spaces, fill, line, ink = json.loads(subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, "PHOOTFLOW_TEMA": tid, "QT_QPA_PLATFORM": "offscreen"},
                                                                 capture_output=True, text=True, check=True).stdout)
            self.assertTrue(fill == "#FFB42D" and self.same(ink, "#07090F"), (tid, fill, ink))
            self.assertTrue(self.same(line, tone), (tid, line))
            for c, t, k in spaces:
                self.assertTrue(self.same(c, t) if tid == "noche" else k >= 4.5, (tid, c, t, k))

    @staticmethod
    def same(a: str, b: str) -> bool:
        """A la vista el mismo: cada color lleva como mucho unas unidades de más para poder pasarlo de un tema a otro (`theme_live`)."""
        return max(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) for i in (1, 3, 5)) <= 4

    def test_a_wrong_theme_is_the_night(self):
        for t in ("no existe", "../../theme", ""):
            self.assertEqual(T.load_theme(t)["id"], "noche")

    def test_it_reads(self):
        for tid in ("noche", "dia"):
            t = T.load_theme(tid)
            c = t["colors"]
            for text in ("TEXT_STRONG", "TEXT", "TEXT_SOFT", "ICON", "MUTED"):
                self.assertGreaterEqual(contrast(c[text], c["SURFACE"]), 4.5, (tid, text))
            for k, m in t["modules"].items():
                self.assertTrue(re.fullmatch(r"#[0-9A-F]{6}", m["fill"], re.I))
                self.assertGreaterEqual(contrast(c["INK"], m["fill"]), 4.5, (tid, k))
                self.assertGreaterEqual(contrast(m["tone"], c["SURFACE"]), 4.5, (tid, k))

    def test_the_scroll_handle_is_seen(self):
        for tid in ("noche", "dia"):
            c = T.load_theme(tid)["colors"]
            for under in ("SURFACE", "SURFACE_2", "SURFACE_3"):
                self.assertGreaterEqual(contrast(c["EDGE"], c[under]), 3, (tid, under))

    def test_either_names_the_day_colour(self):
        """`either(noche, NOMBRE)`: el segundo es un nombre de theme.py; con otra cosa, el aspecto de día falla al pintar."""
        import ast
        import glob
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for f in glob.glob(os.path.join(root, "*.py")):
            with open(f, encoding="utf-8") as h:
                src = h.read()
            if "either(" not in src:
                continue
            for n in ast.walk(ast.parse(src)):
                if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "either" and len(n.args) == 2 and isinstance(n.args[1], ast.Constant):
                    self.assertTrue(isinstance(n.args[1].value, str) and hasattr(T, n.args[1].value), f"{os.path.basename(f)}:{n.lineno}")


if __name__ == "__main__":
    unittest.main()
