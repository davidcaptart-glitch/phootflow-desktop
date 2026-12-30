"""D-449/D-450: la llave de cada persona y el cifrado de un archivo suelto. Solo datos inventados en carpetas de prueba.
Valores conocidos (RFC 9106, RFC 5869), archivo cortado en cada tramo, alterado, clave y código equivocados."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import vault as V  # noqa: E402

FAST = {"memory_cost": 64, "iterations": 1, "lanes": 1}       # en pruebas: Argon2id barato


class Counter:
    """Azar repetible: así el formato queda fijado con valores conocidos."""

    def __init__(self):
        self.n = 0

    def __call__(self, k):
        out = bytes((self.n + i) % 256 for i in range(k))
        self.n += k
        return out


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.clock = Clock()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def vault(self, person="ana", rnd=os.urandom, folder=None):
        return V.Vault(folder or self.dir, person, rnd=rnd, clock=self.clock, argon=FAST)


class Remembered(Base):
    """La clave recordada (D-464), con el reloj de mentira: nunca se espera de verdad."""
    DAY = 86400

    def opened(self, person="ana"):
        v = self.vault(person)
        v.create("luz2026")
        self.assertTrue(v.remember())
        v.lock()
        return v

    def test_fifteen_days_by_default_then_asks(self):
        v = self.opened()
        self.assertEqual(v.remember_days, 15)
        self.clock.t += 14 * self.DAY
        self.assertTrue(v.unlock_remembered())
        self.assertTrue(v.unlocked)
        v.lock()
        self.clock.t += 1 * self.DAY + 1
        self.assertFalse(v.unlock_remembered())
        self.assertFalse(os.path.exists(os.path.join(self.dir, V.REMEMBERED)))   # caducada: olvidada

    def test_it_is_the_data_key_and_never_in_clear(self):
        v = self.opened()
        dek = self.vault()
        dek.unlock("luz2026")
        with open(os.path.join(self.dir, V.REMEMBERED), "rb") as f:
            raw = f.read()
        self.assertNotIn(dek._dek, raw)
        self.assertNotIn(V._b64(dek._dek).encode(), raw)
        self.assertTrue(v.unlock_remembered())
        self.assertEqual(v._dek, dek._dek)                                        # abre lo cifrado (con el cifrado)

    def test_choices(self):
        v = self.opened()
        for days in (7, 30):
            v.set_remember_days(days)
            self.assertEqual(v.remember_days, days)
        self.clock.t += 29 * self.DAY
        self.assertTrue(v.unlock_remembered())
        v.set_remember_days(7)                                                    # no alarga, cuenta desde entonces
        self.assertFalse(v.unlock_remembered())
        self.assertRaises(V.VaultError, v.set_remember_days, 10)
        v.unlock("luz2026")
        v.set_remember_days(0)                                                    # siempre
        self.assertFalse(v.remember())
        self.assertFalse(v.unlock_remembered())

    def test_clock_back(self):
        v = self.opened()
        self.clock.t += self.DAY
        self.assertTrue(v.unlock_remembered())
        self.clock.t -= 60
        self.assertFalse(v.unlock_remembered())

    def test_password_changed_key_reset_or_other_person(self):
        v = self.opened()
        v.unlock("luz2026")
        v.change_password("otra-clave")
        v.lock()
        self.assertFalse(v.unlock_remembered())                                   # la contraseña ha cambiado
        v.unlock("otra-clave")
        v.remember()
        v.lock()
        self.assertFalse(self.vault("leo").unlock_remembered())                   # otra persona
        self.assertFalse(v.unlock_remembered())                                   # y ya está olvidada
        v.unlock("otra-clave")
        v.remember()
        v.reset()
        self.assertFalse(os.path.exists(os.path.join(self.dir, V.REMEMBERED)))

    def test_unreadable_asks(self):
        v = self.opened()
        with open(os.path.join(self.dir, V.REMEMBERED), "wb") as f:
            f.write(b"no es nada")
        self.assertFalse(v.unlock_remembered())
        self.assertFalse(v.unlocked)
        v.unlock("luz2026")
        with mock.patch("storage.secrets.SecretFile.write", side_effect=OSError("sin DPAPI")):
            self.assertFalse(v.remember())                                        # no se guarda: se pide siempre
        self.assertFalse(os.path.exists(os.path.join(self.dir, V.REMEMBERED)))


class KnownValues(Base):
    def test_argon2id_rfc9106(self):
        from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
        tag = Argon2id(salt=b"\x02" * 16, length=32, iterations=3, lanes=4, memory_cost=32,
                       secret=b"\x03" * 8, ad=b"\x04" * 12).derive(b"\x01" * 32)
        self.assertEqual(tag.hex(), "0d640df58d78766c08c037a34a8b53c9d01ef0452d75b65eb52520e96b01e659")

    def test_hkdf_rfc5869(self):
        okm = V._hkdf(b"\x0b" * 22, bytes(range(13)), bytes(range(0xF0, 0xFA)))
        self.assertEqual(okm.hex(), "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf")

    def test_recovery_code(self):
        self.assertEqual(V.encode_code(bytes(15)), "0000-0000-0000-0000-0000-0000")      # seis grupos de cuatro
        self.assertEqual(V.encode_code(bytes(14) + b"\x01"), "0000-0000-0000-0000-0000-0001")
        self.assertEqual(V.encode_code(b"\xff" * 15), "ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ")
        raw = os.urandom(15)
        code = V.encode_code(raw)
        self.assertEqual(V.decode_code(code), raw)
        self.assertEqual(V.decode_code(code.lower().replace("-", " ")), raw)       # da igual cómo se escriba
        self.assertEqual(V.decode_code(code.replace("0", "O").replace("1", "I")), raw)
        for bad in ("", code[:-1], code + "0", code.replace(code[3], "U", 1) if code[3] != "U" else "U" + code[1:]):
            with self.assertRaises(V.WrongKey):
                V.decode_code(bad)

    def test_format_is_fixed(self):
        """Con el azar fijado, el mismo archivo cifrado byte a byte: si esto cambia, los archivos de antes no se abren."""
        v = self.vault(rnd=Counter())
        v.create("clave-de-ana")
        blob = v.encrypt_bytes(b"hola, PhootFlow")
        self.assertEqual(blob[:4], b"PFV1")
        self.assertEqual(len(blob), V._HEADER.size + len(b"hola, PhootFlow") + V.TAG)
        again = self.vault(rnd=Counter(), folder=os.path.join(self.dir, "otra"))
        again.create("clave-de-ana")
        self.assertEqual(again.encrypt_bytes(b"hola, PhootFlow"), blob)
        self.assertEqual(v.decrypt_bytes(blob), b"hola, PhootFlow")


class Keys(Base):
    def test_create_unlock_lock(self):
        v = self.vault()
        self.assertFalse(v.exists())
        code = v.create("clave-de-ana")
        self.assertTrue(v.unlocked)
        self.assertEqual([len(g) for g in code.split("-")], [4] * 6)
        self.assertTrue(V.confirm_tail(code, code[-4:].lower()))           # se confirma con los cuatro últimos
        self.assertFalse(V.confirm_tail(code, "ZZZZ" if code[-4:] != "ZZZZ" else "0000"))
        self.assertFalse(V.confirm_tail(code, code[-3:]))
        raw = open(v.path, encoding="utf-8").read()
        self.assertNotIn("clave-de-ana", raw)
        self.assertNotIn(code, raw)                                       # el código no se guarda
        blob = v.encrypt_bytes(b"lo de Ana")
        v.lock()
        self.assertFalse(v.unlocked)
        with self.assertRaises(V.Locked):
            v.decrypt_bytes(blob)
        w = self.vault()
        w.unlock("clave-de-ana")
        self.assertEqual(w.decrypt_bytes(blob), b"lo de Ana")
        w.lock()
        w.unlock_with_code(code)
        self.assertEqual(w.decrypt_bytes(blob), b"lo de Ana")
        with self.assertRaises(V.VaultError):
            self.vault().create("otra-clave")                            # ya tiene llave

    def test_short_password(self):
        with self.assertRaises(V.VaultError):
            self.vault().create("12345")

    def test_wrong_password_and_code_and_growing_wait(self):
        """Lámina Desbloqueo: cinco fallos sin esperar; al quinto, 30 s; después el doble cada vez, hasta 5 min."""
        v = self.vault()
        code = v.create("clave-de-ana")
        v.lock()
        for n in range(4):
            with self.assertRaises(V.WrongKey):
                (v.unlock_with_code(V.encode_code(os.urandom(15))) if n == 2 else v.unlock("clave-de-luis"))
            self.assertEqual(v.wait(), 0.0, f"fallo {n + 1}")              # los cuatro primeros, sin esperar
        self.assertFalse(v.unlocked)
        with self.assertRaises(V.WrongKey):
            v.unlock("otra-mas")                                         # el quinto
        self.assertAlmostEqual(v.wait(), 30.0)
        with self.assertRaises(V.Wait):
            v.unlock("clave-de-ana")                                     # hay que esperar, aunque sea la buena
        self.clock.t += 30
        with self.assertRaises(V.WrongKey):
            v.unlock("otra")
        self.assertAlmostEqual(v.wait(), 60.0)                           # 30, 60, 120…
        self.clock.t -= 3600                                             # el reloj hacia atrás: se espera entero
        self.assertAlmostEqual(v.wait(), 60.0)
        self.clock.t += 3600 + 60
        v.unlock("clave-de-ana")
        self.assertEqual(v.wait(), 0.0)                                  # al acertar, vuelve a cero
        self.assertTrue(os.path.isfile(v.path))                          # fallar nunca borra nada
        v.lock()
        v.unlock_with_code(code)

    def test_wait_has_a_ceiling(self):
        v = self.vault()
        v.create("clave-de-ana")
        v._tries({"fails": 40, "last": self.clock.t})
        self.assertEqual(v.wait(), V.MAX_WAIT)

    def test_change_password_and_new_code(self):
        v = self.vault()
        code = v.create("clave-de-ana")
        blob = v.encrypt_bytes(b"x" * 1000)
        v.change_password("clave-nueva")
        new_code = v.new_recovery_code()
        v.lock()
        with self.assertRaises(V.WrongKey):
            v.unlock("clave-de-ana")
        self.clock.t += 10
        with self.assertRaises(V.WrongKey):
            v.unlock_with_code(code)                                     # el código de antes ya no vale
        self.clock.t += 10
        v.unlock("clave-nueva")
        self.assertEqual(v.decrypt_bytes(blob), b"x" * 1000)             # lo cifrado no cambia
        v.lock()
        v.unlock_with_code(new_code)
        v.lock()
        with self.assertRaises(V.Locked):
            v.change_password("otra-clave")

    def test_keyfile_tampered_or_damaged(self):
        v = self.vault()
        v.create("clave-de-ana")
        v.lock()
        d = json.load(open(v.path, encoding="utf-8"))
        key = bytearray(V._unb64(d["password"]["key"]))
        key[0] ^= 1
        d["password"]["key"] = V._b64(bytes(key))
        json.dump(d, open(v.path, "w", encoding="utf-8"))
        with self.assertRaises(V.WrongKey):
            v.unlock("clave-de-ana")
        open(v.path, "w").write("{roto")
        self.clock.t += 10
        with self.assertRaises(V.Damaged):
            v.unlock("clave-de-ana")

    def test_another_persons_key_does_not_open(self):
        """La llave de Ana copiada a la carpeta de Luis no se abre como de Luis (va atada a la persona)."""
        a = self.vault("ana")
        a.create("clave-comun")
        luis = os.path.join(self.dir, "luis")
        os.makedirs(luis)
        shutil.copy(a.path, luis)
        with self.assertRaises(V.WrongKey):
            self.vault("luis", folder=luis).unlock("clave-comun")


class FakeHello:
    """Windows Hello de mentira: una clave RSA por nombre, firmas PKCS#1 v1.5 como las de Windows."""

    def __init__(self):
        self.keys, self.calls, self.cancel = {}, [], False

    def available(self):
        return True

    def create(self, name):
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        self.calls.append(("create", name))
        self.keys[name] = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return self.keys[name].public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)

    def sign(self, name, challenge):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        self.calls.append(("sign", name))
        if self.cancel:
            raise V.Cancelled("Has cerrado Windows Hello")
        return self.keys[name].sign(challenge, padding.PKCS1v15(), hashes.SHA256())

    def delete(self, name):
        self.calls.append(("delete", name))
        self.keys.pop(name, None)


