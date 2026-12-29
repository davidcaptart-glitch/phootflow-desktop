"""El dibujo pequeño de una figura guardada, para «Abrir» (sin Qt ni tarjeta gráfica).

    rgba = of(cfg, listing(cfg)[0])          # (alto, ancho, 4) uint8, o None si no hay nada que enseñar

Solo lee: una malla dañada se salta, y de avisar y arreglarla se encarga `store.open`. El de cada figura se guarda en `<cfg>/sculpt/miniaturas` con la
hora de su último cambio, y el de antes se quita.
"""
from __future__ import annotations

import glob
import os

import cv2
import numpy as np

from . import mesh as M
from . import store as ST

SIZE = (208, 148)
YAW, PITCH = 28.0, 14.0
MOST = 400_000                 # triángulos; de una figura mayor se dibuja uno de cada tantos, con su hueco tapado


def _path(cfg: str, row: dict) -> str:
    return os.path.join(cfg, "sculpt", "miniaturas", f"{row['id']}-{int(row['modified'] * 1000)}.png")


def of(cfg: str, row: dict) -> np.ndarray | None:
    path = _path(cfg, row)
    if os.path.exists(path):
        im = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
        if im is not None and im.ndim == 3 and im.shape[2] == 4:
            return cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA)
    try:
        d = ST.STORE.read(row["path"])
        folder = ST.STORE.project_dir(cfg, row["id"])
        got = [(m, p["color"]) for p in d["parts"] if p["visible"] and (m := ST._mesh(folder, p["geo"])[0]) is not None]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not got:
        return None
    im = draw(got)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        for old in glob.glob(os.path.join(glob.escape(os.path.dirname(path)), glob.escape(row["id"]) + "-*.png")):
            os.remove(old)
        cv2.imencode(".png", cv2.cvtColor(im, cv2.COLOR_RGBA2BGRA))[1].tofile(path)
    except OSError:
        pass                                              # sin sitio donde guardarlo: se hará otra vez
    return im


def _colors(m: dict, color: str, f: np.ndarray) -> np.ndarray:
    base = np.array([int(color[k:k + 2], 16) for k in (1, 3, 5)], np.float32)
    skin = m.get("skin")
    if skin is None:
        return np.broadcast_to(base, (len(f), 3))
    c = np.asarray(skin.uvc)[f].mean(axis=1)              # lo pintado, en el centro de cada triángulo
    px = skin.px[np.clip((c[:, 1] * skin.h).astype(int), 0, skin.h - 1), np.clip((c[:, 0] * skin.w).astype(int), 0, skin.w - 1)].astype(np.float32)
    a = px[:, 3:] / 255
    return px[:, :3] * a + base * (1 - a)


def draw(parts: list[tuple], size: tuple[int, int] = SIZE) -> np.ndarray:
    """[(malla, color)] de tres cuartos, con luz de lado y fondo transparente."""
    y, x = np.radians(YAW), np.radians(PITCH)
    turn = np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]]) @ np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    seen = [np.asarray(m["pos"], float) @ turn.T for m, _c in parts]
    lo, hi = np.min([p.min(axis=0) for p in seen], axis=0), np.max([p.max(axis=0) for p in seen], axis=0)
    w, h = size[0] * 2, size[1] * 2                       # al doble, para que el borde salga suave
    k = 0.9 * min(w / max(hi[0] - lo[0], 1e-9), h / max(hi[1] - lo[1], 1e-9))
    mid = (lo + hi) / 2
    light = np.array([-0.45, 0.6, 0.66])
    out, deep = np.zeros((h * w, 4), np.float32), np.full(h * w, -np.inf)
    step = max(1, sum(len(m["tri"]) for m, _c in parts) // MOST)
    for (m, color), p in zip(parts, seen):
        q = np.column_stack([(p[:, 0] - mid[0]) * k + w / 2, h / 2 - (p[:, 1] - mid[1]) * k, p[:, 2] * k])
        n = M.normals(m["pos"], m["tri"]) @ turn.T
        f = np.nonzero(M.face_normals(p, m["tri"])[:, 2] > 0)[0][::step]
        t = m["tri"][f]
        c = _colors(m, color, f)
        long = np.max([np.hypot(*(q[t[:, i], :2] - q[t[:, i - 1], :2]).T) for i in range(3)], axis=0) * step ** 0.5
        many = 2 ** np.ceil(np.log2(np.clip(long, 1, 512) * 1.6)).astype(int)
        for g in np.unique(many):                         # los de tamaño parecido, de una vez: tantos puntos como píxeles tapan
            at = np.nonzero(many == g)[0]
            i, j = np.array([(a, b) for a in range(g + 1) for b in range(g + 1 - a)]).T
            bar = np.column_stack([i, j, g - i - j]) / g
            for a in np.array_split(at, max(1, len(at) * len(bar) // 2_000_000 + 1)):
                pt = np.einsum("sk,fkj->fsj", bar, q[t[a]]).reshape(-1, 3)
                nn = np.einsum("sk,fkj->fsj", bar, n[t[a]]).reshape(-1, 3)
                u, v = pt[:, 0].astype(int), pt[:, 1].astype(int)
                ok = (u >= 0) & (u < w) & (v >= 0) & (v < h)
                cell, z = (v * w + u)[ok], pt[ok, 2]
                o = np.argsort(z, kind="stable")          # el último que se escribe en cada píxel es el de delante
                cell, z = cell[o], z[o]
                best = z > deep[cell]
                nn = nn[ok][o][best]
                sh = np.clip(nn @ light / np.maximum(np.linalg.norm(nn, axis=1), 1e-9), 0, 1)
                deep[cell[best]] = z[best]
                out[cell[best], :3] = np.repeat(c[a], len(bar), axis=0)[ok][o][best] * (0.38 + 0.72 * sh)[:, None]
                out[cell[best], 3] = 255
    im = np.clip(out, 0, 255).reshape(h, w, 4)
    a = im[..., 3:] / 255
    small = cv2.resize(np.concatenate([im[..., :3] * a, im[..., 3:]], axis=2), size, interpolation=cv2.INTER_AREA)
    small[..., :3] /= np.maximum(small[..., 3:] / 255, 1e-6)
    return np.clip(np.round(small), 0, 255).astype(np.uint8)
