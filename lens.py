"""Corrección de lente (sin Qt): viñeteo y aberración cromática lateral, sobre el sRGB lineal y antes del revelado.

Lo usa Studio (`studio_engine.render` llama a `lens_stage` al principio; el panel «Corrección de lente»). Todo en
coordenadas relativas a la foto entera (centro y radio de la esquina), así que da lo mismo en la vista reducida que
al exportar. Una zona ampliada se corrige sobre la foto entera antes de recortarla (`studio.StudioView._tile`).

- Viñeteo de la lente: ganancia en EV que sube hacia las esquinas, 2^(cantidad · r^p), r = 0 en el centro y 1 en
  la esquina; el punto medio decide p (0 = curva ancha, r², 100 = solo las esquinas, r⁸). +100 = +1 EV en la esquina.
- Aberración cromática lateral: el rojo y el azul se ven un poco más grandes o más pequeños que el verde. Se
  reescalan desde el centro (`CA_STEP` por paso: ±100 = ±0,2 %, ≈ ±6 px en la esquina de una foto de 6000 px).
  `estimate_ca` la mide en la foto (bordes de la zona exterior) para «Quitar la aberración cromática».
"""
from __future__ import annotations

import math

import cv2
import numpy as np

CA_STEP = 0.00002        # ca_red/ca_blue ±100 -> escala del canal ±0,002
CA_MAX = 150             # lo que busca estimate_ca (±0,3 %)
KEYS = ("lens_vig", "lens_vig_mid", "ca_red", "ca_blue")
DEFAULTS = {"lens_vig": 0, "lens_vig_mid": 50, "ca_red": 0, "ca_blue": 0, "lens_ca": False}
CTRLS = [("lens_vig", "Viñeteo de la lente", -100, 100, 1, 0), ("lens_vig_mid", "Punto medio", 0, 100, 1, 50),
         ("ca_red", "Rojo / cian", -100, 100, 1, 0), ("ca_blue", "Azul / amarillo", -100, 100, 1, 0)]


def _num(s: dict, k: str) -> float:
    try:
        return float(s.get(k, DEFAULTS.get(k, 0)) or 0)
    except (TypeError, ValueError):
        return 0.0


def active(s: dict) -> bool:
    return bool(_num(s, "lens_vig") or _num(s, "ca_red") or _num(s, "ca_blue"))


def _radius(h: int, w: int, rows: slice | None = None) -> np.ndarray:
    """r = 0 en el centro, 1 en la esquina (filas `rows` de la foto)."""
    r0 = math.hypot(w, h) / 2
    ys = np.arange(h, dtype=np.float32)[rows if rows is not None else slice(None)]
    xx = ((np.arange(w, dtype=np.float32) - (w - 1) / 2) / r0) ** 2
    yy = ((ys - (h - 1) / 2) / r0) ** 2
    return np.sqrt(yy[:, None] + xx[None, :])


def vignette(lin: np.ndarray, amount: float, mid: float = 50) -> np.ndarray:
    """Quita (amount > 0, aclara las esquinas) o añade (< 0) el viñeteo de la lente."""
    if not amount:
        return lin
    h, w = lin.shape[:2]
    p = 2.0 + 6.0 * min(max(mid, 0.0), 100.0) / 100.0
    k = float(amount) / 100.0 * math.log(2.0)
    out = np.empty_like(lin, dtype=np.float32)
    for a in range(0, h, 512):
        b = min(h, a + 512)
        g = np.exp(k * _radius(h, w, slice(a, b)) ** p).astype(np.float32)
        out[a:b] = lin[a:b] * (g[..., None] if lin.ndim == 3 else g)
    return out


def _scale_map(h: int, w: int, m: float, a: int, b: int):
    """Mapa de remap para leer el canal escalado `m` desde el centro (filas a..b)."""
    cx, cy = (w - 1) / 2, (h - 1) / 2
    xs = (np.arange(w, dtype=np.float32) - cx) * m + cx
    ys = (np.arange(a, b, dtype=np.float32) - cy) * m + cy
    return np.broadcast_to(xs[None, :], (b - a, w)).copy(), np.broadcast_to(ys[:, None], (b - a, w)).copy()


