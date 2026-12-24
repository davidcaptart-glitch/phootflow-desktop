"""Engastar gemas en una cara (sin Qt ni OCCT): la operación `gems` de la receta. Sus asientos se cortan de verdad y sus engastes son metal de la pieza; la gema
no: ni pesa ni se exporta, solo se ve.

    {"type": "gems", "face": referencia, "start": [x, y, z], "d": [x, y, z], "count": 3, "w": 1.4, "w2": 1.2, "gap": 0.13, "hold": "beads" | "bezel" | "prongs",
     "both": bool, "gem": "sapphire", "stone": {"table", "crown", "pavilion", "girdle"} de 1 mm de ancho}

`start` = dónde va la primera; `d` = hacia dónde siguen, pegadas a la cara. `w` → `w2`: de la primera a la última. `both` = lo mismo al otro lado (X cambiada de signo).
En vez de `face`, `start` y `d`, un halo: `loop` = {"a", "b", "z"}: `count` gemas alrededor del eje Z, a ese alto y en un óvalo de medios ejes `a` (X) y `b` (Y).
`make` = lo que se añade para fundir: {"polish", "extra", "seat": "cut" | "leave"}; sin él, la pieza terminada.
Una pieza puede traer además gemas ya puestas por otro módulo, en `part["gems"]`: [{"id", "gem", "stone", "w", "z", "turn"}], con sus medidas en cuentas; están de
pie sobre el eje Z y giradas `turn` grados alrededor de Y. Aquí solo se ven y cuentan para no pisarlas.

Los engastes son un dibujo de partida, no un mínimo de taller.
"""
from __future__ import annotations

import math

from . import params as PA

HOLDS = {"beads": "Granos", "bezel": "Chatón", "prongs": "Garras"}
ROUND = {"table": 0.57, "crown": 0.15, "pavilion": 0.43, "girdle": 0.02}      # brillante redondo de 1 mm, si nadie dice otra cosa
MOST = 60
EASE = 0.01                                                    # mm
START = {"count": 3, "w": 1.4, "w2": 1.2, "gap": 0.15, "hold": "beads", "both": False, "gem": "diamond"}


def _mm(n: float) -> str:
    return f"{n:.2f}".replace(".", ",")


def ratios(s) -> dict:
    out = {**ROUND, **{k: float(v) for k, v in (s or {}).items() if k in ROUND and type(v) in (int, float) and math.isfinite(v)}}
    if not (0.2 < out["table"] < 0.95 and 0.02 < out["crown"] < 0.6 and 0.1 < out["pavilion"] < 1 and 0 < out["girdle"] < 0.3):
        raise ValueError("Las proporciones de la gema no pueden ser")
    return out


def resolve(f: dict, vals: dict) -> dict:
    """Las medidas en números. `ValueError` con lo que no puede ser."""
    n = PA.number(f.get("count", 1), vals)
    if abs(n - round(n)) > 1e-9 or not 1 <= n <= MOST:
        raise ValueError(f"Las gemas son de 1 a {MOST}")
    a = PA.number(f.get("w", START["w"]), vals)
    b = a if f.get("w2") is None else PA.number(f["w2"], vals)
    for w in (a, b):
        if not 0.5 <= w <= 30:
            raise ValueError("Una gema va de 0,5 a 30 mm")
    gap = PA.number(f.get("gap", START["gap"]), vals)
    if not 0 <= gap <= 50:
        raise ValueError("El hueco entre gemas no puede ser negativo")
    if f.get("hold", "beads") not in HOLDS:
        raise ValueError(f"No conozco el engaste «{f.get('hold')}»")
    loop = f.get("loop")
    if loop is not None:
        if n < 3:
            raise ValueError("Un halo lleva al menos 3 gemas")
        ax, by, z = (PA.number(loop[k], vals) for k in ("a", "b", "z"))
        if min(ax, by) <= 0:
            raise ValueError("El tamaño del halo no puede ser")
        loop = [{"p": [x, y, z], "n": [0.0, 0.0, 1.0], "x": [c, s, 0.0]} for x, y, c, s in around(ax, by, round(n))]
    elif not isinstance(f.get("face"), dict):
        raise ValueError("Falta elegir la cara")
    for k in ("start", "d") if loop is None else ():
        v = f.get(k)
        if not (isinstance(v, (list, tuple)) and len(v) == 3 and all(type(x) in (int, float) and math.isfinite(x) for x in v)):
            raise ValueError("Falta el sitio de la primera gema")
    n = round(n)
    m = f.get("make")
    where = {"face": f["face"], "start": list(f["start"]), "d": list(f["d"])} if loop is None else {"loop": loop}
    return {**where, "sizes": [a + (b - a) * i / max(1, n - 1) for i in range(n)], "gap": gap,
            "hold": f.get("hold", "beads"), "both": bool(f.get("both")), "stone": ratios(f.get("stone")), "gem": str(f.get("gem") or "diamond"),
            "make": {k: m[k] for k in ("polish", "extra", "seat")} if m else None}


