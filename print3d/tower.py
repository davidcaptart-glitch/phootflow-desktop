"""Aprovechar la altura: unas sobre otras, una dentro del hueco de otra y torres de iguales (numpy, sin Qt). Son **propuestas**.

    got = fill([{"id", "solid", "qty"}], printer, gap)               # {"trays": [{"items", "height"}], "left"}; con flat=True, en una planta
    rows = nest(host, movers, others, printer, gap)                  # meter piezas en el hueco de otra
    step(solid, sep)                                                  # cuánto sube cada una en una torre, con `sep` mm entre una y otra
    air(bodies, limit)                                                # lo que cuelga sin nada debajo: {"mm3", "flying", "tall"}
    tell(una planta, en altura, printer, …)                           # qué se gana y qué cuesta

Cada pieza **se baja desde arriba** hasta quedar a `gap` de lo que tiene debajo y a los lados. Por eso ninguna queda enganchada: quitándolas al
revés, todas salen hacia arriba. A cambio, huecos a los que solo se llega de lado no se aprovechan. No es la mejor colocación posible.
Se trabaja con puntos de `px` mm contando siempre de más; quien coloca lo comprueba luego con `clash`.
"""
from __future__ import annotations

import numpy as np

from sculpt import mesh as M
from sculpt.progress import beat, tick

from . import clash as CL
from . import plate as PL

SIDE = 40                                   # puntos a lo largo de la pieza mayor
BED = 260                                   # y de la cama
UP = 1e-3


def _yaw(deg: float) -> np.ndarray:
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    if deg % 90 == 0:
        c, s = np.round(c), np.round(s)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def turns(tilt: bool) -> list[np.ndarray]:
    """Cómo se prueba a ponerla: girada sobre la cama; con `tilt`, también apoyada en sus otros lados (y entonces cambian sus soportes)."""
    x = [np.eye(3)] + ([np.array(r, float) for r in ([[1, 0, 0], [0, 0, -1], [0, 1, 0]], [[1, 0, 0], [0, -1, 0], [0, 0, -1]], [[1, 0, 0], [0, 0, 1], [0, -1, 0]],
                                                     [[0, 0, 1], [0, 1, 0], [-1, 0, 0]], [[0, 0, -1], [0, 1, 0], [1, 0, 0]])] if tilt else [])
    return [_yaw(a) @ r for r in x for a in (0, 90, 180, 270, 45, 135, 225, 315)]


class Shape:
    """Una pieza en una postura, mirada desde arriba y desde abajo en puntos de `px`: lo más alto y lo más bajo de cada uno."""

    def __init__(self, solid, rot: np.ndarray, px: float, shift=(0.0, 0.0)):
        q = solid.cloud(px / 1.5)[0] @ np.asarray(rot, float).T
        full = solid.p @ np.asarray(rot, float).T
        self.rot, self.low = np.asarray(rot, float), full.min(axis=0)
        self.size = full.max(axis=0) - self.low
        q = q - self.low
        c = np.floor((q[:, :2] + shift) / px + 1e-9).astype(np.int64)
        self.dim = tuple((c.max(axis=0) + 1).tolist())
        k = c[:, 0] * self.dim[1] + c[:, 1]
        n = self.dim[0] * self.dim[1]
        bot, top = np.full(n, np.inf), np.full(n, -np.inf)
        np.minimum.at(bot, k, q[:, 2])
        np.maximum.at(top, k, q[:, 2])
        self.bot, self.top = bot.reshape(self.dim), top.reshape(self.dim)
        self.cells = np.argwhere(np.isfinite(self.bot))
        self.under = self.bot[self.cells[:, 0], self.cells[:, 1]]
        self._grown: dict = {}

    def grown(self, gap: float, px: float) -> tuple[int, np.ndarray]:
        """(r, techo): por encima de qué altura queda libre, con `gap` alrededor en todas las direcciones. El mapa crece r puntos por lado."""
        if gap not in self._grown:
            r = int(np.ceil(gap / px)) + 1
            out = np.full((self.dim[0] + 2 * r, self.dim[1] + 2 * r), -np.inf)
            for i in range(-r, r + 1):
                for j in range(-r, r + 1):
                    d = px * np.hypot(max(abs(i) - 1, 0), max(abs(j) - 1, 0))          # lo más cerca que pueden estar dos puntos de esas casillas
                    if d < gap or not (i or j):
                        part = out[r + i:r + i + self.dim[0], r + j:r + j + self.dim[1]]
                        np.maximum(part, self.top + np.sqrt(max(gap * gap - d * d, 0.0)), out=part)
            self._grown[gap] = r, out
        return self._grown[gap]

    def same(self, o: "Shape") -> bool:
        """Puesta así se ve igual: no hace falta probar las dos."""
        if self.dim != o.dim or np.abs(self.size - o.size).max() > 0.02:
            return False
        a, b = np.isfinite(self.bot), np.isfinite(o.bot)
        both = a & b
        return (a != b).mean() < 0.02 and all(np.abs(x[both] - y[both]).mean() < 0.02 for x, y in ((self.bot, o.bot), (self.top, o.top)))


