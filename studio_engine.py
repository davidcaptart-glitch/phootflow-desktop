"""Motor de revelado de PhootFlow Studio: ajustes no destructivos tipo Lightroom.

Cada foto tiene un diccionario de ajustes (`DEFAULTS` da la forma y los valores neutros). `render()` aplica
los ajustes a una imagen sRGB lineal (float32) y devuelve sRGB 0..1. Se usa igual para la vista previa
(proxy de ~2048 px, interactivo) y para exportar a resolución completa.

Los ajustes se guardan junto a la sesión en `<carpeta>/.phootflow/studio/<foto>.json` (los originales no se
tocan nunca).
"""
from __future__ import annotations

import copy
import json
import math
import os
import trash
import re
import threading
import zlib

import cv2
import numpy as np

import color_spaces as CS
import engine as E
import lens as LN
import wb_abs as WB
import luts as L
import night_fx as NF
import styles as S

# ------------------------------------------------------------------ controles

# (clave, etiqueta, mínimo, máximo, paso, neutro) agrupados por panel, en el orden de Lightroom
PANELS: list[tuple[str, list[tuple[str, str, float, float, float, float]]]] = [
    ("Básico", [
        ("temp", "Temperatura", -100, 100, 1, 0), ("tint", "Matiz", -100, 100, 1, 0),
        ("exposure", "Exposición", -5, 5, 0.05, 0), ("contrast", "Contraste", -100, 100, 1, 0),
        ("highlights", "Altas luces", -100, 100, 1, 0), ("shadows", "Sombras", -100, 100, 1, 0),
        ("whites", "Blancos", -100, 100, 1, 0), ("blacks", "Negros", -100, 100, 1, 0),
    ]),
    ("Presencia", [
        ("texture", "Textura", -100, 100, 1, 0), ("clarity", "Claridad", -100, 100, 1, 0),
        ("dehaze", "Eliminar neblina", -100, 100, 1, 0),
        ("vibrance", "Intensidad", -100, 100, 1, 0), ("saturation", "Saturación", -100, 100, 1, 0),
    ]),
    ("Curva tonal", [
        ("curve_highlights", "Iluminaciones", -100, 100, 1, 0), ("curve_lights", "Claros", -100, 100, 1, 0),
        ("curve_darks", "Oscuros", -100, 100, 1, 0), ("curve_shadows", "Sombras", -100, 100, 1, 0),
    ]),
    ("Gradación de color", [
        ("grade_sh_hue", "Sombras · tono", 0, 360, 1, 0), ("grade_sh_sat", "Sombras · saturación", 0, 100, 1, 0),
        ("grade_mid_hue", "Medios · tono", 0, 360, 1, 0), ("grade_mid_sat", "Medios · saturación", 0, 100, 1, 0),
        ("grade_hi_hue", "Luces · tono", 0, 360, 1, 0), ("grade_hi_sat", "Luces · saturación", 0, 100, 1, 0),
        ("grade_blend", "Fusión", 0, 100, 1, 50), ("grade_balance", "Equilibrio", -100, 100, 1, 0),
    ]),
    ("Calibración de cámara", [  # S5, como la de Lightroom: primarios de la cámara y matiz de las sombras
        ("cal_shadow_tint", "Sombras · matiz", -100, 100, 1, 0),
        ("cal_red_hue", "Rojo primario · tono", -100, 100, 1, 0),
        ("cal_red_sat", "Rojo primario · saturación", -100, 100, 1, 0),
        ("cal_green_hue", "Verde primario · tono", -100, 100, 1, 0),
        ("cal_green_sat", "Verde primario · saturación", -100, 100, 1, 0),
        ("cal_blue_hue", "Azul primario · tono", -100, 100, 1, 0),
        ("cal_blue_sat", "Azul primario · saturación", -100, 100, 1, 0),
    ]),
    ("Detalle", [
        ("sharpen", "Nitidez", 0, 150, 1, 40), ("sharpen_radius", "Radio", 0.5, 3.0, 0.1, 1.0),
        ("sharpen_detail", "Detalle", 0, 100, 1, 25), ("sharpen_mask", "Máscara", 0, 100, 1, 0),
        ("nr_luma", "Reducción de ruido", 0, 100, 1, 0), ("nr_color", "Ruido de color", 0, 100, 1, 25),
    ]),
    ("Efectos", [
        ("vignette", "Viñeta", -100, 100, 1, 0), ("grain", "Grano", 0, 100, 1, 0),
    ]),
    ("Corrección de lente", list(LN.CTRLS)),
    ("Geometría", [
        ("angle", "Enderezar", -45, 45, 0.1, 0),
        ("persp_v", "Vertical", -100, 100, 1, 0), ("persp_h", "Horizontal", -100, 100, 1, 0),
        ("lens_dist", "Distorsión", -100, 100, 1, 0), ("persp_aspect", "Aspecto", -100, 100, 1, 0),
        ("persp_scale", "Escala", 50, 150, 1, 100),
        ("persp_x", "Desplazamiento X", -100, 100, 1, 0), ("persp_y", "Desplazamiento Y", -100, 100, 1, 0),
    ]),
]
HSL_BANDS = [("red", "Rojo", 0), ("orange", "Naranja", 30), ("yellow", "Amarillo", 60), ("green", "Verde", 120),
             ("aqua", "Aguamarina", 180), ("blue", "Azul", 225), ("purple", "Púrpura", 270),
             ("magenta", "Magenta", 315)]

DEFAULTS: dict = {k: v for _, ctrls in PANELS for k, *_rest, v in [(c[0], c[5]) for c in ctrls]}
DEFAULTS.update({f"hsl_{b}_{p}": 0 for b, _, _ in HSL_BANDS for p in ("h", "s", "l")})
# Color selectivo: lo elegido (colores y/o una máscara) se queda en color y el resto pasa a B/N
SPLASH_MODES = {"color": "Los colores elegidos", "mask": "Lo que marque una máscara",
                "both": "Los colores elegidos, dentro de una máscara"}
SPLASH_CTRLS = [("splash_range", "Amplitud del color", 5, 90, 1, 20), ("splash_soft", "Suavidad del borde", 0, 100, 1, 45),
                ("splash_sat", "Saturación de lo que queda", -50, 100, 1, 0),
                ("splash_amount", "Resto en B/N", 0, 100, 1, 100)]
DEFAULTS.update({"splash": False, "splash_hues": [], "splash_mode": "color", "splash_mask": 0, "splash_skin": True})
DEFAULTS.update({c[0]: c[5] for c in SPLASH_CTRLS})
# Desenfocar fondo (bokeh.py) y Velocidad (barrido): sujeto nítido, fondo desenfocado o con movimiento
BLUR_SUBJECTS = {"auto": "Automático (persona u objeto)", "person": "Persona (IA)", "object": "Objeto (saliencia)",
                 "mask": "Una máscara de Studio"}
BOKEH_CTRLS = [("bokeh", "Desenfocar fondo", 0, 100, 1, 0), ("bokeh_hl", "Discos en las luces", 0, 100, 1, 50)]
SPEED_CTRLS = [("speed", "Velocidad (barrido)", 0, 100, 1, 0), ("speed_angle", "Dirección (°)", 0, 359, 1, 0),
               ("speed_trail", "Estela", 0, 100, 1, 50)]
DEFAULTS.update({c[0]: c[5] for c in BOKEH_CTRLS + SPEED_CTRLS})
DEFAULTS.update({"blur_subject": "auto", "blur_mask": 0, "speed_auto": True})
DEFAULTS.update({k: [[0.0, 0.0], [1.0, 1.0]] for k in ("curve_pts", "curve_r", "curve_g", "curve_b")})
DEFAULTS.update({"masks": [], "bw_style": "Editorial", "bw": False, "crop": [0.0, 0.0, 1.0, 1.0], "crop_ratio": "Original", "lut": "", "lut_strength": 100,
                 "rating": 0, "flag": 0, "profile": "Neutro"})


# Mejorar con IA (fx_engine.enhance, docs/enfocar_ia.md): enfocar y limpiar, caras y aclarar. Se ve en la vista
# definitiva (no en la rápida) y se aplica al exportar, sobre el revelado y antes del desenfoque, el LUT y el B/N.
AI_CTRLS = [("ai_amount", "Intensidad", 0, 100, 1, 60)]
AI_KEYS = ("ai", "ai_detail", "ai_faces", "ai_light", "ai_amount")
# Grano orgánico y película/óptica (night_fx): sin tocarlos, el revelado es el de siempre
DEFAULTS.update(NF.DEFAULTS)
DEFAULTS.update(LN.DEFAULTS)
DEFAULTS.update(WB.DEFAULTS)
# Espacio de trabajo (S7): primarias en que se hace la escena (balance, tono, color). "srgb" = como siempre; uno
# amplio conserva lo que se sale de sRGB (con `engine.load_linear(clip=False)`) hasta el espacio de salida.
DEFAULTS["ws"] = CS.DEFAULT
# Punto de partida «como la cámara» (camera_look.look_for): None = el revelado de siempre. De cada foto, fuera de los presets
DEFAULTS["cam_look"] = None


def seed_of(path: str) -> int:
    """La semilla del grano, el polvo y los velos de una foto: siempre la misma, en la vista, al ampliar y al exportar, hoy
    y otro día (`hash` de Python cambia en cada arranque)."""
    return zlib.crc32(os.path.basename(path).lower().encode("utf-8", "replace")) & 0xFFFF


def is_wide(s: dict | None) -> bool:
    return CS.valid((s or {}).get("ws")) != CS.DEFAULT


def source(s: dict | None) -> int:
    """De qué imagen parte el revelado `s`: 0 la de siempre, 1 sin recortar (espacio amplio), 2 la escena de la cámara. Las tres
    son distintas: quien guarde una en caché tiene que distinguirlas."""
    look = (s or {}).get("cam_look")
    if look:
        import camera_look
        if camera_look.usable(look):
            return 2
    return 1 if is_wide(s) else 0


def load_for(path: str, s: dict | None, half: bool, rebuild_highlights: bool = False) -> np.ndarray:
    """`engine.load_linear` para revelar con `s` (la imagen que dice `source`)."""
    if source(s) == 2:
        return E.load_linear(path, half=half, rebuild_highlights=rebuild_highlights, scene=True)
    if is_wide(s):
        return E.load_linear(path, half=half, rebuild_highlights=rebuild_highlights, clip=False)
    return E.load_linear(path, half=half, rebuild_highlights=rebuild_highlights)


DEFAULTS.update({"ai": False, "ai_detail": True, "ai_faces": True, "ai_light": False, "ai_amount": 60})


_AI_CACHE: dict = {}
# lo que va DESPUÉS de la IA en el revelado: cambiarlo no obliga a repetirla
_AI_AFTER = ("lut", "bw", "splash", "vignette", "grain", "halation", "bloom", "glow_", "chroma_ab", "film_age",
             "film_texture", "angle", "crop", "bokeh", "speed", "blur", "rating", "flag", "label", "client", "_")


def ai_stage(y: np.ndarray, s: dict, key: str = "") -> np.ndarray:
    """«Mejorar con IA» sobre el revelado. En la vista (imágenes pequeñas) se guarda el resultado: tocar el LUT, el
    B/N, el recorte o los efectos no la repite; al exportar (resolución completa) no se guarda."""
    import hashlib
    sig = hashlib.sha1(json.dumps({k: v for k, v in s.items() if not k.startswith(_AI_AFTER)}, sort_keys=True,
                                  default=str).encode()).hexdigest()
    if not key:  # sin nombre de foto: la propia imagen la identifica (dos fotos con los mismos ajustes)
        import zlib
        key = str(zlib.crc32(np.ascontiguousarray(y[::16, ::16]).tobytes()))
    ck = (key, y.shape, sig)
    hit = _AI_CACHE.get(ck)
    if hit is not None:
        return hit.copy()
    out = E.enhance_photo(np.clip(y, 0, 1).astype(np.float32), ai_opts(s))
    if y.shape[0] * y.shape[1] <= 4_000_000:
        if len(_AI_CACHE) >= 4:
            _AI_CACHE.pop(next(iter(_AI_CACHE)))
        _AI_CACHE[ck] = out.copy()
    return out


def ai_opts(s: dict) -> dict:
    return {"detail": bool(s.get("ai_detail", True)), "faces": bool(s.get("ai_faces", True)),
            "light": bool(s.get("ai_light", False)), "amount": int(s.get("ai_amount", 60))}


def new_settings(**kw) -> dict:
    s = copy.deepcopy(DEFAULTS)
    s.update(kw)
    return s


# ------------------------------------------------------------------ utilidades de color

def _srgb(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0, None)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


_SRGB_LUT = None  # se rellena abajo: codificación sRGB tabulada (65536 niveles lineales)


def _lin(x: np.ndarray) -> np.ndarray:
    return np.where(x <= 0.04045, x / 12.92, ((np.clip(x, 0, None) + 0.055) / 1.055) ** 2.4)


