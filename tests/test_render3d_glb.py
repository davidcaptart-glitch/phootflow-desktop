"""render3d.glb: el único motor GLB. Contenedor, accesores y archivos dañados o con mala intención."""
import json
import os
import random
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from render3d import glb as G  # noqa: E402
from render3d import loaders as RL  # noqa: E402


def pack(gl: dict, binary: bytes = b"", total=None) -> bytes:
    js = json.dumps(gl).encode()
    js += b" " * (-len(js) % 4)
    return (struct.pack("<III", G.MAGIC, 2, total or 28 + len(js) + len(binary)) + struct.pack("<II", len(js), G.CHUNK_JSON)
            + js + struct.pack("<II", len(binary), G.CHUNK_BIN) + binary)


class Motor(unittest.TestCase):
    def test_writer_and_reader(self):
        w = G.Writer(meshes=[])
        a = w.accessor(np.eye(3, dtype=np.float32), "VEC3", G.ARRAY_BUFFER, minmax=True)
        b = w.indices([[0, 1, 2]], 3)
        im = w.image(b"abcde", "image/png", "x.png")
        c = w.indices([[0, 1, 70000]], 70001)
        gl, binary = G.read(w.bytes())
        np.testing.assert_array_equal(G.accessor_array(gl, binary, a), np.eye(3))
        self.assertEqual(G.accessor_array(gl, binary, b).dtype, np.uint16)
        self.assertEqual(list(G.accessor_array(gl, binary, c)), [0, 1, 70000])
        self.assertEqual(G.view_bytes(gl, binary, gl["images"][im]["bufferView"]), b"abcde")
        self.assertTrue(all(v["byteOffset"] % 4 == 0 for v in gl["bufferViews"]))
        self.assertEqual(gl["accessors"][a]["max"], [1, 1, 1])

    def test_stride_and_normalized(self):
        raw = b"".join(struct.pack("<fffBBBB", i, 0, 0, 255, 0, 128, 255) for i in range(3))
        gl = {"bufferViews": [{"buffer": 0, "byteLength": len(raw), "byteStride": 16}],
              "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
                            {"bufferView": 0, "byteOffset": 12, "componentType": 5121, "count": 3, "type": "VEC4",
                             "normalized": True}]}
        gl, binary = G.read(pack(gl, raw))
        self.assertEqual(list(G.accessor_array(gl, binary, 0)[:, 0]), [0, 1, 2])
        np.testing.assert_allclose(G.accessor_array(gl, binary, 1)[2], [1, 0, 128 / 255, 1], atol=1e-6)

    def test_lies_are_rejected(self):
        view = [{"buffer": 0, "byteLength": 12}]
        for gl in ({"bufferViews": view, "accessors": [{"bufferView": 0, "componentType": 5126, "count": 9, "type": "VEC3"}]},
                   {"accessors": [{"componentType": 5126, "count": 10 ** 12, "type": "MAT4"}]},
                   {"bufferViews": view, "accessors": [{"bufferView": -1, "componentType": 5126, "count": 1, "type": "VEC3"}]},
                   {"bufferViews": view, "buffers": [{"uri": "C:/secreto.bin", "byteLength": 12}],
                    "accessors": [{"bufferView": 0, "componentType": 5126, "count": 1, "type": "VEC3"}]}):
            g, binary = G.read(pack(gl, b"\0" * 12), strict=False)
            with self.assertRaises(G.GlbError):
                G.accessor_array(g, binary, 0)

    def test_strict_and_tolerant(self):
        data = pack({"asset": {"version": "2.0"}}, b"\0" * 4)
        with self.assertRaises(G.GlbError):
            G.read(data + b"\0" * 3)
        self.assertEqual(G.read(data + b"\0" * 3, strict=False)[0]["asset"]["version"], "2.0")

    def test_damaged_files_only_give_a_clean_error(self):
        rnd = random.Random(7)
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.glb")
            RL.write_glb(p, {"a": {"pos": np.random.default_rng(1).random((30, 3)), "tri": np.arange(30).reshape(-1, 3)}})
            with open(p, "rb") as f:
                good = f.read()
            for _ in range(400):
                bad = bytearray(good)
                for _ in range(rnd.randint(1, 6)):
                    bad[rnd.randrange(12, len(bad))] = rnd.randrange(256)
                try:
                    RL.parse_glb(bytes(bad[:rnd.randrange(len(bad))] if rnd.random() < .3 else bad))
                except ValueError:
                    pass

    def test_write_is_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            G.write(os.path.join(tmp, "a.glb"), b"123")
            self.assertEqual(os.listdir(tmp), ["a.glb"])

    def test_colors(self):
        self.assertEqual(G.hexcolor(G.rgba("#B71F2A")), "#B71F2A")
        self.assertEqual(G.rgba("nada"), [1, 1, 1, 1])


if __name__ == "__main__":
    unittest.main()
