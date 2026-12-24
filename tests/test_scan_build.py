"""El método de escaneo con un objeto inventado del que se conoce cada milímetro. Sin COLMAP de verdad, sin modelos y sin red."""
import contextlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import tests._qt_env  # noqa: F401
import cv2
import numpy as np

import tests.scan_scene as SS
from scan import build as B
from scan import cameras as C
from scan import colmap as CM
from scan import hull as H
from scan import masks as M
from scan import surface as SF

FAKE = '''import os, shutil, sys
a = dict(zip(sys.argv[2::2], sys.argv[3::2]))
open("llamadas.txt", "a").write(sys.argv[1] + "\\n")
if sys.argv[1] == "feature_extractor":
    n = sorted(os.listdir(a["--image_path"]))
    assert all(os.path.isfile(os.path.join(a["--ImageReader.mask_path"], x + ".png")) for x in n)
if sys.argv[1] == "mapper":
    for k in ("0", "1"):
        shutil.copytree(os.environ["FALSO_" + k], os.path.join(a["--output_path"], k))
'''


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name

    def at(self, *p):
        return os.path.join(self.dir, *p)


class Whole(Base):
    @classmethod
    def setUpClass(cls):
        """Una vez para todas: 24 fotos con distinta claridad, una con otra cosa más grande delante de la mesa, y las cámaras un poco mal."""
        t = tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        cls.root, d = t.name, lambda *p: os.path.join(t.name, *p)
        was = B.FINE, B.COARSE
        B.FINE, B.COARSE = 80, 44
        cls.addClassCleanup(lambda: (setattr(B, "FINE", was[0]), setattr(B, "COARSE", was[1])))
        cls.light = np.random.default_rng(0).uniform(0.75, 1.15, 24)
        cls.photos, cls.truth = SS.save(d("fotos ñ"), cls.light, (4,), 24)
        cls.before = {p: Path(p).read_bytes() for p in cls.photos}
        w = SS.World()
        SS.write(d("buena"), cls.truth, w)
        SS.write(d("trozo"), cls.truth[:5], w)
        with open(d("falso.py"), "w", encoding="utf-8") as f:
            f.write(FAKE)
        os.environ["FALSO_0"], os.environ["FALSO_1"] = d("trozo"), d("buena")
        cls.addClassCleanup(lambda: [os.environ.pop(k) for k in ("FALSO_0", "FALSO_1")])
        cls.tool, cls.steps = [sys.executable, d("falso.py")], []
        cls.m = B.reconstruct(cls.photos, d("trabajo"), {"what": "width", "mm": SS.HANDLE + SS.RX}, SS.net, cls.tool, progress=lambda x, s: cls.steps.append((x, s)))

    def test_real_size(self):
        """Con una medida, la otra sale sola: menos de un 1,5 %."""
        self.assertLess(abs(self.m.check({"what": "height", "mm": SS.HIGH})), 0.015)
        P = self.m.P * self.m.unit
        self.assertAlmostEqual(P[:, 1].min(), 0, places=6)                                   # apoyado y de pie
        up = P[(P[:, 1] > 78) & (P[:, 1] < 88)][:, [0, 2]]                                   # por encima del asa: el óvalo
        a = np.radians(np.arange(0, 180, 2.0))
        w = np.ptp(up @ np.array([np.cos(a), np.sin(a)]), axis=0)
        self.assertAlmostEqual(w.max(), 2 * SS.RX, delta=2.0)
        self.assertAlmostEqual(w.min(), 2 * SS.RY, delta=2.5)

    def test_a_tight_box_grows(self):
        """Con las cámaras sin afinar, la primera caja puede dejar fuera un asa fina: se agranda, no la corta."""
        box = B._box

        def tight(*a):
            lo, hi = box(*a)
            cut = 0.2 * (hi - lo) * [1, 1, 0.5]
            return lo + cut * [1, 1, 0], hi - cut
        with unittest.mock.patch.object(B, "_box", tight):
            m = B.reconstruct(self.photos, os.path.join(self.root, "trabajo"), {"what": "height", "mm": SS.HIGH}, SS.net, self.tool)
        self.assertLess(abs(m.check({"what": "width", "mm": SS.HANDLE + SS.RX})), 0.02)
        self.assertEqual(m.report["bad"], [])

    def test_not_mirrored(self):
        """Visto desde arriba, el asa y el dibujo giran hacia el mismo lado que en el objeto."""
        P, Q = self.m.P * self.m.unit, self.m.Q
        self.assertGreater(SF.volume(P, Q), 0)
        self.assertGreater((SF.normals(P, Q) * self.m.N).sum(1).mean(), 0.99)
        P = np.stack([P[:, 0], -P[:, 2], P[:, 1]], 1)                                        # Y arriba → Z arriba
        top = P[(P[:, 2] > 78) & (P[:, 2] < 88), :2]                                         # el óvalo, por encima del asa: su centro es el del dibujo
        P[:, :2] -= (top.max(0) + top.min(0)) / 2
        r = np.hypot(P[:, 0], P[:, 1])
        tip = P[r > 0.95 * r.max()]
        turn = np.arctan2(*tip.mean(0)[1::-1])
        x, y, z = P[Q].mean(1).T
        x, y = x * np.cos(turn) + y * np.sin(turn), -x * np.sin(turn) + y * np.cos(turn)
        side = (np.abs(np.hypot(x / SS.RX, y / SS.RY) - 1) < 0.08) & (z > 8) & (z < 88) & (x < 10)
        s = self.m.image.shape[0]
        uv = self.m.uv[side].mean(1) * s
        got = self.m.image[uv[:, 1].astype(int), uv[:, 0].astype(int)].astype(float)
        want = SS.paint(np.c_[x, y, z][side])
        for k in (0, 1):
            self.assertGreater(np.corrcoef(got[:, k], want[:, k])[0, 1], 0.9)
            self.assertLess(np.corrcoef(got[:, k], SS.paint(np.c_[x, -y, z][side])[:, k])[0, 1], 0.8)

    def test_report_says_it(self):
        r = self.m.report
        self.assertEqual((r["photos"], r["located"], r["used"], r["bad"], r["table"], r["scaled"]), (24, 24, 24, [], True, True))   # la engañada se ha vuelto a recortar
        self.assertGreater(r["agree"], 0.96)
        self.assertLess(r["unseen"], 0.05)
        self.assertTrue(any("macizos" in x for x in r["notes"]))
        x = [a for a, _s in self.steps]
        self.assertEqual((x, x[-1]), (sorted(x), 1.0))

    def test_originals_untouched_and_resumes(self):
        self.assertEqual({p: Path(p).read_bytes() for p in self.photos}, self.before)
        w = os.path.join(self.root, "trabajo")
        with open(os.path.join(w, "llamadas.txt")) as f:
            self.assertEqual(f.read().split(), ["feature_extractor", "exhaustive_matcher", "mapper"])
        with open(os.path.join(w, "estado.json"), encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(os.path.basename(st["located"]), "1")                               # el trozo con más fotos

        def never(_rgb):
            raise AssertionError("esa foto ya estaba recortada")
        self.assertEqual(B._prepare([os.path.abspath(p) for p in self.photos], w, never, lambda *_: None, lambda: None)["located"], st["located"])

    def test_only_the_new_ones(self):
        """Añadir fotos no repite las de antes; quitar una, sí empieza de nuevo a situarlas, pero no a recortarlas."""
        w, cut = self.at("w"), []
        os.makedirs(w)
        go = lambda ps: (cut.clear(), B._prepare(ps, w, lambda a: (cut.append(1), SS.net(a))[1], lambda *_: None, lambda: None), len(cut) // 2)[1:]   # noqa: E731
        st, n = go(self.photos[:3])
        self.assertEqual((n, sorted(st["names"])), (3, ["0001.jpg", "0002.jpg", "0003.jpg"]))
        with contextlib.closing(sqlite3.connect(os.path.join(w, CM.DB))) as c:
            c.executescript("create table images(image_id, name, camera_id); create table descriptors(image_id);"
                            + "".join(f"insert into images values({i}, '{k}', 1); insert into descriptors values({i});" for i, k in enumerate(st["names"])))
        moved = shutil.copy(self.photos[0], self.at("otro sitio.png"))                       # la misma foto, desde otra carpeta
        st, n = go([moved, *self.photos[1:5], self.photos[2]])
        self.assertEqual((n, len(st["names"]), st["names"]["0001.jpg"]), (2, 5, moved))
        with self.assertRaises(C.ScanError):                                                 # el falso no deja nada situado
            CM.locate(w, "fotos", "tapas", [sys.executable, "-c", "import sys; open('orden.txt', 'a').write(' '.join(sys.argv[1:]) + chr(10))"],
                      {k: (*v, 0) for k, v in st["sizes"].items()})
        self.assertEqual(Path(w, CM.LIST).read_text().split(), ["0004.jpg", "0005.jpg"])
        self.assertIn("--ImageReader.existing_camera_id 1", Path(w, "orden.txt").read_text())
        st, n = go(self.photos[1:5])
        self.assertEqual((n, "0001.jpg" in st["names"], os.path.exists(os.path.join(w, CM.DB)), os.path.exists(os.path.join(w, "fotos", "0001.jpg"))), (0, False, False, False))

    def test_where_to_add(self):
        """Con un lado y la vuelta de arriba sin hacer, lo dice con la foto de al lado y hacia dónde moverse."""
        O = C.Axes(np.zeros(3), np.eye(3), 300.0, True)
        use = []
        for el, turns in ((5, range(0, 240, 20)), (35, range(0, 360, 20))):
            for a in turns:
                e, t = np.radians(el), np.radians(a)
                use.append(SS.look([300 * np.cos(e) * np.cos(t), 300 * np.cos(e) * np.sin(t), 300 * np.sin(e)], [0, 0, 0], f"{el}-{a}"))
        got = B.weak(use, O, {s.name: s.name + ".jpg" for s in use} | {"mala": "mala.jpg"}, ["mala"])
        self.assertEqual([g["why"] for g in got], ["gap", "lap", "bad"])
        self.assertEqual((got[0]["near"], got[0]["turn"]), ("5-220.jpg", 70.0))              # de 220° a 360°
        self.assertIn("a la altura del objeto", got[0]["text"])
        self.assertIn("casi desde arriba", got[1]["text"])
        s = next(x for x in use if x.name == "5-220")                                        # girar «a tu derecha» es, en la foto, hacia la x que crece
        self.assertGreater(float(s.R[0] @ np.array([-np.sin(np.radians(220)), np.cos(np.radians(220)), 0])), 0.9)

    def test_keeps_and_trims(self):
        m = B.Model.load(self.m.dump())
        self.assertEqual((m.unit, m.report["scaled"], len(m.Q)), (None, False, len(self.m.Q)))
        self.assertLess(np.abs(m.P - self.m.P).max(), 1e-6)
        with self.assertRaises(C.ScanError):
            m.trim(90)
        m.measure({"what": "width", "mm": SS.HANDLE + SS.RX})
        tall = m.size_mm()[1]
        self.assertEqual((m.trim(tall + 1), m.trim(tall * 0.8)), (0.0, 0.0))                 # no añade, ni esconde un error grande
        self.assertAlmostEqual(m.trim(tall - 3), 3, delta=0.05)
        self.assertAlmostEqual(m.size_mm()[1], tall - 3, places=6)
        E = np.sort(np.concatenate([m.Q[:, [k, (k + 1) % 4]] for k in range(4)]), 1)
        self.assertEqual(set(np.unique(E, axis=0, return_counts=True)[1]), {2})              # sigue cerrada
        with self.assertRaisesRegex(C.ScanError, "dañado"):
            B.Model.load(b"nada")

    def test_glb(self):
        from render3d import model_import as MI
        p = self.at("bote.glb")
        self.m.glb(p, "Bote")
        self.assertGreater(os.path.getsize(p), 100_000)
        self.assertTrue(hasattr(MI, "UNITS"))
        from tattoo.stage import read_model
        sc, _info = read_model(p)
        mesh = next(iter(sc["meshes"].values()))["prims"]
        q = np.concatenate([x["pos"] for x in mesh])
        self.assertAlmostEqual(float(np.ptp(q[:, 1])), self.m.size_mm()[1], delta=0.05)


class Pieces(Base):
    def test_without_the_tool_or_few_photos(self):
        with self.assertRaisesRegex(C.ScanError, "al menos 12"):
            B.reconstruct(["a.jpg"] * 5, self.at("w"))
        with unittest.mock.patch.object(CM, "find", return_value=None), self.assertRaisesRegex(C.ScanError, "se instala aparte"):
            B.reconstruct(["a.jpg"] * 20, self.at("w"))
        self.assertFalse(os.path.exists(self.at("w")))

    def test_find_never_downloads(self):
        exe = self.at("PhootFlow", "herramientas", "colmap", "bin", "colmap.exe" if os.name == "nt" else "colmap")
        with unittest.mock.patch.dict(os.environ, {"APPDATA": self.dir, CM.ENV: ""}), unittest.mock.patch("shutil.which", return_value=None):
            self.assertIsNone(CM.find())
            os.makedirs(os.path.dirname(exe))
            open(exe, "w").close()
            self.assertEqual(CM.find(), exe)

    def test_cancel_kills_ours_and_failure_is_told(self):
        slow = self.at("lento.py")
        with open(slow, "w") as f:
            f.write("import sys, time\ntime.sleep(30 if sys.argv[1] == 'feature_extractor' else 0)\n")
        n = []

        def stop():
            n.append(1)
            if len(n) > 3:
                raise B.Cancelled()
        with self.assertRaises(B.Cancelled):
            CM.locate(self.dir, "f", "t", [sys.executable, slow], {"a.jpg": (9, 9, 0)}, cancelled=stop)
        with open(slow, "w") as f:
            f.write("import sys\nsys.exit(3)\n")
        with self.assertRaisesRegex(C.ScanError, "COLMAP"):
            CM.locate(self.dir, "f", "t", [sys.executable, slow], {"a.jpg": (9, 9, 0)})

    def test_cover_hides_the_object_with_room(self):
        a = np.zeros((400, 600), np.float32)
        a[100:200, 200:300] = 1
        c = M.cover(a)
        self.assertEqual((int(c[150, 250]), int(c[96, 250]), int(c[150, 330])), (0, 0, 255))

    def test_two_passes_look_closer(self):
        seen = []
        rgb = np.full((900, 1200, 3), 255, np.uint8)
        rgb[400:460, 500:560] = 0
        M.find(rgb, lambda a: (seen.append(a.shape[:2]), SS.net(a))[1])
        self.assertEqual(seen[0], (900, 1200))
        self.assertLess(max(seen[1]), 120)
        self.assertFalse(M.find(np.full((90, 90, 3), 255, np.uint8), SS.net).any())

    def test_axes_with_and_without_table(self):
        w, shots = SS.World(), SS.ring(24)
        mid = {s.name: tuple(float(v[0]) for v in s.project(np.array([[8.0, 0, 45]]))[:2]) for s in shots}
        mid[shots[3].name] = (20.0, 20.0)                                                    # una silueta que mira a otra cosa
        for table in (True, False):
            d = self.at(str(table))
            SS.write(d, shots, w, table=table)
            ax = C.axes(C.read(d), mid)
            self.assertEqual(ax.table, table)
            if table:                                                                        # la mesa se ve más, pero el bote está encima del libro
                self.assertAlmostEqual(float(((ax.O - w.b) @ w.A / w.k)[2]), -14, delta=0.3)
                ax = C.support(C.read(d), ax, ax.local(w.points([0.0, 0, 45]))[:2], 40 * w.k)
            self.assertGreater(float(ax.B[2] @ w.A[:, 2]), 0.9999 if table else 0.95)
            self.assertAlmostEqual(np.linalg.det(ax.B), 1, places=9)
            if table:
                self.assertAlmostEqual(float(((ax.O - w.b) @ w.A / w.k)[2]), 0, delta=0.3)

    def test_same_spot_is_refused(self):
        s = [SS.look([300 + i * 1e-4, 0, 60], [0, 0, 45], str(i)) for i in range(5)]
        with self.assertRaisesRegex(C.ScanError, "dar la vuelta"):
            C.centre(s, {x.name: (360, 450) for x in s})

    def test_nets_ball(self):
        ax = H.grid((-12,) * 3, (12,) * 3, 0.8)
        x, y, z = np.meshgrid(*ax, indexing="ij")
        P, Q = SF.nets(np.maximum(10 - np.sqrt(x * x + y * y + z * z), 1.5 - np.sqrt((x - 11) ** 2 + (y - 11) ** 2 + (z - 11) ** 2) * 1.2), ax)
        P, Q, loose = SF.biggest(P, Q)
        self.assertEqual(loose, 1)
        self.assertLess(np.abs(np.linalg.norm(P, axis=1) - 10).max(), 0.12)
        self.assertAlmostEqual(SF.volume(P, Q) / (4 / 3 * np.pi * 1000), 1, delta=0.02)
        self.assertAlmostEqual(SF.volume(SF.smooth(P, Q), Q) / SF.volume(P, Q), 1, delta=0.01)
        E = np.sort(np.concatenate([Q[:, [k, (k + 1) % 4]] for k in range(4)]), 1)
        self.assertTrue((np.unique(E, axis=0, return_counts=True)[1] == 2).all())            # cerrada

    def test_untie(self):
        from sculpt import mesh as M
        V = np.random.default_rng(1).normal(size=(24, 22, 20))
        V[[0, -1]] = V[:, [0, -1]] = V[:, :, [0, -1]] = -1
        ax = [np.arange(n, dtype=float) for n in V.shape]
        self.assertFalse(M.closed(SF.triangles(SF.nets(V, ax)[1])))                          # trozos que se tocan por una arista
        U = SF.untie(V)
        self.assertTrue(M.closed(SF.triangles(SF.nets(U, ax)[1])))                           # SCULPT y una impresora la dan por cerrada
        self.assertFalse(((U > 0) & (V <= 0)).any())
        np.testing.assert_array_equal(SF.untie(U), U)

    def test_measures(self):
        P = np.array([[0, 0, 0], [3, 0, 4], [0, 10, 0]], float)
        m = B.Model(P, np.zeros((0, 4), int), P, np.zeros((0, 4, 2)), np.zeros((1, 1, 3), np.uint8))
        self.assertIsNone(m.size_mm())
        with self.assertRaises(C.ScanError):
            m.scene()
        m.measure({"points": [P[0], P[1]], "mm": 50})
        self.assertEqual(m.size_mm()[1], 100)
        self.assertAlmostEqual(m.check({"what": "height", "mm": 80}), 0.25)
        for bad in (0, -3, float("nan")):
            with self.assertRaises(C.ScanError):
                m.measure({"what": "height", "mm": bad})


if __name__ == "__main__":
    unittest.main()
