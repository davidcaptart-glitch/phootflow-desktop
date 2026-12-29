"""Unir, restar y quedarse con lo común con las aristas exactas (numpy + `manifold3d`, Apache-2.0; sin Qt).

    available()                      # ¿está la librería y carga en este equipo?
    why(m)                           # por qué con esa malla no se puede; vacío si se puede
    merge(a, b, "cut")               # (malla nueva, de cuál era cada triángulo, cuál era en la suya)

Los triángulos que no toca el corte se quedan como estaban; los que toca se parten justo por la línea. Cada uno nuevo sabe de cuál sale, y por eso
conserva su color sin buscarlo. Sin la librería, o con una malla que no está cerrada, `sculpt.cut.merge` sigue haciéndolo con triángulos parejos: se
dice y se elige, nunca se arregla la malla a escondidas.
"""
from __future__ import annotations

import functools

import numpy as np

OPEN = "tiene huecos o caras del revés, y así no hay un corte exacto"
OP = {"add": "__add__", "cut": "__sub__", "common": "__xor__"}


@functools.lru_cache(1)
def _lib():
    try:
        import manifold3d
        manifold3d.Manifold.cube([1, 1, 1]).volume()
        return manifold3d
    except Exception:                      # noqa: BLE001 — no está, o Windows no la deja cargar: lo de siempre
        return None


def available() -> bool:
    return _lib() is not None


def _solid(m: dict, props: np.ndarray | None = None, i: int = 0):
    """La malla para la librería, tal cual; ValueError si no es un sólido."""
    lib, t = _lib(), np.asarray(m["tri"])
    v = np.asarray(m["pos"], float) if props is None else np.column_stack([m["pos"], props])
    if not len(t) or not np.isfinite(v).all():
        raise ValueError(OPEN)
    kw = {} if props is None else {"run_index": np.array([0, 3 * len(t)], np.uint64), "run_original_id": np.array([i], np.uint32), "face_id": np.arange(len(t), dtype=np.uint64)}
    try:
        s = lib.Manifold(lib.Mesh64(np.ascontiguousarray(v), np.ascontiguousarray(t.astype(np.uint64)), **kw))
        ok = not s.is_empty() and s.volume() > 0
    except Exception as e:                 # noqa: BLE001 — cada versión lo avisa a su manera
        raise ValueError(OPEN) from e
    if not ok:
        raise ValueError(OPEN)
    return s


def why(m: dict) -> str:
    try:
        _solid(m)
        return ""
    except ValueError as e:
        return str(e)


def merge(a: dict, b: dict, op: str) -> tuple[dict, np.ndarray, np.ndarray]:
    """`op`: «add», «cut» o «common». Lleva `rest`, `mask` y `side`; la cara que deja la otra al restar no lleva ni máscara ni nada esculpido."""
    first = _lib().Manifold.reserve_ids(2)
    x = _solid(a, np.column_stack([a["rest"], a["mask"]]), first)
    y = _solid(b, np.column_stack([b["pos"], np.zeros(len(b["pos"]))] if op == "cut" else [b["rest"], b["mask"]]), first + 1)
    g = getattr(x, OP[op])(y).to_mesh64()
    v, t = np.asarray(g.vert_properties), np.asarray(g.tri_verts).astype(np.int64)
    if not len(t):
        raise ValueError("No queda nada: una tapa del todo a la otra" if op == "cut" else "Esas partes no se tocan")
    runs = np.asarray(g.run_index).astype(np.int64) // 3
    of = np.repeat(np.asarray(g.run_original_id).astype(np.int64) - first, np.diff(runs))
    face = np.asarray(g.face_id).astype(np.int64)
    if op == "cut" and not of.any():
        raise ValueError("No se tocan: mete una parte en la otra y vuelve a probar")
    same = np.arange(len(v))                                          # en el canto, un punto con los datos de cada una: aquí es uno solo
    same[np.asarray(g.merge_from_vert).astype(np.int64)] = np.asarray(g.merge_to_vert).astype(np.int64)
    while (same != same[same]).any():
        same = same[same]
    ids, t = np.unique(same[t], return_inverse=True)
    v, t = v[ids], t.reshape(-1, 3)
    side = np.where(of == 0, a["side"][np.where(of == 0, face, 0)], b["side"][np.where(of == 1, face, 0)]).astype(np.uint8)
    ka, kb = (x["patch"].astype(np.int64) if x.get("patch") is not None else np.zeros(len(x["tri"]), np.int64) for x in (a, b))
    patch = np.where(of == 0, ka[np.where(of == 0, face, 0)], 256 + kb[np.where(of == 1, face, 0)])      # de qué trozo es cada cara: entre dos, la arista es viva
    patch = np.unique(patch, return_inverse=True)[1].reshape(-1)
    p, rest = v[:, :3].copy(), v[:, 3:6].copy()
    still = np.abs(p - rest).max(axis=1) < 1e-9 * np.ptp(p, axis=0).max()    # un punto nuevo entre otros sin esculpir tampoco está esculpido
    rest[still] = p[still]
    return {"pos": p, "rest": rest, "mask": np.clip(v[:, 6], 0, 1), "tri": t, "side": side,
            "patch": np.minimum(patch, 255).astype(np.uint8)}, of, face
