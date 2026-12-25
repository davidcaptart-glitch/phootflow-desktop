"""Los recorridos que dan vueltas: muelles, espirales, conos y trenzas (sin Qt ni OCCT). Valen para el tubo y para el barrido (`helix` en vez de `points` o `sketch`).

`helix` = {"radius", "end_radius" (si acaba más abierta o más cerrada), dos de "turns", "pitch" y "height", "left" = a izquierdas, "phase" = grados donde empieza}. Con
"height" 0 y otro radio al final, una espiral plana. Con "braid" = {"wide", "deep"} no es una hélice sino un cabo de una trenza plana, que va y viene a lo ancho `wide` mm
y sube y baja `deep`; `braid(n, d)` propone las medidas para que `n` cabos de `d` mm pasen unos por encima de otros sin pisarse.
Va sobre `plane`/`offset`, como un croquis, alrededor de `center`.
"""
from __future__ import annotations

import math

import numpy as np

from . import params as PA

MOST = 200                                                     # vueltas


def leg(h: dict, vals: dict) -> dict:
    from . import tube as TU

    def num(k, what, low=None):
        if h.get(k) in (None, ""):
            return None
        v = PA.number(h[k], vals)
        if not math.isfinite(v) or low is not None and v <= low:
            raise ValueError(f"{what} tiene que ser mayor que cero")
        return v
    turns, pitch, high = num("turns", "El número de vueltas", 0), num("pitch", "Lo que sube cada vuelta", 0), num("height", "La altura")
    if high is not None and high < 0:
        raise ValueError("La altura no puede ser negativa")
    if turns is None and pitch and high:
        turns = high / pitch
    if turns is None:
        raise ValueError("Faltan las vueltas, o la altura y lo que sube cada una")
    if high is None:
        high = (pitch or 0.0) * turns
    elif pitch is not None and abs(pitch * turns - high) > 1e-6:
        raise ValueError(f"Con {TU.mm(turns)} vueltas de {TU.mm(pitch)} mm la altura es {TU.mm(pitch * turns)}, no {TU.mm(high)}: deja en blanco una de las tres")
    if turns > MOST:
        raise ValueError(f"Son demasiadas vueltas: como mucho, {MOST}")
    phase, sense, W = math.radians(num("phase", "") or 0.0), -1 if h.get("left") else 1, 2 * math.pi * turns
    if h.get("braid"):
        a, b = (PA.number(h["braid"][k], vals) for k in ("wide", "deep"))
        if a <= 0 or b <= 0 or high <= 0:
            raise ValueError("Las medidas de la trenza tienen que ser mayores que cero")
        up = high / W

        def point(t):
            return a * math.sin(t + phase), b * math.sin(2 * (t + phase)), up * t

        def tangent(t):
            return a * math.cos(t + phase), 2 * b * math.cos(2 * (t + phase)), up
        side = None
    else:
        r0 = num("radius", "El radio", 0)
        if r0 is None:
            raise ValueError("Falta el radio")
        r1 = num("end_radius", "El radio del final", 0)
        r1 = r0 if r1 is None else r1
        if high == 0 and abs(r1 - r0) < 1e-9 * r0:
            raise ValueError("Sin subir ni abrirse, todas las vueltas caen en el mismo sitio: pon una altura u otro radio al final")
        dr, dz = (r1 - r0) / W, high / W

        def point(t):
            r, w = r0 + dr * t, phase + sense * t
            return r * math.cos(w), r * math.sin(w), dz * t

        def tangent(t):
            r, w = r0 + dr * t, phase + sense * t
            return dr * math.cos(w) - sense * r * math.sin(w), dr * math.sin(w) + sense * r * math.cos(w), dz

        def side(t):
            w = phase + sense * t
            return math.cos(w), math.sin(w), 0.0
    s = TU.free_leg("t1", point, tangent, 0.0, W, [2 * math.pi * i for i in range(1, math.ceil(turns)) if 2 * math.pi * i < W - 1e-6], 60 * math.ceil(turns) + 8, side)
    c = [PA.number(x, vals) for x in h.get("center") or (0, 0)]
    if any(c):
        c = np.array([*c, 0.0])
        s["a"], s["b"] = s["a"] + c, s["b"] + c
        L, P, T, K = s["_d"]
        s["_d"] = (L, P + c, T, K)
        s["at"] = [[[x + y for x, y in zip(q[0], c.tolist())], *q[1:]] for q in s["at"]]
    return {**s, "corner": ""}


def braid(n: int, d: float, spare: float = 0.02) -> dict:
    """{"wide", "deep", "pitch"} de una trenza de `n` cabos (impar) de `d` mm que casi se tocan."""
    if n < 3 or n % 2 == 0 or n > 9:
        raise ValueError("Una trenza plana lleva 3, 5, 7 o 9 cabos")
    t = np.linspace(0, 2 * math.pi, 1440, endpoint=False)
    for m in range(60):                                        # la forma; se alarga hasta que ningún cabo dobla demasiado
        a, b, p = 0.55 * n, 1.0, (3.2 + 0.4 * m) * n
        put = lambda f, z=0.0: np.stack([a * np.sin(t + f), b * np.sin(2 * (t + f)), p * t / (2 * math.pi) + z], 1)  # noqa: E731, B023
        me = put(0.0)
        near = min(float(np.linalg.norm(me[::4, None] - put(2 * math.pi * k / n, z)[None], axis=2).min()) for k in range(1, n) for z in (-p, 0.0, p))
        k = d * (1 + spare) / near
        v = np.stack([a * np.cos(t), 2 * b * np.cos(2 * t), np.full(len(t), p / (2 * math.pi))], 1)
        w = np.stack([-a * np.sin(t), -4 * b * np.sin(2 * t), 0 * t], 1)
        bend = float((np.linalg.norm(v, axis=1) ** 3 / np.linalg.norm(np.cross(v, w), axis=1).clip(1e-9)).min()) * k
        if bend > 0.9 * d:
            break
    return {"wide": round(a * k, 3), "deep": round(b * k, 3), "pitch": round(p * k, 3)}
