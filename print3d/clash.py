"""Si las piezas de una bandeja se pisan, van muy juntas o no se podrían separar, **por su forma** y no por su caja (numpy + OpenCV, sin Qt).

    a = Solid(pos, tri)                                   # una vez por malla: vale para todas sus copias
    got = look([{"key": k, "solid": a, "rot": R, "at": d}…], gap=2)
    # {"clash": [{"a", "b", "at": [[x, y, z]…], "how": "cross" | "touch" | "inside"}], "close": [{"a", "b", "mm", "at"}],
    #  "stuck": [{"who": [clave…], "how": "chain" | "inside"}]}

- **clash**: se atraviesan, se tocan o una está metida en lo macizo de la otra. Saldrían pegadas.
- **close**: no se tocan, pero hay menos de lo pedido entre ellas, en cualquier dirección.
- **stuck**: no se tocan y aun así **no hemos encontrado por dónde sacarla**. Se prueba a llevarse cada pieza en línea recta, por muchas
  direcciones y en cualquier orden. Una que salga girando (un tornillo en su tuerca) también queda aquí: no se dice que sea imposible.

Las distancias se miden desde puntos repartidos por la piel; el cruce, triángulo contra triángulo.
"""
from __future__ import annotations

import itertools

import numpy as np

from sculpt import mesh as M
from sculpt import remesh as RM
from sculpt.progress import beat, tick

from . import layers as L
from .check import _buried

TOUCH = 0.01                                # mm: más juntas que esto es tocarse
POINTS = 70_000                             # por pieza, como mucho
SPOTS = 40
PIXELS = (70, 260)                          # puntos a lo largo de la pieza al mirar por dónde sale
MOST_DIRS = 70
_COUNT = itertools.count()


class Solid:
    """Una malla cerrada y lo que hace falta para preguntarle distancias. Se prepara solo lo que se usa."""

    def __init__(self, p: np.ndarray, t: np.ndarray):
        self.n = next(_COUNT)                             # su número: el que usa `known`
        self.p, self.t = np.asarray(p, float), np.asarray(t, np.int64)
        self.lo, self.hi = self.p.min(axis=0), self.p.max(axis=0)
        self.area = RM.surface_area(self.p, self.t)
        self.least = (self.area / POINTS) ** 0.5
        self._clouds: dict = {}
        self._sf = None
        self._hull = None

    def cloud(self, h: float) -> tuple[np.ndarray, np.ndarray, float]:
        """(puntos de la piel, triángulo de cada uno, paso): ningún sitio de la piel queda a más de 1,5 pasos de un punto."""
        h = self.least * 1.25 ** np.ceil(max(0.0, np.log(max(h, 1e-9) / self.least) / np.log(1.25)) - 1e-9)      # pasos contados: así se reutilizan
        if h not in self._clouds:
            tri, own = RM.soup(self.p, self.t, h)
            q, own = np.vstack([tri.mean(axis=1), tri.reshape(-1, 3)]), np.concatenate([own, np.repeat(own, 3)])
            cell = np.floor((q - self.lo) / (h / 2)).astype(np.int64)
            dim = cell.max(axis=0) + 1
            _u, k = np.unique((cell[:, 0] * dim[1] + cell[:, 1]) * dim[2] + cell[:, 2], return_index=True)
            if len(self._clouds) > 3:
                self._clouds.pop(next(iter(self._clouds)))
            self._clouds[h] = q[k], own[k], h
        return self._clouds[h]

    @property
    def sf(self):
        if self._sf is None:
            self._sf = L.Exact(self.p, self.t, max(self.least, float((self.hi - self.lo).max()) / 80))
        return self._sf

    def corners(self) -> np.ndarray:
        """Unos pocos puntos con la misma caja que la pieza, la gires como la gires (los más salientes en muchas direcciones)."""
        if self._hull is None:
            k = np.arange(400) + 0.5
            z, a = 1 - k / 200, np.pi * (1 + 5 ** 0.5) * k
            d = np.vstack([np.column_stack([np.sqrt(1 - z * z) * np.cos(a), np.sqrt(1 - z * z) * np.sin(a), z]), np.eye(3), -np.eye(3)])
            self._hull = self.p[np.unique([int((self.p @ v).argmax()) for v in d])]
        return self._hull


def box(b: dict) -> tuple[np.ndarray, np.ndarray]:
    """La caja de un cuerpo en la bandeja."""
    if "box" not in b:
        q = b["solid"].p @ np.asarray(b["rot"]).T + b["at"]
        b["box"] = q.min(axis=0), q.max(axis=0)
    return b["box"]


def _far(a: dict, b: dict) -> float:
    (al, ah), (bl, bh) = box(a), box(b)
    return float(np.linalg.norm(np.maximum(0, np.maximum(al - bh, bl - ah))))