class Bed:
    """Una bandeja llenándose. `low[k]`: para cada forma, lo más bajo que puede quedar con su esquina en cada punto."""

    def __init__(self, w: float, d: float, tall: float, px: float, gap: float):
        self.w, self.d, self.tall, self.px, self.gap = w, d, tall, px, gap
        self.n = int(w / px + 1e-9), int(d / px + 1e-9)
        self.low: dict = {}
        self.roof = np.zeros(self.n)
        self.done: list = []

    def _over(self, s: Shape, a, b) -> np.ndarray:
        """Lo más bajo de `s` con la esquina en [a, b), sobre lo que hay."""
        size = tuple(np.maximum(np.subtract(b, a), 0))
        out = np.zeros(size)
        for (i, j), z in zip(s.cells.tolist(), s.under.tolist()):
            np.maximum(out, self.roof[a[0] + i:b[0] + i, a[1] + j:b[1] + j] - z, out=out)
        return out

    def add(self, s: Shape, at, z: float) -> None:
        """`at`: su esquina, en puntos."""
        r, top = s.grown(self.gap, self.px)
        a, b = np.subtract(at, r), np.add(at, np.subtract(top.shape, r))
        p, q = np.maximum(a, 0), np.minimum(b, self.n)
        if (q <= p).any():
            return
        part = self.roof[p[0]:q[0], p[1]:q[1]]
        np.maximum(part, top[p[0] - a[0]:q[0] - a[0], p[1] - a[1]:q[1] - a[1]] + z, out=part)
        for key, (t, low) in self.low.items():
            u, v = np.maximum(p - np.array(t.dim) + 1, 0), np.minimum(q, low.shape)
            if (v > u).all():
                low[u[0]:v[0], u[1]:v[1]] = self._over(t, u, v)

    def seat(self, key, s: Shape, flat: bool = False, within=None) -> tuple | None:
        """El sitio que deja la pieza más baja: (alto que queda, z, i, j). `within`: solo ahí ((i0, j0), (i1, j1), techo)."""
        if s.size[0] > self.w + UP or s.size[1] > self.d + UP or s.size[2] > self.tall + UP:
            return None
        if key not in self.low:
            m = [max(1, int(np.floor((v - e) / self.px + 1e-6)) + 1) for v, e in zip((self.w, self.d), s.size)]
            m = np.minimum(m, np.subtract(self.n, s.dim) + 1)                       # las casillas a medias del borde no se usan
            if (m < 1).any():
                return None
            self.low[key] = s, self._over(s, np.zeros(2, int), m)
        z = self.low[key][1]
        lim = self.tall - s.size[2] + UP
        i0 = j0 = 0
        if within:
            (i0, j0), (i1, j1), roof = within
            i0, j0 = max(i0, 0), max(j0, 0)
            z = z[i0:max(i1 - s.dim[0] + 1, i0), j0:max(j1 - s.dim[1] + 1, j0)]
            lim = min(lim, roof)
        if not z.size:
            return None
        k = int(z.argmin())                                                          # a igual altura, el primero: hacia una esquina
        i, j = divmod(k, z.shape[1])
        h = float(z[i, j])
        if h > lim or flat and h > UP:
            return None
        return h + s.size[2], h, i + i0, j + j0


def _shapes(solid, tilt: bool, px: float) -> list[Shape]:
    out: list[Shape] = []
    for r in turns(tilt):
        beat()
        s = Shape(solid, r, px)
        if not any(s.same(o) for o in out):
            out.append(s)
    return out


def _item(key, s: Shape, x: float, y: float, z: float) -> dict:
    """Una copia como la guarda la bandeja (`plate.pose`)."""
    o = {"id": key[0], "copy": key[1], "x": round(float(x), 3), "y": round(float(y), 3), "turned": False, "locked": False}
    if np.allclose(s.rot, PL.QUARTER):
        o["turned"] = True
    elif not np.allclose(s.rot, np.eye(3)):
        o.update(rot=s.rot.tolist(), size=s.size.tolist(), low=s.low.tolist())
    if z > UP:
        o["z"] = round(float(z) + 5e-4, 3)
    return o