def _wb_gains(temp: float, tint: float) -> np.ndarray:
    """Temperatura/matiz relativos al «como se disparó» (-100..100) → multiplicadores RGB lineales.
    +temp = más cálido (≈ bajar la temperatura de la luz que se corrige ~ 2 stops de ámbar/azul en ±100)."""
    t, g = temp / 100.0, tint / 100.0
    r = 2 ** (0.45 * t)
    b = 2 ** (-0.45 * t)
    gr = 2 ** (-0.30 * g)  # +matiz = más magenta (menos verde)
    gains = np.array([r, gr, b], np.float32)
    return gains / (0.2126 * gains[0] + 0.7152 * gains[1] + 0.0722 * gains[2])


CAL_KEYS = ("cal_shadow_tint", "cal_red_hue", "cal_red_sat", "cal_green_hue", "cal_green_sat", "cal_blue_hue",
            "cal_blue_sat")
CAL_HUE_DEG = 30.0      # ±100 de tono = ±30° alrededor del eje gris
_LUMA = np.array([0.2126, 0.7152, 0.0722])


def calibration_matrix(s: dict) -> np.ndarray | None:
    """Matriz 3×3 de los primarios (S5): cada primario de la cámara gira alrededor del eje gris (+ = hacia el
    siguiente: rojo → verde → azul → rojo, como los degradados de Lightroom) y se aleja o acerca al gris de su misma
    luminancia. Las columnas se escalan para que el blanco siga siendo blanco. None si no cambia nada."""
    vals = [float(s.get(k) or 0) for k in CAL_KEYS[1:]]
    if not any(vals):
        return None
    axis = np.ones(3) / np.sqrt(3)
    kx = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    cols = []
    for i in range(3):
        hue, sat = vals[2 * i], vals[2 * i + 1]
        p = np.eye(3)[i]
        if hue:
            th = np.radians(CAL_HUE_DEG * hue / 100.0)
            rot = np.eye(3) + np.sin(th) * kx + (1 - np.cos(th)) * kx @ kx
            p = rot @ p
        if sat:
            grey = np.full(3, float(_LUMA @ p))
            p = grey + (p - grey) * (1 + sat / 100.0 * (0.75 if sat > 0 else 1.0))
        cols.append(p)
    m = np.stack(cols, axis=1)
    try:
        d = np.linalg.solve(m, np.ones(3))
    except np.linalg.LinAlgError:
        return None
    return (m * d[None, :]).astype(np.float32)


def calibration_stage(c: np.ndarray, s: dict) -> np.ndarray:
    """Calibración de cámara sobre el lineal de la escena, tras el balance de blancos: primarios y matiz de las
    sombras (+ = magenta, solo donde la luminancia es baja, sin tocar los medios ni las luces)."""
    m = calibration_matrix(s)
    if m is not None:
        c = np.maximum(c @ m.T, 0)
    t = float(s.get("cal_shadow_tint") or 0)
    if t:
        Y = np.maximum(c @ _LUMA.astype(np.float32), 0)
        w = (1 - _smooth(Y, 0.0, 0.18)).astype(np.float32)          # sombras: por debajo del gris medio
        g = 2.0 ** (-0.35 * t / 100.0 * w)                           # +matiz = menos verde
        gr = np.stack([np.ones_like(g), g, np.ones_like(g)], -1)
        k = 1.0 / (0.2126 + 0.7152 * g + 0.0722)                     # misma luminancia
        c = c * gr * k[..., None]
    return c


def _smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _hue_weights(h: np.ndarray, center: float, width: float = 45.0) -> np.ndarray:
    d = np.abs(((h - center) + 180) % 360 - 180)
    return np.clip(1 - d / width, 0, 1) ** 2 * (3 - 2 * np.clip(1 - d / width, 0, 1))


# ------------------------------------------------------------------ revelado

# Fórmulas portadas de LightCraft (https://github.com/storytold/lightcraft, MIT o Apache-2.0, © ArtCraft Team y
# colaboradores): crates/pipeline/src/{finish.rs, tone.rs, local.rs, colorops.rs, curve.rs} y, desde S1 (16-12-2026),
# craft-libs (https://github.com/storytold/craft-libs) crates/develop/src/{tone.rs, local.rs, finish.rs}: proceso V8
# (neblina, base de luces/sombras, claridad, textura, nitidez, ruido de luminancia, curva de fotos reveladas).
# Adaptadas a numpy y a sRGB lineal.

_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],   # sRGB lineal → LMS (Ottosson)
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]], np.float32)
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],  # LMS^(1/3) → OkLab
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]], np.float32)
_M1i, _M2i = np.linalg.inv(_M1).astype(np.float32), np.linalg.inv(_M2).astype(np.float32)


def to_oklab(lin):
    return np.cbrt(lin @ _M1.T) @ _M2.T


def from_oklab(lab):
    return (lab @ _M2i.T) ** 3 @ _M1i.T


def _oklch_hue_of_hsv(deg: float) -> float:
    rgb = cv2.cvtColor(np.array([[[deg, 1.0, 1.0]]], np.float32), cv2.COLOR_HSV2RGB)[0, 0]
    lab = to_oklab(_lin(rgb)[None, :])[0]
    return float(math.atan2(lab[2], lab[1]))


_BAND_H = [_oklch_hue_of_hsv(c) for _, _, c in HSL_BANDS]
_SKIN_H = _oklch_hue_of_hsv(25)


def _wrap(x):
    return (x + math.pi) % (2 * math.pi) - math.pi


def _smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _gauss(x, sigma):
    """Desenfoque gaussiano rápido (en pequeño y vuelta) para planos de baja frecuencia."""
    if sigma < 4:
        return cv2.GaussianBlur(x, (0, 0), sigma)
    f = 4.0 / sigma
    small = cv2.resize(x, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), 4.0)
    return cv2.resize(small, (x.shape[1], x.shape[0]), interpolation=cv2.INTER_LINEAR)


def guided(p, sigma, eps):
    """Filtro guiado auto-guiado (He et al.) con ventanas gaussianas: suaviza sin cruzar bordes."""
    m = _gauss(p, sigma)
    var = np.maximum(_gauss(p * p, sigma) - m * m, 0)
    a = var / (var + eps)
    b = m - a * m
    return _gauss(a, sigma) * p + _gauss(b, sigma)


def _tonemap_lut(contrast, whites, blacks, n=4096):
    """Curva base filmic (Reinhard extendido + rodilla), sobre ev = log2(Y/0.18). `tone.rs:241-284`.
    Contraste de partida +0,35: la curva de LightCraft es más plana que la de Lightroom (su Auto pone +68)."""
    c = contrast / 100 + 0.35
    w, b = whites / 100, blacks / 100
    ev = np.linspace(-14, 10, n)
    slope = 1 + 0.55 * c if c >= 0 else 1 + 0.4 * c
    wl = 0.18 * 2 ** (2.9 - 1.6 * w)
    pre = 1 + 0.18 / wl
    y = 0.18 * 2 ** (ev * slope) * pre
    rh = lambda v: v * (1 + v / wl ** 2) / (1 + v)  # noqa: E731
    knee = wl * 2 ** -0.5
    ok = rh(knee)
    ks = (1 + knee * (2 + knee) / wl ** 2) / (1 + knee) ** 2
    cr = ks * knee / (1 - ok)
    o = np.where(y <= knee, rh(y), 1 - (1 - ok) / (1 + cr * (y / knee - 1)))
    o = np.minimum(o, 1)
    if b < 0:
        k, e = -0.035 * b, 0.004
        soft = lambda v: ((v - k) + np.sqrt((v - k) ** 2 + e * e)) / 2  # noqa: E731
        o = (soft(o) - soft(0)) / (soft(1) - soft(0))
    elif b > 0:
        k = 0.03 * b
        o = k + (1 - k) * o
    return ev.astype(np.float32), np.clip(o, 0, 1).astype(np.float32)


_SRGB_LUT = _srgb(np.linspace(0, 1, 65536, dtype=np.float32)).astype(np.float32)


# Curvas de puntos (S2): maestra y por canal, en sRGB codificado 0..1, como en Lightroom. [[x, y], …] ordenados.
CURVE_KEYS = ("curve_pts", "curve_r", "curve_g", "curve_b")
IDENTITY = [[0.0, 0.0], [1.0, 1.0]]


def clean_points(pts) -> list:
    """Puntos válidos de una curva: dentro de 0..1, ordenados, sin dos con la misma x y con los extremos."""
    out = {}
    for p in pts or []:
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            out[round(min(max(x, 0.0), 1.0), 4)] = min(max(y, 0.0), 1.0)
    if len(out) < 2:
        return [list(p) for p in IDENTITY]
    return [[x, out[x]] for x in sorted(out)]


def is_identity(pts) -> bool:
    return all(abs(x - y) < 1e-4 for x, y in clean_points(pts))


def curve_lut(pts, n: int = 1024) -> np.ndarray:
    """Tabla de una curva de puntos: cúbica monótona (Fritsch–Carlson, como `MonotoneCurve` de LightCraft) entre
    los puntos y plana fuera de ellos. Nunca invierte el orden de los tonos entre dos puntos que no lo inviertan."""
    p = np.array(clean_points(pts), np.float64)
    xs, ys = p[:, 0], p[:, 1]
    x = np.linspace(0, 1, n)
    if len(xs) == 2:
        return np.interp(x, xs, ys).astype(np.float32)
    h = np.diff(xs)
    d = np.diff(ys) / h
    m = np.zeros_like(ys)
    m[0], m[-1] = d[0], d[-1]
    for k in range(1, len(xs) - 1):
        if d[k - 1] * d[k] > 0:
            w1, w2 = 2 * h[k] + h[k - 1], h[k] + 2 * h[k - 1]
            m[k] = (w1 + w2) / (w1 / d[k - 1] + w2 / d[k])
    i = np.clip(np.searchsorted(xs, x, side="right") - 1, 0, len(xs) - 2)
    t = (x - xs[i]) / h[i]
    t2, t3 = t * t, t * t * t
    y = ((2 * t3 - 3 * t2 + 1) * ys[i] + (t3 - 2 * t2 + t) * h[i] * m[i] + (-2 * t3 + 3 * t2) * ys[i + 1]
         + (t3 - t2) * h[i] * m[i + 1])
    y = np.where(x < xs[0], ys[0], np.where(x > xs[-1], ys[-1], y))
    return np.clip(y, 0, 1).astype(np.float32)


def _lut_at(lut, v):
    f = np.clip(v, 0, 1) * (len(lut) - 1)
    i = np.minimum(f.astype(np.int32), len(lut) - 2)
    return lut[i] + (lut[i + 1] - lut[i]) * (f - i)


def point_curves(y: np.ndarray, s: dict) -> np.ndarray:
    """Curva maestra conservando el tono (la del canal más alto y el más bajo, el del medio en su sitio, en lineal:
    `curve_stage.rs` `hue_preserving`) y luego las de rojo, verde y azul, cada una en su canal."""
    master = s.get("curve_pts")
    if master and not is_identity(master):
        lut = curve_lut(master)
        lin = _lin(np.clip(y, 0, 1))
        hi, lo = lin.max(-1), lin.min(-1)
        la, lb = _lin(_lut_at(lut, y.max(-1))), _lin(_lut_at(lut, y.min(-1)))
        t = (lin - lo[..., None]) / np.maximum(hi - lo, 1e-9)[..., None]
        t = np.where((hi > lo)[..., None], t, 1.0)  # gris: los tres canales son el «más alto»
        y = _srgb(np.clip(lb[..., None] + (la - lb)[..., None] * t, 0, 1)).astype(np.float32)
    for k, key in enumerate(("curve_r", "curve_g", "curve_b")):
        pts = s.get(key)
        if pts and not is_identity(pts):
            y = y.copy() if k == 0 else y
            y[..., k] = _lut_at(curve_lut(pts), y[..., k])
    return y


def _param_curve_lut(s, n=4096):
    """Curva paramétrica (cuatro regiones, cosenos alzados, monótona). `curve.rs:32-62`."""
    x = np.linspace(0, 1, n, dtype=np.float32)
    d = np.zeros_like(x)
    for a0, b0, amt in ((0, .25, s["curve_shadows"]), (.25, .5, s["curve_darks"]), (.5, .75, s["curve_lights"]),
                        (.75, 1, s["curve_highlights"])):
        if amt:
            ctr, half = (a0 + b0) / 2, (b0 - a0) * 0.75 + 0.05
            t = np.clip((x - ctr) / half, -1, 1)
            d += amt / 100 * 0.22 * (0.5 + 0.5 * np.cos(np.pi * t))
    return np.maximum.accumulate(np.clip(x + d * 4 * x * (1 - x), 0, 1))


