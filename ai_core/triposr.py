"""TripoSR (imagen → figura 3D) con onnxruntime, sin PyTorch (sin Qt).

    net = TripoSR(ruta_de_model.ckpt)
    code = net.encode(rgb, tick)              # rgb 0..1, 512 × 512, fondo gris 0,5
    f = net.field(code, 256, tick)            # > 0 dentro; [x, y, z] en ±RADIUS
    c = net.colours(code, puntos)             # sRGB 0..1

Red de Tripo AI y Stability AI (github.com/VAST-AI-Research/TripoSR, MIT; pesos MIT). Los pesos se leen tal cual del archivo
original, sin ejecutar nada de lo que traiga (`weights`), y se dan a cada capa como datos: la red se escribe aquí
(`onnx_graph`), una capa cada vez, así que se puede parar entre una y otra. El campo es el logaritmo de la densidad: la
superficie sale lisa, sin las estrías de interpolar la densidad.
"""
from __future__ import annotations

import io
import math
import os
import pickle
import struct
import zipfile

import numpy as np

from ai_core.onnx_graph import Graph

SIDE, RADIUS = 512, 0.87
LEVEL = 1.0 + math.log(25.0)          # la densidad 25 de TripoSR, en logaritmo
MEAN, STD = np.float32([0.485, 0.456, 0.406]), np.float32([0.229, 0.224, 0.225])
_MS = "com.microsoft"
COARSE, NEAR, CHUNK = 4, 4.0, 1 << 18
_TYPES = {"FloatStorage": np.float32, "HalfStorage": np.float16, "LongStorage": np.int64}


class BadModel(ValueError):
    """El archivo de pesos no es el de TripoSR, o está a medias."""


class _Reader(pickle.Unpickler):
    """Solo sabe hacer tablas de números: cualquier otra cosa del archivo es un error."""
    def __init__(self, f, storage):
        super().__init__(f)
        self._storage = storage

    def find_class(self, module, name):
        if (module, name) == ("torch._utils", "_rebuild_tensor_v2"):
            return _tensor
        if (module, name) == ("collections", "OrderedDict"):
            return dict
        if module == "torch" and name in _TYPES:
            return _TYPES[name]
        raise BadModel(f"El archivo de pesos trae algo que no son pesos ({module}.{name})")

    def persistent_load(self, pid):
        return self._storage(pid[2], pid[1])


def _tensor(storage, offset, size, stride, *_rest):
    n = int(np.prod(size, dtype=np.int64))
    want, k = [], 1
    for s in reversed(size):
        want.insert(0, k)
        k *= s
    if any(a != b for a, b, s in zip(stride, want, size) if s > 1):
        raise BadModel("Los pesos vienen en un orden que no se conoce")
    return storage[offset:offset + n].reshape(size)


