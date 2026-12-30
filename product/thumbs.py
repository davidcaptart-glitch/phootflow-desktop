"""Miniaturas de las fotos de PRODUCT STUDIO (sin ventanas).

Salen de `studio.quick_thumb` (el JPEG incrustado de los RAW, o la propia imagen) y se guardan en
%APPDATA%\\PhootFlow\\product\\miniaturas\\<id>-<mtime>.jpg: si la foto cambia, cambia el nombre.
"""
from __future__ import annotations

import glob
import os

SIDE = 360


def cache_dir(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "product", "miniaturas")
    os.makedirs(d, exist_ok=True)
    return d


def _cut_thumb(path: str) -> bytes | None:
    """Un PNG con transparencia (un recorte), sobre blanco: el JPEG enseñaba el fondo quitado. None si no la tiene."""
    if not path.lower().endswith(".png"):
        return None
    import cv2
    import numpy as np
    try:
        a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    except (OSError, cv2.error):
        return None
    if a is None or a.ndim != 3 or a.shape[2] != 4 or a.dtype != np.uint8:
        return None
    f = SIDE / max(a.shape[:2])
    al = a[..., 3:].astype(np.float32) / 255
    rgb = a[..., :3] * al + 255 * (1 - al)
    if f < 1:
        rgb = cv2.resize(rgb, (max(1, round(a.shape[1] * f)), max(1, round(a.shape[0] * f))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", np.clip(rgb + 0.5, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return buf.tobytes() if ok else None


def thumbnail(cfg_dir: str, rec: dict) -> str | None:
    """Ruta de la miniatura de la ficha `rec` de flow_assets, o None si no se puede hacer."""
    path = rec.get("path", "")
    if not os.path.isfile(path):
        return None
    try:
        mt = f"{int(os.path.getmtime(path))}g" + ("b" if path.lower().endswith(".png") else "")      # «g»: las de 360 px
    except OSError:
        return None
    d = cache_dir(cfg_dir)
    out = os.path.join(d, f"{rec['id']}-{mt}.jpg")
    if os.path.isfile(out):
        return out
    data = _cut_thumb(path)
    if data is None:
        from studio import quick_thumb
        data = quick_thumb(path, SIDE)
    if not data:
        return None
    for old in glob.glob(os.path.join(d, rec["id"] + "-*.jpg")):
        try:
            os.remove(old)
        except OSError:
            pass
    with open(out, "wb") as f:
        f.write(data)
    return out