def _display_lut(contrast, whites, blacks, n=4096):
    """Curva base de una foto ya revelada (JPEG, PNG, TIFF): la identidad con los ajustes en cero; Contraste,
    Blancos y Negros se aplican en gamma 2,2, con hombro hacia el blanco. `craft_develop::tone::ToneMap::display`."""
    c, w, b = contrast / 100, whites / 100, blacks / 100
    ev = np.linspace(-14, 10, n)
    y = 0.18 * 2 ** ev
    p = y ** (1 / 2.2)
    m = 0.18 ** (1 / 2.2)
    inside = p <= 1
    q = p + c * 0.35 * (p - m) * (1 - (2 * p - 1) ** 2)
    q = q + w * 0.12 * _smoothstep(0.45, 1.0, q) * (1 - q * 0.5)
    q = q + b * 0.07 * (1 - _smoothstep(0.0, 0.45, q)) * np.minimum(q * 2, 1)
    p = np.where(inside, q, p + w * 0.12 * 0.5)
    o = np.maximum(p, 0) ** 2.2
    if c or w or b:
        d = np.minimum(o - 0.95, 0.1)
        o = np.where(o > 0.95, 0.95 + d - d * d / 0.2, o)
    return ev.astype(np.float32), np.clip(o, 0, 1).astype(np.float32)


# Planos espaciales en fracciones del lado largo de la foto entera (`craft_develop::local::plane_sigmas`)
BASE_SIGMA, BASE_DETAIL, BASE_DETAIL_MAX = 0.015, 0.0015, 24   # base de altas luces / sombras
CLARITY_SIGMA, DARK_SIGMA, TEXTURE_SIGMA = 0.012, 0.02, 0.0018


def _median_at(l, r):
    """Mediana de radio `r` px; por encima de 2 px, en pequeño y vuelta (la base solo necesita su forma)."""
    if r <= 2:
        return cv2.medianBlur(l, 2 * max(1, r) + 1)
    f = 2.0 / r
    sm = cv2.resize(l, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.medianBlur(sm, 5), (l.shape[1], l.shape[0]), interpolation=cv2.INTER_LINEAR)


def tone_base(l, ppl):
    """Base de Altas luces y Sombras: luminancia log sin detalle más fino que ~0,15 % del lado largo y filtrada
    sin cruzar bordes. Una rama o una línea toma el tono de lo que la rodea (no se aclara ni oscurece aparte, sin
    halos); el hueco entre dos trazos conserva el suyo (`local.rs` `tone_base` + `detail_free`, proceso V8)."""
    r = min(BASE_DETAIL_MAX, int(round(BASE_DETAIL * ppl)))
    if r >= 1:
        fine, coarse = _median_at(l, r), _median_at(l, 3 * r)
        l = np.clip(l, np.minimum(fine, coarse), np.maximum(fine, coarse))
    return guided(l, max(1.0, BASE_SIGMA * ppl), 0.35)


def _nr_scene(c, s, scale, luma=None):
    """Reducción de ruido sobre el lineal de la escena, antes del tono (`local.rs` `nr_params`/`apply_nr`).
    El ruido está en los píxeles del original: radios × `scale` y la varianza que se toma por ruido × `scale²`, así
    la vista reducida se parece a la exportación reducida. Solo la luminancia: filtro guiado de la luminancia log
    (el color, en `detail_stage`: el desenfoque simple de LightCraft deja más ruido de color que el bilateral)."""
    lum = s["nr_luma"] / 100

    def radius(sig):  # por debajo de 1 px: el desenfoque más pequeño, mezclado por la relación de varianzas
        return (sig, 1.0) if sig >= 1 else (1.0, min(1.0, (sig / 0.82) ** 2))
    if lum > 0:
        sig, wt = radius((1 + 2.5 * lum) * scale)
        if wt >= 0.01:
            eps = max((0.002 + lum * lum * 0.25 * 0.85) * scale * scale, 1e-7)  # Detalle de ruido 50
            Y = np.maximum((luma or E._luma)(c), 1e-6)
            l = np.log2(Y).astype(np.float32)
            g = guided(l, sig, eps)
            c = c * np.exp2((g - l) * math.sqrt(lum) * wt)[..., None]
    return c.astype(np.float32)


def _sharpen_gain(raw):
    """Por debajo de medio píxel el desenfoque mínimo no corta igual: corrige su respuesta en Nyquist
    (`local.rs` `sharpen_gain`)."""
    if raw >= 1:
        return 1.0
    if raw <= 0:
        return 0.0
    sig = max(raw, 0.5)
    rad = max(1, int(math.ceil(3 * sig)))
    taps = np.exp(-0.5 * (np.arange(-rad, rad + 1) / sig) ** 2)
    taps /= taps.sum()
    resp = float(sum(t if (i + rad) % 2 == 0 else -t for i, t in enumerate(taps)))
    desired = -math.expm1(-0.5 * math.pi ** 2 * raw * raw)
    ratio = desired / max(1 - resp, 1e-6)
    return 1 + (ratio - 1) * min(1.0, max(0.0, (1 - raw) / 0.5))


def tone_stage(lin: np.ndarray, s: dict, ppl: float | None = None, scale: float = 1.0,
               display: bool = False) -> np.ndarray:
    """Luz, como el proceso V8 de LightCraft (`finish.rs` `adjust_scene_pixel` + `local_tone_delta`):
    BB → ruido → exposición → neblina → tono local en luminancia log (altas luces, sombras, claridad, textura,
    nitidez) → curva base. `ppl` = píxeles del lado largo de la foto entera a esta escala (una zona ampliada pasa el
    de la foto); `scale` = píxeles de salida por píxel del original (≤ 1); `display` = foto ya revelada (JPEG…):
    curva que no la cambia con los ajustes en cero y hombro de la exposición. Devuelve sRGB lineal de pantalla."""
    h, w = lin.shape[:2]
    ppl = float(ppl or max(h, w))
    ws = CS.valid(s.get("ws"))
    if ws != CS.DEFAULT:  # espacio de trabajo amplio (S7): la escena en sus primarias, con su luminancia
        return _tone_wide(lin, s, ws, ppl, scale, display)
    c = lin * _wb_gains(s["temp"], s["tint"])[None, None, :]
    wb = WB.stage_gains(s)               # temperatura absoluta de un preset de Lightroom (S9)
    if wb is not None:
        c = c * wb[None, None, :]
    if any(s.get(k) for k in CAL_KEYS):  # calibración de cámara (S5)
        c = calibration_stage(c, s)
    if s["nr_luma"]:
        c = _nr_scene(c, s, scale)
    return _tone_rest(c, s, ppl, scale, display, E._luma)


def _luma_of(ws: str):
    r0, r1, r2 = (float(v) for v in CS.luma_row(ws))
    return lambda x: r0 * x[..., 0] + r1 * x[..., 1] + r2 * x[..., 2]


def _tone_wide(lin, s, ws, ppl, scale, display):
    """`tone_stage` con espacio de trabajo `ws`: entra sRGB lineal sin recortar; balance y calibración (pensados
    en sRGB) se aplican conjugados a ese espacio; devuelve el lineal de pantalla en `ws`, 0..1."""
    g = _wb_gains(s["temp"], s["tint"]).astype(np.float64)
    wb = WB.stage_gains(s)
    if wb is not None:
        g = g * np.asarray(wb, np.float64)
    if any(s.get(k) for k in CAL_KEYS):
        c = calibration_stage(lin * g.astype(np.float32)[None, None, :], s)
        c = CS.convert(c, CS.DEFAULT, ws)
    else:
        T = CS.matrix(CS.DEFAULT, ws) @ np.diag(g)
        c = cv2.transform(np.ascontiguousarray(lin, np.float32), T.astype(np.float32))
    np.maximum(c, 0, out=c)
    luma = _luma_of(ws)
    if s["nr_luma"]:
        c = _nr_scene(c, s, scale, luma)
    return _tone_rest(c, s, ppl, scale, display, luma)


def _tone_rest(c, s, ppl, scale, display, luma):
    h, w = c.shape[:2]
    Y = np.maximum(luma(c), 1e-6)
    l = np.log2(Y / 0.18).astype(np.float32)  # plano log sin exposición (los planos no la llevan)
    ev = float(s["exposure"])
    gain = 2.0 ** ev
    c = c * gain
    shoulder = None
    if display and gain > 1:  # V22: lo que la exposición sube por encima de 0,5 entra en un hombro, no se quema
        knee = 0.5
        yv = c.max(-1)
        m = yv / gain
        zw = (gain - knee) / (1 - knee)
        z = (yv - knee) / (1 - knee)
        f = np.where(m >= 1, 1 + (m - 1) * gain, knee + (1 - knee) * z * (1 + z / (zw * zw)) / (1 + z))
        shoulder = np.where(yv > knee, f / np.maximum(yv, 1e-9), 1.0).astype(np.float32)
    shift = 0.0
    if s["dehaze"]:  # canal oscuro (He et al.) con el velo limitado al propio píxel; antes del tono local
        k = s["dehaze"] / 100
        mn = c.min(-1)
        dark = _gauss(mn, max(1.0, DARK_SIGMA * ppl))
        air = max(float(np.percentile(dark[::7, ::7] if dark.size > 49 else dark, 99.5)), 0.05 * gain)
        veil = np.clip(np.minimum(dark, mn) / air, 0, 1)
        before = np.maximum(luma(c), 1e-9)
        if k > 0:
            t = np.maximum(1 - 0.95 * min(k, 1.0) * veil, 0.12)[..., None]
            c = np.maximum((c - air * (1 - t)) / t, 0)
        else:
            amt = (min(-k, 1.0) * 0.7 * (0.35 + 0.65 * veil))[..., None]
            c = c + (air * 0.9 - c) * amt
        shift = np.log2(np.maximum(luma(c), 1e-9) / before).astype(np.float32)
    if shoulder is not None:
        c = c * shoulder[..., None]
    delta = np.zeros_like(l)
    base = None
    if s["highlights"] or s["shadows"]:
        base = tone_base(l, ppl) + ev + shift
        ws = 1 - _smoothstep(-4.8, 0.3, base)
        wh = _smoothstep(-1.0, 2.8, base)
        delta += (s["shadows"] / 100) * 1.7 * ws * np.sqrt(ws) + (s["highlights"] / 100) * 1.7 * wh
    if s["clarity"]:
        cb = guided(l, max(1.0, CLARITY_SIGMA * ppl), 0.8)
        b = base if base is not None else cb + ev + shift
        mid = np.exp(-(b / 3.2) ** 2)
        delta += (s["clarity"] / 100) * 0.85 * np.clip(l - cb, -2.5, 2.5) * (0.35 + 0.65 * mid)
    tex, sharp = s["texture"] / 100, s["sharpen"] / 150
    if tex < 0:
        tex *= 0.67  # V13: la textura negativa suaviza al 67 % (medido contra Lightroom)
    if tex:
        fine = l - cv2.GaussianBlur(l, (0, 0), max(0.6, TEXTURE_SIGMA * ppl))
        tame = 1 - 0.6 * _smoothstep(0.4, 1.6, np.abs(fine))
        delta += tex * 1.1 * np.clip(fine, -1, 1) * tame
    if sharp:  # nitidez de Lightroom en la escala del píxel del original (V3: Cantidad, Radio, Detalle, Máscara)
        raw = float(s["sharpen_radius"]) * scale
        g = _sharpen_gain(raw)
        if g > 0:
            det = l - cv2.GaussianBlur(l, (0, 0), min(max(raw, 0.5), 25.0))
            limit = 0.03 * 50 ** (min(max(s.get("sharpen_detail", 25), 0), 100) / 100)
            mk = s.get("sharpen_mask", 0) / 100
            mw = _smoothstep(mk * 0.1, mk * 0.1 + 0.06, np.abs(det)) if mk > 0 else 1.0
            delta += sharp * g * 7.0 * mw * det / (1 + np.abs(det) / limit)
    if np.any(delta):
        c = c * np.exp2(delta)[..., None]
    # curva base sobre la luminancia, conservando las proporciones RGB (finish.rs `luminance_tone`)
    xs, ys = (_display_lut if display else _tonemap_lut)(s["contrast"], s["whites"], s["blacks"])
    Yc = np.maximum(luma(c), 1e-9)
    idx = np.clip((np.log2(Yc / 0.18) + 14.0) * ((len(ys) - 1) / 24.0), 0, len(ys) - 1)
    i0 = np.minimum(idx.astype(np.int32), len(ys) - 2)  # tabla de 4096 puntos en 24 EV, interpolada
    o = ys[i0] + (ys[i0 + 1] - ys[i0]) * (idx - i0)
    d = c * (o / Yc)[..., None]
    mx = d.max(-1)
    t = np.clip((mx - 1) / np.maximum(mx - o, 1e-6), 0, 1)[..., None]  # desatura hacia blanco lo que se sale
    d = d + (o[..., None] - d) * np.where(mx[..., None] > 1, t, 0)
    return np.clip(d, 0, 1).astype(np.float32)


def presence_stage(y: np.ndarray, s: dict) -> np.ndarray:
    """(Claridad, textura y neblina ya van en tone_stage, como en LightCraft.)"""
    return y


