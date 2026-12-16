"""Pintar un SVG **ya saneado** a imagen (vista previa, comprobación de que se puede pintar) y medir su
parecido con el original. QtSvg pinta sobre QImage sin ventana ni QApplication y desde cualquier hilo."""
from __future__ import annotations

import cv2
import numpy as np


def render(svg: str, width: int, height: int, background: tuple | None = None) -> np.ndarray:
    """SVG → RGBA uint8 (height, width, 4). Lanza ValueError si Qt no lo puede pintar."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not r.isValid():
        raise ValueError("El SVG no se puede pintar")
    img = QImage(int(width), int(height), QImage.Format_RGBA8888)
    img.fill(QColor(*background) if background else QColor(0, 0, 0, 0))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p)
    p.end()
    ptr = img.constBits()
    a = np.frombuffer(ptr, np.uint8, count=img.sizeInBytes()).reshape(img.height(), img.bytesPerLine())
    return a[:, :img.width() * 4].reshape(img.height(), img.width(), 4).copy()


def fit(w: float, h: float, max_side: int) -> tuple[int, int]:
    s = max_side / max(w, h)
    return max(1, round(w * s)), max(1, round(h * s))


def fidelity(original: np.ndarray, rendered: np.ndarray, side: int = 256) -> float:
    """Parecido 0..100 entre el original y el vector pintado: 100 − error medio en Lab (ΔE76, a `side` px),
    sobre blanco los dos. Orientativo: sirve para avisar de un resultado «poco fiel», no como nota de calidad."""
    def prep(img):
        img = np.asarray(img)
        rgb = img[..., :3].astype(np.float32)
        if img.ndim == 3 and img.shape[2] == 4:
            a = img[..., 3:4].astype(np.float32) / 255.0
            rgb = rgb * a + 255.0 * (1 - a)
        w, h = fit(img.shape[1], img.shape[0], side)
        rgb = cv2.resize(rgb.clip(0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32) * np.array([100 / 255, 1, 1], np.float32)
    a, b = prep(original), prep(rendered)
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA)
    de = float(np.linalg.norm(a - b, axis=2).mean())
    return round(max(0.0, 100.0 - de), 1)


def _flat_rgb(img: np.ndarray) -> np.ndarray:
    img = np.asarray(img)
    rgb = img[..., :3].astype(np.float32)
    if img.ndim == 3 and img.shape[2] == 4:
        a = img[..., 3:4].astype(np.float32) / 255.0
        rgb = rgb * a + 255.0 * (1 - a)
    return rgb.clip(0, 255).astype(np.uint8)


def ssim(original: np.ndarray, rendered: np.ndarray, side: int = 256) -> float:
    """SSIM en gris a `side` px por el lado largo (ventana gaussiana 11/1,5, como Wang et al. 2004), sobre blanco
    los dos. 1 = igual."""
    def prep(img):
        g = cv2.cvtColor(_flat_rgb(img), cv2.COLOR_RGB2GRAY)
        h, w = g.shape
        k = side / max(h, w)
        return cv2.resize(g, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    a = prep(original).astype(np.float64)
    b = prep(rendered).astype(np.float64)
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    blur = lambda x: cv2.GaussianBlur(x, (11, 11), 1.5)  # noqa: E731
    mu_a, mu_b = blur(a), blur(b)
    va, vb, cov = blur(a * a) - mu_a ** 2, blur(b * b) - mu_b ** 2, blur(a * b) - mu_a * mu_b
    m = ((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (va + vb + c2))
    return round(float(m.mean()), 4)
