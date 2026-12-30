"""Instalar el motor de FORMS: descargas comprobadas, nada a medias, y el proceso tal como va en el .exe (sin red)."""
import contextlib
import dataclasses
import hashlib
import http.server
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

from forms import doc as D
from forms import engine as E
from forms import installer as IN
from forms import sheet as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@contextlib.contextmanager
def system(name: str, cpu: str):
    with mock.patch.object(IN.sys, "platform", name), mock.patch.object(IN.platform, "machine", lambda: cpu):
        yield


def pack(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


class Instalar(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dest = os.path.join(t.name, "motores", "occt")
        self.data = {"/python": pack({"python.exe" if os.name == "nt" else "bin/python3": b"py", "python313.zip": b"z"}),
                     "/occt": pack({"OCP/__init__.py": b"", "OCP/OCP.cp313-win_amd64.pyd": b"x" * 300_000})}
        test = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                got = test.data.get(self.path)
                self.send_response(200 if got is not None else 404)
                self.send_header("Content-Length", str(len(got or b"") + getattr(test, "lie", 0)))
                self.end_headers()
                self.wfile.write(got or b"")

            def log_message(self, *_):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.parts = tuple(dataclasses.replace(p, url=f"http://127.0.0.1:{self.srv.server_port}/{p.id}", size=len(self.data["/" + p.id]),
                                               sha256=hashlib.sha256(self.data["/" + p.id]).hexdigest()) for p in IN.PARTS)          # los paquetes de Windows valen de ejemplo en cualquier sistema
        self.tried = []
        for p in (mock.patch.object(IN, "parts", lambda: self.parts), mock.patch.object(IN, "unavailable", lambda: ""),
                  mock.patch.object(IN, "_try", lambda d, _c: self.tried.append(d))):
            p.start()
            self.addCleanup(p.stop)

    def left(self):
        """Lo que queda en la carpeta de motores."""
        return sorted(os.listdir(os.path.dirname(self.dest)))

    def fails(self, code, **kw):
        with self.assertRaises(IN.InstallError) as c:
            IN.install(self.dest, **kw)
        self.assertEqual(c.exception.code, code)
        self.assertFalse([x for x in self.left() if "nuevo" in x or "viejo" in x])
        return c.exception

    def test_all_in_place(self):
        seen = []
        self.assertEqual(IN.install(self.dest, lambda v, t: seen.append((v, t))), self.dest)
        self.assertEqual(self.left(), ["occt"])
        self.assertEqual(E.python_of(self.dest), E.own_python(self.dest))
        self.assertEqual(sorted(os.listdir(self.dest)), ["LICENCIAS.txt", "OCP", "motor.json", "python"])
        with open(os.path.join(self.dest, "LICENCIAS.txt"), encoding="utf-8") as f:
            self.assertIn("LGPL-2.1", f.read())
        self.assertEqual([v for v, _ in seen], sorted(v for v, _ in seen))
        self.assertEqual(seen[-1][0], 1.0)
        self.assertNotEqual(self.tried, [self.dest])            # se prueba antes de ponerlo en su sitio

    def test_something_else_is_not_installed(self):
        self.data["/occt"] = self.data["/occt"][:-1] + b"?"
        self.assertIn("SHA-256", self.fails("changed").detail)
        self.data["/occt"] += b"y mucho mas"
        self.fails("changed")
        self.assertEqual(self.tried, [])

    def test_no_network_or_cut(self):
        ok = self.data.pop("/occt")
        self.fails("offline")
        self.data["/occt"], self.lie = ok[:1000], len(ok) - 1000    # la conexión se corta a la mitad
        self.fails("offline")

    def test_nothing_gets_out_of_its_folder(self):
        bad = pack({"../../fuera.txt": b"x"})
        self.data["/python"] = bad
        one = (dataclasses.replace(self.parts[0], size=len(bad), sha256=hashlib.sha256(bad).hexdigest()),)
        with mock.patch.object(IN, "parts", lambda: one):
            self.fails("changed")
        self.assertEqual(self.left(), [])

    def test_the_old_one_stays_if_it_fails(self):
        os.makedirs(self.dest)
        open(os.path.join(self.dest, "viejo.txt"), "w").close()
        stop = threading.Event()
        self.fails("cancelled", progress=lambda v, _t: v > .1 and stop.set(), cancel=stop)
        with mock.patch.object(IN, "_try", side_effect=IN.InstallError("blocked")):
            self.fails("blocked")
        with open(os.path.join(self.dest, "viejo.txt")), mock.patch.object(IN.time, "sleep"):
            if os.name == "nt":
                self.fails("busy")
        self.assertEqual(os.listdir(self.dest), ["viejo.txt"])
        IN.install(self.dest)
        self.assertNotIn("viejo.txt", os.listdir(self.dest))
        self.assertEqual(self.left(), ["occt"])

    def test_the_old_one_is_never_lost_while_swapping(self):
        os.makedirs(self.dest)
        open(os.path.join(self.dest, "viejo.txt"), "w").close()
        real = os.rename

        def bad(a, b):                                          # deja apartar el de antes, y nada más
            if b == self.dest:
                raise OSError("no se puede")
            real(a, b)
        with mock.patch.object(IN.os, "rename", bad), self.assertRaises(IN.InstallError):
            IN.install(self.dest)
        self.assertFalse(os.path.isdir(self.dest))
        kept = [d for d in self.left() if d.startswith("occt.viejo-")]
        self.assertEqual(os.listdir(os.path.join(os.path.dirname(self.dest), kept[0], "occt")), ["viejo.txt"])
        with mock.patch.object(IN, "_try", side_effect=IN.InstallError("blocked")), self.assertRaises(IN.InstallError):
            IN.install(self.dest)
        self.assertEqual(os.listdir(self.dest), ["viejo.txt"])  # vuelve a su sitio la próxima vez

    def test_disk(self):
        with mock.patch.object(IN.shutil, "disk_usage", return_value=mock.Mock(free=1000)):
            self.fails("space")

    def test_leftovers_of_a_cut_install(self):
        base = os.path.dirname(self.dest)
        for d, age in (("occt.nuevo-a", 7200), ("occt.nuevo-b", 0), ("otro", 7200)):
            p = os.path.join(base, d)
            os.makedirs(p)
            t = os.path.getmtime(p) - age
            os.utime(p, (t, t))
        IN.install(self.dest)
        self.assertEqual(self.left(), ["occt", "occt.nuevo-b", "otro"])


class LoQueSeDescarga(unittest.TestCase):
    def test_official_and_matching(self):
        py, occ = IN.PARTS
        self.assertTrue(py.url.startswith("https://www.python.org/"))
        self.assertTrue(occ.url.startswith("https://files.pythonhosted.org/"))
        tag = "cp" + "".join(py.version.split(".")[:2])
        self.assertIn(f"-{tag}-{tag}-win_amd64.whl", occ.url)
        for p in IN.PARTS:
            self.assertRegex(p.sha256, "^[0-9a-f]{64}$")
            self.assertIn(p.version, p.url)
        with system("win32", "AMD64"):
            self.assertEqual((IN.parts(), IN.unavailable(), IN.download_mb()), (IN.PARTS, "", 59))

    def test_mac_official_and_matching(self):
        py, occ = IN.MAC_PARTS
        self.assertTrue(py.url.startswith("https://github.com/astral-sh/python-build-standalone/releases/download/"))
        self.assertIn("aarch64-apple-darwin-install_only", py.url)
        self.assertTrue(occ.url.startswith("https://files.pythonhosted.org/"))
        tag = "cp" + "".join(py.version.split(".")[:2])
        self.assertRegex(occ.url, f"-{tag}-{tag}-macosx_[0-9]+_0_arm64.whl$")
        self.assertEqual(occ.version.split(".")[:3], IN.PARTS[1].version.split(".")[:3])        # el mismo OCCT que en Windows
        for p in IN.MAC_PARTS:
            self.assertRegex(p.sha256, "^[0-9a-f]{64}$")
            self.assertIn(p.version, p.url)

    def test_where_it_is_not_ready_nothing_is_asked_to_the_network(self):
        no = mock.Mock(side_effect=AssertionError("no se descarga"))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(IN, "_download", no), mock.patch.object(IN, "MAC_READY", False):
            for sys_, cpu, code in (("darwin", "arm64", "mac"), ("darwin", "x86_64", "system"), ("linux", "x86_64", "system")):
                with self.subTest(sys_ + cpu), system(sys_, cpu), self.assertRaises(IN.InstallError) as c:
                    IN.install(os.path.join(d, "motores", "occt"))
                self.assertEqual(c.exception.code, code)
            self.assertEqual(os.listdir(d), [])
        with mock.patch.object(IN, "MAC_READY", True), system("darwin", "arm64"):
            self.assertEqual((IN.unavailable(), IN.parts()), ("", IN.MAC_PARTS))

    def test_the_mac_pack_opens_and_nothing_gets_out(self):
        def tgz(path, *items):
            with tarfile.open(path, "w:gz") as t:
                for name, link in items:
                    i = tarfile.TarInfo(name)
                    if link:
                        i.type, i.linkname = tarfile.SYMTYPE, link
                        t.addfile(i)
                    else:
                        i.size, i.mode = 2, 0o755
                        t.addfile(i, io.BytesIO(b"py"))
        with tempfile.TemporaryDirectory() as d:
            p, out = os.path.join(d, "p.part"), os.path.join(d, "occt")
            tgz(p, ("python/bin/python3.13", ""), ("python/bin/python3", "python3.13"))
            IN._unpack(p, out, lambda: None)
            with open(os.path.join(out, "python", "bin", "python3"), "rb") as f:
                self.assertEqual(f.read(), b"py")
            if os.name != "nt":
                self.assertTrue(os.access(E.own_python(out), os.X_OK))
            for bad in (("../fuera", ""), ("python/x", "../../fuera")):
                tgz(p, bad)
                with self.assertRaises(IN.InstallError) as c:
                    IN._unpack(p, out, lambda: None)
                self.assertEqual(c.exception.code, "changed")
            self.assertEqual(sorted(os.listdir(d)), ["occt", "p.part"])

    def test_which_python_without_its_own(self):
        """Los nombres del enlace en cada sistema: el de otra versión de Python no vale."""
        v = f"{sys.version_info[0]}{sys.version_info[1]}"
        for name, ok in ((f"OCP.cp{v}-win_amd64.pyd", 1), (f"OCP.cpython-{v}-darwin.so", 1), ("OCP.cpython-399-darwin.so", 0), ("OCP.cp399-win_amd64.pyd", 0)):
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                os.mkdir(os.path.join(d, "OCP"))
                open(os.path.join(d, "OCP", name), "w").close()
                self.assertEqual(E.python_of(d), sys.executable if ok else None)

    def test_a_blocked_engine_is_said(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(IN.InstallError) as c:
            os.mkdir(os.path.join(d, "OCP"))
            os.makedirs(os.path.dirname(E.own_python(d)))
            with open(E.own_python(d), "wb") as f:
                f.write(b"esto no es un programa")
            IN._try(d, None)
        self.assertEqual(c.exception.code, "blocked")


class PruebaEnMac(unittest.TestCase):
    def test_by_hand_and_nothing_goes_out(self):
        with open(os.path.join(ROOT, ".github", "workflows", "motor_forms_mac.yml"), encoding="utf-8") as f:
            y = f.read()
        on = y.split("\non:\n")[1].split("\n\n")[0]
        self.assertEqual(on.strip(), "workflow_dispatch:")
        self.assertIn("permissions:\n  contents: read\n", y)
        self.assertNotIn("secrets.", y)
        self.assertNotIn("write", y)

    def test_without_the_engine_it_stops(self):
        """Las pruebas que necesitan el motor se saltan si no está: ahí no puede parecer que van bien."""
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "motor_mac.py"), "pruebas", "0", "2", d], capture_output=True,
                               env={**os.environ, E.ENV: d}, cwd=ROOT)
        self.assertEqual(r.returncode, 2, r.stderr[-500:])


