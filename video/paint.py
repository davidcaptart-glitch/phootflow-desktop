"""La imagen del instante `t`, sin Qt. `Painter.frame` es el **único** pintor: lo usan la vista (a su tamaño) y el vídeo que
se saca, así que lo que se ve es lo que sale.

Orden: por cada pista de vídeo, de abajo arriba, el trozo (encuadre → color → entrada y salida → paso desde el anterior) y,
encima, los títulos. Todo en 8 bits BGR. El color es una curva por canal + saturación (`color_tables`) y el estilo un LUT de la
biblioteca de Studio: igual en la vista y al sacar, y sin gráfica."""
from __future__ import annotations

import os
import sys
from collections import OrderedDict
from fractions import Fraction as F

import cv2
import numpy as np

import video.light as LI
import video.media as MD
import video.model as M

PHOTO_SIDE = 3840           # px con que se abre una foto
KEEP_MB = 600               # fotos ya encuadradas y títulos
READERS = 4


# ------------------------------------------------------------------ qué se ve
def layers(track: dict, t: F) -> list[tuple[dict, float, str]]:
    """[(trozo, cuánto se ve, paso)] de abajo arriba en el instante `t`; con un paso, el que sale y el que entra."""
    d = M.transitions(track) if track.get("magnetic") else [F(0)] * len(track["clips"])
    for i in range(len(track["clips"]) - 1, -1, -1):
        c = track["clips"][i]
        if not c["start"] <= t < M.end(c):
            continue
        if d[i] and t < c["start"] + d[i]:
            return [(track["clips"][i - 1], 1.0, ""), (c, float((t - c["start"]) / d[i]), c["trans"]["kind"])]
        return [(c, 1.0, "")]
    return []


def fade(c: dict, t: F) -> float:
    """Cuánto se ve (o se oye) el trozo por su entrada y su salida suaves."""
    a, k = t - c["start"], 1.0
    if c["fade_in"] and a < c["fade_in"]:
        k = float(a / c["fade_in"])
    left = c["dur"] - a
    if c["fade_out"] and left < c["fade_out"]:
        k *= float(left / c["fade_out"])
    return min(1.0, max(0.0, k))


# ------------------------------------------------------------------ color rápido
def color_tables(c: dict) -> tuple[np.ndarray | None, np.ndarray | None]:
    """(curva BGR de 256, matriz de saturación) de los cuatro mandos; None = no hace nada."""
    light, temp, con, sat = (float(c.get(k) or 0) / 100 for k in M.COLOR_KEYS)
    lut = None
    if light or temp or con:
        x = np.arange(256, dtype=np.float64) / 255
        lin = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
        out = []
        for g in (2 ** (-0.35 * temp), 1.0, 2 ** (0.35 * temp)):        # B, G, R
            y = lin * g * 2 ** (1.5 * light)
            y = np.where(y > 0.7, 0.7 + 0.3 * (1 - np.exp(-(y - 0.7) / 0.3)), y) if g * 2 ** (1.5 * light) > 1 else y  # sin quemar de golpe
            y = np.where(y <= 0.0031308, y * 12.92, 1.055 * np.maximum(y, 1e-9) ** (1 / 2.4) - 0.055)
            y = np.clip(y, 0, 1)
            if con > 0:
                s = y * y * (3 - 2 * y)
                y = y + (s - y) * con
            elif con < 0:
                y = 0.5 + (y - 0.5) * (1 + 0.6 * con)
            out.append(y)
        lut = np.clip(np.stack(out, -1) * 255 + 0.5, 0, 255).astype(np.uint8)[None]
    mat = None
    if sat:
        s = 1 + sat
        w = np.array([0.0722, 0.7152, 0.2126])
        mat = (np.eye(3) * s + (1 - s) * w[None]).astype(np.float32)
    return lut, mat


class Look(MD.Cube):
    """Un estilo de la biblioteca de Studio (.cube)."""

    def __init__(self, path: str):
        import luts
        super().__init__(lambda rgb: luts._trilinear(rgb.reshape(33, -1, 3), path, 1.0).reshape(-1, 3))


# ------------------------------------------------------------------ encuadre
def crop_box(sw: int, sh: int, w: int, h: int, fr: dict) -> tuple[float, float, float, float]:
    """La parte de la imagen que llena el vídeo: (x, y, ancho, alto) en px de la imagen."""
    k = min(sw / w, sh / h) / fr["zoom"]
    cw, ch = w * k, h * k
    return (sw - cw) * fr["x"], (sh - ch) * fr["y"], cw, ch


