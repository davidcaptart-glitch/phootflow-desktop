"""Contornos cerrados y agujeros del croquis (lo que FORMS extruye o revoluciona), sin Qt.

`profiles(sk)` → `Profiles(loops, regions, issues)`:
- **Lazos**: cadenas de curvas unidas extremo con extremo (por el mismo punto o a menos de `tol.LINEAR`), más los
  círculos, las elipses enteras y las B-splines cerradas. Cada `Loop` lleva sus aristas en orden `(id, invertida)`,
  su área con signo **exacta** (Green: forma cerrada en líneas, arcos y elipses; Gauss por tramo de nudos en la
  B-spline), su caja y su profundidad.
- **Regiones**: cada lazo de profundidad par con sus agujeros (los lazos de profundidad impar justo dentro). Para
  extruir: `outer` en sentido antihorario y `holes` en horario (`Loop.oriented()`).
- **Incidencias** (`Issue(kind, p, ents, message)`): `open` (un extremo suelto: el contorno queda abierto), `branch`
  (tres o más curvas en un punto: no se sabe por dónde sigue), `cross` (dos curvas se cruzan sin tocarse por los
  extremos, o una consigo misma), `arc_radius` (el fin de un arco no está a su radio: `model.issues`). Una cadena con alguna incidencia no da lazo; lo demás sí. Es la tabla del enlace vivo
  de §6.10: «El contorno queda abierto o se cruza: no se rehace y se señala el punto».
Lo de construcción no cuenta. Todo se calcula respecto a un punto del croquis (precisión lejos del origen).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import geom as GE
from . import intersect as IX
from . import model as M
from . import tol


@dataclass
class Issue:
    kind: str
    p: tuple[float, float]
    ents: list[str]
    message: str


@dataclass
class Loop:
    edges: list[tuple[str, bool]]            # (id de la curva, recorrida al revés)
    area: float                               # con signo: > 0 = antihorario
    bbox: tuple[float, float, float, float]
    depth: int = 0
    parent: int | None = None
    sample: tuple[float, float] = (0.0, 0.0)

    @property
    def ccw(self) -> bool:
        return self.area > 0

    def oriented(self, ccw: bool = True) -> list[tuple[str, bool]]:
        """Las aristas en el sentido pedido."""
        if self.ccw == ccw:
            return list(self.edges)
        return [(e, not rev) for e, rev in reversed(self.edges)]


@dataclass
class Region:
    outer: int
    holes: list[int] = field(default_factory=list)


@dataclass
class Profiles:
    loops: list[Loop]
    regions: list[Region]
    issues: list[Issue]

    @property
    def ok(self) -> bool:
        return not self.issues


def _fmt(p):
    return f"({p[0]:.3f}, {p[1]:.3f})"


# ------------------------------------------------------------------ área exacta (Green, ½∮ x dy − y dx)

def _area_term(cv: GE.Curve, o, ta=None, tb=None) -> float:
    ta = cv.t0 if ta is None else ta
    tb = cv.t1 if tb is None else tb
    if isinstance(cv, GE.Line):
        (x0, y0), (x1, y1) = cv.point(ta), cv.point(tb)
        x0, y0, x1, y1 = x0 - o[0], y0 - o[1], x1 - o[0], y1 - o[1]
        return 0.5 * (x0 * y1 - x1 * y0)
    if isinstance(cv, GE.Arc):
        cx, cy, r = cv.c[0] - o[0], cv.c[1] - o[1], cv.r
        a0, a1 = cv.angle(ta), cv.angle(tb)
        return 0.5 * (r * (cx * (math.sin(a1) - math.sin(a0)) - cy * (math.cos(a1) - math.cos(a0)))
                      + r * r * (a1 - a0))
    if isinstance(cv, GE.Ellipse):
        cx, cy = cv.c[0] - o[0], cv.c[1] - o[1]
        (Mx, My), (mx, my) = cv.M, cv.m
        dc, ds = math.cos(tb) - math.cos(ta), math.sin(tb) - math.sin(ta)
        return 0.5 * (cx * (My * dc + my * ds) - cy * (Mx * dc + mx * ds) + (Mx * my - My * mx) * (tb - ta))

    def f(t):
        x, y = cv.point(t)
        dx, dy = cv.tangent(t)
        return (x - o[0]) * dy - (y - o[1]) * dx
    cuts = [ta] + [k for k in cv.breaks() if ta < k < tb] + [tb]
    pts = [cv.point(ta + (tb - ta) * k / 32) for k in range(33)]
    far = max(abs(v) for p in (*pts, o) for v in p)
    floor = 1e-14 * far * sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))         # el redondeo de estas cuentas: por debajo no hay nada
    return 0.5 * sum(GE._integrate(f, a, b, floor=floor) for a, b in zip(cuts, cuts[1:]))


# ------------------------------------------------------------------ dentro / fuera

def _inside(p, loop_curves) -> bool:
    """Par-impar con un rayo casi horizontal (pendiente irracional para no rozar vértices) y cruces exactos."""
    far = 1e9
    ray = GE.Line(p, (p[0] + far, p[1] + far * 1e-3 * math.sqrt(2)))
    n = 0
    for cv in loop_curves:
        n += len(IX.intersect(ray, cv))
    return n % 2 == 1


# ------------------------------------------------------------------ cálculo

class Cancelled(Exception):
    """Lo pidió quien llama desde `progress`."""


FAST = True        # rejilla y barrido por cajas; False = comparar todo con todo (la referencia de las pruebas)
CELL = 1.0         # mm de la rejilla de extremos (mucho mayor que tol.LINEAR)


def _candidate_pairs(ids, curves):
    """Pares (i, j), i < j en el orden de `ids`, cuyas cajas se tocan (con `tol.LINEAR` de margen): barrido en x.
    Solo esos pueden cruzarse; el resultado es el mismo que comparar todos."""
    if not FAST:
        return [(i, j) for i in range(len(ids)) for j in range(i + 1, len(ids))]
    pad = tol.LINEAR * 4
    boxes = [curves[e].bbox() for e in ids]
    order = sorted(range(len(ids)), key=lambda k: boxes[k][0])
    active: list[int] = []
    out = []
    for k in order:
        x0, y0, x1, y1 = boxes[k]
        active = [a for a in active if boxes[a][2] + pad >= x0]
        for a in active:
            b = boxes[a]
            if b[1] - pad <= y1 and y0 - pad <= b[3]:
                out.append((a, k) if a < k else (k, a))
        active.append(k)
    out.sort()
    return out


def profiles(sk: dict, include_construction: bool = False, progress=None) -> Profiles:
    """`progress(hecho, total)` opcional; si devuelve False se cancela (`Cancelled`)."""
    ents = M.curves(sk, include_construction)
    curves = {e["id"]: GE.curve(sk, e) for e in ents}
    issues: list[Issue] = []
    o = None
    for e in ents:
        o = curves[e["id"]].point(curves[e["id"]].t0)
        break
    o = o or (0.0, 0.0)

    # nodos: extremos agrupados por punto compartido o por distancia
    nodes: list[tuple[float, float]] = []
    node_of_pid: dict[str, int] = {}
    grid: dict[tuple[int, int], list[int]] = {}

    def node(p, pid=None):
        if pid is not None and pid in node_of_pid:
            return node_of_pid[pid]
        if FAST:
            kx, ky = math.floor(p[0] / CELL), math.floor(p[1] / CELL)
            near = sorted(i for dx in (-1, 0, 1) for dy in (-1, 0, 1) for i in grid.get((kx + dx, ky + dy), ()))
        else:
            near = range(len(nodes))
        for i in near:                                   # el primero en orden, igual que recorrerlos todos
            q = nodes[i]
            if math.hypot(p[0] - q[0], p[1] - q[1]) <= tol.LINEAR:
                if pid is not None:
                    node_of_pid[pid] = i
                return i
        nodes.append((p[0], p[1]))
        grid.setdefault((math.floor(p[0] / CELL), math.floor(p[1] / CELL)), []).append(len(nodes) - 1)
        if pid is not None:
            node_of_pid[pid] = len(nodes) - 1
        return len(nodes) - 1

    closed_ids, edges = [], {}           # edges: id → (nodo inicio, nodo fin)
    for e in ents:
        cv = curves[e["id"]]
        if cv.closed:
            closed_ids.append(e["id"])
            continue
        a, b = cv.ends()
        ka = {"line": "a", "arc": "s"}.get(e["type"])
        kb = {"line": "b", "arc": "e"}.get(e["type"])
        na = node(a, e.get(ka) if ka else None)
        nb = node(b, e.get(kb) if kb else None)
        if na == nb and e["type"] in ("line", "arc"):
            continue                                         # degenerada (no debería existir)
        edges[e["id"]] = (na, nb)

    # cruces: interiores de dos curvas, o de una consigo misma
    ids = [e["id"] for e in ents]
    bad_ids: set[str] = set()
    pairs: dict[int, list[int]] = {}
    for i, j in _candidate_pairs(ids, curves):
        pairs.setdefault(i, []).append(j)
    step = max(1, len(ids) // 100)
    for i, a in enumerate(ids):
        if progress and i % step == 0 and progress(i, len(ids)) is False:
            raise Cancelled()
        ca = curves[a]
        if not isinstance(ca, GE.Line):                  # una recta no se cruza consigo misma
            for h in IX.self_intersect(ca):
                issues.append(Issue("cross", h.p, [a], f"La curva se cruza consigo misma en {_fmt(h.p)}"))
                bad_ids.add(a)
        for j in pairs.get(i, ()):
            b = ids[j]
            cb = curves[b]
            for h in IX.intersect(ca, cb):
                at_ends = (a in edges and any(math.hypot(h.p[0] - nodes[n][0], h.p[1] - nodes[n][1]) <= tol.LINEAR
                                              for n in edges[a])
                           and b in edges and any(math.hypot(h.p[0] - nodes[n][0], h.p[1] - nodes[n][1])
                                                  <= tol.LINEAR for n in edges[b]))
                if not at_ends:
                    issues.append(Issue("cross", h.p, [a, b], f"Dos curvas se cruzan en {_fmt(h.p)}"))
                    bad_ids.update((a, b))

    # arcos con los dos radios distintos: incidencia, nunca se cierran con lo que no son
    for it in M.issues(sk, set(ids)):
        issues.append(Issue("arc_radius", it["p"], [it["ent"]], it["message"]))
        bad_ids.add(it["ent"])

    # grado de cada nodo
    deg: dict[int, list[str]] = {}
    for eid, (na, nb) in edges.items():
        deg.setdefault(na, []).append(eid)
        deg.setdefault(nb, []).append(eid)
    for n, es in deg.items():
        if len(es) == 1:
            issues.append(Issue("open", nodes[n], es, f"El contorno queda abierto en {_fmt(nodes[n])}"))
        elif len(es) > 2:
            issues.append(Issue("branch", nodes[n], sorted(set(es)),
                                f"Se juntan {len(es)} curvas en {_fmt(nodes[n])}: no se sabe por dónde sigue"))

    # componentes conexas de aristas y lazos en las que están sanas
    loops: list[Loop] = []
    seen: set[str] = set()
    for start in edges:
        if start in seen:
            continue
        comp, stack = [], [start]
        while stack:
            eid = stack.pop()
            if eid in seen:
                continue
            seen.add(eid)
            comp.append(eid)
            for n in edges[eid]:
                stack += [x for x in deg[n] if x not in seen]
        if any(len(deg[n]) != 2 for eid in comp for n in edges[eid]) or bad_ids & set(comp):
            continue
        # recorrer el ciclo
        order, cur, at = [], comp[0], edges[comp[0]][0]
        used = set()
        while cur not in used:
            used.add(cur)
            na, nb = edges[cur]
            rev = at != na
            order.append((cur, rev))
            at = na if rev else nb
            nxt = [x for x in deg[at] if x not in used]
            if not nxt:
                break
            cur = nxt[0]
        loops.append(_make_loop(order, curves, o))
    for eid in closed_ids:
        if eid not in bad_ids:
            loops.append(_make_loop([(eid, False)], curves, o))

    # anidado: padre = el lazo más pequeño que lo contiene
    by_size = sorted(range(len(loops)), key=lambda i: abs(loops[i].area))
    rank = {i: r for r, i in enumerate(by_size)}
    # rejilla de cajas: para cada lazo solo se miran los que tienen su punto de muestra dentro de la caja
    gcell = None
    if FAST and len(loops) > 32:
        ext = [max(L.bbox[2] - L.bbox[0], L.bbox[3] - L.bbox[1]) for L in loops]
        gcell = max(sorted(ext)[len(ext) // 2], tol.LINEAR * 1e3)
        lgrid: dict[tuple[int, int], list[int]] = {}
        for j, L in enumerate(loops):
            b = L.bbox
            for gx in range(math.floor(b[0] / gcell), math.floor(b[2] / gcell) + 1):
                for gy in range(math.floor(b[1] / gcell), math.floor(b[3] / gcell) + 1):
                    lgrid.setdefault((gx, gy), []).append(j)
    for i in by_size:
        L = loops[i]
        best = None
        if gcell is not None:
            cand = sorted(lgrid.get((math.floor(L.sample[0] / gcell), math.floor(L.sample[1] / gcell)), ()),
                          key=lambda j: rank[j])
        else:
            cand = by_size
        for j in cand:
            if j == i or abs(loops[j].area) <= abs(L.area):
                continue
            box = loops[j].bbox
            if not (box[0] <= L.sample[0] <= box[2] and box[1] <= L.sample[1] <= box[3]):
                continue
            if _inside(L.sample, [curves[e] for e, _ in loops[j].edges]):
                best = j
                break
        L.parent = best
    for i in range(len(loops)):
        d, j = 0, loops[i].parent
        while j is not None:
            d, j = d + 1, loops[j].parent
        loops[i].depth = d
    children: dict[int, list[int]] = {}
    for j, L in enumerate(loops):
        if L.parent is not None:
            children.setdefault(L.parent, []).append(j)
    regions = [Region(i, children.get(i, [])) for i in range(len(loops)) if loops[i].depth % 2 == 0]
    return Profiles(loops, regions, issues)


def _make_loop(order, curves, o) -> Loop:
    area = 0.0
    boxes = []
    for eid, rev in order:
        cv = curves[eid]
        a = _area_term(cv, o)
        area += -a if rev else a
        boxes.append(cv.bbox())
    cv0 = curves[order[0][0]]
    sample = cv0.point((cv0.t0 + cv0.t1) / 2)
    box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    return Loop(order, area, box, sample=sample)


def region_area(p: Profiles, r: Region) -> float:
    """Área de una región (el contorno menos sus agujeros), positiva."""
    return abs(p.loops[r.outer].area) - sum(abs(p.loops[h].area) for h in r.holes)
