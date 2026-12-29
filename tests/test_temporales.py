"""Lo temporal se borra al acabar, también si falla; tras una caída, la próxima vez, y nunca lo que no es nuestro."""
import os
import subprocess
import sys
import time
import unittest

import tests  # noqa: F401
import tempfile

import aislar
import temporales as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LATER = 2 * T.DAY


def run(code: str, base: str, fresh: bool = False) -> subprocess.CompletedProcess:
    env = {**os.environ, "TEMP": base, "TMP": base, "PYTHONIOENCODING": "utf-8"}
    if fresh:                                            # como si nadie lo hubiera aislado todavía
        env.pop(aislar.ENV, None)
        env["PYTHONPATH"] = ""
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)


class Temporales(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()

    def crash(self) -> str:
        """Una carpeta que dejó un proceso que se cayó."""
        r = run("import os, temporales as T; p = T.carpeta('pf_prueba_'); open(os.path.join(p, 'a.bin'), 'w').close(); "
                "os.mkdir(os.path.join(p, 'dentro')); print(p, flush=True); os._exit(3)", self.base)
        self.assertEqual(r.returncode, 3, r.stderr)
        p = r.stdout.strip()
        self.assertTrue(os.path.isdir(p))
        return p

    def test_gone_at_exit_even_if_it_fails(self):
        for end in ("", "raise ValueError('falla')", "raise SystemExit(2)"):
            r = run(f"import temporales as T; print(T.carpeta('pf_prueba_'), flush=True); {end}", self.base)
            self.assertTrue(r.stdout.strip(), r.stderr)
            self.assertEqual(os.listdir(self.base), [], end)

    def test_after_a_crash(self):
        p = self.crash()
        self.assertEqual(T.limpiar(self.base), 0)                              # de hoy: aún no
        self.assertTrue(os.path.isdir(p))
        self.assertEqual(T.limpiar(self.base, now=time.time() + LATER), 1)
        self.assertEqual(os.listdir(self.base), [])

    def test_only_ours(self):
        mine = T.carpeta("phootflow-aislado-", self.base)                      # de un proceso vivo: este
        dead = self.crash()
        pid = os.path.basename(dead).split("-")[1]
        for n in ("pf_prueba_abc", f"phootflow-aislado-{pid}-abcdefgh", "tmpabcdefgh", "Fotos de Ana"):
            os.mkdir(os.path.join(self.base, n))                               # sin marca, aunque el nombre se parezca
        other = os.path.join(self.base, "pf_prueba_-1-abcdefgh")               # con la marca de otra carpeta
        os.mkdir(other)
        with open(os.path.join(dead, T.MARK), encoding="ascii") as f, open(os.path.join(other, T.MARK), "w", encoding="ascii") as g:
            g.write(f.read())
        self.assertEqual(T.sobras(self.base, time.time() + LATER), [dead])
        self.assertEqual(T.limpiar(self.base, now=time.time() + LATER), 1)
        self.assertEqual(len(os.listdir(self.base)), 6)
        self.assertTrue(T.quitar(mine))
        self.assertFalse(T.quitar(other))

    def test_a_reused_process_number(self):
        """El número lo lleva ahora otro programa: la carpeta es del de antes."""
        p = T.carpeta("pf_prueba_", self.base)
        with open(os.path.join(p, T.MARK), "w", encoding="ascii") as f:
            f.write(f"{os.getpid()} 1")
        self.assertEqual(T.sobras(self.base, time.time() + LATER), [p] if os.name == "nt" else [])

    @unittest.skipUnless(os.name == "nt", "solo en Windows")
    def test_something_open_is_left_whole(self):
        p = self.crash()
        with open(os.path.join(p, "a.bin")):
            self.assertEqual(T.limpiar(self.base, now=time.time() + LATER), 0)
            self.assertEqual(sorted(os.listdir(p)), [T.MARK, "a.bin", "dentro"])
        self.assertEqual(T.limpiar(self.base, now=time.time() + LATER), 1)

    def test_linked_models_stay(self):
        """Los modelos van enlazados dentro de la carpeta aislada: borrarla no toca los de verdad."""
        real = os.path.join(self.base, "modelo.onnx")
        with open(real, "wb") as f:
            f.write(b"modelo")
        p = T.carpeta("phootflow-aislado-", self.base)
        os.link(real, os.path.join(p, "modelo.onnx"))
        self.assertTrue(T.quitar(p))
        with open(real, "rb") as f:
            self.assertEqual(f.read(), b"modelo")

    def test_isolated_leftovers_go_after_an_hour(self):
        """Al aislarse se quitan, aparte, las de procesos muertos de más de una hora; las recientes, las vivas y las de otro tipo, no."""
        make = "import os, temporales as T; print(T.carpeta(%r), flush=True); os._exit(3)"
        old, new, other = (run(make % n, self.base).stdout.strip() for n in ("phootflow-aislado-", "phootflow-aislado-", "pf_prueba_"))
        alive = T.carpeta("phootflow-aislado-", self.base)
        for p in (old, other, alive):
            os.utime(os.path.join(p, T.MARK), (time.time() - 2 * aislar.HOUR,) * 2)
        r = run("import aislar, threading; aislar.activate(); [t.join(60) for t in threading.enumerate() if t.name == 'aislar-sobras']",
                self.base, fresh=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual({os.path.join(self.base, n) for n in os.listdir(self.base)}, {new, other, alive})

    def test_finish_before_os_exit(self):
        r = run("import os, aislar; aislar.activate(); aislar._finish(); os._exit(0)", self.base, fresh=True)
        self.assertEqual((r.returncode, os.listdir(self.base)), (0, []), r.stderr)

    def test_a_failed_link_is_said(self):
        """Sin enlace, el modelo no se ve: se avisa y no se confunde con uno sin descargar."""
        import contextlib
        import errno
        import io
        from unittest import mock
        src = os.path.join(self.base, "modelos")
        os.mkdir(src)
        open(os.path.join(src, "caras.onnx"), "wb").close()
        for code, word in ((errno.EMLINK, "1024"), (errno.EXDEV, "otro disco")):
            out = io.StringIO()
            with mock.patch.object(os, "link", side_effect=OSError(code, "otro disco")), contextlib.redirect_stderr(out):
                aislar._link(src, os.path.join(self.base, "aqui"))
            self.assertIn("AVISO", out.getvalue())
            self.assertIn("caras.onnx", out.getvalue())
            self.assertIn(word, out.getvalue())
        self.assertEqual(os.listdir(src), ["caras.onnx"])

    def test_the_tests_leave_nothing(self):
        """Una prueba que falla y deja una base de datos abierta: no queda nada en %TEMP%."""
        r = run("import tests, tempfile, sqlite3, os, aislar; d = tempfile.mkdtemp(); assert d.startswith(aislar.ROOT); "
                "c = sqlite3.connect(os.path.join(os.environ['APPDATA'], 'a.db')); c.execute('create table a(b)'); raise ValueError('falla')",
                self.base, fresh=True)
        self.assertIn("ValueError: falla", r.stderr)
        self.assertEqual(os.listdir(self.base), [])

    def test_new_code_uses_it(self):
        """Lo que crea el programa en %TEMP% pasa por aquí (o por `with TemporaryDirectory`), para que nada se quede si se cae."""
        import re
        bad = []
        for folder, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d != "tests" and not d.startswith((".", "00", "__"))
                       and (folder != ROOT or os.path.isfile(os.path.join(folder, d, "__init__.py")))]
            for f in files:
                if f.endswith(".py") and f != "temporales.py":
                    with open(os.path.join(folder, f), encoding="utf-8") as fh:
                        bad += [f"{f}: {x}" for x in re.findall(r"mkdtemp\((?!.*dir=).*\)", fh.read())]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
