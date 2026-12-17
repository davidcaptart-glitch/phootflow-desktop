"""Marca de agua (sin Qt; Pillow + numpy). Se **quema** en una copia (D-07): nunca toca el original.

`apply(rgb, marks, fields)` devuelve otra imagen con las marcas de `profiles.clean_mark`:

- `corner`: texto (o logo) pequeño en una esquina;
- `center`: grande en el centro (se reduce si no cabe);
- `tiled`: repetido en diagonal por toda la imagen, en filas alternas, para que no se pueda recortar.

El texto admite `{studio}`, `{guest}`, `{code}`, `{project}`, `{date}`; lo que falte se quita con sus separadores.
Un contorno oscuro suave lo hace legible sobre claro y oscuro. Fuentes: Segoe UI o Arial de Windows; si no hay,
la de Pillow. Nunca se promete impedir capturas: la marca disuade y, con datos del invitado, traza.
"""
from __future__ import annotations

import os
import re

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont

from protection.profiles import clean_mark

FIELDS = ("studio", "guest", "code", "project", "date")
_FONT_FILES = ("segoeuib.ttf", "seguisb.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf")


class _Blank(dict):
    def __missing__(self, k):
        return ""


def fill(template: str, fields: dict | None) -> str:
    """El texto de la marca con los datos; sin dejar «©  · ·» cuando falta algo."""
    data = _Blank({k: str(v).strip() for k, v in (fields or {}).items() if v is not None})
    try:
        s = template.format_map(data)
    except (ValueError, IndexError):
        s = template
    s = re.sub(r"(\s*·\s*)+", " · ", s)
    s = re.sub(r"\s+", " ", s).strip(" ·")
    return "" if s in ("©", "(c)") else s


def _font(px: int):
    windir = os.environ.get("WINDIR", r"C:\Windows")
    for name in _FONT_FILES:
        p = os.path.join(windir, "Fonts", name)
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, px)
            except OSError:
                continue
    try:
        return ImageFont.load_default(px)
    except TypeError:                     # Pillow antiguo
        return ImageFont.load_default()


def _text_piece(text: str, px: int, color: str, shadow: bool) -> Image.Image:
    font = _font(px)
    stroke = max(1, px // 14) if shadow else 0
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    x0, y0, x1, y1 = probe.textbbox((0, 0), text, font=font, stroke_width=stroke)
    im = Image.new("RGBA", (max(1, x1 - x0 + 2), max(1, y1 - y0 + 2)), (0, 0, 0, 0))
    try:
        rgb = ImageColor.getrgb(color)[:3]
    except ValueError:
        rgb = (255, 255, 255)
    ImageDraw.Draw(im).text((1 - x0, 1 - y0), text, font=font, fill=rgb + (255,),
                             stroke_width=stroke, stroke_fill=(0, 0, 0, 150))
    return im


def _logo_piece(path: str, px: int) -> Image.Image | None:
    if not path or not os.path.isfile(path):
        return None
    try:
        with Image.open(path) as lg:
            lg = lg.convert("RGBA")
            h = max(1, px)
            return lg.resize((max(1, round(lg.width * h / lg.height)), h), Image.LANCZOS)
    except (OSError, ValueError):
        return None


def _piece(m: dict, fields: dict | None, short: int) -> Image.Image | None:
    px = max(8, int(round(m["size"] * short)))
    text = fill(m["text"], fields)
    logo = _logo_piece(m["logo"], px * 2)
    parts = [p for p in (logo, _text_piece(text, px, m["color"], m["shadow"]) if text else None) if p is not None]
    if not parts:
        return None
    if len(parts) == 1:
        piece = parts[0]
    else:
        gap = px // 3
        w = max(p.width for p in parts)
        piece = Image.new("RGBA", (w, sum(p.height for p in parts) + gap), (0, 0, 0, 0))
        y = 0
        for p in parts:
            piece.alpha_composite(p, ((w - p.width) // 2, y))
            y += p.height + gap
    if m["angle"]:
        piece = piece.rotate(m["angle"], expand=True, resample=Image.BICUBIC)
    a = np.asarray(piece.getchannel("A"), dtype=np.float32) * m["opacity"]
    piece.putalpha(Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8)))
    return piece


def _layer(size: tuple[int, int], m: dict, fields: dict | None) -> Image.Image | None:
    W, H = size
    short = min(W, H)
    piece = _piece(m, fields, short)
    if piece is None:
        return None
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if m["mode"] == "center":
        if piece.width > 0.9 * W or piece.height > 0.9 * H:
            k = min(0.9 * W / piece.width, 0.9 * H / piece.height)
            piece = piece.resize((max(1, int(piece.width * k)), max(1, int(piece.height * k))), Image.LANCZOS)
        layer.alpha_composite(piece, ((W - piece.width) // 2, (H - piece.height) // 2))
    elif m["mode"] == "corner":
        if piece.width > 0.6 * W:
            k = 0.6 * W / piece.width
            piece = piece.resize((max(1, int(piece.width * k)), max(1, int(piece.height * k))), Image.LANCZOS)
        mg = max(4, int(0.025 * short))
        x = mg if m["corner"] in ("tl", "bl") else W - piece.width - mg
        y = mg if m["corner"] in ("tl", "tr") else H - piece.height - mg
        layer.alpha_composite(piece, (max(0, x), max(0, y)))
    else:                                  # tiled
        sx = max(8, int(piece.width * m["gap"]))
        sy = max(8, int(piece.height * m["gap"]))
        row = 0
        for y in range(-piece.height, H + piece.height, sy):
            off = (sx // 2) if row % 2 else 0
            for x in range(-piece.width + off, W + piece.width, sx):
                _paste(layer, piece, x, y)
            row += 1
    return layer


def _paste(layer: Image.Image, piece: Image.Image, x: int, y: int) -> None:
    """alpha_composite que admite quedar fuera por arriba o por la izquierda."""
    sx, sy = max(0, -x), max(0, -y)
    if sx >= piece.width or sy >= piece.height or x >= layer.width or y >= layer.height:
        return
    layer.alpha_composite(piece, dest=(max(0, x), max(0, y)), source=(sx, sy))


def apply(rgb: np.ndarray, marks, fields: dict | None = None) -> np.ndarray:
    """Imagen RGB uint8 (H, W, 3) → otra con las marcas. Sin marcas, una copia."""
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("Se espera una imagen RGB de 8 bits")
    img = Image.fromarray(rgb).convert("RGBA")
    for m in marks or []:
        m = clean_mark(m)
        if m["mode"] == "none" or m["opacity"] <= 0:
            continue
        layer = _layer(img.size, m, fields)
        if layer is not None:
            img = Image.alpha_composite(img, layer)
    return np.array(img.convert("RGB"))
