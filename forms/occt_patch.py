"""Los triángulos de la vista de una cara plana con cientos de agujeros, rehechos solo donde ha cambiado (dentro del proceso del motor).

OCCT triangula la cara entera cada vez: con 2.500 agujeros son diez segundos por cara, y un taladro más solo cambia los que tiene al lado. Aquí se quitan
los triángulos de la zona del cambio y se rellena el hueco, con los mismos puntos en los bordes que tienen las caras vecinas. **Es solo para mirar**: lo que
se mide sale de la superficie exacta y lo que se exporta se triangula entero. Al acabar se compara el área con la exacta; si algo no cuadra, `patch`
devuelve None y la cara se hace como siempre.
"""
from __future__ import annotations

import math

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from . import occt_reuse as RU

MOST = 1500                      # puntos del hueco: con más sale a cuenta hacerla entera


def big(face) -> bool:
    """¿Es una cara plana de las que tardan?"""
    return BRepAdaptor_Surface(TopoDS.Face(face), False).GetType() == RU.PLANE and len(RU.shapes(face, RU.EDGE)) > RU.RIMS


class Net:
    """La malla de una cara plana: puntos, su sitio en el plano, triángulos (a izquierdas en el plano) y los puntos de cada arista."""

    def __init__(self, pts, flat, tris, rims):
        self.pts, self.flat, self.tris, self.rims = pts, flat, tris, rims

    def area(self) -> float:
        q = self.flat
        return sum((q[b][0] - q[a][0]) * (q[c][1] - q[a][1]) - (q[c][0] - q[a][0]) * (q[b][1] - q[a][1]) for a, b, c in self.tris) / 2


def _id(x) -> int:
    """El número de una arista entre lo apuntado: el mismo mientras viva."""
    return RU.number(x)


def _points(t, loc) -> list:
    tr = loc.Transformation()
    out = []
    for i in range(1, t.NbNodes() + 1):
        p = t.Node(i).Transformed(tr)
        out.append((p.X(), p.Y(), p.Z()))
    return out


def read(face) -> Net | None:
    """La malla que tiene hecha una cara, por OCCT."""
    loc, f = TopLoc_Location(), TopoDS.Face(face)
    t = BRep_Tool.Triangulation_s(f, loc)
    if t is None:
        return None
    pts, ax, rims = _points(t, loc), RU.axes(face), {}
    for e in RU.shapes(f, RU.EDGE):
        g = BRep_Tool.PolygonOnTriangulation_s(TopoDS.Edge(e), t, loc)
        if g is None:
            return None
        rims[_id(e)] = [g.Node(i) - 1 for i in range(1, g.NbNodes() + 1)]
    tris = [tuple(k - 1 for k in t.Triangle(i).Get()) for i in range(1, t.NbTriangles() + 1)]
    return Net(pts, [RU.down(ax, p) for p in pts], tris, rims)


def remember(face, look) -> None:
    """Apunta en sus aristas que esta cara tiene malla: así la encuentra la que salga de ella."""
    for e in RU.shapes(face, RU.EDGE):
        RU.about(e).setdefault("nets", {})[look] = face


def net_of(face, look) -> Net | None:
    got = RU.about(face)
    if ("net", look) not in got:
        got["net", look] = read(face)
    return got["net", look]


def _before(face, look):
    """La cara de la que sale esta: la del mismo plano con la que comparte más aristas."""
    count, faces = {}, {}
    for e in RU.shapes(face, RU.EDGE):
        f = RU.about(e).get("nets", {}).get(look)
        if f is not None:
            k = _id(f)
            count[k], faces[k] = count.get(k, 0) + 1, f
    for k in sorted(count, key=count.get, reverse=True):
        if RU.same_plane(face, faces[k]):
            return faces[k]
    return None


def _loops(segs, q) -> list | None:
    """Los contornos que forman unos tramos con el material a su izquierda."""
    out = {}
    for a, b in segs:
        out.setdefault(a, []).append(b)
    loops = []
    while out:
        first = next(iter(out))
        loop, a, b = [first], first, out[first].pop()
        if not out[first]:
            del out[first]
        while b != first:
            nxt = out.get(b)
            if not nxt or len(loop) > len(segs):
                return None
            if len(nxt) > 1:                                   # dos contornos que se tocan en un punto: el primero, girando a derechas desde donde se viene
                back = math.atan2(q[a][1] - q[b][1], q[a][0] - q[b][0])
                nxt.sort(key=lambda c: -((back - math.atan2(q[c][1] - q[b][1], q[c][0] - q[b][0])) % math.tau or math.tau))
            loop.append(b)
            a, b = b, nxt.pop()
            if not nxt:
                del out[a]
        loops.append(loop)
    return loops


