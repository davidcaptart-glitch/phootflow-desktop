"""Piedras talladas, por cálculo (sin Qt ni OCCT): medidas → facetas, volumen, quilates y malla para RENDER.

Una piedra es {"cut", "gem", "w", "l"?, "table"?, "crown"?, "pavilion"?, "girdle"?}: ancho y largo en mm, tabla, y corona, culata y filetín en
fracción del ancho. Lo que falta toma lo de su talla (`CUTS`). Si la piedra ya está comprada, mandan sus medidas.

Ejes: z hacia arriba, el centro del filetín en el origen, el largo en x. Cada faceta es un polígono plano con sus esquinas hacia fuera en sentido
antihorario. Las proporciones del brillante son las clásicas (tabla 53 %, corona 16,2 %, culata 43,1 %,
https://en.wikipedia.org/wiki/Brilliant_(gemstone_cut)); la oval es un brillante estirado y la esmeralda, la baguette y el cabujón son dibujos nuestros
de partida, sin una norma detrás. Los quilates son **calculados**, no certificados.
"""
from __future__ import annotations

import functools
import json
import math
import os

import numpy as np

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "jewelry", "gemas.json")
CARAT = 0.2                                  # gramos
_ROUND = {"table": 0.53, "crown": 0.162, "pavilion": 0.431, "girdle": 0.03}
CUTS = {"brilliant": {"name": "Brillante redondo", "ratio": 1.0, **_ROUND},
        "oval": {"name": "Oval", "ratio": 1.4, **_ROUND},
        "emerald": {"name": "Esmeralda", "ratio": 1.4, "table": 0.6, "crown": 0.14, "pavilion": 0.45, "girdle": 0.03, "corner": 0.15},
        "baguette": {"name": "Baguette", "ratio": 2.0, "table": 0.6, "crown": 0.12, "pavilion": 0.42, "girdle": 0.03, "corner": 0.0},
        "cabochon": {"name": "Cabujón", "ratio": 1.0, "table": 0.0, "crown": 0.45, "pavilion": 0.0, "girdle": 0.08}}
_STAR, _LOWER = 0.5, 0.77                    # hasta dónde llegan las estrellas y las facetas de abajo
LIMITS = {"table": (0.3, 0.8), "crown": (0.05, 0.6), "pavilion": (0.2, 0.7), "girdle": (0.0, 0.2)}


@functools.lru_cache(1)
def _data() -> dict:
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)


def gems() -> list[dict]:
    return [dict(g) for g in _data()["gems"]]


def gem(gid: str) -> dict:
    for g in _data()["gems"]:
        if g["id"] == gid:
            return dict(g)
    raise KeyError(gid)


def clean(s: dict) -> dict:
    """La piedra con todas sus medidas. `ValueError` con lo que no vale."""
    cut = s.get("cut", "brilliant")
    if cut not in CUTS:
        raise ValueError(f"No conozco la talla «{cut}»")
    base = CUTS[cut]
    out = {"cut": cut, "gem": s.get("gem", "diamond")}
    try:
        gem(out["gem"])
    except KeyError:
        raise ValueError(f"No conozco la piedra «{out['gem']}»") from None

    def num(k, lo, hi, what):
        v = s[k]
        if type(v) not in (int, float) or not lo <= v <= hi:
            raise ValueError(f"{what} de la piedra no vale: va de {lo:g} a {hi:g}".replace(".", ","))
        return float(v)
    if s.get("w") is None:
        raise ValueError("Falta el ancho de la piedra")
    out["w"] = num("w", 0.5, 40, "El ancho")
    out["l"] = out["w"] * base["ratio"] if s.get("l") is None else num("l", 0.5, 80, "El largo")
    if cut == "brilliant" and abs(out["l"] - out["w"]) > 0.05 * out["w"]:
        raise ValueError("Un brillante redondo mide lo mismo de largo que de ancho: usa la oval")
    if out["l"] < out["w"] - 1e-9 and cut != "brilliant":
        raise ValueError("El largo es el lado mayor de la piedra")
    for k, what in (("table", "La tabla"), ("crown", "La corona"), ("pavilion", "La culata"), ("girdle", "El filetín")):
        out[k] = base[k] if s.get(k) is None or base[k] == 0 else num(k, *LIMITS[k], what)
    return out


def resized(s: dict, w: float) -> dict:
    """La misma piedra con otro ancho y las mismas proporciones."""
    return {**s, "w": w, "l": None if s.get("l") is None else w * s["l"] / s["w"]}


