"""Traer piezas para imprimir y ponerlas sobre la cama (sin Qt).

    info = read("pieza.stl")                       # como en SCULPT: qué trae y si hay que preguntar las unidades
    pieces, notes = from_file(info, units="mm")    # [{"name", "pos", "tri"}], cada una cerrada y donde estaba respecto a las demás
    pieces, notes = from_scene(escena, "Tapa")     # lo que da `render3d.link.read` de una pieza de FORMS o una figura de SCULPT

Leer, cerrar y volver las caras hacia fuera es cosa de `sculpt.bring`: aquí solo se ponen de pie sobre Z.
"""
from __future__ import annotations

import numpy as np

from sculpt import bring as B

read = B.read


def _stand(p: np.ndarray) -> np.ndarray:
    """De Y arriba, como trabaja PhootFlow, a Z arriba."""
    return np.column_stack([p[:, 0], -p[:, 2], p[:, 1]])


def from_file(info: dict, units: str | None = None, up: str | None = None) -> tuple[list[dict], list[str]]:
    from .check import _lids
    got = B.objects(info, units=units, up=up, lid=_lids)      # una cara plana que falta se pone tal cual: rehacer la pieza le cambia las medidas
    return [{"name": L["name"], "pos": _stand(L["mesh"]["pos"]), "tri": L["mesh"]["tri"]} for L in got["layers"]], got["notes"]


def from_scene(scene: dict, name: str) -> tuple[list[dict], list[str]]:
    return from_file({"name": name, "scene": scene, "ask": False, "up": "Y", "notes": []})


def join(pieces: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    """Varias en una, sin soldarlas."""
    from forms import export as FE
    return FE.join([(x["pos"], x["tri"]) for x in pieces])


def drop(p: np.ndarray, turn: np.ndarray | None = None) -> np.ndarray:
    """Girada (matriz de 3 × 3) y apoyada: lo más bajo en z = 0 y la esquina de su caja en (0, 0)."""
    p = np.asarray(p, float)
    p = p if turn is None else p @ np.asarray(turn, float).T
    return p - p.min(axis=0)


def turn_z(p: np.ndarray, degrees: float) -> np.ndarray:
    a = np.radians(degrees)
    c, s = np.cos(a), np.sin(a)
    if degrees % 90 == 0:                                 # exacto: un cuarto de vuelta no mueve nada por redondeo
        c, s = np.round(c), np.round(s)
    return drop(p, np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]))


def letter(cell: float = 5.0, tall: float = 3.0) -> tuple[np.ndarray, np.ndarray]:
    """Una F maciza de 3 × 5 casillas, apoyada en plano: no es igual que su reflejo, y se nota a simple vista."""
    on = {(0, j) for j in range(5)} | {(1, 4), (2, 4), (1, 2)}
    ids: dict = {}
    tri: list = []

    def v(i, j, k):
        return ids.setdefault((i, j, k), len(ids))

    def quad(a, b, c, d):
        tri.extend([(a, b, c), (a, c, d)])
    for i, j in sorted(on):
        quad(v(i, j, 1), v(i + 1, j, 1), v(i + 1, j + 1, 1), v(i, j + 1, 1))
        quad(v(i, j, 0), v(i, j + 1, 0), v(i + 1, j + 1, 0), v(i + 1, j, 0))
        for (di, dj), (p, q) in (((0, -1), ((i, j), (i + 1, j))), ((1, 0), ((i + 1, j), (i + 1, j + 1))), ((0, 1), ((i + 1, j + 1), (i, j + 1))), ((-1, 0), ((i, j + 1), (i, j)))):
            if (i + di, j + dj) not in on:
                quad(v(*p, 0), v(*q, 0), v(*q, 1), v(*p, 1))
    return np.array(list(ids), float) * (cell, cell, tall), np.array(tri, np.int64)
