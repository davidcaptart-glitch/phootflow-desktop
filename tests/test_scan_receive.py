"""El escaneo que llega del móvil: paquete, cifrado, red de casa y guardado. Con fotos inventadas; la red es la de este mismo equipo."""
import io
import json
import os
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import tests._qt_env  # noqa: F401
import numpy as np
from PIL import Image

from scan import crypt as X
from scan import package as PK
from scan import photo as PH
from scan import receive as RX
from scan import store as ST
from scan.cameras import ScanError

OK = {"who": "Prueba", "adult": True, "agrees": True}


def jpeg(seed=0, gps=False, size=(960, 720), **kw):
    a = np.random.default_rng(seed).integers(0, 255, (size[1] // 16, size[0] // 16, 3), np.uint8)
    im, f, e = Image.fromarray(a).resize(size), io.BytesIO(), Image.Exif()
    if gps:
        e[0x0112], e[0x010F] = 6, "MarcaInventada"
        e.get_ifd(0x8769)[0xA405] = 24
        e.get_ifd(0x8825).update({1: "N", 2: (43.0, 21.0, 9.0), 3: "W", 4: (8.0, 24.0, 1.0)})
    im.save(f, "JPEG", quality=88, exif=e.tobytes() if gps else b"", **kw)
    return f.getvalue()


class Crypt(unittest.TestCase):
    def test_same_as_everyone(self):
        """El caso 16 de la especificación de GCM (AES-256): si sale, el móvil y el PC hablan lo mismo."""
        h = bytes.fromhex
        k, n = h("feffe9928665731c6d6a8f9467308308" * 2), h("cafebabefacedbaddecaf888")
        d = h("d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b39")
        c, t = X._run(k, n, d, h("feedfacedeadbeeffeedfacedeadbeefabaddad2"), None)
        self.assertEqual(t.hex(), "76fc6ece0f4e1768cddf8853bb2d551b")
        self.assertTrue(c.hex().startswith("522dc1f099567d07f47f37a32a84427d"))

    def test_a_change_is_noticed(self):
        k = X.new_key()
        for d in (b"", b"a" * 100_000):
            b = X.seal(k, d, b"uno")
            self.assertEqual(X.unseal(k, b, b"uno"), d)
            for bad in (b[:-1], bytes([b[0] ^ 1]) + b[1:], b[:-1] + bytes([b[-1] ^ 1]), b""):
                with self.assertRaises(X.CryptError):
                    X.unseal(k, bad, b"uno")
            with self.assertRaises(X.CryptError):
                X.unseal(k, b, b"dos")
            with self.assertRaises(X.CryptError):
                X.unseal(X.new_key(), b, b"uno")


class Photo(unittest.TestCase):
    def test_no_place_and_same_pixels(self):
        for more in ({}, {"progressive": True}):
            b = jpeg(1, True, **more) + b"\0\0\0\x18ftypmp42 y aqui un video con @+43.3520-008.4000"
            out, info = PH.clean(b)
            self.assertEqual((info["w"], info["h"], info["f35"]), (960, 720, 24))
            with Image.open(io.BytesIO(out)) as im:
                e = im.getexif()
                self.assertEqual((dict(e.get_ifd(0x8825)), e.get(0x0112), e.get(0x010F)), ({}, 6, None))
                with Image.open(io.BytesIO(b)) as was:
                    self.assertTrue(np.array_equal(np.asarray(im), np.asarray(was)))
            self.assertNotIn(b"ftyp", out)
            self.assertEqual(PH.clean(out)[0], out)                                          # limpiarla otra vez no la cambia

    def test_other_kinds_and_bad_ones(self):
        f = io.BytesIO()
        Image.new("RGB", (700, 700), (9, 90, 200)).save(f, "PNG")
        self.assertEqual(PH.clean(f.getvalue())[0][:2], b"\xff\xd8")
        good = jpeg(2)
        for bad, why in ((b"", "vacía"), (good[:len(good) // 2], "cortada"), (b"hola" * 50, "abrir"), (jpeg(3, size=(320, 240)), "pequeña")):
            with self.assertRaisesRegex(PH.BadPhoto, why):
                PH.clean(bad)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        p = unittest.mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(t.name, "local")})
        p.start()
        self.addCleanup(p.stop)
        self.photos = {f"fotos/{i:04d}.jpg": jpeg(i, i == 1) for i in range(1, 5)}

    def info(self, kind="object", **kw):
        return {"schema": PK.SCHEMA, "version": 1, "id": "0123456789abcdef", "kind": kind, "photos": [{"file": n, "sha256": RX.sha(b), "yaw": 12.5, "lap": 0}
                                                                                                       for n, b in self.photos.items()],
                **({"consent": OK} if kind != "object" else {}), **kw}


class Package(Base):
    def path(self, *a, **kw):
        p = os.path.join(self.dir, "x.pfscan")
        PK.write(p, *a, **kw)
        return p

    def test_whole_and_partial(self):
        a = PK.read(self.path(self.info(), self.photos))
        self.assertEqual((len(a.photos), a.bad, a.text()), (4, [], "Han llegado las 4 fotos."))
        self.assertEqual((a.info["photos"][0]["yaw"], a.info["id"]), (12.5, "0123456789abcdef"))
        half = dict(self.photos, **{"fotos/0002.jpg": b"", "fotos/0003.jpg": self.photos["fotos/0003.jpg"][:5000]})
        del half["fotos/0004.jpg"]
        a = PK.read(self.path(self.info(), half))
        self.assertEqual(sorted(a.photos), ["fotos/0001.jpg"])
        self.assertEqual(a.text(), "Han llegado 1 de 4 fotos. Faltan: 0002.jpg (está vacía), 0003.jpg (ha llegado cambiada o cortada), 0004.jpg (no ha llegado).")

    def test_a_person_needs_permission_and_a_key(self):
        k = X.new_key()
        p = self.path(self.info("face"), self.photos, k, "pareja")
        with open(p, "rb") as f:
            raw = f.read()
        self.assertNotIn(b"consent", raw)
        self.assertNotIn(b"face", raw)
        self.assertEqual(len(PK.read(p, {"pareja": k}.get).photos), 4)
        for key in (None, lambda _p: None):
            with self.assertRaisesRegex(ScanError, "otro PC"):
                PK.read(p, key)
        with self.assertRaisesRegex(ScanError, "dañad"):
            PK.read(p, lambda _p: X.new_key())
        with self.assertRaisesRegex(ScanError, "cifrados"):
            PK.read(self.path(self.info("face"), self.photos))
        with self.assertRaisesRegex(ScanError, "permiso"):
            PK.read(self.path(self.info("face", consent={"adult": True}), self.photos, k, "p"), lambda _p: k)

    def test_not_a_scan(self):
        p = os.path.join(self.dir, "y.pfscan")
        for d in (b"nada", None):
            with open(p, "wb") as f:
                f.write(d or b"")
            if d is None:
                with zipfile.ZipFile(p, "w") as z:
                    z.writestr("otra.txt", "x")
            with self.assertRaises(ScanError):
                PK.read(p)
        for change in ({"schema": "otro"}, {"version": 9}, {"kind": "casa"}, {"photos": []}, {"photos": [{"file": "../../a.jpg", "sha256": "0" * 64}]},
                       {"photos": [{"file": "fotos/0001.jpg", "sha256": "no"}]}, {"photos": self.info()["photos"] * 2}):
            with self.subTest(change), self.assertRaises(ScanError):
                PK.clean_info({**self.info(), **change})


class Keep(Base):
    def setUp(self):
        super().setUp()
        self.s = ST.Store(self.dir)

    def files(self):
        return [os.path.join(b, f) for b, _d, fs in os.walk(self.dir) for f in fs]

    def test_object(self):
        sid = self.s.create("object", "Taza")
        self.assertEqual(len(self.s.add(sid, self.photos, self.info()["photos"])), 4)
        self.assertEqual(self.s.add(sid, self.photos), [])                                   # no se repiten
        self.assertEqual(self.s.load(sid)["photos"][0]["yaw"], 12.5)
        with self.s.bench(sid) as (ph, work):
            self.assertEqual((len(ph), all(os.path.isfile(p) for p in ph)), (4, True))
            with open(os.path.join(work, "estado.json"), "w") as f:
                f.write("{}")
        self.assertTrue(self.s.has(sid, "trabajo/estado.json"))
        self.s.delete(sid)
        self.assertEqual((self.s.listing(), self.files()), ([], []))

    def test_a_person_is_never_in_clear(self):
        for bad in (None, {"adult": True}, {"agrees": True}, {"adult": "si", "agrees": "si"}):
            with self.assertRaisesRegex(ScanError, "adultas"):
                self.s.create("face", permission=bad)
        self.assertEqual(self.files(), [])
        sid = self.s.create("forearm", "Brazo de Ana", OK)
        self.s.add(sid, self.photos)
        with self.assertRaises(RuntimeError), self.s.bench(sid) as (ph, work):               # aunque falle a mitad
            self.assertTrue(all(Path(p).read_bytes()[:2] == b"\xff\xd8" for p in ph))
            with open(os.path.join(work, "colmap.db"), "wb") as f:
                f.write(b"secreto en claro")
            raise RuntimeError
        self.assertFalse(os.path.exists(os.path.join(ST.bench_root(), sid)))
        for p in self.files():
            with open(p, "rb") as f:
                b = f.read()
            self.assertFalse(b.startswith(b"\xff\xd8") or b"Ana" in b or b"secreto" in b or b"forearm" in b, p)
        again = ST.Store(self.dir)                                                           # otro arranque: la clave la abre Windows
        self.assertEqual(again.load(sid)["name"], "Brazo de Ana")
        with again.bench(sid) as (_ph, work), open(os.path.join(work, "colmap.db"), "rb") as f:
            self.assertEqual(f.read(), b"secreto en claro")
        again.put(sid, "modelo.glb", b"glTF")
        with self.assertRaisesRegex(ScanError, "privado"):
            again.export(sid, os.path.join(self.dir, "fuera.glb"))
        again.delete(sid)
        self.assertEqual(self.files(), [])
        with self.assertRaises(ScanError):
            again.load(sid)

    def test_without_its_key_it_says_so(self):
        sid = self.s.create("face", permission=OK)
        os.remove(os.path.join(self.dir, "escaneos", "privado", sid, "clave.bin"))
        row = ST.Store(self.dir).listing()[0]
        self.assertIn("solo se abre", row["error"])

    def test_pairs_expire(self):
        k = X.new_key()
        p = ST.Pairs(self.dir)
        p.keep("uno", k)
        self.assertEqual((ST.Pairs(self.dir).key("uno"), p.key("dos")), (k, None))
        self.assertNotIn(k.hex().encode(), Path(self.dir, "escaneos", "parejas.bin").read_bytes())
        with unittest.mock.patch.object(ST.time, "time", return_value=ST.time.time() + 8 * 86400):
            self.assertIsNone(p.key("uno"))

    def test_sweep_after_a_power_cut(self):
        d = os.path.join(ST.bench_root(), "f" * 32)
        os.makedirs(d)
        open(os.path.join(d, "cara.jpg"), "w").close()
        self.assertEqual((ST.sweep(), os.path.exists(d)), (1, False))

    def test_names_stay_inside(self):
        sid = self.s.create("object")
        for bad in ("../x", "/x", "C:/x", "fotos/../../x", "a\\b", ""):
            with self.assertRaises(ScanError):
                self.s.put(sid, bad, b"x")
        with self.assertRaises(ScanError):
            self.s.folder("../..")


class Network(Base):
    def setUp(self):
        super().setUp()
        self.told = []
        self.r = RX.Receiver(lambda k, d: self.told.append((k, d["have"], d["of"])), ("object", "face"), "127.0.0.1")
        self.r.start()
        self.addCleanup(self.r.stop)
        self.base = self.r.url.split("#")[0]

    def call(self, name, body=None, sealed=False, base=""):
        q = urllib.request.Request((base or self.base) + name, body, {"X-Sealed": "1"} if sealed else {}, method="GET" if body is None else "PUT")
        try:
            with urllib.request.urlopen(q, timeout=20) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_open_page_resumes(self):
        code, page = self.call("")
        self.assertEqual((code, b"Enviar al PC" in page), (200, True))
        code, b = self.call("/lista", json.dumps(self.info()).encode())
        self.assertEqual((code, len(json.loads(b)["missing"])), (200, 4))
        n = list(self.photos)
        self.assertEqual(self.call("/" + n[0], self.photos[n[0]])[0], 200)
        self.assertEqual(self.call("/" + n[1], self.photos[n[1]][:900])[0], 422)
        self.assertEqual(self.call("/fotos/0099.jpg", b"x")[0], 422)
        d = json.loads(self.call("/fin", b"")[1])
        self.assertEqual((d["have"], d["of"], self.r.done), (1, 4, False))
        self.assertIn("0002.jpg (ha llegado cambiada o cortada)", d["text"])
        self.assertEqual(json.loads(self.call("/lista", json.dumps(self.info()).encode())[1])["missing"], n[1:])      # solo lo que falta
        ts = [threading.Thread(target=self.call, args=("/" + k, self.photos[k])) for k in n[1:]]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(json.loads(self.call("/fin", b"")[1])["missing"], [])
        self.assertEqual((self.told[-1], self.r.arrival().text()), (("done", 4, 4), "Han llegado las 4 fotos."))
        self.assertNotIn(b"Marca", self.r.arrival().photos[n[0]])
        self.assertEqual(self.call("/lista", json.dumps(self.info()).encode())[0], 422)      # el código ya está usado

    def test_a_person_only_sealed(self):
        d = json.dumps(self.info("face")).encode()
        self.assertEqual(self.call("/lista", d)[0], 422)
        self.assertIsNone(self.r.arrival())
        self.assertEqual(self.call("/lista", X.seal(self.r.key, d, b"scan.json"), True)[0], 200)
        n = "fotos/0001.jpg"
        self.assertEqual(self.call("/" + n, self.photos[n])[0], 422)                         # en claro no
        self.assertEqual(self.call("/" + n, X.seal(self.r.key, self.photos[n], b"fotos/0002.jpg"))[0], 422)
        self.assertEqual(self.call("/" + n, X.seal(self.r.key, self.photos[n], n.encode()))[0], 200)
        self.assertNotIn(self.r.url.split("k=")[1].split("&")[0], self.base)

    def test_strangers(self):
        root = f"http://127.0.0.1:{self.r.port}/"
        for _ in range(RX.STRIKES):
            self.assertEqual(self.call("", base=root + "otro")[0], 404)
        self.assertEqual(self.call("")[0], 404)                                              # cerrado para todos
        self.assertIsNone(self.r.arrival())

    def test_expires_and_only_at_home(self):
        self.r.until = 0
        self.assertEqual(self.call("")[0], 410)
        for ip, ok in (("192.168.1.20", True), ("10.0.0.3", True), ("172.20.1.1", True), ("172.40.1.1", False), ("8.8.8.8", False), ("", False)):
            self.assertEqual(RX.is_home(ip), ok, ip)
        with self.assertRaisesRegex(ScanError, "red de casa"):
            RX.Receiver(address="8.8.8.8").start()

    def test_qr_reads_back(self):
        import cv2
        # el detector clásico de OpenCV no encuentra ~4 % de QR válidos a este tamaño de módulo (con 4 o 12 px sí lo
        # lee); el de ArUco lee 1000 de 1000: así se comprueba el QR y no el lector
        self.assertEqual(cv2.QRCodeDetectorAruco().detectAndDecode(self.r.qr())[0], self.r.url)


if __name__ == "__main__":
    unittest.main()
