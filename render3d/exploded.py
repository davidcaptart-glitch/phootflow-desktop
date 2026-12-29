"""Enseñar cómo está hecho: las piezas separadas (el despiece) y el interior abierto por un corte. Sin Qt. Ni los modelos ni la escena cambian.

Va en cada toma, así que una cámara lo enseña montado y otra abierto, y el vídeo entre las dos lo abre solo:

- `shot["apart"]` = {`way`: hacia dónde se separan (`WAYS`), `amount`: 0…100}
- `shot["cut"]` = {`axis`: «x», «y» o «z», `at`: cuánto se quita, 0…100 % de lo que mide, `flip`: por el otro lado, `skip`: piezas que se
  quedan enteras, `color`: el del corte; sin él, el de cada material}

`dress(escena, toma)` devuelve la escena vestida así: los objetos en su sitio de ahora y en `sc["away"]` el plano de cada uno, que va con la
pieza cuando se separa. Lo pintan el visor y las imágenes (`pbr.SceneRenderer`). Sin nada de esto devuelve la misma escena.
"""
from __future__ import annotations

import re

import numpy as np

from render3d import scene as SC

WAYS = {"out": "Hacia fuera", "y": "En vertical", "x": "A lo ancho", "z": "A lo hondo"}
AXES = "xyz"
GAP, SAME = 0.25, 0.04                       # hueco entre dos filas, en partes de lo que mide la fila media; y lo que se cuenta como la misma altura
OPEN = 0.002                                 # aristas sueltas que se perdonan para tratar una pieza como maciza


def _num(v, lo, hi, default=0.0):
    return min(hi, max(lo, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else default


def clean(s: dict) -> None:
    """Deja en la toma `s` solo lo que se usa."""
    a, c = s.get("apart"), s.get("cut")
    if isinstance(a, dict) and _num(a.get("amount"), 0, 100) > 0:
        s["apart"] = {"way": a.get("way") if a.get("way") in WAYS else "out", "amount": _num(a["amount"], 0, 100)}
    else:
        s.pop("apart", None)
    if isinstance(c, dict) and _num(c.get("at"), 0, 100) > 0:
        s["cut"] = {"axis": c.get("axis") if c.get("axis") in tuple(AXES) else "z", "at": _num(c["at"], 0, 100), "flip": bool(c.get("flip")),
                    "skip": [str(i) for i in c.get("skip") or () if isinstance(i, str)] if isinstance(c.get("skip"), (list, tuple)) else []}
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c.get("color"))):
            s["cut"]["color"] = c["color"]
    else:
        s.pop("cut", None)


def pieces(sc: dict, hidden=(), most: int = 10 ** 9) -> list[tuple[str, set]]:
    """(nombre, sus objetos) de cada pieza a la vista, el fondo aparte. Si son más de `most`, juntas por el modelo del que vienen."""
    seen = {n["id"] for n in SC.visible_nodes(sc, set(hidden)) if n.get("mesh") and n.get("role") != "backdrop"}
    by, up = {n["id"]: n for n in sc["nodes"]}, {}
    for i in seen:
        r, been = i, {i}
        while len(seen) > most and by[r].get("parent") in by and by[r]["parent"] not in been:
            r = by[r]["parent"]
            been.add(r)
        up.setdefault(r, set()).add(i)
    return [(n.get("name") or "Objeto", up[n["id"]]) for n in sc["nodes"] if n["id"] in up]


def offsets(sc: dict, way: str, hidden=()) -> dict:
    """{objeto: cuánto se aparta (mm) con todo separado}. Nada baja del suelo que ya pisa."""
    wm, boxes = SC.world_matrices(sc), {}
    for _name, ids in pieces(sc, hidden):
        for i in ids:
            lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
            for p in (sc["meshes"].get(SC.node(sc, i)["mesh"]) or {"prims": ()})["prims"]:
                if len(p["pos"]):
                    q = p["pos"] @ wm[i][:3, :3].T + wm[i][:3, 3]
                    lo, hi = np.minimum(lo, q.min(axis=0)), np.maximum(hi, q.max(axis=0))
            if np.isfinite(lo).all():
                boxes[i] = (lo, hi)
    if len(boxes) < 2:
        return {}
    low, high = np.min([b[0] for b in boxes.values()], axis=0), np.max([b[1] for b in boxes.values()], axis=0)
    if way == "out":
        out = {i: (lo + hi) / 2 - (low + high) / 2 for i, (lo, hi) in boxes.items()}
    else:
        out = _rows(boxes, AXES.index(way), low, high)
    drop = min(boxes[i][0][1] + d[1] for i, d in out.items()) - low[1]
    return {i: d - [0, min(drop, 0.0), 0] for i, d in out.items()}


