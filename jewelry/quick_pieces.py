"""Colgantes, pendientes y pulseras dibujados al momento (sin Qt ni OCCT): se leen los mismos croquis de su receta de FORMS (`pieces`) y se giran o se levantan
aquí, sin unirlos. Mide lo mismo que el sólido, pero es para mirar mientras se elige: los agujeros pequeños no se ven hasta que el motor acaba.
"""
from __future__ import annotations

import functools
import json
import math

import numpy as np

from forms import doc as D
from forms import gems as GM
from forms import params as PA

from . import heads as H
from . import pieces as P

FRAME = {"XY": ((0, 0, 1), (1, 0, 0), (0, 1, 0)), "XZ": ((0, -1, 0), (1, 0, 0), (0, 0, 1)), "YZ": ((1, 0, 0), (0, 1, 0), (0, 0, 1))}
NAMES = ["band", "prongs", "rails", "bezel", "beads", "loose"]


def _loop(sk: dict) -> np.ndarray:
    """El contorno de un croquis, en orden, con las curvas en trozos."""
    at = {e["id"]: np.array(e["p"], float) for e in sk["entities"] if e["type"] == "point"}
    todo = [e for e in sk["entities"] if e["type"] in ("line", "arc", "circle") and not e.get("construction")]
    if len(todo) == 1:
        t = np.linspace(0, 2 * math.pi, 25)[:-1]
        return at[todo[0]["c"]] + todo[0]["r"] * np.stack([np.cos(t), np.sin(t)], axis=1)
    ends = lambda e: (e["a"], e["b"]) if e["type"] == "line" else (e["s"], e["e"])  # noqa: E731

    def walk(e, back):
        if e["type"] == "line":
            pts = [at[e["a"]], at[e["b"]]]
        else:
            c, a, b = at[e["c"]], at[e["s"]], at[e["e"]]
            t0, t1 = (math.atan2(*(q - c)[::-1]) for q in (a, b))
            d = (t1 - t0) % (2 * math.pi) if e.get("ccw", True) else -((t0 - t1) % (2 * math.pi))
            t = t0 + d * np.linspace(0, 1, 13)
            pts = list(c + np.linalg.norm(a - c) * np.stack([np.cos(t), np.sin(t)], axis=1))
        return pts[::-1] if back else pts
    first = todo.pop(0)
    out, here, start = walk(first, False)[:-1], ends(first)[1], ends(first)[0]
    while todo:
        e = next(e for e in todo if here in ends(e))
        todo.remove(e)
        back = ends(e)[1] == here
        out += walk(e, back)[:-1]
        here = ends(e)[0 if back else 1]
    assert here == start
    return np.array(out)


def _grid(rows: np.ndarray, wrap: bool) -> tuple[np.ndarray, np.ndarray]:
    """Una malla de filas cerradas de puntos; si no da la vuelta, con sus dos tapas."""
    k, m = rows.shape[:2]
    i, j = np.meshgrid(np.arange(k if wrap else k - 1), np.arange(m), indexing="ij")
    a, b, c, d = (((i + p) % k) * m + (j + q) % m for p, q in ((0, 0), (0, 1), (1, 1), (1, 0)))
    tri = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])
    pos = rows.reshape(-1, 3)
    if not wrap:
        lid = _lid(rows[0])
        tri = np.concatenate([tri, lid[:, ::-1], lid + (k - 1) * m])
    return pos, tri


