"""D-449/D-450: cifrar una carpeta de datos y la vuelta atrás. Solo datos inventados en carpetas temporales; nunca
%APPDATA%\\PhootFlow. Copia comprobada, corte de luz a mitad (copiando y cambiando), disco lleno, archivo alterado y
la llave de otra persona."""
import hashlib
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import vault as V  # noqa: E402
from storage import vault_convert as VC  # noqa: E402

FAST = {"memory_cost": 64, "iterations": 1, "lanes": 1}


class Cut(BaseException):
    """Se va la luz."""


def tree(folder):
    """{ruta: huella} de lo que hay (las bases, por su contenido)."""
    out = {}
    files = [os.path.join(d, f) for d, _ds, fs in os.walk(folder) for f in fs if not f.endswith(("-wal", "-shm"))]
    for p in files:
            rel = os.path.relpath(p, folder).replace(os.sep, "/")
            if rel.endswith(".db"):
                c = sqlite3.connect("file:" + p.replace(os.sep, "/") + "?immutable=1", uri=True)
                try:
                    out[rel] = "db:" + "".join(c.iterdump())
                finally:
                    c.close()
            else:
                out[rel] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return out


class Convert(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.assertNotIn(os.path.normcase(os.path.join(os.environ.get("APPDATA", "?"), "PhootFlow")),
                         os.path.normcase(self.tmp))
        self.data = os.path.join(self.tmp, "Ana")
        self.vault = V.Vault(self.data, "ana", argon=FAST)
        self.code = self.vault.create("clave-de-ana")
        for rel, body in (("diseños/cartel.json", b'{"titulo": "Boda inventada"}'),
                          ("flow/documentos/album.pfflow", b"album inventado " * 500),
                          ("personas/conocidas.json", b'{"caras": "vectores inventados"}'),
                          ("vacio.txt", b""),
                          ("modelos/clip.onnx", b"modelo del equipo")):
            p = os.path.join(self.data, *rel.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(body)
        db = os.path.join(self.data, "biblioteca", "catalogo.db")
        os.makedirs(os.path.dirname(db))
        c = sqlite3.connect(db)
        c.execute("pragma journal_mode=wal")
        c.execute("create table activo(id text, cliente text)")
        c.executemany("insert into activo values (?, ?)", [(f"a{i}", f"Cliente inventado {i}") for i in range(300)])
        c.execute("pragma user_version = 3")
        c.commit()
        c.close()
        self.before = tree(self.data)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def contents(self):
        return b"".join(open(os.path.join(d, f), "rb").read() for d, _ds, fs in os.walk(self.data) for f in fs)

    # ---------------------------------------------------------------- ida y vuelta
    def test_round_trip(self):
        r = VC.encrypt_folder(self.data, self.vault)
        self.assertTrue(r["done"])
        self.assertTrue(VC.is_encrypted(self.data))
        disk = self.contents()
        for secret in (b"Boda inventada", b"album inventado", b"vectores inventados", b"Cliente inventado"):
            self.assertNotIn(secret, disk)                               # nada en claro
        self.assertIn(b"modelo del equipo", disk)                        # lo del equipo no se cifra
        self.assertTrue(os.path.isfile(self.vault.path))                 # la llave, tal cual
        self.assertEqual(VC.verify(self.data, self.vault), [])
        self.assertEqual(tree(self.data + ".antes"),                     # lo de antes, entero y aparte
                         {k: v for k, v in self.before.items() if not k.startswith(("modelos/", "llave", "intentos"))})
        self.assertFalse(os.path.exists(self.data + ".cifrando"))
        c = sqlite3.connect(os.path.join(self.data, "biblioteca", "catalogo.db"))
        try:
            with self.assertRaises(sqlite3.DatabaseError):               # la base, cifrada de verdad
                c.execute("select 1 from activo")
        finally:
            c.close()
        self.assertTrue(VC.encrypt_folder(self.data, self.vault).get("already"))
        r = VC.decrypt_folder(self.data, self.vault)
        self.assertTrue(r["done"])
        self.assertFalse(VC.is_encrypted(self.data))
        self.assertEqual(tree(self.data), self.before)                   # vuelve todo igual, también la base
        self.assertTrue(os.path.isdir(self.data + ".cifrada"))           # lo cifrado queda aparte

    def test_recovery_code_opens_it_too(self):
        VC.encrypt_folder(self.data, self.vault)
        other = V.Vault(self.data, "ana", argon=FAST)
        other.unlock_with_code(self.code)
        self.assertEqual(VC.verify(self.data, other), [])

    # ---------------------------------------------------------------- cortes
    def test_power_cut_while_copying(self):
        real = VC._convert_file
        n = [0]

        def cut(*a):
            n[0] += 1
            if n[0] == 3:
                raise Cut()
            return real(*a)
        with mock.patch.object(VC, "_convert_file", cut):
            with self.assertRaises(Cut):
                VC.encrypt_folder(self.data, self.vault)
        self.assertEqual(tree(self.data), self.before)                   # el original, sin tocar
        with open(os.path.join(self.data + ".cifrando", VC.JOURNAL), "a", encoding="utf-8") as f:
            f.write('{"k": "copied", "rel": "a medi')                    # la última línea, cortada
        with mock.patch.object(VC, "_convert_file", wraps=real) as again:
            VC.encrypt_folder(self.data, self.vault)
        self.assertLess(again.call_count, 4)                             # lo ya comprobado no se repite
        self.assertEqual(VC.verify(self.data, self.vault), [])
        VC.decrypt_folder(self.data, self.vault)
        self.assertEqual(tree(self.data), self.before)

    def test_power_cut_while_switching(self):
        real = os.replace
        n = [0]

        def cut(a, b):
            if VC.SUFFIX["encrypt"][1] in str(b):                        # pasando un original a «.antes»
                n[0] += 1
                if n[0] == 3:
                    raise Cut()
            return real(a, b)
        with mock.patch.object(VC.os, "replace", cut):
            with self.assertRaises(Cut):
                VC.encrypt_folder(self.data, self.vault)
        VC.encrypt_folder(self.data, self.vault)                         # sigue y termina
        self.assertEqual(VC.verify(self.data, self.vault), [])
        VC.decrypt_folder(self.data, self.vault)
        self.assertEqual(tree(self.data), self.before)

    def test_source_changed_after_a_cut_is_copied_again(self):
        with mock.patch.object(VC, "_convert_file", side_effect=Cut()):
            with self.assertRaises(Cut):
                VC.encrypt_folder(self.data, self.vault)
        p = os.path.join(self.data, "diseños", "cartel.json")
        open(p, "wb").write(b'{"titulo": "cambiado"}')
        VC.encrypt_folder(self.data, self.vault)
        VC.decrypt_folder(self.data, self.vault)
        self.assertEqual(open(p, "rb").read(), b'{"titulo": "cambiado"}')

    # ---------------------------------------------------------------- disco lleno
    def test_disk_full_before(self):
        with mock.patch.object(VC.shutil, "disk_usage", return_value=mock.Mock(free=1024)):
            with self.assertRaises(VC.NoSpace):
                VC.encrypt_folder(self.data, self.vault)
        self.assertEqual(tree(self.data), self.before)

    def test_disk_full_halfway(self):
        real = VC._convert_file
        n = [0]

        def full(*a):
            n[0] += 1
            if n[0] == 2:
                raise OSError(28, "No space left on device")
            return real(*a)
        with mock.patch.object(VC, "_convert_file", full):
            with self.assertRaises(VC.NoSpace):
                VC.encrypt_folder(self.data, self.vault)
        self.assertEqual(tree(self.data), self.before)                   # nada perdido
        VC.encrypt_folder(self.data, self.vault)                         # con sitio, sigue
        VC.decrypt_folder(self.data, self.vault)
        self.assertEqual(tree(self.data), self.before)

    # ---------------------------------------------------------------- lo que no cuadra
    def test_tampered_file_stops_the_way_back(self):
        VC.encrypt_folder(self.data, self.vault)
        p = os.path.join(self.data, "personas", "conocidas.json")
        b = bytearray(open(p, "rb").read())
        b[-1] ^= 1
        open(p, "wb").write(bytes(b))
        self.assertEqual(VC.verify(self.data, self.vault), ["personas/conocidas.json"])
        with self.assertRaises(V.Damaged):
            VC.decrypt_folder(self.data, self.vault)
        self.assertTrue(VC.is_encrypted(self.data))                      # no se ha cambiado nada
        self.assertEqual(open(p, "rb").read(), bytes(b))

    def test_another_persons_key(self):
        VC.encrypt_folder(self.data, self.vault)
        luis = V.Vault(os.path.join(self.tmp, "Luis"), "luis", argon=FAST)
        luis.create("clave-de-luis")
        self.assertTrue(VC.verify(self.data, luis))
        with self.assertRaises((V.Damaged, VC.ConvertError, Exception)):
            VC.decrypt_folder(self.data, luis)
        self.assertEqual(VC.verify(self.data, self.vault), [])           # lo de Ana sigue bien

    def test_locked_does_nothing(self):
        self.vault.lock()
        with self.assertRaises(V.Locked):
            VC.encrypt_folder(self.data, self.vault)
        self.assertEqual(tree(self.data), self.before)

    def test_off(self):
        self.assertFalse(V.ENABLED)


if __name__ == "__main__":
    unittest.main()