def pitch(solids: list, w: float, d: float, gap: float) -> float:
    big = max(float((s.hi - s.lo).max()) for s in solids)
    return max(gap / 3, big / SIDE, max(w, d) / BED, 0.05)


def fill(pieces: list[dict], printer: dict, gap: float, flat: bool = False, tilt: bool = False, tall: float | None = None, keep: list[dict] = ()) -> dict:
    """`pieces`: [{"id", "solid", "qty", "tilt": si se puede volcar (no: va vaciada)}]. `keep`: copias que no se mueven, con su "tray". `tall`: hasta qué altura."""
    w, d, z = PL.bed(printer)
    m, z = printer.get("margin_mm") or 0.0, min(z, tall or z)
    if gap is None or gap < 0:
        raise ValueError("Di cuánta separación dejar entre piezas")
    if sum(int(x["qty"]) for x in pieces) > PL.MAX_COPIES:
        raise ValueError(f"Son más de {PL.MAX_COPIES} copias: repártelas en varios trabajos")
    by = {x["id"]: x for x in pieces}
    if not by:
        return {"trays": [], "left": []}
    px = pitch([x["solid"] for x in pieces], w, d, gap)
    shapes = {x["id"]: _shapes(x["solid"], tilt and x.get("tilt", True), px) for x in pieces}
    fixed: dict[int, list] = {}
    for k in keep:
        if k["id"] in by and k["copy"] < by[k["id"]]["qty"]:
            fixed.setdefault(int(k.get("tray", 0)), []).append(k)
    held = {(k["id"], k["copy"]) for rows in fixed.values() for k in rows}
    # las grandes antes: las pequeñas se meten luego en lo que dejan
    order = sorted(pieces, key=lambda x: -float(np.prod(x["solid"].hi - x["solid"].lo)))
    todo = [(x["id"], c) for x in order for c in range(int(x["qty"])) if (x["id"], c) not in held]
    left = []
    for x in pieces:
        if not any(s.size[2] <= z + UP and s.size[0] <= w + UP and s.size[1] <= d + UP for s in shapes[x["id"]]):
            why = "Pasa de la altura" if any(s.size[0] <= w + UP and s.size[1] <= d + UP for s in shapes[x["id"]]) else "No cabe en la cama"
            left += [{"id": i, "copy": c, "why": why} for i, c in todo if i == x["id"]]
            todo = [k for k in todo if k[0] != x["id"]]
    trays, total, n = [], max(len(todo), 1), 0
    while todo or n <= max(fixed, default=-1):
        b, items = Bed(w, d, z, px, gap), []
        for k in fixed.get(n, ()):
            r, _at = PL.pose(k, by[k["id"]]["solid"].hi - by[k["id"]]["solid"].lo)
            at = np.array([k["x"] - m, k["y"] - m])
            c = np.floor(at / px)
            b.add(Shape(by[k["id"]]["solid"], r, px, at - c * px), c.astype(int), k.get("z") or 0.0)
            items.append({a: v for a, v in k.items() if a != "tray"})
        full: set = set()
        rest = []
        for key in todo:
            tick((total - len(todo) + len(items)) / total)
            if key[0] in full:                                                       # si una no cabía, sus iguales tampoco
                rest.append(key)
                continue
            best = None
            for q, s in enumerate(shapes[key[0]]):
                got = b.seat((key[0], q), s, flat)
                if got and (best is None or (round(got[0], 2), round(got[1], 2), got[2] + got[3]) < best[0]):
                    best = (round(got[0], 2), round(got[1], 2), got[2] + got[3]), s, got
            if best is None:
                full.add(key[0])
                rest.append(key)
                continue
            _c, s, (_top, h, i, j) = best
            b.add(s, (i, j), h)
            items.append(_item(key, s, m + i * px, m + j * px, h))
        if todo and len(rest) == len(todo):
            if not fixed.get(n):                                                     # ni en una vacía
                left += [{"id": i, "copy": c, "why": "No cabe en la cama"} for i, c in rest]
                break
        todo = rest
        trays.append(items)
        n += 1
    return {"trays": [{"tray": i, "items": x, "height": _tall(x, by)} for i, x in enumerate(trays)], "left": left}


