"""Mide el lector de dorsales (`ai_core.ocr.ppocr`) con dorsales sintéticos difíciles. Sin fotos de personas.

    python tools/medir_dorsales.py [--carpeta <modelos>] [--n 60] [--guardar <carpeta>]

Cada caso es un torso de un color liso con un dorsal (rectángulo claro con el número) o el número impreso en la
camiseta, y se lee igual que en SPORTS (`sports.bibs.crop` agranda lo pequeño). Tipos: limpio, torcido (±30° y
perspectiva), tapado (una franja o un brazo encima del 20–40 %), pequeño (14–22 px de alto en la foto), movido
(desenfoque de movimiento de 9–17 px), y todo junto. Dice aciertos (el primer número leído es el bueno), lecturas
equivocadas (lee otro número: es lo que más daño hace) y nada leído, y el tiempo por recorte.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

KINDS = ("limpio", "torcido", "tapado", "pequeño", "movido", "todo")
SHIRTS = [(0.80, 0.10, 0.12), (0.10, 0.25, 0.65), (0.95, 0.95, 0.95), (0.08, 0.08, 0.08), (0.95, 0.75, 0.10),
          (0.10, 0.50, 0.25)]
FONTS = (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_TRIPLEX)


def _pil_font(size: int):
    try:
        from PIL import ImageFont
        for name in ("arialbd.ttf", "impact.ttf", "segoeuib.ttf", "verdanab.ttf"):
            p = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", name)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    except Exception:  # noqa: BLE001
        pass
    return None


def number_patch(num: str, rng, bib: bool, shirt):
    """El número sobre un dorsal blanco (o sobre la camiseta) en una imagen pequeña RGB 0..1."""
    h = 120
    w = int(h * (0.55 + 0.45 * len(num)))
    bg = (0.97, 0.97, 0.95) if bib else shirt
    ink = (0.05, 0.05, 0.05) if bib or sum(shirt) > 1.6 else (0.97, 0.97, 0.97)
    img = np.empty((h, w, 3), np.float32)
    img[:] = bg
    f = _pil_font(int(h * 0.78)) if rng.random() < 0.6 else None
    if f is not None:
        from PIL import Image, ImageDraw
        im = Image.fromarray((img * 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        x0, y0, x1, y1 = d.textbbox((0, 0), num, font=f)
        d.text(((w - (x1 - x0)) / 2 - x0, (h - (y1 - y0)) / 2 - y0), num, font=f,
               fill=tuple(int(c * 255) for c in ink))
        img = np.asarray(im, np.float32) / 255
    else:
        font = FONTS[rng.integers(len(FONTS))]
        sc, th = 2.6, 7
        (tw, tht), _ = cv2.getTextSize(num, font, sc, th)
        sc *= min(1.0, (w - 16) / tw)
        (tw, tht), _ = cv2.getTextSize(num, font, sc, th)
        cv2.putText(img, num, ((w - tw) // 2, (h + tht) // 2), font, sc, ink, th, cv2.LINE_AA)
    if bib:   # agujeros de los imperdibles
        for cx in (10, w - 10):
            for cy in (10, h - 10):
                cv2.circle(img, (cx, cy), 3, (0.6, 0.6, 0.6), -1)
    return img


def torso(rng, num: str, kind: str):
    """Recorte del torso (como `sports.bibs.crop`) con el número en el pecho."""
    shirt = SHIRTS[rng.integers(len(SHIRTS))]
    bib = rng.random() < 0.6
    H, W = 420, 320
    t = np.empty((H, W, 3), np.float32)
    t[:] = shirt
    yy = np.linspace(-1, 1, H)[:, None]
    t *= (0.85 + 0.15 * np.cos(yy * 1.3))[..., None]           # luz que cae sobre la tela
    p = number_patch(num, rng, bib, shirt)
    k = kind == "todo"
    if kind == "torcido" or k:
        ang = rng.uniform(-30, 30)
        ph, pw = p.shape[:2]
        M = cv2.getRotationMatrix2D((pw / 2, ph / 2), ang, 1.0)
        c, s = abs(M[0, 0]), abs(M[0, 1])
        nw, nh = int(ph * s + pw * c), int(ph * c + pw * s)
        M[0, 2] += nw / 2 - pw / 2
        M[1, 2] += nh / 2 - ph / 2
        mask = cv2.warpAffine(np.ones(p.shape[:2], np.float32), M, (nw, nh))
        p = cv2.warpAffine(p, M, (nw, nh))
        src = np.float32([[0, 0], [nw, 0], [nw, nh], [0, nh]])
        j = rng.uniform(-0.12, 0.12, (4, 2)) * [nw, nh]
        P = cv2.getPerspectiveTransform(src, (src + j).astype(np.float32))
        p = cv2.warpPerspective(p, P, (nw, nh))
        mask = cv2.warpPerspective(mask, P, (nw, nh))
    else:
        mask = np.ones(p.shape[:2], np.float32)
    scale = min(0.8 * W / p.shape[1], 0.45 * H / p.shape[0])
    p = cv2.resize(p, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    mask = cv2.resize(mask, (p.shape[1], p.shape[0]))[..., None]
    y0, x0 = int(H * 0.18), (W - p.shape[1]) // 2
    reg = t[y0:y0 + p.shape[0], x0:x0 + p.shape[1]]
    t[y0:y0 + p.shape[0], x0:x0 + p.shape[1]] = reg * (1 - mask) + p * mask
    if kind == "tapado" or k:
        frac = rng.uniform(0.2, 0.4)
        bw = int(p.shape[1] * frac)
        side = rng.random() < 0.5
        xa = x0 if side else x0 + p.shape[1] - bw
        skin = (0.78, 0.58, 0.45) if rng.random() < 0.5 else shirt
        cv2.rectangle(t, (xa, y0 - 30), (xa + bw, y0 + p.shape[0] + 30), skin, -1)
    if kind == "movido" or k:
        n = int(rng.integers(9, 18))
        kern = np.zeros((n, n), np.float32)
        a = rng.uniform(0, np.pi)
        c, s = n // 2, n // 2
        cv2.line(kern, (int(c - np.cos(a) * c), int(s - np.sin(a) * s)), (int(c + np.cos(a) * c),
                                                                           int(s + np.sin(a) * s)), 1.0, 1)
        t = cv2.filter2D(t, -1, kern / kern.sum())
    if kind == "pequeño" or k:
        target = rng.integers(14, 23) / max(p.shape[0], 1) * H     # el número mide 14–22 px en la foto
        f = max(0.08, target / H)
        t = cv2.resize(t, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    t = np.clip(t + rng.normal(0, 0.02, t.shape).astype(np.float32), 0, 1)
    ok, buf = cv2.imencode(".jpg", (t[..., ::-1] * 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 80])
    t = cv2.imdecode(buf, cv2.IMREAD_COLOR)[..., ::-1].astype(np.float32) / 255
    return t


def as_crop(t: np.ndarray, min_h: int = 160) -> np.ndarray:
    if t.shape[0] < min_h:   # igual que sports.bibs.crop
        s = min_h / t.shape[0]
        t = cv2.resize(t, (int(t.shape[1] * s), min_h), interpolation=cv2.INTER_CUBIC)
    return np.ascontiguousarray(t, np.float32)


def run(folder: str | None, n: int, save: str | None = None, seed: int = 7) -> dict:
    import ai_core.ocr as OCR
    from ai_core.ocr import ppocr as P
    from sports import bibs as SB
    r = P.Reader(folder)
    ok, why = r.available()
    if not ok:
        raise SystemExit(why + " Descárgalo antes (ppocr.install) o pasa --carpeta.")
    rng = np.random.default_rng(seed)
    res = {}
    for kind in KINDS:
        hit = wrong = none = 0
        secs = 0.0
        for i in range(n):
            num = str(int(rng.integers(1, 1000 if rng.random() < 0.8 else 10000)))
            t = torso(rng, num, kind)
            c = as_crop(t)
            t0 = time.perf_counter()
            found = r.read(c)
            secs += time.perf_counter() - t0
            nums = []
            for text, conf, _b in found:
                d = OCR.digits(text).lstrip("0")
                if d and len(d) <= SB.MAX_LEN and conf >= SB.MIN_CONF:
                    nums.append(d)
            if nums and nums[0] == num:
                hit += 1
            elif nums:
                wrong += 1
            else:
                none += 1
            if save and i < 6:
                os.makedirs(save, exist_ok=True)
                cv2.imwrite(os.path.join(save, f"{kind}_{i}_{num}_{nums[0] if nums else 'nada'}.png"),
                            (c[..., ::-1] * 255).astype(np.uint8))
        res[kind] = {"n": n, "aciertos": hit, "equivocados": wrong, "nada": none, "ms": 1000 * secs / n}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--carpeta")
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--guardar")
    a = ap.parse_args()
    res = run(a.carpeta, a.n, a.guardar)
    print(f"{'tipo':9} {'aciertos':>9} {'equivocados':>12} {'nada':>6} {'ms':>6}")
    for k, v in res.items():
        print(f"{k:9} {100 * v['aciertos'] / v['n']:8.0f}% {100 * v['equivocados'] / v['n']:11.0f}% "
              f"{100 * v['nada'] / v['n']:5.0f}% {v['ms']:6.0f}")


if __name__ == "__main__":
    main()
