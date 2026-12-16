"""Fondos de estudio procedurales y sombra de contacto (sin Qt).

Motor común: lo usa la capa `background` de EDITS en modo «replace» (sustituir el fondo) y, a través de ella,
PORTRAIT STUDIO; Graphics o Fashion pueden pintar con él. Nada generativo: papel de estudio, degradados, foco de
luz y un fondo pintado a la antigua (manchas de baja frecuencia), todo calculado y repetible con la misma semilla.

    bg = render("paper", h, w, {"color": "#7d7f86"}, seed=3)         # float32 0..1, (h, w, 3), sRGB
    out = compose(img, alpha, bg, shadow=40, match=30)               # el sujeto encima, sombra en el suelo

Parámetros (todos opcionales; lo que falta = `DEFAULTS[kind]`):
- paper    color, vignette (0..100), floor (0..100: el papel curva hacia el suelo y se aclara), grain (0..100)
- gradient color, color2, angle (grados; 90 = de arriba abajo), vignette, grain
- spot     color (fondo), color2 (foco), x, y (0..1), size (0..100), vignette, grain
- painted  color, color2, scale (0..100: tamaño de las manchas), vignette, grain
- solid    color
"""
from __future__ import annotations

import numpy as np

KINDS = {"paper": "Papel de estudio", "gradient": "Degradado", "spot": "Foco de luz", "painted": "Pintado",
         "solid": "Color liso"}
DEFAULTS = {
    "paper": {"color": "#8a8c92", "vignette": 45, "floor": 35, "grain": 15},
    "gradient": {"color": "#3a3f4a", "color2": "#121419", "angle": 90, "vignette": 25, "grain": 10},
    "spot": {"color": "#1b1d22", "color2": "#6d7078", "x": 0.5, "y": 0.38, "size": 55, "vignette": 30,
             "grain": 12},
    "painted": {"color": "#4a4740", "color2": "#26241f", "scale": 55, "vignette": 50, "grain": 20},
    "solid": {"color": "#ffffff"},
}
PRESETS = {   # puntos de partida con nombre (datos; la vista los ofrece)
    "gris_estudio": ("Gris de estudio", "paper", {"color": "#8a8c92"}),
    "blanco": ("Blanco infinito", "paper", {"color": "#f2f2f0", "vignette": 15, "floor": 20, "grain": 5}),
    "negro": ("Negro", "spot", {"color": "#0b0c0e", "color2": "#26282d", "size": 45}),
    "corporativo": ("Corporativo azul", "gradient", {"color": "#4b5d78", "color2": "#1d2533"}),
    "calido": ("Cálido", "spot", {"color": "#3b2a22", "color2": "#a67a5c", "size": 60}),
    "old_master": ("Pintado (old master)", "painted", {}),
}


def _hex(c: str) -> np.ndarray:
    c = str(c or "#000000").lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0
    except ValueError:
        return np.zeros(3, np.float32)


def params(kind: str, p: dict | None = None) -> dict:
    if kind not in DEFAULTS:
        raise ValueError(f"Fondo desconocido: {kind}")
    return dict(DEFAULTS[kind], **{k: v for k, v in (p or {}).items() if k in DEFAULTS[kind]})


def _noise(h: int, w: int, scale_px: float, rng: np.random.Generator) -> np.ndarray:
    """Ruido suave de baja frecuencia en [-1, 1] (manchas del tamaño de `scale_px`)."""
    import cv2
    gh, gw = max(2, int(h / max(scale_px, 1)) + 2), max(2, int(w / max(scale_px, 1)) + 2)
    n = rng.standard_normal((gh, gw)).astype(np.float32)
    n = cv2.resize(n, (w, h), interpolation=cv2.INTER_CUBIC)
    n = cv2.GaussianBlur(n, (0, 0), max(1.0, scale_px * 0.25))
    return n / (np.abs(n).max() + 1e-6)