def _lid(loop: np.ndarray) -> np.ndarray:
    """La tapa de un contorno plano, también si tiene entrantes: triángulos con el mismo sentido que el contorno."""
    m = len(loop)
    nxt = np.roll(loop, -1, axis=0)
    n = np.cross(loop - loop[0], nxt - loop[0]).sum(axis=0)
    a = np.eye(3)[np.argmin(np.abs(n))]
    x = np.cross(a, n)
    q = np.stack([loop @ x, loop @ np.cross(n, x)], axis=1)
    q /= max(np.ptp(q, axis=0).max(), 1e-300)
    side = lambda a, b, c: (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0])  # noqa: E731
    left, out = list(range(m)), []
    while len(left) > 3:
        k = len(left)
        i = np.array(left)
        a, b, c = q[np.roll(i, 1)], q[i], q[np.roll(i, -1)]
        turn = side(a, b, c)
        good = None
        for j in np.argsort(np.linalg.norm(a - c, axis=1)):    # la oreja más corta primero: salen triángulos menos alargados
            if turn[j] <= 1e-12:
                continue
            rest = np.delete(i, [j, (j - 1) % k, (j + 1) % k])
            p = q[rest]
            if not ((side(a[j], b[j], p) >= -1e-12) & (side(b[j], c[j], p) >= -1e-12) & (side(c[j], a[j], p) >= -1e-12)).any():
                good = int(j)
                break
        if good is None:                                       # puntos en línea: se quita el más plano
            good = int(np.argmin(np.abs(turn)))
        out.append((left[good - 1], left[good], left[(good + 1) % k]))
        left.pop(good)
    out.append(tuple(left))
    return np.array(out, np.int64)