class EnElExe(unittest.TestCase):
    def test_build_ships_the_worker(self):
        from tests.test_compilar import C
        a = C.args("onedir")
        for d in ("forms", "sketch2d"):
            self.assertIn(f"{d};motor_forms/{d}", a)

    @unittest.skipUnless(E.find(), "sin motor")
    def test_the_worker_needs_only_what_is_shipped(self):
        """Con `forms` y `sketch2d` solos en otra carpeta, como en el .exe: las cuatro familias de órdenes cargan y calculan."""
        from tests import test_forms_sheet as TS
        real = E.find()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            for n in ("forms", "sketch2d"):
                shutil.copytree(os.path.join(ROOT, n), os.path.join(d, "motor_forms", n), ignore=shutil.ignore_patterns("__pycache__"))
            py = E.python_of(real)                              # el suyo si lo trae, como en el .exe; el de PhootFlow no carga un motor hecho para otra versión
            with contextlib.ExitStack() as st:
                st.enter_context(mock.patch.object(sys, "frozen", True, create=True))
                st.enter_context(mock.patch.object(sys, "_MEIPASS", d, create=True))
                st.enter_context(mock.patch.object(E, "python_of", lambda _p: py))
                if os.name == "nt":
                    import ctypes
                    st.callback(lambda: ctypes.WinDLL("kernel32").SetDllDirectoryW(None))
                with E.Engine(real) as e:
                    self.assertTrue(E.script().startswith(d))
                    self.assertTrue(e.call("check")["valid"])
                    self.sheet(TS, e)

    def sheet(self, TS, e):
        """Un agujero encima de un pliegue: usa la curva por puntos, que antes traía media VECTOR detrás."""
        d = TS.folded([46, (90, 2), 26])
        TS.add(d, TS.disc(46, -20, 6), "XY", 6, "cut", both=True)
        sheet = S.read(e, D.plan(d))
        got = e.call("unfold", {"sheet": sheet, "rule": {"k": .44}})
        self.assertIn("curved", str(got))