def fit(a: np.ndarray, w: int, h: int, fr: dict) -> np.ndarray:
    sh, sw = a.shape[:2]
    if fr["fit"] == "whole":                                       # entera, con franjas negras
        k = min(w / sw, h / sh)
        nw, nh = max(1, min(w, round(sw * k))), max(1, min(h, round(sh * k)))
        out = np.zeros((h, w, 3), np.uint8)
        x, y = (w - nw) // 2, (h - nh) // 2
        out[y:y + nh, x:x + nw] = cv2.resize(a, (nw, nh), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
        return out
    x, y, cw, ch = crop_box(sw, sh, w, h, fr)
    x0, y0 = int(round(x)), int(round(y))
    x1, y1 = min(sw, max(x0 + 1, int(round(x + cw)))), min(sh, max(y0 + 1, int(round(y + ch))))
    a = a[y0:y1, x0:x1]
    if a.shape[1] == w and a.shape[0] == h:
        return a
    return cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA if a.shape[1] > w else cv2.INTER_LINEAR)


# ------------------------------------------------------------------ títulos
_FONTS: dict | None = None


def fonts() -> dict:
    """{nombre: (ruta, cara)} de las letras de este equipo, en Windows y en Mac."""
    global _FONTS
    if _FONTS is None:
        from PIL import ImageFont
        if sys.platform == "darwin":
            dirs = ["/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts", os.path.expanduser("~/Library/Fonts")]
        else:
            dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
                    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
        out: dict = {}
        for d in dirs:
            for f in sorted(os.listdir(d)) if os.path.isdir(d) else ():
                if not f.lower().endswith((".ttf", ".otf", ".ttc")):
                    continue
                for i in range(8 if f.lower().endswith(".ttc") else 1):
                    try:
                        fam, sty = ImageFont.truetype(os.path.join(d, f), 12, index=i).getname()
                    except Exception:  # noqa: BLE001 - una letra que Pillow no abre no se ofrece
                        break
                    out.setdefault(fam if sty in ("Regular", "Normal", "Book", "Roman") else f"{fam} {sty}", (os.path.join(d, f), i))
        _FONTS = dict(sorted(out.items(), key=lambda kv: kv[0].lower()))
    return _FONTS


def _font(name: str, px: int):
    from PIL import ImageFont
    fs = fonts()
    p = fs.get(name) or fs.get("Arial") or fs.get("Helvetica")
    try:
        return ImageFont.truetype(p[0], px, index=p[1]) if p else ImageFont.load_default(px)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default(px)


def wrap(text: str, width, room: float) -> list[str]:
    """En las líneas que hagan falta, parecidas de largo: «Tres días / junto al mar», no «Tres días junto al / mar»."""
    def fill(room):
        out, cur = [], ""
        for word in text.split(" "):
            if cur and width(cur + " " + word) > room:
                out.append(cur)
                cur = word
            else:
                cur = cur + " " + word if cur else word
        return out + [cur]
    best = fill(room)
    if len(best) > 1:
        lo, hi = max(width(w) for w in text.split(" ")), room
        while hi - lo > max(1.0, room / 200):
            mid = (lo + hi) / 2
            got = fill(mid)
            if len(got) == len(best):
                best, hi = got, mid
            else:
                lo = mid
    return best


