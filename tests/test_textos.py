"""Los textos que se leen: decimales con coma y errores del ordenador dichos en español llano (`textos`)."""
import ast
import errno
import json
import os
import re
import unittest
import urllib.error
import zipfile

from textos import claro, coma

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Coma(unittest.TestCase):
    def test_decimales(self):
        self.assertEqual(f"{coma(2.5):.1f} GB", "2,5 GB")
        self.assertEqual(f"{coma(300):g} ppp", "300 ppp")
        self.assertEqual(f"{coma(-0.4):+.1f} EV", "-0,4 EV")


class Claro(unittest.TestCase):
    def test_lo_del_sistema_en_espanol(self):
        try:
            json.loads("{")
        except ValueError as e:
            broken = e
        for e in (PermissionError(errno.EACCES, "Permission denied", "C:/a.jpg"), FileNotFoundError(2, "No such file", "b.jpg"),
                  OSError(errno.ENOSPC, "No space left on device"), broken, zipfile.BadZipFile("File is not a zip file"),
                  urllib.error.URLError("getaddrinfo failed"), MemoryError(), KeyError("name")):
            text = claro(e)
            self.assertTrue(text.strip(), type(e))
            self.assertNotRegex(text, r"(?i)permission|no such|space left|expecting|not a zip|getaddrinfo|Errno|WinError")

    def test_lo_nuestro_se_queda_igual(self):
        self.assertEqual(claro(ValueError("La medida no vale.")), "La medida no vale.")


class Archivos(unittest.TestCase):
    """La coma es para leer: nunca dentro de un SVG, PDF, PostScript o DXF, que solo entienden el punto."""

    def test_nada_de_coma_en_lo_que_lee_una_maquina(self):
        bad = []
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in ("tests", "tools", ".git", "build", "dist", "00 - GESTION")]
            for f in files:
                if not f.endswith(".py"):
                    continue
                with open(os.path.join(base, f), encoding="utf-8") as fh:
                    for i, line in enumerate(fh, 1):
                        if "coma(" in line and re.search(r"""<(svg|path|text|rect|circle)\b|viewBox|="\{coma|Box \[|moveto|lineto|"VERTEX\"""", line):
                            bad.append(f"{f}:{i}")
        self.assertEqual(bad, [])

    def test_el_motor_de_forms_no_depende_de_nada_de_fuera(self):
        """`forms` y `sketch2d` viajan solos en el .exe (motor_forms) y los ejecuta otro proceso: sin `textos` no arrancaría."""
        for d in ("forms", "sketch2d"):
            for f in os.listdir(os.path.join(ROOT, d)):
                if f.endswith(".py"):
                    with open(os.path.join(ROOT, d, f), encoding="utf-8") as fh:
                        self.assertNotIn("textos import", fh.read(), f"{d}/{f}")

    def test_quien_usa_coma_la_trae(self):
        for f in os.listdir(ROOT):
            if f.endswith(".py") and f != "textos.py":
                with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
                    src = fh.read()
                if not re.search(r"\b(coma|claro)\(", src):
                    continue
                tree = ast.parse(src)
                local = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
                got = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
                used = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
                self.assertEqual({"coma", "claro"} & used - local - got, set(), f)


if __name__ == "__main__":
    unittest.main()
