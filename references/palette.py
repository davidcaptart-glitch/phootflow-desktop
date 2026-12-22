"""Paleta dominante de una imagen y «Parecidas» (sin Qt; R-4: todo local).

`palette(ruta)` = hasta `N` colores «#rrggbb» por k-medias en Lab sobre una versión pequeña, del más abundante al
menos, sin repetir los casi iguales (ΔE76 < `MIN_DE`). `similar(fichas, id)` ordena las demás por parecido:
distancia de paletas (cada color con el más cercano de la otra, en Lab) y etiquetas de contenido en común.
"""
from __future__ import annotations

import os

import numpy as np

N = 5
SMALL = 160
MIN_DE = 12.0


def _load_rgb(path: str):
    import cv2
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        try:
            from PIL import Image
            with Image.open(path) as im:
                im = im.convert("RGBA")
                im.thumbnail((SMALL, SMALL))
                a = np.asarray(im)
            rgb, alpha = a[..., :3], a[..., 3]
            return rgb, alpha
        except Exception:  # noqa: BLE001
            return None, None
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    alpha = None
    if img.shape[2] == 4:
        alpha = img[..., 3]
        img = img[..., :3]
    if img.dtype != np.uint8:
        img = (img / 257).astype(np.uint8)
    h, w = img.shape[:2]
    s = SMALL / max(h, w)
    if s < 1:
        img = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
        if alpha is not None:
            alpha = cv2.resize(alpha, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
    return img[..., ::-1].copy(), alpha


def to_lab(rgb: np.ndarray) -> np.ndarray:
    import cv2
    a = np.asarray(rgb, np.uint8).reshape(-1, 1, 3)
    lab = cv2.cvtColor(a, cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    lab[:, 0] *= 100 / 255
    lab[:, 1:] -= 128
    return lab


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def palette_of(rgb: np.ndarray, alpha=None, n: int = N) -> list[str]:
    import cv2
    px = rgb.reshape(-1, 3)
    if alpha is not None:
        px = px[alpha.reshape(-1) > 127]
    if len(px) == 0:
        return []
    k = min(max(n * 2, 1), len(px))
    data = px.astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
    cv2.setRNGSeed(7)
    _c, labels, centers = cv2.kmeans(data, k, None, crit, 2, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.reshape(-1), minlength=k)
    order = np.argsort(-counts)
    out, labs = [], []
    for i in order:
        c = np.clip(np.round(centers[i]), 0, 255).astype(np.uint8)
        lab = to_lab(c[None])[0]
        if any(float(np.linalg.norm(lab - o)) < MIN_DE for o in labs):
            continue
        labs.append(lab)
        out.append("#%02x%02x%02x" % tuple(int(v) for v in c))
        if len(out) >= n:
            break
    return out


def palette(path: str, n: int = N) -> list[str]:
    """Paleta de un archivo de imagen; [] si no se puede leer."""
    if not os.path.isfile(path):
        return []
    rgb, alpha = _load_rgb(path)
    if rgb is None:
        return []
    return palette_of(rgb, alpha, n)


def palette_distance(a: list[str], b: list[str]) -> float:
    """0 = iguales; mayor = más distintas (ΔE76 medio, simétrico). Sin paleta = 100."""
    if not a or not b:
        return 100.0
    la = to_lab(np.array([hex_to_rgb(x) for x in a], np.uint8))
    lb = to_lab(np.array([hex_to_rgb(x) for x in b], np.uint8))
    d = np.linalg.norm(la[:, None, :] - lb[None, :, :], axis=2)
    return float((d.min(axis=1).mean() + d.min(axis=0).mean()) / 2)


def similar(items: list[dict], ref_id: str, limit: int = 12) -> list[tuple[dict, float]]:
    """Las fichas de imagen más parecidas a `ref_id` (paleta y etiquetas `content`), con su puntuación 0..1."""
    base = next((it for it in items if it.get("id") == ref_id), None)
    if base is None:
        return []
    tags = set(base.get("content") or [])
    out = []
    for it in items:
        if it is base or it.get("kind") != "image":
            continue
        s_pal = max(0.0, 1.0 - palette_distance(base.get("palette") or [], it.get("palette") or []) / 50.0)
        other = set(it.get("content") or [])
        s_tag = len(tags & other) / len(tags | other) if (tags or other) else 0.0
        score = 0.6 * s_pal + 0.4 * s_tag if (tags or other) else s_pal
        out.append((it, round(score, 3)))
    out.sort(key=lambda t: -t[1])
    return out[:limit]
