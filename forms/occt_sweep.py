"""El barrido de una forma (`forms.sweep`). Solo en el proceso de OCCT, donde no hay numpy.

Va tramo a tramo: una recta es un prisma y un arco, una revolución, los dos exactos; en una curva libre, o si la forma crece o gira por el camino, una superficie suave por
muchas secciones. La forma no da vueltas sola: en un recorrido plano se queda siempre igual de frente. El volumen que tiene que salir se sabe por cuentas y se comprueba.
"""
from __future__ import annotations

import math

from OCP.BRepBuilderAPI import BRepBuilderAPI_GTransform, BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
from OCP.gp import gp_Ax1, gp_Ax3, gp_Dir, gp_GTrsf, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopoDS import TopoDS

from . import occt_ops as O
from . import sweep as SW
from .pegs import mm

LONG, EVEN = 60, 220                                           # secciones seguidas en una sola superficie; en una hélice, que no cambia, más
STEP = math.radians(8)                                         # lo que gira la forma, como mucho, entre dos secciones


def add(a, b, k=1.0):
    return tuple(x + k * y for x, y in zip(a, b))


def dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def unit(a):
    m = math.sqrt(dot(a, a))
    return tuple(x / m for x in a)


def spin(v, n, w):
    """`v` girado `w` alrededor de `n`."""
    c, s = math.cos(w), math.sin(w)
    x, k = cross(n, v), dot(n, v) * (1 - c)
    return tuple(a * c + b * s + d * k for a, b, d in zip(v, x, n))


def carried(x, t0, t1):
    """El lado `x` de la forma cuando el recorrido pasa de ir hacia `t0` a ir hacia `t1`: el giro más corto."""
    n = cross(t0, t1)
    m = math.sqrt(dot(n, n))
    return x if m < 1e-15 else spin(x, tuple(k / m for k in n), math.atan2(m, dot(t0, t1)))


# ------------------------------------------------------------------------------------------------ el recorrido, en el espacio
def placed(path: list, fr: O.Frame) -> list:
    """Los tramos en su sitio, con la dirección en cada punta (`ta`, `tb`)."""
    pt = lambda p: O._xyz(fr.pt(p[:2], p[2]))  # noqa: E731
    to = lambda v: tuple(fr.x[k] * v[0] + fr.y[k] * v[1] + fr.n[k] * v[2] for k in range(3))  # noqa: E731
    out = []
    for s in path:
        s = {**s, "a": pt(s["a"]), "b": pt(s["b"])}
        if s["kind"] == "arc":
            s["c"], s["n"] = pt(s["c"]), to(s["n"])
        elif s["kind"] == "curve":
            s["at"] = [(pt(p), unit(to(t)), to(k)) for p, t, k in s["at"]]
            if s.get("sides"):
                s["sides"] = [unit(add(v, t, -dot(v, t))) for v, (_, t, _) in zip(map(to, s["sides"]), s["at"])]
        out.append(ways(s))
    return out


def ways(s: dict) -> dict:
    if s["kind"] == "line":
        s["ta"] = s["tb"] = unit(add(s["b"], s["a"], -1))
        s["size"] = math.dist(s["a"], s["b"])
    elif s["kind"] == "arc":
        s["ta"], s["tb"] = (unit(cross(s["n"], add(s[k], s["c"], -1))) for k in "ab")
        s["size"] = math.dist(s["a"], s["c"]) * s["angle"]
    else:
        s["ta"], s["tb"], s["size"] = s["at"][0][1], s["at"][-1][1], s["long"]
    return s