def color_stage(d: np.ndarray, s: dict, out: str = CS.DEFAULT) -> np.ndarray:
    """Color en OkLCh sobre lineal de pantalla: mezclador HSL → intensidad → saturación → gradación.
    Devuelve sRGB codificado 0..1 con la curva paramétrica aplicada; con espacio de trabajo amplio (`d` en
    `s["ws"]`) o salida `out` que no es sRGB, el color se calcula sobre sRGB lineal sin recortar y se lleva al gamut
    de `out` y a su curva."""
    ws = CS.valid(s.get("ws"))
    out = CS.valid(out, output=True)
    plain = ws == CS.DEFAULT and out == CS.DEFAULT
    hsl_on = any(s[f"hsl_{b}_{p}"] for b, _, _ in HSL_BANDS for p in "hsl")
    grade_on = any(s[k] for k in ("grade_sh_sat", "grade_mid_sat", "grade_hi_sat"))
    if s["vibrance"] or s["saturation"] or hsl_on or grade_on:
        lab = to_oklab(np.maximum(d, 0) if plain else CS.convert(d, ws, CS.DEFAULT))
        L, A, Bc = lab[..., 0], lab[..., 1], lab[..., 2]
        C = np.hypot(A, Bc)
        H = np.arctan2(Bc, A)
        if hsl_on:  # partición de la unidad con coseno alzado entre bandas vecinas (colorops.rs:32-49)
            order = np.argsort(_BAND_H)
            cs = np.array(_BAND_H)[order]
            ext = np.concatenate([cs, [cs[0] + 2 * math.pi]])
            hh = (H - cs[0]) % (2 * math.pi) + cs[0]
            idx = np.clip(np.searchsorted(ext, hh, side="right") - 1, 0, len(cs) - 1)
            t = (hh - ext[idx]) / (ext[idx + 1] - ext[idx])
            sm = 0.5 - 0.5 * np.cos(np.pi * t)
            vals = {pp: np.array([s[f"hsl_{HSL_BANDS[o][0]}_{pp}"] for o in order], np.float32) / 100 for pp in "hsl"}
            nxt = (idx + 1) % len(cs)
            dh = (1 - sm) * vals["h"][idx] + sm * vals["h"][nxt]
            ds = (1 - sm) * vals["s"][idx] + sm * vals["s"][nxt]
            dl = (1 - sm) * vals["l"][idx] + sm * vals["l"][nxt]
            cw = np.minimum(C / 0.12, 1)
            H = H + dh * 0.5 * cw
            C = C * np.maximum(0, 1 + ds)
            L = L + dl * 0.18 * cw * np.sqrt(np.maximum(L, 0.05))
        if s["vibrance"]:
            v = s["vibrance"] / 100
            low = 1 - np.clip(C / 0.22, 0, 1)
            skin = 1 - 0.6 * np.exp(-(_wrap(H - _SKIN_H) / 0.35) ** 2) if v > 0 else 1.0
            C = C * np.maximum(0, 1 + v * low ** 2 * skin * 1.2)
        if s["saturation"]:
            C = C * max(0.0, 1 + s["saturation"] / 100)
        A, Bc = C * np.cos(H), C * np.sin(H)
        if grade_on:  # colorops.rs:252-266
            m = 0.5 - 0.25 * s["grade_balance"] / 100
            width = 0.15 + 0.5 * s["grade_blend"] / 100
            w_sh = 1 - _smoothstep(m - width, m + 0.25 * width, L)
            w_hi = _smoothstep(m - 0.25 * width, m + width, L)
            w_mid = np.maximum(0, 1 - w_sh - w_hi)
            for wt, hk, sk in ((w_sh, "grade_sh_hue", "grade_sh_sat"), (w_mid, "grade_mid_hue", "grade_mid_sat"),
                               (w_hi, "grade_hi_hue", "grade_hi_sat")):
                if s[sk]:
                    hh = _oklch_hue_of_hsv(s[hk])
                    k = s[sk] / 100 * 0.09
                    A = A + wt * k * math.cos(hh)
                    Bc = Bc + wt * k * math.sin(hh)
        d = from_oklab(np.stack([L, A, Bc], -1))
        if plain:
            yl = np.clip(E._luma(d), 0, 1)[..., None]  # fuera de gama: hacia su luminancia, sin oscurecer (finish.rs)
            mx, mn = d.max(-1, keepdims=True), d.min(-1, keepdims=True)
            t = np.maximum(np.where(mx > 1, (mx - 1) / np.maximum(mx - yl, 1e-6), 0),
                           np.where(mn < 0, -mn / np.maximum(yl - mn, 1e-6), 0))
            d = np.clip(d + (yl - d) * np.clip(t, 0, 1), 0, 1)
        else:
            d = CS.convert(d.astype(np.float32), CS.DEFAULT, out)
    elif not plain:
        d = CS.convert(d, ws, out)
    if plain:
        y = _SRGB_LUT[(np.clip(d, 0, 1) * (len(_SRGB_LUT) - 1) + 0.5).astype(np.int32)]
    else:  # al gamut de la salida, como arriba, y con su curva
        y = CS.encode_fast(CS.gamut_map(d, out), out)
    if any(s[c] for c in ("curve_highlights", "curve_lights", "curve_darks", "curve_shadows")):
        lut = _param_curve_lut(s)
        y = lut.astype(np.float32)[(np.clip(y, 0, 1) * (len(lut) - 1) + 0.5).astype(np.int32)]
    if any(s.get(k) for k in CURVE_KEYS):
        y = point_curves(y, s)
    return np.clip(y, 0, 1).astype(np.float32)


# Los 18 presets originales de LightCraft (crates/engine/src/presets.rs, Apache-2.0), en controles de PhootFlow.
# Temperatura en K → deslizador relativo: (K − 5500) / 40 (aprox.).
def _p(**kw):
    return kw


LIGHTCRAFT_PRESETS = {
    "Warm Glow": _p(temp=43, tint=8, contrast=8, shadows=12, vibrance=18),
    "Cool Morning": _p(temp=2, tint=-4, highlights=-20, vibrance=10, grade_sh_hue=215, grade_sh_sat=12),
    "Teal & Orange": _p(grade_sh_hue=195, grade_sh_sat=28, grade_hi_hue=35, grade_hi_sat=22, grade_balance=10,
                        vibrance=12, contrast=14),
    "Vivid Pop": _p(vibrance=40, saturation=8, contrast=18, whites=10, blacks=-10, clarity=12),
    "Soft Pastel": _p(contrast=-25, highlights=-30, shadows=35, blacks=20, saturation=-18, vibrance=10,
                      curve_shadows=25),
    "Faded Matte": _p(curve_shadows=40, curve_highlights=-15, contrast=-10, saturation=-12, grain=18),
    "Warm Film": _p(temp=35, tint=5, curve_shadows=22, grade_hi_hue=45, grade_hi_sat=15, grain=22, vignette=-12),
    "Muted Film": _p(saturation=-25, vibrance=5, contrast=10, curve_shadows=18, grain=15),
    "High Contrast B&W": _p(bw=True, contrast=45, whites=20, blacks=-25, clarity=20),
    "Soft B&W": _p(bw=True, contrast=-15, shadows=25, curve_shadows=15),
    "Selenium Tone": _p(bw=True, contrast=20, grade_sh_hue=285, grade_sh_sat=18, grade_hi_hue=40, grade_hi_sat=10),
    "Crisp Landscape": _p(highlights=-45, shadows=30, contrast=12, clarity=22, dehaze=12, texture=15, vibrance=25),
    "Golden Hour": _p(temp=52, tint=12, highlights=-35, shadows=20, grade_hi_hue=38, grade_hi_sat=25, vignette=-15),
    "Blue Hour Boost": _p(temp=-8, tint=6, shadows=25, hsl_blue_s=25, hsl_purple_s=15),
    "Soft Skin": _p(texture=-25, clarity=-10, contrast=-5, shadows=15, hsl_orange_s=-8, hsl_orange_l=10),
    "Bright & Airy": _p(contrast=-15, highlights=-40, shadows=40, whites=15, vibrance=8, saturation=-8),
    "Moody": _p(contrast=20, highlights=-30, blacks=-15, saturation=-20, grade_sh_hue=200, grade_sh_sat=15,
                vignette=-30),
    "Cinematic": _p(curve_shadows=20, curve_highlights=-10, grade_sh_hue=190, grade_sh_sat=25, grade_hi_hue=30,
                    grade_hi_sat=18, contrast=15, vignette=-20),
}


def detail_stage(y: np.ndarray, s: dict, scale: float = 1.0, native: float = 2048) -> np.ndarray:
    """Ruido de color: bilateral sobre el croma (YCrCb) con el radio en píxeles del original × `scale`, así la
    vista reducida y la exportación se parecen. (Luminancia y nitidez van en tone_stage, como en LightCraft.)"""
    if s["nr_color"]:
        k = s["nr_color"] / 100
        r = (2 + 6 * k * native / 2048) * scale  # el de siempre a 2048 px, ahora medido en el original
        d = 2 * max(1, int(round(r))) + 1
        ycc = cv2.cvtColor(y, cv2.COLOR_RGB2YCrCb)
        for i in (1, 2):
            ycc[..., i] = cv2.bilateralFilter(ycc[..., i], d, 0.05 + 0.1 * k, max(1.0, r))
        y = np.clip(cv2.cvtColor(ycc, cv2.COLOR_YCrCb2RGB), 0, 1)
    return y


def effects_stage(y: np.ndarray, s: dict, seed: int = 0, key: str = "", zone=None, mask_zone=None) -> np.ndarray:
    """Viñeta, grano y texturas. `zone` = (x, y, ancho, alto de la foto entera) si `y` es solo un trozo: la viñeta es
    la de la foto."""
    h, w = y.shape[:2]
    whole = None if zone is None else tuple(zone)
    zx, zy, zw, zh = zone or (0, 0, w, h)
    if s["vignette"]:  # en lineal de pantalla: oscurecer multiplica, aclarar va hacia blanco sin quemar (finish.rs)
        yy, xx = np.mgrid[zy:zy + h, zx:zx + w].astype(np.float32)
        r = np.hypot((xx - zw / 2) / (zw / 2), (yy - zh / 2) / (zh / 2)) / math.sqrt(2)
        t = (_smooth(r, 0.35, 1.0) * abs(s["vignette"]) / 100.0)[..., None]
        d = _lin(np.clip(y, 0, 1))
        d = d * (1 - 0.95 * t) if s["vignette"] < 0 else d + (1 - d) * t * 0.85
        y = np.clip(_srgb(d), 0, 1).astype(np.float32)
    if s["grain"]:
        mask = None
        mi = int(s.get("grain_mask", -1) if s.get("grain_mask") is not None else -1)
        if 0 <= mi < len(s.get("masks") or []):     # grano solo donde marca una máscara de Studio
            import masks as M
            mask = M.build(s["masks"][mi], y, key, mask_zone)
        y = NF.grain_stage(y, s, seed, mask, whole)
    if (s.get("film_texture") or "none") != "none":  # polvo, arañazos, fugas de luz… (night_fx), encima de todo
        y = NF.texture_stage(y, s, seed)
    return y


def hue_of(rgb01) -> tuple[float, float]:
    """(tono OkLCh en grados, croma) de un color sRGB 0..1: lo que guarda el cuentagotas del color selectivo."""
    lab = to_oklab(_lin(np.asarray(rgb01, np.float32).reshape(1, 3)))[0]
    return float(math.degrees(math.atan2(lab[2], lab[1])) % 360), float(math.hypot(lab[1], lab[2]))


def hue_rgb(deg: float) -> tuple[int, int, int]:
    """Color de muestra (sRGB 0..255) de un tono OkLCh, para pintar los colores elegidos en la interfaz."""
    h = math.radians(deg)
    d = from_oklab(np.array([[0.68, 0.15 * math.cos(h), 0.15 * math.sin(h)]], np.float32))
    d = np.clip(d / max(1.0, float(d.max())), 0, 1)
    return tuple(int(round(v * 255)) for v in _srgb(d)[0])


def band_hue(hsv_deg: float) -> float:
    """Tono OkLCh (grados) de un tono HSV: el de cada botón de color (rojo, naranja…)."""
    return math.degrees(_oklch_hue_of_hsv(hsv_deg)) % 360


def splash_alpha(y: np.ndarray, s: dict, key: str = "") -> np.ndarray:
    """Alfa 0..1 de lo que se queda en color: los tonos elegidos (con amplitud y suavidad, sin grises ni blancos)
    y/o una máscara de Studio."""
    import masks as M
    s = dict(DEFAULTS, **s)
    mode = s.get("splash_mode") or "color"
    h, w = y.shape[:2]
    a = None
    if mode in ("color", "both"):
        a = np.zeros((h, w), np.float32)
        hues = [float(x) for x in s.get("splash_hues") or []]
        if hues:
            lab = to_oklab(_lin(np.clip(y, 0, 1)))
            C = np.hypot(lab[..., 1], lab[..., 2])
            H = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
            rng = float(s["splash_range"])
            soft = float(s["splash_soft"]) / 100
            inner, outer = rng * (1 - 0.6 * soft), rng * (1 + 0.8 * soft) + 2
            for hh in hues:
                d = np.abs((H - hh + 180) % 360 - 180)
                a = np.maximum(a, 1 - _smoothstep(inner, outer, d))
            a *= _smoothstep(0.018, 0.018 + 0.03 * (0.4 + soft), C)  # los grises y blancos no tienen color
            if s.get("splash_skin", True):  # la piel (tono 40–65°, poco saturada) pasa a B/N aunque se elija rojo
                skin = np.exp(-((((H - 54) + 180) % 360 - 180) / 13) ** 2) * (1 - _smoothstep(0.105, 0.145, C))
                a *= 1 - skin
            r = max(1.0, max(h, w) / 1400)
            a = np.clip(guided(a.astype(np.float32), 2.5 * r, 0.01), 0, 1)  # sin ruido ni bordes dentados
    if mode in ("mask", "both"):
        ms = s.get("masks") or []
        i = int(s.get("splash_mask") or 0)
        if 0 <= i < len(ms):
            try:
                ma = M.build(ms[i], y, key)
            except Exception:
                ma = np.ones((h, w), np.float32)
        else:
            ma = np.zeros((h, w), np.float32) if mode == "mask" else np.ones((h, w), np.float32)
        a = ma if a is None else a * ma
    return np.clip(a, 0, 1).astype(np.float32)