class Hello(Base):
    def setUp(self):
        super().setUp()
        self.fake = FakeHello()
        self.p = mock.patch.object(V, "HELLO", self.fake)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        super().tearDown()

    def test_unlock_with_hello(self):
        v = self.vault()
        v.create("clave-de-ana")
        blob = v.encrypt_bytes(b"lo de Ana")
        self.assertFalse(v.has_hello())
        v.add_hello()
        self.assertTrue(v.has_hello())
        v.lock()
        w = self.vault()
        w.unlock_with_hello()
        self.assertEqual(w.decrypt_bytes(blob), b"lo de Ana")
        self.assertEqual(self.fake.calls[0], ("create", "PhootFlow-ana"))

    def test_cancel_is_not_a_failure(self):
        v = self.vault()
        v.create("clave-de-ana")
        v.add_hello()
        v.lock()
        self.fake.cancel = True
        with self.assertRaises(V.Cancelled):
            v.unlock_with_hello()
        self.assertEqual(v.wait(), 0.0)                                  # cerrar la ventana no hace esperar
        self.fake.cancel = False
        v.unlock_with_hello()

    def test_another_key_does_not_open(self):
        """Si la clave de Hello cambia (otro equipo, otra cuenta de Windows), la firma no es la guardada."""
        v = self.vault()
        v.create("clave-de-ana")
        v.add_hello()
        v.lock()
        self.fake.create("PhootFlow-ana")                                # otra clave con el mismo nombre
        with self.assertRaises(V.WrongKey):
            v.unlock_with_hello()
        self.clock.t += 10
        v.unlock("clave-de-ana")                                         # la clave local sigue valiendo

    def test_remove_hello(self):
        v = self.vault()
        v.create("clave-de-ana")
        v.add_hello()
        v.remove_hello()
        self.assertFalse(v.has_hello())
        self.assertIn(("delete", "PhootFlow-ana"), self.fake.calls)
        v.lock()
        with self.assertRaises(V.VaultError):
            v.unlock_with_hello()

    def test_without_winrt_hello_is_just_not_there(self):
        self.p.stop()
        try:
            real = V.WindowsHello()
            with mock.patch.object(real, "_m", side_effect=ImportError("sin winrt")):
                self.assertFalse(real.available())                       # nunca se llama a Windows de verdad
        finally:
            self.p.start()