def from_edges(st: O.State, refs: list) -> tuple[list, bool]:
    """El recorrido por aristas de la pieza, puestas en fila."""
    legs = []
    for n, r in enumerate(refs, 1):
        for e in O.find_edges(st.at(r), st.kin, r):
            c = O.curve(e)
            t0, t1, kind = c.FirstParameter(), c.LastParameter(), c.GetType()
            s = {"name": f"k{len(legs) + 1}", "a": O._xyz(c.Value(t0)), "b": O._xyz(c.Value(t1))}
            if kind == O.CT.GeomAbs_Line:
                s["kind"] = "line"
            elif kind == O.CT.GeomAbs_Circle:
                g = c.Circle()
                s.update(kind="arc", c=O._xyz(g.Location()), n=O._xyz(g.Axis().Direction()), angle=t1 - t0)
            else:
                rows, L, N = [], [0.0], 400
                for i in range(N + 1):
                    p, d1, d2 = gp_Pnt(), gp_Vec(), gp_Vec()
                    c.D2(t0 + (t1 - t0) * i / N, p, d1, d2)
                    v = d1.Magnitude()
                    if v < 1e-9:
                        raise ValueError("Esa arista tiene un pico: elige otra")
                    t = tuple(x / v for x in O._xyz(d1))
                    q = O._xyz(d2)
                    rows.append((O._xyz(p), t, tuple(x / v ** 2 for x in add(q, t, -dot(q, t))), v))
                    if i:
                        L.append(L[-1] + (t1 - t0) / N * (rows[-1][3] + rows[-2][3]) / 2)
                turn = sum(math.dist(a[1], b[1]) for a, b in zip(rows, rows[1:]))
                m = 2 * min(50, max(4, math.ceil(turn / STEP / 2)))
                s.update(kind="curve", long=L[-1], at=[rows[min(range(N + 1), key=lambda j: abs(L[j] - L[-1] * i / m))][:3] for i in range(m + 1)])
            legs.append(ways(s))
    if not legs:
        raise ValueError("No hay aristas que seguir")
    if len(legs) == 1:
        return legs, math.dist(legs[0]["a"], legs[0]["b"]) < 1e-6
    near = lambda p, q: math.dist(p, q) < 1e-5  # noqa: E731
    ends = [(i, k) for i in range(len(legs)) for k in "ab"]
    mates = {(i, k): [(j, m) for j, m in ends if (j, m) != (i, k) and near(legs[i][k], legs[j][m])] for i, k in ends}
    if any(len(v) > 1 for v in mates.values()):
        raise ValueError("El recorrido se ramifica: va por un solo camino")
    loose = [q for q, v in mates.items() if not v]
    if len(loose) not in (0, 2):
        raise ValueError("El recorrido está partido: hay aristas que no se tocan")
    i, k = min(loose) if loose else (0, "a")
    out, seen = [], set()
    while i not in seen:
        seen.add(i)
        s = legs[i]
        if k == "b":
            s = {**s, "a": s["b"], "b": s["a"]}
            if s["kind"] == "arc":
                s["n"] = tuple(-x for x in s["n"])
            elif s["kind"] == "curve":
                s["at"] = [(p, tuple(-x for x in t), c) for p, t, c in reversed(s["at"])]
            s = ways(s)
        out.append(s)
        go = mates[(i, "b" if k == "a" else "a")]
        if not go:
            break
        i, k = go[0]
    if len(out) != len(legs):
        raise ValueError("El recorrido está partido: hay aristas que no se tocan")
    return out, not loose


def pieces(legs: list) -> list:
    """Las curvas largas, en trozos: una sola superficie de cientos de secciones tarda mucho más y acaba haciendo ondas."""
    out = []
    for s in legs:
        n = len(s["at"]) - 1 if s["kind"] == "curve" else 0
        k = math.ceil(n / (EVEN if s.get("sides") else LONG))
        if k < 2:
            out.append(s)
            continue
        cuts = [2 * round(n * i / k / 2) for i in range(k)] + [n]
        for i, (a, b) in enumerate(zip(cuts, cuts[1:]), 1):
            x = {**s, "at": s["at"][a:b + 1], "a": s["at"][a][0], "b": s["at"][b][0], "long": s["long"] * (b - a) / n, "name": s["name"] + (f"~{i}" if i > 1 else "")}
            if s.get("sides"):
                x["sides"] = s["sides"][a:b + 1]
            out.append(ways(x))
    return out


def halved(legs: list, closed: bool) -> list:
    """Una sola curva que vuelve al principio, en dos mitades: un cuerpo no puede taparse a sí mismo."""
    s = legs[0]
    if not closed or len(legs) > 1:
        return legs
    b = {**s, "name": s["name"] + "~2"}
    a = dict(s)
    if s["kind"] == "curve":
        m = len(s["at"]) // 2
        m -= m % 2
        k = m / (len(s["at"]) - 1)
        a.update(at=s["at"][:m + 1], b=s["at"][m][0], long=s["long"] * k)
        b.update(at=s["at"][m:], a=s["at"][m][0], long=s["long"] * (1 - k))
    else:
        mid = add(s["c"], spin(add(s["a"], s["c"], -1), s["n"], s["angle"] / 2))
        a.update(angle=s["angle"] / 2, b=mid)
        b.update(angle=s["angle"] / 2, a=mid)
    return [ways(a), ways(b)]


