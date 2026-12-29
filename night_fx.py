"""Grano y efectos de película y óptica (sin Qt). Fase N2 de NIGHTLIFE STUDIO (docs/nightlife_studio_arquitectura.md),
pero **común**: es el único grano de PhootFlow (Studio, Edits y el B/N de Events lo usan) y lo demás son etapas del
revelado de Studio (`studio_engine.render`), no un revelado aparte.

Grano: un generador de ruido (`pixel_noise` a resolución completa o `cell_noise` con granos de tamaño relativo a la
foto), una respuesta por luminancia (`response`) y una suma (`add`). Los tres granos que había se expresan con ellos
y dan exactamente lo mismo (`studio_classic`, `bw_classic`, `cell_grain`); el modelo nuevo es `organic`: dos
octavas (grano fino + racimos), luminancia y color por separado, respuesta en sombras, medios y luces, y máscara.

Película y óptica (`film_stage`, sobre sRGB 0..1): aberración cromática lateral, halation (resplandor rojizo de las
luces fuertes, la luz que rebota en la base de la película), bloom (resplandor del color de la propia luz) y
película caducada (negros velados, dominante, menos saturación y velo desigual). Los resplandores se calculan a
≤ `GLOW_SIDE` px y se amplían: son de baja frecuencia y así cuestan lo mismo en una foto de 26 MP.

Filosofía de la noche: nada de esto «arregla» la foto; son decisiones creativas que el usuario pide."""
from __future__ import annotations

import math

import cv2
import numpy as np

GLOW_SIDE = 1024          # lado largo al que se calculan halation y bloom
REF_SIDE = 3000.0         # el tamaño del grano se mide en píxeles de una foto de 3000 px de lado largo

# ajustes de Studio que mueve este módulo (los usa studio_engine: DEFAULTS, paneles, caché de la IA)
GRAIN_MODELS = {"classic": "Clásico", "organic": "Orgánico (película)"}
GRAIN_CTRLS = [("grain_size", "Tamaño", 0.5, 4.0, 0.1, 1.0), ("grain_rough", "Rugosidad", 0, 100, 1, 50),
               ("grain_clump", "Racimos", 0, 100, 1, 30), ("grain_color", "Grano de color", 0, 100, 1, 0),
               ("grain_shadows", "En sombras", 0, 150, 1, 70), ("grain_mids", "En medios", 0, 150, 1, 100),
               ("grain_highlights", "En luces", 0, 150, 1, 35)]
FILM_CTRLS = [("halation", "Halation", 0, 100, 1, 0), ("halation_radius", "Radio del halation", 5, 100, 1, 30),
              ("bloom", "Bloom", 0, 100, 1, 0), ("bloom_radius", "Radio del bloom", 5, 100, 1, 45),
              ("glow_threshold", "Desde qué luz", 50, 98, 1, 78),
              ("chroma_ab", "Aberración cromática", 0, 100, 1, 0), ("film_age", "Película caducada", 0, 100, 1, 0)]
DEFAULTS = {"grain_model": "classic", "grain_mask": -1}
DEFAULTS.update({c[0]: c[5] for c in GRAIN_CTRLS + FILM_CTRLS})
FILM_KEYS = ("halation", "bloom", "chroma_ab", "film_age")      # si todos son 0, film_stage no hace nada

HALATION_TINT = np.array([1.0, 0.32, 0.10], np.float32)         # rojo anaranjado de la capa antihalo que falta


# ---------------------------------------------------------------------------------------------------- utilidades

def luma(img: np.ndarray) -> np.ndarray:
    """Luminancia Rec. 709 de un RGB (o la propia imagen si es de un canal)."""
    if img.ndim == 2:
        return img
    return 0.2126 * img[..., 0] + 0.7152 * img[..., 1] + 0.0722 * img[..., 2]


