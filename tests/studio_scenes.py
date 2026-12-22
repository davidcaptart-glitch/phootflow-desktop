"""Fotos sintéticas para las herramientas de STUDIO: una sala dibujada (paredes, puerta, cuadros, mesa con cosas de
color y una ventana), en lineal, con el defecto que se pida. Ninguna es de verdad ni sale nadie."""
import os

import cv2
import numpy as np

import engine as E

W, H = 1500, 1000


def room(w: int = W, h: int = H, seed: int = 0) -> np.ndarray:
    """La sala bien hecha, en lineal 0..1 (exposición y color correctos, recta)."""
    k = w / 1500
    img = np.zeros((h, w, 3), np.float32)
    x = np.linspace(0, 1, w, dtype=np.float32)
    img[:] = (0.26 + 0.10 * x)[None, :, None]                                 # pared gris claro

    def box(x0, y0, x1, y1, c):
        cv2.rectangle(img, (int(x0 * k), int(y0 * k)), (int(x1 * k) - 1, int(y1 * k) - 1), c, -1)
    box(0, 760, 1500, 1000, (0.10, 0.085, 0.07))                              # suelo
    box(0, 745, 1500, 762, (0.55, 0.55, 0.55))                                # rodapié
    box(140, 230, 400, 745, (0.55, 0.55, 0.54))                               # puerta
    for x0 in (165, 285):
        box(x0, 270, x0 + 90, 470, (0.42, 0.42, 0.42))
        box(x0, 510, x0 + 90, 710, (0.42, 0.42, 0.42))
    box(1090, 120, 1390, 520, (0.62, 0.62, 0.62))                             # ventana
    box(1110, 140, 1230, 500, (0.55, 0.70, 0.86))
    box(1250, 140, 1370, 500, (0.55, 0.70, 0.86))
    box(560, 170, 720, 390, (0.05, 0.05, 0.05))                               # cuadros
    box(575, 185, 705, 375, (0.60, 0.16, 0.10))
    box(800, 170, 960, 390, (0.05, 0.05, 0.05))
    box(815, 185, 945, 375, (0.10, 0.30, 0.16))
    box(520, 640, 1010, 665, (0.22, 0.12, 0.05))                              # mesa
    box(560, 665, 590, 900, (0.18, 0.10, 0.04))
    box(940, 665, 970, 900, (0.18, 0.10, 0.04))
    box(620, 520, 680, 640, (0.75, 0.75, 0.75))                               # jarra
    box(740, 560, 850, 640, (0.62, 0.42, 0.06))
    box(890, 575, 950, 640, (0.08, 0.14, 0.42))
    rng = np.random.default_rng(seed)
    tex = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 2.5)
    img *= (1 + 0.10 * tex[..., None])
    return np.clip(cv2.GaussianBlur(img, (0, 0), 0.8), 0, 1)


def srgb8(lin: np.ndarray, noise: float = 0.0, seed: int = 1) -> np.ndarray:
    """Lineal -> sRGB de 8 bits (BGR, para guardarla), con ruido de `noise` niveles."""
    x = np.clip(lin, 0, 1)
    y = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 1e-9), 1 / 2.4) - 0.055) * 255
    if noise:
        y = y + np.random.default_rng(seed).normal(0, noise, y.shape)
    return np.clip(np.round(y), 0, 255).astype(np.uint8)[..., ::-1]


def tilted(lin: np.ndarray, deg: float) -> np.ndarray:
    return np.clip(E.rotate(lin, deg), 0, 1)


def save(folder: str, name: str, lin: np.ndarray, noise: float = 0.0) -> str:
    p = os.path.join(folder, name)
    cv2.imencode(".jpg", srgb8(lin, noise), [cv2.IMWRITE_JPEG_QUALITY, 97])[1].tofile(p)
    return p


def dark(ev: float = -2.5) -> np.ndarray:
    return room() * 2.0 ** ev


def crooked(deg: float = 3.5) -> np.ndarray:
    return tilted(room(), deg)


def tinted(gains=(1.20, 1.0, 0.72)) -> np.ndarray:
    """Con una luz de bombilla sin corregir."""
    return np.clip(room() * np.array(gains, np.float32) * 0.9, 0, 1)


def painted_face() -> tuple[np.ndarray, np.ndarray]:
    """La sala con un parche del color de la piel y la fila que daría el detector en ese sitio (a 1024 px). No es la
    cara de nadie: es un rectángulo."""
    lin = room()
    lin[300:560, 560:760] = (0.42, 0.24, 0.16)
    row = np.array([[560, 300, 200, 260, 620, 400, 700, 400, 660, 440, 630, 490, 690, 490, 0]], np.float32) * 1024 / W
    row[0, 14] = 0.95
    return lin, row


def sea(deg: float = 0.0, w: int = 1200, h: int = 800) -> np.ndarray:
    """Cielo liso y mar, sin ninguna vertical."""
    img = np.zeros((h, w, 3), np.float32)
    img[:h // 2] = (0.45, 0.58, 0.78)
    img[h // 2:] = (0.05, 0.13, 0.19)
    img = cv2.GaussianBlur(img, (0, 0), 0.8)
    return tilted(img, deg) if deg else img