# ------------------------------------------------------------------------------------------------ las secciones
class Along:
    """La forma llevada por el recorrido: dónde está, cuánto mide y cuánto ha girado en cada punto."""

    def __init__(self, legs: list, closed: bool, base: O.Frame, end: float, twist: float):
        self.legs, self.closed, self.base, self.end = legs, closed, base, end
        self.whole = sum(s["size"] for s in legs)
        x, at = base.x, 0.0
        for i, s in enumerate(legs):
            if i:
                x = carried(x, legs[i - 1]["tb"], s["ta"])
            s["x"], s["from"] = x, at
            if s["kind"] == "arc":
                x = spin(x, s["n"], s["angle"])
            elif s["kind"] == "curve":
                s["xs"] = [x]
                if s.get("sides"):                             # siempre igual respecto del eje, como el alambre de un muelle
                    v, t = s["sides"][0], s["at"][0][1]
                    w = math.atan2(dot(cross(v, x), t), dot(v, x))
                    s["xs"] = [spin(v, t, w) for v, (_, t, _) in zip(s["sides"], s["at"])]
                    x = s["xs"][-1]
                    at += s["size"]
                    continue
                for (_, t0, _), (_, t1, _) in zip(s["at"], s["at"][1:]):
                    x = carried(x, t0, t1)
                    x = unit(add(x, t1, -dot(x, t1)))
                    s["xs"].append(x)
            at += s["size"]
        self.twist = math.radians(twist)
        self.slip = 0.0
        if closed:                                             # en el espacio, al volver no cae como salió: se reparte por el camino
            x = carried(x, legs[-1]["tb"], legs[0]["ta"])
            self.slip = math.atan2(dot(cross(x, base.x), legs[0]["ta"]), dot(x, base.x))
            if abs(self.slip) < 1e-7:
                self.slip = 0.0
        self.turn = self.twist + self.slip
        self.plain = abs(self.turn) < 1e-12 and abs(end - 1) < 1e-12

    def size(self, d: float) -> float:
        return 1 + (self.end - 1) * d / self.whole

    def spot(self, s: dict, i: int, n: int):
        """(punto, dirección, lado, curvatura, camino hecho) en la parte i/n de un tramo."""
        k = i / n
        d = s["from"] + s["size"] * k
        if s["kind"] == "line":
            return add(s["a"], s["tb"], s["size"] * k), s["ta"], s["x"], (0.0, 0.0, 0.0), d
        if s["kind"] == "arc":
            w, r = s["angle"] * k, add(s["a"], s["c"], -1)
            q = spin(r, s["n"], w)
            return add(s["c"], q), spin(s["ta"], s["n"], w), spin(s["x"], s["n"], w), tuple(-x / dot(q, q) for x in q), d
        p, t, c = s["at"][i]
        return p, t, s["xs"][i], c, d

    def parts(self, s: dict) -> int:
        if s["kind"] == "curve":
            return len(s["at"]) - 1
        w = abs(self.turn) * s["size"] / self.whole
        bend = s["angle"] if s["kind"] == "arc" else 0.0
        if s["kind"] == "line" and w < 1e-12:
            return 1
        return max(4, math.ceil(max(w, bend) / STEP))

    def trsf(self, spot) -> gp_Trsf:
        """Lleva la forma de su sitio de partida a ese punto."""
        p, t, x, _, d = spot
        x = spin(x, t, self.turn * d / self.whole)
        tr, k = gp_Trsf(), gp_Trsf()
        tr.SetDisplacement(gp_Ax3(gp_Pnt(*self.base.o), gp_Dir(*self.base.n), gp_Dir(*self.base.x)), gp_Ax3(gp_Pnt(*p), gp_Dir(*t), gp_Dir(*x)))
        k.SetScale(gp_Pnt(*p), self.size(d))
        return k.Multiplied(tr)

    def side(self, spot, q) -> tuple:
        """Dónde cae, respecto del recorrido, el punto `q` = (x, y) de la forma."""
        _, t, x, _, d = spot
        x = spin(x, t, self.turn * d / self.whole)
        y, k = cross(t, x), self.size(d)
        return tuple(k * (q[0] * a + q[1] * b) for a, b in zip(x, y))


