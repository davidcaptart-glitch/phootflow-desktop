"""NIGHTLIFE STUDIO N4 — atmósfera y movimiento de la noche (sin Qt; docs/nightlife_studio_arquitectura.md §5d).

Dos capas de Edits que llaman aquí (`edits_engine.apply_pixel_layer`, tipos «atmosphere» y «motion»): trabajan
sobre el sRGB 0..1 de la pila, como el resto de capas, y la luz se suma en lineal.

- Atmósfera (`ATMOS`): láser (haces finos desde un punto, más visibles donde hay humo), neón (resplandor y
  derrame de color de las luces saturadas que ya hay en la foto), niebla y humo (velo con textura, iluminado por
  las luces de la escena y más denso lejos del sujeto) y focos (conos de escenario desde arriba).
- Movimiento (`MOTIONS`): zoom (explosión radial), arrastre (flash + obturación lenta: la escena se arrastra y
  las luces dejan rastro), estelas (solo las luces se alargan), fantasmas (copias del sujeto detrás de él) y
  ráfaga alineada (otras fotos de la ráfaga alineadas con `stack.align` y fundidas: media o aclarar).

Nada de esto cae sobre las caras: `protection` = sujeto (persona con IA o lo que destaca, `bokeh.subject_lowres`)
× `protect` y, con `faces`, las caras de YuNet al 100 %. Lo lento se calcula a ≤ `WORK_SIDE` px y se amplía (luz,
humo y desenfoques son suaves); lo protegido sale siempre de la foto a resolución completa.
"""
from __future__ import annotations

import math
import threading
from collections import OrderedDict

import cv2
import numpy as np

WORK_SIDE = 2048     # láser y focos (líneas finas)
SOFT_SIDE = 1024     # humo, resplandores y desenfoques largos

ATMOS = {"laser": "Láser", "neon": "Neón", "haze": "Niebla y humo", "spot": "Focos de escenario"}
MOTIONS = {"zoom": "Zoom (explosión)", "drag": "Arrastre (flash y obturación lenta)", "trails": "Estelas de luz",
           "ghosts": "Fantasmas", "burst": "Ráfaga alineada"}
BURST_BLENDS = {"mean": "Media (movimiento suave)", "lighten": "Aclarar (exposición múltiple)"}

ATMOS_DEFAULTS = dict(atmo="laser", amount=60.0, color="#39ff6e", x=0.5, y=0.0, angle=270.0, spread=70.0,
                      count=9, size=30.0, density=50.0, seed=3, protect=80.0, faces=True)
MOTION_DEFAULTS = dict(motion="zoom", amount=50.0, x=0.5, y=0.5, angle=0.0, count=3, threshold=70.0,
                       protect=100.0, faces=True, paths=[], burst_blend="mean")

# qué reguladores usa cada efecto (la interfaz enseña solo esos)
ATMOS_CTRLS = {"laser": ("amount", "count", "spread", "angle", "size", "density", "x", "y"),
               "neon": ("amount", "size", "density"),
               "haze": ("amount", "size", "density", "y"),
               "spot": ("amount", "count", "spread", "angle", "size", "density", "y")}
MOTION_CTRLS = {"zoom": ("amount", "x", "y"), "drag": ("amount", "angle"), "trails": ("amount", "angle", "threshold"),
                "ghosts": ("amount", "angle", "count"), "burst": ("amount",)}
CTRL_RANGES = {"amount": ("Cantidad", 0, 100), "count": ("Cuántos", 1, 24), "spread": ("Apertura (°)", 0, 180),
               "angle": ("Dirección (°)", 0, 359), "size": ("Tamaño", 1, 100), "density": ("Humo", 0, 100),
               "x": ("Origen horizontal (%)", 0, 100), "y": ("Origen vertical (%)", 0, 100),
               "threshold": ("Qué luces (umbral)", 0, 100), "protect": ("Proteger a las personas", 0, 100)}



def atmos_defaults(**over) -> dict:
    import copy
    return dict(copy.deepcopy(ATMOS_DEFAULTS), **over)


def motion_defaults(**over) -> dict:
    import copy
    return dict(copy.deepcopy(MOTION_DEFAULTS), **over)


