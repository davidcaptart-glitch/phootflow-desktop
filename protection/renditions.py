"""Versiones para compartir («renditions») (sin Qt): la vista reducida, con marca y sin metadatos que sale del equipo.

`render(src, profile, cache_dir, version_id=None, fields=None)`:

- lee el archivo **solo para leer** (JPEG, PNG, TIFF de 8/16 bits, WebP, BMP); orientación EXIF aplicada; la
  transparencia, sobre blanco;
- reduce al `max_px` del perfil por el lado largo (nunca amplía);
- quema las marcas del perfil (`watermark.apply`) con los datos (`fields`: studio, guest, code, project, date);
- guarda un JPEG **sin EXIF, GPS ni perfil de cámara** en la caché, con nombre = huella de (versión, perfil, datos):
  la misma petición devuelve el mismo archivo sin rehacerlo, y una versión nueva del original da otro.

Los RAW, documentos y diseños los convierte antes el `ShareSource` de su módulo (C2/C6): aquí llega una imagen.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

import numpy as np
from PIL import Image, ImageOps

from protection import watermark as WM
from protection.profiles import clean_profile
from textos import claro

ALGO = 1                      # súbelo si cambia cómo se pinta: invalida la caché
READABLE = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp")


class RenditionError(ValueError):
    pass


def default_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "proteccion", "vistas")


def _sha256(path: str) -> str:
    from storage.registry import content_hash
    return content_hash(path)


def key_for(version_id: str, profile: dict, fields: dict | None) -> str:
    p = {k: v for k, v in profile.items() if k not in ("label", "_doc")}
    used = {k: str((fields or {}).get(k) or "") for k in WM.FIELDS}
    blob = json.dumps({"a": ALGO, "v": version_id, "p": p, "f": used}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _to_rgb(im: Image.Image) -> np.ndarray:
    im = ImageOps.exif_transpose(im)
    if im.mode in ("I;16", "I;16B", "I;16L", "I"):
        a = np.asarray(im, dtype=np.float32)
        a = a / 257.0 if a.max() > 255 else a
        return np.repeat(np.clip(a + 0.5, 0, 255).astype(np.uint8)[..., None], 3, axis=2)
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    return np.array(im.convert("RGB"))


def _read(src: str) -> np.ndarray:
    if os.path.splitext(src)[1].lower() not in READABLE:
        raise RenditionError("Este archivo necesita convertirse antes en imagen.")
    try:
        with Image.open(src) as im:
            return _to_rgb(im)
    except (OSError, ValueError) as e:
        import cv2                         # TIFF de 16 bits en color que Pillow no abre
        a = cv2.imdecode(np.fromfile(src, np.uint8), cv2.IMREAD_UNCHANGED)
        if a is None:
            raise RenditionError(f"No se puede leer la imagen: {claro(e)}") from e
        if a.dtype != np.uint8:
            a = (a.astype(np.float32) / 257.0 + 0.5).clip(0, 255).astype(np.uint8)
        if a.ndim == 2:
            a = np.repeat(a[..., None], 3, axis=2)
        if a.shape[2] == 4:
            al = a[..., 3:4].astype(np.float32) / 255.0
            a = (a[..., :3] * al + 255 * (1 - al) + 0.5).astype(np.uint8)
        return np.ascontiguousarray(a[..., ::-1])


def _fit(rgb: np.ndarray, max_px: int) -> np.ndarray:
    h, w = rgb.shape[:2]
    if not max_px or max(h, w) <= max_px:
        return rgb
    k = max_px / max(h, w)
    im = Image.fromarray(rgb).resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    return np.array(im)


def render(src: str, profile: dict, cache_dir: str, version_id: str | None = None,
           fields: dict | None = None) -> dict:
    """{path, width, height, profile, version_id, key, marked, cached}."""
    if not os.path.isfile(src):
        raise RenditionError("No existe el archivo.")
    profile = clean_profile(profile)
    version_id = version_id or _sha256(src)
    f = dict(fields or {})
    if not str(f.get("studio") or "").strip():
        f["studio"] = "Vista previa"
    key = key_for(version_id, profile, f)
    out = os.path.join(cache_dir, key[:2], key + ".jpg")
    marked = any(m["mode"] != "none" and m["opacity"] > 0 for m in profile["marks"])
    if os.path.isfile(out):
        with Image.open(out) as im:
            w, h = im.size
        os.utime(out, None)                # último uso, para `prune`
        return {"path": out, "width": w, "height": h, "profile": profile["id"], "version_id": version_id,
                "key": key, "marked": marked, "cached": True}
    rgb = _fit(_read(src), profile["max_px"])
    rgb = WM.apply(rgb, profile["marks"], f)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".part"
    import jpeg_out
    jpeg_out.save(Image.fromarray(rgb), tmp, quality=profile["quality"], optimize=True, progressive=True)
    os.replace(tmp, out)
    return {"path": out, "width": rgb.shape[1], "height": rgb.shape[0], "profile": profile["id"],
            "version_id": version_id, "key": key, "marked": marked, "cached": False}


def prune(cache_dir: str, max_bytes: int, keep_newer_than: float = 3600.0, keep=()) -> int:
    """Borra lo menos usado hasta caber (son copias: el original no se toca). Devuelve cuántas quitó. `keep` = rutas
    que no se tocan (las vistas de las revisiones abiertas, `collab.review_views.pinned`)."""
    keep = {os.path.normcase(os.path.abspath(k)) for k in keep}
    files = []
    for d, _dirs, names in os.walk(cache_dir):
        for n in names:
            if n.endswith(".jpg"):
                p = os.path.join(d, n)
                st = os.stat(p)
                files.append((st.st_mtime, st.st_size, p))
    total = sum(s for _, s, _ in files)
    now, removed = time.time(), 0
    for mtime, size, p in sorted(files):
        if total <= max_bytes:
            break
        if now - mtime < keep_newer_than or os.path.normcase(os.path.abspath(p)) in keep:
            continue
        try:
            os.remove(p)
            total -= size
            removed += 1
        except OSError:
            pass
    return removed
