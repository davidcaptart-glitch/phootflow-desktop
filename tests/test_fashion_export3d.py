"""FASHION fase 4: la prenda a GLB (glTF 2.0) y el vídeo girando (fashion_export3d)."""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import fashion_design as DZ  # noqa: E402
import fashion_doc as FD  # noqa: E402
import fashion_export3d as X  # noqa: E402
import fashion_garments as FG  # noqa: E402
import fashion_mesh as FM  # noqa: E402

app = QApplication.instance() or QApplication([])
CAT = FG.catalog()
RED, BLUE = "#B71F2A", "#1D3FBF"


def _garment():
    defn = CAT["tee-classic"]
    mesh = FM.build(defn, "M", spacing=16)
    g = FD.new_garment(defn, color=RED)
    DZ.add_layer(g, DZ.new_layer("shape", "front", x=0.0, y=420.0, w=160.0, h=160.0, color=BLUE, color2=BLUE))
    pieces = [pc["piece"] for pc in mesh["pieces"].values() if pc.get("piece")]
    return defn, mesh, g, pieces


class Glb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.defn, cls.mesh, cls.g, cls.pieces = _garment()
        cls.data = X.glb_bytes(cls.g, cls.defn, cls.mesh, cls.pieces)
        cls.gl, cls.bin = X.read_glb(cls.data)

    def test_valid_container(self):
        gl = self.gl
        self.assertEqual(gl["asset"]["version"], "2.0")
        self.assertEqual(len(self.data) % 4, 0)
        self.assertEqual(gl["buffers"][0]["byteLength"], len(self.bin))
        for v in gl["bufferViews"]:
            self.assertEqual(v["byteOffset"] % 4, 0)
        self.assertEqual(len(gl["meshes"]), len(self.mesh["pieces"]))
        self.assertEqual(gl["scenes"][gl["scene"]]["nodes"], list(range(len(gl["nodes"]))))
        with self.assertRaises(ValueError):
            X.read_glb(self.data[:-4])

    def test_geometry_matches_the_draped_mesh(self):
        gl, b = self.gl, self.bin
        lo = np.full(3, np.inf)
        hi = np.full(3, -np.inf)
        for m, (pid, pc) in zip(gl["meshes"], self.mesh["pieces"].items()):
            pr = m["primitives"][0]
            pos = X.accessor_array(gl, b, pr["attributes"]["POSITION"])
            np.testing.assert_allclose(pos, np.asarray(pc["pos"]) * 0.001, atol=1e-6)
            acc = gl["accessors"][pr["attributes"]["POSITION"]]
            np.testing.assert_allclose(acc["min"], pos.min(axis=0), atol=1e-7)
            np.testing.assert_allclose(acc["max"], pos.max(axis=0), atol=1e-7)
            nrm = X.accessor_array(gl, b, pr["attributes"]["NORMAL"])
            np.testing.assert_allclose(np.linalg.norm(nrm, axis=1), 1.0, atol=1e-4)
            idx = X.accessor_array(gl, b, pr["indices"])
            self.assertEqual(len(idx), np.asarray(pc["tri"]).size)
            self.assertLess(int(idx.max()), len(pos))
            lo, hi = np.minimum(lo, pos.min(axis=0)), np.maximum(hi, pos.max(axis=0))
        blo, bhi = self.mesh["bbox"]
        np.testing.assert_allclose(lo, np.asarray(blo) * 0.001, atol=1e-6)
        np.testing.assert_allclose(hi, np.asarray(bhi) * 0.001, atol=1e-6)

    def test_art_texture_and_colors(self):
        gl, b = self.gl, self.bin
        names = list(self.mesh["pieces"])
        front = gl["meshes"][names.index("front")]["primitives"][0]
        mat = gl["materials"][front["material"]]
        tex = mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        im = gl["images"][gl["textures"][tex]["source"]]
        v = gl["bufferViews"][im["bufferView"]]
        img = QImage.fromData(self.bin[v["byteOffset"]:v["byteOffset"] + v["byteLength"]], "PNG")
        self.assertFalse(img.isNull())
        st = X.accessor_array(gl, b, front["attributes"]["TEXCOORD_0"])
        self.assertTrue(((st >= -1e-6) & (st <= 1 + 1e-6)).all())
        uv = np.asarray(self.mesh["pieces"]["front"]["uv"])

        def colour_at(p):
            k = int(np.argmin(np.hypot(*(uv - p).T)))
            s, t = st[k]
            c = img.pixelColor(min(img.width() - 1, int(s * img.width())), min(img.height() - 1, int(t * img.height())))
            return c.red(), c.green(), c.blue()
        r, g_, bl = colour_at((0.0, 420.0))      # dentro de la forma azul
        self.assertGreater(bl, r + 60)
        r, g_, bl = colour_at((0.0, 150.0))      # tela roja
        self.assertGreater(r, bl + 60)
        back = gl["meshes"][names.index("back")]["primitives"][0]
        f = gl["materials"][back["material"]]["pbrMetallicRoughness"]["baseColorFactor"]
        self.assertAlmostEqual(f[0], X._srgb_to_linear(0xB7 / 255), places=4)
        self.assertEqual(gl["materials"][back["material"]]["pbrMetallicRoughness"]["metallicFactor"], 0.0)

    def test_export_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = X.export_glb(os.path.join(tmp, "camiseta.glb"), self.g, self.defn, self.mesh, self.pieces)
            with open(p, "rb") as f:
                X.read_glb(f.read())
            self.assertEqual(os.listdir(tmp), ["camiseta.glb"])