def size_text(s: dict) -> str:
    """«6,5 mm» o «7 × 5 mm»."""
    one = lambda v: f"{round(v, 2):g}".replace(".", ",")  # noqa: E731
    return (f"{one(s['l'])} × " if s["cut"] != "brilliant" else "") + f"{one(s['w'])} mm"


def heights(s: dict) -> dict[str, float]:
    """mm desde el centro del filetín: `top` (tabla), `edge` (borde de arriba del filetín, y −edge el de abajo) y `culet` (la punta, negativo)."""
    s = clean(s)
    e = s["girdle"] * s["w"] / 2
    return {"top": e + s["crown"] * s["w"], "edge": e, "culet": -e - s["pavilion"] * s["w"]}


def _ring(a, b) -> list:
    """Las paredes entre dos vueltas del mismo número de esquinas (`a` arriba)."""
    n = len(a)
    return [[a[i], b[i], b[(i + 1) % n], a[(i + 1) % n]] for i in range(n)]


def _brilliant(t: float, c: float, p: float, g: float) -> list:
    """El brillante de radio 1: tabla, 8 biseles, 8 estrellas, 16 medias de arriba, 16 de abajo y 8 pabellones (57), y el filetín."""
    m = math.pi / 8
    at = lambda r, k, z: (r * math.cos(k * m), r * math.sin(k * m), z)  # noqa: E731
    top = g + c
    fall = lambda r: g + c * (1 - r * math.cos(m)) / (1 - t)            # alto del bisel en la arista con su vecino  # noqa: E731
    r1 = t * math.cos(m) + _STAR * (1 - t * math.cos(m))
    r2 = 1 - _LOWER
    V = [at(t, 2 * k, top) for k in range(8)]
    K = [at(r1, 2 * k + 1, fall(r1)) for k in range(8)]
    G, H = [at(1, k, g) for k in range(16)], [at(1, k, -g) for k in range(16)]
    L = [at(r2, 2 * k + 1, -g - p * (1 - r2 * math.cos(m))) for k in range(8)]
    tip = (0.0, 0.0, -g - p)
    f = [V[:]]
    for k in range(8):
        n = (k + 1) % 8
        a, b, z = 2 * k, 2 * k + 1, (2 * k + 2) % 16
        f += [[V[k], K[k - 1], G[a], K[k]], [V[k], K[k], V[n]], [K[k], G[a], G[b]], [K[k], G[b], G[z]],
              [tip, L[k], H[a], L[k - 1]], [L[k], H[b], H[a]], [L[k], H[z], H[b]]]
    return f + (_ring(G[::1], H) if g > 0 else [])


def _step(w: float, ln: float, corner: float, s: dict) -> list:
    """Facetas en escalones: dos de corona y tres de culata que acaban en una arista."""
    e, c, p = s["girdle"] * w / 2, s["crown"] * w, s["pavilion"] * w

    def loop(inset, z):
        x, y, k = ln / 2 - inset, w / 2 - inset, corner * w * (1 - inset / (w / 2))
        if k <= 0:
            return [(x, -y, z), (x, y, z), (-x, y, z), (-x, -y, z)]
        return [(x, -y + k, z), (x, y - k, z), (x - k, y, z), (-x + k, y, z), (-x, y - k, z), (-x, -y + k, z), (-x + k, -y, z), (x - k, -y, z)]
    lift = w / 2 * (1 - s["table"])
    up = [loop(0, e), loop(lift * 0.45, e + c * 0.6), loop(lift, e + c)]
    low = [loop(0, -e), loop(w * 0.12, -e - p * 0.4), loop(w * 0.28, -e - p * 0.75)]
    f = [up[2]] + _ring(up[2], up[1]) + _ring(up[1], up[0]) + (_ring(up[0], low[0]) if e > 0 else []) + _ring(low[0], low[1]) + _ring(low[1], low[2])
    x, last = ln / 2 - w / 2, low[2]                           # la quilla
    a, b = (x, 0.0, -e - p), (-x, 0.0, -e - p)
    n = len(last)
    for i in range(n):
        u, v = last[i], last[(i + 1) % n]
        ku, kv = (a if q[0] > 0 else b for q in (u, v))
        f.append([u, ku, v] if ku == kv or x <= 1e-9 else [u, ku, kv, v])
    return f