def _inside(p, loop, q) -> bool:
    odd = False
    for i, a in enumerate(loop):
        a, b = q[a], q[loop[i - 1]]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            odd = not odd
    return odd


def _sees(a, b, rings, q) -> bool:
    """¿Va la recta de `a` a `b` sin cruzar ningún contorno?"""
    p, r = q[a], q[b]
    for ring in rings:
        for i, c in enumerate(ring):
            d = ring[i - 1]
            if c in (a, b) or d in (a, b):
                if c not in (a, b) and _on(p, r, q[c]) or d not in (a, b) and _on(p, r, q[d]):
                    return False
                continue
            if RU.cross(p, r, q[c]) * RU.cross(p, r, q[d]) <= 0 and RU.cross(q[c], q[d], p) * RU.cross(q[c], q[d], r) <= 0:
                return False
    return True


def _on(a, b, p) -> bool:
    far = math.dist(a, b)
    return abs(RU.cross(a, b, p)) <= RU.NEAR * far and -RU.NEAR < ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / far < far + RU.NEAR


def _bridged(outer: list, holes: list, q) -> list | None:
    """Un solo contorno: cada agujero se une al de fuera con un tramo de ida y vuelta."""
    ring, left = outer[:], sorted(holes, key=lambda h: -max(q[k][0] for k in h))
    while left:
        h = left.pop(0)
        at = max(range(len(h)), key=lambda i: q[h[i]][0])
        rings = [ring, h, *left]
        for j in sorted(range(len(ring)), key=lambda j: math.dist(q[ring[j]], q[h[at]])):
            a, b, c, p = q[ring[j - 1]], q[ring[j]], q[ring[(j + 1) % len(ring)]], q[h[at]]
            wide = RU.cross(a, b, c) > 0                         # el puente sale hacia dentro de la esquina
            here = (RU.cross(a, b, p) > 0 and RU.cross(b, c, p) > 0) if wide else (RU.cross(a, b, p) > 0 or RU.cross(b, c, p) > 0)
            if here and _sees(ring[j], h[at], rings, q):
                ring[j + 1:j + 1] = [*h[at:], *h[:at], h[at], ring[j]]
                break
        else:
            return None
    return ring


def _ears(ring: list, q) -> list | None:
    """Triángulos de un contorno, cortando esquinas; las más llenas primero, para que no queden agujas."""
    out, r = [], ring[:]
    while len(r) > 3:
        best, where = -2.0, -1
        for i in range(len(r)):
            a, b, c = r[i - 1], r[i], r[(i + 1) % len(r)]
            A, B, C = q[a], q[b], q[c]
            k = RU.cross(A, B, C)
            if k <= 1e-12:
                continue
            u, v, w = math.dist(A, B), math.dist(B, C), math.dist(C, A)
            good = k / (u * u + v * v + w * w)
            if good <= best:
                continue
            x0, x1, y0, y1 = min(A[0], B[0], C[0]), max(A[0], B[0], C[0]), min(A[1], B[1], C[1]), max(A[1], B[1], C[1])
            for n in r:
                if n in (a, b, c):
                    continue
                P = q[n]
                if x0 <= P[0] <= x1 and y0 <= P[1] <= y1 and RU.cross(A, B, P) >= -1e-12 and RU.cross(B, C, P) >= -1e-12 and RU.cross(C, A, P) >= -1e-12:
                    break
            else:
                best, where = good, i
        if where < 0:
            return None
        out.append((r[where - 1], r[where], r[(where + 1) % len(r)]))
        del r[where]
    if RU.cross(q[r[0]], q[r[1]], q[r[2]]) < -1e-9:
        return None
    return [*out, tuple(r)]


