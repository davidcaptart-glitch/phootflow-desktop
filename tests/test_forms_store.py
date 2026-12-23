"""FORMS en disco: autoguardado, versiones y un archivo dañado → lo último bueno."""
import json
import os
import tempfile
import time
import unittest

from forms import doc as D
from forms import store as S


def read(p):
    with open(p, "rb") as f:
        return f.read()


class Almacen(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.cfg = self.t.name
        self.d = D.new_form("Soporte")
        D.set_param(D.first(self.d), "alto", 10)

    def tearDown(self):
        self.t.cleanup()

    def alto(self, d):
        return D.first(d)["params"]["alto"]["value"]

    def write(self, data: bytes):
        with open(self.path, "wb") as f:
            f.write(data)

    @property
    def path(self):
        return S.STORE.path_of(self.cfg, self.d["id"])

    def test_save_open_and_recover(self):
        S.STORE.save(self.cfg, self.d)
        self.assertEqual(S.open(self.cfg, self.d["id"]), (self.d, ""))
        D.set_param(D.first(self.d), "alto", 20)
        S.STORE.autosave(self.cfg, self.d)
        os.utime(self.path, (time.time() - 60,) * 2)
        self.assertEqual(self.alto(S.STORE.load(self.cfg, self.d["id"])), 10)            # lo guardado a mano no se pisa
        self.assertEqual(self.alto(S.STORE.recovery(self.cfg, self.d["id"])), 20)

    def test_damaged_files(self):
        """A ceros (corte de luz), cortado, JSON de otra cosa: se abre la última versión buena, saltando las malas."""
        size = 0
        for k, bad in enumerate((None, b'{"format": "phootflow-form", "ver', b"[]", b"")):
            D.set_param(D.first(self.d), "alto", 30 + k)
            S.STORE.save(self.cfg, self.d, version=False)
            v = S.STORE.snapshot(self.cfg, self.d)
            time.sleep(0.01)
            z = v.replace(".pfpart", "z.pfpart")                # una versión más nueva, también dañada
            with open(z, "wb") as f:
                f.write(b"\0" * 500)
            size = os.path.getsize(self.path)
            self.write(b"\0" * size if bad is None else bad)
            self.assertEqual([r["state"] for r in S.listing(self.cfg)], ["damaged"])
            d, say = S.open(self.cfg, self.d["id"])
            self.assertEqual((self.alto(d), "estaba dañado" in say, "versión" in say), (30 + k, True, True), say)
            self.assertEqual(S.open(self.cfg, self.d["id"])[1], "")                # ya está arreglado
        aside = [n for n in os.listdir(os.path.dirname(self.path)) if "dañado" in n]
        self.assertTrue(aside)                                                      # el dañado no se borra

    def test_the_autosave_wins_if_it_is_newer(self):
        S.STORE.save(self.cfg, self.d)
        for v in S.STORE.versions(self.cfg, self.d["id"]):
            os.utime(v["path"], (time.time() - 100,) * 2)
        D.set_param(D.first(self.d), "alto", 77)
        S.STORE.autosave(self.cfg, self.d)
        self.write(b"\0" * 10)
        d, say = S.open(self.cfg, self.d["id"])
        self.assertEqual((self.alto(d), "autoguardado" in say), (77, True))

    def test_nothing_good_is_said(self):
        S.STORE.save(self.cfg, self.d, version=False)
        self.write(b"\0" * 10)
        with self.assertRaises(ValueError):
            S.open(self.cfg, self.d["id"])
        self.assertTrue(os.path.exists(self.path))

    def test_newer_and_never_saved(self):
        S.STORE.save(self.cfg, self.d)
        self.write(json.dumps({**self.d, "version": 9}).encode())
        with self.assertRaises(D.Newer):
            S.open(self.cfg, self.d["id"])
        self.assertEqual([r["state"] for r in S.listing(self.cfg)], ["newer"])
        e = D.new_form("Sin guardar")
        S.STORE.autosave(self.cfg, e)
        self.assertEqual({(r["name"], r["state"]) for r in S.listing(self.cfg)} & {("Sin guardar", "unsaved")},
                         {("Sin guardar", "unsaved")})
        self.assertEqual(S.open(self.cfg, e["id"])[0]["name"], "Sin guardar")

    def test_an_old_file_enters_by_copy(self):
        p = os.path.join(self.cfg, "vieja.pfform")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"format": D.FORMAT, "version": 1, "name": "Vieja", "features": [], "params": {}}, f)
        before = read(p)
        a, b = S.STORE.import_file(self.cfg, p), S.STORE.import_file(self.cfg, p)
        self.assertEqual((a["id"], len(S.listing(self.cfg))), (b["id"], 1))               # abrirlo dos veces es el mismo documento
        self.assertEqual(before, read(p))
        self.assertEqual(S.open(self.cfg, a["id"])[0]["version"], 2)


if __name__ == "__main__":
    unittest.main()
