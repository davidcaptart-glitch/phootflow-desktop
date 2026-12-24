"""La pieza mirada capa a capa, en una rejilla (numpy + OpenCV, sin Qt).

    g = grid(pos, tri, 0.4)          # {"in": dentro o fuera (x, y, z), "org", "v"[, "vz": alto de capa, si es otro]}
    look(g) → {"islands", "cups", "trapped", "layers"}

- **Isla**: un trozo de capa que empieza sin nada debajo. En resina se queda pegado al fondo; en filamento cae.
- **Ventosa**: hueco que, en alguna capa, solo está abierto hacia la capa siguiente. La cuba lo cierra y tira de él. Lo que se abre contra
  la cama también cuenta: mientras está pegada, la cama lo tapa.
- **Hueco cerrado**: aire que no llega a salir nunca. Con resina, se queda llena.

Se mira en cubos de lado `v`, no en las capas de la impresora: lo más fino que un cubo se puede escapar. Quien enseña el resultado lo dice.
"""
from __future__ import annotations

import cv2
import numpy as np

from sculpt import remesh as RM
from sculpt.progress import beat

CELLS = 40_000_000
BUBBLE_MM3 = 1.0                            # por debajo de una gota no es un hueco: es la rejilla


class Exact(RM.Surface):
    """`Surface` con el índice exacto de FLANN: el de siempre se salta a veces el triángulo más cercano, y aquí se miden paredes."""

    def __init__(self, p: np.ndarray, t: np.ndarray, h: float):
        super().__init__(p, t, h)
        self.ix = cv2.flann.Index((self.tri.mean(axis=1) - self.org).astype(np.float32), {"algorithm": 4})


def pitch(p: np.ndarray, want: float, cells: int = CELLS) -> float:
    """El cubo pedido, o el más pequeño que cabe en la memoria prevista."""
    size, v = np.ptp(p, axis=0), float(want)
    while np.prod(np.ceil(size / v) + 4) > cells:
        v *= 1.03
    return v


def grid(p: np.ndarray, t: np.ndarray, v: float, aside=(0.0, 0.0, 0.0)) -> dict:
    """`aside`: corrida esa parte de un cubo. Una piel sacada de una rejilla no se puede mirar con la misma: sus puntos caen en los rayos."""
    p = np.asarray(p, float)
    dim = tuple((np.ceil(np.ptp(p, axis=0) / v).astype(int) + 4).tolist())
    if np.prod(dim, dtype=float) > RM.MAX_CELLS:
        raise ValueError("La pieza es demasiado grande para mirarla con ese detalle")
    org = p.min(axis=0) - v * (np.array([1.3713, 1.2937, 1.4171]) + aside)      # como `remesh.skin`: ningún punto justo en una cara recta
    return {"in": RM._inside(p, t, org, v, dim, True), "org": org, "v": v}


def spot(g: dict, x, y, z) -> list[float]:
    return (g["org"] + np.array([g["v"], g["v"], g.get("vz", g["v"])]) * np.array([x, y, z], float)).tolist()


class Union:
    def __init__(self):
        self.up = [0]                                     # 0 = el aire de fuera

    def new(self, n: int) -> int:
        k = len(self.up)
        self.up += range(k, k + n)
        return k

    def root(self, i: int) -> int:
        while self.up[i] != i:
            self.up[i] = self.up[self.up[i]]
            i = self.up[i]
        return i

    def join(self, a: int, b: int) -> None:
        a, b = self.root(a), self.root(b)
        self.up[max(a, b)] = min(a, b)


