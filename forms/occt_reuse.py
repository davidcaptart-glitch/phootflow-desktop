"""Lo que ya se sabe de cada cara y cada arista, para no volver a calcularlo cuando no han cambiado (dentro del proceso del motor).

Una operación en una pieza con miles de agujeros cambia dos o tres caras. OCCT deja las demás tal cual —la misma cara, no una igual—, y de esas ya se
sabe si son válidas, cuánto miden y cuáles son sus triángulos. Nada de esto es aproximado: `tests/test_forms_reuse.py` compara el resultado con el de
calcularlo todo desde el principio.

- `about(x)`: lo apuntado de una cara o una arista. Se guarda con ella viva, así que no se puede confundir con otra.
- `valid_after(…)`: si un sólido es válido sabiendo que lo era el de antes. Solo puede decir «sí» o «no lo sé»; lo dudoso se comprueba entero.
- `tick()`: el sitio donde un cálculo se puede dejar a medias sin parar el motor (y sin perder lo que ya sabe).
"""
from __future__ import annotations

import math

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer, BRepCheck_Shell, BRepCheck_Status
from OCP.BRepGProp import BRepGProp, BRepGProp_Domain, BRepGProp_Face, BRepGProp_Vinert
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_CurveType, GeomAbs_SurfaceType
from OCP.gp import gp_Pnt
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
from OCP.TopExp import TopExp
from OCP.TopoDS import TopoDS
from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as ShapeMap

FACE, WIRE, EDGE, SOLID, SHELL = (getattr(TopAbs_ShapeEnum, "TopAbs_" + k) for k in ("FACE", "WIRE", "EDGE", "SOLID", "SHELL"))
FORWARD, REVERSED = TopAbs_Orientation.TopAbs_FORWARD, TopAbs_Orientation.TopAbs_REVERSED
PLANE, SIMPLE = GeomAbs_SurfaceType.GeomAbs_Plane, (GeomAbs_CurveType.GeomAbs_Line, GeomAbs_CurveType.GeomAbs_Circle)
MANY = 300                       # caras: con menos, calcularlo todo es un momento y se hace como siempre
NEAR = 1e-5                      # mm: dos puntos son el mismo
RIMS = 200                       # aristas de una cara grande
FULL = 200_000                   # caras y aristas apuntadas; al pasar, se empieza de nuevo


class Stopped(BaseException):
    """Han pedido dejarlo. No es un `Exception`: una operación que falla no puede tragárselo."""


stop = None                      # lo pone el proceso en cada trabajo: ¿han pedido dejarlo?


def tick() -> None:
    if stop is not None and stop():
        raise Stopped


# ---------------------------------------------------------------------------------------------- lo apuntado
_seen, _notes = ShapeMap(), []


def forget() -> None:
    global _seen, _notes
    _seen, _notes = ShapeMap(), []


def about(x) -> dict:
    """Lo apuntado de `x`, vacío la primera vez. Lo que dependa de hacia dónde mira lleva la orientación en su clave."""
    if _seen.Extent() > FULL:
        forget()
    i = _seen.Add(x)
    while len(_notes) < i:
        _notes.append({})
    return _notes[i - 1]


def number(x) -> int:
    """El número de una cara o arista entre lo apuntado: el mismo mientras no se olvide todo."""
    about(x)
    return _seen.FindIndex(x)


def shapes(x, kind) -> list:
    m = ShapeMap()
    TopExp.MapShapes_s(x, kind, m)
    return [m.FindKey(i) for i in range(1, m.Extent() + 1)]


# ---------------------------------------------------------------------------------------------- medidas
def _easy(face) -> bool:
    """Una cara plana con muchas aristas, todas rectas o círculos: la cuenta directa es exacta, y afinarla por tramos cuesta un segundo."""
    if BRepAdaptor_Surface(TopoDS.Face(face), False).GetType() != PLANE:
        return False
    es = shapes(face, EDGE)
    return len(es) > RIMS and all(BRepAdaptor_Curve(TopoDS.Edge(e)).GetType() in SIMPLE for e in es)


def area(face) -> tuple[float, tuple]:
    """(área, centro) de una cara."""
    got = about(face)
    if "area" not in got:
        g = GProp_GProps()
        if _easy(face):
            BRepGProp.SurfaceProperties_s(face, g, False, False)
        else:
            BRepGProp.SurfaceProperties_s(face, g, 1e-6)
        c = g.CentreOfMass()
        got["area"] = g.Mass(), (c.X(), c.Y(), c.Z())
    return got["area"]