def splash_stage(y: np.ndarray, s: dict, seed: int = 0, key: str = "", view: bool = False) -> np.ndarray:
    """Color selectivo: B/N (el estilo elegido) en todo menos en lo seleccionado. `view` = ver la selección."""
    a = splash_alpha(y, s, key)
    keep = y
    if s.get("splash_sat"):
        lab = to_oklab(_lin(np.clip(y, 0, 1)))
        lab[..., 1:] *= max(0.0, 1 + s["splash_sat"] / 100)
        d = np.clip(from_oklab(lab), 0, None)
        keep = np.clip(_srgb(d / np.maximum(1, d.max(-1, keepdims=True))), 0, 1).astype(np.float32)
    bw = E.bw_editorial(y, seed=seed, style=s.get("bw_style") or "Editorial")
    k = float(s.get("splash_amount", 100)) / 100
    rest = y * (1 - k) + bw * k
    out = keep * a[..., None] + rest * (1 - a[..., None])
    if view:  # lo que se queda, a todo color; lo que pasa a B/N, tapado en magenta
        import masks as M
        out = M.overlay(1 - a, out)
    return out.astype(np.float32)


def blur_stage(y: np.ndarray, s: dict, key: str = "") -> np.ndarray:
    """Desenfocar fondo y/o Velocidad con el sujeto elegido (automático, persona, objeto o una máscara)."""
    import bokeh as BK
    subject, alpha = s.get("blur_subject") or "auto", None
    key = key.split("#")[0]           # el mismo sujeto en la vista y al exportar
    if subject == "mask":
        import masks as M
        ms = s.get("masks") or []
        i = int(s.get("blur_mask") or 0)
        if not 0 <= i < len(ms):
            return y
        alpha = M.build(ms[i], y, key)
    if s.get("bokeh"):
        y = BK.bokeh(y, float(s["bokeh"]), subject, key, alpha, float(s.get("bokeh_hl", 50)))
    if s.get("speed"):
        ang = None if s.get("speed_auto", True) else float(s.get("speed_angle", 0))
        y = BK.speed(y, float(s["speed"]), ang, float(s.get("speed_trail", 50)), subject, key, alpha)
    return y


BW_PRESET = "Del preset"  # B/N con la mezcla de grises y el virado que trae un preset, no uno de `engine.BW_STYLES`


def mono_settings(s: dict) -> dict:
    """Los ajustes con los que se revela un B/N «Del preset»: el color a cero, la luz de cada color según la «Mezcla
    B/N» (las luminancias del HSL) y la gradación encima, que es el virado (sepia, platino…). Los demás, tal cual."""
    if not s.get("bw") or s.get("bw_style") != BW_PRESET or s.get("splash"):
        return s
    out = dict(s, bw=False, saturation=-100, vibrance=0)
    for b, _, _ in HSL_BANDS:
        out.update({f"hsl_{b}_h": 0, f"hsl_{b}_s": 0})
    return out


def render(lin: np.ndarray, s: dict, seed: int = 0, crop: bool = True, key: str = "",
           show_mask: int | None = None, ai: bool = False, ppl: float | None = None, native: float | None = None,
           display: bool = False, out_space: str = CS.DEFAULT, box: tuple | None = None, small=None) -> np.ndarray:
    """Revelado completo. `lin`: sRGB lineal float32 (de engine.load_linear; sin recortar con `clip=False` si
    `s["ws"]` es un espacio amplio). Devuelve sRGB 0..1, o codificado en `out_space` (exportar, S7).
    `key` identifica la foto (caché de las máscaras de IA); `show_mask`: índice de máscara a superponer;
    `ai`: aplicar «Mejorar con IA» si está activo en `s` (lento: vista definitiva y exportar).
    `ppl`: lado largo de la foto entera a esta escala (por defecto, el de `lin`; una zona ampliada pasa el de la
    foto); `native`: lado largo del original (por defecto `ppl`): nitidez y ruido se calculan en sus píxeles, así
    la vista reducida se parece a la exportación. `display`: la foto ya viene revelada (JPEG, PNG, TIFF):
    `is_display(ruta)`. `box` = (x, y, ancho, alto de la foto): `lin` es solo ese trozo (`zone`), sin nada de
    `needs_whole`; `small()` = la foto entera reducida, revelada hasta las máscaras."""
    import masks as M
    mz = M.Zone(*box, small, key.split("#")[0]) if box else None
    s = mono_settings(dict(DEFAULTS, **s))
    if LN.active(s):  # corrección de lente (S4): viñeteo y aberración cromática, sobre el lineal de la foto entera
        lin = LN.lens_stage(lin, s)
    if source(s) == 2:  # como la cámara: la exposición, antes de su curva; lo demás, sobre la foto ya con su aspecto
        import camera_look
        low = max(0.0, -float(s["highlights"]) / 100)        # recuperar luces: parte, en el RAW
        lin = camera_look.base(lin, s["cam_look"], float(s["exposure"]), low)
        s, display = dict(s, exposure=0.0, cam_look=None, highlights=s["highlights"] * (0.5 if low else 1.0)), True
    if NF.flash_active(s):  # flash simulado y recuperación de luces del sujeto (night_fx), sobre el lineal
        lin = NF.flash_stage(lin, s, key.split("#")[0])
    ppl = float(ppl or max(lin.shape[:2]))
    scale = min(1.0, ppl / float(native or ppl))
    y = tone_stage(lin, s, ppl, scale, display)
    y = presence_stage(y, s)
    y = color_stage(y, s, out_space)
    y = detail_stage(y, s, scale, float(native or ppl))
    if s.get("masks"):
        y = M.apply_all(y, s["masks"], key, mz)
    if ai and s.get("ai"):
        y = ai_stage(y, s, key)
    if s.get("bokeh") or s.get("speed"):
        y = blur_stage(y, s, key)
    if NF.is_active(s):  # óptica y película (night_fx): aberración, halation, bloom, película caducada
        y = NF.film_stage(y, s, seed)
    if s.get("lut"):
        try:
            y = L.apply(y, s["lut"], s.get("lut_strength", 100) / 100.0)
        except Exception:
            pass
    if s.get("splash"):  # color selectivo: manda sobre el B/N de toda la foto
        y = splash_stage(y, s, seed, key, view=bool(s.get("_splash_view")))
    elif s["bw"]:
        y = E.bw_editorial(y, seed=seed, style=s.get("bw_style") or "Editorial")
    y = effects_stage(y, s, seed, key, box, mz)
    if show_mask is not None and 0 <= show_mask < len(s.get("masks") or []):
        y = M.overlay(M.build(s["masks"][show_mask], y, key), y)
    if geo_active(s):  # perspectiva, distorsión, aspecto, escala, desplazamiento (y el giro con ellos)
        y = geometry_stage(y, s)
    elif s["angle"]:
        y = E.rotate(y, s["angle"])
    if crop and s["crop"] != [0.0, 0.0, 1.0, 1.0]:
        hh, ww = y.shape[:2]
        y = _cut(y, fit_ratio(s["crop"], s.get("crop_ratio"), ww, hh))
    return np.clip(y, 0, 1).astype(np.float32)


# ------------------------------------------------------------------ geometría (S3): cámara virtual de perspective.py
GEO_KEYS = ("persp_v", "persp_h", "lens_dist", "persp_aspect", "persp_scale", "persp_x", "persp_y")
GEO_DEG = 0.4      # Vertical y Horizontal ±100 -> ±40° de cabeceo / guiñada de la cámara virtual. Vertical
#                    negativo abre lo de arriba (corrige edificios que «caen hacia atrás»), como en Lightroom
GEO_DIST = 0.3     # Distorsión ±100 -> distorsión de perspective.py ±30 (k1 ±0,3; + quita el barril)
GEO_OFFSET = 0.5   # Desplazamiento ±100 -> medio recorte
GEO_FILL = 1.0     # lo que queda fuera de la foto (escala < 100 o desplazada): blanco, como Lightroom


def geo_active(s: dict) -> bool:
    """¿Hay algo de geometría además del giro? (Solo con el giro se usa engine.rotate, como siempre.)"""
    for k in GEO_KEYS:
        d = DEFAULTS[k]
        try:
            if abs(float(s.get(k, d)) - d) > 1e-6:
                return True
        except (TypeError, ValueError):
            pass
    return False


def geo_params(s: dict) -> dict:
    """Ajustes de Studio -> parámetros de perspective.py (el giro va con ellos)."""
    s = dict(DEFAULTS, **s)
    return {"vertical": -float(s["persp_v"]) * GEO_DEG, "horizontal": float(s["persp_h"]) * GEO_DEG,
            "rotate": float(s["angle"] or 0), "distortion": float(s["lens_dist"]) * GEO_DIST,
            "aspect": float(s["persp_aspect"]), "scale": float(s["persp_scale"]),
            "focal35": float(s.get("persp_focal") or 0), "crop": "auto"}


def geo_rect(w: int, h: int, s: dict) -> tuple:
    """(homografía, (x0, y0, x1, y1)): el rectángulo de salida en el plano corregido, ya desplazado."""
    import perspective as PSP
    q = geo_params(s)
    H = PSP.matrix(w, h, q)
    x0, y0, x1, y1 = PSP.crop_rect(w, h, q)
    dx = -float(s.get("persp_x", 0) or 0) / 100 * GEO_OFFSET * (x1 - x0)  # + = la foto a la derecha
    dy = float(s.get("persp_y", 0) or 0) / 100 * GEO_OFFSET * (y1 - y0)   # + = la foto hacia arriba
    return H, (x0 + dx, y0 + dy, x1 + dx, y1 + dy)


def geo_size(w: int, h: int, s: dict) -> tuple:
    """Ancho y alto de la foto tras la geometría (antes del recorte), para la proporción del marco."""
    if geo_active(s):
        _, (x0, y0, x1, y1) = geo_rect(w, h, s)
        return max(1, int(round(x1 - x0))), max(1, int(round(y1 - y0)))
    x0, y0, x1, y1 = E._safe_rect(w, h, float(s.get("angle", 0) or 0))
    return max(1, x1 - x0), max(1, y1 - y0)


def _dist_src(xx: np.ndarray, yy: np.ndarray, w: int, h: int, k1: float):
    """Dónde leer en la foto cada punto de la foto sin distorsión (el modelo de perspective.py, Newton)."""
    r0 = math.hypot(w, h) / 2
    dx, dy = (xx - w / 2) / r0, (yy - h / 2) / r0
    ru = np.sqrt(dx * dx + dy * dy)
    r = ru.copy()
    for _ in range(6):            # r·(1 + k1·r²) = ru
        r -= (r * (1 + k1 * r * r) - ru) / (1 + 3 * k1 * r * r)
    f = np.where(ru > 1e-9, r / np.maximum(ru, 1e-9), 1.0)
    return (dx * f * r0 + w / 2).astype(np.float32), (dy * f * r0 + h / 2).astype(np.float32)


def _undistort(src: np.ndarray, w: int, h: int, k1: float, ox: float = 0, oy: float = 0, ow: int = 0,
               oh: int = 0, sx: float = 0, sy: float = 0) -> np.ndarray:
    """La zona (ox, oy, ow, oh) de la foto sin distorsión, leída de `src` (que empieza en sx, sy de la foto).
    Por franjas: con 61 MP los mapas enteros ocuparían más de 1 GB."""
    ow, oh = ow or w, oh or h
    out = np.empty((oh, ow) + src.shape[2:], np.float32)
    xs = np.arange(ow, dtype=np.float32) + ox
    for r0 in range(0, oh, 256):
        r1 = min(oh, r0 + 256)
        xx, yy = np.meshgrid(xs, np.arange(r0, r1, dtype=np.float32) + oy)
        mx, my = _dist_src(xx, yy, w, h, k1)
        out[r0:r1] = cv2.remap(src, mx - sx, my - sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                               borderValue=(GEO_FILL,) * 4)
    return out


def geometry_stage(y: np.ndarray, s: dict) -> np.ndarray:
    """Perspectiva vertical/horizontal, distorsión, aspecto, escala, desplazamiento y giro (perspective.py)."""
    h, w = y.shape[:2]
    H, (x0, y0, x1, y1) = geo_rect(w, h, s)
    k1 = geo_params(s)["distortion"] / 100
    src = _undistort(np.ascontiguousarray(y, np.float32), w, h, k1) if abs(k1) > 1e-9 else y
    cw, ch = max(1, int(round(x1 - x0))), max(1, int(round(y1 - y0)))
    M = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.0]]) @ H
    return cv2.warpPerspective(np.ascontiguousarray(src, np.float32), M, (cw, ch), flags=cv2.INTER_LANCZOS4,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=(GEO_FILL,) * 4)