# looks de atmósfera listos (Edits › Capa › Nueva › Atmósfera nocturna)
PRESETS = {
    "Láser verde de club": dict(atmo="laser", color="#39ff6e", count=9, spread=70, angle=270, y=0.0, size=25),
    "Láser rojo cruzado": dict(atmo="laser", color="#ff2a3c", count=14, spread=150, angle=270, y=0.05, size=20,
                               density=65),
    "Láser azul desde el escenario": dict(atmo="laser", color="#3c7bff", count=12, spread=90, angle=90, y=1.0,
                                          size=30),
    "Neón que desborda": dict(atmo="neon", amount=70, size=45, density=40),
    "Humo de pista": dict(atmo="haze", amount=55, size=50, density=60, y=0.85, color="#b9a8ff"),
    "Niebla cálida de concierto": dict(atmo="haze", amount=45, size=70, density=45, y=0.2, color="#ffb070"),
    "Focos blancos de escenario": dict(atmo="spot", color="#fff4e0", count=4, spread=24, angle=270, size=80,
                                       density=55, y=0.0),
    "Focos de colores": dict(atmo="spot", color="#ff3fd0", count=6, spread=20, angle=270, size=70, density=60,
                             y=0.0),
}

_LOCK = threading.Lock()
_CACHE: OrderedDict = OrderedDict()


def _cached(key, fn):
    if key[0]:
        with _LOCK:
            if key in _CACHE:
                _CACHE.move_to_end(key)
                return _CACHE[key]
    v = fn()
    if key[0]:
        with _LOCK:
            _CACHE[key] = v
            while len(_CACHE) > 16:
                _CACHE.popitem(last=False)
    return v


# ------------------------------------------------------------------ utilidades

_N = 65535
_T = np.linspace(0, 1, _N + 1, dtype=np.float64)
_LIN_LUT = np.where(_T <= 0.04045, _T / 12.92, ((_T + 0.055) / 1.055) ** 2.4).astype(np.float32)
_Q = _T * _T                                    # el índice va en raíz: más precisión en las sombras
_SRGB_LUT = np.where(_Q <= 0.0031308, _Q * 12.92, 1.055 * np.power(_Q, 1 / 2.4) - 0.055).astype(np.float32)


def _lin(img):
    """sRGB → lineal por tabla (65 536 valores): 10 veces más rápido que la fórmula a 26 MP."""
    i = (np.clip(img, 0, 1) * _N + 0.5).astype(np.uint16)
    return _LIN_LUT[i]


def _srgb(lin):
    """Lineal → sRGB por tabla indexada por la raíz (error < 1/65 535 en las sombras)."""
    i = (np.sqrt(np.clip(lin, 0, 1)) * _N + 0.5).astype(np.uint16)
    return _SRGB_LUT[i]


def _hex_lin(c: str) -> np.ndarray:
    c = (c or "#ffffff").lstrip("#")
    rgb = np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255
    return _lin(rgb)


def _small_shape(h, w, side):
    f = min(1.0, side / max(h, w))
    return max(2, round(h * f)), max(2, round(w * f)), f


def _down(a, side):
    h, w = a.shape[:2]
    sh, sw, f = _small_shape(h, w, side)
    return a if f >= 1 else cv2.resize(a, (sw, sh), interpolation=cv2.INTER_AREA)


def _up(a, shape):
    h, w = shape[:2]
    return a if a.shape[:2] == (h, w) else cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR)


def _luma(lin):
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722


def _blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """Desenfoque gaussiano ancho: se hace a menor tamaño (sigma ≤ 6 px) y se amplía; para resplandores y humo."""
    h, w = a.shape[:2]
    f = min(1.0, 6.0 / max(sigma, 1e-3))
    if f >= 0.9:
        return cv2.GaussianBlur(a, (0, 0), max(sigma, 0.3))
    sw, sh = max(2, round(w * f)), max(2, round(h * f))
    b = cv2.GaussianBlur(cv2.resize(a, (sw, sh), interpolation=cv2.INTER_AREA), (0, 0), max(sigma * f, 0.3))
    return cv2.resize(b, (w, h), interpolation=cv2.INTER_LINEAR)


def _fbm(h, w, scale, seed, octaves=4):
    import fx_engine as FX
    return FX.fbm(h, w, max(2.0, scale), seed, octaves).astype(np.float32)


# ------------------------------------------------------------------ protección (personas y caras)

def subject(img: np.ndarray, key: str = "") -> np.ndarray:
    """Alfa del sujeto a la resolución de `img` (persona con IA o lo que destaca)."""
    import bokeh as BK
    small = BK.subject_lowres(np.clip(img, 0, 1).astype(np.float32), "auto", key)
    return _up(small.astype(np.float32), img.shape)


