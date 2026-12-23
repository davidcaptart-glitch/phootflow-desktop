"""«Crear en 3D con IA»: la red escrita a mano, el modelo y la limpieza de la figura. Sin el modelo real ni red."""
import hashlib
import io
import os
import pickle
import tempfile
import unittest
import zipfile
from unittest import mock

import cv2
import numpy as np

from ai_core import onnx_graph as OG
from ai_core import triposr as T
from sculpt import ai as A
from sculpt import doc as D
from sculpt import mesh as M
from sculpt import progress as P


class _Global:
    """Escribe en el pickle una función de PyTorch sin tener PyTorch."""
    def __init__(self, module, name):
        self.line = f"c{module}\n{name}\n".encode()


def _ckpt(path, arrays, bad=False):
    """Un .ckpt como los de PyTorch, a mano."""
    out = [b"\x80\x02}("]
    for i, (k, a) in enumerate(arrays.items()):
        st = np.cumprod([1, *a.shape[::-1]])[:-1][::-1]
        s = lambda t: b"X" + len(t).to_bytes(4, "little") + t.encode()  # noqa: E731
        num = lambda v: b"J" + int(v).to_bytes(4, "little", signed=True)  # noqa: E731
        out += [s(k), _Global("torch._utils", "_rebuild_tensor_v2").line, b"((", s("storage"), _Global("torch", "FloatStorage").line, s(str(i)), s("cpu"),
                num(a.size), b"tQ", num(0), b"(", *map(num, a.shape), b"t(", *map(num, st), b"t\x89", b"}tR"]
    data = pickle.dumps(os.getcwd) if bad else b"".join(out) + b"u."
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("model/data.pkl", data)
        for i, a in enumerate(arrays.values()):
            z.writestr(f"model/data/{i}", a.astype("<f4").tobytes())


class TestRed(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "m.ckpt")

    def test_lee_los_pesos_sin_pytorch(self):
        want = {"a.weight": np.arange(24.0).reshape(2, 3, 4), "b": np.float32([1.5, -2])}
        _ckpt(self.path, want)
        got = T.weights(self.path)
        for k, a in want.items():
            np.testing.assert_array_equal(got[k], a)
        del got

    def test_no_ejecuta_lo_que_traiga_el_archivo(self):
        _ckpt(self.path, {}, bad=True)
        with self.assertRaises(T.BadModel):
            T.weights(self.path)

    def test_archivo_a_medias_o_de_otra_cosa(self):
        with open(self.path, "wb") as f:
            f.write(b"PK\x03\x04 cortado")
        with self.assertRaises(T.BadModel):
            T.weights(self.path)
        _ckpt(self.path, {"otra": np.zeros(3)})
        with self.assertRaisesRegex(T.BadModel, "no es el de TripoSR"):
            T.TripoSR(self.path)

    def test_grafo_a_mano(self):
        import onnxruntime as ort
        g = OG.Graph(["x", "w", "b"], ["y"])
        g("Add", [g("Gemm", ["x", "w", "b"], transB=1), g.const([10.0])], "y")
        x, w, b = np.random.default_rng(0).normal(size=(5, 3)).astype("f4"), np.ones((2, 3), "f4"), np.float32([1, 2])
        y = ort.InferenceSession(g.model(), providers=["CPUExecutionProvider"]).run(None, {"x": x, "w": w, "b": b})[0]
        np.testing.assert_allclose(y, x @ w.T + b + 10, atol=1e-5)

    def test_atencion_de_una_capa(self):
        """La capa cruzada, contra la misma cuenta hecha con numpy."""
        import onnxruntime as ort
        g = OG.Graph(["q", "k"], ["y"])
        g("Identity", [T._attend(g, "q", "k", "k", 2, 8)], "y")
        r = np.random.default_rng(1)
        q, k = r.normal(size=(4, 8)).astype("f4"), r.normal(size=(6, 8)).astype("f4")
        y = ort.InferenceSession(g.model(), providers=["CPUExecutionProvider"]).run(None, {"q": q, "k": k})[0]
        Q, K = q.reshape(4, 2, 4).transpose(1, 0, 2), k.reshape(6, 2, 4).transpose(1, 0, 2)
        w = np.exp(Q @ K.transpose(0, 2, 1) / 2)
        np.testing.assert_allclose(y, ((w / w.sum(-1, keepdims=True)) @ K).transpose(1, 0, 2).reshape(4, 8), atol=1e-5)

    def test_campo_por_planos_igual_que_punto_a_punto(self):
        import onnxruntime as ort
        r, net = np.random.default_rng(2), T.TripoSR.__new__(T.TripoSR)
        g, names = T._mlp()
        net._run = [None, None, ort.InferenceSession(g.model(), providers=["CPUExecutionProvider"])]
        net._first = r.normal(size=(64, 120)).astype("f4") * 0.1, r.normal(size=64).astype("f4")
        net._mlp = {n: (r.normal(size=((4 if ".18." in n else 64), 64)) * 0.2 if n.endswith("weight") else np.zeros(4 if ".18." in n else 64)).astype("f4") for n in names}
        code, n = r.normal(size=(3, 40, 64, 64)).astype("f4"), 18
        with mock.patch.object(T, "NEAR", 1e9), mock.patch.object(T, "CHUNK", 1000):
            f = net.field(code, n)
        ax = np.linspace(-T.RADIUS, T.RADIUS, n)
        p = np.stack(np.meshgrid(ax, ax, ax, indexing="ij"), -1).reshape(-1, 3)
        np.testing.assert_allclose(f.reshape(-1), net.query(code, p)[:, 0], atol=1e-4)


