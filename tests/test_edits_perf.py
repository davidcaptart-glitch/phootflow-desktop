"""D9: muchas capas de imagen en Edits sin volver a leer ni escalar lo que no cambia, y bordes limpios."""
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import edits_engine as EE  # noqa: E402


def _jpg(folder, i, size=(900, 600)):
    img = np.zeros((size[1], size[0], 3), np.uint8)
    img[:] = (i * 9 % 255, 120, 200)
    cv2.circle(img, (size[0] // 2, size[1] // 2), 150, (255, 255, 255), -1)
    p = os.path.join(folder, f"c{i}.jpg")
    cv2.imwrite(p, img)
    return p


def _doc(paths):
    doc = EE.new_doc()
    for i, p in enumerate(paths):
        lay = EE.new_layer("image")
        lay.update(id=f"i{i}", path=p, width=20.0, x=0.1 + 0.02 * i, y=0.5)
        doc["layers"].append(lay)
    return EE.normalize(doc)


class ManyImageLayers(unittest.TestCase):
    def setUp(self):
        EE._CUT_CACHE.clear()
        EE._PATCH_CACHE.clear()

    def test_more_layers_than_the_old_cache_are_not_reread(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _doc([_jpg(tmp, i) for i in range(20)])
            base = np.full((400, 600, 3), 0.5, np.float32)
            comp = EE.Compositor()
            first, _ = comp.render(base, doc, [0, 0, 1, 1], "t")
            reads = []
            orig = EE._read_jpeg
            EE._read_jpeg = lambda p: reads.append(p) or orig(p)
            try:
                doc["layers"][0]["x"] = 0.3          # la de abajo: se recompone todo
                comp.render(base, doc, [0, 0, 1, 1], "t")
            finally:
                EE._read_jpeg = orig
            self.assertEqual(reads, [], "ninguna imagen se vuelve a leer")
            again, _ = EE.Compositor().render(base, _doc([lay["path"] for lay in doc["layers"]]), [0, 0, 1, 1], "t")
            self.assertTrue(np.allclose(first, again, atol=1e-6), "misma imagen con la caché llena")

    def test_export_keeps_no_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _doc([_jpg(tmp, i) for i in range(3)])
            c = EE.Compositor(limit=0)
            c.render(np.full((200, 300, 3), 0.5, np.float32), doc, [0, 0, 1, 1], "t")
            self.assertEqual(c.stack, [])

    def test_transparent_png_has_clean_edges_and_turns_like_pil(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            rgba = np.zeros((400, 400, 4), np.uint8)
            rgba[..., :3] = (0, 255, 0)              # verde debajo de lo transparente: no debe manchar
            cv2.circle(rgba, (200, 200), 120, (255, 255, 255, 255), -1)
            p = os.path.join(tmp, "logo.png")
            Image.fromarray(rgba, "RGBA").save(p)
            lay = EE.new_layer("image")
            lay.update(path=p, width=20.0, x=0.5, y=0.5)
            patch = EE.image_patch((300, 500), lay)[0]
            edge = patch[(patch[..., 3] > 0.05) & (patch[..., 3] < 0.95)]
            self.assertGreater(len(edge), 0)
            self.assertLess(float(np.abs(edge[:, 1] - edge[:, 0]).max()), 0.05, "sin halo verde en el borde")
            lay["angle"] = 30
            rot = EE.image_patch((300, 500), lay)[0]
            pil = Image.fromarray(rgba, "RGBA").resize((100, 100)).rotate(30, expand=True)
            self.assertLessEqual(abs(rot.shape[1] - pil.width), 1)
            self.assertLessEqual(abs(rot.shape[0] - pil.height), 1)

    def test_cache_is_bounded_by_memory(self):
        old = EE.CUT_CACHE_MB
        EE.CUT_CACHE_MB = 2                          # ~2 imágenes de 900×600
        try:
            with tempfile.TemporaryDirectory() as tmp:
                for i in range(6):
                    EE._cutout_arr(_jpg(tmp, i), "none", 12)
                total = sum(v.nbytes for v in EE._CUT_CACHE.values())
                self.assertLessEqual(total, 2 * 2**20 + 900 * 600 * 4)
                self.assertGreaterEqual(len(EE._CUT_CACHE), 1)
        finally:
            EE.CUT_CACHE_MB = old


if __name__ == "__main__":
    unittest.main()
