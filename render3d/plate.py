"""Tu foto detrás del producto, y la sombra suelta que el producto deja sobre ella (sin Qt al importar).

La foto es de cada toma: `shot["plate"]` = {`tex` (en `doc["textures"]`), `zoom` (1 = llena el encuadre justo), `x`, `y` (−1…1: qué parte de lo que
sobra se ve)}. No se deforma ni deja huecos: la perspectiva se casa moviendo la cámara. `shot["ground_shadow"]` (0…1) es lo que oscurece la
sombra: sobre la foto, o suelta en el PNG con fondo transparente. Sin foto ni fondo transparente no hay dónde ponerla y no se hace nada.
"""
from __future__ import annotations

import io
import os

import numpy as np

SIDE = 8192
MAX_BYTES, MAX_PIXELS = 400 * 2 ** 20, 200_000_000


def _num(v, lo, hi, default):
    return min(hi, max(lo, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else default


def clean(s: dict) -> None:
    """Deja en la toma `s` solo lo que se usa."""
    p = s.get("plate")
    if isinstance(p, dict) and p.get("tex"):
        s["plate"] = {"tex": str(p["tex"]), "zoom": _num(p.get("zoom"), 1, 10, 1.0), "x": _num(p.get("x"), -1, 1, 0.0), "y": _num(p.get("y"), -1, 1, 0.0)}
    else:
        s.pop("plate", None)
    k = _num(s.get("ground_shadow"), 0, 1, 0.0)
    if k > 0:
        s["ground_shadow"] = k
    else:
        s.pop("ground_shadow", None)


def photo(s: dict | None) -> dict | None:
    """La foto que se ve en la imagen de esta toma; con fondo transparente, ninguna."""
    return s.get("plate") if s and not s.get("transparent") else None


def shadow(s: dict | None) -> float:
    """Cuánto oscurece la sombra suelta."""
    return s.get("ground_shadow", 0.0) if s and (s.get("transparent") or s.get("plate")) else 0.0


def placement(p: dict, size, frame: float) -> tuple[float, float, float, float]:
    """(centro u, centro v, medio ancho, medio alto) del trozo de una foto de `size` que llena un encuadre de proporción `frame`; v hacia arriba."""
    a = size[0] / size[1]
    w, h = (frame / a, 1.0) if a > frame else (1.0, a / frame)
    w, h = w / p["zoom"], h / p["zoom"]
    return 0.5 + p["x"] * (1 - w) / 2, 0.5 + p["y"] * (1 - h) / 2, w / 2, h / 2


def read(path: str):
    """La foto derecha y en sRGB, hasta `SIDE` px. También un RAW, revelado como siempre. `ValueError` si no se puede leer."""
    from PIL import Image, ImageOps
    import engine as E
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("La foto es demasiado grande")
    try:
        if os.path.splitext(path)[1].lower() in E.RAW_EXT:
            import graphics_engine as G
            a = G.load_rgb(path)
            if a is None:
                raise ValueError("No se puede leer esa foto")
            im = Image.fromarray(a)
        else:
            im = Image.open(path)
            if im.width * im.height > MAX_PIXELS:
                raise ValueError("La foto es demasiado grande")
            icc = im.info.get("icc_profile")
            im = ImageOps.exif_transpose(im)
            if im.mode.startswith("I;16") or im.mode in ("I", "F"):
                im = Image.fromarray(np.uint8(np.clip(np.asarray(im, float) / 257, 0, 255)))
            if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
                im = im.convert("RGBA")
                white = Image.new("RGBA", im.size, "white")
                im = Image.alpha_composite(white, im)
            elif icc:
                from PIL import ImageCms
                try:
                    im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB")
                except (ImageCms.PyCMSError, OSError):
                    pass                                      # un perfil roto: los colores tal cual
            im = im.convert("RGB")
    except (OSError, SyntaxError) as e:
        raise ValueError("No se puede leer esa foto") from e
    im.thumbnail((SIDE, SIDE), Image.LANCZOS)
    return im


def set_photo(doc: dict, blobs, shot: dict, path: str) -> None:
    """La pone detrás en esa toma, copiada en el proyecto sin sus datos (ni sitio, ni cámara), y con la sombra del producto."""
    import jpeg_out
    from render3d import scene as SC
    from render3d import scene_doc as SD
    b, tid = io.BytesIO(), SC.new_id()
    jpeg_out.save(read(path), b, quality=94, subsampling=0, optimize=True)
    doc["textures"][tid] = {"name": os.path.splitext(os.path.basename(path))[0][:200], "mime": "image/jpeg", "wrap": "clamp",
                            "file": blobs.put_tex(b.getvalue(), "image/jpeg")}
    shot["plate"] = {**(shot.get("plate") or {}), "tex": tid, "zoom": 1.0, "x": 0.0, "y": 0.0}
    shot.setdefault("ground_shadow", 0.8)
    clean(shot)
    SD.prune(doc, SD.used_materials(doc))