def _rows(boxes: dict, k: int, low, high) -> dict:
    """En fila por ese eje, sin tocarse y en el orden en que están. Las que van a la misma altura sin estorbarse (cuatro tornillos) salen juntas."""
    other, near = [j for j in range(3) if j != k], SAME * max(float(high[k] - low[k]), 1e-9)
    mid = {i: float(lo[k] + hi[k]) / 2 for i, (lo, hi) in boxes.items()}
    rows: list[list] = []
    for i in sorted(boxes, key=lambda i: (round(mid[i] / near), -float(np.prod((boxes[i][1] - boxes[i][0])[other])), i)):
        lo, hi = boxes[i]
        free = rows and abs(mid[rows[-1][0]] - mid[i]) <= near and all((lo[other] >= boxes[j][1][other]).any() or (hi[other] <= boxes[j][0][other]).any() for j in rows[-1])
        rows[-1].append(i) if free else rows.append([i])
    span = [(min(boxes[i][0][k] for i in r), max(boxes[i][1][k] for i in r)) for r in rows]
    gap, at, out = GAP * float(np.mean([b - a for a, b in span])), 0.0, {}
    total = sum(b - a for a, b in span) + gap * (len(rows) - 1)
    at = float(low[k]) if k == 1 else float(low[k] + high[k] - total) / 2                 # en vertical, la de abajo no se mueve
    for r, (a, b) in zip(rows, span):
        for i in r:
            out[i] = np.zeros(3)
            out[i][k] = at - a
        at += b - a + gap
    return out


def plane(sc: dict, cut: dict, hidden=()) -> np.ndarray | None:
    """(normal, −distancia): lo que da más de cero se quita. Se mide sobre todo lo que hay, montado."""
    box = SC.bbox({**sc, "nodes": [n if n["id"] not in hidden else {**n, "visible": False} for n in sc["nodes"]]})
    if box is None:
        return None
    k, n = AXES.index(cut["axis"]), np.zeros(3)
    lo, hi = float(box[0][k]), float(box[1][k])
    n[k] = -1.0 if cut["flip"] else 1.0
    pad = 1e-4 * max(hi - lo, 1e-6)                                                      # justo en una cara no se sabría a qué lado cae
    at = (lo - pad + (hi - lo + 2 * pad) * cut["at"] / 100) if cut["flip"] else (hi + pad - (hi - lo + 2 * pad) * cut["at"] / 100)
    return np.append(n, -n[k] * at)


def dress(sc: dict, shot: dict | None, hidden=()) -> dict:
    """La escena como la enseña esa toma. Si ya viene vestida, tal cual."""
    a, c = (shot or {}).get("apart"), (shot or {}).get("cut")
    if not (a or c) or "away" in sc:
        return sc
    off = {i: d * a["amount"] / 100 for i, d in offsets(sc, a["way"], hidden).items()} if a else {}
    out = {**_moved(sc, off), "away": {}}
    p = plane(sc, c, hidden) if c else None
    if p is not None:
        for _name, ids in pieces(sc, hidden):
            for i in ids - set(c["skip"]):
                out["away"][i] = p - [0, 0, 0, float(p[:3] @ off[i])] if i in off else p
        out["cap"] = c.get("color") or ""
    return out


def _moved(sc: dict, off: dict) -> dict:
    if not off:
        return sc
    old = SC.world_matrices(sc)
    new = {i: m if i not in off else _shift(off[i]) @ m for i, m in old.items()}
    nodes = []
    for n in sc["nodes"]:
        i, up = n["id"], n.get("parent")
        if i in off or up in off:
            n = {**n, "matrix": (np.linalg.pinv(new[up]) if up in new else np.eye(4)) @ new[i]}
        nodes.append(n)
    return {**sc, "nodes": nodes}


def _shift(d) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = d
    return m


