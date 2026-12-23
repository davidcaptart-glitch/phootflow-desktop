"""Elegir los fotogramas de un vídeo con vídeos inventados: un bote con dibujo que gira ante la cámara, del que se sabe el ángulo exacto."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
import cv2
import numpy as np

from scan import frames as F

W, H, R = 640, 360, 150


def _texture(seed, h, w):
    rng = np.random.default_rng(seed)
    a = cv2.GaussianBlur(rng.random((h, w)).astype(np.float32), (0, 0), 2.0)
    a = (a - a.mean()) / a.std()
    return np.clip(125 + 45 * a, 0, 255).astype(np.float32)


CAN, WALL = _texture(1, H, 2048), _texture(2, H, 4096)
CAN = np.hstack([CAN, CAN[:, :1]])


def view(deg, shake=(0.0, 0.0), blur=0):
    """El bote visto desde `deg` grados, con la pared de detrás pasando al otro lado."""
    x = np.arange(W, dtype=np.float32) - W / 2 + shake[0]
    y = np.arange(H, dtype=np.float32) + shake[1]
    s = np.clip(x / R, -1, 1)
    can = np.mod((np.degrees(np.arcsin(s)) + deg) / 360 * 2048, 2048)
    wall = np.mod((np.degrees(np.arctan(x / 500)) - 0.15 * deg) / 360 * 4096, 4095)
    yy = np.repeat(y[:, None], W, axis=1).astype(np.float32)
    a = cv2.remap(CAN, np.repeat(can[None].astype(np.float32), H, axis=0), yy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    b = cv2.remap(WALL, np.repeat(wall[None].astype(np.float32), H, axis=0), yy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    im = np.where(np.abs(x)[None] < R, a, 0.5 * b + 20)
    if blur:
        im = cv2.blur(im, (blur, 1))
    return cv2.cvtColor(im.astype(np.uint8), cv2.COLOR_GRAY2BGR)


class Videos(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name

    def video(self, images, name="vídeo ñ.mp4"):
        path = os.path.join(self.dir, name)
        out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 30, (W, H))
        self.assertTrue(out.isOpened())
        for im in images:
            out.write(im)
        out.release()
        return path

    def test_una_vuelta_a_ritmo_constante(self):
        deg = np.linspace(0, 360, 300)
        r = F.select(self.video(view(d) for d in deg))
        self.assertEqual(r.read, 300)
        a = deg[[f.index for f in r.frames]]
        self.assertTrue(20 <= len(a) <= 60, len(a))
        self.assertLess(np.diff(a).max(), 25)                                                # grados entre dos seguidas
        self.assertLess(np.diff(a).max() / np.diff(a).min(), 4)
        self.assertEqual(r.gaps, [])
        self.assertTrue(r.enough)

    def test_pararse_no_repite_fotos_aunque_tiemble_la_mano(self):
        rng = np.random.default_rng(3)
        deg = np.r_[np.linspace(0, 180, 150), np.full(150, 180.0), np.linspace(180, 360, 150)]
        jit = rng.normal(0, 1.5, (450, 2))
        r = F.select(self.video(view(d, j) for d, j in zip(deg, jit)))
        i = np.array([f.index for f in r.frames])
        self.assertLessEqual(((i > 155) & (i < 295)).sum(), 2)
        self.assertGreaterEqual(len(i), 20)

    def test_ninguna_movida_y_se_queda_con_la_nitida_de_al_lado(self):
        deg = np.linspace(0, 360, 300)
        bad = np.arange(300) % 5 != 0                                                        # cuatro de cada cinco, movidas
        r = F.select(self.video(view(d, blur=9 if b else 0) for d, b in zip(deg, bad)))
        self.assertFalse(bad[[f.index for f in r.frames]].any())
        self.assertGreaterEqual(len(r.frames), 20)
        self.assertEqual(r.gaps, [])

    def test_un_trozo_entero_movido_es_un_hueco_con_su_sitio(self):
        deg = np.linspace(0, 360, 300)
        r = F.select(self.video(view(d, blur=15 if 100 <= i < 180 else 0) for i, d in enumerate(deg)))
        self.assertFalse([f.index for f in r.frames if 100 <= f.index < 180])
        self.assertEqual([g["why"] for g in r.gaps], ["blur"])
        self.assertAlmostEqual(r.gaps[0]["from"], 100 / 30, delta=0.6)
        self.assertAlmostEqual(r.gaps[0]["to"], 180 / 30, delta=0.6)
        self.assertIn("movida", " ".join(r.notes))

    def test_un_corte_se_avisa(self):
        deg = np.r_[np.linspace(0, 120, 100), np.linspace(230, 360, 100)]
        r = F.select(self.video(view(d) for d in deg))
        self.assertEqual([g["why"] for g in r.gaps], ["cut"])
        self.assertAlmostEqual(r.gaps[0]["to"], 100 / 30, delta=0.5)

    def test_camara_quieta(self):
        r = F.select(self.video(view(10) for _ in range(60)))
        self.assertEqual(len(r.frames), 1)
        self.assertFalse(r.enough)
        self.assertIn("casi no se mueve", r.notes[0])

    def test_guardar_y_no_pisar(self):
        path = self.video(view(d) for d in np.linspace(0, 120, 90))
        out = os.path.join(self.dir, "fotos ñ")
        seen = []
        r = F.extract(path, out, progress=seen.append)
        self.assertEqual(sorted(os.listdir(out)), sorted(os.path.basename(f.path) for f in r.frames))
        self.assertEqual(seen, sorted(seen))
        self.assertAlmostEqual(seen[-1], 1)
        f = r.frames[3]
        im = cv2.imdecode(np.fromfile(f.path, np.uint8), 1)
        self.assertEqual(im.shape, (H, W, 3))
        true = view(np.linspace(0, 120, 90)[f.index])
        other = view(np.linspace(0, 120, 90)[f.index + 3])
        err = lambda a: np.abs(im.astype(float) - a).mean()                                  # noqa: E731
        self.assertLess(err(true), 0.5 * err(other))                                         # es ese fotograma, no el de al lado
        with self.assertRaises(F.VideoError):
            F.extract(path, out)

    def test_cancelar_no_deja_nada_a_medias(self):
        path = self.video(view(d) for d in np.linspace(0, 120, 90))
        out = os.path.join(self.dir, "x")
        n = [0]

        def stop():
            n[0] += 1
            return n[0] > 130                                                                # ya guardando
        with self.assertRaises(F.Cancelled):
            F.extract(path, out, cancelled=stop)
        self.assertEqual(os.listdir(out), [])

    def test_archivos_malos(self):
        bad = os.path.join(self.dir, "malo.mp4")
        with open(bad, "wb") as f:
            f.write(b"no es un video" * 100)
        for p in (bad, os.path.join(self.dir, "no_existe.mp4")):
            with self.assertRaises(F.VideoError):
                F.select(p)


class Pick(unittest.TestCase):
    def test_nunca_mas_del_tope(self):
        way = np.linspace(0, 100, 5000)
        i, gaps = F.pick(np.arange(5000) / 30, np.ones(5000), way)
        self.assertLessEqual(len(i), F.MOST)
        self.assertEqual(gaps, [])

    def test_correr_deja_hueco(self):
        way = np.r_[np.linspace(0, 1, 100), np.linspace(1.6, 2.6, 100)]
        _i, gaps = F.pick(np.arange(200) / 30, np.ones(200), way)
        self.assertEqual([g["why"] for g in gaps], ["fast"])


if __name__ == "__main__":
    unittest.main()
