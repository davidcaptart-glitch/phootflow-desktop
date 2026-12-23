"""El color pintado, hecho textura: así llega a RENDER y a cualquier programa (numpy + OpenCV, sin Qt).

    baked(model, pid)  →  (huella del PNG, uv de cada esquina) o None si la parte no lleva color pintado

Lo pintado es un color por punto (`col`: r, g, b y cuánto tapa, 0..1) encima del dibujo o del color de la parte, que siguen debajo. La
malla se despliega en trozos que miran hacia el mismo lado, sin que ninguno se pise, y se pinta ahí todo junto. Se hace una vez y se
guarda hasta que cambia el color; esculpir no lo rehace.
"""
from __future__ import annotations

import hashlib
import math

import cv2
import numpy as np

from . import mesh as M

SIDE = 4096                                  # lo más que mide la textura
PER_EDGE = 3.0                               # px por lado de triángulo
PAD = 3


def painted(m: dict) -> bool:
    return m.get("col") is not None and bool((m["col"][:, 3] > 0).any())


# ------------------------------------------------------------------ desplegar
def _pairs(t: np.ndarray) -> np.ndarray:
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
    pairs = _pairs(t)
    lab = _faces_to(p, t, pairs)
    c = np.empty((len(t), 3, 2))
    for ax in range(3):
        f = lab % 3 == ax
        c[f] = p[t[f]][..., _AXES[ax]] * k
    of = _pieces(pairs, lab)
    for turn in range(8):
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
        of = _pieces(pairs, of * 2 + apart)
    return out, w, h


# ------------------------------------------------------------------ pintar
def _picture(model, pid: str) -> np.ndarray | None:
    sha = model.paint(pid)[0]
    return None if sha is None else cv2.imdecode(np.frombuffer(model.textures[sha], np.uint8), cv2.IMREAD_COLOR)


def _under(p: dict, m: dict, uv: np.ndarray, f: np.ndarray, bar: np.ndarray, im) -> np.ndarray:
    """Lo que hay debajo de lo pintado (BGR 0..1) en esos sitios: el dibujo o el color de la parte."""
    out = np.tile(np.array([int(p["color"][i:i + 2], 16) / 255 for i in (5, 3, 1)], np.float32), (len(f), 1))
    if im is None:
        return out
    on = np.ones(len(f), bool) if p["back_paint"] == "drawing" else m["side"][f] != 1
    c = m["uvc"][f[on]] if m.get("uvc") is not None else uv[m["tri"][f[on]]]
    at = (np.einsum("ij,ijk->ik", bar[on], c) * im.shape[1::-1] - 0.5).astype(np.float32)
    got = np.empty((len(at), 3), np.float32)
    for s in range(0, len(at), 30_000):                    # OpenCV no admite filas más largas
        q = at[s:s + 30_000]
        got[s:s + 30_000] = cv2.remap(im, q[None, :, 0], q[None, :, 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
    out[on] = got / 255
    return out


def base_at(model, pid: str, f: np.ndarray, bar: np.ndarray) -> np.ndarray:
    """El color de debajo de lo pintado (RGB 0..1) en los triángulos `f`, con sus baricéntricas."""
    from .doc import get
    return _under(get(model.doc, pid), model.mesh(pid), model.uv(pid), f, bar, _picture(model, pid))[:, ::-1]


def _bake(model, pid: str, m: dict) -> tuple[bytes, np.ndarray]:
    from .doc import get
    p, t, uv = get(model.doc, pid), m["tri"], model.uv(pid)
    box, im = model.paint(pid)[1], _picture(model, pid)
    area = float(np.linalg.norm(M.face_normals(m["pos"], t), axis=1).sum() / 2)
    k = PER_EDGE / math.sqrt(area / len(t) * 4 / math.sqrt(3))
    if im is not None:                                     # sin perder lo fino del dibujo
        if m.get("uvc") is not None:
            c = m["uvc"] * im.shape[1::-1]
            u, v = c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]
            k = max(k, math.sqrt(float(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() / 2) / area))
        else:
            k = max(k, im.shape[1] / (box[2] - box[0]))
    k = min(k, 0.7 * SIDE / math.sqrt(area))
    while True:
        c, w, h = unfold(m["pos"], t, k)
        if max(w, h) <= SIDE:
            break
        k *= 0.95 * SIDE / max(w, h)
    page, done = np.zeros((h * w, 3), np.float32), np.zeros(h * w, bool)
    for f, at, bar in pixels(c, w):
        col = np.einsum("ij,ijk->ik", bar, m["col"][t[f]])
        a = col[:, 3:]
        page[at] = _under(p, m, uv, f, bar, im) * (1 - a) + col[:, 2::-1] * a
        done[at] = True
    page = np.clip(np.round(page * 255), 0, 255).astype(np.uint8).reshape(h, w, 3)
    if done.any():                                         # lo de fuera, con el color de al lado: sin costuras de cerca ni de lejos
        _d, near = cv2.distanceTransformWithLabels((~done).astype(np.uint8).reshape(h, w), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        of = np.zeros(int(near.max()) + 1, np.int64)
        i = np.nonzero(done)[0]
        of[near.reshape(-1)[i]] = i
        page = page.reshape(-1, 3)[of[near]]
    return cv2.imencode(".png", page, [cv2.IMWRITE_PNG_COMPRESSION, 4])[1].tobytes(), c / [w, h]


def baked(model, pid: str) -> tuple[bytes, np.ndarray] | None:
    """(PNG, uv de cada esquina) con todo lo que se ve, o None si no hay nada pintado encima."""
    from .doc import get
    m, p = model.mesh(pid), get(model.doc, pid)
    if not painted(m):
        return None
    key = hashlib.sha256(m["col"].tobytes() + m["tri"].tobytes() + repr((p["color"], p["back_paint"], model.paint(pid))).encode()).digest()
    if m.get("atlas") is None or m["atlas"][0] != key:
        m["atlas"] = key, _bake(model, pid, m)
    return m["atlas"][1]
