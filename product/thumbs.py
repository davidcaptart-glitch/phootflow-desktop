"""Miniaturas de las fotos de PRODUCT STUDIO (sin ventanas).

Salen de `studio.quick_thumb` (el JPEG incrustado de los RAW, o la propia imagen) y se guardan en
%APPDATA%\\PhootFlow\\product\\miniaturas\\<id>-<mtime>.jpg: si la foto cambia, cambia el nombre.
"""
from __future__ import annotations

import glob
import os

SIDE = 180


def cache_dir(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "product", "miniaturas")
    os.makedirs(d, exist_ok=True)
    return d


def thumbnail(cfg_dir: str, rec: dict) -> str | None:
    """Ruta de la miniatura de la ficha `rec` de flow_assets, o None si no se puede hacer."""
    path = rec.get("path", "")
    if not os.path.isfile(path):
        return None
    try:
        mt = int(os.path.getmtime(path))
    except OSError:
        return None
    d = cache_dir(cfg_dir)
    out = os.path.join(d, f"{rec['id']}-{mt}.jpg")
    if os.path.isfile(out):
        return out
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