class Net:
    """Hace de TripoSR: un muñeco con cabeza, cuerpo, un pie suelto, una mota y un hueco dentro. Mira hacia +X, con Z arriba."""
    BALLS = ((0.3, (0, 0, 0.25)), (0.25, (0.0, 0, -0.2)), (0.07, (0.0, 0.2, -0.55)), (0.012, (0.5, 0.5, 0.5)))

    def encode(self, rgb, tick):
        self.rgb = rgb
        for i in range(4):
            tick(i / 4)
        return None

    def field(self, code, res, tick):
        ax = np.linspace(-T.RADIUS, T.RADIUS, res)
        p = np.stack(np.meshgrid(ax, ax, ax, indexing="ij"), -1)
        f = np.max([r - np.linalg.norm(p - c, axis=-1) for r, c in self.BALLS], axis=0)
        nose = 0.06 - np.linalg.norm(p - [0.3, 0, 0.25], axis=-1)
        f = np.maximum(f, nose)
        return np.minimum(f, np.linalg.norm(p - [0, 0, 0.25], axis=-1) - 0.1).astype("f4") * 20

    def colours(self, code, p):
        return np.tile([0.0, 0.0, 1.0], (len(p), 1))


def _drawing(n=400):
    """Lo que se ve de ese muñeco: rojo, sobre transparente."""
    y, x = np.mgrid[0:n, 0:n]
    k, out = n / 2 / np.tan(A.FOV / 2), np.zeros((n, n), bool)
    for r, (d, u, v) in Net.BALLS[:3]:
        z = A.CAMERA - d
        out |= (x - n / 2 - u / z * k) ** 2 + (y - n / 2 + v / z * k) ** 2 < (r / z * k) ** 2
    return np.dstack([np.where(out[..., None], [220, 30, 30], 255), out * 255]).astype(np.uint8)


def _seen_colours(d):
    """El color de la textura en el centro de cada triángulo (RGB 0..1)."""
    lay = d["layers"][0]
    im = cv2.imdecode(np.frombuffer(lay["tex"], np.uint8), cv2.IMREAD_COLOR)
    c = (lay["mesh"]["uvc"].mean(axis=1) * im.shape[1::-1]).astype(int)
    return im[c[:, 1], c[:, 0], ::-1] / 255