def _cone(face) -> tuple[float, tuple]:
    """(volumen, su centro) de lo que hay entre una cara y el origen, con signo: sumadas, el del sólido."""
    got, key = about(face), ("cone", face.Orientation() == REVERSED)
    if key not in got:
        f = TopoDS.Face(face)
        s = BRepAdaptor_Surface(f)
        if s.GetType() == PLANE:                               # una pirámide: un tercio de base por altura, y el centro a tres cuartos
            a, c = area(face)
            p = s.Plane()
            n = p.Axis().Direction()
            turn = -1.0 if (face.Orientation() == REVERSED) == p.Direct() else 1.0
            got[key] = turn * (n.X() * c[0] + n.Y() * c[1] + n.Z() * c[2]) * a / 3, tuple(0.75 * x for x in c)
        else:
            g = BRepGProp_Vinert(BRepGProp_Face(f), BRepGProp_Domain(f), gp_Pnt(0, 0, 0), 1e-6)
            c = g.CentreOfMass()
            got[key] = g.Mass(), (c.X(), c.Y(), c.Z())
    return got[key]


def mass(faces) -> tuple[float, tuple]:
    """(volumen, centro de gravedad) sumando cara a cara."""
    parts = [_cone(f) for f in faces]
    v = sum(m for m, _ in parts)
    return v, tuple(sum(m * c[k] for m, c in parts) / v for k in range(3)) if v else (0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------------------------- ¿es válido?
def check(x) -> bool:
    """Todo, desde el principio. Con muchas caras, repartido entre los núcleos."""
    if x is None or x.IsNull():
        return False
    return BRepCheck_Analyzer(x, True, len(shapes(x, FACE)) > MANY, False).IsValid()


def _box(xs) -> Bnd_Box:
    b = Bnd_Box()
    for x in xs:
        BRepBndLib.Add_s(x, b, False)
    return b


def _edges(face) -> ShapeMap:
    m = ShapeMap()
    TopExp.MapShapes_s(face.Oriented(FORWARD), EDGE, m)
    return m


def same_plane(a, b) -> bool:
    p, q = BRepAdaptor_Surface(TopoDS.Face(a)).Plane(), BRepAdaptor_Surface(TopoDS.Face(b)).Plane()
    n, m = p.Axis().Direction(), q.Axis().Direction()
    return p.Direct() == q.Direct() and a.Orientation() == b.Orientation() and n.Dot(m) > 1 - 1e-14 and p.Distance(q.Location()) < 1e-9


def axes(face):
    p = BRepAdaptor_Surface(TopoDS.Face(face)).Plane().Position()
    return [(v.X(), v.Y(), v.Z()) for v in (p.Location(), p.XDirection(), p.YDirection())]


def down(ax, p) -> tuple[float, float]:
    d = [a - b for a, b in zip(p, ax[0])]
    return sum(a * b for a, b in zip(d, ax[1])), sum(a * b for a, b in zip(d, ax[2]))


def cross(o, a, b) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def zones(old: list, new: list, q) -> list[tuple]:
    """Las cajas de lo que cambia, una por cada grupo de aristas que se tocan. De un borde recto que solo se acorta, se alarga o se parte cuenta el trozo
    que cambia, no el borde entero. `old`, `new` = los puntos de cada arista que se va y de cada una que llega."""
    lines, bits = [(r, k) for k, rs in enumerate((old, new)) for r in rs if len(r) == 2], [list(r) for rs in (old, new) for r in rs if len(r) > 2]
    links = [list(r) for rs in (old, new) for r in rs]
    while lines:
        (a, b), _k = lines[0]
        far = math.dist(q[a], q[b]) or 1.0
        along = [(r, k) for r, k in lines if all(abs(cross(q[a], q[b], q[n])) <= NEAR * far for n in r)]
        lines = [x for x in lines if x not in along]
        ends = [{n for r, k in along if k == s for n in r} for s in (0, 1)]
        bits.append(sorted(ends[0] ^ ends[1]) if all(ends) else [n for e in ends for n in e])
        links.append([n for r, _ in along for n in r])
    up = {}

    def top(n):
        while up.setdefault(n, n) != n:
            n = up[n]
        return n
    for r in links:
        for n in r[1:]:
            up[top(n)] = top(r[0])
    boxes = {}
    for r in bits:
        for n in r:
            boxes.setdefault(top(n), []).append(q[n])
    return [(min(p[0] for p in b) - NEAR, max(p[0] for p in b) + NEAR, min(p[1] for p in b) - NEAR, max(p[1] for p in b) + NEAR) for b in boxes.values()]


def _meets(a, boxes) -> bool:
    return any(a[0] <= x1 and a[1] >= x0 and a[2] <= y1 and a[3] >= y0 for x0, x1, y0, y1 in boxes)


def _face_ok(face, olds) -> bool:
    """Una cara nueva. Si es una de las grandes con algo cambiado, se comprueba lo cambiado con lo que tiene cerca: dos contornos solo pueden cruzarse,
    o quedar uno dentro de otro, donde coinciden sus cajas; fuera de ahí todo está como estaba, y ya era válido."""
    now = _edges(face)
    if now.Extent() <= RIMS or BRepAdaptor_Surface(TopoDS.Face(face), False).GetType() != PLANE:
        return BRepCheck_Analyzer(face).IsValid()
    keys = [now.FindKey(i) for i in range(1, now.Extent() + 1)]
    best, was = 0, None
    for f, m in olds:
        k = sum(m.Contains(e) for e in keys)
        if k > best and same_plane(face, f):
            best, was, old = k, m, f
    if was is None or best < len(keys) / 2:
        return check(face)

    def moved(e, there) -> bool:
        i = there.FindIndex(e)
        return not i or there.FindKey(i).Orientation() != e.Orientation()
    new = [e for e in keys if moved(e, was)]
    fresh = ShapeMap()
    for e in new:
        fresh.Add(e)
    ax, q = axes(face), []

    def flat_box(b) -> tuple:
        """La caja de algo de la cara, en su plano."""
        a, z = b.CornerMin(), b.CornerMax()
        ps = [down(ax, (x, y, w)) for x in (a.X(), z.X()) for y in (a.Y(), z.Y()) for w in (a.Z(), z.Z())]
        return min(p[0] for p in ps), max(p[0] for p in ps), min(p[1] for p in ps), max(p[1] for p in ps)

    def node(p) -> int:
        k = next((i for i, x in enumerate(q) if math.dist(x, p) < NEAR), None)
        if k is None:
            q.append(p)
        return len(q) - 1 if k is None else k

    def track(e) -> list:
        c = BRepAdaptor_Curve(TopoDS.Edge(e))
        a, z = (node(down(ax, (p.X(), p.Y(), p.Z()))) for p in (c.Value(c.FirstParameter()), c.Value(c.LastParameter())))
        if c.GetType() == GeomAbs_CurveType.GeomAbs_Line:
            return [a, z]
        x0, x1, y0, y1 = flat_box(_box([e]))
        return [a, node((x0, y0)), node((x1, y1)), z]
    spots = zones([track(e) for i in range(1, was.Extent() + 1) if moved(e := was.FindKey(i), now)], [track(e) for e in new], q)
    at = {}                                                    # en qué contorno estaba cada arista
    for i, w in enumerate(shapes(old.Oriented(FORWARD), WIRE)):
        es = shapes(w, EDGE)
        at.update((was.FindIndex(e), (i, len(es))) for e in es)
    flat = TopoDS.Face(face.Oriented(FORWARD))
    rim, part, put = BRepTools.OuterWire_s(flat), flat.EmptyCopied(), BRep_Builder()
    for w in shapes(flat, WIRE):
        es = shapes(w, EDGE)
        touched = any(fresh.Contains(e) for e in es)
        if not touched and {at.get(was.FindIndex(e)) for e in es} != {(at[was.FindIndex(es[0])][0], len(es))}:
            return check(face)                                 # las mismas aristas, pero en otro contorno
        if touched or w.IsSame(rim) or _meets(flat_box(_box([w])), spots):
            put.Add(part, w)
    return BRepCheck_Analyzer(part).IsValid()


def _one_piece(edges, n: int) -> bool:
    """¿Se llega de una cara a todas las demás?"""
    up = list(range(n))

    def top(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    left = n
    for _, i, j in edges:
        a, b = top(i), top(j)
        if a != b:
            up[a], left = b, left - 1
    return left == 1


def valid_after(b, old) -> bool:
    """¿Es válido el cuerpo `b`, si lo era `old`, del que sale? False = no se sabe: hay que mirarlo entero."""
    n, solids = b.map.Extent(), shapes(b.shape, SOLID)
    if n <= MANY or len(solids) != 1:
        return False
    skins = shapes(solids[0], SHELL)
    if len(skins) != 1 or len(shapes(solids[0], FACE)) != n:
        return False
    new = [f for i in range(1, n + 1) if not old.map.Contains(f := b.map.FindKey(i))]
    if len(new) > n / 4:
        return False
    olds = [(f, m) for i in range(1, old.map.Extent() + 1) if BRepAdaptor_Surface(TopoDS.Face(f := old.map.FindKey(i)), False).GetType() == PLANE
            and (m := _edges(f)).Extent() > RIMS]
    for f in new:
        tick()
        if not _face_ok(f, olds):
            return False
    skin = BRepCheck_Shell(TopoDS.Shell(skins[0]))
    ok = BRepCheck_Status.BRepCheck_NoError
    return skin.Closed() == ok and skin.Orientation() == ok and _one_piece(b.edges(), n) and b.volume() > 0
