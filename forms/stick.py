"""Añadir una forma o una copia de otro diseño encima de una cara (sin Qt ni OCCT): la operación `stick`. Se pega a la cara, se hunde un poco y queda unida: una sola pieza.

    {"type": "stick", "face": referencia, "p": [x, y, z], "d": [x, y, z], "shape": "ball", "size": 1.4, "sink": 0.45, "turn": 0, "count": 1, "gap": 0.3, "shrink": 1, "both": bool}

`shape` = una de `SHAPES` o "own": una copia guardada junto al documento (`file` = `cuerpos/<huella>.brep`, como un «Importado»; `name` = cómo se llama y `source`, de dónde salió).
`size` = su lado más largo, en mm; `sink` = cuánto se mete en el metal. `count` = cuántas, seguidas desde `p` hacia `d` con `gap` mm entre ellas, y `shrink` = lo que mide cada una
respecto a la de antes. `both` = lo mismo al otro lado (X cambiada de signo). `round` = toda la vuelta: cuántas caben lo cuenta el motor.
`make` = {"polish"}: lo que se añade para fundir.
"""
from __future__ import annotations

import math
import re

from . import params as PA

#         clave: (nombre, ancho respecto al largo, alto respecto al largo)
SHAPES = {"ball": ("Bola", 1.0, 1.0), "drop": ("Gota", 0.55, 0.55), "bar": ("Barra", 0.25, 0.25), "ring": ("Anilla", 1.0, 0.24), "heart": ("Corazón", 0.92, 0.3), "star": ("Estrella", 0.96, 0.25),
          "rope": ("Cordón", 0.0, 0.0), "disc": ("Disco", 1.0, 0.2), "dome": ("Media bola", 1.0, 0.5), "moon": ("Luna", 0.8, 0.22), "cross": ("Cruz", 0.7, 0.22), "leaf": ("Hoja", 0.45, 0.2), "flower": ("Flor", 1.0, 0.25),
          "pyramid": ("Pirámide", 1.0, 0.6)}
START = {"shape": "ball", "size": 1.4, "sink": 0.45, "turn": 0, "count": 1, "gap": 0.2, "shrink": 1, "both": False}
MOST, MANY = 60, 120
FILE = re.compile(r"cuerpos/[0-9a-f]{64}\.brep")


def resolve(f: dict, vals: dict) -> dict:
    """Las medidas en números. `ValueError` con lo que no puede ser."""
    if not isinstance(f.get("face"), dict):
        raise ValueError("Falta elegir la cara")
    for k in ("p", "d"):
        v = f.get(k)
        if not (isinstance(v, (list, tuple)) and len(v) == 3 and all(type(x) in (int, float) and math.isfinite(x) for x in v)):
            raise ValueError("Falta el sitio donde va")
    kind = f.get("shape", "ball")
    if kind != "own" and kind not in SHAPES:
        raise ValueError(f"No conozco la forma «{kind}»")
    if kind == "own" and not FILE.fullmatch(str(f.get("file"))):
        raise ValueError("La copia de ese diseño está mal apuntada")
    num = lambda k: PA.number(START[k] if f.get(k) is None else f[k], vals)  # noqa: E731
    size, sink, turn, gap, shrink, n = (num(k) for k in ("size", "sink", "turn", "gap", "shrink", "count"))
    if not 0.2 <= size <= 200:
        raise ValueError("El tamaño va de 0,2 a 200 mm")
    if not 0 <= sink < size:
        raise ValueError("Se hunde de 0 a menos de lo que mide")
    if not 0 <= gap <= 50:
        raise ValueError("La separación no puede ser negativa")
    if not 0.4 <= shrink <= 1:
        raise ValueError("Cada una mide entre el 40 y el 100 % de la de antes")
    if abs(n - round(n)) > 1e-9 or not 1 <= n <= MOST:
        raise ValueError(f"Son de 1 a {MOST}")
    n, more = round(n), (f.get("make") or {}).get("polish", 0.0)
    if shrink ** (n - 1) * size < 0.2:
        raise ValueError("Las últimas salen de menos de 0,2 mm: pon menos o que encojan menos")
    return {"face": f["face"], "p": list(f["p"]), "d": list(f["d"]), "shape": kind, "sink": sink, "turn": turn, "gap": gap, "both": bool(f.get("both")), "round": bool(f.get("round")),
            "sizes": [size * shrink ** i for i in range(n)], "polish": float(more), **({"file": f["file"]} if kind == "own" else {})}


def name(f: dict) -> str:
    """Cómo se llama lo añadido."""
    return str(f.get("name") or "Tu diseño") if f.get("shape") == "own" else SHAPES.get(f.get("shape", "ball"), ("Forma",))[0]


def outline(kind: str, n: int = 24) -> list[tuple[float, float]]:
    """El contorno de una forma plana de largo 1, centrada, en puntos y al revés de las agujas del reloj."""
    t = [2 * math.pi * i / n for i in range(n)]
    if kind == "star":
        return [(r * math.cos(a), r * math.sin(a)) for i in range(10) for r, a in (((0.5, 0.22)[i % 2], math.pi / 5 * i),)]
    if kind == "heart":
        pts = [(16 * math.sin(a) ** 3, 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) for a in (2 * math.pi * i / 48 for i in range(48))][::-1]
        return [(x / 32, (y + 2.5) / 32) for x, y in pts]
    if kind == "cross":
        a, b = 0.12, 0.35
        return [(-0.5, -a), (0.05, -a), (0.05, -b), (0.05 + 2 * a, -b), (0.05 + 2 * a, -a), (0.5, -a), (0.5, a), (0.05 + 2 * a, a), (0.05 + 2 * a, b), (0.05, b), (0.05, a), (-0.5, a)]
    if kind == "leaf":
        m = [(-0.5 + i / 12, 0.225 * math.sin(math.pi * i / 12) ** 0.8) for i in range(1, 12)]
        return [(-0.5, 0.0), *((x, -y) for x, y in m), (0.5, 0.0), *reversed(m)]
    if kind == "moon":
        out = [(0.5 * math.sin(a) * 0.8 - 0.1, 0.5 * math.cos(a)) for a in (math.pi * i / 16 for i in range(17))]
        inn = [(0.5 * math.sin(a) * 0.32 - 0.1, 0.5 * math.cos(a)) for a in (math.pi * i / 16 for i in range(1, 16))]
        return [*inn, *out[::-1]]
    if kind == "flower":
        return [((0.36 + 0.14 * math.cos(6 * a)) * math.cos(a), (0.36 + 0.14 * math.cos(6 * a)) * math.sin(a)) for a in (2 * math.pi * i / 72 for i in range(72))]
    if kind == "pyramid":
        return [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
    return [(0.5 * math.cos(a), 0.5 * math.sin(a)) for a in t]
