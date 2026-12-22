"""Texturas propias que se repiten sin costura, calculadas (numpy, sin Qt): {mapa: PNG}. Sin imágenes de nadie.

Cada una dice cuántos mm mide una repetición en `SIZE`: puestas con `scene.TEX` en modo `real` salen a su tamaño."""
from __future__ import annotations

import cv2
import numpy as np

SIDE = 512
SIZE = {"weave": 16.0, "twill": 16.0, "wood": 400.0, "brushed": 80.0, "leather": 60.0, "concrete": 900.0}


def _noise(rng, fy: int, fx: int, side: int = SIDE) -> np.ndarray:
    """Ruido suave −1…1 que se repite, con `fy`×`fx` celdas."""
    g = rng.uniform(-1, 1, (fy, fx))
    out = g
    for axis, n in ((0, fy), (1, fx)):
        t = np.arange(side) * n / side
        i = t.astype(int)
        f = t - i
        f = f * f * (3 - 2 * f)
        a, b = np.take(out, i % n, axis), np.take(out, (i + 1) % n, axis)
        f = f[:, None] if axis == 0 else f[None, :]
        out = a * (1 - f) + b * f
    return out


def _fbm(rng, fy: int, fx: int, octaves: int = 5) -> np.ndarray:
    return sum(_noise(rng, min(fy << k, SIDE), min(fx << k, SIDE)) * 0.5 ** k for k in range(octaves))


def _png(a: np.ndarray) -> bytes:
    a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, axis=2)
    return cv2.imencode(".png", a[..., ::-1])[1].tobytes()


def _normal(h: np.ndarray, k: float) -> bytes:
    """De una altura a un mapa de normales (+Y hacia arriba de la imagen)."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.stack([-dx, dy, np.ones_like(h)], -1)
    return _png(n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5)


def _orm(rough: np.ndarray, metal: float = 0.0) -> bytes:
    return _png(np.stack([np.ones_like(rough), rough, np.full_like(rough, metal)], -1))


def _mix(t: np.ndarray, *stops) -> np.ndarray:
    """Colores «#RRGGBB» repartidos de 0 a 1."""
    c = np.array([[int(s[i:i + 2], 16) / 255 for i in (1, 3, 5)] for s in stops])
    x = np.linspace(0, 1, len(c))
    return np.stack([np.interp(np.clip(t, 0, 1), x, c[:, k]) for k in range(3)], -1)


def _cloth(rng, threads: int, twill: bool) -> dict:
    y, x = np.mgrid[0:SIDE, 0:SIDE] * threads / SIDE
    iy, ix = y.astype(int), x.astype(int)
    over = ((ix + iy) % 4 < 2) if twill else ((ix + iy) % 2 == 0)
    warp, weft = np.sin(np.pi * (x % 1)), np.sin(np.pi * (y % 1))          # el perfil redondo de cada hilo
    h = np.where(over, warp * (0.6 + 0.4 * weft), weft * (0.6 + 0.4 * warp))
    shade = 0.84 + 0.16 * h + 0.03 * _noise(rng, 64, 64)
    return {"base": _png(shade), "normal": _normal(h, 2.2)}


def _worley(rng, cells: int) -> tuple[np.ndarray, np.ndarray]:
    """Distancias a la primera y a la segunda semilla más cercanas, en celdas."""
    seeds = rng.uniform(0, 1, (cells, cells, 2))
    y, x = np.mgrid[0:SIDE, 0:SIDE] * cells / SIDE
    iy, ix = y.astype(int), x.astype(int)
    d = np.stack([np.hypot(iy + dy + seeds[(iy + dy) % cells, (ix + dx) % cells, 0] - y, ix + dx + seeds[(iy + dy) % cells, (ix + dx) % cells, 1] - x)
                  for dy in (-1, 0, 1) for dx in (-1, 0, 1)])
    d.partition(1, axis=0)
    return d[0], d[1]


KNITS = {"jersey": (16, 16), "pique": (16, 17), "fleece": (16, 16), "rib": (16, 16), "interlock": (16, 20), "mesh": (16, 20),
         "technical": (4, 4)}                # lo que mide una repetición, en puntos (`knit_mm`) a lo ancho y a lo alto