def fits(al: Along, rim: list) -> None:
    """La forma no puede pasar del centro de ninguna curva."""
    worst = (0.0, None, 0.0, "")
    for s in al.legs:
        n = al.parts(s) if s["kind"] != "arc" else max(8, al.parts(s))
        for i in range(n + 1) if s["kind"] != "line" else ():
            c = al.spot(s, i, n)
            k = math.sqrt(dot(c[3], c[3]))
            if k > 1e-9:
                h = max(dot(al.side(c, q), c[3]) / k for q in rim)
                if h * k > worst[0]:
                    worst = (h * k, c[0], h, s["name"])
    if worst[0] > 1 - 1e-6:
        e = ValueError(f"Se cruza en una curva: tiene {mm(worst[2] / worst[0])} mm de radio y la forma necesita más de {mm(worst[2])}. Abre la curva o haz la forma más pequeña")
        e.where = list(worst[1])
        e.info = {"why": "curve", "r": worst[2] / worst[0], "need": worst[2], "leg": worst[3]}
        raise e


def close_corners(al: Along, rim: list) -> None:
    """Dos picos tan seguidos que sus ingletes se pisan."""
    for i, s in enumerate(al.legs):
        g = leans(al, i)
        if g and min(s["size"] + dot(al.side(al.spot(s, j, 1), q), add(g[1], g[0], -1)) for j in (0, 1) for q in rim) <= 1e-6:
            e = ValueError("Dos esquinas están demasiado juntas para esta forma: sepáralas o hazla más pequeña")
            e.where, e.info = list(al.spot(s, 1, 2)[0]), {"why": "cross"}
            raise e


def crosses(al: Along, rim: list, reach: float) -> None:
    """Una curva libre se puede cruzar consigo misma sin que el motor lo note: se mira si el borde de la forma entra en otro trozo del camino."""
    if all(s["kind"] != "curve" for s in al.legs):
        return
    spots = []
    for s in al.legs:
        n = al.parts(s) if s["kind"] == "curve" else max(al.parts(s), min(200, math.ceil(s["size"] / reach)))
        spots += [al.spot(s, i, n) for i in range(n + 1)]
    turn = [0.0]
    for a, b in zip(spots, spots[1:]):
        turn.append(turn[-1] + math.acos(max(-1.0, min(1.0, dot(a[1], b[1])))))
    tops = [[add(c[0], al.side(c, q)) for q in rim] for c in spots]
    for j, (a, b) in enumerate(zip(spots, spots[1:])):         # el trozo entre dos secciones
        long = b[4] - a[4]
        if long < 1e-9:
            continue
        mid = tuple((x + y) / 2 for x, y in zip(a[0], b[0]))
        shape = [al.side(a, q) for q in rim]
        x = unit(shape[0] if dot(shape[0], shape[0]) > 1e-12 else shape[1])
        y = cross(a[1], x)
        flat = [(dot(q, x), dot(q, y)) for q in shape]
        for i in range(len(spots) - 1):
            far = turn[i] - turn[j + 1] if i > j else turn[j] - turn[i + 1]
            if al.closed:
                far = min(far, turn[-1] - far)
            if far < math.pi / 2 or math.dist(spots[i][0], mid) > 2 * reach + long + spots[i + 1][4] - spots[i][4]:
                continue
            m = max(1, math.ceil((spots[i + 1][4] - spots[i][4]) / (reach / 2)))
            for k in range(m):
                for p, q in zip(tops[i], tops[i + 1]):
                    w = add(tuple(c + (d - c) * k / m for c, d in zip(p, q)), a[0], -1)
                    u = dot(w, a[1])
                    if 0 <= u <= long and inside(flat, dot(w, x), dot(w, y)):
                        e = ValueError("Se cruza consigo mismo: dos partes del recorrido pasan demasiado cerca para esta forma")
                        e.where = list(add(w, a[0]))
                        e.info = {"why": "cross"}
                        raise e


def inside(ring: list, x: float, y: float) -> bool:
    out = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
        if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
            out = not out
    return out


