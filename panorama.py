"""Panorama (sin Qt): varias tomas que se solapan → una foto. Lo usa Studio («Combinar en panorama»); vale para
cualquier entorno (Real Estate, Product…).

1. **Registrar** (`register`): el Stitcher de OpenCV sobre copias de 8 bits reducidas (`REG_PX`) encuentra los
   puntos comunes y la cámara de cada toma (focal, centro y giro, con la corrección de onda que deja el horizonte
   recto). OpenCV solo sabe componer en 8 bits con su compensación de exposición, así que la composición es propia.
2. **Componer** (`compose`): cada toma en sRGB **lineal float** (las de `engine.load_linear`, RAW incluidos, sin
   perder rango) se proyecta (`PROJECTIONS`: esférica, cilíndrica o plana) con `cv2.PyRotationWarper` y se funde
   con pesos que caen hacia el borde de cada toma (sin costuras duras); si dos tomas tienen brillos distintos se
   igualan con la ganancia medida en lo que comparten (`_gains`).
3. **Recortar** (`inner_rect`): el mayor rectángulo sin huecos (bordes curvos de la proyección), opcional.

Los originales no se tocan nunca: el resultado se guarda aparte (`stack.save_tiff16`).
"""
from __future__ import annotations

import cv2
import numpy as np

REG_PX = 1600                      # lado largo de las copias para registrar
PROJECTIONS = {"spherical": "Esférica", "cylindrical": "Cilíndrica", "plane": "Plana"}
MAX_OUT_MP = 400                   # tope de megapíxeles del resultado (se reduce la escala si se pasa)


class PanoramaError(RuntimeError):
    pass