class Files(Base):
    def setUp(self):
        super().setUp()
        self.v = self.vault()
        self.v.create("clave-de-ana")
        self.small = mock.patch.object(V, "CHUNK", 64)                   # trozos pequeños: se prueban todos los cortes
        self.small.start()

    def tearDown(self):
        self.small.stop()
        super().tearDown()

    def test_round_trip_sizes(self):
        for n in (0, 1, 63, 64, 65, 128, 129, 500):
            data = os.urandom(n)
            self.assertEqual(self.v.decrypt_bytes(self.v.encrypt_bytes(data)), data, n)

    def test_cut_anywhere_is_said(self):
        for n in (0, 64, 128, 150):                                      # vacío, un trozo, justo dos, dos y pico
            blob = self.v.encrypt_bytes(os.urandom(n))
            for cut in range(len(blob)):
                with self.assertRaises(V.Damaged, msg=f"{n} bytes cortado en {cut}"):
                    self.v.decrypt_bytes(blob[:cut])

    def test_cut_between_chunks(self):
        blob = self.v.encrypt_bytes(os.urandom(200))
        whole = V._HEADER.size + 64 + V.TAG
        with self.assertRaisesRegex(V.Damaged, "cortado"):
            self.v.decrypt_bytes(blob[:whole])                           # se quita el final, justo entre dos trozos

    def test_any_changed_byte_is_said(self):
        blob = self.v.encrypt_bytes(os.urandom(150))
        for i in range(len(blob)):
            bad = bytearray(blob)
            bad[i] ^= 0x40
            with self.assertRaises(V.Damaged, msg=f"byte {i}"):
                self.v.decrypt_bytes(bytes(bad))
        with self.assertRaises(V.Damaged):
            self.v.decrypt_bytes(blob + b"\x00")                         # algo de más
        a, b = blob[V._HEADER.size:V._HEADER.size + 80], blob[V._HEADER.size + 80:V._HEADER.size + 160]
        with self.assertRaises(V.Damaged):
            self.v.decrypt_bytes(blob[:V._HEADER.size] + b + a + blob[V._HEADER.size + 160:])   # trozos cambiados de sitio

    def test_other_person_or_not_ours(self):
        blob = self.v.encrypt_bytes(b"de Ana")
        luis = self.vault("luis", folder=os.path.join(self.dir, "luis"))
        luis.create("clave-de-luis")
        with self.assertRaises(V.Damaged):
            luis.decrypt_bytes(blob)
        with self.assertRaises(V.Damaged):
            self.v.decrypt_bytes(b"PK\x03\x04 esto es un zip")

    def test_files_on_disk_never_leave_garbage(self):
        src = os.path.join(self.dir, "foto.arw")
        enc = os.path.join(self.dir, "foto.arw.pfv")
        out = os.path.join(self.dir, "vuelta.arw")
        data = os.urandom(1000)
        open(src, "wb").write(data)
        self.v.encrypt_file(src, enc)
        self.v.decrypt_file(enc, out)
        self.assertEqual(open(out, "rb").read(), data)
        os.remove(out)
        open(enc, "r+b").truncate(500)
        with self.assertRaises(V.Damaged):
            self.v.decrypt_file(enc, out)
        self.assertFalse(os.path.exists(out))                            # nada a medias
        self.assertFalse(os.path.exists(out + ".pfv-tmp"))
        self.assertEqual(open(src, "rb").read(), data)                   # el original, intacto

    def test_off_and_not_wired(self):
        """Solo la pantalla de la clave (oculta) lo usa; que apagada no hace nada se comprueba en `OffScreen`."""
        self.assertFalse(V.ENABLED)
        import glob
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        uses = re.compile(r"^\s*(from\s+storage\.vault\s+import|import\s+storage\.vault|from\s+storage\s+import\s+[^#\n]*\bvault\b)", re.M)
        users = []
        for p in glob.glob(os.path.join(root, "**", "*.py"), recursive=True):
            if "tests" not in p.split(os.sep) and not p.endswith(os.path.join("storage", "vault.py")):
                with open(p, encoding="utf-8", errors="replace") as f:
                    if uses.search(f.read()):
                        users.append(os.path.relpath(p, root))
        self.assertEqual(sorted(users), sorted(["usuario_clave_ui.py",                 # la pantalla de la clave
                                                os.path.join("storage", "vault_convert.py"),     # convertir (apagado)
                                                os.path.join("tools", "capturas_recetas", "comun.py"),   # capturas, con una llave inventada
                                                os.path.join("storage", "door.py")]))            # la puerta (apagada)
        from tools import compilar
        self.assertIn("storage.vault", compilar.modules())               # el build lo lleva (y cryptography con él)