def _lin(x):
    return np.where(x <= 0.04045, x / 12.92, ((np.maximum(x, 0) + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(np.float32)


def _down(img: np.ndarray, side: int) -> tuple[np.ndarray, float]:
    h, w = img.shape[:2]
    f = min(1.0, side / max(h, w))
    if f >= 1.0:
        return img, 1.0
    return cv2.resize(img, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA), f


def _up(img: np.ndarray, shape) -> np.ndarray:
    h, w = shape[:2]
    if img.shape[:2] == (h, w):
        return img
    return cv2.resize(img, (w, h), interpolation=cv2.INTER_CUBIC)


def low_noise(h: int, w: int, cells: int, seed: int) -> np.ndarray:
    """Campo suave 0..1 con unas `cells` manchas en el lado largo (velos, fugas de luz)."""
    side = max(h, w)
    gh, gw = max(2, round(cells * h / side) + 2), max(2, round(cells * w / side) + 2)
    n = np.random.default_rng(seed).random((gh, gw), dtype=np.float32)
    return np.clip(cv2.resize(n, (w, h), interpolation=cv2.INTER_CUBIC), 0, 1)


# ---------------------------------------------------------------------------------------------------- grano

def pixel_noise(h: int, w: int, seed: int, sigma: float) -> np.ndarray:
    """Ruido gaussiano a resolución completa, suavizado con `sigma` px y de desviación 1."""
    g = np.random.default_rng(seed).standard_normal((h, w)).astype(np.float32)
    g = cv2.GaussianBlur(g, (0, 0), sigma)
    g /= g.std() + 1e-6
    return g


def cell_noise(h: int, w: int, seed: int, size: float = 1.0, rough: float = 50.0, channels: int = 1) -> np.ndarray:
    """Ruido con granos de `size` (1 = un píxel en una foto de 3000 px): se genera a la resolución del grano y se
    amplía, así tiene el mismo aspecto a cualquier tamaño. Menos `rough` = grano más redondo. (H, W, canales)."""
    cell = max(0.4, float(size)) * max(h, w) / REF_SIDE
    gh, gw = max(2, int(round(h / cell))), max(2, int(round(w / cell)))
    rng = np.random.default_rng(int(seed))
    n = rng.standard_normal((gh, gw, channels), dtype=np.float32)
    soft = 0.6 + (1 - float(rough) / 100.0) * 1.2
    n = cv2.GaussianBlur(n, (0, 0), soft).reshape(gh, gw, channels)
    n /= n.std() + 1e-6
    return cv2.resize(n, (w, h), interpolation=cv2.INTER_CUBIC if cell > 1 else cv2.INTER_AREA).reshape(h, w, channels)


def response(y: np.ndarray, shadows: float, mids: float, highlights: float) -> np.ndarray:
    """Cuánto grano hay según la luminancia: parábola que pasa por (0, sombras), (0,5, medios) y (1, luces)."""
    a, b, c = float(shadows), float(mids), float(highlights)
    w = a * (1 - y) * (1 - 2 * y) + 4 * b * y * (1 - y) + c * y * (2 * y - 1)
    return np.maximum(w, 0).astype(np.float32)


def add(img: np.ndarray, g: np.ndarray, weight, k: float, clip: bool = True) -> np.ndarray:
    """img + k · g · peso (el grano y el peso pueden ser de un canal sobre un RGB)."""
    gw = g * weight
    if img.ndim == 3 and gw.ndim == 2:
        gw = gw[..., None]
    out = img + gw * k
    return np.clip(out, 0, 1) if clip else out


def _zoned(fn, shape, zone):
    """El ruido `fn(alto, ancho)` de la foto entera o, si `shape` es solo un trozo (`zone` = x, y, ancho y alto de la
    foto), ese trozo del mismo ruido: al ampliar se ve el grano que saldrá al exportar."""
    h, w = shape[:2]
    if zone is None:
        return fn(h, w)
    x, y, fw, fh = zone
    return fn(fh, fw)[y:y + h, x:x + w]


def studio_classic(y: np.ndarray, amount: float, seed: int = 0, zone=None) -> np.ndarray:
    """El grano de siempre de Studio (ajuste `grain` 0..100 con `grain_model` «classic»)."""
    g = _zoned(lambda h, w: pixel_noise(h, w, seed, 0.7 * max(h, w) / 2048 + 0.3), y.shape, zone)
    lum = luma(y)
    # mismas operaciones y en el mismo orden que antes: el resultado es idéntico bit a bit
    return np.clip(y + (g * 0.04 * amount / 100.0 * (1 - np.abs(lum - 0.5) * 1.2))[..., None], 0, 1)


def bw_classic(y: np.ndarray, amount: float, size: float, mid: np.ndarray, seed: int = 0) -> np.ndarray:
    """El grano del B/N de Events (`engine.bw_editorial`): `y` de un canal sin recortar, `mid` = cercanía a 0,5."""
    h, w = y.shape[:2]
    g = pixel_noise(h, w, seed, (0.6 + 0.0002 * max(h, w)) * size)
    return y + g * amount * (0.35 + np.clip(mid, 0, 1))


def cell_grain(img: np.ndarray, amount: float, size: float, rough: float, color: float, seed: int) -> np.ndarray:
    """El «Granulado» de Edits: granos de tamaño relativo a la foto, color opcional, más en los medios."""
    if amount <= 0:
        return img
    H, W = img.shape[:2]
    nc = 3 if color > 0 else 1
    g = cell_noise(H, W, seed, size, rough, nc)
    if nc == 3:
        mono = g.mean(-1, keepdims=True)
        g = mono + (g - mono) * (float(color) / 100.0)
    y = (0.3 * img[..., 0] + 0.59 * img[..., 1] + 0.11 * img[..., 2])[..., None]   # la luminancia de Edits
    w = 0.25 + 3.0 * y * (1 - y)
    return np.clip(img + float(amount) / 100.0 * 0.11 * g * w, 0, 1).astype(np.float32)


def organic(img: np.ndarray, amount: float, size: float = 1.0, rough: float = 50.0, clump: float = 30.0,
            color: float = 0.0, shadows: float = 70.0, mids: float = 100.0, highlights: float = 35.0,
            seed: int = 0, mask: np.ndarray | None = None, zone=None) -> np.ndarray:
    """Grano de película: grano fino + racimos (granos de plata que se agrupan, `clump`), de luminancia y, aparte,
    de color (`color`: las tres capas de la película no coinciden), con su respuesta en sombras/medios/luces
    (0..150, 100 = como en los medios) y limitado a una máscara 0..1 si se da. `amount` 0..100. RGB 0..1."""
    if amount <= 0:
        return img
    fine = _zoned(lambda h, w: cell_noise(h, w, seed, size, rough, 1), img.shape, zone)[..., 0]
    g = fine
    if clump > 0:
        big = _zoned(lambda h, w: cell_noise(h, w, seed + 1, size * 2.6, max(0.0, rough - 30), 1), img.shape, zone)[..., 0]
        t = float(clump) / 100.0
        g = (fine * (1 - 0.5 * t) + big * t) / math.sqrt((1 - 0.5 * t) ** 2 + t * t)   # sigue con desviación 1
    weight = response(luma(img), shadows / 100.0, mids / 100.0, highlights / 100.0)
    if mask is not None:
        weight = weight * np.clip(mask, 0, 1).astype(np.float32)
    k = float(amount) / 100.0 * 0.09
    out = add(img, g, weight, k, clip=False)
    if color > 0 and img.ndim == 3:
        c = _zoned(lambda h, w: cell_noise(h, w, seed + 2, size * 1.6, rough, 3), img.shape, zone)
        c = c - c.mean(-1, keepdims=True)                   # solo color: la luminancia ya la da `g`
        out = out + c * (weight * k * float(color) / 100.0 * 0.8)[..., None]
    return np.clip(out, 0, 1).astype(np.float32)


# ---------------------------------------------------------------------------------------------------- óptica y película

def chroma_aberration(img: np.ndarray, amount: float) -> np.ndarray:
    """Aberración cromática lateral: el rojo se escala hacia fuera y el azul hacia dentro desde el centro (franjas
    de color hacia los bordes, nada en el centro). `amount` 0..100 → hasta un 0,35 % del tamaño."""
    if amount <= 0 or img.ndim != 3:
        return img
    h, w = img.shape[:2]
    d = float(amount) / 100.0 * 0.0035
    out = img.copy()
    for ch, f in ((0, 1 + d), (2, 1 - d)):
        m = np.float32([[f, 0, (1 - f) * (w - 1) / 2], [0, f, (1 - f) * (h - 1) / 2]])
        out[..., ch] = cv2.warpAffine(np.ascontiguousarray(img[..., ch]), m, (w, h), flags=cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_REFLECT)
    return out


def highlight_mask(lin: np.ndarray, threshold: float) -> np.ndarray:
    """0..1: cuánto pasa una zona de la luz `threshold` (sRGB 0..1), con transición suave. Se mide con el canal más
    alto, no con la luminancia: un neón magenta o un láser azul son luces fuertes aunque su luminancia sea baja."""
    t = float(_lin(np.float32(threshold)))
    y = lin.max(-1) if lin.ndim == 3 else lin
    return np.clip((y - t) / max(1e-4, 1 - t), 0, 1) ** 1.5


def _glow(src: np.ndarray, radius: float) -> np.ndarray:
    """Resplandor de baja frecuencia: dos escalas sumadas a `radius` (en ‰ del lado largo × 1,5)."""
    small, _ = _down(src, GLOW_SIDE)
    side = max(small.shape[:2])
    s1 = max(0.8, side * float(radius) / 1000.0 * 1.5)
    g = cv2.GaussianBlur(small, (0, 0), s1 * 0.45) * 0.55 + cv2.GaussianBlur(small, (0, 0), s1) * 0.45
    return _up(g, src.shape)


def halation(img: np.ndarray, amount: float, radius: float = 30.0, threshold: float = 0.78) -> np.ndarray:
    """Halo rojo anaranjado alrededor de las luces fuertes (focos, flashes, pantallas): la luz atraviesa la
    película, rebota en la base y vuelve a exponer la capa roja. Más fuera de la luz que encima de ella."""
    if amount <= 0 or img.ndim != 3:
        return img
    lin = _lin(img)
    hl = highlight_mask(lin, threshold)
    glow = _glow(hl * (0.6 + 0.4 * luma(lin)), radius)
    ring = glow * (1 - 0.7 * hl)                                     # el núcleo de la luz ya está quemado
    out = lin + (ring * (float(amount) / 100.0 * 1.6))[..., None] * HALATION_TINT
    return _srgb(out)


def bloom(img: np.ndarray, amount: float, radius: float = 45.0, threshold: float = 0.78) -> np.ndarray:
    """Resplandor del color de la propia luz (difusión de la lente o un filtro de niebla), en trama.
    Las luces de neón quedan rodeadas de su color."""
    if amount <= 0 or img.ndim != 3:
        return img
    lin = _lin(img)
    hl = highlight_mask(lin, threshold)
    return _screen(lin, _veil(lin * hl[..., None], amount, radius))


def _veil(light: np.ndarray, amount: float, radius: float) -> np.ndarray:
    return _glow(light, radius) * (float(amount) / 100.0 * 1.8)


def _screen(lin: np.ndarray, glow: np.ndarray) -> np.ndarray:
    return _srgb(1 - (1 - np.clip(lin, 0, 1)) * (1 - np.clip(glow, 0, 1)))


def bloom_of(img: np.ndarray, light: np.ndarray, amount: float, radius: float = 45.0) -> np.ndarray:
    """El mismo resplandor cuando se sabe qué luces hay (RENDER): `light` = lo que pasa del blanco, lineal y sin recortar. Un fondo
    blanco no cuenta. Con canal alfa (de 0 a 1, sin multiplicar), el halo también se ve sobre lo transparente."""
    if amount <= 0:
        return img
    glow = _veil(light, amount, radius)
    if img.shape[2] == 3:
        return _screen(_lin(img), glow)
    a, g = img[..., 3:], np.clip(glow, 0, 1)
    out = _srgb(1 - (1 - _lin(img[..., :3]) * a) * (1 - g))                    # sobre negro
    alpha = np.maximum(1 - (1 - a) * (1 - _srgb(g.max(-1, keepdims=True))), out.max(-1, keepdims=True))
    back = np.where(a >= 1, 1, alpha)
    return np.concatenate([np.clip(out / np.maximum(back, 1e-4), 0, 1), np.where(a >= 1, a, alpha)], -1).astype(np.float32)


def film_age(img: np.ndarray, amount: float, seed: int = 0) -> np.ndarray:
    """Película caducada: negros velados, blancos apagados, dominante (sombras frías y verdosas, luces magenta
    cálidas), menos saturación y un velo cálido desigual. `amount` 0..100; el velo depende de `seed` (la foto)."""
    if amount <= 0 or img.ndim != 3:
        return img
    a = float(amount) / 100.0
    h, w = img.shape[:2]
    y = luma(img)[..., None]
    out = y + (img - y) * (1 - 0.35 * a)                                  # se pierde saturación
    sh, hi = (1 - y) ** 2, y ** 2
    out = out + sh * np.array([-0.035, 0.02, 0.03], np.float32) * a + hi * np.array([0.04, -0.015, -0.03],
                                                                                       np.float32) * a
    out = 0.07 * a + out * (1 - 0.07 * a - 0.05 * a)                       # negros velados, blancos apagados
    fog = low_noise(h, w, 3, seed + 101) ** 2
    out = out + (fog * 0.09 * a)[..., None] * np.array([1.0, 0.55, 0.25], np.float32)
    return np.clip(out, 0, 1).astype(np.float32)


# ---------------------------------------------------------------------------------------------------- en Studio

def is_active(s: dict) -> bool:
    return any(float(s.get(k) or 0) > 0 for k in FILM_KEYS)


def film_stage(y: np.ndarray, s: dict, seed: int = 0) -> np.ndarray:
    """Óptica y película del revelado de Studio, antes del LUT y del B/N: aberración, halation, bloom y película
    caducada. Con todos a 0 devuelve la misma imagen."""
    if not is_active(s):
        return y
    thr = float(s.get("glow_threshold", DEFAULTS["glow_threshold"])) / 100.0
    y = chroma_aberration(y, float(s.get("chroma_ab") or 0))
    y = halation(y, float(s.get("halation") or 0), float(s.get("halation_radius", 30)), thr)
    y = bloom(y, float(s.get("bloom") or 0), float(s.get("bloom_radius", 45)), thr)
    y = film_age(y, float(s.get("film_age") or 0), seed)
    return np.clip(y, 0, 1).astype(np.float32)


def grain_stage(y: np.ndarray, s: dict, seed: int = 0, mask: np.ndarray | None = None, zone=None) -> np.ndarray:
    """El grano del revelado de Studio: «clásico» (el de siempre, idéntico) u «orgánico» con sus ajustes."""
    amt = float(s.get("grain") or 0)
    if amt <= 0:
        return y
    if (s.get("grain_model") or "classic") != "organic":
        out = studio_classic(y, amt, seed, zone)
        return out if mask is None else y + (out - y) * mask[..., None]
    g = {k: float(s.get(k, DEFAULTS[k])) for k, *_ in GRAIN_CTRLS}
    return organic(y, amt, g["grain_size"], g["grain_rough"], g["grain_clump"], g["grain_color"],
                   g["grain_shadows"], g["grain_mids"], g["grain_highlights"], seed, mask, zone)


# ---------------------------------------------------------------------------------------------------- flash (N3)
# Siempre es una SIMULACIÓN: se relumbra la foto con una luz cercana a la cámara a partir de la máscara del sujeto
# (bokeh.subject_lowres: persona con IA o, si no hay, lo que destaca) y de su profundidad aproximada
# (bokeh.depth_map). Va sobre el RGB lineal, antes del tono: los excesos (sobreflash) los quema la curva como en una
# foto real. El sujeto recibe la luz del flash (con su sombreado aplanado, como de frente); el fondo cae con la
# distancia; según el modo hay sombra arrojada detrás del sujeto, cono (viñeta del flash) y color.

FLASH_MODES = {"none": "Sin flash", "direct": "Directo en cámara", "front": "Frontal suave", "side": "Lateral",
               "bounce": "Rebotado", "overflash": "Sobreflash", "compact": "Compacta", "snapshot": "Snapshot"}
# amb: cuánto baja la luz ambiente · gain: luz del flash en el sujeto · fall: exponente de caída con la distancia
# flat: aplanado del sombreado · shadow / soft / off: sombra arrojada (fuerza, desenfoque, desplazamiento)
# side: luz lateral · top: rebote desde arriba · cone: viñeta del flash · tint: color propio del modo
_FLASH = {
    "direct": dict(amb=0.55, gain=1.5, fall=1.6, flat=0.55, shadow=0.75, soft=0.012, off=0.05, side=0.0, top=0.0,
                   cone=0.25, tint=(1.0, 1.0, 1.02)),
    "front": dict(amb=0.35, gain=1.1, fall=1.0, flat=0.45, shadow=0.35, soft=0.05, off=0.04, side=0.0, top=0.0,
                  cone=0.12, tint=(1.0, 1.0, 1.0)),
    "side": dict(amb=0.45, gain=1.4, fall=1.3, flat=0.2, shadow=0.6, soft=0.025, off=0.12, side=0.8, top=0.0,
                 cone=0.1, tint=(1.0, 1.0, 1.0)),
    "bounce": dict(amb=0.2, gain=0.9, fall=0.45, flat=0.3, shadow=0.0, soft=0.0, off=0.0, side=0.0, top=0.45,
                   cone=0.0, tint=(1.02, 1.0, 0.97)),
    "overflash": dict(amb=0.65, gain=3.4, fall=1.8, flat=0.7, shadow=0.8, soft=0.01, off=0.05, side=0.0, top=0.0,
                      cone=0.3, tint=(1.0, 1.0, 1.03)),
    "compact": dict(amb=0.7, gain=1.7, fall=2.2, flat=0.6, shadow=0.85, soft=0.008, off=0.035, side=0.0, top=0.0,
                    cone=0.5, tint=(0.96, 1.0, 1.07)),
    "snapshot": dict(amb=0.6, gain=1.6, fall=1.9, flat=0.6, shadow=0.7, soft=0.012, off=0.04, side=0.0, top=0.0,
                     cone=0.45, tint=(1.04, 0.95, 1.06)),
}
FLASH_CTRLS = [("flash", "Flash", 0, 100, 1, 0), ("flash_falloff", "Caída del fondo", 0, 100, 1, 50),
               ("flash_shadow", "Sombra detrás", 0, 100, 1, 50), ("flash_angle", "Dirección (°)", -180, 180, 1, 35),
               ("flash_temp", "Color del flash", -100, 100, 1, 0), ("hl_recover", "Recuperar luces del sujeto",
                                                                      0, 100, 1, 0)]
DEFAULTS.update({"flash_mode": "none"})
DEFAULTS.update({c[0]: c[5] for c in FLASH_CTRLS})
FLASH_KEYS = ("flash_mode", "flash", "flash_falloff", "flash_shadow", "flash_angle", "flash_temp", "hl_recover")
MASK_SIDE = 768           # el relumbrado (luz, sombra) se calcula a este lado largo y se amplía: es suave


def _detect_view(lin: np.ndarray) -> np.ndarray:
    """sRGB de la foto con la exposición subida si es muy oscura: la noche sin revelar engaña al detector."""
    small, _ = _down(lin, 1024)
    med = float(np.median(luma(small)))
    return _srgb(np.clip(small * min(8.0, 0.18 / max(med, 1e-4)), 0, 1))


def subject_alpha(lin: np.ndarray, key: str = "", alpha: np.ndarray | None = None) -> np.ndarray:
    """Alfa del sujeto 0..1 a ≤ 1024 px (la de bokeh: persona con IA, si no lo que destaca; o la dada)."""
    import bokeh as BK
    view = _detect_view(lin)
    if alpha is not None:
        return cv2.resize(np.asarray(alpha, np.float32), view.shape[1::-1], interpolation=cv2.INTER_AREA)
    try:
        return BK.subject_lowres(view, "auto", key)
    except Exception:          # sin detector: centro de la imagen, ancho (mejor algo razonable que nada)
        h, w = view.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        return np.clip(1.3 - np.hypot((xx - w / 2) / (0.22 * w), (yy - h * 0.55) / (0.4 * h)), 0, 1)


def flash_light(a: np.ndarray, mode: str, falloff: float = 50, shadow: float = 50, angle: float = 35) -> tuple:
    """(luz del flash 0..1, sombra arrojada 0..1) a la resolución de `a`. La luz vale 1 en el plano del sujeto."""
    import bokeh as BK
    p = _FLASH[mode]
    h, w = a.shape
    d = BK.depth_map(a)                                    # 0,25 junto al sujeto … 1 lejos
    light = (0.25 / np.maximum(d, 0.25)) ** (p["fall"] * float(falloff) / 50.0)
    light = np.maximum(light, a)                            # el sujeto entero en su plano
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    side = max(h, w)
    sub = a > 0.5
    if sub.any():
        ys, xs = np.nonzero(sub)
        cy, cx, size = float(ys.mean()), float(xs.mean()), max(8.0, math.sqrt(float(sub.sum())))
    else:
        cy, cx, size = h / 2, w / 2, 0.3 * side
    th = math.radians(float(angle))
    if p["side"]:                                          # luz de un lado: degradado a través del sujeto
        u = ((xx - cx) * math.cos(th) + (yy - cy) * math.sin(th)) / size
        light = light * ((1 - p["side"]) + p["side"] * np.clip(0.55 + 0.8 * u, 0.12, 1.0))
    if p["top"]:                                           # rebote del techo: más luz arriba
        light = light * ((1 - p["top"]) + p["top"] * np.clip(1.1 - yy / h, 0.2, 1.0))
    if p["cone"]:
        r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)) / math.sqrt(2)
        light = light * (1 - p["cone"] * np.clip((r - 0.3) / 0.7, 0, 1) ** 1.5)
    sh = np.zeros((h, w), np.float32)
    if p["shadow"] and shadow > 0 and sub.any():           # sombra en la pared: el sujeto desplazado al lado contrario
        dx, dy = -math.cos(th) * p["off"] * side, -math.sin(th) * p["off"] * side
        if mode != "side":                                  # con flash en cámara la sombra cae detrás y abajo
            dx, dy = dx * 0.6, abs(dy) * 0.6 + p["off"] * side * 0.4
        m = np.float32([[1, 0, dx], [0, 1, dy]])
        moved = cv2.warpAffine(a, m, (w, h), borderValue=0)
        moved = cv2.GaussianBlur(moved, (0, 0), max(0.6, p["soft"] * side))
        sh = np.clip(moved * (1 - a) * p["shadow"] * float(shadow) / 50.0, 0, 0.95)
    return light.astype(np.float32), sh.astype(np.float32)


def flash(lin: np.ndarray, mode: str, amount: float, falloff: float = 50, shadow: float = 50, angle: float = 35,
          temp: float = 0, key: str = "", alpha: np.ndarray | None = None) -> np.ndarray:
    """Flash simulado sobre RGB lineal (puede pasar de 1: lo quema el tono). `amount` 0..100."""
    if mode not in _FLASH or amount <= 0:
        return lin
    p = _FLASH[mode]
    k = float(amount) / 100.0
    h, w = lin.shape[:2]
    a = subject_alpha(lin, key, alpha)
    a_s, _ = _down(a, MASK_SIDE)
    light, sh = flash_light(a_s, mode, falloff, shadow, angle)
    # aplanado: la luz del flash ve el color de las cosas, no el sombreado de la luz ambiente
    small, _ = _down(lin, MASK_SIDE)
    loc = cv2.GaussianBlur(luma(small), (0, 0), 0.03 * max(small.shape[:2]))
    ref = float(np.average(loc, weights=a_s + 1e-3))
    flat = np.clip(ref / np.maximum(loc, 1e-4), 0.35, 3.0) ** p["flat"]
    flat = 1 + (flat - 1) * cv2.resize(a_s, flat.shape[::-1])   # solo en el sujeto: el fondo no se aclara
    light, sh, flat = (_up(cv2.resize(x, a_s.shape[1::-1]), (h, w)) for x in (light, sh, flat))
    t = float(temp) / 100.0
    tint = np.array(p["tint"], np.float32) * np.array([1 + 0.08 * t, 1.0, 1 - 0.1 * t], np.float32)
    keep = (1 - p["amb"] * k) * (1 - 0.85 * sh)
    keep = keep + (1 - keep) * np.clip((luma(lin) - 0.75) / 0.2, 0, 1)   # los focos siguen encendidos
    add_ = (p["gain"] * k * light * flat * (1 - sh))[..., None] * tint
    return (lin * keep[..., None] + lin * add_).astype(np.float32)


def recover_highlights(lin: np.ndarray, amount: float, key: str = "", alpha: np.ndarray | None = None,
                       subject_only: bool = True) -> np.ndarray:
    """Recupera las luces quemadas **del sujeto** (caras y brazos con flash) sin tocar las fuentes de luz: los
    focos, láseres y neones pequeños y muy brillantes se quedan como están. Hombro suave en el canal más alto que
    conserva el color. RGB lineal; `amount` 0..100."""
    if amount <= 0:
        return lin
    h, w = lin.shape[:2]
    small, _ = _down(lin, MASK_SIDE)
    mx = cv2.GaussianBlur(small.max(-1), (0, 0), 1.0)
    a = cv2.resize(subject_alpha(lin, key, alpha), mx.shape[::-1], interpolation=cv2.INTER_AREA)
    hot = ((mx > 0.9) & (a < 0.5)).astype(np.uint8)        # fuera del sujeto: lo del sujeto es lo que se recupera
    n, lab, stats, _ = cv2.connectedComponentsWithStats(hot, 8)
    src = np.zeros_like(mx)
    for i in range(1, n):                                   # manchas pequeñas y muy brillantes = fuentes de luz
        if stats[i, cv2.CC_STAT_AREA] < 0.004 * mx.size:
            src[lab == i] = 1
    src = cv2.GaussianBlur(cv2.dilate(src, np.ones((5, 5), np.uint8)), (0, 0), 2)
    sel = 1 - np.clip(src, 0, 1)
    if subject_only:
        sel = sel * np.clip(a * 1.3, 0, 1)
    sel = _up(sel.astype(np.float32), (h, w)) * float(amount) / 100.0
    m = lin.max(-1)
    t = 0.45
    over = np.maximum(m - t, 0)
    m2 = np.where(m > t, t + (1 - t) * (1 - np.exp(-over / (1 - t))) * 0.97, m)
    scale = np.where(m > 1e-6, m2 / np.maximum(m, 1e-6), 1.0)
    return (lin * (1 - sel + sel * scale)[..., None]).astype(np.float32)


def flash_active(s: dict) -> bool:
    return ((s.get("flash_mode") or "none") != "none" and float(s.get("flash") or 0) > 0) or \
        float(s.get("hl_recover") or 0) > 0


def flash_stage(lin: np.ndarray, s: dict, key: str = "", alpha: np.ndarray | None = None) -> np.ndarray:
    """Flash simulado y recuperación de luces del revelado de Studio, sobre el lineal y antes del tono."""
    if not flash_active(s):
        return lin
    mode = s.get("flash_mode") or "none"
    if mode != "none":
        lin = flash(lin, mode, float(s.get("flash") or 0), float(s.get("flash_falloff", 50)),
                    float(s.get("flash_shadow", 50)), float(s.get("flash_angle", 35)), float(s.get("flash_temp", 0)),
                    key, alpha)
    if float(s.get("hl_recover") or 0) > 0:
        lin = recover_highlights(lin, float(s["hl_recover"]), key, alpha)
    return lin


# ---------------------------------------------------------------------------------------------------- texturas (N3)
# Encima de todo (después del grano): lo que deja el soporte, no la luz. El ruido viene de fx_engine (fbm, trama).

TEXTURES = {"none": "Ninguna", "dust": "Polvo de escáner", "scratches": "Arañazos", "light_leak": "Fuga de luz",
            "film_burn": "Película quemada", "paper": "Papel de copia", "grunge": "Desgaste", "vhs": "Vídeo VHS",
            "photocopy": "Fotocopia de flyer"}
TEXTURE_CTRLS = [("film_texture_amount", "Intensidad de la textura", 0, 100, 1, 50)]
DEFAULTS.update({"film_texture": "none"})
DEFAULTS.update({c[0]: c[5] for c in TEXTURE_CTRLS})


def _specks(h, w, seed, count, r_min, r_max, dark_frac=0.5):
    """Motas de polvo: (máscara clara, máscara oscura) 0..1."""
    rng = np.random.default_rng(seed)
    side = max(h, w)
    light, dark = np.zeros((h, w), np.float32), np.zeros((h, w), np.float32)
    for _ in range(count):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        r = max(1, int(side * rng.uniform(r_min, r_max)))
        target = dark if rng.random() < dark_frac else light
        if rng.random() < 0.3:                              # pelusa: trazo curvo
            pts = np.cumsum(rng.normal(0, r * 1.5, (6, 2)), 0).astype(np.int32) + [x, y]
            cv2.polylines(target, [pts], False, float(rng.uniform(0.5, 1)), max(1, r // 3), cv2.LINE_AA)
        else:
            cv2.circle(target, (x, y), r, float(rng.uniform(0.4, 1)), -1, cv2.LINE_AA)
    return light, dark


def _field(fn, h: int, w: int, side_max: int = 1024) -> np.ndarray:
    """Un campo suave (velo, quemado, desgaste) calculado a ≤ `side_max` px y ampliado: el aspecto no cambia y en
    una foto de 26 MP cuesta lo mismo que en la vista."""
    f = min(1.0, side_max / max(h, w))
    sh, sw = max(2, round(h * f)), max(2, round(w * f))
    return _up(fn(sh, sw).astype(np.float32), (h, w))


def film_texture(img: np.ndarray, kind: str, amount: float = 50, seed: int = 0) -> np.ndarray:
    """Una de las 8 `TEXTURES` sobre sRGB 0..1. `amount` 0..100; el dibujo depende de `seed` (la foto)."""
    if kind not in TEXTURES or kind == "none" or amount <= 0 or img.ndim != 3:
        return img
    import fx_engine as FX
    k = float(amount) / 100.0
    h, w = img.shape[:2]
    side = max(h, w)
    out = img.copy()
    if kind == "dust":
        n = int(40 + 220 * k)
        li, da = _specks(h, w, seed + 11, n, 0.0006, 0.0025)
        out = out * (1 - 0.8 * da[..., None]) + 0.9 * li[..., None] * (1 - out)
    elif kind == "scratches":
        rng = np.random.default_rng(seed + 12)
        lines = np.zeros((h, w), np.float32)
        for _ in range(int(3 + 12 * k)):
            x = float(rng.uniform(0, w))
            drift = float(rng.normal(0, 0.01 * w))
            y0, y1 = int(rng.uniform(-0.2, 0.5) * h), int(rng.uniform(0.5, 1.2) * h)
            cv2.line(lines, (int(x), y0), (int(x + drift), y1), float(rng.uniform(0.4, 1)),
                     max(1, int(side * 0.0007)), cv2.LINE_AA)
        lines = cv2.GaussianBlur(lines, (0, 0), 0.6)
        out = out + (lines * 0.7 * k)[..., None] * (1 - out)
    elif kind == "light_leak":
        rng = np.random.default_rng(seed + 13)
        edge = int(rng.integers(0, 4))

        def leak(hh, ww):                                   # entero suave: se calcula pequeño
            yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
            t = [xx / ww, 1 - xx / ww, yy / hh, 1 - yy / hh][edge]
            return np.clip(1 - t * 2.2, 0, 1) ** 1.6 * (0.55 + 0.45 * FX.fbm(hh, ww, max(hh, ww) * 0.3, seed + 14, 3))
        f = _field(leak, h, w)
        col = np.array([1.0, 0.42, 0.12], np.float32) if rng.random() < 0.6 else np.array([1.0, 0.2, 0.35], np.float32)
        leak = (f * k * 0.9)[..., None] * col
        out = 1 - (1 - out) * (1 - leak)
    elif kind == "film_burn":
        e = _field(lambda hh, ww: cv2.GaussianBlur(1 - FX.edge_alpha(hh, ww, "burn", 25 + 45 * k, seed + 15),
                                                    (0, 0), max(hh, ww) * 0.004), h, w) * k   # 1 en el borde
        col = np.array([1.0, 0.28, 0.04], np.float32) * (1 - e[..., None]) + np.array([1.0, 0.86, 0.55],
                                                                                    np.float32) * e[..., None]
        out = 1 - (1 - out) * (1 - np.clip(e * 1.2, 0, 1)[..., None] * col)   # sobreexpuesto, no tostado
    elif kind == "paper":
        tex = _field(lambda hh, ww: FX.texture("paper", ww, hh, seed=seed + 16), h, w, 2048)
        out = out * (1 - 0.35 * k + 0.35 * k * tex / max(float(tex.mean()), 1e-3))
        out = out * (1 - 0.06 * k) + 0.04 * k                    # blancos de papel, no de pantalla
    elif kind == "grunge":
        g = _field(lambda hh, ww: FX.fbm(hh, ww, max(hh, ww) * 0.08, seed + 17, 5), h, w)
        out = out * (1 - 0.35 * k * np.clip(g - 0.45, 0, 1)[..., None] * 2)
        li, da = _specks(h, w, seed + 18, int(30 + 120 * k), 0.0005, 0.002, 0.8)
        out = out * (1 - 0.6 * da[..., None])
    elif kind == "vhs":
        yy = np.arange(h, dtype=np.float32)[:, None]
        period = max(2.0, side / 360.0)
        lines = 0.5 + 0.5 * np.cos(yy / period * 2 * math.pi)
        out = out * (1 - 0.18 * k * lines)[..., None]
        shift = max(1, int(round(side * 0.0025 * k)))
        out[..., 0] = np.roll(out[..., 0], shift, 1)
        out[..., 2] = np.roll(out[..., 2], -shift, 1)
        rng = np.random.default_rng(seed + 19)
        for _ in range(int(1 + 3 * k)):                     # bandas de seguimiento
            y0 = int(rng.integers(0, h))
            bh = max(1, int(h * rng.uniform(0.005, 0.02)))
            out[y0:y0 + bh] = np.roll(out[y0:y0 + bh], int(side * rng.uniform(0.005, 0.02)), 1)
        out = out * (1 - 0.1 * k) + 0.03 * k
    elif kind == "photocopy":
        g = luma(out)
        g = np.clip((g - 0.5) * (1 + 1.2 * k) + 0.5, 0, 1)
        dots = FX._halftone(g, side * 0.0035)
        mono = np.clip(dots * (0.92 + 0.08 * _field(lambda hh, ww: FX.fbm(hh, ww, max(hh, ww) * 0.05, seed + 20, 3),
                                                     h, w)), 0, 1)
        out = out * (1 - k) + (mono[..., None] * np.array([0.96, 0.95, 0.92], np.float32)) * k
    return np.clip(out, 0, 1).astype(np.float32)


def texture_stage(y: np.ndarray, s: dict, seed: int = 0) -> np.ndarray:
    kind = s.get("film_texture") or "none"
    if kind == "none":
        return y
    return film_texture(y, kind, float(s.get("film_texture_amount", 50)), seed)
