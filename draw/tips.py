"""Puntas de pincel procedurales (redonda o elíptica, con dureza), con antialias y posición subpíxel.

`tip_at(cx, cy, r, ...)` da el alfa (float32 0..1) del toque y la esquina (x0, y0) en píxeles del lienzo. Las
puntas se guardan en caché por radio y posición subpíxel cuantizados (1/4 de píxel), así que un trazo con presión
reutiliza casi todas. Las puntas de imagen y los granos llegan en la fase 3.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

SUB = 4             # cuantización subpíxel y del radio (1/SUB px)
ANGLE_STEP = 2.0    # grados
MIN_R = 0.5
BIG = 16.0          # radio a partir del cual se cuantiza más grueso


@lru_cache(maxsize=512)
def _tip(rq: int, hq: int, ratio_q: int, angle_q: int, fxq: int, fyq: int) -> np.ndarray:
    r = rq / SUB
    h = hq / 100.0
    ratio = ratio_q / 100.0
    ang = math.radians(angle_q * ANGLE_STEP)
    n = int(math.ceil(2 * r + 3))
    cx = r + 1 + fxq / SUB
    cy = r + 1 + fyq / SUB
    ys, xs = np.mgrid[0:n, 0:n].astype(np.float32)
    dx, dy = xs + 0.5 - cx, ys + 0.5 - cy
    if ratio < 0.999 or angle_q:
        ca, sa = math.cos(ang), math.sin(ang)
        u, v = dx * ca + dy * sa, -dx * sa + dy * ca
        d = np.sqrt(u * u + (v / max(ratio, 0.02)) ** 2)
    else:
        d = np.sqrt(dx * dx + dy * dy)
    inner = h * r
    if r - inner > 1e-3:
        t = np.clip((d - inner) / (r - inner), 0.0, 1.0)
        a = 1.0 - t * t * (3.0 - 2.0 * t)
    else:
        a = np.ones_like(d)
    a *= np.clip(r + 0.5 - d, 0.0, 1.0)   # borde con antialias
    a = a.astype(np.float32)
    a.setflags(write=False)   # compartida por la caché: nadie la toca
    return a


def tip_at(cx: float, cy: float, r: float, hardness: float = 1.0, ratio: float = 1.0,
           angle: float = 0.0) -> tuple[np.ndarray, int, int]:
    """Alfa de un toque de radio `r` centrado en (cx, cy): (alfa, x0, y0)."""
    r = max(MIN_R, float(r))
    if r > BIG:  # puntas grandes: radio al 1 % y sin subpíxel (no se ve), así la caché acierta casi siempre
        step = max(1, int(r * SUB * 0.01))
        rq = int(round(r * SUB / step)) * step
    else:
        rq = max(1, int(round(r * SUB)))
    r = rq / SUB
    ox, oy = cx - r - 1, cy - r - 1
    x0, y0 = math.floor(ox), math.floor(oy)
    if r > BIG:
        fxq = fyq = 0
        x0, y0 = int(round(ox)), int(round(oy))
    else:
        fxq = int((ox - x0) * SUB) % SUB
        fyq = int((oy - y0) * SUB) % SUB
    a = _tip(rq, int(round(min(1.0, max(0.0, hardness)) * 100)), int(round(min(1.0, max(0.02, ratio)) * 100)),
             int(round((angle % 180.0) / ANGLE_STEP)) % int(180 / ANGLE_STEP), fxq, fyq)
    return a, x0, y0
