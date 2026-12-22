"""Cómo se ve una rosca que no está en la geometría (sin Qt): su halo. Es solo un dibujo sobre la pieza: ni se elige ni se exporta.

- un anillo del diámetro nominal en la boca (y en la salida, si es pasante), siempre del mismo grosor en pantalla: de lejos sigue
  distinguiendo una rosca de un agujero liso;
- vueltas finas en la pared, hasta el fondo de la rosca;
- en Alambre y con rayos X, el cilindro nominal a trazos.
"""
from __future__ import annotations

import math

import numpy as np

SIDES = 32
COILS = 14                                          # vueltas que se pintan como mucho: no son las de verdad


def _ring(at, n, r: float, sides: int = SIDES) -> np.ndarray:
    """(sides, 2, 3): los tramos de una circunferencia."""
    x = np.cross(n, (1.0, 0, 0) if abs(n[0]) < 0.9 else (0, 1.0, 0))
    x /= np.linalg.norm(x)
    a = np.linspace(0, 2 * math.pi, sides + 1)[:, None]
    p = at + r * (np.cos(a) * x + np.sin(a) * np.cross(n, x))
    return np.stack([p[:-1], p[1:]], 1)


def drawn(m: dict, simple: bool) -> bool:
    """¿Lleva halo? Las del taller, siempre: no tienen hélice que enseñar. Las modeladas, en la vista simplificada."""
    return m["make"] == "tap" or simple


def parts(marks: list[dict], simple: bool, color: str, wrong: str, scale: float = 1.0) -> list[dict]:
    """Las partes de `render3d.strokes`, en los ejes de la pieza (Z arriba). `scale` = píxeles de la pantalla por píxel."""
    got: dict[tuple, list] = {}
    for m in marks:
        if not drawn(m, simple):
            continue
        c, at, n = wrong if m["left"] != m["want"] else color, np.array(m["at"], float), np.array(m["n"], float)
        R, a, z = m["major"] / 2, m["from"], m["to"]
        ends = [a] + ([z] if m["through"] else [])
        got.setdefault((c, "mouth"), []).extend(_ring(at + n * h, n, R) for h in ends)
        k = max(1, min(COILS, int((z - a) / m["pitch"])))
        got.setdefault((c, "coil"), []).extend(_ring(at + n * (a + (z - a) * (i + 1) / k), n, m["r"] * 0.99, 20) for i in range(k))
        got.setdefault((c, "dash"), []).extend(_ring(at + n * h, n, R)[::2] for h in (a, z))
        rim = _ring(at, n, R, 4)[:, 0]
        cuts = np.linspace(a, z, 2 * 9)[:, None] * n
        got[c, "dash"].append(np.concatenate([np.stack([p + cuts[::2], p + cuts[1::2]], 1) for p in rim]))
    look = {"mouth": (2.8, 1.0, False), "coil": (1.2, 0.85, False), "dash": (1.6, 1.0, True)}
    return [{"seg": np.concatenate(v), "color": c, "width": look[k][0] * scale, "alpha": look[k][1], "through": look[k][2]} for (c, k), v in got.items()]
