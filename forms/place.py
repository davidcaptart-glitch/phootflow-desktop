"""Mover y girar un cuerpo dentro de la pieza (sin Qt ni OCCT): la misma cuenta para lo que enseña el lienzo y para el motor.

Un paso `move` guarda `by` = cuánto se desplaza en X, Y y Z. Un paso `rotate` guarda `turns` = giros alrededor de los ejes de la pieza,
uno detrás de otro, y `about` = el punto por el que pasan. Todo son números o cuentas con parámetros. El punto se queda fijo al hacerlo:
si después el cuerpo crece, lo girado no se va de su sitio.
"""
from __future__ import annotations

import math

from . import params as PA

FAR = 100_000.0                              # mm: más lejos es una medida mal escrita


def around(axis: str, deg: float) -> list[list[float]]:
    """Giro alrededor de un eje, con la mano derecha. Los cuartos de vuelta salen exactos."""
    q = deg % 360
    c, s = {0.0: (1.0, 0.0), 90.0: (0.0, 1.0), 180.0: (-1.0, 0.0), 270.0: (0.0, -1.0)}.get(q) or (math.cos(math.radians(q)), math.sin(math.radians(q)))
    return {"X": [[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], "Y": [[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]],
            "Z": [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]}[axis]


def matrix(f: dict, vals: dict) -> list[float]:
    """La matriz de 3 × 4 de un paso `move` o `rotate`, por filas. `ValueError` con lo que no vale."""
    def three(v, what):
        if not isinstance(v, (list, tuple)) or len(v) != 3:
            raise ValueError(f"Faltan {what}")
        out = [PA.number(x, vals) for x in v]
        if any(not abs(x) <= FAR for x in out):
            raise ValueError("Demasiado lejos: como mucho 100 metros")
        return out
    r = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    if f["type"] == "move":
        t = three(f.get("by"), "las distancias en X, Y y Z")
        if max(map(abs, t)) < 1e-9:
            raise ValueError("No se mueve: las tres distancias son cero")
    else:
        at = three(f.get("about") or [0, 0, 0], "las tres medidas del centro del giro")
        for x in f.get("turns") or []:
            if x.get("axis") not in ("X", "Y", "Z"):
                raise ValueError("Falta el eje del giro")
            a = PA.number(x.get("angle"), vals)
            if not math.isfinite(a):
                raise ValueError("El ángulo no es un número")
            m = around(x["axis"], a)
            r = [[sum(m[i][k] * r[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
        if max(abs(r[i][j] - (i == j)) for i in range(3) for j in range(3)) < 1e-12:
            raise ValueError("No gira: el ángulo es cero o da la vuelta entera")
        t = [at[i] - sum(r[i][j] * at[j] for j in range(3)) for i in range(3)]
    return [v for i in range(3) for v in (*r[i], t[i])]


def between(a, b) -> list[float]:
    """Dónde está `b` visto desde `a` (matrices de 3 × 4 que solo giran y desplazan)."""
    t = [b[4 * i + 3] - a[4 * i + 3] for i in range(3)]
    return [v for i in range(3) for v in (*(sum(a[4 * k + i] * b[4 * k + j] for k in range(3)) for j in range(3)), sum(a[4 * k + i] * t[k] for k in range(3)))]