class TestFigura(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with mock.patch.object(A, "RES", 96):
            rgba = _drawing().astype(np.float32) / 255
            cls.net, cls.log = Net(), []
            with P.watching(lambda v, n: cls.log.append((v, n))):
                cls.got = A.make({"rgba": rgba, "name": "Muñeco", "notes": []}, height=80, target=4000, net=cls.net)
        cls.d = A.layer(cls.got)
        cls.m = cls.d["layers"][0]["mesh"]

    def test_limpia_de_pie_y_a_su_tamano(self):
        p, t = self.m["pos"], self.m["tri"]
        r = M.report(p, t)
        self.assertTrue(r["closed"])
        self.assertEqual((r["cuts"], len(t)), (0, 4000))
        self.assertEqual(M.components(t, len(p))[0], 2, "el pie suelto se queda; la mota y el hueco de dentro, no")
        self.assertAlmostEqual(np.ptp(p, axis=0)[1], 80, places=6)
        self.assertGreater(np.abs(p[:, 0]).max(), 10)
        nose = p[p[:, 2].argmax()]
        self.assertGreater(nose[1], 0, "la nariz, delante y arriba")
        self.assertGreater(p[p[:, 1].argmin(), 0], 5, "el pie, a la derecha como en la imagen")

    def test_dice_lo_que_se_inventa(self):
        self.assertTrue(0.25 < self.d["seen"] < 0.55, self.d["seen"])
        self.assertIn("inventado", self.d["notes"][-1])
        self.assertTrue(any("mota" in n for n in self.d["notes"]))
        self.assertTrue(any("2 trozos" in n for n in self.d["notes"]))
        self.assertEqual(A.told({"kind": "mesh"}), "")

    def test_color_de_la_imagen_delante_y_de_la_red_detras(self):
        n, c = M.normals(self.m["pos"], self.m["tri"])[self.m["tri"]].mean(axis=1), _seen_colours(self.d)
        front, back = c[n[:, 2] > 0.9].mean(axis=0), c[n[:, 2] < -0.5].mean(axis=0)
        np.testing.assert_allclose(front, [220 / 255, 30 / 255, 30 / 255], atol=0.05)
        np.testing.assert_allclose(back, [0, 0, 1], atol=0.02)

    def test_lo_que_se_elige_antes_de_quedarsela(self):
        a, b = A.layer(self.got, front=False), A.layer(self.got, smooth=False)
        np.testing.assert_allclose(_seen_colours(a), np.tile([0, 0, 1], (4000, 1)), atol=0.01, err_msg="sin tu dibujo, solo los colores de la IA")
        p, q, t = self.m["pos"], b["layers"][0]["mesh"]["pos"], self.m["tri"]
        self.assertTrue(M.closed(t) and M.report(p, t)["cuts"] == 0)
        self.assertLess(np.abs(p - q).max(), 3, "alisar no cambia la figura")
        self.assertLess(abs(M.volume(p, t) / M.volume(q, t) - 1), 0.03, "ni la encoge")

    def test_muchos_puntos_en_la_imagen(self):
        from sculpt.atlas import sample
        im = np.arange(12, dtype=np.float32).reshape(3, 4)
        x = np.tile([0.5, 2.0], 40_000)
        np.testing.assert_allclose(sample(im, x, np.ones(80_000)), 4 + x)

    def test_avanza_sin_volver_atras_y_se_para(self):
        v = [a for a, _n in self.log]
        self.assertEqual(v, sorted(v))
        self.assertEqual(v[-1], 1.0)

        def stop(v, n):
            if v > 0.1:
                raise P.Cancelled
        with P.watching(stop), self.assertRaises(P.Cancelled):
            A.figure({"rgba": _drawing() / np.float32(255), "name": "", "notes": []}, net=Net())

    def test_si_no_encaja_no_pinta_encima(self):
        with mock.patch.object(A, "RES", 64):
            rgba = np.zeros((200, 200, 4), np.float32)
            rgba[90:110] = 1
            c = A.figure({"rgba": rgba, "name": "", "notes": []}, target=2000, net=Net())
        c = _seen_colours(c)
        np.testing.assert_allclose(c, np.tile([0, 0, 1], (len(c), 1)), atol=0.01)

    def test_entra_en_la_figura_y_se_sabe_que_es_de_la_ia(self):
        model = D.Model(D.new_doc())
        pid, = model.add_models(self.d)
        own = D.get(D.normalize(model.doc), pid)["own"]
        self.assertEqual(own["ai"]["tool"], "TripoSR")
        self.assertIn("%", A.told(own))
        model.set_mesh(pid, model.mesh(pid))
        self.assertIn("ai", D.get(model.doc, pid)["own"], "remallar no lo olvida")


class TestImagen(unittest.TestCase):
    def test_recorta_y_centra(self):
        im = np.zeros((300, 500, 4), np.uint8)
        im[50:250, 300:400] = [10, 200, 10, 255]
        p = A.picture(im)
        a = p["rgba"][..., 3] > 0.5
        ys, xs = np.nonzero(a)
        self.assertEqual(p["rgba"].shape[0], p["rgba"].shape[1])
        self.assertAlmostEqual((np.ptp(ys) + 1) / len(a), A.FILL, delta=0.01)
        self.assertAlmostEqual((ys.min() + ys.max()) / 2, len(a) / 2, delta=1.5)
        self.assertTrue(any("pequeña" in n for n in p["notes"]))

    def test_sin_fondo_transparente_lo_quita(self):
        im = np.full((300, 300, 3), 245, np.uint8)
        im[60:240, 100:200] = [30, 60, 160]
        with mock.patch("product.cutout.model_ready", return_value=False):
            p = A.picture(im)
        self.assertTrue(any("sin IA" in n for n in p["notes"]))
        self.assertAlmostEqual((p["rgba"][..., 3] > 0.5).sum(), 180 * 100, delta=1500)

    def test_avisa_o_dice_que_no(self):
        im = np.zeros((300, 300, 4), np.uint8)
        im[200:, 100:200] = 255
        self.assertTrue(any("abajo" in n for n in A.picture(im)["notes"]))
        for bad in (np.zeros((300, 300, 4), np.uint8), np.zeros((8, 8, 3), np.uint8)):
            with self.assertRaises(ValueError):
                A.picture(bad)
        with self.assertRaisesRegex(ValueError, "leer"):
            A.picture(__file__)


class _Answer(io.BytesIO):
    status = 200


class TestModelo(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.data = os.urandom(3 << 20)
        old = A._S["dir"]
        A.configure(self.dir.name)
        self.addCleanup(lambda: A.configure(old))
        for k, v in (("MODEL_SIZE", len(self.data)), ("MODEL_SHA256", hashlib.sha256(self.data).hexdigest())):
            p = mock.patch.object(A, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.asked = []

    def _serve(self, data=None, cut=None, resume=True):
        def urlopen(req, timeout=0):
            at = int(req.get_header("Range", "bytes=0-")[6:-1])
            self.asked.append(at)
            r = _Answer((data or self.data)[at if resume else 0:cut])
            r.status = 206 if at and resume else 200
            return r
        return mock.patch("net.urlopen", urlopen)

    def test_sigue_por_donde_iba(self):
        with self._serve(cut=1 << 20), self.assertRaisesRegex(RuntimeError, "cortado"):
            A.ensure_model()
        self.assertFalse(A.model_ready())
        got = []
        with self._serve():
            A.ensure_model(lambda a, b: got.append(a / b))
        self.assertEqual(self.asked, [0, 1 << 20])
        self.assertTrue(A.model_ready())
        self.assertEqual(got[-1], 1.0)

    def test_si_el_servidor_no_sabe_seguir_empieza(self):
        with self._serve(cut=1 << 20), self.assertRaises(RuntimeError):
            A.ensure_model()
        with self._serve(resume=False):
            A.ensure_model()
        self.assertTrue(A.model_ready())

    def test_otro_contenido_no_vale(self):
        with self._serve(data=bytes(len(self.data))), self.assertRaisesRegex(RuntimeError, "SHA-256"):
            A.ensure_model()
        self.assertEqual(os.listdir(self.dir.name), [])

    def test_sin_modelo_o_sin_memoria_se_dice(self):
        with self.assertRaises(A.ModelMissing):
            A._net()
        with mock.patch.object(A, "model_ready", return_value=True), mock.patch.object(A, "_free_gb", return_value=1.0), self.assertRaises(MemoryError):
            A._net()


if __name__ == "__main__":
    unittest.main()