def _tall(items: list[dict], by: dict) -> float:
    return max((PL.extent(o, by[o["id"]]["solid"].hi - by[o["id"]]["solid"].lo)[2] + (o.get("z") or 0.0) for o in items), default=0.0)


def nest(host: dict, movers: list[dict], others: list[dict], printer: dict, gap: float, tilt: bool = True) -> list[dict]:
    """Meter `movers` ([{"key", "solid", "tilt"}]) en el hueco de `host` sin tocar `others` (cuerpos como los de `clash`). Las que caben, ya puestas.

    Cuenta como dentro la que baja al menos la mitad de su altura por debajo del borde."""
    w, d, z = PL.bed(printer)
    m = printer.get("margin_mm") or 0.0
    lo, hi = CL.box(host)
    size = float(max((hi - lo)[:2].max(), *(float((x["solid"].hi - x["solid"].lo).max()) for x in movers)))
    px = max(gap / 3, size / 70, max(w, d) / 500, 0.05)
    b = Bed(w, d, z, px, gap)
    for o in [host, *others]:
        a = CL.box(o)[0]
        at = a[:2] - m
        c = np.floor(at / px)
        b.add(Shape(o["solid"], o["rot"], px, at - c * px), c.astype(int), float(a[2]))
    zone = np.floor((lo[:2] - m) / px).astype(int), np.ceil((hi[:2] - m) / px).astype(int)
    kinds: dict = {}
    out = []
    for n, x in enumerate(movers):
        tick(n / len(movers))
        i = x["solid"].n
        if i not in kinds:
            kinds[i] = _shapes(x["solid"], tilt and x.get("tilt", True), px)
        best = None
        for q, s in enumerate(kinds[i]):
            got = b.seat((i, q), s, within=(*zone, float(hi[2]) - s.size[2] / 2))
            if got and got[1] > UP and (best is None or got[0] < best[1][0] - 0.01):
                best = s, got
        if best is None:
            continue
        s, (_t, h, i, j) = best
        b.add(s, (i, j), h)
        out.append(_item(x["key"], s, m + i * px, m + j * px, h))
    return out


def nudge(body: dict, others: list[dict], printer: dict, gap: float) -> tuple[float, float, float] | None:
    """El sitio más cercano, en su misma postura y a su misma altura, donde queda a `gap` de las demás: la esquina de su caja (x, y, z).

    Si a su altura no hay, el que menos la suba. None si no cabe en esa bandeja."""
    w, d, z = PL.bed(printer)
    m = printer.get("margin_mm") or 0.0
    px = max(gap / 3, float((body["solid"].hi - body["solid"].lo).max()) / SIDE, max(w, d) / 400, 0.05)
    b = Bed(w, d, z, px, gap)
    for o in others:
        beat()
        a = CL.box(o)[0]
        at = a[:2] - m
        c = np.floor(at / px)
        b.add(Shape(o["solid"], o["rot"], px, at - c * px), c.astype(int), float(a[2]))
    s, now = Shape(body["solid"], body["rot"], px), CL.box(body)[0]
    if b.seat(0, s) is None:
        return None
    low = b.low[0][1]
    ok = low <= min(float(now[2]), z - s.size[2]) + UP
    top = max(float(now[2]), 0.0)
    if not ok.any():
        fit = low <= z - s.size[2] + UP
        top = float(low[fit].min())
        ok = low <= top + UP
    i, j = np.nonzero(ok)
    k = int(((i * px + m - now[0]) ** 2 + (j * px + m - now[1]) ** 2).argmin())
    return m + float(i[k]) * px, m + float(j[k]) * px, top


def step(solid, sep: float, rot=None) -> float:
    """Cuánto más arriba va cada una en una torre para que entre dos iguales queden `sep` mm en cualquier dirección. Las que encajan suben menos que su alto."""
    r = np.eye(3) if rot is None else np.asarray(rot, float)
    px = max(sep / 3, float((solid.hi - solid.lo).max()) / 160, 0.05)
    s = Shape(solid, r, px)
    k, top = s.grown(sep, px)
    up = max(float((top[s.cells[:, 0] + k, s.cells[:, 1] + k] - s.under).max()), sep)
    a = {"key": 0, "solid": solid, "rot": r, "at": np.zeros(3)}
    for _ in range(4):                                     # se contó de más: se ajusta con la distancia de verdad
        got = CL.pair(a, {**a, "at": np.array([0, 0, up])}, sep + 4 * px)
        if got is None or "how" in got or got["mm"] <= sep + 0.01:
            break
        less = up - (got["mm"] - sep)
        if "how" in (CL.pair(a, {**a, "at": np.array([0, 0, less])}, sep) or {}):
            break
        up = less
    for _ in range(6):
        got = CL.pair(a, {**a, "at": np.array([0, 0, up])}, sep)
        if got is None or got.get("mm", 0) > sep - 0.01:
            break
        up += max(sep - got.get("mm", 0.0), 0.01)
    return round(up + 5e-4, 3)


