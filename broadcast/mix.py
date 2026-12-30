"""La imagen que sale, sin Qt. Todo va en NV12 BT.709 de vídeo (lo que piden el grabador y casi todas las cámaras): cambiar de cámara no cuesta nada.

Una imagen = matriz (alto · 3/2, ancho) seguida. **Nunca se escribe en la de una cámara**: la misma va también a su archivo."""
from __future__ import annotations

import os

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = [os.path.join(ROOT, "assets", "interfaz", "letra", n) for n in ("Oxanium.ttf", "RedHatText.ttf")]
INK, PAPER, BLUE = (11, 14, 23), (242, 244, 250), (79, 176, 255)          # RGB: los de los carteles de Video, no los de la ventana
_YUV = np.array([[0.0722, 0.7152, 0.2126], [0.5, -0.7152 / 1.8556, -0.2126 / 1.8556], [-0.0722 / 1.5748, -0.7152 / 1.5748, 0.5]])
_YUV = np.hstack([_YUV * np.array([[219], [224], [224]]) / 255, [[16.0], [128.0], [128.0]]]).astype(np.float32)
_BGR = np.linalg.inv(_YUV[:, :3].astype(np.float64))
_BGR = np.hstack([_BGR, -_BGR @ _YUV[:, 3:]]).astype(np.float32)


def nv12(a: np.ndarray) -> np.ndarray:
    """BGR → NV12."""
    h, w = a.shape[:2]
    y = cv2.transform(a, _YUV)
    out = np.empty((h * 3 // 2, w), np.uint8)
    out[:h] = y[..., 0]
    out[h:] = cv2.resize(y[..., 1:], (w // 2, h // 2), interpolation=cv2.INTER_AREA).reshape(h // 2, w)
    return out


def bgr(f: np.ndarray, w: int = 0, h: int = 0) -> np.ndarray:
    """NV12 → BGR, a ese tamaño: para verla."""
    H, W = f.shape[0] * 2 // 3, f.shape[1]
    w, h = w or W, h or H
    how = cv2.INTER_AREA if w < W else cv2.INTER_LINEAR
    y = f[:H] if (w, h) == (W, H) else cv2.resize(f[:H], (w, h), interpolation=how)
    c = cv2.resize(f[H:].reshape(H // 2, W // 2, 2), (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.transform(cv2.merge([y, *cv2.split(c)]), _BGR)


def fit(a: np.ndarray, w: int, h: int) -> np.ndarray:
    """La imagen BGR llena el cuadro: lo que sobra se recorta por el centro."""
    H, W = a.shape[:2]
    if (W, H) == (w, h):
        return a
    k = max(w / W, h / H)
    cw, ch = min(W, round(w / k)), min(H, round(h / k))
    x, y = (W - cw) // 2, (H - ch) // 2
    return cv2.resize(a[y:y + ch, x:x + cw], (w, h), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)


def two(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Dos cámaras, cada una en su mitad: el centro de cada imagen."""
    W, H = a.shape[1], a.shape[0] * 2 // 3
    q, m = W // 8 * 2, W // 4 * 2
    out = np.empty_like(a)
    out[:, :m], out[:, m:] = a[:, q:q + m], b[:, q:q + W - m]
    out[:H, m - 2:m + 2], out[H:, m - 2:m + 2] = 16, 128
    return out


def fade(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    return cv2.addWeighted(a, 1 - k, b, k, 0)


# ------------------------------------------------------------------ carteles y rótulos
def _font(i: int, px: int, weight: int):
    from PIL import ImageFont
    f = ImageFont.truetype(FONTS[i], px)
    try:
        f.set_variation_by_axes([weight])
    except (OSError, AttributeError):                              # sin variaciones: la letra normal
        pass
    return f


def _short(d, text: str, font, room: float) -> str:
    if d.textlength(text, font=font) <= room:
        return text
    while text and d.textlength(text + "…", font=font) > room:
        text = text[:-1]
    return text.rstrip() + "…"


def card(title: str, sub: str, w: int, h: int, lost: bool = False) -> np.ndarray:
    """Un cartel entero. `lost` = el de una cámara sin señal."""
    from PIL import Image, ImageDraw
    a, b = ((24, 26, 34), (24, 26, 34)) if lost else ((16, 46, 92), (62, 28, 104))
    k = (np.linspace(0, 1, w)[None, :] * .6 + np.linspace(0, 1, h)[:, None] * .4)[..., None]
    im = Image.fromarray((np.array(a) * (1 - k) + np.array(b) * k).astype(np.uint8))
    d, u = ImageDraw.Draw(im), h / 1080
    f, g = _font(0, round((64 if lost else 116) * u), 700), _font(1, round(46 * u), 500)
    y = h * (.5 if not sub else .46)
    d.text((w / 2, y), _short(d, title, f, w * .88), font=f, fill=PAPER, anchor="mm")
    if sub:
        d.text((w / 2, y + 104 * u), _short(d, sub, g, w * .88), font=g, fill=PAPER, anchor="mm")
    return nv12(np.asarray(im)[..., ::-1].copy())


class Title:
    """Un rótulo ya pintado, para ponerlo sobre cualquier imagen."""

    def __init__(self, a: str, b: str, w: int, h: int):
        from PIL import Image, ImageDraw
        u = h / 1080
        f, g = _font(0, round(54 * u), 700), _font(1, round(34 * u), 500)
        m = ImageDraw.Draw(Image.new("L", (4, 4)))
        a, b = _short(m, a or b, f, w * .6), _short(m, b if a else "", g, w * .6)
        tw = round(max(m.textlength(a, font=f), m.textlength(b, font=g) if b else 0) + 86 * u) // 2 * 2
        th = round((148 if b else 98) * u) // 2 * 2
        im = Image.new("RGBA", (tw, th), (*INK, 225))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, round(10 * u), th), fill=(*BLUE, 255))
        d.text((42 * u, (50 if b else 49) * u), a, font=f, fill=(*PAPER, 255), anchor="lm")
        if b:
            d.text((42 * u, 106 * u), b, font=g, fill=(*PAPER, 255), anchor="lm")
        p = np.asarray(im)
        c, al = nv12(p[..., 2::-1].copy()).astype(np.float32), p[..., 3].astype(np.float32) / 255
        half = np.repeat(cv2.resize(al, (tw // 2, th // 2), interpolation=cv2.INTER_AREA), 2, 1)
        self.al = np.concatenate([al, half])
        self.pre, self.th, self.tw = c * self.al, th, tw
        self.x, self.y = round(w * .06) // 2 * 2, (h - round(h * .1) - th) // 2 * 2

    def put(self, f: np.ndarray, k: float = 1.0) -> None:
        """Encima de `f`, que tiene que ser una copia. `k` = cuánto se ve (0–1)."""
        H, x, y, th, tw = f.shape[0] * 2 // 3, self.x, self.y, self.th, self.tw
        for (r0, r1), (a, b) in (((y, y + th), (0, th)), ((H + y // 2, H + y // 2 + th // 2), (th, th + th // 2))):
            spot = f[r0:r1, x:x + tw]
            spot[:] = (spot * (1 - k * self.al[a:b]) + k * self.pre[a:b] + .5).astype(np.uint8)
