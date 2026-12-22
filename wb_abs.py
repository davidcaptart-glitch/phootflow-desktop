"""Temperatura y matiz **absolutos** de Lightroom (S9): `crs:Temperature` (K) y `crs:Tint` de los presets de RAW.

Studio trabaja en relativo al «como se disparó» (`temp`/`tint` −100..100). Un preset de Lightroom con
`Temperature="5200"` quiere decir «la luz era de 5200 K»: aquí se guarda tal cual (`wb_k`, `wb_tint`) y, al revelar,
se pasa de la luz de la toma (`as_shot`: la temperatura del neutro de la cámara con su DCP, como Camera Raw) a esa,
con la adaptación de von Kries en sRGB lineal entre los blancos del locus de Planck. Lo de la toma se guarda con la
foto (`wb_asshot` = {for, k}); `ensure` lo rehace si los ajustes vienen de otra foto, como el perfil de lente.

Sin RAW o sin perfil DCP de la cámara no se sabe la temperatura de la toma: se toma `DEFAULT_K` (luz de día).
El matiz absoluto se aplica como desplazamiento verde–magenta sobre el de la toma (Camera Raw: ±150).
"""
from __future__ import annotations

import os

import numpy as np

KEYS = ("wb_k", "wb_tint", "wb_asshot")
DEFAULTS = {"wb_k": 0, "wb_tint": 0.0, "wb_asshot": None}
DEFAULT_K = 5500.0
K_MIN, K_MAX = 2000.0, 50000.0

_XYZ_TO_SRGB = np.array([[3.2404542, -1.5371385, -0.4985314],
                         [-0.9692660, 1.8760108, 0.0415560],
                         [0.0556434, -0.2040259, 1.0572252]])


def planck_xy(k: float) -> tuple[float, float]:
    """xy del locus de Planck (aproximación de Kim et al., 1667–25000 K)."""
    t = float(np.clip(k, 1667.0, 25000.0))
    if t <= 4000:
        x = -0.2661239e9 / t ** 3 - 0.2343589e6 / t ** 2 + 0.8776956e3 / t + 0.179910
    else:
        x = -3.0258469e9 / t ** 3 + 2.1070379e6 / t ** 2 + 0.2226347e3 / t + 0.240390
    if t <= 2222:
        y = -1.1063814 * x ** 3 - 1.34811020 * x ** 2 + 2.18555832 * x - 0.20219683
    elif t <= 4000:
        y = -0.9549476 * x ** 3 - 1.37418593 * x ** 2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x ** 3 - 5.87338670 * x ** 2 + 3.75112997 * x - 0.37001483
    return x, y


def white_rgb(k: float) -> np.ndarray:
    """El blanco de una luz de `k` kelvin en sRGB lineal (Y = 1)."""
    x, y = planck_xy(k)
    xyz = np.array([x / y, 1.0, (1 - x - y) / y])
    return np.maximum(_XYZ_TO_SRGB @ xyz, 1e-6)


def gains(asshot_k: float, target_k: float, tint: float = 0.0) -> np.ndarray:
    """Multiplicadores RGB lineales para pasar del blanco de la toma al de `target_k` (+ matiz absoluto), con la
    luminancia de siempre (como `studio_engine._wb_gains`)."""
    g = white_rgb(asshot_k) / white_rgb(target_k)
    if tint:
        g = g * np.array([1.0, 2 ** (-0.30 * float(tint) / 150.0), 1.0])
    g = g.astype(np.float32)
    return g / (0.2126 * g[0] + 0.7152 * g[1] + 0.0722 * g[2])


def active(s: dict) -> bool:
    try:
        return float(s.get("wb_k") or 0) > 0
    except (TypeError, ValueError):
        return False


def stage_gains(s: dict) -> np.ndarray | None:
    """Los multiplicadores de los ajustes `s` (None si no hay temperatura absoluta)."""
    if not active(s):
        return None
    k = float(np.clip(float(s["wb_k"]), K_MIN, K_MAX))
    shot = s.get("wb_asshot") if isinstance(s.get("wb_asshot"), dict) else {}
    k0 = float(shot.get("k") or DEFAULT_K)
    return gains(k0, k, float(s.get("wb_tint") or 0))


def as_shot(path: str) -> tuple[float, str]:
    """(temperatura de la toma en K, de dónde sale). Del neutro de la cámara con su DCP; si no, `DEFAULT_K`."""
    import engine as E
    if not E.is_raw(path):
        return DEFAULT_K, "La foto no es un RAW: se toma luz de día."
    try:
        import dcp
        import rawpy
        pr = E.camera_profile_for(path, dcp.AUTO)
        if pr is None:
            return DEFAULT_K, "Sin perfil de la cámara instalado: se toma luz de día."
        with rawpy.imread(path) as r:
            mul = np.asarray(r.camera_whitebalance, float)[:3]
        if not np.all(mul > 0):
            return DEFAULT_K, "La foto no dice su balance de blancos: se toma luz de día."
        neutral = 1.0 / mul
        return float(dcp.white_temp(pr, neutral / neutral.max())), "Temperatura de la toma (perfil de la cámara)."
    except Exception:
        return DEFAULT_K, "No se pudo leer la temperatura de la toma: se toma luz de día."


def ensure(s: dict, photo_path: str) -> dict:
    """Con temperatura absoluta, `wb_asshot` es el de esta foto. Devuelve `s` (cambiado en su sitio)."""
    if active(s):
        shot = s.get("wb_asshot")
        if not isinstance(shot, dict) or shot.get("for") != os.path.basename(photo_path):
            k, why = as_shot(photo_path)
            s["wb_asshot"] = {"for": os.path.basename(photo_path), "k": round(k, 1), "why": why}
    return s
