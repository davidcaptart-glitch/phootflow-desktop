"""EVENTS: la carpeta de las fotos desaparece a mitad de exportar (disco externo desconectado, tarjeta sacada).

La exportación se para sin volver a crear nada, ninguna foto queda marcada como fallida y, cuando la carpeta
vuelve, sigue con las que faltan. `exportadas.txt` nunca repite nombres."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine as E  # noqa: E402


class FolderGoneTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.src = os.path.join(self.root, "Boda")
        os.makedirs(self.src)
        for i in range(6):
            Image.fromarray(np.full((20, 30, 3), 30 * i, np.uint8)).save(os.path.join(self.src, f"F{i}.jpg"))
        self.out = os.path.join(self.src, "Editadas")
        self.st = E.Settings()
        self.st.workers = 1
        self.photos = E.list_photos(self.src)

    def fake_export(self, unplug_at=None):
        calls = []

        def export(ph, st, out, version=""):
            calls.append(ph.name)
            if unplug_at is not None and len(calls) == unplug_at:
                os.rename(self.src, self.src + " (desconectado)")
            path = os.path.join(out, "Entrega", "Color", ph.name + ".jpg")
            E._save(np.zeros((4, 4, 3), np.float32), path, 80)
            return [path]
        return export, calls

    def test_se_para_sin_crear_nada_y_sigue_al_volver(self):
        export, calls = self.fake_export(unplug_at=3)
        with mock.patch.object(E, "export", export):
            with self.assertRaises(E.FolderGone) as cm:
                E.export_many(self.photos, self.st, self.out)
        self.assertEqual(os.path.normcase(cm.exception.path), os.path.normcase(self.src))
        self.assertFalse(os.path.exists(self.src), "la exportación volvió a crear la carpeta quitada")
        self.assertEqual(len(calls), 3)                       # tras desconectarse, ninguna foto más
        self.assertFalse(any(p.error for p in self.photos))   # no son fotos fallidas
        os.rename(self.src + " (desconectado)", self.src)     # vuelve el disco
        export, calls = self.fake_export()
        with mock.patch.object(E, "export", export):
            E.export_many(self.photos, self.st, self.out)
        self.assertEqual(calls, ["F2", "F3", "F4", "F5"])     # sigue con las que faltaban (F2 no llegó a guardarse)
        self.assertEqual(len(os.listdir(os.path.join(self.out, "Entrega", "Color"))), 6)

    def test_exportadas_sin_repetidos(self):
        self.st.resume = False                                # se vuelve a exportar todo: no se repite nada
        export, _ = self.fake_export()
        with mock.patch.object(E, "export", export):
            E.export_many(self.photos, self.st, self.out)
            E.export_many(self.photos, self.st, self.out)
        with open(os.path.join(self.out, ".phootflow", "exportadas.txt"), encoding="utf-8") as f:
            lines = f.read().split()
        self.assertEqual(sorted(lines), sorted(set(lines)))
        self.assertEqual(len(lines), 6)


if __name__ == "__main__":
    unittest.main()