def _near(a: dict, b: dict, h: float, reach: float):
    """Los puntos de `a` a menos de `reach` de `b`: (punto en la bandeja, su triángulo, distancia, dentro de b) y el paso usado."""
    q, own, h = a["solid"].cloud(h)
    q = q @ a["rot"].T + a["at"]
    lo, hi = box(b)
    k = ((q > lo - reach) & (q < hi + reach)).all(axis=1)
    q, own = q[k], own[k]
    if not len(q):
        return q, own, np.zeros(0), np.zeros(0, bool), h
    x, sf = (q - b["at"]) @ b["rot"], b["solid"].sf
    f, bar, d = sf.at(x, k=6)
    deep = np.sum((x - sf.take(sf.p, f, bar)) * sf.n[f], axis=1) < 0
    return q, own, d, deep, h


def _join(la, ha, lb, hb, cell: float):
    """Parejas (i, j) de cajas de una lista y de la otra que se tocan, por tandas. Ninguna caja es mucho mayor que `cell`."""
    org = np.minimum(la.min(axis=0), lb.min(axis=0)) - cell
    dim = np.floor((np.maximum(ha.max(axis=0), hb.max(axis=0)) - org) / cell).astype(np.int64) + 2

    def spread(lo, hi):
        a, b = np.floor((lo - org) / cell).astype(np.int64), np.floor((hi - org) / cell).astype(np.int64)
        n = b - a + 1
        cnt = n.prod(axis=1)
        f = np.repeat(np.arange(len(lo)), cnt)
        k = np.arange(len(f)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        c = np.empty((len(f), 3), np.int64)
        for d in range(3):
            c[:, d], k = a[f, d] + k % n[f, d], k // n[f, d]
        return (c[:, 0] * dim[1] + c[:, 1]) * dim[2] + c[:, 2], f
    ka, fa = spread(la, ha)
    kb, fb = spread(lb, hb)
    o = np.argsort(kb, kind="stable")
    kb, fb = kb[o], fb[o]
    s, e = np.searchsorted(kb, ka, "left"), np.searchsorted(kb, ka, "right")
    n = e - s
    part = np.cumsum(n) // 3_000_000
    for g in np.unique(part[n > 0]):
        beat()
        m = np.nonzero((part == g) & (n > 0))[0]
        i = np.repeat(m, n[m])
        j = fb[np.arange(len(i)) - np.repeat(np.cumsum(n[m]) - n[m], n[m]) + s[i]]
        i = fa[i]
        ok = ((la[i] <= hb[j]) & (lb[j] <= ha[i])).all(axis=1)
        yield i[ok], j[ok]


def _cross(a: np.ndarray, b: np.ndarray, cell: float) -> np.ndarray:
    """Dónde un triángulo de `a` atraviesa uno de `b` (triángulos sueltos): el centro de cada uno de `a` que lo hace."""
    hit = np.zeros(len(a), bool)
    for i, j in _join(a.min(axis=1), a.max(axis=1), b.min(axis=1), b.max(axis=1), cell):
        for e in range(3):
            hit[i[M._pierces(a[i, e], a[i, (e + 1) % 3], b[j])]] = True
            hit[i[M._pierces(b[j, e], b[j, (e + 1) % 3], a[i])]] = True
    return a[hit].mean(axis=1)


def _few(q: np.ndarray, n: int = SPOTS) -> list:
    return q[np.linspace(0, len(q) - 1, min(n, len(q))).astype(int)].tolist() if len(q) else []


def pair(a: dict, b: dict, gap: float) -> dict | None:
    """Lo que pasa entre dos cuerpos: {"how", "at"} si chocan, {"mm", "at"} con lo que hay entre ellos si es menos de `gap`, o None."""
    if _far(a, b) >= max(gap, TOUCH):
        return None
    h = max(gap / 3, 0.05)
    for s in (a["solid"], b["solid"]):
        h = max(h, s.least) if gap else max(h, s.least, float((s.hi - s.lo).max()) / 200)
    qa, oa, da, ia, ha = _near(a, b, h, max(gap, 2 * h))
    qb, ob, db, ib, hb = _near(b, a, h, max(gap, 2 * h))
    if not len(qa) and not len(qb):
        return None
    cover = 1.5 * max(ha, hb)
    d, q = np.concatenate([da, db]), np.vstack([qa, qb])
    least = float(d.min())
    if least <= cover:
        # las caras que pueden cruzarse, en trozos de un paso para que ninguna sea enorme al lado de las demás
        def faces(x, own, near):
            s = x["solid"]
            tri = s.p[s.t[np.unique(own[near <= cover])]]
            tri, _o = RM.soup(tri.reshape(-1, 3), np.arange(3 * len(tri)).reshape(-1, 3), cover)
            return tri @ x["rot"].T + x["at"]
        fa, fb = faces(a, oa, da), faces(b, ob, db)
        if len(fa) and len(fb):
            at = _cross(fa, fb, cover)
            if len(at):
                return {"how": "cross", "at": _few(at)}
        if least < TOUCH:
            return {"how": "touch", "at": _few(q[d < TOUCH])}
    for x, y, pts, deep in ((a, b, qa, ia), (b, a, qb, ib)):            # sin tocarse las pieles, una dentro de lo macizo de la otra
        if deep.any():
            k = pts[deep][np.linspace(0, deep.sum() - 1, min(5, int(deep.sum()))).astype(int)]
            if _buried(y["solid"].p, y["solid"].t, (k - y["at"]) @ y["rot"]).any():
                return {"how": "inside", "at": _few(k)}
    return {"mm": least, "at": _few(q[[int(d.argmin())]])} if least < gap * 0.99 - 1e-6 else None


# ------------------------------------------------------------------ por dónde se saca
def _axes(bodies: list[dict]) -> np.ndarray:
    """Hacia dónde probar a llevárselas: arriba, las 26 de un cubo, las de cada pieza y las que van de una a otra."""
    g = np.array([[x, y, z] for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if x or y or z], float)
    out = [np.array([[0, 0, 1.0]]), g[np.abs(g).sum(axis=1) == 1], g]
    if len(bodies) <= 12:
        mid = [sum(box(b)) / 2 for b in bodies]
        for i, b in enumerate(bodies):
            q = b["solid"].p - b["solid"].p.mean(axis=0)
            for m in (np.asarray(b["rot"]).T, np.linalg.eigh(q.T @ q)[1].T @ np.asarray(b["rot"]).T):
                out += [m, -m]
            out.append(np.array([mid[i] - m for j, m in enumerate(mid) if j != i]).reshape(-1, 3))
    d = np.vstack(out)
    d = d[np.linalg.norm(d, axis=1) > 1e-9]
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    keep: list = []
    for v in d:
        if all(v @ k < 0.9995 for k in keep):
            keep.append(v)
    return np.array(keep[:MOST_DIRS])


def _blocks(maps: list) -> np.ndarray:
    """[i, j]: al llevarse i por esa dirección, choca con j."""
    n = len(maps)
    out = np.zeros((n, n), bool)
    at, end = np.array([m[0] for m in maps]), np.array([m[0] + m[1].shape for m in maps])
    top, low = np.array([m[2].max() for m in maps]), np.array([m[1].min() for m in maps])
    for i in range(n):
        for j in np.nonzero((at[i] < end).all(axis=1) & (at < end[i]).all(axis=1) & (top > low[i]))[0]:
            if i != j:
                a, b = np.maximum(at[i], at[j]), np.minimum(end[i], end[j])
                p, q = a - at[i], a - at[j]
                s = b - a
                out[i, j] = bool((maps[j][2][q[0]:q[0] + s[0], q[1]:q[1] + s[1]] > maps[i][1][p[0]:p[0] + s[0], p[1]:p[1] + s[1]]).any())
    return out


def escape(bodies: list[dict], room: float) -> list[dict]:
    """De un grupo de piezas cuyas cajas se meten unas en otras, las que no salen. `room`: lo menos que hay entre dos de ellas."""
    size = max(float((b["solid"].hi - b["solid"].lo).max()) for b in bodies)
    fine = float(np.clip(room / 2.5, size / PIXELS[1], size / PIXELS[0]))
    # mirando a lo grueso se ven choques que no hay, no al revés: si así ya salen todas, no hace falta más
    if fine < size / PIXELS[0] * 0.7 and not _held(bodies, size / PIXELS[0]):
        return []
    return _held(bodies, fine)


def _held(bodies: list[dict], px: float) -> list[dict]:
    clouds = [b["solid"].cloud(px / 1.6)[0] @ np.asarray(b["rot"]).T + b["at"] for b in bodies]
    left, seen = list(range(len(bodies))), []
    for d in _axes(bodies):
        beat()
        u = np.cross(d, [1.0, 0, 0] if abs(d[0]) < 0.9 else [0, 1.0, 0])
        u /= np.linalg.norm(u)
        A = np.stack([u, np.cross(d, u), d])
        maps = []
        for i in left:
            q = clouds[i] @ A.T
            c = np.floor(q[:, :2] / px).astype(np.int64)
            at = c.min(axis=0)
            c -= at
            dim = tuple((c.max(axis=0) + 1).tolist())
            k = c[:, 0] * dim[1] + c[:, 1]
            lo, hi = np.full(dim[0] * dim[1], np.inf), np.full(dim[0] * dim[1], -np.inf)
            np.minimum.at(lo, k, q[:, 2])
            np.maximum.at(hi, k, q[:, 2])
            maps.append((at, lo.reshape(dim), hi.reshape(dim)))
        b = np.zeros((len(bodies), len(bodies)), bool)
        b[np.ix_(left, left)] = _blocks(maps)
        seen.append(b)
        while True:                                       # se van quitando las que tienen salida: dejan sitio a las demás
            out = [i for i in left if any(not s[i, left].any() for s in seen)]
            if not out:
                break
            left = [i for i in left if i not in out]      # de una vez vale: cada una salía con todas las demás puestas
        if len(left) < 2:
            return []
    hold = np.logical_and.reduce(seen)
    found = []
    for i in left:
        for j in left:
            if hold[i, j] and (i < j or not hold[j, i]):
                (al, ah), (bl, bh) = box(bodies[i]), box(bodies[j])
                in_j, in_i = (al >= bl).all() and (ah <= bh).all(), (bl >= al).all() and (bh <= ah).all()
                found.append({"who": [bodies[k]["key"] for k in ((j, i) if in_i and not in_j else (i, j))], "how": "inside" if in_i or in_j else "chain"})
    return found or [{"who": [bodies[i]["key"] for i in left], "how": "chain"}]


def _groups(n: int, links: list[tuple[int, int]]) -> list[list[int]]:
    up = list(range(n))

    def root(i):
        while up[i] != i:
            i = up[i]
        return i
    for i, j in links:
        up[root(i)] = root(j)
    by: dict = {}
    for i in range(n):
        by.setdefault(root(i), []).append(i)
    return [g for g in by.values() if len(g) > 1]


def look(bodies: list[dict], gap: float, known: dict | None = None) -> dict:
    """`known`: parejas ya miradas, por cómo está una respecto a la otra; mover una pieza solo vuelve a mirar las suyas."""
    bodies = [{**b, "rot": np.asarray(b["rot"], float), "at": np.asarray(b["at"], float)} for b in bodies]
    known = {} if known is None else known
    lo, hi = (np.array([box(b)[k] for b in bodies]).reshape(-1, 3) for k in (0, 1))
    pairs, clash, close, links, room = [], [], [], [], {}
    for i in range(len(bodies)):
        near = ((lo[i] < hi[i + 1:] + gap + TOUCH) & (lo[i + 1:] < hi[i] + gap + TOUCH)).all(axis=1)
        pairs += [(i, i + 1 + int(j)) for j in np.nonzero(near)[0]]
    for n, (i, j) in enumerate(pairs):
        tick(0.8 * n / len(pairs))
        a, b = bodies[i], bodies[j]
        r = a["rot"].T @ b["rot"]
        key = (a["solid"].n, b["solid"].n, np.round(r, 5).tobytes(), np.round((b["at"] - a["at"]) @ a["rot"], 4).tobytes(), gap)
        if key not in known:
            got = pair(a, b, gap)
            if got:                                       # se apunta en el sitio de la primera: vale para otra pareja igual
                got = {**got, "at": (np.asarray(got["at"]) - a["at"]) @ a["rot"]}
            known[key] = got
        got = known[key]
        mm = gap
        if got:
            got = {**got, "a": a["key"], "b": b["key"], "at": (got["at"] @ a["rot"].T + a["at"]).tolist()}
            (clash if "how" in got else close).append(got)
            mm = got.get("mm", 0.0)
        if "how" not in (got or {}) and (lo[i] < hi[j]).all() and (lo[j] < hi[i]).all():
            links.append((i, j))
            room[i, j] = mm
    stuck, bad = [], {k for c in clash for k in (c["a"], c["b"])}
    groups = _groups(len(bodies), links)
    for n, g in enumerate(groups):
        tick(0.8 + 0.2 * n / len(groups))
        g = [i for i in g if bodies[i]["key"] not in bad]                # lo que choca ya se dice; se mira al separarlo
        if len(g) > 1:
            least = min((v for (i, j), v in room.items() if i in g and j in g), default=gap)
            key = ("out", tuple((bodies[i]["solid"].n, np.round(bodies[i]["rot"], 5).tobytes(), np.round(bodies[i]["at"] - bodies[g[0]]["at"], 3).tobytes()) for i in g))
            if key not in known:
                known[key] = [{"who": [next(i for i in g if bodies[i]["key"] == k) for k in s["who"]], "how": s["how"]} for s in escape([bodies[i] for i in g], least)]
                known[key] = [{**s, "who": [g.index(i) for i in s["who"]]} for s in known[key]]
            stuck += [{"who": [bodies[g[i]]["key"] for i in s["who"]], "how": s["how"]} for s in known[key]]
    return {"clash": clash, "close": sorted(close, key=lambda c: c["mm"]), "stuck": stuck}
