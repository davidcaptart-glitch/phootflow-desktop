"""D-452: la limpieza previa del RAW (FBDD, muy lenta) solo se hace en las fotos con mucho ruido. RAW inventados."""
import os
import tempfile
import unittest
from unittest import mock

import numpy as np
import rawpy

import engine as E
from tests import live_camera as LC


class _Spy:
    """rawpy de verdad, apuntando con qué se revela."""

    def __init__(self, seen, break_it=False):
        self.seen, self.break_it = seen, break_it

    def __getattr__(self, n):
        return getattr(rawpy, n)

    def imread(self, path):
        return _Raw(rawpy.imread(path), self)


class _Raw:
    def __init__(self, r, spy):
        self.r, self.spy = r, spy

    def __enter__(self):
        self.r.__enter__()
        return self

    def __exit__(self, *a):
        return self.r.__exit__(*a)

    def __getattr__(self, n):
        if self.spy.break_it and n == "raw_colors_visible":
            raise RuntimeError("sensor raro")
        return getattr(self.r, n)

    def postprocess(self, **k):
        self.spy.seen.append(k.get("fbdd_noise_reduction"))
        return self.r.postprocess(**k)


class RawNoise(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.path = {}
        base = LC.scene(3, 1200, 800)
        for name, amount in (("limpia", 0.0), ("ruidosa", 0.08)):
            img = np.clip(base + np.random.default_rng(1).normal(0, amount, base.shape), 0, 1) if amount else base
            cls.path[name] = os.path.join(cls.tmp.name, name + ".dng")
            with open(cls.path[name], "wb") as f:
                f.write(LC.raw(img))

    def develop(self, name, half=False, break_it=False):
        seen = []
        with mock.patch.object(E, "rawpy", _Spy(seen, break_it)):
            out = E._develop_raw(self.path[name], half, True)
        return seen[0], out

    def noise(self, name):
        with rawpy.imread(self.path[name]) as r:
            return E.raw_noise(r)

    def test_mide_mas_ruido_en_la_que_lo_tiene(self):
        self.assertLess(self.noise("limpia"), E.RAW_CLEAN_FROM)
        self.assertGreater(self.noise("ruidosa"), E.RAW_CLEAN_FROM)

    def test_solo_se_limpia_la_ruidosa(self):
        self.assertIsNone(self.develop("limpia")[0])
        self.assertEqual(self.develop("ruidosa")[0], rawpy.FBDDNoiseReductionMode.Full)

    def test_a_media_resolucion_nunca(self):
        self.assertIsNone(self.develop("ruidosa", half=True)[0])

    def test_si_no_se_puede_medir_se_limpia_como_siempre(self):
        self.assertEqual(self.develop("limpia", break_it=True)[0], rawpy.FBDDNoiseReductionMode.Full)

    def test_medir_no_cambia_el_raw(self):
        with rawpy.imread(self.path["ruidosa"]) as r:
            before = r.raw_image_visible.copy()
            E.raw_noise(r)
            self.assertTrue(np.array_equal(before, r.raw_image_visible))


if __name__ == "__main__":
    unittest.main()