def volume(al: Along, area: float, mid: tuple) -> float:
    """Lo que tiene que ocupar: el área por lo que anda su centro de gravedad."""
    out = 0.0
    legs = al.legs
    for i, s in enumerate(legs):
        n = al.parts(s) if s["kind"] == "curve" else 64 if not al.plain or s["kind"] == "arc" else 2      # siempre par
        fs, g = [], leans(al, i)
        more = tuple((y - x) / s["size"] for x, y in zip(*g)) if g else (0.0, 0.0, 0.0)
        for j in range(n + 1):
            c = al.spot(s, j, n)
            fs.append(al.size(c[4]) ** 2 * (1 - dot(al.side(c, mid), c[3]) + dot(al.side(c, mid), more)))
        w = [1] + [4 if j % 2 else 2 for j in range(1, n)] + [1]
        out += area * s["size"] / n / 3 * sum(a * b for a, b in zip(w, fs))
        for j, k in ((i, "b"), (i, "a")) if al.plain else ():  # a inglete, cada tramo se alarga o se acorta por donde cae el centro
            m = miter(al, j, k)
            if m:
                c = al.spot(s, 1 if k == "b" else 0, 1)
                out -= area * dot(al.side(c, mid), m) / dot(s["ta"], m) * (1 if k == "b" else -1)
    return out


def miter(al: Along, i: int, end: str):
    """La normal del plano del inglete en esa punta del tramo, o None si sigue recto."""
    legs = al.legs
    j = i + 1 if end == "b" else i - 1
    if not al.closed and not 0 <= j < len(legs) or len(legs) == 1:
        return None
    o = legs[j % len(legs)]
    a, b = (legs[i]["tb"], o["ta"]) if end == "b" else (o["tb"], legs[i]["ta"])
    return None if dot(a, b) > 1 - 5e-13 else unit(add(a, b))


def leans(al: Along, i: int) -> tuple | None:
    """Cuánto se inclina la forma en cada punta de una recta que acaba en pico, si crece o gira por el camino: las dos rectas comparten la sección del inglete."""
    s = al.legs[i]
    if al.plain or s["kind"] != "line":
        return None
    got = [(0.0, 0.0, 0.0) if m is None else tuple(-(x - t * dot(m, s["ta"])) / dot(m, s["ta"]) for x, t in zip(m, s["ta"])) for m in (miter(al, i, "a"), miter(al, i, "b"))]
    return got if any(any(g) for g in got) else None


def leaned(al: Along, i: int, wire, j: int, n: int):
    """La sección j/n de esa recta, inclinada poco a poco: (alambre, cómo se ha hecho)."""
    a, b = leans(al, i)
    c, k = al.spot(al.legs[i], j, n), j / n
    g, t, p = tuple(x + (y - x) * k for x, y in zip(a, b)), c[1], c[0]
    first = BRepBuilderAPI_Transform(wire, al.trsf(c), True)
    tr = gp_GTrsf()
    for r in range(3):
        for q in range(3):
            tr.SetValue(r + 1, q + 1, (r == q) + t[r] * g[q])
        tr.SetValue(r + 1, 4, -t[r] * dot(g, p))
    return first, BRepBuilderAPI_GTransform(first.Shape(), tr, True)