def title_image(text: str, st: dict, w: int, h: int) -> tuple[np.ndarray, int, int] | None:
    """(BGRA premultiplicado, x, y). El tamaño va en % del lado corto: el mismo título vale para los tres formatos."""
    from PIL import Image, ImageColor, ImageDraw, ImageFilter
    if not text.strip():
        return None
    px = max(6, round(st["size"] / 100 * min(w, h)))
    room = w * 0.92
    probe = ImageDraw.Draw(Image.new("L", (4, 4)))
    font = _font(st["font"], px)
    lines = []
    for ln in text.strip("\n").split("\n"):                         # lo que no cabe baja de línea
        lines += wrap(ln, lambda s: probe.textlength(s, font=font), room)
    text, gap = "\n".join(lines), round(px * 0.2)
    x0, y0, x1, y1 = probe.multiline_textbbox((0, 0), text, font=font, spacing=gap, align=st["align"])
    if x1 - x0 > room:                                              # una palabra más larga que la pantalla
        return title_image("\n".join(lines), dict(st, size=st["size"] * room / (x1 - x0) * 0.99), w, h) if px > 6 else None
    pad = max(2, round(px * 0.25))
    size = (int(x1 - x0) + 2 * pad, int(y1 - y0) + 2 * pad)
    try:
        col = ImageColor.getrgb(st["color"])[:3]
    except ValueError:
        col = (255, 255, 255)
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    if st.get("shadow"):
        sh = Image.new("L", size, 0)
        ImageDraw.Draw(sh).multiline_text((pad - x0 + px * 0.03, pad - y0 + px * 0.04), text, font=font, fill=170, spacing=gap, align=st["align"])
        im = Image.merge("RGBA", (Image.new("L", size, 0),) * 3 + (sh.filter(ImageFilter.GaussianBlur(px * 0.07)),))
    top = Image.new("RGBA", size, col + (0,))
    ImageDraw.Draw(top).multiline_text((pad - x0, pad - y0), text, font=font, fill=col + (255,), spacing=gap, align=st["align"])
    a = np.asarray(Image.alpha_composite(im, top)).astype(np.float32)
    a[..., :3] *= a[..., 3:] / 255
    x = {"left": st["x"] * w, "center": st["x"] * w - size[0] / 2, "right": st["x"] * w - size[0]}[st["align"]]
    y = st["y"] * h - size[1] / 2
    m = w * 0.02
    return a[..., [2, 1, 0, 3]], round(min(max(x, m), max(m, w - size[0] - m))), round(min(max(y, 0), max(0, h - size[1])))