def knit(kind: str) -> dict[str, bytes]:
    """{mapa: PNG} del relieve de un tejido de punto de FASHION (`fashion_gl.knitH`), sin costura; nada si es liso."""
    if kind not in KNITS:
        return {}
    w, h = KNITS[kind]
    y, x = np.mgrid[0:SIDE, 0:SIDE] / SIDE
    x, y, tau = x * w, y * h, 2 * np.pi
    if kind == "jersey":                                                   # columnas de mallas en V
        r = y * 20 / 16
        v = np.abs(r % 1 - 0.5)
        a = 1 - np.abs((x + np.where(r % 1 < 0.5, v, -v) * 0.55) % 1 - 0.5) ** 1.6 * 2 ** 1.6
    elif kind == "pique":
        a = 0.5 + 0.5 * np.cos(tau * x) * np.cos(tau * y * 14 / 17)
    elif kind == "fleece":
        rng = np.random.default_rng(3)
        a = 0.5 + 0.3 * _noise(rng, 32, 32) + 0.2 * _noise(rng, 85, 85)
    elif kind == "rib":
        a = 0.5 + 0.5 * np.cos(tau * x)
    elif kind == "interlock":
        a = 0.5 + 0.25 * np.cos(tau * x) + 0.25 * np.cos(tau * y * 24 / 20)
    elif kind == "mesh":
        t = np.clip((np.hypot(x % 1 - 0.5, (y * 18 / 20) % 1 - 0.5) - 0.17) / 0.16, 0, 1)
        a = t * t * (3 - 2 * t)
    else:
        a = 0.45 + 0.25 * np.cos(tau * x * 9) * np.cos(tau * y * 9) + 0.4 * ((x % 1 > 0.94) | (y % 1 > 0.94))
    a = np.clip(a, 0, 1)
    return {"normal": _normal(a, 1.5 if kind != "technical" else 0.8), "occlusion": _png(0.55 + 0.45 * a)}


def make(kind: str) -> dict[str, bytes]:
    """{mapa: PNG} de una textura de `SIZE`; siempre la misma."""
    rng = np.random.default_rng(sorted(SIZE).index(kind) + 7)
    x = np.broadcast_to(np.arange(SIDE) / SIDE, (SIDE, SIDE))
    if kind in ("weave", "twill"):
        return _cloth(rng, 32, kind == "twill")
    if kind == "wood":                                                     # la veta corre a lo largo de v
        t = x * 14 + 0.9 * _fbm(rng, 2, 6, 3)
        ring = (0.5 + 0.5 * np.sin(2 * np.pi * t)) ** 2
        fibre = _noise(rng, 8, 256)
        return {"base": _png(_mix(0.25 + 0.5 * ring + 0.14 * fibre, "#C79B6A", "#A97645", "#6F4524")),
                "orm": _orm(0.55 + 0.1 * fibre), "normal": _normal(0.15 * ring + 0.15 * fibre, 1.2)}
    if kind == "brushed":
        line = 0.6 * _noise(rng, 512, 3) + 0.4 * _noise(rng, 256, 5)
        return {"orm": _orm(0.8 + 0.2 * line, 1.0), "normal": _normal(line, 0.12)}
    if kind == "leather":
        a, b = _worley(rng, 24)
        h = np.clip((b - a) * 2.2, 0, 1) ** 0.6 + 0.06 * _fbm(rng, 32, 32, 3)
        return {"base": _png(0.72 + 0.28 * h), "normal": _normal(h, 2.0)}
    if kind == "concrete":
        n = _fbm(rng, 4, 4, 6)
        a, _b = _worley(rng, 40)
        pores = np.clip((0.10 - a) / 0.05, 0, 1) * (_noise(rng, 20, 20) > 0.2)
        return {"base": _png(_mix(0.5 + 0.35 * n - 0.4 * pores, "#777570", "#A3A19C", "#BDBBB5")),
                "normal": _normal(0.4 * n - pores, 0.8)}
    raise ValueError(f"No hay ninguna textura «{kind}»")