def zone(lin_full: np.ndarray, s: dict, box_rot: tuple, path: str = "", seed: int | None = None,
         display: bool | None = None, lens_done: bool = False) -> np.ndarray:
    """Zona ampliada (0..1 de la foto ya girada/con su geometría, sin recortar) de una foto de Studio a resolución
    completa, con sus ajustes: la usan el zoom de Studio y el de la revisión de Events. `lin_full` = la foto entera
    en lineal; la lente se corrige antes en la foto entera (salvo `lens_done`), la geometría con `geo_region`."""
    import zoomview as Z
    s = dict(DEFAULTS, **s)
    if not lens_done and LN.active(s):
        lin_full = LN.lens_stage(lin_full, s)
    flat = dict(s, angle=0, crop=[0.0, 0.0, 1.0, 1.0], **{k: DEFAULTS[k] for k in (*GEO_KEYS, *LN.KEYS)})
    seed = seed_of(path) if seed is None else seed
    H, W = lin_full.shape[:2]
    ppl = max(H, W)
    disp = is_display(path) if display is None and path else bool(display)
    kw = dict(seed=seed, native=ppl, display=disp)
    lens = _sig({k: s.get(k) for k in LN.KEYS})      # `lin_full` ya la lleva: con otra lente es otra foto

    def small():
        """La foto entera a 2048 px, revelada hasta justo antes de las máscaras."""
        f = min(1.0, 2048 / ppl)
        lin = cv2.resize(lin_full, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else lin_full
        plain = {k: v for k, v in flat.items() if not k.startswith(_AI_AFTER)}
        return _kept("small", (path, id(lin_full), lens, _sig(plain)), lambda: render(lin, dict(plain, masks=[], ai=False),
                                                                             key=path + "#base", **kw))

    def dev(b):
        x0, y0, x1, y1 = b.box
        if needs_whole(s):
            full = _kept("whole", (path, id(lin_full), lens, _sig(flat)), lambda: render(
                lin_full, flat, key=path + "#full", ai=True, **kw).astype(np.float16))
            return full[y0:y1, x0:x1].astype(np.float32)
        p = int(ZONE_PAD * ppl)       # con lo de alrededor, para que la claridad y la nitidez no cambien en el borde
        a, c, e, g = max(0, x0 - p), max(0, y0 - p), min(W, x1 + p), min(H, y1 + p)
        y = render(lin_full[c:g, a:e], flat, key=path + "#zona", ai=True, ppl=ppl, box=(a, c, W, H), small=small, **kw)
        return y[y0 - c:y1 - c, x0 - a:x1 - a]
    at = _Box((H, W, 3))
    if geo_active(s):
        return geo_region(at, s, box_rot, dev)
    return Z.region(at, float(s.get("angle", 0)), box_rot, dev, E._safe_rect)


ZONE_PAD = 0.02          # margen que se revela alrededor de la zona ampliada (fracción del lado largo)
_KEPT: dict = {}
_KEPT_LOCK = threading.Lock()
_WANTED: dict = {}


class Superseded(Exception):
    """Ya se ha pedido otra más nueva."""


class _Box:
    """En lugar de la foto, para `zoomview.region` y `geo_region`: al pedirle un trozo dice cuál es (`box`)."""

    def __init__(self, shape, box=None):
        self.shape, self.box = shape, box

    def __getitem__(self, k):
        (y0, y1, _), (x0, x1, _) = (q.indices(n) for q, n in zip(k, self.shape))
        return _Box((y1 - y0, x1 - x0, 3), (x0, y0, x1, y1))


def _sig(s: dict) -> str:
    marks = ("rating", "flag", "label", "client", "_")
    return json.dumps({k: v for k, v in s.items() if not k.startswith(marks)}, sort_keys=True, default=str)


def _kept(what: str, sig: tuple, make):
    """Lo último de cada clase: al moverse por la foto ampliada no se revela otra vez. Si mientras esperaba su turno se ha
    pedido otra cosa (se sigue moviendo un control), esta ya no se revela: `Superseded`."""
    _WANTED[what] = sig
    with _KEPT_LOCK:
        if _WANTED.get(what) != sig:
            raise Superseded(what)
        if _KEPT.get(what, (None,))[0] != sig:
            _KEPT.pop(what, None)         # antes de hacer la nueva: con 61 MP no caben las dos
            _KEPT[what] = (sig, make())
        return _KEPT[what][1]


def drop_kept() -> None:
    """Suelta la foto entera guardada para ampliar (al cerrar Studio o cambiar de foto)."""
    with _KEPT_LOCK:
        _KEPT.clear()


def needs_whole(s: dict) -> bool:
    """¿Lleva algo que mira la foto entera (B/N, desenfoque de fondo, flash, película, textura)? Al ampliar se revela
    entera una vez y se recorta de ella, como al exportar."""
    return bool(s.get("bw") or s.get("splash") or s.get("bokeh") or s.get("speed") or NF.flash_active(s)
                or NF.is_active(s) or (s.get("film_texture") or "none") != "none")


def geo_region(lin_full: np.ndarray, s: dict, box: tuple, develop_fn, margin: int = 24) -> np.ndarray:
    """Como zoomview.region, con la geometría: revela solo lo que hace falta de la foto para la zona `box`
    (0..1 del rectángulo de salida) a resolución completa. `develop_fn(lin_zona)` revela sin geometría."""
    h, w = lin_full.shape[:2]
    H, (x0, y0, x1, y1) = geo_rect(w, h, s)
    k1 = geo_params(s)["distortion"] / 100
    u0, v0 = x0 + round(box[0] * (x1 - x0)), y0 + round(box[1] * (y1 - y0))
    u1, v1 = x0 + round(box[2] * (x1 - x0)), y0 + round(box[3] * (y1 - y0))
    ow, oh = max(1, int(round(u1 - u0))), max(1, int(round(v1 - v0)))
    t = np.linspace(0, 1, 9)
    edge = np.r_[np.c_[u0 + t * (u1 - u0), np.full(9, v0)], np.c_[u0 + t * (u1 - u0), np.full(9, v1)],
                 np.c_[np.full(9, u0), v0 + t * (v1 - v0)], np.c_[np.full(9, u1), v0 + t * (v1 - v0)]]
    p = np.c_[edge, np.ones(len(edge))] @ np.linalg.inv(H).T
    und = p[:, :2] / p[:, 2:3]  # la zona en la foto sin distorsión
    ux0, uy0 = np.floor(und.min(0)) - margin
    ux1, uy1 = np.ceil(und.max(0)) + margin
    ux0, uy0, ux1, uy1 = int(max(0, ux0)), int(max(0, uy0)), int(min(w, ux1)), int(min(h, uy1))
    if ux1 <= ux0 or uy1 <= uy0:
        return np.full((oh, ow, 3), GEO_FILL, np.float32)
    if abs(k1) > 1e-9:
        bx, by = _dist_src(np.array([ux0, ux1, ux0, ux1, (ux0 + ux1) / 2, (ux0 + ux1) / 2, ux0, ux1], np.float32),
                           np.array([uy0, uy0, uy1, uy1, uy0, uy1, (uy0 + uy1) / 2, (uy0 + uy1) / 2], np.float32),
                           w, h, k1)
        sx0, sy0 = int(max(0, np.floor(bx.min()) - margin)), int(max(0, np.floor(by.min()) - margin))
        sx1, sy1 = int(min(w, np.ceil(bx.max()) + margin)), int(min(h, np.ceil(by.max()) + margin))
    else:
        sx0, sy0, sx1, sy1 = ux0, uy0, ux1, uy1
    if sx1 <= sx0 or sy1 <= sy0:
        return np.full((oh, ow, 3), GEO_FILL, np.float32)
    dev = np.ascontiguousarray(develop_fn(lin_full[sy0:sy1, sx0:sx1]), np.float32)
    if abs(k1) > 1e-9:
        dev = _undistort(dev, w, h, k1, ux0, uy0, ux1 - ux0, uy1 - uy0, sx0, sy0)
        ox, oy = ux0, uy0
    else:
        ox, oy = sx0, sy0
    M = np.array([[1, 0, -u0], [0, 1, -v0], [0, 0, 1.0]]) @ H @ np.array([[1, 0, ox], [0, 1, oy], [0, 0, 1.0]])
    out = cv2.warpPerspective(dev, M, (ow, oh), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_CONSTANT,
                              borderValue=(GEO_FILL,) * 4)
    return np.clip(out, 0, 1)


def geo_auto(lin: np.ndarray, s: dict, mode: str) -> tuple[dict, str]:
    """«Upright»: propone giro, Vertical y Horizontal con perspective.auto (mode = level, vertical, full).
    Devuelve (ajustes que cambian, explicación); vacío si no hay una corrección clara."""
    import perspective as PSP
    f = 1024 / max(lin.shape[:2])
    small = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else lin
    r = PSP.auto(np.clip(small, 0, 1).astype(np.float32), mode, float(s.get("persp_focal") or 0))
    if not r.get("ok"):
        return {}, r.get("why", "")
    return {"angle": round(float(r["rotate"]), 2), "persp_v": float(round(-float(r["vertical"]) / GEO_DEG)),
            "persp_h": float(round(float(r["horizontal"]) / GEO_DEG))}, r.get("why", "")  # paso 1, como el regulador


def is_display(path: str) -> bool:
    """La foto ya viene revelada (JPEG, PNG, TIFF…, o un RAW del que solo se puede leer su JPEG incrustado)."""
    return not E.is_raw(path) or path in E.PREVIEW_ONLY


def native_long(path: str, fallback: int = 0) -> int:
    """Lado largo del original en píxeles, sin revelarlo (para que la vista y la exportación coincidan)."""
    try:
        if E.is_raw(path) and path not in E.PREVIEW_ONLY:
            import rawpy
            with rawpy.imread(path) as r:
                return int(max(r.sizes.width, r.sizes.height))
        from PIL import Image
        with Image.open(path) as im:
            return int(max(im.size))
    except Exception:
        return int(fallback)


def _cut(y: np.ndarray, rect) -> np.ndarray:
    x0, y0, x1, y1 = rect
    hh, ww = y.shape[:2]
    return y[int(y0 * hh):max(int(y0 * hh) + 1, int(y1 * hh)), int(x0 * ww):max(int(x0 * ww) + 1, int(x1 * ww))]


def fit_ratio(crop, name, w: int, h: int) -> list:
    """Recorte ajustado a su proporción exacta en píxeles de una foto w×h, sin salirse y con el mismo centro.

    El recorte se guarda en fracciones; si después cambia el giro, la foto girada cambia de proporción y el
    recorte dejaría de ser 4:5, 16:9… Solo toca proporciones «a:b» (Libre, Personalizado y Original se respetan).
    """
    crop = list(crop)
    if not name or ":" not in str(name) or w <= 0 or h <= 0:
        return crop
    try:
        a, b = str(name).split(":")
        v = float(a) / float(b)
    except ValueError:
        return crop
    x0, y0, x1, y1 = crop
    cw, ch = (x1 - x0) * w, (y1 - y0) * h
    if cw <= 0 or ch <= 0:
        return crop
    cur = cw / ch
    if abs(cur - 1 / v) < abs(cur - v):
        v = 1 / v  # la misma proporción en vertical
    if abs(cur - v) / v < 0.005:
        return crop
    nw, nh = (ch * v, ch) if cur > v else (cw, cw / v)
    cx, cy = (x0 + x1) / 2 * w, (y0 + y1) / 2 * h
    return [(cx - nw / 2) / w, (cy - nh / 2) / h, (cx + nw / 2) / w, (cy + nh / 2) / h]


def export_events(ph: E.Photo, s: dict, st: E.Settings, out_dir: str, version: str = "") -> list[str]:
    """Exporta una foto retocada en Studio igual que Events: su recorte de Studio en «Entrega/Color» (o en
    «Blanco y negro» si en Studio es B/N), los demás formatos en «Formatos» y la versión B/N en «Entrega»."""
    s = WB.ensure(LN.ensure(dict(s), ph.path), ph.path)  # perfil de lente y luz de la toma de esta foto (S4, S9)
    lin = load_for(ph.path, s, half=False, rebuild_highlights=True)
    full = render(lin, s, seed=seed_of(ph.path), crop=False, key=ph.path + "#full", ai=True,
                  display=is_display(ph.path))
    del lin
    H, W = full.shape[:2]
    exif = E.build_exif(ph, version) if st.keep_exif else b""
    own = s.get("crop_ratio") or "Original"
    main = _cut(full, fit_ratio(s["crop"], own, W, H))
    written = E.save_delivery(main, out_dir, ph.name, bool(s.get("bw")), st, exif)
    wanted = ["Original"] if st.export_original_ratio and s["crop"] != [0.0, 0.0, 1.0, 1.0] else []
    wanted += [r for r in st.ratios if r in ph.crops and r != own and r not in wanted]
    for r in wanted:
        rect = [0.0, 0.0, 1.0, 1.0] if r == "Original" else fit_ratio(ph.crops[r], r, W, H)
        tag = "original" if r == "Original" else E._tag(r)
        written += E.save_sizes(_cut(full, rect), os.path.join(out_dir, E.FORMATS_DIR, E._tag(r)),
                                f"{ph.name}_{tag}", st, exif)
    style = E.photo_bw_style(ph, st)
    if st.bw and not s.get("bw") and not st.style.get("bw") and style != E.BW_NONE:
        del full
        bw = E.bw_editorial(main, seed=ph.dhash & 0xFFFFFFFF, style=style)
        written += E.save_delivery(bw, out_dir, ph.name, True, st, exif, sharpen=False)
    return written


# ------------------------------------------------------------------ auto y puentes con Events

def auto_settings(ph: E.Photo, cam: bool = True) -> dict:
    """Ajuste automático de partida a partir del análisis de Events (exposición en caras, giro, recorte). `cam`: como la cámara, si
    esa foto lo admite (`camera_look.look_for`): su luz ya es la buena y los reguladores quedan a cero."""
    look = None
    if cam:
        import camera_look
        look = camera_look.look_for(ph.path, os.path.dirname(os.path.dirname(ph.preview_path)) if ph.preview_path else "")
    s = new_settings(exposure=0.0 if look else round(float(ph.ev), 2), angle=round(float(ph.angle), 1))
    if look:
        s["cam_look"] = look
    if ph.crops and ph.best in ph.crops:
        s["crop"] = list(ph.crops[ph.best])
        s["crop_ratio"] = ph.best
    if not look:
        s["highlights"] = -25 if ph.clipped > 0.01 else -10
        s["shadows"] = 15
    s["nr_luma"] = int(np.clip(ph.noise_y * 255 * 6, 0, 60)) if ph.noise_y else 15
    s["nr_color"] = 35
    return s


def from_style(base: dict, style: dict) -> dict:
    """Convierte un preset/estilo de Events en ajustes de Studio (aproximado)."""
    s = dict(base)
    sty = dict(S.BASE, **style)
    cam = style.get("cam")
    if s.get("cam_look") and cam:       # como lo hace EVENTS: del tipo de sesión, solo lo que cambia sobre el neutro
        sty["contrast"] = float(cam.get("contrast", sty["contrast"])) + float(sty["contrast"]) - float(cam.get("cal", sty["contrast"]))
        sty["saturation"] = float(sty["saturation"]) / S.BASE["saturation"]
    s["contrast"] = int(np.clip((sty["contrast"] - 0.28) * 250, -100, 100))
    s["saturation"] = int(np.clip((sty["saturation"] - 1.0) * 200, -100, 100))
    s["temp"] = int(np.clip(sty.get("warmth", 0) * 6, -100, 100))
    s["exposure"] = round(s["exposure"] + float(sty.get("ev_bias", 0)), 2)
    s["bw"] = bool(sty.get("bw"))
    return s


# ------------------------------------------------------------------ guardado

def settings_dir(folder: str) -> str:
    return os.path.join(folder, ".phootflow", "studio")


def settings_file(folder: str, photo_path: str, copy: int = 0) -> str:
    """Archivo de ajustes de la foto (`copy` = 0) o de una de sus copias virtuales (1, 2…; S6). Las copias van en
    `studio/copias/` para que quien recorre `studio/*.json` (Events, Portrait, la revisión) solo vea fotos."""
    base = os.path.basename(photo_path)
    if copy:
        return os.path.join(settings_dir(folder), "copias", f"{base}.{int(copy)}.json")
    return os.path.join(settings_dir(folder), base + ".json")


def load(folder: str, photo_path: str, copy: int = 0) -> dict | None:
    try:
        with open(settings_file(folder, photo_path, copy), encoding="utf-8") as f:
            return dict(DEFAULTS, **json.load(f))
    except (OSError, ValueError):
        return None


def only_marks(folder: str, photo_path: str) -> bool:
    """¿Solo está valorada (estrellas, marca, color, cliente), sin abrir aún en Studio?"""
    try:
        with open(settings_file(folder, photo_path), encoding="utf-8") as f:
            return set(json.load(f)) <= {"rating", "flag", "label", "client"}
    except (OSError, ValueError, TypeError):
        return False


def check_folder(folder: str) -> None:
    """La carpeta de la sesión, movida o en un disco desconectado, nunca se crea otra vez vacía."""
    if not os.path.isdir(folder):
        raise FileNotFoundError(2, "La carpeta de las fotos ya no está en su sitio", folder)


def _write_json(p: str, data) -> None:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


BACKUP_CFG: str | None = None   # la carpeta de datos de la vista (StudioView la pone): sin ella, no hay copia


def save(folder: str, photo_path: str, s: dict, copy: int = 0) -> None:
    check_folder(folder)
    p = settings_file(folder, photo_path, copy)
    _set_aside(p)
    _write_json(p, s)
    backup(folder, [p], "studio", BACKUP_CFG)


def _set_aside(p: str) -> None:
    """Un archivo de ajustes que no se lee (cortado o dañado) se aparta con otro nombre: no se escribe encima."""
    try:
        with open(p, encoding="utf-8") as f:
            json.load(f)
    except OSError:
        pass
    except ValueError:
        os.replace(p, p + ".dañado")


def backup(folder: str, paths, module: str, cfg_dir: str | None) -> None:
    """La copia de seguridad de la edición de una foto (`storage.hooks.after_save`), en la nube junto a su sesión:
    solo con la carpeta de datos de la ventana y si el usuario la eligió. Nunca falla."""
    if not cfg_dir:
        return
    try:
        import storage.hooks as SH
        SH.after_save(list(paths), module, cfg_dir=cfg_dir, base=folder,
                      project=os.path.basename(os.path.normpath(folder)))
    except Exception:  # noqa: BLE001
        pass


# --- copias virtuales (S6): otra edición de la misma foto, sin duplicar el archivo
def list_copies(folder: str, photo_path: str) -> list[int]:
    d = os.path.join(settings_dir(folder), "copias")
    base = os.path.basename(photo_path) + "."
    out = []
    try:
        for f in os.listdir(d):
            if f.startswith(base) and f.endswith(".json") and f[len(base):-5].isdigit():
                out.append(int(f[len(base):-5]))
    except OSError:
        pass
    return sorted(n for n in out if n > 0)


def new_copy(folder: str, photo_path: str, s: dict | None = None) -> int:
    """Crea una copia virtual con los ajustes `s` (por defecto, sin editar) y devuelve su número."""
    n = max(list_copies(folder, photo_path) or [0]) + 1
    save(folder, photo_path, copy.deepcopy(s) if s is not None else new_settings(), n)
    return n


def delete_copy(folder: str, photo_path: str, n: int) -> None:
    """Quita una copia virtual (solo sus ajustes y sus instantáneas: la foto no se toca)."""
    if n:
        for p in (settings_file(folder, photo_path, n), snapshots_file(folder, photo_path, n)):
            try:
                trash.remove(p)
            except OSError:
                pass


def copy_name(name: str, n: int) -> str:
    return f"{name} (copia {n})" if n else name


# --- instantáneas (S6): estados con nombre de una foto o copia, aparte del historial
def snapshots_file(folder: str, photo_path: str, copy: int = 0) -> str:
    base = os.path.basename(photo_path) + (f".{int(copy)}" if copy else "")
    return os.path.join(settings_dir(folder), "instantaneas", base + ".json")


def load_snapshots(folder: str, photo_path: str, copy: int = 0) -> list[dict]:
    """[{name, date, settings}], de la más antigua a la más nueva."""
    try:
        with open(snapshots_file(folder, photo_path, copy), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [d for d in data if isinstance(d, dict) and isinstance(d.get("settings"), dict)] \
        if isinstance(data, list) else []


def save_snapshots(folder: str, photo_path: str, snaps: list[dict], copy: int = 0) -> None:
    check_folder(folder)
    p = snapshots_file(folder, photo_path, copy)
    if snaps:
        _set_aside(p)
        _write_json(p, snaps)
    elif os.path.isfile(p):
        os.remove(p)


def add_snapshot(folder: str, photo_path: str, name: str, s: dict, copy: int = 0) -> list[dict]:
    """Guarda el estado `s` con un nombre (otro con el mismo nombre se sustituye)."""
    import datetime
    snaps = [x for x in load_snapshots(folder, photo_path, copy) if x.get("name") != name]
    snaps.append({"name": name, "date": datetime.datetime.now().isoformat(timespec="seconds"),
                  "settings": copy_settings(s)})
    save_snapshots(folder, photo_path, snaps, copy)
    return snaps


def copy_settings(s: dict) -> dict:
    """Los ajustes que guarda una instantánea: todo menos lo temporal de la vista (claves con «_»)."""
    import copy as _copy
    return {k: _copy.deepcopy(v) for k, v in s.items() if not k.startswith("_")}


def apply_snapshot(current: dict, snap: dict) -> dict:
    """Ajustes de la instantánea conservando la valoración de ahora (no es un ajuste) y lo de Events."""
    import ratings as RT
    out = dict(DEFAULTS, **copy.deepcopy(snap.get("settings") or {}))
    for k in (*RT.MARK_KEYS, "_events_override"):
        if k in current:
            out[k] = current[k]
    return out


def user_presets_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "presets_studio")


def list_presets(cfg_dir: str) -> dict[str, dict]:
    out = {}
    d = user_presets_dir(cfg_dir)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.endswith(".json"):
                try:
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        out[f[:-5]] = json.load(fh)
                except (OSError, ValueError):
                    pass
    return out


PRESET_KEYS_EXCLUDED = {"crop", "crop_ratio", "angle", "persp_v", "persp_h", "persp_x", "persp_y", "persp_focal", "lens_prof_data", "wb_asshot", "ws", "cam_look", "rating", "flag", "label", "client", "exposure", *AI_KEYS}


def _preset_file(cfg_dir: str, name: str) -> str:
    safe = "".join(c if c.isalnum() or c in " -_()" else "_" for c in name).strip() or "Preset"
    return os.path.join(user_presets_dir(cfg_dir), safe + ".json")


def save_preset(cfg_dir: str, name: str, s: dict, full: bool = True) -> str:
    """Guarda un preset propio. `full`: los ajustes completos de una foto (sin recorte, giro, exposición…);
    si no, solo las claves que trae `s` (p. ej. un preset de Lightroom importado)."""
    os.makedirs(user_presets_dir(cfg_dir), exist_ok=True)
    p = _preset_file(cfg_dir, name)
    data = {k: v for k, v in s.items() if k not in PRESET_KEYS_EXCLUDED} if full else dict(s)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return p


def preset_name_free(cfg_dir: str, name: str) -> str:
    """`name`, o «name (2)», «name (3)»… si ya existe."""
    out, n = name, 2
    while os.path.exists(_preset_file(cfg_dir, out)):
        out, n = f"{name} ({n})", n + 1
    return out


def delete_preset(cfg_dir: str, name: str) -> None:
    p = _preset_file(cfg_dir, name)
    if os.path.isfile(p):
        trash.remove(p)


def rename_preset(cfg_dir: str, old: str, new: str) -> str:
    """Cambia el nombre (no pisa otro que ya exista). Devuelve el nombre final."""
    src = _preset_file(cfg_dir, old)
    new = new.strip()
    if not new or new == old or not os.path.isfile(src):
        return old
    new = preset_name_free(cfg_dir, new)
    os.replace(src, _preset_file(cfg_dir, new))
    return new


def export_preset(cfg_dir: str, name: str, dest: str) -> None:
    import shutil
    shutil.copyfile(_preset_file(cfg_dir, name), dest)


# --- presets de Lightroom / Camera Raw (.xmp y .lrtemplate antiguos) -> ajustes de Studio
_LR_SIMPLE = {  # clave de Lightroom -> clave de Studio (misma escala)
    "PerspectiveVertical": "persp_v", "PerspectiveHorizontal": "persp_h", "PerspectiveAspect": "persp_aspect",
    "PerspectiveScale": "persp_scale", "PerspectiveX": "persp_x", "PerspectiveY": "persp_y",
    "LensManualDistortionAmount": "lens_dist",
    "Exposure2012": "exposure", "Contrast2012": "contrast", "Highlights2012": "highlights",
    "Shadows2012": "shadows", "Whites2012": "whites", "Blacks2012": "blacks", "Texture": "texture",
    "Clarity2012": "clarity", "Dehaze": "dehaze", "Vibrance": "vibrance", "Saturation": "saturation",
    "ParametricShadows": "curve_shadows", "ParametricDarks": "curve_darks", "ParametricLights": "curve_lights",
    "ParametricHighlights": "curve_highlights", "Sharpness": "sharpen", "SharpenRadius": "sharpen_radius",
    "SharpenDetail": "sharpen_detail", "SharpenEdgeMasking": "sharpen_mask",
    "LuminanceSmoothing": "nr_luma", "ColorNoiseReduction": "nr_color", "PostCropVignetteAmount": "vignette",
    "GrainAmount": "grain", "IncrementalTemperature": "temp", "IncrementalTint": "tint",
    "ShadowTint": "cal_shadow_tint", "RedHue": "cal_red_hue", "RedSaturation": "cal_red_sat",
    "GreenHue": "cal_green_hue", "GreenSaturation": "cal_green_sat", "BlueHue": "cal_blue_hue",
    "BlueSaturation": "cal_blue_sat",
    "ColorGradeShadowHue": "grade_sh_hue", "ColorGradeShadowSat": "grade_sh_sat",
    "ColorGradeMidtoneHue": "grade_mid_hue", "ColorGradeMidtoneSat": "grade_mid_sat",
    "ColorGradeHighlightHue": "grade_hi_hue", "ColorGradeHighlightSat": "grade_hi_sat",
    "ColorGradeBlending": "grade_blend", "ColorGradeBalance": "grade_balance",
    # gradación antigua (Dividir tonos), por si el preset no trae la nueva
    "SplitToningShadowHue": "grade_sh_hue", "SplitToningShadowSaturation": "grade_sh_sat",
    "SplitToningHighlightHue": "grade_hi_hue", "SplitToningHighlightSaturation": "grade_hi_sat",
    "SplitToningBalance": "grade_balance",
}
_LR_HSL = {"HueAdjustment": "h", "SaturationAdjustment": "s", "LuminanceAdjustment": "l"}
_LR_BANDS = {"Red": "red", "Orange": "orange", "Yellow": "yellow", "Green": "green", "Aqua": "aqua",
             "Blue": "blue", "Purple": "purple", "Magenta": "magenta"}
_RANGES = {c[0]: (c[2], c[3]) for _, ctrls in PANELS for c in ctrls}


_LR_CURVES = {"ToneCurvePV2012": "curve_pts", "ToneCurvePV2012Red": "curve_r", "ToneCurvePV2012Green": "curve_g",
              "ToneCurvePV2012Blue": "curve_b"}


def _lr_curve(text: str, name: str) -> list | None:
    """Curva de puntos de un preset: `<crs:Nombre><rdf:Seq><rdf:li>x, y</rdf:li>…` (.xmp) o
    `Nombre = { x, y, x, y, }` (.lrtemplate), de 0 a 255."""
    m = re.search(rf"<crs:{name}>(.*?)</crs:{name}>", text, re.S)
    if m:
        nums = [float(v) for li in re.findall(r"<rdf:li>([^<]*)</rdf:li>", m.group(1))
                for v in re.findall(r"-?[\d.]+", li)]
    else:
        m = re.search(rf"\b{name}\s*=\s*\{{([^}}]*)\}}", text)
        if not m:
            return None
        nums = [float(v) for v in re.findall(r"-?[\d.]+", m.group(1))]
    if len(nums) < 4:
        return None
    return clean_points([[nums[i] / 255, nums[i + 1] / 255] for i in range(0, len(nums) - 1, 2)])


_LR_PLAIN_LOOKS = ("Adobe Color", "Adobe Standard", "Adobe Monochrome", "Adobe Standard B&W")  # los de siempre
_LR_META = {"ProcessVersion", "Version", "Amount", "CompatibleVersion", "HasSettings", "HasCrop", "AlreadyApplied"}
# lo que no hace nada si el ajuste del que depende está a cero
_LR_NEEDS = {"PostCropVignette": "PostCropVignetteAmount", "Grain": "GrainAmount",
             "ColorNoiseReduction": "ColorNoiseReduction", "LuminanceNoiseReduction": "LuminanceSmoothing",
             "DefringePurple": "DefringePurpleAmount", "DefringeGreen": "DefringeGreenAmount",
             "VignetteMidpoint": "VignetteAmount"}
_LR_USUAL = {"PostCropVignetteMidpoint": 50, "PostCropVignetteFeather": 50, "PostCropVignetteStyle": 1, "GrainSize": 25,
             "GrainFrequency": 50, "GrainRoughness": 50, "ColorNoiseReductionDetail": 50,
             "ColorNoiseReductionSmoothness": 50, "LuminanceNoiseReductionDetail": 50, "ParametricShadowSplit": 25,
             "ParametricMidtoneSplit": 50, "ParametricHighlightSplit": 75}
_LR_WORDS = (("PostCropVignette", "la forma de la viñeta"), ("Vignette", "la viñeta de la lente"),
             ("GrainSize", "el tamaño del grano"), ("Grain", "la rugosidad del grano"),
             ("ColorNoise", "el detalle del ruido de color"), ("LuminanceNoise", "el detalle del ruido"),
             ("Parametric", "los cortes de la curva por zonas"), ("Defringe", "quitar los bordes de color"),
             ("AutoLateralCA", "la aberración cromática automática"), ("LensProfile", "la corrección de lente"),
             ("Perspective", "enderezar la perspectiva"), ("Crop", "el recorte"),
             ("ColorGradeGlobal", "el tono de color general"), ("ColorGrade", "la luz del tono de color"))


def _lr_float(v) -> float | None:
    try:
        return float(str(v).replace("+", ""))
    except ValueError:
        return None


def _lr_moot(k: str, v: str, vals: dict) -> bool:
    """¿Este ajuste sin equivalente no cambia nada? (versión del proceso, valor de fábrica o de algo que está a cero;
    la mezcla de grises va con el B/N y en color no hace nada)."""
    x = _lr_float(v)
    if x is None or k in _LR_META or x == _LR_USUAL.get(k, 0) or k.startswith("GrayMixer"):
        return True
    for pre, need in _LR_NEEDS.items():
        if k.startswith(pre) and k != need:
            return not _lr_float(vals.get(need))
    return False


def _lr_label(k: str) -> str:
    return next((w for pre, w in _LR_WORDS if k.startswith(pre)), f"«{k}»")


def lightroom_to_settings(text: str) -> tuple[dict, str, int]:
    """Lee un preset de Lightroom (.xmp o .lrtemplate). Devuelve (ajustes de Studio, nombre, ajustes que
    no tienen equivalente y se ignoran: un número, con cuáles en `.names`). Solo trae lo que el preset fija, como en
    Lightroom. Un B/N con mezcla de grises o virado llega como «Del preset» (`BW_PRESET`)."""
    import lr_masks as LRM
    local, looks = text, re.findall(r"<crs:Look>(.*?)</crs:Look>", text, re.S)
    text = re.sub(r"<crs:Look>.*?</crs:Look>", "", text, flags=re.S)  # el perfil: su nombre y su curva no son del preset
    flat = LRM.strip(text)  # sin las correcciones locales: sus crs: no son ajustes globales
    vals: dict[str, str] = {}
    for k, v in re.findall(r'crs:(\w+)="([^"]*)"', flat):  # atributos
        vals.setdefault(k, v)
    for k, v in re.findall(r"<crs:(\w+)>([^<]*)</crs:\1>", flat):  # elementos
        vals.setdefault(k, v.strip())
    if not vals and "settings" in text:  # .lrtemplate (Lua): Exposure2012 = 0.5,
        for k, v in re.findall(r"\b([A-Z]\w+)\s*=\s*(-?[\d.]+|true|false)\b", text):
            vals.setdefault(k, v)
    name = ""
    m = re.search(r"<crs:Name>.*?<rdf:li[^>]*>([^<]+)</rdf:li>", text, re.S) or \
        re.search(r'crs:Name="([^"]+)"', text) or re.search(r'\btitle\s*=\s*"([^"]+)"', text)
    if m:
        name = m.group(1).strip()
    out: dict = {}
    ignored = 0
    lost: list[str] = []
    for look in looks:
        m = re.search(r'crs:Name="([^"]+)"', look) or re.search(r"<crs:Name>([^<]+)</crs:Name>", look)
        if m and m.group(1).strip() not in _LR_PLAIN_LOOKS:
            ignored += 1
            lost.append(f"el perfil de color «{m.group(1).strip()}»")
    for lr, key in _LR_CURVES.items():  # curvas de puntos (0..255) -> 0..1
        pts = _lr_curve(text, lr)
        if pts and not is_identity(pts):
            out[key] = pts
    for k, v in vals.items():
        key = _LR_SIMPLE.get(k)
        if key is None:
            for pre, ch in _LR_HSL.items():
                if k.startswith(pre) and k[len(pre):] in _LR_BANDS:
                    key = f"hsl_{_LR_BANDS[k[len(pre):]]}_{ch}"
        if key is None:
            if k == "ConvertToGrayscale":
                out["bw"] = v.lower() == "true"
            elif k in ("Temperature", "Tint") and re.fullmatch(r"-?\+?[\d.]+", v):
                x = float(v.replace("+", ""))  # absolutos (RAW): se pasan desde la luz de cada toma (wb_abs)
                if k == "Temperature" and WB.K_MIN <= x <= WB.K_MAX:
                    out["wb_k"] = round(x)
                elif k == "Tint":
                    out["wb_tint"] = round(max(-150.0, min(150.0, x)), 1)
            elif not _lr_moot(k, v, vals):
                ignored += 1
                lost.append(_lr_label(k))
            continue
        if key.startswith("grade_") and key in out and k.startswith("SplitToning"):
            continue  # manda la gradación de color nueva
        try:
            x = float(v.replace("+", ""))
        except ValueError:
            continue
        lo, hi = _RANGES.get(key, (-100, 100))
        out[key] = round(min(max(x, lo), hi), 3)
    if out.get("bw"):
        mix = {b: _lr_float(vals.get("GrayMixer" + lr)) for lr, b in _LR_BANDS.items()}
        if any(x is not None for x in mix.values()):  # manda la mezcla de grises; la luminancia del color no cuenta
            out.update({f"hsl_{b}_l": min(max(x or 0.0, -100), 100) for b, x in mix.items()})
        if any(mix.values()) or any(out.get(k) for k in ("grade_sh_sat", "grade_mid_sat", "grade_hi_sat")):
            out["bw_style"] = BW_PRESET
    lm, lign, _approx = LRM.parse(local)
    if lm:
        out["masks"] = lm
    return out, name, LRM.Ignored(ignored + lign, lost + list(lign.names))


def merge_preset(s: dict, preset: dict) -> dict:
    """Los ajustes `s` con un preset encima. Sus máscaras se **añaden** a las de la foto, como en Lightroom; el resto
    sustituye. Devuelve otro dict."""
    import copy as _copy
    out = dict(s, **_copy.deepcopy({k: v for k, v in preset.items() if k != "masks"}))
    if preset.get("masks"):
        out["masks"] = list(s.get("masks") or []) + _copy.deepcopy(preset["masks"])
    return out


def import_preset_file(cfg_dir: str, path: str) -> tuple[str, int]:
    """Importa un preset (.json propio, .xmp de Lightroom/Camera Raw o .lrtemplate) a «Mis presets».
    Devuelve (nombre, ajustes ignorados). ValueError si no se reconoce."""
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    base = os.path.splitext(os.path.basename(path))[0]
    if path.lower().endswith(".json"):
        data = json.loads(text)
        if not isinstance(data, dict) or not (set(data) & set(DEFAULTS)):
            raise ValueError(f"{os.path.basename(path)}: no es un preset de PhootFlow")
        data = {k: v for k, v in data.items() if k in DEFAULTS}
        name, ignored = base, 0
    else:
        data, name, ignored = lightroom_to_settings(text)
        if not data:
            raise ValueError(f"{os.path.basename(path)}: no tiene ajustes que PhootFlow entienda")
        name = name or base
    name = preset_name_free(cfg_dir, name)
    save_preset(cfg_dir, name, data, full=False)
    return name, ignored


def export(photo_path: str, s: dict, out_path: str, quality: int = 95, long_side: int | None = None,
           upscale: float = 1.0, progress=None, out_space: str = CS.DEFAULT) -> str:
    """Revela y guarda. `upscale` > 1 amplía con IA (Real-ESRGAN, fx_engine) para copias grandes.
    `out_space` (S7): espacio de color del archivo, con su ICC incrustado; .tif = TIFF de 16 bits."""
    s = WB.ensure(LN.ensure(dict(s), photo_path), photo_path)  # perfil de lente y luz de la toma (S4, S9)
    out_space = CS.valid(out_space, output=True)
    lin = load_for(photo_path, s, half=False, rebuild_highlights=True)
    img = render(lin, s, seed=seed_of(photo_path), key=photo_path + "#full", ai=True,
                 display=is_display(photo_path), out_space=out_space)
    if upscale and upscale > 1:
        import fx_engine as FX
        if not FX.upscaler_ready():
            FX.ensure_upscaler()
        img = FX.upscale(np.clip(img, 0, 1).astype(np.float32), upscale, True, progress)
    if long_side and max(img.shape[:2]) > long_side:
        f = long_side / max(img.shape[:2])
        img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    ph = E.Photo(path=photo_path, name=os.path.splitext(os.path.basename(photo_path))[0])
    E.read_meta(ph)
    if out_space == CS.DEFAULT and not out_path.lower().endswith((".tif", ".tiff")):
        E._save(np.clip(img, 0, 1), out_path, quality, E.build_exif(ph, "studio"))
    else:
        CS.save(img, out_path, out_space, quality, E.build_exif(ph, "studio"))
    return out_path