class Turntable(unittest.TestCase):
    def test_video_one_turn(self):
        import cv2
        import fashion_gl as GL
        off = GL.OffscreenRenderer()
        if not off.ok:
            self.skipTest("sin OpenGL 3.3: " + str(off.err))
        try:
            defn, mesh, g, pieces = _garment()
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "vuelta.mp4")
                seen = []
                X.export_turntable(path, off, g, defn, mesh, pieces, seconds=1.0, fps=8, size=(161, 200),
                                   opts={"bg": "#FFFFFF"}, progress=lambda a, b: seen.append((a, b)))
                self.assertEqual(seen[-1], (8, 8))
                cap = cv2.VideoCapture(path)
                frames = []
                while True:
                    ok, fr = cap.read()
                    if not ok:
                        break
                    frames.append(fr)
                cap.release()
                self.assertEqual(len(frames), 8)
                self.assertEqual(frames[0].shape[:2], (200, 160))
                blue = [int(((f[..., 0].astype(int) - f[..., 2]) > 60).sum()) for f in frames]
                self.assertGreater(blue[0], 50)          # de frente se ve el arte azul
                self.assertLess(blue[4], blue[0] // 4)   # de espaldas, no
                stop = os.path.join(tmp, "cancelado.mp4")
                self.assertEqual(X.export_turntable(stop, off, g, defn, mesh, pieces, seconds=1.0, fps=8,
                                                    size=(160, 200), cancelled=lambda: True), "")
                self.assertFalse(os.path.exists(stop) or os.path.exists(stop + ".part.mp4"))
        finally:
            off.close()


class Ventana(unittest.TestCase):
    def test_closing_stops_the_drape_in_progress(self):
        """Al cerrar, la caída que se estaba calculando se deja: si seguía con numpy mientras Python terminaba, el
        proceso se caía al salir."""
        import time
        import fashion
        with tempfile.TemporaryDirectory() as cfg:
            v = fashion.FashionView(cfg)
            try:
                v.set_doc(FD.new_project("Club"), new=True)
                FD.add_garment(v.doc, FG.catalog(cfg)["tee-classic"])
                v.commit("Añadir prenda", what="all")
                end = time.time() + 5
                while not any(t.is_alive() for t in getattr(v, "_drapes", [])) and time.time() < end:
                    QApplication.processEvents()
                self.assertTrue(any(t.is_alive() for t in v._drapes))       # sin caché: se está calculando
                t0 = time.time()
            finally:
                v.shutdown()
                v.deleteLater()
            self.assertFalse(any(t.is_alive() for t in v._drapes))
            self.assertLess(time.time() - t0, 3)
            self.assertFalse(os.listdir(v.drape_dir) if os.path.isdir(v.drape_dir) else [])   # nada a medias

    def test_export_glb_from_the_view(self):
        from unittest import mock
        import fashion
        from actions import bind as AB
        with tempfile.TemporaryDirectory() as cfg:
            v = fashion.FashionView(cfg)
            try:
                self.assertEqual(AB.missing("fashion"), [])
                v.set_doc(FD.new_project("Club"), new=True)
                defn = FG.catalog(cfg)["tee-classic"]
                g = FD.add_garment(v.doc, defn)
                v.commit("Añadir prenda", what="all")
                out = os.path.join(cfg, "prenda.glb")
                with mock.patch.object(fashion.QMessageBox, "information") as info:
                    v.meshes.pop(v._key(g), None)
                    v.export_glb()                                   # sin caída todavía: avisa
                    self.assertTrue(info.called)
                v.meshes[v._key(g)] = FM.build(defn, g["size"], spacing=16)
                with mock.patch.object(fashion.QFileDialog, "getSaveFileName", return_value=(out, "")):
                    self.assertTrue(AB.run("fashion.file.export_glb"))
                with open(out, "rb") as f:
                    gl, _ = X.read_glb(f.read())
                self.assertEqual(len(gl["meshes"]), len(v.meshes[v._key(g)]["pieces"]))
            finally:
                v.shutdown()
                v.deleteLater()


if __name__ == "__main__":
    unittest.main()