def scale_channel(ch: np.ndarray, m: float) -> np.ndarray:
    """El canal leído en c + (p − c)·m: con m > 1 encoge lo que se veía más grande. Por franjas."""
    if abs(m - 1) < 1e-9:
        return ch
    h, w = ch.shape[:2]
    out = np.empty((h, w), np.float32)
    src = np.ascontiguousarray(ch, np.float32)
    for a in range(0, h, 512):
        b = min(h, a + 512)
        mx, my = _scale_map(h, w, m, a, b)
        out[a:b] = cv2.remap(src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


def chromatic(lin: np.ndarray, red: float, blue: float) -> np.ndarray:
    """Aberración cromática lateral: `red`/`blue` en pasos de `CA_STEP` (positivo = ese canal se veía mayor)."""
    if not red and not blue:
        return lin
    out = np.array(lin, np.float32, copy=True)
    if red:
        out[..., 0] = scale_channel(lin[..., 0], 1 + red * CA_STEP)
    if blue:
        out[..., 2] = scale_channel(lin[..., 2], 1 + blue * CA_STEP)
    return out


def lens_stage(lin: np.ndarray, s: dict) -> np.ndarray:
    """Todo lo de la lente sobre el lineal de la foto entera (Studio: al principio de `render`)."""
    if not active(s):
        return lin
    y = chromatic(lin, _num(s, "ca_red"), _num(s, "ca_blue"))
    return vignette(y, _num(s, "lens_vig"), _num(s, "lens_vig_mid"))


# ------------------------------------------------------------------ medir la aberración cromática
def _edges(c: np.ndarray) -> np.ndarray:
    c = np.log(np.maximum(c, 1e-4))
    gx = cv2.Sobel(c, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(c, cv2.CV_32F, 0, 1, ksize=3)
    return gx, gy


def _best_scale(ch: np.ndarray, g: np.ndarray, weight: np.ndarray) -> float:
    """Paso (en `CA_STEP`) que alinea los bordes de `ch` con los del verde. Mínimos cuadrados sobre el desplazamiento
    radial (si el canal se ve M veces mayor, ch − g ≈ −(M − 1)·∇g·(p − c), en logaritmo para que no importe el
    brillo de cada canal) y unas vueltas reescalando con lo medido."""
    h, w = g.shape[:2]
    ch = cv2.GaussianBlur(ch, (0, 0), 1.5)
    lg = np.log(np.maximum(cv2.GaussianBlur(g, (0, 0), 1.5), 1e-4))
    gx = cv2.Sobel(lg, cv2.CV_32F, 1, 0, ksize=3) / 8
    gy = cv2.Sobel(lg, cv2.CV_32F, 0, 1, ksize=3) / 8
    xs = np.arange(w, dtype=np.float32) - (w - 1) / 2
    ys = np.arange(h, dtype=np.float32) - (h - 1) / 2
    q = gx * xs[None, :] + gy * ys[:, None]
    den = float((weight * q * q).sum())
    if den < 1e-9:
        return 0.0
    v = 0.0
    for _ in range(4):
        d = np.log(np.maximum(scale_channel(ch, 1 + v * CA_STEP), 1e-4)) - lg
        d -= float((weight * d).sum() / max(weight.sum(), 1e-9))
        v += -float((weight * d * q).sum()) / den / CA_STEP
        v = max(-CA_MAX, min(CA_MAX, v))
    return v


def estimate_ca(lin: np.ndarray, size: int = 1600) -> tuple[int, int]:
    """(ca_red, ca_blue) que quitan la aberración cromática lateral de la foto. 0, 0 si no hay bordes."""
    h, w = lin.shape[:2]
    k = min(1.0, size / max(h, w))
    small = cv2.resize(np.ascontiguousarray(lin[..., :3], np.float32), (max(8, int(w * k)), max(8, int(h * k))),
                       interpolation=cv2.INTER_AREA) if k < 1 else np.asarray(lin[..., :3], np.float32)
    r, g, b = small[..., 0], small[..., 1], small[..., 2]
    gx, gy = _edges(g)
    mag = np.sqrt(gx * gx + gy * gy)
    rad = _radius(*small.shape[:2])
    weight = (mag > np.percentile(mag, 90)) * np.clip((rad - 0.35) / 0.3, 0, 1)
    if weight.sum() < 50:
        return 0, 0
    weight = weight.astype(np.float32)
    # el paso se mide en la foto pequeña: la escala relativa es la misma a cualquier tamaño
    return int(round(_best_scale(r, g, weight))), int(round(_best_scale(b, g, weight)))
