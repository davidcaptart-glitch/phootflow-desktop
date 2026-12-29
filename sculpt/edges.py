"""Aclarar las aristas y oscurecer los huecos de una parte, como la pintura seca de una maqueta (numpy, sin Qt).

    r = relief(m, 1.5)                                   # por punto: + donde sobresale, − donde se hunde, 0 en lo liso
    paso = shade(sculptor, light=0.4, dark=0.4, width=1.5)

Se mide en la forma, no en la luz de la vista: cada punto se compara con el sitio que tendría si se alisara su alrededor a `width` mm. Una bola o
un brazo son redondos por igual y se quedan como están: cuenta lo que sobresale más que lo de alrededor. Va en la capa pintada (`skin.Skin`): blanco o negro que deja ver lo de debajo, así que el color de
la parte se sigue pudiendo cambiar, y se borra o se deshace como cualquier trazo.
"""
from __future__ import annotations

import numpy as np

from . import mesh as M
from . import skin as SK
from .progress import beat

FLAT = 0.012                      # cuánto se aparta de lo liso, respecto al ancho: por debajo, no es arista
FULL = 0.06, 0.22                 # lo que ya cuenta del todo: lo más marcado de la parte, entre estos dos (así también valen los pliegues suaves)
TURNS = 60                        # pasadas de alisado, como mucho
WIDE, WIDEST = 12, 240            # lo de alrededor: tantas pasadas más, y como mucho
REACH = 1.15                      # `sqrt(pasadas) × lado` que alisa un ancho de `width`


def usual(m: dict) -> float:
    """El ancho de partida, en mm: el 1,5 % de lo que mide la parte, y nunca menos de lo que dan sus triángulos."""
    return max(0.015 * float(np.ptp(m["pos"], axis=0).max()), 1.5 * _side(m))


def _side(m: dict) -> float:
    e = M.edges(m["tri"])
    return max(float(np.linalg.norm(m["pos"][e[:, 0]] - m["pos"][e[:, 1]], axis=1).mean()), 1e-9)


def _blur(x: np.ndarray, e: np.ndarray, n: np.ndarray, times: int) -> np.ndarray:
    """La mitad de cada punto y la mitad de sus vecinos, `times` veces."""
    for _ in range(times):
        beat()
        s = np.column_stack([np.bincount(e[:, 0], x[e[:, 1], j], len(x)) + np.bincount(e[:, 1], x[e[:, 0], j], len(x)) for j in range(x.shape[1])])
        x = 0.5 * x + 0.5 * s / n
    return x


def relief(m: dict, width: float) -> np.ndarray:
    p, t = m["pos"].astype(float), m["tri"]
    e = M.edges(t)
    n = np.maximum(np.bincount(e.reshape(-1), minlength=len(p)), 1)[:, None].astype(float)
    side = max(float(np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1).mean()), 1e-9)
    turns = int(np.clip(round((width / side * REACH) ** 2), 1, TURNS))
    out = np.einsum("ij,ij->i", p - _blur(p, e, n, turns), M.normals(p, t)) / (np.sqrt(turns) * side / REACH)
    out -= _blur(out[:, None], e, n, min(turns * WIDE, WIDEST))[:, 0]
    full = float(np.clip(np.percentile(np.abs(out), 97), *FULL))
    out = np.sign(out) * np.clip((np.abs(out) - FLAT) / (full - FLAT), 0, 1)
    return np.clip(_blur(out[:, None], e, n, 2)[:, 0], -1, 1)


def shade(s, light: float, dark: float, width: float, r: np.ndarray | None = None) -> dict | None:
    """El paso del historial, o None si no cambia nada. `light` y `dark`, 0..1; lo tapado con la máscara no se toca. `r`: lo de `relief`, si ya se tiene."""
    if light <= 0 and dark <= 0:
        return None
    t = s.m["tri"]
    r = relief(s.m, width) if r is None else r
    a = np.where(r > 0, r * min(light, 1.0), r * min(dark, 1.0)) * (1 - s.m["mask"])
    k = SK.ensure(s.model, s.pid)
    w = SK._Work(k)
    f, at, bar = k.of(np.nonzero((np.abs(a[t]) > 1 / 255).any(axis=1))[0])
    v = np.einsum("ij,ij->i", bar, a[t[f]]).astype(np.float32)
    for on, x, c in ((v > 0, v, 255.0), (v < 0, -v, 0.0)):
        if on.any():
            w.add(at[on], x[on], np.full(3, c, np.float32), False)
    return w.step("Aclarar aristas" if dark <= 0 else "Oscurecer huecos" if light <= 0 else "Aristas y huecos", s.pid)
