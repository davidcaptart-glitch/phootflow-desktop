"""Lo de cada sistema en un solo sitio (D-471): `sistema`, y lo del Mac que se puede comprobar sin uno (nada de esto dice que vaya en Mac)."""
import ast
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import sistema
from scan import crypt
from storage import home
from storage import secrets as SEC
from storage.providers import synced

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Quién puede hablar con Windows directamente, y por qué. Un archivo nuevo aquí = o va en `sistema`, o tiene su equivalente o su aviso en Mac.
DIRECT = {
    "sistema.py": "el sitio común", "aislar.py": "aísla las pruebas", "app.py": "aviso antes de cargar nada, solo en Windows",
    "ai_system/local_api.py": "memoria de otro proceso", "ai_system/local_check.py": "tarjeta gráfica (DXGI)", "ai_system/pipes.py": "en Mac, pipes_unix",
    "errores/captura.py": "no puede fallar", "forms/clock.py": "{} si no se sabe", "forms/engine.py": "el motor de Forms, solo Windows", "gpu.py": "OpenCL",
    "graphics_online.py": "instalar una letra", "license.py": "huella del equipo", "live/integrity.py": "archivo en uso", "live/store.py": "en Mac, fcntl",
    "references/model.py": "ocultar la carpeta (en Mac basta el punto)", "render3d/spacemouse.py": "ratón 3D", "scan/crypt.py": "en Mac, cryptography",
    "sculpt/ai.py": "memoria libre", "sculpt/bring.py": "memoria libre", "session_file.py": "ocultar y asociar", "storage/registry.py": "nombres cortos",
    "storage/secrets.py": "en Mac, el Llavero", "temporales.py": "cuándo arrancó un proceso", "trash.py": "en Mac, la de Qt",
    "updater.py": "no puede depender de nada", "usuario_clave_ui.py": "aviso de sesión bloqueada", "visor/assoc.py": "asociar formatos",
    "visor/bridge.py": "ponerse delante", "visor/files.py": "orden del Explorador", "visor/window.py": "color de la cabecera",
    "print3d/cards_ui.py": "startfile", "print3d/view.py": "startfile", "render_view.py": "startfile",
}
NAMES = {"windll", "WinDLL", "startfile", "winreg", "msvcrt", "oledll"}


def as_mac(path: str):
    """Ese módulo, cargado aparte como si el equipo fuera un Mac."""
    spec = importlib.util.spec_from_file_location("como_mac", os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "platform", "darwin"):
        spec.loader.exec_module(m)
    return m


class OnePlace(unittest.TestCase):
    def test_nobody_else_talks_to_windows(self):
        got = subprocess.run(["git", "ls-files", "--", "*.py"], cwd=ROOT, capture_output=True, text=True)
        files = got.stdout.split() if got.returncode == 0 else []
        if not files:
            self.skipTest("sin git")
        new = []
        for p in files:
            if p.startswith(("tests/", "tools/", "docs/")) or p.startswith("admin_") or p in DIRECT or not os.path.isfile(os.path.join(ROOT, p)):
                continue
            with open(os.path.join(ROOT, p), encoding="utf-8-sig") as f:
                src = f.read()
            if not any(n in src for n in (*NAMES, "explorer")):
                continue
            for n in ast.walk(ast.parse(src)):
                used = {n.attr} if isinstance(n, ast.Attribute) else {a.name for a in n.names} if isinstance(n, ast.Import) else set()
                runs = isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.split(" ")[0] in ("explorer", "explorer.exe")
                if used & NAMES or runs:
                    new.append(f"{p}:{n.lineno}")
        self.assertEqual(new, [], "esto solo vale en Windows: pásalo por `sistema`")


