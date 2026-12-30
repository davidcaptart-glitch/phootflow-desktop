"""Lo que se reparte: el .exe lleva todos los módulos y el paquete de código no lleva lo que no debe."""
import importlib.util
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_s = importlib.util.spec_from_file_location("compilar", os.path.join(ROOT, "tools", "compilar.py"))
C = importlib.util.module_from_spec(_s)
_s.loader.exec_module(C)


class Compilar(unittest.TestCase):
    def test_los_espacios_van_en_el_exe(self):
        """Se cargan por su nombre: PyInstaller no los ve, y sin ellos el programa abre igual pero sin espacios."""
        import workspaces.registry as R
        got = set(C.modules())
        R.load_builtin()
        for w in R.all_workspaces():
            self.assertIn(w.view.partition(":")[0], got, w.id)
        for m in R._BUILTIN:
            self.assertIn(m, got)
        with open(os.path.join(ROOT, "shell_wiring.py"), encoding="utf-8") as f:
            for m in re.findall(r"__import__\('([\w.]+)'|__import__\(\"([\w.]+)\"", f.read()):
                self.assertIn(m[0] or m[1], got)

    def test_nada_de_administracion_ni_pruebas(self):
        got = C.modules()
        self.assertFalse([m for m in got if m.startswith(("admin_", "tests", "servidor", "tools"))])
        self.assertEqual(len(got), len(set(got)))
        self.assertIn("app", got)
        for kind in ("onefile", "onedir"):
            a = C.args(kind)
            self.assertEqual((a[1], a[-1]), (f"--{kind}", "arranque.py"))
            for src, _dst in C.DATA:
                self.assertTrue(os.path.isdir(os.path.join(ROOT, src)))

    def test_la_libreria_de_cortes_va_fijada_y_dentro(self):
        with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
            self.assertRegex(f.read(), r"(?m)^manifold3d==\d+\.\d+\.\d+ ")
        a = C.args("onefile")
        self.assertEqual(a[a.index("manifold3d") - 1], "--hidden-import")
        with open(os.path.join(ROOT, "assets", "TERCEROS.md"), encoding="utf-8") as f:
            self.assertIn("manifold3d", f.read())

    def test_la_de_las_fuentes_va_fijada_y_entera(self):
        """fontTools carga sus tablas por su nombre: PyInstaller no las ve si no se le dice."""
        with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
            self.assertRegex(f.read(), r"(?m)^fonttools==\d+\.\d+\.\d+ ")
        for kind in ("onefile", "onedir"):
            a = C.args(kind)
            self.assertEqual(a[a.index("fontTools") - 1], "--collect-all")
        with open(os.path.join(ROOT, "assets", "TERCEROS.md"), encoding="utf-8") as f:
            self.assertIn("fontTools", f.read())

    def test_el_build_los_usa(self):
        with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as f:
            y = f.read()
        self.assertIn("python tools/compilar.py onefile", y)
        self.assertIn("python tools/compilar.py onedir", y)
        self.assertNotIn("--hidden-import", y)
        pkg = y.split("Paquete de código")[1].split("- name:")[0]
        for text in ('$_.Name -ne "tests"', "admin_licencias", "archivos.txt"):
            self.assertIn(text, pkg)

    def test_nada_privado_en_lo_que_se_copia(self):
        """El paquete copia la raíz, los paquetes de Python y assets: ahí no puede haber claves ni notas."""
        try:
            names = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8").split("\0")
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("sin git")
        bad = re.compile(r"(?i)(^|/)(00 - gestion|\.env|admin\.env|client_secret|drive_token|licencia\.json|.*\.(pem|pfx|key|arw|nef|env)$)")
        self.assertEqual([n for n in names if bad.search(n)], [])


if __name__ == "__main__":
    unittest.main()
