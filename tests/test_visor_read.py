"""PhootFlow Visor, leer: cada formato, nada escrito al lado, y los archivos rotos o con mala idea. Sin ventana."""
import tests._qt_env  # noqa: F401
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile

import numpy as np
from PIL import Image

import tests.visor_files as VF
from visor import client as VC
from visor import files as F
from visor import read as R

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def state(d):
    """Todo lo que hay en una carpeta, con su contenido y su fecha."""
    out = {}
    for b, _dd, nn in os.walk(d):
        for n in nn:
            p = os.path.join(b, n)
            with open(p, "rb") as f:
                out[p] = (os.stat(p).st_mtime_ns, f.read())
    return out


def pixels(r):
    n = 3 if r["mode"] == "RGB" else 4
    return np.frombuffer(r["data"], np.uint8).reshape(r["h"], r["w"], n)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.d = t.name

    def at(self, name, data=b""):
        p = os.path.join(self.d, name)
        if data:
            with open(p, "wb") as f:
                f.write(data)
        return p

    def code(self, fn, *a, **k):
        with self.assertRaises(F.Unreadable) as e:
            fn(*a, **k)
        title, text = e.exception.words()
        self.assertTrue(title and text)
        self.assertNotIn(self.d, text)
        return e.exception.code


class Files(Base):
    def test_folder_in_explorer_order_and_only_what_opens(self):
        for n in ("foto10.jpg", "foto2.ARW", "Foto1.png", "notas.txt", "x.exe", ".oculta.jpg", "pieza.step"):
            self.at(n, b"x")
        os.mkdir(os.path.join(self.d, "carpeta.jpg"))
        names = [os.path.basename(p) for p in F.siblings(os.path.join(self.d, "foto2.ARW"))]
        self.assertEqual(names, ["Foto1.png", "foto2.ARW", "foto10.jpg", "pieza.step"])
        self.assertEqual(F.index_of(F.siblings(os.path.join(self.d, "foto2.ARW")), os.path.join(self.d, "FOTO2.arw")), 1)

    def test_checks(self):
        self.assertEqual(self.code(F.check, self.at("no.jpg")), "missing")
        open(self.at("cero.jpg"), "w").close()
        self.assertEqual(self.code(F.check, self.at("cero.jpg")), "empty")
        self.assertEqual(self.code(F.check, self.at("a.exe", b"MZ")), "unknown")
        big = self.at("g.svg")
        with open(big, "wb") as f:
            f.truncate(F.MAX_SVG + 1)
        self.assertEqual(self.code(F.check, big), "big")

    def test_what_it_is_inside_not_its_name(self):
        self.assertEqual(F.sniff(self.at("a.jpg", VF.SVG.encode())), "")          # Qt lo abriría como SVG sin sanear
        self.assertEqual(F.sniff(self.at("b.png", VF.jpeg(VF.picture()))), "jpeg")

    def test_cut_short(self):
        j = VF.jpeg(VF.picture())
        self.assertFalse(F.cut_short(self.at("a.jpg", j)))
        self.assertFalse(F.cut_short(self.at("movil.jpg", j + b"\1" * 200_000)))  # con un vídeo detrás
        self.assertTrue(F.cut_short(self.at("b.jpg", j[:len(j) // 2])))

    def test_light(self):
        """Lo que se carga antes de la ventana no trae nada pesado."""
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import phootflow_visor, visor.files, visor.client; "
                "print([m for m in ('app', 'numpy', 'cv2', 'engine', 'PySide6', 'PIL', 'license') if m in sys.modules])")
        self.assertEqual(subprocess.run([sys.executable, "-c", code, ROOT], capture_output=True, text=True).stdout.strip(), "[]")


class Images(Base):
    def test_phone_formats(self):
        for ext in ("avif", "heic"):
            if ext == "heic":
                try:
                    import pillow_heif
                    pillow_heif.register_heif_opener()
                except ImportError:
                    continue
            p = self.at("a." + ext)
            Image.fromarray(VF.picture()).save(p, quality=90)
            a = pixels(R.image(p))
            self.assertEqual(a.shape, (400, 600, 3))
            self.assertGreater(int(a[20, 300, 2]), int(a[20, 300, 0]) + 60, ext)            # el cielo, azul

    def test_transparency_16_bits_and_turned(self):
        p = self.at("a.png")
        Image.new("RGBA", (20, 10), (255, 0, 0, 128)).save(p)
        self.assertEqual(R.image(p)["mode"], "RGBA")
        g = self.at("g.tif")
        Image.fromarray(np.full((10, 20), 40000, np.uint16)).save(g)
        self.assertAlmostEqual(int(pixels(R.image(g))[0, 0, 0]), 155, delta=1)
        ex = Image.Exif()
        ex[0x0112] = 6
        t = self.at("t.jpg", VF.jpeg(VF.picture(), exif=ex.tobytes()))
        self.assertEqual((R.image(t)["w"], R.image(t)["h"]), (400, 600))

    def test_broken(self):
        self.assertEqual(self.code(R.image, self.at("a.heic", b"\0" * 500)), "damaged")
        self.assertEqual(self.code(R.image, self.at("a.jpg", b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 9 9\n")), "damaged")


class Raw(Base):
    def test_preview_first_and_then_the_photo(self):
        p = VF.dng(self.at("a.dng"))
        before = state(self.d)
        q = R.raw_quick(p)
        self.assertEqual((q["w"], q["h"], q["full"], q["done"]), (300, 200, (900, 600), False))
        full = R.raw_full(p)
        self.assertEqual((full["w"], full["h"]), (900, 600))
        small = np.asarray(Image.fromarray(pixels(full)).resize((300, 200)), int)
        self.assertLess(np.abs(np.median(small) - np.median(pixels(q).astype(int))), 6)     # el mismo brillo: no salta
        self.assertEqual(state(self.d), before)                                             # ni .phootflow ni nada

    def test_turned_and_with_a_full_size_preview(self):
        q = R.raw_quick(VF.dng(self.at("t.dng"), turn=6))
        self.assertEqual((q["w"], q["h"], q["full"]), (200, 300, (600, 900)))
        self.assertTrue(R.raw_quick(VF.dng(self.at("f.dng"), preview=900))["done"])

    def test_without_preview(self):
        p = VF.dng(self.at("n.dng"), preview=0)
        self.assertEqual(R.raw_quick(p)["w"], 0)
        self.assertEqual(R.raw_full(p)["w"], 900)

    def test_data(self):
        rows = dict(R.data(VF.dng(self.at("a.dng")))["rows"])
        self.assertEqual(rows, {"Fecha": "14 dic 2026, 18:02", "Cámara": "PhootFlow Prueba", "Objetivo": "16-55 mm F2.8",
                                "Focal": "35 mm", "Exposición": "1/250 s · f/5,6", "ISO": "200"})
        self.assertEqual(R.data(self.at("s.jpg", VF.jpeg(VF.picture())))["rows"], [])       # lo que no viene no sale


class Drawing(Base):
    def test_painted_and_sharp_up_close(self):
        p = VF.svg(self.at("a.svg"))
        r = R.svg(p, px=400)
        self.assertEqual((r["w"], r["h"], r["size"], r["note"]), (400, 400, (200.0, 200.0), ""))
        a = pixels(r)
        self.assertEqual(int(a[2, 2, 3]), 0)                                                # fuera del escudo, transparente
        self.assertGreater(int(a[120, 280, 0]), 200)                                        # el sol
        near = pixels(R.svg(p, box=(.6, .2, .2, .2), px=800))
        self.assertEqual(near.shape[:2], (800, 800))
        self.assertGreater(int(near[400, 400, 0]), 200)

    def test_nothing_from_outside(self):
        secret = self.at("secreto.png")
        Image.new("RGB", (50, 50), (0, 255, 0)).save(secret)
        uri = "file:///" + secret.replace("\\", "/")
        r = R.svg(VF.svg(self.at("m.svg"), f'<image href="{uri}" width="200" height="200"/><image href="secreto.png" width="200" height="200"/>'
                                           '<image href="http://127.0.0.1:1/x.png" width="200" height="200"/>'))
        self.assertFalse((pixels(r)[..., 1] > 250).all(axis=1).any())
        self.assertIn("no se ven", r["note"])

    def test_refused(self):
        bomb = '<!DOCTYPE svg [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><svg xmlns="http://www.w3.org/2000/svg"><text>&b;</text></svg>'
        self.assertEqual(self.code(R.svg, self.at("b.svg", bomb.encode())), "unsafe")
        xxe = '<!DOCTYPE svg SYSTEM "x" [<!ENTITY e SYSTEM "file:///c:/windows/win.ini">]><svg xmlns="http://www.w3.org/2000/svg"/>'
        self.assertEqual(self.code(R.svg, self.at("x.svg", xxe.encode())), "unsafe")
        self.assertEqual(self.code(R.svg, self.at("c.svg", VF.SVG[:300].encode())), "damaged")
        deep = '<svg xmlns="http://www.w3.org/2000/svg">' + "<g>" * 5000 + "</g>" * 5000 + "</svg>"
        self.assertIn(self.code(R.svg, self.at("d.svg", deep.encode())), ("big", "damaged"))

    def test_the_usual_heading_of_other_programs(self):
        head = '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">'
        text = VF.SVG.replace("{extra}", "").replace('<?xml version="1.0"?>', '<?xml version="1.0"?>' + head)
        self.assertEqual(R.svg(self.at("i.svg", text.encode()))["size"], (200.0, 200.0))


class Space(Base):
    def test_the_same_box_in_every_format(self):
        ms = VF.models(self.d)
        before = state(self.d)
        for k, p in ms.items():
            r = R.mesh(p)
            self.assertEqual(r["tris"], 12, k)
            self.assertEqual(r["mm"], k in ("glb", "3mf"), k)                                # sin unidades, se dice
            self.assertEqual([round(v) for v in sorted(r["size"])], [60, 80, 120], k)
        self.assertEqual(state(self.d), before)

    def test_real_size_to_measure(self):
        from render3d import scene as SC
        lo, hi = SC.bbox(R.mesh(VF.models(self.d)["3mf"])["scene"])
        np.testing.assert_allclose(hi - lo, [120, 80, 60], atol=1e-3)                       # Z arriba → Y arriba

    def test_broken(self):
        ms = VF.models(self.d)
        for k, p in ms.items():
            with open(p, "rb") as f:
                b = f.read()
            self.assertEqual(self.code(R.mesh, self.at("x." + k, b[:len(b) // 3])), "damaged", k)
        with zipfile.ZipFile(self.at("z.3mf"), "w") as z:
            z.writestr("../../fuera.model", "x")
        self.assertEqual(self.code(R.mesh, self.at("z.3mf")), "damaged")

    def test_obj_never_leaves_its_folder(self):
        sub = os.path.join(self.d, "dentro")
        os.mkdir(sub)
        self.at("fuera.mtl", b"newmtl rojo\nKd 1 0 0\n")
        p = VF.models(sub)["obj"]
        with open(p) as f:
            t = f.read().replace("caja.mtl", "../fuera.mtl")
        with open(p, "w") as f:
            f.write(t)
        self.assertFalse(R.mesh(p)["color"])

    def test_step(self):
        from unittest import mock

        from forms import engine as FE
        p = self.at("a.step", b"ISO-10303-21;\nHEADER;\n")
        with mock.patch.object(FE, "find", return_value=None):
            self.assertEqual(self.code(R.solid, p), "engine")
        if FE.find() is None:
            self.skipTest("sin el motor de FORMS")
        self.addCleanup(R.close)
        self.assertEqual(self.code(R.solid, p), "damaged")
        good = VF.step(self.at("caja.step"))
        if good:
            r = R.solid(good)
            self.assertEqual(([round(v) for v in r["size"]], r["mm"], r["solid"]), ([120, 60, 80], True, True))

    def test_iges(self):
        self.assertEqual([F.kind_of("a" + e) for e in (".igs", ".IGS", ".iges")], ["solid"] * 3)
        good = VF.step(self.at("caja.igs"))          # el formato lo dice la extensión
        if not good:
            self.skipTest("sin el motor de FORMS")
        self.addCleanup(R.close)
        r = R.solid(good)
        self.assertEqual(([round(v) for v in r["size"]], r["mm"], r["solid"], r["format"]), ([120, 60, 80], True, True, "IGES"))
        self.assertEqual(self.code(R.solid, self.at("roto.igs", b"esto no es un IGES")), "damaged")


    def test_brep(self):
        from forms import engine as FE
        from forms import importer as FI
        if FE.find() is None:
            self.skipTest("sin el motor de FORMS")
        self.addCleanup(R.close)
        e = FE.Engine()
        self.addCleanup(e.close)
        part = FI.look(e, VF.step(self.at("caja.step")))
        with open(next(p for p in (os.path.join(part.get("dir", ""), part["bodies"][0]["file"]), part["bodies"][0]["file"]) if os.path.isfile(p)), "rb") as f:
            raw = f.read()                              # la copia que FORMS hace de un cuerpo ya es un BREP binario
        r = R.solid(self.at("caja.brep", raw))
        self.assertEqual(([round(v) for v in r["size"]], r["format"], r["solid"]), ([120, 60, 80], "BREP", True))
        self.assertIn("milímetros", " ".join(r["notes"]))
        self.assertEqual(self.code(R.solid, self.at("roto.brep", b"hola")), "damaged")
        self.assertIn(self.code(R.solid, self.at("corto.brep", raw[:len(raw) // 2])), ("damaged", "crashed"))

    def test_gltf(self):
        import json
        import struct
        data = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
               "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
               "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]}],
               "bufferViews": [{"buffer": 0, "byteLength": len(data)}], "buffers": [{"uri": "tri.bin", "byteLength": len(data)}]}
        p = self.at("tri.gltf", json.dumps(doc).encode())
        self.assertEqual(self.code(R.mesh, p), "damaged")                       # le falta su .bin, y se dice
        self.at("tri.bin", data)
        r = R.mesh(p)
        self.assertEqual((r["tris"], sorted(round(v) for v in r["size"])), (1, [0, 1000, 1000]))
        doc["buffers"][0]["uri"] = "../../secreto.bin"                          # nada de fuera de su carpeta
        self.assertEqual(self.code(R.mesh, self.at("fuera.gltf", json.dumps(doc).encode())), "damaged")

    def test_sculpt_figure(self):
        from sculpt import store as SST
        cfg = self.at("cfg")
        from tests import sculpt_drawing as SD
        path = SST.save(cfg, SD.model(self.d)[0])
        before = state(cfg)
        r = R.mesh(path)
        self.assertTrue(r["tris"] > 0 and r["mm"])
        self.assertEqual(state(cfg), before)                                    # solo mira
        self.assertEqual(self.code(R.mesh, self.at("suelta.pfsculpt", b"{}")), "damaged")


class FormsFiles(Base):
    """D-287: `.pfpart`, `.pfweld`, `.pfasm` y el `.pfform` de antes."""

    def test_same_extensions_as_forms(self):
        from forms import kinds as K
        self.assertEqual(F.FORMS, set(K.ALL))

    def test_the_shape_inside(self):
        self.addCleanup(R.close)
        s = VF.step(self.at("s.step"))
        if not s:
            self.skipTest("sin el motor de FORMS")
        with open(s, "rb") as f:
            raw = f.read()
        p, old = VF.forms(self.at("a.pfpart"), raw), VF.forms(self.at("b.pfweld"), raw, stale=True)
        before = state(self.d)
        r = R.solid(p)
        self.assertEqual(([round(v) for v in r["size"]], r["what"], r["warn"], r["solid"]), ([120, 60, 80], "Pieza", "", True))
        r = R.solid(old)
        self.assertEqual(r["what"], "Pieza soldada")
        self.assertIn("antes de los últimos cambios", r["warn"])
        from forms import engine as FE
        from unittest import mock
        with mock.patch.object(FE, "find", return_value=None):
            self.assertIn("falta el motor", R.solid(p)["warn"])
        self.assertEqual(state(self.d), before)

    def test_the_loose_recipe(self):
        import json

        from forms import engine as FE
        if FE.find() is None:
            self.skipTest("sin el motor de FORMS")
        self.addCleanup(R.close)
        p = self.at("vieja.pfform", json.dumps(VF.recipe()).encode())
        self.assertEqual([round(v) for v in R.solid(p)["size"]], [120, 60, 80])

    def test_only_its_little_picture(self):
        r = R.solid(VF.forms(self.at("a.pfpart")))                       # así sale de la versión gratuita
        self.assertEqual((r["picture"]["w"], r["picture"]["h"]), (300, 200))
        self.assertIn("sin su forma exacta", r["warn"])
        self.assertEqual(self.code(R.solid, VF.forms(self.at("b.pfpart"), png=False)), "shapeless")

    def test_bad_ones(self):
        import json
        good = VF.forms(self.at("a.pfpart"))
        with open(good, "rb") as f:
            b = f.read()
        self.assertEqual(self.code(R.solid, self.at("c.pfpart", b[:len(b) // 2])), "damaged")
        self.assertEqual(self.code(R.solid, self.at("d.pfasm", b"\7" * 300)), "damaged")
        with zipfile.ZipFile(good) as z:
            all_ = {n: z.read(n) for n in z.namelist()}
        m = json.loads(all_["manifiesto.json"])
        m["version"] = 99
        all_["manifiesto.json"] = json.dumps(m).encode()
        with zipfile.ZipFile(self.at("n.pfpart"), "w") as z:
            for n, v in all_.items():
                z.writestr(n, v)
        self.assertEqual(self.code(R.solid, self.at("n.pfpart")), "newer")


class OtherProcess(Base):
    def client(self, **k):
        c = VC.Client(**k)
        self.addCleanup(c.close)
        return c

    def test_reads_and_says_why_not(self):
        c = self.client()
        self.assertEqual(c.call("raw_quick", path=VF.dng(self.at("a.dng")))["w"], 300)
        self.assertEqual(self.code(c.call, "raw_quick", path=self.at("b.dng", b"II*\0" + b"\7" * 900)), "damaged")
        self.assertEqual(c.call("mesh", path=VF.models(self.d)["stl"])["tris"], 12)          # y sigue vivo

    def test_garbage_never_reaches_the_window(self):
        """Bytes cambiados al azar en un RAW, un GLB y un HEIC: siempre una respuesta, y el siguiente se abre."""
        c, rng = self.client(), np.random.default_rng(7)
        srcs = [("raw_quick", VF.dng(self.at("a.dng"), 300, 200, 100)), ("mesh", VF.models(self.d)["glb"])]
        for job, src in srcs:
            with open(src, "rb") as f:
                b = np.frombuffer(f.read(), np.uint8)
            for i in range(25):
                x = b.copy()
                x[rng.integers(0, min(len(x), 3000), 12)] = rng.integers(0, 256, 12)
                try:
                    c.call(job, seconds=60, path=self.at(f"r{i}{F.ext_of(src)}", x.tobytes()))
                except F.Unreadable:
                    pass
            self.assertTrue(c.call(job, path=src))

    def test_a_dead_reader_is_an_answer_and_it_comes_back(self):
        c = self.client()
        p = VF.dng(self.at("a.dng"), 3000, 2000)
        out = []

        def ask():
            try:
                c.call("raw_full", path=p)
            except Exception as e:                      # noqa: BLE001
                out.append(e)
        t = threading.Thread(target=ask)
        t.start()
        while not c.busy:
            time.sleep(.01)
        c._p.kill()                                     # como si LibRaw lo tumbara
        t.join(20)
        self.assertEqual(out[0].code, "crashed")
        t = threading.Thread(target=ask)
        t.start()
        while not c.busy:
            time.sleep(.01)
        c.cancel()                                      # pasar a la siguiente foto
        t.join(20)
        self.assertIsInstance(out[1], VC.Cancelled)
        self.assertEqual(c.call("raw_quick", path=p)["full"], (3000, 2000))
        self.assertEqual(self.code(c.call, "raw_full", seconds=.05, path=p), "slow")

    def test_it_dies_with_the_window(self):
        c = self.client()
        c.call("warm", module="json")
        p = c._p
        c.close()
        self.assertIsNotNone(p.poll())
        with self.assertRaises(VC.Cancelled):
            c.call("warm", module="json")


if __name__ == "__main__":
    unittest.main()
