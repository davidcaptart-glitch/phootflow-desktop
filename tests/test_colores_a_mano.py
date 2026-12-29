"""Ningún color de interfaz nuevo escrito a mano (D-518): todos por su nombre, desde theme.py o la pieza común.
`tests/data/colores_a_mano.json` = cuántos quedan hoy en cada archivo con ventana. Esa cuenta solo baja.

Si falla: usa el nombre de theme.py. Si el color es de contenido (una plantilla, algo que va a un documento), no de la interfaz, sube a mano la cuenta de ese
archivo. Al quitar colores, `python tests/test_colores_a_mano.py --bajar` apunta las cuentas nuevas (nunca sube ninguna)."""
import ast
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "tests", "data", "colores_a_mano.json")
HEX = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|rgba?\(\s*\d")
QT = re.compile(r"PySide6[. ].*Qt(Gui|Widgets)")
SKIP = ("tests", "tools", "docs", "assets", "build", "dist", "servidor_licencias")


def count(source: str) -> int:
    """Colores escritos en el código (los comentarios no cuentan): «#rrggbb», «rgba(1…» y QColor(1, 2, 3)."""
    n = 0
    for x in ast.walk(ast.parse(source)):
        if isinstance(x, ast.Constant) and isinstance(x.value, str):
            n += len(HEX.findall(x.value))
        elif isinstance(x, ast.Call) and getattr(x.func, "id", getattr(x.func, "attr", "")) == "QColor" and len(x.args) >= 3:
            n += all(isinstance(a, ast.Constant) for a in x.args[:3])
    return n


def now() -> dict:
    out = {}
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [k for k in dirs if not k.startswith((".", "_", "00")) and not (d == ROOT and k in SKIP)]
        for f in files:
            p = os.path.join(d, f)
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            if not f.endswith(".py") or rel == "theme.py":
                continue
            with open(p, encoding="utf-8-sig") as h:
                s = h.read()
            if QT.search(s):
                n = count(s)
                if n:
                    out[rel] = n
    return out


class Colores(unittest.TestCase):
    def test_no_new_hand_written_colours(self):
        with open(DATA, encoding="utf-8") as f:
            known = json.load(f)
        more = {k: f"{known.get(k, 0)} → {v}" for k, v in now().items() if v > known.get(k, 0)}
        self.assertEqual(more, {}, "Colores nuevos escritos a mano: usa su nombre de theme.py (cómo, arriba en este archivo)")

    def test_it_sees_them(self):
        self.assertEqual(count('a = f"color: #fff; b: {x}"  # #000000\nQColor(1, 2, 3)\nb = "rgba(1,2,3,.5)"\nQColor(r, 2, 3)\nc = "#12 lista"'), 3)


if __name__ == "__main__":
    if "--bajar" in sys.argv:
        with open(DATA, encoding="utf-8") as f:
            old = json.load(f)
        cur = now()
        with open(DATA, "w", encoding="utf-8", newline="\n") as f:
            json.dump({k: min(v, cur.get(k, 0)) for k, v in sorted(old.items()) if cur.get(k, 0)}, f, indent=0)
    else:
        unittest.main()
