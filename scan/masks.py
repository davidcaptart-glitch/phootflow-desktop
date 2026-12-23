"""El objeto separado del fondo en cada foto, con el modelo de recorte que ya usa PRODUCT (IS-Net, en este equipo).

La silueta es lo que da la forma. Para situar las cámaras se hace al revés: el objeto se **tapa** y se miran el papel y la mesa, que no
brillan. Así salió la taza, que con el objeto a la vista no salía.
"""
from __future__ import annotations

import cv2
import numpy as np

PAD = 0.18                                   # aire alrededor del objeto en la segunda pasada
COVER = 0.02                                 # lo que sobresale la tapa, en lados largos


def default_net(rgb: np.ndarray) -> np.ndarray:
    from product import cutout
    return cutout.predict(rgb)


def _main(a: np.ndarray) -> tuple[np.ndarray, tuple] | None:
    n, lab, st, _c = cv2.connectedComponentsWithStats((a > 0.5).astype(np.uint8))
    if n < 2:
        return None
    k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    return lab == k, tuple(int(v) for v in st[k][:4])


def _run(net, rgb: np.ndarray) -> np.ndarray:
    return cv2.resize(np.asarray(net(rgb), np.float32), (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)


def inside(rgb: np.ndarray, box, net=default_net) -> np.ndarray:
    """El objeto dentro de `box` (x0, y0, x1, y1): el modelo mira solo ahí, así que ve más detalle y menos fondo."""
    H, W = rgb.shape[:2]
    x0, y0, x1, y1 = (int(round(v)) for v in (max(0, box[0]), max(0, box[1]), min(W, box[2]), min(H, box[3])))
    out = np.zeros((H, W), np.float32)
    if x1 - x0 < 16 or y1 - y0 < 16:
        return out
    a = _run(net, np.ascontiguousarray(rgb[y0:y1, x0:x1]))
    got = _main(a)
    if got is not None:
        r = max(3, round(max(H, W) / 230) | 1)
        out[y0:y1, x0:x1] = a * cv2.dilate(got[0].astype(np.uint8), np.ones((r, r), np.uint8))
    return out


def find(rgb: np.ndarray, net=default_net) -> np.ndarray:
    """Alfa del objeto (0..1), del tamaño de la foto; vacía si no lo encuentra."""
    got = _main(_run(net, rgb))
    if got is None:
        return np.zeros(rgb.shape[:2], np.float32)
    x, y, w, h = got[1]
    q = PAD * max(w, h)
    return inside(rgb, (x - q, y - q, x + w + q, y + h + q), net)


def cover(alpha: np.ndarray) -> np.ndarray:
    """La máscara para COLMAP: negro = no mirar. El objeto, con un margen para que no quede ni su borde."""
    r = max(3, round(max(alpha.shape) * COVER) | 1)
    return (1 - cv2.dilate((alpha > 0.3).astype(np.uint8), np.ones((r, r), np.uint8))) * 255


def distance(alpha: np.ndarray) -> np.ndarray:
    """px hasta el borde de la silueta: positivo dentro, negativo fuera."""
    m = (alpha > 0.5).astype(np.uint8)
    if m.all():
        return np.full(m.shape, float(max(m.shape)), np.float32)
    if not m.any():
        return np.full(m.shape, -float(max(m.shape)), np.float32)
    a, b = (cv2.distanceTransform(x, cv2.DIST_L2, 5) for x in (m, 1 - m))
    return np.where(m > 0, a - 0.5, 0.5 - b).astype(np.float32)
