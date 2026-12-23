"""Desplegar una malla en un plano y pintar en él (numpy + OpenCV, sin Qt). Lo usan `skin` (pintar) y `ai` (la textura de una figura).

`unfold` la reparte en trozos que miran hacia el mismo lado, sin que ninguno pise a otro. `pixels` dice qué px caen en cada triángulo.
"""
from __future__ import annotations

import cv2
import numpy as np

from . import mesh as M
from .progress import beat

PAD = 3


def sample(im: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """La imagen en esos sitios (px, con decimales; los centros, en los enteros), de lado a lado por tandas: OpenCV no admite filas largas."""
    out = np.empty((len(x), *im.shape[2:]), im.dtype)
    for s in range(0, len(x), 30_000):
        q = np.asarray(x[s:s + 30_000], np.float32)[None], np.asarray(y[s:s + 30_000], np.float32)[None]
        out[s:s + 30_000] = cv2.remap(im, *q, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
    return out


# ------------------------------------------------------------------ desplegar
def pairs(t: np.ndarray) -> np.ndarray:
    """Las parejas de triángulos que comparten un lado."""
    n = int(t.max()) + 1
    e = np.sort(np.stack([t, np.roll(t, -1, axis=1)], axis=2).reshape(-1, 2), axis=1)
    k = e[:, 0].astype(np.int64) * n + e[:, 1]
    o = np.argsort(k, kind="stable")
    same = k[o][1:] == k[o][:-1]
    return np.column_stack([o[:-1][same], o[1:][same]]) // 3


def _pieces(pairs: np.ndarray, label: np.ndarray) -> np.ndarray:
    """El trozo de cada triángulo: los vecinos con la misma etiqueta van juntos."""
    q = pairs[label[pairs[:, 0]] == label[pairs[:, 1]]]
    return M.components(np.column_stack([q, q[:, 1]]), len(label))[1] if len(q) else np.arange(len(label))


def _faces_to(p: np.ndarray, t: np.ndarray, pairs: np.ndarray) -> np.ndarray:
    """Hacia cuál de los seis lados se proyecta cada triángulo, con las motas absorbidas por sus vecinos."""
    n = M.face_normals(p, t)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
    six = np.concatenate([n, -n], axis=1)
    soft = M.normals(p, t)[t].sum(axis=1)
    lab = np.where(np.arange(6) == np.concatenate([soft, -soft], axis=1).argmax(axis=1)[:, None], six, -1).max(axis=1)
    lab = np.where(lab > 0.35, np.concatenate([soft, -soft], axis=1).argmax(axis=1), six.argmax(axis=1))
    a, b = np.concatenate([pairs, pairs[:, ::-1]]).T
    for _ in range(6):
        votes = np.bincount(a * 6 + lab[b], minlength=6 * len(t)).reshape(-1, 6) + 0.5 * (np.arange(6) == lab[:, None])
        new = np.where(six > 0.35, votes, -1).argmax(axis=1)
        if np.array_equal(new, lab):
            break
        lab = new
    return lab


_AXES = np.array([[2, 1], [0, 2], [0, 1]])   # hacia ±X, ±Y y ±Z: qué ejes son el ancho y el alto


def pixels(c: np.ndarray, wide: int):
    """Los px con el centro dentro de cada triángulo, por tandas: (triángulo, px, baricéntricas). `c`: esquinas en px (n, 3, 2)."""
    lo, hi = np.ceil(c.min(axis=1) - 0.5).astype(np.int64), np.floor(c.max(axis=1) - 0.5).astype(np.int64)
    cnt = np.clip(hi - lo + 1, 0, None)
    num = cnt.prod(axis=1)
    ids = np.nonzero(num)[0]
    ends = np.searchsorted(np.cumsum(num[ids]), np.arange(4_000_000, num.sum() + 4_000_000, 4_000_000), "right")
    for part in np.split(ids, np.unique(ends[ends < len(ids)])):
        beat()
        f = np.repeat(part, num[part])
        k = np.arange(len(f)) - np.repeat(np.cumsum(num[part]) - num[part], num[part])
        x, y = lo[f, 0] + k % cnt[f, 0], lo[f, 1] + k // cnt[f, 0]
        q, X, Y = c[f], x + 0.5, y + 0.5
        w = np.stack([(q[:, (i + 1) % 3, 0] - X) * (q[:, (i + 2) % 3, 1] - Y) - (q[:, (i + 1) % 3, 1] - Y) * (q[:, (i + 2) % 3, 0] - X) for i in range(3)], axis=1)
        s = w.sum(axis=1)
        w = w / np.where(np.abs(s) < 1e-300, 1.0, s)[:, None]
        ok = (np.abs(s) > 1e-300) & (w > -1e-9).all(axis=1)
        yield f[ok], (y * wide + x)[ok], w[ok]


def unfold(p: np.ndarray, t: np.ndarray, k: float) -> tuple[np.ndarray, int, int]:
    """(px de cada esquina, ancho, alto) con `k` px por unidad. Ningún trozo pisa a otro ni se pisa a sí mismo."""
    from .bring import _shelves
    near = pairs(t)
    lab = _faces_to(p, t, near)
    c = np.empty((len(t), 3, 2))
    for ax in range(3):
        f = lab % 3 == ax
        c[f] = p[t[f]][..., _AXES[ax]] * k
    of = _pieces(near, lab)
    for turn in range(8):
        beat()
        n = int(of.max()) + 1
        lo, hi = np.full((n, 2), np.inf), np.full((n, 2), -np.inf)
        np.minimum.at(lo, of, c.min(axis=1))
        np.maximum.at(hi, of, c.max(axis=1))
        size = np.ceil(hi - lo).astype(int) + 1
        spots, w, h = _shelves([(int(b), int(a)) for a, b in size], PAD)
        out = c - lo[of][:, None] + (np.array(spots) + PAD)[of][:, None]
        if turn == 7:
            break
        first, bad = np.full(w * h, -1, np.int64), []      # quién llega primero a cada px; los demás, a otro trozo
        for f, at, bar in pixels(out, w):
            inner = bar.min(axis=1) > 1e-6
            f, at = f[inner], at[inner]
            u, i = np.unique(at, return_index=True)
            free = first[u] < 0
            first[u[free]] = f[i[free]]
            bad.append(f[first[at] != f])
        bad = np.unique(np.concatenate(bad)) if bad else []
        if not len(bad):
            break
        apart = np.zeros(len(t), np.int64)
        apart[bad] = 1
        of = _pieces(near, of * 2 + apart)
    return out, w, h


# ------------------------------------------------------------------ pintar
def picture(model, pid: str) -> np.ndarray | None:
    sha = model.paint(pid)[0]
    return None if sha is None else cv2.imdecode(np.frombuffer(model.textures[sha], np.uint8), cv2.IMREAD_COLOR)


def under(p: dict, m: dict, uv: np.ndarray, f: np.ndarray, bar: np.ndarray, im) -> np.ndarray:
    """Lo que hay debajo de lo pintado (BGR 0..1) en esos sitios: el dibujo o el color de la parte."""
    out = np.tile(np.array([int(p["color"][i:i + 2], 16) / 255 for i in (5, 3, 1)], np.float32), (len(f), 1))
    if im is None:
        return out
    on = np.ones(len(f), bool) if p["back_paint"] == "drawing" else m["side"][f] != 1
    c = m["uvc"][f[on]] if m.get("uvc") is not None else uv[m["tri"][f[on]]]
    at = np.einsum("ij,ijk->ik", bar[on], c) * im.shape[1::-1] - 0.5
    out[on] = sample(im, *at.T).astype(np.float32) / 255
    return out


def base_at(model, pid: str, f: np.ndarray, bar: np.ndarray) -> np.ndarray:
    """El color de debajo de lo pintado (RGB 0..1) en los triángulos `f`, con sus baricéntricas."""
    from .doc import get
    return under(get(model.doc, pid), model.mesh(pid), model.uv(pid), f, bar, picture(model, pid))[:, ::-1]
