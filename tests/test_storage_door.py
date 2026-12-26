"""D-449: la puerta común de lo privado y una sola llave por proceso. Apagada (como hoy) es el open/sqlite3 de siempre:
los mismos bytes y el mismo coste. Encendida solo en estas pruebas, en carpetas temporales con datos inventados."""
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from storage import door as D  # noqa: E402
from storage import registry as RG  # noqa: E402
from storage import vault as V  # noqa: E402
from storage import vault_convert as VC  # noqa: E402

FAST = {"memory_cost": 64, "iterations": 1, "lanes": 1}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data = os.path.join(self.tmp, "Ana")
        os.makedirs(os.path.join(self.data, "diseños"))
        V._open_vaults.clear()
        D.forget()

    def tearDown(self):
        V._open_vaults.clear()
        D.forget()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def p(self, *parts):
        return os.path.join(self.data, *parts)


class Off(Base):
    def test_same_bytes_as_always(self):
        self.assertFalse(V.ENABLED)
        open(self.p(VC.MARK), "w").write("{}")                         # aunque la carpeta diga que va cifrada
        D.write_bytes(self.p("diseños", "a.json"), b'{"a": 1}')
        self.assertEqual(open(self.p("diseños", "a.json"), "rb").read(), b'{"a": 1}')
        with D.open(self.p("diseños", "b.txt"), "w", encoding="utf-8") as f:
            f.write("ñandú\n")
        self.assertEqual(open(self.p("diseños", "b.txt"), "rb").read(), "ñandú\n".encode() if os.linesep == "\n"
                         else "ñandú\r\n".encode())                       # el open de siempre, también los saltos
        self.assertEqual(D.read_bytes(self.p("diseños", "a.json")), b'{"a": 1}')
        c = D.connect(self.p("x.db"))
        self.assertIsInstance(c, sqlite3.Connection)
        self.assertIs(D.Row(c), sqlite3.Row)
        c.close()

    def test_costs_the_same(self):
        p = self.p("diseños", "a.json")
        open(p, "wb").write(b"x" * 4096)

        def t(fn):
            best = 9.0
            for _ in range(5):
                s = time.perf_counter()
                for _ in range(300):
                    with fn(p, "rb") as f:
                        f.read()
                best = min(best, time.perf_counter() - s)
            return best
        plain, door = t(open), t(D.open)
        self.assertLess(door, plain * 1.5 + 0.005, (plain, door))       # solo mira un booleano

    def test_registry_pilot_as_always(self):
        r = RG.Registry(self.p("almacenamiento", "registro.db"))
        self.assertIsInstance(r._db, sqlite3.Connection)


class On(Base):
    def setUp(self):
        super().setUp()
        self.vault = V.of(self.data)
        self.vault.argon = FAST
        self.vault.create("clave-de-ana")
        open(self.p("diseños", "cartel.json"), "wb").write(b'{"titulo": "Boda inventada"}')
        c = sqlite3.connect(self.p("catalogo.db"))
        c.execute("create table a(n, t)")
        c.execute("insert into a values (1, 'Cliente inventado')")
        c.commit()
        c.close()
        VC.encrypt_folder(self.data, self.vault)
        D.forget()
        self.on = mock.patch.object(V, "ENABLED", True)
        self.on.start()

    def tearDown(self):
        self.on.stop()
        super().tearDown()

    def test_one_key_per_process(self):
        self.assertIs(V.of(self.data), self.vault)
        self.assertIs(V.of(self.data + os.sep), self.vault)
        V.lock_all()
        self.assertFalse(self.vault.unlocked)

    def test_files(self):
        self.assertEqual(D.read_bytes(self.p("diseños", "cartel.json")), b'{"titulo": "Boda inventada"}')
        with D.open(self.p("diseños", "cartel.json"), encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"titulo": "Boda inventada"}')
        D.write_bytes(self.p("diseños", "nuevo.json"), b"secreto inventado")
        self.assertNotIn(b"secreto inventado", open(self.p("diseños", "nuevo.json"), "rb").read())
        self.assertEqual(D.read_bytes(self.p("diseños", "nuevo.json")), b"secreto inventado")
        with D.open(self.p("diseños", "nuevo.json"), "ab") as f:
            f.write(b" y mas")
        self.assertEqual(D.read_bytes(self.p("diseños", "nuevo.json")), b"secreto inventado y mas")
        with self.assertRaises(ValueError):
            D.open(self.p("diseños", "nuevo.json"), "r+b")
        with self.assertRaises(FileNotFoundError):
            D.open(self.p("diseños", "no.json"))
        self.assertEqual(self.vault.path, self.p(V.KEYFILE))
        self.assertIn(b"phootflow-vault", D.read_bytes(self.vault.path))  # la llave nunca pasa por el cifrado

    def test_outside_is_as_always(self):
        fuera = os.path.join(self.tmp, "Fotos", "a.jpg")
        os.makedirs(os.path.dirname(fuera))
        D.write_bytes(fuera, b"foto inventada")
        self.assertEqual(open(fuera, "rb").read(), b"foto inventada")

    def test_databases_and_the_registry_pilot(self):
        c = D.connect(self.p("catalogo.db"))
        c.row_factory = D.Row(c)
        self.assertEqual(c.execute("select t from a").fetchone()["t"], "Cliente inventado")
        c.close()
        r = RG.Registry(self.p("almacenamiento", "registro.db"))          # nueva, ya cifrada
        f = os.path.join(self.tmp, "Fotos", "boda.jpg")
        os.makedirs(os.path.dirname(f))
        open(f, "wb").write(b"foto inventada")
        ref = r.register(f)
        self.assertTrue(ref)
        r._db.close()
        raw = open(self.p("almacenamiento", "registro.db"), "rb").read()
        self.assertNotIn(b"boda.jpg", raw)
        self.assertNotIn(b"SQLite format 3", raw[:16])
        r2 = RG.Registry(self.p("almacenamiento", "registro.db"))
        self.assertTrue(r2._q("select 1 from file_ref"))
        r2._db.close()

    def test_locked(self):
        V.lock_all()
        with self.assertRaises(V.Locked):
            D.read_bytes(self.p("diseños", "cartel.json"))
        with self.assertRaises(V.Locked):
            D.connect(self.p("catalogo.db"))


if __name__ == "__main__":
    unittest.main()