def patch(face, look, line) -> Net | None:
    """La malla de `face` a partir de la de la cara de la que sale. `line(arista)` = sus puntos como los tiene la cara vecina, o None."""
    old = _before(face, look)
    net = net_of(old, look) if old is not None else None
    if net is None:
        return None
    ax, flat = RU.axes(old), TopoDS.Face(face.Oriented(RU.FORWARD))
    now = {_id(e): e for e in RU.shapes(flat, RU.EDGE)}
    kept, gone, new = set(now) & set(net.rims), set(net.rims) - set(now), set(now) - set(net.rims)
    pts, q = net.pts[:], net.flat[:]
    fixed = {n for k in kept for n in net.rims[k]}
    rims, fresh = {k: net.rims[k] for k in kept}, []
    ends = [n for k in gone for n in net.rims[k] if n in fixed]
    for k in new:
        ps = line(now[k])
        if not ps:
            return None
        mine = []
        for p in ps:
            f = RU.down(ax, p)
            n = next((i for i in (*ends, *fresh) if math.dist(q[i], f) < RU.NEAR), None)
            if n is None:
                n = len(pts)
                pts.append(p)
                q.append(f)
                fresh.append(n)
            mine.append(n)
        rims[k] = mine
    boxes = RU.zones([net.rims[k] for k in gone], [rims[k] for k in new], q)
    if not boxes:
        return None
    lost = {s for k in gone for a, b in zip(net.rims[k], net.rims[k][1:]) for s in ((a, b), (b, a))}
    stay, segs = [], {}
    for t in net.tris:
        A, B, C = q[t[0]], q[t[1]], q[t[2]]
        l, r, d, u = min(A[0], B[0], C[0]), max(A[0], B[0], C[0]), min(A[1], B[1], C[1]), max(A[1], B[1], C[1])      # noqa: E741
        if all(r < x0 or l > x1 or u < y0 or d > y1 for x0, x1, y0, y1 in boxes) and not (
                (t[0], t[1]) in lost or (t[1], t[2]) in lost or (t[2], t[0]) in lost):
            stay.append(t)
            continue
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if (b, a) in segs:
                del segs[b, a]
            else:
                segs[a, b] = True
    for k in gone:                                             # el borde que ya no está deja de ser borde del hueco
        for a, b in zip(net.rims[k], net.rims[k][1:]):
            if segs.pop((a, b), None) is None and segs.pop((b, a), None) is None:
                return None
    for k in new:
        r = rims[k][::-1] if now[k].Orientation() == RU.REVERSED else rims[k]
        for a, b in zip(r, r[1:]):
            if segs.pop((b, a), None) is None:                 # pegado a uno que ya estaba: ahí no queda hueco
                segs[a, b] = True
    if len(segs) > MOST:
        return None
    loops = _loops(list(segs), q)
    if loops is None:
        return None
    size = [sum(q[l[i - 1]][0] * q[a][1] - q[a][0] * q[l[i - 1]][1] for i, a in enumerate(l)) / 2 for l in loops]      # noqa: E741
    outer = sorted((i for i, a in enumerate(size) if a > 0), key=size.__getitem__)
    holes = {i: [] for i in outer}
    for i, a in enumerate(size):
        if a <= 0:
            home = next((o for o in outer if size[o] > -a and any(_inside(q[n], loops[o], q) for n in loops[i] if n not in loops[o])), None)
            if home is None:
                return None
            holes[home].append(loops[i])
    fill = []
    for o in outer:
        ring = _bridged(loops[o], holes[o], q)
        ears = _ears(ring, q) if ring else None
        if ears is None:
            return None
        fill += ears
    used = sorted({n for t in (*stay, *fill) for n in t} | {n for r in rims.values() for n in r})
    to = {n: i for i, n in enumerate(used)}
    got = Net([pts[n] for n in used], [q[n] for n in used], [tuple(to[n] for n in t) for t in (*stay, *fill)], {k: [to[n] for n in r] for k, r in rims.items()})
    # el área, la exacta menos lo que se comen los tramos rectos de los círculos: lo que ya faltaba y, en lo nuevo, como mucho su flecha
    miss = abs(net.area() - RU.area(old)[0])
    long = sum(math.dist(got.pts[a], got.pts[b]) for k in new for a, b in zip(got.rims[k], got.rims[k][1:]))
    return got if abs(got.area() - RU.area(face)[0]) <= miss + long * 2 * look[0] + 1e-6 * RU.area(face)[0] else None
