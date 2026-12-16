"""Grano del papel: textura repetible en el espacio del lienzo que «come» parte de cada toque.

El grano es un float32 0..1 de lado `N` que se repite sin costura (1 = la cresta del papel, que coge tinta; 0 = el
hueco). Un toque con grano de profundidad `depth` se multiplica por `1 − depth · (1 − grano)`: con poca presión de
tinta el trazo solo toca las crestas, como un lápiz blando en papel de acuarela. Granos generados (`BUILTIN`, sin
distribuir imágenes) o una imagen del usuario (gris; se hace repetible fundiendo sus bordes).
"""
from __future__ import annotations

import math

import numpy as np

N = 256
BUILTIN = {"paper": "Papel", "cold": "Acuarela grano fino", "rough": "Papel rugoso", "canvas": "Lienzo",
           "sand": "Arena"}
_CACHE: dict[tuple, np.ndarray] = {}


def _periodic_noise(rng, sigma: float) -> np.ndarray:
    """Ruido que se repite sin costura: ruido blanco filtrado en frecuencia (la FFT es periódica)."""
    w = rng.standard_normal((N, N))
    f = np.fft.fftfreq(N)
    fx, fy = np.meshgrid(f, f)
    g = np.exp(-(fx * fx + fy * fy) * (2 * math.pi * sigma) ** 2 / 2)
    a = np.real(np.fft.ifft2(np.fft.fft2(w) * g))
    a = (a - a.min()) / max(1e-9, np.ptp(a))
    return a.astype(np.float32)


def _builtin(name: str) -> np.ndarray:
    rng = np.random.default_rng({"paper": 5, "cold": 7, "rough": 9, "canvas": 13, "sand": 17}[name])
    if name == "paper":
        a = 0.6 * _periodic_noise(rng, 1.2) + 0.4 * _periodic_noise(rng, 4.0)
    elif name == "cold":
        a = 0.5 * _periodic_noise(rng, 2.0) + 0.5 * _periodic_noise(rng, 7.0)
        a = np.clip((a - 0.3) * 1.8, 0, 1)
    elif name == "rough":
        a = 0.35 * _periodic_noise(rng, 1.5) + 0.65 * _periodic_noise(rng, 10.0)
        a = np.clip((a - 0.35) * 2.4, 0, 1)
    elif name == "canvas":        # trama de lienzo: hilos cruzados con algo de irregularidad
        ys, xs = np.mgrid[0:N, 0:N].astype(np.float32)
        k = 2 * math.pi * 16 / N
        a = 0.5 + 0.25 * np.sin(xs * k) * np.sign(np.sin(ys * k / 2)) + 0.25 * np.sin(ys * k) * \
            np.sign(np.sin(xs * k / 2 + 1))
        a = 0.8 * a + 0.2 * _periodic_noise(rng, 1.0)
    else:  # sand
        a = _periodic_noise(rng, 0.6)
        a = np.clip((a - 0.2) * 1.6, 0, 1)
    a = (a - a.min()) / max(1e-9, np.ptp(a))
    return a.astype(np.float32)


def _from_image(path: str) -> np.ndarray:
    import cv2
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError(f"No se puede leer el grano: {path}")
    a = cv2.resize(img, (N, N), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    # repetible: mezcla con la imagen desplazada media vuelta, con peso que se apaga hacia el centro
    sh = np.roll(np.roll(a, N // 2, 0), N // 2, 1)
    t = np.abs(np.linspace(-1, 1, N, dtype=np.float32))
    w = np.minimum.outer(1 - t, 1 - t)
    w = np.clip(w * 3, 0, 1)
    return (a * w + sh * (1 - w)).astype(np.float32)


def texture(grain: dict) -> np.ndarray | None:
    """Textura del grano ya a su escala (lado = N · scale, repetible), o None."""
    if not grain:
        return None
    src = grain.get("src") or ""
    name = grain.get("name") or ("" if src else "paper")
    scale = min(20.0, max(0.05, float(grain.get("scale", 1.0))))
    key = (src or name, round(scale, 3))
    t = _CACHE.get(key)
    if t is None:
        import cv2
        base = _from_image(src) if src else _builtin(name if name in BUILTIN else "paper")
        n = max(4, int(round(N * scale)))
        if n != N:   # repetible también tras escalar: se escala una copia 3×3 y se recorta el centro
            big = np.tile(base, (3, 3))
            big = cv2.resize(big, (3 * n, 3 * n), interpolation=cv2.INTER_AREA if n < N else cv2.INTER_LINEAR)
            base = big[n:2 * n, n:2 * n]
        t = np.ascontiguousarray(base, np.float32)
        t.setflags(write=False)
        _CACHE[key] = t
    return t


def factor(tex: np.ndarray, depth: float, x0: int, y0: int, w: int, h: int) -> np.ndarray:
    """Multiplicador del toque en el rectángulo [x0, x0+w) × [y0, y0+h) del lienzo."""
    n = tex.shape[0]
    ys = (np.arange(y0, y0 + h) % n)
    xs = (np.arange(x0, x0 + w) % n)
    g = tex[ys[:, None], xs[None, :]]
    return 1.0 - depth * (1.0 - g)
