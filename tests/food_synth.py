"""Plato sintético para las pruebas de COMIDA: mesa de madera, plato blanco, «comida» de colores, migas y una mancha.
Nada de fotos reales (es un repositorio público)."""
import os

import cv2
import numpy as np

W, H = 1600, 1200
PLATE = (800, 640, 560, 360)                # centro x, y y semiejes
FOOD = (800, 560, 230, 150)
CRUMBS = [(560, 760), (620, 820), (1000, 800), (1080, 700), (700, 880), (930, 880)]
CRUMB_NEAR = (800 + 265, 560)              # pegada a la comida
STAIN = (520, 650)


def make(path: str, dark: float = 0.7, cast=(0.0, 0.08, 0.0), size=(W, H), blur: float = 0.0) -> str:
    rng = np.random.default_rng(3)
    img = np.zeros((H, W, 3), np.float32)
    x = np.arange(W)[None, :]
    wood = 0.45 + 0.08 * np.sin(x / 9.0 + np.arange(H)[:, None] / 50.0)
    img[:] = np.stack([wood, wood * 0.7, wood * 0.45], -1)
    cv2.ellipse(img, (PLATE[0], PLATE[1]), (PLATE[2], PLATE[3]), 0, 0, 360, (0.93, 0.92, 0.9), -1, cv2.LINE_AA)
    cv2.ellipse(img, (FOOD[0], FOOD[1]), (FOOD[2], FOOD[3]), 0, 0, 360, (0.72, 0.42, 0.15), -1, cv2.LINE_AA)
    cv2.ellipse(img, (FOOD[0], FOOD[1] + 40), (FOOD[2] - 10, 40), 0, 0, 360, (0.95, 0.75, 0.1), -1, cv2.LINE_AA)
    cv2.ellipse(img, (FOOD[0], FOOD[1] + 80), (FOOD[2] - 20, 30), 0, 0, 360, (0.25, 0.55, 0.15), -1, cv2.LINE_AA)
    tex = rng.normal(0, 0.04, (H, W, 1)).astype(np.float32)
    fm = np.zeros((H, W), np.float32)
    cv2.ellipse(fm, (FOOD[0], FOOD[1]), (FOOD[2], FOOD[3] + 40), 0, 0, 360, 1, -1)
    img += tex * fm[..., None]
    for c in CRUMBS + [CRUMB_NEAR]:
        cv2.circle(img, c, 7, (0.55, 0.33, 0.12), -1, cv2.LINE_AA)
    cv2.ellipse(img, STAIN, (22, 14), 30, 0, 360, (0.6, 0.08, 0.06), -1, cv2.LINE_AA)
    img = np.clip(img * dark + np.array(cast, np.float32), 0, 1)
    if blur:
        img = cv2.GaussianBlur(img, (0, 0), blur)
    if size != (W, H):
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    u8 = (img * 255 + 0.5).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(u8, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 95])
    with open(path, "wb") as f:
        f.write(buf.tobytes())
    return path


def plate_alpha(_path, rgb8):
    """El sujeto que daría el recorte: el plato (elipse) al tamaño pedido."""
    h, w = rgb8.shape[:2]
    a = np.zeros((h, w), np.float32)
    cv2.ellipse(a, (round(PLATE[0] * w / W), round(PLATE[1] * h / H)),
                (round(PLATE[2] * w / W), round(PLATE[3] * h / H)), 0, 0, 360, 1, -1, cv2.LINE_AA)
    return a