def faces_mask(img: np.ndarray, key: str = "") -> np.ndarray:
    """1 en las caras (elipse algo más grande que la caja de YuNet, borde suave); 0 si no hay detector."""
    h, w = img.shape[:2]

    def run():
        try:
            import engine as E
            found = E.faces_raw_shared(np.clip(img, 0, 1).astype(np.float32), 0.6)
        except Exception:   # sin modelo de caras: no se protege nada más que el sujeto
            found = np.zeros((0, 15), np.float32)
        sh, sw, f = _small_shape(h, w, SOFT_SIDE)
        m = np.zeros((sh, sw), np.float32)
        for x, y, bw, bh in found[:, :4]:
            cx, cy = (x + bw / 2) * f, (y + bh / 2) * f
            cv2.ellipse(m, (int(cx), int(cy)), (max(1, int(bw * f * 0.75)), max(1, int(bh * f * 0.9))),
                        0, 0, 360, 1.0, -1)
        if found.shape[0]:
            m = cv2.GaussianBlur(m, (0, 0), max(1.0, 0.02 * max(sh, sw)))
            m = np.clip(m * 1.6, 0, 1)
        return m, int(found.shape[0])
    m, _n = _cached((key, "faces", (h, w)), run)
    return _up(m, img.shape)


def protection(img: np.ndarray, lay: dict, key: str = "", subj: np.ndarray | None = None) -> np.ndarray:
    """0..1: cuánto se protege cada píxel (1 = queda como estaba). `subj`: el sujeto ya calculado."""
    p = np.zeros(img.shape[:2], np.float32)
    k = float(lay.get("protect", 0)) / 100
    if k > 0:
        p = (subject(img, key) if subj is None else subj) * k
    if lay.get("faces", True):
        p = np.maximum(p, faces_mask(img, key))
    return np.clip(p, 0, 1)


# ------------------------------------------------------------------ atmósfera

def _haze_field(h, w, lay, seed):
    """Textura del humo 0..1 (media ~0,5 de densidad): donde se ven los haces."""
    d = float(lay.get("density", 50)) / 100
    n = _fbm(h, w, max(h, w) * (0.08 + 0.004 * float(lay.get("size", 30))), seed)
    return np.clip((1 - d) + d * 1.6 * n, 0, 1.5)


def laser_light(shape, lay: dict) -> tuple[np.ndarray, np.ndarray]:
    """(haces en el humo, núcleo) a ≤ WORK_SIDE: rectas desde el origen en abanico. El núcleo es la línea fina
    y casi blanca, que se ve aunque no haya humo."""
    h, w = shape[:2]
    sh, sw, f = _small_shape(h, w, WORK_SIDE)
    side = max(sh, sw)
    cx, cy = float(lay.get("x", 0.5)) * sw, float(lay.get("y", 0.0)) * sh
    n = max(1, int(lay.get("count", 9)))
    spread = float(lay.get("spread", 70))
    rng = np.random.default_rng(int(lay.get("seed", 3)))
    angs = float(lay.get("angle", 270)) + (np.linspace(-0.5, 0.5, n) if n > 1 else np.zeros(1)) * spread
    angs = angs + (rng.random(n) - 0.5) * (spread / max(n, 1)) * 0.6
    width = max(0.6, side * (0.0008 + 0.00006 * float(lay.get("size", 30))))
    # cada haz = una línea dibujada (por tramos que se apagan con la distancia) y desenfocada: el mismo perfil
    # gaussiano que la distancia a la recta, sin recorrer toda la imagen una vez por haz
    lines = np.zeros((sh, sw), np.float32)
    reach = 2.2 * side
    segs = 24
    for a in angs:
        ux, uy = math.cos(math.radians(a)), -math.sin(math.radians(a))
        g = 0.6 + 0.4 * rng.random()
        for s_ in range(segs):
            t0, t1 = reach * s_ / segs, reach * (s_ + 1) / segs
            v = g * math.exp(-(t0 + t1) / 2 / (side * 1.4))
            p0 = (int(round((cx + ux * t0) * 16)), int(round((cy + uy * t0) * 16)))
            p1 = (int(round((cx + ux * t1) * 16)), int(round((cy + uy * t1) * 16)))
            cv2.line(lines, p0, p1, float(v), 1, cv2.LINE_AA, 4)
    # una línea de 1 px desenfocada con sigma σ tiene de pico 1/(√(2π)·σ): se multiplica por eso para que el
    # centro del haz valga lo mismo que exp(-(d/width)²) en la recta
    def peak(sig):
        return math.sqrt(2 * math.pi) * sig

    sb, sg, sc = width / math.sqrt(2), 6 * width / math.sqrt(2), max(0.4, width / math.sqrt(5))
    out = np.minimum(cv2.GaussianBlur(lines, (0, 0), sb) * peak(sb), 1) + 0.18 * _blur(lines, sg) * peak(sg)
    core = np.minimum(cv2.GaussianBlur(lines, (0, 0), sc) * peak(sc), 1)
    out *= _haze_field(sh, sw, lay, int(lay.get("seed", 3)) + 1)
    yy, xx = np.ogrid[0:sh, 0:sw]
    src = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (width * 8) ** 2)).astype(np.float32)   # el emisor
    return np.clip(out + src, 0, 2).astype(np.float32), core.astype(np.float32)


