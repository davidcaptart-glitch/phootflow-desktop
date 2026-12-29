"""Las prendas interiores que se pueden elegir en TATTOO (D-532): su corte, sobre la misma malla que la prenda base (numpy, sin Qt).

    clean("female", {"top": "bra", "bottom": "thong"})   # lo que no sea de ese cuerpo, «base»
    depth("female", {...}, puntos, brazo)             # mm que entra cada punto en la tela (negativo, fuera)

Siempre lisas y opacas; lo que cambia es el corte. Se mide en la malla de partida, así que vale para toda complexión y postura. Nadie más
las usa: FASHION, los cuerpos infantiles y los personajes de cómic llevan la prenda base de siempre.
"""
from __future__ import annotations

import numpy as np

BASE = "base"
TOPS = {"female": {"bra": "Sujetador de lencería", "sport": "Sujetador deportivo", "band": "Banda"}, "male": {}}
BOTTOMS = {"female": {"brief": "Bragas", "culotte": "Culotte", "thong": "Tanga"}, "male": {"boxer": "Bóxer", "slip": "Calzoncillo"}}
CROTCH = -46.0                               # mm: la entrepierna de la tela en la malla de partida
# abajo: cintura, y por dónde pasa el corte de la pierna por delante y por detrás: (mm desde el centro, alto) de dentro afuera
LEGS = {"brief": (86.0, ((26, CROTCH), (95, 4), (170, 48)), ((34, CROTCH), (110, -38), (170, 48))),
        "culotte": (92.0, ((40, CROTCH), (100, -42), (190, -14)), ((40, CROTCH), (110, -52), (190, -14))),
        "thong": (94.0, ((22, CROTCH), (60, 0), (120, 62), (170, 74)), ((9, CROTCH), (12, 30), (48, 68), (170, 74))),
        "boxer": (100.0, ((40, -112), (200, -112)), ((40, -112), (200, -112))),
        "slip": (96.0, ((38, CROTCH), (105, 6), (175, 46)), ((44, CROTCH), (120, -40), (175, 46)))}
STRAP = 84.0                                 # mm del centro a los que van los tirantes


def clean(sex: str, g) -> dict:
    g = g if isinstance(g, dict) else {}
    return {"top": g["top"] if g.get("top") in TOPS[sex] else BASE, "bottom": g["bottom"] if g.get("bottom") in BOTTOMS[sex] else BASE}


def _under(x, y, line):
    """Lo que un punto queda por encima del corte de la pierna, medido hacia el corte."""
    xs, ys = np.array(line, float).T
    slope = np.gradient(ys, xs)
    return (y - np.interp(x, xs, ys)) / np.sqrt(1 + np.interp(x, xs, slope) ** 2)


def _bottom(kind: str, p: np.ndarray) -> np.ndarray:
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    top, front, back = LEGS[kind]
    k = np.clip(z / 40, 0, 1)                                                          # de detrás a delante, sin salto en el costado
    d = _under(x, y, front) * k + _under(x, y, back) * (1 - k)
    if kind == "thong":
        d = np.minimum(d, 9 + 13 * k - x + 3 * np.maximum(y - CROTCH - 20, 0))               # entre las piernas, solo la tira
    elif kind != "boxer":
        d = np.minimum(d, LEGS[kind][1][0][0] + 4 - x + 3 * np.maximum(y - CROTCH - 6, 0))
    return np.minimum(d, top - y)


def _top(kind: str, p: np.ndarray) -> np.ndarray:
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    front = z > 45

    def between(lo, hi):
        return np.minimum(y - lo, hi - y)
    if kind == "band":
        return between(314, 430)
    if kind == "sport":
        neck = np.minimum(between(298, 700), 24 - np.abs(x - STRAP))                          # tirante ancho, delante y detrás
        return np.maximum(between(298, 436), neck)
    tip = np.linalg.norm(p - np.stack([np.sign(p[:, 0] + 1e-9) * 79, np.full(len(p), 378.0), np.full(len(p), 150.0)], 1), axis=1)
    cup = np.minimum(64 - tip, 418 + 0.25 * (x - 79) - y)                     # la copa, cortada en diagonal por arriba
    band = np.where(front & (x < 80), between(312, 352), between(312, 334))
    mid = np.where(front, np.minimum(between(312, 372), 30 - x), -1e3)                        # el puente entre las copas
    strap = np.minimum(7 - np.abs(x - STRAP), y - 322)
    return np.maximum.reduce([np.where(z > 20, cup, -1e3), band, mid, strap])


def depth(sex: str, g: dict, p: np.ndarray, arm: np.ndarray, base) -> np.ndarray:
    """`arm`: cuánto es de brazo cada punto. `base(puntos)`: (arriba, abajo) de la prenda de siempre."""
    t, d = base(p)
    if g["bottom"] != BASE:
        d = _bottom(g["bottom"], p)
    if g["top"] != BASE:
        t = _top(g["top"], p)
    if sex == "female":
        d = np.maximum(d, t)
    return np.minimum(d, (0.5 - arm) * 200)
