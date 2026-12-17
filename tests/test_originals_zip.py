"""«Originales.zip»: RAW y JPG sin comprimir, XMP con deflate; los ZIP antiguos (todo deflate) siguen valiendo para
recuperar la sesión, quitar los RAW a la Papelera (tamaño + CRC) y pasar su contenido al ZIP nuevo."""
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine as E  # noqa: E402


class OriginalsZip(unittest.TestCase):
    def setUp(self):
        self.d = os.path.join(tempfile.mkdtemp(), "Boda")
        self.out = os.path.join(self.d, "Editadas")
        os.makedirs(self.out)
        self.ps = []
        for n, keep in (("a", True), ("b", True), ("x", False)):
            p = os.path.join(self.d, n + ".ARW")
            with open(p, "wb") as f:
                f.write(os.urandom(3000) + b"\0" * 3000)  # algo que deflate sí comprimiría
            ph = E.Photo(path=p, name=n, keep=keep)
            if n == "a":  # su JPG gemelo
                j = os.path.join(self.d, "a.JPG")
                with open(j, "wb") as f:
                    f.write(b"\xff\xd8" + b"\0" * 2000)
                ph.extras = [j]
            self.ps.append(ph)
        with open(os.path.join(self.d, "a.xmp"), "w") as f:
            f.write("<x:xmpmeta>" + " " * 500 + "</x:xmpmeta>")

    def tearDown(self):
        shutil.rmtree(os.path.dirname(self.d), ignore_errors=True)

    def kinds(self, zp):
        with zipfile.ZipFile(zp) as z:
            return {i.filename: i.compress_type for i in z.infolist()}

    def test_mixed_compression(self):
        self.assertEqual(E.zip_compression("x.NEF"), zipfile.ZIP_STORED)
        self.assertEqual(E.zip_compression("x.jpeg"), zipfile.ZIP_STORED)
        self.assertEqual(E.zip_compression("x.xmp"), zipfile.ZIP_DEFLATED)
        self.assertEqual(E.zip_compression("x.json"), zipfile.ZIP_DEFLATED)
        zp = E.archive_originals(self.ps, self.out, src_dir=self.d)
        self.assertEqual(self.kinds(zp), {"a.ARW": zipfile.ZIP_STORED, "a.JPG": zipfile.ZIP_STORED,
                                          "a.xmp": zipfile.ZIP_DEFLATED, "b.ARW": zipfile.ZIP_STORED})
        # quitar los RAW tras el ZIP: tamaño + CRC cuadran también sin comprimir
        got = []
        sent, left = E.trash_archived_originals(self.ps, zp, trash=got.extend)
        self.assertEqual((sent, left), (4, 0))
        # recuperar la sesión desde el ZIP mezclado, con su fecha
        mt = os.stat(self.ps[0].path).st_mtime_ns
        with open(self.ps[0].path, "rb") as f:
            data = f.read()
        for p in got:
            os.remove(p)
        self.assertEqual(E.restore_originals(self.d, self.out), 4)
        with open(self.ps[0].path, "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(os.stat(self.ps[0].path).st_mtime_ns, mt)

    def test_old_deflate_zip_still_works(self):
        # un ZIP de antes: todo en deflate, dentro de «Editadas», con un RAW que ya no está en la carpeta
        old = os.path.join(self.out, E.ZIP_NAME)
        with zipfile.ZipFile(old, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(self.ps[0].path, "a.ARW")
            z.writestr("antiguo.ARW", b"1" * 500)
            z.writestr("antiguo.xmp", "<x/>" * 50)
        got = []
        self.assertEqual(E.trash_archived_originals([self.ps[0]], old, trash=got.extend), (1, 2))  # a.ARW sí
        self.assertEqual(E.restore_originals(self.d, self.out), 2)  # lo que falta: antiguo.ARW y .xmp
        with open(os.path.join(self.d, "antiguo.ARW"), "rb") as f:
            self.assertEqual(f.read(), b"1" * 500)
        os.remove(os.path.join(self.d, "antiguo.ARW"))
        os.remove(os.path.join(self.d, "antiguo.xmp"))
        time.sleep(0.01)
        zp = E.archive_originals(self.ps, self.out, src_dir=self.d)  # el nuevo, junto a «Editadas»
        self.assertFalse(os.path.exists(old))
        k = self.kinds(zp)
        self.assertEqual(k["antiguo.ARW"], zipfile.ZIP_STORED)   # lo traído del ZIP antiguo, con la de ahora
        self.assertEqual(k["antiguo.xmp"], zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(zp) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read("antiguo.ARW"), b"1" * 500)


if __name__ == "__main__":
    unittest.main()
