"""Los dibujos del pincel «Textura»: escamas, poros, cuero… y los tuyos, sacados de una foto (sin Qt al importar).

`height(id)` = un cuadro que se repite por los cuatro lados: 0…1 sale de la figura y −1…0 se hunde. `motifs(id)` = cuántas veces cabe el motivo a
lo ancho del cuadro (una escama, un poro), que es lo que se mide en mm. Los incluidos se dibujan aquí, siempre iguales. Los tuyos viven en
`<cfg>/sculpt/relieves/<huella>.png` + `.json`: de una foto queda solo el relieve por contraste (lo claro sale), sin color ni datos.
`sample` lee por la cara que mira cada punto, en mm de la parte: así el dibujo casa entre trazos y no se estira en las curvas.
"""
from __future__ import annotations

import hashlib
import json
import os

import numpy as np

SIDE = 512
BUILTIN = {"scales": ("Escamas", 6), "pores": ("Poros", 10), "leather": ("Cuero", 9), "bark": ("Corteza", 5), "stone": ("Piedra", 3), "weave": ("Tejido", 12)}
OWN = "own:"
MAX_BYTES, MAX_PIXELS = 200 * 2 ** 20, 200_000_000
EXTS = ("png", "jpg", "jpeg", "webp", "tif", "tiff", "bmp")
FEW = 5.0                                    # puntos de malla que pide un motivo para que se vea
_CACHE: dict[str, np.ndarray] = {}


def _cells(n: int, seed: int, jitter: float = 0.8) -> tuple[np.ndarray, np.ndarray]:
    """Distancias al punto más cercano y al siguiente, con n×n puntos desordenados que casan en los bordes (1 = una celda)."""
    rng = np.random.default_rng(seed)
    at = 0.5 + (rng.random((n, n, 2)) - 0.5) * jitter
    y, x = np.mgrid[0:SIDE, 0:SIDE].astype(np.float32) * n / SIDE
    cx, cy = x.astype(int), y.astype(int)
    d = []
    for j in (-1, 0, 1):
        for i in (-1, 0, 1):
            a = at[(cy + j) % n, (cx + i) % n]
            d.append(np.hypot(cx + i + a[..., 0] - x, cy + j + a[..., 1] - y))
    d = np.sort(np.stack(d), axis=0)
    return d[0], d[1]


def _noise(seed: int, freqs, stretch: int = 1) -> np.ndarray:
    """Ruido suave que se repite, −1…1; `stretch` lo alarga hacia arriba."""
    rng = np.random.default_rng(seed)
    fy, fx = np.meshgrid(np.fft.fftfreq(SIDE, 1 / SIDE) * stretch, np.fft.fftfreq(SIDE, 1 / SIDE), indexing="ij")
    f = np.hypot(fx, fy)
    lo, hi = freqs
    k = np.where((f >= lo) & (f <= hi), 1 / np.maximum(f, 1), 0)
    a = np.fft.ifft2(np.fft.fft2(rng.standard_normal((SIDE, SIDE))) * k).real
    return (a / np.abs(a).max()).astype(np.float32)