def around(a: float, b: float, n: int) -> list[tuple[float, float, float, float]]:
    """`n` sitios repartidos por igual en un óvalo de medios ejes `a` y `b`: [(x, y, y hacia dónde sigue)]."""
    k = 4096
    t = [2 * math.pi * i / k for i in range(k + 1)]
    pts = [(a * math.cos(u), b * math.sin(u)) for u in t]
    far = [0.0]
    for p, q in zip(pts, pts[1:]):
        far.append(far[-1] + math.dist(p, q))
    out, j = [], 0
    for i in range(n):
        want = far[-1] * i / n
        while far[j + 1] < want:
            j += 1
        u = t[j] + (want - far[j]) / (far[j + 1] - far[j]) * (t[j + 1] - t[j])
        c, s = -a * math.sin(u), b * math.cos(u)
        m = math.hypot(c, s)
        out.append((a * math.cos(u), b * math.sin(u), c / m, s / m))
    return out


def standing(part: dict, vals: dict) -> list[dict]:
    """Las gemas que ya traía la pieza, en su sitio: {"id", "gem", "stone", "w", "o" = centro del filetín, "n" = hacia arriba, "x"}. Las que no cuadran, se saltan."""
    out = []
    for g in part.get("gems") or []:
        try:
            w, z, a = (PA.number(g[k], vals) for k in ("w", "z", "turn"))
            s, c = math.sin(math.radians(a)), math.cos(math.radians(a))
            across = [c, 0.0, -s] if not g.get("along") else [0.0, 1.0, 0.0]
            out.append({"id": str(g.get("id", "")), "gem": str(g.get("gem") or "diamond"), "stone": ratios(g.get("stone")), "w": w, "l": PA.number(g.get("l", w), vals), "o": [z * s, 0.0, z * c], "n": [s, 0.0, c], "x": across})
        except (ValueError, KeyError, TypeError):
            continue
    return out