class OffScreen(unittest.TestCase):
    """Con `ENABLED = False` (el de verdad, sin cambiarlo aquí) no se cifra nada ni se llama a Windows Hello. Sin llave, la
    pantalla de la clave no hace nada; con una llave ya en la carpeta, la pide al abrir (D-449: pedirla y cifrar son dos
    cosas), sin crear ni cambiar archivos."""

    def check(self, with_key: bool):
        import tests._qt_env  # noqa: F401
        from PySide6.QtWidgets import QApplication
        import usuario_clave_ui as UK
        import usuario_ui as UU
        from tests.test_usuario_cuenta import FakeShell
        self.assertFalse(V.ENABLED)
        app = QApplication.instance() or QApplication([])
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        with open(os.path.join(cfg, "trabajo.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        if with_key:
            V.Vault(cfg, "ana", argon=FAST).create("luz2026")
        sh = FakeShell(cfg)
        ctl = UU.Ctl(sh, cfg)
        sh.s.setValue(UK.AFTER_KEY, 5)                                   # aunque se pidiera bloquear a los 5 minutos
        sh.s.sync()

        def files():
            out = {}
            for d, _s, names in os.walk(cfg):
                for n in names:
                    with open(os.path.join(d, n), "rb") as f:
                        out[os.path.relpath(os.path.join(d, n), cfg)] = f.read()
            return out

        before, seen = files(), set(app.topLevelWidgets())
        UK._VAULTS.clear()
        hello, vault, dialog = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
        with mock.patch.object(V, "HELLO", hello), mock.patch.object(V, "Vault", vault), mock.patch.object(UK, "KeyDialog", dialog), \
                mock.patch.object(UK, "_Session") as session:
            if with_key:
                self.assertTrue(UK.ready(cfg))
                self.assertFalse(UK.at_start(cfg, account=mock.MagicMock()))   # la pide (y aquí no se escribe)
                self.assertTrue(dialog.called)
                self.assertEqual(hello.mock_calls, [])
                used = {c[0].split(".")[1] for c in vault.mock_calls if "." in c[0]}
                self.assertFalse(used & {"create", "unlock", "encrypt_bytes", "encrypt_file", "reset"}, used)
                self.assertEqual(files(), before)
                return
            self.assertFalse(UK.ready(cfg))
            self.assertTrue(UK.at_start(cfg))                            # sigue sin preguntar
            lock = UK.install(ctl)
            lock.idle = lambda: 10 ** 6
            app.processEvents()
            lock.check()
            lock.lock()
            app.processEvents()
            entries = [k for k, _t in ctl.entries()]
            lock.timer.stop()
        self.assertNotIn("lock", entries)
        self.assertEqual((lock.locked, lock.covers, lock.dialog), (False, [], None))
        self.assertEqual([w for w in app.topLevelWidgets() if w not in seen and w.isVisible()], [])
        self.assertEqual(hello.mock_calls, [])                           # ni una llamada a Windows Hello
        self.assertEqual(vault.mock_calls, [])                           # ni llave, ni clave, ni cifrar
        self.assertEqual((dialog.mock_calls, session.mock_calls, UK._VAULTS), ([], [], {}))
        self.assertEqual(files(), before)                                # ni un archivo nuevo ni cambiado

    def test_without_a_key(self):
        self.check(False)

    def test_even_with_a_key_already_there(self):
        self.check(True)


if __name__ == "__main__":
    unittest.main()
