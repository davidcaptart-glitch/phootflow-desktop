"""Miniaturas de los diseños de TATTOO STUDIO (QtGui sin ventanas: sirve desde las pruebas).

- .pfvector: su primera mesa de trabajo con el pintor de Vector (`vector_render`).
- .svg: siempre saneado con AI Core (`sanitize`, lista blanca) antes de pintarlo (`render`).
- Imágenes: Pillow (los RAW no tienen miniatura aquí: icono genérico).
- Diseños de Graphics: icono genérico.
Caché en %APPDATA%\\PhootFlow\\tattoo\\miniaturas\\<id>-<mtime>.png (en grande, <id>-<mtime>@<px>.png): si el archivo cambia, cambia el nombre.
"""
from __future__ import annotations

import glob
import os

import numpy as np

SIDE = 180


def cache_dir(cfg_dir: str, sub: str = "tattoo") -> str:
    d = os.path.join(cfg_dir, sub, "miniaturas")
    os.makedirs(d, exist_ok=True)
    return d


def _save_rgba(a: np.ndarray, path: str) -> None:
    from PIL import Image
    Image.fromarray(a, "RGBA").save(path)


def _vector(src: str, out: str, side: int = SIDE) -> None:
    import vector_model as VM
    import vector_render as VR
    doc = VM.load(src)
    ab = doc["artboards"][0] if doc.get("artboards") else None
    w, h = (ab["w"], ab["h"]) if ab else (side, side)
    VR.export_png(doc, out, 0 if ab else None, side / max(w, h, 1.0))


def _svg(src: str, out: str, side: int = SIDE) -> None:
    from ai_core.vectorize.render import fit, render
    from ai_core.vectorize.sanitize import sanitize
    with open(src, "rb") as f:
        data = f.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("SVG demasiado grande para la miniatura")
    res = sanitize(data)
    w, h = fit(res.width or side, res.height or side, side)
    _save_rgba(render(res.svg, w, h), out)


def _image(src: str, out: str, side: int = SIDE) -> None:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 100_000_000
    with Image.open(src) as im:
        im.draft("RGB", (side * 2, side * 2))
        im = im.convert("RGBA")
        im.thumbnail((side, side))
        im.save(out)


def icon(pm):
    """La miniatura como icono de lista, también con sus colores cuando está elegida (Qt la teñía de azul)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    if not pm.isNull() and pm.hasAlphaChannel():             # la tinta negra sin fondo no se vería de noche: sobre papel blanco
        paper = QPixmap(pm.size())
        paper.fill(Qt.white)
        p = QPainter(paper)
        p.drawPixmap(0, 0, pm)
        p.end()
        pm = paper
    ic = QIcon(pm)
    ic.addPixmap(pm, QIcon.Selected)
    return ic


def _out(cfg_dir: str, rec: dict, sub: str, side: int = SIDE) -> str | None:
    try:
        return os.path.join(cache_dir(cfg_dir, sub), f"{rec.get('id') or 'x'}-{int(os.path.getmtime(rec.get('path', '')))}{'' if side == SIDE else f'@{side}'}.png")
    except OSError:
        return None


def ready(cfg_dir: str, rec: dict, sub: str = "tattoo", side: int = SIDE) -> str | None:
    """La miniatura si ya está hecha, sin hacerla."""
    out = _out(cfg_dir, rec, sub, side)
    return out if out and os.path.exists(out) else None


def thumbnail(cfg_dir: str, rec: dict, sub: str = "tattoo", side: int = SIDE) -> str | None:
    """Ruta de la miniatura del recurso `rec` (ficha de flow_assets) o None si no se puede hacer. `sub`: carpeta
    de la caché (cada workspace la suya: BRAND STUDIO usa «marcas»). `side`: los px de su lado largo; cada tamaño, en su archivo."""
    src = rec.get("path", "")
    if not os.path.isfile(src):
        return None
    ext = os.path.splitext(src)[1].lower()
    fn = {".pfvector": _vector, ".svg": _svg}.get(ext)
    if fn is None and rec.get("kind") in ("image", "photo"):
        fn = _image
    if fn is None:
        return None
    key, out = rec.get("id") or "x", _out(cfg_dir, rec, sub, side)
    if out is None:
        return None
    if os.path.exists(out):
        return out
    try:
        fn(src, out, side)
    except Exception:  # noqa: BLE001 — una miniatura que no sale no debe romper la vista
        return None
    for old in glob.glob(os.path.join(cache_dir(cfg_dir, sub), f"{key}-*.png")):
        if os.path.basename(old).split("@")[0].removesuffix(".png") != os.path.basename(out).split("@")[0].removesuffix(".png"):
            try:
                os.remove(old)
            except OSError:
                pass
    return out
