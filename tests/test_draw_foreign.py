"""Pinceles de otros programas (draw.foreign, fase 3c): .abr de Photoshop, Procreate y GIMP, con archivos sintéticos
escritos aquí con la estructura de cada formato (no se distribuyen pinceles de nadie)."""
import io
import os
import plistlib
import struct
import tempfile
import unittest
import zipfile

import cv2
import numpy as np

from draw import foreign as FG
from draw.library import Library
from draw.paint import make_stroke
from draw.raster import TileSurface
from draw import input as DI


def disc(n=32):
    a = np.zeros((n, n), np.uint8)
    cv2.circle(a, (n // 2, n // 2), n // 3, 255, -1)
    return a


def packbits_rows(img):
    """PackBits como lo escribe Photoshop (literales y repeticiones)."""
    rows = []
    for row in img:
        out, i, b = bytearray(), 0, bytes(row)
        while i < len(b):
            j = i
            while j < len(b) and j - i < 128 and b[j] == b[i]:
                j += 1
            if j - i >= 2:
                out += bytes([257 - (j - i)]) + bytes([b[i]])
                i = j
            else:
                k = i
                while k < len(b) and k - i < 128 and not (k + 1 < len(b) and b[k] == b[k + 1]):
                    k += 1
                k = max(k, i + 1)
                out += bytes([k - i - 1]) + b[i:k]
                i = k
        rows.append(bytes(out))
    return struct.pack(">" + "H" * len(rows), *[len(r) for r in rows]) + b"".join(rows)


def abr_v6(imgs, sub=1, names=None, rle=True):
    samp = b""
    for img in imgs:
        h, w = img.shape
        body = b"\x24" + b"0" * 36 + (b"\0" * 10 if sub == 1 else b"\0" * 264)
        body += struct.pack(">iiiihB", 0, 0, h, w, 8, 1 if rle else 0)
        body += packbits_rows(img) if rle else img.tobytes()
        samp += struct.pack(">I", len(body)) + body + b"\0" * (-len(body) % 4)
    data = struct.pack(">hh", 10, sub) + b"8BIMsamp" + struct.pack(">I", len(samp)) + samp
    if names:
        desc = b"".join(b"Nm  TEXT" + struct.pack(">I", len(n) + 1) + (n + "\0").encode("utf-16-be") for n in names)
        data += b"8BIMdesc" + struct.pack(">I", len(desc)) + desc
    return data


def abr_v2(img, name="Mi punta"):
    h, w = img.shape
    t = name.encode("utf-16-be") + b"\0\0"
    body = struct.pack(">ih", 0, 30) + struct.pack(">i", len(t) // 2) + t + b"\x01" + struct.pack(">hhhh", 0, 0, h, w)
    body += struct.pack(">iiiihB", 0, 0, h, w, 8, 0) + img.tobytes()
    comp = struct.pack(">ihhhhh", 0, 10, 24, 50, 30, 80)
    return (struct.pack(">hh", 2, 2) + struct.pack(">hi", 2, len(body)) + body
            + struct.pack(">hi", 1, len(comp)) + comp)


def gbr(img, name="Punta GIMP", spacing=40, rgba=False):
    h, w = img.shape[:2]
    nm = name.encode() + b"\0"
    head = struct.pack(">IIIII", 28 + len(nm), 2, w, h, 4 if rgba else 1) + b"GIMP" + struct.pack(">I", spacing) + nm
    return head + img.tobytes()


def procreate(shape, grain=None, name="Pincel Procreate", folder="ABC-1"):
    arch = plistlib.dumps({"$archiver": "NSKeyedArchiver", "$objects": ["$null", {"name": plistlib.UID(2)}, name],
                           "$top": {"root": plistlib.UID(1)}}, fmt=plistlib.FMT_BINARY)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{folder}/Shape.png", cv2.imencode(".png", shape)[1].tobytes())
        if grain is not None:
            z.writestr(f"{folder}/Grain.png", cv2.imencode(".png", grain)[1].tobytes())
        z.writestr(f"{folder}/Brush.archive", arch)
    return buf.getvalue()


class ForeignTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def write(self, name, data):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return p

    def tip(self, f):
        return cv2.imdecode(np.frombuffer(f.tip_png, np.uint8), cv2.IMREAD_UNCHANGED)

    def test_abr_v6_rle_and_raw(self):
        a, b = disc(32), disc(20)
        for sub in (1, 2):
            got = FG.read(self.write(f"s{sub}.abr", abr_v6([a, b], sub, names=["Uno", "Dos"])))
            self.assertEqual([f.name for f in got], ["Uno", "Dos"])
            self.assertTrue(np.array_equal(self.tip(got[0]), a))
            self.assertEqual(got[1].brush["size"], 20)
        got = FG.read(self.write("raw.abr", abr_v6([a], rle=False)))
        self.assertEqual(got[0].name, "raw 1")       # sin nombres en desc: el del archivo
        self.assertTrue(np.array_equal(self.tip(got[0]), a))

    def test_abr_v2(self):
        got = FG.read(self.write("v2.abr", abr_v2(disc(24))))
        self.assertEqual(got[0].name, "Mi punta")
        self.assertAlmostEqual(got[0].brush["spacing"], 0.3)
        comp = got[1].brush
        self.assertEqual((comp["size"], comp["tip"]["kind"]), (24.0, "round"))
        self.assertAlmostEqual(comp["tip"]["ratio"], 0.5)
        self.assertAlmostEqual(comp["tip"]["hardness"], 0.8)

    def test_gimp(self):
        g = FG.read(self.write("p.gbr", gbr(disc(16))))[0]
        self.assertEqual((g.name, g.brush["spacing"]), ("Punta GIMP", 0.4))
        rgba = np.zeros((16, 16, 4), np.uint8)
        rgba[..., 3] = disc(16)
        g = FG.read(self.write("c.gbr", gbr(rgba, rgba=True)))[0]
        self.assertEqual(self.tip(g)[..., 3].max(), 255)
        gih = b"Animado\n2 ncells:2 cellwidth:16\n" + gbr(disc(16)) + gbr(disc(16))
        self.assertEqual(FG.read(self.write("a.gih", gih))[0].name, "Animado")
        vbr = b"GIMP-VBR\n1.0\nRedondo\n20.0\n15.0\n0.5\n2.0\n30.0\n"
        v = FG.read(self.write("r.vbr", vbr))[0].brush
        self.assertEqual((v["size"], v["spacing"], v["tip"]["ratio"], v["tip"]["angle"]), (30.0, 0.2, 0.5, 30.0))

    def test_procreate(self):
        grain = (np.random.default_rng(1).random((64, 64)) * 255).astype(np.uint8)
        got = FG.read(self.write("p.brush", procreate(disc(64), grain)))
        self.assertEqual(got[0].name, "Pincel Procreate")
        self.assertIsNotNone(got[0].grain_png)

    def test_damaged(self):
        for name, data in (("x.abr", b"\x00\x06\x00\x01garbage"), ("x.abr", b"\x00\x63"), ("x.gbr", b"123"),
                           ("x.brushset", b"no zip"), ("x.vbr", b"hola")):
            with self.assertRaises(ValueError):
                FG.read(self.write(name, data))

    def test_library_import_and_paint(self):
        lib = Library(tempfile.mkdtemp())
        got = lib.import_file(self.write("set.abr", abr_v6([disc(40)], names=["Nube"])))
        got += lib.import_file(self.write("p.brush", procreate(disc(64), np.full((32, 32), 128, np.uint8))))
        got += lib.import_file(self.write("r.vbr", b"GIMP-VBR\n1.0\nRedondo\n20\n10\n0.9\n1\n0\n"))
        self.assertEqual(len(got), 3)
        for b in got:
            self.assertEqual(b["origin"], "importado")
            self.assertIn(b["id"], lib.user)
        self.assertTrue(os.path.isfile(got[0]["tip"]["src"]))
        self.assertTrue(os.path.isfile(got[1]["grain"]["src"]))
        again = lib.import_file(self.write("set.abr", abr_v6([disc(40)], names=["Nube"])))
        self.assertNotEqual(again[0]["id"], got[0]["id"])           # nunca pisa
        s = TileSurface()
        for b in got:
            st = make_stroke(s, lib.get(b["id"]), "#224488")
            st.add([DI.Sample(10 + i * 4, 50, 1.0) for i in range(40)])
            st.end()
        self.assertTrue(s.read(0, 0, 200, 100)[..., 3].any())
        with self.assertRaises(ValueError):
            lib.import_file(self.write("roto.pfbrush", b"no zip"))


if __name__ == "__main__":
    unittest.main()
