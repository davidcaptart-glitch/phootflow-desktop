"""Puntas de pincel procedurales (redonda o elíptica, con dureza), con antialias y posición subpíxel.

`tip_at(cx, cy, r, ...)` da el alfa (float32 0..1) del toque y la esquina (x0, y0) en píxeles del lienzo. Las
puntas se guardan en caché por radio y posición subpíxel cuantizados (1/4 de píxel), así que un trazo con presión
reutiliza casi todas. Fase 3: puntas de imagen (PNG en gris) y generadas (`BUILTIN_TIPS`), `image_tip_at`.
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


# ---------------------------------------------------------------- puntas de imagen y propias (fase 3)

BASE = 128          # lado de la máscara base de las puntas generadas
SIZE_STEP = 0.02    # cuantización del diámetro de las puntas de imagen (2 %)
_MASKS: dict[str, np.ndarray] = {}


def _soft_disc(n: int, r: float, cx: float, cy: float, hard: float = 0.6) -> np.ndarray:
    ys, xs = np.mgrid[0:n, 0:n].astype(np.float32)
    d = np.hypot(xs + 0.5 - cx, ys + 0.5 - cy)
    inner = hard * r
    t = np.clip((d - inner) / max(1e-3, r - inner), 0, 1)
    return (1 - t * t * (3 - 2 * t)).astype(np.float32)


def _builtin_mask(name: str) -> np.ndarray:
    """Puntas generadas (blanco = tinta), deterministas: no hace falta distribuir imágenes."""
    import cv2
    n = BASE
    rng = np.random.default_rng(_SEEDS.get(name, 0))
    if name == "chalk":           # tiza / carboncillo: disco con huecos
        a = _soft_disc(n, n * 0.46, n / 2, n / 2, 0.5)
        noise = cv2.GaussianBlur(rng.random((n, n)).astype(np.float32), (0, 0), 1.2)
        noise = (noise - noise.min()) / max(1e-6, np.ptp(noise))
        a *= np.clip((noise - 0.25) * 2.2, 0, 1)
    elif name == "bristle":       # cerdas: puntos pequeños dentro de un disco
        a = np.zeros((n, n), np.float32)
        for _ in range(38):
            ang, rad = rng.random() * 2 * math.pi, math.sqrt(rng.random()) * n * 0.42
            a = np.maximum(a, _soft_disc(n, n * (0.04 + 0.05 * rng.random()), n / 2 + rad * math.cos(ang),
                                         n / 2 + rad * math.sin(ang), 0.3) * (0.5 + 0.5 * rng.random()))
    elif name == "splatter":      # salpicadura: gotas de tamaños distintos
        a = np.zeros((n, n), np.float32)
        for _ in range(22):
            ang, rad = rng.random() * 2 * math.pi, math.sqrt(rng.random()) * n * 0.44
            a = np.maximum(a, _soft_disc(n, n * (0.015 + 0.07 * rng.random() ** 2), n / 2 + rad * math.cos(ang),
                                         n / 2 + rad * math.sin(ang), 0.7))
    elif name == "square":        # plana: cuadrado de bordes suaves (rotulador de punta biselada)
        ys, xs = np.mgrid[0:n, 0:n].astype(np.float32)
        d = np.maximum(np.abs(xs + 0.5 - n / 2), np.abs(ys + 0.5 - n / 2)) / (n * 0.46)
        a = np.clip((1 - d) * 12, 0, 1).astype(np.float32)
    else:
        raise KeyError(name)
    return np.clip(a, 0, 1).astype(np.float32)


_SEEDS = {"chalk": 11, "bristle": 23, "splatter": 37, "square": 1}
BUILTIN_TIPS = {"chalk": "Tiza", "bristle": "Cerdas", "splatter": "Salpicadura", "square": "Plana"}


def load_mask(key: str, invert: bool = False) -> np.ndarray:
    """Máscara base (float32 0..1, blanco = tinta) de una punta: «builtin:<nombre>» o ruta de PNG/JPG."""
    k = f"{key}|{int(invert)}"
    m = _MASKS.get(k)
    if m is not None:
        return m
    if key.startswith("builtin:"):
        m = _builtin_mask(key[8:])
    else:
        import cv2
        data = np.fromfile(key, np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
        if img is None:
            raise ValueError(f"No se puede leer la punta: {key}")
        if img.ndim == 3 and img.shape[2] == 4 and img[..., 3].min() < 250:
            m = img[..., 3].astype(np.float32) / 255.0          # con transparencia: el alfa es la forma
        else:
            g = img if img.ndim == 2 else cv2.cvtColor(img[..., :3], cv2.COLOR_BGR2GRAY)
            m = g.astype(np.float32) / (65535.0 if g.dtype == np.uint16 else 255.0)
        if invert:
            m = 1.0 - m
        h, w = m.shape   # cuadrada, centrada
        s = max(h, w)
        sq = np.zeros((s, s), np.float32)
        sq[(s - h) // 2:(s - h) // 2 + h, (s - w) // 2:(s - w) // 2 + w] = m
        m = sq
    m.setflags(write=False)
    _MASKS[k] = m
    return m


@lru_cache(maxsize=512)
def _scaled_base(key: str, invert: bool, dq: int) -> np.ndarray:
    """La máscara reducida con área a ~2× el diámetro (sin dientes al girarla); una vez por tamaño."""
    import cv2
    base = load_mask(key, invert)
    d = max(1.0, (1.0 + SIZE_STEP) ** dq)
    if d / base.shape[0] >= 0.5:
        return base
    m = max(2, int(round(d * 2)))
    out = cv2.resize(base, (m, m), interpolation=cv2.INTER_AREA)
    out.setflags(write=False)
    return out


@lru_cache(maxsize=4096)   # con giro aleatorio hay muchas combinaciones; las puntas pequeñas ocupan poco
def _image_tip(key: str, invert: bool, dq: int, ratio_q: int, angle_q: int) -> np.ndarray:
    import cv2
    d = max(1.0, (1.0 + SIZE_STEP) ** dq)
    ratio = ratio_q / 100.0
    n = int(math.ceil(d + 3))
    src = _scaled_base(key, invert, dq)
    s = src.shape[0]
    k = d / s
    A = (np.array([[1, 0, n / 2], [0, 1, n / 2], [0, 0, 1]], np.float64) @ _rot(angle_q * ANGLE_STEP) @
         np.diag([k, k * ratio, 1.0]) @ np.array([[1, 0, -s / 2], [0, 1, -s / 2], [0, 0, 1]], np.float64))[:2]
    out = cv2.warpAffine(src, A.astype(np.float32), (n, n), flags=cv2.INTER_LINEAR, borderValue=0)
    out = np.clip(out, 0, 1).astype(np.float32)
    out.setflags(write=False)
    return out


def _rot(deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float64)


def image_tip_at(cx: float, cy: float, r: float, key: str, ratio: float = 1.0, angle: float = 0.0,
                 invert: bool = False) -> tuple[np.ndarray, int, int]:
    """Alfa de un toque con una punta de imagen (o generada), de diámetro 2·r: (alfa, x0, y0).
    El diámetro se cuantiza en pasos del 2 % y el ángulo de 2°: la caché acierta casi siempre."""
    d = max(1.0, 2.0 * float(r))
    dq = int(round(math.log(d) / math.log1p(SIZE_STEP)))
    a = _image_tip(key, bool(invert), dq, int(round(min(1.0, max(0.02, ratio)) * 100)),
                   int(round((angle % 360.0) / ANGLE_STEP)) % int(360 / ANGLE_STEP))
    n = a.shape[0]
    return a, int(round(cx - n / 2)), int(round(cy - n / 2))