def most(solid, up: float, printer: dict) -> int:
    """Cuántas caben en una torre."""
    h = float((solid.hi - solid.lo)[2])
    return max(1, int((PL.bed(printer)[2] - h) / up + 1e-6) + 1) if h <= PL.bed(printer)[2] else 0


def towers(pieces: list[dict], printer: dict, gap: float, tall: dict, keep: list[dict] = ()) -> dict:
    """Repartir con torres. `pieces`: como en `plate.arrange`. `tall`: {pieza: (cuántas por torre, cuánto sube cada una)}; las demás, sueltas."""
    held = {(k["id"], k["copy"]) for k in keep}
    blocks, who = [], {}
    for x in pieces:
        n, up = tall.get(x["id"], (1, 0.0))
        free = [c for c in range(int(x.get("qty", 1))) if (x["id"], c) not in held]
        if n < 2:
            blocks.append(x)
            continue
        for k in range(0, len(free), n):
            part = free[k:k + n]
            name = f"\0{x['id']}\0{k // n}"
            blocks.append({"id": name, "size": [*x["size"][:2], x["size"][2] + (len(part) - 1) * up], "qty": 1})
            who[name] = x["id"], part, up
        blocks.append({**x, "qty": max((c + 1 for i, c in held if i == x["id"]), default=0)})      # solo por las que llevan candado
    got = PL.arrange([b for b in blocks if b["qty"]], printer, gap, keep)
    for t in got["trays"]:
        items = []
        for o in t["items"]:
            if o["id"] not in who:
                if not (o["id"] in tall and tall[o["id"]][0] > 1) or (o["id"], o["copy"]) in held:
                    items.append(o)
                continue
            i, part, up = who[o["id"]]
            for k, c in enumerate(part):
                items.append({**o, "id": i, "copy": c, **({"z": round(k * up, 3)} if k else {}), **({"tower": o["id"].replace("\0", "-").strip("-")} if len(part) > 1 else {})})
        t["items"] = items
    got["left"] = [y for x in got["left"] for y in ([{**x, "id": who[x["id"]][0], "copy": c} for c in who[x["id"]][1]] if x["id"] in who else
                                                    [x] if not (x["id"] in tall and tall[x["id"]][0] > 1) else [])]
    return got


# ------------------------------------------------------------------ lo que cuesta
def air(bodies: list[dict], limit_deg: float = 45.0) -> dict:
    """Por encima: el aire que hay debajo de lo que cuelga, hasta la cama o hasta la pieza de abajo.

    {"mm3", "between": la parte que se apoya en otra pieza, "flying": claves de las que no tocan la cama, "tall": lo más largo de un soporte}.
    Lo que cuelga dentro de una pieza, sobre ella misma, no se cuenta."""
    if not bodies:
        return {"mm3": 0.0, "between": 0.0, "flying": [], "tall": 0.0}
    lo, hi = np.min([CL.box(b)[0] for b in bodies], axis=0), np.max([CL.box(b)[1] for b in bodies], axis=0)
    px = max(float((hi - lo)[:2].max()) / 400, 0.1)
    down = -np.sin(np.radians(limit_deg)) - 1e-6
    maps, made = [], {}
    for b in bodies:
        beat()
        s, rot = b["solid"], np.asarray(b["rot"], float)
        key = s.n, np.round(rot, 6).tobytes()
        if key not in made:
            q, own, _h = s.cloud(px / 1.5)
            q = q @ rot.T
            n = M.face_normals(s.p, s.t) @ rot.T
            n = n[:, 2] / np.maximum(np.linalg.norm(n, axis=1), 1e-300)
            low = q.min(axis=0)
            q = q - low
            c = np.floor(q[:, :2] / px).astype(np.int64)
            dim = tuple((c.max(axis=0) + 1).tolist())
            k = c[:, 0] * dim[1] + c[:, 1]
            bot, top, hang = np.full(dim[0] * dim[1], np.inf), np.full(dim[0] * dim[1], -np.inf), np.full(dim[0] * dim[1], np.inf)
            np.minimum.at(bot, k, q[:, 2])
            np.maximum.at(top, k, q[:, 2])
            f = n[own] < down
            np.minimum.at(hang, k[f], q[f, 2])
            hang[hang > bot + px] = np.inf                                        # lo que cuelga por encima de la propia pieza
            made[key] = dim, top.reshape(dim), hang.reshape(dim)
        dim, top, hang = made[key]
        at = CL.box(b)[0]
        maps.append((np.round((at[:2] - lo[:2]) / px).astype(int), dim, top + at[2], hang + at[2], float(at[2])))
    total = between = tall = 0.0
    for i, (a, dim, _top, hang, _z) in enumerate(maps):
        under = np.zeros(dim)
        for j, (c, dj, top, _h, _zj) in enumerate(maps):
            p, q = np.maximum(a, c), np.minimum(a + dim, c + dj)
            if i != j and (q > p).all():
                mine = under[p[0] - a[0]:q[0] - a[0], p[1] - a[1]:q[1] - a[1]]
                t = top[p[0] - c[0]:q[0] - c[0], p[1] - c[1]:q[1] - c[1]]
                np.maximum(mine, np.where(t <= hang[p[0] - a[0]:q[0] - a[0], p[1] - a[1]:q[1] - a[1]] + 1e-6, t, 0), out=mine)
        on = np.isfinite(hang)
        gap = np.where(on, np.where(on, hang, 0) - under, 0)
        gap[gap < 0.05] = 0
        total += float(gap.sum()) * px * px
        between += float(gap[under > 0].sum()) * px * px
        tall = max(tall, float(gap.max(initial=0)))
    return {"mm3": total, "between": between, "flying": [b["key"] for b, m in zip(bodies, maps) if m[4] > UP], "tall": tall}


