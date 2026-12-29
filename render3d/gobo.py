"""Sombra con una imagen propia: un logotipo, una ventana, una celosía (sin Qt al importar).

Lo que se guarda con la escena no es la imagen sino por dónde pasa la luz: gris, blanco = pasa. De una con partes transparentes tapa
lo que está pintado, sea del color que sea; de una sin transparencias, lo oscuro. Fuera de la imagen sigue lo que haya en su borde.
`li["gobo"]` = «image», con `gobo_tex` (en `doc["textures"]`), `gobo_size` (1 = dos tercios de lo que alcanza la sombra), `gobo_turn`
(grados) y `gobo_invert`. La luz de las ventanas y hojas de siempre (`glsl.GOBOS`) no cambia.
"""
from __future__ import annotations

import io
import math
import os

import numpy as np

from render3d import scene as SC
from render3d import scene_doc as SD

IMAGE = "image"
SIDE, PAD = 1024, 4
MAX_BYTES, MAX_PIXELS = 200 * 2 ** 20, 200_000_000
EXTS = ("png", "jpg", "jpeg", "webp", "tif", "tiff", "bmp", "svg")


def _svg(path: str) -> np.ndarray:
    from ai_core.vectorize import render as VR
    from ai_core.vectorize.sanitize import sanitize
    with open(path, "rb") as f:
        clean = sanitize(f.read())
    w, h = VR.fit(clean.width, clean.height, SIDE)
    return VR.render(clean.svg, w, h)


def _pixels(path: str) -> np.ndarray:
    from PIL import Image, ImageOps
    im = Image.open(path)
    if im.width * im.height > MAX_PIXELS:
        raise ValueError("La imagen es demasiado grande")
    im = ImageOps.exif_transpose(im)
    if im.mode.startswith("I;16") or im.mode in ("I", "F"):
        a = np.asarray(im, float)
        im = Image.fromarray(np.uint8(255 * (a - a.min()) / max(float(np.ptp(a)), 1e-9)))
    im = im.convert("RGBA")
    im.thumbnail((SIDE, SIDE), Image.LANCZOS)
    return np.asarray(im)


def read(path: str) -> np.ndarray:
    """Por dónde pasa la luz, 0…255. `ValueError` si no se puede leer o no taparía nada."""
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("La imagen es demasiado grande")
    try:
        a = (_svg if path.lower().endswith(".svg") else _pixels)(path).astype(float)
    except (OSError, SyntaxError) as e:
        raise ValueError("No se puede leer esa imagen") from e
    alpha = a[..., 3] / 255 if a.shape[2] > 3 else np.ones(a.shape[:2])
    if (alpha < 0.5).mean() > 0.02:
        lit = 1 - alpha
    else:
        lit = a[..., :3] @ [0.2126, 0.7152, 0.0722] / 255
        lo, hi = np.percentile(lit, (2, 98))
        if hi - lo < 0.08:                                     # un logotipo fino en un papel grande: esos extremos no lo ven
            lo, hi = lit.min(), lit.max()
        lit = np.clip((lit - lo) / max(hi - lo, 1e-9), 0, 1) if hi - lo > 0.08 else lit
    if np.ptp(lit) < 0.08:
        raise ValueError("Esa imagen es toda igual: no dibujaría ninguna sombra")
    return np.uint8(np.round(lit * 255))


def set_image(doc: dict, blobs: SD.Blobs, li: dict, path: str) -> None:
    """La pone delante de la luz, copiada en el proyecto."""
    from PIL import Image
    lit = read(path)
    b = io.BytesIO()
    Image.fromarray(lit).save(b, "PNG", optimize=True)
    tid = SC.new_id()
    doc["textures"][tid] = {"name": os.path.splitext(os.path.basename(path))[0][:200], "mime": "image/png", "wrap": "clamp",
                            "file": blobs.put_tex(b.getvalue(), "image/png")}
    li.update(SC.light(**{**li, "gobo": IMAGE, "gobo_tex": tid}))
    prune(doc)


def prune(doc: dict) -> None:
    SD.prune(doc, SD.used_materials(doc))


def cell(data: bytes) -> np.ndarray:
    """La imagen centrada en un cuadro de `SIDE`, con el borde repetido alrededor."""
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("L")
    k = (SIDE - 2 * PAD) / max(im.size)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.BILINEAR)
    a = np.asarray(im)
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    out = np.full((SIDE, SIDE), 255 if edge.mean() > 127 else 0, np.uint8)
    y, x = (SIDE - a.shape[0]) // 2, (SIDE - a.shape[1]) // 2
    out[y:y + a.shape[0], x:x + a.shape[1]] = a
    return out


def placement(li: dict, row: int) -> tuple[float, float, float, float]:
    """Lo que pide el sombreador: coseno y seno entre el tamaño, su cuadro y si va al revés."""
    a, s = math.radians(li.get("gobo_turn", 0.0)), li.get("gobo_size", 1.0)
    return math.cos(a) / s, math.sin(a) / s, float(row), 1.0 if li.get("gobo_invert") else 0.0