def between(a: dict, b: dict, u: float) -> dict:
    """{`apart`, `cut`} a mitad de camino entre dos tomas (`u` de 0 a 1). Si se abren hacia sitios distintos, se cierra y se vuelve a abrir."""
    out = {}
    for key, how, same in (("apart", "amount", ("way",)), ("cut", "at", ("axis", "flip"))):
        x, y = a.get(key), b.get(key)
        if not x and not y:
            continue
        one = x or y
        if x and y and any(x[k] != y[k] for k in same):
            one, v = (x, x[how] * (1 - 2 * u)) if u < 0.5 else (y, y[how] * (2 * u - 1))
        else:
            v = (x[how] if x else 0.0) * (1 - u) + (y[how] if y else 0.0) * u
            one = y if y and u >= 0.5 else one
        out[key] = {**one, how: v}
    clean(out)
    return out


def solid(prims) -> int:
    """1 si la pieza está cerrada, −1 si además viene del revés, 0 si está abierta (una tela, una carcasa sin grosor): esa se enseña hueca."""
    pos = [np.asarray(p["pos"], float) for p in prims if len(p["tri"])]
    if not pos:
        return 0
    base = np.cumsum([0, *map(len, pos)])
    tri = np.concatenate([np.asarray(p["tri"]) + b for p, b in zip([p for p in prims if len(p["tri"])], base)])
    q = np.concatenate(pos)
    lo, size = q.min(axis=0), max(float(np.ptp(q, axis=0).max()), 1e-9)
    k = np.round((q - lo) / size * 200000).astype(np.int64)                              # los vértices repetidos en las costuras son el mismo punto
    ids = np.unique(k[:, 0] * (1 << 40) + k[:, 1] * (1 << 20) + k[:, 2], return_inverse=True)[1].reshape(-1)
    t = ids[tri]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])]
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]).astype(np.int64)
    if not len(e):
        return 0
    way = np.where(e[:, 0] < e[:, 1], 1, -1)
    _u, inv = np.unique(e.min(axis=1) * (len(q) + 1) + e.max(axis=1), return_inverse=True)
    if np.count_nonzero(np.bincount(inv.reshape(-1), weights=way)) > OPEN * len(_u):
        return 0
    a, b, c = ((q[tri[:, j]] - lo) / size for j in range(3))
    return 1 if (np.cross(a, b) * c).sum() >= 0 else -1


def side(prims) -> int:
    """Hacia dónde miran las caras de una pieza que se sabe maciza aunque a su malla le falte algo: 1 hacia fuera, −1 del revés."""
    v = 0.0
    for p in prims:
        if len(p["tri"]):
            q = np.asarray(p["pos"], float)
            a, b, c = (q[np.asarray(p["tri"])[:, k]] - q.mean(axis=0) for k in range(3))
            v += float((np.cross(a, b) * c).sum())
    return -1 if v < 0 else 1


def rim(prims, m: np.ndarray, away) -> np.ndarray:
    """El contorno de la cara del corte: tramos (n × 2 × 3) en los ejes de la escena. `m`: dónde está la pieza."""
    a, out = np.asarray(away, float) @ m, []
    for p in prims:
        if not len(p["tri"]):
            continue
        q, t = np.asarray(p["pos"], float), np.asarray(p["tri"])
        h = q @ a[:3] + a[3]
        up = h[t] > 0
        t = t[up.any(axis=1) & ~up.all(axis=1)]
        if not len(t):
            continue
        ends = np.empty((len(t), 3, 3))
        cut = np.empty((len(t), 3), bool)
        for k in range(3):                                                                # en cada triángulo se cruzan dos de sus tres lados
            i, j = t[:, k], t[:, (k + 1) % 3]
            cut[:, k] = (h[i] > 0) != (h[j] > 0)
            u = np.where(cut[:, k], h[i] / np.where(cut[:, k], h[i] - h[j], 1.0), 0.0)
            ends[:, k] = q[i] + (q[j] - q[i]) * u[:, None]
        out.append(ends[cut].reshape(-1, 2, 3))
    if not out:
        return np.zeros((0, 2, 3))
    s = np.concatenate(out)
    s = s[np.linalg.norm(s[:, 1] - s[:, 0], axis=1) > 1e-9]
    return s @ m[:3, :3].T + m[:3, 3]