def _pairs(a: np.ndarray, b: np.ndarray, n: int) -> np.ndarray:
    """Qué trozos de una capa tocan a cuáles de la otra (el 0 no es ninguno)."""
    k = (a > 0) & (b > 0)
    u = a[k].astype(np.int64) * n + b[k]
    u = np.unique(u[np.append(True, u[1:] != u[:-1])]) if len(u) else u          # las repetidas seguidas no se ordenan
    return np.column_stack([u // n, u % n])


def _first(lab: np.ndarray, n: int) -> np.ndarray:
    """Un cubo (x, y) de cada trozo de una capa."""
    k = np.zeros(n, np.int64)
    k[lab.reshape(-1)] = np.arange(lab.size)
    return np.column_stack(np.unravel_index(k, lab.shape))


def regions(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """(de qué trozo es cada cubo, cuántos hay); 0 = ninguno. Se tocan por una cara."""
    out, u, last = np.zeros(mask.shape, np.int32), Union(), None
    for k in range(mask.shape[2]):
        n, lab = cv2.connectedComponents(np.ascontiguousarray(mask[:, :, k]).astype(np.uint8), connectivity=4)
        base = u.new(n - 1) - 1
        lab = np.where(lab > 0, lab + base, 0)
        if last is not None:
            for a, b in _pairs(last, lab, base + n + 1):
                u.join(int(a), int(b))
        out[:, :, k] = last = lab
    root = np.array([u.root(i) for i in range(len(u.up))])
    ids, inv = np.unique(root, return_inverse=True)       # el 0 sigue siendo el 0
    return inv.reshape(-1)[out], len(ids) - 1


def look(g: dict, least_mm2: float = 1.0) -> dict:
    """`least_mm2`: ventosas más pequeñas que esto no se cuentan. Cada aviso lleva `at`, un punto en mm, y su superficie."""
    ins, v, vz = g["in"], g["v"], g.get("vz", g["v"])
    u, islands, cups = Union(), [], {}
    used = np.nonzero(ins.any(axis=(0, 1)))[0]
    area, where, solid, last, floor = {}, {}, None, None, ()
    for k in range(int(used[0]), int(used[-1]) + 1) if len(used) else ():
        beat()
        now = np.ascontiguousarray(ins[:, :, k]).astype(np.uint8)
        n, lab, st, mid = cv2.connectedComponentsWithStats(now, connectivity=8)
        if solid is not None:
            held = np.unique(lab[cv2.dilate(solid, np.ones((3, 3), np.uint8)) > 0])
            new = np.setdiff1d(np.arange(1, n), held)
            one = _first(lab, n) if len(new) else ()
            for i in new:
                islands.append({"at": spot(g, *one[i], k), "mm2": float(st[i, cv2.CC_STAT_AREA] * v * v)})
        # el aire: el que toca el borde de la rejilla es el de fuera
        m, air = cv2.connectedComponents(1 - now, connectivity=4)
        out = air[0, 0]
        base = u.new(m - 1) - 1
        size, one = np.bincount(air.reshape(-1), minlength=m), _first(air, m)
        name = np.arange(m) + base
        name[0], name[out] = -1, 0
        air = name[air] + 1                               # 1 = fuera; los demás, su número + 1; 0 = pieza
        if last is not None:
            for a, b in _pairs(last, air, base + m + 2):
                u.join(int(a) - 1, int(b) - 1)
        for i in range(1, m):
            if i != out:
                j = int(name[i])
                area[j] = int(size[i])
                where[j] = (*one[i], k)
        now_open = {}
        for i in range(1, m):                             # lo que aún no ha salido por abajo ni por los lados
            if i != out and (r := u.root(int(name[i]))):
                now_open[r] = now_open.get(r, 0) + int(size[i])
        for r, a in now_open.items():
            if a * v * v >= least_mm2 and a > cups.get(r, (0,))[0]:
                cups[r] = (a, next(where[int(name[i])] for i in range(1, m) if i != out and u.root(int(name[i])) == r))
        if solid is None:
            floor = np.unique(air)
        solid, last = now, air
    if last is not None:                                  # por encima de la última capa todo es aire, y por debajo también al soltarla de la cama
        for i in (*np.unique(last), *floor):
            if i > 1:
                u.join(int(i) - 1, 0)
    trapped = {}
    for j, a in area.items():
        if r := u.root(j):
            trapped[r] = trapped.get(r, 0) + a
    # lo que acabó saliendo fue mientras tanto una ventosa; lo que no sale nunca ya va en `trapped`
    big = [{"at": spot(g, *at), "mm2": float(a * v * v)} for r, (a, at) in cups.items() if u.root(r) == 0]
    return {"islands": islands, "cups": sorted(big, key=lambda c: -c["mm2"]), "layers": len(used), "v": v,
            "trapped": [{"at": spot(g, *where[r]), "mm3": float(a * v * v * vz)} for r, a in sorted(trapped.items(), key=lambda x: -x[1])
                                                                                if a * v * v * vz >= BUBBLE_MM3]}