# ------------------------------------------------------------------ el dibujo de un engaste, sobre la cara (alto 0) y alrededor del eje de su gema
def shape(hold: str, w: float, s: dict, make: dict | None = None, ease: float = EASE) -> dict:
    """Las medidas de un engaste: {"mid" = alto del centro del filetín, "seat", "open": contornos [(r, alto)…] desde el eje, "wall": el del chatón, "prong": {…}, "reach", "low"}."""
    pol, more = (make["polish"], make["extra"]) if make else (0.0, 0.0)
    cul, half, top = s["pavilion"] * w, s["girdle"] * w / 2, s["crown"] * w
    mid = {"beads": -0.09, "bezel": 0.12, "prongs": 0.15}[hold] * w
    lo, up = mid - half, mid + half
    out = {"mid": mid, "low": lo - cul, "reach": w / 2,
           "seat": [(0.0, lo - cul), (w / 2, lo), (w / 2, up), (s["table"] * w / 2, up + top), (0.0, up + top)],
           "open": [(0.0, lo - cul), (w / 2, lo), (w / 2, up + w), (0.0, up + w)]}
    r = w / 2 + ease                                           # el primer hueco, algo más ancho: dos cortes con la misma pared confunden al motor
    out["first"] = [(0.0, lo - cul - ease), (r, lo - ease), (r, up + w + ease), (0.0, up + w + ease)]
    leave = {"beads": 0.36 * w, "bezel": 0.42 * w, "prongs": 0.44 * w}[hold]     # sin asiento: solo sitio para la culata
    out["leave"] = [(0.0, lo - cul), (leave, lo - cul * (1 - 2 * leave / w)), (leave, up + w), (0.0, up + w)]
    if hold == "bezel":
        wall, lip, deep = max(0.3, 0.12 * w), 0.08 * w, 0.35 * w
        k = lip / ((1 - s["table"]) * w / 2)
        edge = up + (math.hypot(lip, k * top) + 0.15 + more + pol if make else k * top + 0.1)
        out["wall"] = [(w / 2 - lip, -deep), (w / 2 + wall + pol, -deep), (w / 2 + wall + pol, edge), (w / 2 - lip, edge)]
        out["reach"] = w / 2 + wall
    elif hold == "prongs":
        r = max(0.2, 0.11 * w)
        out["prong"] = {"r": r + pol, "at": w / 2 + 0.35 * r, "lo": -0.3 * w, "hi": up + 0.55 * top + more}
        out["reach"] = w / 2 + 1.35 * r
    return out


def bead(w1: float, w2: float, gap: float, s: dict, make: dict | None = None) -> dict:
    """El par de granos entre dos gemas de esos anchos: {"r", "side" = a cada lado de la hilera, "lo", "hi" = altos de sus dos centros}."""
    w = (w1 + w2) / 2
    r = max(0.12 * w, gap / 2 + 0.04 * w + 0.02)
    side = math.sqrt(max((w / 2 + r - 0.04 * w) ** 2 - ((w + gap) / 2) ** 2, (0.6 * r) ** 2))
    mid = -0.09 * w
    return {"r": r + (make["polish"] if make else 0.0), "side": side, "lo": mid - r, "hi": mid + s["girdle"] * w / 2 + 0.5 * r + (make["extra"] if make else 0.0)}


def between(g: dict, h: dict) -> float:
    """mm entre los bordes de dos gemas; negativo si se pisan."""
    d = [y - x for x, y in zip(g["o"], h["o"])]
    return math.dist(g["o"], h["o"]) - half(g, d) - half(h, d)


def half(g: dict, d) -> float:
    """mm del centro de esa gema a su borde, hacia `d`: una oval no llega igual a todas partes."""
    w, m = g["w"] / 2, math.hypot(*d)
    if g.get("l", g["w"]) == g["w"] or m < 1e-9:
        return w
    c = min(1.0, abs(sum(a * b for a, b in zip(g["x"], d))) / m)
    return 1 / math.sqrt((c / (g["l"] / 2)) ** 2 + (1 - c * c) / w ** 2)


def say(got: dict | None) -> tuple[str, str]:
    """(título, explicación) de lo que ha salido, para su tarjeta."""
    if not got:
        return "", ""
    n = len(got["at"])
    tight = min((between(a, b) for a, b in got["next"]), default=None) if got.get("next") else got.get("gap")
    parts = [] if got["under"] is None else [f"Debajo quedan {_mm(got['under'])} mm de metal en la más justa."]
    if n > 1 and tight is not None:
        parts.append(f"Entre ellas, {_mm(tight)} mm.")
    return ("Cabe" if n == 1 else f"Caben las {n}"), " ".join([*parts, "Si basta o no, lo dice quien engasta."])
