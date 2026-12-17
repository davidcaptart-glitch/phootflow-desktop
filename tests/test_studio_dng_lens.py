"""STUDIO S4: el perfil de lente que trae el propio DNG (OpcodeList3: WarpRectilinear y FixVignetteRadial)."""
import os
import shutil
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lens as LN  # noqa: E402


def opcode_list(warp_planes=None, center=(0.5, 0.5), vig=None) -> bytes:
    ops = []
    if warp_planes:
        prm = struct.pack(">I", len(warp_planes)) + b"".join(struct.pack(">6d", *p) for p in warp_planes)
        prm += struct.pack(">2d", *center)
        ops.append(struct.pack(">IIII", 1, 0x01030000, 0, len(prm)) + prm)
    if vig:
        prm = struct.pack(">7d", *vig)
        ops.append(struct.pack(">IIII", 3, 0x01030000, 0, len(prm)) + prm)
    return struct.pack(">I", len(ops)) + b"".join(ops)


def fake_dng(path: str, ops: bytes):
    """TIFF little-endian: IFD0 con un SubIFD (tag 330) que lleva OpcodeList3 (51022), como los DNG de verdad."""
    sub_off = 8 + 2 + 12 * 2 + 4
    data_off = sub_off + 2 + 12 * 1 + 4
    ifd0 = struct.pack("<H", 2) + struct.pack("<HHII", 256, 4, 1, 64) + struct.pack("<HHII", 330, 4, 1, sub_off)
    ifd0 += struct.pack("<I", 0)
    sub = struct.pack("<H", 1) + struct.pack("<HHII", 51022, 7, len(ops), data_off) + struct.pack("<I", 0)
    with open(path, "wb") as f:
        f.write(b"II" + struct.pack("<HI", 42, 8) + ifd0 + sub + ops)


class PerfilDNG(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_leer(self):
        p = os.path.join(self.tmp, "a.dng")
        fake_dng(p, opcode_list([[1, -0.05, 0.01, 0, 0.001, 0], [1.001, -0.05, 0.01, 0, 0, 0],
                                 [0.999, -0.05, 0.01, 0, 0, 0]], (0.48, 0.52), [0.3, 0.1, 0, 0, 0, 0.5, 0.5]))
        d = LN.dng_profile(p)
        self.assertEqual(len(d["dng_warp"]), 3)
        self.assertAlmostEqual(d["dng_warp"][1][0], 1.001)
        self.assertEqual(d["dng_center"], [0.48, 0.52])
        self.assertAlmostEqual(d["dng_vig"][0], 0.3)
        data, why = LN.profile_for_photo(p)
        self.assertEqual((data["for"], data["name"]), ("a.dng", "Perfil del DNG"))
        self.assertIsNone(LN.dng_profile(os.path.join(self.tmp, "nada.dng")))
        q = os.path.join(self.tmp, "b.jpg")
        open(q, "wb").write(b"\xff\xd8\xff\xe0 no es tiff")
        self.assertIsNone(LN.dng_profile(q))

    def test_vineteo(self):
        h, w = 300, 450
        cx, cy = (w - 1) / 2, (h - 1) / 2
        m = LN._dng_m(w, h, cx, cy)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / m ** 2
        dark = (0.3 / (1 + 0.5 * r2))[..., None].repeat(3, 2).astype(np.float32)
        flat = LN.dng_vignette(dark, [0.5, 0, 0, 0, 0, 0.5, 0.5])
        self.assertLess(float(flat.std()), 1e-4)

    def test_deformar(self):
        rng = np.random.default_rng(2)
        img = rng.random((200, 300, 3)).astype(np.float32)
        same = LN.dng_warp(img, {"dng_warp": [[1, 0, 0, 0, 0, 0]], "dng_center": [0.5, 0.5]})
        self.assertLess(float(np.abs(same - img).max()), 1e-5)
        d = {"dng_warp": [[1, -0.08, 0, 0, 0, 0]], "dng_center": [0.5, 0.5]}
        out = LN.dng_warp(img, d)
        self.assertGreater(float(np.abs(out - img).mean()), 0.05)
        self.assertLess(float(np.abs(LN.dng_warp(img, d, 0) - img).max()), 1e-5)     # cantidad 0 = la foto
        s = {"lens_prof": True, "lens_prof_data": dict(d, dng_vig=[0.2, 0, 0, 0, 0, 0.5, 0.5]),
             "lens_prof_dist": 100, "lens_prof_vig": 100}
        self.assertTrue(LN.active(s))
        self.assertEqual(LN.lens_stage(img, s).shape, img.shape)


if __name__ == "__main__":
    unittest.main()
