"""De la sesión al álbum y a la entrega, cortando el programa a mitad de cada etapa. Corto; el largo, a mano:
`python tests/recorrido_espacios.py celebration 300`."""
import json
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from tests import recorrido_espacios as R
from tests.test_portrait_delivery import LinkDrive

from PIL import Image

import collab.transport.module_share as MS
import workspaces.photo_delivery as FD


class Recorrido(unittest.TestCase):
    def go(self, space):
        d = tempfile.mkdtemp(prefix="pf_recorrido_")
        self.addCleanup(shutil.rmtree, d, True)
        self.assertEqual(R.run(space, 12, d, say=lambda _t: None), [])

    def test_celebration(self):
        self.go("celebration")

    def test_portrait(self):
        self.go("portrait")


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.photos = []
        for i in range(4):
            p = os.path.join(self.dir, f"f{i}.jpg")
            Image.new("RGB", (300, 200), (i * 50, 90, 120)).save(p)
            self.photos.append(p)


class Subida(Tmp):
    """Se va la luz entre subir una foto y apuntarla: al repetir no sale dos veces, en ningún módulo."""

    def publish(self, d, profile=""):
        return MS.publish(d, os.path.join(self.dir, "cfg"), "portrait", "p1", "Ana",
                          [MS.Item(p, os.path.basename(p), source=p) for p in self.photos], kind="gallery", profile=profile)

    def test_cortada(self):
        d = LinkDrive()
        d.children = lambda parent, name=None: [{"id": k, "name": f["name"]} for k, f in d.files.items()
                                                if f.get("parent") == parent and name in (None, f["name"])]
        real, n = d.upload, [0]

        def upload(path, parent, progress=None):
            n[0] += 1
            fid = real(path, parent)
            if n[0] == 3:
                raise KeyboardInterrupt                             # ya está arriba, sin apuntar
            return fid
        d.upload = upload
        with self.assertRaises(KeyboardInterrupt):
            self.publish(d)
        out = self.publish(d)
        self.assertEqual((out["updated"], out["uploaded"]), (3, 1))
        self.assertEqual(sorted(f["name"] for f in d.files.values() if not f.get("folder")), [f"f{i}.jpg" for i in range(4)])
        self.assertFalse(os.path.exists(MS.cut_journal(os.path.join(self.dir, "cfg"), "portrait", "p1")))
        self.assertEqual(self.publish(d, "high")["updated"], 4)     # otra marca de agua: se cambian todas


class Medidas(Tmp):
    def write(self, known=None):
        rows = [{"path": p, "name": os.path.basename(p), "session": {"folder": self.dir, "out": ""}} for p in self.photos]
        return FD.write_files(rows, {"web": {"long_px": 200}}, lambda _r, i, _p: os.path.join(self.dir, "out", f"{i}.jpg"),
                              known or {})

    def test_lo_que_no_llego_a_apuntarse_se_reconoce(self):
        self.write()                                               # nadie lo apuntó: el programa se cerró
        p = os.path.join(self.dir, "out", "0.jpg")
        with open(p, "r+b") as f:                                  # la fecha del perfil de color, de otro día
            d = f.read()
            f.seek(d.find(b"ICC_PROFILE\0") + 14 + 24)
            f.write(b"\0\7\0\1\0\1\0\1\0\1\0\1")
        self.write()
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, "out"))), [f"{i}.jpg" for i in range(4)])
        with open(p, "wb") as f:
            f.write(b"del cliente")
        self.write()                                               # lo de otro no se toca
        self.assertIn("0-2.jpg", os.listdir(os.path.join(self.dir, "out")))
        with open(p, "rb") as f:
            self.assertEqual(f.read(), b"del cliente")


class Pasar(Tmp):
    def test_deshace_solo_lo_suyo(self):
        import celebration.final as CF
        tmp, out = os.path.join(self.dir, "Entrega" + CF.STAGE), os.path.join(self.dir, "Entrega")
        os.makedirs(tmp)
        os.makedirs(out)
        rows = []
        for i, body in enumerate((b"nueva", b"cambiada", b"sin pasar")):
            path, part = os.path.join(out, f"{i}.jpg"), os.path.join(tmp, f"{i}.jpg")
            with open(part if i == 2 else path, "wb") as f:
                f.write(body)
            st = os.stat(part if i == 2 else path)
            rows.append({"part": part, "path": path, "back": os.path.join(tmp, f"antes{i}"), "size": st.st_size,
                         "mtime": st.st_mtime})
        with open(rows[0]["back"], "wb") as f:
            f.write(b"la de antes")
        with open(rows[1]["path"], "wb") as f:
            f.write(b"la ha tocado el cliente")
        with open(os.path.join(tmp, CF.MOVES), "w", encoding="utf-8") as f:
            json.dump(rows, f)
        CF._settle(tmp, {})
        self.assertFalse(os.path.exists(tmp))
        got = {}
        for n in os.listdir(out):
            with open(os.path.join(out, n), "rb") as f:
                got[n] = f.read()
        self.assertEqual(got, {"0.jpg": b"la de antes", "1.jpg": b"la ha tocado el cliente"})


if __name__ == "__main__":
    unittest.main()