def spot_light(shape, lay: dict) -> np.ndarray:
    """Conos de focos de escenario (a ≤ SOFT_SIDE): `count` fuentes repartidas a lo ancho, a la altura `y`."""
    h, w = shape[:2]
    sh, sw, f = _small_shape(h, w, SOFT_SIDE)
    side = max(sh, sw)
    n = max(1, int(lay.get("count", 4)))
    rng = np.random.default_rng(int(lay.get("seed", 3)))
    half = max(2.0, float(lay.get("spread", 24)) / 2)
    reach = side * (0.3 + 0.012 * float(lay.get("size", 80)))
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    out = np.zeros((sh, sw), np.float32)
    for i in range(n):
        cx = (i + 0.5) / n * sw + (rng.random() - 0.5) * sw / n * 0.5
        cy = float(lay.get("y", 0.0)) * sh
        a = float(lay.get("angle", 270)) + (rng.random() - 0.5) * 30
        ux, uy = math.cos(math.radians(a)), -math.sin(math.radians(a))
        dx, dy = xx - cx, yy - cy
        t = dx * ux + dy * uy
        r = np.hypot(dx, dy) + 1e-3
        off = np.degrees(np.arccos(np.clip(t / r, -1, 1)))
        cone = np.clip(1 - off / half, 0, 1) ** 1.5 * (t > 0) * np.exp(-np.maximum(t, 0) / reach)
        cone += 0.9 * np.exp(-(r / (side * 0.012)) ** 2)            # la lámpara
        np.maximum(out, cone * (0.7 + 0.3 * rng.random()), out=out)
    return (out * _haze_field(sh, sw, lay, int(lay.get("seed", 3)) + 2)).astype(np.float32)


def neon_glow(lin: np.ndarray, lay: dict) -> np.ndarray:
    """Resplandor (lineal, a ≤ SOFT_SIDE) de las luces saturadas y brillantes que ya hay en la foto."""
    small = _down(lin, SOFT_SIDE)
    mx, mn = small.max(-1), small.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    src = np.clip((sat - 0.35) / 0.4, 0, 1) * np.clip((mx - 0.25) / 0.45, 0, 1)
    src = (small * src[..., None]).astype(np.float32)
    side = max(small.shape[:2])
    r = side * (0.004 + 0.0006 * float(lay.get("size", 45)))
    glow = sum(_blur(src, r * s) * g for s, g in ((1, 0.55), (3, 0.3), (8, 0.25)))
    wash = _blur(src, side * 0.08) * (float(lay.get("density", 40)) / 100) * 1.5
    return (glow * 1.4 + wash).astype(np.float32)


