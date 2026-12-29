"""Fotos inventadas para recorridos y capturas: paisajes y bodegones dibujados con números, sin nada de nadie.

    scene(ruta, n)  → un JPG: los pares, paisajes apaisados (cielo con su luz, sol, montañas en capas, lago con reflejo, árboles);
                      los impares, bodegones verticales (pared, mesa de madera, jarrón, fruta y un paño). El mismo `n`, la misma foto.

No son fotos de verdad ni copian ninguna: se pintan con degradados, ruido suave y formas, para que un análisis visual de las
capturas vea un álbum con aspecto de álbum."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SKIES = [((26, 46, 92), (238, 150, 96)), ((40, 86, 150), (182, 214, 236)), ((54, 32, 84), (246, 176, 120)),
         ((70, 120, 170), (226, 236, 240)), ((18, 30, 66), (214, 120, 110))]
WALLS = [(222, 210, 190), (196, 206, 204), (214, 192, 176), (186, 182, 198)]
FRUITS = [(214, 70, 52), (236, 170, 40), (120, 170, 60), (196, 120, 60), (150, 40, 70)]


def _grad(w: int, h: int, top, bottom) -> np.ndarray:
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None] ** 1.4
    a, b = np.array(top, np.float32), np.array(bottom, np.float32)
    return np.broadcast_to(a * (1 - t) + b * t, (h, w, 3)).copy()


def _ridge(w: int, base: float, amp: float, rng, waves: int = 4) -> np.ndarray:
    x = np.linspace(0, 1, w)
    y = np.full(w, base)
    for k in range(1, waves + 1):
        y += amp / k * np.sin(2 * math.pi * (k * x + rng.random()))
    return y


def _fill_below(img: np.ndarray, ys: np.ndarray, color, fade=None) -> None:
    h = img.shape[0]
    rows = np.arange(h)[:, None]
    m = rows >= ys[None, :]
    col = np.array(color, np.float32)
    if fade is not None:            # más claro arriba: la distancia
        t = np.clip((rows - ys[None, :]) / fade, 0, 1)[..., None]
        top = col + (255 - col) * 0.25
        layer = top * (1 - t) + col * t
        img[m] = layer[m]
    else:
        img[m] = col


def landscape(n: int, w: int = 1800, h: int = 1200) -> Image.Image:
    rng = np.random.default_rng(100 + n)
    top, bottom = SKIES[n // 2 % len(SKIES)]
    img = _grad(w, h, top, bottom)
    horizon = int(h * (0.55 + 0.08 * rng.random()))
    sx, sy, sr = int(w * (0.25 + 0.5 * rng.random())), int(horizon * (0.55 + 0.2 * rng.random())), int(h * 0.07)
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.hypot(xx - sx, yy - sy)
    glow = np.clip(1 - d / (sr * 6), 0, 1)[..., None] ** 2
    img = img + glow * (np.array((255, 228, 180)) - img) * 0.6
    img[d < sr] = (255, 236, 200)
    sky = np.array(bottom, np.float32)
    for k, (base, amp) in enumerate(((horizon - h * .22, h * .08), (horizon - h * .12, h * .06), (horizon - h * .03, h * .04))):
        mix = (0.6, 0.35, 0.08)[k]                     # lejos, del color del cielo; cerca, el verde del monte
        near = np.array(((60, 70, 96), (52, 74, 88), (30, 58, 46))[k], np.float32)
        col = near * (1 - mix) + sky * mix
        _fill_below(img, _ridge(w, base, amp, rng), col, fade=h * .25)
    water = img[horizon - (h - horizon):horizon][::-1].copy() * 0.82 + np.array((10, 30, 50)) * 0.18
    img[horizon:] = water[: h - horizon]
    for i in range(0, h - horizon, 7):      # ondas del agua
        img[horizon + i, :, :] *= 0.94
    pil = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(pil)
    for _ in range(int(6 + 6 * rng.random())):       # árboles en la orilla
        x = int(w * rng.random())
        th = int(h * (0.08 + 0.08 * rng.random()))
        y0 = horizon + 2
        dr.polygon([(x, y0 - th), (x - th // 4, y0), (x + th // 4, y0)], fill=(24, 46, 40))
        dr.rectangle((x - 3, y0 - 4, x + 3, y0 + 8), fill=(40, 30, 24))
    return pil.filter(ImageFilter.GaussianBlur(1.2))


def still_life(n: int, w: int = 1200, h: int = 1800) -> Image.Image:
    rng = np.random.default_rng(200 + n)
    wall = WALLS[n // 2 % len(WALLS)]
    img = _grad(w, h, tuple(c * 0.72 for c in wall), wall)
    table = int(h * 0.64)
    wood = _grad(w, h - table, (120, 78, 48), (82, 52, 32))
    grain = (np.sin(np.linspace(0, 60, w))[None, :, None] * 6 + rng.normal(0, 3, (h - table, w, 1)))
    img[table:] = wood + grain
    pil = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(pil)
    light = (255, 250, 240)
    # jarrón
    vx, vw, vh = int(w * (0.32 + 0.1 * rng.random())), int(w * 0.24), int(h * 0.34)
    vc = tuple(int(c) for c in (np.array((60, 90, 130)) + rng.integers(-30, 60, 3)))
    dr.ellipse((vx - vw // 2, table - vh * 0.75, vx + vw // 2, table + 10), fill=vc)
    dr.rectangle((vx - vw // 6, table - vh, vx + vw // 6, table - vh * 0.6), fill=vc)
    dr.ellipse((vx - vw // 3, table - vh * 0.62, vx - vw // 8, table - vh * 0.3), fill=tuple(min(255, c + 60) for c in vc))
    for k in range(5):                                       # ramas con hojas
        a = -math.pi / 2 + (k - 2) * 0.35
        x1, y1 = vx + math.cos(a) * vh * 0.7, table - vh + math.sin(a) * vh * 0.7
        dr.line((vx, table - vh, x1, y1), fill=(60, 90, 50), width=6)
        dr.ellipse((x1 - 26, y1 - 18, x1 + 26, y1 + 18), fill=(90, 140, 70))
    # paño y fruta
    dr.polygon([(int(w * .45), table + 30), (int(w * .95), table + 60), (int(w * .9), h), (int(w * .5), h)], fill=(236, 230, 218))
    for k in range(int(3 + 2 * rng.random())):
        fx, fr = int(w * (0.55 + 0.12 * k)), int(w * (0.06 + 0.02 * rng.random()))
        fy = table + 40 + int(30 * rng.random())
        c = FRUITS[(n + k) % len(FRUITS)]
        dr.ellipse((fx - fr, fy - fr, fx + fr, fy + fr), fill=c)
        dr.ellipse((fx - fr // 2, fy - fr // 2, fx - fr // 6, fy - fr // 6), fill=tuple(min(255, v + 70) for v in c))
    dr.rectangle((0, 0, w, int(h * .02)), fill=light)
    pil = pil.filter(ImageFilter.GaussianBlur(1.0))
    a = np.asarray(pil).astype(np.float32)                   # luz de ventana: más clara a la izquierda
    a *= np.linspace(1.08, 0.82, w)[None, :, None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def scene(path: str, n: int, when: str = "") -> str:
    """La foto n (pares, paisaje; impares, bodegón). Con `when` («2026:07:18 11:05:00»), lleva esa hora de toma en el
    EXIF, como una de cámara: STORY y la línea temporal la leen."""
    img = landscape(n) if n % 2 == 0 else still_life(n)
    if not when:
        img.save(path, quality=90)
        return path
    exif = img.getexif()
    exif[306] = when                                   # DateTime
    exif.get_ifd(0x8769)[36867] = when                 # DateTimeOriginal
    img.save(path, quality=90, exif=exif.tobytes())
    return path


if __name__ == "__main__":
    import os
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    for i in range(8):
        scene(os.path.join(out, f"escena_{i}.jpg"), i)
