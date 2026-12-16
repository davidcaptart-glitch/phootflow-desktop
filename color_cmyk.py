"""CMYK común de PhootFlow (sin Qt): una sola forma de pasar RGB a CMYK en todas las exportaciones.

Antes había tres caminos distintos: el PDF de imprenta de Qt (fórmula con negro, como `simple`), el vectorizado a
PDF/EPS (`export_formats.rgb_to_cmyk`, la misma fórmula) y las imágenes (TIFF, PDF de imagen) con
`PIL.Image.convert("CMYK")`, que no genera negro: el negro salía como C=M=Y=100 %, K=0 (300 % de tinta, lo que una
imprenta rechaza) y los grises sin K. Ahora todo pasa por aquí:

- Sin perfil: `simple` / `simple_array` — K = 1 − máx(R, G, B) y el resto sobre (1 − K). Es la de Qt, así que un
  mismo color sale igual en el PDF vectorial y en un TIFF. Es **aproximada**: el color exacto lo da el perfil de la
  imprenta.
- Con el perfil ICC CMYK del fabricante (FOGRA39/51, GRACoL, el que dé): LittleCMS desde sRGB, intención relativa
  con compensación de punto negro por defecto (`INTENTS`), como `production.save_icc_raster` y `brand_core.color`.
  `to_cmyk_image` (imágenes) y `color` (un color plano, para los vectores). Las transformaciones se guardan en caché.
- `icc_info` dice si un archivo es un perfil y de qué espacio; `icc_bytes` para incrustarlo.

El PDF vectorial que escribe Qt (`graphics_engine.export_pdf`) solo sabe la fórmula: con perfil, lo exacto son los
TIFF/JPEG y los colores planos de los vectores; el PDF de Qt lo dice en su aviso.
"""
from __future__ import annotations

import os
import threading

import numpy as np

INTENTS = {"perceptual": 0, "relative": 1, "saturation": 2, "absolute": 3}
_lock = threading.Lock()
_xf: dict[tuple, object] = {}


# ------------------------------------------------------------------ sin perfil
def simple(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """RGB 0..1 → CMYK 0..1 con generación de negro (la fórmula de Qt)."""
    k = 1.0 - max(r, g, b)
    if k >= 0.9999:
        return 0.0, 0.0, 0.0, 1.0
    return (1 - r - k) / (1 - k), (1 - g - k) / (1 - k), (1 - b - k) / (1 - k), k


def simple_array(rgb: np.ndarray) -> np.ndarray:
    """RGB uint8 (h, w, 3) → CMYK uint8 (h, w, 4) con la misma fórmula que `simple`."""
    a = rgb[..., :3].astype(np.float32) / 255.0
    k = 1.0 - a.max(axis=-1)
    d = np.where(k < 0.9999, 1.0 - k, 1.0)[..., None]
    cmy = np.where((k < 0.9999)[..., None], (1.0 - a - k[..., None]) / d, 0.0)
    out = np.concatenate([cmy, k[..., None]], axis=-1)
    return (np.clip(out, 0, 1) * 255.0 + 0.5).astype(np.uint8)


# ------------------------------------------------------------------ perfiles
def icc_info(path: str) -> dict:
    """{ok, space ('CMYK', 'RGB'…), name, error} de un perfil ICC."""
    try:
        from PIL import ImageCms
        prof = ImageCms.getOpenProfile(path)
        space = (prof.profile.xcolor_space or "").strip()
        name = (ImageCms.getProfileDescription(prof) or os.path.basename(path)).strip()
        return {"ok": True, "space": space, "name": name, "error": ""}
    except Exception as e:  # noqa: BLE001 — el archivo puede no ser un perfil
        return {"ok": False, "space": "", "name": os.path.basename(path or ""), "error": str(e)}


def is_cmyk_profile(path: str) -> bool:
    return bool(path) and os.path.isfile(path) and icc_info(path)["space"] == "CMYK"


def icc_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _transform(icc: str, intent: str, bpc: bool):
    from PIL import ImageCms
    st = os.stat(icc)
    key = (os.path.normcase(os.path.abspath(icc)), int(st.st_mtime), st.st_size, intent, bpc)
    with _lock:
        xf = _xf.get(key)
        if xf is None:
            if not is_cmyk_profile(icc):
                raise ValueError(f"El perfil ICC no es CMYK: {icc_info(icc).get('error') or icc_info(icc)['space']}")
            flags = 0
            if bpc:
                flags = ImageCms.Flags.BLACKPOINTCOMPENSATION if hasattr(ImageCms, "Flags") else 0x2000
            xf = ImageCms.buildTransform(ImageCms.createProfile("sRGB"), ImageCms.getOpenProfile(icc), "RGB", "CMYK",
                                         renderingIntent=INTENTS[intent], flags=flags)
            _xf[key] = xf
    return xf


# ------------------------------------------------------------------ conversión
def _rgb_image(img):
    """PIL RGB sobre blanco desde un PIL o un array RGB/RGBA uint8."""
    from PIL import Image
    if isinstance(img, Image.Image):
        if img.mode == "RGBA":
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[3])
            return bg
        return img.convert("RGB")
    a = np.asarray(img)
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, axis=-1)
    if a.shape[2] == 4:
        al = a[..., 3:4].astype(np.float32) / 255.0
        a = (a[..., :3].astype(np.float32) * al + 255.0 * (1 - al)).round().astype(np.uint8)
    return Image.fromarray(np.ascontiguousarray(a[..., :3]), "RGB")


def to_cmyk_image(img, icc: str = "", intent: str = "relative", bpc: bool = True):
    """Imagen (PIL o array RGB/RGBA uint8; la transparencia, sobre blanco) → PIL en modo CMYK. Con `icc`, con el
    perfil; sin él, con `simple`."""
    from PIL import Image, ImageCms
    rgb = _rgb_image(img)
    if icc:
        return ImageCms.applyTransform(rgb, _transform(icc, intent, bpc))
    return Image.fromarray(simple_array(np.asarray(rgb)), "CMYK")


def color(c, icc: str = "", intent: str = "relative", bpc: bool = True) -> tuple[float, float, float, float]:
    """Un color ("#RRGGBB" o (r, g, b) 0..1) → CMYK 0..1, con el perfil si se da."""
    if isinstance(c, str):
        h = c.lstrip("#")
        r, g, b = int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255
    else:
        r, g, b = c
    if not icc:
        return simple(r, g, b)
    px = np.array([[[round(r * 255), round(g * 255), round(b * 255)]]], np.uint8)
    v = np.asarray(to_cmyk_image(px, icc, intent, bpc))[0, 0].astype(np.float32) / 255.0
    return tuple(float(x) for x in v)


def total_ink(cmyk: np.ndarray) -> float:
    """Cobertura máxima de tinta (%, 0–400) de una imagen CMYK uint8."""
    a = np.asarray(cmyk)
    return float(a.astype(np.uint16).sum(axis=-1).max()) * 100.0 / 255.0 if a.size else 0.0