def haze(lin: np.ndarray, lay: dict, key: str = "", subj: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Niebla: (opacidad 0..1, color lineal) a ≤ SOFT_SIDE. Más densa lejos del sujeto y hacia `y`, y teñida por
    las luces de la escena (el humo es lo que hace visible la luz)."""
    import bokeh as BK
    small = _down(lin, SOFT_SIDE)
    sh, sw = small.shape[:2]
    side = max(sh, sw)
    n = _fbm(sh, sw, side * (0.1 + 0.006 * float(lay.get("size", 50))), int(lay.get("seed", 3)) + 4)
    d = float(lay.get("density", 50)) / 100
    tex = np.clip((1 - d) * 0.6 + d * 1.5 * n, 0, 1)
    yy = np.linspace(0, 1, sh, dtype=np.float32)[:, None]
    vert = np.clip(1 - np.abs(yy - float(lay.get("y", 0.8))) * 1.3, 0.25, 1)
    try:
        a = BK.subject_lowres(_srgb(small), "auto", key) if subj is None else _down(subj, SOFT_SIDE)
        depth = _up(BK.depth_map(a.astype(np.float32)), (sh, sw))
    except Exception:   # sin sujeto que medir: el humo igual en todas partes
        depth = np.ones((sh, sw), np.float32)
    op = np.clip(tex * vert * (0.35 + 0.65 * depth), 0, 1).astype(np.float32)
    lights = np.clip(small - 0.35, 0, None)
    scatter = _blur(lights, side * 0.05) * 2.5
    col = _hex_lin(lay.get("color", "#b9a8ff")) * 0.18 + scatter
    return op, col.astype(np.float32)


def atmosphere(img: np.ndarray, lay: dict, key: str = "") -> np.ndarray:
    """Capa «atmosphere» de Edits: sRGB 0..1 → sRGB 0..1. La protección se aplica a los campos de luz (un canal)
    antes de sumarlos: lo protegido queda como estaba sin una mezcla de tres canales a resolución completa."""
    k = float(lay.get("amount", 60)) / 100
    if k <= 0:
        return img
    kind = lay.get("atmo", "laser")
    if kind not in ATMOS:
        return img
    shape = img.shape
    subj = subject(img, key) if (kind == "haze" or float(lay.get("protect", 0)) > 0) else None
    free = 1 - protection(img, lay, key, subj)                # 1 = la atmósfera llega
    lin = _lin(img)
    if kind == "laser":
        beams, core = laser_light(shape, lay)
        col = _hex_lin(lay.get("color", "#39ff6e")) * (1.6 * k)
        b = _up(beams, shape) * free
        c = _up(core, shape) * free * (0.35 * k)
        for ch in range(3):
            lin[..., ch] += b * col[ch] + c
    elif kind == "spot":
        col = _hex_lin(lay.get("color", "#fff4e0")) * (1.3 * k)
        f = _up(spot_light(shape, lay), shape) * free
        for ch in range(3):
            lin[..., ch] += f * col[ch]
    elif kind == "neon":
        g = _up(neon_glow(lin, lay), shape)
        lin += g * (free * k)[..., None]
    else:                                                     # niebla y humo
        op, col = haze(lin, lay, key, subj)
        op = _up(op, shape) * free * (k * 0.85)
        col = _up(col, shape)
        lin += (col - lin) * op[..., None]
    return _srgb(lin)


# ------------------------------------------------------------------ movimiento

def _line_kernel(length, ang, one_sided=False):
    import bokeh as BK
    return BK._line_kernel(length, ang, one_sided)


def zoom_blur(lin: np.ndarray, amount: float, cx: float, cy: float, steps: int = 14) -> np.ndarray:
    """Explosión de zoom: media de copias ampliadas hacia el centro (cx, cy en 0..1)."""
    h, w = lin.shape[:2]
    z = 0.35 * amount / 100
    acc = np.zeros_like(lin)
    px, py = cx * w, cy * h
    for i in range(steps):
        s = 1 + z * i / max(steps - 1, 1)
        M = np.float32([[s, 0, px * (1 - s)], [0, s, py * (1 - s)]])
        acc += cv2.warpAffine(lin, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return acc / steps


def _streak(lin, ang, length, one_sided=True):
    return cv2.filter2D(lin, -1, _line_kernel(max(1.0, length), ang, one_sided), borderType=cv2.BORDER_CONSTANT)


def ghosts(img: np.ndarray, alpha: np.ndarray, amount: float, angle: float, count: int) -> np.ndarray:
    """Copias del sujeto detrás de él, hacia atrás en la dirección `angle`, cada vez más tenues."""
    h, w = img.shape[:2]
    step = max(h, w) * 0.07 * amount / 100
    ux, uy = -math.cos(math.radians(angle)), math.sin(math.radians(angle))   # hacia atrás
    out = img.copy()
    for i in range(int(count), 0, -1):
        M = np.float32([[1, 0, ux * step * i], [0, 1, uy * step * i]])
        sub = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        a = cv2.warpAffine(alpha, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        o = (0.55 * (1 - (i - 1) / max(count, 1)))
        a = (a * o)[..., None]
        out = out * (1 - a) + sub * a
    a = alpha[..., None]
    return (out * (1 - a) + img * a).astype(np.float32)


def load_frame(path: str, shape) -> np.ndarray:
    """Una foto de la ráfaga en sRGB 0..1 al tamaño de la capa (revelada como en Edits si es RAW)."""
    import engine as E
    import edits_engine as EE
    h, w = shape[:2]
    if E.is_raw(path):
        import studio_engine as SE
        rgb = SE.render(E.load_linear(path, half=True), SE.new_settings())
    else:
        rgb = EE.load_original(path, max(h, w))
    return cv2.resize(np.clip(rgb, 0, 1).astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)


def burst(img: np.ndarray, paths: list, blend: str = "mean", key: str = "") -> tuple[np.ndarray, int]:
    """Funde las otras fotos de la ráfaga alineadas con esta: (resultado sRGB, cuántas se alinearon)."""
    import os
    import stack as ST
    ok_paths = [p for p in (paths or []) if p and os.path.isfile(p)]
    if not ok_paths:
        return img, 0

    def run():
        ref = _lin(img)
        frames, used = [ref], 0
        for p in ok_paths:
            try:
                f = _lin(load_frame(p, img.shape))
            except (OSError, ValueError):
                continue
            al, _M, good = ST.align(f, ref)
            if good:
                frames.append(al)
                used += 1
        return frames, used
    frames, used = _cached((key, "burst", tuple(ok_paths), img.shape), run)
    if blend == "lighten":
        out = np.max(np.stack(frames), 0)
    else:
        out = np.mean(np.stack(frames), 0)
    return _srgb(out), used


def motion(img: np.ndarray, lay: dict, key: str = "") -> np.ndarray:
    """Capa «motion» de Edits: sRGB 0..1 → sRGB 0..1. Lo protegido (sujeto y caras) queda nítido."""
    amount = float(lay.get("amount", 50))
    if amount <= 0:
        return img
    kind = lay.get("motion", "zoom")
    h, w = img.shape[:2]
    p = protection(img, lay, key)
    if kind == "ghosts":
        a = np.clip(subject(img, key), 0, 1)
        out = ghosts(img, a, amount, float(lay.get("angle", 0)), max(1, int(lay.get("count", 3))))
        f = faces_mask(img, key)[..., None] if lay.get("faces", True) else 0
        return (img * f + out * (1 - f)).astype(np.float32)
    if kind == "burst":
        out, _n = burst(img, lay.get("paths") or [], lay.get("burst_blend", "mean"), key)
        k = amount / 100
        res = img * (1 - k) + out * k
        pp = p[..., None]
        return (img * pp + res * (1 - pp)).astype(np.float32)
    lin = _lin(img)
    small = _down(lin, WORK_SIDE)
    side = max(small.shape[:2])
    ang = float(lay.get("angle", 0))
    if kind == "zoom":
        eff = zoom_blur(small, amount, float(lay.get("x", 0.5)), float(lay.get("y", 0.5)))
        res = _up(eff, img.shape)
    elif kind == "drag":
        L = side * 0.12 * amount / 100
        smear = _streak(small, ang, L, one_sided=False)
        bright = small * np.clip((small.max(-1) - 0.45) / 0.4, 0, 1)[..., None]
        lights = np.clip(_streak(bright, ang, L * 1.5) * 2.2, 0, None)
        res = _up(smear, img.shape) * 0.8 + lin * 0.2
        res = res + _up(lights, img.shape) * (amount / 100)       # las luces cruzan también al sujeto
        out = _srgb(res)
        pp = p[..., None]
        sharp = _srgb(lin + _up(lights, img.shape) * (amount / 100) * 0.5)
        return (sharp * pp + out * (1 - pp)).astype(np.float32)
    elif kind == "trails":
        thr = 0.15 + 0.8 * float(lay.get("threshold", 70)) / 100
        m = np.clip((small.max(-1) - thr) / max(1 - thr, 1e-3), 0, 1)       # por la luz, no canal a canal: el
        src = small * m[..., None]                                          # color de la luz se conserva
        L = side * 0.25 * amount / 100
        tr = _streak(src, ang + 180, L) * (2 + 4 * amount / 100)
        res = lin + _up(tr, img.shape) * (1 - 0.7 * p)[..., None]
        return _srgb(res)
    else:
        return img
    out = _srgb(res)
    pp = p[..., None]
    return (img * pp + out * (1 - pp)).astype(np.float32)
