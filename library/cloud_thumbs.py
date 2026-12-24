"""Miniaturas de lo que solo está en la nube (sin Qt; lámina LibraryNube · 1: «Las que solo están en la nube se ven
con su miniatura»).

Justo antes de liberar un archivo, LIBRARY guarda una miniatura reducida en su caché
(`biblioteca\\miniaturas_nube\\<huella de la ruta>.jpg`); si no la hay (se liberó en otro equipo o antes de esto),
se le pide una vez a la nube (`provider.thumbnail`, en Drive el `thumbnailLink`). Es una caché: borrarla (`clear`)
no quita nada más, y se vuelve a pedir lo que haga falta. Todo esto lee o escribe el disco: llámalo en un hilo.
"""
from __future__ import annotations

import hashlib
import io
import os
import shutil

DIR = os.path.join("biblioteca", "miniaturas_nube")
SIDE = 320                      # lado largo (la rejilla pinta a 132 px; la ficha de la derecha, a 254)
RAW_EXT = {".arw", ".nef", ".cr2", ".cr3", ".dng", ".raf", ".orf", ".rw2", ".pef", ".srw"}


def folder(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, DIR)


def path_for(cfg_dir: str, path: str) -> str:
    key = hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode("utf-8")).hexdigest()[:24]
    return os.path.join(folder(cfg_dir), key + ".jpg")


def cached(cfg_dir: str, path: str) -> str | None:
    p = path_for(cfg_dir, path)
    return p if os.path.isfile(p) else None


def _save_image(img, dst: str) -> str:
    from PIL import ImageOps
    img = ImageOps.exif_transpose(img)
    img.thumbnail((SIDE, SIDE))
    if img.mode not in ("RGB", "L"):
        from PIL import Image
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.convert("RGBA").split()[-1])
        img = bg
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".part"
    img.convert("RGB").save(tmp, "JPEG", quality=82)
    os.replace(tmp, dst)
    return dst


def save_from_file(cfg_dir: str, path: str) -> str | None:
    """La miniatura de `path` (aún en este equipo) a la caché. None si no es una imagen que se pueda leer."""
    dst = path_for(cfg_dir, path)
    if os.path.isfile(dst):
        return dst
    try:
        from PIL import Image
        if os.path.splitext(path)[1].lower() in RAW_EXT:
            import rawpy
            with rawpy.imread(path) as r:
                th = r.extract_thumb()
            if th.format != rawpy.ThumbFormat.JPEG:
                return None
            return _save_image(Image.open(io.BytesIO(th.data)), dst)
        with Image.open(path) as im:
            im.draft("RGB", (SIDE * 2, SIDE * 2))
            return _save_image(im.copy() if im.mode != "P" else im.convert("RGBA"), dst)
    except Exception:                                # noqa: BLE001 — sin miniatura, se ve el icono del tipo
        return None


def save_bytes(cfg_dir: str, path: str, data: bytes) -> str | None:
    """La miniatura que dio la nube, reducida, a la caché."""
    try:
        from PIL import Image
        return _save_image(Image.open(io.BytesIO(data)), path_for(cfg_dir, path))
    except Exception:                                # noqa: BLE001
        return None


def size(cfg_dir: str) -> int:
    d = folder(cfg_dir)
    try:
        return sum(e.stat().st_size for e in os.scandir(d) if e.is_file())
    except OSError:
        return 0


def clear(cfg_dir: str) -> int:
    """Borra la caché entera (solo las miniaturas). Devuelve los bytes que ocupaba."""
    n = size(cfg_dir)
    shutil.rmtree(folder(cfg_dir), ignore_errors=True)
    return n