def _n(v: float) -> str:
    return f"{v:.0f}"


def tell(flat: dict, high: dict, printer: dict) -> dict:
    """{"gain": [frases], "cost": [frases], "worth": True | False | None}. `flat` y `high`: {"most": piezas en la bandeja más llena, "trays", "count",
    "height", "air", "seconds" (resina, de todas; None = no se sabe)}. Nada de esto se ha impreso: son cuentas."""
    resin = printer.get("kind") == "resin"
    gain, cost = [], []
    word = "cuba" if resin else "bandeja"
    if not (high["air"]["flying"] or high["count"] > flat["count"] or high["trays"] < flat["trays"]):
        return {"gain": [], "cost": ["Ya caben igual en una planta: apilar no te ahorra nada."], "worth": False}
    if high["count"] > flat["count"]:
        gain.append(f"Caben {high['count'] - flat['count']} piezas que en una planta no tienen sitio.")
    if high["trays"] < flat["trays"]:
        gain.append(f"Lo haces en {high['trays']} {word}{'s' if high['trays'] > 1 else ''} en vez de {flat['trays']}: menos veces que quitar piezas y preparar la máquina.")
    elif high["most"] > flat["most"]:
        gain.append(f"En la primera {word} van {high['most']} piezas en vez de {flat['most']}.")
    a, b = flat.get("seconds"), high.get("seconds")
    if a and b and b < a * 0.98:
        gain.append("En total tarda menos: el tiempo de resina depende de la altura, no de cuántas piezas pongas.")
    if not gain:
        return {"gain": [], "cost": ["Ya caben igual en una planta: apilar no te ahorra nada."], "worth": False}
    fly = len(high["air"]["flying"])
    if fly:
        cost.append(f"{fly} pieza{'s van' if fly > 1 else ' va'} en el aire y pide{'n' if fly > 1 else ''} soportes" +
                    (", también apoyados en las piezas de abajo: más marcas que lijar." if high["air"]["between"] > 1 else "."))
    if high["height"] > flat["height"] * 1.02:
        cost.append(f"Cada {word} sube de {_n(flat['height'])} a {_n(high['height'])} mm" + (" y tarda más." if resin else "."))
    if resin and a and b and b > a * 1.02:
        cost.append("En total tarda más.")
    if not resin:
        cost.append("Con filamento no se gana tiempo por pieza: cuenta lo que se dibuja, y los soportes también se dibujan.")
        cost.append("Si una pieza de abajo se suelta, se pierden las de encima.")
    more = high["air"]["mm3"] - flat["air"]["mm3"]
    worth = None if resin else more < 0.5 * high.get("mm3", 0.0) if high.get("mm3") else None
    return {"gain": gain, "cost": cost, "worth": worth}