class Here(unittest.TestCase):
    """En este equipo, sea cual sea."""

    def test_answers(self):
        self.assertGreaterEqual(sistema.idle_seconds(), 0)
        self.assertIsInstance(sistema.reduce_motion(), bool)
        m = sistema.memory()
        if m:
            self.assertGreater(m["total"], m["free"])
            self.assertGreater(m["free"], 0)
        self.assertTrue(sistema.alive(os.getpid()))
        p = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        self.assertTrue(sistema.alive(p.pid))
        p.communicate(b"\n")
        sistema.keep_awake(True)
        sistema.keep_awake(False)

    def test_lock_is_for_one(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.lock")
            a, b = (os.open(p, os.O_RDWR | os.O_CREAT) for _ in range(2))
            try:
                sistema.lock(a)
                with self.assertRaises(OSError):
                    sistema.lock(b)
                sistema.unlock(a)
                sistema.lock(b)
                sistema.unlock(b)
            finally:
                os.close(a)
                os.close(b)


class LikeAMac(unittest.TestCase):
    """Qué se le pediría a un Mac. Que el Mac lo haga está por ver."""

    def setUp(self):
        self.asked = []
        for k, v in {"MAC": True, "WINDOWS": False, "_launch": lambda a: self.asked.append(a) or True}.items():
            p = mock.patch.object(sistema, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_show_in_finder(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "a.txt")
            open(f, "w").close()
            sistema.reveal(f)
            sistema.reveal(os.path.join(d, "no está.txt"))
        self.assertEqual(self.asked, [["open", "-R", os.path.normpath(f)], ["open", os.path.normpath(d)]])

    def test_open_a_file(self):
        fake = mock.Mock(spec=["path"], path=os.path)
        with mock.patch.object(sistema, "os", fake):
            sistema.open_path(__file__)
            with self.assertRaises(FileNotFoundError):
                sistema.open_path("no está.txt")
        self.assertEqual(self.asked, [["open", os.path.abspath(__file__)]])

    def test_awake_program_is_stopped(self):
        ps = [mock.Mock(), mock.Mock()]
        with mock.patch.object(sistema.subprocess, "Popen", side_effect=ps) as po:
            sistema.keep_awake(True)
            sistema.keep_awake(True, screen=True)
            sistema.keep_awake(False)
        self.assertEqual([c.args[0][1] for c in po.call_args_list], ["-i", "-di"])
        for p in ps:
            p.terminate.assert_called_once()
        self.assertEqual(sistema._awake, {})

    def test_free_memory(self):
        text = ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free:                               10.\n"
                "Pages active:                             99.\nPages inactive:                           20.\nPages speculative:                         5.\n")
        self.assertEqual(sistema._vm_free(text), 35 * 16384)

    def test_places(self):
        self.assertTrue(all("Library" in d and "Windows" not in d for d in (*sistema.font_dirs(), *sistema.color_dirs(), *sistema.camera_raw_dirs("X"))))
        self.assertIn(".app/", sistema.dng_converters()[0])


class DataOnAMac(unittest.TestCase):
    def test_data_is_not_the_work_folder(self):
        """Sin %APPDATA%, los datos caían en «~/PhootFlow», que es la carpeta de tu trabajo."""
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.dict(os.environ):
            for k in ("APPDATA", "LOCALAPPDATA"):
                os.environ.pop(k, None)
            a, b, c = home.base(), home.base("~/.config"), home.local("x")
        self.assertEqual(a, b)
        self.assertIn("Application Support", a)
        self.assertIn("Caches", c)
        self.assertNotEqual(os.path.normpath(a), os.path.join(os.path.expanduser("~"), "PhootFlow"))


class Encrypt(unittest.TestCase):
    def test_same_format_both_ways(self):
        mac, k = as_mac("scan/crypt.py"), crypt.new_key()
        for data in (b"", b"hola" * 999):
            self.assertEqual(crypt.unseal(k, mac.seal(k, data, b"n"), b"n"), data)
            self.assertEqual(mac.unseal(k, crypt.seal(k, data, b"n"), b"n"), data)
        b = bytearray(crypt.seal(k, b"hola"))
        b[-1] ^= 1
        for blob, key, about in ((bytes(b), k, b""), (crypt.seal(k, b"x"), crypt.new_key(), b""), (crypt.seal(k, b"x", b"a"), k, b"b")):
            with self.assertRaises(mac.CryptError):
                mac.unseal(key, blob, about)

    def test_secrets_never_in_clear(self):
        mac = as_mac("storage/secrets.py")
        with mock.patch.dict(os.environ, {"PHOOTFLOW_AISLADO": "prueba"}):
            b = mac.protect(b"token secreto")
            self.assertNotIn(b"token", b)
            self.assertEqual(mac.unprotect(b), b"token secreto")
            for bad in (b"token secreto", b[:-1], SEC.ENTROPY):
                with self.assertRaises(mac.SecretError):
                    mac.unprotect(bad)
            with self.assertRaises(mac.SecretError):
                mac.unprotect(b, b"otra cosa")
        self.assertTrue(mac.PROTECTED)

    def test_without_keychain_nothing_is_saved(self):
        mac = as_mac("storage/secrets.py")
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ), \
                mock.patch.object(sistema, "keychain_key", side_effect=OSError("cerrado")):
            os.environ.pop("PHOOTFLOW_AISLADO", None)
            f = mac.SecretFile(os.path.join(d, "x.bin"))
            with self.assertRaises(mac.SecretError):
                f.write({"token": "secreto"})
            self.assertEqual(os.listdir(d), [])


class Synced(unittest.TestCase):
    def test_mac_clouds(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("GoogleDrive-ana@ejemplo.com/Mi unidad", "OneDrive-Personal", "Dropbox", "Otra-cosa"):
                os.makedirs(os.path.join(d, n))
            got = synced._mac(d)
        self.assertEqual([k for k, _ in got], ["dropbox", "gdrive_desktop", "onedrive"])
        self.assertTrue(got[1][1].endswith("Mi unidad"))
        self.assertEqual(synced._mac(d), [])


if __name__ == "__main__":
    unittest.main()