def facets(s: dict, girdle: bool = True) -> list[np.ndarray]:
    """Las caras de una piedra tallada. `girdle=False` = sin el canto del filetín, para que RENDER, que admite 64 facetas, la reconozca. Un cabujón no
    tiene facetas."""
    s = clean(s)
    if s["cut"] == "cabochon":
        raise ValueError("Un cabujón no tiene facetas")
    if s["cut"] in ("brilliant", "oval"):
        f = _brilliant(s["table"], 2 * s["crown"], 2 * s["pavilion"], s["girdle"] if girdle else 0.0)
        k = np.array([s["l"] / 2, s["w"] / 2, s["w"] / 2])
        return [np.array(q) * k for q in f]
    return [np.array(q) for q in _step(s["w"], s["l"], CUTS[s["cut"]]["corner"], s if girdle else {**s, "girdle": 0.0})]


def _dome(s: dict, n: int = 96, rings: int = 24) -> list:
    """El cabujón: base plana, canto recto y media cúpula."""
    e, c = s["girdle"] * s["w"] / 2, s["crown"] * s["w"]
    loop = lambda r, z: [(r * s["l"] / 2 * math.cos(2 * math.pi * k / n), r * s["w"] / 2 * math.sin(2 * math.pi * k / n), z) for k in range(n)]  # noqa: E731
    rows = [loop(math.cos(a), e + c * math.sin(a)) for a in (math.pi / 2 * j / rings for j in range(rings))]
    f = [loop(1, -e)[::-1]] + _ring(rows[0], loop(1, -e))
    for a, b in zip(rows[1:], rows):
        f += _ring(a, b)
    tip = (0.0, 0.0, e + c)
    return [np.array(q) for q in f + [[rows[-1][k], rows[-1][(k + 1) % n], tip] for k in range(n)]]


def mesh(s: dict, girdle: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(puntos, triángulos, normales) para RENDER, en mm: aristas vivas en lo tallado y suave en la cúpula del cabujón."""
    s = clean(s)
    pos, tri, nrm = [], [], []
    dome = s["cut"] == "cabochon"
    e, c = s["girdle"] * s["w"] / 2, s["crown"] * s["w"]
    for q in _dome(s) if dome else facets(s, girdle):
        k, n = len(pos), _normal(q)
        for p in q:
            pos.append(p)
            m = n
            if dome and p[2] >= e and n[2] > 1e-6:             # la normal de verdad de la cúpula
                m = np.array([p[0] / (s["l"] / 2) ** 2, p[1] / (s["w"] / 2) ** 2, (p[2] - e) / c ** 2])
                m = m / np.linalg.norm(m)
            nrm.append(m)
        tri += [[k, k + i, k + i + 1] for i in range(1, len(q) - 1)]
    return np.array(pos, float), np.array(tri, int), np.array(nrm, float)


def _normal(q: np.ndarray) -> np.ndarray:
    n = np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0)
    return n / np.linalg.norm(n)


def volume(s: dict) -> float:
    """mm³. En lo redondo se cuenta la vuelta entera, no el polígono de 16 lados que la dibuja."""
    s = clean(s)
    if s["cut"] == "cabochon":
        a = math.pi * s["l"] * s["w"] / 4
        return a * (s["girdle"] * s["w"] + 2 / 3 * s["crown"] * s["w"])
    v = lambda fs: sum(float(np.dot(q[0], np.cross(q[i], q[i + 1]))) for q in fs for i in range(1, len(q) - 1)) / 6  # noqa: E731
    out = v(facets(s, girdle=False))
    flat = math.pi * s["l"] * s["w"] / 4 if s["cut"] in ("brilliant", "oval") else s["l"] * s["w"] - 2 * (CUTS[s["cut"]]["corner"] * s["w"]) ** 2
    return out + flat * s["girdle"] * s["w"]


def carats(s: dict) -> tuple[float, float] | None:
    """Quilates calculados, de menos a más según la densidad de la piedra; None si no se sabe."""
    sg = gem(clean(s)["gem"])["sg"]
    if not sg:
        return None
    v = volume(s)
    return v * sg[0] / 1000 / CARAT, v * sg[1] / 1000 / CARAT


def material(s: dict) -> dict:
    """Con qué se pinta en RENDER: {"look": ficha de la biblioteca} o {"material": valores}. Sin índice conocido no se inventa: `material` es None."""
    g = gem(clean(s)["gem"])
    if g.get("look"):
        return {"look": g["look"]}
    if not g["ri"]:
        return {"material": None}
    return {"material": {"color": g["color"], "roughness": 0.02, "transmission": 1.0, "ior": round(sum(g["ri"]) / 2, 3)}}
