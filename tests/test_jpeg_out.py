"""Una foto con mucho grano se exporta igual (`jpeg_out`), en Events, Studio, Flow y Graphics. Sin fotos reales."""
import io
import os
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import jpeg_out as JO  # noqa: E402

GRAIN = np.random.default_rng(1).integers(0, 256, (900, 1300, 3), np.uint8)
SOFT = np.dstack([np.tile(np.linspace(0, 255, 1300, dtype=np.uint8), (900, 1))] * 3)


class JpegOut(unittest.TestCase):
    def test_pillow_alone_fails(self):
        """Si un día Pillow lo arregla, esta prueba avisa de que `jpeg_out` ya sobra."""
        with self.assertRaises(OSError):
            Image.fromarray(GRAIN).save(io.BytesIO(), "JPEG", quality=92, subsampling=0, optimize=True)

    def test_grain_is_saved_with_the_same_pixels(self):
        ref, got = io.BytesIO(), io.BytesIO()
        got.write(b"antes")
        Image.fromarray(GRAIN).save(ref, "JPEG", quality=92, subsampling=0)
        JO.save(Image.fromarray(GRAIN), got, quality=92, subsampling=0, optimize=True, progressive=True)
        self.assertEqual(got.getvalue()[:5], b"antes")
        self.assertTrue(np.array_equal(np.asarray(Image.open(io.BytesIO(got.getvalue()[5:]))),
                                       np.asarray(Image.open(ref))))

    def test_normal_photo_does_not_change(self):
        a, b = io.BytesIO(), io.BytesIO()
        kw = dict(quality=92, subsampling=0, optimize=True)
        Image.fromarray(SOFT).save(a, "JPEG", **kw)
        JO.save(Image.fromarray(SOFT), b, **kw)
        self.assertEqual(a.getvalue(), b.getvalue())

    def test_other_errors_are_not_hidden(self):
        class Full:
            n = 0

            def save(self, *a, **k):
                self.n += 1
                raise OSError(28, "No space left on device")
        f = Full()
        with self.assertRaises(OSError):
            JO.save(f, "x.jpg", optimize=True)
        self.assertEqual(f.n, 1)

    def test_every_exporter(self):
        import color_spaces as CS
        import engine as E
        import export_formats as EF
        from protection import profiles as PP
        from protection import renditions as RN
        lin = GRAIN.astype(np.float32) / 255
        with tempfile.TemporaryDirectory() as d:
            p = [os.path.join(d, n) for n in ("events.jpg", "studio.jpg", "graphics.jpg", "src.png")]
            E._save(lin, p[0], 92)
            CS.save(lin, p[1], "srgb", 92) if hasattr(CS, "save") else CS.write(lin, p[1], "srgb", 92)
            EF.save_raster(GRAIN, p[2], quality=92)
            Image.fromarray(GRAIN).save(p[3])
            prof = dict(PP.get(PP.DEFAULT, None), quality=92, max_px=1300)
            p.append(RN.render(p[3], prof, os.path.join(d, "c"))["path"])
            for x in p:
                with Image.open(x) as im:
                    im.load()
                    self.assertEqual(im.size, (1300, 900), x)
                self.assertFalse(os.path.exists(x + ".part"))


class DeliverySaveFails(unittest.TestCase):
    def test_disco_lleno_no_deja_part(self):
        """Si no queda espacio a mitad de guardar una foto de la entrega, no queda ningún «.part» a medias en
        Editadas: la foto falla (va al informe) y la próxima exportación la vuelve a hacer."""
        import errno
        from unittest import mock
        import engine as E
        d = tempfile.mkdtemp()
        out = os.path.join(d, "Entrega", "Color", "a.jpg")

        def full(img, path, *a, **k):
            with open(path, "wb") as f:
                f.write(b"\xff\xd8\xff")
            raise OSError(errno.ENOSPC, "No queda espacio en el disco")
        with mock.patch.object(JO, "save", full):
            with self.assertRaises(OSError):
                E._save(np.zeros((8, 8, 3), np.float32), out, 90)
        self.assertEqual(os.listdir(os.path.dirname(out)), [])


if __name__ == "__main__":
    unittest.main()
