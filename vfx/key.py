"""Quitar un fondo verde o azul, imagen a imagen (sin Qt). Todo son ajustes: el vídeo no se toca.

Cómo: el fondo es lo que tiene más de su color que de los otros dos. Lo que hay **detrás de cada punto** no es un color fijo: `plate` rellena el fondo por debajo de la
persona, así que una tela con sombras o con una esquina más oscura se quita igual. En el pelo y en lo movido el punto es mitad persona y mitad tela: se le quita
la parte de tela que lleva (`C − (1 − a)·fondo`) en vez de recortarlo, y por eso no queda un borde verde.

No mira la imagen de antes ni la de después: ir a cualquier punto del vídeo da siempre lo mismo, y el borde no tiembla porque no se decide nada por zonas."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from cutout_edit import guided

DEFAULTS = {"on": True, "color": "", "amount": 35.0, "soft": 10.0, "spill": 80.0, "light": 0.0, "out": [], "keep": []}
LOW = 160                                                        # px del lado largo donde se mira el fondo: su luz cambia despacio


def clean(p) -> dict:
    """Los ajustes, con lo que falte o no valga puesto en su sitio."""
    p = dict(DEFAULTS, **(p if isinstance(p, dict) else {}))
    for k in ("amount", "soft", "spill", "light"):
        try:
            p[k] = min(100.0, max(0.0, float(p[k])))
        except (TypeError, ValueError):
            p[k] = DEFAULTS[k]
    c = str(p["color"] or "")
    p["color"] = c if len(c) == 7 and c[0] == "#" and all(x in "0123456789abcdefABCDEF" for x in c[1:]) else ""
    for k in ("out", "keep"):
        p[k] = [s for s in p[k] if isinstance(s, dict) and len(s.get("pts") or ()) >= 3] if isinstance(p[k], list) else []
    return p


def _chan(bgr) -> int:
    """El canal del fondo: 1 = verde, 0 = azul."""
    return 1 if bgr[1] >= bgr[0] else 0


def pick(img: np.ndarray) -> str | None:
    """El color del fondo, mirando los bordes de la imagen (donde no suele haber nadie). None si no hay un verde o un azul claro."""
    h, w = img.shape[:2]
    k = LOW / max(h, w)
    a = cv2.resize(img, (max(8, round(w * k)), max(8, round(h * k))), interpolation=cv2.INTER_AREA)
    m = max(3, round(min(a.shape[:2]) * .12))
    e = np.concatenate([a[:m].reshape(-1, 3), a[:, :m].reshape(-1, 3), a[:, -m:].reshape(-1, 3)]).astype(np.float32)
    best = None
    for c in (1, 0):
        d = e[:, c] - np.maximum(e[:, 2], e[:, 1 - c])
        ok = d > np.maximum(24, e[:, c] * .22)
        if ok.mean() > .3 and (best is None or ok.mean() > best[0]):
            best = ok.mean(), np.median(e[ok], 0)
    return None if best is None else "#%02X%02X%02X" % tuple(int(round(x)) for x in best[1][::-1])


def at(img: np.ndarray, x: float, y: float) -> str:
    """«Tomar»: el color bajo el cursor (0..1), la mediana de un trocito."""
    h, w = img.shape[:2]
    r = max(2, max(h, w) // 200)
    cx, cy = min(w - 1, max(0, int(x * w))), min(h - 1, max(0, int(y * h)))
    b = np.median(img[max(0, cy - r):cy + r + 1, max(0, cx - r):cx + r + 1].reshape(-1, 3), 0)
    return "#%02X%02X%02X" % tuple(int(v) for v in b[::-1])


def _bgr(color: str) -> np.ndarray:
    return np.array([int(color[i:i + 2], 16) for i in (5, 3, 1)], np.float32)


def shape(shapes: list, w: int, h: int) -> np.ndarray | None:
    """Las zonas dibujadas (0..1; `soft` = borde, % del lado largo), 0..1. None si no hay."""
    out = None
    for s in shapes:
        m = np.zeros((h, w), np.uint8)
        cv2.fillPoly(m, [np.round(np.array(s["pts"], np.float64) * (w, h) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
        r = float(s.get("soft") or 0) / 100 * max(w, h)
        if r >= .5:
            m = cv2.GaussianBlur(m, (0, 0), r / 2)
        out = m if out is None else cv2.max(out, m)
    return None if out is None else out.astype(np.float32) / 255


def _diff(a: np.ndarray, c: int) -> np.ndarray:
    """Cuánto le sobra al canal del fondo sobre los otros dos."""
    b, g, r = cv2.split(a)
    return cv2.subtract(g, cv2.max(b, r)) if c == 1 else cv2.subtract(b, cv2.max(g, r))


def plate(img: np.ndarray, color: np.ndarray, c: int) -> np.ndarray:
    """El fondo solo, en pequeño: lo que se ve de él, y por debajo de la persona lo que habría según lo de alrededor."""
    h, w = img.shape[:2]
    k = min(1.0, LOW / max(h, w))
    a = cv2.resize(img, (max(8, round(w * k)), max(8, round(h * k))), interpolation=cv2.INTER_AREA).astype(np.float32)
    full = max(8.0, float(color[c] - max(color[2], color[1 - c])))
    lum = np.maximum(a[..., c] / max(1.0, color[c]), .15)
    sure = (_diff(a, c) > full * .72 * np.minimum(lum, 1.1)).astype(np.float32)
    sure = cv2.erode(sure, np.ones((3, 3), np.uint8))
    s = max(a.shape[:2])
    out, got = np.zeros_like(a), np.zeros(a.shape[:2], np.float32)
    for r in (.02, .06, .18, .5):                                # de cerca a lejos: manda lo más cercano que haya
        n = cv2.GaussianBlur(sure, (0, 0), s * r)
        v = cv2.GaussianBlur(a * sure[..., None], (0, 0), s * r) / np.maximum(n, 1e-4)[..., None]
        k2 = np.clip(n * 8, 0, 1) * (1 - got)
        out += v * k2[..., None]
        got += k2
    out += color * (1 - got)[..., None]
    return cv2.GaussianBlur(out, (0, 0), 1.2)


def _fine(a: np.ndarray, raw: np.ndarray) -> np.ndarray:
    """El color de un vídeo va a la mitad de tamaño y la luz entera: un pelo fino está en la luz y en el color sale a trozos. En cada trocito, cuánta tela hay va en
    línea recta con la luz (filtro guiado): se toma de ahí el dibujo del pelo, y de paso se va el ruido del color."""
    y = cv2.transform(a, np.array([[.114 / 255, .587 / 255, .299 / 255]], np.float32))
    return guided(y, raw, 2, 2e-4)


def cut(img: np.ndarray, p: dict) -> tuple[np.ndarray, np.ndarray]:
    """(persona ya multiplicada por su recorte, recorte 0..1), en float32 0..255. Sin color de fondo claro, la imagen entera."""
    p = clean(p)
    h, w = img.shape[:2]
    a = img.astype(np.float32)
    color = p["color"] or pick(img)
    if not p["on"] or not color:
        alpha = np.ones((h, w), np.float32)
        out = shape(p["out"], w, h)
        return (a, alpha) if out is None else (a * (1 - out)[..., None], 1 - out)
    col = _bgr(color)
    c = _chan(col)
    back = cv2.resize(plate(img, col, c), (w, h), interpolation=cv2.INTER_LINEAR)
    keep, out = shape(p["keep"], w, h), shape(p["out"], w, h)
    r = p["soft"] / 100 * max(w, h) / 1920 * 8
    pad = 5 + (int(r * 3) + 1 if r > .3 else 0)                  # lo que miran alrededor los filtros
    fg, alpha = np.empty((h, w, 3), np.float32), np.empty((h, w), np.float32)

    def band(y0):
        y1 = min(h, y0 + BAND)
        a0, a1 = max(0, y0 - pad), min(h, y1 + pad)
        q = slice(a0, a1)
        f, m = _band(a[q], back[q], c, p, r, None if keep is None else keep[q], None if out is None else out[q])
        fg[y0:y1], alpha[y0:y1] = f[y0 - a0:y1 - a0], m[y0 - a0:y1 - a0]
    list(_pool().map(band, range(0, h, BAND)))
    return fg, alpha


BAND = 96                                                        # filas de una vez: caben en la memoria rápida del procesador
_POOL = None


def _pool() -> ThreadPoolExecutor:
    global _POOL
    if _POOL is None:
        _POOL = ThreadPoolExecutor(min(6, os.cpu_count() or 2), "vfx")
    return _POOL


def _band(a, back, c: int, p: dict, r: float, keep, out) -> tuple[np.ndarray, np.ndarray]:
    raw = _fine(a, cv2.divide(_diff(a, c), cv2.max(_diff(back, c), 6.0)))      # 1 = tela; 0 = nada de tela
    lo = .02 + (100 - p["amount"]) / 100 * .08                   # por debajo, persona entera; por encima de `hi`, tela entera
    hi = 1.0 - (p["amount"] / 100) ** 2 * .32
    alpha = _unit(cv2.addWeighted(raw, -1 / (hi - lo), raw, 0, hi / (hi - lo)))
    if r > .3:
        alpha = cv2.GaussianBlur(alpha, (0, 0), r)
    if keep is not None:
        alpha = cv2.max(alpha, keep)
    tela = 1 - alpha
    ch = [cv2.max(cv2.subtract(x, cv2.multiply(b, tela)), 0) for x, b in zip(cv2.split(a), cv2.split(back))]
    _spill(ch, c, p["spill"] / 100, tela, keep)
    if out is not None:
        alpha = alpha * (1 - out)
        ch = [x * (1 - out) for x in ch]
    top = alpha * 255
    return cv2.merge([cv2.min(x, top) for x in ch]), alpha


def _unit(x: np.ndarray) -> np.ndarray:
    return cv2.max(cv2.min(x, 1.0), 0.0)


def _spill(ch: list, c: int, k: float, tela: np.ndarray, keep) -> None:
    """El reflejo de la tela: su canal no pasa de los otros dos. Lo que se quita vuelve como luz gris, o la piel se quedaría oscura. Y en el pelo, donde al quitar la
    tela se va un poco de más, tampoco se queda por debajo: si no, las puntas salen moradas."""
    o1, o2 = ch[1 - c], ch[2]
    mean = cv2.addWeighted(o1, .5, o2, .5, 0)
    if k > 0:
        over = cv2.max(cv2.subtract(ch[c], cv2.addWeighted(cv2.max(o1, o2), 1 - k, mean, k, 0)), 0)
        if keep is not None:
            over = over * (1 - keep)
        back = over * (.3 if c == 1 else .06)
        ch[c] = cv2.subtract(ch[c], over)
        for i in range(3):
            ch[i] = cv2.add(ch[i], back)
    lack = cv2.max(cv2.subtract(cv2.multiply(mean, .92), ch[c]), 0)
    ch[c] = cv2.add(ch[c], cv2.multiply(lack, cv2.min(tela * 4, 1.0)))


def like(fg: np.ndarray, alpha: np.ndarray, bg: np.ndarray, k: float) -> np.ndarray:
    """«Igualar la luz»: la persona, hacia el tono y la claridad del fondo nuevo. Solo la media: el contraste de la cara no se toca."""
    if k <= 0:
        return fg
    sm = lambda x: cv2.resize(x, (64, 36), interpolation=cv2.INTER_AREA)
    s, f, b = sm(alpha), sm(fg), sm(bg).astype(np.float32)
    if s.sum() < 1:
        return fg
    mine, his = f.reshape(-1, 3).sum(0) / s.sum(), b.reshape(-1, 3).mean(0)
    lum = lambda v: float(v @ np.array([.114, .587, .299]))
    tint = np.clip(his / max(1.0, lum(his)), .5, 1.8)
    gain = (1 + (tint - 1) * .5) * np.clip(lum(his) / max(1.0, lum(mine)), .6, 1.4) ** .5
    return fg * (1 + (gain - 1) * k).astype(np.float32)


def join(fg: np.ndarray, alpha: np.ndarray, bg: np.ndarray, light: float = 0.0) -> np.ndarray:
    """Sobre otro fondo (del mismo tamaño): BGR de 8 bits."""
    fg = like(fg, alpha, bg, light / 100)
    return np.clip(fg + bg.astype(np.float32) * (1 - alpha)[..., None] + .5, 0, 255).astype(np.uint8)


def over(img: np.ndarray, bg: np.ndarray, p: dict) -> np.ndarray:
    p = clean(p)
    return join(*cut(img, p), bg, p["light"])