# ------------------------------------------------------------------ el pintor
class Painter:
    """Guarda los vídeos abiertos y lo ya preparado. Uno por hilo; `close` al acabar.

    `strict` (al sacar): un archivo que no se lee es un error. En la vista se pinta un aviso en su sitio.
    `cfg` + `light`: con el vídeo en marcha valen las copias ligeras (`light.py`). Al sacar no se usan nunca."""

    def __init__(self, strict: bool = False, cfg: str = ""):
        self.strict, self.cfg, self.light = strict, cfg, False
        self.readers: list[MD.Reader] = []          # el último usado, al final
        self.cache: OrderedDict = OrderedDict()
        self.mb = 0.0
        self.looks: dict = {}
        self.tables: dict = {}
        self.over = None                            # las animaciones de MOTION (`over.Overlays`), si hay

    def close(self) -> None:
        for r in self.readers:
            r.close()
        self.readers.clear()
        self.cache.clear()
        self.mb, self.over = 0.0, None

    def _motion(self, out: np.ndarray, doc: dict, c: dict, t: F) -> np.ndarray:
        import video.over as OV
        self.over = self.over or OV.Overlays()
        try:
            return self.over.put(out, doc, c, t, fade(c, t))
        except (M.VideoError, OSError):
            if self.strict:
                raise
            return self._lost(doc["media"][c["media"]], out.shape[1], out.shape[0]).copy()

    def _keep(self, key, make):
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        v = make()
        self.cache[key] = v
        size = lambda x: (x[0] if isinstance(x, tuple) else x).nbytes / 1e6 if x is not None else 0        # noqa: E731
        self.mb += size(v)
        while self.mb > KEEP_MB and len(self.cache) > 1:
            self.mb -= size(self.cache.popitem(last=False)[1])
        return v

    def reader(self, path: str, t: float) -> MD.Reader:
        """El que ya está cerca de `t`; si no, otro: dos trozos seguidos del mismo vídeo no se quitan el sitio."""
        near = [r for r in self.readers if r.path == path and -0.05 <= t - r.pos() <= MD.AHEAD]
        r = min(near, key=lambda r: abs(t - r.pos())) if near else None
        if r is None:
            if len(self.readers) >= READERS:
                old = next((x for x in self.readers if x.path == path), self.readers[0])
                self.readers.remove(old)
                if old.path == path:
                    r = old
                else:
                    old.close()
            r = r or MD.Reader(path)
        else:
            self.readers.remove(r)
        self.readers.append(r)
        return r

    def _source(self, doc: dict, c: dict, t: F, w: int, h: int) -> np.ndarray:
        m = doc["media"][c["media"]]
        fr = M.clean_frame(c["frame"].get(doc["format"]))
        if m["kind"] == "photo":
            key = ("photo", m["path"], m.get("mtime"), w, h, fr["x"], fr["y"], fr["zoom"], fr["fit"])
            return self._keep(key, lambda: fit(self._keep(("full", m["path"], m.get("mtime")), lambda: MD.load_photo(m["path"], PHOTO_SIDE)), w, h, fr))
        s, path = float(c["in"] + (t - c["start"])), m["path"]
        if self.light and self.cfg and not self.strict:
            path = LI.ready(self.cfg, m) or path
        return fit(self.reader(path, s).at(s), w, h, fr)

    def _colored(self, a: np.ndarray, c: dict) -> np.ndarray:
        col = c.get("color") or {}
        key = tuple(col.get(k) or 0 for k in M.COLOR_KEYS)
        if any(key):
            if key not in self.tables:
                if len(self.tables) > 200:
                    self.tables.clear()
                self.tables[key] = color_tables(col)
            lut, mat = self.tables[key]
            a = cv2.LUT(a, lut) if lut is not None else a
            a = cv2.transform(a, mat) if mat is not None else a
        look, k = col.get("look"), float(col.get("amount", 100)) / 100
        if look and k > 0:
            if look not in self.looks:
                try:
                    self.looks[look] = Look(look)
                except Exception:  # noqa: BLE001 - el estilo ya no está
                    if self.strict:
                        raise M.VideoError("Falta uno de los estilos de color que usa el vídeo.") from None
                    self.looks[look] = None
            if self.looks[look] is not None:
                a = self.looks[look](a, k)
        return a

    def _clip(self, doc: dict, c: dict, t: F, w: int, h: int) -> np.ndarray:
        try:
            a = self._source(doc, c, t, w, h)
        except (M.VideoError, OSError, cv2.error):
            if self.strict:
                raise
            return self._lost(doc["media"][c["media"]], w, h)
        return _dim(self._colored(a, c), fade(c, t))

    def _lost(self, m: dict, w: int, h: int) -> np.ndarray:
        def make():
            a = np.full((h, w, 3), 38, np.uint8)
            word = "Falta" if M.media_state(m) == "missing" else "No se puede leer"
            _over(a, title_image(f"{word}\n{m.get('name') or 'un archivo'}", dict(M.STYLE, size=5.0, y=0.5, shadow=False, color="#C8C8C8"), w, h), 1.0)
            return a
        return self._keep(("lost", m["path"], M.media_state(m), w, h), make)

    def frame(self, doc: dict, t, w: int, h: int) -> np.ndarray:
        """BGR uint8 de `w`×`h` del instante `t`. Puede ser una imagen guardada: no se modifica."""
        t = M.T(t)
        out = None
        for tr in M.tracks(doc, "video"):
            for c, k, kind in layers(tr, t):
                if kind == "black":                                  # sale hasta la mitad y entra desde la mitad
                    if k < 0.5:
                        out = _dim(out, 1 - 2 * k)
                        continue
                    out, k = _dim(self._clip(doc, c, t, w, h), 2 * k - 1), 1.0
                    continue
                a = self._clip(doc, c, t, w, h)
                out = a if k >= 1 or out is None else cv2.addWeighted(out, 1 - k, a, k, 0)
        titles = [c for tr in M.tracks(doc, "title") for c in tr["clips"] if c["start"] <= t < M.end(c)]
        out = np.zeros((h, w, 3), np.uint8) if out is None else out
        if titles:
            out = out.copy()
            for c in titles:
                if "media" in c:
                    out = self._motion(out, doc, c, t)
                    continue
                st = c["style"]
                key = ("title", c["text"], tuple((k, st.get(k)) for k in M.STYLE), w, h)
                _over(out, self._keep(key, lambda c=c, st=st: title_image(c["text"], st, w, h)), fade(c, t))
        return out


def _dim(a: np.ndarray, k: float) -> np.ndarray:
    return a if k >= 1 else cv2.convertScaleAbs(a, alpha=max(0.0, k))


def _over(a: np.ndarray, title, k: float) -> None:
    if title is None or k <= 0:
        return
    im, x, y = title
    y0, x0 = max(0, y), max(0, x)
    y1, x1 = min(a.shape[0], y + im.shape[0]), min(a.shape[1], x + im.shape[1])
    if y1 <= y0 or x1 <= x0:
        return
    p = im[y0 - y:y1 - y, x0 - x:x1 - x] * k
    d = a[y0:y1, x0:x1]
    d[...] = np.clip(d * (1 - p[..., 3:] / 255) + p[..., :3] + 0.5, 0, 255).astype(np.uint8)