# ------------------------------------------------------------------------------------------------ el sólido
def _leg(st: O.State, al: Along, i: int, wire, made: list, name, reach: float) -> O.Body:
    s = al.legs[i]
    plane = lambda: BRepBuilderAPI_MakeFace(TopoDS.Wire(first.Shape()), True).Face()  # noqa: E731
    first = BRepBuilderAPI_Transform(wire, al.trsf(al.spot(s, 0, 1)), True)
    es = [(k, TopoDS.Edge(first.ModifiedShape(e))) for k, e in made]
    if al.plain and s["kind"] != "curve":
        if s["kind"] == "arc":
            mk = BRepPrimAPI_MakeRevol(plane(), gp_Ax1(gp_Pnt(*s["c"]), gp_Dir(*s["n"])), s["angle"])
            return _named(O.Body(mk.Shape()), mk, es, name, i, al, s["angle"] > 2 * math.pi - 1e-9)
        cuts = [(miter(al, i, "a"), s["a"], -1), (miter(al, i, "b"), s["b"], 1)]
        more = [0.0 if m is None else 1.0 + reach * math.sqrt(max(0.0, 1 - dot(m, s["ta"]) ** 2)) / dot(m, s["ta"]) for m, _, _ in cuts]
        face = plane()
        if more[0]:
            tr = gp_Trsf()
            tr.SetTranslation(gp_Vec(*(-c * more[0] for c in s["ta"])))
            back = BRepBuilderAPI_Transform(face, tr, True)
            face, es = TopoDS.Face(back.Shape()), [(k, TopoDS.Edge(back.ModifiedShape(e))) for k, e in es]
        mk = BRepPrimAPI_MakePrism(face, gp_Vec(*(c * (s["size"] + sum(more)) for c in s["ta"])))
        b = _named(O.Body(mk.Shape()), mk, es, name, i, al, False)
        for m, p, sg in cuts:
            if m:
                far = gp_Pnt(*add(p, m, sg))
                half = BRepPrimAPI_MakeHalfSpace(BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*p), gp_Dir(*m))).Face(), far).Solid()
                cut = O.BRepAlgoAPI_Cut(b.shape, half)
                if not cut.IsDone():
                    raise ValueError("OCCT no ha podido hacer el pico de una esquina")
                b = O.carry(b, cut, cut.Shape())
        return b
    from .occt_gear import _lofted
    n, tilt = al.parts(s), leans(al, i)
    if tilt:
        rows = [leaned(al, i, wire, j, n) for j in range(n + 1)]
        es = [(k, TopoDS.Edge(rows[0][1].ModifiedShape(rows[0][0].ModifiedShape(e)))) for k, e in made]
    wires = [TopoDS.Wire(g.Shape()) for _, g in rows] if tilt else [TopoDS.Wire(first.Shape() if not j else BRepBuilderAPI_Transform(wire, al.trsf(al.spot(s, j, n)), True).Shape()) for j in range(n + 1)]
    b = _lofted(st, "~", wires, [(k, e) for k, e in es], n == 1)
    new = O.Body(b.shape)
    for f, ns in b.faces():
        for q in ns:
            k = q.split("/", 1)[1]
            new.tag(f, _caps(k, name, i, al) if k in ("start", "end") else [name(k[5:], s["name"])])
    return new


def _caps(k: str, name, i: int, al: Along) -> list:
    if al.closed or i != (0 if k == "start" else len(al.legs) - 1):
        return []
    return [name(k, "")]


def _named(b: O.Body, mk, es: list, name, i: int, al: Along, ring: bool) -> O.Body:
    for k, e in es:
        for g in O.items(mk.Generated(e)):
            b.tag(g, [name(k, al.legs[i]["name"])])
    if ring:
        return b
    b.tag(TopoDS.Face(mk.FirstShape()), _caps("start", name, i, al))
    b.tag(TopoDS.Face(mk.LastShape()), _caps("end", name, i, al))
    return O._turned(b) if b.volume() < 0 else b


def swept(st: O.State, al: Along, wire, made: list, name, reach: float, area: float, mid: tuple) -> O.Body:
    """Lo que deja un contorno cerrado al ir por el recorrido. `name(arista o start/end, tramo)` = cómo se llama cada cara."""
    parts = [_leg(st, al, i, wire, made, name, reach) for i in range(len(al.legs))]
    b = parts[0] if len(parts) == 1 else O.unify(O._boolean(O.BRepAlgoAPI_Fuse, parts[0], parts[1:]))
    if b.volume() < 0:
        b = O._turned(b)
    want, exact = volume(al, area, mid), al.plain and all(s["kind"] != "curve" for s in al.legs)
    off = b.volume() / want - 1
    if off < -1e-6 and sum(p.volume() for p in parts) > want * (1 - 1e-4) and len(parts) > 1 and off < (-1e-6 if exact else -2e-4):
        for i, p in enumerate(parts):
            for j, q in enumerate(parts[:i]):
                mk = O.BRepAlgoAPI_Common(p.shape, q.shape)
                v = O.volume(mk.Shape()) if mk.IsDone() and O.subshapes(mk.Shape(), O.SOLID) else 0.0
                if v > 1e-7 * want:
                    e = ValueError("Se cruza consigo mismo: dos partes del recorrido pasan demasiado cerca para esta forma")
                    e.where = list(O.center(mk.Shape(), v))
                    raise e
    if abs(off) > (1e-6 if exact else 5e-4) or not b.ok() or len(O.subshapes(b.shape, O.SOLID)) != 1 or not all(b.names):
        raise ValueError("El barrido no sale bien por ese recorrido: ábrelo un poco o divide la forma")
    return b