def _make(kind: str) -> np.ndarray:
    n = BUILTIN[kind][1]
    y, x = np.mgrid[0:SIDE, 0:SIDE].astype(np.float32) * n / SIDE
    if kind == "scales":                     # filas a tresbolillo; cada escama tapa a la de debajo y levanta la punta
        out = np.zeros((SIDE, SIDE), np.float32)
        for row in range(n, -3, -1):         # de abajo arriba: la de encima tapa
            u, v = np.mod(x + 0.5 * (row % 2), 1) - 0.5, y - row
            tip = 1.0 + 0.95 * np.sqrt(np.clip(1 - (2 * u) ** 2, 0, 1))
            edge = np.clip((tip - v) / 0.16, 0, 1)
            h = (0.25 + 0.75 * np.clip(v / 1.95, 0, 1)) * np.sqrt(edge * (2 - edge)) * (1 - 0.25 * (2 * u) ** 2)
            out = np.where((v >= 0) & (v < tip), h, out)
        return out
    if kind == "pores":
        a, _b = _cells(n, 11, 1.0)
        return -np.clip(1 - a / 0.34, 0, 1) ** 0.7
    if kind == "leather":
        a, b = _cells(n, 7)
        return np.clip((b - a) / 0.28, 0, 1) ** 0.6 * (0.8 + 0.2 * _noise(3, (3, 30)))
    if kind == "bark":
        a = _noise(5, (2, 40), 5)
        b = np.abs(a) ** 0.6 * np.sign(a)
        return np.clip(0.55 * b + 0.25 * _noise(6, (12, 90), 3), -1, 1)
    if kind == "stone":
        a, b = _cells(n * 2, 9)
        return np.clip(0.75 * _noise(8, (2, 24)) + 0.35 * np.clip((b - a) / 0.5, 0, 1) - 0.15, -1, 1)
    over = (x.astype(int) + y.astype(int)) % 2 == 0          # tejido: el hilo que pasa por encima en cada cruce
    fx, fy = np.mod(x, 1) - 0.5, np.mod(y, 1) - 0.5
    warp, weft = np.clip(1 - (2.1 * fx) ** 2, 0, 1) ** 0.5 * np.cos(np.pi * fy), np.clip(1 - (2.1 * fy) ** 2, 0, 1) ** 0.5 * np.cos(np.pi * fx)
    return np.where(over, np.maximum(warp, 0.35 * weft), np.maximum(weft, 0.35 * warp)).astype(np.float32)


def height(key: str, cfg: str = "") -> np.ndarray:
    """El dibujo, float32 `SIDE`×`SIDE`. `KeyError` si no existe (uno tuyo que ya no está)."""
    k = key if key in BUILTIN else f"{cfg}|{key}"
    if k not in _CACHE:
        if key in BUILTIN:
            a = _make(key)
        else:
            from PIL import Image
            try:
                a = np.asarray(Image.open(os.path.join(folder(cfg), key[len(OWN):] + ".png")), np.float32)
            except (OSError, SyntaxError) as e:
                raise KeyError(key) from e
            if a.shape != (SIDE, SIDE):
                raise KeyError(key)
            a = a / 65535 * 2 - 1
        a = np.ascontiguousarray(a, np.float32)
        a.setflags(write=False)
        _CACHE[k] = a
    return _CACHE[k]


def motifs(key: str) -> int:
    return BUILTIN[key][1] if key in BUILTIN else 1


def few(key: str) -> float:
    """Cuántos puntos de malla hacen falta a lo ancho del motivo: una foto lleva mucho más dentro que un poro."""
    return FEW if key in BUILTIN else 40.0


# ------------------------------------------------------------------ leer
def read_at(a: np.ndarray, u: np.ndarray, v: np.ndarray, wrap: bool = True) -> np.ndarray:
    """Bilineal; `u`, `v` en cuadros, v hacia arriba. Sin repetir, 0 fuera."""
    n = a.shape[0]
    x, y = u * n - 0.5, (1 - v) * n - 0.5
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
    i, j = x0.astype(np.int64), y0.astype(np.int64)
    i1, j1 = i + 1, j + 1
    if wrap:
        i, j, i1, j1 = i % n, j % n, i1 % n, j1 % n
    else:
        out = (u < 0) | (u > 1) | (v < 0) | (v > 1)
        i, j, i1, j1 = (np.clip(k, 0, n - 1) for k in (i, j, i1, j1))
    flat = a.reshape(-1)
    got = (flat[j * n + i] * (1 - fx) + flat[j * n + i1] * fx) * (1 - fy) + (flat[j1 * n + i] * (1 - fx) + flat[j1 * n + i1] * fx) * fy
    return got if wrap else np.where(out, 0, got)


def sample(a: np.ndarray, pos: np.ndarray, nrm: np.ndarray, period: float, turn: float = 0.0) -> np.ndarray:
    """La altura en cada punto: por delante, por el lado y por arriba, mezcladas según a dónde mira."""
    w = np.abs(nrm) ** 6
    w = w / np.maximum(w.sum(axis=1, keepdims=True), 1e-12)
    c, s = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    out = np.zeros(len(pos), np.float32)
    for k, (i, j) in enumerate(((2, 1), (0, 2), (0, 1))):                     # mira a x, a y o a z; arriba de la figura, arriba del dibujo
        on = np.nonzero(w[:, k] > 0.02)[0]
        if len(on):
            p, q = pos[on, i] / period, pos[on, j] / period
            if k == 1:
                q = -q
            out[on] += w[on, k] * read_at(a, p * c + q * s, q * c - p * s)
    return out


