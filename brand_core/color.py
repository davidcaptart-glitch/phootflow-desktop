"""Color de la marca (sin Qt): HEX ↔ RGB/HSL/Lab, tintes, contraste y CMYK.

CMYK: con un perfil ICC CMYK (el del fabricante) se convierte con LittleCMS, como `production.save_icc_raster`
(sRGB de origen, intención colorimétrica relativa con compensación de punto negro). Sin perfil se usa la fórmula
simple de `export_formats.rgb_to_cmyk` y el resultado queda marcado como **aproximado**: nunca se presenta como el
color exacto de imprenta. Pantone y demás referencias no se calculan nunca (son tablas con licencia): solo las que
escribe el usuario.
"""
from __future__ import annotations

import math
import re

_HEX = re.compile(r"^#?([0-9A-Fa-f]{6})([0-9A-Fa-f]{2})?$")


def norm_hex(c: str) -> str | None:
    """«#rrggbb» o «rrggbb[aa]» → «#RRGGBB» (sin alfa). None si no es un color."""
    m = _HEX.match((c or "").strip())
    return "#" + m.group(1).upper() if m else None


def hex_to_rgb(c: str) -> tuple[int, int, int]:
    h = norm_hex(c)
    if h is None:
        raise ValueError(f"No es un color HEX: {c!r}")
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def rgb_to_hex(r: float, g: float, b: float) -> str:
    return "#" + "".join(f"{max(0, min(255, int(round(v)))):02X}" for v in (r, g, b))


def rgb_to_hsl(r: int, g: int, b: int) -> tuple[float, float, float]:
    """(tono 0–360, saturación 0–100, luminosidad 0–100)."""
    r, g, b = r / 255, g / 255, b / 255
    mx, mn = max(r, g, b), min(r, g, b)
    li = (mx + mn) / 2
    if mx == mn:
        return 0.0, 0.0, round(li * 100, 1)
    d = mx - mn
    s = d / (2 - mx - mn) if li > 0.5 else d / (mx + mn)
    if mx == r:
        h = (g - b) / d + (6 if g < b else 0)
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return round(h * 60, 1), round(s * 100, 1), round(li * 100, 1)


def hsl_to_rgb(h: float, s: float, li: float) -> tuple[int, int, int]:
    h, s, li = (h % 360) / 360, s / 100, li / 100
    if s == 0:
        v = round(li * 255)
        return v, v, v

    def f(t):
        t %= 1
        q = li * (1 + s) if li < 0.5 else li + s - li * s
        p = 2 * li - q
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * (2 / 3 - t) * 6
        return p
    return tuple(round(f(h + o) * 255) for o in (1 / 3, 0, -1 / 3))


def _lin(v: float) -> float:
    v /= 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def luminance(c: str) -> float:
    """Luminancia relativa (WCAG 2.x), 0–1."""
    r, g, b = (_lin(v) for v in hex_to_rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """Contraste WCAG entre dos colores (1–21)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def wcag(ratio: float, large: bool = False) -> str:
    """«AAA», «AA» o «» para texto normal (o grande: ≥ 18 pt, o 14 pt en negrita)."""
    if ratio >= (4.5 if large else 7.0):
        return "AAA"
    if ratio >= (3.0 if large else 4.5):
        return "AA"
    return ""


def to_lab(c: str) -> tuple[float, float, float]:
    """CIE Lab (D65) desde sRGB."""
    r, g, b = (_lin(v) for v in hex_to_rgb(c))
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: str, b: str) -> float:
    """Diferencia perceptual CIE76 (≈ 2,3 = apenas visible)."""
    return math.dist(to_lab(a), to_lab(b))


def mix(a: str, b: str, t: float) -> str:
    """De `a` (t = 0) a `b` (t = 1) en sRGB."""
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex(*(x + (y - x) * t for x, y in zip(ra, rb)))


def tint(c: str, pct: float) -> str:
    """Tinte al `pct` % del color (100 = el color, 20 = muy claro): mezcla con blanco, como un tramado de imprenta."""
    return mix("#FFFFFF", c, max(0.0, min(100.0, pct)) / 100)


def shade(c: str, pct: float) -> str:
    """Sombra: `pct` % hacia el negro."""
    return mix(c, "#000000", max(0.0, min(100.0, pct)) / 100)


def text_on(c: str) -> str:
    """Blanco o negro, el que más contrasta sobre `c`."""
    return "#FFFFFF" if contrast(c, "#FFFFFF") >= contrast(c, "#000000") else "#000000"


# ------------------------------------------------------------------ CMYK
def cmyk_approx(c: str) -> dict:
    """CMYK por fórmula (sin perfil). Marcado como aproximado."""
    import export_formats as EF
    r, g, b = (v / 255 for v in hex_to_rgb(c))
    cc, m, y, k = EF.rgb_to_cmyk(r, g, b)
    return {"c": round(cc * 100), "m": round(m * 100), "y": round(y * 100), "k": round(k * 100),
            "source": "aprox"}


def cmyk_icc(c: str, icc_path: str) -> dict:
    """CMYK con el perfil ICC del fabricante (LittleCMS). ValueError si el perfil no es CMYK."""
    import os

    from PIL import Image, ImageCms

    import production as PR
    info = PR.icc_info(icc_path)
    if not info["ok"] or info["space"] != "CMYK":
        raise ValueError(f"El perfil ICC no es CMYK: {info.get('error') or info.get('space')}")
    im = Image.new("RGB", (1, 1), hex_to_rgb(c))
    flags = ImageCms.Flags.BLACKPOINTCOMPENSATION if hasattr(ImageCms, "Flags") else 0x2000
    xf = ImageCms.buildTransform(ImageCms.createProfile("sRGB"), ImageCms.getOpenProfile(icc_path), "RGB", "CMYK",
                                 renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC
                                 if hasattr(ImageCms, "Intent") else 1, flags=flags)
    px = ImageCms.applyTransform(im, xf).getpixel((0, 0))
    return {"c": round(px[0] / 2.55), "m": round(px[1] / 2.55), "y": round(px[2] / 2.55), "k": round(px[3] / 2.55),
            "source": "icc:" + os.path.basename(icc_path)}


def cmyk_label(cmyk: dict | None) -> str:
    if not cmyk:
        return ""
    s = f"C{cmyk.get('c', 0)} M{cmyk.get('m', 0)} Y{cmyk.get('y', 0)} K{cmyk.get('k', 0)}"
    src = cmyk.get("source", "")
    if src == "aprox":
        return s + " (aproximado, sin perfil)"
    if src.startswith("icc:"):
        return s + f" ({src[4:]})"
    return s + (" (de la imprenta)" if src == "manual" else "")


def describe(c: str) -> dict:
    """Todo lo que se enseña de un color: HEX, RGB, HSL y contraste con blanco y negro."""
    rgb = hex_to_rgb(c)
    return {"hex": norm_hex(c), "rgb": rgb, "hsl": rgb_to_hsl(*rgb),
            "on_white": round(contrast(c, "#FFFFFF"), 2), "on_black": round(contrast(c, "#000000"), 2)}
