"""Actualizar una instalación «source»: todo o nada. Servidor local, carpetas temporales, sin pip ni red."""
import errno
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

import updater as U

NEW = {"app.py": "nuevo = 1\n", "version.py": '__version__ = "1.01.0"\n', "requirements.txt": "b\n", "paquete/__init__.py": "", "assets/ñ.txt": "ñ"}
OLD = {"app.py": "viejo = 1\n", "version.py": '__version__ = "0.12.2"\n', "requirements.txt": "a\n", "suelto.py": "x = 1\n"}


def tree(d):
    out = {}
    for root, _dirs, files in os.walk(d):
        for f in files:
            p = os.path.join(root, f)
            if f != U.STAMP and "__pycache__" not in p:
                with open(p, encoding="utf-8") as fh:
                    out[os.path.relpath(p, d).replace("\\", "/")] = fh.read()
    return out


class Source(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.app, self.zip = os.path.join(self.d, "app"), os.path.join(self.d, "u.zip")
        self.write(self.app, OLD)
        self.pack(NEW)
        self.pip, real = [], subprocess.run

        def run(cmd, *a, **k):
            if "pip" in cmd:
                self.pip.append(cmd)
                return subprocess.CompletedProcess(cmd, 0)
            return real(cmd, *a, **k)
        p = mock.patch.object(U.subprocess, "run", run)
        p.start()
        self.addCleanup(p.stop)

    def write(self, d, files):
        for rel, text in files.items():
            p = os.path.join(d, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(text)

    def pack(self, files, listed=True):
        with zipfile.ZipFile(self.zip, "w") as z:
            for rel, text in files.items():
                z.writestr("PhootFlow/" + rel, text)
            if listed:
                z.writestr("PhootFlow/" + U.LIST, "\n".join(f"{len(t.encode())}\t{r}" for r, t in files.items()))

    def test_cambia_todo_y_no_deja_restos(self):
        U.install_source(self.zip, self.app)
        now = tree(self.app)
        now.pop(U.LIST)
        self.assertEqual(now, {**OLD, **NEW})
        self.assertEqual(len(self.pip), 1)               # requirements cambió; el otro no existe
        self.assertEqual(U.missing(self.app), [])
        U.install_source(self.zip, self.app)
        self.assertEqual(len(self.pip), 1)               # sin cambios, sin pip

    def test_disco_lleno_en_cualquier_momento_no_cambia_nada(self):
        full = OSError(errno.ENOSPC, "No space left on device")
        for name, at in (("copy2", 1), ("copy2", 3), ("replace", 1), ("replace", 3)):
            mod = U.shutil if name == "copy2" else U.os
            real, n = getattr(mod, name), [0]

            def broken(*a, **k):
                n[0] += 1
                if n[0] == at:
                    raise full
                return real(*a, **k)
            with self.subTest(name=name, at=at), mock.patch.object(mod, name, broken), self.assertRaisesRegex(RuntimeError, "espacio"):
                U.install_source(self.zip, self.app)
            self.assertEqual(tree(self.app), OLD)
        with mock.patch.object(U.shutil, "disk_usage", lambda _p: mock.Mock(free=1000)), self.assertRaisesRegex(RuntimeError, "espacio"):
            U.install_source(self.zip, self.app)
        self.assertEqual(tree(self.app), OLD)

    def test_si_la_nueva_no_arranca_vuelve_la_de_antes(self):
        self.pack({**NEW, "app.py": "import modulo_que_no_existe\n"})
        with self.assertRaisesRegex(RuntimeError, "no arranca.*modulo_que_no_existe"):
            U.install_source(self.zip, self.app)
        self.assertEqual(tree(self.app), OLD)

    def cut(self):
        """Se corta la luz con la mitad cambiada."""
        code = ("import os, sys, updater as U\nreal, n = os.replace, [0]\n"
                "def r(a, b):\n    n[0] += 1\n    if n[0] == 5:\n        os._exit(9)\n    return real(a, b)\n"
                "U.os.replace = r\nU.install_source(sys.argv[1], sys.argv[2])")
        r = subprocess.run([sys.executable, "-c", code, self.zip, self.app], cwd=os.path.dirname(os.path.abspath(U.__file__)))
        self.assertEqual(r.returncode, 9)
        self.assertIn("nuevo", tree(self.app)["app.py"])

    def test_corte_de_luz_se_deshace_al_abrir(self):
        self.cut()
        with mock.patch.object(U, "mode", lambda: "source"), mock.patch.object(U, "restart_source") as again, self.assertRaises(SystemExit):
            U.ready(self.app)
        again.assert_called_once()
        self.assertEqual(tree(self.app), OLD)

    def test_no_deshace_la_que_otra_ventana_esta_haciendo(self):
        self.cut()
        plan = os.path.join(self.app, U.BACK, U.PLAN)
        with open(plan, encoding="utf-8") as f:
            p = json.load(f)
        other = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        try:
            with open(plan, "w", encoding="utf-8") as f:
                json.dump(dict(p, pid=other.pid), f)
            self.assertFalse(U.recover(self.app))
            with self.assertRaisesRegex(RuntimeError, "otra ventana"):
                U.install_source(self.zip, self.app)
        finally:
            other.communicate(b"\n")
        self.assertTrue(U.recover(self.app))
        self.assertEqual(tree(self.app), OLD)

    def test_mezcla_que_dejaba_el_actualizador_antiguo(self):
        """La 0.12.2 copiaba encima: con el disco lleno, parte nueva y parte vieja, y decía ser ya la nueva."""
        self.pack(NEW)
        with zipfile.ZipFile(self.zip) as z:
            for n in ("app.py", "version.py", U.LIST):
                with open(os.path.join(self.app, n), "wb") as f:
                    f.write(z.read("PhootFlow/" + n))
        self.assertIn("paquete/__init__.py", U.missing(self.app))
        tmp = os.path.join(self.d, "tmp")
        os.makedirs(tmp)
        with mock.patch.object(U, "mode", lambda: "source"), mock.patch.object(U, "restart_source") as again, \
                mock.patch.object(U.tempfile, "gettempdir", lambda: tmp), mock.patch.object(U, "_tell") as tell:
            with mock.patch.object(U, "latest", lambda: None), self.assertRaises(SystemExit):
                U.ready(self.app)                        # sin internet: se explica, no se cae
            self.assertIn("a medias", tell.call_args[0][0])
            shutil.copy(self.zip, os.path.join(tmp, "PhootFlow_nueva_" + U.ASSET_SRC))
            with self.assertRaises(SystemExit):
                U.ready(self.app)
            again.assert_called_once()
            self.assertEqual(U.missing(self.app), [])
            self.assertIsNone(U.ready(self.app))         # ya completa: se abre

    def test_descarga_cortada_o_cambiada(self):
        with open(self.zip, "rb") as f:
            data = f.read()

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def do_GET(self):
                body = hashlib.sha256(data).hexdigest().encode() if self.path.endswith("sha256") else data
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.path == "/corta":
                    body = body[:len(body) // 2]
                if self.path == "/otra":
                    body = body[:-1] + bytes([body[-1] ^ 1])
                self.wfile.write(body)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_port}/"
        with mock.patch.object(U.tempfile, "gettempdir", lambda: self.d):
            for path, text in (("corta", "se ha cortado"), ("otra", "suma")):
                with self.assertRaisesRegex(RuntimeError, text):
                    U.download({"url": base + path, "sha_url": base + "x.sha256", "name": "n.zip"})
                self.assertFalse(os.path.exists(os.path.join(self.d, "PhootFlow_nueva_n.zip")))
            got = U.download({"url": base + "bien", "sha_url": base + "x.sha256", "name": "n.zip"})
        with open(got, "rb") as f:
            self.assertEqual(f.read(), data)


if __name__ == "__main__":
    unittest.main()
