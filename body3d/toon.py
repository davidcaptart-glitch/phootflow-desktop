"""Las proporciones de un personaje de cómic en el cuerpo común (D-387; numpy, sin Qt).

    F.figure({"sex": "female", "toon": {"head": 1.4, "upper_arm": 1.6}})      # cuántas veces lo de una persona

El mismo cuerpo, con otras medidas: la malla, el esqueleto, los pesos y la prenda base son los de siempre, así que las posturas valen tal
cual y lo colocado en la piel (un tatuaje) o encima (una prenda) sigue en su sitio. Cada hueso estira lo suyo, y entre dos huesos la piel
se reparte con los pesos del esqueleto. La altura pedida no cambia: el cuerpo entero se ajusta a ella.

**Sigue siendo una persona adulta**, dibujada con la cabeza grande: con menos de `HEADS` cabezas de alto o con piernas cortas no se hace, y
siempre va vestida (`wear.model` no lo da sin la prenda)."""
from __future__ import annotations

import math

import numpy as np

HEADS = 4.3                                  # cabezas de alto, como poco: menos es un muñeco
LEGS = 0.36                                  # lo que miden las piernas, como poco, en partes de la altura
# parte: (nombre, mínimo, máximo), en veces lo de una persona
PARTS = {"head": ("Cabeza", .8, 1.9), "neck": ("Cuello", .5, 2.2), "shoulders": ("Hombros", .7, 1.9), "hips": ("Caderas", .7, 1.8),
         "trunk": ("Tronco", .7, 1.4), "upper_arm": ("Brazos", .7, 2.0), "forearm": ("Antebrazos", .7, 2.0), "hand": ("Manos", .7, 1.6),
         "thigh": ("Muslos", .7, 1.5), "calf": ("Piernas", .7, 1.5), "foot": ("Pies", .7, 1.6),
         "arm_thick": ("Grosor de los brazos", .6, 1.4), "leg_thick": ("Grosor de las piernas", .6, 1.4)}


def clean(t) -> dict:
    """Solo las partes que cambian, dentro de sus límites."""
    out = {}
    for k, v in (t if isinstance(t, dict) else {}).items():
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if k in PARTS and math.isfinite(v):
            v = round(min(max(v, PARTS[k][1]), PARTS[k][2]), 4)
            if abs(v - 1) > 1e-4:
                out[k] = v
    return out


def _along(d: np.ndarray, long: float, wide: float) -> np.ndarray:
    """Estira `long` veces en la dirección `d` y `wide` de grosor."""
    d = d / max(float(np.linalg.norm(d)), 1e-9)
    return wide * np.eye(3) + (long - wide) * np.outer(d, d)


def apply(f, t: dict) -> np.ndarray:
    """Los puntos de la figura `f` (de pie, en su postura de partida) con esas proporciones, sin ajustar aún la altura."""
    from body3d.pose import _weights
    g = {k: 1.0 for k in PARTS} | clean(t)
    bones = f.base.bones
    at = {b: f.joint(b) for b in bones}
    # el tronco se ensancha menos que los hombros y las caderas: el resto lo ponen la clavícula y la pelvis
    top, low = 1 + .55 * (g["shoulders"] - 1), 1 + .45 * (g["hips"] - 1)
    waist = min(top, low, 1.0) * .5 + .25 * (top + low)
    trunk = {b: np.diag([x, g["trunk"], 1 + .4 * (x - 1)]) for b, x in
             (("root", low), ("spine05", low), ("spine04", waist), ("spine03", (waist + top) / 2), ("spine02", top), ("spine01", top))}

    def shoulder(s):
        """Lo que le toca a la clavícula para dejar el hombro en su sitio."""
        a, b = abs(at["clavicle." + s][0]), abs(at["upperarm01." + s][0])
        return np.diag([(b * g["shoulders"] - a * top) / (b - a), g["trunk"], 1.0])

    def own(b):
        """Cómo estira ese hueso, o None: igual que del que cuelga."""
        if b in trunk:
            return trunk[b]
        stem, _d, s = b.partition(".")
        if stem in ("neck01", "neck02", "neck03"):
            i = int(stem[-1])
            w = 1 + (g["head"] - 1) * .25 * i / 3
            return _along(at["head"] - at["neck01"], g["neck"], w)
        if b == "head":
            return np.eye(3) * g["head"]
        if stem in ("clavicle", "shoulder01"):
            return shoulder(s)
        if stem in ("upperarm01", "upperarm02"):
            return _along(at["lowerarm01." + s] - at["upperarm01." + s], g["upper_arm"], g["arm_thick"])
        if stem in ("lowerarm01", "lowerarm02"):
            return _along(at["wrist." + s] - at["lowerarm01." + s], g["forearm"], g["arm_thick"])
        if stem == "wrist":
            return np.eye(3) * g["hand"]
        if stem == "pelvis":
            return np.diag([g["hips"], g["trunk"], 1 + .4 * (low - 1)])
        if stem in ("upperleg01", "upperleg02"):
            return _along(at["lowerleg01." + s] - at["upperleg01." + s], g["thigh"], g["leg_thick"])
        if stem in ("lowerleg01", "lowerleg02"):
            return _along(at["foot." + s] - at["lowerleg01." + s], g["calf"], g["leg_thick"])
        if stem == "foot":
            return np.eye(3) * g["foot"]
        return None
    m, new = {}, {}
    for b, d in bones.items():                                     # los padres van antes
        p = d["parent"]
        new[b] = at[b] if p is None else new[p] + m[p] @ (at[b] - at[p])
        o = own(b)
        m[b] = m[p] if o is None else o
    names = list(bones)
    lin = np.array([m[b] for b in names])
    mov = np.array([new[b] - m[b] @ at[b] for b in names])
    ih, iw = _weights(f.base)
    v = np.einsum("nk,nkij,nj->ni", iw, lin[ih], f.v) + np.einsum("nk,nkj->nj", iw, mov[ih])
    for b in bones:                                                # las articulaciones, exactas: las que tienen su propio cubo (no es piel)
        k = bones[b]["head"]
        if len(k) == 8 and k.min() >= f.base.nb:
            v[k] = f.v[k] - at[b] + new[b]
    return v


def heads(f) -> float:
    """Cuántas cabezas mide de alto."""
    y = f.body[:, 1]
    return float(np.ptp(y) / (y.max() - f.joint("jaw", "tail")[1]))


def legs(f) -> float:
    y = f.body[:, 1]
    return float((f.joint("upperleg01.L")[1] - y.min()) / np.ptp(y))