def render(kind: str, h: int, w: int, p: dict | None = None, seed: int = 0) -> np.ndarray:
    """El fondo a (h, w), float32 sRGB 0..1."""
    p = params(kind, p)
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / max(w - 1, 1), yy / max(h - 1, 1)
    c1 = _hex(p["color"])
    if kind == "solid":
        return np.broadcast_to(c1, (h, w, 3)).astype(np.float32).copy()
    if kind == "paper":
        # luz de arriba que cae suave; el papel que curva hacia el suelo se aclara un poco abajo
        light = 1.06 - 0.12 * v
        f = float(p["floor"]) / 100.0
        light += f * 0.18 * np.clip((v - 0.72) / 0.28, 0, 1) ** 2
        bg = c1[None, None, :] * light[..., None]
    elif kind == "gradient":
        a = np.radians(float(p["angle"]))
        t = (u - 0.5) * np.cos(a) + (v - 0.5) * np.sin(a)
        t = np.clip(t / (abs(np.cos(a)) * 0.5 + abs(np.sin(a)) * 0.5 + 1e-6) * 0.5 + 0.5, 0, 1)
        t = t * t * (3 - 2 * t)
        bg = c1[None, None, :] * (1 - t[..., None]) + _hex(p["color2"])[None, None, :] * t[..., None]
    elif kind == "spot":
        r = max(0.05, float(p["size"]) / 100.0) * 0.9
        d = np.hypot((u - float(p["x"])) * w / max(h, w), (v - float(p["y"])) * h / max(h, w)) / r
        t = np.exp(-d * d * 1.6)[..., None]
        bg = c1[None, None, :] * (1 - t) + _hex(p["color2"])[None, None, :] * t
    else:   # painted: dos tonos mezclados en manchas grandes, con algo de luz arriba a un lado
        sc = (0.04 + float(p["scale"]) / 100.0 * 0.22) * max(h, w)
        n = 0.5 + 0.5 * (0.7 * _noise(h, w, sc, rng) + 0.3 * _noise(h, w, sc * 0.35, rng))
        lift = np.exp(-(((u - 0.35) / 0.55) ** 2 + ((v - 0.3) / 0.6) ** 2))
        t = np.clip(n * 0.75 + lift * 0.35, 0, 1)[..., None]
        bg = _hex(p["color2"])[None, None, :] * (1 - t) + c1[None, None, :] * t
    vig = float(p.get("vignette", 0)) / 100.0
    if vig:
        d = np.hypot((u - 0.5) * 1.15, (v - 0.45))
        bg = bg * (1 - vig * 0.55 * np.clip(d / 0.75, 0, 1) ** 2)[..., None]
    gr = float(p.get("grain", 0)) / 100.0
    if gr:
        bg = bg + rng.standard_normal((h, w, 1)).astype(np.float32) * gr * 0.012
    return np.clip(bg, 0, 1).astype(np.float32)


def contact_shadow(alpha: np.ndarray, strength: float = 40, softness: float = 50) -> np.ndarray:
    """Sombra del sujeto en el fondo (0 = nada, 1 = negro): la silueta, algo más abajo y difuminada, más fuerte
    cerca de donde el sujeto toca el borde inferior. `strength` y `softness` 0..100."""
    import cv2
    a = np.ascontiguousarray(alpha, dtype=np.float32)
    h, w = a.shape[:2]
    if strength <= 0 or a.max() <= 0:
        return np.zeros((h, w), np.float32)
    side = max(h, w)
    dy = int(round(side * 0.012))
    m = np.zeros_like(a)
    m[dy:] = a[:h - dy] if dy else a
    sig = max(1.0, side * (0.004 + float(softness) / 100.0 * 0.03))
    s = cv2.GaussianBlur(m, (0, 0), sig)
    rows = np.where(a.max(axis=1) > 0.5)[0]
    if rows.size:   # cerca de la base del sujeto la sombra pesa más (sombra de contacto)
        y_base = rows.max()
        yy = np.arange(h, dtype=np.float32)[:, None]
        near = np.exp(-np.maximum(0, y_base - yy) / (side * 0.18))
        s = s * (0.45 + 0.55 * near)
    return np.clip(s * float(strength) / 100.0 * 0.85, 0, 0.9) * (1 - a)


def match_light(bg: np.ndarray, img: np.ndarray, alpha: np.ndarray, amount: float = 30) -> np.ndarray:
    """Acerca la luz y el color medios del fondo nuevo a los del fondo de la foto (que el sujeto no parezca
    pegado). `amount` 0..100; no cambia el dibujo del fondo, solo su nivel y su tinte."""
    t = float(amount) / 100.0
    w = (1 - np.asarray(alpha, np.float32))[..., None]
    if t <= 0 or w.sum() < 16:
        return bg
    old = (img * w).sum(axis=(0, 1)) / w.sum()
    new = bg.reshape(-1, 3).mean(axis=0)
    gain = (old + 1e-3) / (new + 1e-3)
    gain = np.clip(gain / max(1e-3, float(np.dot(gain, [0.2126, 0.7152, 0.0722]))) *
                   np.clip(float(np.dot(old, [0.2126, 0.7152, 0.0722])) /
                           max(1e-3, float(np.dot(new, [0.2126, 0.7152, 0.0722]))), 0.5, 2.0), 0.4, 2.5)
    return np.clip(bg * (1 - t + t * gain[None, None, :]), 0, 1).astype(np.float32)


def compose(img: np.ndarray, alpha: np.ndarray, bg: np.ndarray, shadow: float = 40, softness: float = 50,
            match: float = 0) -> np.ndarray:
    """El sujeto (`alpha`) sobre `bg`, con sombra de contacto y, si `match`, la luz del fondo adaptada."""
    a = np.clip(np.asarray(alpha, np.float32), 0, 1)
    bg = match_light(bg, img, a, match) if match else bg
    sh = contact_shadow(a, shadow, softness)[..., None]
    bg = bg * (1 - sh)
    a3 = a[..., None]
    return np.clip(img[..., :3] * a3 + bg * (1 - a3), 0, 1).astype(np.float32)