def _to8(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin[..., :3], 0, 1)
    s = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return cv2.cvtColor((s * 255 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR)


def _small(lin: np.ndarray, px: int) -> tuple[np.ndarray, float]:
    h, w = lin.shape[:2]
    k = min(1.0, px / max(h, w))
    if k < 1:
        lin = cv2.resize(np.ascontiguousarray(lin, np.float32), (max(8, round(w * k)), max(8, round(h * k))),
                         interpolation=cv2.INTER_AREA)
    return lin, k


def register(previews: list[np.ndarray]) -> list:
    """Cámaras (`cv2.detail.CameraParams`) de cada toma, en el tamaño de `previews` (lineal float). Lanza
    `PanoramaError` si no se pueden unir todas."""
    if len(previews) < 2:
        raise PanoramaError("Hacen falta al menos dos fotos.")
    st = cv2.Stitcher_create(cv2.Stitcher_PANORAMA)
    st.setWaveCorrection(True)
    code = st.estimateTransform([_to8(p) for p in previews])
    if code != cv2.Stitcher_OK:
        raise PanoramaError("No se encuentra cómo encajan las fotos: tienen que solaparse (un tercio, más o menos) "
                            "y tener detalle en lo que comparten.")
    comp = list(st.component())
    if len(comp) != len(previews):
        raise PanoramaError(f"Solo encajan {len(comp)} de las {len(previews)} fotos.")
    cams = st.cameras()
    order = [comp.index(i) for i in range(len(previews))]
    return [cams[j] for j in order]


def _K(cam, s: float) -> np.ndarray:
    K = cam.K().astype(np.float32)
    K[0, 0] *= s
    K[1, 1] *= s
    K[0, 2] *= s
    K[1, 2] *= s
    return K


def _feather(h: int, w: int) -> np.ndarray:
    """Peso de cada píxel de una toma: 1 en el centro, cae hasta casi 0 en el borde."""
    y = np.minimum(np.arange(h), np.arange(h)[::-1]).astype(np.float32) / max(1, h / 2)
    x = np.minimum(np.arange(w), np.arange(w)[::-1]).astype(np.float32) / max(1, w / 2)
    return (np.minimum(y[:, None], x[None, :]) + 1e-3).astype(np.float32)


def _gains(warped: list, masks: list, corners: list) -> list[float]:
    """Ganancia de cada toma para que coincida con las demás donde se solapan (la primera = 1)."""
    n = len(warped)
    g = [1.0] * n
    for i in range(1, n):
        num, den = [], []
        for j in range(i):
            (xi, yi), (xj, yj) = corners[i], corners[j]
            hi, wi = masks[i].shape
            hj, wj = masks[j].shape
            x0, y0 = max(xi, xj), max(yi, yj)
            x1, y1 = min(xi + wi, xj + wj), min(yi + hi, yj + hj)
            if x1 <= x0 or y1 <= y0:
                continue
            a = (slice(y0 - yi, y1 - yi), slice(x0 - xi, x1 - xi))
            b = (slice(y0 - yj, y1 - yj), slice(x0 - xj, x1 - xj))
            both = (masks[i][a] > 0) & (masks[j][b] > 0)
            if both.sum() < 100:
                continue
            li = warped[i][a].mean(axis=2)[both]
            lj = warped[j][b].mean(axis=2)[both] * g[j]
            ok = (li > 0.01) & (li < 0.9) & (lj > 0.01) & (lj < 0.9)
            if ok.sum() > 50:
                num.append(float(np.median(lj[ok])))
                den.append(float(np.median(li[ok])))
        if num and sum(den) > 0:
            g[i] = float(np.clip(sum(num) / sum(den), 0.25, 4.0))
    return g


def compose(frames, cams: list, scale: float, projection: str = "spherical", progress=None) -> tuple:
    """(panorama lineal float32, máscara uint8). `frames`: arrays lineales o funciones que los devuelven (una a una
    en memoria); `scale` = tamaño de las tomas / tamaño con el que se registraron."""
    if projection not in PROJECTIONS:
        projection = "spherical"
    get = [f if callable(f) else (lambda f=f: f) for f in frames]
    focal = float(np.median([c.focal for c in cams])) * scale
    warper = cv2.PyRotationWarper(projection, focal)
    warped, masks, corners = [], [], []
    for i, c in enumerate(cams):
        img = np.ascontiguousarray(get[i]()[..., :3], np.float32)
        K, R = _K(c, scale), c.R.astype(np.float32)
        x, y, w, h = warper.warpRoi((img.shape[1], img.shape[0]), K, R)
        if w * h > MAX_OUT_MP * 1e6:
            raise PanoramaError("El panorama saldría demasiado grande: combínalo a menor tamaño.")
        corner, wimg = warper.warp(img, K, R, cv2.INTER_LINEAR, cv2.BORDER_REFLECT)
        _, wm = warper.warp(_feather(*img.shape[:2]), K, R, cv2.INTER_LINEAR, cv2.BORDER_CONSTANT)
        del img
        warped.append(wimg)
        masks.append(wm)
        corners.append(tuple(corner))
        if progress:
            progress(i + 1, len(cams) + 1)
    x0 = min(c[0] for c in corners)
    y0 = min(c[1] for c in corners)
    x1 = max(c[0] + m.shape[1] for c, m in zip(corners, masks))
    y1 = max(c[1] + m.shape[0] for c, m in zip(corners, masks))
    if (x1 - x0) * (y1 - y0) > MAX_OUT_MP * 1e6:
        raise PanoramaError("El panorama saldría demasiado grande: combínalo a menor tamaño.")
    corners = [(c[0] - x0, c[1] - y0) for c in corners]
    gains = _gains(warped, masks, corners)
    acc = np.zeros((y1 - y0, x1 - x0, 3), np.float32)
    wsum = np.zeros((y1 - y0, x1 - x0), np.float32)
    for wimg, wm, (cx, cy), g in zip(warped, masks, corners, gains):
        h, w = wm.shape
        wt = wm ** 2                                   # transición más corta: menos fantasmas en lo que se mueve
        acc[cy:cy + h, cx:cx + w] += wimg * (wt * g)[..., None]
        wsum[cy:cy + h, cx:cx + w] += wt
    mask = (wsum > 1e-4).astype(np.uint8)
    pano = acc / np.maximum(wsum, 1e-6)[..., None]
    if progress:
        progress(len(cams) + 1, len(cams) + 1)
    return np.clip(pano, 0, None), mask


def inner_rect(mask: np.ndarray, px: int = 600) -> tuple[int, int, int, int]:
    """(x0, y0, x1, y1): el mayor rectángulo que solo tiene píxeles válidos (sobre la máscara reducida a `px`)."""
    h, w = mask.shape
    k = min(1.0, px / max(h, w))
    m = cv2.resize(mask, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_NEAREST) > 0
    m = cv2.erode(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0     # un píxel de margen por el redondeo
    hh, ww = m.shape
    heights = np.zeros(ww, np.int32)
    best, rect = 0, (0, 0, ww, hh)
    for y in range(hh):
        heights = np.where(m[y], heights + 1, 0)
        stack: list[int] = []
        for x in range(ww + 1):
            cur = heights[x] if x < ww else 0
            start = x
            while stack and heights[stack[-1]] >= cur:
                top = stack.pop()
                hgt = heights[top]
                left = stack[-1] + 1 if stack else 0
                area = hgt * (x - left)
                if area > best:
                    best, rect = area, (left, y - hgt + 1, x, y + 1)
                start = left
            del start
            stack.append(x)
    x0, y0, x1, y1 = rect
    return (int(np.ceil(x0 / k)), int(np.ceil(y0 / k)), int(min(w, np.floor(x1 / k))), int(min(h, np.floor(y1 / k))))


def stitch(frames, projection: str = "spherical", crop: bool = True, progress=None) -> tuple[np.ndarray, dict]:
    """Todo el panorama: (foto lineal float32, informe). `frames`: arrays lineales o funciones que los devuelven."""
    get = [f if callable(f) else (lambda f=f: f) for f in frames]
    previews, scales = [], []
    for g in get:
        img = g()
        sm, k = _small(img, REG_PX)
        previews.append(sm)
        scales.append(k)
        del img
    if max(scales) - min(scales) > 1e-3:
        raise PanoramaError("Las fotos tienen que ser del mismo tamaño.")
    cams = register(previews)
    pano, mask = compose(get, cams, 1.0 / scales[0], projection, progress)
    rep = {"projection": projection, "size": (pano.shape[1], pano.shape[0]), "cropped": False}
    if crop:
        x0, y0, x1, y1 = inner_rect(mask)
        if x1 - x0 > 16 and y1 - y0 > 16:
            pano = pano[y0:y1, x0:x1]
            rep.update(cropped=True, size=(pano.shape[1], pano.shape[0]))
    else:
        pano = np.where(mask[..., None] > 0, pano, 1.0)                   # fuera de las fotos, blanco
    return np.ascontiguousarray(pano, np.float32), rep