def op_sweep(st: O.State, s: dict) -> None:
    fid = s["id"]
    if s.get("edges"):
        legs, closed = from_edges(st, s["edges"])
        s = {**s, "closed": closed}
        SW.check(s)
        if s["corner"] == "round" and any(dot(a["tb"], b["ta"]) < 1 - 1e-9 for a, b in zip(legs, legs[1:] + legs[:1] * closed)):
            raise ValueError("Esas aristas hacen esquina: elige «En pico», o dibuja el recorrido para redondearla")
        if any(dot(a["tb"], b["ta"]) < 1 - 1e-9 and {a["kind"], b["kind"]} != {"line"} for a, b in zip(legs, legs[1:] + legs[:1] * closed)):
            raise ValueError("Hay un pico donde empieza o acaba una curva: elige otras aristas")
    else:
        from .occt_tube import way_frame
        legs, closed = placed(s["path"], way_frame(st, s)), s["closed"]
    pf, sk = st.sketches[s["profile"]["sketch"]]
    regs = O._regions(sk, pf, s["profile"].get("pick"))
    if len(regs) > 1:
        raise ValueError(f"La forma tiene {len(regs)} contornos: elige uno")
    face, _ = O.region_face(pf, sk, regs[0])
    mid = O.area(face)[1]
    o, t = legs[0]["a"], legs[0]["ta"]
    if not s["carry"] and abs(dot(add(o, pf.o, -1), pf.n)) < 1e-5 and abs(dot(pf.n, t)) > 1 - 1e-9:
        base = O.Frame(o, pf.x, pf.n)                          # ya está en su sitio
    else:
        base = O.Frame(mid, pf.x, pf.n)
    n = t if dot(base.n, t) > 1 - 1e-9 or dot(base.n, t) < -1 + 1e-9 else None
    if n:                                                      # de frente: la forma no se voltea
        x = unit(add(base.x, n, -dot(base.x, n)))
        base = O.Frame(base.o, x, n)
        start = x
    else:                                                      # se lleva de pie: su «arriba», lo más arriba posible
        up = (0.0, 0.0, 1.0) if abs(t[2]) < 0.99 else (0.0, 1.0, 0.0)
        y = unit(add(up, t, -dot(up, t)))
        start = cross(y, t)
    legs = pieces(halved(legs, closed))
    al = Along(legs, closed, O.Frame(base.o, start, t), s["end"], s["twist"])
    al.base = base                                             # el recorrido manda de qué lado sale la forma; `base`, de dónde viene
    flat = lambda q: (dot(add(q, base.o, -1), base.x), dot(add(q, base.o, -1), base.y))  # noqa: E731
    out = None
    for k in (regs[0]["outer"], *regs[0]["holes"]):
        made: list = []
        loop = sk["loops"][k]
        w = O.make_wire(pf, loop, False, [], made)
        rim = []
        for _, e in made:
            c = O.curve(e)
            rim += [flat(O._xyz(c.Value(c.FirstParameter() + (c.LastParameter() - c.FirstParameter()) * i / 24))) for i in range(25)]
        if out is None:
            fits(al, rim)
            close_corners(al, rim)
            crosses(al, rim, max(math.hypot(*q) for q in rim) * max(1.0, s["end"]))
        a, m = O.area(BRepBuilderAPI_MakeFace(w, True).Face())
        role = "side" if out is None else "inner"

        def name(e, leg, role=role):
            return f"{fid}/{e}" if e in ("start", "end") and not leg else f"{fid}/{role}/{e}" + (f"/{leg}" if len(legs) > 1 else "")
        b = swept(st, al, w, made, name, max(math.hypot(*q) for q in rim) * max(1.0, s["end"]), a, flat(m))
        for eid, _ in made:
            for leg in legs:
                st.kin.add(name(eid, leg["name"]), [name(q, leg["name"]) for q in sk["from"].get(eid, ())])
        out = b if out is None else _hollow(out, b)
    st.body = O._join(st, out, s["op"], fid)


def _hollow(a: O.Body, b: O.Body) -> O.Body:
    mk = O.BRepAlgoAPI_Cut(a.shape, b.shape)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido vaciar el barrido")
    n = O.Body(mk.Shape())
    for body, ends in ((a, True), (b, False)):
        for f, ns in body.faces():
            for g in O.items(mk.Modified(f)) or [f]:
                n.tag(g, ns if ends else [x for x in ns if "/inner/" in x])
    return n