def weights(path: str) -> dict[str, np.ndarray]:
    """Los pesos de un .ckpt de PyTorch, mirados en el disco sin copiarlos."""
    try:
        with zipfile.ZipFile(path) as z, open(path, "rb") as f:
            names = {i.filename.split("/", 1)[-1]: i for i in z.infolist()}

            def storage(key, dtype):
                i = names[f"data/{key}"]
                if i.compress_type != zipfile.ZIP_STORED:
                    raise BadModel("Los pesos vienen comprimidos")
                f.seek(i.header_offset + 26)
                a, b = struct.unpack("<HH", f.read(4))
                return np.memmap(path, dtype, "r", i.header_offset + 30 + a + b, (i.file_size // np.dtype(dtype).itemsize,))
            return _Reader(io.BytesIO(z.read(names["data.pkl"])), storage).load()
    except BadModel:
        raise
    except (OSError, KeyError, zipfile.BadZipFile, pickle.UnpicklingError, ValueError, TypeError, EOFError) as e:
        raise BadModel(f"No se puede leer el modelo ({type(e).__name__}): puede estar a medias") from e


def _linear(g, x, name, bias=True):
    return g("Gemm", [x, name + ".weight"] + ([name + ".bias"] if bias else []), transB=1)


def _attend(g, q, k, v, heads, width):
    q, k, v = (g.shape(a, 1, -1, width) for a in (q, k, v))
    return g.shape(g("MultiHeadAttention", [q, k, v], domain=_MS, num_heads=heads), -1, width)


def _norm(g, x, name, eps):
    return g("LayerNormalization", [x, name + ".weight", name + ".bias"], axis=-1, epsilon=eps)


def _wb(*names):
    return [n + s for n in names for s in (".weight", ".bias")]


def _vit():
    names = _wb("layernorm_before", *(f"attention.attention.{k}" for k in ("query", "key", "value")), "attention.output.dense",
                "layernorm_after", "intermediate.dense", "output.dense")
    g = Graph(["x"] + names, ["y"])
    n = _norm(g, "x", "layernorm_before", 1e-12)
    a = _attend(g, *(_linear(g, n, f"attention.attention.{k}") for k in ("query", "key", "value")), 12, 768)
    x = g("Add", ["x", _linear(g, a, "attention.output.dense")])
    h = g("Gelu", [_linear(g, _norm(g, x, "layernorm_after", 1e-12), "intermediate.dense")], domain=_MS)
    g("Add", [x, _linear(g, h, "output.dense")], "y")
    return g, names


def _block():
    names = _wb("norm1", "norm2", "norm3", "attn1.to_out.0", "attn2.to_out.0", "ff.net.0.proj", "ff.net.2")
    names += [f"attn{i}.to_{k}.weight" for i in (1, 2) for k in "qkv"]
    g = Graph(["x", "image"] + names, ["y"])
    x = "x"
    for i in (1, 2):
        n = _norm(g, x, f"norm{i}", 1e-5)
        other = n if i == 1 else "image"
        a = _attend(g, *(_linear(g, n if k == "q" else other, f"attn{i}.to_{k}", False) for k in "qkv"), 16, 1024)
        x = g("Add", [x, _linear(g, a, f"attn{i}.to_out.0")])
    h = _linear(g, _norm(g, x, "norm3", 1e-5), "ff.net.0.proj")
    a, b = g("Split", [h, g.const([4096, 4096], np.int64)], ["left", "gate"], axis=-1)
    g("Add", [x, _linear(g, g("Mul", [a, g("Gelu", [b], domain=_MS)]), "ff.net.2")], "y")
    return g, names


def _mlp():
    names = _wb(*(f"layers.{i}" for i in range(2, 20, 2)))
    g = Graph(["x"] + names, ["y"])
    x = "x"
    for i in range(2, 20, 2):
        x = _linear(g, g("Mul", [x, g("Sigmoid", [x])]), f"layers.{i}")
    g("Identity", [x], "y")
    return g, names


def _bicubic(a: np.ndarray, n: int) -> np.ndarray:
    """Ampliar [m, m, c] a [n, n, c] como PyTorch (Keys con a = −0,75, bordes repetidos)."""
    m, A = len(a), -0.75
    x = (np.arange(n) + 0.5) * m / n - 0.5
    i = np.floor(x).astype(int)
    k = np.zeros((n, m))
    for j in range(-1, 3):
        d = np.abs(x - (i + j))
        w = np.where(d <= 1, (A + 2) * d ** 3 - (A + 3) * d ** 2 + 1, A * d ** 3 - 5 * A * d ** 2 + 8 * A * d - 4 * A)
        np.add.at(k, (np.arange(n), np.clip(i + j, 0, m - 1)), w)
    return np.einsum("ia,jb,abc->ijc", k, k, a).astype(np.float32)


def _nothing(_v):
    pass


class TripoSR:
    def __init__(self, path: str, threads: int = 0):
        import onnxruntime as ort
        w = weights(path)
        try:
            self._embed = {k.split("embeddings.", 1)[1]: v for k, v in w.items() if k.startswith("image_tokenizer.model.embeddings.")}
            self._last = [w["image_tokenizer.model.layernorm." + k] for k in ("weight", "bias")]
            self._planes = w["tokenizer.embeddings"]
            self._ends = {k: w["backbone." + k] for k in ("norm.weight", "norm.bias", "proj_in.weight", "proj_in.bias", "proj_out.weight", "proj_out.bias")}
            self._up = w["post_processor.upsample.weight"], w["post_processor.upsample.bias"]
            self._first = w["decoder.layers.0.weight"], w["decoder.layers.0.bias"]
            graphs = [_vit(), _block(), _mlp()]
            self._vit = [{n: w[f"image_tokenizer.model.encoder.layer.{i}.{n}"] for n in graphs[0][1]} for i in range(12)]
            self._blocks = [{n: w[f"backbone.transformer_blocks.{i}.{n}"] for n in graphs[1][1]} for i in range(16)]
            self._mlp = {n: w["decoder." + n] for n in graphs[2][1]}
        except KeyError as e:
            raise BadModel(f"Este archivo no es el de TripoSR: falta {e}") from e
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads or max(1, (os.cpu_count() or 4) // 2)
        o.enable_cpu_mem_arena = False                       # lo que ocupa una capa se devuelve al acabarla
        o.log_severity_level = 3
        self._run = [ort.InferenceSession(g.model(), o, providers=["CPUExecutionProvider"]) for g, _n in graphs]

    def _pass(self, k: int, feed: dict) -> np.ndarray:
        return self._run[k].run(None, feed)[0]

    def encode(self, rgb: np.ndarray, tick=_nothing) -> np.ndarray:
        """La figura en tres planos [3, 40, 64, 64]. `tick(0..1)` entre capas; para cancelar, que lance."""
        x = (np.asarray(rgb, np.float32) - MEAN) / STD
        n = SIDE // 16
        x = x.reshape(n, 16, n, 16, 3).transpose(0, 2, 4, 1, 3).reshape(n * n, -1)
        x = x @ self._embed["patch_embeddings.projection.weight"].reshape(768, -1).T + self._embed["patch_embeddings.projection.bias"]
        pos = self._embed["position_embeddings"][0]
        x = np.concatenate([self._embed["cls_token"][0] + pos[:1], x + _bicubic(pos[1:].reshape(14, 14, 768), n).reshape(-1, 768)]).astype(np.float32)
        for i, w in enumerate(self._vit):
            tick(0.2 * i / 12)
            x = self._pass(0, {"x": x, **w})
        x = x - x.mean(axis=1, keepdims=True)
        image = (x / np.sqrt((x * x).mean(axis=1, keepdims=True) + 1e-12) * self._last[0] + self._last[1]).astype(np.float32)
        e = self._ends
        t = self._planes.transpose(0, 2, 3, 1).reshape(-1, 1024)
        x = t.reshape(len(t), 32, 32)
        x = x - x.mean(axis=(0, 2), keepdims=True)
        x = (x / np.sqrt((x * x).mean(axis=(0, 2), keepdims=True) + 1e-6)).reshape(t.shape) * e["norm.weight"] + e["norm.bias"]
        x = (x @ e["proj_in.weight"].T + e["proj_in.bias"]).astype(np.float32)
        for i, w in enumerate(self._blocks):
            tick(0.2 + 0.8 * i / 16)
            x = self._pass(1, {"x": x, "image": image, **w})
        x = x @ e["proj_out.weight"].T + e["proj_out.bias"] + t
        up = (x @ self._up[0].reshape(1024, -1)).reshape(3, 32, 32, 40, 2, 2)
        tick(1.0)
        return (up.transpose(0, 3, 1, 4, 2, 5).reshape(3, 40, 64, 64) + self._up[1][:, None, None]).astype(np.float32)

    def _maps(self, code: np.ndarray, axis: np.ndarray) -> list[np.ndarray]:
        """La primera capa, por planos: en una rejilla cada plano se mira una vez y no una por punto."""
        xy = np.meshgrid(self._px(axis), self._px(axis))                                   # [fila = 2.º eje, columna = 1.º]
        w = self._first[0].reshape(64, 3, 40)
        return [(_look(code[k], *xy) @ w[:, k].T).transpose(1, 0, 2).astype(np.float32) for k in range(3)]

    @staticmethod
    def _px(v: np.ndarray) -> np.ndarray:
        return ((np.asarray(v) / RADIUS + 1) * 64 - 1) / 2

    def field(self, code: np.ndarray, res: int, tick=_nothing) -> np.ndarray:
        """El campo en una rejilla de `res`³. Primero uno de cada `COARSE` puntos y luego entero solo cerca de la superficie."""
        maps = self._maps(code, np.linspace(-RADIUS, RADIUS, res))
        maps[2] = maps[2] + self._first[1]

        def look(i, j, k):
            x = maps[0][i, j] + maps[1][i, k] + maps[2][j, k]
            return self._pass(2, {"x": x, **self._mlp})[:, 0] - LEVEL
        at = np.unique(np.append(np.arange(0, res, COARSE), res - 1))
        g = [a.reshape(-1) for a in np.meshgrid(at, at, at, indexing="ij")]
        few = np.concatenate([look(*(a[n:n + CHUNK] for a in g)) for n in range(0, len(g[0]), CHUNK)]).reshape((len(at),) * 3)
        lo, hi = few, few                                 # lo menor y lo mayor de cada bloque y los de alrededor
        for ax in range(3):
            pad = [(0, 0)] * 3
            pad[ax] = (1, 2)
            for op, name in ((np.minimum, "lo"), (np.maximum, "hi")):
                a = np.pad(lo if name == "lo" else hi, pad, mode="edge")
                a = op.reduce([np.take(a, np.arange(n, n + len(at)), axis=ax) for n in range(4)])
                lo, hi = (a, hi) if name == "lo" else (lo, a)
        near = (hi > -NEAR) & (lo < NEAR)
        of = np.minimum(np.arange(res) // COARSE, len(at) - 1)
        out = few[np.ix_(of, of, of)].astype(np.float32)   # lejos basta con saber si está dentro
        ids = np.nonzero(near[np.ix_(of, of, of)].reshape(-1))[0]
        for n in range(0, len(ids), CHUNK):
            tick(n / len(ids))
            i = ids[n:n + CHUNK]
            out.reshape(-1)[i] = look(*np.unravel_index(i, out.shape))
        return out

    def query(self, code: np.ndarray, p: np.ndarray) -> np.ndarray:
        """[densidad en logaritmo − nivel, r, g, b] en cualquier punto."""
        u = self._px(p)
        w = self._first[0].reshape(64, 3, 40)
        x = sum(_look(code[k], u[:, i], u[:, j]) @ w[:, k].T for k, (i, j) in enumerate(((0, 1), (0, 2), (1, 2)))) + self._first[1]
        y = self._pass(2, {"x": x.astype(np.float32), **self._mlp})
        return np.column_stack([y[:, 0] - LEVEL, 1 / (1 + np.exp(-y[:, 1:]))])

    def colours(self, code: np.ndarray, p: np.ndarray) -> np.ndarray:
        return np.concatenate([self.query(code, q)[:, 1:] for q in np.array_split(p, len(p) // 200_000 + 1)])


def _look(plane: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Un plano [c, 64, 64] en (columna, fila), bilineal y con cero fuera."""
    pad = np.pad(plane, ((0, 0), (1, 1), (1, 1)))
    i, j = np.clip(np.floor(x).astype(int), -1, 63), np.clip(np.floor(y).astype(int), -1, 63)
    u, v = (x - i)[..., None], (y - j)[..., None]
    p = pad.transpose(1, 2, 0)
    i, j = i + 1, j + 1
    return (p[j, i] * (1 - u) + p[j, i + 1] * u) * (1 - v) + (p[j + 1, i] * (1 - u) + p[j + 1, i + 1] * u) * v
