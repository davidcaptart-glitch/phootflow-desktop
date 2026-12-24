"""Sesiones de 10.000 fotos: lo que recorre la carpeta sin un stat por foto sigue diciendo lo mismo."""
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine as E  # noqa: E402


class FolderScan(unittest.TestCase):
    def test_list_photos_skips_folders_with_photo_names(self):
        d = tempfile.mkdtemp()
        for n in ("B.jpg", "A.JPG", "notas.txt"):
            open(os.path.join(d, n), "wb").close()
        os.mkdir(os.path.join(d, "C.jpg"))          # una carpeta que se llama como una foto no es una foto
        self.assertEqual([os.path.basename(p.path) for p in E.list_photos(d)], ["A.JPG", "B.jpg"])

    def test_archived_missing(self):
        d = tempfile.mkdtemp()
        out = os.path.join(d, "Editadas")
        os.makedirs(os.path.join(d, "Descartadas"))
        os.makedirs(out)
        open(os.path.join(d, "a.jpg"), "wb").close()
        open(os.path.join(d, "Descartadas", "b.jpg"), "wb").close()
        with zipfile.ZipFile(E.originals_zip(out, d), "w") as z:
            for n in ("A.JPG", "b.jpg", "c.jpg"):   # en Windows el nombre no distingue mayúsculas
                z.writestr(n, b"x")
        self.assertEqual(E.archived_missing(d, out), ["c.jpg"])


if __name__ == "__main__":
    unittest.main()