def volume(pos, tri) -> float:
    a, b, c = (pos[tri[:, k]] for k in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def _out(pos, tri):
    f = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    tri = tri[np.linalg.norm(f, axis=1) > 1e-12]
    return pos, tri if volume(pos, tri) > 0 else tri[:, ::-1]


def _spun(f: dict, sk: dict, space, vals: dict):
    pts = _loop(sk["sketch"])
    at = {e["id"]: np.array(e["p"], float) for e in sk["sketch"]["entities"] if e["type"] == "point"}
    if f["axis"] in ("X", "Y"):
        p, q = np.zeros(2), np.array([1.0, 0] if f["axis"] == "X" else [0, 1.0])
    else:
        e = next(e for e in sk["sketch"]["entities"] if e["id"] == f["axis"])
        p, q = at[e["a"]], at[e["b"]]
    o, u = space(p[None])[0], space(q[None])[0] - space(p[None])[0]
    u /= np.linalg.norm(u)
    x, deg = space(pts) - o, PA.number(f["angle"], vals) if f.get("angle") is not None else 360.0
    whole = abs(deg) >= 360 - 1e-9
    n = max(3, math.ceil(abs(deg) / (4 if np.abs(np.cross(x, u)).max() > 8 else 10)))
    t = np.radians(np.linspace(0, deg, n + 1)[:-1 if whole else None])[:, None, None]
    along = (x @ u)[:, None] * u
    return _out(*(lambda g: (g[0] + o, g[1]))(_grid(along + np.cos(t) * (x - along) + np.sin(t) * np.cross(u, x), whole)))


def _tube(outer: np.ndarray, inner: np.ndarray):
    """Un canto con su hueco: cuatro filas que dan la vuelta."""
    m = len(outer[0])
    rows = np.stack([outer[0], outer[1], inner[1], inner[0]])
    pos, tri = _grid(rows, True)
    assert m == rows.shape[1]
    return _out(pos, tri)


def draw(part: dict, skip: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Lo que dibuja una receta desde la operación `skip`, como (puntos, triángulos)."""
    vals, sks, bodies, slabs = D.values(part), {}, {}, {}
    for i, f in enumerate(part["features"]):
        if i < skip:
            continue
        t, fid = f["type"], f["id"]
        if t == "sketch":
            n, x, y = (np.array(a, float) for a in FRAME[f["plane"]])
            off = PA.number(f.get("offset") or 0, vals)
            sks[fid] = (f, lambda q, n=n, x=x, y=y, off=off: q[:, :1] * x + q[:, 1:] * y + off * n, n)
            continue
        if t in ("extrude", "revolve"):
            sk, space, n = sks[f["sketch"]]
            to = f.get("body") or fid
            if t == "extrude":
                low = space(_loop(sk["sketch"]))
                ends = np.stack([low, low + n * PA.number(f["distance"], vals)])
                if f.get("op") == "cut":
                    if to in slabs and slabs[to].shape == ends.shape:
                        far = n * (slabs[to][0] @ n)[:, None]
                        base = low - n * (low @ n)[:, None]
                        bodies[to][0] = _tube(slabs[to], np.stack([base + far, base + n * (slabs[to][1] @ n)[:, None]]))
                    elif to in bodies:
                        bodies[to] = [_clip(m, low, n) for m in bodies[to]]
                    continue
                slabs[to], mesh = ends, _out(*_grid(ends, False))
            else:
                if f.get("op") == "cut":
                    continue
                mesh = _spun(f, sk, space, vals)
            bodies.setdefault(to, []).append(mesh)
        elif t == "rotate" and f.get("body") in bodies:
            from forms import place as PL
            m = np.array(PL.matrix(f, vals)).reshape(3, 4)
            bodies[f["body"]] = [(p @ m[:, :3].T + m[:, 3], k) for p, k in bodies[f["body"]]]
        elif t == "combine":
            gone = [bodies.pop(k, []) for k in f["tools"]]
            if f["op"] == "union":
                bodies.setdefault(f["target"], []).extend(x for g in gone for x in g)
    return join([m for b in bodies.values() for m in b])


def _clip(mesh, poly: np.ndarray, n: np.ndarray) -> tuple:
    """Corta la malla con un prisma de base convexa que la atraviesa a lo largo de `n`, y tapa cada corte."""
    pos, tri = mesh
    mid = poly.mean(axis=0)
    planes = []
    for a, b in zip(poly, np.roll(poly, -1, axis=0)):
        k = np.cross(b - a, n)
        k /= np.linalg.norm(k)
        planes.append((k, a @ k) if (mid - a) @ k < 0 else (-k, -(a @ k)))       # dentro: por debajo de todos
    keep, inside = [], pos[tri]
    for k, d in planes:
        (outer, inside), seam = _split(inside, k, d)
        keep.append(outer)
        seam = [s for s in seam if all((s @ k2 <= d2 + 1e-6).all() for k2, d2 in planes)]
        for loop in _chains(seam):
            lid = loop[_lid(loop)]
            f = np.cross(lid[:, 1] - lid[:, 0], lid[:, 2] - lid[:, 0]).sum(axis=0)
            keep.append(lid if f @ k < 0 else lid[:, ::-1])    # lo que queda está fuera: la tapa mira hacia dentro del corte
    every = np.concatenate(keep)
    pos, back = np.unique(np.round(every.reshape(-1, 3), 7), axis=0, return_inverse=True)
    tri = back.reshape(-1, 3)
    return pos, tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 2] != tri[:, 0])]


def _split(t: np.ndarray, k: np.ndarray, d: float) -> tuple:
    """Triángulos (n, 3, 3) partidos por un plano: ((los de encima, los de debajo), las rayas del corte)."""
    h = t @ k - d
    h[np.abs(h) < 1e-9] = 1e-9
    up = h > 0
    many = up.sum(axis=1)
    over, under, seam = [t[many == 3]], [t[many == 0]], []
    for one in (True, False):                                  # el vértice que se queda solo
        on = many == (1 if one else 2)
        q, g = t[on], h[on]
        if not len(q):
            continue
        i = np.argmax(up[on] == one, axis=1)
        r = np.arange(len(q))
        a, b, c = (q[r, (i + j) % 3] for j in range(3))
        ga, gb, gc = (g[r, (i + j) % 3][:, None] for j in range(3))
        ab, ac = a + (b - a) * ga / (ga - gb), a + (c - a) * ga / (ga - gc)
        tip, rest = np.stack([a, ab, ac], 1), np.concatenate([np.stack([ab, b, c], 1), np.stack([ab, c, ac], 1)])
        (over if one else under).append(tip)
        (under if one else over).append(rest)
        seam += list(np.stack([ab, ac], 1))
    return (np.concatenate(over), np.concatenate(under)), seam


def _chains(seam: list) -> list[np.ndarray]:
    """Las rayas de un corte, unidas en contornos cerrados."""
    at, near = {}, {}
    for s in seam:
        a, b = (tuple(np.round(p, 6)) for p in s)
        if a != b:
            at[a], at[b] = s
            near.setdefault(a, []).append(b)
            near.setdefault(b, []).append(a)
    out = []
    while near:
        here = start = next(iter(near))
        loop = [start]
        while near.get(here):
            to = near[here].pop()
            near[to].remove(here)
            if not near[here]:
                del near[here]
            here = to
            if here == start:
                break
            loop.append(here)
        if here in near and not near[here]:
            del near[here]
        if here == start and len(loop) > 2:
            out.append(np.array([at[p] for p in loop]))
    return out


def join(meshes: list) -> tuple[np.ndarray, np.ndarray]:
    if not meshes:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    n = np.cumsum([0] + [len(p) for p, _t in meshes[:-1]])
    return np.concatenate([p for p, _t in meshes]), np.concatenate([t + k for (_p, t), k in zip(meshes, n)])


# ------------------------------------------------------------------ la joya
def _key(r: dict) -> str:
    bare = lambda s: s and {k: v for k, v in s.items() if k != "gem"}  # noqa: E731
    return json.dumps({**{k: v for k, v in r.items() if k not in ("metal", "hand", "extra")}, "stone": bare(r["stone"]), "groups": [{**g, "stone": bare(g["stone"])} for g in r["groups"]]}, sort_keys=True)


@functools.lru_cache(64)
def _pieces(key: str, cast: str) -> dict[str, dict]:
    from . import quick as Q
    r, c = json.loads(key), json.loads(cast)
    r["metal"] = "silver925"
    part, skip, out = P.base(r, cast=c), 0, {}
    if r["stone"]:
        p = P.Pen("", "", P.measure(r, c))
        H.head(p.part, p.vals, H.Names(p.part["params"]), r["setting"], bool(c), seat=c["seat"] if c else "")
        skip = len(p.part["features"])
        out.update(Q._head(P.values(r, c), r["setting"], c))
    pos, tri = draw(part, skip)
    if len(tri):
        out.update(Q.shade(pos, tri, np.zeros(len(tri), np.int8), ["band"]))
    if r["groups"]:
        out["beads"] = _beads(r, c)
    got = {"": out}
    for o in P.others(r, c):
        pos, tri = draw(o["part"])
        got[o["id"]] = Q.shade(pos, tri, np.zeros(len(tri), np.int8), ["loose"])
    return got


def _beads(r: dict, cast: dict | None) -> tuple:
    from . import quick as Q
    g, at = r["groups"][0], P._spread(r, cast)
    w, step = g["stone"]["w"], g["stone"]["w"] + g["gap"]
    b = GM.bead(w, w, g["gap"], g["stone"], cast and {"polish": cast["out"], "extra": cast["extra"]})
    pin, out = Q._rod((0, b["lo"]), (0, b["hi"]), b["r"]), []
    spots = [(at[0]["p"] - at[0]["d"] * step / 2, at[0]), *(((a["p"] + b_["p"]) / 2, a) for a, b_ in zip(at, at[1:])), (at[-1]["p"] + at[-1]["d"] * step / 2, at[-1])]
    for p, q in spots:
        n, x = np.array([q["n"][0], 0, q["n"][1]]), np.array([q["d"][0], 0, q["d"][1]])
        for s in (1, -1):
            out.append(Q._to(np.stack([x, np.cross(n, x), n]), pin, np.array([p[0], s * b["side"], p[1]])))
    return Q._join(out)


def pieces(r: dict, cast: dict | None = None) -> dict[str, dict]:
    """{pieza: {trozo: (puntos, triángulos, normales)}}, cada una en sus propios ejes. No se tocan: son de la memoria."""
    return _pieces(_key(r), json.dumps(cast, sort_keys=True))


def mesh(r: dict, cast: dict | None = None) -> dict[str, tuple]:
    """La joya montada, por trozos, en los ejes del anillo (`quick.mesh`)."""
    from . import quick as Q
    out: dict[str, list] = {}
    got = pieces(r, cast)
    for k, m, at in P.layout(r, cast):
        for name, x in got[k].items():
            out.setdefault(name, []).append(P.turned(m, at, *x))
    return {k: Q._join(v) for k, v in out.items()}


def box(r: dict, which: str = "", cast: dict | None = None) -> np.ndarray:
    """Lo que ocupa una pieza en sus ejes: [[menor], [mayor]]."""
    pts = np.concatenate([x[0] for x in pieces(r, cast)[which].values()])
    return np.stack([pts.min(axis=0), pts.max(axis=0)])


def tall(r: dict) -> float:
    """mm de alto de la joya puesta: un colgante con su asa, un pendiente con su gancho."""
    pts = [x[0] @ m + at for k, m, at in P.layout(r) for x in pieces(r)[k].values()]
    z = np.concatenate(pts)[:, 2]
    return float(np.ptp(z))


def span(r: dict, cast: dict | None = None) -> tuple[str, float]:
    """La medida que se comprueba en cada versión: (cómo se llama, mm)."""
    if r["kind"] == "bracelet" and r["base"] in P.RIGID:
        return "Por dentro", P.around(r) - 2 * math.pi * (cast["out"] if cast else 0.0)
    b = np.ptp(box(r, "", cast), axis=0)
    if r["kind"] == "bracelet":
        return ("Un eslabón" if r["base"] == "links" else "La placa"), float(b[0])
    return ("Diámetro", float(b[0])) if r["base"] == "hoop" else ("Alto", float(b[1]))


def spots(r: dict) -> dict[str, tuple]:
    """Dónde enseñar cada aviso, en los ejes del anillo."""
    from . import quick as Q
    v, b, where = P.values(r), box(r), {k: (m, at) for k, m, at in reversed(P.layout(r))}
    main = lambda q: tuple(float(x) for x in np.array(q, float) @ where[""][0] + where[""][1])  # noqa: E731
    out = {"band": main([b[1][0] * 0.7, 0, b[1][2]]), "weight": main([0, b[0][1], b[1][2]]), "wrist": main([0, 0, b[0][2]])}
    if r["stone"]:
        out.update({k: main(q) for k, q in Q._head_spots(v, r["setting"]).items()})
    for k in ("asa", "gancho", "eslabon", "aguja"):
        if k in where:
            out["chain" if k == "asa" else k] = tuple(where[k][1])
    if r["kind"] == "pendant" and "chain" not in out:
        y, z = P.bail_at(r)
        out["chain"] = main([0, PA.number(y, v), PA.number(z, v)])
    from .checks_pieces import thin
    fine = {"La anilla": "chain", "El asa": "chain", "El gancho": "gancho", "La aguja": "aguja"}.get(thin(r)[0] if r["body"] or r["fit"] else "", "band")
    out["thin"] = out.get(fine) or out["band"]
    out["hand"] = out["wrist"]
    if "chain" in out:
        out["end"] = out["lean"] = out["chain"]
    for g in r["groups"]:
        at = P._spread(r)
        a = at[len(at) // 2]
        top = main([a["p"][0] + a["n"][0], 0, a["p"][1] + a["n"][1]])
        out.update({f"{c}@{g['id']}": top for c in ("between", "under", "rim", "culet")})
    from . import hand as HD
    for k, items in HD.lines(r).items():
        for c in ("culet", "under", "between"):
            out[f"{c}@{k}"] = main(items[0]["o"])
        out[f"touch@{k}+{k}"] = main(items[0]["o"])
    return {k: tuple(float(x) for x in q) for k, q in out.items()}