# ------------------------------------------------------------------ los tuyos
def folder(cfg: str) -> str:
    return os.path.join(cfg, "sculpt", "relieves")


def own(cfg: str) -> list[tuple[str, str]]:
    """[(id, nombre)] de los tuyos, por nombre."""
    out = []
    try:
        names = os.listdir(folder(cfg)) if cfg else []
    except OSError:
        names = []
    for f in names:
        if f.endswith(".json"):
            try:
                with open(os.path.join(folder(cfg), f), encoding="utf-8") as h:
                    out.append((OWN + f[:-5], str(json.load(h)["name"])[:80]))
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return sorted(out, key=lambda x: x[1].lower())


def from_photo(path: str, tile: bool = True) -> np.ndarray:
    """El relieve de una foto: lo claro sale y lo oscuro se hunde, sin las sombras grandes. Con transparencia manda la forma: sale lo pintado."""
    import cv2
    from PIL import Image, ImageOps
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("La imagen es demasiado grande")
    try:
        im = Image.open(path)
        if im.width * im.height > MAX_PIXELS:
            raise ValueError("La imagen es demasiado grande")
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
            al = im.convert("RGBA").getchannel("A")
            if al.getextrema()[0] < 128:
                al = ImageOps.pad(al, (SIDE, SIDE), Image.LANCZOS)
                return cv2.GaussianBlur(np.asarray(al, np.float32) / 255, (0, 0), 1.5)
        if im.mode.startswith("I;16") or im.mode in ("I", "F"):
            a = np.asarray(im, np.float32)
            im = Image.fromarray(np.uint8(255 * (a - a.min()) / max(float(np.ptp(a)), 1e-9)))
        a = np.asarray(ImageOps.fit(im.convert("L"), (SIDE, SIDE), Image.LANCZOS), np.float32) / 255
    except (OSError, SyntaxError) as e:
        raise ValueError("No se puede leer esa imagen") from e
    if np.ptp(np.percentile(a, (2, 98))) < 0.04:
        raise ValueError("Esa imagen es toda igual: no daría ningún relieve")
    if tile:
        from render3d.photo_maps import seamless
        a = seamless(a)
    a = cv2.GaussianBlur(a, (0, 0), 1.0) - cv2.GaussianBlur(a, (0, 0), SIDE / 8, borderType=cv2.BORDER_REFLECT)
    return np.clip(a / max(float(np.percentile(np.abs(a), 98)), 1e-6), -1, 1).astype(np.float32)


def add(cfg: str, path: str, name: str = "") -> str:
    """Guarda el relieve de una imagen tuya. Devuelve su id; la misma imagen no se repite."""
    from PIL import Image

    import flow_store as FS
    a = np.uint16(np.round((from_photo(path) + 1) / 2 * 65535))
    sha = hashlib.sha256(a.tobytes()).hexdigest()[:20]
    d = folder(cfg)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, sha + ".tmp")
    Image.fromarray(a).save(tmp, "PNG")
    os.replace(tmp, os.path.join(d, sha + ".png"))
    FS._write_json(os.path.join(d, sha + ".json"), {"name": (name or os.path.splitext(os.path.basename(path))[0]).replace("_", " ")[:80]}, compact=False)
    return OWN + sha


def remove(cfg: str, key: str) -> None:
    """La aparta a `papelera`; lo ya esculpido con ella no cambia."""
    trash = os.path.join(folder(cfg), "papelera")
    os.makedirs(trash, exist_ok=True)
    for ext in (".json", ".png"):
        p = os.path.join(folder(cfg), key[len(OWN):] + ext)
        if os.path.exists(p):
            os.replace(p, os.path.join(trash, os.path.basename(p)))


def picture(key: str, cfg: str = "", side: int = 96) -> np.ndarray:
    """Su muestra: el relieve en gris con luz de lado, uint8."""
    import cv2
    n = motifs(key)
    a = height(key, cfg)
    part = SIDE * min(1.0, 4 / n) if n > 1 else SIDE
    a = cv2.resize(a[:int(part), :int(part)], (side, side), interpolation=cv2.INTER_AREA)
    dy, dx = np.gradient(a)
    return np.uint8(np.clip(120 + (dx + dy) * 330 + a * 45, 0, 255))
